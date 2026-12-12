"""buy-the-dip-steady: amendment N1's NautilusTrader rerun (``research/buy-the-dip-steady/PLAN.md`` section 12, N1;
"point" below is one of N1's numbered points, "section" a section of PLAN.md).

Every number the app may show for the Steady buy-the-dip tool comes from this rerun's NautilusTrader runs (AGENTS.md
hard rule 3): ``lab.runner.nautilus_dollars.run`` runs ``dipsteady.run_dip`` / ``run_twin`` on a NautilusTrader
engine, with the reference engine's own decision step (option B). Each Nautilus run is paired with a fresh run of the
reference engine (``dipsteady.py`` on ``dollars.py``), which must first reproduce run 0's logged F, ``events_hash``
and ``orders_hash`` bit for bit (read from ``results/buy-the-dip-steady/run0/runs.parquet``), or the rerun stops
(stop rule 5). Train bars only: every panel comes from ``load_panel`` with ``last_close`` = 2023-01-01 00:00 UTC.

    uv run python research/buy-the-dip-steady/nautilus_rerun.py --time --out-dir <scratch>   # point 5 (e), first
    uv run python research/buy-the-dip-steady/nautilus_rerun.py                              # the real rerun
    uv run python research/buy-the-dip-steady/nautilus_rerun.py --rerun 1                    # point 5 (f), a dated row
    uv run python research/buy-the-dip-steady/nautilus_rerun.py --synthetic 7 --run0-dir <dry run 0's run0> \\
        --out-dir <scratch>                                                                   # a dry run

**The runs (point 1).** Trim only, over every window of the four fit pools (``dipsteady.POOLS``, 188 windows), at
ceilings 0.10-0.25 and starts A-D: the default ladder (0.10, 0.10, 0.10, 1.00) and the deepest (0.10, 0.20, 0.10,
1.00), 3,008 dip runs each, and the dca twins of the suggested start (0.20, the default ladder, starts B and D, Kraken
1x 5,000 USD), 98: 6,114 pairs (:func:`expected_ids`). A block is one (pool, window); blocks run on ``--workers``
SPAWNED processes (the Nautilus engine hangs in forked workers).

**Start guards, before anything is written (exit 2).** A real rerun uses the pinned folders only (``--out-dir``
results/buy-the-dip-steady/nautilus, ``--run0-dir`` results/buy-the-dip-steady/run0, ``--config-dir`` unset or
config/, ``--catalog-dir`` data/catalog) and a dry run never writes into the repo or results/buy-the-dip-steady; a
dirty tree refuses a real rerun (a dry run records it); ``--rerun k`` (0 to 2) refuses an existing ``rerun<k>/`` or a
RUNLOG line of rerun k, and k >= 1 needs rerun k - 1's RUNLOG start line and (real) a ``- **N1 rerun k`` item in
section 12's amendments list; run 0's ``start.json`` and ``runs.parquet`` must have the SHA-256 pinned here (real)
and be run 0 of the same data (a dry run: the same synthetic seed); every ``lab/`` and ``config/`` file in run 0's
``file_hashes`` (the 22) must be byte-identical (point 5 (c)); run 0 must hold every run of the list, each ok; the
catalog's snapshot id and bars hash must be section 3's and run 0's (real); the Steady values as stop rule 8 reads
them (min cash 0.20, max coin 0.60; a real rerun also the budget 0.35); the timing (point 5 (e)), above 240
CPU-minutes, refuses a real rerun (a dry run records it).

**Then, in order:** the start record (``rerun<k>/start.json`` and its tracked copy) and a RUNLOG line are written
before any bar is read (point 5 (d)); the panels are loaded through a guard that refuses a request reaching past
2023-01-01 before the loader is asked, and ``run.py``'s guard refuses a returned close past it (stop rule 3); the
panels must have section 3's rows and (real) panel hashes, and equal run 0's recorded panels (stop rule 2); every
pair runs; each block's tables are written as it returns. Stops (exit 3, nothing reported, every block that returned
kept): a fresh reference run that differs from run 0 or raises; a Nautilus run that fails its checks
(``dipsteady.check_run``, ``dipbuy.check_order_targets``, ``check_values``, ``check_events`` or ``check_twin``,
``dollars.check_dollars`` at ``dollars.USDC_TOL``, ``dollars.check_book`` at ``nautilus.TOL`` plus
``nautilus_dollars.unit_step_bound``, the runner's documented tolerances), or whose own consistency check raises; a
lost or duplicated pair at the count; a hashed file or run 0's records changing during the rerun. A Nautilus run that
raises anything else is a failed run: logged with its error and traceback, counted, and its ceiling MISSING (point 4).

**A pair gap does not stop the rerun** (READINGS['pair_gap']): point 2 says a gap is triaged before any number is
shown and may stand as a documented engine difference listed with its effect on F, which needs the whole rerun. The
pair is logged with ``match`` False and what differs; ``summary.json`` says the match rule is not met, lists the gaps
and withholds every app number until the triage (``app.shows`` False).

**Outputs (point 6).** ``<out>/rerun<k>/``: ``start.json``, ``summary.json``, ``blocks/``, ``runs.parquet`` and
``failures.parquet`` (untracked). Tracked (``research/buy-the-dip-steady/nautilus/``, a dry run's ``<out>/tracked/``;
rerun k >= 1 in ``rerun<k>/`` there): ``start.json``, ``runs.csv.gz`` (one row per pair, full precision),
``summary.json`` (point 3's numbers, point 4's judgment, the wording) and the shared ``RUNLOG.jsonl``. NAUTILUS.md is
written after the rerun, by hand.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import multiprocessing
import platform
import sys
import time
import traceback
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from lab.config import CONFIG_DIR
from lab.data import catalog
from lab.data.external import HoldoutWindowError
from lab.runner import dipbuy as DB
from lab.runner import dipsteady as DS
from lab.runner import dollars as DL
from lab.runner import holdmix as H
from lab.runner import nautilus_dollars as ND
from lab.runner import protect as P
from lab.runner.nautilus import NautilusRunError
from lab.runner.portfolio import WEIGHT_COLUMNS
from lab.runner.reference import Costs

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
RUN_MODULE = "buy_the_dip_steady_run"  # the name tests/test_dipsteady_run.py loads run.py under


def _load_run():
    """``run.py``, imported once (its loaders, panel checks, guards, hashing and the reference run helpers)."""
    if RUN_MODULE not in sys.modules:
        spec = importlib.util.spec_from_file_location(RUN_MODULE, HERE / "run.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[RUN_MODULE] = module
        spec.loader.exec_module(module)
    return sys.modules[RUN_MODULE]


R = _load_run()
Refusal = R.Refusal
Stop = R.Stop

SCRIPT = "nautilus_rerun.py"
STUDY = R.STUDY
PLAN = HERE / "PLAN.md"
DEFAULT_OUT = REPO / "results" / STUDY / "nautilus"
DEFAULT_RUN0 = REPO / "results" / STUDY / "run0"
DEFAULT_CATALOG = REPO / "data" / "catalog"
TRACKED = HERE / "nautilus"
RUN0_START_SHA256 = "6645a65db91113e9efbb15c193b153c324a67b73614f4d17537947371babb191"  # run 0's start.json
RUN0_RUNS_SHA256 = "4f5207f36dbb412390e2f1e94ddbbf06c5c5ae69f89083b37b53fa8ca608f11f"  # run 0's runs.parquet
RUN0_COMMIT = "38ada5548cd1fc39af2eca0d0a97220be98d9f28"
PINNED_PREFIXES = ("lab/", "config/")
PINNED_COUNT = 22  # point 5 (c): the lab/ and config/ files of run 0's file_hashes
RECORDED_FILES = (  # point 5 (c): recorded by hash, not pinned (with the 22, they make the config hash)
    "research/buy-the-dip-steady/PLAN.md",
    "research/buy-the-dip-steady/run.py",
    "research/buy-the-dip-steady/nautilus_rerun.py",
    "lab/runner/nautilus_dollars.py",
    "lab/runner/nautilus_portfolio.py",
    "lab/runner/nautilus.py",
    "lab/costs/fees.py",
    "lab/costs/__init__.py",
    "tests/test_nautilus_dollars.py",
    "tests/test_dipsteady_nautilus_rerun.py",
    "pyproject.toml",
    "uv.lock",
)
LAST_CLOSE = pd.Timestamp("2023-01-01 00:00", tz="UTC")  # the last train close (section 3; point 5 (b))
BUDGET = 0.35  # point 4: above 35% is not Steady (exactly 0.35 fits)
F_TOL = 1e-6  # point 2: |F - F_0|, a share of the wallet
USD_TOL = 1e-6  # point 2: each order leg's USD, a share of the wallet's value at the order's close
LEG_COST_TOL = 1e-9  # USD: a Nautilus fill's booked fee against the cost model (READINGS['measures'])
CPU_MINUTES_MAX = 240.0  # point 5 (e)
MAX_RERUNS = 2  # point 5 (f): one real rerun and at most 2 more
TIMING_REPS = 10
OFFERED = (0.10, 0.15, 0.20)  # the owner's answers of 2026-12-10: 0.25 is judged (point 4) but never shown
SMALL_POOL = "KRAKEN 1x 500"
LADDERS = (("default", (0.10, 0.10, 0.10, 1.00)), ("deepest", (0.10, 0.20, 0.10, 1.00)))
SUGGESTED = (0.20, "default", ("B", "D"))  # the owner's suggested start: ceiling, ladder, starts (75% BTC)
WORDING = {"any": "with any settings", "tested": "with the riskiest settings tested"}

READINGS = {
    "pair_gap": "A pair outside the match rule (point 2) does not stop the rerun: it is logged with match False and "
    "what differs, summary.json says the match rule is not met and lists the gaps, and app.shows is False until the "
    "triage. Point 2 lets a gap stand as a documented engine difference listed with its effect on F, which needs "
    "the whole rerun's runs.",
    "reference": "The fresh reference run is run.py's _dip_run / _twin_run (dipsteady.py on dollars.py, with run.py's "
    "per-run checks, no book) on the rerun's commit. A dip run must equal run 0's F, events_hash and orders_hash bit "
    "for bit; a dca twin (whose events_hash run 0 left empty) its F and orders_hash; its total is the fresh "
    "reference dip run's ordered_usd, as run 0's was. A difference, a missing or failed run 0 row, or a reference "
    "run that raises is stop rule 5.",
    "nautilus": "nautilus_dollars.run(dipsteady.run_dip or run_twin, ...). A ConsistencyError or NautilusRunError "
    "it raises, or any failure of its checks or measures, is stop rule 5; any other exception is a failed run "
    "(logged with its traceback, counted, its ceiling MISSING). A Nautilus dca twin's total is the Nautilus dip "
    "run's own ordered_usd (point 3: from its own runs only); the pair records both totals.",
    "checks": "dipsteady.check_run, dipbuy.check_order_targets, check_values, check_events (dip) or check_twin (dca, "
    "no hold), dollars.check_dollars at dollars.USDC_TOL and dollars.check_book at nautilus.TOL plus the largest "
    "nautilus_dollars.unit_step_bound of the run (the tolerances tests/test_nautilus_dollars.py uses). check_run's "
    "test that a fix comes exactly at a close where the fix floor is breached reads the weight columns rounded to "
    "nautilus.PRECISION (12) decimals (seen_weights), as the step saw them on Nautilus (nautilus_dollars' documented "
    "difference: the rule sees the engine's weights to 12 decimals, while the result's columns keep full precision); "
    "on the reference the step sees the columns themselves, so the identity holds bit for bit there only, and a "
    "weight within 5e-13 of the breach line would stop a correct Nautilus run (TESTING.md #107).",
    "measures": "Section 8's measures of a Nautilus run are dipsteady.run_measures on a copy of the run whose fill "
    "log's fees are the cost model's, usd * rate(usd) + gas, and whose cost column is rebuilt from them over each "
    "leg's V_open as holdmix.money_metrics recovers it (usd / |weight change|), so that money_metrics' two bit-level "
    "identities hold by construction: they hold bit for bit on the reference engine only, while Nautilus books each "
    "fee to 12 decimals and its cost column is its booked commission over its own V_open (rerun 0 stopped on the "
    "second, 1.2e-12 relative at a 500 USD wallet: TESTING.md #107). The copy changes no return, weight, order or "
    "buys row, so F, total_return, the sales back to the ceiling and the held share are Nautilus's own. The fee "
    "measures are then replaced by Nautilus's own bookings (booked_fees): fees_pct_per_year and gas_pct_per_year "
    "by money_metrics' formula on the legs of rows >= 2, row by row as cost[t] * (C_t - n_t gas) / C_t and "
    "cost[t] * n_t gas / C_t (C_t the commissions Nautilus booked on row t, n_t its legs, cost[t] Nautilus's cost "
    "column), and first_cost_pct = 100 * cost[1]. Each booked fee must be within 1e-9 USD of the cost model's (else "
    "stop rule 5); the largest gap is logged per run (leg_cost_gap_usd).",
    "leg_flags": "Each buy leg (a buys row and a coin): held = held_<coin>; sent = a part above 0, not held, and the "
    "dollar order at the row's close spends above 0 on the coin; kept = a part above 0, neither held nor sent. Equal "
    "between the engines row by row, with the same buys rows (their closes).",
    "leg_usd": "For each order of the reference run (close t), each coin's USD filled at bar t + 1 (the fill log's "
    "usd, 0 without a fill) and, for a dollar order, its order_usd, against the Nautilus run's, over the reference "
    "wallet's value at close t; the largest is leg_usd_gap. NaN (outside) when the order closes differ.",
    "match": "Inside the match rule: |F - F_0| <= 1e-6, events (dip runs), order closes, kinds, reasons and leg "
    "flags equal, and leg_usd_gap <= 1e-6. Met: every pair of the list logged, none failed, every one inside.",
    "point_3": "Per ceiling: the worst F over its dip runs in the four pools (dipsteady.worst_run's tie order: pool, "
    "Y, Z, X, M, s0, f, window), also over the default ladder alone; the reshuffled fall (dipsteady.mc_fall on the "
    "Nautilus run's ret) per ladder over its decision-pool dip runs: median, largest, how many above 0.35; over the "
    "default ladder's decision-pool runs: fixes (median, largest), busiest_orders_30d (largest), fees_pct_per_year "
    "and gas_pct_per_year (medians); held-back share: the sum of held_legs over the sum of buy_legs of the default "
    "ladder's Kraken 1x 500 runs. The suggested start: the same on its own runs, and T_dca = v_end(dip) / "
    "v_end(dca) - 1 of the Nautilus pair (median, share above 0). Medians and counts over completed runs only.",
    "point_4": "A ceiling FAILS if a completed dip run has F above 0.35 and is MISSING if any of its runs failed or "
    "it has none (dipsteady.fit_outcome, a failed dca twin too); dipsteady.steady_range keeps the ceilings from the "
    "lowest up to the first that does not fit; margin = 0.35 - the new top's worst F.",
    "wording": "The worst real fall says 'with any settings' only when the match rule is met, else 'with the "
    "riskiest settings tested'; the reshuffled fall always 'with the riskiest settings tested'.",
    "reruns": "--rerun k (1 or 2) needs a '- **N1 rerun k' item in section 12's amendments list (real) and rerun "
    "k - 1's RUNLOG start line; reruns are never resumed.",
    "time": "The projection: the median seconds of one pair (reference run with run.py's checks and the "
    "reproduction hashes, Nautilus run with its checks and measures, the comparison) at ceiling 0.25, start A, on "
    "run.py's 731-row synthetic timing panel, per ladder and for a dca pair, times the list's counts, plus one "
    "reshuffled fall per decision-pool dip run.",
    "outputs": "runs.csv.gz: every column, floats at %.17g, gzip level 9 with mtime 0.",
}


# ------------------------------------------------------------------------------------------------ the list


@dataclass(frozen=True)
class Grid:
    """The rerun's list: ceilings, ladders (name, setting), starts (letters), windows per source and the suggested
    start (ceiling, ladder, starts) whose dca twins run on the decision pool."""

    ceilings: tuple[float, ...]
    ladders: tuple[tuple[str, tuple[float, float, float, float]], ...]
    starts: tuple[str, ...]
    windows: Mapping[str, tuple[int, ...]]
    suggested: tuple = SUGGESTED
    name: str = "plan"

    def record(self) -> dict:
        return R.jsonable({**asdict(self), "counts": expected_counts(self)})


PLAN_GRID = Grid(
    ceilings=DS.CEILINGS,
    ladders=LADDERS,
    starts=R.START_LETTERS,
    windows={s: tuple(k for k, _, _ in P.rolling_windows(s)) for s in H.SOURCES},
)
FAST = Grid(  # dry runs (a synthetic run 0 must hold these runs)
    ceilings=(0.10, 0.20),
    ladders=LADDERS,
    starts=("B", "D"),
    windows={"KRAKEN": (0, 48), "BINANCE": (48,)},
    name="fast",
)


def wants_dca(grid: Grid, pool: str, c: float, ladder: str, letter: str) -> bool:
    sc, sl, starts = grid.suggested
    return pool == DS.DECISION_POOL and c == sc and ladder == sl and letter in starts


def tasks(grid: Grid) -> list[tuple[str, int]]:
    """The blocks, in order: (pool, window) in ``dipsteady.POOLS`` order."""
    return [(name, k) for name, (source, _, _) in DS.POOLS.items() for k in grid.windows.get(source, ())]


def stage_of(pool: str) -> int:
    return 1 if pool == DS.DECISION_POOL else 2  # run 0's run ids (run.py STAGE_POOLS)


def expected_ids(grid: Grid) -> list[str]:
    """Every pair's run id (run 0's id of the same run), in the order the rerun logs them."""
    ids = []
    for name, k in tasks(grid):
        source, cost, wallet = DS.POOLS[name]
        for c in grid.ceilings:
            for letter in grid.starts:
                for ladder, setting in grid.ladders:
                    ids.append(R.run_id(stage_of(name), source, cost, wallet, DS.TRIM, c, k, letter, "dip", setting))
                    if wants_dca(grid, name, c, ladder, letter):
                        ids.append(
                            R.run_id(stage_of(name), source, cost, wallet, DS.TRIM, c, k, letter, "dca", setting)
                        )
    return ids


def expected_counts(grid: Grid) -> dict:
    nk, nb = len(grid.windows.get("KRAKEN", ())), len(grid.windows.get("BINANCE", ()))
    per_ladder = len(grid.ceilings) * len(grid.starts) * (3 * nk + nb)
    sc, sl, starts = grid.suggested
    dca = (sc in grid.ceilings and sl in dict(grid.ladders)) * len([s for s in grid.starts if s in starts]) * nk
    dip = per_ladder * len(grid.ladders)
    return {"dip": dip, "dca": dca, "total": dip + dca, "per_ladder": per_ladder, "windows": 3 * nk + nb}


# ------------------------------------------------------------------------------------------------ hashing


def _sha(path: Path) -> str | None:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


def current_hash(rel: str, config_dir: Path | None) -> str | None:
    """SHA-256 of a repo file; the three config files are read from ``config_dir`` (default config/)."""
    cfg = Path(config_dir) if config_dir is not None else CONFIG_DIR
    return _sha(cfg / Path(rel).name if rel in R.CONFIG_FILES else REPO / rel)


def pinned_hashes(run0_hashes: Mapping[str, str]) -> dict[str, str]:
    return {rel: h for rel, h in sorted(run0_hashes.items()) if rel.startswith(PINNED_PREFIXES)}


def check_pinned(run0_hashes: Mapping[str, str], config_dir: Path | None) -> dict[str, str]:
    """Point 5 (c): every lab/ and config/ file of run 0's ``file_hashes`` byte-identical, else refuse."""
    pinned = pinned_hashes(run0_hashes)
    if len(pinned) != PINNED_COUNT:
        raise Refusal(f"run 0's start record lists {len(pinned)} lab/ and config/ files, not {PINNED_COUNT}")
    now = {rel: current_hash(rel, config_dir) for rel in pinned}
    changed = [rel for rel in pinned if now[rel] != pinned[rel]]
    if changed:
        raise Refusal(
            f"point 5 (c): {changed} differ from run 0's start record (commit {RUN0_COMMIT[:7]}): a change there "
            "needs its own dated amendment first"
        )
    return now


def all_hashes(pinned: Mapping[str, str], config_dir: Path | None) -> dict[str, str | None]:
    """The 22 pinned files and :data:`RECORDED_FILES`, as they are now (a missing recorded file: None)."""
    return {
        **{rel: current_hash(rel, config_dir) for rel in pinned},
        **{rel: current_hash(rel, config_dir) for rel in RECORDED_FILES},
    }


def pinned_values() -> dict:
    return R.jsonable(
        {
            "run0_start_sha256": RUN0_START_SHA256,
            "run0_runs_sha256": RUN0_RUNS_SHA256,
            "snapshot_id": R.SNAPSHOT_ID,
            "bars_sha256": R.BARS_SHA256,
            "panel_hashes": R.PANEL_HASHES,
            "rows": R.ROWS,
            "last_close": LAST_CLOSE,
            "budget": BUDGET,
            "f_tol": F_TOL,
            "usd_tol": USD_TOL,
            "leg_cost_tol": LEG_COST_TOL,
            "cpu_minutes_max": CPU_MINUTES_MAX,
            "offered": OFFERED,
            "ladders": LADDERS,
            "suggested": SUGGESTED,
            "grid": PLAN_GRID.record(),
            "readings": READINGS,
        }
    )


def config_hash(hashes: Mapping[str, str | None]) -> str:
    blob = json.dumps({"files": dict(sorted(hashes.items())), "pinned": pinned_values()}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


# ------------------------------------------------------------------------------------------------ run 0


def read_run0(run0_dir: Path, synthetic: bool, seed: int | None) -> dict:
    """Run 0's start record and runs table SHA-256 (pinned on a real rerun) and its start record."""
    start_path, runs_path = Path(run0_dir) / "start.json", Path(run0_dir) / "runs.parquet"
    try:
        raw = start_path.read_bytes()
        runs_sha = hashlib.sha256(runs_path.read_bytes()).hexdigest()
        start = json.loads(raw)
    except (OSError, ValueError) as exc:
        raise Refusal(f"cannot read run 0's records in {run0_dir}: {exc}") from exc
    start_sha = hashlib.sha256(raw).hexdigest()
    if not synthetic and (start_sha, runs_sha) != (RUN0_START_SHA256, RUN0_RUNS_SHA256):
        raise Refusal(
            f"run 0's start.json ({start_sha[:16]}) or runs.parquet ({runs_sha[:16]}) is not the record N1 reads "
            f"({RUN0_START_SHA256[:16]}, {RUN0_RUNS_SHA256[:16]}; point 5 (g): read only)"
        )
    data = "synthetic" if synthetic else "real"
    if start.get("study") != STUDY or start.get("run") != 0 or start.get("data") != data:
        raise Refusal(f"{start_path} is not run 0 of {STUDY} on {data} data")
    if synthetic and start.get("synthetic_seed") != seed:
        raise Refusal(f"--synthetic {seed}: run 0 ran on synthetic seed {start.get('synthetic_seed')!r}")
    if not isinstance(start.get("file_hashes"), Mapping) or not isinstance(start.get("panels"), Mapping):
        raise Refusal(f"{start_path} holds no file_hashes or panels")
    return {"dir": str(run0_dir), "start": start, "start_sha256": start_sha, "runs_sha256": runs_sha}


def run0_values(run0_dir: Path, ids: Sequence[str]) -> dict[str, tuple[float, str, str]]:
    """run id -> (F, events_hash, orders_hash) of every run of the list in run 0, each ok, else refuse."""
    table = pd.read_parquet(Path(run0_dir) / "runs.parquet", columns=["run_id", "status", "F", "events_hash",
                                                                         "orders_hash"])
    table = table[table["run_id"].isin(set(ids))]
    if table["run_id"].duplicated().any():
        raise Refusal("run 0's runs.parquet holds a run id of the list twice")
    found = set(table["run_id"])
    missing = [i for i in ids if i not in found]
    if missing:
        raise Refusal(f"run 0 holds no run {missing[:3]} ({len(missing)} of the list missing)")
    bad = table.loc[table["status"] != DS.OK, "run_id"].tolist()
    if bad:
        raise Refusal(f"run 0's runs {bad[:3]} did not complete")
    return {
        r.run_id: (float(r.F), str(r.events_hash or ""), str(r.orders_hash or ""))
        for r in table.itertuples(index=False)
    }


# ------------------------------------------------------------------------------------------------ the data


def request_guard(loader: Callable | None) -> Callable:
    """Point 5 (b): a request with no end, or an end after 2023-01-01 00:00 UTC, raises ``HoldoutWindowError``
    before the loader is asked (``None``: ``lab.data.catalog.load_bars``, looked up at call time)."""

    def call(instrument, interval, start=None, end=None, catalog_dir=None):
        stamp = None if end is None else pd.Timestamp(end)
        if stamp is not None and stamp.tzinfo is None:
            stamp = stamp.tz_localize("UTC")
        if stamp is None or stamp > LAST_CLOSE:
            raise HoldoutWindowError(
                f"{instrument}: a request up to {end!r} reaches past the last train close {LAST_CLOSE.isoformat()}"
            )
        inner = catalog.load_bars if loader is None else loader
        return inner(instrument, interval, start=start, end=end, catalog_dir=catalog_dir)

    return call


def load_panels(catalog_dir: Path, config_dir: Path | None, loader: Callable | None) -> dict[str, pd.DataFrame]:
    """Both panels through :func:`request_guard` and ``run.py``'s ``load_study_panel`` (which refuses a returned
    close after 2023-01-01: stop rule 3; any other refusal of the bars: stop rule 2)."""
    return {
        source: R.load_study_panel(
            source, catalog_dir=catalog_dir, config_dir=config_dir, loader=request_guard(loader)
        )
        for source in H.SOURCES
    }


def check_panels(panels: Mapping[str, pd.DataFrame], run0_panels: Mapping, synthetic: bool) -> None:
    """Section 3's checks (``run.py``'s ``check_panel``: rows, real panel hashes, no close after 2023-01-01, every
    window whole) and, for every rerun, run 0's recorded rows and panel hash (stop rule 2)."""
    for source in H.SOURCES:
        R.check_panel(source, panels[source], synthetic)
        mine, theirs = R.panel_record(panels[source]), run0_panels.get(source, {})
        if (mine["rows"], mine["hash"]) != (theirs.get("rows"), theirs.get("hash")):
            raise Stop("2", f"{source}: rows {mine['rows']} and panel hash {mine['hash'][:16]} are not run 0's")


# ------------------------------------------------------------------------------------------------ one pair

_CTX: dict = {}
ASSETS = ("BTC", "ETH")


def seen_weights(res: pd.DataFrame) -> pd.DataFrame:
    """READINGS['checks']: a copy of a Nautilus run whose weight columns are rounded to nautilus.PRECISION decimals,
    as the step saw them; nothing else changes."""
    out = res.copy()
    out.attrs = dict(res.attrs)
    for col in WEIGHT_COLUMNS:
        out[col] = [round(w, ND.PRECISION) for w in res[col].tolist()]
    return out


def nautilus_checks(res: pd.DataFrame, piece: pd.DataFrame, costs: Costs, limits: Mapping, sig, total) -> None:
    """READINGS['checks'] on a Nautilus run."""
    DS.check_run(seen_weights(res))
    DB.check_order_targets(res, limits)
    DB.check_values(res)
    DL.check_dollars(res, piece, costs)
    DL.check_book(res, piece, costs, tol=ND.TOL + float(np.max(ND.unit_step_bound(res, piece, costs.capital_usd))))
    if sig is not None:
        DB.check_events(res, sig)
    else:
        DB.check_twin(res, total, None)


def _booked_rows(res: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Each fill-log leg's row and the commission Nautilus booked for it (``fills_usd``, in the fill log's order)."""
    fills, booked = res.attrs["fills"], res.attrs["fills_usd"]
    rows = res.index.get_indexer(pd.DatetimeIndex(booked["ts"]))
    if (
        len(booked) != len(fills)
        or not np.array_equal(rows, fills["bar"].to_numpy(dtype=np.int64))
        or [str(x) for x in booked["asset"]] != [str(x) for x in fills["asset"]]
    ):
        raise DS.ConsistencyError("Nautilus's booked fills are not the fill log's legs, in its order")
    return rows, booked["commission_usd"].to_numpy(dtype=float)


def booked_fees(res: pd.DataFrame, costs: Costs) -> dict:
    """READINGS['measures']: fees_pct_per_year, gas_pct_per_year and first_cost_pct from Nautilus's own bookings."""
    rows, commission = _booked_rows(res)
    gas = costs.gas_usd_per_trade
    cost = res["cost"].to_numpy(dtype=float)
    fees, gas_frac = [], []
    for t in sorted({int(r) for r in rows.tolist() if r >= 2}):
        mine = commission[rows == t]
        paid = math.fsum(mine.tolist())
        if paid > 0.0:
            fees.append(cost[t] * (paid - len(mine) * gas) / paid)
            gas_frac.append(cost[t] * (len(mine) * gas) / paid)
    year = H.YEAR_DAYS / H._span_days(res.index.asi8)
    return {
        "fees_pct_per_year": 100.0 * year * math.fsum(fees),
        "gas_pct_per_year": 100.0 * year * math.fsum(gas_frac),
        "first_cost_pct": 100.0 * float(cost[1]),
    }


def nautilus_measures(res: pd.DataFrame, costs: Costs, sig) -> dict:
    """READINGS['measures']: section 8's measures of a Nautilus run, its fees as Nautilus booked them."""
    rows, commission = _booked_rows(res)
    fills = res.attrs["fills"]
    usd = fills["usd"].to_numpy(dtype=float)
    model = np.array([u * costs.rate(u) + costs.gas_usd_per_trade for u in usd.tolist()], dtype=float)
    gap = float(np.max(np.abs(commission - model))) if len(model) else 0.0
    if not gap <= LEG_COST_TOL:
        raise DS.ConsistencyError(f"a Nautilus fill's fee is {gap!r} USD off the cost model (above {LEG_COST_TOL})")
    v_open = usd / np.abs(fills["weight_after"].to_numpy(dtype=float) - fills["weight_before"].to_numpy(dtype=float))
    cost = [0.0] * len(res)
    for t, part in zip(rows.tolist(), (model / v_open).tolist(), strict=True):
        cost[t] += part
    priced = res.copy()
    priced["cost"] = cost
    priced.attrs = {**res.attrs, "fills": fills.assign(cost=model)}
    return {**DS.run_measures(priced, costs, sig), **booked_fees(res, costs), "leg_cost_gap_usd": gap}


def leg_flags(res: pd.DataFrame) -> list[tuple]:
    """READINGS['leg_flags']: (close, coin, sent, held, kept) of every buy leg."""
    buys = res.attrs["buys"]
    usd = np.asarray(res.attrs["order_usd"], dtype=float).reshape(-1, len(ASSETS))
    where = {int(t): i for i, t in enumerate(np.asarray(res.attrs["orders"]).tolist())}
    out = []
    for row in buys.to_dict("records"):
        t = int(row["close"])
        i = where.get(t)
        for j, a in enumerate(ASSETS):
            part = float(row[f"part_{a}"]) > 0.0
            held = bool(row[f"held_{a}"])
            sent = part and not held and i is not None and bool(usd[i, j] > 0.0)
            out.append((t, a, sent, held, part and not held and not sent))
    return out


def _fill_legs(res: pd.DataFrame) -> dict[tuple[int, str], float]:
    legs: dict[tuple[int, str], float] = {}
    fills = res.attrs["fills"]
    for bar, asset, usd in zip(fills["bar"].tolist(), fills["asset"].tolist(), fills["usd"].tolist(), strict=True):
        legs[(int(bar), str(asset))] = legs.get((int(bar), str(asset)), 0.0) + float(usd)
    return legs


def leg_usd_gap(ref: pd.DataFrame, nt: pd.DataFrame, capital: float) -> float:
    """READINGS['leg_usd']: the largest leg USD gap over the reference wallet at the order's close (NaN when the
    order closes differ)."""
    orders = np.asarray(ref.attrs["orders"]).tolist()
    if orders != np.asarray(nt.attrs["orders"]).tolist():
        return math.nan
    values = capital * np.cumprod(1.0 + ref["ret"].to_numpy(dtype=float))
    a_legs, b_legs = _fill_legs(ref), _fill_legs(nt)
    a_usd = np.asarray(ref.attrs["order_usd"], dtype=float).reshape(-1, len(ASSETS))
    b_usd = np.asarray(nt.attrs["order_usd"], dtype=float).reshape(-1, len(ASSETS))
    gap = 0.0
    for i, t in enumerate(orders):
        v = float(values[t])
        for j, a in enumerate(ASSETS):
            gap = max(gap, abs(a_legs.get((t + 1, a), 0.0) - b_legs.get((t + 1, a), 0.0)) / v)
            x, y = a_usd[i, j], b_usd[i, j]
            if np.isnan(x) != np.isnan(y):
                return math.inf
            if not np.isnan(x):
                gap = max(gap, abs(x - y) / v)
    return gap


def compare(ref: pd.DataFrame, nt: pd.DataFrame, f0: float, f_nt: float, capital: float, dip: bool) -> dict:
    """Point 2's comparison of a pair (READINGS['match'])."""
    out = {
        "F_gap": abs(f_nt - f0),
        "events_equal": (DS.events_hash(ref) == DS.events_hash(nt)) if dip else True,
        "orders_equal": np.asarray(ref.attrs["orders"]).tolist() == np.asarray(nt.attrs["orders"]).tolist(),
        "kinds_equal": [str(k) for k in ref.attrs["order_kinds"]] == [str(k) for k in nt.attrs["order_kinds"]],
        "reasons_equal": [str(r) for r in ref.attrs["reasons"]] == [str(r) for r in nt.attrs["reasons"]],
        "flags_equal": leg_flags(ref) == leg_flags(nt),
        "leg_usd_gap": leg_usd_gap(ref, nt, capital),
    }
    out["match"] = inside(out)
    return out


def inside(c: Mapping) -> bool:
    """Point 2's rule on a comparison: the tolerances are inclusive."""
    return bool(
        c["F_gap"] <= F_TOL
        and c["events_equal"]
        and c["orders_equal"]
        and c["kinds_equal"]
        and c["reasons_equal"]
        and c["flags_equal"]
        and c["leg_usd_gap"] <= USD_TOL
    )


def reproduce(rid: str, ref: pd.DataFrame, measures: Mapping, zero: tuple[float, str, str], dip: bool) -> None:
    """READINGS['reference']: the fresh reference run equals run 0's logged values bit for bit, or stop rule 5."""
    got = {"F": float(measures["F"]), "orders_hash": DB.orders_hash(ref)}
    want = {"F": zero[0], "orders_hash": zero[2]}
    if dip:
        got["events_hash"], want["events_hash"] = DS.events_hash(ref), zero[1]
    for key, value in got.items():
        if not value == want[key]:
            raise Stop("5", f"{rid}: the fresh reference run's {key} {value!r} is not run 0's {want[key]!r} (N1 point 2)")


# ------------------------------------------------------------------------------------------------ a block

KEY_COLUMNS = (
    "run_id", "pool", "stage", "source", "cost", "wallet", "window", "first_close", "last_close", "rows", "year",
    "ceiling", "start", "s0", "f", "ladder", "Y", "Z", "X", "M", "kind", "decision",
)  # fmt: skip
PAIR_COLUMNS = (
    "status", "error", "F_0", "F_ref", "reference_reproduced", "F_gap", "events_equal", "orders_equal", "kinds_equal",
    "reasons_equal", "flags_equal", "leg_usd_gap", "match", "orders_ref", "fills_ref", "fills_nt", "total_ref",
    "total_nt", "leg_cost_gap_usd", "mc_fall", "T_dca", "snapshot_id", "commit",
)  # fmt: skip
MEASURES = R.MEASURES  # the Nautilus run's section 8 measures, under their own names (F is the Nautilus run's)
RUN_COLUMNS = (*KEY_COLUMNS, *PAIR_COLUMNS, *MEASURES)
TIME_COLUMNS = ("first_close", "last_close")
INT_COLUMNS = ("stage", "window", "rows", "year")
TEXT_COLUMNS = ("run_id", "pool", "source", "cost", "start", "ladder", "kind", "status", "error", "snapshot_id",
                "commit")  # fmt: skip
BOOL_COLUMNS = ("decision", "reference_reproduced", "events_equal", "orders_equal", "kinds_equal", "reasons_equal",
                "flags_equal", "match")  # fmt: skip
FAILURE_COLUMNS = ("run_id", "pool", "window", "error", "traceback")


def frame(rows: list[dict], columns: Sequence[str] = RUN_COLUMNS) -> pd.DataFrame:
    """Stable dtypes whatever failed: UTC microsecond times, int64 counts, object text and flags (None where a
    failed run has none), float64 for the rest."""
    out = pd.DataFrame(rows, columns=list(columns))
    for col in out.columns:
        if col in TIME_COLUMNS:
            out[col] = pd.to_datetime(out[col], utc=True).astype("datetime64[us, UTC]")
        elif col in INT_COLUMNS:
            out[col] = out[col].astype("int64")
        elif col in TEXT_COLUMNS or col in BOOL_COLUMNS:
            out[col] = out[col].astype(object).where(out[col].notna(), None)
        else:
            out[col] = out[col].astype("float64")
    return out


def _nautilus(rid: str, call: Callable, piece, costs, limits, sig, total, fail: Callable):
    """A Nautilus run with its checks and measures (READINGS['nautilus']); None after a logged failure."""
    try:
        res = call()
    except (DS.ConsistencyError, NautilusRunError) as exc:
        raise Stop("5", f"{rid}: the Nautilus run's own check: {type(exc).__name__}: {exc}") from exc
    except Exception as exc:  # a failed run is logged and the rerun goes on (point 5 (f))
        fail(exc)
        return None
    try:
        nautilus_checks(res, piece, costs, limits, sig, total)
        measures = nautilus_measures(res, costs, sig)
    except Exception as exc:
        raise Stop("5", f"{rid}: the Nautilus run fails its checks: {type(exc).__name__}: {exc}") from exc
    return res, measures


def _reference(rid: str, call: Callable, zero, dip: bool):
    try:
        res, measures = call()
    except Exception as exc:
        raise Stop("5", f"{rid}: the fresh reference run raised {type(exc).__name__}: {exc} (N1 point 2)") from exc
    reproduce(rid, res, measures, zero, dip)
    return res, measures


def _pair_row(base: dict, zero, ref, ref_m, nt, nt_m, capital: float, dip: bool) -> dict:
    cmp = compare(ref, nt, zero[0], float(nt_m["F"]), capital, dip)
    return {
        **base,
        **dict.fromkeys(MEASURES, math.nan),
        **nt_m,
        **cmp,
        "status": DS.OK,
        "error": "",
        "F_0": zero[0],
        "F_ref": float(ref_m["F"]),
        "reference_reproduced": True,
        "orders_ref": len(ref.attrs["orders"]),
        "fills_ref": len(ref.attrs["fills"]),
        "fills_nt": len(nt.attrs["fills"]),
        "mc_fall": DS.mc_fall(nt["ret"]) if dip and base["decision"] else math.nan,
        "T_dca": math.nan,
    }


def _block(pool: str, k: int) -> dict:
    ctx = _CTX
    grid: Grid = ctx["grid"]
    source, cost, wallet = DS.POOLS[pool]
    first, last = {w: (a, z) for w, a, z in P.rolling_windows(source)}[k]
    try:
        piece = H.window_slice(ctx["panels"][source], first, last, missing=H.MISSING_CLOSES[source])
    except H.WindowSliceError as exc:
        raise Stop("2", f"{source} window {k}: {exc}") from exc
    costs, limits, zeros = ctx["costs"][(cost, wallet)], ctx["limits"], ctx["run0"]
    common = {
        "pool": pool, "stage": stage_of(pool), "source": source, "cost": cost, "wallet": wallet, "window": k,
        "first_close": first, "last_close": last, "rows": len(piece), "year": first.year,
        "decision": pool == DS.DECISION_POOL, "snapshot_id": ctx["snapshot_id"], "commit": ctx["commit"],
    }  # fmt: skip
    rows, failures = [], []

    def failer(base: dict, zero, ref_f: float) -> Callable:
        def fail(exc: Exception | str) -> None:
            error = exc if isinstance(exc, str) else f"{type(exc).__name__}: {exc}"
            rows.append(
                {**base, **dict.fromkeys(MEASURES, math.nan), "status": "failed", "error": error, "F_0": zero[0],
                 "F_ref": ref_f, "reference_reproduced": True, "match": False}  # fmt: skip
            )
            tb = error if isinstance(exc, str) else traceback.format_exc()
            failures.append({"run_id": base["run_id"], "pool": pool, "window": k, "error": error, "traceback": tb})

        return fail

    for c in grid.ceilings:
        for letter in grid.starts:
            s0, f = R.start_of(c, letter)
            sig = DS.window_signal(ctx["signals"][(source, f)], piece.index)
            for ladder, setting in grid.ladders:
                keyed = {**common, "ceiling": c, "start": letter, "s0": s0, "f": f, "ladder": ladder,
                         **dict(zip(DS.SETTING_KEYS, map(float, setting), strict=True))}  # fmt: skip
                rid = R.run_id(stage_of(pool), source, cost, wallet, DS.TRIM, c, k, letter, "dip", setting)
                base, zero = {**keyed, "run_id": rid, "kind": "dip"}, zeros[rid]
                ref, ref_m = _reference(
                    rid,
                    lambda: R._dip_run(piece, costs, limits, (s0, f), c, DS.TRIM, setting, sig, book=False),  # noqa: B023
                    zero,
                    True,
                )
                nt = _nautilus(
                    rid,
                    lambda: ND.run(DS.run_dip, setting, (s0, f), c, DS.TRIM, piece, costs, sig, limits),  # noqa: B023
                    piece, costs, limits, sig, None, failer(base, zero, float(ref_m["F"])),
                )  # fmt: skip
                row = None if nt is None else _pair_row(base, zero, ref, ref_m, nt[0], nt[1], wallet, True)
                if row is not None:
                    rows.append(row)
                if not wants_dca(grid, pool, c, ladder, letter):
                    continue
                did = R.run_id(stage_of(pool), source, cost, wallet, DS.TRIM, c, k, letter, "dca", setting)
                dbase, dzero = {**keyed, "run_id": did, "kind": "dca"}, zeros[did]
                total_ref = float(ref_m["ordered_usd"])
                tref, tref_m = _reference(
                    did,
                    lambda: R._twin_run("dca", piece, costs, limits, (s0, f), c, DS.TRIM, total_ref, None,  # noqa: B023
                                        book=False),  # fmt: skip
                    dzero,
                    False,
                )
                fail = failer(dbase, dzero, float(tref_m["F"]))
                if nt is None:
                    fail("the Nautilus dip run failed: its twin has no total (point 5 (f))")
                    continue
                total_nt = float(nt[1]["ordered_usd"])
                tnt = _nautilus(
                    did,
                    lambda: ND.run(DS.run_twin, "dca", total_nt, (s0, f), c, DS.TRIM, piece, costs, limits),  # noqa: B023
                    piece, costs, limits, None, total_nt, fail,
                )  # fmt: skip
                if tnt is None:
                    continue
                trow = _pair_row(dbase, dzero, tref, tref_m, tnt[0], tnt[1], wallet, False)
                trow.update(total_ref=total_ref, total_nt=total_nt)
                rows.append(trow)
                row["T_dca"] = float(nt[1]["v_end"]) / float(tnt[1]["v_end"]) - 1.0
    return {"runs": frame(rows), "failures": pd.DataFrame(failures, columns=list(FAILURE_COLUMNS))}


def run_block(task: tuple) -> dict:
    """One (pool, window) block; a stop comes back as ``{"stop": (rule, message)}``."""
    try:
        return {**_block(*task), "task": task}
    except Stop as exc:
        return {"stop": (exc.rule, str(exc).split(": ", 1)[1]), "task": task}


def _init_worker(ctx: dict) -> None:
    _CTX.clear()
    _CTX.update(ctx)


def run_blocks(ctx: dict, workers: int, on_result: Callable[[dict], None] | None = None) -> list[dict]:
    """Every block in task order, on ``workers`` SPAWNED processes (1 = this process). After a stop no new block
    starts; blocks already running finish and are returned (and seen) after the stopping one."""
    todo = tasks(ctx["grid"])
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
    if str(HERE) not in sys.path:  # a spawned worker imports this module by name
        sys.path.append(str(HERE))
    with ProcessPoolExecutor(
        max_workers=workers,
        mp_context=multiprocessing.get_context("spawn"),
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
                    for other in later:
                        if not other.cancelled():
                            keep(other.result())
                    break
        except BaseException:
            for future in futures:
                future.cancel()
            raise
    return results


def make_ctx(panels, grid: Grid, limits: Mapping, costs: Mapping, zeros: Mapping, snapshot_id: str,
             commit: str) -> dict:  # fmt: skip
    fs = sorted({R.start_of(c, letter)[1] for c in grid.ceilings for letter in grid.starts})
    return {
        "grid": grid,
        "panels": panels,
        "signals": {(s, f): DS.dip_signal(panels[s], f) for s in H.SOURCES for f in fs},
        "limits": {"min_cash": limits["min_cash"], "max_coin": limits["max_coin"]},
        "costs": dict(costs),
        "run0": dict(zeros),
        "snapshot_id": snapshot_id,
        "commit": commit,
    }


def check_counts(runs: pd.DataFrame, grid: Grid) -> dict:
    """Every pair logged once (hard rule 8): the ids are the list's, in order; else stop rule 5."""
    want = expected_ids(grid)
    got = runs["run_id"].tolist()
    if got != want:
        lost = [i for i in want if i not in set(got)]
        extra = [i for i in got if i not in set(want)]
        twice = sorted({i for i in got if got.count(i) > 1})
        raise Stop("5", f"{len(got)} pairs logged, expected {len(want)}: lost {lost[:3]}, extra {extra[:3]}, "
                        f"twice {twice[:3]} (hard rule 8)")  # fmt: skip
    return {"pairs": len(got), **expected_counts(grid)}


# ------------------------------------------------------------------------------------------------ point 3 and 4


def _median(values) -> float:
    x = np.asarray(values, dtype=float)
    x = x[np.isfinite(x)]
    return float(np.median(x)) if len(x) else math.nan


def _largest(values) -> float:
    x = np.asarray(values, dtype=float)
    x = x[np.isfinite(x)]
    return float(x.max()) if len(x) else math.nan


def _share(held, legs) -> float:
    h, n = float(np.nansum(np.asarray(held, dtype=float))), float(np.nansum(np.asarray(legs, dtype=float)))
    return h / n if n else math.nan


def _ok(frame_: pd.DataFrame) -> pd.DataFrame:
    return frame_[frame_["status"].to_numpy() == DS.OK]


def _worst(dips: pd.DataFrame, c: float) -> dict | None:
    pools = {name: dips[dips["pool"].to_numpy() == name] for name in DS.POOLS}
    return DS.worst_run(pools, c)


def _reshuffled(dec: pd.DataFrame) -> dict:
    mc = _ok(dec)["mc_fall"].to_numpy(dtype=float)
    return {"runs": int(len(mc)), "median": _median(mc), "largest": _largest(mc),
            "above_budget": int((mc > BUDGET).sum())}  # fmt: skip


def _usage(dec: pd.DataFrame, small: pd.DataFrame) -> dict:
    """Sales back to the ceiling, the busiest 30 days, fees and gas a year (decision pool), the held-back share at
    500 USD (READINGS['point_3'])."""
    d, s = _ok(dec), _ok(small)
    return {
        "runs": int(len(d)),
        "fixes_median": _median(d["fixes"]),
        "fixes_largest": _largest(d["fixes"]),
        "busiest_orders_30d_largest": _largest(d["busiest_orders_30d"]),
        "fees_pct_per_year_median": _median(d["fees_pct_per_year"]),
        "gas_pct_per_year_median": _median(d["gas_pct_per_year"]),
        "small_runs": int(len(s)),
        "held_back_share_500": _share(s["held_legs"], s["buy_legs"]),
    }


def match_record(runs: pd.DataFrame, grid: Grid) -> dict:
    """Point 2: met when every pair of the list is logged, none failed, and every one is inside the rule."""
    want = len(expected_ids(grid))
    failed = int((runs["status"].to_numpy() != DS.OK).sum())
    inside_ = runs["match"].to_numpy() == True  # noqa: E712 (object column: True, False or None)
    ok = _ok(runs)
    gaps = []
    for row in runs[~inside_].to_dict("records"):
        what = [k for k in ("events_equal", "orders_equal", "kinds_equal", "reasons_equal", "flags_equal")
                if row[k] is not True]  # fmt: skip
        if not row["F_gap"] <= F_TOL:
            what.append("F_gap")
        if not row["leg_usd_gap"] <= USD_TOL:
            what.append("leg_usd_gap")
        gaps.append({"run_id": row["run_id"], "status": row["status"], "differs": what,
                     "F_gap": row["F_gap"], "leg_usd_gap": row["leg_usd_gap"]})  # fmt: skip
    return {
        "met": bool(len(runs) == want and failed == 0 and inside_.all()),
        "pairs": int(len(runs)),
        "expected": want,
        "failed": failed,
        "inside": int(inside_.sum()),
        "gaps": len(gaps),
        "gap_runs": gaps[:50],
        "F_gap_largest": _largest(ok["F_gap"]),
        "leg_usd_gap_largest": _largest(ok["leg_usd_gap"]),
        "leg_cost_gap_usd_largest": _largest(ok["leg_cost_gap_usd"]),
    }


def report(runs: pd.DataFrame, grid: Grid) -> dict:
    """Point 3's numbers, point 4's judgment and the wording, from the runs table alone."""
    dips = runs[runs["kind"].to_numpy() == "dip"]
    match = match_record(runs, grid)
    ceilings, outcomes = {}, {}
    for c in grid.ceilings:
        at = runs[runs["ceiling"].to_numpy() == c]
        d = dips[dips["ceiling"].to_numpy() == c]
        outcome = DS.fit_outcome(d, BUDGET)
        if outcome == DS.FITS and (at["status"].to_numpy() != DS.OK).any():
            outcome = DS.MISSING
        outcomes[c] = outcome
        dec = d[d["decision"].to_numpy() == True]  # noqa: E712
        default = d["ladder"].to_numpy() == "default"
        reshuffled = {ladder: _reshuffled(dec[dec["ladder"].to_numpy() == ladder]) for ladder, _ in grid.ladders}
        ceilings[c] = {
            "offered": c in OFFERED,
            "dip_runs": int(len(d)),
            "failed_runs": int((at["status"].to_numpy() != DS.OK).sum()),
            "outcome": outcome,
            "worst": _worst(d, c),
            "worst_default": _worst(d[default], c),
            "reshuffled": reshuffled,
            "reshuffled_larger_largest": _largest([r["largest"] for r in reshuffled.values()]),
            "default_ladder": _usage(dec[dec["ladder"].to_numpy() == "default"],
                                     d[default & (d["pool"].to_numpy() == SMALL_POOL)]),  # fmt: skip
        }
    rng = DS.steady_range(outcomes)
    top = rng["top"]
    worst_top = None if top == DS.NO_STEADY or ceilings[top]["worst"] is None else ceilings[top]["worst"]["W"]
    sc, sl, letters = grid.suggested
    s = dips[(dips["ceiling"].to_numpy() == sc) & (dips["ladder"].to_numpy() == sl) & dips["start"].isin(letters)]
    s_dec = s[s["decision"].to_numpy() == True]  # noqa: E712
    t = _ok(s_dec)["T_dca"].to_numpy(dtype=float)
    t = t[np.isfinite(t)]
    suggested = {
        "ceiling": sc,
        "ladder": sl,
        "starts": list(letters),
        "kept": sc in rng["range"],
        "dip_runs": int(len(s)),
        "worst": _worst(s, sc),
        "reshuffled": _reshuffled(s_dec),
        "usage": _usage(s_dec, s[s["pool"].to_numpy() == SMALL_POOL]),
        "T_dca": {"pairs": int(len(t)), "median": _median(t), "share_above_0": float((t > 0).mean()) if len(t) else
                  math.nan},  # fmt: skip
    }
    offered = [c for c in rng["range"] if c in OFFERED]
    if not match["met"]:
        shows, why = False, "the match rule is not met: every gap is triaged before any number is shown (point 2)"
    elif top == DS.NO_STEADY:
        shows, why = False, DS.NO_STEADY
    elif not suggested["kept"]:
        shows, why = False, f"ceiling {sc:g} is dropped: the suggested start is not offered (point 4)"
    else:
        shows, why = True, ""
    return {
        "budget": BUDGET,
        "match": match,
        "ceilings": ceilings,
        "point_4": {
            "outcomes": outcomes,
            "range": rng["range"],
            "top": top,
            "cut": rng["cut"],
            "dropped": [c for c in grid.ceilings if c not in rng["range"]],
            "margin_to_budget": None if worst_top is None else BUDGET - worst_top,
            "offered": offered,
        },
        "suggested": suggested,
        "wording": {"worst_fall": WORDING["any"] if match["met"] else WORDING["tested"],
                    "reshuffled_fall": WORDING["tested"]},  # fmt: skip
        "app": {"shows": shows, "why": why},
    }


# ------------------------------------------------------------------------------------------------ the timing


def measure_throughput(limits: Mapping, config_dir: Path | None, reps: int) -> dict:
    """Point 5 (e) (READINGS['time']): seconds per pair on synthetic bars and the projection over N1's list."""
    panel = R.timing_panel()
    piece = panel.iloc[: R.TIMING_ROWS]
    costs = R.cost_models(config_dir)[("1x", DS.DEPOSIT)]
    lim = {"min_cash": limits["min_cash"], "max_coin": limits["max_coin"]}
    c = R.TIMING_CEILING
    start = R.start_of(c, R.TIMING_START)
    sig = DS.window_signal(DS.dip_signal(panel, start[1]), piece.index)
    seconds: dict[str, list[float]] = {"default": [], "deepest": [], "dca": [], "mc": []}

    def stop(exc):
        raise exc if isinstance(exc, Exception) else RuntimeError(exc)

    for _ in range(reps):
        for ladder, setting in LADDERS:
            t0 = time.perf_counter()
            ref, ref_m = R._dip_run(piece, costs, lim, start, c, DS.TRIM, setting, sig, book=False)
            DS.events_hash(ref), DB.orders_hash(ref)
            nt = _nautilus("timing", lambda: ND.run(DS.run_dip, setting, start, c, DS.TRIM, piece, costs, sig, lim),  # noqa: B023
                           piece, costs, lim, sig, None, stop)  # fmt: skip
            compare(ref, nt[0], float(ref_m["F"]), float(nt[1]["F"]), costs.capital_usd, True)
            seconds[ladder].append(time.perf_counter() - t0)
            if ladder == "default":
                t0 = time.perf_counter()
                total = float(ref_m["ordered_usd"])
                tref, tref_m = R._twin_run("dca", piece, costs, lim, start, c, DS.TRIM, total, None, book=False)
                DB.orders_hash(tref)
                total_nt = float(nt[1]["ordered_usd"])
                tnt = _nautilus("timing", lambda: ND.run(DS.run_twin, "dca", total_nt, start, c, DS.TRIM, piece,  # noqa: B023
                                                         costs, lim), piece, costs, lim, None, total_nt, stop)  # fmt: skip
                compare(tref, tnt[0], float(tref_m["F"]), float(tnt[1]["F"]), costs.capital_usd, False)
                seconds["dca"].append(time.perf_counter() - t0)
                t0 = time.perf_counter()
                DS.mc_fall(nt[0]["ret"])
                seconds["mc"].append(time.perf_counter() - t0)
    med = {k: float(np.median(v)) for k, v in seconds.items()}
    n = expected_counts(PLAN_GRID)
    decision_dips = len(PLAN_GRID.ceilings) * len(PLAN_GRID.starts) * len(PLAN_GRID.ladders) * len(
        PLAN_GRID.windows["KRAKEN"]
    )
    cpu = (n["per_ladder"] * (med["default"] + med["deepest"]) + n["dca"] * med["dca"] + decision_dips * med["mc"]) / 60
    return {
        "reps": reps,
        "seconds": med,
        "counts": {**n, "decision_dips": decision_dips},
        "cpu_minutes": cpu,
        "wall_minutes_on_2_workers": cpu / 2,
    }


# ------------------------------------------------------------------------------------------------ start guards


def git_state() -> dict:
    return R.git_state(REPO)


def tracked_dir(out: Path, synthetic: bool) -> Path:
    return Path(out) / "tracked" if synthetic else TRACKED


def runlog_path(out: Path, synthetic: bool) -> Path:
    return tracked_dir(out, synthetic) / "RUNLOG.jsonl"


def copies_dir(out: Path, synthetic: bool, k: int) -> Path:
    base = tracked_dir(out, synthetic)
    return base if k == 0 else base / f"rerun{k}"


def rerun_row_present(plan_text: str, k: int) -> bool:
    section = R.amendments_list(plan_text) or ""
    return any(line.startswith(f"- **N1 rerun {k}") for line in section.splitlines())


def check_real_paths(out: Path, run0_dir: Path, config_dir: Path | None, catalog_dir: Path) -> None:
    pinned = {"--out-dir": (out, DEFAULT_OUT), "--run0-dir": (run0_dir, DEFAULT_RUN0),
              "--catalog-dir": (catalog_dir, DEFAULT_CATALOG)}  # fmt: skip
    for flag, (got, want) in pinned.items():
        if Path(got).resolve() != Path(want).resolve():
            raise Refusal(f"{flag} {got}: a real rerun uses {want} only")
    if config_dir is not None and Path(config_dir).resolve() != (REPO / "config").resolve():
        raise Refusal(f"--config-dir {config_dir}: a real rerun reads config/ only")


def check_layout(out: Path, k: int, data: str, synthetic: bool) -> None:
    """Point 5 (f): a rerun runs once, never resumed; rerun k >= 1 follows rerun k - 1's start."""
    if not 0 <= k <= MAX_RERUNS:
        raise Refusal(f"--rerun {k}: one real rerun (0) and at most {MAX_RERUNS} more (point 5 (f))")
    if (Path(out) / f"rerun{k}").exists():
        raise Refusal(f"{Path(out) / f'rerun{k}'} exists: a rerun is never resumed (point 5 (f))")
    starts = [e for e in R.runlog_entries(runlog_path(out, synthetic)) if "event" not in e and e.get("data") == data]
    if any(e.get("rerun") == k for e in starts):
        raise Refusal(f"the RUNLOG already records {data} rerun {k}: a rerun runs once (point 5 (f))")
    if k and not any(e.get("rerun") == k - 1 for e in starts):
        raise Refusal(f"--rerun {k}: the RUNLOG holds no start line of {data} rerun {k - 1}")


def start_guards(args) -> dict:
    """Every start guard (module docstring), before anything is written."""
    synthetic = args.synthetic is not None
    if args.workers < 1:
        raise Refusal(f"--workers {args.workers}: at least 1")
    k = args.rerun
    out, run0_dir, catalog_dir = Path(args.out_dir), Path(args.run0_dir), Path(args.catalog_dir)
    config_dir = Path(args.config_dir) if args.config_dir else None
    data = "synthetic" if synthetic else "real"
    if synthetic:
        R.check_out_dir(out)
    else:
        check_real_paths(out, run0_dir, config_dir, catalog_dir)
    check_layout(out, k, data, synthetic)
    if k and not synthetic and not rerun_row_present(PLAN.read_text(), k):
        raise Refusal(f"--rerun {k}: PLAN.md section 12 lists no '- **N1 rerun {k}' item (point 5 (f))")
    git = git_state()
    if git["dirty"] and not synthetic:
        raise Refusal(f"the git tree is dirty: commit first (point 5 (a)). Changes: {git['changes'][:10]}")
    run0 = read_run0(run0_dir, synthetic, args.synthetic)
    pinned = check_pinned(run0["start"]["file_hashes"], config_dir)
    grid = FAST if synthetic else PLAN_GRID
    zeros = run0_values(run0_dir, expected_ids(grid))
    snapshot = R.read_snapshot(catalog_dir, synthetic)
    if not synthetic and snapshot["snapshot_id"] != run0["start"].get("snapshot", {}).get("snapshot_id"):
        raise Refusal("the catalog's snapshot is not the one run 0 read (point 5 (b))")
    limits = R.steady_limits(config_dir, synthetic)
    costs = R.cost_models(config_dir)
    try:
        timing = measure_throughput(limits, config_dir, TIMING_REPS)
    except Exception as exc:
        raise Refusal(f"the timing failed: {type(exc).__name__}: {exc}") from exc
    if not synthetic and timing["cpu_minutes"] > CPU_MINUTES_MAX:
        raise Refusal(
            f"point 5 (e): the projection is {timing['cpu_minutes']:.1f} CPU-minutes, above {CPU_MINUTES_MAX:g}: ask "
            "the owner before the rerun"
        )
    return {
        "k": k, "out": out, "run0_dir": run0_dir, "catalog_dir": catalog_dir, "config_dir": config_dir,
        "synthetic": synthetic, "data": data, "git": git, "run0": run0, "pinned": pinned,
        "hashes": all_hashes(pinned, config_dir), "grid": grid, "zeros": zeros, "snapshot": snapshot,
        "limits": limits, "costs": costs, "timing": timing,
    }  # fmt: skip


# ------------------------------------------------------------------------------------------------ the rerun


def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--run0-dir", default=str(DEFAULT_RUN0))
    ap.add_argument("--catalog-dir", default=str(DEFAULT_CATALOG))
    ap.add_argument("--config-dir", default=None)
    ap.add_argument("--rerun", type=int, default=0, metavar="K", help="rerun K (0; 1 or 2 under a dated row)")
    ap.add_argument("--workers", type=int, default=2, help="spawned worker processes (default 2)")
    ap.add_argument("--synthetic", type=int, default=None, metavar="SEED", help="dry run on synthetic bars")
    ap.add_argument("--time", action="store_true", help="only the timing, into --out-dir (a scratch folder)")
    return ap.parse_args(argv)


def timing_only(args) -> int:
    if args.synthetic is not None or args.rerun:
        raise Refusal("--time runs on its own (with --out-dir and optionally --config-dir)")
    out = Path(args.out_dir)
    R.check_out_dir(out)
    config_dir = Path(args.config_dir) if args.config_dir else None
    limits = R.steady_limits(config_dir, synthetic=True)
    timing = measure_throughput(limits, config_dir, TIMING_REPS)
    R.write_json(out / "timing.json", {"utc": R.utc_now(), "script": SCRIPT, "timing": timing})
    print(
        f"N1 projection: {timing['cpu_minutes']:.1f} CPU-minutes for the {timing['counts']['total']} pairs "
        f"(limit {CPU_MINUTES_MAX:g}; about {timing['wall_minutes_on_2_workers']:.1f} minutes on 2 workers). "
        f"Written to {out / 'timing.json'}",
        flush=True,
    )
    return 0


def block_name(task: tuple) -> str:
    return f"{task[0].replace(' ', '_')}_{task[1]:02d}"


def rerun(g: dict, args, run_dir: Path, summary: dict) -> dict:
    loader = R.synthetic_bar_loader(args.synthetic) if g["synthetic"] else None
    panels = load_panels(g["catalog_dir"], g["config_dir"], loader)
    summary["panels"] = {s: R.panel_record(panels[s]) for s in H.SOURCES}  # before any check
    R.write_json(run_dir / "summary.json", summary)
    check_panels(panels, g["run0"]["start"]["panels"], g["synthetic"])
    ctx = make_ctx(panels, g["grid"], g["limits"], g["costs"], g["zeros"], g["snapshot"]["snapshot_id"],
                   g["git"]["commit"])  # fmt: skip
    blocks = run_dir / "blocks"
    progress = summary["progress"] = {"blocks": len(tasks(g["grid"])), "blocks_logged": 0, "pairs_logged": 0}

    def logged(result: dict) -> None:  # every block's tables as it returns (point 5 (f))
        if "stop" in result:
            return
        R.write_parquet(result["runs"], blocks / f"{block_name(result['task'])}.runs.parquet")
        R.write_parquet(result["failures"], blocks / f"{block_name(result['task'])}.failures.parquet")
        progress["blocks_logged"] += 1
        progress["pairs_logged"] += len(result["runs"])
        R.write_json(run_dir / "summary.json", summary)

    results = run_blocks(ctx, args.workers, logged)
    done = [r for r in results if "stop" not in r]
    kept = [r["runs"] for r in done if len(r["runs"])]
    runs = pd.concat(kept, ignore_index=True) if kept else frame([])
    lost = [r["failures"] for r in done if len(r["failures"])]
    failures = pd.concat(lost, ignore_index=True) if lost else pd.DataFrame(columns=list(FAILURE_COLUMNS))
    R.write_parquet(runs, run_dir / "runs.parquet")
    R.write_parquet(failures, run_dir / "failures.parquet")
    for r in results:
        if "stop" in r:
            raise Stop(r["stop"][0], f"block {block_name(r['task'])}: {r['stop'][1]}")
    counts = check_counts(runs, g["grid"])
    return {"runs": runs, "failures": failures, "counts": counts, "report": report(runs, g["grid"])}


def end_checks(g: dict) -> None:
    """Stop rule 5 at the end: no hashed file and none of run 0's two records changed during the rerun."""
    if all_hashes(g["pinned"], g["config_dir"]) != g["hashes"]:
        raise Stop("5", "a hashed file changed during the rerun (point 5 (c))")
    run0_dir = Path(g["run0_dir"])
    now = (_sha(run0_dir / "start.json"), _sha(run0_dir / "runs.parquet"))
    if now != (g["run0"]["start_sha256"], g["run0"]["runs_sha256"]):
        raise Stop("5", "run 0's records changed during the rerun (point 5 (g))")


def run(args) -> int:
    g = start_guards(args)
    k, out, synthetic = g["k"], g["out"], g["synthetic"]
    run_dir, copies = out / f"rerun{k}", copies_dir(out, synthetic, k)
    run0 = g["run0"]
    start = {
        "utc": R.utc_now(),
        "script": SCRIPT,
        "study": STUDY,
        "amendment": "N1",
        "rerun": k,
        "data": g["data"],
        "synthetic_seed": args.synthetic,
        "workers": args.workers,
        "platform": {"sys_platform": sys.platform, "system": platform.system(),
                     "python": sys.version.split()[0], "start_method": "spawn"},  # fmt: skip
        "git": g["git"],
        "config_hash": config_hash(g["hashes"]),
        "file_hashes": g["hashes"],
        "pinned_files": sorted(g["pinned"]),
        "run0": {"dir": run0["dir"], "start_sha256": run0["start_sha256"], "runs_sha256": run0["runs_sha256"],
                 "commit": run0["start"].get("git", {}).get("commit"), "config_hash": run0["start"].get("config_hash")},
        "snapshot": g["snapshot"],
        "risk_limits": g["limits"],
        "budget": BUDGET,
        "costs": {f"{c} {w:.0f}": asdict(m) for (c, w), m in g["costs"].items()},
        "grid": g["grid"].record(),
        "timing": g["timing"],
        "out_dir": str(out),
        "config_dir": None if g["config_dir"] is None else str(g["config_dir"]),
        "catalog_dir": str(g["catalog_dir"]),
        "tracked_copies_dir": str(copies),
        "readings": READINGS,
    }  # fmt: skip
    run_dir.mkdir(parents=True)
    R.write_json(run_dir / "start.json", start)
    R.write_json(copies / "start.json", start)
    log = runlog_path(out, synthetic)
    R.append_runlog(log, {"utc": start["utc"], "script": SCRIPT, "rerun": k, "commit": g["git"]["commit"],
                          "dirty": g["git"]["dirty"], "config_hash": start["config_hash"],
                          "snapshot_id": g["snapshot"]["snapshot_id"], "data": g["data"], "out_dir": str(out)})  # fmt: skip
    summary = {"study": STUDY, "amendment": "N1", "rerun": k, "data": g["data"], "status": "started"}
    R.write_json(run_dir / "summary.json", summary)
    print(f"N1 rerun {k} ({g['data']}, grid {g['grid'].name}) started; config hash {start['config_hash'][:16]}",
          flush=True)  # fmt: skip
    t0 = time.time()

    def end(status: str, event: str, **extra) -> None:
        summary.update(status=status, runtime_s=time.time() - t0, **extra)
        R.write_json(run_dir / "summary.json", summary)
        R.append_runlog(log, {"utc": R.utc_now(), "script": SCRIPT, "rerun": k, "data": g["data"], "event": event})

    try:
        results = rerun(g, args, run_dir, summary)
        end_checks(g)
        text = R.csv_text(results["runs"], float_format="%.17g")
        packed = R.gzip_bytes(text)
        R.write_bytes(copies / "runs.csv.gz", packed)
        final = {"counts": results["counts"], "failed_runs": int(len(results["failures"])),
                 "runs_csv_gz": {"rows": int(len(results["runs"])), "sha256": hashlib.sha256(packed).hexdigest()},
                 "report": results["report"]}  # fmt: skip
    except Stop as exc:
        end(f"stopped: {exc}", f"stop rule {exc.rule}", stop={"rule": exc.rule, "message": str(exc)})
        print(f"STOP: {exc}", file=sys.stderr)
        return 3
    except Exception as exc:
        end(f"crashed: {type(exc).__name__}: {exc}", "crashed", traceback=traceback.format_exc())
        raise
    end("complete", "complete", **final)
    R.write_json(copies / "summary.json", {k_: v for k_, v in summary.items() if k_ != "runtime_s"})
    rep = final["report"]
    print(
        f"N1 rerun {k} complete: {final['counts']['pairs']} pairs, {final['failed_runs']} failed, match "
        f"{'met' if rep['match']['met'] else 'NOT met'} ({rep['match']['gaps']} gaps); range {rep['point_4']['range']}"
        f", app shows {rep['app']['shows']}",
        flush=True,
    )
    return 0


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        return timing_only(args) if args.time else run(args)
    except Refusal as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
