"""The buy-the-dip-steady study script (``research/buy-the-dip-steady/run.py``) against PLAN.md sections 3, 7, 9, 10,
12 and 14 and section 11's run-script list: the start guards and the data stops, the counts, every reported number
recomputed from the runs table by a statement of section 9 written here, every 9th run rerun from scratch, workers 1
and 2 byte-identical, each pool's own role, the boom pool, and the amendment guard of stop rule 9.

SYNTHETIC data only: every run is a ``--synthetic`` dry run in ``tmp_path`` (``--fast``, or a tiny grid put in its
place), or a real-data run on stand-in folders whose catalog loader is handed synthetic bars on purpose; the real
catalog loader is replaced by one that fails the test. No test reads the committed PLAN.md, RUNLOG or any run record:
real runs read stand-in plans (``stand_in_plan``), stand-in folders (``real_env``) and a ``config/`` copy whose Steady
budget is set by key (#48, #55, #59, #68, #77).
"""

from __future__ import annotations

import gzip
import hashlib
import importlib.util
import io
import json
import math
import re
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from test_dipsteady import same_as_one_pass
from test_portfolio import edit_steady_entry, set_steady_budget

from lab.config import CONFIG_DIR
from lab.data import catalog
from lab.data.panel import load_panel
from lab.runner import dipbuy as DB
from lab.runner import dipsteady as DS
from lab.runner import dollars as DL
from lab.runner import holdmix as H
from lab.runner import protect as P
from lab.runner.portfolio import risk_limits
from lab.runner.reference import Costs
from lab.runner.steady import panel_hash
from lab.validation import montecarlo

STUDY_DIR = Path(__file__).resolve().parents[1] / "research" / "buy-the-dip-steady"
NAME = "buy_the_dip_steady_run"
if NAME not in sys.modules:
    _spec = importlib.util.spec_from_file_location(NAME, STUDY_DIR / "run.py")
    _module = importlib.util.module_from_spec(_spec)
    sys.modules[NAME] = _module
    _spec.loader.exec_module(_module)
R = sys.modules[NAME]

CLEAN = {"commit": "0" * 40, "dirty": False, "changes": []}
DIRTY = {"commit": "0" * 40, "dirty": True, "changes": ["?? stray.txt"]}
SEED = 7
DECIDED_BUDGET_PCT = 15  # seed 7's --fast run: W(0.10) = 0.111 fits, W(0.20) = 0.228 fails, and 0.10 has a default
BOOM_SEED = 10  # Kraken's closes rank 2017 first, Binance's 2022 (so the two rankings keep other windows)
LIM = {"min_cash": 0.20, "max_coin": 0.60}
KEYS = ("Y", "Z", "X", "M")
TINY_TIMING = {"cpu_minutes": 1.0, "wall_minutes_on_2_workers": 0.5, "reps": 1}
TINY = R.Grid(
    ceilings=(0.10,),
    settings=((0.10, 0.05, 0.10, 1.00),),
    starts=("A",),
    windows={"KRAKEN": (0,), "BINANCE": (48,)},
    name="test-tiny",
)
ORIGINAL_LOADER = R.synthetic_bar_loader  # the loaders below wrap this one, never an already-patched one


def _refuse_real_bars(*args, **kwargs):
    raise AssertionError("a test reached the real catalog loader")


@pytest.fixture(autouse=True)
def no_real_bars(monkeypatch):
    monkeypatch.setattr(catalog, "load_bars", _refuse_real_bars)
    monkeypatch.setattr(R, "TIMING_REPS", 1)
    monkeypatch.setattr(R, "TIMING_REPS_FAST", 1)


@pytest.fixture
def tiny(monkeypatch):
    monkeypatch.setattr(R, "FAST", TINY)


@pytest.fixture
def stub_timing(monkeypatch):
    monkeypatch.setattr(R, "measure_throughput", lambda limits, config_dir, reps: dict(TINY_TIMING))


def dry(out: Path, *extra: str, workers: int = 1, fast: bool = True, seed: int = SEED) -> list[str]:
    return ["--synthetic", str(seed), *(["--fast"] if fast else []), "--out-dir", str(out), "--workers", str(workers), *extra]


def copy_config(dst: Path, budget_pct=None) -> Path:
    dst.mkdir(parents=True)
    for name in ("costs.yaml", "splits.yaml", "risk_levels.yaml"):
        shutil.copy(CONFIG_DIR / name, dst / name)
    if budget_pct is not None:
        set_steady_budget(dst, budget_pct)
    return dst


def read_json(path: Path) -> dict:
    return json.loads(Path(path).read_text())


def runlog(path: Path) -> list[dict]:
    return R.runlog_entries(path)


def files(root: Path) -> dict[str, str]:
    if not root.exists():
        return {}
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts
    }


def panels(seed: int = SEED) -> dict[str, pd.DataFrame]:
    loader = ORIGINAL_LOADER(seed)
    return {s: load_panel(s, "1d", last_close=R.LAST_CLOSE, catalog_dir="unused", loader=loader) for s in H.SOURCES}


def roundtrip(x):
    """What ``decision.json`` holds for ``x``."""
    return json.loads(json.dumps(R.jsonable(x)))


# ------------------------------------------------------------------------------------- stand-in plans

O1_ITEM = (
    "- **O1 (2026-12-09)**: the owner's answers to the three questions above, in chat.\n"
    "  Decision reading: trim.\n"
    "  Fall measure: worst.\n"
    "  Ceiling fixes: always sent.\n"
)
A1_ITEM = "- **A1 (2026-12-10)**: the timing on synthetic bars.\n  A1 projection: 31.5 CPU-minutes.\n"
A1_PLACEHOLDER = "- **A1 (2026-12-..)**: to be written: the timing and the projection.\n"
RUN_1_ROW = "- **Amendment run 1 (2026-12-11)**: a crash rerun (stop rule 6).\n"
STOP_RULE_9 = (
    "9. **A real run 0 refuses** unless the O1 item holds `Decision reading: <reading>.`, `Fall measure: <measure>.`\n"
    "   and `Ceiling fixes: <rule>.`, and the A1 item `A1 projection: <x> CPU-minutes.` with x at most 240.\n"
)


def stand_in_plan(o1=O1_ITEM, a1=A1_ITEM, rows="", heading=R.SECTION_13_HEADING, s13="The allowed values.\n", before=""):
    """A plan written by the test (never the committed one): stop rule 9's text, section 12's amendments list and
    section 13."""
    return (
        "# buy-the-dip-steady (a stand-in plan written by the test)\n\n"
        "## 12. Protocol, stop rules and amendments\n\n"
        f"{STOP_RULE_9}{before}\n"
        "**Amendments**\n"
        f"{o1}{a1}{rows}\n"
        f"{heading}\n\n{s13}\n"
        "## 14. Outputs\n\nThe tables.\n"
    )


def test_the_amendment_guard_reads_a_complete_stand_in_plan():
    got = R.prior_amendments(stand_in_plan())
    assert got["readings"] == {"decision_reading": "trim", "fall_measure": "worst", "ceiling_fixes": "always sent"}
    assert got["readings"] == {k: DS.READINGS_PINNED[k] for k in R.O1_PHRASES}
    assert got["a1_projection"] == 31.5
    assert DS.READINGS_PINNED["decision_reading"] == "trim" and DS.READINGS_PINNED["fall_measure"] == "worst"
    assert DS.READINGS_PINNED["ceiling_fixes"] == "always sent"
    # a projection of exactly 240 passes; an item's indented lines after a blank line are still the item's
    assert R.prior_amendments(stand_in_plan(a1="- **A1 (2026-12-10)**: x.\n\n  A1 projection: 240 CPU-minutes.\n"))
    one_line = "- **O1 (2026-12-09)**: Decision reading: trim. Fall measure: worst. Ceiling fixes: always sent.\n"
    assert R.prior_amendments(stand_in_plan(o1=one_line))["readings"]["ceiling_fixes"] == "always sent"
    # the list ends at '## 13.': an O1 or A1 item in section 13 or after it is never read
    later = (
        "- **A1 (2026-12-11)**: a second timing, outside the list.\n  A1 projection: 500 CPU-minutes.\n"
        "- **O1 (2026-12-12)**: other answers, outside the list.\n  Decision reading: stop buying only.\n"
    )
    got = R.prior_amendments(stand_in_plan(s13="The allowed values.\n" + later))
    assert got["a1_projection"] == 31.5 and got["readings"]["decision_reading"] == "trim"
    assert R.prior_amendments(stand_in_plan(a1="- **A1 (2026-12-10)**: x.\n  A1 projection: 0.5 CPU-minutes.\n"))


@pytest.mark.parametrize(
    ("plan", "message"),
    [
        (stand_in_plan(a1=A1_PLACEHOLDER), "amendment A1 still says 'to be written'"),
        (stand_in_plan(o1=""), "exactly one item starting '- **O1 (2026-'; found 0"),
        (stand_in_plan(a1=""), "exactly one item starting '- **A1 (2026-'; found 0"),
        (stand_in_plan(o1=O1_ITEM + O1_ITEM), "'- **O1 (2026-'; found 2"),
        (stand_in_plan(a1=A1_ITEM + A1_ITEM), "'- **A1 (2026-'; found 2"),
        (  # a phrase outside the amendments list (in the stop rules) does not stand for the O1 item's
            stand_in_plan(o1=O1_ITEM.replace("  Decision reading: trim.\n", ""), before="Decision reading: trim.\n"),
            "must hold 'Decision reading: trim.' exactly once",
        ),
        (  # an item ends at the next line that starts at the line's start
            stand_in_plan(o1=O1_ITEM.replace("  Ceiling fixes", "Ceiling fixes")),
            "must hold 'Ceiling fixes: always sent.' exactly once",
        ),
        (stand_in_plan(o1=O1_ITEM.replace(": trim.", ": stop buying only.")), "READINGS_PINNED['decision_reading']"),
        (stand_in_plan(o1=O1_ITEM.replace(": worst.", ": Monte Carlo.")), "READINGS_PINNED['fall_measure']"),
        (stand_in_plan(o1=O1_ITEM.replace(": always sent.", ": held back.")), "READINGS_PINNED['ceiling_fixes']"),
        (stand_in_plan(o1=O1_ITEM.replace(": trim.", ": Trim.")), "READINGS_PINNED['decision_reading']"),
        (stand_in_plan(o1=O1_ITEM + "  Decision reading: trim.\n"), "exactly once"),
        (stand_in_plan(o1=O1_ITEM + "  (To Be Written later.)\n"), "amendment O1 still says 'to be written'"),
        (stand_in_plan(a1=A1_ITEM.replace("31.5", "240.5")), "is not at most 240"),
        (stand_in_plan(a1=A1_ITEM.replace("31.5", "nan")), "is not a number"),
        (stand_in_plan(a1=A1_ITEM.replace("31.5", "about-30")), "is not a number"),
        (stand_in_plan(a1=A1_ITEM.replace("31.5", "-5")), "is not a number"),
        (stand_in_plan(a1=A1_ITEM.replace("31.5", "1_0")), "is not a number"),
        (stand_in_plan(a1=A1_ITEM.replace("31.5", "1e2")), "is not a number"),
        (stand_in_plan(a1=A1_ITEM.replace("31.5", "0")), "is not above 0"),
        (stand_in_plan(a1=A1_ITEM.replace("31.5", "0.0")), "is not above 0"),
        (stand_in_plan(a1=A1_ITEM + "  A1 projection: 31.5 CPU-minutes.\n"), "'A1 projection: <x> CPU-minutes.' once"),
        (stand_in_plan(a1="- **A1 (2026-12-10)**: the timing.\n"), "'A1 projection: <x> CPU-minutes.' once"),
        (stand_in_plan(heading=R.SECTION_13_HEADING.replace("candidate", "final")), "section 13's heading"),
        (stand_in_plan(s13="The values: to be filled.\n"), "section 13 still says 'to be filled'"),
        (stand_in_plan(s13="TO BE FILLED by risk-officer.\n"), "section 13 still says 'to be filled'"),
        (stand_in_plan().replace("**Amendments**", "Amendments"), "has no amendments list"),
    ],
)
def test_the_amendment_guard_refuses_on_stand_in_plans(plan, message):
    with pytest.raises(R.Refusal, match=f"stop rule 9: .*{re.escape(message)}"):
        R.prior_amendments(plan)


def test_amendment_rows_are_read_from_section_12_s_list_only():
    assert not R.amendment_row_present(stand_in_plan(), 1)
    assert R.amendment_row_present(stand_in_plan(rows=RUN_1_ROW), 1)
    assert not R.amendment_row_present(stand_in_plan(rows=RUN_1_ROW), 2)
    assert not R.amendment_row_present(stand_in_plan(before=RUN_1_ROW), 1)  # outside the list
    assert not R.amendment_row_present("no list\n" + RUN_1_ROW, 1)


# ------------------------------------------------------------------------------------- pinned values


def test_the_plan_s_counts_and_grids_are_pinned():
    # section 7 by hand: per ceiling, start and Kraken window, stage 1 has 54 dip runs, 54 dca, 54 lump and 1 hold
    assert len(DS.SETTINGS) == 54 and len(DS.CEILINGS) == 4 and len(R.PLAN_GRID.starts) == 4
    assert len(R.PLAN_GRID.windows["KRAKEN"]) == 49 and len(R.PLAN_GRID.windows["BINANCE"]) == 41
    assert R.expected_counts(R.PLAN_GRID) == {
        "stage1": 163 * 4 * 4 * 49,  # 127,792
        "stage2": 54 * 4 * 4 * (41 + 49 + 49),  # 120,096
        "stage3": 55 * 4 * 4 * 49,  # 43,120
        "total": 291_008,
        "dip": 204_768,
        "dca": 42_336,
        "lump": 42_336,
        "hold": 1_568,
    }
    assert 127_792 + 120_096 + 43_120 == 291_008 == 204_768 + 42_336 + 42_336 + 1_568
    assert R.FAST.ceilings == (0.10, 0.20) and R.FAST.starts == ("A", "D")
    assert R.FAST.settings == ((0.10, 0.05, 0.10, 1.00), (0.10, 0.10, 0.25, 0.50), (0.20, 0.20, 0.10, 0.25),
                               (0.30, 0.05, 0.25, 1.00))
    assert dict(R.FAST.windows) == {"KRAKEN": (0, 24, 48), "BINANCE": (8, 48)}
    # --fast: 4 settings x 2 ceilings x 2 starts = 16 units; stage 1 (3 x 4 + 1) x 4 x 3, stage 2 4 x 4 x (2 + 3 + 3),
    # stage 3 (4 + 1) x 4 x 3
    assert R.expected_counts(R.FAST) == {
        "stage1": 156, "stage2": 128, "stage3": 60, "total": 344, "dip": 224, "dca": 48, "lump": 48, "hold": 24
    }
    assert R.expected_counts(TINY)["total"] == 4 + 3 + 2
    assert [R.start_of(0.20, x) for x in "ABCD"] == [(0.0, 0.50), (0.0, 0.75), (0.18, 0.50), (0.18, 0.75)]
    assert R.SNAPSHOT_ID == "6914f1d7a5c206c8"
    assert R.BARS_SHA256 == "c67450287f71e0f647eaed7f78c6a54619026023ba1ae4f9c2c471236c2f4fb9"
    assert R.PANEL_HASHES == {
        "KRAKEN": "355aabe22c8a9a8173db6bd954cb7a8c43dd65b2211c04bfe21f509a4572ebc6",
        "BINANCE": "2c1a42572f08935523f6edf284edf3bd44d8d8f5bc2293a36693f3aeb6c57587",
    }
    assert R.ROWS == {"KRAKEN": 2190, "BINANCE": 1963} and R.LAST_CLOSE == pd.Timestamp("2023-01-01", tz="UTC")
    assert (R.CPU_MINUTES_MAX, R.BUDGET, R.BOOK_CHECK_EVERY, R.COMMIT_LIMIT_BYTES) == (240.0, 0.35, 9, 45_000_000)
    assert R.STAGE_POOLS[1] == (("KRAKEN", "1x", 5000.0, DS.TRIM),)
    assert R.STAGE_POOLS[3] == (("KRAKEN", "1x", 5000.0, DS.STOP),)
    assert [R.pool_name(s, c, w) for s, c, w, _ in R.STAGE_POOLS[2]] == ["BINANCE 1x 5000", "KRAKEN 2x 5000",
                                                                          "KRAKEN 1x 500"]
    assert list(DS.POOLS) == ["KRAKEN 1x 5000", "KRAKEN 2x 5000", "KRAKEN 1x 500", "BINANCE 1x 5000"]
    assert R.SECTION_13_HEADING == "## 13. Allowed range (`risk-officer`, 2026-12-09, candidate, set before any result)"
    for key in ("decision_reading", "fall_measure", "ceiling_fixes"):
        assert R.INTERPRETATIONS[f"dipsteady.{key}"] == DS.READINGS_PINNED[key]
    assert not set(R.FORBIDDEN_CSV) & set(R.CSV_COLUMNS)


SECTION_10_FILES = [  # section 10's config hash, lab/validation/*.py expanded, sorted
    "config/costs.yaml",
    "config/risk_levels.yaml",
    "config/splits.yaml",
    "lab/config.py",
    "lab/data/catalog.py",
    "lab/data/external.py",
    "lab/data/loaders.py",
    "lab/data/panel.py",
    "lab/runner/dipbuy.py",
    "lab/runner/dipsteady.py",
    "lab/runner/dollars.py",
    "lab/runner/holdmix.py",
    "lab/runner/interface.py",
    "lab/runner/portfolio.py",
    "lab/runner/protect.py",
    "lab/runner/reference.py",
    "lab/runner/steady.py",
    "lab/runner/trend.py",
    "lab/validation/__init__.py",
    "lab/validation/montecarlo.py",
    "lab/validation/splits.py",
    "lab/validation/stats.py",
    "pyproject.toml",
    "research/buy-the-dip-steady/PLAN.md",
    "research/buy-the-dip-steady/run.py",
    "uv.lock",
]


def test_the_hashed_files_and_the_config_hash_move_with_them(tmp_path, monkeypatch):
    assert R.frozen_paths() == SECTION_10_FILES
    assert sorted(p.name for p in CONFIG_DIR.glob("*.yaml")) == ["costs.yaml", "risk_levels.yaml", "splits.yaml"]
    cfg = copy_config(tmp_path / "a", budget_pct="TBD")
    base = R.config_hash(R.file_hashes(cfg))
    other = copy_config(tmp_path / "b", budget_pct="TBD")
    edit_steady_entry(other, "max_drawdown_budget_pct: TBD", "max_drawdown_budget_pct: 30")
    changed = R.file_hashes(other)
    assert [k for k, v in changed.items() if v != R.file_hashes(cfg)[k]] == ["config/risk_levels.yaml"]
    assert R.config_hash(changed) != base
    for name in ("costs.yaml", "splits.yaml"):  # the cost model and the splits every run reads
        edited = copy_config(tmp_path / f"edit-{name}", budget_pct="TBD")
        with (edited / name).open("a") as fh:
            fh.write("# a comment added\n")
        changed = R.file_hashes(edited)
        assert [k for k, v in changed.items() if v != R.file_hashes(cfg)[k]] == [f"config/{name}"]
        assert R.config_hash(changed) != base
    monkeypatch.setitem(R.INTERPRETATIONS, "stages", "another reading")
    assert R.config_hash(R.file_hashes(cfg)) != base


def test_the_out_dir_and_real_path_guards_by_hand(tmp_path):
    R.check_out_dir(tmp_path / "scratch")
    for bad in (R.DEFAULT_OUT, R.DEFAULT_OUT / "x", R.REPO / "scratch"):
        with pytest.raises(R.Refusal, match="never writes into"):
            R.check_out_dir(bad)
    R.check_real_paths(R.DEFAULT_OUT, None, R.DEFAULT_CATALOG)
    R.check_real_paths(R.DEFAULT_OUT, R.REPO / "config", R.DEFAULT_CATALOG)
    for out, cfg, cat, msg in (
        (tmp_path, None, R.DEFAULT_CATALOG, "--out-dir"),
        (R.DEFAULT_OUT, tmp_path, R.DEFAULT_CATALOG, "--config-dir"),
        (R.DEFAULT_OUT, None, tmp_path, "--catalog-dir"),
    ):
        with pytest.raises(R.Refusal, match=msg):
            R.check_real_paths(out, cfg, cat)


def test_jsonable_run_ids_the_sort_order_and_the_gzip_bytes():
    assert R.jsonable({1.5: (np.float64(math.nan), np.int64(3), pd.Timestamp("2020-01-01", tz="UTC"))}) == {
        "1.5": [None, 3, "2020-01-01T00:00:00+00:00"]
    }
    assert R.jsonable([np.array([1.0, math.inf]), pd.NaT, np.bool_(True)]) == [[1.0, None], None, True]
    assert R.run_id(1, "KRAKEN", "1x", 5000.0, DS.TRIM, 0.1, 7, "A", "dip", (0.1, 0.05, 0.1, 1.0)) == (
        "1:KRAKEN:1x:5000:trim:0.1:7:A:dip:0.1:0.05:0.1:1"
    )
    assert R.run_id(3, "KRAKEN", "1x", 500.0, DS.STOP, 0.25, 0, "D", "hold") == "3:KRAKEN:1x:500:stop:0.25:0:D:hold:-:-:-:-"
    frame = pd.DataFrame(
        {"stage": [1, 1, 1, 1], "source": ["KRAKEN"] * 4, "cost": ["1x"] * 4, "wallet": [5000.0] * 4,
         "reading": [DS.TRIM] * 4, "window": [0] * 4, "ceiling": [0.1] * 4, "start": ["A"] * 4,
         "Y": [0.2, 0.1, np.nan, 0.1], "Z": [0.1, 0.1, np.nan, 0.1], "X": [0.1] * 3 + [0.1], "M": [1.0] * 4,
         "kind": ["dip", "lump", "hold", "dip"]}
    )
    got = R.sort_rows(frame)
    assert got["kind"].tolist() == ["hold", "dip", "lump", "dip"] and got["Y"].tolist()[1:] == [0.1, 0.1, 0.2]
    text = "a,b\n1,2\n"
    packed = R.gzip_bytes(text)
    assert packed == R.gzip_bytes(text) and gzip.decompress(packed).decode() == text
    assert packed[4:8] == b"\x00\x00\x00\x00"  # mtime 0
    assert packed[3] & 0x08 == 0  # no file name


def test_the_synthetic_panels_have_the_plan_s_shape_and_pass_the_panel_checks():
    got = panels()
    assert {s: len(p) for s, p in got.items()} == R.ROWS
    for source, panel in got.items():
        R.check_panel(source, panel, synthetic=True)
    assert got["BINANCE"].index[0] == pd.Timestamp("2017-08-18", tz="UTC")


def test_check_panel_stops_a_close_after_the_train_window_whatever_the_loader_did():
    late = panels()["KRAKEN"].copy()
    late.index = late.index + pd.Timedelta(days=1)  # still 2190 rows, the last close 2023-01-02
    with pytest.raises(R.Stop, match="stop rule 3: KRAKEN: a close 2023-01-02"):
        R.check_panel("KRAKEN", late, synthetic=True)


def test_a_risk_levels_file_that_does_not_read_refuses_the_start(tmp_path, capsys):
    cfg = copy_config(tmp_path / "cfg")
    (cfg / "risk_levels.yaml").write_text("balanced:\n  coins: [BTC, ETH, USDC]\n")
    with pytest.raises(R.Refusal, match="does not read"):
        R.steady_limits(cfg, synthetic=True)
    assert R.main(dry(tmp_path / "dry", "--config-dir", str(cfg))) == 2
    assert not (tmp_path / "dry").exists()


def test_check_starts_refuses_a_start_the_limits_refuse():
    R.check_starts(R.PLAN_GRID, LIM)
    with pytest.raises(R.Refusal, match="check_targets"):
        R.check_starts(R.PLAN_GRID, {"min_cash": 0.20, "max_coin": 0.16})  # start D at 0.25: 0.23 x 0.75 BTC


def test_check_starts_judges_each_start_against_its_ceiling_s_cash_floor(monkeypatch):
    # a start share 0.24 at ceiling 0.25 leaves cash 0.76, inside Steady's 0.20 + h but under L_c + h = 0.77
    monkeypatch.setitem(DS.START_SHARES, 0.25, 0.24)
    with pytest.raises(R.Refusal, match="check_targets"):
        R.check_starts(R.PLAN_GRID, LIM)


# ------------------------------------------------------------------------------------- the timing


def test_the_timing_projects_the_plan_s_grid_by_hand():
    t = R.measure_throughput(LIM, None, 1)
    per = t["seconds_per_run"]
    assert t["runs"] == {"dip": 204_768, "dca": 42_336, "lump": 42_336, "hold": 1_568}
    assert t["mc_runs"] == 4 * 49 + 4
    grid = 204_768 * per["dip"] + 42_336 * per["dca"] + 42_336 * per["lump"] + 1_568 * per["hold"]
    mc = 200 * (per["dip"] + per["mc"])
    assert t["cpu_minutes"] == pytest.approx((grid + mc) / 60.0, rel=1e-12)
    assert t["wall_minutes_on_2_workers"] == pytest.approx(grid / 120.0 + mc / 60.0, rel=1e-12)
    assert t["busy_shape"]["orders"] >= 1  # the timing's run buys


def test_time_mode_writes_its_projection_to_a_scratch_folder_only(tmp_path, capsys):
    before = files(R.HERE)
    for args in (["--time", "--out-dir", str(R.HERE)], ["--time", "--out-dir", str(tmp_path), "--fast"],
                 ["--time", "--out-dir", str(tmp_path), "--synthetic", "1"]):
        assert R.main(args) == 2
    assert files(R.HERE) == before and not list(tmp_path.iterdir())
    assert R.main(["--time", "--out-dir", str(tmp_path)]) == 0
    t = read_json(tmp_path / "timing.json")
    size = t["bytes"]
    assert size["rows"] == 344 and size["plan_rows"] == 291_008 and size["limit_bytes"] == 45_000_000
    assert size["gz_bytes_per_row"] == pytest.approx(size["gz_bytes"] / 344, rel=1e-12)
    assert size["projected_gz_bytes"] == pytest.approx(size["gz_bytes"] / 344 * 291_008, rel=1e-12)
    assert size["committed"] == ("full" if size["projected_gz_bytes"] <= 45_000_000 else "decision pool only")
    out = capsys.readouterr().out
    assert f"A1 projection: {t['timing']['cpu_minutes']:.1f} CPU-minutes." in out
    assert [p.name for p in tmp_path.iterdir()] == ["timing.json"]


def test_a_timing_that_fails_refuses_the_start(tmp_path, monkeypatch, capsys, tiny):
    def broken(*args, **kwargs):
        raise RuntimeError("a broken engine")

    monkeypatch.setattr(R, "_hold_run", broken)
    assert R.main(dry(tmp_path / "dry")) == 2
    assert "the A1 timing failed: RuntimeError: a broken engine" in capsys.readouterr().err
    assert not (tmp_path / "dry").exists()


# ------------------------------------------------------------------------------------- start guards (dry runs)


def test_bad_flags_are_refused_before_anything_is_written(tmp_path, capsys):
    for args in (dry(tmp_path / "a", "--amendment", "0"), dry(tmp_path / "a", workers=0)):
        assert R.main(args) == 2
    assert not (tmp_path / "a").exists()


def test_a_dry_run_never_writes_into_the_study_folder_or_the_repo(tmp_path, capsys, tiny):
    watched = {p: files(p) for p in (R.DEFAULT_OUT, R.HERE)}
    existed = {p: p.exists() for p in watched}
    for out in (R.DEFAULT_OUT, R.DEFAULT_OUT / "dry", R.HERE / "dry", R.REPO / "scratch-dry"):
        assert R.main(dry(out)) == 2
        assert "never writes into" in capsys.readouterr().err
        assert R.main(dry(out, "--amendment", "1")) == 2
        assert "never writes into" in capsys.readouterr().err
    assert {p: p.exists() for p in watched} == existed and {p: files(p) for p in watched} == watched
    assert not (R.REPO / "scratch-dry").exists()


def test_a_dirty_tree_is_recorded_on_a_dry_run(tmp_path, monkeypatch, tiny, stub_timing):
    monkeypatch.setattr(R, "git_state", lambda repo=R.REPO: dict(DIRTY))
    assert R.main(dry(tmp_path / "dry")) == 0
    start = read_json(tmp_path / "dry" / "run0" / "start.json")
    assert start["git"]["dirty"] is True and start["plan_amendments"] is None


def test_git_state_counts_untracked_files_but_not_ignored_ones(tmp_path):
    import subprocess

    repo = tmp_path / "repo"
    repo.mkdir()
    for args in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
        subprocess.run(["git", *args], cwd=repo, check=True)
    (repo / ".gitignore").write_text("ignored.txt\n")
    (repo / "a.txt").write_text("a")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "c"], cwd=repo, check=True)
    assert R.git_state(repo)["dirty"] is False
    (repo / "ignored.txt").write_text("x")
    assert R.git_state(repo)["dirty"] is False
    (repo / "new").mkdir()
    (repo / "new" / "run.py").write_text("x")
    got = R.git_state(repo)
    assert got["dirty"] is True and got["changes"] == ["?? new/run.py"]
    (tmp_path / "plain").mkdir()
    with pytest.raises(RuntimeError, match="failed"):
        R.git_state(tmp_path / "plain")


@pytest.mark.parametrize(
    ("old", "new", "msg"),
    [
        ("min_cash_pct: 20", "min_cash_pct: 21", "min_cash 0.21"),
        ("max_coin_pct: 60", "max_coin_pct: 55", "max_coin 0.55"),
    ],
)
def test_steady_limits_other_than_the_plan_s_refuse_any_run(tmp_path, old, new, msg, capsys):
    cfg = copy_config(tmp_path / "cfg")
    edit_steady_entry(cfg, old, new)
    with pytest.raises(R.Refusal, match=f"stop rule 8: .*{msg}"):
        R.steady_limits(cfg, synthetic=True)
    assert R.main(dry(tmp_path / "dry", "--config-dir", str(cfg))) == 2
    assert "stop rule 8" in capsys.readouterr().err and not (tmp_path / "dry").exists()


@pytest.mark.parametrize(("budget", "read"), [(30, 0.30), ("TBD", None), (35, 0.35)])
def test_the_budget_refuses_a_real_run_other_than_35_and_a_dry_run_records_it(tmp_path, budget, read):
    cfg = copy_config(tmp_path / "cfg", budget_pct=budget)
    assert R.steady_limits(cfg, synthetic=True)["max_drawdown_budget"] == read
    if read == 0.35:
        assert R.steady_limits(cfg, synthetic=False)["max_drawdown_budget"] == 0.35
    else:
        with pytest.raises(R.Refusal, match="stop rule 8: the steady budget as read"):
            R.steady_limits(cfg, synthetic=False)


def test_a_dry_run_with_the_budget_tbd_records_its_decisions_as_missing(tmp_path, tiny, stub_timing):
    cfg = copy_config(tmp_path / "cfg", budget_pct="TBD")
    assert R.main(dry(tmp_path / "dry", "--config-dir", str(cfg))) == 0
    d = read_json(tmp_path / "dry" / "run0" / "decision.json")
    assert d["budget"] is None and d["status"].startswith("MISSING") and d["decided"] is None
    assert d["headline"] is None and d["described"] is None and d["monte_carlo"] is None
    assert read_json(tmp_path / "dry" / "run0" / "start.json")["budget"] is None


def test_a_projection_above_240_cpu_minutes_is_recorded_on_a_dry_run(tmp_path, monkeypatch, tiny):
    monkeypatch.setattr(R, "measure_throughput", lambda limits, config_dir, reps: {**TINY_TIMING, "cpu_minutes": 1e6})
    assert R.main(dry(tmp_path / "dry")) == 0
    assert read_json(tmp_path / "dry" / "run0" / "start.json")["timing"]["cpu_minutes"] == 1e6


def test_the_start_record_and_the_runlog_line_exist_before_any_bar_is_read(tmp_path, monkeypatch, tiny, stub_timing):
    out = tmp_path / "dry"
    seen = {}

    def planted(source, **kwargs):
        seen["start"] = read_json(out / "run0" / "start.json")
        seen["runlog"] = runlog(out / "tracked" / "RUNLOG.jsonl")
        raise R.Stop("2", "planted before any bar")

    monkeypatch.setattr(R, "load_study_panel", planted)
    assert R.main(dry(out)) == 3
    start = seen["start"]
    assert "panels" not in start and "year_returns" not in start
    assert start["readings_pinned"] == roundtrip(DS.READINGS_PINNED)
    assert start["grid"]["counts"]["total"] == 9 and start["grid"]["name"] == "test-tiny"
    assert start["risk_limits"]["min_cash"] == 0.20 and start["data"] == "synthetic" and start["fast"] is True
    assert start["config_hash"] == R.config_hash(R.file_hashes(None)) and start["label"] == R.LABEL
    assert [e.get("event") for e in seen["runlog"]] == [None]
    assert seen["runlog"][0]["fast"] is True and seen["runlog"][0]["run"] == 0
    assert read_json(out / "run0" / "summary.json")["stop"]["rule"] == "2"


def test_the_yearly_returns_are_recorded_before_any_backtest_and_the_loader_asks_for_train_bars_only(
    tmp_path, monkeypatch, tiny, stub_timing
):
    asked = []

    def recording(seed):
        inner = ORIGINAL_LOADER(seed)

        def loader(instrument, interval, start=None, end=None, catalog_dir=None):
            asked.append(end)
            bars = inner(instrument, interval, start=start, end=end, catalog_dir=catalog_dir)
            asked.append(bars.index.max())
            return bars

        return loader

    out = tmp_path / "dry"

    def planted(ctx, stage, workers, on_result=None):
        seen = read_json(out / "run0" / "start.json")
        assert set(seen["year_returns"]) == {str(y) for y in range(2017, 2023)} and "panels" in seen
        raise R.Stop("5", "planted before any block")

    monkeypatch.setattr(R, "synthetic_bar_loader", recording)
    monkeypatch.setattr(R, "run_blocks", planted)
    assert R.main(dry(out)) == 3
    assert asked and all(pd.Timestamp(x) <= R.LAST_CLOSE for x in asked)


# ------------------------------------------------------------------------------------- data stops


def _leaky(close: str):
    def factory(seed):
        inner = ORIGINAL_LOADER(seed)

        def loader(instrument, interval, start=None, end=None, catalog_dir=None):
            bars = inner(instrument, interval, start=start, end=end, catalog_dir=catalog_dir)
            extra = bars.iloc[[-1]].copy()
            stamp = pd.Timestamp(close)
            extra.index = pd.DatetimeIndex([stamp], name="ts").as_unit("us")
            if stamp.tzinfo is None:
                bars = bars.tz_localize(None)
            got = pd.concat([bars, extra])
            got.attrs = bars.attrs
            return got

        return loader

    return factory


@pytest.mark.parametrize("close", ["2023-01-02T00:00:00+00:00", "2024-07-02T00:00:00+00:00", "2023-01-02"])
def test_a_close_after_the_train_window_stops_the_run_before_any_backtest(tmp_path, monkeypatch, close, stub_timing):
    monkeypatch.setattr(R, "synthetic_bar_loader", _leaky(close))
    monkeypatch.setattr(R, "_block", lambda *a: pytest.fail("a backtest ran"))
    out = tmp_path / "dry"
    assert R.main(dry(out)) == 3
    summary = read_json(out / "run0" / "summary.json")
    assert summary["stop"]["rule"] == "3" and "report the incident" in summary["status"]
    assert [e.get("event") for e in runlog(out / "tracked" / "RUNLOG.jsonl")] == [None, "stop rule 3"]
    assert "panels" not in read_json(out / "run0" / "start.json")
    assert not (out / "run0" / "runs.parquet").exists() and not (out / "tracked" / "decision.json").exists()


def _reshaped(change):
    def factory(seed):
        inner = ORIGINAL_LOADER(seed)

        def loader(instrument, interval, start=None, end=None, catalog_dir=None):
            bars = inner(instrument, interval, start=start, end=end, catalog_dir=catalog_dir)
            got = change(instrument, bars)
            got.attrs = bars.attrs
            return got

        return loader

    return factory


def test_a_wrong_row_count_or_a_window_close_missing_stops_the_run(tmp_path, monkeypatch, stub_timing):
    monkeypatch.setattr(R, "_block", lambda *a: pytest.fail("a backtest ran"))
    monkeypatch.setattr(R, "synthetic_bar_loader", _reshaped(lambda inst, b: b.iloc[1:] if "KRAKEN" in inst else b))
    assert R.main(dry(tmp_path / "a")) == 3
    summary = read_json(tmp_path / "a" / "run0" / "summary.json")
    assert summary["stop"]["rule"] == "2" and "KRAKEN: 2189 rows, expected 2190" in summary["status"]
    assert read_json(tmp_path / "a" / "run0" / "start.json")["panels"]["KRAKEN"]["rows"] == 2189  # recorded first
    gone, extra = pd.Timestamp("2017-09-10", tz="UTC"), pd.Timestamp("2017-08-17", tz="UTC")

    def swap(inst, bars):  # a Binance close missing inside window 8 with an extra bar before it: still 1963 rows
        if "BINANCE" not in inst:
            return bars
        row = bars.iloc[[0]].copy()
        row.index = pd.DatetimeIndex([extra], name="ts").as_unit("us")
        return pd.concat([row, bars.drop(gone)])

    monkeypatch.setattr(R, "synthetic_bar_loader", _reshaped(swap))
    assert R.main(dry(tmp_path / "b")) == 3
    summary = read_json(tmp_path / "b" / "run0" / "summary.json")
    assert summary["stop"]["rule"] == "2" and "BINANCE window 8" in summary["status"]


def test_a_binance_panel_with_an_extra_row_stops_the_run(tmp_path, monkeypatch, stub_timing):
    """Section 3's 1963 Binance rows: an extra close before 2017-08-18 leaves every window whole, so only Binance's
    own row count can stop it (#74's case)."""
    monkeypatch.setattr(R, "_block", lambda *a: pytest.fail("a backtest ran"))

    def extra(inst, bars):
        if "BINANCE" not in inst:
            return bars
        row = bars.iloc[[0]].copy()
        row.index = pd.DatetimeIndex([pd.Timestamp("2017-08-17", tz="UTC")], name="ts").as_unit("us")
        return pd.concat([row, bars])

    monkeypatch.setattr(R, "synthetic_bar_loader", _reshaped(extra))
    assert R.main(dry(tmp_path / "a")) == 3
    summary = read_json(tmp_path / "a" / "run0" / "summary.json")
    assert summary["stop"]["rule"] == "2" and "BINANCE: 1964 rows, expected 1963" in summary["status"]


def test_load_panel_refusing_the_bars_is_stop_rule_2(tmp_path, monkeypatch, stub_timing):
    monkeypatch.setattr(R, "synthetic_bar_loader", _reshaped(lambda inst, bars: bars.iloc[::-1]))
    assert R.main(dry(tmp_path / "dry")) == 3
    summary = read_json(tmp_path / "dry" / "run0" / "summary.json")
    assert summary["stop"]["rule"] == "2" and "load_panel refused" in summary["status"]


# ------------------------------------------------------------------------------------- consistency stops


def _stopped(out: Path, *, stage_tables: bool = False) -> dict:
    """A stop rule 5: recorded, nothing reported, and every block that returned in run0/blocks/."""
    summary = read_json(out / "run0" / "summary.json")
    assert summary["stop"]["rule"] == "5", summary["status"]
    assert not (out / "tracked" / "decision.json").exists() and not (out / "run0" / "decision.json").exists()
    assert not (out / "tracked" / "runs.csv.gz").exists()
    assert (out / "run0" / "runs.parquet").exists() is stage_tables
    folder = out / "run0" / "blocks"
    blocks = sorted(folder.glob("*.runs.parquet")) if folder.is_dir() else []
    assert len(blocks) == sum(s.get("blocks_logged", 0) for s in summary.get("grid", {}).values())
    assert [e.get("event") for e in runlog(out / "tracked" / "RUNLOG.jsonl")] == [None, "stop rule 5"]
    return summary


def _raising(message):
    def raising(*args, **kwargs):
        raise DS.ConsistencyError(message)

    return raising


@pytest.mark.parametrize(
    ("module", "target"),
    [
        (DS, "check_run"),
        (DB, "check_order_targets"),
        (DB, "check_values"),
        (DB, "check_events"),
        (DB, "check_twin"),
        (DL, "check_dollars"),
        (DL, "check_book"),
    ],
)
def test_each_run_check_stops_the_run(tmp_path, monkeypatch, tiny, stub_timing, module, target):
    monkeypatch.setattr(module, target, _raising(f"a broken {target}"))
    out = tmp_path / "dry"
    assert R.main(dry(out)) == 3
    assert f"a broken {target}" in _stopped(out)["status"]


def test_the_checks_run_on_every_run_and_the_book_on_every_9th_run_of_a_block(decided):
    runs = decided["runs"]
    assert decided["calls"]["dollars"] == len(runs) == 344  # every run (the timing is stubbed)
    blocks = runs.groupby(["stage", "pool", "reading", "window"]).size()
    assert len(decided["calls"]["book"]) == sum(math.ceil(n / 9) for n in blocks) == 3 * 6 + 8 * 2 + 3 * 3
    # which runs: the 1st, 10th, 19th, ... run of each block, in the order a block runs them (the logged order)
    costs = _costs(decided["cfg"])
    want = []
    for _, block in runs.groupby(["stage", "pool", "reading", "window"], sort=False):
        for _, row in block.iloc[::9].iterrows():
            setting = tuple(float(row[k]) for k in KEYS) if row["kind"] == "dip" else None  # a twin has none
            want.append((row["first_close"].isoformat(), float(row["wallet"]),
                         float(costs[(row["cost"], row["wallet"])].gas_usd_per_trade), row["reading"],
                         DS.CASH_FLOORS[row["ceiling"]], row["kind"], (row["s0"], row["f"]), setting))
    assert sorted(decided["calls"]["book"], key=repr) == sorted(want, key=repr)  # blocks run in task order


def test_every_run_gets_its_ceiling_s_cash_floor_and_its_reading_s_fix_floor_as_read(decided):
    """READINGS_PINNED['fix_floor'] and ['targets_check'] at the run level (#102): every run is handed Steady's limits
    as read from the run's config copy, its ceiling's cash floor L_c and its reading. In trim the fix floor is L_c; in
    stop buying only it is Steady's min cash as read (0.20, which stop rule 8 requires), never another floor. The
    decided run's stop-buying-only runs send no fix, so a fix floor passed wrong there moves no logged number; this
    records it from every run's own check. test_dipsteady.py holds a stop-buying-only fix judged at 0.20."""
    limits = risk_limits("steady", decided["cfg"])
    assert (limits["min_cash"], limits["max_coin"]) == (0.20, 0.60)
    got, runs = decided["calls"]["ceilings"], decided["runs"]
    assert len(got) == len(runs) == 344  # one check_run per run (the timing is stubbed)
    want = sorted(((r, DS.CASH_FLOORS[c]) for r, c in zip(runs["reading"], runs["ceiling"], strict=True)), key=repr)
    assert sorted(((g["reading"], g["cash_floor"]) for g in got), key=repr) == want
    assert {g["reading"] for g in got} == {DS.TRIM, DS.STOP}
    for g in got:
        assert (g["min_cash"], g["max_coin"]) == (limits["min_cash"], limits["max_coin"])
        assert g["min_usd"] == DS.MIN_SWAP_USD
        assert g["fix_floor"] == (g["cash_floor"] if g["reading"] == DS.TRIM else limits["min_cash"])


def test_events_that_move_across_ceilings_starts_or_costs_stop_the_run(tmp_path, monkeypatch, stub_timing):
    real = DS.events_hash
    monkeypatch.setattr(DS, "events_hash", lambda res: real(res) + str(res.attrs["start"][0]))
    out = tmp_path / "dry"
    assert R.main(dry(out)) == 3
    assert "triggers, crossings or re-arms that differ" in _stopped(out, stage_tables=True)["status"]


def test_an_all_cash_hold_that_trades_or_differs_across_ceilings_stops_the_run(tmp_path, monkeypatch, stub_timing):
    real = R.path_digest
    monkeypatch.setattr(R, "path_digest", lambda res: real(res) + str(res.attrs["ceiling"]["cash_floor"]))
    out = tmp_path / "a"
    assert R.main(dry(out)) == 3
    assert "the all-cash hold differs from ceiling 0.1's" in _stopped(out)["status"]
    real_hold = R._hold_run

    def trading(*args, **kwargs):
        res, measures = real_hold(*args, **kwargs)
        res.attrs["orders"] = np.array([3], dtype=np.int64)
        return res, measures

    monkeypatch.setattr(R, "path_digest", real)
    monkeypatch.setattr(R, "_hold_run", trading)
    monkeypatch.setattr(R, "measure_throughput", lambda limits, config_dir, reps: dict(TINY_TIMING))
    out = tmp_path / "b"
    assert R.main(dry(out)) == 3
    assert "an all-cash hold traded" in _stopped(out)["status"]


def test_a_lost_run_or_a_duplicated_run_id_stops_the_run_at_its_stage_s_count(tmp_path, monkeypatch, tiny, stub_timing):
    real = R._block

    def losing(stage, *rest):
        got = real(stage, *rest)
        if stage == 2:
            got["runs"] = got["runs"].iloc[:0]
        return got

    monkeypatch.setattr(R, "_block", losing)
    out = tmp_path / "a"
    assert R.main(dry(out)) == 3
    summary = _stopped(out, stage_tables=True)
    assert "stage 2 logged 0 runs, expected 3" in summary["status"]

    def losing_stage_1(stage, *rest):
        got = real(stage, *rest)
        if stage == 1:
            got["runs"] = got["runs"].iloc[1:]
        return got

    monkeypatch.setattr(R, "_block", losing_stage_1)
    out = tmp_path / "b"
    assert R.main(dry(out)) == 3
    summary = _stopped(out, stage_tables=True)
    assert "stage 1 logged 3 runs, expected 4" in summary["status"] and "stage2" not in summary["grid"]

    def twice(stage, *rest):
        got = real(stage, *rest)
        if stage == 3:
            got["runs"].loc[1, "run_id"] = got["runs"].loc[0, "run_id"]
        return got

    monkeypatch.setattr(R, "_block", twice)
    out = tmp_path / "c"
    assert R.main(dry(out)) == 3
    assert "two runs share a run id" in _stopped(out, stage_tables=True)["status"]

    def one_more(stage, *rest):  # a run the plan does not count, with its own run id and window
        got = real(stage, *rest)
        if stage == 1:
            extra = got["runs"].iloc[[0]].copy()
            extra["run_id"] = extra["run_id"] + ":extra"
            extra["window"] = 99
            got["runs"] = pd.concat([got["runs"], extra], ignore_index=True)
        return got

    monkeypatch.setattr(R, "_block", one_more)
    out = tmp_path / "d"
    assert R.main(dry(out)) == 3
    summary = _stopped(out, stage_tables=True)
    assert "stage 1 logged 5 runs, expected 4" in summary["status"] and "stage2" not in summary["grid"]


def test_a_hashed_file_that_changes_during_the_run_stops_it(tmp_path, monkeypatch, tiny, stub_timing):
    real = R.file_hashes
    calls = {"n": 0}

    def changing(config_dir=None):
        calls["n"] += 1
        got = real(config_dir)
        if calls["n"] > 1:
            got["lab/runner/dipsteady.py"] = "0" * 64
        return got

    monkeypatch.setattr(R, "file_hashes", changing)
    out = tmp_path / "dry"
    assert R.main(dry(out)) == 3
    assert "a hashed file changed during the run" in _stopped(out, stage_tables=True)["status"]


@pytest.mark.parametrize("name", ["costs.yaml", "splits.yaml"])
def test_a_cost_or_split_file_that_changes_during_the_run_stops_it(tmp_path, monkeypatch, tiny, stub_timing, name):
    cfg = copy_config(tmp_path / "cfg")
    real = R.file_hashes
    calls = {"n": 0}

    def editing(config_dir=None):
        calls["n"] += 1
        if calls["n"] == 2:  # the check at the end: the run's own config copy changed meanwhile
            with (cfg / name).open("a") as fh:
                fh.write("# edited during the run\n")
        return real(config_dir)

    monkeypatch.setattr(R, "file_hashes", editing)
    out = tmp_path / "dry"
    assert R.main(dry(out, "--config-dir", str(cfg))) == 3
    assert calls["n"] == 2
    assert "a hashed file changed during the run" in _stopped(out, stage_tables=True)["status"]


def test_a_monte_carlo_rerun_that_does_not_reproduce_its_run_stops_it(tmp_path, monkeypatch, tiny, stub_timing):
    real = R.rerun_dip

    def drifting(ctx, row):
        res = real(ctx, row)
        res["ret"] = res["ret"] * 1.01  # every return moves, so the fall does
        return res

    monkeypatch.setattr(R, "rerun_dip", drifting)
    out = tmp_path / "dry"
    assert R.main(dry(out)) == 3
    assert "rerun from scratch gives F" in _stopped(out, stage_tables=True)["status"]


def test_a_failed_run_is_logged_the_grid_goes_on_and_its_ceiling_is_missing(tmp_path, monkeypatch, stub_timing):
    cfg = copy_config(tmp_path / "cfg", budget_pct=35)
    one_x = Costs.from_yaml(cfg / "costs.yaml", capital_usd=5000.0)
    real = DS.run_dip
    bad = ((0.20, 0.20, 0.10, 0.25), (0.18, 0.75), 0.20, DS.TRIM, pd.Timestamp("2019-01-02", tz="UTC"))

    def failing(setting, start, c, reading, bars, costs, signal, limits, *a, **k):
        if (tuple(setting), tuple(start), c, reading, bars.index[0]) == bad and costs == one_x:
            raise RuntimeError("a planted failure")
        return real(setting, start, c, reading, bars, costs, signal, limits, *a, **k)

    monkeypatch.setattr(DS, "run_dip", failing)
    out = tmp_path / "dry"
    assert R.main(dry(out, "--config-dir", str(cfg))) == 0
    runs = pd.read_parquet(out / "run0" / "runs.parquet")
    assert len(runs) == 344
    failed = runs[runs["status"] != DS.OK]
    assert failed["kind"].tolist() == ["dip", "dca", "lump"] and set(failed["stage"]) == {1}
    assert failed["error"].tolist()[0] == "RuntimeError: a planted failure"
    assert failed["F"].isna().all() and failed["orders"].isna().all() and failed["held_legs"].isna().all()
    fails = pd.read_parquet(out / "run0" / "failures.parquet")
    assert len(fails) == 3 and "a planted failure" in fails["traceback"].iloc[0]
    d = read_json(out / "run0" / "decision.json")
    head = d["decided"]["D1"]
    assert head["ceilings"]["0.2"]["outcome"] == DS.MISSING
    assert head["ceilings"]["0.2"]["pools"]["KRAKEN 1x 5000"] == DS.MISSING
    assert head["range"] == [0.1] and head["cut_by_missing"] == 0.2
    assert "cut by MISSING at 0.2" in d["headline"]["ceiling_label"]
    assert d["failed_runs"] == 3
    summary = pd.read_csv(out / "run0" / "summary.csv")
    row = summary[(summary["pool"] == "KRAKEN 1x 5000") & (summary["reading"] == DS.TRIM) & (summary["ceiling"] == 0.2)
                  & (summary["Y"] == 0.2) & (summary["start"] == "D")]
    assert row["failed"].tolist() == [1] and row["W"].isna().all()


def test_a_failed_hold_or_twin_run_is_logged_and_its_dip_run_carries_no_comparison(
    tmp_path, monkeypatch, tiny, stub_timing
):
    real_hold, real_twin = DS.run_hold, DS.run_twin

    def no_stop_hold(start, c, reading, *args, **kwargs):
        if reading == DS.STOP:
            raise RuntimeError("a planted hold failure")
        return real_hold(start, c, reading, *args, **kwargs)

    def no_dca(kind, *args, **kwargs):
        if kind == "dca":
            raise RuntimeError("a planted twin failure")
        return real_twin(kind, *args, **kwargs)

    monkeypatch.setattr(DS, "run_hold", no_stop_hold)
    monkeypatch.setattr(DS, "run_twin", no_dca)
    out = tmp_path / "dry"
    assert R.main(dry(out)) == 0
    runs = pd.read_parquet(out / "run0" / "runs.parquet").set_index("run_id")
    assert runs.loc["3:KRAKEN:1x:5000:stop:0.1:0:A:hold:-:-:-:-", "error"] == "RuntimeError: a planted hold failure"
    assert runs.loc["1:KRAKEN:1x:5000:trim:0.1:0:A:dca:0.1:0.05:0.1:1", "status"] == "failed"
    assert runs.loc["1:KRAKEN:1x:5000:trim:0.1:0:A:lump:0.1:0.05:0.1:1", "status"] == DS.OK
    for rid in ("1:KRAKEN:1x:5000:trim:0.1:0:A:dip:0.1:0.05:0.1:1", "3:KRAKEN:1x:5000:stop:0.1:0:A:dip:0.1:0.05:0.1:1"):
        assert runs.loc[rid, "status"] == DS.OK and runs.loc[rid, ["T_dca", "T_lump", "T_hold", "G"]].isna().all()
    assert len(pd.read_parquet(out / "run0" / "failures.parquet")) == 2


NEVER = R.Grid(
    ceilings=(0.10,),
    settings=((0.99, 0.05, 0.10, 1.00),),
    starts=("A", "D"),
    windows={"KRAKEN": (0,), "BINANCE": (48,)},
    name="test-never",
)


def test_a_dip_run_with_no_order_has_its_twins_checked_against_hold(tmp_path, monkeypatch, stub_timing):
    """Section 10: a dip run whose ladder ordered nothing has twins equal to hold bit for bit. run.py checks it only
    by handing the window's and start's hold run to check_twin, and every dip run of the --fast grid orders something,
    so this grid never triggers (a fall of 99%; #74's case)."""
    monkeypatch.setattr(R, "FAST", NEVER)
    calls, real = [], DB.check_twin

    def spy(twin, total, hold=None):
        calls.append((twin.attrs["kind"], total, hold))
        return real(twin, total, hold)

    monkeypatch.setattr(DB, "check_twin", spy)
    assert R.main(dry(tmp_path / "a")) == 0
    assert len(calls) == 2 * 2  # dca and lump at 2 starts: stage 1 only (Kraken 1x 5000, one window, one ceiling)
    for kind, total, hold in calls:
        assert total == 0.0 and hold is not None and hold.attrs["kind"] == "hold", kind
    runs = pd.read_parquet(tmp_path / "a" / "run0" / "runs.parquet")
    assert (runs[runs["kind"] == "dip"]["ordered_usd"] == 0.0).all() and (runs["status"] == DS.OK).all()
    for _, g in runs[runs["stage"] == 1].groupby("start"):
        (hold,) = g[g["kind"] == "hold"]["orders_hash"]
        assert sorted(g[g["kind"].isin(["dca", "lump"])]["orders_hash"]) == [hold, hold]
    # a hold result one ulp off its twins in its last return stops the run (stop rule 5)
    real_hold = R._hold_run

    def nudged(*args, **kwargs):
        res, measures = real_hold(*args, **kwargs)
        ret = res["ret"].to_numpy(dtype=float).copy()
        ret[-1] = float(np.nextafter(ret[-1], 1.0))
        res["ret"] = ret
        return res, measures

    monkeypatch.setattr(R, "_hold_run", nudged)
    monkeypatch.setattr(DB, "check_twin", real)
    out = tmp_path / "b"
    assert R.main(dry(out)) == 3
    assert "a twin of a run with no order differs from hold in ret" in _stopped(out)["status"]


def test_a_grid_that_cannot_be_decided_records_why(tmp_path, monkeypatch, stub_timing):
    monkeypatch.setattr(R, "FAST", R.Grid(ceilings=(0.10,), settings=TINY.settings, starts=("A",),
                                          windows={"KRAKEN": (0,), "BINANCE": ()}, name="no-binance"))
    out = tmp_path / "dry"
    assert R.main(dry(out)) == 0
    d = read_json(out / "run0" / "decision.json")
    assert d["status"] == "not decidable (the grid in use)" and d["decidable"] is False and d["decided"] is None
    assert d["counts"]["expected"]["total"] == 4 + 2 + 2
    summary = pd.read_csv(out / "run0" / "summary.csv")
    assert "BINANCE 1x 5000" not in set(summary["pool"]) and len(summary) == 4


def test_a_stop_in_a_later_block_keeps_the_blocks_that_returned(tmp_path, monkeypatch, tiny, stub_timing):
    real = R._block

    def stopping(stage, source, *rest):
        if stage == 2 and source == "BINANCE":
            raise R.Stop("5", "a planted stop")
        return real(stage, source, *rest)

    monkeypatch.setattr(R, "_block", stopping)
    for workers in (1, 2):
        out = tmp_path / f"w{workers}"
        assert R.main(dry(out, workers=workers)) == 3
        summary = _stopped(out, stage_tables=True)
        assert "a planted stop" in summary["status"] and summary["grid"]["stage1"]["blocks_logged"] == 1
        kept = pd.read_parquet(out / "run0" / "blocks" / "s1-KRAKEN-1x-5000-trim-00.runs.parquet")
        assert len(kept) == 4 and len(pd.read_parquet(out / "run0" / "runs.parquet")) == 4


def test_a_crash_is_recorded_and_raised_with_every_table_kept(tmp_path, monkeypatch, tiny, stub_timing):
    def crashing(*args, **kwargs):
        raise RuntimeError("a planted crash")

    monkeypatch.setattr(R, "decide", crashing)
    out = tmp_path / "dry"
    with pytest.raises(RuntimeError, match="a planted crash"):
        R.main(dry(out))
    summary = read_json(out / "run0" / "summary.json")
    assert summary["status"].startswith("crashed: RuntimeError") and "a planted crash" in summary["traceback"]
    assert [e.get("event") for e in runlog(out / "tracked" / "RUNLOG.jsonl")] == [None, "crashed"]
    assert len(pd.read_parquet(out / "run0" / "runs.parquet")) == 9
    assert len(list((out / "run0" / "blocks").glob("*.runs.parquet"))) == 5
    assert not (out / "tracked" / "decision.json").exists()


def test_the_committed_table_above_45_mb_is_the_decision_pool_only(tmp_path, monkeypatch, tiny, stub_timing):
    monkeypatch.setattr(R, "COMMIT_LIMIT_BYTES", 100)
    out = tmp_path / "dry"
    assert R.main(dry(out)) == 0
    full = (out / "run0" / "runs.csv.gz").read_bytes()
    part = (out / "tracked" / "runs.csv.gz").read_bytes()
    record = read_json(out / "run0" / "decision.json")["committed_table"]
    assert record["choice"] == "decision pool only" and record["rows"] == 4 and record["full_rows"] == 9
    assert record["full_sha256"] == hashlib.sha256(full).hexdigest() and record["full_bytes"] == len(full)
    table = pd.read_csv(io.BytesIO(gzip.decompress(part)))
    assert set(table["stage"]) == {1} and len(table) == 4
    assert len(pd.read_csv(io.BytesIO(gzip.decompress(full)))) == 9
    # the boundary: a full table of exactly the limit's bytes is kept whole, one byte over is cut to stage 1
    runs = pd.read_parquet(out / "run0" / "runs.parquet")
    size = len(R.committed_table(runs)["full"])
    monkeypatch.setattr(R, "COMMIT_LIMIT_BYTES", size)
    assert R.committed_table(runs)["record"]["choice"] == "full"
    monkeypatch.setattr(R, "COMMIT_LIMIT_BYTES", size - 1)
    cut = R.committed_table(runs)["record"]
    assert (cut["choice"], cut["rows"], cut["full_bytes"]) == ("decision pool only", 4, size)


# ------------------------------------------------------------------------------------- amendment runs (dry)


def _ending(out: Path, k: int, event: str) -> None:
    R.append_runlog(out / "tracked" / "RUNLOG.jsonl", {"utc": "x", "script": R.SCRIPT, "run": k, "data": "synthetic",
                                                       "event": event})


def _cut_runlog(out: Path, keep) -> None:
    path = out / "tracked" / "RUNLOG.jsonl"
    lines = [e for e in runlog(path) if keep(e)]
    path.write_text("".join(json.dumps(e, sort_keys=True) + "\n" for e in lines))


def test_the_amendment_rules_and_run_0_s_copies(tmp_path, monkeypatch, capsys, tiny, stub_timing):
    out = tmp_path / "dry"
    assert R.main(dry(out, "--amendment", "1")) == 2  # no run 0
    assert R.main(dry(out)) == 0
    copies = {n: (out / "tracked" / n).read_bytes() for n in R.TRACKED_FILES}
    capsys.readouterr()
    for args, msg in (
        (dry(out), "already holds a run folder"),
        (dry(out, "--amendment", "3"), "numbered 1..2"),
        (dry(out, "--amendment", "1", fast=False), "this one is synthetic (fast False)"),
    ):
        assert R.main(args) == 2
        assert msg in capsys.readouterr().err
    assert R.main(dry(out, "--amendment", "1", seed=SEED + 1)) == 0
    assert {n: (out / "tracked" / n).read_bytes() for n in R.TRACKED_FILES} == copies  # run 0's untouched
    assert sorted(p.name for p in (out / "tracked" / "run1").iterdir()) == sorted(R.TRACKED_FILES)
    start = read_json(out / "run1" / "start.json")
    assert start["earlier_runs"][0]["read_from"] == "start.json" and start["earlier_runs"][0]["event"] == "complete"
    assert start["tracked_copies_dir"] == str(out / "tracked" / "run1")
    assert R.main(dry(out, "--amendment", "1")) == 2
    assert "exists" in capsys.readouterr().err


def test_an_amendment_run_reads_an_ended_run_0_from_the_runlog_when_its_folder_is_gone(
    tmp_path, monkeypatch, capsys, tiny, stub_timing
):
    out = tmp_path / "dry"
    assert R.main(dry(out)) == 0
    shutil.rmtree(out / "run0")
    assert R.main(dry(out, "--amendment", "1")) == 0
    got = read_json(out / "run1" / "start.json")["earlier_runs"][0]
    assert got["read_from"] == "RUNLOG" and got["event"] == "complete" and got["runlog"]["start"]["fast"] is True
    # a stopped run 0 (no copies needed) is read alike; a run with no ending line is refused with or without start.json
    for case, keep_start in (("stop rule 5", False), ("none", False), ("none", True), ("two", False),
                             ("bare", False)):
        out = tmp_path / f"{case}-{keep_start}"
        assert R.main(dry(out)) == 0
        _cut_runlog(out, lambda e: "event" not in e)
        if case == "stop rule 5":
            _ending(out, 0, "stop rule 5")
            for name in R.TRACKED_FILES:
                (out / "tracked" / name).unlink()
        if case == "two":
            _ending(out, 0, "complete")
            _ending(out, 0, "crashed")
        if case == "bare":  # an event that is not an ending ('stop rule' with no number)
            _ending(out, 0, "stop rule")
        if not keep_start:
            shutil.rmtree(out / "run0")
        capsys.readouterr()
        expect = 0 if case == "stop rule 5" else 2
        assert R.main(dry(out, "--amendment", "1")) == expect, case
        if expect == 2:
            assert "no single start line and ending line" in capsys.readouterr().err
    # a complete run whose tracked copies are gone, and a start record that disagrees with its RUNLOG start line
    out = tmp_path / "unreadable"
    assert R.main(dry(out)) == 0
    (out / "run0" / "start.json").write_text("{")
    capsys.readouterr()
    assert R.main(dry(out, "--amendment", "1")) == 2
    assert "cannot read run 0's start record" in capsys.readouterr().err
    out = tmp_path / "copies"
    assert R.main(dry(out)) == 0
    (out / "tracked" / "summary.csv").unlink()
    capsys.readouterr()
    assert R.main(dry(out, "--amendment", "1")) == 2
    assert "its tracked summary.csv is not in" in capsys.readouterr().err
    out = tmp_path / "disagree"
    assert R.main(dry(out)) == 0
    path = out / "tracked" / "RUNLOG.jsonl"
    path.write_text(path.read_text().replace('"fast": true', '"fast": false'))
    assert R.main(dry(out, "--amendment", "1")) == 2
    assert "the two records disagree" in capsys.readouterr().err


def test_an_earlier_run_s_tracked_copies_that_change_during_the_run_stop_it(tmp_path, monkeypatch, tiny, stub_timing):
    out = tmp_path / "dry"
    assert R.main(dry(out)) == 0
    real = R.study

    def touching(args, g, start, run_dir, summary):
        got = real(args, g, start, run_dir, summary)
        (out / "tracked" / "decision.json").write_text("{}\n")
        return got

    monkeypatch.setattr(R, "study", touching)
    assert R.main(dry(out, "--amendment", "1")) == 3
    assert "run 0's tracked copies changed during the run" in read_json(out / "run1" / "summary.json")["status"]


# ------------------------------------------------------------------------------------- real runs on stand-ins


@pytest.fixture
def real_env(monkeypatch, tmp_path):
    """Stand-ins for results/buy-the-dip-steady, data/catalog, this study's folder (RUNLOG, copies), PLAN.md, the
    git state, the Steady values (a config copy with the budget 35 set by key), the snapshot (section 3's pins) and
    the timing. The catalog loader serves synthetic bars on purpose."""
    out, cat, here = tmp_path / "results" / "buy-the-dip-steady", tmp_path / "data" / "catalog", tmp_path / "here"
    here.mkdir()
    (here / "PLAN.md").write_text(stand_in_plan())
    for name, value in (("DEFAULT_OUT", out), ("DEFAULT_CATALOG", cat), ("HERE", here), ("PLAN", here / "PLAN.md")):
        monkeypatch.setattr(R, name, value)
    monkeypatch.setattr(R, "git_state", lambda repo=R.REPO: dict(CLEAN))
    cfg = copy_config(tmp_path / "cfg", budget_pct=35)
    real_limits = R.steady_limits
    monkeypatch.setattr(R, "steady_limits", lambda config_dir, synthetic: real_limits(config_dir or cfg, synthetic))
    cat.mkdir(parents=True)
    (cat / catalog.SNAPSHOT_FILE).write_text(json.dumps({"snapshot_id": R.SNAPSHOT_ID,
                                                         "bars_content_sha256": R.BARS_SHA256}))
    monkeypatch.setattr(R, "measure_throughput", lambda limits, config_dir, reps: dict(TINY_TIMING))
    monkeypatch.setattr(catalog, "load_bars", ORIGINAL_LOADER(SEED))
    return {"out": out, "cat": cat, "here": here, "cfg": cfg}


def real_args(env, *extra: str) -> list[str]:
    return ["--out-dir", str(env["out"]), "--catalog-dir", str(env["cat"]), "--workers", "1", *extra]


def _nothing_written(env) -> None:
    assert not env["out"].exists() and sorted(p.name for p in env["here"].iterdir()) == ["PLAN.md"]


def test_a_real_run_with_other_bars_stops_at_section_3_s_panel_hash(real_env, monkeypatch):
    monkeypatch.setattr(R, "_block", lambda *a: pytest.fail("a backtest ran"))
    assert R.main(real_args(real_env)) == 3
    summary = read_json(real_env["out"] / "run0" / "summary.json")
    assert summary["stop"]["rule"] == "2" and "KRAKEN: panel hash" in summary["status"]
    start = read_json(real_env["out"] / "run0" / "start.json")
    assert start["plan_amendments"]["readings"] == roundtrip({k: DS.READINGS_PINNED[k] for k in R.O1_PHRASES})
    assert start["budget"] == 0.35 and start["snapshot"]["snapshot_id"] == R.SNAPSHOT_ID
    assert [e.get("event") for e in runlog(real_env["here"] / "RUNLOG.jsonl")] == [None, "stop rule 2"]


def test_a_real_run_whose_binance_panel_alone_has_other_bars_stops_at_its_hash(real_env, monkeypatch):
    """Kraken's panel hash made the synthetic panel's, Binance's left at section 3's: Binance's own hash stops the
    run before any backtest (#74's second case)."""
    monkeypatch.setattr(R, "_block", lambda *a: pytest.fail("a backtest ran"))
    monkeypatch.setitem(R.PANEL_HASHES, "KRAKEN", panel_hash(panels(SEED)["KRAKEN"]))
    assert R.main(real_args(real_env)) == 3
    summary = read_json(real_env["out"] / "run0" / "summary.json")
    assert summary["stop"]["rule"] == "2" and "BINANCE: panel hash" in summary["status"]
    assert "KRAKEN" not in summary["status"] and not (real_env["out"] / "run0" / "decision.json").exists()
    assert sorted(p.name for p in real_env["here"].iterdir()) == ["PLAN.md", "RUNLOG.jsonl"]  # nothing reported


@pytest.mark.parametrize(
    "case",
    ["dirty", "placeholder", "bars", "snapshot", "unreadable", "budget30", "budgetTBD", "cpu", "fast", "config",
     "out", "catalog", "results", "runlog"],
)
def test_real_run_refusals_write_nothing(real_env, monkeypatch, tmp_path, capsys, case):
    args = real_args(real_env)
    snap = real_env["cat"] / catalog.SNAPSHOT_FILE
    msg = {
        "dirty": "the git tree is dirty", "placeholder": "amendment A1 still says 'to be written'",
        "bars": "bars hash", "snapshot": "snapshot id", "unreadable": "cannot read", "budget30": "stop rule 8",
        "budgetTBD": "stop rule 8", "cpu": "stop rule 7", "fast": "--fast is for synthetic dry runs only",
        "config": "--config-dir", "out": "--out-dir", "catalog": "--catalog-dir", "results": "run 0 runs once",
        "runlog": "already records real run 0",
    }[case]
    if case == "dirty":
        monkeypatch.setattr(R, "git_state", lambda repo=R.REPO: dict(DIRTY))
    elif case == "placeholder":
        (real_env["here"] / "PLAN.md").write_text(stand_in_plan(a1=A1_PLACEHOLDER))
    elif case == "bars":
        snap.write_text(json.dumps({"snapshot_id": R.SNAPSHOT_ID, "bars_content_sha256": "0" * 64}))
    elif case == "snapshot":
        snap.write_text(json.dumps({"snapshot_id": "1746a21b75683e76", "bars_content_sha256": R.BARS_SHA256}))
    elif case == "unreadable":
        snap.write_text("{")
    elif case in ("budget30", "budgetTBD"):
        set_steady_budget(real_env["cfg"], 30 if case == "budget30" else "TBD")
    elif case == "cpu":
        monkeypatch.setattr(R, "measure_throughput",
                            lambda limits, config_dir, reps: {**TINY_TIMING, "cpu_minutes": math.nextafter(240.0, 1e9)})
    elif case == "fast":
        args = [*args, "--fast"]
    elif case == "config":
        args = [*args, "--config-dir", str(real_env["cfg"])]
    elif case == "out":
        args[1] = str(tmp_path / "elsewhere")
    elif case == "catalog":
        args[3] = str(tmp_path / "elsewhere")
    elif case == "results":
        real_env["out"].mkdir(parents=True)
    elif case == "runlog":
        R.append_runlog(real_env["here"] / "RUNLOG.jsonl", {"script": R.SCRIPT, "run": 0, "data": "real", "utc": "x"})
    before = files(tmp_path)
    assert R.main(args) == 2
    assert msg in capsys.readouterr().err
    assert files(tmp_path) == before


def test_a_projection_of_exactly_240_cpu_minutes_starts_a_real_run(real_env, monkeypatch):
    monkeypatch.setattr(R, "measure_throughput", lambda limits, config_dir, reps: {**TINY_TIMING, "cpu_minutes": 240.0})
    assert R.main(real_args(real_env)) == 3  # past the guard; the synthetic bars then stop at the panel hash
    assert read_json(real_env["out"] / "run0" / "start.json")["timing"]["cpu_minutes"] == 240.0


def test_a_real_run_0_and_its_amendment_run_never_write_over_run_0_s_records(real_env, monkeypatch, capsys):
    monkeypatch.setattr(R, "PLAN_GRID", TINY)
    for source, panel in panels(SEED).items():
        monkeypatch.setitem(R.PANEL_HASHES, source, panel_hash(panel))
    here = real_env["here"]
    assert R.main(real_args(real_env)) == 0
    assert sorted(p.name for p in here.iterdir()) == sorted(["PLAN.md", "RUNLOG.jsonl", *R.TRACKED_FILES])
    run0 = files(here)
    capsys.readouterr()
    assert R.main(real_args(real_env)) == 2  # run 0 runs once
    assert R.main(real_args(real_env, "--amendment", "1")) == 2
    assert "lists no '- **Amendment run 1' row" in capsys.readouterr().err
    (here / "PLAN.md").write_text(stand_in_plan(rows=RUN_1_ROW))
    run0["PLAN.md"] = files(here)["PLAN.md"]
    assert R.main(real_args(real_env, "--amendment", "1")) == 0
    now = files(here)
    assert {k: v for k, v in now.items() if not k.startswith("run1/") and k != "RUNLOG.jsonl"} == {
        k: v for k, v in run0.items() if k != "RUNLOG.jsonl"
    }
    assert sorted(k for k in now if k.startswith("run1/")) == sorted(f"run1/{n}" for n in R.TRACKED_FILES)
    assert [(e["run"], e.get("event")) for e in runlog(here / "RUNLOG.jsonl")] == [
        (0, None), (0, "complete"), (1, None), (1, "complete")
    ]
    assert R.main(real_args(real_env, "--amendment", "2")) == 2  # its own plan row is needed
    assert "Amendment run 2" in capsys.readouterr().err


# ------------------------------------------------------------------------------------- the decided dry run


def _book_key(result, costs) -> tuple:
    """Which run a book check saw: its window's first close, the wallet and gas, the reading and cash floor, the
    kind, the start and the setting."""
    a = result.attrs
    setting = None if a["setting"] is None else tuple(float(a["setting"][k]) for k in KEYS)
    return (result.index[0].isoformat(), float(costs.capital_usd), float(costs.gas_usd_per_trade),
            a["ceiling"]["reading"], float(a["ceiling"]["cash_floor"]), a["kind"], tuple(map(float, a["start"])),
            setting)


def _patched_run(root: Path, *, seed: int, budget_pct, workers: int, extra=()) -> dict:
    """A --fast dry run with the timing stubbed, the dollar checks and the book counted and each run's ceiling and
    limits recorded from ``check_run`` (workers 1 only)."""
    mp = pytest.MonkeyPatch()
    calls = {"dollars": 0, "book": [], "d1": [], "ceilings": []}
    real_dollars, real_book, real_check_run = DL.check_dollars, DL.check_book, DS.check_run

    def spy_dollars(*args, **kwargs):
        calls["dollars"] += 1
        return real_dollars(*args, **kwargs)

    def spy_book(result, bars, costs, *args, **kwargs):
        calls["book"].append(_book_key(result, costs))
        return real_book(result, bars, costs, *args, **kwargs)

    def spy_check_run(result):
        lim = result.attrs["limits"]
        calls["ceilings"].append({**result.attrs["ceiling"], "min_cash": lim["min_cash"], "max_coin": lim["max_coin"]})
        return real_check_run(result)

    cfg = copy_config(root / "cfg", budget_pct=budget_pct)
    out = root / "dry"
    try:
        mp.setattr(catalog, "load_bars", _refuse_real_bars)
        mp.setattr(R, "measure_throughput", lambda limits, config_dir, reps: dict(TINY_TIMING))
        mp.setattr(DL, "check_dollars", spy_dollars)
        mp.setattr(DL, "check_book", spy_book)
        mp.setattr(DS, "check_run", spy_check_run)
        for target, attr, value in extra:
            mp.setattr(target, attr, value(calls) if callable(value) and attr == "d1" else value)
        assert R.main(dry(out, "--config-dir", str(cfg), workers=workers, seed=seed)) == 0
    finally:
        mp.undo()
    return {
        "out": out,
        "cfg": cfg,
        "calls": calls,
        "runs": pd.read_parquet(out / "run0" / "runs.parquet"),
        "decision": read_json(out / "run0" / "decision.json"),
        "start": read_json(out / "run0" / "start.json"),
    }


@pytest.fixture(scope="module")
def decided(tmp_path_factory):
    return _patched_run(tmp_path_factory.mktemp("decided"), seed=SEED, budget_pct=DECIDED_BUDGET_PCT, workers=1)


@pytest.fixture(scope="module")
def decided_2(tmp_path_factory):
    return _patched_run(tmp_path_factory.mktemp("decided2"), seed=SEED, budget_pct=DECIDED_BUDGET_PCT, workers=2)


def _spy_d1(calls):
    real = DS.d1

    def spy(pools, budget, decision):
        calls["d1"].append(
            {name: None if f is None else sorted(set(f["window"].tolist())) for name, f in pools.items()}
        )
        calls.setdefault("d1_ids", []).append(
            {name: None if f is None else sorted(f["run_id"].tolist()) for name, f in pools.items()}
        )
        return real(pools, budget, decision)

    return spy


@pytest.fixture(scope="module")
def boom(tmp_path_factory):
    return _patched_run(
        tmp_path_factory.mktemp("boom"), seed=BOOM_SEED, budget_pct=100, workers=1,
        extra=((DS, "BOOM_MIN_WINDOWS", 1), (DS, "d1", _spy_d1)),
    )


def test_workers_1_and_2_give_byte_identical_outputs(decided, decided_2):
    for rel in ("run0/decision.json", "run0/summary.csv", "run0/runs.csv.gz", "tracked/decision.json",
                "tracked/summary.csv", "tracked/runs.csv.gz"):
        assert (decided["out"] / rel).read_bytes() == (decided_2["out"] / rel).read_bytes(), rel
    pd.testing.assert_frame_equal(decided["runs"], decided_2["runs"])


def test_the_decided_run_logs_every_run_of_the_plan_s_rules(decided):
    runs = decided["runs"]
    want = set()
    for stage, pools in R.STAGE_POOLS.items():
        for source, cost, wallet, reading in pools:
            code = {DS.TRIM: "trim", DS.STOP: "stop"}[reading]
            for k in R.FAST.windows[source]:
                for c in (0.1, 0.2):
                    for letter in "AD":
                        head = f"{stage}:{source}:{cost}:{wallet:.0f}:{code}:{c}:{k}:{letter}"
                        if stage in (1, 3):
                            want.add(f"{head}:hold:-:-:-:-")
                        for s in R.FAST.settings:
                            tail = ":".join(format(x, "g") for x in s)
                            for kind in ("dip", "dca", "lump") if stage == 1 else ("dip",):
                                want.add(f"{head}:{kind}:{tail}")
    assert len(want) == 344 and set(runs["run_id"]) == want and runs["run_id"].is_unique
    assert (runs["status"] == DS.OK).all()
    # each run's year is the calendar year of its window's first close: window k's first close is the 2nd of month k
    # counted from January 2017 (the close of the window's first day)
    first = [pd.Timestamp(2017 + k // 12, k % 12 + 1, 2, tz="UTC") for k in runs["window"].tolist()]
    assert pd.to_datetime(runs["first_close"], utc=True).tolist() == first
    assert runs["year"].tolist() == [t.year for t in first]
    d = decided["decision"]
    assert d["counts"]["stage1"] == {"got": 156, "expected": 156} and d["counts"]["stage3"]["got"] == 60
    assert d["failed_runs"] == 0 and d["status"] == "decided" and d["grid"] == "fast"
    assert d["readings"] == {"decision_reading": "trim", "fall_measure": "worst", "ceiling_fixes": "always sent"}
    # runs.csv.gz: one row per run in the parquet's order, the committed columns, no Sharpe, end value or return
    table = pd.read_csv(io.BytesIO(gzip.decompress((decided["out"] / "tracked" / "runs.csv.gz").read_bytes())))
    assert list(table.columns) == list(R.CSV_COLUMNS) and table["run_id"].tolist() == runs["run_id"].tolist()
    assert not {"sharpe", "v_end", "total_return"} & set(table.columns)
    np.testing.assert_allclose(table["F"], runs["F"], rtol=1e-5)
    assert d["committed_table"]["choice"] == "full" and d["committed_table"]["full_rows"] == 344
    assert (decided["out"] / "tracked" / "runs.csv.gz").read_bytes() == (decided["out"] / "run0" / "runs.csv.gz").read_bytes()
    assert (decided["out"] / "tracked" / "decision.json").read_bytes() == (
        decided["out"] / "run0" / "decision.json"
    ).read_bytes()


def _costs(cfg: Path) -> dict:
    big = Costs.from_yaml(cfg / "costs.yaml", capital_usd=5000.0)
    return {("1x", 5000.0): big, ("2x", 5000.0): big.stressed(2.0),
            ("1x", 500.0): Costs.from_yaml(cfg / "costs.yaml", capital_usd=500.0)}


def _piece(row, got):
    source, k = row["source"], int(row["window"])
    first, last = {w: (a, z) for w, a, z in P.rolling_windows(source)}[k]
    return H.window_slice(got[source], first, last, missing=H.MISSING_CLOSES[source])


def _rerun(row, got, costs, runs):
    """A logged run rerun from scratch from its keys alone, with its params for the one-pass engine."""
    piece = _piece(row, got)
    start, c, reading = (row["s0"], row["f"]), row["ceiling"], row["reading"]
    cost = costs[(row["cost"], row["wallet"])]
    extra, sig = {}, None
    if row["kind"] == "dip":
        setting = tuple(row[k] for k in KEYS)
        sig = DS.window_signal(DS.dip_signal(got[row["source"]], row["f"]), piece.index)
        res = DS.run_dip(setting, start, c, reading, piece, cost, sig, LIM)
        extra = dict(zip(KEYS, setting, strict=True))
    elif row["kind"] == "hold":
        res = DS.run_hold(start, c, reading, piece, cost, LIM)
    else:
        dip = runs[runs["run_id"] == row["run_id"].replace(f":{row['kind']}:", ":dip:")].iloc[0]
        res = DS.run_twin(row["kind"], dip["ordered_usd"], start, c, reading, piece, cost, LIM)
        extra = {"total": dip["ordered_usd"]}
    p = DS._grid_params(row["kind"], start, c, reading, LIM, DS.MIN_SWAP_USD, **extra)
    return res, piece, cost, sig, p


def test_every_9th_run_rerun_from_scratch_equals_its_logged_row_and_the_one_pass_engine(decided):
    runs, got, costs = decided["runs"], panels(SEED), _costs(decided["cfg"])
    for _, row in runs.iloc[::9].iterrows():
        res, piece, cost, sig, p = _rerun(row, got, costs, runs)
        m = DS.run_measures(res, cost, sig)
        for key in R.MEASURES:
            assert np.array_equal(np.float64(m[key]), np.float64(row[key]), equal_nan=True), (row["run_id"], key)
        if row["kind"] == "dip":
            assert DS.events_hash(res) == row["events_hash"]
        assert DB.orders_hash(res) == row["orders_hash"]
        same_as_one_pass(res, piece, p, cost, signal=sig)
        DL.check_book(res, piece, cost)


def test_the_comparisons_and_the_events_check_are_recomputed_from_the_runs_table(decided):
    runs = decided["runs"]
    by_id = runs.set_index("run_id")
    for _, row in runs[(runs["kind"] == "dip") & (runs["stage"] == 1)].iterrows():
        v = row["v_end"]
        twin = {k: by_id.loc[row["run_id"].replace(":dip:", f":{k}:")] for k in ("dca", "lump")}
        hold = by_id.loc[row["run_id"].rsplit(":dip:", 1)[0] + ":hold:-:-:-:-"]
        assert row["T_dca"] == v / twin["dca"]["v_end"] - 1.0 and row["T_lump"] == v / twin["lump"]["v_end"] - 1.0
        assert row["T_hold"] == v / hold["v_end"] - 1.0
        g = (v - twin["dca"]["v_end"]) / row["ordered_usd"] if row["ordered_usd"] > 0 else math.nan
        assert np.array_equal(row["G"], g, equal_nan=True)
    for _, row in runs[(runs["kind"] == "dip") & (runs["stage"] == 3)].iterrows():
        hold = by_id.loc[row["run_id"].rsplit(":dip:", 1)[0] + ":hold:-:-:-:-"]
        assert row["T_hold"] == row["v_end"] / hold["v_end"] - 1.0 and math.isnan(row["T_dca"])
    assert runs.loc[runs["stage"] == 2, ["T_dca", "T_lump", "T_hold", "G"]].isna().all().all()
    dips = runs[runs["kind"] == "dip"]
    groups = {}
    for _, row in dips.iterrows():
        groups.setdefault((row["source"], row["f"], *(row[k] for k in KEYS), row["window"]), set()).add(
            row["events_hash"]
        )
    assert all(len(v) == 1 for v in groups.values())
    assert decided["decision"]["events_check"] == {"groups": len(groups), "runs": len(dips)}


# --------------------------------------------------------------- section 9, stated again here from the plan's text


def my_fit(frame: pd.DataFrame, c: float, b: float) -> str:
    d = frame[frame["ceiling"] == c]
    ok = (d["status"] == DS.OK).to_numpy()
    if (d["F"].to_numpy()[ok] > b).any():
        return "FAILS"
    return "FITS" if len(d) and ok.all() else "MISSING"


def my_usable(runs_of_setting: pd.DataFrame, n: int) -> str:
    """D1.4: per start, active = windows with an order sent; NOT USABLE short of half even with failed runs counted
    as active, MISSING short of half without them, else USABLE."""
    labels = []
    for _, d in runs_of_setting.groupby(["s0", "f"]):
        ok = (d["status"] == DS.OK).to_numpy()
        active = int((ok & (d["orders"].to_numpy() >= 1)).sum())
        failed = int((~ok).sum())
        labels.append("NOT USABLE" if 2 * (active + failed) < n else "MISSING" if 2 * active < n else "USABLE")
    return "NOT USABLE" if "NOT USABLE" in labels else "MISSING" if "MISSING" in labels else "USABLE"


def my_default(decision: pd.DataFrame, c: float):
    here = decision[decision["ceiling"] == c]
    n = here["window"].nunique()
    rows = []
    for s, d in here.groupby(list(KEYS)):
        ok = d[d["status"] == DS.OK]
        rows.append((tuple(float(x) for x in s), my_usable(d, n), float(np.median(ok["delta_sent"])) if len(ok) else None))
    if any(u == "MISSING" for _, u, _ in rows):
        return "MISSING"
    usable = [(s, m) for s, u, m in rows if u == "USABLE"]
    if not usable:
        return "NO DEFAULT"
    best = max(m for _, m in usable)
    ties = [s for s, m in usable if best - m <= 1e-12]
    return max(ties, key=lambda s: (s[0], s[1], s[2], -s[3]))


def my_d1(pools: dict, b: float, decision: str) -> dict:
    if any(f is None for f in pools.values()):
        return {"top": "MISSING", "default": "MISSING", "range": [], "cut_by_missing": None}
    ceilings = sorted(set().union(*(set(f["ceiling"].tolist()) for f in pools.values())))
    kept, cut = [], None
    for c in ceilings:
        outs = [my_fit(f, c, b) for f in pools.values()]
        outcome = "FAILS" if "FAILS" in outs else "FITS" if all(o == "FITS" for o in outs) else "MISSING"
        if outcome != "FITS":
            cut = (c, outcome)
            break
        kept.append(c)
    top = kept[-1] if kept else "NO STEADY DIP TOOL"
    return {
        "top": top,
        "default": "NO STEADY DIP TOOL" if not kept else my_default(pools[decision], top),
        "range": kept,
        "cut_by_missing": cut[0] if cut is not None and cut[1] == "MISSING" else None,
    }


def overlaps(k: int, year: int) -> bool:
    """Window k (the 24 months January 2017 + k .. + k + 23) has a month in calendar year Y."""
    first = 12 * (year - 2017)
    return first - 23 <= k <= first + 11


def my_year_returns(panel: pd.DataFrame) -> dict[int, float]:
    """BTC's return over each calendar year, years by bar day (close - 1 day): the year's last close over the last
    close of the year before, or over the year's first close when there is none."""
    close = panel[("BTC", "close")].to_numpy(dtype=float)
    years = np.array([(t - pd.Timedelta(days=1)).year for t in panel.index])
    out = {}
    for y in sorted(set(years.tolist())):
        rows, before = np.flatnonzero(years == y), np.flatnonzero(years == y - 1)
        out[y] = float(close[rows[-1]] / (close[before[-1]] if len(before) else close[rows[0]]) - 1.0)
    return out


def my_pools(runs: pd.DataFrame, reading=DS.TRIM) -> dict:
    dips = runs[(runs["kind"] == "dip") & (runs["reading"] == reading)]
    names = list(DS.POOLS) if reading == DS.TRIM else [DS.DECISION_POOL]
    return {name: dips[dips["pool"] == name] for name in names}


def my_boom(runs: pd.DataFrame, returns: dict, minimum=12):
    best = sorted(returns, key=lambda y: (-returns[y], y))[0]
    decision = my_pools(runs)[DS.DECISION_POOL]
    kept = [k for k in sorted(set(decision["window"])) if not overlaps(k, best)]
    return best, kept, decision[decision["window"].isin(kept)] if len(kept) >= minimum else None


def _plain(v):
    """A value as plain Python: a word, a float, or a tuple of them (a setting, or a (ceiling, setting) pair)."""
    if isinstance(v, str):
        return v
    if isinstance(v, tuple | list):
        return tuple(_plain(x) for x in v)
    return float(v)


def _txt(value) -> str:
    """How a label names a pool's value: a float, a word, or a (ceiling, setting) pair."""
    return str(_plain(value))


def my_labels(head: dict, alone: dict) -> tuple[str, str]:
    """D2: ROBUST, NOT ROBUST naming each pool whose own value differs (then the MISSING ones), MISSING naming the
    pools whose top is MISSING, cut by MISSING, and the headline's own cut."""
    out = []
    for pair in (False, True):
        mine = (head["top"], head["default"]) if pair else head["top"]
        moved, missing = [], []
        for name, r in alone.items():
            theirs = r["top"]
            if pair and r["top"] != "MISSING":
                theirs = "MISSING" if r["default"] == "MISSING" else (r["top"], r["default"])
            if theirs == "MISSING":
                missing.append(f"{name}: MISSING")
            elif _plain(theirs) != _plain(mine):
                moved.append(f"{name}: {_txt(theirs)}")
            elif r["cut_by_missing"] is not None:
                missing.append(f"{name}: cut by MISSING at {r['cut_by_missing']}")
        if head["cut_by_missing"] is not None:
            missing.append(f"cut by MISSING at {head['cut_by_missing']}")
        out.append(
            f"NOT ROBUST ({', '.join(moved + missing)})" if moved else f"MISSING ({', '.join(missing)})" if missing
            else "ROBUST"
        )
    return out[0], out[1]


def my_decide(runs, returns, b, minimum=12):
    pools = my_pools(runs)
    head = my_d1(pools, b, DS.DECISION_POOL)
    alone = {name: my_d1({name: f}, b, name) for name, f in pools.items()}
    best, kept, frame = my_boom(runs, returns, minimum)
    alone["boom"] = my_d1({"boom": frame}, b, "boom")
    return head, alone, my_labels(head, alone), (best, kept)


def _same_d1(theirs: dict, mine: dict) -> None:
    assert theirs["range"] == roundtrip(mine["range"])
    assert theirs["top"] == roundtrip(mine["top"]) and theirs["default"] == roundtrip(mine["default"])
    assert theirs["cut_by_missing"] == mine["cut_by_missing"]


def test_d1_d2_and_the_other_reading_are_recomputed_from_the_runs_table(decided):
    runs, d = decided["runs"], decided["decision"]
    b = DECIDED_BUDGET_PCT / 100
    assert d["budget"] == b and decided["start"]["budget"] == b
    returns = my_year_returns(panels(SEED)["KRAKEN"])
    assert decided["start"]["year_returns"] == roundtrip(returns)
    head, alone, (c_label, d_label), (best, kept) = my_decide(runs, returns, b)
    assert head == {"top": 0.1, "default": (0.1, 0.05, 0.1, 1.0), "range": [0.1], "cut_by_missing": None}  # seed 7
    _same_d1(d["decided"]["D1"], head)
    for c in (0.1, 0.2):
        outs = {name: my_fit(f, c, b) for name, f in my_pools(runs).items()}
        assert d["decided"]["D1"]["ceilings"][str(c)]["pools"] == outs
    assert d["decided"]["D1"]["ceilings"]["0.2"]["outcome"] == "FAILS"  # one ceiling fits and one fails
    for name, mine in alone.items():
        _same_d1(d["decided"]["alone"][name], mine)
    assert d["decided"]["boom"] == {"years": [best], "kept": kept, "missing": True}  # 2 windows, under 12
    assert (d["headline"]["ceiling_label"], d["headline"]["default_label"]) == (c_label, d_label)
    assert c_label == "MISSING (boom: MISSING)" and d_label.startswith("NOT ROBUST (KRAKEN 1x 500: ")
    assert d["decided"]["D2"]["binding"] == [n for n in DS.POOLS if alone[n]["top"] == head["top"]]
    # c* is the lowest of the four fit pools' own tops
    assert head["top"] == min(alone[n]["top"] for n in DS.POOLS)
    _same_d1(d["decided"]["other_reading"], my_d1(my_pools(runs, DS.STOP), b, DS.DECISION_POOL))


def _mc(row, got, costs) -> float:
    res, *_ = _rerun(row, got, costs, None)
    dd = montecarlo.block_bootstrap_drawdowns(res["ret"].to_numpy()[1:], mean_block=20, n_sims=1000, seed=0)
    return -float(np.percentile(dd, 5))


def _worst(pools: dict, c: float):
    rows = []
    for rank, (name, f) in enumerate(pools.items()):
        mine = f[(f["ceiling"] == c) & (f["status"] == DS.OK)]
        rows.append(mine.assign(_pool=name, _rank=rank))
    both = pd.concat(rows)
    top = both[both["F"] == both["F"].max()]
    return top.sort_values(["_rank", *KEYS, "s0", "f", "window"]).iloc[0]


def _describe(values) -> dict:
    x = np.asarray(values, dtype=float)
    p10, med, p90 = np.percentile(x, [10, 50, 90])
    return {"n": len(x), "p10": p10, "median": med, "p90": p90, "share_above_0": float((x > 0).mean())}


def _med_max(values) -> dict:
    x = np.asarray(values, dtype=float)
    x = x[np.isfinite(x)]
    return {"median": float(np.median(x)), "largest": float(x.max())}


def _held(frame) -> dict:
    legs, held = int(frame["buy_legs"].sum()), int(frame["held_legs"].sum())
    return {"held_legs": held, "buy_legs": legs, "held_share": held / legs if legs else None,
            "held_usd": math.fsum(frame["held_usd"].tolist())}


def test_d3_the_monte_carlo_falls_and_the_ceiling_tables_are_recomputed_from_the_runs_table(decided):
    runs, d = decided["runs"], decided["decision"]
    b = DECIDED_BUDGET_PCT / 100
    got, costs = panels(SEED), _costs(decided["cfg"])
    pools = my_pools(runs)
    c, at = 0.1, dict(zip(KEYS, (0.1, 0.05, 0.1, 1.0), strict=True))
    trim = runs[(runs["pool"] == DS.DECISION_POOL) & (runs["reading"] == DS.TRIM) & (runs["ceiling"] == c)]
    small = pools["KRAKEN 1x 500"]

    def pick(frame, **eq):
        for k, v in eq.items():
            frame = frame[frame[k] == v]
        return frame

    dips = pick(trim[trim["kind"] == "dip"], **at)
    # the Monte Carlo runs: the default's decision-pool runs, then each ceiling's worst run not already listed
    ids = dips.sort_values(["s0", "f", "window"])["run_id"].tolist()
    worst = {cc: _worst(pools, cc) for cc in (0.1, 0.2)}
    ids += [w["run_id"] for w in worst.values() if w["run_id"] not in ids]
    mc = {rid: _mc(runs[runs["run_id"] == rid].iloc[0], got, costs) for rid in ids}
    assert sorted(d["monte_carlo"]["runs"]) == sorted(ids) and d["monte_carlo"]["reproduced"] == len(ids)
    assert d["monte_carlo"]["runs"] == roundtrip(mc)
    d3 = d["described"]["D3"]
    assert d3["status"] == DS.OK and d3["ceiling"] == c and d3["budget"] == b
    assert len(d3["per_start"]) == 2
    for entry in d3["per_start"]:
        s0, f = entry["s0"], entry["f"]
        mine = pick(dips, s0=s0, f=f)
        for kind in ("dip", "dca", "lump", "hold"):
            frame = pick(trim[trim["kind"] == kind], s0=s0, f=f)
            if kind != "hold":
                frame = pick(frame, **at)
            falls = frame["F"].to_numpy()
            want = {"W": falls.max(), "Q": np.percentile(falls, 90), "margin": b - falls.max()}
            assert entry["falls"][kind] == roundtrip(want), kind
        assert entry["mc"] == roundtrip(_med_max([mc[r] for r in mine["run_id"]]))
        for key in ("T_dca", "T_lump", "T_hold"):
            assert entry[key] == roundtrip(_describe(mine[key])), key
        assert entry["G"] == roundtrip(_describe(mine[mine["orders"] >= 1]["G"]))
        years = 2017 + mine["window"] // 12  # by hand from the calendar, never the table's year column
        for year, part in mine.groupby(years):
            assert entry["by_year"][str(year)]["T_hold"] == roundtrip(_describe(part["T_hold"]))
        assert sorted(entry["by_year"]) == sorted(str(y) for y in set(years.tolist()))
        for key in DS.D3_MEASURES:
            assert entry["measures"][key] == roundtrip(_med_max(mine[key])), key
        held = {kind: _held(pick(pick(trim[trim["kind"] == kind], s0=s0, f=f), **at)) for kind in ("dca", "lump")}
        held["dip"] = _held(mine)
        held["dip_500"] = _held(pick(pick(small, ceiling=c, **at), s0=s0, f=f))
        assert entry["held"] == roundtrip(held)
    # the per-ceiling tables of both readings
    for reading, table, these, with_mc in (
        (DS.TRIM, d["described"]["ceilings"]["trim"], pools, True),
        (DS.STOP, d["described"]["ceilings"][DS.STOP], my_pools(runs, DS.STOP), False),
    ):
        decision = these[DS.DECISION_POOL]
        failed_below = False
        assert [row["ceiling"] for row in table] == [0.1, 0.2]
        for row in table:
            cc = row["ceiling"]
            per = {name: my_fit(f, cc, b) for name, f in these.items()}
            outcome = "FAILS" if "FAILS" in per.values() else "FITS" if all(v == "FITS" for v in per.values()) else "MISSING"
            assert row["outcome"] == outcome and row["pools"] == per, reading
            w = _worst(these, cc)
            assert row["worst"]["run_id"] == w["run_id"] and row["worst"]["W"] == w["F"]
            assert row["worst"]["margin"] == b - w["F"] and row["worst"]["pool"] == w["_pool"]
            assert ("mc" in row["worst"]) is with_mc
            if with_mc:
                assert row["worst"]["mc"] == mc[w["run_id"]]
            here = decision[decision["ceiling"] == cc]
            fit_n = usable_n = 0
            for s, part in here.groupby(list(KEYS)):
                every = pd.concat([pick(f[f["ceiling"] == cc], **dict(zip(KEYS, s, strict=True))) for f in these.values()])
                fit_n += bool((every["status"] == DS.OK).all() and (every["F"] <= b).all())
                usable_n += my_usable(part, here["window"].nunique()) == "USABLE"
            assert (row["settings_fit"], row["settings_usable"]) == (fit_n, usable_n), (reading, cc)
            busy = [{"s0": s0, "f": f, **_med_max(g["busiest_orders_30d"])}
                    for (s0, f), g in pick(here, **at).groupby(["s0", "f"])]
            assert row["busiest_at_default"] == roundtrip(busy)
            assert row["busiest_largest"] == here["busiest_orders_30d"].max()
            assert row["fits_above_a_failure"] is (outcome == "FITS" and failed_below)
            failed_below = failed_below or outcome == "FAILS"


SUMMARY_KEYS = ["pool", "reading", "ceiling", *KEYS, "start"]


def test_summary_csv_is_recomputed_from_the_runs_table(decided):
    runs = decided["runs"]
    # read as text and parsed by float(), which reads back exactly what repr wrote
    summary = pd.read_csv(decided["out"] / "tracked" / "summary.csv", dtype=str, keep_default_na=False)
    text = {"pool", "reading", "start", "usable"}
    for col in summary.columns:
        if col not in text:
            summary[col] = [float(x) if x != "" else math.nan for x in summary[col]]
    assert list(summary.columns) == list(R.SUMMARY_COLUMNS)
    assert len(summary) == 5 * 2 * 4 * 2  # (4 fit pools + the other reading) x ceilings x settings x starts
    order = [(n, DS.TRIM) for n in DS.POOLS] + [(DS.DECISION_POOL, DS.STOP)]
    assert list(dict.fromkeys(zip(summary["pool"], summary["reading"], strict=True))) == order
    dips = runs[runs["kind"] == "dip"]
    for _, row in summary.iterrows():
        mine = dips[(dips["pool"] == row["pool"]) & (dips["reading"] == row["reading"]) & (dips["ceiling"] == row["ceiling"])]
        setting = mine
        for k in KEYS:
            setting = setting[setting[k] == row[k]]
        d = setting[setting["start"] == row["start"]].sort_values("window")
        n = mine["window"].nunique()
        assert (row["windows"], row["failed"], row["s0"], row["f"]) == (n, 0, d["s0"].iloc[0], d["f"].iloc[0])
        assert row["W"] == d["F"].max() and row["Q"] == np.percentile(d["F"], 90)
        assert row["W_window"] == d["window"][d["F"] == d["F"].max()].iloc[0]
        assert row["active"] == (d["orders"] >= 1).sum() and row["usable"] == my_usable(setting, n)
        for col, key in (("delta_sent_median", "delta_sent"), ("T_dca_median", "T_dca"), ("G_median", "G"),
                         ("fixes_median", "fixes")):
            x = d[key].to_numpy(dtype=float)
            x = x[np.isfinite(x)]
            assert np.array_equal(row[col], np.median(x) if len(x) else math.nan, equal_nan=True), col
        assert row["busiest_orders_30d_max"] == d["busiest_orders_30d"].max()
        assert row["held_legs"] == d["held_legs"].sum() and row["held_usd"] == math.fsum(d["held_usd"])


# ------------------------------------------------------------------------------------- each pool's own role (#74)


def _rig(runs, pool, column, value, **eq):
    out = runs.copy()
    mask = (out["pool"] == pool) & (out["kind"] == "dip") & (out["reading"] == DS.TRIM)
    for k, v in eq.items():
        mask &= out[k] == v
    assert mask.any()
    out.loc[mask, column] = value
    return out


def test_a_check_pool_rigged_to_rank_another_setting_first_moves_only_its_own_setting(decided):
    runs, b = decided["runs"], DECIDED_BUDGET_PCT / 100
    returns = my_year_returns(panels(SEED)["KRAKEN"])
    base = R.decide(runs, returns, b)
    k2 = my_pools(runs)["KRAKEN 2x 5000"]
    here = k2[k2["ceiling"] == 0.1]
    other = next(
        tuple(float(x) for x in s) for s, part in here.groupby(list(KEYS))
        if my_usable(part, here["window"].nunique()) == "USABLE" and tuple(s) != (0.1, 0.05, 0.1, 1.0)
    )
    rigged = _rig(runs, "KRAKEN 2x 5000", "delta_sent", 10.0, ceiling=0.1, **dict(zip(KEYS, other, strict=True)))
    got = R.decide(rigged, returns, b)
    assert got["alone"]["KRAKEN 2x 5000"]["default"] == other
    assert got["D1"] == base["D1"] and got["mc_ids"] == base["mc_ids"]  # theta* on Kraken 1x at 5,000 USD
    for name in ("KRAKEN 1x 5000", "KRAKEN 1x 500", "BINANCE 1x 5000", "boom"):
        assert got["alone"][name] == base["alone"][name]
    assert f"KRAKEN 2x 5000: (0.1, {other})" in got["D2"]["default_label"]
    assert got["D2"]["ceiling_label"] == base["D2"]["ceiling_label"]
    assert R.describe(rigged, got, b, {}) == R.describe(runs, base, b, {})  # D3 reads the decision pool only
    assert my_labels(*[my_decide(rigged, returns, b)[i] for i in (0, 1)]) == (
        got["D2"]["ceiling_label"], got["D2"]["default_label"]
    )


def test_a_check_pool_run_one_ulp_past_the_budget_fails_its_ceiling_and_the_same_in_the_boom_pool_moves_no_fit(
    decided, monkeypatch
):
    runs, b = decided["runs"], DECIDED_BUDGET_PCT / 100
    returns = my_year_returns(panels(SEED)["KRAKEN"])
    base = R.decide(runs, returns, b)
    one = dict(ceiling=0.1, Y=0.1, Z=0.05, X=0.1, M=1.0, s0=0.0, window=48)
    at = R.decide(_rig(runs, "BINANCE 1x 5000", "F", b, **one), returns, b)
    assert at["D1"]["top"] == 0.1  # F = b exactly does not fail
    past = R.decide(_rig(runs, "BINANCE 1x 5000", "F", math.nextafter(b, 1.0), **one), returns, b)
    assert past["D1"]["ceilings"][0.1]["pools"]["BINANCE 1x 5000"] == DS.FAILS
    assert past["D1"]["top"] == DS.NO_STEADY and past["D1"]["range"] == [] and past["D2"]["ceiling"] == DS.NO_STEADY
    # the same rig in the boom pool (put in its place: the --fast run has too few windows for one)
    decision = my_pools(runs)[DS.DECISION_POOL]
    frame = _rig(decision, DS.DECISION_POOL, "F", math.nextafter(b, 1.0), **one)
    monkeypatch.setattr(DS, "boom_pool", lambda dec, ret: {"years": [2022], "kept": [0, 24, 48], "frame": frame})
    boomed = R.decide(runs, returns, b)
    assert boomed["D1"] == base["D1"] and boomed["alone"]["boom"]["top"] == DS.NO_STEADY
    assert "boom: NO STEADY DIP TOOL" in boomed["D2"]["ceiling_label"]


def test_the_labels_are_recomputed_with_not_robust_and_missing_in_both_orders(decided):
    runs = decided["runs"]
    returns = my_year_returns(panels(SEED)["KRAKEN"])
    # at a 35% budget both ceilings fit; a failed run at 0.20 in the 2x pool cuts the range there by MISSING, so
    # MISSING pools sit between moved ones
    rigged = _rig(runs, "KRAKEN 2x 5000", "status", "failed", ceiling=0.2, Y=0.2, s0=0.18, window=24)
    rigged.loc[rigged["status"] == "failed", "F"] = math.nan
    for table, b in ((runs, 0.15), (runs, 0.35), (rigged, 0.35)):
        got = R.decide(table, returns, b)
        head, alone, labels, _ = my_decide(table, returns, b)
        assert (got["D2"]["ceiling_label"], got["D2"]["default_label"]) == labels
    head, alone, (c_label, d_label), _ = my_decide(rigged, returns, 0.35)
    assert head["cut_by_missing"] == 0.2 and alone["KRAKEN 2x 5000"]["cut_by_missing"] == 0.2
    assert c_label.startswith("NOT ROBUST (KRAKEN 1x 5000: 0.2, KRAKEN 1x 500: 0.2, BINANCE 1x 5000: 0.2, ")
    assert c_label.endswith("KRAKEN 2x 5000: cut by MISSING at 0.2, boom: MISSING, cut by MISSING at 0.2)")
    base = my_decide(runs, returns, 0.15)[2]
    assert base[0] == "MISSING (boom: MISSING)"  # MISSING alone, no pool moved
    assert base[1].index("NOT ROBUST") == 0 and base[1].index("KRAKEN 1x 500") < base[1].index("boom: MISSING")


# ------------------------------------------------------------------------------------- the boom pool (#53, #77)


def test_the_overlap_rule_by_hand_on_the_plan_s_calendar():
    ks = list(range(49))
    assert [k for k in ks if not overlaps(k, 2017)] == list(range(12, 49))  # 37 windows
    assert [k for k in ks if not overlaps(k, 2022)] == list(range(37))
    for y in range(2017, 2023):
        assert [k for k in ks if not overlaps(k, y)] == P.windows_without(ks, [y])


def test_the_boom_pool_runs_d1_on_the_windows_without_kraken_s_best_year(boom, monkeypatch):
    runs, d = boom["runs"], boom["decision"]
    got = panels(BOOM_SEED)
    kraken, binance = my_year_returns(got["KRAKEN"]), my_year_returns(got["BINANCE"])
    assert boom["start"]["year_returns"] == roundtrip(kraken)
    best_k = sorted(kraken, key=lambda y: (-kraken[y], y))[0]
    best_b = sorted(binance, key=lambda y: (-binance[y], y))[0]
    assert (best_k, best_b) == (2017, 2022)  # the two sources rank the years apart on this seed
    kept = [k for k in (0, 24, 48) if not overlaps(k, best_k)]
    assert kept == [24, 48] and [k for k in (0, 24, 48) if not overlaps(k, best_b)] == [0, 24]
    assert d["decided"]["boom"] == {"years": [2017], "kept": kept, "missing": False}
    # the spy: D1 on the four fit pools, each pool alone, the boom pool on its kept windows, the other reading
    names = [list(call) for call in boom["calls"]["d1"]]
    assert names == [list(DS.POOLS), *[[n] for n in DS.POOLS], ["boom"], [DS.DECISION_POOL]]
    assert boom["calls"]["d1"][5] == {"boom": kept}
    assert all(call[n] == [0, 24, 48] for call in boom["calls"]["d1"][1:4] for n in call)
    head, alone, labels, _ = my_decide(runs, kraken, 1.0, minimum=1)
    _same_d1(d["decided"]["alone"]["boom"], alone["boom"])
    assert (d["headline"]["ceiling_label"], d["headline"]["default_label"]) == labels
    # the boom pool is the decision pool's dip runs (Kraken 1x 5000, trim) on the kept windows, and no other pool's
    def dips_on_kept(pool, c=None):
        f = runs[(runs["pool"] == pool) & (runs["reading"] == DS.TRIM) & (runs["kind"] == "dip")]
        f = f[f["window"].isin(kept)]
        return f if c is None else f[f["ceiling"] == c]

    assert boom["calls"]["d1_ids"][5] == {"boom": sorted(dips_on_kept(DS.DECISION_POOL)["run_id"])}
    # at a budget between the boom pool's W at ceiling 0.20 built from Kraken 1x and from Kraken 2x, the boom top
    # depends on the pool it is built from; decide's is the one from Kraken 1x
    w1, w2 = (float(dips_on_kept(name, 0.2)["F"].max()) for name in (DS.DECISION_POOL, "KRAKEN 2x 5000"))
    b = (w1 + w2) / 2
    monkeypatch.setattr(DS, "BOOM_MIN_WINDOWS", 1)
    mine = my_decide(runs, kraken, b, minimum=1)[1]["boom"]
    from_2x = my_d1({"boom": dips_on_kept("KRAKEN 2x 5000")}, b, "boom")
    assert w1 < b < w2 and (mine["top"], from_2x["top"]) == (0.2, 0.1)
    _same_d1(roundtrip(R.decide(runs, kraken, b)["alone"]["boom"]), mine)
    # the minimum at its boundary: 2 kept windows decide, a minimum of 3 makes the boom pool MISSING
    monkeypatch.setattr(DS, "BOOM_MIN_WINDOWS", 2)
    assert R.decide(runs, kraken, 1.0)["boom"]["missing"] is False
    monkeypatch.setattr(DS, "BOOM_MIN_WINDOWS", 3)
    again = R.decide(runs, kraken, 1.0)
    assert again["boom"]["missing"] is True and again["alone"]["boom"]["top"] == DS.MISSING
    assert "boom: MISSING" in again["D2"]["ceiling_label"]
