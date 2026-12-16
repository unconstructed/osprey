"""stock-mixes: size the five plain mixes (research/stock-mixes/PLAN.md). Every run on NautilusTrader.

    uv run python research/stock-mixes/run.py            # the real run (clean tree, once)
    uv run python research/stock-mixes/run.py --intl     # the international run (PLAN section 7; clean tree, once)
    uv run python research/stock-mixes/run.py --fast --out-dir <scratch>   # synthetic dry run, never in the repo
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from lab.costs.stocks import StockCosts  # noqa: E402
from lab.data import stock_mixes as SM  # noqa: E402
from lab.data import stocks  # noqa: E402
from lab.runner import nautilus_portfolio as NP  # noqa: E402
from lab.runner import plainmix as P  # noqa: E402
from lab.runner import portfolio as PF  # noqa: E402
from lab.runner import trendswitch as T  # noqa: E402
from lab.validation import montecarlo as mc  # noqa: E402
from lab.validation import stats  # noqa: E402

HERE = Path(__file__).resolve().parent
RUNLOG = HERE / "RUNLOG.jsonl"
OUT = REPO / "results" / "stock-mixes"
EXPORT = REPO / "exports" / "stock-mixes" / "mixes.yaml"
END_DAY = "2026-10-30"
ASSETS = ("MKT", "BOND", "TBILL")
PPY = 252
LAUNCH_BAND, PLAIN_BAND = 0.05, 0.0
TIE = 1e-12
DROPS = {
    "1987": ("1987-08-01", "1987-12-31"),
    "2000-02": ("2000-03-01", "2002-12-31"),
    "2008-09": ("2007-10-01", "2009-06-30"),
    "2020": ("2020-02-01", "2020-06-30"),
    "2022": ("2022-01-01", "2022-12-31"),
}
LEVELS = ("cash_first", "steady", "balanced", "bold", "explorer")
US_SHARE = 0.7  # PLAN section 7: the app's split of the stock part, US / international
APP_FUNDS = {"MKT": "SPY", "INTL": "VXUS", "BOND": "BND", "TBILL": "BIL"}


@dataclass(frozen=True)
class Settings:
    step: int = 10
    mc_block: int = 60
    mc_sims: int = 10_000
    workers: int = 4


FAST = Settings(step=50, mc_sims=200, workers=1)


def grid(step: int) -> list[dict]:
    """Stocks s and bonds b in steps of ``step`` points, s + b <= 100, T-bills the rest (PLAN section 2)."""
    out = []
    for s in range(0, 101, step):
        for b in range(0, 101 - s, step):
            out.append({"MKT": s / 100, "BOND": b / 100, "TBILL": (100 - s - b) / 100})
    return out


def intl_grid(step: int) -> list[dict]:
    """PLAN section 7: :func:`grid` with each stock share s split 70/30 into US and international stocks."""
    return [{"MKT": round(US_SHARE * m["MKT"], 10), "INTL": round((1 - US_SHARE) * m["MKT"], 10),
             "BOND": m["BOND"], "TBILL": m["TBILL"]} for m in grid(step)]


def stock_share(targets: dict) -> float:
    return targets["MKT"] + targets.get("INTL", 0.0)


def cagr(ret: pd.Series) -> float:
    years = (ret.index[-1] - ret.index[0]).days / 365.25
    return float(np.prod(1.0 + ret.to_numpy(float)) ** (1.0 / years) - 1.0)


def sharpe(ret: pd.Series) -> float:
    return float(stats.annualized_sharpe(ret.to_numpy(float), PPY))


def mc_p95(ret: pd.Series, cfg: Settings) -> float:
    dd = mc.block_bootstrap_drawdowns(ret.to_numpy(float), mean_block=cfg.mc_block, n_sims=cfg.mc_sims, seed=0)
    return float(np.percentile(dd, 5))


def measure(job: tuple) -> dict:
    """One mix under one rule: Nautilus at 1x and 2x costs, and the measures of PLAN section 3."""
    targets, band, panel, cfg, costs = job
    params = {"targets": targets, "band": band}
    out = {"targets": targets, "band": band}
    for tag, c in (("1x", costs), ("2x", costs.stressed(costs.stress_multiplier))):
        res = NP.run(P.plain_mix, params, panel, c)
        ret = res["ret"]
        out[tag] = {"cagr": cagr(ret), "sharpe": sharpe(ret)}
        if tag == "1x":
            years = (ret.index[-1] - ret.index[0]).days / 365.25
            out["trades_per_year"] = (len(res.attrs["order_rows"]) - 1) / years
            out["max_drawdown"] = float(mc.max_drawdown(ret.to_numpy(float)))
            out["drops"] = {k: T.window_drawdown(ret, a, b) for k, (a, b) in DROPS.items()}
            out["mc_p95"] = mc_p95(ret, cfg)
            out["growth_of_10000"] = float(10_000 * np.prod(1.0 + ret.to_numpy(float)))
    return out


def choose(rows: list[dict], budgets: dict) -> dict:
    """PLAN section 4: per level, the highest yearly return among mixes whose MC p95 fall is within the budget."""
    chosen = {}
    for level in LEVELS:
        budget = budgets[level]
        fits = [r for r in rows if r["band"] == LAUNCH_BAND and -r["mc_p95"] <= budget]
        best = max(r["1x"]["cagr"] for r in fits)
        ties = [r for r in fits if r["1x"]["cagr"] >= best - TIE]
        pick = min(ties, key=lambda r: (stock_share(r["targets"]), r["targets"]["BOND"]))
        flags = [k for k, v in pick["drops"].items() if -v > budget]  # a drop before the span is NaN: never flagged
        chosen[level] = {"budget": budget, "mix": pick, "drops_past_budget": flags}
    return chosen


def card(level: str, c: dict, start_year: int, end_year: int) -> dict:
    m = c["mix"]
    seen = {k: v for k, v in m["drops"].items() if not np.isnan(v)}
    worst_drop = min(seen, key=lambda k: seen[k])
    pct = lambda x: round(100 * x, 1)  # noqa: E731
    t = m["targets"]
    stocks_text = (f"{pct(t['MKT']):g}% US stocks, " if "INTL" not in t
                   else f"{pct(t['MKT']):g}% US stocks, {pct(t['INTL']):g}% international stocks, ")
    return {
        "mix": f"{stocks_text}{pct(t['BOND']):g}% bonds, {pct(t['TBILL']):g}% T-bills",
        "bad_stretch": f"In a bad stretch (1 in 20 simulated histories) it fell up to {pct(-m['mc_p95'])}%.",
        "worst_real_fall": f"Its worst real fall was {pct(-m['max_drawdown'])}% ({start_year}-{end_year}); "
                           f"in the {worst_drop} drop it fell {pct(-m['drops'][worst_drop])}%.",
        "fall_2022": f"In 2022, when stocks and bonds fell together, it fell {pct(-m['drops']['2022'])}%.",
        "return": f"It averaged {pct(m['1x']['cagr'])}% a year after costs, {start_year}-{end_year}.",
        "growth": f"$10,000 in {start_year} grew to about ${m['growth_of_10000']:,.0f} by {end_year}.",
        "trades": f"It rebalances about {m['trades_per_year']:.1f} times a year.",
    }


def synthetic_panel(intl: bool = False) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    days = pd.bdate_range("2000-01-03", "2023-12-29")
    frames = {}
    assets = [("MKT", 4e-4, 0.011), ("BOND", 2e-4, 0.004), ("TBILL", 1e-4, 1e-5)]
    if intl:
        assets.insert(1, ("INTL", 3e-4, 0.012))
    for asset, mu, sd in assets:
        r = pd.Series(mu + sd * rng.standard_normal(len(days)), index=days)
        frames[asset] = stocks.index_bars(r)
    return PF.make_mix_panel(frames, snapshot_id="synthetic")


def git_state() -> tuple[str, bool]:
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=REPO, capture_output=True, text=True).stdout)
    return head, dirty


def log(path: Path, event: dict) -> None:
    with path.open("a") as fh:
        fh.write(json.dumps(event, sort_keys=True) + "\n")


def budgets_as_read() -> dict:
    raw = yaml.safe_load((REPO / "config" / "risk_levels_stocks.yaml").read_text())
    return {lvl: float(raw[lvl]["max_drawdown_budget_pct"]) / 100.0 for lvl in LEVELS}


def run(panel: pd.DataFrame, cfg: Settings, costs: StockCosts, intl: bool = False) -> list[dict]:
    mixes = intl_grid(cfg.step) if intl else grid(cfg.step)
    jobs = [(t, band, panel, cfg, costs) for t in mixes for band in (LAUNCH_BAND, PLAIN_BAND)]
    if intl:  # the S&P 500 stand-in on the same span: all in US stocks, measured last
        jobs.append(({"MKT": 1.0, "INTL": 0.0, "BOND": 0.0, "TBILL": 0.0}, LAUNCH_BAND, panel, cfg, costs))
    if cfg.workers == 1:
        return [measure(j) for j in jobs]
    with ProcessPoolExecutor(cfg.workers, mp_context=get_context("spawn")) as pool:
        return list(pool.map(measure, jobs))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--out-dir", type=Path)
    ap.add_argument("--intl", action="store_true")
    a = ap.parse_args(argv)
    mode = "intl" if a.intl else "us"
    tag = "_intl" if a.intl else ""
    commit, dirty = git_state()
    if a.fast:
        if a.out_dir is None or a.out_dir.resolve().is_relative_to(REPO):
            print("a dry run needs --out-dir outside the repo", file=sys.stderr)
            return 2
        out, runlog, export, cfg = a.out_dir, a.out_dir / "RUNLOG.jsonl", a.out_dir / f"mixes{tag}.yaml", FAST
    else:
        if a.out_dir is not None or dirty:
            print("a real run uses the pinned folders on a clean tree", file=sys.stderr)
            return 2
        if RUNLOG.exists() and any(e["event"] == "start" and e.get("mode", "us") == mode
                                   for e in map(json.loads, RUNLOG.read_text().splitlines())):
            print(f"the real {mode} run is recorded already", file=sys.stderr)
            return 2
        out = OUT / "intl" if a.intl else OUT
        runlog, export, cfg = RUNLOG, EXPORT.with_name(f"mixes{tag}.yaml"), Settings()
    out.mkdir(parents=True, exist_ok=True)
    budgets = budgets_as_read()
    log(runlog, {"event": "start", "mode": mode, "commit": commit, "dirty": dirty, "fast": a.fast,
                 "settings": asdict(cfg),
                 "budgets": budgets, "end_day": END_DAY})
    t0 = time.time()
    if a.fast:
        panel = synthetic_panel(a.intl)
    else:
        bars = SM.intl_mix_bars(END_DAY) if a.intl else SM.mix_bars(END_DAY)
        panel = PF.make_mix_panel(bars, snapshot_id=stocks.stock_snapshot()["snapshot_id"])
        last = panel.index[-1].tz_convert(stocks.CLOSE_TZ).tz_localize(None).normalize()
        if last > pd.Timestamp(END_DAY):
            log(runlog, {"event": "stop", "mode": mode, "why": f"a row after {END_DAY}"})
            return 3
    costs = StockCosts.from_yaml()
    rows = run(panel, cfg, costs, a.intl)
    standin = rows.pop() if a.intl else None
    chosen = choose(rows, budgets)
    span = (panel.index[0].year, panel.index[-1].year)
    summary = {
        "commit": commit, "span": [str(panel.index[0]), str(panel.index[-1])], "rows": len(panel),
        "budgets": budgets, "settings": asdict(cfg), "runs": len(rows) * 2,
        "levels": {lvl: {"budget": c["budget"], "drops_past_budget": c["drops_past_budget"],
                         "mix": c["mix"], "plain_monthly": next(
                             r for r in rows if r["band"] == PLAIN_BAND and r["targets"] == c["mix"]["targets"]),
                         "card": card(lvl, c, *span)} for lvl, c in chosen.items()},
        "seconds": round(time.time() - t0, 1), "mode": mode,
    }
    if standin is not None:
        summary["sp500_standin"] = standin
    pd.DataFrame([{**r["targets"], "band": r["band"], "cagr_1x": r["1x"]["cagr"], "cagr_2x": r["2x"]["cagr"],
                   "sharpe_1x": r["1x"]["sharpe"], "sharpe_2x": r["2x"]["sharpe"],
                   "trades_per_year": r["trades_per_year"], "max_drawdown": r["max_drawdown"],
                   "mc_p95": r["mc_p95"], **{f"drop_{k}": v for k, v in r["drops"].items()}}
                  for r in rows]).to_csv(out / "runs.csv", index=False)
    (out / "summary.json").write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n")
    export.parent.mkdir(parents=True, exist_ok=True)
    export.write_text(yaml.safe_dump({
        "source": "research/stock-mixes (plain mixes, owner 2026-12-15)", "commit": commit,
        "rebalance": {"check": "month_end", "band": LAUNCH_BAND},
        "funds": {"MKT": "US total stock market", "BOND": "10-year US Treasury", "TBILL": "US T-bills",
                  **({"INTL": "developed markets outside the US"} if a.intl else {})},
        "app_funds": {k: APP_FUNDS[k] for k in panel.columns.get_level_values(0).unique()},
        "levels": {lvl: {"targets": c["mix"]["targets"], "budget": c["budget"],
                         "mc_p95_worst_fall": round(-c["mix"]["mc_p95"], 4),
                         "card": summary["levels"][lvl]["card"]} for lvl, c in chosen.items()},
    }, sort_keys=False))
    if not a.fast:
        (HERE / f"summary{tag}.json").write_text((out / "summary.json").read_text())
    log(runlog, {"event": "done", "mode": mode, "seconds": summary["seconds"]})
    print(json.dumps({lvl: [c["mix"]["targets"], round(c["mix"]["mc_p95"], 3)] for lvl, c in chosen.items()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
