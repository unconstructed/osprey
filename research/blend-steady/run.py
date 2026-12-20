"""blend-steady run 0 (research/blend-steady/PLAN.md). Train window only.

    .venv/bin/python research/blend-steady/run.py                  # the real run (once)
    .venv/bin/python research/blend-steady/run.py --synthetic 7 --out-dir /tmp/x   # a dry run on synthetic bars
    .venv/bin/python research/blend-steady/run.py --time           # A1: the projection, nothing written

Every counted number runs on NautilusTrader (``nautilus_portfolio.run``); the reference engine reruns S, X and the
parts for the parity check (stop rule 5).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from lab.data.panel import load_panel  # noqa: E402
from lab.data.synthetic import synthetic_market  # noqa: E402
from lab.runner import blend as B  # noqa: E402
from lab.runner import nautilus_portfolio as NP  # noqa: E402
from lab.runner import portfolio as pf  # noqa: E402
from lab.runner import steady as sd  # noqa: E402
from lab.runner.reference import Costs  # noqa: E402
from lab.search.objective import evaluate_params  # noqa: E402
from lab.search.space import Param  # noqa: E402
from lab.search.stability import stable_region  # noqa: E402
from lab.validation import montecarlo as mc  # noqa: E402
from lab.validation import stats  # noqa: E402
from lab.validation.splits import walk_forward  # noqa: E402

STUDY = "blend-steady"
DEFAULT_OUT = REPO / "results" / STUDY
RUNLOG = HERE / "RUNLOG.jsonl"
TRAIN_LAST_CLOSE = pd.Timestamp("2023-01-01", tz="UTC")
TRAIN_ROWS = 2190
KEPT_ROWS = 1820
PANEL_SHA256 = "355aabe22c8a9a8173db6bd954cb7a8c43dd65b2211c04bfe21f509a4572ebc6"  # trend-steady section 3
PRIOR_TRIALS = 9683  # amendment P1
SPEC = [Param("tau", "cat", choices=B.TAUS)]
STABLE_K = 3  # amendment R2
N_BLOCKS, PENALTY, MIN_TRADES = 4, 0.5, 5  # lab/search SearchConfig defaults
BOOT_N, BOOT_BLOCK, MC_SIMS, MC_BLOCK = 10_000, 20, 1000, 20
GUARD = 52  # E1: shifts u = GUARD + 1 .. W - 1
CPU_LIMIT_MIN = 120
FROZEN = ["lab/runner/blend.py", "lab/runner/portfolio.py", "lab/runner/nautilus_portfolio.py",
          "lab/runner/steady.py", "lab/search/objective.py", "lab/search/stability.py",
          "lab/validation/stats.py", "lab/validation/montecarlo.py", "config/costs.yaml",
          "config/risk_levels.yaml", "config/splits.yaml", "research/blend-steady/PLAN.md",
          "research/blend-steady/run.py"]


class Stop(RuntimeError):
    """A stop rule fired: nothing is reported."""


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def frozen_hashes() -> dict:
    return {p: sha(REPO / p) for p in FROZEN}


def git_state() -> dict:
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain"], cwd=REPO, capture_output=True, text=True).stdout
    return {"commit": head, "dirty": bool(dirty.strip())}


def sharpe(r) -> float:
    return float(stats.annualized_sharpe(np.asarray(r, dtype=float)))


# ------------------------------------------------------------------------------------------------ data


def real_panel() -> pd.DataFrame:
    p = load_panel("KRAKEN", "1d", last_close=TRAIN_LAST_CLOSE)
    if p.index[-1] > TRAIN_LAST_CLOSE:
        raise Stop("stop rule 3: a close after 2023-01-01 was returned")
    if len(p) != TRAIN_ROWS or sd.panel_hash(p) != PANEL_SHA256:
        raise Stop(f"stop rule 2: the Kraken train panel is not section 3's ({len(p)} rows, {sd.panel_hash(p)})")
    return p


def synthetic_panel(seed: int) -> pd.DataFrame:
    m = synthetic_market(TRAIN_ROWS, seed=seed, start="2017-01-02")
    return pf.make_panel(m, snapshot_id=f"synthetic-{seed}")


# ------------------------------------------------------------------------------------------------ engines


class Engines:
    def __init__(self, limits: dict, costs: Costs):
        self.limits, self.costs, self.runs = limits, costs, 0

    def blend(self, params, bars, costs=None, crowd=None, ref=False):
        self.runs += 1
        c = costs or self.costs
        if ref:
            return B.blend_backtest(params, bars, c, limits=self.limits, crowd=crowd)
        return NP.run(B.blend_backtest, params, bars, c, limits=self.limits, crowd=crowd)

    def orders(self, bars, orders, ref=False):
        self.runs += 1
        if ref:
            return B.run_targets(bars, orders, self.limits, self.costs)
        return NP.run(B.run_targets, bars, orders, self.limits, self.costs)

    def rebalance(self, params, bars):
        self.runs += 1
        return NP.run(pf.rebalance, params, bars, self.costs)

    def fn(self, params, bars):  # BacktestFn for the objective
        return self.blend(params, bars)


def bare(df):
    out = df.copy()
    out.attrs = {}
    return out


def kept(res: pd.DataFrame, t0) -> pd.Series:
    out = res["ret"].loc[t0:].iloc[1:].copy()
    out.attrs = {}
    return out


# ------------------------------------------------------------------------------------------------ the search


def search(eng: Engines, bars: pd.DataFrame, name: str, variant: str, out: Path) -> dict:
    """Every tau on the train slice (section 5), scored by the lab's objective; the choice by stable_region."""
    rows, rets = [], {}
    for i, tau in enumerate(B.TAUS):
        params = {"tau": tau, "variant": variant}
        try:
            r = evaluate_params(eng.fn, params, bars, N_BLOCKS, PENALTY, 365, MIN_TRADES)
            rows.append({"number": i, "state": "COMPLETE", "value": r["score"], "params_tau": tau,
                         "sharpe": r["sharpe"], "n_trades": r["n_trades"], "error": ""})
            rets[f"t{i}"] = r["returns"]
        except Exception as exc:  # stop rule 4: logged, the search goes on
            rows.append({"number": i, "state": "FAIL", "value": math.nan, "params_tau": tau,
                         "sharpe": math.nan, "n_trades": 0, "error": repr(exc)})
    trials = pd.DataFrame(rows)
    out.mkdir(parents=True, exist_ok=True)
    trials.to_csv(out / f"{name}.trials.csv", index=False)
    matrix = pd.DataFrame(rets)
    matrix.to_parquet(out / f"{name}.returns.parquet")
    chosen = stable_region(trials, SPEC, k=STABLE_K)
    m = matrix.dropna().to_numpy()
    pbo = stats.probability_of_backtest_overfitting(m, n_blocks=10)["pbo"] if m.shape[1] >= 2 else math.nan
    return {"tau": float(chosen["params"]["tau"]), "trials": trials, "pbo": float(pbo),
            "trial_sharpes": [float(stats.sharpe(matrix[c].dropna())) for c in matrix.columns],
            "n": len(trials), "failed": int((trials["state"] != "COMPLETE").sum())}


def walk(eng: Engines, panel: pd.DataFrame, folds, variant: str, out: Path, fixed: float | None = None) -> dict:
    """The walk-forward of section 6: fold 0 at FOLD0_TAU, folds 1-4 searched; each test run from row 0."""
    taus, parts, studies, runs = [], [], [], []
    for i, f in enumerate(folds):
        if fixed is not None:
            tau = fixed
        elif i == 0:
            tau = B.FOLD0_TAU
        else:
            st = search(eng, panel.iloc[f.train], f"{variant}_wf{i:02d}", variant, out)
            studies.append(st)
            tau = st["tau"]
        taus.append(tau)
        res = eng.blend({"tau": tau, "variant": variant}, panel.iloc[: f.test[-1] + 1])
        runs.append(res)
        parts.append(kept(res, panel.index[f.test[0]]))
    final = None
    if fixed is None:
        final = search(eng, panel, f"{variant}_final", variant, out)
        studies.append(final)
    return {"returns": pd.concat(parts), "taus": taus, "studies": studies, "runs": runs,
            "final_tau": None if final is None else final["tau"]}


def stitched(eng: Engines, panel, folds, taus, variant="blend", costs=None, ref=False) -> pd.Series:
    parts = []
    for f, tau in zip(folds, taus, strict=True):
        res = eng.blend({"tau": tau, "variant": variant}, panel.iloc[: f.test[-1] + 1], costs=costs, ref=ref)
        parts.append(kept(res, panel.index[f.test[0]]))
    return pd.concat(parts)


def benchmark(eng: Engines, panel, folds, params) -> pd.Series:
    parts = []
    for f in folds:
        piece = panel.iloc[f.test[0] - 1 : f.test[-1] + 1]
        parts.append(kept(eng.rebalance(params, piece), panel.index[f.test[0]]))
    return pd.concat(parts)


# ------------------------------------------------------------------------------------------------ E1


def span_orders(panel, folds, taus) -> dict:
    """R_0's Monday orders over the whole span: each Monday takes its own fold's tau; rows before fold 0's t0
    take fold 0's."""
    out = {}
    bounds = [(f.test[0], f.test[-1]) for f in folds]
    per = [B.monday_targets(panel, tau) for tau in taus]
    for row, o in per[0].items():
        out[row] = o
    for (lo, hi), orders in zip(bounds, per, strict=True):
        for row, o in orders.items():
            if lo <= row <= hi:
                out[row] = o
    return out


def e1(eng: Engines, panel, folds, taus) -> dict:
    t0, last = folds[0].test[0], folds[-1].test[-1]
    base = span_orders(panel, folds, taus)
    mondays = sorted(r for r in base if t0 <= r < last)
    w = len(mondays)
    r0_res = eng.orders(panel, base)
    r0 = kept(r0_res, panel.index[t0])
    shifts = []
    for u in range(GUARD + 1, w):
        res = eng.orders(panel, B.rotate(base, t0, last, u))
        if not np.array_equal(res[["w_BTC", "w_ETH"]].to_numpy()[: t0 + 1], r0_res[["w_BTC", "w_ETH"]].to_numpy()[: t0 + 1]):
            raise Stop("stop rule 6: a shift does not hold R_0's book at t0")
        shifts.append(sharpe(kept(res, panel.index[t0])))
    s0 = sharpe(r0)
    above = int(np.sum(np.asarray(shifts) >= s0))
    p = (1 + above) / (len(shifts) + 1)
    return {"W": w, "n_shifts": len(shifts), "sharpe_r0": s0, "rank_p": p, "holds": bool(p <= 0.05),
            "shift_p5_p50_p95": [float(x) for x in np.percentile(shifts, [5, 50, 95])]}


# ------------------------------------------------------------------------------------------------ the run


def matched_exposure(eng: Engines, panel, folds, s_runs) -> pd.Series:
    """X: BTC and ETH at S's average weights over the kept rows, on S's band (0.05, weekly) with the limits."""
    ws = pd.concat([bare(r.loc[panel.index[f.test[0]]:].iloc[1:][["w_BTC", "w_ETH"]]) for r, f in zip(s_runs, folds, strict=True)])
    wb, we = float(ws["w_BTC"].mean()), float(ws["w_ETH"].mean())
    params = {"w_btc": wb, "w_eth": we, "band": B.BAND, "every": 7,
              "min_cash": eng.limits["min_cash"], "max_coin": eng.limits["max_coin"]}
    parts = []
    for f in folds:
        piece = panel.iloc[f.test[0] - 1 : f.test[-1] + 1]
        parts.append(kept(eng.rebalance(params, piece), panel.index[f.test[0]]))
    return pd.concat(parts), (wb, we)


def gates_and_verdict(n: dict) -> dict:
    g = {
        "G1": n["sharpe_s"] >= 1.0,
        "G2": n["sharpe_2x"] > 0.5,
        "G3": n["dsr_strict"] >= 0.95,
        "G4": n["pbo_mean"] <= 0.25,
        "G5": all(x >= 0.7 * n["sharpe_s"] for x in n["plateau"]) and n["sharpe_s"] > 0,
        "G6": n["mc_dd_p5"] >= -n["budget"],
        "G7": n["sharpe_s"] > n["sharpe_b1"] and n["sharpe_s"] > n["sharpe_b2"],
        "G8": bool(n["g8_pass"]),
    }
    e = {
        "E1": n["e1"]["holds"],
        "E2": n["e2"]["holds"],
        "E3": all(n["sharpe_s"] > n[k] for k in ("sharpe_p1", "sharpe_p2", "sharpe_p3", "sharpe_x")),
        "E4": all(a > b for a, b in n["e4"].values()),
    }
    for k, v in list(g.items()):
        if isinstance(v, float) and math.isnan(v):
            g[k] = None
    if not (e["E1"] and e["E2"]):
        verdict = "NO EDGE"
    elif all(v is True for v in g.values()) and all(e.values()):
        verdict = "CANDIDATE FOR AUDIT"
    else:
        verdict = "NOT A CANDIDATE"
    failed = [k for k, v in {**g, **e}.items() if v is not True]
    return {"gates": g, "criteria": e, "verdict": verdict, "failed": failed}


def run(panel: pd.DataFrame, out: Path, limits: dict, costs: Costs, crowd: np.ndarray | None) -> dict:
    eng = Engines(limits, costs)
    folds = walk_forward(len(panel), train_size=365, test_size=365, expanding=True)
    if len(folds) != 5:
        raise Stop(f"expected 5 folds, got {len(folds)}")
    t0 = panel.index[folds[0].test[0]]
    wf = walk(eng, panel, folds, "blend", out / "studies")
    S = wf["returns"]
    if len(S) != KEPT_ROWS:
        raise Stop(f"S has {len(S)} kept rows, not {KEPT_ROWS}")
    # stop rule 5: S reproduced, and the two engines agree
    again = stitched(eng, panel, folds, wf["taus"])
    if not again.equals(S):
        raise Stop("stop rule 5: S does not reproduce bit for bit")
    ref = stitched(eng, panel, folds, wf["taus"], ref=True)
    parity = float(np.max(np.abs(ref.to_numpy() - S.to_numpy())))
    if parity > 1e-9:
        raise Stop(f"stop rule 5: Nautilus and the reference differ by {parity:.3g} on S")
    s2x = stitched(eng, panel, folds, wf["taus"], costs=costs.stressed(2.0))
    plateau = [sharpe(stitched(eng, panel, folds, [t * k for t in wf["taus"]])) for k in (0.8, 1.2)]
    X, xw = matched_exposure(eng, panel, folds, wf["runs"])
    p1 = walk(eng, panel, folds, "trend", out / "studies", fixed=1.0)["returns"]
    p2 = walk(eng, panel, folds, "tilt", out / "studies", fixed=1.0)["returns"]
    p3w = walk(eng, panel, folds, "vol", out / "studies")
    p3 = p3w["returns"]
    b1 = benchmark(eng, panel, folds, {"w_btc": 1.0, "w_eth": 0.0, "band": 1.0, "every": 1})
    b2 = benchmark(eng, panel, folds, {"w_btc": 0.5, "w_eth": 0.0, "band": 0.0, "every": 30})
    for name, ser in {"X": X, "P1": p1, "P2": p2, "P3": p3, "B1": b1, "B2": b2, "S2x": s2x}.items():
        if not ser.index.equals(S.index):
            raise Stop(f"{name} is not on S's kept rows")
    e1r = e1(eng, panel, folds, wf["taus"])
    e2r = sd.paired_bootstrap(S, X, n_resamples=BOOT_N, mean_block=BOOT_BLOCK, seed=0)
    years = (S.index - pd.Timedelta(days=1)).year
    e4 = {}
    for y in sorted(set(years)):
        keep = years != y
        e4[int(y)] = (sharpe(S[keep]), sharpe(X[keep]))
    table = sd.regime_table(panel[("BTC", "close")], S.index)
    g8 = sd.regime_split(S, table)
    studies = wf["studies"]
    own = sum(s["n"] for s in studies)
    trial_sharpes = [x for s in studies for x in s["trial_sharpes"]]
    own_strict = own + 2 * 5 + 1 + sum(s["n"] for s in p3w["studies"]) + 2 + 1  # + plateau, 2x, parts, C1
    strict = own_strict + PRIOR_TRIALS
    dsr_strict = stats.deflated_sharpe_ratio(S.to_numpy(), trial_sharpes, n_trials=strict)["dsr"]
    dsr_own = stats.deflated_sharpe_ratio(S.to_numpy(), trial_sharpes, n_trials=own)["dsr"]
    dd = mc.block_bootstrap_drawdowns(S.to_numpy(), n_sims=MC_SIMS, mean_block=MC_BLOCK)
    c1 = None
    if crowd is not None:
        late = folds[3:]
        base = stitched(eng, panel, late, wf["taus"][3:])
        parts = []
        for f, tau in zip(late, wf["taus"][3:], strict=True):
            res = eng.blend({"tau": tau}, panel.iloc[: f.test[-1] + 1], crowd=crowd[: f.test[-1] + 1])
            parts.append(kept(res, panel.index[f.test[0]]))
        withc = pd.concat(parts)
        c1 = {"sharpe_without": sharpe(base), "sharpe_with": sharpe(withc),
              "helped": bool(sharpe(withc) > sharpe(base)),
              "crowded_mondays": int(crowd[[r for r in range(len(panel)) if panel.index[r].day_of_week == 0]].sum())}
    n = {
        "sharpe_s": sharpe(S), "sharpe_2x": sharpe(s2x), "plateau": plateau,
        "dsr_strict": float(dsr_strict), "dsr_own_count": float(dsr_own),
        "pbo_mean": float(np.nanmean([s["pbo"] for s in studies])) if studies else math.nan,
        "mc_dd_p5": float(np.percentile(dd, 5)), "budget": limits["max_drawdown_budget"],
        "sharpe_b1": sharpe(b1), "sharpe_b2": sharpe(b2), "sharpe_x": sharpe(X),
        "sharpe_p1": sharpe(p1), "sharpe_p2": sharpe(p2), "sharpe_p3": sharpe(p3),
        "g8_pass": g8["pass"], "e1": e1r, "e2": {"d": e2r["d"], "p": e2r["p"], "holds": e2r["holds"]}, "e4": e4,
    }
    decision = gates_and_verdict(n)

    def desc(r: pd.Series) -> dict:
        return {"total_return": float(np.prod(1 + r) - 1), "max_drawdown": float(mc.max_drawdown(r.to_numpy())),
                "sharpe": sharpe(r)}

    corr = pd.DataFrame({"P1": p1, "P2": p2, "P3": p3}).corr().round(3).to_dict()
    s_runs = pd.concat([bare(r.loc[panel.index[f.test[0]]:].iloc[1:]) for r, f in zip(wf["runs"], folds, strict=True)])
    summary = {
        "verdict": decision["verdict"], "failed": decision["failed"], "gates": decision["gates"],
        "criteria": decision["criteria"], "numbers": n, "taus": wf["taus"], "final_tau": wf["final_tau"],
        "trials": {"own_search": own, "own_strict": own_strict, "prior": PRIOR_TRIALS, "strict": strict,
                   "failed": sum(s["failed"] for s in studies)},
        "x_weights": xw, "parity_max_abs": parity, "c1": c1, "g8": {k: g8[k] for k in ("share", "total", "pass")},
        "describe": {k: desc(v) for k, v in {"S": S, "S2x": s2x, "X": X, "P1": p1, "P2": p2, "P3": p3,
                                             "B1": b1, "B2": b2}.items()},
        "s_orders_a_year": float(s_runs["turnover"].gt(0).sum() / 5), "s_cost_paid_share": float(s_runs["cost"].sum()),
        "parts_corr": corr, "engine_runs": eng.runs, "t0": str(t0),
    }
    pd.DataFrame({"S": S, "S2x": s2x, "X": X, "P1": p1, "P2": p2, "P3": p3, "B1": b1, "B2": b2}).to_parquet(out / "oos.parquet")
    return summary


def runlog(event: dict, real: bool) -> None:
    if real:
        with RUNLOG.open("a") as fh:
            fh.write(json.dumps(event, default=str) + "\n")


def load_crowd(panel: pd.DataFrame) -> np.ndarray | None:
    """C1's flags per coin from the stored Binance funding (7-day mean known before each close); None if the
    positioning store is missing (C1 is then MISSING)."""
    from lab.data.external import load_positioning

    cols = []
    for sym in ("BTCUSDT", "ETHUSDT"):
        try:
            pos = load_positioning(sym, "1d", end=TRAIN_LAST_CLOSE, catalog_dir=REPO / "data_pos" / "catalog").reindex(panel.index)
        except Exception:
            return None
        col = "funding_mean_7d" if "funding_mean_7d" in pos else None
        if col is None:
            return None
        vals = pos[col].to_numpy(dtype=float)
        cols.append(B.crowd_flags(vals, np.isfinite(vals), panel.index))
    return np.column_stack(cols)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", type=int, default=None, help="dry run on synthetic bars with this seed")
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--time", action="store_true", help="A1: time the run on synthetic bars, write nothing")
    a = ap.parse_args(argv)
    real = a.synthetic is None and not a.time
    limits = pf.risk_limits("steady")
    costs = Costs.from_yaml()
    if a.time:
        panel = synthetic_panel(1)
        t = time.process_time()
        Engines(limits, costs).blend({"tau": 0.5}, panel)
        per = time.process_time() - t
        est_runs = 25 + 5 + 3 + 10 + 1 + 3 + 25 + 10 + 260 + 10 + 2
        print(json.dumps({"seconds_per_nautilus_run": per, "runs": est_runs, "cpu_minutes": per * est_runs / 60}))
        return 0
    out = a.out_dir or DEFAULT_OUT
    if real:
        if a.out_dir is not None and a.out_dir.resolve() != DEFAULT_OUT.resolve():
            print("a real run writes only to results/blend-steady", file=sys.stderr)
            return 2
        gs = git_state()
        if gs["dirty"]:
            print("the git tree is dirty (stop rule 1)", file=sys.stderr)
            return 2
        if RUNLOG.exists() and '"run": 0' in RUNLOG.read_text():
            print("real run 0 already recorded in RUNLOG.jsonl (stop rule 9)", file=sys.stderr)
            return 2
    else:
        if out.resolve().is_relative_to(REPO.resolve()):
            print("a dry run never writes into the repo", file=sys.stderr)
            return 2
        gs = {"commit": "dry", "dirty": None}
    run_dir = out / "run0"
    if run_dir.exists():
        print(f"{run_dir} exists: run 0 runs once", file=sys.stderr)
        return 2
    run_dir.mkdir(parents=True)
    hashes = frozen_hashes()
    start = {"run": 0, "real": real, "git": gs, "hashes": hashes, "limits": limits,
             "started": pd.Timestamp.now(tz="UTC").isoformat(), "synthetic_seed": a.synthetic}
    (run_dir / "start.json").write_text(json.dumps(start, indent=2, default=str))
    runlog({"event": "start", "run": 0, "commit": gs["commit"], "time": start["started"]}, real)
    try:
        panel = real_panel() if real else synthetic_panel(a.synthetic)
        crowd = load_crowd(panel) if real else None
        summary = run(panel, run_dir, limits, costs, crowd)
        if frozen_hashes() != hashes:
            raise Stop("stop rule 8: a hashed file changed during the run")
        summary["snapshot_id"] = panel.attrs.get("snapshot_id")
        (run_dir / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
        runlog({"event": "end", "run": 0, "verdict": summary["verdict"]}, real)
        print(f"blend-steady run 0: {summary['verdict']} (failed: {', '.join(summary['failed']) or 'none'})")
        return 0
    except Stop as exc:
        (run_dir / "summary.json").write_text(json.dumps({"stopped": str(exc)}, indent=2))
        runlog({"event": "stop", "run": 0, "reason": str(exc)}, real)
        print(f"stopped: {exc}", file=sys.stderr)
        return 3
    except Exception as exc:  # a crash is recorded, then raised
        (run_dir / "summary.json").write_text(json.dumps({"crashed": repr(exc)}, indent=2))
        runlog({"event": "crash", "run": 0, "error": repr(exc)}, real)
        raise


if __name__ == "__main__":
    sys.exit(main())
