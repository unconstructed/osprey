"""Tests of ``research/buy-the-dip-steady/nautilus_rerun.py``: amendment N1's NautilusTrader rerun (PLAN.md section
12, N1; "point" is one of N1's numbered points).

Synthetic data only. A synthetic run 0 is made first by ``run.py``'s own dry run on a small grid (the module fixture
``run0``), and every dry rerun reads it; the real catalog loader fails the test if it is reached, except where a test
hands it synthetic bars on purpose (a real rerun on stand-in folders: ``real_env``, as TESTING.md #48, #55 and #59
ask). No test reads the repo's results, RUNLOG or committed records.
"""

from __future__ import annotations

import gzip
import hashlib
import importlib.util
import io
import json
import math
import shutil
import statistics
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from test_portfolio import set_steady_budget

from lab.config import CONFIG_DIR
from lab.data import catalog
from lab.data.external import HoldoutWindowError
from lab.data.panel import load_panel
from lab.runner import dipsteady as DS
from lab.runner import dollars as DL
from lab.runner import holdmix as H
from lab.runner import nautilus_dollars as ND
from lab.runner import protect as P
from lab.runner.nautilus import NautilusRunError
from lab.runner.steady import panel_hash

STUDY_DIR = Path(__file__).resolve().parents[1] / "research" / "buy-the-dip-steady"
for _name, _file in (("buy_the_dip_steady_run", "run.py"), ("nautilus_rerun", "nautilus_rerun.py")):
    if _name not in sys.modules:
        _spec = importlib.util.spec_from_file_location(_name, STUDY_DIR / _file)
        _module = importlib.util.module_from_spec(_spec)
        sys.modules[_name] = _module
        _spec.loader.exec_module(_module)
R = sys.modules["buy_the_dip_steady_run"]
NR = sys.modules["nautilus_rerun"]

SEED = 7
CLEAN = {"commit": "0" * 40, "dirty": False, "changes": []}
DIRTY = {"commit": "0" * 40, "dirty": True, "changes": ["?? stray.txt"]}
DEFAULT, DEEPEST = (0.10, 0.10, 0.10, 1.00), (0.10, 0.20, 0.10, 1.00)
RUN0_GRID = R.Grid(  # the synthetic run 0: run.py's dry run on this grid holds every run of NR.FAST
    ceilings=(0.10, 0.20),
    settings=(DEFAULT, DEEPEST),
    starts=("B", "D"),
    windows={"KRAKEN": (0, 48), "BINANCE": (48,)},
    name="nr-run0",
)
TINY = NR.Grid(  # 4 blocks, 5 pairs: the stop tests
    ceilings=(0.20,),
    ladders=(("default", DEFAULT),),
    starts=("B",),
    windows={"KRAKEN": (0,), "BINANCE": (48,)},
    name="nr-tiny",
)
TINY_TIMING = {"cpu_minutes": 1.0, "wall_minutes_on_2_workers": 0.5, "reps": 1, "counts": {"total": 6114}}
ORIGINAL_LOADER = R.synthetic_bar_loader


def _refuse_real_bars(*args, **kwargs):
    raise AssertionError("a test reached the real catalog loader")


@pytest.fixture(autouse=True)
def no_real_bars(monkeypatch):
    monkeypatch.setattr(catalog, "load_bars", _refuse_real_bars)
    monkeypatch.setattr(NR, "TIMING_REPS", 1)


@pytest.fixture(scope="module")
def run0(tmp_path_factory) -> Path:
    """A synthetic run 0 (seed 7) by run.py's own dry run, on RUN0_GRID."""
    out = tmp_path_factory.mktemp("run0")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(catalog, "load_bars", _refuse_real_bars)
        mp.setattr(R, "FAST", RUN0_GRID)
        mp.setattr(R, "TIMING_REPS", 1)
        mp.setattr(R, "TIMING_REPS_FAST", 1)
        assert R.main(["--synthetic", str(SEED), "--fast", "--out-dir", str(out), "--workers", "1"]) == 0
    return out / "run0"


def dry(out: Path, run0_dir: Path, *extra: str, workers: int = 1, seed: int = SEED) -> list[str]:
    return ["--synthetic", str(seed), "--run0-dir", str(run0_dir), "--out-dir", str(out), "--workers", str(workers),
            *extra]  # fmt: skip


@pytest.fixture(scope="module")
def done(run0, tmp_path_factory) -> dict:
    """One complete dry rerun on NR.FAST (60 pairs), one process."""
    out = tmp_path_factory.mktemp("nr")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(catalog, "load_bars", _refuse_real_bars)
        mp.setattr(NR, "TIMING_REPS", 1)
        assert NR.main(dry(out, run0)) == 0
    return {"out": out, **outputs(out)}


def outputs(out: Path, k: int = 0) -> dict:
    tracked = out / "tracked" if k == 0 else out / "tracked" / f"rerun{k}"
    return {
        "start": read_json(out / f"rerun{k}" / "start.json"),
        "summary": read_json(out / f"rerun{k}" / "summary.json"),
        "runs": pd.read_parquet(out / f"rerun{k}" / "runs.parquet"),
        "failures": pd.read_parquet(out / f"rerun{k}" / "failures.parquet"),
        "csv": (tracked / "runs.csv.gz").read_bytes(),
        "tracked_summary": read_json(tracked / "summary.json"),
        "tracked_start": read_json(tracked / "start.json"),
        "runlog": R.runlog_entries(out / "tracked" / "RUNLOG.jsonl"),
    }


def read_json(path: Path) -> dict:
    return json.loads(Path(path).read_text())


def roundtrip(x):
    return json.loads(json.dumps(R.jsonable(x)))


def files(root: Path) -> dict[str, str]:
    if not root.exists():
        return {}
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}  # fmt: skip


def panels(seed: int = SEED) -> dict[str, pd.DataFrame]:
    loader = ORIGINAL_LOADER(seed)
    return {s: load_panel(s, "1d", last_close=R.LAST_CLOSE, catalog_dir="unused", loader=loader) for s in H.SOURCES}


def csv_rows(data: bytes) -> list[dict]:
    """runs.csv.gz read back as text, every float parsed exactly."""
    table = pd.read_csv(io.BytesIO(gzip.decompress(data)), dtype=str, keep_default_na=False)
    rows = []
    for rec in table.to_dict("records"):
        row = {}
        for k, v in rec.items():
            if k in NR.TEXT_COLUMNS or k in NR.TIME_COLUMNS:
                row[k] = v
            elif k in NR.BOOL_COLUMNS:
                row[k] = {"True": True, "False": False, "": None}[v]
            else:
                row[k] = float(v) if v != "" else math.nan
        rows.append(row)
    return rows


def copy_run0(run0: Path, dst: Path) -> Path:
    shutil.copytree(run0, dst)
    return dst


def copy_config(dst: Path, budget_pct=None) -> Path:
    dst.mkdir(parents=True)
    for name in ("costs.yaml", "splits.yaml", "risk_levels.yaml"):
        shutil.copy(CONFIG_DIR / name, dst / name)
    if budget_pct is not None:
        set_steady_budget(dst, budget_pct)
    return dst


def _stopped(out: Path, rule: str) -> dict:
    """A stop: exit 3 recorded, the RUNLOG's start line and its stop event, nothing reported."""
    summary = read_json(out / "rerun0" / "summary.json")
    assert summary["stop"]["rule"] == rule and "report" not in summary
    assert [e.get("event") for e in R.runlog_entries(out / "tracked" / "RUNLOG.jsonl")] == [None, f"stop rule {rule}"]
    assert sorted(p.name for p in (out / "tracked").iterdir()) == ["RUNLOG.jsonl", "start.json"]
    return summary


# ------------------------------------------------------------------------------------------- the list


def test_the_run_list_is_n1_s_by_hand():
    """Point 1: 3,008 + 3,008 dip runs and 98 dca twins, 6,114, written out here from N1's words."""
    wanted = []
    windows = {"KRAKEN": range(49), "BINANCE": range(8, 49)}
    pools = (("KRAKEN", "1x", "5000"), ("KRAKEN", "2x", "5000"), ("KRAKEN", "1x", "500"), ("BINANCE", "1x", "5000"))
    for source, cost, wallet in pools:
        stage = 1 if (source, cost, wallet) == ("KRAKEN", "1x", "5000") else 2
        for k in windows[source]:
            for c in ("0.1", "0.15", "0.2", "0.25"):
                for letter in "ABCD":
                    for ladder in ("0.1:0.1:0.1:1", "0.1:0.2:0.1:1"):
                        wanted.append(f"{stage}:{source}:{cost}:{wallet}:trim:{c}:{k}:{letter}:dip:{ladder}")
                        if stage == 1 and c == "0.2" and letter in "BD" and ladder == "0.1:0.1:0.1:1":
                            wanted.append(f"{stage}:{source}:{cost}:{wallet}:trim:{c}:{k}:{letter}:dca:{ladder}")
    ids = NR.expected_ids(NR.PLAN_GRID)
    assert ids == wanted and len(ids) == 6114 and len(set(ids)) == 6114
    assert NR.expected_counts(NR.PLAN_GRID) == {"dip": 6016, "dca": 98, "total": 6114, "per_ladder": 3008,
                                                "windows": 188}  # fmt: skip
    dips = [i.split(":") for i in ids if ":dip:" in i]
    assert sum(d[-4:] == ["0.1", "0.1", "0.1", "1"] for d in dips) == 3008
    assert sum(d[-4:] == ["0.1", "0.2", "0.1", "1"] for d in dips) == 3008
    for c in ("0.1", "0.15", "0.2", "0.25"):
        assert sum(d[5] == c for d in dips) == 1504
        assert sum(d[5] == c and d[0] == "1" and d[-3] == "0.1" for d in dips) == 196  # decision pool, default
        assert sum(d[5] == c and d[3] == "500" and d[-3] == "0.1" for d in dips) == 196
    assert sum(d[5] == "0.2" and d[7] in "BD" and d[-3] == "0.1" for d in dips) == 376  # the suggested start
    # the starts of section 4, by hand
    for c, ch in ((0.10, 0.08), (0.15, 0.13), (0.20, 0.18), (0.25, 0.23)):
        got = [R.start_of(c, letter) for letter in "ABCD"]
        assert [(f, pytest.approx(s0, abs=1e-15)) for s0, f in got] == [(0.5, 0), (0.75, 0), (0.5, ch), (0.75, ch)]


# ------------------------------------------------------------------------------------------- the dry rerun


def test_a_dry_rerun_pairs_every_run_and_records_its_start_first(done, run0):
    runs, start, summary = done["runs"], done["start"], done["summary"]
    assert runs["run_id"].tolist() == NR.expected_ids(NR.FAST) and len(runs) == 60
    assert (runs["status"] == DS.OK).all() and runs["match"].tolist() == [True] * 60
    assert runs["reference_reproduced"].tolist() == [True] * 60
    zero = pd.read_parquet(run0 / "runs.parquet").set_index("run_id")
    assert np.array_equal(runs["F_0"].to_numpy(), zero.loc[runs["run_id"], "F"].to_numpy())
    assert np.array_equal(runs["F_ref"].to_numpy(), runs["F_0"].to_numpy())
    assert (runs["F_gap"] <= NR.F_TOL).all() and (runs["leg_usd_gap"] <= NR.USD_TOL).all()
    assert np.array_equal(runs["F_gap"].to_numpy(), np.abs(runs["F"] - runs["F_0"]).to_numpy())
    assert summary["status"] == "complete" and summary["report"]["match"]["met"] is True
    assert start["run0"]["start_sha256"] == hashlib.sha256((run0 / "start.json").read_bytes()).hexdigest()
    assert start["run0"]["runs_sha256"] == hashlib.sha256((run0 / "runs.parquet").read_bytes()).hexdigest()
    assert start["pinned_files"] == sorted(k for k in read_json(run0 / "start.json")["file_hashes"]
                                           if k.startswith(("lab/", "config/")))  # fmt: skip
    assert len(start["pinned_files"]) == 22
    for rel in NR.RECORDED_FILES:
        assert rel in start["file_hashes"]
    assert "research/buy-the-dip-steady/PLAN.md" in start["file_hashes"]
    assert start["config_hash"] == NR.config_hash(start["file_hashes"])
    assert start["platform"]["start_method"] == "spawn" and start["git"]["commit"]
    assert done["tracked_start"] == start
    assert [e.get("event") for e in done["runlog"]] == [None, "complete"]
    assert done["runlog"][0]["rerun"] == 0 and done["runlog"][0]["data"] == "synthetic"
    assert not (done["out"] / "tracked" / "NAUTILUS.md").exists()
    assert sorted(p.name for p in (done["out"] / "rerun0" / "blocks").iterdir()) == sorted(
        f"{NR.block_name(t)}.{x}.parquet" for t in NR.tasks(NR.FAST) for x in ("runs", "failures")
    )
    # the tracked table is the run's table at full precision
    rows = csv_rows(done["csv"])
    assert [r["run_id"] for r in rows] == runs["run_id"].tolist()
    for col in ("F", "F_0", "F_gap", "mc_fall", "fees_pct_per_year", "T_dca", "leg_usd_gap"):
        assert np.array_equal(np.array([r[col] for r in rows]), runs[col].to_numpy(), equal_nan=True)
    assert done["tracked_summary"]["report"] == summary["report"]


def test_two_dry_reruns_are_byte_identical_and_two_spawned_workers_agree(done, run0, tmp_path):
    assert NR.main(dry(tmp_path / "a", run0)) == 0
    assert NR.main(dry(tmp_path / "b", run0, workers=2)) == 0
    for out in (tmp_path / "a", tmp_path / "b"):
        got = outputs(out)
        assert got["csv"] == done["csv"]
        assert got["summary"]["report"] == done["summary"]["report"]


def test_every_ninth_pair_is_rerun_from_scratch(done, run0):
    """Every 9th pair's Nautilus run and fresh reference run again, by hand: F, the reshuffled fall, the measures
    the app reads and run 0's F."""
    ps = panels()
    costs = R.cost_models(None)
    zero = pd.read_parquet(run0 / "runs.parquet").set_index("run_id")
    lim = {"min_cash": 0.20, "max_coin": 0.60}
    runs = done["runs"]
    for row in runs.iloc[::9].to_dict("records"):
        source, cost, wallet = DS.POOLS[row["pool"]]
        first, last = {k: (a, z) for k, a, z in P.rolling_windows(source)}[row["window"]]
        piece = H.window_slice(ps[source], first, last, missing=H.MISSING_CLOSES[source])
        sig = DS.window_signal(DS.dip_signal(ps[source], row["f"]), piece.index)
        setting = tuple(row[k] for k in DS.SETTING_KEYS)
        start = (row["s0"], row["f"])
        model = costs[(cost, wallet)]
        if row["kind"] == "dip":
            ref = DS.run_dip(setting, start, row["ceiling"], DS.TRIM, piece, model, sig, lim)
            nt = ND.run(DS.run_dip, setting, start, row["ceiling"], DS.TRIM, piece, model, sig, lim)
        else:
            nt_dip = ND.run(DS.run_dip, setting, start, row["ceiling"], DS.TRIM, piece, model, sig, lim)
            total = NR.nautilus_measures(nt_dip, model, sig)["ordered_usd"]
            assert total == row["total_nt"]
            ref = DS.run_twin("dca", row["total_ref"], start, row["ceiling"], DS.TRIM, piece, model, lim)
            nt = ND.run(DS.run_twin, "dca", total, start, row["ceiling"], DS.TRIM, piece, model, lim)
            sig = None
        m = NR.nautilus_measures(nt, model, sig)
        assert DS.run_measures(ref, model, sig)["F"] == row["F_ref"] == zero.loc[row["run_id"], "F"]
        for key in ("F", "fixes", "busiest_orders_30d", "fees_pct_per_year", "gas_pct_per_year", "held_legs",
                    "buy_legs", "v_end"):  # fmt: skip
            assert m[key] == row[key], key
        if row["kind"] == "dip" and row["decision"]:
            assert DS.mc_fall(nt["ret"]) == row["mc_fall"]
        assert abs(m["F"] - row["F_0"]) == row["F_gap"]


# ------------------------------------------------------------------------------------------- the numbers


def my_report(rows: list[dict], grid) -> dict:
    """Points 2-4 written out here from N1's words, on the runs table's rows (no code of the script)."""
    pool_rank = {"KRAKEN 1x 5000": 0, "KRAKEN 2x 5000": 1, "KRAKEN 1x 500": 2, "BINANCE 1x 5000": 3}
    ok = [r for r in rows if r["status"] == "ok"]

    def worst(rs):
        if not rs:
            return None
        top = max(r["F"] for r in rs)
        first = sorted((r for r in rs if r["F"] == top),
                       key=lambda r: (pool_rank[r["pool"]], r["Y"], r["Z"], r["X"], r["M"], r["s0"], r["f"],
                                      r["window"]))[0]  # fmt: skip
        return {"run_id": first["run_id"], "W": top, "pool": first["pool"]}

    def med(xs):
        xs = [x for x in xs if not math.isnan(x)]
        return statistics.median(xs) if xs else None

    def big(xs):
        xs = [x for x in xs if not math.isnan(x)]
        return max(xs) if xs else None

    def usage(dec, small):
        legs = sum(r["buy_legs"] for r in small)
        return {
            "fixes_median": med([r["fixes"] for r in dec]),
            "fixes_largest": big([r["fixes"] for r in dec]),
            "busiest_orders_30d_largest": big([r["busiest_orders_30d"] for r in dec]),
            "fees_pct_per_year_median": med([r["fees_pct_per_year"] for r in dec]),
            "gas_pct_per_year_median": med([r["gas_pct_per_year"] for r in dec]),
            "held_back_share_500": sum(r["held_legs"] for r in small) / legs if legs else None,
        }

    def reshuffled(dec):
        mc = [r["mc_fall"] for r in dec]
        return {"median": med(mc), "largest": big(mc), "above_budget": sum(x > 0.35 for x in mc)}

    out, outcomes = {}, {}
    for c in grid.ceilings:
        at = [r for r in rows if r["ceiling"] == c]
        dips = [r for r in ok if r["ceiling"] == c and r["kind"] == "dip"]
        if any(r["F"] > 0.35 for r in dips):
            outcome = "FAILS"
        elif not dips or any(r["status"] != "ok" for r in at):
            outcome = "MISSING"
        else:
            outcome = "FITS"
        outcomes[c] = outcome
        dec = [r for r in dips if r["decision"]]
        out[c] = {
            "outcome": outcome,
            "worst": worst(dips),
            "worst_default": worst([r for r in dips if r["ladder"] == "default"]),
            "reshuffled": {lad: reshuffled([r for r in dec if r["ladder"] == lad]) for lad, _ in grid.ladders},
            "usage": usage([r for r in dec if r["ladder"] == "default"],
                           [r for r in dips if r["ladder"] == "default" and r["pool"] == "KRAKEN 1x 500"]),
        }  # fmt: skip
    kept = []
    for c in sorted(outcomes):
        if outcomes[c] != "FITS":
            break
        kept.append(c)
    sc, sl, letters = grid.suggested
    s = [r for r in ok if r["ceiling"] == sc and r["ladder"] == sl and r["start"] in letters and r["kind"] == "dip"]
    s_dec = [r for r in s if r["decision"]]
    t = [r["T_dca"] for r in s_dec if not math.isnan(r["T_dca"])]
    met = (len(rows) == len(NR.expected_ids(grid)) and all(r["status"] == "ok" for r in rows)
           and all(r["match"] is True for r in rows))  # fmt: skip
    return {
        "ceilings": out,
        "range": kept,
        "margin": 0.35 - out[kept[-1]]["worst"]["W"] if kept else None,
        "suggested": {
            "worst": worst(s),
            "reshuffled": reshuffled(s_dec),
            "usage": usage(s_dec, [r for r in s if r["pool"] == "KRAKEN 1x 500"]),
            "T_dca": {"median": med(t), "share_above_0": sum(x > 0 for x in t) / len(t) if t else None},
        },
        "met": met,
        "wording": "with any settings" if met else "with the riskiest settings tested",
        "shows": met and bool(kept) and sc in kept,
    }


def assert_report(rep: dict, mine: dict, grid) -> None:
    rep = roundtrip(rep)
    assert rep["match"]["met"] is mine["met"]
    assert rep["point_4"]["range"] == mine["range"] and rep["point_4"]["margin_to_budget"] == mine["margin"]
    assert rep["point_4"]["offered"] == [c for c in mine["range"] if c in (0.10, 0.15, 0.20)]
    for c in grid.ceilings:
        got, want = rep["ceilings"][str(c)], mine["ceilings"][c]
        assert got["outcome"] == want["outcome"]
        for key in ("worst", "worst_default"):
            assert (got[key] is None) is (want[key] is None)
            if want[key] is not None:
                assert {k: got[key][k] for k in ("run_id", "W", "pool")} == want[key]
        for lad, _ in grid.ladders:
            assert {k: got["reshuffled"][lad][k] for k in ("median", "largest", "above_budget")} == \
                want["reshuffled"][lad]  # fmt: skip
        assert got["reshuffled_larger_largest"] == max(
            (x["largest"] for x in want["reshuffled"].values() if x["largest"] is not None), default=None
        )
        assert {k: got["default_ladder"][k] for k in want["usage"]} == want["usage"]
        assert got["offered"] is (c in (0.10, 0.15, 0.20))
    sug = rep["suggested"]
    if mine["suggested"]["worst"] is not None:
        assert {k: sug["worst"][k] for k in ("run_id", "W", "pool")} == mine["suggested"]["worst"]
    assert {k: sug["reshuffled"][k] for k in ("median", "largest", "above_budget")} == mine["suggested"]["reshuffled"]
    assert {k: sug["usage"][k] for k in mine["suggested"]["usage"]} == mine["suggested"]["usage"]
    assert {k: sug["T_dca"][k] for k in ("median", "share_above_0")} == mine["suggested"]["T_dca"]
    assert rep["wording"] == {"worst_fall": mine["wording"], "reshuffled_fall": "with the riskiest settings tested"}
    assert rep["app"]["shows"] is mine["shows"]


def test_every_reported_number_is_recomputed_from_the_runs_table(done):
    rows = csv_rows(done["csv"])
    for r in rows:
        r["window"] = int(r["window"])
    mine = my_report(rows, NR.FAST)
    assert_report(done["summary"]["report"], mine, NR.FAST)
    # T_dca from the table's own two rows of each pair
    by_id = {r["run_id"]: r for r in rows}
    for r in rows:
        if r["kind"] == "dca":
            dip = by_id[r["run_id"].replace(":dca:", ":dip:")]
            assert dip["T_dca"] == dip["v_end"] / r["v_end"] - 1.0
    assert mine["met"] and mine["shows"] and done["summary"]["report"]["app"] == {"shows": True, "why": ""}


def parse_id(rid: str) -> dict:
    stage, source, cost, wallet, _, c, k, letter, kind, *setting = rid.split(":")
    setting = tuple(map(float, setting))
    s0, f = R.start_of(float(c), letter)
    pool = f"{source} {cost} {wallet}"
    return {
        "run_id": rid, "pool": pool, "stage": int(stage), "source": source, "cost": cost, "wallet": float(wallet),
        "window": int(k), "rows": 731, "year": 2017, "first_close": "2017-01-02", "last_close": "2019-01-02",
        "ceiling": float(c), "start": letter, "s0": s0, "f": f, "ladder": {DEFAULT: "default", DEEPEST: "deepest"}[
            setting], **dict(zip(DS.SETTING_KEYS, setting, strict=True)), "kind": kind,
        "decision": pool == "KRAKEN 1x 5000",
    }  # fmt: skip


EQUAL = ("events_equal", "orders_equal", "kinds_equal", "reasons_equal", "flags_equal")
HAND = NR.Grid(
    ceilings=DS.CEILINGS, ladders=NR.LADDERS, starts=("B", "D"), windows={"KRAKEN": (0,), "BINANCE": (48,)},
    name="hand",
)  # fmt: skip


def hand(F=lambda r: 0.20, change=None) -> list[dict]:
    change = change or {}
    rows = []
    for i, rid in enumerate(NR.expected_ids(HAND)):
        r = parse_id(rid)
        r.update(dict.fromkeys(EQUAL, True))
        r.update(status="ok", error="", F=F(r), match=True, F_gap=0.0, leg_usd_gap=0.0, leg_cost_gap_usd=0.0,
                 mc_fall=0.30 + 0.001 * (i % 7), fixes=float(i % 5), busiest_orders_30d=float(i % 4),
                 fees_pct_per_year=0.1 + 0.01 * (i % 3), gas_pct_per_year=0.05, held_legs=float(i % 2),
                 buy_legs=4.0, T_dca=-0.01 + 0.01 * (i % 3), v_end=5000.0)  # fmt: skip
        r.update(change.get(rid, {}))
        rows.append(r)
    return rows


def decide(rows: list[dict]) -> dict:
    rep = NR.report(NR.frame(rows), HAND)
    assert_report(rep, my_report(rows, HAND), HAND)  # the independent statement on the same rows
    return roundtrip(rep)


def _first(c: float, kind: str = "dip", pool: str = "KRAKEN 1x 5000", ladder=DEEPEST, letter: str = "B") -> str:
    return R.run_id(NR.stage_of(pool), *DS.POOLS[pool], DS.TRIM, c, 0 if pool != "BINANCE 1x 5000" else 48, letter,
                    kind, ladder)  # fmt: skip


def test_point_4_and_the_wording_on_hand_made_tables():
    """Exactly 0.35 fits and one ulp more fails; a failure drops its ceiling and every higher one with the new top's
    margin; 0.20 dropped hides the app; nothing left is NO STEADY DIP TOOL; a failed run is MISSING; a gap or a
    failure takes 'with any settings' away and withholds the numbers."""
    rid = _first(0.25)
    rep = decide(hand(change={rid: {"F": 0.35}}))
    assert rep["point_4"]["range"] == [0.1, 0.15, 0.2, 0.25] and rep["app"]["shows"] is True
    assert rep["wording"]["worst_fall"] == "with any settings"
    rep = decide(hand(change={rid: {"F": math.nextafter(0.35, 1.0)}}))
    assert rep["point_4"]["range"] == [0.1, 0.15, 0.2] and rep["point_4"]["dropped"] == [0.25]
    assert rep["point_4"]["cut"] == {"ceiling": 0.25, "outcome": "FAILS"} and rep["app"]["shows"] is True
    assert rep["point_4"]["margin_to_budget"] == 0.35 - 0.20
    rep = decide(hand(change={_first(0.15, pool="BINANCE 1x 5000"): {"F": 0.36}}))
    assert rep["point_4"]["range"] == [0.1] and rep["point_4"]["offered"] == [0.1]
    assert rep["app"] == {"shows": False, "why": "ceiling 0.2 is dropped: the suggested start is not offered (point 4)"}
    assert rep["suggested"]["kept"] is False
    rep = decide(hand(change={_first(0.10): {"F": 0.5}}))
    assert rep["point_4"]["top"] == DS.NO_STEADY and rep["point_4"]["margin_to_budget"] is None
    assert rep["app"] == {"shows": False, "why": DS.NO_STEADY}
    failed = {"status": "failed", "error": "RuntimeError: x", "match": False, "F": math.nan}
    rep = decide(hand(change={_first(0.20, kind="dca", ladder=DEFAULT): failed}))
    assert rep["ceilings"]["0.2"]["outcome"] == DS.MISSING and rep["point_4"]["range"] == [0.1, 0.15]
    assert rep["match"]["met"] is False and rep["match"]["failed"] == 1
    rep = decide(hand(change={_first(0.10): {"match": False, "F_gap": 2e-6}}))
    assert rep["match"]["met"] is False and rep["match"]["gaps"] == 1
    assert rep["match"]["gap_runs"][0]["differs"] == ["F_gap"]
    assert rep["wording"] == {"worst_fall": "with the riskiest settings tested",
                              "reshuffled_fall": "with the riskiest settings tested"}  # fmt: skip
    assert rep["app"]["shows"] is False and "match rule is not met" in rep["app"]["why"]


def test_the_worst_fall_s_ties_and_the_reshuffled_count_at_their_boundaries():
    top = 0.30
    a, b = _first(0.20, pool="KRAKEN 2x 5000", ladder=DEFAULT), _first(0.20, pool="KRAKEN 1x 500", ladder=DEFAULT)
    rep = decide(hand(change={a: {"F": top}, b: {"F": top}}))
    assert rep["ceilings"]["0.2"]["worst"]["run_id"] == a  # the pool order first
    c, d = _first(0.20, ladder=DEEPEST), _first(0.20, ladder=DEFAULT)
    rep = decide(hand(change={c: {"F": top}, d: {"F": top}}))
    assert rep["ceilings"]["0.2"]["worst"]["run_id"] == d  # Z 0.10 before 0.20
    e, f = _first(0.20, ladder=DEFAULT, letter="D"), _first(0.20, ladder=DEFAULT, letter="B")
    rep = decide(hand(change={e: {"F": top}, f: {"F": top}}))
    assert rep["ceilings"]["0.2"]["worst"]["run_id"] == f  # s0 0 (B) before 0.18 (D)
    rep = decide(hand(change={_first(0.20, ladder=DEFAULT): {"mc_fall": 0.35}}))
    base = sum(0.30 + 0.001 * (i % 7) > 0.35 for i in range(7))
    assert base == 0 and rep["ceilings"]["0.2"]["reshuffled"]["default"]["above_budget"] == 0
    rep = decide(hand(change={_first(0.20, ladder=DEFAULT): {"mc_fall": math.nextafter(0.35, 1.0)}}))
    assert rep["ceilings"]["0.2"]["reshuffled"]["default"]["above_budget"] == 1
    assert rep["suggested"]["reshuffled"]["above_budget"] == 1


# ------------------------------------------------------------------------------------------- the match rule


def test_the_match_rule_at_its_boundary():
    base = {"F_gap": 1e-6, "events_equal": True, "orders_equal": True, "kinds_equal": True, "reasons_equal": True,
            "flags_equal": True, "leg_usd_gap": 1e-6}  # fmt: skip
    assert NR.inside(base) is True
    assert NR.inside({**base, "F_gap": math.nextafter(1e-6, 1.0)}) is False
    assert NR.inside({**base, "leg_usd_gap": math.nextafter(1e-6, 1.0)}) is False
    assert NR.inside({**base, "leg_usd_gap": math.nan}) is False
    assert NR.inside({**base, "F_gap": math.nan}) is False
    for key in ("events_equal", "orders_equal", "kinds_equal", "reasons_equal", "flags_equal"):
        assert NR.inside({**base, key: False}) is False
    assert NR.F_TOL == 1e-6 and NR.USD_TOL == 1e-6 and NR.BUDGET == 0.35


@pytest.fixture(scope="module")
def pair():
    """A busy pair on a synthetic window: the 500 USD wallet holds parts back, ceiling 0.10 sells back to it."""
    ps = panels()
    first, last = {k: (a, z) for k, a, z in P.rolling_windows("KRAKEN")}[0]
    piece = H.window_slice(ps["KRAKEN"], first, last, missing=H.MISSING_CLOSES["KRAKEN"])
    start = R.start_of(0.10, "D")
    sig = DS.window_signal(DS.dip_signal(ps["KRAKEN"], start[1]), piece.index)
    costs = R.cost_models(None)[("1x", 500.0)]
    lim = {"min_cash": 0.20, "max_coin": 0.60}
    ref = DS.run_dip(DEEPEST, start, 0.10, DS.TRIM, piece, costs, sig, lim)
    nt = ND.run(DS.run_dip, DEEPEST, start, 0.10, DS.TRIM, piece, costs, sig, lim)
    return {"ref": ref, "nt": nt, "piece": piece, "sig": sig, "costs": costs, "lim": lim, "start": start}


def _with(res: pd.DataFrame, **attrs) -> pd.DataFrame:
    out = res.copy()
    out.attrs = {**res.attrs, **attrs}
    return out


def test_compare_finds_each_kind_of_gap_and_the_engines_decide_alike_at_every_close(pair):
    ref, nt = pair["ref"], pair["nt"]
    reasons = [str(r) for r in ref.attrs["reasons"]]
    assert {"first", "buy", "limit"} <= set(reasons) and len(ref.attrs["orders"]) >= 5
    flags = NR.leg_flags(ref)
    assert any(h for *_, h, _ in flags) and any(s for _, _, s, _, _ in flags)  # held parts and sent legs
    f0 = DS.run_measures(ref, pair["costs"], pair["sig"])["F"]
    f_nt = NR.nautilus_measures(nt, pair["costs"], pair["sig"])["F"]
    clean = NR.compare(ref, nt, f0, f_nt, 500.0, True)
    assert clean["match"] is True and clean["leg_usd_gap"] <= 1e-9  # decision parity at every close
    assert NR.compare(ref, nt, f0, f0 + 2e-6, 500.0, True)["match"] is False
    orders = np.asarray(nt.attrs["orders"]).copy()
    orders[2] += 1
    assert NR.compare(ref, _with(nt, orders=orders), f0, f_nt, 500.0, True)["orders_equal"] is False
    kinds = list(nt.attrs["order_kinds"])
    kinds[1] = "dollar" if kinds[1] == "target" else "target"
    assert NR.compare(ref, _with(nt, order_kinds=np.array(kinds)), f0, f_nt, 500.0, True)["kinds_equal"] is False
    rs = list(nt.attrs["reasons"])
    rs[-1] = "limit" if rs[-1] != "limit" else "buy"
    assert NR.compare(ref, _with(nt, reasons=np.array(rs)), f0, f_nt, 500.0, True)["reasons_equal"] is False
    buys = nt.attrs["buys"].copy()
    row = int(np.flatnonzero(buys["held_BTC"].to_numpy())[0])
    buys.loc[row, "held_BTC"] = False
    assert NR.compare(ref, _with(nt, buys=buys), f0, f_nt, 500.0, True)["flags_equal"] is False
    # a leg's USD 2e-6 of the wallet off at its order's close
    i = [k for k, x in enumerate(nt.attrs["order_kinds"]) if x == "dollar"][1]
    t = int(nt.attrs["orders"][i])
    value = 500.0 * float(np.prod(1.0 + ref["ret"].to_numpy()[: t + 1]))
    usd = np.asarray(nt.attrs["order_usd"], dtype=float).copy()
    j = int(np.flatnonzero(usd[i] > 0)[0])
    usd[i, j] += 2e-6 * value
    got = NR.compare(ref, _with(nt, order_usd=usd), f0, f_nt, 500.0, True)
    assert got["match"] is False and got["leg_usd_gap"] == pytest.approx(2e-6, rel=1e-4)
    usd[i, j] -= 2e-6 * value - 0.5e-6 * value
    assert NR.compare(ref, _with(nt, order_usd=usd), f0, f_nt, 500.0, True)["match"] is True
    fills = nt.attrs["fills"].copy()
    fills.loc[fills.index[0], "usd"] += 2e-6 * 500.0
    assert NR.compare(ref, _with(nt, fills=fills), f0, f_nt, 500.0, True)["leg_usd_gap"] > 1e-6
    other = DS.run_dip(DEFAULT, pair["start"], 0.10, DS.TRIM, pair["piece"], pair["costs"], pair["sig"], pair["lim"])
    assert NR.compare(ref, other, f0, f_nt, 500.0, True)["events_equal"] is False  # other lines, other crossings


def test_leg_flags_by_hand():
    buys = pd.DataFrame({"close": [3, 3, 7, 9], "part_BTC": [5.0, 0.0, 12.0, 8.0], "part_ETH": [2.0, 0.0, 4.0, 0.0],
                         "held_BTC": [False, False, False, False], "held_ETH": [True, False, False, False]})  # fmt: skip
    res = pd.DataFrame({"ret": [0.0] * 10})
    res.attrs = {"buys": buys, "orders": np.array([3, 7]), "order_usd": np.array([[5.0, 0.0], [12.0, 0.0]])}
    assert NR.leg_flags(res) == [
        (3, "BTC", True, False, False), (3, "ETH", False, True, False),
        (3, "BTC", False, False, False), (3, "ETH", False, False, False),
        (7, "BTC", True, False, False), (7, "ETH", False, False, True),  # ETH's leg not sent: kept
        (9, "BTC", False, False, True), (9, "ETH", False, False, False),  # no order at close 9: kept
    ]  # fmt: skip


def test_no_look_ahead_in_the_nautilus_strategy_the_rerun_runs(pair):
    """Tamper every field from bar cut on (the open of bar cut kept: the fill price of close cut - 1's decision,
    #96): every row, order, reason and buy decided before cut is the same."""
    piece, start, costs, lim = pair["piece"], pair["start"], pair["costs"], pair["lim"]
    rng = np.random.default_rng(3)
    for cut in (int(pair["ref"].attrs["orders"][3]) + 1, 200, 500):
        bad = piece.copy()
        for a in ("BTC", "ETH"):
            factor = rng.uniform(0.5, 1.5, len(piece) - cut)
            for col in ("open", "high", "low", "close"):
                vals = bad[(a, col)].to_numpy(dtype=float).copy()
                lo = cut + 1 if col == "open" else cut
                vals[lo:] = vals[lo:] * factor[lo - cut :]
                bad[(a, col)] = vals
            bad.loc[bad.index[cut], (a, "high")] = bad[[(a, "open"), (a, "high"), (a, "close")]].iloc[cut].max()
            bad.loc[bad.index[cut], (a, "low")] = bad[[(a, "open"), (a, "low"), (a, "close")]].iloc[cut].min()
        sig_a = DS.window_signal(DS.dip_signal(piece, start[1]), piece.index)
        sig_b = DS.window_signal(DS.dip_signal(bad, start[1]), bad.index)
        a = ND.run(DS.run_dip, DEEPEST, start, 0.10, DS.TRIM, piece, costs, sig_a, lim)
        b = ND.run(DS.run_dip, DEEPEST, start, 0.10, DS.TRIM, bad, costs, sig_b, lim)
        pd.testing.assert_frame_equal(a.iloc[:cut], b.iloc[:cut])
        before = [(int(t), str(r)) for t, r in zip(a.attrs["orders"], a.attrs["reasons"], strict=True) if t < cut]
        later = [(int(t), str(r)) for t, r in zip(b.attrs["orders"], b.attrs["reasons"], strict=True) if t < cut]
        assert before == later
        pd.testing.assert_frame_equal(a.attrs["buys"][a.attrs["buys"]["close"] < cut].reset_index(drop=True),
                                      b.attrs["buys"][b.attrs["buys"]["close"] < cut].reset_index(drop=True))  # fmt: skip


# ------------------------------------------------------------------------------------------- the stops


@pytest.fixture
def tiny(monkeypatch):
    monkeypatch.setattr(NR, "FAST", TINY)
    monkeypatch.setattr(NR, "measure_throughput", lambda *a: dict(TINY_TIMING))


def test_a_pair_gap_is_logged_withholds_the_numbers_and_does_not_stop(run0, tmp_path, monkeypatch, tiny):
    real = NR.nautilus_measures
    calls = {"n": 0}

    def off(res, costs, sig):
        calls["n"] += 1
        m = real(res, costs, sig)
        return {**m, "F": m["F"] + 2e-6} if calls["n"] == 2 else m

    monkeypatch.setattr(NR, "nautilus_measures", off)
    assert NR.main(dry(tmp_path, run0)) == 0
    got = outputs(tmp_path)
    runs = got["runs"]
    assert runs["match"].tolist() == [True, False, True, True, True]  # the second pair is the dca twin
    assert runs.loc[1, "F_gap"] > 1e-6 and runs.loc[1, "kind"] == "dca"
    rep = got["summary"]["report"]
    assert rep["match"]["met"] is False and rep["match"]["gaps"] == 1 and rep["app"]["shows"] is False
    assert rep["wording"]["worst_fall"] == "with the riskiest settings tested"


@pytest.mark.parametrize("key", ["F", "events_hash", "orders_hash"])
def test_a_reference_run_one_ulp_off_run_0_stops_the_rerun(run0, tmp_path, tiny, key):
    zero = copy_run0(run0, tmp_path / "run0")
    table = pd.read_parquet(zero / "runs.parquet")
    rid = NR.expected_ids(TINY)[0]
    i = table.index[table["run_id"] == rid][0]
    if key == "F":
        table.loc[i, "F"] = np.nextafter(table.loc[i, "F"], 1.0)
    else:
        table.loc[i, key] = ("0" if table.loc[i, key][0] != "0" else "1") + table.loc[i, key][1:]
    table.to_parquet(zero / "runs.parquet")
    out = tmp_path / "out"
    assert NR.main(dry(out, zero)) == 3
    summary = _stopped(out, "5")
    assert rid in summary["stop"]["message"] and f"run's {key}" in summary["stop"]["message"]


def test_a_reference_run_that_raises_stops_the_rerun(run0, tmp_path, monkeypatch, tiny):
    monkeypatch.setattr(R, "_dip_run", lambda *a, **k: (_ for _ in ()).throw(ValueError("planted")))
    assert NR.main(dry(tmp_path, run0)) == 3
    assert "fresh reference run raised ValueError: planted" in _stopped(tmp_path, "5")["stop"]["message"]


def test_a_check_dollars_failure_on_a_nautilus_run_stops_the_rerun(run0, tmp_path, monkeypatch, tiny):
    real = DL.check_dollars
    seen = {"ref": 0, "nt": 0}

    def planted(result, bars, costs, tol=DL.USDC_TOL):
        if "after_swaps" in result.attrs:  # a Nautilus result (the reference engine records no after_swaps)
            seen["nt"] += 1
            raise DS.ConsistencyError("planted: the USDC fell by more than the order's USD")
        seen["ref"] += 1
        return real(result, bars, costs, tol)

    monkeypatch.setattr(DL, "check_dollars", planted)
    out = tmp_path / "out"
    assert NR.main(dry(out, run0)) == 3
    msg = _stopped(out, "5")["stop"]["message"]
    assert "fails its checks: ConsistencyError: planted" in msg and seen == {"ref": 1, "nt": 1}
    assert not (out / "rerun0" / "blocks").exists()  # the first block stopped: nothing returned


@pytest.mark.parametrize("error", [NautilusRunError("planted"), DS.ConsistencyError("planted")])
def test_a_nautilus_run_s_own_consistency_error_stops_the_rerun(run0, tmp_path, monkeypatch, tiny, error):
    monkeypatch.setattr(ND, "run", lambda *a, **k: (_ for _ in ()).throw(error))
    assert NR.main(dry(tmp_path, run0)) == 3
    assert "the Nautilus run's own check" in _stopped(tmp_path, "5")["stop"]["message"]


def test_a_failed_nautilus_run_is_logged_counted_and_makes_its_ceiling_missing(run0, tmp_path, monkeypatch, tiny):
    real = ND.run
    calls = {"n": 0}

    def flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("the engine fell over")
        return real(*a, **k)

    monkeypatch.setattr(ND, "run", flaky)
    assert NR.main(dry(tmp_path, run0)) == 0
    got = outputs(tmp_path)
    runs, failures = got["runs"], got["failures"]
    assert runs["status"].tolist() == ["failed", "failed", "ok", "ok", "ok"] and len(runs) == 5
    assert runs.loc[0, "error"] == "RuntimeError: the engine fell over" and runs.loc[0, "F_0"] == runs.loc[0, "F_ref"]
    assert "no total" in runs.loc[1, "error"]
    assert failures["run_id"].tolist() == runs["run_id"].tolist()[:2]
    assert "Traceback" in failures.loc[0, "traceback"] and "fell over" in failures.loc[0, "traceback"]
    rep = got["summary"]["report"]
    assert rep["ceilings"]["0.2"]["outcome"] == DS.MISSING and rep["point_4"]["top"] == DS.NO_STEADY
    assert rep["match"]["met"] is False and rep["match"]["failed"] == 2 and got["summary"]["failed_runs"] == 2


@pytest.mark.parametrize("how", ["lost", "twice"])
def test_a_lost_or_doubled_pair_stops_the_rerun_at_the_count(run0, tmp_path, monkeypatch, tiny, how):
    real = NR._block

    def lossy(pool, k):
        out = real(pool, k)
        if pool == "KRAKEN 2x 5000":
            runs = out["runs"]
            out["runs"] = runs.iloc[:-1] if how == "lost" else pd.concat([runs, runs], ignore_index=True)
        return out

    monkeypatch.setattr(NR, "_block", lossy)
    assert NR.main(dry(tmp_path, run0)) == 3
    msg = _stopped(tmp_path, "5")["stop"]["message"]
    assert ("lost ['2:KRAKEN:2x:5000" in msg) if how == "lost" else ("twice ['2:KRAKEN:2x:5000" in msg)
    assert len(pd.read_parquet(tmp_path / "rerun0" / "runs.parquet")) == (4 if how == "lost" else 6)


def test_a_bar_after_the_last_train_close_stops_the_rerun(run0, tmp_path, monkeypatch, tiny):
    def later(seed):
        inner = ORIGINAL_LOADER(seed)

        def loader(instrument, interval, start=None, end=None, catalog_dir=None):
            bars = inner(instrument, interval, start=start, end=end, catalog_dir=catalog_dir)
            extra = bars.iloc[[-1]].copy()
            extra.index = pd.DatetimeIndex([pd.Timestamp("2023-01-02", tz="UTC")], name="ts").as_unit("us")
            return pd.concat([bars, extra])

        return loader

    monkeypatch.setattr(R, "synthetic_bar_loader", later)
    assert NR.main(dry(tmp_path, run0)) == 3
    summary = _stopped(tmp_path, "3")
    assert "after the last train close" in summary["stop"]["message"] and "panels" not in summary


def test_a_request_past_the_last_train_close_is_refused_before_the_loader_is_asked(run0, tmp_path, monkeypatch, tiny):
    asked = []

    def spy(seed):
        inner = ORIGINAL_LOADER(seed)

        def loader(*a, **k):
            asked.append(k.get("end"))
            return inner(*a, **k)

        return loader

    monkeypatch.setattr(R, "synthetic_bar_loader", spy)
    monkeypatch.setattr(R, "LAST_CLOSE", pd.Timestamp("2023-01-02", tz="UTC"))  # load_panel asks one day more
    assert NR.main(dry(tmp_path, run0)) == 3
    assert "reaches past the last train close" in _stopped(tmp_path, "3")["stop"]["message"] and asked == []


def test_the_request_guard_by_hand():
    asked = []

    def inner(instrument, interval, start=None, end=None, catalog_dir=None):
        asked.append(end)
        return "bars"

    guard = NR.request_guard(inner)
    assert guard("X", "1d", end=pd.Timestamp("2023-01-01", tz="UTC")) == "bars"
    assert guard("X", "1d", end=pd.Timestamp("2023-01-01")) == "bars"  # naive reads as UTC
    for end in (None, pd.Timestamp("2023-01-01 00:00:00.000001", tz="UTC"), "2023-01-02", pd.Timestamp("2024-07-01")):
        with pytest.raises(HoldoutWindowError, match="reaches past the last train close"):
            guard("X", "1d", end=end)
    assert len(asked) == 2


def test_a_file_that_changes_during_the_rerun_stops_it(run0, tmp_path, monkeypatch, tiny):
    cfg = copy_config(tmp_path / "cfg")
    real = NR.run_blocks

    def edit(*a, **k):
        out = real(*a, **k)
        (cfg / "costs.yaml").write_text((cfg / "costs.yaml").read_text() + "\n# edited\n")
        return out

    monkeypatch.setattr(NR, "run_blocks", edit)
    out = tmp_path / "out"
    assert NR.main(dry(out, run0, "--config-dir", str(cfg))) == 3
    assert "a hashed file changed during the rerun" in _stopped(out, "5")["stop"]["message"]
    assert len(pd.read_parquet(out / "rerun0" / "runs.parquet")) == 5  # every pair logged before the stop


def test_run_0_s_records_changing_during_the_rerun_stop_it(run0, tmp_path, monkeypatch, tiny):
    zero = copy_run0(run0, tmp_path / "run0")
    real = NR.run_blocks

    def touch(*a, **k):
        out = real(*a, **k)
        (zero / "start.json").write_text((zero / "start.json").read_text() + " ")
        return out

    monkeypatch.setattr(NR, "run_blocks", touch)
    out = tmp_path / "out"
    assert NR.main(dry(out, zero)) == 3
    assert "run 0's records changed" in _stopped(out, "5")["stop"]["message"]


# ------------------------------------------------------------------------------------------- start guards


def _edit_start(zero: Path, fn) -> None:
    start = read_json(zero / "start.json")
    fn(start)
    (zero / "start.json").write_text(json.dumps(start))


@pytest.mark.parametrize(
    "case",
    ["workers", "rerun3", "rerun1", "exists", "runlog", "repo", "results", "seed", "norun0", "config", "labhash",
     "missing", "failed0", "real0", "count"],
)  # fmt: skip
def test_dry_refusals_write_nothing(run0, tmp_path, monkeypatch, capsys, case):
    monkeypatch.setattr(NR, "measure_throughput", lambda *a: pytest.fail("the timing ran"))
    out, zero, extra = tmp_path / "out", run0, []
    msg = {
        "workers": "--workers 0", "rerun3": "--rerun 3", "rerun1": "holds no start line of synthetic rerun 0",
        "exists": "a rerun is never resumed", "runlog": "already records synthetic rerun 0",
        "repo": "never writes into", "results": "never writes into", "seed": "run 0 ran on synthetic seed 7",
        "norun0": "cannot read run 0's records", "config": "['config/costs.yaml'] differ from run 0's",
        "labhash": "['lab/runner/dipsteady.py'] differ from run 0's", "missing": "run 0 holds no run",
        "failed0": "did not complete", "real0": "is not run 0 of buy-the-dip-steady on synthetic data",
        "count": "lists 21 lab/ and config/ files",
    }[case]  # fmt: skip
    args = None
    if case == "workers":
        args = dry(out, zero, workers=0)
    elif case == "rerun3":
        extra = ["--rerun", "3"]
    elif case == "rerun1":
        extra = ["--rerun", "1"]
    elif case == "exists":
        (out / "rerun0").mkdir(parents=True)
    elif case == "runlog":
        R.append_runlog(out / "tracked" / "RUNLOG.jsonl", {"rerun": 0, "data": "synthetic"})
    elif case == "repo":
        out = R.REPO / "nautilus-rerun-test-output"
    elif case == "results":
        out = R.DEFAULT_OUT / "nautilus-test"
    elif case == "seed":
        args = dry(out, zero, seed=8)
    elif case == "norun0":
        zero = tmp_path / "nowhere"
    elif case == "config":
        cfg = copy_config(tmp_path / "cfg")
        (cfg / "costs.yaml").write_text((cfg / "costs.yaml").read_text() + "\n# edited\n")
        extra = ["--config-dir", str(cfg)]
    else:
        zero = copy_run0(run0, tmp_path / "run0")
        if case == "labhash":
            _edit_start(zero, lambda s: s["file_hashes"].update({"lab/runner/dipsteady.py": "0" * 64}))
        elif case == "real0":
            _edit_start(zero, lambda s: s.update(data="real"))
        elif case == "count":
            _edit_start(zero, lambda s: s["file_hashes"].pop("lab/config.py"))
        else:
            table = pd.read_parquet(zero / "runs.parquet")
            rid = NR.expected_ids(NR.FAST)[7]
            if case == "missing":
                table = table[table["run_id"] != rid]
            else:
                table.loc[table["run_id"] == rid, "status"] = "failed"
            table.to_parquet(zero / "runs.parquet")
    before = {p: files(p) for p in (out, zero)}
    assert NR.main(args or dry(out, zero, *extra)) == 2
    assert msg in capsys.readouterr().err
    assert {p: files(p) for p in (out, zero)} == before
    if case in ("repo", "results"):
        assert not out.exists()


def test_a_dirty_tree_is_recorded_on_a_dry_run(run0, tmp_path, monkeypatch, tiny):
    monkeypatch.setattr(NR, "git_state", lambda: dict(DIRTY))
    assert NR.main(dry(tmp_path, run0)) == 0
    assert outputs(tmp_path)["start"]["git"] == DIRTY


def test_the_pinned_files_are_run_0_s_lab_and_config_files_and_moving_one_moves_the_config_hash(run0):
    hashes = read_json(run0 / "start.json")["file_hashes"]
    pinned = NR.pinned_hashes(hashes)
    assert sorted(pinned) == sorted(k for k in hashes if k.startswith(("lab/", "config/"))) and len(pinned) == 22
    assert {"lab/runner/dipsteady.py", "lab/runner/dollars.py", "lab/runner/dipbuy.py", "lab/validation/montecarlo.py",
            "config/costs.yaml", "config/risk_levels.yaml", "config/splits.yaml"} <= set(pinned)  # fmt: skip
    assert not {"pyproject.toml", "uv.lock"} & set(pinned)
    now = NR.all_hashes(pinned, None)
    for rel in ("lab/runner/nautilus_dollars.py", "research/buy-the-dip-steady/PLAN.md", "uv.lock"):
        moved = {**now, rel: "0" * 64}
        assert NR.config_hash(moved) != NR.config_hash(now)


# ------------------------------------------------------------------------------------------- a real rerun


def stand_in_plan(rows: str = "") -> str:
    return (
        "# buy-the-dip-steady (a stand-in plan written by the test)\n\n## 12. Protocol\n\n**Amendments**\n"
        f"- **N1 (2026-12-11)**: the NautilusTrader rerun.\n{rows}\n## 13. Allowed range\n\nThe values.\n"
    )


@pytest.fixture
def real_env(run0, monkeypatch, tmp_path):
    """Stand-ins for every folder a real rerun uses (results/.../nautilus, run 0's folder, data/catalog, the tracked
    folder and PLAN.md), the config read (a copy with the Steady budget 35 set by key), the git state, run 0's pinned
    SHA-256 (the stand-in's), section 3's panel hashes (the synthetic panels') and the timing. The catalog loader
    serves synthetic bars on purpose; NR.PLAN_GRID is TINY."""
    out, cat, here = tmp_path / "results" / "nautilus", tmp_path / "catalog", tmp_path / "here"
    here.mkdir()
    (here / "PLAN.md").write_text(stand_in_plan())
    cfg = copy_config(tmp_path / "cfg", budget_pct=35)
    zero = copy_run0(run0, tmp_path / "run0")

    def to_real(s):
        s.update(data="real", synthetic_seed=None)
        s["snapshot"] = {"snapshot_id": R.SNAPSHOT_ID, "bars_content_sha256": R.BARS_SHA256}
        for name in ("costs.yaml", "splits.yaml", "risk_levels.yaml"):
            s["file_hashes"][f"config/{name}"] = hashlib.sha256((cfg / name).read_bytes()).hexdigest()

    _edit_start(zero, to_real)
    for name, value in (("DEFAULT_OUT", out), ("DEFAULT_RUN0", zero), ("DEFAULT_CATALOG", cat),
                        ("TRACKED", here / "nautilus"), ("PLAN", here / "PLAN.md"), ("CONFIG_DIR", cfg),
                        ("PLAN_GRID", TINY)):  # fmt: skip
        monkeypatch.setattr(NR, name, value)
    monkeypatch.setattr(NR, "RUN0_START_SHA256", hashlib.sha256((zero / "start.json").read_bytes()).hexdigest())
    monkeypatch.setattr(NR, "RUN0_RUNS_SHA256", hashlib.sha256((zero / "runs.parquet").read_bytes()).hexdigest())
    monkeypatch.setattr(NR, "git_state", lambda: dict(CLEAN))
    monkeypatch.setattr(NR, "measure_throughput", lambda *a: dict(TINY_TIMING))
    real_limits = R.steady_limits
    monkeypatch.setattr(R, "steady_limits", lambda config_dir, synthetic: real_limits(config_dir or cfg, synthetic))
    for source, p in panels().items():
        monkeypatch.setitem(R.PANEL_HASHES, source, panel_hash(p))
    cat.mkdir()
    (cat / catalog.SNAPSHOT_FILE).write_text(json.dumps({"snapshot_id": R.SNAPSHOT_ID,
                                                         "bars_content_sha256": R.BARS_SHA256}))  # fmt: skip
    monkeypatch.setattr(catalog, "load_bars", ORIGINAL_LOADER(SEED))
    return {"out": out, "cat": cat, "here": here, "cfg": cfg, "run0": zero}


def test_a_real_rerun_on_stand_in_folders_runs_once_and_its_reruns_need_their_row(real_env, monkeypatch, capsys):
    monkeypatch.setattr(NR, "measure_throughput", lambda *a: {**TINY_TIMING, "cpu_minutes": 240.0})  # starts
    assert NR.main(["--workers", "1"]) == 0
    tracked = real_env["here"] / "nautilus"
    assert sorted(p.name for p in tracked.iterdir()) == ["RUNLOG.jsonl", "runs.csv.gz", "start.json", "summary.json"]
    summary = read_json(tracked / "summary.json")
    assert summary["status"] == "complete" and summary["report"]["match"]["met"] is True
    start = read_json(tracked / "start.json")
    assert start["data"] == "real" and start["snapshot"]["snapshot_id"] == R.SNAPSHOT_ID and start["budget"] == 0.35
    assert start["run0"]["start_sha256"] == NR.RUN0_START_SHA256 and start["risk_limits"]["max_drawdown_budget"] == 0.35
    rows = csv_rows((tracked / "runs.csv.gz").read_bytes())
    assert {r["snapshot_id"] for r in rows} == {R.SNAPSHOT_ID} and len(rows) == 5
    before = files(real_env["here"])
    assert NR.main(["--workers", "1"]) == 2 and "a rerun is never resumed" in capsys.readouterr().err
    assert NR.main(["--workers", "1", "--rerun", "1"]) == 2
    assert "lists no '- **N1 rerun 1' item" in capsys.readouterr().err and files(real_env["here"]) == before
    (real_env["here"] / "PLAN.md").write_text(stand_in_plan("- **N1 rerun 1 (2026-12-12)**: a crash.\n"))
    assert NR.main(["--workers", "1", "--rerun", "1"]) == 0
    assert sorted(p.name for p in (tracked / "rerun1").iterdir()) == ["runs.csv.gz", "start.json", "summary.json"]
    assert (tracked / "rerun1" / "runs.csv.gz").read_bytes() == (tracked / "runs.csv.gz").read_bytes()
    assert [(e.get("rerun"), e.get("event")) for e in R.runlog_entries(tracked / "RUNLOG.jsonl")] == [
        (0, None), (0, "complete"), (1, None), (1, "complete")
    ]  # fmt: skip


def test_a_real_rerun_with_other_bars_stops_at_section_3_s_panel_hash(real_env, monkeypatch):
    monkeypatch.setitem(R.PANEL_HASHES, "BINANCE", "0" * 64)
    monkeypatch.setattr(NR, "_block", lambda *a: pytest.fail("a pair ran"))
    assert NR.main(["--workers", "1"]) == 3
    summary = read_json(real_env["out"] / "rerun0" / "summary.json")
    assert summary["stop"]["rule"] == "2" and "BINANCE: panel hash" in summary["status"]
    assert sorted(p.name for p in (real_env["here"] / "nautilus").iterdir()) == ["RUNLOG.jsonl", "start.json"]


@pytest.mark.parametrize(
    "case",
    ["dirty", "out", "run0dir", "catalog", "config", "run0sha", "runs_sha", "snapshot", "bars", "budget30", "cpu",
     "run0snapshot"],
)  # fmt: skip
def test_real_refusals_write_nothing(real_env, monkeypatch, tmp_path, capsys, case):
    args = ["--workers", "1"]
    msg = {
        "dirty": "the git tree is dirty", "out": "a real rerun uses", "run0dir": "a real rerun uses",
        "catalog": "a real rerun uses", "config": "a real rerun reads config/ only", "run0sha": "is not the record",
        "runs_sha": "is not the record", "snapshot": "snapshot id", "bars": "bars hash",
        "budget30": "stop rule 8", "cpu": "above 240", "run0snapshot": "not the one run 0 read",
    }[case]  # fmt: skip
    snap = real_env["cat"] / catalog.SNAPSHOT_FILE
    if case == "dirty":
        monkeypatch.setattr(NR, "git_state", lambda: dict(DIRTY))
    elif case in ("out", "run0dir", "catalog"):
        flag = {"out": "--out-dir", "run0dir": "--run0-dir", "catalog": "--catalog-dir"}[case]
        args += [flag, str(tmp_path / "elsewhere")]
    elif case == "config":
        args += ["--config-dir", str(real_env["cfg"])]
    elif case == "run0sha":
        monkeypatch.setattr(NR, "RUN0_START_SHA256", NR.RUN0_START_SHA256[::-1])
    elif case == "runs_sha":
        monkeypatch.setattr(NR, "RUN0_RUNS_SHA256", NR.RUN0_RUNS_SHA256[::-1])
    elif case == "snapshot":
        snap.write_text(json.dumps({"snapshot_id": "0" * 16, "bars_content_sha256": R.BARS_SHA256}))
    elif case == "bars":
        snap.write_text(json.dumps({"snapshot_id": R.SNAPSHOT_ID, "bars_content_sha256": "0" * 64}))
    elif case == "budget30":
        set_steady_budget(real_env["cfg"], 30)
        _edit_start(real_env["run0"], lambda s: s["file_hashes"].update(
            {"config/risk_levels.yaml": hashlib.sha256((real_env["cfg"] / "risk_levels.yaml").read_bytes()).hexdigest()}
        ))  # fmt: skip
        monkeypatch.setattr(NR, "RUN0_START_SHA256",
                            hashlib.sha256((real_env["run0"] / "start.json").read_bytes()).hexdigest())  # fmt: skip
    elif case == "cpu":
        monkeypatch.setattr(NR, "measure_throughput", lambda *a: {**TINY_TIMING, "cpu_minutes": 240.000001})
    elif case == "run0snapshot":
        _edit_start(real_env["run0"], lambda s: s["snapshot"].update(snapshot_id="0" * 16))
        monkeypatch.setattr(NR, "RUN0_START_SHA256",
                            hashlib.sha256((real_env["run0"] / "start.json").read_bytes()).hexdigest())  # fmt: skip
    before = files(real_env["here"])
    assert NR.main(args) == 2
    assert msg in capsys.readouterr().err
    assert not real_env["out"].exists() and files(real_env["here"]) == before


# ------------------------------------------------------------------------------------------- the timing


def test_time_writes_its_projection_to_a_scratch_folder_only(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(NR, "measure_throughput", lambda *a: dict(TINY_TIMING))
    assert NR.main(["--time", "--out-dir", str(tmp_path)]) == 0
    assert read_json(tmp_path / "timing.json")["timing"] == TINY_TIMING
    assert NR.main(["--time", "--out-dir", str(R.REPO / "nr-timing-test")]) == 2
    assert not (R.REPO / "nr-timing-test").exists()
    assert NR.main(["--time", "--synthetic", "7", "--out-dir", str(tmp_path / "x")]) == 2
    capsys.readouterr()


def test_the_projection_counts_n1_s_list():
    got = NR.measure_throughput({"min_cash": 0.20, "max_coin": 0.60}, None, 1)
    s = got["seconds"]
    assert set(s) == {"default", "deepest", "dca", "mc"} and all(v > 0 for v in s.values())
    assert got["counts"]["total"] == 6114 and got["counts"]["decision_dips"] == 1568
    want = (3008 * (s["default"] + s["deepest"]) + 98 * s["dca"] + 1568 * s["mc"]) / 60
    assert got["cpu_minutes"] == pytest.approx(want, rel=1e-12)


# ------------------------------------------------------------------------------------------- more stops and refusals


def test_panels_unlike_run_0_s_stop_the_rerun(run0, tmp_path, tiny):
    zero = copy_run0(run0, tmp_path / "run0")
    _edit_start(zero, lambda s: s["panels"]["BINANCE"].update(hash="0" * 64))
    out = tmp_path / "out"
    assert NR.main(dry(out, zero)) == 3
    summary = _stopped(out, "2")
    assert "BINANCE: rows 1963 and panel hash" in summary["stop"]["message"] and "panels" in summary


def test_a_nautilus_fee_off_the_cost_model_stops_the_rerun(run0, tmp_path, monkeypatch, tiny):
    """Nautilus books each fee to 12 decimals (about 5e-13 USD off the model on the first fills); with the bound
    set to 0 the check fires, so it is read on every run."""
    monkeypatch.setattr(NR, "LEG_COST_TOL", 0.0)
    assert NR.main(dry(tmp_path, run0)) == 3
    assert "USD off the cost model" in _stopped(tmp_path, "5")["stop"]["message"]


def test_a_crash_is_recorded_and_raised(run0, tmp_path, monkeypatch, tiny):
    monkeypatch.setattr(NR, "report", lambda *a: (_ for _ in ()).throw(RuntimeError("planted crash")))
    with pytest.raises(RuntimeError, match="planted crash"):
        NR.main(dry(tmp_path, run0))
    summary = read_json(tmp_path / "rerun0" / "summary.json")
    assert summary["status"] == "crashed: RuntimeError: planted crash" and "Traceback" in summary["traceback"]
    assert [e.get("event") for e in R.runlog_entries(tmp_path / "tracked" / "RUNLOG.jsonl")] == [None, "crashed"]
    assert len(pd.read_parquet(tmp_path / "rerun0" / "runs.parquet")) == 5  # every pair kept


def test_a_timing_that_fails_refuses_the_start(run0, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ND, "run", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no engine")))
    assert NR.main(dry(tmp_path, run0)) == 2
    assert "the timing failed: RuntimeError: no engine" in capsys.readouterr().err and files(tmp_path) == {}


@pytest.mark.parametrize("case", ["twice", "nohashes"])
def test_a_run_0_record_that_does_not_read_is_refused(run0, tmp_path, capsys, tiny, case):
    zero = copy_run0(run0, tmp_path / "run0")
    if case == "twice":
        table = pd.read_parquet(zero / "runs.parquet")
        one = table[table["run_id"] == NR.expected_ids(TINY)[0]]
        pd.concat([table, one], ignore_index=True).to_parquet(zero / "runs.parquet")
    else:
        _edit_start(zero, lambda s: s.pop("file_hashes"))
    out = tmp_path / "out"
    assert NR.main(dry(out, zero)) == 2
    assert {"twice": "holds a run id of the list twice", "nohashes": "holds no file_hashes"}[case] in (
        capsys.readouterr().err
    )
    assert not out.exists()


def test_an_order_usd_of_another_kind_is_a_gap(pair):
    ref, nt = pair["ref"], pair["nt"]
    usd = np.asarray(nt.attrs["order_usd"], dtype=float).copy()
    i = [k for k, x in enumerate(nt.attrs["order_kinds"]) if x == "target"][0]
    usd[i] = 0.0  # a target order logged with a dollar amount
    assert NR.leg_usd_gap(ref, _with(nt, order_usd=usd), 500.0) == math.inf
    orders = np.asarray(nt.attrs["orders"]).copy()
    orders[1] += 1
    assert math.isnan(NR.leg_usd_gap(ref, _with(nt, orders=orders), 500.0))


def test_every_nautilus_run_gets_its_fill_checks_at_the_runner_s_tolerances(run0, tmp_path, monkeypatch, tiny):
    """dollars.check_dollars at USDC_TOL and dollars.check_book at nautilus.TOL plus the run's unit-step bound, on
    every Nautilus run; the reference runs get run.py's checks (no book)."""
    seen = []
    real_dollars, real_book = DL.check_dollars, DL.check_book

    def dollars(result, bars, costs, tol=DL.USDC_TOL):
        seen.append(("dollars", "after_swaps" in result.attrs, tol))
        return real_dollars(result, bars, costs, tol)

    def book(result, bars, costs, tol=1e-12):
        bound = float(np.max(ND.unit_step_bound(result, bars, costs.capital_usd)))
        seen.append(("book", "after_swaps" in result.attrs, tol == ND.TOL + bound))
        return real_book(result, bars, costs, tol)

    monkeypatch.setattr(DL, "check_dollars", dollars)
    monkeypatch.setattr(DL, "check_book", book)
    assert NR.main(dry(tmp_path, run0)) == 0
    assert seen.count(("dollars", True, DL.USDC_TOL)) == 5 and seen.count(("dollars", False, DL.USDC_TOL)) == 5
    assert seen.count(("book", True, True)) == 5 and len(seen) == 15
    runs = outputs(tmp_path)["runs"]
    by_id = dict(zip(runs["run_id"], runs.to_dict("records"), strict=True))
    for row in runs.to_dict("records"):
        if row["kind"] == "dca":
            dip = by_id[row["run_id"].replace(":dca:", ":dip:")]
            assert row["total_nt"] == dip["ordered_usd"]  # the Nautilus twin's total is its own dip run's
            assert dip["T_dca"] == dip["v_end"] / row["v_end"] - 1.0


# ---------------------------------------------------------------------- TESTING.md #107: what rerun 0 stopped on


@pytest.fixture(scope="module")
def booked():
    """TESTING.md #107's case on synthetic bars: Kraken window 0, ceiling 0.10, start C, the default ladder, 500 USD at
    1x. Nautilus books each fee to 12 decimals, and its cost column is its booked commission over its own V_open, so
    holdmix.money_metrics' bit-level identity of the fees with the cost column fails here, as it did in rerun 0."""
    ps = panels()
    first, last = {k: (a, z) for k, a, z in P.rolling_windows("KRAKEN")}[0]
    piece = H.window_slice(ps["KRAKEN"], first, last, missing=H.MISSING_CLOSES["KRAKEN"])
    start = R.start_of(0.10, "C")
    sig = DS.window_signal(DS.dip_signal(ps["KRAKEN"], start[1]), piece.index)
    costs = R.cost_models(None)[("1x", 500.0)]
    lim = {"min_cash": 0.20, "max_coin": 0.60}
    ref = DS.run_dip(DEFAULT, start, 0.10, DS.TRIM, piece, costs, sig, lim)
    nt = ND.run(DS.run_dip, DEFAULT, start, 0.10, DS.TRIM, piece, costs, sig, lim)
    return {"ref": ref, "nt": nt, "piece": piece, "sig": sig, "costs": costs, "lim": lim}


def test_a_nautilus_run_s_fees_are_its_own_bookings_and_need_no_bit_level_identity(booked):
    nt, costs, sig = booked["nt"], booked["costs"], booked["sig"]
    fills, usd_log = nt.attrs["fills"], nt.attrs["fills_usd"]
    gas = costs.gas_usd_per_trade
    model = [u * costs.rate(u) + gas for u in fills["usd"].tolist()]
    priced = nt.copy()
    priced.attrs = {**nt.attrs, "fills": fills.assign(cost=model)}
    with pytest.raises(H.ConsistencyError, match="differ from the cost column"):  # the old reading: rerun 0's stop
        H.money_metrics(priced, costs)
    booked_fees = usd_log["commission_usd"].tolist()
    assert booked_fees != model and max(abs(b - m) for b, m in zip(booked_fees, model, strict=True)) <= 1e-12
    NR.nautilus_checks(nt, booked["piece"], costs, booked["lim"], sig, None)
    got = NR.nautilus_measures(nt, costs, sig)
    # Nautilus's own fees by hand: each leg's booked fee over its row's V_open, V_open = the row's commissions over
    # the cost column (both Nautilus's)
    rows = [int(np.flatnonzero(nt.index == ts)[0]) for ts in usd_log["ts"]]
    cost = nt["cost"].tolist()
    on_row = {t: math.fsum(c for r, c in zip(rows, booked_fees, strict=True) if r == t) for t in set(rows)}
    later = [(c, on_row[t] / cost[t]) for t, c in zip(rows, booked_fees, strict=True) if t >= 2]
    years = 365.0 / ((nt.index[-1] - nt.index[0]).total_seconds() / 86400.0)
    assert got["fees_pct_per_year"] == pytest.approx(100.0 * years * math.fsum((c - gas) / v for c, v in later), rel=1e-12)
    assert got["gas_pct_per_year"] == pytest.approx(100.0 * years * math.fsum(gas / v for _, v in later), rel=1e-12)
    assert got["first_cost_pct"] == 100.0 * cost[1]
    assert got["leg_cost_gap_usd"] == max(abs(b - m) for b, m in zip(booked_fees, model, strict=True))
    equity = np.cumprod(1.0 + nt["ret"].to_numpy()[1:])
    assert got["F"] == pytest.approx(-float(np.min(equity / np.maximum.accumulate(np.maximum(equity, 1.0)) - 1.0)), abs=1e-15)
    assert got["fixes"] == [str(r) for r in nt.attrs["reasons"]].count("limit") >= 1
    ref = DS.run_measures(booked["ref"], costs, sig)  # the engines agree on the fees to round-off
    for key in ("fees_pct_per_year", "gas_pct_per_year", "first_cost_pct", "held_share", "fixes"):
        assert got[key] == pytest.approx(ref[key], rel=1e-9), key


def _straddle(breached) -> tuple[float, float]:
    """Weights (x, y) that the breach test passes in full precision and fails once rounded to 12 decimals, as the step
    sees them on Nautilus: the fix floor is a round number, so its line sits on the 12-decimal grid (up to round-off)
    and a weight up to 5e-13 below it rounds onto it."""
    for k in range(50):
        y = round(0.03 + 0.000137 * k, 12)
        grid = [round(round(0.100000001 - y, 12) + j * 1e-12, 12) for j in range(-3, 4)]
        hi = next(g for g in grid if breached((g, y)))
        for step in range(1, 50):
            x = hi - step * 1e-14
            if round(x, 12) == hi and not breached((x, y)):
                return x, y
    raise AssertionError("no straddling weights found")


def test_check_run_reads_the_weights_as_the_step_saw_them_on_nautilus(pair, monkeypatch):
    nt = pair["nt"]
    ceiling = nt.attrs["ceiling"]
    breached = DS._breach_test(ceiling["fix_floor"], nt.attrs["limits"]["max_coin"])
    reasons = [str(r) for r in nt.attrs["reasons"]]
    orders = np.asarray(nt.attrs["orders"]).tolist()
    fix_at = [t for t, r in zip(orders, reasons, strict=True) if r == "limit"]
    x, y = _straddle(breached)
    assert breached((round(x, 12), round(y, 12))) and not breached((x, y))
    bent = nt.copy()
    bent.attrs = dict(nt.attrs)
    t = fix_at[0]  # a fix the step decided on weights its 12 decimals put on the line, while the columns sit below it
    bent.loc[bent.index[t], "w_BTC"], bent.loc[bent.index[t], "w_ETH"] = x, y
    with pytest.raises(DS.ConsistencyError, match="a breach of the fix floor and a fix do not go together"):
        DS.check_run(bent)  # full precision: what the step never saw
    DS.check_run(NR.seen_weights(bent))  # 12 decimals, as the step decided on Nautilus
    seen = []
    real = DS.check_run
    monkeypatch.setattr(DS, "check_run", lambda res: (seen.append(res), real(res))[1])
    NR.nautilus_checks(nt, pair["piece"], pair["costs"], pair["lim"], pair["sig"], None)
    (got,) = seen
    for col in ("w_BTC", "w_ETH"):
        assert got[col].tolist() == [round(w, 12) for w in nt[col].tolist()]
    assert got["ret"].tolist() == nt["ret"].tolist() and got.attrs is not nt.attrs


def test_a_fee_nautilus_booked_off_the_model_moves_the_fees_a_year_by_its_share(booked):
    """The fees a year and the first buy's cost are Nautilus's bookings, not the cost model's: a fee booked 5e-10 USD
    above the model (inside LEG_COST_TOL) on the first buy and on a later leg moves them by exactly that fee's share."""
    nt, costs, sig = booked["nt"], booked["costs"], booked["sig"]
    usd_log, cost = nt.attrs["fills_usd"], nt["cost"].to_numpy().copy()
    rows = [int(np.flatnonzero(nt.index == ts)[0]) for ts in usd_log["ts"]]
    commission = usd_log["commission_usd"].to_numpy().copy()
    v_row = {t: math.fsum(commission[[r == t for r in rows]]) / cost[t] for t in set(rows)}
    legs = [rows.index(1), next(i for i, r in enumerate(rows) if r >= 2)]
    delta = 5e-10
    for i in legs:
        commission[i] += delta
        cost[rows[i]] += delta / v_row[rows[i]]
    bent = nt.copy()
    bent["cost"] = cost
    bent.attrs = {**nt.attrs, "fills_usd": usd_log.assign(commission_usd=commission)}
    before, got = NR.nautilus_measures(nt, costs, sig), NR.nautilus_measures(bent, costs, sig)
    years = 365.0 / ((nt.index[-1] - nt.index[0]).total_seconds() / 86400.0)
    v = v_row[rows[legs[1]]]
    assert got["fees_pct_per_year"] - before["fees_pct_per_year"] == pytest.approx(100.0 * years * delta / v, rel=1e-3)
    assert got["gas_pct_per_year"] == pytest.approx(before["gas_pct_per_year"], rel=1e-12)
    assert got["first_cost_pct"] == 100.0 * cost[1] != before["first_cost_pct"]
    gas = costs.gas_usd_per_trade
    model = [u * costs.rate(u) + gas for u in nt.attrs["fills"]["usd"].tolist()]
    assert got["leg_cost_gap_usd"] == max(abs(b - m) for b, m in zip(commission, model, strict=True)) >= delta - 1e-12
    for key in ("F", "held_share", "fixes", "v_end", "orders"):  # nothing else reads the fees
        assert got[key] == before[key], key
