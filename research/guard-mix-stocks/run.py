"""guard-mix-stocks (S3) run 0: PLAN.md sections 4-10 and amendment M1 (S2's run.py, the mix fixed at 60% stocks). Scouting search on the reference engine;
S, every rival and every counted control on NautilusTrader.

    uv run python research/guard-mix-stocks/run.py                 # real run 0 (train + deep years only)
    uv run python research/guard-mix-stocks/run.py --fast --out-dir /tmp/x   # synthetic dry run (tests)
    uv run python research/guard-mix-stocks/run.py --validate      # the single validate look (M2 item 13)

Writes ``results/guard-mix-stocks/<run>/`` (git-ignored: studies, trials, returns) and, for a real run,
``research/guard-mix-stocks/summary.json`` (or ``validate.json``) and a line in ``RUNLOG.jsonl``.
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
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from lab.config import REPO_ROOT
from lab.costs.stocks import StockCosts
from lab.data import stocks
from lab.runner import dropguard as G
from lab.runner import nautilus_portfolio as NP
from lab.runner import portfolio
from lab.runner import trendswitch as T
from lab.search.report import overfitting_report
from lab.search.space import Param
from lab.search.stability import stable_region
from lab.search.study import SearchConfig, run_study
from lab.search.walkforward import walk_forward_optimize
from lab.validation import montecarlo as mc
from lab.validation import stats
from lab.validation.splits import Fold

HERE = Path(__file__).resolve().parent
DEFAULT_OUT = REPO_ROOT / "results" / "guard-mix-stocks"
PPY = 252
SPECS = [
    Param("drop", "float", 0.05, 0.25),
    Param("move", "float", 0.25, 1.0),
    Param("lookback", "int", 50, 300),
    Param("band", "float", 0.0, 0.05),
]
RULE = G.drop_guard_60
W = 0.6  # the Balanced mix: 60% stocks, 40% T-bills (PLAN section 4)
LEVEL = "balanced"  # G4 judges this level's budget only (PLAN section 7)
S2_TRIALS = 3247  # S2 run 0's strict count (search trials + counted runs): this study re-runs its rule (G6)
VALIDATE_WINDOWS = {"2018-q4": ("2018-10-01", "2018-12-31")}  # reported at the look (PLAN section 9)
G1_WINDOWS = {"2000-02": ("2000-01-01", "2002-12-31"), "2008-09": ("2007-07-01", "2009-06-30")}
REPORTED_WINDOWS: dict = {}
DEEP_WINDOWS = {"1987": ("1987-07-01", "1987-12-31")}  # in the search years: theta_final in-sample (M2.4)
BUDGETS = {"cash_first": 0.10, "steady": 0.20, "balanced": 0.30, "bold": 0.40, "explorer": 0.50}
HASHED = ["research/guard-mix-stocks/PLAN.md", "research/guard-mix-stocks/run.py",
          "lab/runner/dropguard.py", "lab/runner/trendswitch.py", "config/costs_stocks.yaml", "config/splits_stocks.yaml",
          "config/risk_levels_stocks.yaml"]


class Stop(RuntimeError):
    """A stop rule of PLAN M2 item 15: recorded, nothing reported."""


@dataclass(frozen=True)
class Settings:
    n_trials: int = 200
    seeds: tuple = (0, 7)
    final_seed: int = 99_000
    first_test_year: int = 1993
    block_years: int = 5
    last_year: int = 2014
    warmup: int = 400
    b3_draws: int = 1000
    b3_min_offset: int = 252
    mc_sims: int = 10_000
    mc_block: int = 60
    workers: int = 4


FAST = Settings(n_trials=8, seeds=(0, 7), first_test_year=1990, block_years=5, last_year=1999, warmup=400,
                b3_draws=20, mc_sims=200, workers=2)


# ---------- data ----------

def synthetic_panel(start="1976-01-01", end="1999-12-31", seed=11) -> pd.DataFrame:
    """A regime-switching synthetic market and a constant T-bill, close-only (dry runs and tests only)."""
    days = pd.bdate_range(start, end)
    rng = np.random.default_rng(seed)
    regime = np.cumsum(rng.random(len(days)) < 1 / 300) % 2
    r = np.where(regime == 0, rng.normal(0.0006, 0.009, len(days)), rng.normal(-0.0008, 0.02, len(days)))
    return _panel(days, r, np.full(len(days), 0.0001), "synthetic")


def _panel(days, mkt_ret, tbill_ret, snapshot_id) -> pd.DataFrame:
    idx = stocks.close_times(pd.DatetimeIndex(days))

    def fr(r):
        c = 100.0 * np.cumprod(1.0 + np.asarray(r, float))
        return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 0.0}, index=idx)

    return portfolio.make_mix_panel({"MKT": fr(mkt_ret), "TBILL": fr(tbill_ret)}, snapshot_id=snapshot_id)


def real_panel(end_day: str, catalog_dir=stocks.DEFAULT_CATALOG) -> tuple[pd.DataFrame, str]:
    """``MKT`` and ``TBILL`` from the catalog through ``end_day`` (New York date, inclusive)."""
    snap = stocks.stock_snapshot(catalog_dir)
    end = pd.Timestamp(end_day) + pd.Timedelta(days=1)
    mkt = stocks.load_stock_bars("MKT", end.tz_localize("UTC"), catalog_dir)
    tb = stocks.load_stock_bars("TBILL", end.tz_localize("UTC"), catalog_dir)
    if not mkt.index.equals(tb.index):
        raise Stop("MKT and TBILL dates differ")
    panel = portfolio.make_mix_panel({"MKT": mkt, "TBILL": tb}, snapshot_id=snap["snapshot_id"])
    return panel, snap["snapshot_id"]


def ny_years(index) -> np.ndarray:
    return pd.DatetimeIndex(index).tz_convert(T.CLOSE_TZ).year.to_numpy()


def make_folds(index, cfg: Settings) -> list[Fold]:
    """M2 item 4: expanding search windows; test blocks of whole calendar years."""
    years = ny_years(index)
    folds, y = [], cfg.first_test_year
    while y <= cfg.last_year:
        y_end = min(y + cfg.block_years - 1, cfg.last_year)
        test = np.flatnonzero((years >= y) & (years <= y_end))
        folds.append(Fold(train=np.arange(0, test[0]), test=test))
        y = y_end + 1
    return folds


# ---------- runs ----------

def nautilus_fold(params, bars, fold, warmup, costs):
    """S's fold on NautilusTrader, sliced exactly as ``walk_forward_optimize`` slices it."""
    start = max(0, fold.test[0] - warmup)
    sub = bars.iloc[start : fold.test[-1] + 1]
    res = NP.run(RULE, params, sub, costs)
    first = bars.index[fold.test[0]]
    keep = res.index > first
    orders = [(start + int(r), float(s)) for r, s in zip(res.attrs["order_rows"], res.attrs["order_shares"],
                                                          strict=True)]
    ret, w = res["ret"][keep].copy(), res["w_MKT"][keep].copy()
    ret.attrs, w.attrs = {}, {}
    # the share path over every test row (the fold's first test row included; its return is the warmup's)
    return {"ret": ret, "w": w, "shares": res.attrs["shares"][np.asarray(res.index >= first)], "orders": orders}


def stitch(parts) -> dict:
    ret = pd.concat([p["ret"] for p in parts])
    ret.attrs = {}
    return {"ret": ret, "w": pd.concat([p["w"] for p in parts]),
            "shares": np.concatenate([p["shares"] for p in parts]),
            "orders": [o for p in parts for o in p["orders"]]}


def run_s(fold_params, bars, folds, cfg, costs, **override):
    return stitch([nautilus_fold({**p, **override}, bars, f, cfg.warmup, costs)
                   for p, f in zip(fold_params, folds, strict=True)])


def span_run(shares, bars, first_row, costs, orders=False):
    """``run_shares`` on NautilusTrader from row ``first_row`` (S's first test close) to the end; returns the rows
    after it (and, with ``orders``, the order rows counted from the first returned row, and their shares)."""
    sub = bars.iloc[first_row:]
    res = NP.run(T.run_shares, np.asarray(shares, float), sub, costs)
    rows, shares_o = res.attrs["order_rows"] - 1, res.attrs["order_shares"]
    res.attrs = {}
    if orders:
        return res.iloc[1:], rows, shares_o
    return res.iloc[1:]


def _b3_one(args):
    shares, bars, first_row, costs, u = args
    return float(stats.annualized_sharpe(span_run(np.roll(shares, u), bars, first_row, costs)["ret"], PPY))


# ---------- measures ----------

def cagr(ret: pd.Series) -> float:
    years = (ret.index[-1] - ret.index[0]).days / 365.25
    return float(np.prod(1.0 + ret.to_numpy(float)) ** (1.0 / years) - 1.0)


def sharpe(ret: pd.Series) -> float:
    return float(stats.annualized_sharpe(ret.to_numpy(float), PPY))


def g123(s: pd.Series, b1: pd.Series, b2: pd.Series) -> dict:
    g1 = {}
    for name, (a, b) in G1_WINDOWS.items():
        ds, db = T.window_drawdown(s, a, b), T.window_drawdown(b1, a, b)
        g1[name] = {"s": ds, "b1": db, "ratio": ds / db if db < 0 else float("nan"),
                    "holds": bool(db < 0 and abs(ds) <= (2.0 / 3.0) * abs(db))}
    out = {
        "G1": {"windows": g1, "holds": all(w["holds"] for w in g1.values())},
        "G2": {"cagr_s": cagr(s), "cagr_b1": cagr(b1)},
        "G3": {"sharpe_s": sharpe(s), "sharpe_b1": sharpe(b1), "sharpe_b2": sharpe(b2)},
    }
    out["G2"]["holds"] = bool(out["G2"]["cagr_s"] >= out["G2"]["cagr_b1"] - 0.01)
    g3 = out["G3"]
    g3["holds"] = bool(g3["sharpe_s"] >= g3["sharpe_b1"] and g3["sharpe_s"] >= g3["sharpe_b2"])
    return out


def g4_holds(p95: float) -> bool:
    """G4: the Monte Carlo 95th-percentile worst fall within Balanced's budget (PLAN section 7), not any level's."""
    return bool(abs(p95) <= BUDGETS[LEVEL])


def without_years(ret: pd.Series, years) -> pd.Series:
    return ret[~np.isin(ny_years(ret.index), list(years))]


def best_years(ret: pd.Series, k=2) -> list[int]:
    g = (1.0 + ret).groupby(ny_years(ret.index)).prod()
    return sorted(g.sort_values(ascending=False, kind="stable").index[:k].tolist())


def b2_prime(w: pd.Series, index) -> np.ndarray:
    """For each row of ``index``: S's average stock weight over all earlier calendar years (W in the first year)."""
    years, wy = ny_years(index), ny_years(w.index)
    out = np.empty(len(index))
    for y in np.unique(years):
        earlier = w.to_numpy()[wy < y]
        out[years == y] = earlier.mean() if len(earlier) else W
    return np.clip(out, 0.0, 1.0)  # a mean of weights can round 1 ulp past 1


def file_hashes() -> dict:
    return {p: hashlib.sha256((REPO_ROOT / p).read_bytes()).hexdigest() for p in HASHED}


def git_state() -> dict:
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain"], cwd=REPO_ROOT, capture_output=True, text=True).stdout
    return {"commit": head, "dirty": bool(dirty.strip())}


# ---------- the run ----------

def prior_trials(root: Path, run: int) -> int:
    """Trials logged by the earlier runs' searches (hard rule 8: they stay counted in the strict DSR)."""
    return sum(len(list((root / f"run{k}").glob("*/returns/*.parquet"))) for k in range(run))


def train(bars, snapshot_id, cfg: Settings, out: Path, costs: StockCosts, log=print, prior_trials: int = 0) -> dict:
    if bars.index[-1] >= pd.Timestamp(f"{cfg.last_year + 1}-01-01", tz="UTC"):
        raise Stop("a bar after the train window's last year was read (stop rule, PLAN section 10)")
    folds = make_folds(bars.index, cfg)
    context = {"strategy": "guard-mix-stocks", "snapshot": snapshot_id, **git_state()}
    search = SearchConfig(n_trials=cfg.n_trials, n_workers=cfg.workers, n_blocks=4, penalty=0.5,
                          periods_per_year=PPY, min_trades=5)
    seeds = {}
    for seed in cfg.seeds:
        t0 = time.time()
        wf = walk_forward_optimize(f"s3_seed{seed}", RULE, SPECS, bars, folds, out,
                                   replace(search, seed=seed), warmup=cfg.warmup, context=context)
        seeds[seed] = wf
        log(f"seed {seed}: {wf['total_trials']} trials in {time.time() - t0:.0f} s")
    final = run_study("s3_final", RULE, SPECS, bars, out, replace(search, seed=cfg.final_seed), context)
    theta = stable_region(final, SPECS)["params"]

    def params_of(wf):
        return [{s.name: row[f"p_{s.name}"] for s in SPECS} for _, row in wf["folds"].iterrows()]

    def clean(p):
        return {"drop": float(p["drop"]), "move": float(p["move"]), "lookback": int(p["lookback"]),
                "band": float(p["band"])}

    fold_params = [clean(p) for p in params_of(seeds[cfg.seeds[0]])]
    wf = seeds[cfg.seeds[0]]
    S = run_s(fold_params, bars, folds, cfg, costs)
    diff = float(np.abs(S["ret"].to_numpy() - wf["oos_returns"].to_numpy()).max())
    if not S["ret"].index.equals(wf["oos_returns"].index) or diff > 1e-9:
        raise Stop(f"Nautilus S differs from the reference walk-forward by {diff:.3g} (stop rule)")
    s = S["ret"]
    first_row = int(folds[0].test[0])
    n_counted = 0

    B1 = span_run(np.full(len(bars) - first_row, W), bars, first_row, costs)  # the level's plain mix
    avg_w = min(1.0, float(S["w"].mean()))
    B2 = span_run(np.full(len(bars) - first_row, avg_w), bars, first_row, costs)
    b2p_shares = b2_prime(S["w"], bars.index[first_row:])
    B2p = span_run(b2p_shares, bars, first_row, costs)
    B4 = span_run(np.full(len(bars) - first_row, 1.0), bars, first_row, costs)  # the market, reported
    # S skips each fold's first test row (walk_forward_optimize: decisions made inside the block); so do the rivals
    B1, B2, B2p, B4 = (frame.loc[s.index] for frame in (B1, B2, B2p, B4))
    b1, b2 = B1["ret"], B2["ret"]
    gates = g123(s, b1, b2)

    # G4
    dd = mc.block_bootstrap_drawdowns(s.to_numpy(), mean_block=cfg.mc_block, n_sims=cfg.mc_sims, seed=0)
    p95 = float(np.percentile(dd, 5))
    gates["G4"] = {"mc_p95_worst_fall": p95, "levels_within": [k for k, v in BUDGETS.items() if abs(p95) <= v]}
    gates["G4"]["budget"] = BUDGETS[LEVEL]
    gates["G4"]["holds"] = g4_holds(p95)
    # G5
    rows = [r for r, _ in S["orders"]]
    shares_o = [x for _, x in S["orders"]]
    buys, whips = T.whipsaw_share(rows, shares_o, bars.index)
    gates["G5"] = {"buybacks": buys, "resold_within_30d": whips,
                   "share": whips / buys if buys else float("nan")}
    gates["G5"]["holds"] = bool(buys and whips / buys <= 0.25)
    # G6: B3 on the stitched path (R0) and the DSR
    path = S["shares"]
    if len(path) != len(bars) - first_row:
        raise Stop("S's share path does not cover its span")
    R0 = span_run(path, bars, first_row, costs)["ret"]
    n_span = len(path)
    offsets = np.arange(cfg.b3_min_offset, n_span - cfg.b3_min_offset)
    draws = np.random.default_rng(0).choice(offsets, size=min(cfg.b3_draws, len(offsets)), replace=False)
    # spawn, not fork: a fork after NautilusTrader has run in this process can deadlock its workers
    jobs = [(path, bars, first_row, costs, int(u)) for u in draws]
    if cfg.workers > 1:
        with ProcessPoolExecutor(cfg.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
            b3 = list(pool.map(_b3_one, jobs))
    else:
        b3 = [_b3_one(job) for job in jobs]
    n_counted += len(b3)
    r0_sharpe = sharpe(R0)
    p = (1 + sum(x >= r0_sharpe for x in b3)) / (len(b3) + 1)
    rep = overfitting_report(wf, out, periods_per_year=PPY)
    pd.DataFrame({"s": s, "b1": b1, "b2": b2}).to_parquet(out / "series.parquet")
    (out / "b3.json").write_text(json.dumps({"offsets": draws.tolist(), "sharpes": b3, "r0": R0.tolist()}))

    # G8: costs doubled
    stressed = costs.stressed(2.0)
    S2 = run_s(fold_params, bars, folds, cfg, stressed)
    B1x2 = span_run(np.full(len(bars) - first_row, W), bars, first_row, stressed)["ret"].loc[s.index]
    B2x2 = span_run(np.full(len(bars) - first_row, avg_w), bars, first_row, stressed)["ret"].loc[s.index]
    n_counted += len(folds) + 2
    g8 = g123(S2["ret"], B1x2, B2x2)
    gates["G8"] = {**g8, "holds": all(g8[g]["holds"] for g in ("G1", "G2", "G3"))}
    # G7
    top = best_years(s)
    g7 = g123(without_years(s, top), without_years(b1, top), without_years(b2, top))
    gates["G7"] = {"years_removed": top, **g7, "holds": all(g7[g]["holds"] for g in ("G1", "G2", "G3"))}
    # plateau
    plateau = {}
    for name in ("drop", "move", "lookback", "band"):
        for k in (0.8, 1.2):
            stepped = []
            for fp in fold_params:
                v = fp[name] * k
                v = int(math.floor(v + 0.5)) if name == "lookback" else min(v, 1.0) if name == "move" else v
                stepped.append({**fp, name: v})
            r = run_s(stepped, bars, folds, cfg, costs)["ret"]
            n_counted += len(folds)
            plateau[f"{name}x{k}"] = sharpe(r)
    s_sharpe = sharpe(s)
    plateau_holds = bool(s_sharpe > 0 and all(v >= 0.7 * s_sharpe for v in plateau.values()))
    # strict DSR: every search trial plus every counted run
    n_search = sum(w["total_trials"] for w in seeds.values()) + len(final) + prior_trials + S2_TRIALS
    trial_sharpes = []
    from lab.search.study import load_trial_returns
    for st_name in wf["studies"]:
        m = load_trial_returns(st_name, out).dropna()
        trial_sharpes += [stats.sharpe(m[c]) for c in m.columns]
    dsr_strict = stats.deflated_sharpe_ratio(s.to_numpy(), trial_sharpes, n_trials=n_search + n_counted)["dsr"]
    gates["G6"] = {"b3_p": p, "r0_sharpe": r0_sharpe, "b3_draws": len(b3),
                   "b3_p50": float(np.median(b3)), "b3_p95": float(np.percentile(b3, 95)),
                   "dsr_strict": float(dsr_strict), "trials_counted": n_search + n_counted,
                   "dsr_report_raw": rep["dsr_raw_count"], "dsr_report_effective": rep["dsr_effective_count"]}
    gates["G6"]["holds"] = bool(p <= 0.05 and dsr_strict >= 0.95)
    # regimes
    reg = T.month_regimes(B1["ret"])
    regimes = {"s": T.regime_shares(s, reg), "b1": T.regime_shares(b1, reg)}
    excess = {k: math.fsum(np.log1p(s[(reg == k).to_numpy()]) - np.log1p(b1[(reg == k).to_numpy()]))
              for k in ("bull", "bear", "sideways")}
    regimes["excess_over_b1"] = excess
    regimes_holds = bool(all(v <= 0.5 for v in regimes["s"].values() if not math.isnan(v))
                         and not any(math.isnan(v) for v in regimes["s"].values()))
    others = {
        "pbo_mean": rep["pbo_mean"], "pbo_holds": bool(rep["pbo_mean"] <= 0.25),
        "plateau": plateau, "plateau_holds": plateau_holds,
        "regimes": regimes, "regimes_holds": regimes_holds,
    }
    verdict_items = {**{g: gates[g]["holds"] for g in ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8")},
                     "PBO": others["pbo_holds"], "plateau": plateau_holds}  # regimes reported (M1 Q4)
    failed = [k for k, v in verdict_items.items() if not v]
    verdict = "CANDIDATE" if not failed else "NOT A CANDIDATE"

    # reported, not gated
    reported = {
        "windows": {name: {"s": T.window_drawdown(s, a, b), "b1": T.window_drawdown(b1, a, b),
                           "b2": T.window_drawdown(b2, a, b)}
                    for name, (a, b) in {**G1_WINDOWS, **REPORTED_WINDOWS}.items()},
        "b2_prime": {"sharpe": sharpe(B2p["ret"]), "cagr": cagr(B2p["ret"])},
        "b4_market": {"sharpe": sharpe(B4["ret"]), "cagr": cagr(B4["ret"]),
                     "max_drawdown": mc.max_drawdown(B4["ret"].to_numpy())},
        "max_drawdown": {"s": mc.max_drawdown(s.to_numpy()), "b1": mc.max_drawdown(b1.to_numpy()),
                         "b2": mc.max_drawdown(b2.to_numpy())},
        "avg_stock_weight": avg_w,
        "time_out_share": float((path < W).mean()),
        "switches_per_year": sum(1 for i in range(1, len(shares_o)) if shares_o[i] != shares_o[i - 1])
        / ((s.index[-1] - s.index[0]).days / 365.25),
    }
    seed_b = cfg.seeds[1] if len(cfg.seeds) > 1 else None
    if seed_b is not None:
        sb = run_s([clean(q) for q in params_of(seeds[seed_b])], bars, folds, cfg, costs)["ret"]
        reported["seed_b"] = {"seed": seed_b, "sharpe": sharpe(sb), "params": [clean(q) for q in
                                                                            params_of(seeds[seed_b])]}
    # deep crashes, theta_final in-sample over the deep years
    deep = NP.run(RULE, theta, bars, costs)["ret"].iloc[1:]
    hold = NP.run(T.run_shares, np.full(len(bars), W), bars, costs)["ret"].iloc[1:]
    reported["deep_in_sample"] = {name: {"theta_final": T.window_drawdown(deep, a, b),
                                         "b1": T.window_drawdown(hold, a, b)}
                                  for name, (a, b) in DEEP_WINDOWS.items()}
    # after tax (R0's stitched path and buy-and-hold over the span)
    R0full, r0_rows, r0_shares = span_run(path, bars, first_row, costs, orders=True)
    B1full = span_run(np.full(len(path), W), bars, first_row, costs)
    prices = bars[("MKT", "close")].to_numpy()[first_row + 1:]
    def taxed(frame, order_rows, order_shares):
        values = 10_000.0 * np.cumprod(1.0 + frame["ret"].to_numpy())
        # after_tax divides by values[0]; the book started at 10,000 one row earlier
        return T.after_tax(prices, order_rows, order_shares, frame["w_MKT"].to_numpy(), values, frame.index) \
            * values[0] / 10_000.0
    reported["after_tax_end_over_start"] = {
        "r0": taxed(R0full, list(r0_rows), list(r0_shares)),
        "b1": taxed(B1full, [-1], [W]),
        "pre_tax_r0": float(np.prod(1 + R0full["ret"])), "pre_tax_b1": float(np.prod(1 + B1full["ret"])),
        "note": "placeholder rates 37% / 20%; R0 is S's stitched path run as one book",
    }
    return {
        "verdict": verdict, "failed": failed, "gates": gates, "standing": others, "reported": reported,
        "span": [str(s.index[0]), str(s.index[-1])], "rows": len(s),
        "theta_final": clean(theta), "fold_params": fold_params,
        "folds": [{"test_start": str(bars.index[f.test[0]].date()), "test_end": str(bars.index[f.test[-1]].date()),
                   "train_rows": len(f.train)} for f in folds],
        "report": {k: (float(v) if isinstance(v, (int, float, np.floating)) else v) for k, v in rep.items()},
        "counts": {"search_trials": n_search, "counted_runs": n_counted, "prior_run_trials": prior_trials,
                   "s2_trials": S2_TRIALS},
    }


def validate(bars, theta, costs, warmup: int, first_day="2015-01-01") -> dict:
    """PLAN section 9: theta_final over the validate years, once, beside B1 (the plain 60/40) and B2 (a plain mix at
    theta's own average stock share over these years). Holds if (a) its yearly return is at most 1 point below B1's,
    (b) its Sharpe is at least B1's and (c) its worst fall is no deeper than B1's."""
    first = int(np.searchsorted(bars.index, pd.Timestamp(first_day, tz="UTC")))
    sub = bars.iloc[max(0, first - warmup):]
    res = NP.run(RULE, theta, sub, costs)
    keep = res.index >= bars.index[first]
    s = res["ret"][keep]
    n = len(bars) - first + 1
    b1 = span_run(np.full(n, W), bars, first - 1, costs)["ret"]
    b2 = span_run(np.full(n, min(1.0, float(res["w_MKT"][keep].mean()))), bars, first - 1, costs)["ret"]
    out = {"theta_final": theta, "sharpe": {"s": sharpe(s), "b1": sharpe(b1), "b2": sharpe(b2)},
           "cagr": {"s": cagr(s), "b1": cagr(b1)},
           "max_drawdown": {"s": mc.max_drawdown(s.to_numpy()), "b1": mc.max_drawdown(b1.to_numpy())},
           "windows": {name: {"s": T.window_drawdown(s, a, b), "b1": T.window_drawdown(b1, a, b)}
                       for name, (a, b) in VALIDATE_WINDOWS.items()},
           "span": [str(s.index[0]), str(s.index[-1])]}
    checks = {"a_return": bool(out["cagr"]["s"] >= out["cagr"]["b1"] - 0.01),
              "b_sharpe": bool(out["sharpe"]["s"] >= out["sharpe"]["b1"]),
              "c_worst_fall": bool(out["max_drawdown"]["s"] >= out["max_drawdown"]["b1"])}
    out["checks"] = checks
    out["holds"] = all(checks.values())
    out["verdict"] = "CANDIDATE" if out["holds"] else "NOT A CANDIDATE"
    return out


def _json(obj):
    if isinstance(obj, dict):
        return {str(k): _json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        return None if not math.isfinite(float(obj)) else float(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    return obj


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true", help="synthetic dry run (tests)")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--run", type=int, default=0, help="run number; run k >= 1 needs run k-1's crash or stop in "
                    "the RUNLOG and its PLAN.md amendment (M3 for run 1)")
    args = ap.parse_args(argv)
    if args.fast and not args.out_dir:
        print("a --fast dry run needs --out-dir outside the repo", file=sys.stderr)
        return 2
    if args.fast and Path(args.out_dir).resolve().is_relative_to(REPO_ROOT):
        print("a dry run never writes into the repo", file=sys.stderr)
        return 2
    cfg = FAST if args.fast else Settings()
    if args.run < 0 or (args.run and args.validate):
        print("--run must be >= 0, and not with --validate", file=sys.stderr)
        return 2
    run_name = f"run{args.run}"
    out = Path(args.out_dir) if args.out_dir else DEFAULT_OUT / ("validate" if args.validate else run_name)
    runlog = HERE / "RUNLOG.jsonl"
    record_dir = out if args.fast else HERE
    costs = StockCosts.from_yaml()
    if not args.fast:
        state = git_state()
        if state["dirty"]:
            print("the git tree is dirty: commit first (hard rule 7)", file=sys.stderr)
            return 2
        done = runlog.read_text().splitlines() if runlog.exists() else []
        kind = "validate" if args.validate else run_name
        events = [json.loads(line) for line in done]
        if any(e.get("event") == f"{kind}_start" for e in events):
            print(f"{kind} already started once (RUNLOG): it runs once", file=sys.stderr)
            return 2
        if args.run:
            starts = [i for i, e in enumerate(events) if e.get("event") == f"run{args.run - 1}_start"]
            ended = starts and any(e.get("event") in ("crash", "stop") for e in events[starts[-1] + 1 :])
            row = f"**M{args.run + 2} " in (HERE / "PLAN.md").read_text()
            if not (ended and row):
                print(f"run {args.run} needs run {args.run - 1}'s crash or stop in the RUNLOG and amendment "
                      f"M{args.run + 2} in PLAN.md", file=sys.stderr)
                return 2
        if args.validate and not (HERE / "summary.json").exists():
            print("the validate look needs run 0's summary.json first", file=sys.stderr)
            return 2
        with runlog.open("a") as fh:
            fh.write(json.dumps({"event": f"{kind}_start", "at": datetime.now(UTC).isoformat(), **state,
                                 "hashes": file_hashes()}) + "\n")
    hashes = file_hashes()
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    try:
        if args.validate:
            summary = json.loads((record_dir / "summary.json").read_text())
            if summary.get("verdict") != "CANDIDATE":
                print("the validate look is only for a CANDIDATE (PLAN section 9)", file=sys.stderr)
                return 2
            bars, snap = (synthetic_panel(end="2004-12-31"), "synthetic") if args.fast else real_panel("2019-12-31")
            result = {"validate": validate(bars, summary["theta_final"], costs, cfg.warmup,
                                           "2000-01-01" if args.fast else "2015-01-01"), "snapshot": snap}
            name = "validate.json"
        else:
            bars, snap = (synthetic_panel(), "synthetic") if args.fast else real_panel("2014-12-31")
            result = train(bars, snap, cfg, out, costs, prior_trials=prior_trials(out.parent, args.run)
                           if not args.fast else 0)
            result["snapshot"] = snap
            result["settings"] = asdict(cfg)
            name = "summary.json"
        if file_hashes() != hashes:
            raise Stop("a hashed file changed during the run (stop rule)")
    except Stop as exc:
        if not args.fast:
            with runlog.open("a") as fh:
                fh.write(json.dumps({"event": "stop", "at": datetime.now(UTC).isoformat(), "why": str(exc)}) + "\n")
        print(f"STOP: {exc}", file=sys.stderr)
        return 3
    result.update({"hashes": hashes, "seconds": round(time.time() - t0, 1), **git_state()})
    (record_dir / name).write_text(json.dumps(_json(result), indent=2, sort_keys=True) + "\n")
    if not args.fast:
        with runlog.open("a") as fh:
            fh.write(json.dumps({"event": name.split(".")[0] + "_done", "at": datetime.now(UTC).isoformat(),
                                 "verdict": result.get("verdict", result.get("validate", {}).get("verdict"))})
                     + "\n")
    print(json.dumps({"verdict": result.get("verdict", result.get("validate", {}).get("verdict")),
                      "failed": result.get("failed")}))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
