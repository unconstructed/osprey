"""factor-blend-stocks run 0 (research/factor-blend-stocks/PLAN.md, amendments M1 and R1). Reads no row after 2014.

    .venv/bin/python research/factor-blend-stocks/run.py                  # the real run (once)
    .venv/bin/python research/factor-blend-stocks/run.py --synthetic 7 --out-dir /tmp/x   # a dry run, synthetic data
    .venv/bin/python research/factor-blend-stocks/run.py --time           # A1: the projection, nothing written

Every run is on NautilusTrader (``nautilus_portfolio.run``); the reference engine (``plainmix``) reruns it and must
agree to 1e-9 (stop rule 5).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if str(REPO) not in sys.path:  # pragma: no cover - the tests import with the repo on the path
    sys.path.insert(0, str(REPO))

from lab.costs.stocks import StockCosts  # noqa: E402
from lab.data import factors, stocks  # noqa: E402
from lab.runner import nautilus_portfolio as NP  # noqa: E402
from lab.runner import plainmix as P  # noqa: E402
from lab.runner import portfolio as PF  # noqa: E402
from lab.validation import montecarlo as mc  # noqa: E402
from lab.validation import stats  # noqa: E402

STUDY = "factor-blend-stocks"
DEFAULT_OUT = REPO / "results" / STUDY
RUNLOG = HERE / "RUNLOG.jsonl"
PLAN = HERE / "PLAN.md"
NY = "America/New_York"
END_DAY = pd.Timestamp("2014-12-31")  # run 0 reads no row after it (stop rule 3)
US_FIRST = pd.Timestamp("1976-01-01")
SPANS = {"us": (pd.Timestamp("1993-01-01"), END_DAY), "deep": (US_FIRST, pd.Timestamp("1992-12-31"))}
FEES = {  # yearly costs inside each sleeve (section 4); an anti sleeve pays its mirror's
    "us": {"mkt": 0.0005, "val": 0.0025, "pro": 0.0025, "mom": 0.0055},
    "dev": {"mkt": 0.0005, "val": 0.0045, "pro": 0.0045, "mom": 0.0090},
}
SLEEVES = ("mkt", "val", "mom", "pro", "val_lo", "mom_lo", "pro_lo")
NAMES = {"mkt": "MKT", "val": "VAL", "mom": "MOM", "pro": "PRO", "val_lo": "VAL-LO", "mom_lo": "MOM-LO",
         "pro_lo": "PRO-LO", "rf": "TBILL"}
THIRD = 1.0 / 3.0
MIXES = {  # run -> targets (section 5); every run is plain_mix with the 5-point band
    "F": {"VAL": THIRD, "MOM": THIRD, "PRO": THIRD},
    "M": {"MKT": 1.0},
    "V": {"VAL": 1.0},
    "Mo": {"MOM": 1.0},
    "P": {"PRO": 1.0},
    "A": {"VAL-LO": THIRD, "MOM-LO": THIRD, "PRO-LO": THIRD},
}
MIX_6040 = {"F": {"VAL": 0.2, "MOM": 0.2, "PRO": 0.2, "TBILL": 0.4}, "M": {"MKT": 0.6, "TBILL": 0.4}}
BAND = 0.05
N_BOOT, BLOCK, SEED = 10_000, 63, 0
P_MAX, DSR_MIN = 0.05, 0.95
N_TRIALS = 12  # section 8
PRIOR_TRIALS: int | None = 19_722  # amendment P1
A1_CPU_MIN: float | None = 0.25  # amendment A1
CPU_LIMIT_MIN = 60  # stop rule 7
TOL = 1e-9  # stop rule 5
FROZEN = ["lab/data/factors.py", "lab/runner/plainmix.py", "lab/runner/portfolio.py",
          "lab/runner/nautilus_portfolio.py", "lab/costs/stocks.py", "lab/validation/stats.py",
          "lab/validation/montecarlo.py", "config/costs_stocks.yaml", "config/splits_stocks.yaml",
          "research/factor-blend-stocks/PLAN.md", "research/factor-blend-stocks/run.py"]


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


# ------------------------------------------------------------------------------------------------ data


def ny_dates(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """The New York trading date of each close."""
    return pd.DatetimeIndex(index).tz_convert(NY).tz_localize(None).normalize()


def check_table(table: pd.DataFrame, market: str) -> pd.DataFrame:
    """Stop rule 3 and the pinned columns, on a table indexed by trading date."""
    if tuple(table.columns) != factors.TABLE_COLUMNS:
        raise Stop(f"stop rule 4: {market} has columns {tuple(table.columns)}")
    if len(table) and table.index[-1] > END_DAY:
        raise Stop(f"stop rule 3: a {market} row after {END_DAY.date()} ({table.index[-1].date()})")
    if market == "us" and len(table) and table.index[0] < US_FIRST:
        raise Stop(f"stop rule 3: a US row before {US_FIRST.date()} ({table.index[0].date()})")
    return table


def real_tables(catalog_dir: Path = factors.DEFAULT_CATALOG) -> tuple[dict, dict]:
    """Each market's stored table through 2014 (trading dates as index), and the snapshot (hashes checked)."""
    end = stocks.close_times(pd.DatetimeIndex([END_DAY]))[0]
    try:
        snap = factors.factor_snapshot(catalog_dir)
        raw = {m: factors.load_factors(m, end, catalog_dir) for m in factors.MARKETS}
    except factors.FactorDataError as exc:
        raise Stop(f"stop rule 4: {exc}") from exc
    tables = {}
    for market, frame in raw.items():
        frame = frame.copy()
        frame.index = ny_dates(frame.index)
        tables[market] = check_table(frame, market)
    return tables, snap


def synthetic_tables(seed: int) -> dict:
    """Two markets of random daily returns on weekdays, the real files' columns and starts (M1): US from 1976, abroad
    from 1990-07-02 with momentum from 1990-11-01. The sleeves follow the market with small drifts of either sign."""
    rng = np.random.default_rng(seed)
    out = {}
    for market, start in (("us", "1976-01-01"), ("dev", "1990-07-02")):
        dates = pd.bdate_range(start, END_DAY)
        m = rng.normal(0.0003, 0.01, len(dates))
        cols = {"mkt": m, "rf": np.full(len(dates), 0.0001)}
        for col in SLEEVES[1:]:
            drift = -0.00005 if col.endswith("_lo") else 0.00008
            cols[col] = m + rng.normal(drift, 0.004, len(dates))
        frame = pd.DataFrame(cols, index=dates)[list(factors.TABLE_COLUMNS)]
        if market == "dev":
            frame.loc[frame.index < pd.Timestamp("1990-11-01"), ["mom", "mom_lo"]] = np.nan
        out[market] = frame
    return out


def net_returns(table: pd.DataFrame, market: str, k: float = 1.0) -> pd.DataFrame:
    """Each sleeve's daily return after its yearly cost times ``k`` (R1 (b)): (1 + r)(1 - c)^(d / 365.25) - 1, d the
    calendar days since the table's previous row (1 for its first). T-bills (``rf``) pay no fee."""
    days = np.diff(table.index.values).astype("timedelta64[D]").astype(float)
    days = np.concatenate(([1.0], days))
    out = {}
    for col in SLEEVES:
        c = FEES[market][col.removesuffix("_lo")] * k
        out[col] = (1.0 + table[col].to_numpy(float)) * (1.0 - c) ** (days / 365.25) - 1.0
    out["rf"] = table["rf"].to_numpy(float)
    return pd.DataFrame(out, index=table.index)


def span_of(net: pd.DataFrame, a: pd.Timestamp, b: pd.Timestamp) -> pd.DataFrame:
    """The rows from ``a`` to ``b`` (inclusive); a missing value in any of them stops the run (section 3)."""
    part = net.loc[(net.index >= a) & (net.index <= b)]
    if len(part) < 2:
        raise Stop(f"fewer than 2 rows from {a.date()} to {b.date()}")
    if part.isna().any().any():
        first = part.index[part.isna().any(axis=1)][0]
        raise Stop(f"section 3: a series has no return on {first.date()} while another has one")
    return part


def dev_start(table: pd.DataFrame) -> pd.Timestamp:
    """The first day on which the developed market and all six portfolios have a return (section 3)."""
    full = table.index[table.notna().all(axis=1)]
    if len(full) == 0:
        raise Stop("no developed day with every series")
    return full[0]


# ------------------------------------------------------------------------------------------------ runs


def panel_of(part: pd.DataFrame, assets, snapshot_id: str) -> pd.DataFrame:
    cols = {NAMES[c]: c for c in [*SLEEVES, "rf"]}
    return PF.make_mix_panel({a: stocks.index_bars(part[cols[a]]) for a in assets}, snapshot_id=snapshot_id)


def run_mix(part: pd.DataFrame, targets: dict, costs: StockCosts, snapshot_id: str) -> pd.DataFrame:
    """One run on NautilusTrader, checked against the reference engine (stop rule 5)."""
    panel = panel_of(part, list(targets), snapshot_id)
    params = {"targets": targets, "band": BAND}
    nt = NP.run(P.plain_mix, params, panel, costs)
    ref = P.plain_mix(params, panel, costs)
    diff = float(np.max(np.abs(nt["ret"].to_numpy(float) - ref["ret"].to_numpy(float))))
    if not diff <= TOL:
        raise Stop(f"stop rule 5: NautilusTrader and the reference differ by {diff:.3g} ({sorted(targets)})")
    return nt


def runs_for(part: pd.DataFrame, part2x: pd.DataFrame, costs: StockCosts, snapshot_id: str) -> dict:
    """The six mixes at 1x and F at 2x on one span: name -> the engine's result."""
    out = {name: run_mix(part, targets, costs, snapshot_id) for name, targets in MIXES.items()}
    out["F2x"] = run_mix(part2x, MIXES["F"], costs.stressed(2.0), snapshot_id)
    return out


# ------------------------------------------------------------------------------------------------ measures


def years_of(r: pd.Series) -> float:
    return (r.index[-1] - r.index[0]).days / 365.25


def cagr(r: pd.Series) -> float:
    return float(np.prod(1.0 + r.to_numpy(float)) ** (1.0 / years_of(r)) - 1.0)


def worst(r) -> float:
    return mc.max_drawdown(np.asarray(r, dtype=float))


def sharpe(r: pd.Series) -> float:
    return float(stats.annualized_sharpe(r.to_numpy(float), (len(r) - 1) / years_of(r)))


def rel(x: pd.Series, m: pd.Series) -> pd.Series:
    return (1.0 + x) / (1.0 + m) - 1.0


def boot_p(d) -> float:
    """G6 (a): p = (1 + the resample means at or below 0) / (N_BOOT + 1), paired stationary blocks (R1 (f))."""
    d = np.asarray(d, dtype=float)
    rng = np.random.default_rng(SEED)
    low = sum(d[mc.stationary_bootstrap_indices(len(d), BLOCK, rng)].mean() <= 0.0 for _ in range(N_BOOT))
    return (1 + int(low)) / (N_BOOT + 1)


def mc_p95(r) -> float:
    """G4: the 95th-percentile worst fall of block bootstraps of the daily returns."""
    return float(np.percentile(mc.block_bootstrap_drawdowns(np.asarray(r, float), BLOCK, N_BOOT, SEED), 5))


def ny_years(index) -> np.ndarray:
    return pd.DatetimeIndex(index).tz_convert(NY).year.to_numpy()


def year_returns(r: pd.Series) -> pd.Series:
    return (1.0 + r).groupby(ny_years(r.index)).prod() - 1.0


def top_lead_years(f: pd.Series, m: pd.Series, k: int = 2) -> list[int]:
    """G7: the ``k`` calendar years of F's largest lead over M, ties to the earlier year (R1 (e))."""
    lead = year_returns(f) - year_returns(m)
    return sorted(int(y) for y in lead.sort_values(ascending=False, kind="stable").index[:k])


def without_years(r: pd.Series, years) -> pd.Series:
    return r[~np.isin(ny_years(r.index), list(years))]


def month_t(f: pd.Series, m: pd.Series) -> float:
    """R1 (h): the t-statistic of the calendar-month leads."""
    local = pd.DatetimeIndex(f.index).tz_convert(NY)
    keys = [local.year, local.month]
    lead = ((1.0 + f).groupby(keys).prod() - (1.0 + m).groupby(keys).prod()).to_numpy(float)
    return float(lead.mean() / (lead.std(ddof=1) / np.sqrt(len(lead))))


def describe(r: pd.Series, m: pd.Series) -> dict:
    return {"cagr": cagr(r), "worst": worst(r), "sharpe": sharpe(r), "behind_m": worst(rel(r, m))}


def trades(res: pd.DataFrame) -> dict:
    y = years_of(res["ret"])
    return {"orders": int(len(res.attrs["order_rows"])), "fills": int(len(res.attrs["fills"])),
            "orders_a_year": len(res.attrs["order_rows"]) / y, "cost_a_year": float(res["cost"].sum()) / y}


def g12(f: pd.Series, m: pd.Series) -> dict:
    out = {"cagr_f": cagr(f), "cagr_m": cagr(m), "worst_f": worst(f), "worst_m": worst(m)}
    out["G1"] = bool(out["cagr_f"] >= out["cagr_m"])
    out["G2"] = bool(out["worst_f"] >= out["worst_m"])
    return out


def items_and_verdict(n: dict) -> dict:
    """Section 6 from recorded numbers: each item True only when its numbers say so (a NaN fails)."""
    items = {
        "G1": n["G1"]["G1"], "G2": n["G1"]["G2"],
        "G4": bool(n["G4"]["f"] >= n["G4"]["m"]),
        "G6a": bool(n["G6a"]["p"] <= P_MAX),
        "G6b": bool(n["G6b"]["dsr"] >= DSR_MIN),
        "G7": bool(n["G7"]["G1"] and n["G7"]["G2"]),
        "G8": bool(n["G8"]["G1"] and n["G8"]["G2"]),
        "R": bool(n["R"]["G1"] and n["R"]["G2"] and n["R"]["p"] <= P_MAX),
        "E1": bool(all(n["E1"]["f"] > n["E1"][k] for k in ("V", "Mo", "P"))),
        "E2": bool(n["E2"]["p"] <= P_MAX),
    }
    failed = [k for k, v in items.items() if v is not True]
    if not items["G6a"] or not bool(n["R"]["p"] <= P_MAX):
        verdict = "NO EDGE"
    else:
        verdict = "CANDIDATE" if not failed else "NOT A CANDIDATE"
    return {"items": items, "failed": failed, "verdict": verdict}


def run(tables: dict, out: Path, snapshot_id: str) -> dict:
    """Run 0: every number of section 6 and the reported ones, on the given tables (trading dates as index)."""
    costs = StockCosts.from_yaml()
    net = {m: net_returns(t, m) for m, t in tables.items()}
    net2 = {m: net_returns(t, m, 2.0) for m, t in tables.items()}
    spans = {"us": SPANS["us"], "deep": SPANS["deep"], "dev": (dev_start(tables["dev"]), END_DAY)}
    res, series = {}, {}
    for span, (a, b) in spans.items():
        market = "dev" if span == "dev" else "us"
        part, part2 = span_of(net[market], a, b), span_of(net2[market], a, b)
        res[span] = runs_for(part, part2, costs, snapshot_id)
        series[span] = pd.DataFrame({k: v["ret"] for k, v in res[span].items()})
        series[span].to_parquet(out / f"series_{span}.parquet")
    us = series["us"]
    f, m = us["F"], us["M"]
    n: dict = {"G1": g12(f, m)}
    n["G4"] = {"f": mc_p95(f), "m": mc_p95(m)}
    n["G6a"] = {"p": boot_p((f - m).to_numpy())}
    trial = [stats.sharpe(us[k].to_numpy(float)) for k in ("F", "V", "Mo", "P", "A")]
    n["G6b"] = stats.deflated_sharpe_ratio(f.to_numpy(float), trial, n_trials=N_TRIALS)
    top = top_lead_years(f, m)
    n["G7"] = {"years_removed": top, **g12(without_years(f, top), without_years(m, top))}
    n["G8"] = g12(us["F2x"], m)
    dv = series["dev"]
    n["R"] = {**g12(dv["F"], dv["M"]), "p": boot_p((dv["F"] - dv["M"]).to_numpy()), "start": str(spans["dev"][0].date())}
    n["E1"] = {k: worst(rel(us[k], m)) for k in ("V", "Mo", "P")} | {"f": worst(rel(f, m))}
    n["E2"] = {"p": boot_p((f - us["A"]).to_numpy())}
    verdict = items_and_verdict(n)

    reported: dict = {}
    for span, s in series.items():
        mm = s["M"]
        reported[span] = {
            "runs": {k: describe(s[k], mm) for k in s},
            "lead_corr": (pd.DataFrame({k: s[k] - mm for k in ("V", "Mo", "P")}).corr().round(6).to_dict()),
            "lead_by_year": (year_returns(s["F"]) - year_returns(mm)).round(6).to_dict(),
            "trades_F": trades(res[span]["F"]),
            "break_even_cost": 1.0 - (1.0 + cagr(mm)) / (1.0 + cagr(s["F"])),
            "month_t": month_t(s["F"], mm),
            "F_2x": g12(s["F2x"], mm),
        }
    reported["deep"]["p_F_minus_M"] = boot_p((series["deep"]["F"] - series["deep"]["M"]).to_numpy())
    reported["strict_dsr"] = (
        None if PRIOR_TRIALS is None
        else stats.deflated_sharpe_ratio(f.to_numpy(float), trial, n_trials=N_TRIALS + PRIOR_TRIALS)["dsr"]
    )
    part = span_of(net["us"], *SPANS["us"])
    six = {k: run_mix(part, t, costs, snapshot_id)["ret"] for k, t in MIX_6040.items()}
    reported["mix_60_40"] = {k: describe(v, six["M"]) for k, v in six.items()}
    return {"study": STUDY, "spans": {k: [str(a.date()), str(b.date())] for k, (a, b) in spans.items()},
            "rows": {k: len(v) for k, v in series.items()}, "numbers": n, **verdict, "reported": reported}


# ------------------------------------------------------------------------------------------------ main


def runlog(event: dict, real: bool) -> None:
    if real:
        with RUNLOG.open("a") as fh:
            fh.write(json.dumps(event, default=str) + "\n")


def projection() -> dict:
    """A1: CPU seconds of one F run (both engines), one bootstrap and one Monte Carlo on synthetic US 1993-2014."""
    tables = synthetic_tables(1)
    part = span_of(net_returns(tables["us"], "us"), *SPANS["us"])
    t = time.process_time()
    f = run_mix(part, MIXES["F"], StockCosts.from_yaml(), "timing")["ret"]
    per_run = time.process_time() - t
    t = time.process_time()
    boot_p(f.to_numpy())
    per_boot = time.process_time() - t
    t = time.process_time()
    mc_p95(f)
    per_mc = time.process_time() - t
    runs, boots, mcs = 3 * 7 + 2, 5, 2
    minutes = (runs * per_run + boots * per_boot + mcs * per_mc) / 60.0
    return {"seconds_per_run": per_run, "seconds_per_bootstrap": per_boot, "seconds_per_monte_carlo": per_mc,
            "runs": runs, "bootstraps": boots, "monte_carlos": mcs, "cpu_minutes": minutes}


def real_guards(out_dir: Path | None) -> str | None:
    """Stop rules 1, 2 and 7 for a real run: the reason it may not start, or None."""
    if out_dir is not None and out_dir.resolve() != DEFAULT_OUT.resolve():
        return f"a real run writes only to {DEFAULT_OUT}"
    if git_state()["dirty"]:
        return "the git tree is dirty (stop rule 1)"
    plan = PLAN.read_text()
    if PRIOR_TRIALS is None or A1_CPU_MIN is None or "- **P1 " not in plan or "- **A1 " not in plan:
        return "amendments P1 and A1 are not written (stop rule 1)"
    if A1_CPU_MIN > CPU_LIMIT_MIN:
        return f"A1's projection {A1_CPU_MIN} CPU-minutes is above {CPU_LIMIT_MIN} (stop rule 7)"
    if RUNLOG.exists() and '"run": 0' in RUNLOG.read_text():
        return "real run 0 is already recorded in RUNLOG.jsonl (stop rule 2)"
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", type=int, default=None, help="dry run on synthetic data with this seed")
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--time", action="store_true", help="A1: the projection, nothing written")
    a = ap.parse_args(argv)
    if a.time:
        print(json.dumps(projection()))
        return 0
    real = a.synthetic is None
    out = a.out_dir or DEFAULT_OUT
    if real:
        reason = real_guards(a.out_dir)
        if reason:
            print(reason, file=sys.stderr)
            return 2
        gs = git_state()
    else:
        if out.resolve().is_relative_to(REPO.resolve()):
            print("a dry run never writes into the repo (stop rule 8)", file=sys.stderr)
            return 2
        gs = {"commit": "dry", "dirty": None}
    run_dir = out / "run0"
    if run_dir.exists():
        print(f"{run_dir} exists: run 0 runs once (stop rule 2)", file=sys.stderr)
        return 2
    run_dir.mkdir(parents=True)
    hashes = frozen_hashes()
    start = {"run": 0, "real": real, "git": gs, "hashes": hashes, "synthetic_seed": a.synthetic,
             "prior_trials": PRIOR_TRIALS, "a1_cpu_minutes": A1_CPU_MIN,
             "started": pd.Timestamp.now(tz="UTC").isoformat()}
    (run_dir / "start.json").write_text(json.dumps(start, indent=2, default=str))
    runlog({"event": "start", "run": 0, "commit": gs["commit"], "time": start["started"]}, real)
    try:
        if real:
            tables, snap = real_tables()
            snapshot_id, raw = snap["snapshot_id"], {k: v["sha256"] for k, v in snap["raw"].items()}
        else:
            tables, snapshot_id, raw = synthetic_tables(a.synthetic), "synthetic", None
        summary = run(tables, run_dir, snapshot_id)
        if frozen_hashes() != hashes:
            raise Stop("a hashed file changed during the run")
        summary |= {"snapshot_id": snapshot_id, "raw_sha256": raw}
        (run_dir / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
        runlog({"event": "end", "run": 0, "verdict": summary["verdict"], "snapshot_id": snapshot_id}, real)
        print(f"{STUDY} run 0: {summary['verdict']} (failed: {', '.join(summary['failed']) or 'none'})")
        return 0
    except Stop as exc:
        (run_dir / "summary.json").write_text(json.dumps({"stopped": str(exc)}, indent=2))
        runlog({"event": "stop", "run": 0, "reason": str(exc)}, real)
        print(f"stopped: {exc}", file=sys.stderr)
        return 3
    except Exception as exc:  # stop rule 6: a crash is recorded, then raised
        (run_dir / "summary.json").write_text(json.dumps({"crashed": repr(exc)}, indent=2))
        runlog({"event": "crash", "run": 0, "error": repr(exc)}, real)
        raise


if __name__ == "__main__":  # pragma: no cover - the command line entry point; main() is tested
    sys.exit(main())
