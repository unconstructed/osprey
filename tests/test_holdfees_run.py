"""The hold-mix-fees study script (``research/hold-mix-fees/run.py``) against PLAN.md sections 3, 7, 11, 13 and 14
and the 15.3 list: the pins and counts, the start guards (stop rule 11 on stand-in configs), the start record before
any bar, every run logged and checked (the minimum check on every run, the book on every 9th), the consistency stops
(the M0 identity, the limit-only parity, the 4.5 path check, the HMC cross-check), and every reported number
recomputed from ``runs.parquet`` by code written here. SYNTHETIC data only: every run is a ``--synthetic`` dry run in
``tmp_path``; the real catalog loader fails the test if reached; real-data guards run on stand-ins for every folder
and config a real run reads (TESTING.md #48, #55, #59)."""

from __future__ import annotations

import gzip
import importlib.util
import io
import json
import math
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from test_portfolio import set_steady_budget, steady_lines

from lab.config import CONFIG_DIR
from lab.data import catalog
from lab.runner import holdmin as M
from lab.runner import holdmix as H

STUDY_DIR = Path(__file__).resolve().parents[1] / "research" / "hold-mix-fees"
NAME = "hold_mix_fees_run"
if NAME not in sys.modules:
    _spec = importlib.util.spec_from_file_location(NAME, STUDY_DIR / "run.py")
    _mod = importlib.util.module_from_spec(_spec)
    sys.modules[NAME] = _mod
    _spec.loader.exec_module(_mod)
R = sys.modules[NAME]
SEED = 7
CLEAN = {"commit": "abc", "dirty": False, "changes": []}
TINY_TIMING = {
    "reps": 1,
    "cases": [],
    "cpu_minutes": 1.0,
    "wall_minutes_on_4_workers": 0.25,
    "limit_cpu_minutes": 300.0,
}
TINY = R.Grid(
    mixes=((0.5, 0.5),),
    bands=(0.30,),
    caps=(None, 2),
    books=(500.0, 5000.0),
    costs=H.COST_LABELS,
    windows={"KRAKEN": (0,), "BINANCE": (59,)},
    name="tiny",
)
DECIDE = R.Grid(
    mixes=((0.5, 0.5),),
    bands=H.BANDS,
    caps=H.CAPS,
    books=H.BOOKS,
    costs=H.COST_LABELS,
    windows={"KRAKEN": (0, 30), "BINANCE": (8, 40)},
    name="decide",
)


def _refuse_real_bars(*args, **kwargs):
    raise AssertionError("a test reached the real catalog loader")


@pytest.fixture(autouse=True)
def no_real_bars(monkeypatch):
    monkeypatch.setattr(catalog, "load_bars", _refuse_real_bars)
    monkeypatch.setattr(R, "measure_throughput", lambda *a, **k: dict(TINY_TIMING))


@pytest.fixture
def tiny(monkeypatch):
    monkeypatch.setattr(R, "FAST", TINY)


def dry(out: Path, *extra: str, workers: int = 1) -> list[str]:
    return ["--synthetic", str(SEED), "--fast", "--out-dir", str(out), "--workers", str(workers), *extra]


def copy_config(dst: Path) -> Path:
    dst.mkdir(parents=True)
    for name in ("costs.yaml", "splits.yaml", "risk_levels.yaml"):
        shutil.copy(CONFIG_DIR / name, dst / name)
    return dst


def set_steady_key(cfg: Path, key: str, value: str) -> None:
    """Write ``<key>: <value>`` into the steady entry of ``cfg/risk_levels.yaml`` (replacing the key's line, or
    adding it), whatever the copy held (#55)."""
    path = cfg / "risk_levels.yaml"
    lines = path.read_text().splitlines(keepends=True)
    span = steady_lines(lines)
    hits = [i for i in span if lines[i].lstrip().startswith(f"{key}:")]
    new = f"  {key}: {value}\n"
    if hits:
        lines[hits[0]] = new
    else:
        lines.insert(span.stop, new)
    path.write_text("".join(lines))


def drop_steady_key(cfg: Path, key: str) -> None:
    """Remove ``<key>:`` from the steady entry of ``cfg/risk_levels.yaml`` (it must be there exactly once)."""
    path = cfg / "risk_levels.yaml"
    lines = path.read_text().splitlines(keepends=True)
    hits = [i for i in steady_lines(lines) if lines[i].lstrip().startswith(f"{key}:")]
    assert len(hits) == 1, hits
    del lines[hits[0]]
    path.write_text("".join(lines))


def as_section_13(cfg: Path) -> Path:
    """A stand-in config whose steady entry reads as section 13 needs, set by key."""
    set_steady_budget(cfg, "35")
    set_steady_key(cfg, "min_cash_pct", "20")
    set_steady_key(cfg, "max_coin_pct", "60")
    set_steady_key(cfg, "hold_mix_max_rebalances_per_30d", "2")
    set_steady_key(cfg, "hold_mix_rebalances_per_30d_choices", "[1, 2, 4, 8, none]")
    return cfg


def real_folders(monkeypatch, tmp_path: Path):
    """Stand-ins for results/hold-mix-fees, data/catalog, config/ and this study's folder (#48)."""
    out, cat, here = tmp_path / "results" / "hold-mix-fees", tmp_path / "data" / "catalog", tmp_path / "here"
    cfg = as_section_13(copy_config(tmp_path / "config"))
    here.mkdir()
    (here / "PLAN.md").write_text("**Amendments.**\n")
    monkeypatch.setattr(R, "DEFAULT_OUT", out)
    monkeypatch.setattr(R, "DEFAULT_CATALOG", cat)
    monkeypatch.setattr(R, "HERE", here)
    monkeypatch.setattr(R, "PLAN", here / "PLAN.md")
    real_settings = (
        R.steady_settings
    )  # a real run reads config/ only: its Steady values come from the stand-in
    monkeypatch.setattr(
        R, "steady_settings", lambda config_dir, synthetic: real_settings(config_dir or cfg, synthetic)
    )
    monkeypatch.setattr(R, "git_state", lambda repo=R.REPO: dict(CLEAN))
    hmc = tmp_path / "hmc_runs.csv"
    hmc.write_text("label\n")
    monkeypatch.setattr(R, "HMC_CSV", hmc)
    return out, cat, cfg


def write_snapshot(cat: Path, bars_hash: str = R.BARS_SHA256, snapshot_id: str = R.SNAPSHOT_ID) -> None:
    cat.mkdir(parents=True, exist_ok=True)
    (cat / catalog.SNAPSHOT_FILE).write_text(
        json.dumps({"snapshot_id": snapshot_id, "bars_content_sha256": bars_hash})
    )


def real_args(out: Path, cat: Path, cfg: Path) -> list[str]:
    """A real run's arguments: no ``--config-dir`` (a real run refuses one); ``cfg`` reaches it through
    ``steady_settings`` (``real_folders``)."""
    return ["--out-dir", str(out), "--catalog-dir", str(cat), "--workers", "1"]


def read_csv_gz(path: Path) -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(gzip.decompress(path.read_bytes())), dtype={"cap": str})


# ------------------------------------------------------------------------------------ pins and counts


def test_the_plan_s_counts():
    t = R.expected_counts(R.PLAN_GRID)["total"]
    assert {
        k: t[k]
        for k in (
            "grid_rolling",
            "grid_full",
            "limit_only",
            "other",
            "m0",
            "x_rolling",
            "x_full",
            "x_limit_only",
        )
    } == {
        "grid_rolling": 762_048,
        "grid_full": 27_216,
        "limit_only": 18_468,
        "other": 108_864,
        "m0": 136_080,
        "x_rolling": 60_480,
        "x_full": 2_160,
        "x_limit_only": 6_156,
    }
    assert t["runs"] == 1_121_472 and (t["m0_identity"], t["limit_parity"], t["checks"]) == (
        68_040,
        3_078,
        71_118,
    )
    assert t["csv"] == 13_608 + 27_216 + 3_888 + 1_944 + 2_268 + 1_080 + 2_160 + 1_296 == 53_460
    assert t["runs_365"] + t["runs_full"] == t["runs"] and t["checks_365"] + t["checks_full"] == t["checks"]
    assert R.PLAN_GRID.decidable and not R.FAST.decidable


def test_the_pins_and_the_hashed_files(tmp_path):
    assert (R.SNAPSHOT_ID, R.BARS_SHA256[:12], R.CPU_MINUTES_MAX) == (
        "6914f1d7a5c206c8",
        "c67450287f71",
        300.0,
    )
    assert R.ROWS == {"KRAKEN": 2190, "BINANCE": 1963} and R.MIN == 10.0 and R.BOOK_EVERY == 9
    assert R.STEADY_EXPECTED == {
        "min_cash": 0.20,
        "max_coin": 0.60,
        "budget": 0.35,
        "limit": 2,
        "choices": [1, 2, 4, 8, "none"],
    }
    listed = {
        "research/hold-mix-fees/PLAN.md",
        "research/hold-mix-fees/run.py",
        "lab/runner/holdmin.py",
        "lab/runner/keep.py",
        "lab/runner/holdmix.py",
        "lab/runner/dollars.py",
        "lab/runner/portfolio.py",
        "lab/runner/reference.py",
        "lab/runner/interface.py",
        "lab/runner/steady.py",
        "lab/data/panel.py",
        "lab/data/catalog.py",
        "lab/data/external.py",
        "lab/config.py",
        "config/costs.yaml",
        "config/splits.yaml",
        "config/risk_levels.yaml",
        "pyproject.toml",
        "uv.lock",
    }
    paths = set(R.frozen_paths())
    assert listed <= paths and all(p.startswith("lab/validation/") for p in paths - listed)
    assert not any("nautilus" in p or p == "lab/costs/fees.py" for p in paths)
    cfg = copy_config(tmp_path / "cfg")
    base = R.config_hash(R.file_hashes(cfg))
    (cfg / "costs.yaml").write_text((cfg / "costs.yaml").read_text() + "\n# x\n")
    assert R.config_hash(R.file_hashes(cfg)) != base
    assert R.pinned_values()["readings"] == M.READINGS_PINNED


def test_the_snapshot_pins(tmp_path):
    assert R.read_snapshot(tmp_path / "nowhere", synthetic=True)["snapshot_id"] == "synthetic"
    with pytest.raises(R.Refusal, match="cannot read"):
        R.read_snapshot(tmp_path / "nowhere", synthetic=False)
    write_snapshot(tmp_path, bars_hash="0" * 64)
    with pytest.raises(R.Refusal, match="bars hash"):
        R.read_snapshot(tmp_path, synthetic=False)
    write_snapshot(tmp_path, snapshot_id="1746a21b75683e76")
    with pytest.raises(R.Refusal, match="is not 6914f1d7a5c206c8"):
        R.read_snapshot(tmp_path, synthetic=False)
    write_snapshot(tmp_path)
    assert R.read_snapshot(tmp_path, synthetic=False)["snapshot_id"] == R.SNAPSHOT_ID


@pytest.mark.parametrize(
    "key, value, field",
    [
        ("min_cash_pct", "25", "min_cash"),
        ("max_coin_pct", "55", "max_coin"),
        ("max_drawdown_budget_pct", "TBD", "budget"),
        ("max_drawdown_budget_pct", "30", "budget"),
        ("hold_mix_max_rebalances_per_30d", "4", "limit"),
        ("hold_mix_max_rebalances_per_30d", "'2'", "limit"),
        ("hold_mix_max_rebalances_per_30d", "true", "limit"),
        ("hold_mix_rebalances_per_30d_choices", "[1, 2, 4, 8]", "choices"),
        ("hold_mix_rebalances_per_30d_choices", "[1, 2, 4, 8, 16]", "choices"),
        ("hold_mix_rebalances_per_30d_choices", "[1, 2.0, 4, 8, none]", "choices"),
    ],
)
def test_stop_rule_11_on_stand_in_configs(tmp_path, key, value, field):
    cfg = as_section_13(copy_config(tmp_path / "cfg"))
    good = R.steady_settings(cfg, synthetic=False)
    assert good["as_section_13"] and good["app_limit"] == 2 and good["budget"] == 0.35
    if key == "max_drawdown_budget_pct":
        set_steady_budget(cfg, value)
    else:
        set_steady_key(cfg, key, value)
    with pytest.raises(R.Refusal, match=f"stop rule 11: the steady entry reads {{'{field}'"):
        R.steady_settings(cfg, synthetic=False)
    rec = R.steady_settings(cfg, synthetic=True)  # a dry run records it
    assert not rec["as_section_13"] and field in rec["differs"]
    if field == "limit" and value != "4":
        assert rec["app_limit"] is None
    if value == "TBD":
        assert rec["budget"] is None


@pytest.mark.parametrize("key", ["min_cash_pct", "max_coin_pct"])
def test_a_steady_entry_without_its_limits_never_runs(tmp_path, key):
    cfg = copy_config(tmp_path / "cfg")
    drop_steady_key(cfg, key)
    for synthetic in (True, False):
        with pytest.raises(R.Refusal, match="must set both min_cash_pct and max_coin_pct"):
            R.steady_settings(cfg, synthetic=synthetic)
    set_steady_key(cfg, key, "TBD")
    with pytest.raises(R.Refusal, match="does not read"):
        R.steady_settings(cfg, synthetic=True)


# --------------------------------------------------------------------------------------------- the guards


def test_the_start_guards_refuse_and_write_nothing(tmp_path, monkeypatch, tiny, capsys):
    assert R.main(["--fast", "--out-dir", str(tmp_path / "x")]) == 2
    assert R.main(dry(tmp_path / "x", "--amendment", "0")) == 2
    assert R.main(["--synthetic", "7", "--fast", "--out-dir", str(tmp_path / "x"), "--workers", "0"]) == 2
    capsys.readouterr()
    for out in (R.DEFAULT_OUT, STUDY_DIR / "scratch", R.REPO / "scratch-dry"):
        assert R.main(dry(out)) == 2 and "never writes into" in capsys.readouterr().err
    assert R.main(["--time", "--fast", "--out-dir", str(tmp_path / "t")]) == 2
    assert not (tmp_path / "x").exists() and not (STUDY_DIR / "scratch").exists()
    assert not (R.REPO / "scratch-dry").exists() and not (tmp_path / "t").exists()
    out, cat, cfg = real_folders(monkeypatch, tmp_path)
    write_snapshot(cat)
    capsys.readouterr()
    assert R.main(["--out-dir", str(tmp_path / "other"), "--catalog-dir", str(cat), "--workers", "1"]) == 2
    assert "a real run writes only to" in capsys.readouterr().err
    assert R.main(real_args(out, cat, cfg) + ["--config-dir", str(cfg)]) == 2
    assert "reads config/ only" in capsys.readouterr().err
    assert R.main(["--out-dir", str(out), "--catalog-dir", str(tmp_path / "cat2"), "--workers", "1"]) == 2
    assert "reads only" in capsys.readouterr().err
    assert R.main(real_args(out, cat, cfg) + ["--fast"]) == 2
    monkeypatch.setattr(
        R, "git_state", lambda repo=R.REPO: {"commit": "abc", "dirty": True, "changes": ["?? x"]}
    )
    capsys.readouterr()
    assert R.main(real_args(out, cat, cfg)) == 2 and "the git tree is dirty" in capsys.readouterr().err
    assert not out.exists() and not (R.HERE / "RUNLOG.jsonl").exists()


def test_a_real_start_reads_the_pins_stop_rule_11_and_the_projection(tmp_path, monkeypatch, capsys):
    out, cat, cfg = real_folders(monkeypatch, tmp_path)
    write_snapshot(cat, bars_hash="0" * 64)
    assert R.main(real_args(out, cat, cfg)) == 2 and "bars hash" in capsys.readouterr().err
    write_snapshot(cat)
    set_steady_key(cfg, "hold_mix_max_rebalances_per_30d", "4")
    assert R.main(real_args(out, cat, cfg)) == 2 and "stop rule 11" in capsys.readouterr().err
    set_steady_key(cfg, "hold_mix_max_rebalances_per_30d", "2")
    monkeypatch.setattr(R, "measure_throughput", lambda *a, **k: {**TINY_TIMING, "cpu_minutes": 300.0001})
    assert R.main(real_args(out, cat, cfg)) == 2 and "stop rule 9" in capsys.readouterr().err
    monkeypatch.setattr(R, "HMC_CSV", tmp_path / "missing.csv")
    assert R.main(real_args(out, cat, cfg)) == 2 and "runs.csv" in capsys.readouterr().err
    assert not out.exists()
    monkeypatch.setattr(R, "HMC_CSV", tmp_path / "hmc_runs.csv")
    monkeypatch.setattr(R, "measure_throughput", lambda *a, **k: {**TINY_TIMING, "cpu_minutes": 300.0})
    monkeypatch.setattr(
        R, "load_study_panel", lambda *a, **k: (_ for _ in ()).throw(R.Stop("5", "stand-in: no bars"))
    )
    assert (
        R.main(real_args(out, cat, cfg)) == 3
    )  # exactly 300 starts: the start record, then the (stand-in) data stop
    start = json.loads((out / "run0" / "start.json").read_text())
    assert (
        start["steady"]["as_section_13"]
        and start["minimum_usd"] == 10.0
        and start["readings"] == json.loads(json.dumps(M.READINGS_PINNED))
    )
    assert start["hmc_runs_csv_sha256"] == R.sha256_file(tmp_path / "hmc_runs.csv")
    assert start["snapshot"]["snapshot_id"] == R.SNAPSHOT_ID


def test_time_writes_its_projection_to_a_scratch_folder(tmp_path, monkeypatch):
    monkeypatch.undo()
    monkeypatch.setattr(catalog, "load_bars", _refuse_real_bars)
    monkeypatch.setattr(R, "A0_REPS", 1)
    assert R.main(["--time", "--out-dir", str(tmp_path / "t")]) == 0
    t = json.loads((tmp_path / "t" / "timing.json").read_text())["timing"]
    assert t["cpu_minutes"] > 0 and len(t["cases"]) == 12 and t["limit_cpu_minutes"] == 300.0
    n = R.expected_counts(R.PLAN_GRID)["total"]
    per = t["seconds_per_run"]
    assert t["cpu_minutes"] == pytest.approx(
        ((n["runs_365"] + n["checks_365"]) * per["365"] + (n["runs_full"] + n["checks_full"]) * per["2190"])
        / 60
    )


# ------------------------------------------------------------------------------------------ a tiny dry run


@pytest.fixture(scope="module")
def tiny_run(tmp_path_factory):
    out = tmp_path_factory.mktemp("tiny")
    mp = pytest.MonkeyPatch()
    mp.setattr(catalog, "load_bars", _refuse_real_bars)
    mp.setattr(R, "measure_throughput", lambda *a, **k: dict(TINY_TIMING))
    mp.setattr(R, "FAST", TINY)
    calls = {"check_min": 0, "check_keep": 0, "check_book": []}
    real_min, real_keep, real_book = R.M.check_min, R.K.check_keep, R.K.check_book

    def check_min(res, params, m=None):
        calls["check_min"] += 1
        return real_min(res, params, m)

    def check_keep(res):
        calls["check_keep"] += 1
        return real_keep(res)

    def check_book(res, piece, costs, tol=1e-12):
        calls["check_book"].append((len(piece), costs.capital_usd, costs.gas_usd_per_trade))
        return real_book(res, piece, costs, tol)

    mp.setattr(R.M, "check_min", check_min)
    mp.setattr(R.K, "check_keep", check_keep)
    mp.setattr(R.K, "check_book", check_book)
    code = R.main(dry(out))
    mp.undo()
    return code, out, calls


def test_the_tiny_dry_run_logs_every_run_and_counts_them(tiny_run):
    code, out, calls = tiny_run
    assert code == 0
    run = out / "run0"
    runs = pd.read_parquet(run / "runs.parquet")
    exp = R.expected_counts(TINY)["total"]
    summary = json.loads((run / "summary.json").read_text())
    assert summary["status"] == "complete" and summary["counts"]["runs"] == exp["runs"] == len(runs)
    assert len(pd.read_parquet(run / "checks.parquet")) == exp["checks"]
    assert (runs["V"] == 15000.0).sum() == exp["x_rolling"] + exp["x_full"] + exp["x_limit_only"] > 0
    assert set(runs.loc[runs["comparator"] == "m0", "m"]) == {0.0} and set(
        runs.loc[runs["comparator"] != "m0", "m"]
    ) == {10.0}
    start = json.loads((run / "start.json").read_text())
    assert start["minimum_usd"] == 10.0 and start["steady"]["limit"] is not None and "panels" in start
    raw = (out / "tracked" / "runs.csv.gz").read_bytes()
    assert raw[4:8] == b"\0\0\0\0" and raw[8] == 2  # mtime 0, level 9
    csv = read_csv_gz(out / "tracked" / "runs.csv.gz")
    assert len(csv) == exp["csv"] and not any(c.startswith(R.FORBIDDEN_CSV) for c in csv.columns)
    log = [json.loads(x) for x in (out / "tracked" / "RUNLOG.jsonl").read_text().splitlines()]
    assert log[0]["run"] == 0 and log[-1]["event"] == "complete"
    decision = json.loads((out / "tracked" / "decision.json").read_text())
    assert decision["decidable"] is False and decision["hmc_cross_check"]["status"] == "not run"


def _key(source, scope, comparator, reading, cap, reset, book, cost) -> tuple:
    return (
        source,
        scope,
        comparator,
        reading,
        str(cap),
        -1 if reset is None else int(reset),
        float(book),
        cost,
    )


def test_the_minimum_check_runs_on_every_run_and_the_book_on_every_9th_run_of_each_block(tiny_run):
    _, out, calls = tiny_run
    runs = pd.read_parquet(out / "run0" / "runs.parquet")
    assert calls["check_min"] == calls["check_keep"] == len(runs) == R.expected_counts(TINY)["total"]["runs"]
    # The plan's order of a block's runs (INTERPRETATIONS["book"]), written out here for the tiny grid (one mix,
    # band 0.30, caps none and 2): per cap, the grid runs (per reset: 500 and 5,000 USD at 1x then 2x, then 15,000
    # USD at 1x and 2x), M0 (Kraken rolling only: 500 and 5,000 USD at 1x), the other reading (rolling, a finite
    # cap: 5,000 USD at 1x); after every cap, limit-only at the same six wallet and cost settings.
    settings = [
        (500.0, "1x"),
        (5000.0, "1x"),
        (500.0, "2x"),
        (5000.0, "2x"),
        (15000.0, "1x"),
        (15000.0, "2x"),
    ]
    expected = []
    for source, scope in (
        ("KRAKEN", "rolling"),
        ("KRAKEN", "full"),
        ("BINANCE", "rolling"),
        ("BINANCE", "full"),
    ):
        order = []
        for cap in ("none", "2"):
            for reset in (None, 365) if scope == "full" else (None,):
                order += [_key(source, scope, "grid", "lab", cap, reset, *x) for x in settings]
            if scope == "rolling" and source == "KRAKEN":
                order += [_key(source, scope, "m0", "lab", cap, None, v, "1x") for v in (500.0, 5000.0)]
            if scope == "rolling" and cap != "none":
                order.append(_key(source, scope, "grid", "other", cap, None, 5000.0, "1x"))
        order += [_key(source, scope, "limit-only", "lab", "none", None, *x) for x in settings]
        expected += order[::9]
    got = [
        _key(r.source, r.scope, r.comparator, r.reading, r.cap, None if math.isnan(r.R) else r.R, r.V, r.cost)
        for r in runs[runs["book_checked"]].itertuples()
    ]
    assert len(set(got)) == len(got) and set(got) == set(expected)
    gas = {c: R.cost_models(None, (5000.0,))[(5000.0, c)].gas_usd_per_trade for c in H.COST_LABELS}
    assert sorted(c[1:] for c in calls["check_book"]) == sorted((k[6], gas[k[7]]) for k in expected)


def test_workers_1_and_2_give_the_same_tables(tmp_path, tiny, tiny_run):
    _, out, _ = tiny_run
    assert R.main(dry(tmp_path / "w2", workers=2)) == 0
    for name in ("runs.csv.gz", "decision.json", "falls.csv"):
        assert (tmp_path / "w2" / "tracked" / name).read_bytes() == (out / "tracked" / name).read_bytes()


# --------------------------------------------------------------------------------------- the stops


def _stopped(out: Path, rule: str, capsys, text: str) -> None:
    summary = json.loads((out / "run0" / "summary.json").read_text())
    assert summary["stop"]["rule"] == rule and text in summary["stop"]["message"], summary["stop"]
    assert not (out / "tracked" / "decision.json").exists()
    capsys.readouterr()


def test_the_m0_identity_stops_the_run(tmp_path, monkeypatch, tiny, capsys):
    real = H.hold_mix

    def off(params, bars, costs=None):
        res = real(params, bars, costs)
        res["ret"] = res["ret"] + 1e-15
        return res

    monkeypatch.setattr(R.H, "hold_mix", off)
    assert R.main(dry(tmp_path / "o")) == 3
    _stopped(tmp_path / "o", "8", capsys, "M0 is not holdmix.hold_mix bit for bit")


def test_the_limit_only_parity_stops_the_run(tmp_path, monkeypatch, tiny, capsys):
    real = R.pf.rebalance
    monkeypatch.setattr(R.pf, "rebalance", lambda p, bars, costs: real({**p, "band": 0.0}, bars, costs))
    assert R.main(dry(tmp_path / "o")) == 3
    _stopped(tmp_path / "o", "8", capsys, "limit-only is not portfolio.rebalance")


def test_the_4_5_path_check_stops_the_run(tmp_path, monkeypatch, tiny, capsys):
    count = iter(range(10**9))
    monkeypatch.setattr(R.M, "path_hash", lambda res: str(next(count)))
    assert R.main(dry(tmp_path / "o")) == 3
    _stopped(tmp_path / "o", "8", capsys, "the minimum never acted")


def test_a_minimum_check_failure_stops_the_run(tmp_path, monkeypatch, tiny, capsys):
    monkeypatch.setattr(
        R.M, "check_min", lambda *a, **k: (_ for _ in ()).throw(H.ConsistencyError("minimum check: x"))
    )
    assert R.main(dry(tmp_path / "o")) == 3
    _stopped(tmp_path / "o", "8", capsys, "minimum check: x")


def test_a_failed_run_is_logged_and_the_grid_goes_on(tmp_path, monkeypatch, tiny):
    real = M.hold_mix_min

    def flaky(params, bars, costs=None, min_swap_usd=10.0):
        if (
            costs.capital_usd == 500.0
            and costs.gas_usd_per_trade > 0.2
            and params["band"] == 0.3
            and len(bars) < 400
        ):
            raise ValueError("planted failure")
        return real(params, bars, costs, min_swap_usd)

    monkeypatch.setattr(R.M, "hold_mix_min", flaky)
    assert R.main(dry(tmp_path / "o")) == 0
    failures = pd.read_parquet(tmp_path / "o" / "run0" / "failures.parquet")
    runs = pd.read_parquet(tmp_path / "o" / "run0" / "runs.parquet")
    assert len(failures) == (runs["status"] == "failed").sum() > 0
    assert all("planted failure" in t for t in failures["traceback"])
    assert json.loads((tmp_path / "o" / "run0" / "summary.json").read_text())["failed_runs"] == len(failures)


def test_stop_rule_3_and_the_data_stops(tmp_path, monkeypatch, tiny, capsys):
    real = R.synthetic_bar_loader

    def late(seed):
        inner = real(seed)

        def loader(instrument, interval, start=None, end=None, catalog_dir=None):
            bars = inner(instrument, interval, start=start, end=end, catalog_dir=catalog_dir)
            extra = bars.iloc[[-1]].copy()
            extra.index = extra.index + pd.Timedelta(days=1)
            return pd.concat([bars, extra])

        return loader

    monkeypatch.setattr(R, "synthetic_bar_loader", late)
    assert R.main(dry(tmp_path / "a")) == 3
    _stopped(tmp_path / "a", "3", capsys, "")
    monkeypatch.setattr(R, "ROWS", {"KRAKEN": 2189, "BINANCE": 1963})
    monkeypatch.setattr(R, "synthetic_bar_loader", real)
    assert R.main(dry(tmp_path / "b")) == 3
    _stopped(tmp_path / "b", "5", capsys, "rows")


# ------------------------------------------------------------------------------------ the HMC cross-check


def _hmc_stand_in(runs: pd.DataFrame, path: Path, change=None) -> Path:
    """HMC's runs.csv rows for M0's configurations, aggregated here with numpy (median, linear 90th percentile,
    max; NaN left out), as runs.csv writes them."""
    m0 = runs[(runs["comparator"] == "m0") & (runs["V"] == 5000.0) & (runs["cost"] == "1x")]
    rows = []
    for (s, f, b, cap), g in m0.groupby(["s", "f", "b", "cap"]):
        row = {
            "source": "KRAKEN",
            "scope": "rolling",
            "comparator": "grid",
            "reading": "lab",
            "s": s,
            "f": f,
            "b": b,
            "cap": cap,
            "R": "",
        }
        for m in R.HMC_CHECK_METRICS:
            x = g[m].to_numpy(dtype=float)
            x = x[~np.isnan(x)]
            vals = (np.median(x), np.percentile(x, 90), x.max()) if len(x) else (math.nan,) * 3
            for col, v in zip((m, f"{m}_tail", f"{m}_worst"), vals, strict=True):
                row[col] = "" if math.isnan(v) else format(v, ".6g")
        rows.append(row)
    frame = pd.DataFrame(rows)
    if change is not None:
        frame.loc[0, change] = "123456"
    frame.to_csv(path, index=False)
    return path


def test_the_hmc_cross_check_passes_on_equal_numbers_and_stops_on_a_changed_one(
    tmp_path, tiny_run, monkeypatch, tiny, capsys
):
    _, out, _ = tiny_run
    runs = pd.read_parquet(out / "run0" / "runs.parquet")
    good = _hmc_stand_in(runs, tmp_path / "good.csv")
    got = R.hmc_cross_check(runs, good)
    assert got["status"] == "equal" and got["configurations"] == 2
    for col in ("out_days_per_year", "dist_mean_tail", "rebalances_per_30d_worst"):
        with pytest.raises(R.Stop, match="the cross-check with hold-mix-cap"):
            R.hmc_cross_check(runs, _hmc_stand_in(runs, tmp_path / f"{col}.csv", change=col))
    extra = pd.read_csv(good, dtype=str, keep_default_na=False)
    pd.concat([extra, extra.assign(b="0.05")]).to_csv(tmp_path / "extra.csv", index=False)
    with pytest.raises(R.Stop, match="not the same ones"):
        R.hmc_cross_check(runs, tmp_path / "extra.csv")
    failed = runs.copy()
    at_ref = failed.index[(failed["comparator"] == "m0") & (failed["V"] == 5000.0) & (failed["cost"] == "1x")]
    failed.loc[at_ref[0], "status"] = "failed"
    assert R.hmc_cross_check(failed, good)["status"] == H.MISSING
    with pytest.raises(R.Stop, match="no M0 run"):
        R.hmc_cross_check(runs[runs["comparator"] != "m0"], good)
    monkeypatch.setattr(R, "SYNTHETIC_HMC_CSV", _hmc_stand_in(runs, tmp_path / "bad.csv", change="dist_mean"))
    assert R.main(dry(tmp_path / "o")) == 3
    _stopped(tmp_path / "o", "8", capsys, "the cross-check with hold-mix-cap")
    monkeypatch.setattr(R, "SYNTHETIC_HMC_CSV", good)
    assert R.main(dry(tmp_path / "p")) == 0
    d = json.loads((tmp_path / "p" / "tracked" / "decision.json").read_text())
    assert d["hmc_cross_check"]["status"] == "equal"


# ----------------------------------------------------------------- a decidable dry run, recomputed here


@pytest.fixture(scope="module")
def decided(tmp_path_factory):
    out = tmp_path_factory.mktemp("decide")
    mp = pytest.MonkeyPatch()
    mp.setattr(catalog, "load_bars", _refuse_real_bars)
    mp.setattr(R, "measure_throughput", lambda *a, **k: dict(TINY_TIMING))
    mp.setattr(R, "FAST", DECIDE)
    code = R.main(dry(out, workers=2))
    mp.undo()
    assert code == 0
    runs = pd.read_parquet(out / "run0" / "runs.parquet")
    decision = json.loads((out / "tracked" / "decision.json").read_text())
    return out, runs, decision


def _n_star(rows: pd.DataFrame, b: float, caps=H.FINITE_CAPS) -> str:
    """Rule B written here: extra_out = out_days(cap) - out_days(none) over the pairs; a cap passes at median <= 7
    and linear 90th percentile <= 30; the tightest passing cap with every looser one passing."""
    at = rows[rows["b"] == b]
    if (at["status"] != "ok").any():
        return H.MISSING
    none = at[at["cap"] == "none"].set_index(["s", "f", "window"])["out_days_per_year"]
    best = None
    for cap in sorted(caps, key=lambda c: -float(c)):  # loosest first
        x = (at[at["cap"] == cap].set_index(["s", "f", "window"])["out_days_per_year"] - none).to_numpy()
        if not (np.median(x) <= 7.0 and np.percentile(x, 90) <= 30.0):
            break
        best = cap
    return H.MORE_THAN_8 if best is None else best


def _pool(runs, source, book, cost, comparator="grid"):
    return runs[
        (runs["source"] == source)
        & (runs["scope"] == "rolling")
        & (runs["comparator"] == comparator)
        & (runs["reading"] == "lab")
        & runs["R"].isna()
        & (runs["V"] == book)
        & (runs["cost"] == cost)
    ]


def test_the_decided_dry_run_s_counts_and_runs_csv(decided):
    out, runs, decision = decided
    exp = R.expected_counts(DECIDE)["total"]
    assert decision["counts"]["got"]["runs"] == exp["runs"] == len(runs) and decision["decidable"]
    csv = read_csv_gz(out / "tracked" / "runs.csv.gz")
    assert len(csv) == exp["csv"]
    grid = runs[(runs["comparator"] == "grid") & (runs["scope"] == "rolling") & (runs["reading"] == "lab")]
    for (source, b, cap, book, cost), g in list(grid.groupby(["source", "b", "cap", "V", "cost"]))[::7]:
        row = csv[
            (csv["source"] == source)
            & (csv["scope"] == "rolling")
            & (csv["comparator"] == "grid")
            & (csv["reading"] == "lab")
            & (csv["b"] == b)
            & (csv["cap"] == cap)
            & (csv["V"] == book)
            & (csv["cost"] == cost)
        ]
        assert len(row) == 1
        for m in ("out_days_per_year", "fees_pct_per_year", "kept_swaps"):
            x = g[m].to_numpy(dtype=float)
            x = x[~np.isnan(x)]
            assert float(row[m].iloc[0]) == pytest.approx(float(format(np.median(x), ".6g")), rel=1e-12)
            assert float(row[f"{m}_worst"].iloc[0]) == pytest.approx(float(format(x.max(), ".6g")), rel=1e-12)


def test_rules_b_and_a_per_setting_are_recomputed(decided):
    _, runs, decision = decided
    for source in H.SOURCES:
        for book in H.BOOKS:
            for cost in H.COST_LABELS:
                rows = _pool(runs, source, book, cost)
                got = decision["sources"][source]["settings"][f"{book:g}/{cost}"]
                stars = {b: _n_star(rows, b) for b in H.BANDS}
                assert {float(b): v for b, v in got["N_star"].items()} == stars
                acceptable = {}
                for b in H.BANDS:
                    n = stars[b]
                    if n not in H.FINITE_CAPS:
                        acceptable[b] = False
                        continue
                    at = rows[(rows["b"] == b) & (rows["cap"] == n)]
                    acceptable[b] = bool(
                        np.median(at["rebalances_per_30d"]) <= 1.0
                        and np.median(at["fees_pct_per_year"]) <= 0.25
                    )
                b_star = H.NO_BAND
                for b in sorted(H.BANDS, reverse=True):
                    if not acceptable[b]:
                        break
                    b_star = b
                assert got["rule_A"]["b_star"] == (b_star if b_star == H.NO_BAND else b_star)

    # rule D per wallet size (READINGS_PINNED['rule_D']): N* the larger over both sources and both cost levels;
    # b* the narrowest band acceptable at that N* at every source and cost level, every wider band acceptable too
    def accept(source, book, cost, b, n):
        at = _pool(runs, source, book, cost)
        at = at[(at["b"] == b) & (at["cap"] == n)]
        return bool(np.median(at["rebalances_per_30d"]) <= 1.0 and np.median(at["fees_pct_per_year"]) <= 0.25)

    rank = {**{c: i for i, c in enumerate(H.FINITE_CAPS)}, H.MORE_THAN_8: len(H.FINITE_CAPS)}
    rob = decision["robust"]
    widest = None
    for book in H.BOOKS:
        stars = {}
        for b in H.BANDS:
            mine = [_n_star(_pool(runs, s, book, c), b) for s in H.SOURCES for c in H.COST_LABELS]
            stars[b] = max(mine, key=rank.get)
        assert {
            float(b): v
            for b, v in rob["N_star_by_book"][
                f"{book:g}" if f"{book:g}" in rob["N_star_by_book"] else str(book)
            ].items()
        } == stars
        b_star = H.NO_BAND
        for b in sorted(H.BANDS, reverse=True):
            n = stars[b]
            if n not in H.FINITE_CAPS or not all(
                accept(s, book, c, b, n) for s in H.SOURCES for c in H.COST_LABELS
            ):
                break
            b_star = b
        got = rob["b_star"][f"{book:g}" if f"{book:g}" in rob["b_star"] else str(book)]
        assert got == b_star
        if book == 5000.0:
            assert {float(b): v for b, v in rob["N_star"].items()} == stars
            ref = stars
        widest = (
            b_star
            if widest is None or (b_star == H.NO_BAND or (widest != H.NO_BAND and b_star > widest))
            else widest
        )
    assert rob["app_default"] == widest
    band = 0.5 if widest == H.NO_BAND else widest
    cap = ref[band]
    assert rob["headline"] == {"band": band, "cap": "none" if cap == H.MORE_THAN_8 else cap}


def _n_app(rows, b):
    star = _n_star(rows, b, caps=M.APP_CAPS)
    return star


def _my_app(lab: pd.DataFrame, limit: int = 2) -> dict:
    """9.3 written here, per bracket: N_G per offered band (the largest N_app over both sources, both cost levels and
    the bracket's wallet sizes), the default (the widest acceptable band in a chain from 0.50, at both cost levels,
    else at 1x as the fallback, else NO BAND) and its margin (the 2x medians of customer fees per (source, V), and
    FEE_MAX over the highest 1x median)."""
    out = {}
    for name, books in M.BRACKETS.items():
        n_g = {}
        for b in M.OFFERED_BANDS:
            ns = [
                _n_app(_pool(lab, s, book, c), b) for s in H.SOURCES for book in books for c in H.COST_LABELS
            ]
            n_g[b] = max(ns, key=lambda n: 4 if n == H.MORE_THAN_8 else M.APP_CAPS.index(n))

        def at(s, book, c, b, cap):
            rows = _pool(lab, s, book, c)
            return rows[(rows["b"] == b) & (rows["cap"] == cap)]

        def acceptable(b, costs, n_g=n_g, books=books):
            n = n_g[b]
            if n not in M.APP_CAPS or int(n) > limit:
                return None
            ok = []
            for s in H.SOURCES:
                for book in books:
                    for c in costs:
                        rows = at(s, book, c, b, n)
                        ok.append(
                            np.median(rows["rebalances_per_30d"]) <= 1.0
                            and np.median(rows["fees_pct_per_year"]) <= 0.25
                        )
            return all(ok)

        def chain(costs):
            best = H.NO_BAND
            for b in (0.5, 0.3):
                a = acceptable(b, costs)
                if a is None:
                    continue
                if not a:
                    break
                best = b
            return best

        band, label = chain(H.COST_LABELS), M.ROBUST_LABEL
        if band == H.NO_BAND:
            band, label = chain(("1x",)), M.FALLBACK_LABEL
        margin = None
        if band == H.NO_BAND:
            default = {"band": H.NO_BAND, "cap": None, "label": H.NO_BAND_FLAG}
        else:
            default = {"band": band, "cap": n_g[band], "label": label}
            fees = {
                (s, book, c): float(np.median(at(s, book, c, band, n_g[band])["fees_pct_per_year"]))
                for s in H.SOURCES
                for book in books
                for c in H.COST_LABELS
            }
            highest = max(v for (s, book, c), v in fees.items() if c == "1x")
            margin = {
                "fees_2x": {f"{s} {book:g}": v for (s, book, c), v in fees.items() if c == "2x"},
                "fees_1x_highest": highest,
                "fee_headroom": math.inf if highest == 0.0 else 0.25 / highest,
            }
        out[name] = {"N_G": n_g, "default": default, "margin": margin}
    return out


def _same_margin(got, want) -> bool:
    if want is None:
        return got is None
    headroom = None if math.isinf(want["fee_headroom"]) else want["fee_headroom"]  # JSON writes inf as null
    return got == {**want, "fee_headroom": headroom}


def test_the_app_rule_and_the_risk_labels_are_recomputed(decided):
    _, runs, decision = decided
    app = decision["app_rule"]
    assert app["status"] == "ok" and app["limit"] == 2
    lab = runs[runs["comparator"] != "m0"]
    mine = _my_app(lab)
    for name in M.BRACKETS:
        got = app["brackets"][name]
        assert {float(b): v for b, v in got["N_G"].items()} == mine[name]["N_G"]
        assert got["default"] == mine[name]["default"]
        assert _same_margin(got["margin"], mine[name]["margin"])  # the fee headroom (code review, finding 3)
    assert any(mine[name]["margin"] is not None for name in M.BRACKETS)
    budget = decision["steady"]["budget"]
    for entry in decision["risk_labels"]:
        pool = lab[
            (lab["s"] == entry["s"])
            & (lab["f"] == entry["f"])
            & (lab["comparator"] == "grid")
            & (lab["reading"] == "lab")
            & lab["b"].isin(M.OFFERED_BANDS)
            & lab["cap"].isin(M.APP_LABELS)
        ]
        fall = float((-pool["max_drawdown"]).max())
        # 2 offered bands x 5 caps x (4 rolling windows + 2 sources x 2 resets) x 4 wallet sizes x 2 cost levels
        assert entry["fall"] == fall and entry["runs"] == len(pool) == 2 * 5 * (4 + 2 * 2) * 4 * 2
        assert entry["label"] == (M.STEADY if fall <= budget else M.NOT_STEADY)
    labels = M.risk_labels(R.narrow(lab), None)
    assert {x["label"] for x in labels} == {
        H.MISSING
    }  # a dry run whose budget reads TBD: every label MISSING


def test_m0_s_rules_b_and_a_and_the_minimum_at_the_defaults_are_recomputed(decided):
    _, runs, decision = decided
    m0 = runs[runs["comparator"] == "m0"].assign(comparator="grid")
    for book in (500.0, 5000.0):
        rows = _pool(m0, "KRAKEN", book, "1x")
        got = decision["m0"][f"{book:g}/1x"]
        assert {float(b): v for b, v in got["N_star"].items()} == {b: _n_star(rows, b) for b in H.BANDS}
    lab = runs[runs["comparator"] == "grid"]
    for name, entry in decision["minimum_at_defaults"].items():
        if entry["band"] is None:
            continue
        key = f"KRAKEN {M.BRACKETS[name][0]:g} 1x"
        at = _pool(lab, "KRAKEN", M.BRACKETS[name][0], "1x")
        at = at[(at["b"] == entry["band"]) & (at["cap"] == entry["cap"])]
        got = entry["measures"][key]
        assert got["pairs"] == len(at) and got["kept_swaps"] == at["kept_swaps"].sum()
        assert got["below_min"] == at["below_min"].sum() and got["sent_swaps"] == at["sent_swaps"].sum()
    assert (runs.loc[runs["comparator"] == "m0", "kept_swaps"] == 0).all()


def test_a_tbd_budget_and_an_unreadable_limit_reach_the_decisions_as_missing(decided):
    _, runs, decision = decided
    lob = pd.read_parquet(decided[0] / "run0" / "limit_only_bands.parquet")
    returns = {
        s: {int(y): v for y, v in d.items()} for s, d in decision["boom_check"]["year_returns"].items()
    }
    out = R.decisions(runs, lob, DECIDE, returns, {"budget": None, "app_limit": None})
    assert {x["label"] for x in out["risk_labels"]} == {H.MISSING}
    assert out["app_rule"]["status"] == H.MISSING and out["minimum_at_defaults"] is None


def test_a_dry_run_whose_budget_is_tbd_and_whose_limit_does_not_read_reports_missing(tmp_path, monkeypatch):
    """Section 13: a dry run records Steady's values as read; with the budget TBD its labels are MISSING, and with L
    not a cap the app rule and the minimum at its defaults are MISSING (INTERPRETATIONS["stop_rule_11"])."""
    small = R.Grid(
        mixes=((0.5, 0.5),),
        bands=H.BANDS,
        caps=H.CAPS,
        books=H.BOOKS,
        costs=H.COST_LABELS,
        windows={"KRAKEN": (0,), "BINANCE": (59,)},
        name="small",
    )
    monkeypatch.setattr(R, "FAST", small)
    cfg = copy_config(tmp_path / "cfg")
    set_steady_budget(cfg, "TBD")
    set_steady_key(cfg, "hold_mix_max_rebalances_per_30d", "'2'")
    out = tmp_path / "o"
    assert R.main(dry(out, "--config-dir", str(cfg), workers=2)) == 0
    start = json.loads((out / "run0" / "start.json").read_text())
    assert start["steady"]["budget"] is None and start["steady"]["app_limit"] is None
    assert {"budget", "limit"} <= set(start["steady"]["differs"]) and not start["steady"]["as_section_13"]
    d = json.loads((out / "tracked" / "decision.json").read_text())
    assert d["decidable"] and d["risk_labels"] and {x["label"] for x in d["risk_labels"]} == {H.MISSING}
    assert all(x["fall"] is not None for x in d["risk_labels"])
    assert d["app_rule"]["status"] == H.MISSING and d["minimum_at_defaults"] is None


# ------------------------------------------------------------------ amendments, the RUNLOG, later stops, crashes


# ------------------------------------------------- the boom-year checks on a dry run with enough windows


BOOM = R.Grid(
    mixes=((0.5, 0.5),),
    bands=H.BANDS,
    caps=H.CAPS,
    books=H.BOOKS,
    costs=H.COST_LABELS,
    windows={"KRAKEN": (0, 12, 30, 48), "BINANCE": (8, 20, 40, 52)},
    name="boom",
)


@pytest.fixture(scope="module")
def boom(tmp_path_factory):
    """A decidable dry run (seed 7) with four windows a source and the boom minimum lowered to 1, so both boom
    checks run (code review, finding 2; as keep-risk-steady's boom run, TESTING.md #77)."""
    out = tmp_path_factory.mktemp("boom")
    mp = pytest.MonkeyPatch()
    mp.setattr(catalog, "load_bars", _refuse_real_bars)
    mp.setattr(R, "measure_throughput", lambda *a, **k: dict(TINY_TIMING))
    mp.setattr(R, "FAST", BOOM)
    mp.setattr(R, "BOOM_MIN_WINDOWS", 1)
    code = R.main(dry(out, workers=2))
    mp.undo()
    assert code == 0
    runs = pd.read_parquet(out / "run0" / "runs.parquet")
    lob = pd.read_parquet(out / "run0" / "limit_only_bands.parquet")
    decision = json.loads((out / "tracked" / "decision.json").read_text())
    start = json.loads((out / "run0" / "start.json").read_text())
    return out, runs, lob, decision, start


def _my_year_returns(panel: pd.DataFrame) -> dict[int, float]:
    """BTC's calendar-year returns written here: a bar's year is its close time's minus 1 day; R(Y) = the close of
    Y's last bar over the close of Y - 1's last bar (or of Y's first bar when there is none), minus 1."""
    close = panel[("BTC", "close")].to_numpy(dtype=float)
    years = [(ts - pd.Timedelta(days=1)).year for ts in panel.index]
    out = {}
    for y in sorted(set(years)):
        rows = [i for i, x in enumerate(years) if x == y]
        before = [i for i, x in enumerate(years) if x == y - 1]
        out[y] = float(close[rows[-1]] / close[before[-1] if before else rows[0]] - 1.0)
    return out


def _my_removals(returns: dict[int, float], windows: dict) -> list[dict]:
    """A5's removals written here: each train year, then the best one and two years (a tie to the earlier year); a
    12-month window k overlaps year Y when 12 (Y - 2017) - 11 <= k <= 12 (Y - 2017) + 11."""
    ranked = sorted(range(2017, 2023), key=lambda y: (-returns[y], y))
    out = [(str(y), [y]) for y in range(2017, 2023)] + [("best 1", ranked[:1]), ("best 2", ranked[:2])]
    return [
        {
            "name": name,
            "years": years,
            "windows": {
                source: [
                    k for k in ks if not any(12 * (y - 2017) - 11 <= k <= 12 * (y - 2017) + 11 for y in years)
                ]
                for source, ks in windows.items()
            },
        }
        for name, years in out
    ]


def _kept(lab: pd.DataFrame, windows: dict) -> pd.DataFrame:
    keep = np.zeros(len(lab), dtype=bool)
    for source, ks in windows.items():
        keep |= (lab["source"] == source).to_numpy() & lab["window"].isin(ks).to_numpy()
    return lab[keep | (lab["scope"] != "rolling").to_numpy()]


def _my_boom_label(head: tuple, removed: list) -> str:
    """9.3's boom label written here: a MISSING on either side is never a move (code review, finding 11)."""
    if H.MISSING in head:
        return H.MISSING
    states = [
        "missing" if d is None or H.MISSING in d else ("moved" if d != head else "same") for d in removed
    ]
    if "moved" in states:
        return "NOT ROBUST (boom)"
    return H.MISSING if "missing" in states else "ROBUST (boom)"


def _rules_on(main: pd.DataFrame, lob: pd.DataFrame, windows: dict | None) -> dict:
    """Rules B, A and C per source and setting and rule D on the windows kept here (all with None)."""
    bundles = {}
    for source in H.SOURCES:
        parts = [H.pool(main, source), H.limit_only_pool(main, source), H.limit_only_pool(lob, source)]
        if windows is not None:
            parts = [x[x["window"].isin(windows[source]).to_numpy()] for x in parts]
        bundles[source] = M.decide_source_min(parts[0], parts[1], limit_only_bands=parts[2])
    return M.robust_min(bundles["KRAKEN"], bundles["BINANCE"])


def _js(x):
    return json.loads(R.json_text(x))


def test_both_boom_checks_are_recomputed_on_the_windows_each_removal_keeps(boom):
    """Finding 2 of the code review: the app rule's boom check (each removal's defaults and each bracket's label) and
    HMC A5's (rules B-D on the kept windows and the comparison with the headline), recomputed here; the years ranked
    on BTC's Kraken closes, recomputed by bar day from the synthetic Kraken panel."""
    _, runs, lob, decision, start = boom
    panel = R.load_study_panel(
        "KRAKEN", catalog_dir=Path("."), config_dir=None, loader=R.synthetic_bar_loader(SEED)
    )
    kraken = _my_year_returns(panel)
    assert {int(y): r for y, r in start["year_returns"]["KRAKEN"].items()} == kraken
    assert decision["boom_check"]["ranked_on"] == "KRAKEN" and decision["boom_check"]["min_windows"] == 1
    plan = _my_removals(kraken, {s: list(BOOM.windows[s]) for s in H.SOURCES})
    lab = runs[runs["comparator"] != "m0"]
    head = _my_app(lab)
    # the app rule's boom check: each removal's defaults on its kept windows, then each bracket's label
    removals = decision["app_rule"]["boom"]["removals"]
    assert [(e["name"], e["years"], e["windows"], e["status"]) for e in removals] == [
        (x["name"], x["years"], x["windows"], "ok") for x in plan
    ]
    moved_single = False
    for entry, mine in zip(removals, plan, strict=True):
        again = _my_app(_kept(lab, mine["windows"]))
        assert entry["defaults"] == {name: again[name]["default"] for name in M.BRACKETS}, entry["name"]
        moved_single |= entry["name"][0] == "2" and any(
            again[name]["default"] != head[name]["default"] for name in M.BRACKETS
        )
    assert moved_single  # a single-year removal moves a default: the label must read best 1 and best 2 only
    for name in M.BRACKETS:
        h = (head[name]["default"]["band"], head[name]["default"]["cap"])
        removed = [(e["defaults"][name]["band"], e["defaults"][name]["cap"]) for e in removals
                   if e["name"] in ("best 1", "best 2")]  # fmt: skip
        assert decision["app_rule"]["boom"]["labels"][name] == _my_boom_label(h, removed)
    # HMC A5: rules B-D on the kept windows, and the comparison with the headline
    main, plob = R.narrow(R.lab_runs(runs)), R.plain(lob)
    rob = _rules_on(main, plob, None)
    assert _js(rob) == decision["robust"]
    a5 = decision["boom_check"]["removals"]
    assert [(e["name"], e["years"], e["windows"]) for e in a5] == [
        (x["name"], x["years"], x["windows"]) for x in plan
    ]
    changed = False
    for entry, mine in zip(a5, plan, strict=True):
        again = _rules_on(main, plob, mine["windows"])
        assert entry["status"] == "ok" and entry["robust"] == _js(again), entry["name"]
        assert entry["same_as_headline"] == _js(H.boom_compare(rob, again)), entry["name"]
        changed |= entry["same_as_headline"]["all"] is False
    assert changed  # some removal moves a headline value: the rules must read the kept windows


def test_the_boom_years_are_ranked_on_kraken_s_closes_for_both_checks(boom):
    """A5 ranks the years on Kraken's BTC closes for both sources (finding 2): handed Binance returns ranked the
    other way round, both checks still remove Kraken's best years."""
    _, runs, lob, decision, start = boom
    kraken = {int(y): r for y, r in start["year_returns"]["KRAKEN"].items()}
    returns = {"KRAKEN": kraken, "BINANCE": {y: -r for y, r in kraken.items()}}
    plan = _my_removals(kraken, {s: list(BOOM.windows[s]) for s in H.SOURCES})
    want = [(x["name"], x["years"], x["windows"]) for x in plan]
    assert want[-1][1] != _my_removals(returns["BINANCE"], BOOM.windows)[-1]["years"]  # the rankings differ
    main, plob = R.narrow(R.lab_runs(runs)), R.plain(lob)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(R, "BOOM_MIN_WINDOWS", 1)
        block = R.app_rule_block(main, 2, returns)
        assert [(e["name"], e["years"], e["windows"]) for e in block["boom"]["removals"]] == want
        assert _js(block)["boom"] == decision["app_rule"]["boom"]
        mp.setattr(R.M, "robust_min", lambda k, b: {"label": "stub"})  # the plan only
        mp.setattr(H, "boom_compare", lambda head, removal: {})
        check = R.boom_check(main, plob, returns, {})
        assert [(e["name"], e["years"], e["windows"]) for e in check["removals"]] == want


def test_the_boom_label_counts_a_missing_side_as_missing_never_as_moved():
    """9.3's boom label (finding 11): NOT ROBUST (boom) only when a removal with both sides known moves the default;
    a MISSING headline default, a MISSING removal or a removal's MISSING default gives MISSING otherwise."""
    head, other, missing = (0.5, "1"), (0.3, "1"), (H.MISSING, H.MISSING)
    cases = [
        (head, [head, head], "ROBUST (boom)"),
        (head, [other, head], "NOT ROBUST (boom)"),
        (head, [None, head], H.MISSING),
        (head, [None, other], "NOT ROBUST (boom)"),
        (head, [missing, head], H.MISSING),
        (head, [missing, other], "NOT ROBUST (boom)"),
        (missing, [other, head], H.MISSING),
        (missing, [missing, missing], H.MISSING),
        ((H.NO_BAND, None), [(H.NO_BAND, None)] * 2, "ROBUST (boom)"),
        ((H.NO_BAND, None), [head, (H.NO_BAND, None)], "NOT ROBUST (boom)"),
    ]
    for h, removed, want in cases:
        assert R.boom_label(h, removed) == want == _my_boom_label(h, removed), (h, removed)


def test_m0_s_paths_across_its_wallet_sizes_are_checked_on_their_own(tmp_path, monkeypatch, tiny, capsys):
    """Section 4.5 for M0 (stop rule 8; code review, finding 7): M0's runs at 500 and 5,000 USD share one path hash,
    whatever holdmin.acted says. An M0 run at 500 USD planted to read as acted (so the per-configuration check leaves
    it out) with another path hash stops the run with M0's own message."""
    real_acted, real_hash = R.M.acted, R.M.path_hash

    def planted(res) -> bool:
        a = res.attrs
        return float(a["min_swap_usd"]) == 0.0 and float(np.asarray(a["seen_value"])[0]) == 500.0

    monkeypatch.setattr(R.M, "acted", lambda res: True if planted(res) else real_acted(res))
    monkeypatch.setattr(R.M, "path_hash", lambda res: "planted" if planted(res) else real_hash(res))
    assert R.main(dry(tmp_path / "o")) == 3
    _stopped(tmp_path / "o", "8", capsys, "M0's paths differ between its wallet sizes")


def test_the_amendment_and_runlog_rules(tmp_path, tiny, capsys):
    out = tmp_path / "o"
    assert R.main(dry(out)) == 0
    before = {p: p.read_bytes() for p in (out / "run0").glob("*.json")}
    capsys.readouterr()
    assert R.main(dry(out)) == 2 and "run 0 runs once" in capsys.readouterr().err
    for k in ("3", "0"):
        assert R.main(dry(out, "--amendment", k)) == 2
    assert R.main(dry(out, "--amendment", "2")) == 2 and "run1" in capsys.readouterr().err
    other = ["--synthetic", str(SEED), "--out-dir", str(out), "--workers", "1", "--amendment", "1"]
    assert R.main(other) == 2 and "fast True" in capsys.readouterr().err  # run 0 was a --fast run
    assert not (out / "run1").exists()
    assert R.main(dry(out, "--amendment", "1")) == 0
    assert {p: p.read_bytes() for p in (out / "run0").glob("*.json")} == before
    assert R.main(dry(out, "--amendment", "1")) == 2 and "exists" in capsys.readouterr().err
    shutil.rmtree(out / "run1")
    assert (
        R.main(dry(out, "--amendment", "1")) == 2
        and "already records synthetic run 1" in capsys.readouterr().err
    )
    log = [json.loads(x) for x in (out / "tracked" / "RUNLOG.jsonl").read_text().splitlines()]
    assert [(x["run"], x.get("event")) for x in log] == [
        (0, None),
        (0, "complete"),
        (1, None),
        (1, "complete"),
    ]


@pytest.mark.parametrize("workers", [1, 2])
def test_a_stop_in_a_later_block_keeps_the_blocks_that_returned(tmp_path, monkeypatch, tiny, capsys, workers):
    real = M.check_min

    def stop_on_binance_full(res, params, m=None):
        if len(res) > 1000 and res.index[0].year == 2017 and res.index[0].month == 8:
            raise H.ConsistencyError("minimum check: planted on Binance's full window")
        return real(res, params, m)

    monkeypatch.setattr(R.M, "check_min", stop_on_binance_full)
    out = tmp_path / "o"
    assert R.main(dry(out, workers=workers)) == 3
    _stopped(out, "8", capsys, "planted on Binance's full window")
    kept = sorted(p.name for p in (out / "run0" / "blocks").iterdir())
    names = [R.block_name(("KRAKEN", "rolling", 0)), R.block_name(("KRAKEN", "full", -1))]
    for name in names:
        assert f"{name}.runs.parquet" in kept
    assert not any(R.block_name(("BINANCE", "full", -1)) in x for x in kept)
    assert not (out / "run0" / "runs.parquet").exists()


def test_a_hashed_file_that_changes_during_the_run_stops_it(tmp_path, monkeypatch, tiny, capsys):
    real = R.file_hashes
    calls = []

    def moving(config_dir=None):
        got = real(config_dir)
        calls.append(1)
        return got if len(calls) == 1 else {**got, "lab/runner/holdmin.py": "0" * 64}

    monkeypatch.setattr(R, "file_hashes", moving)
    assert R.main(dry(tmp_path / "o")) == 3
    _stopped(tmp_path / "o", "10", capsys, "a hashed file changed")


def test_a_crash_is_recorded_and_raised(tmp_path, monkeypatch, tiny):
    monkeypatch.setattr(
        R, "add_comparisons", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("planted crash"))
    )
    with pytest.raises(RuntimeError, match="planted crash"):
        R.main(dry(tmp_path / "o"))
    summary = json.loads((tmp_path / "o" / "run0" / "summary.json").read_text())
    assert summary["status"].startswith("crashed: RuntimeError") and "planted crash" in summary["traceback"]
    assert (tmp_path / "o" / "run0" / "runs.parquet").exists()  # the four tables are written before the crash
    log = [json.loads(x) for x in (tmp_path / "o" / "tracked" / "RUNLOG.jsonl").read_text().splitlines()]
    assert log[-1]["event"] == "crashed"


def test_a_runs_csv_with_a_row_missing_stops_the_run(tmp_path, monkeypatch, tiny, capsys):
    real = R.runs_csv
    monkeypatch.setattr(R, "runs_csv", lambda runs, lob: real(runs, lob).iloc[:-1])
    assert R.main(dry(tmp_path / "o")) == 3
    _stopped(tmp_path / "o", "8", capsys, "runs.csv.gz has")


def test_the_amendment_row_is_read_in_section_14_s_list():
    """#112: the plan's amendments list runs from ``**Amendments.**`` to the next ``## `` heading (this plan has no
    ``**Deviations.**`` line); a real ``--amendment k`` needs its row there and only there."""
    plan = (STUDY_DIR / "PLAN.md").read_text()
    assert "**Deviations.**" not in plan and "- **Amendment run 1" not in plan
    head, tail = plan.split("\n## 15.", 1)
    row = "- **Amendment run 1 (2027-01-01):** a stand-in row."
    assert R.amendment_row_present(f"{head}\n{row}\n\n## 15.{tail}", 1)
    assert not R.amendment_row_present(f"{head}\n{row}\n\n## 15.{tail}", 2)
    assert not R.amendment_row_present(plan, 1)
    assert not R.amendment_row_present(f"{head}\n\n## 15.{tail}\n{row}\n", 1)  # after the next heading
    before = plan.replace("**Amendments.**", f"{row}\n\n**Amendments.**", 1)
    assert not R.amendment_row_present(before, 1)  # before the list
    with_dev = f"{head}\n**Deviations.** None.\n{row}\n\n## 15.{tail}"
    assert not R.amendment_row_present(with_dev, 1)  # a Deviations line ends the list where there is one
    assert not R.amendment_row_present(plan.replace("**Amendments.**", "Amendments."), 1)
