"""The qa-tester's stress bench: run every round, compare with the ledger's last round (`.claude/agents/qa-tester.md`).

    uv run python tests/qa/stress_bench.py --out <file.json> [--quick] [--only throughput,history,...]

Synthetic data only (`tests.qa.scenarios`); every search writes into a temporary folder that is deleted after.
Prints each section as it finishes and writes everything as JSON with the commit, the date and the machine's load
average (another agent may be running tests on the same cores: every number carries the load it was taken under).

Sections:

- ``throughput``: runs per hour per core (CPU time of this process: ``time.process_time``; wall time beside it) of
  ``reference.dip_buy``, ``reference.constant_mix``, ``portfolio.rebalance``, ``holdmix.hold_mix``, ``nautilus.run``
  and ``nautilus_portfolio.run`` on daily bars of 2017-2026 length (3,420) and on six train years of hourly bars
  (52,584, scenario ``hourly_long``), against AGENTS.md "Running many simulations" rule 5 (Nautilus about 60,000
  daily and 6,000-8,000 hourly runs per hour per core; the reference 10-25x faster). Also
  ``scripts/nautilus_throughput.py``'s own cases on its own bars, by its own method (warm up, then time repeats).
- ``history``: time per bar at 1, 2, 4 and 8 years of daily bars and 1, 2, 4 and 6 years of hourly bars, each a
  prefix of one long path (flat, or growing with the history?).
- ``memory``: peak RSS (``resource.getrusage(...).ru_maxrss``, in a fresh subprocess) of one six-year hourly
  ``nautilus_portfolio`` run, and RSS over 200 sequential Nautilus runs in one process (an engine that is not
  disposed leaks).
- ``search``: ``lab.search.study.run_study`` with a small reference-rule objective, 1 vs 2 workers, each twice,
  seeded: which parts agree; every logged trial re-run from its params.
- ``kill``: a study killed mid-run (the whole process group, and the parent alone with 2 workers), then resumed:
  every trial counted once, no orphan returns file counted (bug #7).
- ``extremes``: every hold-this-mix and protect-my-gains setting at its extremes at once on ``hourly_long``:
  completes, finite, within a time bound; refusals ("cannot pay") listed apart (a documented refusal, #49).
"""

from __future__ import annotations

import argparse
import datetime as dt
import gc
import importlib.util
import json
import math
import os
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from lab.runner import holdmix, nautilus, portfolio, reference  # noqa: E402
from lab.runner import nautilus_portfolio as NP  # noqa: E402
from lab.runner import protect as P  # noqa: E402
from lab.search.space import Param  # noqa: E402
from tests.qa import helpers as H  # noqa: E402
from tests.qa import scenarios as S  # noqa: E402

DIP = {"drop": 0.1, "lookback": 20, "stop": 0.1, "hold": 30}  # scripts/nautilus_throughput.py's dip_buy case
MIX30 = {"weight": 0.5, "every": 30}
AGENTS_MD = {  # AGENTS.md "Running many simulations" rule 5, measured 2026-11-25 (single-asset Nautilus runner)
    "nautilus_daily_per_hour_core": 60_000,
    "nautilus_daily_fill_every_bar_per_hour_core": 12_000,
    "nautilus_hourly_per_hour_core": (6_000, 8_000),
    "reference_speedup": (10, 25),
}
SEARCH_SPECS = [  # tests/test_search_props.py's box for reference.dip_buy
    Param("drop", "float", 0.03, 0.25),
    Param("lookback", "int", 2, 20),
    Param("hold", "int", 3, 40),
    Param("stop", "float", 0.03, 0.25),
]


# ------------------------------------------------------------------------------------------------ machine state


def load() -> list[float]:
    return [round(x, 2) for x in os.getloadavg()]


def commit() -> dict:
    def git(*args):
        try:
            return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=30).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None

    status = git("status", "--porcelain")
    return {"head": git("rev-parse", "HEAD"), "dirty_files": None if status is None else len(status.splitlines())}


def rss_kb(field: str = "VmRSS") -> int:
    """This process's resident set size (``VmRSS``) or its high-water mark (``VmHWM``) from Linux /proc, in KB.

    Peak memory is read as ``VmHWM``, not only ``ru_maxrss``: a subprocess forked from a large parent inherits the
    parent's RSS at the fork in ``ru_maxrss`` (Linux keeps the larger of the old and new high-water marks across
    exec), so ``ru_maxrss`` overstates a child's own peak (seen 2026-12-07: 561 MB "before the run" in a child of the
    bench against 262 MB in a child of a small parent)."""
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith(field + ":"):
            return int(line.split()[1])
    return -1


def timed(fn, repeats: int) -> dict:
    """scripts/nautilus_throughput.py's method: one warm-up call, then the mean of ``repeats`` calls."""
    result = fn()
    cpus = []
    wall0 = time.perf_counter()
    for _ in range(repeats):
        c0 = time.process_time()
        result = fn()
        cpus.append(time.process_time() - c0)
    cpu = sum(cpus) / repeats
    wall = (time.perf_counter() - wall0) / repeats
    return {
        "cpu_s": cpu,
        "cpu_s_best": min(cpus),  # the least disturbed by another agent's load; the history section uses it
        "wall_s": wall,
        "per_hour_core": 3600.0 / cpu,
        "per_hour_wall": 3600.0 / wall,
        "fills": int(result.attrs["n_trades"]),
        "repeats": repeats,
    }


# ------------------------------------------------------------------------------------------------ throughput


def markets() -> dict:
    daily = S.frames("calm", n=3_420)
    return {
        "daily_3420": {"bars": daily["BTC"], "panel": S.panel("calm", n=3_420)},
        "hourly_52584": {"bars": S.bars("hourly_long"), "panel": S.panel("hourly_long")},
    }


def engine_cases(costs) -> list[tuple[str, str, callable]]:
    lim = H.limit_params()
    reb = {"w_btc": 0.25, "w_eth": 0.25, "band": 0.1, "every": 1, **lim}
    tool = P.tool_params((0.25, 0.25), H.steady_limits())  # the owner's default: band 0.30, a 15-day wait
    return [
        ("reference.dip_buy", "bars", lambda m: reference.dip_buy(DIP, m, costs)),
        ("reference.constant_mix every 30", "bars", lambda m: reference.constant_mix(MIX30, m, costs)),
        ("portfolio.rebalance 25/25 band 0.1 daily", "panel", lambda m: portfolio.rebalance(reb, m, costs)),
        ("holdmix.hold_mix 25/25 band 0.3 wait 15", "panel", lambda m: holdmix.hold_mix(tool, m, costs)),
        ("nautilus.run(dip_buy)", "bars", lambda m: nautilus.run(reference.dip_buy, DIP, m, costs)),
        ("nautilus.run(constant_mix every 30)", "bars", lambda m: nautilus.run(reference.constant_mix, MIX30, m, costs)),
        ("nautilus_portfolio.run(rebalance)", "panel", lambda m: NP.run(portfolio.rebalance, reb, m, costs)),
        ("nautilus_portfolio.run(hold_mix)", "panel", lambda m: NP.run(holdmix.hold_mix, tool, m, costs)),
    ]


def section_throughput(quick: bool) -> dict:
    costs = H.costs_at(10_000)
    out = {"load_start": load(), "rows": []}
    for label, mk in markets().items():
        hourly = label.startswith("hourly")
        for name, kind, fn in engine_cases(costs):
            nt = "nautilus" in name
            # Nautilus daily runs take 0.05-0.15 s: 5 repeats under another agent's load read 40,000/h where 20 read
            # 64,000/h (2026-12-07), so daily Nautilus gets 20
            repeats = (1 if quick else 2) if (nt and hourly) else (2 if quick else 20) if nt else 5 if hourly else 20
            row = {"bars": label, "engine": name, **timed(lambda f=fn, m=mk[kind]: f(m), repeats), "load": load()}
            out["rows"].append(row)
            print(f"  {label:13} {name:44} {row['per_hour_core']:>10,.0f}/h/core  fills {row['fills']}", flush=True)
    by = {(r["bars"], r["engine"]): r["per_hour_core"] for r in out["rows"]}
    out["reference_speedup"] = {
        label: {
            "dip_buy": by[(label, "reference.dip_buy")] / by[(label, "nautilus.run(dip_buy)")],
            "constant_mix every 30": by[(label, "reference.constant_mix every 30")]
            / by[(label, "nautilus.run(constant_mix every 30)")],
            "rebalance": by[(label, "portfolio.rebalance 25/25 band 0.1 daily")]
            / by[(label, "nautilus_portfolio.run(rebalance)")],
            "hold_mix": by[(label, "holdmix.hold_mix 25/25 band 0.3 wait 15")]
            / by[(label, "nautilus_portfolio.run(hold_mix)")],
        }
        for label in ("daily_3420", "hourly_52584")
    }
    out["script"] = script_cases(quick)
    out["agents_md"] = AGENTS_MD
    out["load_end"] = load()
    return out


def script_cases(quick: bool) -> list[dict]:
    """scripts/nautilus_throughput.py's cases on its own bars (reused, not copied)."""
    spec = importlib.util.spec_from_file_location("nautilus_throughput", ROOT / "scripts" / "nautilus_throughput.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    daily = mod.synthetic_market(3_420, assets=("BTC",), seed=21, start="2017-01-01")["BTC"]
    panels = {"daily_3420": daily, "hourly_52560": mod.hourly(daily, 52_560, 7)}
    rows = []
    for label, bars in panels.items():
        for name, rule, params in mod.CASES:
            if label.startswith("hourly") and "every bar" in name:
                continue  # as the script: gas on every hourly fill ruins the book
            reps = 1 if (quick or label.startswith("hourly")) else 3
            nt = timed(lambda r=rule, p=params, b=bars: nautilus.run(r, p, b), reps)
            ref = timed(lambda r=rule, p=params, b=bars: r(p, b), reps * 5)
            rows.append({"bars": label, "rule": name, "fills": nt["fills"], "nautilus_per_hour_core": nt["per_hour_core"],
                         "reference_per_hour_core": ref["per_hour_core"], "load": load()})
            print(f"  script {label:13} {name[:44]:44} NT {nt['per_hour_core']:>9,.0f}  ref {ref['per_hour_core']:>11,.0f}",
                  flush=True)
    return rows


# ------------------------------------------------------------------------------------------------ history length


def section_history(quick: bool) -> dict:
    """Time per bar on prefixes of one path. ``marginal_us`` = (t(n) - t(first)) / (n - first): the cost of one more
    bar, free of the per-run overhead (engine build, imports), which flatters long runs' per-bar time."""
    costs = H.costs_at(10_000)
    lim = H.limit_params()
    reb = {"w_btc": 0.25, "w_eth": 0.25, "band": 0.1, "every": 1, **lim}
    tool = P.tool_params((0.25, 0.25), H.steady_limits())
    daily_bars = S.bars("calm", n=2_920)
    daily_panel = S.panel("calm", n=2_920)
    hourly_bars = S.bars("hourly_long")
    hourly_panel = S.panel("hourly_long")
    sets = [
        ("daily", (365, 730, 1_460, 2_920), daily_bars, daily_panel),
        ("hourly", (8_760, 17_520, 35_040, 52_584), hourly_bars, hourly_panel),
    ]
    engines = [
        ("reference.dip_buy", "bars", lambda m: reference.dip_buy(DIP, m, costs)),
        ("portfolio.rebalance", "panel", lambda m: portfolio.rebalance(reb, m, costs)),
        ("holdmix.hold_mix", "panel", lambda m: holdmix.hold_mix(tool, m, costs)),
        ("nautilus.run(dip_buy)", "bars", lambda m: nautilus.run(reference.dip_buy, DIP, m, costs)),
        ("nautilus_portfolio.run(rebalance)", "panel", lambda m: NP.run(portfolio.rebalance, reb, m, costs)),
    ]
    out = {"load_start": load(), "rows": []}
    for freq, sizes, bars, panel in sets:
        for name, kind, fn in engines:
            if quick and freq == "hourly" and name.startswith("nautilus_portfolio"):
                continue
            src = bars if kind == "bars" else panel
            nt = name.startswith("nautilus")
            reps = (2 if freq == "hourly" else 5) if nt else (5 if freq == "hourly" else 10)
            times = []
            for n in sizes:
                piece = src.iloc[:n]
                t = timed(lambda f=fn, m=piece: f(m), reps)
                times.append((n, t["cpu_s_best"]))  # mean of 3 read a 3x growth that min of 5 showed flat (2026-12-07)
            first_n, first_t = times[0]
            rows = [
                {
                    "n": n,
                    "cpu_s": t,
                    "us_per_bar": 1e6 * t / n,
                    "marginal_us_per_bar": None if n == first_n else 1e6 * (t - first_t) / (n - first_n),
                }
                for n, t in times
            ]
            # growth: the last step's marginal cost against the first step's (1.0 = linear; > 1 grows with history)
            m1 = 1e6 * (times[1][1] - times[0][1]) / (times[1][0] - times[0][0])
            m3 = 1e6 * (times[3][1] - times[2][1]) / (times[3][0] - times[2][0])
            row = {"freq": freq, "engine": name, "sizes": rows, "marginal_ratio_last_vs_first": m3 / m1, "load": load()}
            out["rows"].append(row)
            per = ", ".join(f"{r['us_per_bar']:.2f}" for r in rows)
            print(f"  {freq:6} {name:36} us/bar {per}   marginal last/first {m3 / m1:.2f}", flush=True)
    out["protect"] = protect_history(quick)
    out["load_end"] = load()
    return out


def protect_history(quick: bool) -> list[dict]:
    """Protect my gains (line A 10%, wait30, the 78% crypto mix, no cap) on hourly prefixes: the brake's stops are
    found by re-running (protect.py module docstring: one full pass per stop), so its time grows ~ stops x bars."""
    panel = S.panel("hourly_long")
    tool = P.tool_params((0.58, 0.20), H.steady_limits(), band=0.3, wait=1)
    brake = {"line": "A", "level": 0.10, "mode": "wait30", "reading": "counts"}
    rows = []
    for n in (8_760, 17_520) if quick else (8_760, 17_520, 35_040, 52_584):
        piece = panel.iloc[:n]
        sig = P.index_signal(piece, 0.58 / 0.78)
        t = time.process_time()
        res = P.protect({**tool, **brake}, piece, H.costs_at(5_000), sig)
        cpu = time.process_time() - t
        stops = len(res.attrs["stops"])
        rows.append({"n": n, "stops": stops, "cpu_s": cpu, "us_per_bar": 1e6 * cpu / n,
                     "us_per_bar_per_stop": 1e6 * cpu / n / max(1, stops), "load": load()})
        print(f"  hourly protect A10% wait30 n {n:6} stops {stops:3} us/bar {1e6 * cpu / n:7.1f}", flush=True)
    return rows


# ------------------------------------------------------------------------------------------------ memory


def child_peak() -> dict:
    """In a fresh process: ru_maxrss before and after one six-year hourly nautilus_portfolio run."""
    panel = S.panel("hourly_long")
    reb = {"w_btc": 0.25, "w_eth": 0.25, "band": 0.1, "every": 1, **H.limit_params()}
    costs = H.costs_at(10_000)
    NP._engine  # noqa: B018 (imports done)
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    hwm_before = rss_kb("VmHWM")
    rss_before = rss_kb()
    t = time.perf_counter()
    res = NP.run(portfolio.rebalance, reb, panel, costs)
    secs = time.perf_counter() - t
    return {
        "maxrss_kb_before_run": before,
        "maxrss_kb_after_run": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "vmhwm_kb_before_run": hwm_before,
        "vmhwm_kb_after_run": rss_kb("VmHWM"),
        "rss_kb_before_run": rss_before,
        "rss_kb_after_run": rss_kb(),
        "rows": len(panel),
        "fills": int(res.attrs["n_trades"]),
        "wall_s": secs,
    }


def child_leak(kind: str, runs: int, n: int) -> dict:
    """In a fresh process: RSS after each of ``runs`` sequential Nautilus runs (gc.collect() first)."""
    costs = H.costs_at(10_000)
    if kind == "single":
        data = S.bars("calm", n=n)

        def one():
            return nautilus.run(reference.dip_buy, DIP, data, costs)
    else:
        data = S.panel("calm", n=n)
        reb = {"w_btc": 0.25, "w_eth": 0.25, "band": 0.1, "every": 1, **H.limit_params()}

        def one():
            return NP.run(portfolio.rebalance, reb, data, costs)

    for _ in range(5):  # warm-up: first engines allocate caches that stay
        one()
    gc.collect()
    samples = [(0, rss_kb())]
    t = time.perf_counter()
    for i in range(1, runs + 1):
        one()
        if i % 25 == 0 or i == runs:
            gc.collect()
            samples.append((i, rss_kb()))
    return {"kind": kind, "runs": runs, "bars": n, "samples": samples, "wall_s": time.perf_counter() - t}


def run_child(code: str, timeout: int = 900) -> dict:
    proc = subprocess.run(
        [sys.executable, "-c", f"import json, tests.qa.stress_bench as B; print('JSON' + json.dumps({code}))"],
        cwd=ROOT, capture_output=True, text=True, timeout=timeout,
    )
    for line in proc.stdout.splitlines():
        if line.startswith("JSON"):
            return json.loads(line[4:])
    raise RuntimeError(f"child failed ({proc.returncode}): {proc.stderr[-2000:]}")


def leak_slope(samples: list) -> float:
    """KB per run over the second half of the samples (least squares)."""
    pts = [s for s in samples if s[0] >= samples[-1][0] / 2]
    x = np.array([p[0] for p in pts], float)
    y = np.array([p[1] for p in pts], float)
    return float(np.polyfit(x, y, 1)[0]) if len(pts) >= 2 else math.nan


def section_memory(quick: bool) -> dict:
    out = {"load_start": load()}
    out["peak_np_hourly"] = run_child("B.child_peak()")
    p = out["peak_np_hourly"]
    print(f"  peak VmHWM {p['vmhwm_kb_after_run'] / 1024:.0f} MB (before the run {p['vmhwm_kb_before_run'] / 1024:.0f} MB;"
          f" ru_maxrss {p['maxrss_kb_after_run'] / 1024:.0f} MB), one run {p['wall_s']:.1f} s", flush=True)
    runs = 50 if quick else 200
    for kind, n in (("single", 3_420), ("portfolio", 1_000)):
        r = run_child(f"B.child_leak({kind!r}, {runs}, {n})")
        r["slope_kb_per_run_second_half"] = leak_slope(r["samples"])
        r["growth_kb_total"] = r["samples"][-1][1] - r["samples"][0][1]
        out[f"leak_{kind}"] = r
        print(f"  {kind:9} {runs} runs: RSS {r['samples'][0][1] / 1024:.0f} -> {r['samples'][-1][1] / 1024:.0f} MB, "
              f"slope {r['slope_kb_per_run_second_half']:.1f} KB/run", flush=True)
    out["load_end"] = load()
    return out


# ------------------------------------------------------------------------------------------------ search


def search_bars() -> pd.DataFrame:
    return S.bars("calm", seed=3, n=900)


def slow_dip(params, bars):
    """A module-level objective (picklable) slow enough to kill mid-run."""
    time.sleep(0.05)
    return reference.dip_buy(params, bars)


def section_search(quick: bool) -> dict:
    from lab.search.objective import evaluate_params
    from lab.search.study import SearchConfig, load_trial_returns, run_study

    bars = search_bars()
    n = 12 if quick else 24
    tmp = Path(tempfile.mkdtemp(prefix="qa_search_"))
    out = {"load_start": load(), "n_trials": n}
    try:
        runs = {}
        for workers in (1, 2):
            for rep in ("a", "b"):
                cfg = SearchConfig(n_trials=n, n_workers=workers, seed=7)
                t = time.perf_counter()
                df = run_study("s", reference.dip_buy, SEARCH_SPECS, bars, tmp / f"w{workers}{rep}", cfg)
                runs[(workers, rep)] = (df, time.perf_counter() - t, tmp / f"w{workers}{rep}")
        pcols = [f"params_{p.name}" for p in SEARCH_SPECS]

        def keyset(df):
            return {tuple(r) for r in df[pcols].itertuples(index=False)}

        def same(a, b):
            try:
                pd.testing.assert_frame_equal(a, b)
                return True
            except AssertionError:
                return False

        d1a, d1b, d2a, d2b = (runs[k][0] for k in ((1, "a"), (1, "b"), (2, "a"), (2, "b")))
        out["one_worker_twice_identical"] = same(d1a, d1b)
        out["two_workers_twice_identical"] = same(d2a, d2b)
        out["two_workers_twice_same_param_sets"] = keyset(d2a) == keyset(d2b)
        out["one_vs_two_workers_identical"] = same(d1a, d2a)
        out["one_vs_two_workers_common_param_sets"] = len(keyset(d1a) & keyset(d2a))
        out["counts"] = {f"w{w}{r}": {"trials": len(d), "complete": int((d.state == "COMPLETE").sum()),
                                      "numbers_contiguous": d["number"].tolist() == list(range(len(d))),
                                      "wall_s": round(s, 2)}
                         for (w, r), (d, s, _) in runs.items()}
        # every logged trial re-run from its params: the logged value, Sharpe and returns file must be reproduced
        mismatches = 0
        checked = 0
        for (_w, _r), (df, _, folder) in runs.items():
            rets = load_trial_returns("s", folder)
            for row in df.itertuples(index=False):
                params = {p.name: getattr(row, f"params_{p.name}") for p in SEARCH_SPECS}
                params["lookback"] = int(params["lookback"])
                params["hold"] = int(params["hold"])
                res = evaluate_params(reference.dip_buy, params, bars, 4, 0.5, 365, 5)
                checked += 1
                same_value = res["score"] == row.value
                col = f"t{row.number}"
                same_returns = col in rets and rets[col].to_numpy().tobytes() == res["returns"].to_numpy().tobytes()
                if not (same_value and same_returns):
                    mismatches += 1
        out["rerun_checked"] = checked
        out["rerun_mismatches"] = mismatches
        print(f"  1w twice identical {out['one_worker_twice_identical']}; 2w twice identical "
              f"{out['two_workers_twice_identical']} (same param sets {out['two_workers_twice_same_param_sets']}); "
              f"1w vs 2w identical {out['one_vs_two_workers_identical']}; reruns {checked}, mismatches {mismatches}",
              flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out["load_end"] = load()
    return out


def child_study(folder: str, workers: int, n_trials: int) -> dict:
    from lab.search.study import SearchConfig, run_study

    df = run_study("k", slow_dip, SEARCH_SPECS, search_bars(), folder, SearchConfig(n_trials=n_trials, n_workers=workers, seed=11))
    return {"trials": len(df)}


def _count_returns(folder: Path) -> int:
    d = folder / "k" / "returns"
    return len(list(d.glob("trial_*.parquet"))) if d.exists() else 0


def _alive(pids: list[int]) -> list[int]:
    alive = []
    for pid in pids:
        try:
            os.kill(pid, 0)
            alive.append(pid)
        except OSError:
            pass
    return alive


def _children(pid: int) -> list[int]:
    try:
        out = subprocess.run(["ps", "-o", "pid=", "--ppid", str(pid)], capture_output=True, text=True).stdout
        return [int(x) for x in out.split()]
    except (OSError, ValueError):
        return []


def kill_case(tmp: Path, label: str, workers: int, whole_group: bool, kill_after: int, n_trials: int) -> dict:
    """Start a study in a subprocess, terminate it after ``kill_after`` returns files, resume it, and audit."""
    import optuna

    from lab.search.study import SearchConfig, _storage, load_trial_returns, load_trials, run_study

    folder = tmp / label
    code = f"import tests.qa.stress_bench as B; B.child_study({str(folder)!r}, {workers}, {n_trials})"
    proc = subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, start_new_session=True,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.time() + 120
    while _count_returns(folder) < kill_after and time.time() < deadline and proc.poll() is None:
        time.sleep(0.02)
    kids = _children(proc.pid)
    if whole_group:
        os.killpg(proc.pid, signal.SIGTERM)
    else:
        proc.terminate()
    proc.wait(timeout=60)
    time.sleep(0.5)
    orphans = _alive(kids) if not whole_group else []
    orphan_trials_after = None
    if orphans:  # let the orphaned workers finish (they keep writing into the journal), then count
        t0 = time.time()
        while _alive(orphans) and time.time() - t0 < 120:
            time.sleep(0.2)
        orphan_trials_after = len(optuna.load_study(study_name="k", storage=_storage(folder / "k" / "study.journal")).trials)
    before = load_trials("k", folder)
    files_before = _count_returns(folder)
    resumed = run_study("k", reference.dip_buy, SEARCH_SPECS, search_bars(), folder,
                        SearchConfig(n_trials=n_trials, n_workers=1, seed=12))
    rets = load_trial_returns("k", folder)
    complete = resumed.loc[resumed.state == "COMPLETE", "number"].tolist()
    files = sorted(int(p.stem.split("_")[1]) for p in (folder / "k" / "returns").glob("trial_*.parquet"))
    orphan_files = sorted(set(files) - set(complete))
    return {
        "workers": workers,
        "killed": "process group" if whole_group else "parent only",
        "kill_after_returns_files": kill_after,
        "trials_at_kill": len(before),
        "states_at_kill": before["state"].value_counts().to_dict(),
        "returns_files_at_kill": files_before,
        "orphaned_workers_alive_after_kill": len(orphans),
        "trials_after_orphans_finished": orphan_trials_after,
        "trials_after_resume": len(resumed),
        "states_after_resume": resumed["state"].value_counts().to_dict(),
        "numbers_unique_and_contiguous": resumed["number"].tolist() == list(range(len(resumed))),
        "resume_added": len(resumed) - len(before),
        "returns_matrix_columns": int(rets.shape[1]),
        "complete_trials": len(complete),
        "matrix_equals_complete": sorted(int(c[1:]) for c in rets.columns) == sorted(complete),
        "orphan_returns_files": orphan_files,
        "every_complete_trial_has_its_file": set(complete) <= set(files),
    }


def section_kill(quick: bool) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="qa_kill_"))
    out = {"load_start": load(), "cases": []}
    try:
        cases = [("w1_group", 1, True), ("w2_group", 2, True)]
        if not quick:
            cases.append(("w2_parent_only", 2, False))
        for label, workers, group in cases:
            r = kill_case(tmp, label, workers, group, kill_after=6, n_trials=20)
            out["cases"].append(r)
            print(f"  {label}: at kill {r['trials_at_kill']} trials {r['states_at_kill']}; after resume "
                  f"{r['trials_after_resume']} {r['states_after_resume']}; contiguous {r['numbers_unique_and_contiguous']}; "
                  f"matrix==complete {r['matrix_equals_complete']}; orphan files {r['orphan_returns_files']}; "
                  f"orphaned workers {r['orphaned_workers_alive_after_kill']}", flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out["load_end"] = load()
    return out


# ------------------------------------------------------------------------------------------------ extremes


def _check(res: pd.DataFrame) -> dict:
    cols = ["ret", "position", "turnover", "cost"]
    vals = res[[c for c in cols if c in res.columns]].to_numpy(dtype=float)
    w = res[[c for c in res.columns if c.startswith("w_")]].to_numpy(dtype=float) if any(
        c.startswith("w_") for c in res.columns) else np.zeros((1, 1))
    return {"finite": bool(np.isfinite(vals).all() and np.isfinite(w).all()),
            "weights_in_0_1": bool(((w >= -1e-12) & (w <= 1 + 1e-12)).all()),
            "fills": int(res.attrs["n_trades"])}


def section_extremes(quick: bool, bound_s: float = 120.0) -> dict:
    panel = S.panel("hourly_long")
    lim = H.steady_limits()
    out = {"load_start": load(), "bound_s": bound_s, "hold_mix": [], "protect": []}
    mixes = [(0.20, 0.0), (0.0, 0.20), (0.58, 0.20), (0.20, 0.58)]  # 20% and 78% crypto, every split at the limits
    bands, waits = (0.3, 0.5), (1, 30)  # the offered bands; no cap (1 day) and a cap of 1 (30 days)
    wallets, stresses = ((50, 1_000_000), (1.0, 2.0)) if not quick else ((50,), (2.0,))
    refusals = 0
    for mix in mixes:
        for band in bands:
            for wait in waits:
                for wallet in wallets:
                    for stress in stresses:
                        params = P.tool_params(mix, lim, band=band, wait=wait)
                        costs = H.costs_at(wallet, stress)
                        t = time.process_time()
                        try:
                            res = holdmix.hold_mix(params, panel, costs)
                            row = {**_check(res), "status": "ok"}
                        except ValueError as err:
                            ok = "cannot pay" in str(err)
                            refusals += ok
                            row = {"status": "refused (cannot pay)" if ok else f"ERROR {err}"}
                        except Exception as err:  # noqa: BLE001 - recorded, the bench goes on
                            row = {"status": f"ERROR {type(err).__name__}: {err}"}
                        row.update({"mix": mix, "band": band, "wait": wait, "wallet": wallet, "stress": stress,
                                    "cpu_s": time.process_time() - t})
                        out["hold_mix"].append(row)
    corners = [  # (targets, band, wait, wallet, stress, levels, modes, readings)
        ((0.58, 0.20), 0.3, 1, 50, 1.0, [("A", 0.10), ("A", 0.40), ("B", 0.40), ("B", 0.80)], P.MODES, ("counts",)),
        ((0.20, 0.0), 0.5, 30, 1_000_000, 2.0, [("A", 0.10), ("A", 0.40), ("B", 0.40), ("B", 0.80)], ("wait30",),
         P.READINGS),
    ]
    if quick:
        corners = [((0.58, 0.20), 0.3, 1, 50, 1.0, [("A", 0.40), ("B", 0.80)], ("wait180",), ("counts",))]
    for targets, band, wait, wallet, stress, levels, modes, readings in corners:
        tool = P.tool_params(targets, lim, band=band, wait=wait)
        f = targets[0] / (targets[0] + targets[1])
        signal_ = P.index_signal(panel, f)
        costs = H.costs_at(wallet, stress)
        for line, level in levels:
            for mode in modes:
                for reading in readings:
                    t = time.process_time()
                    try:
                        res = P.protect({**tool, "line": line, "level": level, "mode": mode, "reading": reading},
                                        panel, costs, signal_)
                        row = {**_check(res), "status": "ok", "stops": len(res.attrs.get("stops", []))}
                    except ValueError as err:
                        ok = "cannot pay" in str(err)
                        refusals += ok
                        row = {"status": "refused (cannot pay)" if ok else f"ERROR {err}"}
                    except Exception as err:  # noqa: BLE001
                        row = {"status": f"ERROR {type(err).__name__}: {err}"}
                    row.update({"targets": targets, "band": band, "wait": wait, "wallet": wallet, "stress": stress,
                                "line": line, "level": level, "mode": mode, "reading": reading,
                                "cpu_s": time.process_time() - t})
                    out["protect"].append(row)
                    print(f"  protect {line}{level} {mode:9} {reading:8} {row['status'][:40]:40} "
                          f"stops {row.get('stops', '-'):>4} {row['cpu_s']:.1f}s", flush=True)
    rows = out["hold_mix"] + out["protect"]
    out["summary"] = {
        "runs": len(rows),
        "ok": sum(r["status"] == "ok" for r in rows),
        "refused_cannot_pay": refusals,
        "errors": [r for r in rows if r["status"].startswith("ERROR")],
        "not_finite": sum(r["status"] == "ok" and not r["finite"] for r in rows),
        "weights_out_of_0_1": sum(r["status"] == "ok" and not r["weights_in_0_1"] for r in rows),
        "over_bound": sum(r["cpu_s"] > bound_s for r in rows),
        "max_cpu_s": max(r["cpu_s"] for r in rows),
        "hold_mix_max_cpu_s": max(r["cpu_s"] for r in out["hold_mix"]),
    }
    print(f"  extremes: {out['summary']['runs']} runs, ok {out['summary']['ok']}, refused {refusals}, errors "
          f"{len(out['summary']['errors'])}, non-finite {out['summary']['not_finite']}, max {out['summary']['max_cpu_s']:.1f}s",
          flush=True)
    out["load_end"] = load()
    return out


# ------------------------------------------------------------------------------------------------ main

SECTIONS = {
    "throughput": section_throughput,
    "history": section_history,
    "memory": section_memory,
    "search": section_search,
    "kill": section_kill,
    "extremes": section_extremes,
}


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, help="JSON file to write")
    parser.add_argument("--quick", action="store_true", help="fewer repeats and cases (a smoke run)")
    parser.add_argument("--only", default=",".join(SECTIONS), help="comma-separated sections")
    args = parser.parse_args(argv)
    try:
        import nautilus_trader

        nt_version = nautilus_trader.__version__
    except ImportError:  # pragma: no cover
        nt_version = None
    report = {
        "date": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "commit": commit(),
        "cpus": os.cpu_count(),
        "uptime": subprocess.run(["uptime"], capture_output=True, text=True).stdout.strip(),
        "python": sys.version.split()[0],
        "nautilus_trader": nt_version,
        "quick": args.quick,
        "sections": {},
    }
    t_all = time.perf_counter()
    for name in args.only.split(","):
        print(f"[{name}] load {load()}", flush=True)
        t = time.perf_counter()
        report["sections"][name] = SECTIONS[name](args.quick)
        report["sections"][name]["wall_s"] = time.perf_counter() - t
        Path(args.out).write_text(json.dumps(report, indent=1, default=str))  # partial results survive a crash
    report["wall_s"] = time.perf_counter() - t_all
    report["uptime_end"] = subprocess.run(["uptime"], capture_output=True, text=True).stdout.strip()
    Path(args.out).write_text(json.dumps(report, indent=1, default=str))
    print(f"wrote {args.out} in {report['wall_s']:.0f} s; {report['uptime_end']}")


if __name__ == "__main__":
    main()
