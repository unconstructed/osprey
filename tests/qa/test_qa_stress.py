"""Stress checks of the engines and the search that stay fast (the full numbers: ``tests/qa/stress_bench.py``).

- Memory: Nautilus runs in one process do not keep memory (AGENTS.md "Running many simulations" rule 1: one engine
  per run, disposed after use).
- Determinism: a 2-worker spawned pool of ``nautilus.wrap(rule)`` and ``nautilus_portfolio.wrap(rule)`` gives the
  serial run's bytes (the parallel searches use these wrappers).
- Time per bar does not grow with the history (a slowdown as a run grows would make long hourly studies quadratic).
- A study killed mid-run and resumed counts every trial once, and no orphan returns file enters the matrix (bug #7).

Synthetic data only (``tests.qa.scenarios``); searches write into ``tmp_path`` only.
"""

from __future__ import annotations

import json
import multiprocessing as mp
import operator
import subprocess
import sys
import time

import numpy as np
import pytest

from lab.runner import nautilus, portfolio, reference
from lab.runner import nautilus_portfolio as NP
from tests.qa import helpers as H
from tests.qa import scenarios as S
from tests.qa import stress_bench as B

COLUMNS = ("ret", "position", "turnover", "cost")


def _same_bytes(a, b) -> None:
    assert a.index.equals(b.index)
    assert list(a.columns) == list(b.columns)
    for col in a.columns:
        assert a[col].to_numpy(dtype="<f8").tobytes() == b[col].to_numpy(dtype="<f8").tobytes(), col
    assert a.attrs["n_trades"] == b.attrs["n_trades"]
    assert np.asarray(a.attrs["trade_returns"], float).tobytes() == np.asarray(b.attrs["trade_returns"], float).tobytes()


def test_thirty_nautilus_runs_keep_no_memory():
    """RSS after 30 sequential nautilus.run calls (after 5 warm-up runs and gc) grows by less than 25 MB.

    Bound's reason: an engine that is run and kept without ``dispose()`` holds about 2.6 MB of RSS on these 300-bar
    runs (measured 2026-12-07: 30 kept engines added 76 MB; 30 disposed runs 0.1 MB), so a leak of one engine a run
    would add about 78 MB here; 25 MB leaves room for allocator noise and still catches a leak of a third of that.
    Runs in a fresh process, so other tests' allocations do not count."""
    code = "import json, tests.qa.stress_bench as B; print('JSON' + json.dumps(B.child_leak('single', 30, 300)))"
    proc = subprocess.run([sys.executable, "-c", code], cwd=B.ROOT, capture_output=True, text=True, timeout=300)
    line = next(x for x in proc.stdout.splitlines() if x.startswith("JSON"))
    samples = json.loads(line[4:])["samples"]
    growth_kb = samples[-1][1] - samples[0][1]
    assert growth_kb < 25 * 1024, f"RSS grew {growth_kb / 1024:.1f} MB over 30 runs: {samples}"


def _pool_cases():
    costs = H.costs_at(5_000)
    single = [
        (nautilus.wrap(reference.dip_buy), (p, S.bars(name, seed=s), costs))
        for p, name, s in (
            ({"drop": 0.08, "lookback": 10, "stop": 0.10, "hold": 20}, "discrete", 1),
            ({"drop": 0.15, "lookback": 5, "stop": 0.05, "hold": 5}, "gaps", 2),
            ({"drop": 0.05, "lookback": 3, "stop": 0.20, "hold": 40}, "whipsaw", 3),
        )
    ]
    single.append((nautilus.wrap(reference.constant_mix), ({"weight": 0.5, "every": 7}, S.bars("flash_crash"), costs)))
    lim = H.limit_params()
    multi = [
        (NP.wrap(portfolio.rebalance), ({"w_btc": w, "w_eth": e, "band": 0.05, "every": 1, **lim},
                                         S.panel(name, seed=4), costs))
        for w, e, name in ((0.40, 0.30, "discrete"), (0.20, 0.0, "gaps"))
    ]
    return single + multi


def test_a_two_worker_pool_of_wrapped_nautilus_runs_gives_the_serial_bytes():
    """The parallel searches pass ``nautilus.wrap(rule)`` to spawned workers: each worker's result must be the
    serial run's, bit for bit (every column, n_trades, trade_returns), whatever worker ran it."""
    cases = _pool_cases()
    serial = [fn(*args) for fn, args in cases]
    with mp.get_context("spawn").Pool(2) as pool:
        # each case twice, so each likely runs on both workers
        parallel = pool.starmap(operator.call, [(fn, *args) for fn, args in cases * 2])
    for i, res in enumerate(parallel):
        _same_bytes(res, serial[i % len(cases)])


def _min_cpu(fn, repeats=3) -> float:
    fn()
    best = float("inf")
    for _ in range(repeats):
        t = time.process_time()
        fn()
        best = min(best, time.process_time() - t)
    return best


def test_time_per_bar_does_not_grow_with_the_history():
    """Per-bar CPU time at 8x the history is at most 1.5x the per-bar time at 1x (fixed overheads make the short run's
    per-bar time the larger one; a cost that grows with the bars already seen would push the ratio far above 1).
    The reference multi-asset engine on hourly bars, and the single-asset Nautilus runner on daily bars."""
    costs = H.costs_at(10_000)
    hourly = S.panel("hourly_long").iloc[:16_000]
    reb = {"w_btc": 0.25, "w_eth": 0.25, "band": 0.05, "every": 1, **H.limit_params()}
    short = _min_cpu(lambda: portfolio.rebalance(reb, hourly.iloc[:2_000], costs)) / 2_000
    long = _min_cpu(lambda: portfolio.rebalance(reb, hourly, costs)) / 16_000
    assert long <= 1.5 * short, f"portfolio.rebalance: {1e6 * short:.2f} us/bar at 2,000 bars, {1e6 * long:.2f} at 16,000"
    daily = S.bars("calm", n=2_400)
    dip = {"drop": 0.05, "lookback": 5, "stop": 0.05, "hold": 5}
    short = _min_cpu(lambda: nautilus.run(reference.dip_buy, dip, daily.iloc[:300], costs), 2) / 300
    long = _min_cpu(lambda: nautilus.run(reference.dip_buy, dip, daily, costs), 2) / 2_400
    assert long <= 1.5 * short, f"nautilus.run: {1e6 * short:.2f} us/bar at 300 bars, {1e6 * long:.2f} at 2,400"


@pytest.mark.parametrize("workers", [1, 2])
def test_a_study_killed_mid_run_and_resumed_counts_every_trial_once(tmp_path, workers):
    """Terminate a running study's whole process group after 3 trials wrote their returns, then resume it: trial
    numbers stay unique and contiguous, the trials killed in flight stay in the journal (RUNNING, never COMPLETE),
    the resume adds its own budget, and the returns matrix (what DSR and PBO read) holds exactly the COMPLETE trials,
    each with its file (bug #7: no orphan file counts)."""
    r = B.kill_case(tmp_path, f"w{workers}", workers, True, kill_after=3, n_trials=8)
    assert r["numbers_unique_and_contiguous"], r
    assert r["resume_added"] == 8, r
    assert r["trials_after_resume"] == r["trials_at_kill"] + 8, r
    assert set(r["states_after_resume"]) <= {"COMPLETE", "RUNNING"}, r
    assert r["states_after_resume"].get("RUNNING", 0) == r["states_at_kill"].get("RUNNING", 0), r
    assert r["matrix_equals_complete"] and r["every_complete_trial_has_its_file"], r
    assert r["returns_matrix_columns"] == r["complete_trials"], r
