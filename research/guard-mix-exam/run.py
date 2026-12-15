"""guard-mix-exam: the one-time final exam of S3's drop guard at 60% stocks (PLAN.md; owner, 2026-12-15).

One frozen rule and setting (:data:`THETA`), no search; two looks, each run once, on NautilusTrader, costs on:

    uv run python research/guard-mix-exam/run.py --freeze      # records the frozen plan in the RUNLOG
    uv run python research/guard-mix-exam/run.py --look 1      # 2015-2019, once
    uv run python research/guard-mix-exam/run.py --look 2      # 2020 on, once, only after look 1 held
    uv run python research/guard-mix-exam/run.py --fast --look 1 --out-dir /tmp/x   # synthetic dry run (tests)

A real look writes its start line to ``RUNLOG.jsonl`` before any row after 2014 is read, then ``look<k>.json``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import multiprocessing
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from lab.config import REPO_ROOT
from lab.costs.stocks import StockCosts
from lab.data import stock_exam, stocks
from lab.runner import dropguard as G
from lab.runner import nautilus_portfolio as NP
from lab.runner import portfolio
from lab.runner import trendswitch as T
from lab.validation import montecarlo as mc
from lab.validation import stats

HERE = Path(__file__).resolve().parent
PPY = 252
RULE = G.drop_guard_60
W = 0.6
BUDGET = 0.30  # Balanced (config/risk_levels_stocks.yaml placeholder, as S3 read it)
# PLAN section 2: S3's pre-registered theta_final (research/guard-mix-stocks/summary.json), exactly
THETA = {"drop": 0.05062217848158809, "move": 0.981741983055157, "lookback": 275, "band": 0.026586440422796332}
S3_SUMMARY = REPO_ROOT / "research" / "guard-mix-stocks" / "summary.json"
S3_COUNTED = 6494  # S3's strict count (S2's 3,247 included): the reported DSR adds this exam's runs
S3_TRIAL_SHARPE_VAR = 0.00011414537138859597  # S3 seed 0's 1,000 search trials (per-period Sharpe, ddof 1)
HASHED = ["research/guard-mix-exam/PLAN.md", "research/guard-mix-exam/run.py", "lab/data/stock_exam.py",
          "lab/runner/dropguard.py", "lab/runner/trendswitch.py", "lab/runner/nautilus_portfolio.py",
          "config/costs_stocks.yaml", "config/splits_stocks.yaml"]


@dataclass(frozen=True)
class Look:
    first: str
    end: str
    crashes: dict = field(default_factory=dict)  # look 2's T-G1 windows
    reported: dict = field(default_factory=dict)


REAL = {1: Look("2015-01-01", "2019-12-31", reported={"2018-q4": ("2018-10-01", "2018-12-31")}),
        2: Look("2020-01-01", "2026-10-30",  # the raw file's last row (SNAPSHOT.json: french_daily source_last)
                crashes={"2020": ("2020-01-01", "2020-12-31"), "2022": ("2022-01-01", "2022-12-31")})}
FAST = {1: Look("1995-01-01", "1999-12-31", reported={"1998-q3": ("1998-07-01", "1998-09-30")}),
        2: Look("2000-01-01", "2009-12-31",
                crashes={"2000-02": ("2000-01-01", "2002-12-31"), "2008-09": ("2007-07-01", "2009-06-30")})}


@dataclass(frozen=True)
class Settings:
    b3_draws: int = 1000
    b3_min_offset: int = 63
    mc_block: int = 60
    mc_sims: int = 10_000
    workers: int = 4


FAST_SETTINGS = Settings(b3_draws=20, mc_sims=500, workers=1)


class Stop(RuntimeError):
    """A stop rule: the look is spent and reports nothing."""


# ---------- data ----------

def synthetic_panel(end="2009-12-31", seed=11) -> pd.DataFrame:
    """A regime-switching synthetic market and a constant T-bill from 1976, close-only (dry runs and tests only)."""
    days = pd.bdate_range("1976-01-01", end)
    rng = np.random.default_rng(seed)
    regime = np.cumsum(rng.random(len(days)) < 1 / 300) % 2
    r = np.where(regime == 0, rng.normal(0.0006, 0.009, len(days)), rng.normal(-0.0008, 0.02, len(days)))
    idx = stocks.close_times(pd.DatetimeIndex(days))

    def fr(x):
        c = 100.0 * np.cumprod(1.0 + np.asarray(x, float))
        return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 0.0}, index=idx)

    return portfolio.make_mix_panel({"MKT": fr(r), "TBILL": fr(np.full(len(days), 0.0001))}, snapshot_id="synthetic")


def real_panel(end_day: str) -> pd.DataFrame:
    bars = stock_exam.exam_bars(end_day)
    snap = stocks.stock_snapshot()["snapshot_id"]
    return portfolio.make_mix_panel(bars, snapshot_id=snap)


# ---------- measures ----------

def cagr(ret: pd.Series) -> float:
    years = (ret.index[-1] - ret.index[0]).days / 365.25
    return float(np.prod(1.0 + ret.to_numpy(float)) ** (1.0 / years) - 1.0)


def sharpe(ret: pd.Series) -> float:
    return float(stats.annualized_sharpe(ret.to_numpy(float), PPY))


def ny_years(index) -> np.ndarray:
    return pd.DatetimeIndex(index).tz_convert(T.CLOSE_TZ).year.to_numpy()


def span_run(shares, bars, first_row, costs) -> pd.DataFrame:
    """``run_shares`` on NautilusTrader from row ``first_row`` to the end; the rows after it."""
    res = NP.run(T.run_shares, np.asarray(shares, float), bars.iloc[first_row:], costs)
    res.attrs = {}
    return res.iloc[1:]


def _b3_one(args):
    path, bars, first_row, costs, u = args
    return sharpe(span_run(np.roll(path, u), bars, first_row, costs)["ret"])


def rule_run(bars, first: int, costs) -> dict:
    """THETA from the panel's first row (1976) to its end; the look's rows (index >= row ``first``)."""
    res = NP.run(RULE, THETA, bars, costs)
    keep = np.asarray(res.index >= bars.index[first])
    rows, shares_o = res.attrs["order_rows"], res.attrs["order_shares"]
    look_orders = [(int(r), float(x)) for r, x in zip(rows, shares_o, strict=True) if r >= first]
    # the order in force when the look opens, so a first buy-back in the look counts as one
    before = [(int(r), float(x)) for r, x in zip(rows, shares_o, strict=True) if r < first][-1:]
    ret, w = res["ret"][keep].copy(), res["w_MKT"][keep].copy()
    ret.attrs, w.attrs = {}, {}
    return {"ret": ret, "w": w, "path": res.attrs["shares"][first - 1:], "orders": before + look_orders,
            "reasons": [why for r, why in zip(rows, res.attrs["reasons"], strict=True) if r >= first]}


def rivals(bars, first: int, avg_w: float, costs) -> tuple[pd.Series, pd.Series]:
    n = len(bars) - first + 1
    b1 = span_run(np.full(n, W), bars, first - 1, costs)["ret"]
    b2 = span_run(np.full(n, avg_w), bars, first - 1, costs)["ret"]
    return b1, b2


def whipsaw(orders, index) -> dict:
    buys, whips = T.whipsaw_share([r for r, _ in orders], [x for _, x in orders], index)
    return {"buybacks": buys, "resold_within_30d": whips, "share": whips / buys if buys else None,
            "holds": bool(buys == 0 or whips / buys <= 0.25)}


def g123(s, b1, b2, crashes: dict) -> dict:
    out = {"G2": {"cagr_s": cagr(s), "cagr_b1": cagr(b1)},
           "G3": {"sharpe_s": sharpe(s), "sharpe_b1": sharpe(b1), "sharpe_b2": sharpe(b2)}}
    out["G2"]["holds"] = bool(out["G2"]["cagr_s"] >= out["G2"]["cagr_b1"] - 0.01)
    g3 = out["G3"]
    g3["holds"] = bool(g3["sharpe_s"] >= g3["sharpe_b1"] and g3["sharpe_s"] >= g3["sharpe_b2"])
    if crashes:
        win = {}
        for name, (a, b) in crashes.items():
            ds, db = T.window_drawdown(s, a, b), T.window_drawdown(b1, a, b)
            win[name] = {"s": ds, "b1": db, "ratio": ds / db if db < 0 else None,
                         "holds": bool(db < 0 and abs(ds) <= (2.0 / 3.0) * abs(db))}
        out["G1"] = {"windows": win, "holds": all(v["holds"] for v in win.values())}
    return out


def mc_p95(s: pd.Series, cfg: Settings) -> float:
    dd = mc.block_bootstrap_drawdowns(s.to_numpy(), mean_block=cfg.mc_block, n_sims=cfg.mc_sims, seed=0)
    return float(np.percentile(dd, 5))


def describe(s, b1, b2, run, look: Look, cfg: Settings, avg_w: float) -> dict:
    years = (s.index[-1] - s.index[0]).days / 365.25
    return {
        "max_drawdown": {"s": mc.max_drawdown(s.to_numpy()), "b1": mc.max_drawdown(b1.to_numpy()),
                         "b2": mc.max_drawdown(b2.to_numpy())},
        "windows": {name: {"s": T.window_drawdown(s, a, b), "b1": T.window_drawdown(b1, a, b)}
                    for name, (a, b) in {**look.crashes, **look.reported}.items()},
        "avg_stock_weight": avg_w,
        "time_out_share": float((run["path"][1:] < W).mean()),
        "orders_per_year": len(run["reasons"]) / years,
        "sales": run["reasons"].count("sale"), "buybacks": run["reasons"].count("buyback"),
        "span": [str(s.index[0]), str(s.index[-1])], "rows": len(s),
    }


# ---------- the looks ----------

def v_checks(g: dict, g2x: dict, dd_s: float, dd_b1: float, whip: dict) -> dict:
    """PLAN section 4's V-a .. V-e from the look's numbers (falls are <= 0)."""
    return {"V-a": bool(g["G2"]["cagr_s"] >= g["G2"]["cagr_b1"] - 0.01),
            "V-b": bool(g["G3"]["sharpe_s"] >= g["G3"]["sharpe_b1"]),
            "V-c": bool(dd_s >= dd_b1),
            "V-d": bool(whip["holds"]),
            "V-e": bool(g2x["G2"]["cagr_s"] >= g2x["G2"]["cagr_b1"] - 0.01
                        and g2x["G3"]["sharpe_s"] >= g2x["G3"]["sharpe_b1"])}


def look_one(bars, look: Look, costs: StockCosts, cfg: Settings) -> dict:
    """PLAN section 4: V-a .. V-e."""
    first = int(np.searchsorted(bars.index, pd.Timestamp(look.first, tz="UTC")))
    run = rule_run(bars, first, costs)
    s = run["ret"]
    avg_w = min(1.0, float(run["w"].mean()))
    b1, b2 = rivals(bars, first, avg_w, costs)
    g = g123(s, b1, b2, {})
    x2 = costs.stressed(2.0)
    s2 = rule_run(bars, first, x2)["ret"]
    b1x2, b2x2 = rivals(bars, first, avg_w, x2)
    g2x = g123(s2, b1x2, b2x2, {})
    checks = v_checks(g, g2x, mc.max_drawdown(s.to_numpy()), mc.max_drawdown(b1.to_numpy()),
                      whipsaw(run["orders"], bars.index))
    p95 = mc_p95(s, cfg)
    return {"look": 1, "theta": THETA, "checks": checks, "holds": all(checks.values()),
            "verdict": "HOLDS" if all(checks.values()) else "FAILS",
            "numbers": {"G2": g["G2"], "G3": g["G3"], "whipsaw": whipsaw(run["orders"], bars.index),
                        "costs_x2": {"G2": g2x["G2"], "G3": g2x["G3"]}},
            "reported": {**describe(s, b1, b2, run, look, cfg, avg_w),
                         "mc_p95_worst_fall": p95, "within_balanced_budget": bool(abs(p95) <= BUDGET)}}


def look_two(bars, look: Look, costs: StockCosts, cfg: Settings) -> dict:
    """PLAN section 5: T-G1 .. T-G6 and T-G8."""
    first = int(np.searchsorted(bars.index, pd.Timestamp(look.first, tz="UTC")))
    run = rule_run(bars, first, costs)
    s = run["ret"]
    avg_w = min(1.0, float(run["w"].mean()))
    b1, b2 = rivals(bars, first, avg_w, costs)
    g = g123(s, b1, b2, look.crashes)
    p95 = mc_p95(s, cfg)
    gates = {"T-G1": g["G1"], "T-G2": g["G2"], "T-G3": g["G3"],
             "T-G4": {"mc_p95_worst_fall": p95, "budget": BUDGET, "holds": bool(abs(p95) <= BUDGET)},
             "T-G5": whipsaw(run["orders"], bars.index)}
    # T-G6: random timing, the look's share path rotated
    path = np.asarray(run["path"], float)
    r0 = span_run(path, bars, first - 1, costs)["ret"]
    offsets = np.arange(cfg.b3_min_offset, len(path) - cfg.b3_min_offset)
    draws = np.random.default_rng(0).choice(offsets, size=min(cfg.b3_draws, len(offsets)), replace=False)
    jobs = [(path, bars, first - 1, costs, int(u)) for u in draws]
    if cfg.workers > 1:  # spawn, not fork: a fork after NautilusTrader has run can deadlock
        with ProcessPoolExecutor(cfg.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
            b3 = list(pool.map(_b3_one, jobs))
    else:
        b3 = [_b3_one(j) for j in jobs]
    r0_sharpe = sharpe(r0)
    p = (1 + sum(x >= r0_sharpe for x in b3)) / (len(b3) + 1)
    gates["T-G6"] = {"b3_p": p, "r0_sharpe": r0_sharpe, "draws": len(b3), "b3_p50": float(np.median(b3)),
                     "b3_p95": float(np.percentile(b3, 95)), "holds": bool(p <= 0.05),
                     "offsets": [int(u) for u in draws], "sharpes": b3}
    x2 = costs.stressed(2.0)
    s2 = rule_run(bars, first, x2)["ret"]
    b1x2, b2x2 = rivals(bars, first, avg_w, x2)
    g8 = g123(s2, b1x2, b2x2, look.crashes)
    gates["T-G8"] = {**g8, "holds": all(g8[k]["holds"] for k in ("G1", "G2", "G3"))}
    failed = [k for k, v in gates.items() if not v["holds"]]
    # reported, not judged
    n_runs = 1 + 2 + 1 + len(b3) + 3  # S, B1, B2, R0, the B3 draws, the x2 runs
    emax = stats.expected_max_sharpe(S3_COUNTED + n_runs, S3_TRIAL_SHARPE_VAR)
    by_year = (1.0 + s).groupby(ny_years(s.index)).prod()
    best = int(by_year.sort_values(ascending=False, kind="stable").index[0])
    keep = ny_years(s.index) != best
    reg = T.month_regimes(b1)
    b4 = span_run(np.full(len(path), 1.0), bars, first - 1, costs)["ret"]
    reported = {**describe(s, b1, b2, run, look, cfg, avg_w),
                "dsr": {"psr_vs_luck": stats.probabilistic_sharpe_ratio(s.to_numpy(), emax),
                        "expected_max_sharpe_per_period": emax, "n_trials": S3_COUNTED + n_runs,
                        "trial_sharpe_variance": S3_TRIAL_SHARPE_VAR},
                "without_best_year": {"year": best, **g123(s[keep], b1[keep], b2[keep], {})},
                "regimes": {"s": T.regime_shares(s, reg), "b1": T.regime_shares(b1, reg)},
                "b4_market": {"cagr": cagr(b4), "sharpe": sharpe(b4), "max_drawdown": mc.max_drawdown(b4.to_numpy())}}
    return {"look": 2, "theta": THETA, "gates": gates, "failed": failed,
            "verdict": "PASS" if not failed else "FAIL", "reported": reported}


# ---------- records ----------

def file_hashes() -> dict:
    return {p: hashlib.sha256((REPO_ROOT / p).read_bytes()).hexdigest() for p in HASHED}


def git_state() -> dict:
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain"], cwd=REPO_ROOT, capture_output=True, text=True).stdout
    return {"commit": head, "dirty": bool(dirty.strip())}


def events(runlog: Path) -> list[dict]:
    return [json.loads(x) for x in runlog.read_text().splitlines()] if runlog.exists() else []


def plan_sha(plan: Path) -> str:
    return hashlib.sha256(plan.read_bytes()).hexdigest()


def check_theta(summary: Path = S3_SUMMARY) -> None:
    if json.loads(summary.read_text())["theta_final"] != THETA:
        raise Stop("THETA is not S3's theta_final (PLAN section 2)")


def may_open(look: int, evs: list[dict], plan: Path) -> str | None:
    """Why look ``look`` may not start, or None (PLAN sections 4-7: frozen, once, look 2 only after look 1 held)."""
    frozen = [e for e in evs if e.get("event") == "freeze"]
    if len(frozen) != 1:
        return "the plan is not frozen (run --freeze first)"
    if frozen[0]["plan_sha256"] != plan_sha(plan):
        return "PLAN.md changed since the freeze"
    if any(e.get("event") == f"look{look}_start" for e in evs):
        return f"look {look} already started once (RUNLOG): it runs once"
    if look == 2:
        done = [e for e in evs if e.get("event") == "look1_done"]
        if not done or done[-1].get("verdict") != "HOLDS":
            return "look 2 opens only after look 1 held (owner, 2026-12-15)"
    return None


def _json(obj):
    if isinstance(obj, dict):
        return {str(k): _json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json(v) for v in obj]
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        return None if not math.isfinite(float(obj)) else float(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    return obj


def _append(runlog: Path, event: dict) -> None:
    with runlog.open("a") as fh:
        fh.write(json.dumps({**event, "at": datetime.now(UTC).isoformat()}) + "\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--freeze", action="store_true")
    ap.add_argument("--look", type=int, choices=(1, 2))
    ap.add_argument("--fast", action="store_true", help="synthetic dry run (tests)")
    ap.add_argument("--out-dir", default=None)
    args = ap.parse_args(argv)
    if args.freeze == (args.look is not None):
        print("give exactly one of --freeze and --look", file=sys.stderr)
        return 2
    if args.fast and (not args.out_dir or Path(args.out_dir).resolve().is_relative_to(REPO_ROOT)):
        print("a --fast dry run needs --out-dir outside the repo", file=sys.stderr)
        return 2
    if args.out_dir and not args.fast:
        print("a real look writes into research/guard-mix-exam/ only", file=sys.stderr)
        return 2
    record = Path(args.out_dir) if args.fast else HERE
    record.mkdir(parents=True, exist_ok=True)
    runlog, plan = record / "RUNLOG.jsonl", HERE / "PLAN.md"
    state = git_state()
    if not args.fast and state["dirty"]:
        print("the git tree is dirty: commit first (hard rule 7)", file=sys.stderr)
        return 2
    evs = events(runlog)
    if args.freeze:
        if any(e.get("event") == "freeze" for e in evs):
            print("already frozen", file=sys.stderr)
            return 2
        try:
            check_theta()
        except Stop as exc:
            print(f"STOP: {exc}", file=sys.stderr)
            return 3
        _append(runlog, {"event": "freeze", "plan_sha256": plan_sha(plan), "theta": THETA, **state,
                         "hashes": file_hashes()})
        print("frozen")
        return 0
    why = may_open(args.look, evs, plan)
    if why:
        print(why, file=sys.stderr)
        return 2
    hashes = file_hashes()
    if not args.fast and hashes != [e for e in evs if e["event"] == "freeze"][0]["hashes"]:
        print("a hashed file changed since the freeze", file=sys.stderr)
        return 2
    _append(runlog, {"event": f"look{args.look}_start", **state, "hashes": hashes})  # before any new row is read
    looks, cfg = (FAST, FAST_SETTINGS) if args.fast else (REAL, Settings())
    look = looks[args.look]
    t0 = time.time()
    try:
        check_theta()
        bars = synthetic_panel(look.end) if args.fast else real_panel(look.end)
        if bars.index[-1] >= pd.Timestamp(look.end, tz="UTC") + pd.Timedelta(days=1):
            raise Stop(f"a row after {look.end} was read")
        result = (look_one if args.look == 1 else look_two)(bars, look, StockCosts.from_yaml(), cfg)
        if file_hashes() != hashes:
            raise Stop("a hashed file changed during the look")
    except Exception as exc:  # the look is spent either way (PLAN section 6)
        _append(runlog, {"event": "stop" if isinstance(exc, Stop) else "crash", "look": args.look,
                         "why": f"{type(exc).__name__}: {exc}"})
        print(f"STOP: {exc}", file=sys.stderr)
        return 3
    result.update({"snapshot": bars.attrs.get("snapshot_id"), "hashes": hashes, **state,
                   "seconds": round(time.time() - t0, 1)})
    (record / f"look{args.look}.json").write_text(json.dumps(_json(result), indent=2, sort_keys=True) + "\n")
    _append(runlog, {"event": f"look{args.look}_done", "verdict": result["verdict"]})
    print(json.dumps({"look": args.look, "verdict": result["verdict"],
                      "failed": result.get("failed", [k for k, v in result.get("checks", {}).items() if not v])}))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
