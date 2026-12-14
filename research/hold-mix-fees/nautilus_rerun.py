"""hold-mix-fees: amendment N1's NautilusTrader rerun (``research/hold-mix-fees/PLAN.md`` section 12; "12.x" below is a
subsection of section 12, "section" a section of PLAN.md).

Every number the app may show for the "hold this mix" tool with the 10 USD minimum comes from this rerun's
NautilusTrader runs (AGENTS.md hard rule 3): ``lab.runner.nautilus_keep.run`` runs ``holdmin.hold_mix_min`` on a
NautilusTrader engine with the reference engine's own decision step (option B). Each Nautilus run is paired with a
fresh run of the reference engine (``holdmin.py`` on ``keep.py``), which must first reproduce the reported run's logged
``path_hash``, F (``max_drawdown``) and customer fees (``fees_pct_per_year``) bit for bit, read from its
``runs.parquet`` (run 0's, or its amendment run's), or the rerun stops (12.2). Train bars only: every panel comes from
``load_panel`` with ``last_close`` = 2023-01-01 00:00 UTC.

    uv run python research/hold-mix-fees/nautilus_rerun.py --time --out-dir <scratch>     # 12.1's projection, first
    uv run python research/hold-mix-fees/nautilus_rerun.py                                # the real rerun
    uv run python research/hold-mix-fees/nautilus_rerun.py --rerun 1                      # 12.6 (f), a dated item
    uv run python research/hold-mix-fees/nautilus_rerun.py --synthetic 7 --run0-dir <dry run 0's run0> \\
        --out-dir <scratch>                                                                # a dry run

**The runs (12.1).** The offered bands (0.30, 0.50) x the caps a customer can pick (1, 2, 4, 8, none) x the 27 mixes
x every rolling window of both sources (60 + 52) x 500, 5,000, 15,000 and 50,000 USD x 1x and 2x (241,920), and the
full runs at the same settings, both sources, without and with the yearly reset (8,640): 250,560 pairs
(:func:`expected_ids`). A block is one (source, scope, window); blocks run on ``--workers`` SPAWNED processes (the
Nautilus engine hangs in forked workers).

**Start guards, before anything is written (exit 2).** A real rerun uses the pinned folders only (``--out-dir``
results/hold-mix-fees/nautilus, ``--run0-dir`` results/hold-mix-fees/run<j> of the reported run j, ``--config-dir``
unset or config/, ``--catalog-dir`` data/catalog) and a dry run never writes into the repo or
results/hold-mix-fees; a dirty tree refuses a real rerun (a dry run records it); ``--rerun k`` (0 to 2) refuses an
existing ``rerun<k>/`` or a RUNLOG line of rerun k, and k >= 1 needs rerun k - 1's RUNLOG start line and (real) a
``- **N1 rerun k`` item in section 14's amendments list; the reported run (real: the last real run in ``run.py``'s
RUNLOG, ended 'complete') must be the run in ``--run0-dir``, of the same data (a dry run: the same synthetic seed),
and hold every run of the list once, ok; every ``lab/`` and ``config/`` file in its ``file_hashes``, and ``run.py``,
must be byte-identical (12.6 (c), L5); the catalog's snapshot id and bars hash must be section 3's and the run's
(real); Steady's values as stop rule 11 reads them (a real rerun refuses unless min cash 0.20, coin cap 0.60, budget
0.35, L 2 and the choices [1, 2, 4, 8, none]: 12.6 (d)); the timing, above 480 CPU-minutes, refuses a real rerun
(12.6 (e), L3; a dry run records it).

**Then, in order:** the start record (``rerun<k>/start.json`` and its tracked copy) and a RUNLOG line are written
before any bar is read (12.6 (d)); the panels are loaded through a guard that refuses a request reaching past
2023-01-01 before the loader is asked, and ``run.py``'s guard refuses a returned close past it (stop rule 3); the
panels must pass section 3's checks and equal the run's recorded panels (stop rule 2); every pair runs; each block's
tables are written as it returns. Stops (exit 3, nothing reported, every block that returned kept): a fresh
reference run that differs from the reported run or raises; a Nautilus run whose checks fail
(``holdmin.check_min`` on what the step saw, ``keep.check_keep``, ``keep.check_book`` at ``nautilus.TOL`` plus
``unit_step_bound``, ``holdmix.check_path``, a booked fee more than 1e-9 USD off the cost model) or whose own
consistency check raises; a lost or doubled pair at the count; a hashed file or the reported run's records changing
during the rerun. A Nautilus run that raises anything else is a failed pair: logged with its error and traceback,
counted, and the numbers it feeds MISSING (12.6 (f)).

**A pair outside the match rule does not stop the rerun.** The script triages it (12.2, (a)-(c)) and logs the
outcome; the match rule is met when every pair is inside it or stands as a gap, none failed (READINGS['match']).

**Outputs (12.7).** ``<out>/rerun<k>/``: ``start.json``, ``summary.json``, ``blocks/``, ``runs.parquet`` and
``failures.parquet`` (untracked). Tracked (``research/hold-mix-fees/nautilus/``, a dry run's ``<out>/tracked/``; rerun
k >= 1 in ``rerun<k>/`` there): ``start.json``, ``runs.csv.gz`` (one row per pair, full precision; above 45 MB the 1x
rows), ``summary.json`` (12.3-12.5's numbers, the match and 12.4's comparison) and the shared ``RUNLOG.jsonl``.
NAUTILUS.md is written after the rerun, by the lead.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib._bootstrap
import importlib.util
import json
import math
import multiprocessing
import operator
import pickle
import platform
import re
import sys
import time
import traceback
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from lab.config import CONFIG_DIR
from lab.data import catalog
from lab.data.external import HoldoutWindowError
from lab.data.synthetic import synthetic_market
from lab.runner import holdmin as M
from lab.runner import holdmix as H
from lab.runner import keep as K
from lab.runner import nautilus_keep as NK
from lab.runner import portfolio as pf
from lab.runner.nautilus import NautilusRunError
from lab.runner.portfolio import LIMIT_TOL, WEIGHT_COLUMNS
from lab.runner.reference import Costs
from lab.validation import montecarlo

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
RUN_MODULE = "hold_mix_fees_run"  # the name tests/test_holdfees_run.py loads run.py under


def _load_run():
    """``run.py``, imported once (its loaders, panel checks, guards, hashing and the run ids)."""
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
RESULTS = REPO / "results" / STUDY  # run.py's results folder (the reported run's records are read there)
DEFAULT_OUT = RESULTS / "nautilus"
DEFAULT_RUN0 = RESULTS / "run0"
DEFAULT_CATALOG = REPO / "data" / "catalog"
TRACKED = HERE / "nautilus"
PINNED_PREFIXES = ("lab/", "config/")
PINNED_SCRIPTS = ("research/hold-mix-fees/run.py",)  # L5: run.py pinned as the reported run recorded it
NAUTILUS_FILES = (  # 12.2 "Bugs" and 12.6 (c): not in run 0's config hash, pinned by hash in the start record
    "lab/runner/nautilus_keep.py",
    "lab/runner/nautilus_portfolio.py",
    "lab/runner/nautilus_dollars.py",
    "lab/runner/nautilus.py",
    "lab/costs/fees.py",
    "lab/costs/__init__.py",
)
RECORDED_FILES = (  # 12.6 (c): recorded by hash with the pinned files (they make the config hash)
    "research/hold-mix-fees/PLAN.md",
    "research/hold-mix-fees/nautilus_rerun.py",
    "tests/test_holdfees_nautilus_rerun.py",
    "tests/test_nautilus_keep.py",
    *NAUTILUS_FILES,
    "pyproject.toml",
    "uv.lock",
)
LAST_CLOSE = pd.Timestamp("2023-01-01 00:00", tz="UTC")  # the last train close (section 3; 12.6 (b))
MIN = R.MIN  # 10 USD a swap
BANDS = M.OFFERED_BANDS  # (0.30, 0.50)
CAPS = (1, 2, 4, 8, None)  # the caps a customer can pick, in M.APP_LABELS order
WALLETS = M.WALLETS  # 500, 5,000, 15,000, 50,000 USD
COSTS = H.COST_LABELS  # 1x, 2x
FULL_RESETS = (None, H.RESET_DAYS)
TOL_SHARE = 1e-6  # 12.2: the closeness measures (shares of the wallet, percentage points, d-bar)
RET_TOL = 1e-9  # 12.2: each row's return, plus unit_step_bound
ROUND = 5e-13  # 12.2 (c): half of the 12th decimal the step sees
WEIGHT_TOL = NK.TOL  # L4: a band or limit edge's weight difference, plus unit_step_bound at t
LEG_COST_TOL = 1e-9  # USD: a booked fee against the cost model (12.2, #107)
CPU_MINUTES_MAX = 480.0  # 12.1 and 12.6 (e), L3
MAX_RERUNS = 2  # 12.6 (f): one real rerun and at most 2 more
TIMING_REPS = 3
MC_BLOCK, MC_SIMS, MC_SEED, MC_PERCENTILE = 20, 1000, 0, 5  # 12.3 item 8
MC_POOL = ("KRAKEN", "rolling", 5000.0, "1x")
COMMIT_LIMIT_BYTES = 45_000_000  # 12.7: above this the tracked runs.csv.gz holds the 1x rows
HYPOTHETICAL = "hypothetical: simulated on 2017-2022 prices, in-sample, NautilusTrader, measured costs"
WORDING = "worst drop in 2017-2022 (any 12 months or the whole period)"
EQUAL_PATH = (  # 12.2: these are equal
    "out_days_per_year",
    "in_band_share",
    "longest_out_days",
    "rebalances",
    "rebalances_band",
    "rebalances_limit",
    "rebalances_reset",
    "max_in_30d",
)
EQUAL_COUNTS = ("kept_swaps", "sent_swaps")
SHARE_GAPS = {  # 12.2: within 1e-6, as shares of the wallet, percentage points or d-bar (column, scale)
    "F_gap": ("max_drawdown", 1.0),
    "worst_day_gap": ("worst_day", 1.0),
    "worst_week_gap": ("worst_week", 1.0),
    "max_leg_gap": ("max_leg_pct", 0.01),
    "max_turnover_gap": ("max_day_turnover_pct", 0.01),
    "first_leg_gap": ("first_max_leg_pct", 0.01),
    "first_turnover_gap": ("first_turnover_pct", 0.01),
    "fees_gap": ("fees_pct_per_year", 1.0),
    "gas_gap": ("gas_pct_per_year", 1.0),
    "dist_gap": ("dist_mean", 1.0),
}

READINGS = {
    "list": "12.1's runs in this order: blocks by source (Kraken, Binance), then the rolling windows k rising, then "
    "the full run; in a block the mixes in holdmix.MIXES order, the bands 0.30 then 0.50, the caps 1, 2, 4, 8, none, "
    "the resets none then 365 (full runs only), the wallets rising, 1x before 2x. Each pair's run id is the reported "
    "run's (run.py's run_id: comparator grid, the lab's reading, m 10).",
    "reported_run": "The reported run is the last real run.py run whose start line is in run.py's RUNLOG, and it must "
    "have ended 'complete'; --run0-dir must be its folder. Every run of the list must be in its runs.parquet once, "
    "status ok: a failed one has no path_hash, F or fees to reproduce (12.2), so the rerun refuses and that run needs "
    "an amendment run of run 0 first. Its start.json, runs.parquet and decision.json SHA-256 go in the start record "
    "and are checked again at the end (12.6 (g)). Every lab/ and config/ file of its file_hashes, and "
    "research/hold-mix-fees/run.py (L5: the rerun reads its Steady settings, panel checks, runs and 12.4's "
    "comparison), must have the SHA-256 recorded there, else the rerun refuses (12.6 (c)).",
    "reference": "The fresh reference run is holdmin.hold_mix_min on the rerun's commit with run.py's per-run checks "
    "(check_min, check_keep; no book). Its path_hash, max_drawdown and fees_pct_per_year must equal the reported "
    "run's bit for bit; a difference, or a reference run that raises, is stop rule 5.",
    "nautilus": "nautilus_keep.run(holdmin.hold_mix_min, ...). A ConsistencyError or NautilusRunError it raises, or "
    "any failure of its checks or measures, is stop rule 5; any other exception is a failed pair (logged with its "
    "traceback, counted, the numbers it feeds MISSING: 12.6 (f)).",
    "checks": "On every Nautilus run: holdmin.check_min (it replays every close from seen_value and seen_weights, as "
    "the step saw them, and runs holdmix.check_path), keep.check_keep, keep.check_book at nautilus.TOL plus the "
    "run's largest unit_step_bound, holdmix.check_path again through path_metrics, and every booked fee within 1e-9 "
    "USD of usd * rate(usd) + gas (12.2, #107).",
    "measures": "A Nautilus run's measures (12.2, #107): path_metrics on a copy whose weight columns are seen_weights "
    "(as the rule saw them: its band and limit tests read them); trade_sizes from the swap log, which holds no "
    "re-cut (nautilus_keep's fills; the turnover column's re-cut part is a unit step at most); money_metrics on a "
    "copy whose fill log's fees are the cost model's and whose cost column is rebuilt from them over each leg's V_open "
    "(usd / |weight change|), so its bit-level identities hold by construction; then the fee measures are "
    "Nautilus's own bookings: fees_pct_per_year and gas_pct_per_year row by row as cost[t] * (C_t - n_t gas) / C_t "
    "and cost[t] * n_t gas / C_t over the legs of rows >= 2 (C_t the commissions booked on row t, n_t its legs, "
    "cost[t] Nautilus's cost column), fees_usd_per_year from the booked commissions less gas, first_cost_pct = 100 "
    "cost[1], first_cost_usd the booked commissions of row 1. min_metrics reads the swap log, whose cost is the "
    "booked commission. F, the falls, the counts and the closeness numbers are Nautilus's own returns and weights. "
    "The reference run's measures are run.py's (path_metrics on the result itself).",
    "swap_sizes": "12.3 item 6's smallest swaps per run, from the swap log (no re-cut): min_swap_brf_usd the smallest "
    "leg of a first, band or reset order that was not forced, min_swap_limit_usd of a limit order, "
    "min_swap_forced_usd a forced coin's leg (holdmin.min_metrics' kinds); NaN without such a leg.",
    "compare": "12.2's match rule. Equal: the decisions at every close 0 .. n-2 (each order's close, reason, in-wait "
    "flag, kept and forced coins; the held closes; the closes below the minimum), the swap log's (bar, coin) legs, "
    "kept_swaps and sent_swaps, and D_out, the in-band share, the longest spell out, the rebalance counts (all, band, "
    "limit, reset) and max_in_30d. Within 1e-6: each swap's USD at the fill over the reference wallet's seen_value at "
    "its order's close, the smallest rebalance and first-buy swaps likewise, F, the worst day, the worst 7 days, the "
    "largest rebalance and first-buy swap and day's turnover as shares, the fees and gas a year in percentage points "
    "and d-bar (NaN on both sides counts as equal). Each row's return within 1e-9 plus unit_step_bound of the "
    "Nautilus run; each kept coin's re-cut (signed USD, nautilus_keep's) against the reference's pro-rata share "
    "within nautilus.TOL plus unit_step_bound, over the reference wallet's value at the close before. The tolerances "
    "are inclusive.",
    "triage": "With decisions that differ, t is the first close where they do and nothing after it is compared. (a) "
    "rows 0 .. t: each return within 1e-9 plus unit_step_bound; the legs filled on bars <= t the same (bar, coin) "
    "with each USD within 1e-6 of the reference's seen_value at its order's close; the kept re-cuts on bars <= t "
    "within nautilus.TOL plus unit_step_bound. (b) a fresh holdmin.HoldMinStep fed Nautilus's seen_weights and "
    "seen_value at closes 0 .. t decides at t as Nautilus did. (c) at t, the step's tests on each engine's own seen "
    "(w, V): for each coin a the minimum (u_a >= m) and u_a > 0, u_a = |T_a - w_a| V, bound V x 5e-13 + |T_a - w_a| "
    "x |dV|; the band (|w_a - T_a| > b T_a), the coin limit (w_a > max_coin + LIMIT_TOL) and check_targets with coin "
    "a kept (w_a > max_coin - h + LIMIT_TOL; w_a + T_other > 1 - min_cash - h + LIMIT_TOL), bound 5e-13 + |dw_a|; the "
    "cash limit (w_BTC + w_ETH > 1 - min_cash + LIMIT_TOL), bound 1e-12 + |d(w_BTC + w_ETH)| (two rounded weights). "
    "(c) holds when at least one test differs between the engines and every one that differs lies within its bound "
    "of its line on both engines and, for a band or limit test (L4), the engines' weight difference at t (|dw_a| of "
    "the coin it reads; the larger of the two coins' for the cash limit) is within TOL (1e-9) plus the Nautilus "
    "run's unit_step_bound at row t. A gap stands when (a), (b) and (c) hold. A pair outside the rule whose decisions "
    "are equal cannot stand (there is no deciding input).",
    "match": "Met: every pair of the list logged once, none failed, and each inside the rule or a standing gap. A "
    "failed pair is neither.",
    "app_rule": "Item 1 and 12.4: run.py's app_rule_block (holdmin.app_rule and the boom-year label) on the rerun's "
    "runs, with L as read and BTC's yearly returns of the rerun's panels. N_G(b) is shown with its number, plus "
    "'(above the L the app sets on its own)' when above L; 'more than 8' as such. 12.4 compares each bracket's "
    "default (band, cap, label) and its boom label with the reported run's decision.json; not comparable when that "
    "file holds no app rule (a dry run 0's grid). MISSING inputs give MISSING, never filled from the reported run.",
    "pools": "12.3's pools are the rerun's pairs that completed; a pool with a failed pair gives MISSING (None) for "
    "every number it feeds (12.6 (f)). A maximum's or minimum's run is the first in the pool's order: Kraken before "
    "Binance, wallet rising, 1x before 2x, rolling before full, window k rising, no reset before 365. Item 2: "
    "medians over Kraken 1x rolling (Binance 1x and Kraken 2x next to them) of rebalances_per_30d, "
    "fees_pct_per_year, gas_pct_per_year, dist_mean and out_days_per_year, per offered band, cap and wallet; the "
    "held-back share sum(kept_swaps) / sum(kept_swaps + sent_swaps) on the same Kraken 1x runs. Item 3: the largest "
    "-max_drawdown over the setting's rolling and full runs (both resets), both sources, the four wallets, both "
    "costs, and at 1x only. Item 4: the lowest worst_day over the full runs; next to it the reported run's "
    "limit-only full runs of the mix at the four wallets (reference engine, a description). Item 5: per crypto "
    "share and bracket, at the bracket's default (its reported band and cap when no band met the conditions), the "
    "largest max_in_30d over the share's mixes, the bracket's wallets, both sources, both costs, rolling and full. "
    "Item 6: per offered setting and share, the largest max_leg_pct, max_day_turnover_pct, first_max_leg_pct and "
    "first_turnover_pct (as shares) over every run; per wallet the smallest min_swap_brf_usd, min_swap_limit_usd and "
    "min_swap_forced_usd. Item 7: medians of gas_usd_per_year over Kraken 1x rolling, Kraken 2x next. Item 8: "
    "per mix and setting, the median and largest mc_fall over the Kraken 1x 5,000 USD rolling windows.",
    "mc_fall": "montecarlo.block_bootstrap_drawdowns on the Nautilus run's returns of rows 1 .. n-1, mean_block 20, "
    "n_sims 1000, seed 0; the fall is -numpy.percentile(dd, 5). Kraken 1x 5,000 USD rolling pairs only.",
    "labels": "12.5: holdmin.risk_labels on the rerun's runs with the budget as read (portfolio.risk_limits), the "
    "limit-only falls from the reported run's limit-only runs (comparator limit-only).",
    "shows": "app.may_show is True only when the match rule is met and 12.4's defaults equal the reported run's (or "
    "are not comparable on a dry run); otherwise the lead triages first (12.2, 12.4).",
    "time": "The projection: on run.py's 2,190-row synthetic timing panel and its first 365 rows, mixes (0.5, 0.5) "
    "and (0.78, 0.5) at band 0.30, cap 2, 500 and 50,000 USD, 1x: the median seconds of one pair (the reference run "
    "with its checks and measures, the Nautilus run with its checks and measures, the comparison) over the "
    "repetitions, the slowest case at each length; times 241,920 (365 rows) and 8,640 (full), plus one reshuffled "
    "fall for each of the 16,200 Kraken 1x 5,000 USD rolling pairs. One Nautilus run warms the engine first.",
    "reruns": "--rerun k (1 or 2) needs a '- **N1 rerun k' item in section 14's amendments list (real) and rerun "
    "k - 1's RUNLOG start line; reruns are never resumed.",
    "outputs": "runs.csv.gz: every column, floats at %.17g, gzip level 9 with mtime 0; above 45,000,000 bytes the "
    "tracked copy holds the 1x rows and the summary records the full table's rows, bytes and SHA-256.",
}


# ------------------------------------------------------------------------------------------------ the list


@dataclass(frozen=True)
class Grid:
    """The rerun's list: the mixes and the rolling windows per source (bands, caps, wallets, costs and resets are
    12.1's) and whether the full runs are in it."""

    mixes: tuple[tuple[float, float], ...]
    windows: Mapping[str, tuple[int, ...]]
    full: bool = True
    name: str = "plan"

    def record(self) -> dict:
        return R.jsonable({**asdict(self), "counts": expected_counts(self)})


PLAN_GRID = Grid(
    mixes=tuple(H.MIXES), windows={s: tuple(k for k, _, _ in H.rolling_windows(s)) for s in H.SOURCES}
)
FAST = Grid(  # dry runs (a synthetic run 0 must hold these runs)
    mixes=((0.78, 0.5),),
    windows={"KRAKEN": (0,), "BINANCE": (59,)},
    name="fast",
)


def tasks(grid: Grid) -> list[tuple[str, str, int]]:
    """The blocks in order: per source, the rolling windows k rising, then the full run (k = -1)."""
    out = []
    for source in H.SOURCES:
        out += [(source, "rolling", k) for k in grid.windows.get(source, ())]
        if grid.full:
            out.append((source, "full", -1))
    return out


def block_pairs(grid: Grid, source: str, scope: str, k: int) -> list[tuple]:
    """A block's pairs in order (READINGS['list']): (s, f, b, cap, reset, V, cost, run id)."""
    resets = FULL_RESETS if scope == "full" else (None,)
    out = []
    for s, f in grid.mixes:
        for b in BANDS:
            for cap in CAPS:
                for reset in resets:
                    for book in WALLETS:
                        for cost in COSTS:
                            rid = R.run_id(source, scope, k, "grid", "lab", s, f, b, H.cap_label(cap), reset, book,
                                           cost, MIN)  # fmt: skip
                            out.append((s, f, b, cap, reset, book, cost, rid))
    return out


def expected_ids(grid: Grid) -> list[str]:
    return [p[-1] for task in tasks(grid) for p in block_pairs(grid, *task)]


def expected_counts(grid: Grid) -> dict:
    n = len(grid.mixes) * len(BANDS) * len(CAPS) * len(WALLETS) * len(COSTS)
    windows = sum(len(grid.windows.get(s, ())) for s in H.SOURCES)
    rolling = n * windows
    full = n * len(H.SOURCES) * len(FULL_RESETS) if grid.full else 0
    mc = len(grid.mixes) * len(BANDS) * len(CAPS) * len(grid.windows.get("KRAKEN", ()))
    return {"rolling": rolling, "full": full, "total": rolling + full, "windows": windows, "mc_falls": mc}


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


def is_pinned(rel: str) -> bool:
    """12.6 (c) and L5: the lab/ and config/ files and run.py are pinned at the reported run's hashes."""
    return rel.startswith(PINNED_PREFIXES) or rel in PINNED_SCRIPTS


def pinned_hashes(run0_hashes: Mapping[str, str]) -> dict[str, str]:
    return {rel: h for rel, h in sorted(run0_hashes.items()) if is_pinned(rel)}


def check_pinned(run0_hashes: Mapping[str, str], config_dir: Path | None) -> dict[str, str]:
    """12.6 (c) and L5: the lab/ and config/ files and run.py of the run's ``file_hashes`` are run.py's own list and
    each is byte-identical, else refuse."""
    pinned = pinned_hashes(run0_hashes)
    want = sorted(p for p in R.frozen_paths() if is_pinned(p))
    if sorted(pinned) != want:
        raise Refusal(f"the reported run's start record lists the lab/, config/ and run.py files "
                      f"{sorted(pinned)[:5]}..., not run.py's {len(want)}")  # fmt: skip
    changed = [rel for rel in pinned if current_hash(rel, config_dir) != pinned[rel]]
    if changed:
        raise Refusal(
            f"12.6 (c) and L5: {changed} differ from the reported run's start record: a change there needs its own "
            "dated amendment first (for run.py, an amendment run of run 0, 12.2)"
        )
    return pinned


def all_hashes(pinned: Mapping[str, str], config_dir: Path | None) -> dict[str, str | None]:
    """The pinned files and :data:`RECORDED_FILES`, as they are now (a missing recorded file: None)."""
    return {
        **{rel: current_hash(rel, config_dir) for rel in pinned},
        **{rel: current_hash(rel, config_dir) for rel in RECORDED_FILES},
    }


def pinned_values() -> dict:
    return R.jsonable(
        {
            "snapshot_id": R.SNAPSHOT_ID,
            "bars_sha256": R.BARS_SHA256,
            "panel_hashes": R.PANEL_HASHES,
            "rows": R.ROWS,
            "last_close": LAST_CLOSE,
            "min_swap_usd": MIN,
            "bands": BANDS,
            "caps": [H.cap_label(c) for c in CAPS],
            "wallets": WALLETS,
            "tol_share": TOL_SHARE,
            "ret_tol": RET_TOL,
            "round": ROUND,
            "leg_cost_tol": LEG_COST_TOL,
            "cpu_minutes_max": CPU_MINUTES_MAX,
            "mc": [MC_BLOCK, MC_SIMS, MC_SEED, MC_PERCENTILE],
            "commit_limit_bytes": COMMIT_LIMIT_BYTES,
            "grid": PLAN_GRID.record(),
            "readings": READINGS,
        }
    )


def config_hash(hashes: Mapping[str, str | None]) -> str:
    blob = json.dumps({"files": dict(sorted(hashes.items())), "pinned": pinned_values()}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


# ------------------------------------------------------------------------------------------------ the reported run


def reported_run(entries: Sequence[Mapping]) -> int:
    """READINGS['reported_run']: the last real run.py run started in run.py's RUNLOG, ended 'complete'."""
    starts = [
        e for e in entries if e.get("script") == R.SCRIPT and "event" not in e and e.get("data") == "real"
    ]
    if not starts:
        raise Refusal("run.py's RUNLOG holds no real run: run 0 first")
    j = starts[-1].get("run")
    ends = [e.get("event") for e in entries if "event" in e and e.get("run") == j and e.get("data") == "real"]
    if ends != ["complete"]:
        raise Refusal(f"the reported run {j} has the endings {ends} in run.py's RUNLOG, not one 'complete'")
    return int(j)


def read_run0(run0_dir: Path, synthetic: bool, seed: int | None) -> dict:
    """The reported run's start record and the SHA-256 of its start.json, runs.parquet and decision.json."""
    run0_dir = Path(run0_dir)
    try:
        raw = (run0_dir / "start.json").read_bytes()
        start = json.loads(raw)
        shas = {name: hashlib.sha256((run0_dir / name).read_bytes()).hexdigest()
                for name in ("runs.parquet", "decision.json")}  # fmt: skip
        decision = json.loads((run0_dir / "decision.json").read_text())
    except (OSError, ValueError) as exc:
        raise Refusal(f"cannot read the reported run's records in {run0_dir}: {exc}") from exc
    data = "synthetic" if synthetic else "real"
    if start.get("study") != STUDY or start.get("data") != data or not isinstance(start.get("run"), int):
        raise Refusal(f"{run0_dir / 'start.json'} is not a run of {STUDY} on {data} data")
    if synthetic and start.get("synthetic_seed") != seed:
        raise Refusal(f"--synthetic {seed}: the run ran on synthetic seed {start.get('synthetic_seed')!r}")
    if not isinstance(start.get("file_hashes"), Mapping) or not isinstance(start.get("panels"), Mapping):
        raise Refusal(f"{run0_dir / 'start.json'} holds no file_hashes or panels")
    return {
        "dir": str(run0_dir),
        "run": start["run"],
        "start": start,
        "decision": decision,
        "sha256": {"start.json": hashlib.sha256(raw).hexdigest(), **shas},
    }


def run0_sha256(run0_dir: Path) -> dict[str, str | None]:
    return {name: _sha(Path(run0_dir) / name) for name in ("start.json", "runs.parquet", "decision.json")}


ZERO_COLUMNS = ("run_id", "status", "path_hash", "max_drawdown", "fees_pct_per_year")
LOB_READ = ("run_id", "source", "scope", "window", "comparator", "reading", "s", "f", "b", "cap", "R", "V", "cost",
            "status", "max_drawdown", "worst_day")  # fmt: skip


def run0_values(run0_dir: Path, ids: Sequence[str]) -> dict[str, tuple[str, float, float]]:
    """run id -> (path_hash, max_drawdown, fees_pct_per_year) of every run of the list, each once and ok, else
    refuse (READINGS['reported_run'])."""
    table = pd.read_parquet(Path(run0_dir) / "runs.parquet", columns=list(ZERO_COLUMNS))
    table = table[table["run_id"].isin(set(ids))]
    if table["run_id"].duplicated().any():
        raise Refusal("the reported run's runs.parquet holds a run id of the list twice")
    missing = sorted(set(ids) - set(table["run_id"]))
    if missing:
        raise Refusal(f"the reported run holds no run {missing[:3]} ({len(missing)} of the list missing)")
    bad = table.loc[table["status"] != H.OK, "run_id"].tolist()
    if bad:
        raise Refusal(
            f"the reported run's runs {bad[:3]} failed: they need an amendment run of run 0 first (12.2)"
        )
    return {
        r.run_id: (str(r.path_hash), float(r.max_drawdown), float(r.fees_pct_per_year))
        for r in table.itertuples(index=False)
    }


def run0_limit_only(run0_dir: Path) -> pd.DataFrame:
    """The reported run's limit-only runs (12.5's and item 4's descriptions)."""
    table = pd.read_parquet(Path(run0_dir) / "runs.parquet", columns=list(LOB_READ))
    return table[table["comparator"].to_numpy() == "limit-only"].reset_index(drop=True)


# ------------------------------------------------------------------------------------------------ the data


def request_guard(loader: Callable | None) -> Callable:
    """12.6 (b): a request with no end, or an end after 2023-01-01 00:00 UTC, raises ``HoldoutWindowError`` before
    the loader is asked (``None``: ``lab.data.catalog.load_bars``, looked up at call time)."""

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


def load_panels(
    catalog_dir: Path, config_dir: Path | None, loader: Callable | None
) -> dict[str, pd.DataFrame]:
    """Both panels through :func:`request_guard` and ``run.py``'s ``load_study_panel`` (a returned close after
    2023-01-01 is stop rule 3; any other refusal of the bars stop rule 5)."""
    return {
        source: R.load_study_panel(
            source, catalog_dir=catalog_dir, config_dir=config_dir, loader=request_guard(loader)
        )  # fmt: skip
        for source in H.SOURCES
    }


def check_panels(
    panels: Mapping[str, pd.DataFrame], run0_panels: Mapping, snapshot: Mapping, synthetic: bool
) -> None:
    """Section 3's checks (``run.py``'s ``check_panel``) and the reported run's recorded rows and panel hash (stop
    rule 2)."""
    for source in H.SOURCES:
        R.check_panel(source, panels[source], snapshot, synthetic)
        mine, theirs = R.panel_record(panels[source]), run0_panels.get(source, {})
        if (mine["rows"], mine["hash"]) != (theirs.get("rows"), theirs.get("hash")):
            raise Stop(
                "2", f"{source}: rows {mine['rows']} and panel hash {mine['hash'][:16]} are not the run's"
            )


def windows_of(grid: Grid) -> dict[tuple[str, str, int], tuple[pd.Timestamp, pd.Timestamp]]:
    """Each block's first and last close, from the calendar (``holdmix.rolling_windows`` and ``full_window``)."""
    out = {}
    for source, scope, k in tasks(grid):
        if scope == "full":
            out[(source, scope, k)] = tuple(H.full_window(source))
        else:
            out[(source, scope, k)] = {w: (a, z) for w, a, z in H.rolling_windows(source)}[k]
    return out


# ------------------------------------------------------------------------------------------------ one engine run


def as_seen(res: pd.DataFrame) -> pd.DataFrame:
    """READINGS['measures']: a copy whose weight columns are ``seen_weights`` (as the step saw them)."""
    out = res.copy()
    out.attrs = dict(res.attrs)
    seen = np.asarray(res.attrs["seen_weights"], dtype=float)
    for j, col in enumerate(WEIGHT_COLUMNS):
        out[col] = seen[:, j]
    return out


def swap_sizes(res: pd.DataFrame) -> dict:
    """READINGS['swap_sizes']: the smallest swap of each kind, from the swap log (never a re-cut)."""
    a = res.attrs
    orders = np.asarray(a["orders"], dtype=np.int64).tolist()
    reasons = [str(r) for r in a["reasons"]]
    forced = np.asarray(a["order_forced"], dtype=bool).reshape(len(orders), len(pf.ASSETS))
    by = {t + 1: i for i, t in enumerate(orders)}
    out = {"min_swap_brf_usd": math.inf, "min_swap_limit_usd": math.inf, "min_swap_forced_usd": math.inf}
    fills = a["fills"]
    for bar, asset, usd in zip(
        fills["bar"].tolist(), fills["asset"].tolist(), fills["usd"].tolist(), strict=True
    ):
        i = by[int(bar)]
        if forced[i, pf.ASSETS.index(str(asset))]:
            key = "min_swap_forced_usd"
        elif reasons[i] == "limit":
            key = "min_swap_limit_usd"
        else:
            key = "min_swap_brf_usd"
        out[key] = min(out[key], float(usd))
    return {k: (v if math.isfinite(v) else math.nan) for k, v in out.items()}


def path_part(res: pd.DataFrame, params: Mapping, b: float, wait: int) -> dict:
    return H.path_metrics(res, targets=(params["w_btc"], params["w_eth"]), band=b, min_cash=params["min_cash"],
                          max_coin=params["max_coin"], wait=wait)  # fmt: skip


def reference_measures(res: pd.DataFrame, params: Mapping, costs: Costs, b: float, wait: int) -> dict:
    """run.py's measures of a reference run (READINGS['measures'])."""
    mins = M.min_metrics(res, params, costs)
    return {
        **path_part(res, params, b, wait),
        **H.trade_sizes(res),
        **H.money_metrics(res, costs),
        **{k: mins[k] for k in R.MIN_COLUMNS},
        **swap_sizes(res),
        "path_hash": M.path_hash(res),
    }


def _swap_log(res: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Each swap's row and the commission Nautilus booked for it (``fills_usd`` without its re-cuts, which is row
    for row the swap log ``fills``)."""
    fills, booked = res.attrs["fills"], res.attrs["fills_usd"]
    swaps = booked[~booked["recut"].to_numpy(dtype=bool)]
    rows = swaps["bar"].to_numpy(dtype=np.int64)
    if (
        len(swaps) != len(fills)
        or not np.array_equal(rows, fills["bar"].to_numpy(dtype=np.int64))
        or [str(x) for x in swaps["asset"]] != [str(x) for x in fills["asset"]]
    ):
        raise H.ConsistencyError("Nautilus's booked swaps are not the swap log's legs, in its order")
    return rows, swaps["commission_usd"].to_numpy(dtype=float)


def booked_fees(res: pd.DataFrame, costs: Costs) -> dict:
    """READINGS['measures']: the fee measures from Nautilus's own bookings."""
    rows, commission = _swap_log(res)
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
    later, first = rows >= 2, rows == 1
    return {
        "fees_pct_per_year": 100.0 * year * math.fsum(fees),
        "gas_pct_per_year": 100.0 * year * math.fsum(gas_frac),
        "fees_usd_per_year": year * math.fsum((commission[later] - gas).tolist()),
        "gas_usd_per_year": year * gas * int(later.sum()),
        "first_cost_pct": 100.0 * float(cost[1]),
        "first_cost_usd": math.fsum(commission[first].tolist()),
        "first_gas_usd": gas * int(first.sum()),
    }


def leg_cost_gap(res: pd.DataFrame, costs: Costs) -> float:
    """The largest |booked fee - (usd * rate(usd) + gas)| in USD over the swaps; above 1e-9 a ConsistencyError."""
    _, commission = _swap_log(res)
    usd = res.attrs["fills"]["usd"].to_numpy(dtype=float)
    model = np.array([u * costs.rate(u) + costs.gas_usd_per_trade for u in usd.tolist()], dtype=float)
    gap = float(np.max(np.abs(commission - model))) if len(model) else 0.0
    if not gap <= LEG_COST_TOL:
        raise H.ConsistencyError(f"a booked fee is {gap!r} USD off the cost model (above {LEG_COST_TOL})")
    return gap


def priced_copy(res: pd.DataFrame, costs: Costs) -> pd.DataFrame:
    """A copy whose swap log's fees are the cost model's and whose cost column is rebuilt from them over each leg's
    V_open (usd / |weight change|), as money_metrics recovers it; returns and weights unchanged."""
    fills = res.attrs["fills"]
    usd = fills["usd"].to_numpy(dtype=float)
    model = np.array([u * costs.rate(u) + costs.gas_usd_per_trade for u in usd.tolist()], dtype=float)
    v_open = usd / np.abs(
        fills["weight_after"].to_numpy(dtype=float) - fills["weight_before"].to_numpy(dtype=float)
    )
    cost = [0.0] * len(res)
    for t, part in zip(fills["bar"].tolist(), (model / v_open).tolist(), strict=True):
        cost[int(t)] += part
    priced = res.copy()
    priced["cost"] = cost
    priced.attrs = {**res.attrs, "fills": fills.assign(cost=model)}
    return priced


def nautilus_measures(res: pd.DataFrame, params: Mapping, costs: Costs, b: float, wait: int) -> dict:
    """READINGS['measures']: a Nautilus run's measures, its fees as Nautilus booked them."""
    gap = leg_cost_gap(res, costs)
    mins = M.min_metrics(res, params, costs)
    return {
        **path_part(as_seen(res), params, b, wait),
        **H.trade_sizes(res),
        **H.money_metrics(priced_copy(res, costs), costs),
        **booked_fees(res, costs),
        **{k: mins[k] for k in R.MIN_COLUMNS},
        **swap_sizes(res),
        "path_hash": M.path_hash(res),
        "leg_cost_gap_usd": gap,
    }


def nautilus_checks(res: pd.DataFrame, params: Mapping, piece: pd.DataFrame, costs: Costs) -> None:
    """READINGS['checks'] (the booked fees are checked in the measures)."""
    M.check_min(res, params, MIN)
    K.check_keep(res)
    bound = NK.unit_step_bound(res, piece, costs.capital_usd)
    K.check_book(res, piece, costs, tol=NK.TOL + float(np.max(bound)))


def mc_fall(ret) -> float:
    """READINGS['mc_fall']."""
    r = np.asarray(ret, dtype=float)
    dd = montecarlo.block_bootstrap_drawdowns(r[1:], mean_block=MC_BLOCK, n_sims=MC_SIMS, seed=MC_SEED)
    return 0.0 - float(np.percentile(dd, MC_PERCENTILE))


# ------------------------------------------------------------------------------------------------ the comparison


def decisions(res: pd.DataFrame) -> dict[int, tuple]:
    """Every decision of a run by close: an order (reason, in-wait, kept and forced coins), a held close or a close
    below the minimum; closes with none are absent."""
    a = res.attrs
    orders = np.asarray(a["orders"], dtype=np.int64).tolist()
    keep = np.asarray(a["order_keep"], dtype=bool).reshape(len(orders), len(pf.ASSETS)).tolist()
    forced = np.asarray(a["order_forced"], dtype=bool).reshape(len(orders), len(pf.ASSETS)).tolist()
    out: dict[int, tuple] = {}
    for i, t in enumerate(orders):
        out[t] = ("order", str(a["reasons"][i]), bool(a["in_wait"][i]), tuple(keep[i]), tuple(forced[i]))
    for t in np.asarray(a["held"], dtype=np.int64).tolist():
        out[t] = ("held",)
    for t in np.asarray(a["below_min"], dtype=np.int64).tolist():
        out[t] = ("below",)
    return out


def first_split(a: Mapping[int, tuple], b: Mapping[int, tuple]) -> int | None:
    """The first close where two runs decide differently (None when they never do)."""
    for t in sorted(set(a) | set(b)):
        if a.get(t) != b.get(t):
            return t
    return None


def _legs(res: pd.DataFrame) -> list[tuple[int, str, float]]:
    f = res.attrs["fills"]
    return [(int(b), str(a), float(u)) for b, a, u in zip(f["bar"].tolist(), f["asset"].tolist(),
                                                           f["usd"].tolist(), strict=True)]  # fmt: skip


def kept_recuts(res: pd.DataFrame) -> dict[tuple[int, str], float]:
    """Each kept coin's re-cut, signed USD (a sell positive), by (bar, coin)."""
    rc = res.attrs["recuts"]
    out: dict[tuple[int, str], float] = {}
    for bar, asset, kept, side, usd in zip(rc["bar"].tolist(), rc["asset"].tolist(), rc["kept"].tolist(),
                                           rc["side"].tolist(), rc["usd"].tolist(), strict=True):  # fmt: skip
        if kept:
            key = (int(bar), str(asset))
            out[key] = out.get(key, 0.0) + (float(usd) if side == "sell" else -float(usd))
    return out


def leg_gap(ref: pd.DataFrame, nt: pd.DataFrame, upto: int | None = None) -> float:
    """The largest |USD_ref - USD_nt| of a swap over the reference's seen_value at its order's close; inf when the
    legs (bar, coin) differ. ``upto``: legs on bars <= upto only."""
    a = [x for x in _legs(ref) if upto is None or x[0] <= upto]
    b = [x for x in _legs(nt) if upto is None or x[0] <= upto]
    if [x[:2] for x in a] != [x[:2] for x in b]:
        return math.inf
    v = np.asarray(ref.attrs["seen_value"], dtype=float)
    return max((abs(x[2] - y[2]) / v[x[0] - 1] for x, y in zip(a, b, strict=True)), default=0.0)


def min_leg_gap(ref: pd.DataFrame, nt: pd.DataFrame, rm: Mapping, nm: Mapping) -> float:
    """The smallest rebalance swap and the smallest first-buy swap, each over the reference's seen_value at the order
    close of the reference's smallest leg (NaN on both sides: 0; on one side: inf)."""
    v = np.asarray(ref.attrs["seen_value"], dtype=float)
    gap = 0.0
    for key, rows in (("min_leg_usd", lambda b: b >= 2), ("first_min_leg_usd", lambda b: b == 1)):
        x, y = float(rm[key]), float(nm[key])
        if math.isnan(x) and math.isnan(y):
            continue
        if math.isnan(x) or math.isnan(y):
            return math.inf
        bar = min((leg for leg in _legs(ref) if rows(leg[0])), key=lambda leg: leg[2])[0]
        gap = max(gap, abs(x - y) / v[bar - 1])
    return gap


def _excess(gaps: np.ndarray, room: np.ndarray) -> float:
    return float(np.max(gaps - room)) if len(gaps) else -math.inf


def recut_excess(ref: pd.DataFrame, nt: pd.DataFrame, slack: np.ndarray, upto: int | None = None) -> float:
    """The largest (|re-cut_nt - re-cut_ref| over the reference wallet's value at the close before) - (TOL + slack)
    over the kept coins' re-cuts (on bars <= upto); -inf without one."""
    mine, theirs = kept_recuts(nt), kept_recuts(ref)
    keys = sorted(k for k in set(mine) | set(theirs) if upto is None or k[0] <= upto)
    v = np.asarray(ref.attrs["seen_value"], dtype=float)
    gaps = np.asarray([abs(mine.get(k, 0.0) - theirs.get(k, 0.0)) / v[k[0] - 1] for k in keys], dtype=float)
    room = np.asarray([NK.TOL + slack[k[0]] for k in keys], dtype=float)
    return _excess(gaps, room)


def _share_gap(x: float, y: float, scale: float) -> float:
    if math.isnan(x) and math.isnan(y):
        return 0.0
    return abs(x - y) * scale if not (math.isnan(x) or math.isnan(y)) else math.inf


GAP_KEYS = ("swap_gap", "min_swap_gap", *SHARE_GAPS)
FLAG_KEYS = ("decisions_equal", "legs_equal", "counts_equal", "path_equal")


def compare(ref, rm: Mapping, nt, nm: Mapping, piece: pd.DataFrame, capital: float) -> dict:
    """12.2's comparison of a pair (READINGS['compare']); after a differing decision nothing more is compared."""
    split = first_split(decisions(ref), decisions(nt))
    slack = NK.unit_step_bound(nt, piece, capital)
    d = np.abs(ref["ret"].to_numpy(dtype=float) - nt["ret"].to_numpy(dtype=float))
    out = {
        **dict.fromkeys(GAP_KEYS, math.nan),
        **dict.fromkeys(FLAG_KEYS, None),
        "decisions_equal": split is None,
        "split_close": -1 if split is None else split,
        "ret_gap": float(d.max()),
        "ret_excess": float(np.max(d - (RET_TOL + slack))),
        "recut_excess": math.nan,
        "bound_largest": float(slack.max()),
    }
    if split is None:
        out["swap_gap"] = leg_gap(ref, nt)
        out["legs_equal"] = math.isfinite(out["swap_gap"])
        out["min_swap_gap"] = min_leg_gap(ref, nt, rm, nm) if out["legs_equal"] else math.inf
        out["counts_equal"] = all(rm[k] == nm[k] for k in EQUAL_COUNTS)
        out["path_equal"] = all(rm[k] == nm[k] for k in EQUAL_PATH)
        out["recut_excess"] = recut_excess(ref, nt, slack)
        for key, (col, scale) in SHARE_GAPS.items():
            out[key] = _share_gap(float(rm[col]), float(nm[col]), scale)
    out["match"] = inside(out)
    return out


def inside(c: Mapping) -> bool:
    """12.2's rule on a comparison (the tolerances inclusive; NaN is outside)."""
    return bool(
        all(c[k] is True for k in FLAG_KEYS)
        and all(c[k] <= TOL_SHARE for k in GAP_KEYS)
        and c["ret_excess"] <= 0.0
        and c["recut_excess"] <= 0.0
    )


# ------------------------------------------------------------------------------------------------ the triage


def replay(params: Mapping, times: Sequence[int], seen_w, seen_v, upto: int) -> tuple | None:
    """12.2 (b): a fresh decision step fed ``seen_w`` and ``seen_v`` at closes 0 .. upto; its decision at ``upto``
    (as :func:`decisions` writes it, None for none)."""
    step = M.HoldMinStep(M._params(params), list(times), MIN)
    got = None
    for t in range(upto + 1):
        step.held, step.below, step.records = [], [], {}
        w = tuple(float(x) for x in seen_w[t])
        order = step.decide(t, w, float(seen_v[t]))
        got = None
        if order is not None:
            rec = step.records[t]
            marks = tuple(order.keep) if isinstance(order, K.Keep) else (False, False)
            got = ("order", rec["reason"], bool(rec["in_wait"]), marks, tuple(rec["forced"]))
        elif step.held:
            got = ("held",)
        elif step.below:
            got = ("below",)
    return got


def tests_at(params: Mapping, w: Sequence[float], v: float, w_other: Sequence[float], v_other: float) -> dict:
    """12.2 (c): the step's tests at one close on one engine's (w, V): name -> (outcome, value, line, bound), the
    bound from the two engines' differences (READINGS['triage'])."""
    p = M._params(params)
    targets, b, h = p["targets"], p["band"], p["headroom"]
    min_cash, max_coin = p["min_cash"], p["max_coin"]
    dv = abs(v - v_other)
    out = {}
    for a, asset in enumerate(pf.ASSETS):
        dw = abs(w[a] - w_other[a])
        u = abs(targets[a] - w[a]) * v
        mbound = v * ROUND + abs(targets[a] - w[a]) * dv
        out[f"minimum {asset}"] = (u >= MIN, u, MIN, mbound)
        out[f"above 0 {asset}"] = (u > 0.0, u, 0.0, mbound)
        if targets[a] > 0.0:
            x = abs(w[a] - targets[a])
            out[f"band {asset}"] = (x > b * targets[a], x, b * targets[a], ROUND + dw)
        if max_coin is not None:
            out[f"coin limit {asset}"] = (w[a] > max_coin + LIMIT_TOL, w[a], max_coin + LIMIT_TOL, ROUND + dw)
            line = max_coin - h + LIMIT_TOL
            out[f"kept coin limit {asset}"] = (w[a] > line, w[a], line, ROUND + dw)
        if min_cash is not None:
            x = w[a] + targets[1 - a]
            line = 1.0 - min_cash - h + LIMIT_TOL
            out[f"kept cash limit {asset}"] = (x > line, x, line, ROUND + dw)
    if min_cash is not None:
        x, x_other = w[0] + w[1], w_other[0] + w_other[1]
        line = 1.0 - min_cash + LIMIT_TOL
        out["cash limit"] = (x > line, x, line, 2.0 * ROUND + abs(x - x_other))
    return out


def weight_gap(name: str, w: Sequence[float], w_other: Sequence[float]) -> float | None:
    """L4: the two engines' weight difference behind a band or limit test of :func:`tests_at` (the largest over the
    coins the test reads: one coin, both for the cash limit); None for the minimum's tests."""
    if name.startswith(("minimum ", "above 0 ")):
        return None
    coins = range(len(pf.ASSETS)) if name == "cash limit" else [pf.ASSETS.index(name.rsplit(" ", 1)[1])]
    return max(abs(float(w[a]) - float(w_other[a])) for a in coins)


def deciding_inputs(
    params: Mapping, ref: pd.DataFrame, nt: pd.DataFrame, t: int, slack_t: float
) -> tuple[bool, list[dict]]:
    """12.2 (c) at close t: (holds, the tests that differ with their values, lines and bounds on each engine). With
    L4, a band or limit test also needs the engines' weight difference within WEIGHT_TOL + ``slack_t`` (the Nautilus
    run's unit_step_bound at t)."""
    w_r = np.asarray(ref.attrs["seen_weights"], dtype=float)[t].tolist()
    w_n = np.asarray(nt.attrs["seen_weights"], dtype=float)[t].tolist()
    v_r, v_n = float(ref.attrs["seen_value"][t]), float(nt.attrs["seen_value"][t])
    a, b = tests_at(params, w_r, v_r, w_n, v_n), tests_at(params, w_n, v_n, w_r, v_r)
    differ = []
    for name in a:
        if a[name][0] != b[name][0]:
            near = all(abs(x[1] - x[2]) <= x[3] for x in (a[name], b[name]))
            gap = weight_gap(name, w_r, w_n)
            bound = None if gap is None else WEIGHT_TOL + float(slack_t)
            documented = gap is None or gap <= bound
            differ.append({"test": name, "line": a[name][2], "reference": a[name][1], "nautilus": b[name][1],
                           "bound_reference": a[name][3], "bound_nautilus": b[name][3], "weight_gap": gap,
                           "weight_bound": bound, "within": near and documented})  # fmt: skip
    return bool(differ) and all(x["within"] for x in differ), differ


def triage(
    params: Mapping, ref: pd.DataFrame, nt: pd.DataFrame, t: int, piece: pd.DataFrame, capital: float
) -> dict:
    """12.2's triage of a pair whose decisions first differ at close t: (a), (b) and (c) (READINGS['triage'])."""
    slack = NK.unit_step_bound(nt, piece, capital)
    d = np.abs(ref["ret"].to_numpy(dtype=float)[: t + 1] - nt["ret"].to_numpy(dtype=float)[: t + 1])
    a = bool(
        np.all(d <= RET_TOL + slack[: t + 1])
        and leg_gap(ref, nt, upto=t) <= TOL_SHARE
        and recut_excess(ref, nt, slack, upto=t) <= 0.0
    )
    mine = replay(params, nt.index.asi8.tolist(), np.asarray(nt.attrs["seen_weights"], dtype=float),
                  np.asarray(nt.attrs["seen_value"], dtype=float), t)  # fmt: skip
    b = mine == decisions(nt).get(t)
    c, inputs = deciding_inputs(params, ref, nt, t, float(slack[t]))
    return {
        "gap_a": a,
        "gap_b": b,
        "gap_c": c,
        "gap_stands": a and b and c,
        "gap_inputs": json.dumps(R.jsonable({"close": t, "reference": decisions(ref).get(t),
                                             "nautilus": decisions(nt).get(t), "tests": inputs}), sort_keys=True),
    }  # fmt: skip


# ------------------------------------------------------------------------------------------------ a block

KEY_COLUMNS = ("run_id", "source", "scope", "window", "first_close", "last_close", "comparator", "reading", "s", "f",
               "w_btc", "w_eth", "b", "cap", "W", "R", "V", "cost", "m")  # fmt: skip
PAIR_COLUMNS = (
    "status", "error", "path_hash_0", "F_0", "fees_0", "reference_reproduced", "match", *FLAG_KEYS, "split_close",
    *GAP_KEYS, "ret_gap", "ret_excess", "recut_excess", "bound_largest", "gap_a", "gap_b", "gap_c", "gap_stands",
    "gap_inputs", "orders_ref", "orders_nt", "fills_ref", "fills_nt", "recuts_kept", "leg_cost_gap_usd", "mc_fall",
    "snapshot_id", "commit",
)  # fmt: skip
SWAP_SIZE_KEYS = ("min_swap_brf_usd", "min_swap_limit_usd", "min_swap_forced_usd")
MEASURES = (*R.PATH_KEYS, *R.SIZE_KEYS, *R.MONEY_KEYS, *R.MIN_COLUMNS, *SWAP_SIZE_KEYS, "path_hash")
RUN_COLUMNS = (*KEY_COLUMNS, *PAIR_COLUMNS, *MEASURES)
TIME_COLUMNS = ("first_close", "last_close", "mdd_peak", "mdd_trough", "worst_day_close", "worst_week_start",
                "worst_week_end")  # fmt: skip
INT_COLUMNS = ("window", "W")
TEXT_COLUMNS = ("run_id", "source", "scope", "comparator", "reading", "cap", "cost", "status", "error", "path_hash_0",
                "gap_inputs", "snapshot_id", "commit", "path_hash")  # fmt: skip
BOOL_COLUMNS = ("reference_reproduced", "match", *FLAG_KEYS, "gap_a", "gap_b", "gap_c", "gap_stands")
FAILURE_COLUMNS = ("run_id", "source", "scope", "window", "error", "traceback")


def frame(rows: list[dict], columns: Sequence[str] = RUN_COLUMNS) -> pd.DataFrame:
    """Stable dtypes whatever failed: UTC microsecond times, int64 keys, object text and flags (None where a failed
    pair has none), float64 for the rest."""
    raw = pd.DataFrame(rows, columns=list(columns))
    out = {}
    for col in raw.columns:
        if col in TIME_COLUMNS:
            out[col] = pd.to_datetime(raw[col], utc=True).astype("datetime64[us, UTC]")
        elif col in INT_COLUMNS:
            out[col] = raw[col].astype("int64")
        elif col in TEXT_COLUMNS or col in BOOL_COLUMNS:
            out[col] = raw[col].astype(object).where(raw[col].notna(), None)
        else:
            out[col] = raw[col].astype("float64")
    return pd.DataFrame(out, index=raw.index)


_CTX: dict = {}


def _reference(rid: str, params, piece, costs, b, wait, zero) -> tuple[pd.DataFrame, dict]:
    """READINGS['reference']: the fresh reference run, equal to the reported run's values bit for bit."""
    try:
        res = M.hold_mix_min(params, piece, costs, min_swap_usd=MIN)
        M.check_min(res, params, MIN)
        K.check_keep(res)
        measures = reference_measures(res, params, costs, b, wait)
    except Exception as exc:
        raise Stop("5", f"{rid}: the fresh reference run raised {type(exc).__name__}: {exc} (12.2)") from exc
    got = (measures["path_hash"], float(measures["max_drawdown"]), float(measures["fees_pct_per_year"]))
    for name, x, y in zip(("path_hash", "F", "customer fees"), got, zero, strict=True):
        if not x == y:
            raise Stop(
                "5", f"{rid}: the fresh reference run's {name} {x!r} is not the reported run's {y!r} (12.2)"
            )
    return res, measures


def _nautilus(rid: str, params, piece, costs, b, wait, fail: Callable):
    """READINGS['nautilus']: a Nautilus run with its checks and measures; None after a logged failure."""
    try:
        res = NK.run(M.hold_mix_min, params, piece, costs, min_swap_usd=MIN)
    except (H.ConsistencyError, NautilusRunError) as exc:
        raise Stop("5", f"{rid}: the Nautilus run's own check: {type(exc).__name__}: {exc}") from exc
    except Exception as exc:  # a failed pair is logged and the rerun goes on (12.6 (f))
        fail(exc)
        return None
    try:
        nautilus_checks(res, params, piece, costs)
        measures = nautilus_measures(res, params, costs, b, wait)
    except Exception as exc:
        raise Stop("5", f"{rid}: the Nautilus run fails its checks: {type(exc).__name__}: {exc}") from exc
    return res, measures


def run_pair(base: dict, params, piece, costs, zero, fail: Callable) -> dict | None:
    """One pair's row (None after a logged failure)."""
    b, wait, rid = base["b"], base["W"], base["run_id"]
    ref, rm = _reference(rid, params, piece, costs, b, wait, zero)
    got = _nautilus(rid, params, piece, costs, b, wait, fail)
    if got is None:
        return None
    nt, nm = got
    cmp = compare(ref, rm, nt, nm, piece, costs.capital_usd)
    gaps = {"gap_a": None, "gap_b": None, "gap_c": None, "gap_stands": None, "gap_inputs": ""}
    if not cmp["match"]:
        if cmp["decisions_equal"]:
            gaps.update(gap_a=False, gap_b=False, gap_c=False, gap_stands=False,
                        gap_inputs="no differing decision: a measure lies outside the rule")  # fmt: skip
        else:
            gaps.update(triage(params, ref, nt, cmp["split_close"], piece, costs.capital_usd))
    in_mc = (base["source"], base["scope"], base["V"], base["cost"]) == MC_POOL
    return {
        **base,
        **{k: nm.get(k, math.nan) for k in MEASURES},
        **cmp,
        **gaps,
        "status": H.OK,
        "error": "",
        "path_hash_0": zero[0],
        "F_0": zero[1],
        "fees_0": zero[2],
        "reference_reproduced": True,
        "orders_ref": len(ref.attrs["orders"]),
        "orders_nt": len(nt.attrs["orders"]),
        "fills_ref": len(ref.attrs["fills"]),
        "fills_nt": len(nt.attrs["fills"]),
        "recuts_kept": len(kept_recuts(nt)),
        "leg_cost_gap_usd": nm["leg_cost_gap_usd"],
        "mc_fall": mc_fall(nt["ret"]) if in_mc else math.nan,
    }


def _block(source: str, scope: str, k: int, zeros: Mapping) -> dict:
    ctx = _CTX
    grid: Grid = ctx["grid"]
    first, last = ctx["windows"][(source, scope, k)]
    try:
        piece = H.window_slice(ctx["panels"][source], first, last, missing=H.MISSING_CLOSES[source])
    except H.WindowSliceError as exc:
        raise Stop("2", f"{source} {scope} window {k}: {exc}") from exc
    limits = ctx["limits"]
    common = {"source": source, "scope": scope, "window": k, "first_close": first, "last_close": last,
              "comparator": "grid", "reading": "lab", "m": MIN, "snapshot_id": ctx["snapshot_id"],
              "commit": ctx["commit"]}  # fmt: skip
    rows, failures = [], []
    for s, f, b, cap, reset, book, cost, rid in block_pairs(grid, source, scope, k):
        targets = H.mix_targets(s, f)
        wait = H.wait_days(cap)
        base = {**common, "run_id": rid, "s": float(s), "f": float(f), "w_btc": targets[0], "w_eth": targets[1],
                "b": float(b), "cap": H.cap_label(cap), "W": wait, "R": math.nan if reset is None else float(reset),
                "V": float(book), "cost": cost}  # fmt: skip
        params = R.hold_params(targets, b, wait, reset, limits, first_buy_waits=False)
        zero = zeros[rid]

        def fail(exc: Exception, base=base, zero=zero) -> None:
            error = f"{type(exc).__name__}: {exc}"
            rows.append({**base, **dict.fromkeys(MEASURES, math.nan), "status": "failed", "error": error,
                         "path_hash_0": zero[0], "F_0": zero[1], "fees_0": zero[2], "reference_reproduced": True,
                         "match": False})  # fmt: skip
            failures.append({"run_id": base["run_id"], "source": source, "scope": scope, "window": k, "error": error,
                             "traceback": traceback.format_exc()})  # fmt: skip

        row = run_pair(base, params, piece, ctx["costs"][(float(book), cost)], zero, fail)
        if row is not None:
            rows.append(row)
    return {"runs": frame(rows), "failures": pd.DataFrame(failures, columns=list(FAILURE_COLUMNS))}


def run_block(task: tuple) -> dict:
    """One block; a stop comes back as ``{"stop": (rule, message)}``."""
    source, scope, k, zeros = task
    try:
        return {**_block(source, scope, k, zeros), "task": (source, scope, k)}
    except Stop as exc:
        return {"stop": (exc.rule, str(exc).split(": ", 1)[1]), "task": (source, scope, k)}


def _init_worker(ctx) -> None:
    """Load the rerun's context (pickled bytes in a spawned worker, so that it is read after this module)."""
    _CTX.clear()
    _CTX.update(pickle.loads(ctx) if isinstance(ctx, bytes) else ctx)


class _BySpec:
    """Pickles as this module's spec: a spawned worker loads the module from its file under its own name, so a
    module loaded under any name (a test's) runs in the worker as it does here."""

    def __init__(self, spec) -> None:
        self.spec = spec

    def __reduce__(self):
        return importlib._bootstrap._load, (self.spec,)


def _pool_initializer(blob: bytes) -> tuple[Callable, tuple]:
    spec = globals().get("__spec__")
    if __name__ == "__main__" or spec is None:  # a script: spawn re-imports it as __mp_main__
        return _init_worker, (blob,)
    return operator.methodcaller("_init_worker", blob), (_BySpec(spec),)


def run_blocks(ctx: dict, workers: int, on_result: Callable[[dict], None] | None = None) -> list[dict]:
    """Every block in task order, on ``workers`` SPAWNED processes (1 = this process). After a stop no new block
    starts; blocks already running finish and are returned (and seen) after the stopping one."""
    grid: Grid = ctx["grid"]
    todo = [(*task, {p[-1]: ctx["zeros"][p[-1]] for p in block_pairs(grid, *task)}) for task in tasks(grid)]
    shared = {key: value for key, value in ctx.items() if key != "zeros"}
    results: list[dict] = []

    def keep(result: dict) -> None:
        results.append(result)
        if on_result is not None:
            on_result(result)

    if workers == 1:
        _init_worker(shared)
        for task in todo:
            keep(run_block(task))
            if "stop" in results[-1]:
                break
        return results
    initializer, initargs = _pool_initializer(pickle.dumps(shared))
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn"),
                             initializer=initializer, initargs=initargs) as pool_:  # fmt: skip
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
    return {
        "grid": grid,
        "panels": dict(panels),
        "windows": windows_of(grid),
        "limits": {"min_cash": limits["min_cash"], "max_coin": limits["max_coin"]},
        "costs": dict(costs),
        "zeros": dict(zeros),
        "snapshot_id": snapshot_id,
        "commit": commit,
    }


def check_counts(runs: pd.DataFrame, grid: Grid) -> dict:
    """Every pair logged once, in the list's order (hard rule 8), else stop rule 5."""
    want = expected_ids(grid)
    got = runs["run_id"].tolist()
    if got != want:
        lost = sorted(set(want) - set(got))
        extra = sorted(set(got) - set(want))
        twice = sorted(i for i, n in Counter(got).items() if n > 1)
        raise Stop("5", f"{len(got)} pairs logged, expected {len(want)}: lost {lost[:3]}, extra {extra[:3]}, "
                        f"twice {twice[:3]} (hard rule 8)")  # fmt: skip
    return {"pairs": len(got), **expected_counts(grid)}


# ------------------------------------------------------------------------------------------------ 12.3 - 12.5

_SOURCE_ORDER = {s: i for i, s in enumerate(H.SOURCES)}
_COST_ORDER = {c: i for i, c in enumerate(COSTS)}
_SCOPE_ORDER = {"rolling": 0, "full": 1}


def pool_order(rows: pd.DataFrame) -> pd.DataFrame:
    """READINGS['pools']: Kraken before Binance, wallet rising, 1x before 2x, rolling before full, window rising, no
    reset before 365."""
    keys = (
        rows["source"].map(_SOURCE_ORDER).to_numpy(),
        rows["V"].to_numpy(dtype=float),
        rows["cost"].map(_COST_ORDER).to_numpy(),
        rows["scope"].map(_SCOPE_ORDER).to_numpy(),
        rows["window"].to_numpy(),
        rows["R"].fillna(-1.0).to_numpy(dtype=float),
    )
    return rows.iloc[np.lexsort(keys[::-1])]  # stable: the first key decides first


def _failed(rows: pd.DataFrame) -> bool:
    return bool((rows["status"].to_numpy() != H.OK).any())


def _of(rows: pd.DataFrame, **equal) -> pd.DataFrame:
    mask = np.ones(len(rows), dtype=bool)
    for col, value in equal.items():
        mask &= rows[col].to_numpy() == value
    return rows[mask]


def _median(rows: pd.DataFrame, col: str):
    if rows.empty or _failed(rows):
        return None
    return float(np.median(rows[col].to_numpy(dtype=float)))


def _extreme(rows: pd.DataFrame, col: str, *, largest: bool, sign: float = 1.0) -> dict | None:
    """The largest (or smallest) of ``sign * col`` with the first run of the pool's order that gives it; None for
    an empty pool or one with a failed pair; NaN values are skipped (None when all are NaN)."""
    if rows.empty or _failed(rows):
        return None
    rows = pool_order(rows)
    x = sign * rows[col].to_numpy(dtype=float)
    ok = ~np.isnan(x)
    if not ok.any():
        return None
    i = int(np.flatnonzero(ok)[np.argmax(x[ok]) if largest else np.argmin(x[ok])])
    return {"value": float(x[i]), "run_id": rows["run_id"].iloc[i], "runs": int(len(rows))}


def _setting_rows(runs: pd.DataFrame, b: float, cap: str) -> pd.DataFrame:
    return runs[(runs["b"].to_numpy() == b) & (runs["cap"].to_numpy() == cap)]


def item_2(runs: pd.DataFrame) -> list[dict]:
    """12.3 item 2 per offered band, cap and wallet (READINGS['pools'])."""
    cols = ("rebalances_per_30d", "fees_pct_per_year", "gas_pct_per_year", "dist_mean", "out_days_per_year")
    out = []
    rolling = runs[runs["scope"].to_numpy() == "rolling"]
    for b in BANDS:
        for cap in M.APP_LABELS:
            at = _setting_rows(rolling, b, cap)
            for book in WALLETS:
                pools = {name: _of(at, source=s, V=book, cost=c)
                         for name, (s, c) in {"kraken_1x": ("KRAKEN", "1x"), "binance_1x": ("BINANCE", "1x"),
                                              "kraken_2x": ("KRAKEN", "2x")}.items()}  # fmt: skip
                entry = {"b": b, "cap": cap, "V": book, "runs": int(len(pools["kraken_1x"]))}
                for name, rows in pools.items():
                    entry[name] = {col: _median(rows, col) for col in cols}
                k1 = pools["kraken_1x"]
                kept = None
                if not k1.empty and not _failed(k1):
                    n_kept, n_sent = float(k1["kept_swaps"].sum()), float(k1["sent_swaps"].sum())
                    kept = n_kept / (n_kept + n_sent) if n_kept + n_sent else None
                entry["held_back_share"] = kept
                out.append(entry)
    return out


def _mixes(runs: pd.DataFrame) -> list[tuple[float, float]]:
    seen = set(zip(runs["s"].tolist(), runs["f"].tolist(), strict=True))
    return [m for m in H.MIXES if m in seen]


def item_3_4_8(runs: pd.DataFrame, lob0: pd.DataFrame) -> list[dict]:
    """Items 3, 4 and 8 per mix, offered band and cap."""
    out = []
    for s, f in _mixes(runs):
        mix = _of(runs, s=s, f=f)
        lo = lob0[(lob0["s"].to_numpy() == s) & (lob0["f"].to_numpy() == f) & lob0["V"].isin(WALLETS).to_numpy()
                  & (lob0["scope"].to_numpy() == "full")]  # fmt: skip
        lo_day = _extreme(lo, "worst_day", largest=False)
        for b in BANDS:
            for cap in M.APP_LABELS:
                rows = _setting_rows(mix, b, cap)
                full = rows[rows["scope"].to_numpy() == "full"]
                mc = _of(rows, source=MC_POOL[0], scope=MC_POOL[1], V=MC_POOL[2], cost=MC_POOL[3])
                out.append({
                    "s": s, "f": f, "b": b, "cap": cap,
                    "worst_fall": _extreme(rows, "max_drawdown", largest=True, sign=-1.0),
                    "worst_fall_1x": _extreme(rows[rows["cost"].to_numpy() == "1x"], "max_drawdown", largest=True,
                                              sign=-1.0),
                    "worst_day": _extreme(full, "worst_day", largest=False),
                    "worst_day_limit_only": lo_day,
                    "reshuffled_fall": None if mc.empty or _failed(mc) else {
                        "median": float(np.median(mc["mc_fall"].to_numpy(dtype=float))),
                        "largest": _extreme(mc, "mc_fall", largest=True), "windows": int(len(mc))},
                })  # fmt: skip
    return out


def _default_setting(bracket: Mapping) -> tuple[float, str] | None:
    """A bracket's default band and cap; its reported band and cap when no band met the conditions; None when
    MISSING."""
    d = bracket["default"]
    if d["band"] in BANDS:
        return float(d["band"]), str(d["cap"])
    if bracket.get("reported") is not None:
        return float(bracket["reported"]["band"]), str(bracket["reported"]["cap"])
    return None


def item_5(runs: pd.DataFrame, app: Mapping) -> list[dict]:
    """12.3 item 5 per crypto share and bracket (READINGS['pools'])."""
    out = []
    shares = sorted({s for s, _ in _mixes(runs)})
    for name, books in M.BRACKETS.items():
        setting = None if app.get("status") != H.OK else _default_setting(app["brackets"][name])
        for s in shares:
            entry = {"bracket": name, "s": s, "setting": setting, "max_in_30d": None}
            if setting is not None:
                rows = _setting_rows(runs, *setting)
                rows = rows[(rows["s"].to_numpy() == s) & rows["V"].isin(books).to_numpy()]
                entry["max_in_30d"] = _extreme(rows, "max_in_30d", largest=True)
            out.append(entry)
    return out


def item_6(runs: pd.DataFrame) -> list[dict]:
    """12.3 item 6 per offered setting and crypto share; the smallest swaps per wallet (READINGS['pools'])."""
    out = []
    for b in BANDS:
        for cap in M.APP_LABELS:
            at = _setting_rows(runs, b, cap)
            for s in sorted({x for x, _ in _mixes(runs)}):
                rows = at[at["s"].to_numpy() == s]
                entry = {"b": b, "cap": cap, "s": s}
                for col in ("max_leg_pct", "max_day_turnover_pct", "first_max_leg_pct", "first_turnover_pct"):
                    got = _extreme(rows, col, largest=True, sign=0.01)
                    entry[col.replace("_pct", "_share")] = got
                entry["smallest_usd"] = {
                    f"{book:g}": {col: _extreme(rows[rows["V"].to_numpy() == book], col, largest=False)
                                  for col in SWAP_SIZE_KEYS}
                    for book in WALLETS
                }  # fmt: skip
                out.append(entry)
    return out


def item_7(runs: pd.DataFrame) -> list[dict]:
    """12.3 item 7: gas USD a year per offered band, cap and wallet, Kraken rolling 1x and 2x medians."""
    out = []
    rolling = _of(runs, source="KRAKEN", scope="rolling")
    for b in BANDS:
        for cap in M.APP_LABELS:
            at = _setting_rows(rolling, b, cap)
            for book in WALLETS:
                out.append({"b": b, "cap": cap, "V": book,
                            "gas_usd_per_year_1x": _median(_of(at, V=book, cost="1x"), "gas_usd_per_year"),
                            "gas_usd_per_year_2x": _median(_of(at, V=book, cost="2x"), "gas_usd_per_year")})  # fmt: skip
    return out


def shown_n_g(value: str, limit) -> str:
    """READINGS['app_rule']: N_G(b) as the app shows it."""
    if value in (H.MISSING, H.MORE_THAN_8) or limit is None:
        return str(value)
    return f"{value} (above the {limit} the app sets on its own)" if int(value) > int(limit) else str(value)


def defaults_block(runs: pd.DataFrame, limit, returns: Mapping, run0_decision: Mapping) -> dict:
    """Item 1 and 12.4 (READINGS['app_rule'])."""
    app = R.app_rule_block(runs, limit, returns)
    mine = {}
    if app["status"] == H.OK:
        for name, bracket in app["brackets"].items():
            mine[name] = {
                "default": bracket["default"],
                "margin": bracket["margin"],
                "boom": app["boom"]["labels"][name],
                "N_G": {
                    f"{b:g}": {"value": v, "shown": shown_n_g(v, limit)} for b, v in bracket["N_G"].items()
                },
            }
    theirs = run0_decision.get("app_rule") if isinstance(run0_decision, Mapping) else None
    if not isinstance(theirs, Mapping):
        same, differ = None, "not comparable: the reported run's decision.json holds no app rule (a dry grid)"
    else:
        a = {"status": app["status"], **{n: (m["default"]["band"], m["default"]["cap"], m["default"]["label"],
                                             m["boom"]) for n, m in mine.items()}}  # fmt: skip
        b = {"status": theirs.get("status")}
        if theirs.get("status") == H.OK:
            for n, br in (theirs.get("brackets") or {}).items():
                d = br["default"]
                b[n] = (d["band"], d["cap"], d["label"], (theirs.get("boom") or {}).get("labels", {}).get(n))
        a, b = (json.loads(json.dumps(R.jsonable(x), sort_keys=True)) for x in (a, b))  # one form for both
        same = a == b
        margins = {"rerun": {n: m["margin"] for n, m in mine.items()},
                   "reported_run": {n: br.get("margin") for n, br in (theirs.get("brackets") or {}).items()}}  # fmt: skip
        differ = "" if same else {"rerun": a, "reported_run": b, "margins": R.jsonable(margins)}
    return {"app_rule": app, "brackets": mine, "same_as_reported_run": same, "difference": differ}


def match_record(runs: pd.DataFrame, grid: Grid) -> dict:
    """READINGS['match']."""
    want = len(expected_ids(grid))
    ok = runs[runs["status"].to_numpy() == H.OK]
    failed = int(len(runs) - len(ok))
    inside_ = ok["match"].to_numpy() == True  # noqa: E712 (object column: True, False or None)
    gaps = ok[~inside_]
    stands = gaps["gap_stands"].to_numpy() == True  # noqa: E712
    standing, failing = gaps[stands], gaps[~stands]

    def touched(rows: pd.DataFrame) -> dict:
        return {"settings": sorted({f"{b:g} {c}" for b, c in zip(rows["b"], rows["cap"], strict=True)}),
                "wallets": sorted({float(v) for v in rows["V"]}),
                "windows": sorted({f"{s} {w}" for s, w in zip(rows["source"], rows["window"], strict=True)})}  # fmt: skip

    return {
        "met": bool(len(runs) == want and failed == 0 and len(failing) == 0),
        "pairs": int(len(runs)),
        "expected": want,
        "failed": failed,
        "inside": int(inside_.sum()),
        "standing_gaps": int(len(standing)),
        "failing_gaps": int(len(failing)),
        "standing": touched(standing),
        "gap_runs": [
            {"run_id": r["run_id"], "stands": r["gap_stands"], "inputs": r["gap_inputs"]}
            for r in gaps.head(50).to_dict("records")
        ],  # fmt: skip
        "largest": {
            col: (float(np.nanmax(ok[col].to_numpy(dtype=float))) if len(ok) else None)
            for col in (
                *GAP_KEYS,
                "ret_gap",
                "ret_excess",
                "recut_excess",
                "bound_largest",
                "leg_cost_gap_usd",
            )
        },  # fmt: skip
    }


def report(runs: pd.DataFrame, grid: Grid, steady: Mapping, returns: Mapping, run0_decision: Mapping,
           lob0: pd.DataFrame) -> dict:  # fmt: skip
    """12.2's match, 12.3's numbers, 12.4's comparison and 12.5's labels, from the runs table alone (and the
    reported run's decision.json and limit-only runs where 12.4 and 12.5 name them)."""
    match = match_record(runs, grid)
    defaults = defaults_block(runs, steady["app_limit"], returns, run0_decision)
    labels = M.risk_labels(runs, steady["budget"], limit_only=lob0)
    falls = item_3_4_8(runs, lob0)
    shows = bool(match["met"] and defaults["same_as_reported_run"] in (True, None))
    why = ""
    if not match["met"]:
        why = "the match rule is not met (12.2): the app shows nothing from this study until the lead asks the owner"
    elif defaults["same_as_reported_run"] is False:
        why = "12.4: the defaults differ from the reported run's: the lead triages before anything is shown"
    return {
        "label": HYPOTHETICAL,
        "match": match,
        "item_1_defaults": defaults,
        "item_2_by_setting": item_2(runs),
        "items_3_4_8_by_mix": falls,
        "item_5_trades_30d": item_5(runs, defaults["app_rule"]),
        "item_6_trade_sizes": item_6(runs),
        "item_7_gas": item_7(runs),
        "labels_12_5": {"budget": steady["budget"], "wording": WORDING, "mixes": labels},
        "app": {"may_show": shows, "why": why},
    }


# ------------------------------------------------------------------------------------------------ the timing


def measure_throughput(limits: Mapping, config_dir: Path | None, reps: int) -> dict:
    """12.1's projection (READINGS['time']): seconds per pair on synthetic bars, both engines together."""
    panel = pf.make_panel(synthetic_market(2190, seed=21, start="2017-01-02"), snapshot_id="synthetic")
    models = R.cost_models(config_dir, (500.0, 50000.0))
    lim = {"min_cash": limits["min_cash"], "max_coin": limits["max_coin"]}
    warm = R.hold_params(H.mix_targets(0.5, 0.5), 0.30, H.wait_days(2), None, lim, first_buy_waits=False)
    NK.run(M.hold_mix_min, warm, panel.iloc[:30], models[(500.0, "1x")], min_swap_usd=MIN)
    cases, mc = [], []
    for s, f in ((0.5, 0.5), (0.78, 0.5)):
        params = R.hold_params(H.mix_targets(s, f), 0.30, H.wait_days(2), None, lim, first_buy_waits=False)
        for book in (500.0, 50000.0):
            costs = models[(book, "1x")]
            for rows in (365, len(panel)):
                piece = panel.iloc[:rows]
                seconds = []
                for _ in range(reps):
                    t0 = time.perf_counter()
                    ref = M.hold_mix_min(params, piece, costs, min_swap_usd=MIN)
                    M.check_min(ref, params, MIN)
                    K.check_keep(ref)
                    rm = reference_measures(ref, params, costs, 0.30, H.wait_days(2))
                    nt = NK.run(M.hold_mix_min, params, piece, costs, min_swap_usd=MIN)
                    nautilus_checks(nt, params, piece, costs)
                    nm = nautilus_measures(nt, params, costs, 0.30, H.wait_days(2))
                    compare(ref, rm, nt, nm, piece, book)
                    seconds.append(time.perf_counter() - t0)
                    if rows == 365:
                        t0 = time.perf_counter()
                        mc_fall(nt["ret"])
                        mc.append(time.perf_counter() - t0)
                cases.append(
                    {"mix": [s, f], "book": book, "rows": rows, "seconds": float(np.median(seconds))}
                )
    per = {rows: max(c["seconds"] for c in cases if c["rows"] == rows) for rows in (365, len(panel))}
    n = expected_counts(PLAN_GRID)
    mc_s = float(np.median(mc))
    cpu = (n["rolling"] * per[365] + n["full"] * per[len(panel)] + n["mc_falls"] * mc_s) / 60.0
    return {
        "reps": reps,
        "cases": cases,
        "seconds_per_pair": {str(k): v for k, v in per.items()},
        "seconds_per_mc_fall": mc_s,
        "counts": n,
        "cpu_minutes": cpu,
        "limit_cpu_minutes": CPU_MINUTES_MAX,
        "wall_minutes_on_4_workers": cpu / 4.0,
        "python": sys.version.split()[0],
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


def amendments_list(plan_text: str) -> str | None:
    """Section 14's amendments list: from the line starting ``**Amendments.**`` to the next ``## `` heading."""
    start = re.search(r"^\*\*Amendments\.\*\*", plan_text, re.MULTILINE)
    if start is None:
        return None
    end = re.compile(r"^## ", re.MULTILINE).search(plan_text, start.end())
    return plan_text[start.end() : len(plan_text) if end is None else end.start()]


def rerun_row_present(plan_text: str, k: int) -> bool:
    section = amendments_list(plan_text) or ""
    return any(re.match(rf"- \*\*N1 rerun {k}\b", line) for line in section.splitlines())


def check_real_paths(out: Path, run0_dir: Path, config_dir: Path | None, catalog_dir: Path, j: int) -> None:
    pinned = {"--out-dir": (out, DEFAULT_OUT), "--run0-dir": (run0_dir, RESULTS / f"run{j}"),
              "--catalog-dir": (catalog_dir, DEFAULT_CATALOG)}  # fmt: skip
    for flag, (got, want) in pinned.items():
        if Path(got).resolve() != Path(want).resolve():
            raise Refusal(f"{flag} {got}: a real rerun uses {want} only")
    if config_dir is not None and Path(config_dir).resolve() != (REPO / "config").resolve():
        raise Refusal(f"--config-dir {config_dir}: a real rerun reads config/ only")


def check_layout(out: Path, k: int, data: str, synthetic: bool) -> None:
    """12.6 (f): a rerun runs once, never resumed; rerun k >= 1 follows rerun k - 1's start."""
    if not 0 <= k <= MAX_RERUNS:
        raise Refusal(f"--rerun {k}: one real rerun (0) and at most {MAX_RERUNS} more (12.6 (f))")
    if (Path(out) / f"rerun{k}").exists():
        raise Refusal(f"{Path(out) / f'rerun{k}'} exists: a rerun is never resumed (12.6 (f))")
    starts = [
        e for e in R.runlog_entries(runlog_path(out, synthetic)) if "event" not in e and e.get("data") == data
    ]
    if any(e.get("rerun") == k for e in starts):
        raise Refusal(f"the RUNLOG already records {data} rerun {k}: a rerun runs once (12.6 (f))")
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
        j = reported_run(R.runlog_entries(R.runlog_path(R.DEFAULT_OUT, False)))
        check_real_paths(out, run0_dir, config_dir, catalog_dir, j)
    check_layout(out, k, data, synthetic)
    if k and not synthetic and not rerun_row_present(PLAN.read_text(), k):
        raise Refusal(f"--rerun {k}: PLAN.md section 14 lists no '- **N1 rerun {k}' item (12.6 (f))")
    git = git_state()
    if git["dirty"] and not synthetic:
        raise Refusal(f"the git tree is dirty: commit first (12.6 (a)). Changes: {git['changes'][:10]}")
    run0 = read_run0(run0_dir, synthetic, args.synthetic)
    if not synthetic and run0["run"] != j:
        raise Refusal(f"{run0_dir} holds run {run0['run']}, not the reported run {j}")
    pinned = check_pinned(run0["start"]["file_hashes"], config_dir)
    grid = FAST if synthetic else PLAN_GRID
    zeros = run0_values(run0_dir, expected_ids(grid))
    snapshot = R.read_snapshot(catalog_dir, synthetic)
    if not synthetic and snapshot["snapshot_id"] != run0["start"].get("snapshot", {}).get("snapshot_id"):
        raise Refusal("the catalog's snapshot is not the one the reported run read (12.6 (b))")
    steady = R.steady_settings(
        config_dir, synthetic
    )  # a real rerun refuses unless as section 13 needs (12.6 (d))
    limits = steady["limits"]
    costs = R.cost_models(config_dir, WALLETS)
    try:
        timing = measure_throughput(limits, config_dir, TIMING_REPS)
    except Exception as exc:
        raise Refusal(f"the timing failed: {type(exc).__name__}: {exc}") from exc
    if not synthetic and timing["cpu_minutes"] > CPU_MINUTES_MAX:
        raise Refusal(
            f"12.6 (e): the projection is {timing['cpu_minutes']:.1f} CPU-minutes, above {CPU_MINUTES_MAX:g} (L3): "
            "the lead asks the owner before the rerun"
        )
    return {
        "k": k, "out": out, "run0_dir": run0_dir, "catalog_dir": catalog_dir, "config_dir": config_dir,
        "synthetic": synthetic, "data": data, "git": git, "run0": run0, "pinned": pinned,
        "hashes": all_hashes(pinned, config_dir), "grid": grid, "zeros": zeros, "snapshot": snapshot,
        "steady": steady, "limits": limits, "costs": costs, "timing": timing,
    }  # fmt: skip


# ------------------------------------------------------------------------------------------------ the rerun


def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--run0-dir", default=str(DEFAULT_RUN0))
    ap.add_argument("--catalog-dir", default=str(DEFAULT_CATALOG))
    ap.add_argument("--config-dir", default=None)
    ap.add_argument(
        "--rerun", type=int, default=0, metavar="K", help="rerun K (0; 1 or 2 under a dated item)"
    )
    ap.add_argument("--workers", type=int, default=4, help="spawned worker processes (default 4)")
    ap.add_argument("--synthetic", type=int, default=None, metavar="SEED", help="dry run on synthetic bars")
    ap.add_argument("--time", action="store_true", help="only the timing, into --out-dir (a scratch folder)")
    return ap.parse_args(argv)


def timing_only(args) -> int:
    if args.synthetic is not None or args.rerun:
        raise Refusal("--time runs on its own (with --out-dir and optionally --config-dir)")
    out = Path(args.out_dir)
    R.check_out_dir(out)
    config_dir = Path(args.config_dir) if args.config_dir else None
    limits = R.steady_limits(config_dir)
    timing = measure_throughput(limits, config_dir, TIMING_REPS)
    R.write_json(out / "timing.json", {"utc": R.utc_now(), "script": SCRIPT, "timing": timing})
    print(
        f"N1 projection: {timing['cpu_minutes']:.1f} CPU-minutes for the {timing['counts']['total']} pairs "
        f"(limit {CPU_MINUTES_MAX:g}; about {timing['wall_minutes_on_4_workers']:.1f} minutes on 4 workers). "
        f"Written to {out / 'timing.json'}",
        flush=True,
    )
    return 0


def block_name(task: tuple) -> str:
    source, scope, k = task[:3]
    return f"{source}-{scope}" if scope == "full" else f"{source}-{scope}-{k:02d}"


def csv_bytes(runs: pd.DataFrame) -> bytes:
    """READINGS['outputs']: every column, %.17g, gzip level 9 mtime 0."""
    return R.gz_bytes(runs.to_csv(index=False, float_format="%.17g", lineterminator="\n"))


def rerun(g: dict, args, run_dir: Path, summary: dict) -> dict:
    loader = R.synthetic_bar_loader(args.synthetic) if g["synthetic"] else None
    panels = load_panels(g["catalog_dir"], g["config_dir"], loader)
    summary["panels"] = {s: R.panel_record(panels[s]) for s in H.SOURCES}  # before any check
    R.write_json(run_dir / "summary.json", summary)
    check_panels(panels, g["run0"]["start"]["panels"], g["snapshot"], g["synthetic"])
    returns = {source: H.year_returns(panels[source]) for source in H.SOURCES}
    ctx = make_ctx(panels, g["grid"], g["limits"], g["costs"], g["zeros"], g["snapshot"]["snapshot_id"],
                   g["git"]["commit"])  # fmt: skip
    blocks = run_dir / "blocks"
    progress = summary["progress"] = {"blocks": len(tasks(g["grid"])), "blocks_logged": 0, "pairs_logged": 0}

    def logged(result: dict) -> None:  # every block's tables as it returns (12.6 (f))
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
    lob0 = run0_limit_only(g["run0_dir"])
    rep = report(runs, g["grid"], g["steady"], returns, g["run0"]["decision"], lob0)
    return {"runs": runs, "failures": failures, "counts": counts, "report": rep, "returns": returns}


def end_checks(g: dict) -> None:
    """Stop rule 5 at the end: no hashed file and none of the reported run's records changed during the rerun."""
    if all_hashes(g["pinned"], g["config_dir"]) != g["hashes"]:
        raise Stop("5", "a hashed file changed during the rerun (12.6 (c))")
    if run0_sha256(g["run0_dir"]) != g["run0"]["sha256"]:
        raise Stop("5", "the reported run's records changed during the rerun (12.6 (g))")


def run(args) -> int:
    g = start_guards(args)
    k, out, synthetic = g["k"], g["out"], g["synthetic"]
    run_dir, copies = out / f"rerun{k}", copies_dir(out, synthetic, k)
    run0, steady = g["run0"], g["steady"]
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
        "nautilus_files": {rel: g["hashes"][rel] for rel in NAUTILUS_FILES},
        "reported_run": {"dir": run0["dir"], "run": run0["run"], "sha256": run0["sha256"],
                         "commit": run0["start"].get("git", {}).get("commit"),
                         "config_hash": run0["start"].get("config_hash")},  # fmt: skip
        "snapshot": g["snapshot"],
        "steady": {key: value for key, value in steady.items() if key != "limits"},
        "risk_levels_sha256": steady["limits"].get("sha256"),
        "min_swap_usd": MIN,
        "costs": {f"{w:g} {c}": asdict(m) for (w, c), m in g["costs"].items()},
        "grid": g["grid"].record(),
        "timing": g["timing"],
        "out_dir": str(out),
        "config_dir": None if g["config_dir"] is None else str(g["config_dir"]),
        "catalog_dir": str(g["catalog_dir"]),
        "tracked_copies_dir": str(copies),
        "readings": READINGS,
        "holdmin_readings": M.READINGS_PINNED,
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
        R.append_runlog(
            log, {"utc": R.utc_now(), "script": SCRIPT, "rerun": k, "data": g["data"], "event": event}
        )

    try:
        results = rerun(g, args, run_dir, summary)
        end_checks(g)
        packed = csv_bytes(results["runs"])
        full = {
            "rows": int(len(results["runs"])),
            "bytes": len(packed),
            "sha256": hashlib.sha256(packed).hexdigest(),
        }
        tracked = packed
        if len(packed) > COMMIT_LIMIT_BYTES:
            tracked = csv_bytes(results["runs"][results["runs"]["cost"].to_numpy() == "1x"])
        R.write_bytes(copies / "runs.csv.gz", tracked)
        final = {"counts": results["counts"], "failed_pairs": int(len(results["failures"])),
                 "runs_csv_gz": {"full": full, "tracked": "every row" if tracked is packed else "the 1x rows",
                                 "tracked_sha256": hashlib.sha256(tracked).hexdigest()},
                 "year_returns": results["returns"], "report": results["report"]}  # fmt: skip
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
        f"N1 rerun {k} complete: {final['counts']['pairs']} pairs, {final['failed_pairs']} failed, match "
        f"{'met' if rep['match']['met'] else 'NOT met'} ({rep['match']['standing_gaps']} standing gaps, "
        f"{rep['match']['failing_gaps']} failing); app may show {rep['app']['may_show']}",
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
