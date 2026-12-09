"""buy-the-dip-steady: the study's one script (``research/buy-the-dip-steady/PLAN.md`` sections 3, 7, 9, 10, 12 and 14;
section numbers below are that file's, and "BTD" is ``research/buy-the-dip/PLAN.md``).

SCOUTING ONLY. Every number comes from the lab's reference engine with dollar buys (``lab/runner/dollars.py``), not
NautilusTrader (AGENTS.md hard rule 3), with the costs ``config/costs.yaml`` holds and exchange candles standing in for
Base prices. It claims no edge and approves nothing. It reads the train years only: every panel comes from
``lab.data.panel.load_panel`` with ``last_close`` = 2023-01-01 00:00 UTC (the last train close); validate and test stay
unread.

    uv run python research/buy-the-dip-steady/run.py                                  # run 0 on real data (2 workers)
    uv run python research/buy-the-dip-steady/run.py --amendment 1                    # amendment run 1 (stop rules 5, 6)
    uv run python research/buy-the-dip-steady/run.py --synthetic 7 --fast --out-dir <scratch>   # dry run
    uv run python research/buy-the-dip-steady/run.py --time --out-dir <scratch>       # amendment A1's timing only

Start guards, all before anything is written (exit 2): a real run uses the pinned folders only (``--out-dir``
results/buy-the-dip-steady, ``--config-dir`` unset or config/, ``--catalog-dir`` data/catalog) and a dry run never
writes into results/buy-the-dip-steady or anywhere in the repo; ``--fast`` is for dry runs only; run 0 refuses an
earlier run folder (a real run 0: any results/buy-the-dip-steady/) and ``--amendment k`` refuses unless 1 <= k <= 2,
the RUNLOG holds every earlier run's start line and its ending line ('complete', 'stop rule N' or 'crashed'), whether
or not its ``run<j>/start.json`` exists (which, when it does, must agree), a complete run's tracked copies exist,
``run<k>/`` does not, every earlier run is the same kind of run and (real data) PLAN.md section 12's amendments list
holds ``- **Amendment run k``; the RUNLOG must not hold this run number; a real run refuses a dirty git tree, a plan
that fails stop rule 9 (amendments O1 and A1 recorded, O1's three readings equal to ``READINGS_PINNED``, A1's projection
at most 240 CPU-minutes, section 13 filled) and a catalog whose bars hash or snapshot id is not section 3's; the Steady
values as read must be min cash 0.20 and max coin 0.60 (any run) and budget 0.35 (a real run; stop rule 8); every start
wallet of every ceiling must pass ``check_targets`` with its cash floor and h = 0.02; a real run whose projection (the A1
timing, made again at start) is above 240 CPU-minutes does not start (stop rule 7).

Then, before any bar is read: ``run<k>/start.json`` (the start record) and one RUNLOG line. Then the panels (row
counts, panel hashes on real data, every calendar window present: stop rule 2; a close after 2023-01-01: stop rule 3),
BTC's calendar-year returns on Kraken (D2's boom year, written before any backtest), the index and its 365-day high for
each source and f, and section 7's three stages in worker processes by window blocks: stage 1, the decision pool (trim,
Kraken 1x, 5,000 USD, every dip run with its dca-same and lump-same twins, and the hold runs); stage 2, the other three
fit pools (trim dip runs: Binance 1x, Kraken 2x, Kraken 1x at 500 USD); stage 3, the other reading (stop buying only,
Kraken 1x, 5,000 USD, dip runs and hold). Each block's tables are written to ``run<k>/blocks/`` as it returns, and each
stage's tables to ``run<k>/`` before its count. Then the events check across runs, D1, D2, the Monte Carlo reruns, D3
and the per-ceiling tables, the consistency stops of section 10 (stop rule 5: exit 3, recorded in ``summary.json``), and
the outputs of section 14: ``runs.parquet``, ``failures.parquet``, ``runs.csv.gz`` (the full table), ``summary.json``
and ``decision.json`` in ``run<k>/``; the tracked ``RUNLOG.jsonl`` in this folder, and the tracked ``decision.json``,
``summary.csv`` and ``runs.csv.gz`` in this folder for run 0 and in ``run<k>/`` under this folder for amendment run k
(dry runs: ``<out>/tracked/``). Exit codes: 0 done, 2 refused at start, 3 stopped.

The computations (the ceiling, the minimum, the measures, the rules D1-D3) live in tested code,
``lab/runner/dipsteady.py``. This file holds the pinned values, the guards, the grid's bookkeeping and the outputs.
``research/`` is never imported by ``lab/``.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import multiprocessing
import platform
import re
import subprocess
import sys
import time
import traceback
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from lab.config import CONFIG_DIR
from lab.data import catalog
from lab.data.external import HoldoutWindowError
from lab.data.panel import instruments, load_panel
from lab.data.synthetic import synthetic_market
from lab.runner import dipbuy as DB
from lab.runner import dipsteady as DS
from lab.runner import dollars as DL
from lab.runner import holdmix as H
from lab.runner import portfolio as pf
from lab.runner import protect as P
from lab.runner.reference import Costs
from lab.runner.steady import panel_hash

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
PLAN = HERE / "PLAN.md"
SCRIPT = "run.py"
STUDY = "buy-the-dip-steady"
DEFAULT_OUT = REPO / "results" / STUDY
DEFAULT_CATALOG = REPO / "data" / "catalog"

INTERVAL = "1d"
LAST_CLOSE = H.LAST_CLOSE  # 2023-01-01 00:00 UTC, the last train close (section 3)
SNAPSHOT_ID = "6914f1d7a5c206c8"  # section 3 (BTD's amendment R3 catalog): enforced
BARS_SHA256 = "c67450287f71e0f647eaed7f78c6a54619026023ba1ae4f9c2c471236c2f4fb9"  # section 3: enforced
PANEL_HASHES = {
    "KRAKEN": "355aabe22c8a9a8173db6bd954cb7a8c43dd65b2211c04bfe21f509a4572ebc6",
    "BINANCE": "2c1a42572f08935523f6edf284edf3bd44d8d8f5bc2293a36693f3aeb6c57587",
}
ROWS = {"KRAKEN": 2190, "BINANCE": 1963}  # section 3
TRACKED_FILES = ("decision.json", "summary.csv", "runs.csv.gz")  # a run's tracked copies (RUNLOG.jsonl is shared)
MAX_AMENDMENTS = 2  # stop rule 6
CPU_MINUTES_MAX = 240.0  # stop rule 7
BUDGET = 0.35  # stop rule 8: a real run refuses another budget as read
TIMING_REPS = 20
TIMING_REPS_FAST = 3
TIMING_CEILING = 0.25  # A1: the ceiling with the most room to buy
TIMING_START = "A"  # A1: the all-USDC start, f 0.50
TIMING_BUSY = (0.10, 0.05, 0.10, 1.00)  # A1: the most lines and the shallowest trigger (section 7)
TIMING_ROWS = 731  # a 24-month window
TIMING_SEED = 21  # A1's synthetic panels (timing and bytes per row)
STRESS = 2.0  # section 3: Costs.from_yaml(capital_usd=D).stressed(2.0)
CONFIG_FILES = ("config/costs.yaml", "config/splits.yaml", "config/risk_levels.yaml")
BOOK_CHECK_EVERY = 9  # section 10: the book of coin units and cash on every 9th run of a block
COMMIT_LIMIT_BYTES = 45_000_000  # section 14: above this the committed runs.csv.gz is the decision pool only
GZIP_LEVEL = 9
LABEL = (
    "SCOUTING, costs as config/costs.yaml holds them, train years 2017-2022, reference engine with dollar buys "
    "(lab/runner/dollars.py) and a crypto ceiling; claims no edge"
)
START_LETTERS = ("A", "B", "C", "D")  # section 4: dipsteady.starts(c) in this order
READING_CODES = {DS.TRIM: "trim", DS.STOP: "stop"}
O1_PHRASES = {  # stop rule 9: the O1 item's phrases, each equal to READINGS_PINNED[key]
    "decision_reading": "Decision reading",
    "fall_measure": "Fall measure",
    "ceiling_fixes": "Ceiling fixes",
}
SECTION_13_HEADING = "## 13. Allowed range (`risk-officer`, 2026-12-09, candidate, set before any result)"

# The pools of each stage (section 7): (source, cost, wallet, reading)
STAGE_POOLS = {
    1: (("KRAKEN", "1x", DS.DEPOSIT, DS.TRIM),),
    2: (
        ("BINANCE", "1x", DS.DEPOSIT, DS.TRIM),
        ("KRAKEN", "2x", DS.DEPOSIT, DS.TRIM),
        ("KRAKEN", "1x", DS.SMALL_DEPOSIT, DS.TRIM),
    ),
    3: (("KRAKEN", "1x", DS.DEPOSIT, DS.STOP),),
}
STAGES = (1, 2, 3)

INTERPRETATIONS = {
    **{f"dipsteady.{k}": v for k, v in DS.READINGS_PINNED.items()},
    "stages": "Section 7's runs in three stages: stage 1 the decision pool (trim, Kraken 1x, 5,000 USD: per ceiling, "
    "start and window 54 dip runs, their 54 dca-same and 54 lump-same twins and 1 hold run), stage 2 the other three "
    "fit pools (trim dip runs only: Binance 1x, Kraken 2x, Kraken 1x at 500 USD, each at 5,000 USD but the last), "
    "stage 3 the other reading (stop buying only, Kraken 1x, 5,000 USD: dip runs and hold). Each stage's count is "
    "checked when it ends",
    "fast": "--fast is section 7's dry-run grid: BTD's four --fast settings, starts A and D, ceilings 0.10 and 0.20, "
    "Kraken windows 0, 24 and 48, Binance 8 and 48, both readings, both wallets and both cost levels (344 runs). The "
    "rules run on it mechanically; the boom pool then keeps fewer than 12 windows and is MISSING. The grid in use is "
    "in start.json",
    "time": "--time (amendment A1) runs on synthetic bars only: the medians over its repetitions of each kind of run "
    "(dip, dca, lump, hold) with every check and measure of a real run, the book included, on a 731-row window of "
    "make_panel(synthetic_market(2190, seed=21)), at ceiling 0.25, start A, trim, the busiest setting (Y 0.10, Z "
    "0.05, X 0.10, M 1.00); the projection charges each of the plan's runs at its kind's median and the about 200 "
    "Monte Carlo reruns at a dip run plus one mc_fall. It then runs the --fast grid on synthetic seed 21 in this "
    "process (no file written but timing.json) and measures runs.csv.gz's bytes per row, and the projected size of "
    "the plan's full table against section 14's 45 MB. A real run repeats the timing (not the bytes) at start and "
    "refuses above 240 CPU-minutes (stop rule 7); dry runs record it and never refuse on it",
    "dirty": "A dirty git tree (git status --porcelain --untracked-files=all prints anything) refuses real runs only",
    "run0": "A real run 0 refuses when results/buy-the-dip-steady/ exists; a dry run 0 refuses when <out>/run<j>/ "
    "exists",
    "same_kind_of_run": "--amendment k refuses unless every earlier run has the same data (real or synthetic) and "
    "--fast setting",
    "runlog": "A run number the RUNLOG already holds for the same data (any line) is refused. Besides the start line "
    "(which records --fast), an event line is appended when a run completes, stops or crashes",
    "previous_run": "BTD's reading after its #94 and #95: --amendment k reads each earlier run j from "
    "run<j>/start.json when it exists, else from the RUNLOG, and holds both routes to one reading: the RUNLOG must "
    "hold exactly one start line of run j and exactly one ending line ('complete', 'stop rule N' or 'crashed'), both "
    "with this run's data; run j must be this run's kind (data and --fast); a 'complete' run's tracked copies must "
    "exist; when start.json exists every RUNLOG start line of run j must agree with it. A run with no ending line is "
    "refused either way. The start record keeps each earlier run's ending, lines and tracked copies' SHA-256, and the "
    "copies are hashed again at the end (stop rule 5)",
    "tracked_copies": "Run 0's tracked decision.json, summary.csv and runs.csv.gz are in this folder; amendment run k "
    "writes its own to run<k>/ in this folder (dry runs: <out>/tracked/run<k>/), so no run overwrites run 0's "
    "records. The RUNLOG stays one file",
    "snapshot": "Section 3: the catalog's bars hash must be c6745028... and its snapshot id 6914f1d7a5c206c8, and the "
    "panel hashes and row counts section 3's, for every run (all enforced)",
    "costs": "Costs.from_yaml(capital_usd=D) at D = 5,000 USD (1x) and its stressed(2.0) (2x), and at D = 500 USD "
    "(1x), as config/costs.yaml holds them at the run",
    "limits": "Stop rule 8: risk_limits('steady') must give min_cash exactly 0.20 and max_coin exactly 0.60 (any run, "
    "else refused) and max_drawdown_budget exactly 0.35 (a real run, else refused); a dry run records the budget as "
    "read and the rules use it. A dry run whose budget is not a number records the decisions as MISSING. Every start "
    "of every ceiling (and of the grid in use) must pass check_targets with min_cash = its L_c, max_coin as read and "
    "h = 0.02",
    "amendment_guard": "Stop rule 9 on every real run (run 0 as the plan says, and amendment runs, which come after "
    "it): section 12's amendments list runs from the line starting '**Amendments**' to the line starting '## 13.'; it "
    "holds exactly one item whose first line starts '- **O1 (2026-' and exactly one starting '- **A1 (2026-' (an item "
    "is that line and the indented lines after it, blank lines inside included, as keep-risk-steady's "
    "amendment_items); the O1 item holds each of 'Decision reading: <x>.', 'Fall measure: <x>.' and 'Ceiling fixes: "
    "<x>.' exactly once, x equal to READINGS_PINNED (word for word, case included); the A1 item holds 'A1 projection: "
    "<x> CPU-minutes.' exactly once with x a plain decimal number (digits with an optional fraction: no sign, no "
    "underscore, no exponent, not nan or inf) above 0 and at most 240; neither item holds 'to be written' (any case); "
    "exactly one line starts '## 13.' and it is SECTION_13_HEADING, and section 13 (to the line starting '## 14.') "
    "holds no 'to be filled' (any case). Dry runs are exempt",
    "config_hash": "The config hash covers section 10's list (dipsteady.py, dipbuy.py, dollars.py, protect.py, "
    "portfolio.py, holdmix.py, reference.py, trend.py, lab/validation/*.py, panel.py, catalog.py, external.py, "
    "loaders.py, interface.py, steady.py, lab/config.py, config's three yaml files, pyproject.toml, uv.lock, this "
    "script and PLAN.md) and the pinned values; the run stops if any hashed file changes during the run",
    "stop_rule_3": "The loader is wrapped: a close after 2023-01-01 00:00 UTC stops the run before load_panel sees it "
    "(load_panel refuses it too); a tz-naive index is read as UTC. Recorded in summary.json and the RUNLOG",
    "data_stops": "load_panel refusing the bars, a row count other than 2190 / 1963, another panel hash (real data), or "
    "a 24-month window whose closes are not all present (2018-01-13 is Kraken's one pinned missing close): stop rule "
    "2, before any backtest",
    "failures": "A run that raises (other than a consistency stop) is logged as failed with its error text and "
    "traceback, and the grid goes on; a failed dip run's twins are logged as failed too (their total is the dip run's); "
    "a failed run's measures are NaN (counts included), so sums and medians skip it, and every rule that needs it is "
    "MISSING (stop rule 4)",
    "consistency": "Stop rule 5 in each run: dipsteady.check_run (every order's nominal targets with its floor, trim's "
    "fix exactly at a breach of the fix floor, the minimum, each buys row adding up to its due); dipbuy's reasons and "
    "Steady-limit targets (check_order_targets); the step's book against the run's own returns (check_values); R3's "
    "dollar checks (dollars.check_dollars); each dip run's triggers, crossings and re-arms against the one-pass "
    "recompute (check_events); each twin's total against its dip run's, and a twin of a dip run whose ordered total is "
    "0 against hold bit for bit (check_twin); the book of coin units and cash (dollars.check_book) on every 9th run "
    "of a block; the fee check of every run (holdmix.money_metrics); an all-cash hold (s0 = 0) with no order and equal "
    "bit for bit across the ceilings of its block. After each stage the counts; after the grid every dip run's "
    "events_hash equal across ceilings, starts' s0, readings, wallets and costs; after the decision the Monte Carlo "
    "reruns' F bit for bit; at the end every hashed file and every earlier run's tracked copies hashed again",
    "events": "Section 10's events check groups the completed dip runs by (source, f, Y, Z, X, M, window) and requires "
    "one events_hash in each group",
    "compare": "Stage 1's dip runs carry T_dca, T_lump, T_hold and G (dipbuy.compare_twins); stage 3's dip runs carry "
    "T_hold only (v_end / hold's v_end - 1, its hold run in the same block), the others NaN; stage 2's none",
    "monte_carlo": "D3's Monte Carlo falls: dipsteady.mc_runs on the four trim fit pools (the default's decision-pool "
    "runs and each ceiling's run with the largest W), in that order; each is rerun from scratch in this process after "
    "the decision, its F must equal the logged F bit for bit (else stop rule 5), and mc_fall is taken on its returns",
    "other_reading": "The other reading's D1 runs on its one pool (Kraken 1x, 5,000 USD, stop buying only) as a "
    "description; its per-ceiling table's 'at the default' is theta* of the trim headline, so both tables describe the "
    "same setting",
    "summary_csv": "summary.csv: one row per pool, reading, ceiling, setting and start, in the pinned order (the four "
    "trim fit pools in POOLS' order, then the decision pool's stop-buying-only rows): windows, failed runs, W (the "
    "largest F; NaN when a run failed) and the first window that gave it, Q (90th percentile of F), active windows "
    "(an order sent), the setting's usability at that ceiling on that pool (dipsteady.usability), and over the "
    "completed runs the medians of delta_sent, T_dca, G and fixes, the largest busiest_orders_30d, and the sums of "
    "held_legs and held_usd. No Sharpe column",
    "runs_csv": "runs.csv.gz: one row per run (CSV_COLUMNS: the keys, status, F and section 14's measures; no Sharpe, "
    "end value or total return), floats as %.6g, gzip level 9 with mtime 0 (byte-identical for workers 1 and 2). If "
    "the full table compresses above 45,000,000 bytes, the tracked copy is stage 1's rows only and decision.json "
    "records the full table's rows, bytes and SHA-256; the full table is always in run<k>/",
    "parallel": "Workers are forked processes (multiprocessing 'fork'; start.json records the platform); rows are "
    "sorted by a pinned key, so the outputs do not depend on the number of workers",
    "logging": "Each block's tables (runs, failures) are written to run<k>/blocks/ as soon as the block returns, so a "
    "stop, a crash or a killed process keeps every block computed so far. A block that stops is not written (its stop "
    "names the run); with 2 workers, blocks already running when another block stops finish and are written too. "
    "After each stage both tables are written to run<k>/ before its count",
    "boom": "D2's boom pool: the decision pool's windows without those overlapping BTC's best calendar year, ranked on "
    "Kraken's closes (holdmix.year_returns of the Kraken panel, written to start.json before any backtest)",
    "year": "The 'year of each window's first close' is the calendar year of the window's first close",
}


class Refusal(Exception):
    """A start guard refused: nothing was run (exit code 2)."""


class Stop(Exception):
    """A stop rule fired after the start (exit code 3)."""

    def __init__(self, rule: str, message: str):
        super().__init__(f"stop rule {rule}: {message}")
        self.rule = rule


# ------------------------------------------------------------------------------------------------ the grid


def _all_windows(source: str) -> tuple[int, ...]:
    return tuple(k for k, _, _ in P.rolling_windows(source))


def start_of(c: float, letter: str) -> tuple[float, float]:
    """Start ``letter`` (A to D) at ceiling ``c``: ``dipsteady.starts(c)``'s (s0, f)."""
    return DS.starts(c)[START_LETTERS.index(letter)]


@dataclass(frozen=True)
class Grid:
    """What a run covers: the ceilings, the settings (Y, Z, X, M), the starts (letters A to D) and the windows per
    source (Kraken's serve the Kraken pools, Binance's the Binance pool)."""

    ceilings: tuple[float, ...]
    settings: tuple[tuple[float, float, float, float], ...]
    starts: tuple[str, ...]
    windows: Mapping[str, tuple[int, ...]]
    name: str = "plan"

    @property
    def decidable(self) -> bool:
        return (
            bool(self.ceilings)
            and bool(self.settings)
            and bool(self.starts)
            and all(self.windows.get(s) for s in H.SOURCES)
        )

    def record(self) -> dict:
        return jsonable({**asdict(self), "decidable": self.decidable, "counts": expected_counts(self)})


PLAN_GRID = Grid(
    ceilings=DS.CEILINGS,
    settings=tuple(tuple(s) for s in DS.SETTINGS),
    starts=START_LETTERS,
    windows={s: _all_windows(s) for s in H.SOURCES},
)
FAST = Grid(
    ceilings=(0.10, 0.20),
    settings=(
        (0.10, 0.05, 0.10, 1.00),
        (0.10, 0.10, 0.25, 0.50),
        (0.20, 0.20, 0.10, 0.25),
        (0.30, 0.05, 0.25, 1.00),
    ),
    starts=("A", "D"),
    windows={"KRAKEN": (0, 24, 48), "BINANCE": (8, 48)},
    name="fast",
)


def expected_counts(grid: Grid) -> dict:
    """Section 7's counts for ``grid``. Per (ceiling, start, window): stage 1 has 3 runs per setting and a hold run,
    stage 2 one per setting in each of its three pools, stage 3 one per setting and a hold run. For the plan's grid:
    127,792 + 120,096 + 43,120 = 291,008 (204,768 dip, 42,336 dca, 42,336 lump, 1,568 hold); for --fast 344."""
    n_set = len(grid.settings)
    units = len(grid.ceilings) * len(grid.starts)
    nk, nb = len(grid.windows.get("KRAKEN", ())), len(grid.windows.get("BINANCE", ()))
    stage1 = (3 * n_set + 1) * units * nk
    stage2 = n_set * units * (nb + nk + nk)
    stage3 = (n_set + 1) * units * nk
    return {
        "stage1": stage1,
        "stage2": stage2,
        "stage3": stage3,
        "total": stage1 + stage2 + stage3,
        "dip": n_set * units * (nk + nb + nk + nk + nk),
        "dca": n_set * units * nk,
        "lump": n_set * units * nk,
        "hold": units * nk * 2,
    }


def pinned_values() -> dict:
    """The pinned values of the config hash."""
    return jsonable(
        {
            "grid": asdict(PLAN_GRID),
            "fast": asdict(FAST),
            "windows": {s: P.rolling_windows(s) for s in H.SOURCES},
            "missing_closes": H.MISSING_CLOSES,
            "cash_floors": DS.CASH_FLOORS,
            "start_shares": DS.START_SHARES,
            "starts": {c: DS.starts(c) for c in DS.CEILINGS},
            "min_swap_usd": DS.MIN_SWAP_USD,
            "deposits": (DS.DEPOSIT, DS.SMALL_DEPOSIT),
            "headroom": DB.HEADROOM,
            "limits": {"min_cash": DS.STEADY_MIN_CASH, "max_coin": DS.STEADY_MAX_COIN, "budget": BUDGET},
            "stage_pools": STAGE_POOLS,
            "pools": DS.POOLS,
            "thresholds": thresholds(),
            "stress": STRESS,
            "snapshot_id": SNAPSHOT_ID,
            "bars_sha256": BARS_SHA256,
            "panel_hashes": PANEL_HASHES,
            "rows": ROWS,
            "last_close": LAST_CLOSE,
            "book_check_every": BOOK_CHECK_EVERY,
            "commit_limit_bytes": COMMIT_LIMIT_BYTES,
            "tracked_files": TRACKED_FILES,
            "o1_phrases": O1_PHRASES,
            "section_13_heading": SECTION_13_HEADING,
            "readings": DS.READINGS_PINNED,
            "interpretations": INTERPRETATIONS,
        }
    )


def thresholds() -> dict:
    return {
        "FIT": "a ceiling FAILS if a completed dip run of it has F > b in any fit pool; else MISSING if a run failed; "
        "else FITS",
        "ACTIVE": "2 * windows with an order sent >= windows",
        "TIE_TOL": DS.TIE_TOL,
        "PERCENTILE": DS.PERCENTILE,
        "BOOM_MIN_WINDOWS": DS.BOOM_MIN_WINDOWS,
        "MC": {"block": DS.MC_BLOCK, "sims": DS.MC_SIMS, "seed": DS.MC_SEED, "percentile": DS.MC_PERCENTILE},
        "BUSY_DAYS": DS.BUSY_DAYS,
        "CPU_MINUTES_MAX": CPU_MINUTES_MAX,
    }


# ------------------------------------------------------------------------------------- hashing, git, json


def frozen_paths() -> list[str]:
    """The repo-relative files of the config hash (section 10; INTERPRETATIONS["config_hash"]), sorted."""
    validation = {p.relative_to(REPO).as_posix() for p in (REPO / "lab" / "validation").glob("*.py")}
    return sorted(
        validation
        | {
            "research/buy-the-dip-steady/PLAN.md",
            "research/buy-the-dip-steady/run.py",
            "lab/runner/dipsteady.py",
            "lab/runner/dipbuy.py",
            "lab/runner/dollars.py",
            "lab/runner/protect.py",
            "lab/runner/holdmix.py",
            "lab/runner/portfolio.py",
            "lab/runner/reference.py",
            "lab/runner/trend.py",
            "lab/runner/interface.py",
            "lab/runner/steady.py",
            "lab/data/panel.py",
            "lab/data/catalog.py",
            "lab/data/external.py",
            "lab/data/loaders.py",
            "lab/config.py",
            *CONFIG_FILES,
            "pyproject.toml",
            "uv.lock",
        }
    )


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_hashes(config_dir: Path | None = None) -> dict[str, str]:
    """SHA-256 of every hashed file; the three ``config/*.yaml`` files are read from ``config_dir`` (the files the
    run uses; default ``config/``) under their ``config/`` names."""
    cfg = Path(config_dir) if config_dir is not None else CONFIG_DIR
    return {
        rel: sha256_file(cfg / Path(rel).name if rel in CONFIG_FILES else REPO / rel) for rel in frozen_paths()
    }


def config_hash(hashes: Mapping[str, str]) -> str:
    """SHA-256 over a JSON blob of the per-file hashes (sorted by path) and the pinned values."""
    blob = json.dumps({"files": dict(sorted(hashes.items())), "pinned": pinned_values()}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


def git_state(repo: Path = REPO) -> dict:
    """``commit`` (HEAD), ``dirty`` (``git status --porcelain --untracked-files=all`` prints anything; git-ignored
    files do not count) and the first porcelain lines."""

    def run(*args: str) -> str:
        res = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)} failed in {repo}: {res.stderr.strip()}")
        return res.stdout

    commit = run("rev-parse", "HEAD").strip()
    changes = [line for line in run("status", "--porcelain", "--untracked-files=all").splitlines() if line]
    return {"commit": commit, "dirty": bool(changes), "changes": changes[:50]}


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def jsonable(x):
    """Plain JSON types: numpy scalars and arrays, timestamps, tuples; NaN, inf and NaT become None."""
    if isinstance(x, Mapping):
        return {str(k): jsonable(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [jsonable(v) for v in x]
    if isinstance(x, np.ndarray):
        return jsonable(x.tolist())
    if isinstance(x, np.bool_ | bool):
        return bool(x)
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, float | np.floating):
        return float(x) if math.isfinite(float(x)) else None
    if x is pd.NaT:
        return None
    if isinstance(x, pd.Timestamp | np.datetime64):
        ts = pd.Timestamp(x)
        return None if pd.isna(ts) else ts.isoformat()
    return x


def json_text(obj) -> str:
    return json.dumps(jsonable(obj), indent=1, sort_keys=True) + "\n"


def write_bytes(path: Path, data: bytes) -> None:
    """Write through a temporary file, so a crash never leaves half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def write_text(path: Path, text: str) -> None:
    write_bytes(path, text.encode())


def write_json(path: Path, obj) -> None:
    write_text(path, json_text(obj))


def write_parquet(frame: pd.DataFrame, path: Path) -> None:
    """Write through a temporary file, so a crash never leaves half a table."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    frame.to_parquet(tmp, index=False)
    tmp.replace(path)


def append_runlog(path: Path, entry: Mapping) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as fh:
        fh.write(json.dumps(jsonable(entry), sort_keys=True) + "\n")


def runlog_entries(path: Path) -> list[dict]:
    path = Path(path)
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def tracked_dir(out: Path, synthetic: bool) -> Path:
    """Where the tracked files go: this folder for real runs, ``<out>/tracked`` for dry runs."""
    return Path(out) / "tracked" if synthetic else HERE


def runlog_path(out: Path, synthetic: bool) -> Path:
    return tracked_dir(out, synthetic) / "RUNLOG.jsonl"


def copies_dir(out: Path, synthetic: bool, k: int) -> Path:
    """Run ``k``'s tracked copies (INTERPRETATIONS["tracked_copies"]): the tracked folder for run 0, its ``run<k>/``
    for amendment run k, so no run overwrites an earlier run's copies."""
    base = tracked_dir(out, synthetic)
    return base if k == 0 else base / f"run{k}"


def copies_hashes(out: Path, synthetic: bool, k: int) -> dict[str, str | None]:
    """SHA-256 of run ``k``'s tracked copies (None for a missing one)."""
    folder = copies_dir(out, synthetic, k)
    return {name: sha256_file(folder / name) if (folder / name).is_file() else None for name in TRACKED_FILES}


# ------------------------------------------------------------------------------- the plan (stop rule 9)


def amendments_list(plan_text: str) -> str | None:
    """Section 12's amendments list: from the line starting ``**Amendments**`` to the line starting ``## 13.``."""
    start = re.search(r"^\*\*Amendments\*\*", plan_text, re.MULTILINE)
    end = re.search(r"^## 13\.", plan_text, re.MULTILINE)
    if start is None or end is None or end.start() < start.start():
        return None
    return plan_text[start.end() : end.start()]


def amendment_items(section: str, prefix: str) -> list[str]:
    """The items of ``section`` whose first line starts with ``prefix``: that line and every indented line after it
    (blank lines inside the item included) up to the next line that starts at the line's start."""
    lines = section.splitlines()
    out = []
    for i, line in enumerate(lines):
        if line.startswith(prefix):
            item = [line]
            for later in lines[i + 1 :]:
                if later.strip() and not later[:1].isspace():
                    break
                item.append(later)
            out.append("\n".join(item).rstrip())
    return out


def amendment_row_present(plan_text: str, k: int) -> bool:
    """Section 12's amendments list holds a line starting with ``- **Amendment run k``."""
    section = amendments_list(plan_text)
    if section is None:
        return False
    return bool(re.search(rf"^- \*\*Amendment run {k}\b", section, re.MULTILINE))


def prior_amendments(plan_text: str) -> dict:
    """Stop rule 9 (INTERPRETATIONS["amendment_guard"]): amendments O1 and A1 recorded as the plan pins them, O1's
    readings equal to ``READINGS_PINNED`` and section 13 filled; else :class:`Refusal`."""
    section = amendments_list(plan_text)
    if section is None:
        raise Refusal("stop rule 9: PLAN.md has no amendments list ('**Amendments**' .. '## 13.')")
    items = {name: amendment_items(section, f"- **{name} (2026-") for name in ("O1", "A1")}
    for name, found in items.items():
        if len(found) != 1:
            raise Refusal(
                f"stop rule 9: section 12's amendments list needs exactly one item starting '- **{name} (2026-'; "
                f"found {len(found)}"
            )
        if "to be written" in found[0].lower():
            raise Refusal(f"stop rule 9: amendment {name} still says 'to be written'")
    o1 = items["O1"][0]
    readings = {}
    for key, words in O1_PHRASES.items():
        got = re.findall(rf"{re.escape(words)}: ([^.\n]*)\.", o1)
        want = DS.READINGS_PINNED[key]
        if got != [want]:
            raise Refusal(
                f"stop rule 9: amendment O1 must hold '{words}: {want}.' exactly once (READINGS_PINNED[{key!r}]); "
                f"found {got}"
            )
        readings[key] = got[0]
    got = re.findall(r"A1 projection: (\S+) CPU-minutes\.", items["A1"][0])
    if len(got) != 1:
        raise Refusal(f"stop rule 9: amendment A1 must hold 'A1 projection: <x> CPU-minutes.' once; found {got}")
    if re.fullmatch(r"[0-9]+(\.[0-9]+)?", got[0]) is None:  # float() would also take '-5', '1_0', 'nan' and '1e2'
        raise Refusal(f"stop rule 9: amendment A1's projection {got[0]!r} is not a number (digits, an optional fraction)")
    projection = float(got[0])
    if projection <= 0.0:
        raise Refusal(f"stop rule 9: amendment A1's projection {got[0]} CPU-minutes is not above 0")
    if projection > CPU_MINUTES_MAX:
        raise Refusal(
            f"stop rule 9: amendment A1's projection {got[0]} CPU-minutes is not at most {CPU_MINUTES_MAX:g}"
        )
    headings = [line for line in plan_text.splitlines() if line.startswith("## 13.")]
    if headings != [SECTION_13_HEADING]:
        raise Refusal(f"stop rule 9: section 13's heading must be exactly {SECTION_13_HEADING!r}; found {headings}")
    start = plan_text.index(SECTION_13_HEADING)
    end = re.search(r"^## 14\.", plan_text[start:], re.MULTILINE)
    section_13 = plan_text[start : start + end.start()] if end is not None else plan_text[start:]
    if "to be filled" in section_13.lower():
        raise Refusal("stop rule 9: section 13 still says 'to be filled'")
    return {"readings": readings, "a1_projection": projection, "o1": o1, "a1": items["A1"][0]}


# ------------------------------------------------------------------------------------------- start guards


def _inside(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


def check_out_dir(out: Path) -> None:
    """A dry run (or the timing) never writes into results/buy-the-dip-steady or anywhere in the repo."""
    where = Path(out).resolve()
    if _inside(where, DEFAULT_OUT.resolve()) or _inside(where, REPO.resolve()):
        raise Refusal(
            f"--out-dir {out}: a synthetic dry run never writes into {DEFAULT_OUT} or inside the repo; use a "
            "scratch folder"
        )


def check_real_paths(out: Path, config_dir: Path | None, catalog_dir: Path) -> None:
    """A real run writes only to results/buy-the-dip-steady and reads only config/ and data/catalog/."""
    if Path(out).resolve() != DEFAULT_OUT.resolve():
        raise Refusal(f"--out-dir {out}: a real run writes only to {DEFAULT_OUT}")
    if config_dir is not None and Path(config_dir).resolve() != (REPO / "config").resolve():
        raise Refusal(f"--config-dir {config_dir}: a real run reads config/ only")
    if Path(catalog_dir).resolve() != DEFAULT_CATALOG.resolve():
        raise Refusal(f"--catalog-dir {catalog_dir}: a real run reads only {DEFAULT_CATALOG} (PLAN.md section 3)")


def check_layout(out: Path, k: int, synthetic: bool) -> None:
    """Stop rule 6's start refusals for run ``k`` (0 = run 0)."""
    out = Path(out)
    if k == 0:
        if not synthetic and out.exists():
            raise Refusal(f"{out} exists: run 0 runs once (stop rule 6). A rerun is --amendment k")
        if out.is_dir() and any(re.fullmatch(r"run\d+", p.name) for p in out.iterdir()):
            raise Refusal(f"{out} already holds a run folder: run 0 runs once (stop rule 6)")
        return
    if not 1 <= k <= MAX_AMENDMENTS:
        raise Refusal(f"--amendment {k}: amendment runs are numbered 1..{MAX_AMENDMENTS} (stop rule 6)")
    if (out / f"run{k}").exists():
        raise Refusal(f"--amendment {k}: {out / f'run{k}'} exists (a run is never resumed: stop rule 6)")


ENDINGS = re.compile(r"complete|crashed|stop rule \d+")  # the events run() appends when a run ends


def runlog_run(log: Path, j: int, data: str) -> dict | None:
    """Run ``j`` as the RUNLOG records it: its one start line and its one event line, which must be an ending
    (:data:`ENDINGS`), both with ``data``; None otherwise."""
    lines = [
        e for e in runlog_entries(log) if e.get("script") == SCRIPT and e.get("run") == j and e.get("data") == data
    ]
    starts = [e for e in lines if "event" not in e]
    events = [e for e in lines if "event" in e]
    if len(starts) != 1 or len(events) != 1 or not ENDINGS.fullmatch(str(events[0]["event"])):
        return None
    return {"start": starts[0], "end": events[0]}


def runlog_starts(log: Path, j: int) -> list[dict]:
    """Every RUNLOG start line of run ``j`` of this script, whatever its data."""
    return [e for e in runlog_entries(log) if e.get("script") == SCRIPT and e.get("run") == j and "event" not in e]


def check_earlier_runs(out: Path, k: int, data: str, fast: bool, synthetic: bool) -> list[dict]:
    """Every earlier run exists, ended and was the same kind of run (INTERPRETATIONS["previous_run"]). Returns what
    the start record keeps of each."""
    log = runlog_path(out, synthetic)
    earlier = []
    for j in range(k):
        path = Path(out) / f"run{j}" / "start.json"
        lines = runlog_run(log, j, data)
        if path.is_file():
            try:
                start = json.loads(path.read_text())
                seen = (start["data"], bool(start["fast"]))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise Refusal(f"--amendment {k}: cannot read run {j}'s start record {path}: {exc!r}") from exc
            read_from = "start.json"
            logged = [(e.get("data"), bool(e.get("fast", False))) for e in runlog_starts(log, j)]
            if any(entry != seen for entry in logged):
                raise Refusal(
                    f"--amendment {k}: run {j}'s start record {path} says a {seen[0]} run (fast {seen[1]}), but {log} "
                    f"records its start as {', '.join(f'{d} (fast {f})' for d, f in logged)}: the two records "
                    "disagree (INTERPRETATIONS['previous_run'])"
                )
        elif lines is not None:
            seen = (data, bool(lines["start"].get("fast", False)))
            read_from = "RUNLOG"
        else:
            raise Refusal(
                f"--amendment {k}: {path} does not exist, and {log} holds no single start line and ending line "
                f"('complete', 'stop rule N' or 'crashed') of {data} run {j} (INTERPRETATIONS['previous_run'])"
            )
        if seen != (data, fast):
            raise Refusal(
                f"--amendment {k}: run {j} was a {seen[0]} run (fast {seen[1]}); this one is {data} (fast {fast})"
            )
        if lines is None:
            raise Refusal(
                f"--amendment {k}: {path} exists, but {log} holds no single start line and ending line ('complete', "
                f"'stop rule N' or 'crashed') of {data} run {j}: a run with no ending line is still running or was "
                "killed before it could write one; a killed run needs its ending recorded first, as a dated "
                "'crashed' line (INTERPRETATIONS['previous_run'])"
            )
        missing = [n for n, h in copies_hashes(out, synthetic, j).items() if h is None]
        if lines["end"]["event"] == "complete" and missing:
            raise Refusal(
                f"--amendment {k}: run {j} completed, but its tracked {', '.join(missing)} "
                f"{'is' if len(missing) == 1 else 'are'} not in {copies_dir(out, synthetic, j)}"
            )
        earlier.append(
            {
                "run": j,
                "read_from": read_from,
                "event": lines["end"]["event"],
                "runlog": lines,
                "tracked_dir": str(copies_dir(out, synthetic, j)),
                "tracked_sha256": copies_hashes(out, synthetic, j),
            }
        )
    return earlier


def check_runlog(path: Path, k: int, data: str) -> None:
    for line in runlog_entries(path):
        if line.get("script") == SCRIPT and line.get("run") == k and line.get("data") == data:
            raise Refusal(
                f"{path} already records {data} run {k} ({line.get('utc')}): a deleted run is not rerun under its "
                "number (stop rule 6)"
            )


def read_snapshot(catalog_dir: Path, synthetic: bool) -> dict:
    """``snapshot_id`` and ``bars_content_sha256`` from ``SNAPSHOT.json`` (metadata only, no bar). A real run refuses
    another bars hash or snapshot id than section 3's (stop rule 2). Dry runs read nothing."""
    if synthetic:
        return {"snapshot_id": "synthetic", "bars_content_sha256": "synthetic", "plan_snapshot_id": SNAPSHOT_ID}
    path = Path(catalog_dir) / catalog.SNAPSHOT_FILE
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise Refusal(f"cannot read {path}: {exc}") from exc
    snap = {"snapshot_id": data.get("snapshot_id"), "bars_content_sha256": data.get("bars_content_sha256")}
    if snap["bars_content_sha256"] != BARS_SHA256:
        raise Refusal(
            f"the catalog's bars hash {snap['bars_content_sha256']!r} is not {BARS_SHA256} (PLAN.md section 3, stop "
            "rule 2)"
        )
    if snap["snapshot_id"] != SNAPSHOT_ID:
        raise Refusal(
            f"the catalog's snapshot id {snap['snapshot_id']!r} is not {SNAPSHOT_ID} (PLAN.md section 3, stop rule 2)"
        )
    snap["plan_snapshot_id"] = SNAPSHOT_ID
    return snap


def steady_limits(config_dir: Path | None, synthetic: bool) -> dict:
    """``portfolio.risk_limits("steady")``, refused unless min_cash is 0.20 and max_coin 0.60 as read, and (real
    runs) the budget 0.35 (stop rule 8)."""
    try:
        limits = pf.risk_limits("steady", config_dir)
    except (ValueError, OSError) as exc:
        raise Refusal(f"risk_limits('steady') does not read: {exc}") from exc
    got = (limits["min_cash"], limits["max_coin"])
    if got != (DS.STEADY_MIN_CASH, DS.STEADY_MAX_COIN):
        raise Refusal(
            f"stop rule 8: the steady level's limits as read are min_cash {got[0]!r} and max_coin {got[1]!r}, not "
            f"{DS.STEADY_MIN_CASH} and {DS.STEADY_MAX_COIN}"
        )
    if not synthetic and limits["max_drawdown_budget"] != BUDGET:
        raise Refusal(
            f"stop rule 8: the steady budget as read is {limits['max_drawdown_budget']!r} "
            f"({limits['max_drawdown_budget_pct']!r}), not {BUDGET}"
        )
    return limits


def check_starts(grid: Grid, limits: Mapping) -> None:
    """Every start of every ceiling (the plan's and the grid's) passes ``check_targets`` with min_cash = L_c, max_coin
    as read and h = 0.02 (section 4)."""
    try:
        for c in sorted({*DS.CEILINGS, *grid.ceilings}):
            for s0, f in DS.starts(c):
                pf.check_targets(
                    *DB.start_targets(s0, f),
                    min_cash=DS.CASH_FLOORS[c],
                    max_coin=limits["max_coin"],
                    headroom=DB.HEADROOM,
                )
    except ValueError as exc:
        raise Refusal(f"a start wallet fails check_targets with its ceiling's cash floor (section 4): {exc}") from exc


def cost_models(config_dir: Path | None) -> dict[tuple[str, float], Costs]:
    """(cost, wallet) -> ``Costs.from_yaml(capital_usd=wallet)`` (1x) or its ``stressed(2.0)`` (2x), as read."""
    path = None if config_dir is None else Path(config_dir) / "costs.yaml"
    big = Costs.from_yaml(path, capital_usd=DS.DEPOSIT)
    small = Costs.from_yaml(path, capital_usd=DS.SMALL_DEPOSIT)
    return {
        ("1x", DS.DEPOSIT): big,
        ("2x", DS.DEPOSIT): big.stressed(STRESS),
        ("1x", DS.SMALL_DEPOSIT): small,
    }


def pool_name(source: str, cost: str, wallet: float) -> str:
    return f"{source} {cost} {wallet:.0f}"


# --------------------------------------------------------------------------------------------- the timing


def timing_panel() -> pd.DataFrame:
    return pf.make_panel(synthetic_market(2190, seed=TIMING_SEED, start="2017-01-02"), snapshot_id="synthetic")


def measure_throughput(limits: Mapping, config_dir: Path | None, reps: int) -> dict:
    """A1's timing (INTERPRETATIONS["time"]): medians over ``reps`` repetitions and the projection over the plan's
    grid, the Monte Carlo reruns included."""
    panel = timing_panel()
    piece = panel.iloc[:TIMING_ROWS]
    costs = cost_models(config_dir)[("1x", DS.DEPOSIT)]
    lim = {"min_cash": limits["min_cash"], "max_coin": limits["max_coin"]}
    c = TIMING_CEILING
    start = start_of(c, TIMING_START)
    sig = DS.window_signal(DS.dip_signal(panel, start[1]), piece.index)
    seconds: dict[str, list[float]] = {k: [] for k in (*DS.KINDS, "mc")}
    shape = {}
    for _ in range(reps):
        t0 = time.perf_counter()
        hold = _hold_run(piece, costs, lim, start, c, DS.TRIM, book=True)
        t1 = time.perf_counter()
        dip = _dip_run(piece, costs, lim, start, c, DS.TRIM, TIMING_BUSY, sig, book=True)
        t2 = time.perf_counter()
        seconds["hold"].append(t1 - t0)
        seconds["dip"].append(t2 - t1)
        for kind in ("dca", "lump"):
            t3 = time.perf_counter()
            _twin_run(kind, piece, costs, lim, start, c, DS.TRIM, dip[1]["ordered_usd"], hold[0], book=True)
            seconds[kind].append(time.perf_counter() - t3)
        t4 = time.perf_counter()
        DS.mc_fall(dip[0]["ret"])
        seconds["mc"].append(time.perf_counter() - t4)
        shape = {k: dip[1][k] for k in ("ladders", "orders", "pieces", "fixes", "held_legs")}
    counts = expected_counts(PLAN_GRID)
    per = {k: float(np.median(v)) for k, v in seconds.items()}
    mc_runs = 4 * 49 + len(DS.CEILINGS)  # the default's 196 decision-pool runs and each ceiling's worst run
    grid_s = sum(counts[k] * per[k] for k in DS.KINDS)
    mc_s = mc_runs * (per["dip"] + per["mc"])
    return {
        "reps": reps,
        "rows": TIMING_ROWS,
        "ceiling": c,
        "start": TIMING_START,
        "busy": TIMING_BUSY,
        "busy_shape": shape,
        "seconds_per_run": per,
        "runs": {k: counts[k] for k in DS.KINDS},
        "mc_runs": mc_runs,
        "grid_cpu_minutes": grid_s / 60.0,
        "mc_cpu_minutes": mc_s / 60.0,
        "cpu_minutes": (grid_s + mc_s) / 60.0,
        "wall_minutes_on_2_workers": grid_s / 120.0 + mc_s / 60.0,
        "limit_cpu_minutes": CPU_MINUTES_MAX,
        "python": sys.version.split()[0],
    }


def measure_bytes(limits: Mapping, config_dir: Path | None) -> dict:
    """A1's bytes per row (INTERPRETATIONS["time"]): the --fast grid on synthetic seed 21, in this process, through
    the run's own blocks; runs.csv.gz's bytes per row and the projected size of the plan's full table."""
    loader = synthetic_bar_loader(TIMING_SEED)
    panels = {
        s: load_panel(s, INTERVAL, last_close=LAST_CLOSE, catalog_dir="unused", loader=loader) for s in H.SOURCES
    }
    lim = {"min_cash": limits["min_cash"], "max_coin": limits["max_coin"]}
    ctx = make_ctx(panels, FAST, lim, cost_models(config_dir), "synthetic", "timing")
    runs = []
    for stage in STAGES:
        blocks = run_blocks(ctx, stage, 1)
        for block in blocks:
            if "stop" in block:
                raise Stop(*block["stop"])
        runs.append(concat(blocks, "runs"))
    table = sort_rows(pd.concat(runs, ignore_index=True))
    text = csv_text(runs_csv(table))
    packed = gzip_bytes(text)
    total = expected_counts(PLAN_GRID)["total"]
    per_row = len(packed) / len(table)
    projected = per_row * total
    return {
        "grid": FAST.name,
        "rows": len(table),
        "csv_bytes": len(text.encode()),
        "gz_bytes": len(packed),
        "csv_bytes_per_row": len(text.encode()) / len(table),
        "gz_bytes_per_row": per_row,
        "plan_rows": total,
        "projected_gz_bytes": projected,
        "projected_csv_bytes": len(text.encode()) / len(table) * total,
        "limit_bytes": COMMIT_LIMIT_BYTES,
        "committed": "full" if projected <= COMMIT_LIMIT_BYTES else "decision pool only",
    }


# ------------------------------------------------------------------------------------------------ the data

SYNTHETIC_DAYS = 2191  # closes 2017-01-02 .. 2023-01-01, the Kraken grid
SYNTHETIC_FIRST = "2017-01-02"


def synthetic_bar_loader(seed: int) -> Callable:
    """A stand-in for ``lab.data.catalog.load_bars`` that serves SYNTHETIC daily bars on the plan's date grid, for dry
    runs and tests only: Kraken from close 2017-01-02 with ETH's 2018-01-13 bar missing; Binance from close 2017-08-18
    (the same bars times a small per-bar factor). Snapshot id ``"synthetic"``."""
    ids = {inst: (src, asset) for src in H.SOURCES for asset, inst in instruments(src).items()}
    market: dict[str, pd.DataFrame] = {}

    def loader(instrument, interval, start=None, end=None, catalog_dir=None) -> pd.DataFrame:
        if interval != INTERVAL or instrument not in ids:
            raise ValueError(f"synthetic loader: no {instrument!r} {interval!r} bars")
        if not market:
            market.update(synthetic_market(SYNTHETIC_DAYS, seed=seed, start=SYNTHETIC_FIRST))
        source, asset = ids[instrument]
        bars = market[asset].copy()
        bars.index = pd.DatetimeIndex(bars.index, name="ts").as_unit("us")
        if asset == "ETH":
            for missing in H.MISSING_CLOSES[source]:
                bars = bars.drop(missing)
        if source == "BINANCE":
            rng = np.random.default_rng([seed, 7, ("BTC", "ETH").index(asset)])
            factor = np.exp(rng.normal(0.0, 0.001, len(bars)))
            for col in ("open", "high", "low", "close"):
                bars[col] = bars[col].to_numpy() * factor
            bars = bars.loc[H.FIRST_CLOSE[source] :]
        if start is not None:
            bars = bars.loc[pd.Timestamp(start) :]
        if end is not None:
            bars = bars.loc[: pd.Timestamp(end)]
        bars.attrs = {
            "snapshot_id": "synthetic",
            "bar_type": catalog.bar_type(instrument, interval),
            "instrument": instrument,
        }
        return bars

    return loader


def guarded(loader: Callable | None) -> Callable:
    """The loader ``load_panel`` calls, wrapped: a close after 2023-01-01 00:00 UTC raises ``HoldoutWindowError``
    (stop rule 3) before ``load_panel`` sees the bars. ``None`` means ``lab.data.catalog.load_bars``, looked up at
    call time."""

    def call(instrument, interval, start=None, end=None, catalog_dir=None):
        inner = catalog.load_bars if loader is None else loader
        frame = inner(instrument, interval, start=start, end=end, catalog_dir=catalog_dir)
        index = getattr(frame, "index", None)
        if isinstance(index, pd.DatetimeIndex) and len(index):
            latest = index.max()
            latest = latest.tz_localize("UTC") if latest.tzinfo is None else latest
            if latest > LAST_CLOSE:
                raise HoldoutWindowError(
                    f"{instrument}: the loader returned a close {latest.isoformat()} after the last train close "
                    f"{LAST_CLOSE.isoformat()}"
                )
        return frame

    return call


def load_study_panel(source: str, *, catalog_dir: Path, config_dir: Path | None, loader: Callable | None):
    """``load_panel(source, "1d", last_close=2023-01-01 00:00 UTC)`` through :func:`guarded`; a close after
    ``LAST_CLOSE`` is stop rule 3, any other refusal of the bars stop rule 2."""
    try:
        panel = load_panel(
            source,
            INTERVAL,
            last_close=LAST_CLOSE,
            catalog_dir=catalog_dir,
            config_dir=config_dir,
            loader=guarded(loader),
        )
    except HoldoutWindowError as exc:
        raise Stop("3", f"{source}: {exc}. Nothing from it is used; report the incident to the owner") from exc
    except ValueError as exc:
        raise Stop("2", f"load_panel refused the {source} bars: {exc}") from exc
    return panel


def panel_record(panel: pd.DataFrame) -> dict:
    return {
        "rows": len(panel),
        "hash": panel_hash(panel),
        "first": panel.index[0],
        "last": panel.index[-1],
        "snapshot_id": panel.attrs["snapshot_id"],
        "missing": panel.attrs["alignment"]["missing"]["closes"],
        "dropped": {a: panel.attrs["alignment"]["dropped"][a]["closes"] for a in pf.ASSETS},
    }


def check_panel(source: str, panel: pd.DataFrame, synthetic: bool) -> None:
    """Section 3's checks (stop rule 2): the row count, on real data the panel hash; no close after the last train
    close; then every 24-month window must hold exactly its closes."""
    if len(panel) != ROWS[source]:
        raise Stop("2", f"{source}: {len(panel)} rows, expected {ROWS[source]} (PLAN.md section 3)")
    if panel.index.max() > LAST_CLOSE:
        raise Stop("3", f"{source}: a close {panel.index.max().isoformat()} after {LAST_CLOSE.isoformat()}")
    if not synthetic:
        got = panel_hash(panel)
        if got != PANEL_HASHES[source]:
            raise Stop("2", f"{source}: panel hash {got} is not {PANEL_HASHES[source]} (other bars)")
    for k, first, last in P.rolling_windows(source):
        try:
            H.window_slice(panel, first, last, missing=H.MISSING_CLOSES[source])
        except H.WindowSliceError as exc:
            raise Stop("2", f"{source} window {k}: {exc}") from exc


# ------------------------------------------------------------------------------------- the runs of a block

KEY_COLUMNS = (
    "run_id",
    "stage",
    "pool",
    "source",
    "cost",
    "wallet",
    "reading",
    "ceiling",
    "start",
    "kind",
    "Y",
    "Z",
    "X",
    "M",
    "s0",
    "f",
    "window",
    "first_close",
    "last_close",
    "rows",
    "year",
)
MEASURES = (*DB.RUN_MEASURES, *DS.NEW_MEASURES)
COMPARE_COLUMNS = ("T_dca", "T_lump", "T_hold", "G")
RUN_COLUMNS = (
    *KEY_COLUMNS,
    "status",
    "error",
    *MEASURES,
    *COMPARE_COLUMNS,
    "events_hash",
    "orders_hash",
    "snapshot_id",
    "commit",
)
FAILURE_COLUMNS = ("run_id", "stage", "pool", "reading", "window", "error", "traceback")
TIME_COLUMNS = ("first_close", "last_close")
INT_COLUMNS = ("stage", "window", "rows", "year")
TEXT_COLUMNS = (
    "run_id",
    "pool",
    "source",
    "cost",
    "reading",
    "start",
    "kind",
    "status",
    "error",
    "events_hash",
    "orders_hash",
    "snapshot_id",
    "commit",
)
CSV_COLUMNS = (
    "run_id",
    "stage",
    "pool",
    "reading",
    "ceiling",
    "start",
    "kind",
    "Y",
    "Z",
    "X",
    "M",
    "s0",
    "f",
    "window",
    "status",
    "F",
    "delta",
    "delta_sent",
    "T_dca",
    "T_lump",
    "T_hold",
    "G",
    "c_max",
    "days_above_c",
    "fixes",
    "fix_sold_usd",
    "busiest_orders_30d",
    "busiest_fixes_30d",
    "orders",
    "held_legs",
    "buy_legs",
    "held_usd",
    "sent_usd",
    "kept_usd",
    "capped_usd",
    "blocked_usd",
    "unfilled_usd",
    "usdc_left",
    "knife_worst",
    "fees_pct_per_year",
    "buys_past_stop",
)
FORBIDDEN_CSV = ("sharpe", "v_end", "total_return")

_CTX: dict = {}


def _g(x) -> str:
    return "-" if x is None or (isinstance(x, float) and math.isnan(x)) else format(float(x), "g")


def run_id(stage, source, cost, wallet, reading, c, window, letter, kind, setting=None) -> str:
    y, z, x, m = setting if setting is not None else (None,) * 4
    return (
        f"{stage}:{source}:{cost}:{wallet:.0f}:{READING_CODES[reading]}:{c:g}:{window}:{letter}:{kind}:"
        f"{_g(y)}:{_g(z)}:{_g(x)}:{_g(m)}"
    )


def _common_checks(res: pd.DataFrame, piece: pd.DataFrame, costs: Costs, limits: Mapping, book: bool) -> None:
    DS.check_run(res)
    DB.check_order_targets(res, limits)
    DB.check_values(res)
    DL.check_dollars(res, piece, costs)
    if book:
        DL.check_book(res, piece, costs)


def _hold_run(piece, costs, limits, start, c, reading, *, book: bool) -> tuple[pd.DataFrame, dict]:
    res = DS.run_hold(start, c, reading, piece, costs, limits)
    _common_checks(res, piece, costs, limits, book)
    return res, DS.run_measures(res, costs)


def _dip_run(piece, costs, limits, start, c, reading, setting, sig, *, book: bool) -> tuple[pd.DataFrame, dict]:
    res = DS.run_dip(setting, start, c, reading, piece, costs, sig, limits)
    _common_checks(res, piece, costs, limits, book)
    DB.check_events(res, sig)
    return res, DS.run_measures(res, costs, sig)


def _twin_run(kind, piece, costs, limits, start, c, reading, total, hold, *, book: bool) -> tuple[pd.DataFrame, dict]:
    res = DS.run_twin(kind, total, start, c, reading, piece, costs, limits)
    _common_checks(res, piece, costs, limits, book)
    DB.check_twin(res, total, hold)
    return res, DS.run_measures(res, costs)


def path_digest(res: pd.DataFrame) -> str:
    """SHA-256 of every result column's bytes and the orders (the all-cash hold's check)."""
    h = hashlib.sha256()
    for col in res.columns:
        h.update(str(col).encode())
        h.update(res[col].to_numpy(dtype="<f8").tobytes())
    h.update(np.asarray(res.attrs["orders"], dtype="<i8").tobytes())
    return h.hexdigest()


def _row(base: dict, status: str, error: str = "", measures: Mapping | None = None) -> dict:
    row = {
        **base,
        "status": status,
        "error": error,
        **dict.fromkeys(MEASURES, math.nan),
        **dict.fromkeys(COMPARE_COLUMNS, math.nan),
        "events_hash": "",
        "orders_hash": "",
    }
    if measures is not None:
        row.update(measures)
    return row


def _block(stage: int, source: str, cost: str, wallet: float, reading: str, k: int) -> dict:
    ctx = _CTX
    grid: Grid = ctx["grid"]
    first, last = {w: (a, z) for w, a, z in P.rolling_windows(source)}[k]
    try:
        piece = H.window_slice(ctx["panels"][source], first, last, missing=H.MISSING_CLOSES[source])
    except H.WindowSliceError as exc:
        raise Stop("2", f"{source} window {k}: {exc}") from exc
    costs = ctx["costs"][(cost, wallet)]
    limits = ctx["limits"]
    common = {
        "stage": stage,
        "pool": pool_name(source, cost, wallet),
        "source": source,
        "cost": cost,
        "wallet": wallet,
        "reading": reading,
        "window": k,
        "first_close": first,
        "last_close": last,
        "rows": len(piece),
        "year": first.year,
        "snapshot_id": ctx["snapshot_id"],
        "commit": ctx["commit"],
    }
    twins = stage == 1
    holds = stage in (1, 3)
    runs, failures = [], []
    counter = {"i": 0}
    cash_holds: dict[float, tuple[str, float]] = {}

    def book() -> bool:
        due = counter["i"] % BOOK_CHECK_EVERY == 0
        counter["i"] += 1
        return due

    def fail(base: dict, exc: Exception | str) -> None:
        error = exc if isinstance(exc, str) else f"{type(exc).__name__}: {exc}"
        runs.append(_row(base, "failed", error))
        failures.append(
            {
                "run_id": base["run_id"],
                "stage": stage,
                "pool": common["pool"],
                "reading": reading,
                "window": k,
                "error": error,
                "traceback": traceback.format_exc() if not isinstance(exc, str) else error,
            }
        )

    def attempt(base: dict, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except DS.ConsistencyError as exc:
            raise Stop("5", f"{base['run_id']}: {exc}") from exc
        except Exception as exc:  # a failed run is logged and the grid goes on (stop rule 4)
            fail(base, exc)
            return None

    nan_setting = dict.fromkeys(DS.SETTING_KEYS, math.nan)
    for c in grid.ceilings:
        for letter in grid.starts:
            s0, f = start_of(c, letter)
            sig = DS.window_signal(ctx["signals"][(source, f)], piece.index)
            start = {**common, "ceiling": c, "start": letter, "s0": s0, "f": f}
            hold = None
            if holds:
                hbase = {**start, **nan_setting, "kind": "hold"}
                hbase["run_id"] = run_id(stage, source, cost, wallet, reading, c, k, letter, "hold")
                hold = attempt(hbase, _hold_run, piece, costs, limits, (s0, f), c, reading, book=book())
                if hold is not None:
                    runs.append(_row(hbase, DS.OK, measures={**hold[1], "orders_hash": DB.orders_hash(hold[0])}))
                    if s0 == 0.0:  # section 10: an all-cash hold never trades and is equal across the ceilings
                        digest = path_digest(hold[0])
                        if len(hold[0].attrs["orders"]):
                            raise Stop("5", f"{hbase['run_id']}: an all-cash hold traded (section 10)")
                        seen = cash_holds.setdefault(f, (digest, c))
                        if seen[0] != digest:
                            raise Stop(
                                "5", f"{hbase['run_id']}: the all-cash hold differs from ceiling {seen[1]:g}'s (section 10)"
                            )
            for setting in grid.settings:
                keyed = {**start, **dict(zip(DS.SETTING_KEYS, map(float, setting), strict=True))}
                bases = {
                    kind: {
                        **keyed,
                        "kind": kind,
                        "run_id": run_id(stage, source, cost, wallet, reading, c, k, letter, kind, setting),
                    }
                    for kind in ("dip", "dca", "lump")
                }
                dip = attempt(
                    bases["dip"], _dip_run, piece, costs, limits, (s0, f), c, reading, setting, sig, book=book()
                )
                if dip is None:
                    if twins:
                        for kind in ("dca", "lump"):
                            counter["i"] += 1
                            fail(bases[kind], "the dip run failed: its twins have no total (stop rule 4)")
                    continue
                res, measures = dip
                compare = {}
                if twins:
                    total = measures["ordered_usd"]
                    done = {}
                    for kind in ("dca", "lump"):
                        done[kind] = attempt(
                            bases[kind],
                            _twin_run,
                            kind,
                            piece,
                            costs,
                            limits,
                            (s0, f),
                            c,
                            reading,
                            total,
                            None if hold is None else hold[0],
                            book=book(),
                        )
                        if done[kind] is not None:
                            runs.append(
                                _row(
                                    bases[kind],
                                    DS.OK,
                                    measures={**done[kind][1], "orders_hash": DB.orders_hash(done[kind][0])},
                                )
                            )
                    if hold is not None and all(t is not None for t in done.values()):
                        compare = DB.compare_twins(measures, done["dca"][1], done["lump"][1], hold[1])
                elif hold is not None:
                    compare = {"T_hold": measures["v_end"] / hold[1]["v_end"] - 1.0}
                runs.append(
                    _row(
                        bases["dip"],
                        DS.OK,
                        measures={
                            **measures,
                            **compare,
                            "events_hash": DS.events_hash(res),
                            "orders_hash": DB.orders_hash(res),
                        },
                    )
                )
    return {
        "runs": _frame(runs, RUN_COLUMNS),
        "failures": pd.DataFrame(failures, columns=list(FAILURE_COLUMNS)),
    }


def _frame(rows: list[dict], columns: Sequence[str]) -> pd.DataFrame:
    """Rows to a frame with stable dtypes, whatever failed: timestamps as UTC microseconds, the keys' counts as
    int64, text as object, every other column float64 (a failed run's measures NaN)."""
    frame = pd.DataFrame(rows, columns=list(columns))
    for col in frame.columns:
        if col in TIME_COLUMNS:
            frame[col] = pd.to_datetime(frame[col], utc=True).astype("datetime64[us, UTC]")
        elif col in INT_COLUMNS:
            frame[col] = frame[col].astype("int64")
        elif col in TEXT_COLUMNS:
            frame[col] = frame[col].astype(object)
        else:
            frame[col] = frame[col].astype("float64")
    return frame


def run_block(task: tuple) -> dict:
    """One (stage, source, cost, wallet, reading, window) block in a worker; a stop comes back as ``{"stop": (rule,
    message)}``."""
    try:
        return {**_block(*task), "task": task}
    except Stop as exc:
        return {"stop": (exc.rule, str(exc).split(": ", 1)[1]), "task": task}


def _init_worker(ctx: dict) -> None:
    _CTX.clear()
    _CTX.update(ctx)


def tasks(grid: Grid, stage: int) -> list[tuple]:
    return [
        (stage, source, cost, wallet, reading, k)
        for source, cost, wallet, reading in STAGE_POOLS[stage]
        for k in grid.windows[source]
    ]


def run_blocks(ctx: dict, stage: int, workers: int, on_result: Callable[[dict], None] | None = None) -> list[dict]:
    """Every block of ``stage``, in task order, on ``workers`` processes (forked; 1 = this process). ``on_result``
    sees each block as it returns. After a stop no new block starts; with workers, the blocks already running finish
    and are returned (and seen) after the stopping one."""
    todo = tasks(ctx["grid"], stage)
    _init_worker(ctx)
    results: list[dict] = []

    def keep(result: dict) -> None:
        results.append(result)
        if on_result is not None:
            on_result(result)

    if workers == 1:
        for task in todo:
            keep(run_block(task))
            if "stop" in results[-1]:
                break
        return results
    with ProcessPoolExecutor(
        max_workers=workers,
        mp_context=multiprocessing.get_context("fork"),
        initializer=_init_worker,
        initargs=(ctx,),
    ) as pool_:
        futures = [pool_.submit(run_block, task) for task in todo]
        try:
            for i, future in enumerate(futures):
                keep(future.result())
                if "stop" in results[-1]:
                    later = futures[i + 1 :]
                    for other in later:
                        other.cancel()
                    for other in later:  # already running: they finish, and their rows are logged too
                        if not other.cancelled():
                            keep(other.result())
                    break
        except BaseException:
            for future in futures:
                future.cancel()
            raise
        return results


def make_ctx(panels, grid: Grid, limits: Mapping, costs: Mapping, snapshot_id: str, commit: str) -> dict:
    """What every block reads: the panels, the signal of each source and f, the limits and the cost models."""
    fs = sorted({start_of(c, letter)[1] for c in grid.ceilings for letter in grid.starts})
    return {
        "grid": grid,
        "panels": panels,
        "signals": {(s, f): DS.dip_signal(panels[s], f) for s in H.SOURCES for f in fs},
        "limits": dict(limits),
        "costs": dict(costs),
        "snapshot_id": snapshot_id,
        "commit": commit,
    }


# ------------------------------------------------------------------------------------- the tables

SORT_ORDER = {
    "source": {s: i for i, s in enumerate(H.SOURCES)},
    "cost": {"1x": 0, "2x": 1},
    "reading": {r: i for i, r in enumerate(DS.READINGS)},
    "start": {s: i for i, s in enumerate(START_LETTERS)},
    "kind": {k: i for i, k in enumerate(DS.KINDS)},
}
RUN_SORT = ("stage", "source", "cost", "wallet", "reading", "window", "ceiling", "start", "Y", "Z", "X", "M", "kind")


def sort_rows(frame: pd.DataFrame, keys: Sequence[str] = RUN_SORT) -> pd.DataFrame:
    """Rows in the pinned order: stage, source, cost, wallet (descending: 5,000 before 500), reading, window, ceiling,
    start, Y, Z, X, M (hold's NaN first), kind (hold, dip, dca, lump)."""
    helper = {}
    for key in keys:
        if key in SORT_ORDER:
            helper[f"_k_{key}"] = frame[key].map(SORT_ORDER[key]).to_numpy()
        elif key in DS.SETTING_KEYS:
            col = frame[key].to_numpy(dtype=float)
            helper[f"_k_{key}"] = np.where(np.isnan(col), -np.inf, col)
        elif key == "wallet":
            helper[f"_k_{key}"] = -frame[key].to_numpy(dtype=float)
        else:
            helper[f"_k_{key}"] = frame[key].to_numpy()
    tmp = frame.assign(**helper).sort_values(list(helper), kind="stable")
    return tmp.drop(columns=list(helper)).reset_index(drop=True)


def concat(blocks: Sequence[dict], name: str) -> pd.DataFrame:
    frames = [b[name] for b in blocks if len(b[name])]
    if not frames:
        return blocks[0][name].iloc[:0].copy() if blocks else pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def check_counts(runs: pd.DataFrame, grid: Grid, stage: int) -> dict:
    """Every run logged (hard rule 8): stage ``stage``'s count of section 7 for the grid in use, failures included,
    and no run id twice; else stop."""
    want = expected_counts(grid)[f"stage{stage}"]
    got = int((runs["stage"].to_numpy() == stage).sum())
    if got != want:
        raise Stop("5", f"stage {stage} logged {got} runs, expected {want} (section 7; hard rule 8)")
    if runs["run_id"].duplicated().any():
        raise Stop("5", "two runs share a run id")
    return {"got": got, "expected": want}


def events_check(runs: pd.DataFrame) -> dict:
    """Section 10 (INTERPRETATIONS["events"]): one events_hash per (source, f, Y, Z, X, M, window) over the completed
    dip runs; else stop rule 5."""
    dips = runs[(runs["kind"].to_numpy() == "dip") & (runs["status"].to_numpy() == DS.OK)]
    keys = ["source", "f", *DS.SETTING_KEYS, "window"]
    counts = dips.groupby(keys, sort=True)["events_hash"].nunique()
    bad = counts[counts.to_numpy() != 1]
    if len(bad):
        raise Stop(
            "5",
            f"{len(bad)} groups of dip runs have triggers, crossings or re-arms that differ across ceilings, starts, "
            f"readings, wallets or costs, e.g. {dict(zip(keys, bad.index[0], strict=True))} (section 10)",
        )
    return {"groups": len(counts), "runs": len(dips)}


def gzip_bytes(text: str) -> bytes:
    """gzip level 9 with mtime 0 and no file name: the same text gives the same bytes."""
    return gzip.compress(text.encode(), compresslevel=GZIP_LEVEL, mtime=0)


def runs_csv(runs: pd.DataFrame) -> pd.DataFrame:
    """The committed runs table: one row per run, :data:`CSV_COLUMNS`."""
    return runs.reindex(columns=list(CSV_COLUMNS))


def csv_text(frame: pd.DataFrame, float_format: str | None = "%.6g") -> str:
    return frame.to_csv(index=False, float_format=float_format, lineterminator="\n")


def committed_table(runs: pd.DataFrame) -> dict:
    """Section 14's runs.csv.gz (INTERPRETATIONS["runs_csv"]): the full table, or stage 1 only above the limit."""
    full = gzip_bytes(csv_text(runs_csv(runs)))
    record = {"full_rows": len(runs), "full_bytes": len(full), "full_sha256": sha256_bytes(full)}
    if len(full) <= COMMIT_LIMIT_BYTES:
        return {"full": full, "committed": full, "record": {**record, "choice": "full", "rows": len(runs)}}
    stage1 = runs[runs["stage"].to_numpy() == 1]
    part = gzip_bytes(csv_text(runs_csv(stage1)))
    return {
        "full": full,
        "committed": part,
        "record": {**record, "choice": "decision pool only", "rows": len(stage1), "bytes": len(part)},
    }


SUMMARY_COLUMNS = (
    "pool",
    "reading",
    "ceiling",
    "Y",
    "Z",
    "X",
    "M",
    "start",
    "s0",
    "f",
    "windows",
    "failed",
    "W",
    "W_window",
    "Q",
    "active",
    "usable",
    "delta_sent_median",
    "T_dca_median",
    "G_median",
    "fixes_median",
    "busiest_orders_30d_max",
    "held_legs",
    "held_usd",
)


def _median(values) -> float:
    x = np.asarray(values, dtype=float)
    x = x[np.isfinite(x)]
    return float(np.median(x)) if len(x) else math.nan


def summary_table(runs: pd.DataFrame) -> pd.DataFrame:
    """summary.csv (INTERPRETATIONS["summary_csv"])."""
    order = [(name, DS.TRIM) for name in DS.POOLS] + [(DS.DECISION_POOL, DS.STOP)]
    dips = runs[runs["kind"].to_numpy() == "dip"]
    rows = []
    for name, reading in order:
        mine = dips[(dips["pool"].to_numpy() == name) & (dips["reading"].to_numpy() == reading)]
        if mine.empty:
            continue
        n = len(set(mine["window"].tolist()))
        for (c, y, z, x, m), setting in mine.groupby(["ceiling", *DS.SETTING_KEYS], sort=True):
            usable = DS.usability(setting, n)["label"]
            for letter, d in sorted(setting.groupby("start", sort=False), key=lambda g: START_LETTERS.index(g[0])):
                d = d.sort_values("window")
                ok = d["status"].to_numpy() == DS.OK
                done = d[ok]
                falls = d["F"].to_numpy(dtype=float)
                w = float(falls.max()) if ok.all() else math.nan
                rows.append(
                    {
                        "pool": name,
                        "reading": reading,
                        "ceiling": c,
                        "Y": y,
                        "Z": z,
                        "X": x,
                        "M": m,
                        "start": letter,
                        "s0": float(d["s0"].iloc[0]),
                        "f": float(d["f"].iloc[0]),
                        "windows": len(d),
                        "failed": int((~ok).sum()),
                        "W": w,
                        "W_window": int(d["window"].to_numpy()[falls == w][0]) if ok.all() else -1,
                        "Q": float(np.percentile(falls, DS.PERCENTILE)) if ok.all() else math.nan,
                        "active": int((done["orders"].to_numpy(dtype=float) >= 1.0).sum()),
                        "usable": usable,
                        "delta_sent_median": _median(done["delta_sent"]),
                        "T_dca_median": _median(done["T_dca"]),
                        "G_median": _median(done["G"]),
                        "fixes_median": _median(done["fixes"]),
                        "busiest_orders_30d_max": float(done["busiest_orders_30d"].max()) if len(done) else math.nan,
                        "held_legs": float(done["held_legs"].sum()),
                        "held_usd": math.fsum(done["held_usd"].tolist()),
                    }
                )
    return pd.DataFrame(rows, columns=list(SUMMARY_COLUMNS))


# ------------------------------------------------------------------------------------------ the decisions


def pool_runs(runs: pd.DataFrame, name: str, reading: str = DS.TRIM, kind: str | None = "dip") -> pd.DataFrame:
    """One pool's runs of one reading (by default its dip runs)."""
    mask = (runs["pool"].to_numpy() == name) & (runs["reading"].to_numpy() == reading)
    if kind is not None:
        mask &= runs["kind"].to_numpy() == kind
    return runs[mask]


def fit_pools(runs: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """The four trim fit pools' dip runs, in POOLS' order (the decision pool first)."""
    return {name: pool_runs(runs, name) for name in DS.POOLS}


def decide(runs: pd.DataFrame, returns: Mapping[int, float], budget: float) -> dict:
    """D1 on the four fit pools, D1 on each of the five pools alone, D2's labels, the boom pool, the other reading's
    D1 (a description) and the runs D3 needs a Monte Carlo fall for."""
    pools = fit_pools(runs)
    headline = DS.d1(pools, budget, DS.DECISION_POOL)
    boom = DS.boom_pool(pools[DS.DECISION_POOL], returns)
    alone = {name: DS.d1({name: frame}, budget, name) for name, frame in pools.items()}
    alone[DS.BOOM] = DS.d1({DS.BOOM: boom["frame"]}, budget, DS.BOOM)
    other = DS.d1({DS.DECISION_POOL: pool_runs(runs, DS.DECISION_POOL, DS.STOP)}, budget, DS.DECISION_POOL)
    return {
        "D1": headline,
        "alone": alone,
        "D2": DS.d2(headline, alone),
        "boom": {"years": boom["years"], "kept": boom["kept"], "missing": boom["frame"] is None},
        "other_reading": other,
        "mc_ids": DS.mc_runs(pools, headline),
    }


def describe(runs: pd.DataFrame, decided: Mapping, budget: float, mc: Mapping[str, float]) -> dict:
    """D3 at the default and the per-ceiling tables of both readings."""
    headline = decided["D1"]
    default = headline["default"]
    decision = pool_runs(runs, DS.DECISION_POOL, kind=None)
    small = pool_runs(runs, "KRAKEN 1x 500")
    stop = {DS.DECISION_POOL: pool_runs(runs, DS.DECISION_POOL, DS.STOP)}
    return {
        "D3": DS.d3(decision, small, headline, budget, mc),
        "ceilings": {
            DS.TRIM: DS.ceiling_table(fit_pools(runs), budget, default, mc),
            DS.STOP: DS.ceiling_table(stop, budget, default),
        },
    }


def rerun_dip(ctx: Mapping, row: Mapping) -> pd.DataFrame:
    """A logged dip run rerun from scratch from its keys (the Monte Carlo reruns)."""
    source, k = row["source"], int(row["window"])
    first, last = {w: (a, z) for w, a, z in P.rolling_windows(source)}[k]
    piece = H.window_slice(ctx["panels"][source], first, last, missing=H.MISSING_CLOSES[source])
    start = start_of(float(row["ceiling"]), row["start"])
    sig = DS.window_signal(ctx["signals"][(source, start[1])], piece.index)
    setting = tuple(float(row[key]) for key in DS.SETTING_KEYS)
    costs = ctx["costs"][(row["cost"], float(row["wallet"]))]
    return DS.run_dip(setting, start, float(row["ceiling"]), row["reading"], piece, costs, sig, ctx["limits"])


def monte_carlo(ctx: Mapping, runs: pd.DataFrame, ids: Sequence[str]) -> dict[str, float]:
    """D3's Monte Carlo falls (INTERPRETATIONS["monte_carlo"]): each run rerun from scratch, its F equal to the
    logged F bit for bit (else stop rule 5), then ``mc_fall`` on its returns."""
    table = runs.set_index("run_id")
    out = {}
    for rid in ids:
        row = {"run_id": rid, **table.loc[rid].to_dict()}
        res = rerun_dip(ctx, row)
        f = DS.run_measures(res, ctx["costs"][(row["cost"], float(row["wallet"]))])["F"]
        if not f == row["F"]:
            raise Stop("5", f"{rid}: rerun from scratch gives F {f!r}, logged {row['F']!r} (section 9, D3)")
        out[rid] = DS.mc_fall(res["ret"])
    return out


# ------------------------------------------------------------------------------------------------ the run


def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT), help="results folder (default results/buy-the-dip-steady)")
    ap.add_argument("--catalog-dir", default=str(DEFAULT_CATALOG))
    ap.add_argument("--config-dir", default=None, help="folder with costs.yaml, splits.yaml, risk_levels.yaml")
    ap.add_argument("--amendment", type=int, default=None, metavar="K", help="amendment run K (1 or 2)")
    ap.add_argument("--workers", type=int, default=2, help="worker processes (default 2)")
    ap.add_argument("--synthetic", type=int, default=None, metavar="SEED", help="dry run on synthetic bars")
    ap.add_argument("--fast", action="store_true", help="dry runs only: section 7's small grid")
    ap.add_argument("--time", action="store_true", help="only amendment A1's timing, into --out-dir (a scratch folder)")
    return ap.parse_args(argv)


def timing_only(args) -> int:
    if args.synthetic is not None or args.amendment is not None or args.fast:
        raise Refusal("--time runs on its own (with --out-dir and optionally --config-dir)")
    out = Path(args.out_dir)
    check_out_dir(out)
    config_dir = Path(args.config_dir) if args.config_dir else None
    limits = steady_limits(config_dir, synthetic=True)
    timing = measure_throughput(limits, config_dir, TIMING_REPS)
    size = measure_bytes(limits, config_dir)
    write_json(out / "timing.json", {"utc": utc_now(), "label": LABEL, "timing": timing, "bytes": size})
    print(
        f"A1 projection: {timing['cpu_minutes']:.1f} CPU-minutes. (limit {CPU_MINUTES_MAX:g}; about "
        f"{timing['wall_minutes_on_2_workers']:.1f} minutes on 2 workers). runs.csv.gz: "
        f"{size['gz_bytes_per_row']:.1f} bytes a row on the --fast grid, about {size['projected_gz_bytes'] / 1e6:.1f} "
        f"MB for the plan's {size['plan_rows']} rows: committed {size['committed']}. Written to {out / 'timing.json'}",
        flush=True,
    )
    return 0


def start_guards(args) -> dict:
    """Every start guard (module docstring), before anything is written; returns what the start record needs."""
    synthetic = args.synthetic is not None
    if not synthetic and args.fast:
        raise Refusal("--fast is for synthetic dry runs only")
    if args.amendment == 0:
        raise Refusal("--amendment 0: run 0 is run without --amendment")
    if args.workers < 1:
        raise Refusal(f"--workers {args.workers}: at least 1")
    k = 0 if args.amendment is None else args.amendment
    out = Path(args.out_dir)
    config_dir = Path(args.config_dir) if args.config_dir else None
    catalog_dir = Path(args.catalog_dir)
    if synthetic:
        check_out_dir(out)
    else:
        check_real_paths(out, config_dir, catalog_dir)
    data = "synthetic" if synthetic else "real"
    check_layout(out, k, synthetic)
    earlier = check_earlier_runs(out, k, data, bool(args.fast), synthetic) if k else []
    check_runlog(runlog_path(out, synthetic), k, data)
    plan = None
    if not synthetic:
        text = PLAN.read_text()
        if k and not amendment_row_present(text, k):
            raise Refusal(f"--amendment {k}: PLAN.md section 12 lists no '- **Amendment run {k}' row (stop rule 6)")
    git = git_state()
    if git["dirty"] and not synthetic:
        raise Refusal(
            "the git tree is dirty (git status --porcelain --untracked-files=all): commit first (stop rule 1). "
            f"Changes: {git['changes'][:10]}"
        )
    if not synthetic:
        plan = prior_amendments(text)
    hashes = file_hashes(config_dir)
    snapshot = read_snapshot(catalog_dir, synthetic)
    limits = steady_limits(config_dir, synthetic)
    grid = FAST if args.fast else PLAN_GRID
    check_starts(grid, limits)
    costs = cost_models(config_dir)
    try:
        timing = measure_throughput(limits, config_dir, TIMING_REPS_FAST if args.fast else TIMING_REPS)
    except Exception as exc:  # the engine fails on the timing's synthetic panel: nothing can run
        raise Refusal(f"the A1 timing failed: {type(exc).__name__}: {exc}") from exc
    if not synthetic and timing["cpu_minutes"] > CPU_MINUTES_MAX:
        raise Refusal(
            f"stop rule 7: the projection is {timing['cpu_minutes']:.1f} CPU-minutes, above {CPU_MINUTES_MAX:g}: ask "
            "the owner before any run"
        )
    return {
        "k": k,
        "out": out,
        "config_dir": config_dir,
        "catalog_dir": catalog_dir,
        "synthetic": synthetic,
        "data": data,
        "git": git,
        "plan": plan,
        "hashes": hashes,
        "snapshot": snapshot,
        "limits": limits,
        "grid": grid,
        "costs": costs,
        "timing": timing,
        "earlier": earlier,
    }


def run(args) -> int:
    g = start_guards(args)
    k, out, synthetic, grid = g["k"], g["out"], g["synthetic"], g["grid"]
    run_dir = out / f"run{k}"
    start = {
        "utc": utc_now(),
        "script": SCRIPT,
        "study": STUDY,
        "run": k,
        "data": g["data"],
        "synthetic_seed": args.synthetic,
        "fast": bool(args.fast),
        "workers": args.workers,
        "platform": {
            "sys_platform": sys.platform,
            "system": platform.system(),
            "python": sys.version.split()[0],
            "start_method": "fork",
        },
        "git": g["git"],
        "plan_amendments": g["plan"],
        "config_hash": config_hash(g["hashes"]),
        "file_hashes": g["hashes"],
        "risk_limits": g["limits"],
        "budget": g["limits"]["max_drawdown_budget"],
        "costs": {f"{c} {w:.0f}": asdict(m) for (c, w), m in g["costs"].items()},
        "grid": grid.record(),
        "windows": {s: P.rolling_windows(s) for s in H.SOURCES},
        "thresholds": thresholds(),
        "timing": g["timing"],
        "snapshot": g["snapshot"],
        "earlier_runs": g["earlier"],
        "tracked_copies_dir": str(copies_dir(out, synthetic, k)),
        "out_dir": str(out),
        "config_dir": None if g["config_dir"] is None else str(g["config_dir"]),
        "catalog_dir": str(g["catalog_dir"]),
        "readings_pinned": DS.READINGS_PINNED,
        "interpretations": INTERPRETATIONS,
        "label": LABEL,
    }
    run_dir.mkdir(parents=True)
    write_json(run_dir / "start.json", start)
    log = runlog_path(out, synthetic)
    append_runlog(
        log,
        {
            "utc": start["utc"],
            "script": SCRIPT,
            "run": k,
            "commit": g["git"]["commit"],
            "dirty": g["git"]["dirty"],
            "config_hash": start["config_hash"],
            "snapshot_id": g["snapshot"]["snapshot_id"],
            "data": g["data"],
            "fast": bool(args.fast),
            "out_dir": str(out),
        },
    )
    summary = {"study": STUDY, "run": k, "data": g["data"], "status": "started", "label": LABEL}
    write_json(run_dir / "summary.json", summary)
    print(f"run {k} ({g['data']}, grid {grid.name}) started; config hash {start['config_hash'][:16]}", flush=True)
    t0 = time.time()

    def end(status: str, event: str, **extra) -> None:
        summary.update(status=status, runtime_s=time.time() - t0, **extra)
        write_json(run_dir / "summary.json", summary)
        append_runlog(log, {"utc": utc_now(), "script": SCRIPT, "run": k, "data": g["data"], "event": event})

    try:
        results = study(args, g, start, run_dir, summary)
        if file_hashes(g["config_dir"]) != g["hashes"]:
            raise Stop("5", "a hashed file changed during the run (section 10)")
        check_earlier_copies(g)
        write_outputs(results, g, run_dir)
    except Stop as exc:
        end(f"stopped: {exc}", f"stop rule {exc.rule}", stop={"rule": exc.rule, "message": str(exc)})
        print(f"STOP: {exc}", file=sys.stderr)
        return 3
    except Exception as exc:
        end(f"crashed: {type(exc).__name__}: {exc}", "crashed", traceback=traceback.format_exc())
        raise
    end("complete", "complete", **results["summary"])
    print(
        f"run {k} complete in {time.time() - t0:.1f}s: {results['summary']['counts']['total']} runs, "
        f"{results['summary']['failed_runs']} failed; headline {results['summary']['headline']}",
        flush=True,
    )
    return 0


def _stage(ctx: dict, stage: int, workers: int, run_dir: Path, summary: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    progress = summary["grid"][f"stage{stage}"] = {
        "blocks": len(tasks(ctx["grid"], stage)),
        "blocks_logged": 0,
        "runs_logged": 0,
    }

    def logged(block: dict) -> None:  # every run logged: what a block computed stays in the run folder
        if "stop" in block:
            return
        write_block(run_dir / "blocks", block)
        progress["blocks_logged"] += 1
        progress["runs_logged"] += len(block["runs"])
        write_json(run_dir / "summary.json", summary)

    blocks = run_blocks(ctx, stage, workers, on_result=logged)
    for block in blocks:
        if "stop" in block:
            rule, message = block["stop"]
            raise Stop(rule, f"{message} (block {block['task']})")
    return concat(blocks, "runs"), concat(blocks, "failures")


def study(args, g: dict, start: dict, run_dir: Path, summary: dict) -> dict:
    """From the panels to the tables and decisions (written here: start.json's panels and yearly returns, each
    block's tables, each stage's tables before its count)."""
    loader = synthetic_bar_loader(args.synthetic) if g["synthetic"] else None
    panels = {}
    for source in H.SOURCES:
        panels[source] = load_study_panel(source, catalog_dir=g["catalog_dir"], config_dir=g["config_dir"], loader=loader)
    start["panels"] = {source: panel_record(panels[source]) for source in H.SOURCES}  # before any check
    returns = H.year_returns(panels[DB.BOOM_RANK_SOURCE])  # D2's boom year, before any backtest
    start["year_returns"] = returns
    write_json(run_dir / "start.json", start)
    for source in H.SOURCES:
        check_panel(source, panels[source], g["synthetic"])
    grid = g["grid"]
    limits = {"min_cash": g["limits"]["min_cash"], "max_coin": g["limits"]["max_coin"]}
    ctx = make_ctx(panels, grid, limits, g["costs"], g["snapshot"]["snapshot_id"], g["git"]["commit"])
    summary.update(status="panels loaded", grid={})
    write_json(run_dir / "summary.json", summary)
    t = time.time()
    runs = failures = None
    counts = {}
    for stage in STAGES:
        runs_s, fails_s = _stage(ctx, stage, args.workers, run_dir, summary)
        runs = runs_s if runs is None else pd.concat([runs, runs_s], ignore_index=True)
        failures = fails_s if failures is None else pd.concat([failures, fails_s], ignore_index=True)
        runs = sort_rows(runs)
        write_tables(run_dir, runs, failures)  # before any count or decision
        counts[f"stage{stage}"] = check_counts(runs, grid, stage)
        summary.update(status=f"stage {stage} complete")
        write_json(run_dir / "summary.json", summary)
    events = events_check(runs)
    runtime = time.time() - t
    failed = int((runs["status"].to_numpy() != DS.OK).sum())
    budget = g["limits"]["max_drawdown_budget"]
    decided = described = mc = None
    status = "decided"
    if not grid.decidable:
        status = "not decidable (the grid in use)"
    elif budget is None:
        status = f"{DS.MISSING}: the steady budget as read is not a number ({g['limits']['max_drawdown_budget_pct']!r})"
    else:
        decided = decide(runs, returns, budget)
        mc = monte_carlo(ctx, runs, decided["mc_ids"])
        described = describe(runs, decided, budget, mc)
    table = committed_table(runs)
    headline = None
    if decided is not None:
        headline = {
            "ceiling": decided["D2"]["ceiling"],
            "default": decided["D2"]["default"],
            "range": decided["D1"]["range"],
            "ceiling_label": decided["D2"]["ceiling_label"],
            "default_label": decided["D2"]["default_label"],
        }
    decision = {
        "label": LABEL,
        "study": STUDY,
        "run": g["k"],
        "data": g["data"],
        "grid": grid.name,
        "decidable": grid.decidable,
        "status": status,
        "thresholds": thresholds(),
        "readings": {key: DS.READINGS_PINNED[key] for key in O1_PHRASES},
        "counts": {**counts, "expected": expected_counts(grid)},
        "failed_runs": failed,
        "events_check": events,
        "budget": budget,
        "headline": headline,
        "decided": None if decided is None else {k_: v for k_, v in decided.items() if k_ != "mc_ids"},
        "monte_carlo": None if mc is None else {"runs": dict(sorted(mc.items())), "reproduced": len(mc)},
        "described": described,
        "committed_table": table["record"],
    }
    return {
        "runs": runs,
        "table": table,
        "summary_csv": summary_table(runs),
        "decision": decision,
        "summary": {
            "counts": {**{s: c["got"] for s, c in counts.items()}, "total": len(runs)},
            "expected": expected_counts(grid),
            "failed_runs": failed,
            "events_check": events,
            "grid_runtime_s": runtime,
            "headline": jsonable(headline),
            "committed_table": table["record"],
            "decision_tables": "decision.json (this folder; byte-identical to the tracked copy)",
        },
    }


BLOCK_TABLES = ("runs", "failures")


def write_tables(run_dir: Path, runs: pd.DataFrame, failures: pd.DataFrame) -> None:
    write_parquet(runs, run_dir / "runs.parquet")
    write_parquet(failures, run_dir / "failures.parquet")


def block_name(task: tuple) -> str:
    """``s1-KRAKEN-1x-5000-trim-07``: a block's file prefix in ``run<k>/blocks/``."""
    stage, source, cost, wallet, reading, k = task
    return f"s{stage}-{source}-{cost}-{wallet:.0f}-{READING_CODES[reading]}-{k:02d}"


def write_block(folder: Path, block: dict) -> None:
    for table in BLOCK_TABLES:
        write_parquet(block[table], Path(folder) / f"{block_name(block['task'])}.{table}.parquet")


def check_earlier_copies(g: Mapping) -> None:
    """Every earlier run's tracked copies are as the start record found them (INTERPRETATIONS["previous_run"])."""
    for run in g["earlier"]:
        if copies_hashes(g["out"], g["synthetic"], run["run"]) != run["tracked_sha256"]:
            raise Stop("5", f"run {run['run']}'s tracked copies changed during the run")


def write_outputs(results: dict, g: dict, run_dir: Path) -> None:
    """decision.json, summary.csv and runs.csv.gz in ``run_dir`` and the tracked copies (run k's go to
    :func:`copies_dir`, never over an earlier run's)."""
    decision = json_text(results["decision"])
    summary = csv_text(results["summary_csv"], float_format=None)
    write_text(run_dir / "decision.json", decision)
    write_text(run_dir / "summary.csv", summary)
    write_bytes(run_dir / "runs.csv.gz", results["table"]["full"])
    tracked = copies_dir(g["out"], g["synthetic"], g["k"])
    write_text(tracked / "decision.json", decision)
    write_text(tracked / "summary.csv", summary)
    write_bytes(tracked / "runs.csv.gz", results["table"]["committed"])


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        return timing_only(args) if args.time else run(args)
    except Refusal as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
