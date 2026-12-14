"""hold-mix-fees' NautilusTrader rerun (``research/hold-mix-fees/nautilus_rerun.py``; PLAN.md section 12, amendment
N1, and the 15.4 list). SYNTHETIC data only: run 0 is made here by ``run.py``'s own dry run (one mix, the offered
bands, the caps a customer can pick, every wallet size, both cost levels, Kraken window 0 and Binance window 59, the
full runs on a 400-day stand-in of the full window); every rerun is a ``--synthetic`` dry rerun in ``tmp_path``; the
real catalog loader fails the test if reached, except where a test hands it synthetic bars on purpose; a real rerun
runs only on stand-ins for every folder, file and config it reads (TESTING.md #48, #55, #59). Every reported number is
recomputed from the tracked ``runs.csv.gz`` by code written here."""

from __future__ import annotations

import csv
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
from test_holdfees_run import set_steady_key
from test_portfolio import set_steady_budget

from lab.config import CONFIG_DIR
from lab.data import catalog
from lab.runner import holdmin as M
from lab.runner import holdmix as H
from lab.runner import nautilus_keep as NK
from lab.runner.nautilus import NautilusRunError

STUDY_DIR = Path(__file__).resolve().parents[1] / "research" / "hold-mix-fees"
for _name, _file in (("hold_mix_fees_run", "run.py"), ("hold_mix_fees_nautilus_rerun", "nautilus_rerun.py")):
    if _name not in sys.modules:
        _spec = importlib.util.spec_from_file_location(_name, STUDY_DIR / _file)
        _mod = importlib.util.module_from_spec(_spec)
        sys.modules[_name] = _mod
        _spec.loader.exec_module(_mod)
R = sys.modules["hold_mix_fees_run"]
N = sys.modules["hold_mix_fees_nautilus_rerun"]
SEED = 7
CLEAN = {"commit": "0" * 40, "dirty": False, "changes": []}
DIRTY = {"commit": "0" * 40, "dirty": True, "changes": ["?? stray.txt"]}
RUN0_TIMING = {"reps": 1, "cases": [], "cpu_minutes": 1.0, "wall_minutes_on_4_workers": 0.25,
               "limit_cpu_minutes": 300.0}  # fmt: skip
TINY_TIMING = {"cpu_minutes": 1.0, "wall_minutes_on_4_workers": 0.25, "counts": {"total": 250560}}
RUN0_GRID = R.Grid(  # holds every pair of N.FAST (and of TINY)
    mixes=((0.78, 0.5),),
    bands=(0.30, 0.50),
    caps=(None, 8, 4, 2, 1),
    books=(500.0, 5000.0, 50000.0),
    costs=H.COST_LABELS,
    windows={"KRAKEN": (0,), "BINANCE": (59,)},
    other_reading=False,
    m0_books=(),
    name="rerun-test",
)
TINY = N.Grid(
    mixes=((0.78, 0.5),), windows={"KRAKEN": (0,), "BINANCE": (59,)}, full=False, name="tiny"
)  # 160
ORIGINAL_LOADER = R.synthetic_bar_loader
SHORT_DAYS = 399  # the stand-in full window: its first 400 closes
WALLETS = (500.0, 5000.0, 15000.0, 50000.0)
CAP_LABELS = ("1", "2", "4", "8", "none")


def _refuse_real_bars(*args, **kwargs):
    raise AssertionError("a test reached the real catalog loader")


_REAL_FULL = H.full_window


def _short_full(source):
    first, _ = _REAL_FULL(source)
    return first, first + pd.Timedelta(days=SHORT_DAYS)


@pytest.fixture(scope="module", autouse=True)
def short_full_window():
    """Every full run of this module (run 0's and the reruns') on a 400-day stand-in of the full window, for speed;
    spawned workers get each block's window from the parent (``make_ctx``)."""
    mp = pytest.MonkeyPatch()
    mp.setattr(H, "full_window", _short_full)
    yield
    mp.undo()


@pytest.fixture(autouse=True)
def no_real_bars(monkeypatch):
    monkeypatch.setattr(catalog, "load_bars", _refuse_real_bars)
    monkeypatch.setattr(N, "measure_throughput", lambda *a, **k: dict(TINY_TIMING))


@pytest.fixture(scope="module")
def run0(tmp_path_factory, short_full_window) -> Path:
    """A synthetic run 0 made by run.py's own dry run."""
    out = tmp_path_factory.mktemp("r0")
    mp = pytest.MonkeyPatch()
    mp.setattr(catalog, "load_bars", _refuse_real_bars)
    mp.setattr(R, "measure_throughput", lambda *a, **k: dict(RUN0_TIMING))
    mp.setattr(R, "FAST", RUN0_GRID)
    code = R.main(["--synthetic", str(SEED), "--fast", "--out-dir", str(out), "--workers", "1"])
    mp.undo()
    assert code == 0
    return out / "run0"


def dry(out: Path, run0_dir: Path, *extra: str, workers: int = 1, seed: int = SEED) -> list[str]:
    return ["--synthetic", str(seed), "--run0-dir", str(run0_dir), "--out-dir", str(out), "--workers",
            str(workers), *extra]  # fmt: skip


@pytest.fixture(scope="module")
def done(run0, tmp_path_factory) -> dict:
    out = tmp_path_factory.mktemp("rerun")
    mp = pytest.MonkeyPatch()
    mp.setattr(catalog, "load_bars", _refuse_real_bars)
    mp.setattr(N, "measure_throughput", lambda *a, **k: dict(TINY_TIMING))
    asked = []
    real_guard = N.request_guard

    def spy_guard(loader):
        inner = real_guard(loader)

        def call(instrument, interval, start=None, end=None, catalog_dir=None):
            asked.append(end)
            return inner(instrument, interval, start=start, end=end, catalog_dir=catalog_dir)

        return call

    mp.setattr(N, "request_guard", spy_guard)
    code = N.main(dry(out, run0))
    mp.undo()
    assert code == 0
    return {"out": out, "asked": asked, **outputs(out)}


def outputs(out: Path, k: int = 0) -> dict:
    tracked = out / "tracked" if k == 0 else out / "tracked" / f"rerun{k}"
    return {
        "runs": pd.read_parquet(out / f"rerun{k}" / "runs.parquet"),
        "summary": json.loads((tracked / "summary.json").read_text()),
        "start": json.loads((tracked / "start.json").read_text()),
        "csv": csv_rows((tracked / "runs.csv.gz").read_bytes()),
        "csv_bytes": (tracked / "runs.csv.gz").read_bytes(),
    }


def csv_rows(data: bytes) -> list[dict]:
    """runs.csv.gz read as text and parsed here: floats with float() (full precision), empty cells None."""
    text = gzip.decompress(data).decode()
    rows = []
    for raw in csv.DictReader(io.StringIO(text)):
        row = {}
        for key, value in raw.items():
            if value == "":
                row[key] = None
            elif key in N.TEXT_COLUMNS or key in N.TIME_COLUMNS or key in N.BOOL_COLUMNS:
                row[key] = value
            else:
                row[key] = float(value)
        rows.append(row)
    return rows


def roundtrip(x):
    return json.loads(json.dumps(R.jsonable(x), sort_keys=True))


def copy_run0(run0: Path, dst: Path) -> Path:
    shutil.copytree(run0, dst)
    return dst


def edit_start(run0_dir: Path, fn) -> None:
    start = json.loads((run0_dir / "start.json").read_text())
    fn(start)
    (run0_dir / "start.json").write_text(json.dumps(start))


def stopped(out: Path, rule: str, k: int = 0) -> dict:
    """A stopped rerun: exit 3 checked by the caller; its summary says the rule, nothing is reported, the RUNLOG
    holds the stop."""
    summary = json.loads((out / f"rerun{k}" / "summary.json").read_text())
    assert summary["status"].startswith(f"stopped: stop rule {rule}"), summary["status"]
    assert "report" not in summary and not (out / "tracked" / "runs.csv.gz").exists()
    log = [json.loads(x) for x in (out / "tracked" / "RUNLOG.jsonl").read_text().splitlines()]
    assert log[-1]["event"] == f"stop rule {rule}"
    return summary


def files(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}  # fmt: skip


# ------------------------------------------------------------------------------------------------ the list (12.1)


def my_ids(mixes, windows: dict, full: bool = True) -> list[str]:
    """12.1's list written out from its words: per source (Kraken, Binance), the rolling windows k rising, then the
    full run; in a block the mixes, the offered bands, the caps 1, 2, 4, 8, none, the resets (none, then 365: full
    runs only), the four wallets rising, 1x before 2x."""
    out = []
    for source in ("KRAKEN", "BINANCE"):
        blocks = [("rolling", k) for k in windows.get(source, ())] + ([("full", -1)] if full else [])
        for scope, k in blocks:
            for s, f in mixes:
                for b in ("0.3", "0.5"):
                    for cap in CAP_LABELS:
                        for reset in ("-", "365") if scope == "full" else ("-",):
                            for book in ("500", "5000", "15000", "50000"):
                                for cost in ("1x", "2x"):
                                    out.append(f"{source}:{scope}:{k}:grid:lab:{s:g}:{f:g}:{b}:{cap}:{reset}:{book}:"
                                               f"{cost}:10")  # fmt: skip
    return out


def test_the_list_of_12_1_written_out_from_its_words():
    assert len(H.MIXES) == 27
    windows = {s: [k for k, _, _ in H.rolling_windows(s)] for s in H.SOURCES}
    assert len(windows["KRAKEN"]) == 60 and len(windows["BINANCE"]) == 52
    mine = my_ids(H.MIXES, windows)
    assert N.expected_ids(N.PLAN_GRID) == mine and len(set(mine)) == len(mine)
    rolling = 2 * 5 * 27 * (60 + 52) * 4 * 2  # bands x caps x mixes x windows x wallets x costs
    full = 2 * 5 * 27 * 2 * 2 * 4 * 2  # ... x 2 sources x 2 resets
    assert (rolling, full, rolling + full) == (241_920, 8_640, 250_560)
    assert N.expected_counts(N.PLAN_GRID) == {"rolling": 241_920, "full": 8_640, "total": 250_560, "windows": 112,
                                              "mc_falls": 27 * 2 * 5 * 60}  # fmt: skip
    assert N.expected_ids(N.FAST) == my_ids(((0.78, 0.5),), {"KRAKEN": [0], "BINANCE": [59]})
    assert N.expected_counts(N.FAST)["total"] == 480 and len(N.expected_ids(TINY)) == 160
    rid = mine[0]
    s0, f0 = H.MIXES[0]
    assert rid == R.run_id("KRAKEN", "rolling", 0, "grid", "lab", s0, f0, 0.3, "1", None, 500.0, "1x", 10.0)


def test_the_pinned_values_and_the_config_hash():
    assert (N.TOL_SHARE, N.RET_TOL, N.ROUND, N.LEG_COST_TOL, N.CPU_MINUTES_MAX) == (
        1e-6,
        1e-9,
        5e-13,
        1e-9,
        480.0,
    )
    assert (N.MC_BLOCK, N.MC_SIMS, N.MC_SEED, N.MC_PERCENTILE) == (20, 1000, 0, 5)
    assert N.MC_POOL == ("KRAKEN", "rolling", 5000.0, "1x") and N.MIN == 10.0 and N.MAX_RERUNS == 2
    assert N.BANDS == (0.30, 0.50) and N.CAPS == (1, 2, 4, 8, None) and N.WALLETS == WALLETS
    assert (
        N.HYPOTHETICAL
        == "hypothetical: simulated on 2017-2022 prices, in-sample, NautilusTrader, measured costs"
    )
    assert N.WORDING == "worst drop in 2017-2022 (any 12 months or the whole period)"
    assert N.LAST_CLOSE == pd.Timestamp("2023-01-01", tz="UTC") and N.COMMIT_LIMIT_BYTES == 45_000_000
    assert {"lab/runner/nautilus_keep.py", "lab/runner/nautilus_portfolio.py", "lab/runner/nautilus_dollars.py",
            "lab/costs/fees.py"} <= set(N.NAUTILUS_FILES)  # fmt: skip
    assert {"uv.lock", "pyproject.toml", "research/hold-mix-fees/nautilus_rerun.py",
            "tests/test_holdfees_nautilus_rerun.py"} <= set(N.RECORDED_FILES)  # fmt: skip
    hashes = N.all_hashes({}, None)
    base = N.config_hash(hashes)
    assert N.config_hash({**hashes, "uv.lock": "0"}) != base
    with pytest.MonkeyPatch.context() as mp:
        mp.setitem(N.READINGS, "match", N.READINGS["match"] + " ")
        assert N.config_hash(hashes) != base


def test_the_pinned_files_are_run_0_s_lab_and_config_files_and_run_py(run0, tmp_path):
    """12.6 (c) and L5: run 0's lab/ and config/ files and research/hold-mix-fees/run.py, each at its recorded
    SHA-256."""
    start = json.loads((run0 / "start.json").read_text())
    pinned = N.check_pinned(start["file_hashes"], None)
    assert sorted(pinned) == sorted(
        p
        for p in R.frozen_paths()
        if p.startswith(("lab/", "config/")) or p == "research/hold-mix-fees/run.py"
    )
    assert "lab/runner/holdmin.py" in pinned and "config/costs.yaml" in pinned
    assert "research/hold-mix-fees/run.py" in pinned and N.PINNED_SCRIPTS == (
        "research/hold-mix-fees/run.py",
    )
    assert "research/hold-mix-fees/PLAN.md" not in pinned  # recorded, not pinned (12.6 (c))
    assert not set(N.RECORDED_FILES) & set(pinned)
    with pytest.raises(R.Refusal, match="not run.py's"):
        N.check_pinned({k: v for k, v in start["file_hashes"].items() if k != "lab/runner/keep.py"}, None)
    with pytest.raises(R.Refusal, match=r"12.6 \(c\).*lab/runner/keep.py"):
        N.check_pinned({**start["file_hashes"], "lab/runner/keep.py": "0" * 64}, None)
    # L5: run.py changed after the reported run is refused, as holdmin.py's change is; a record without it too
    for rel in ("research/hold-mix-fees/run.py", "lab/runner/holdmin.py"):
        with pytest.raises(R.Refusal, match=rf"12.6 \(c\) and L5: \['{rel}'\] differ"):
            N.check_pinned({**start["file_hashes"], rel: "0" * 64}, None)
    with pytest.raises(R.Refusal, match="not run.py's"):
        N.check_pinned(
            {k: v for k, v in start["file_hashes"].items() if k != "research/hold-mix-fees/run.py"}, None
        )
    assert (
        N.check_pinned({**start["file_hashes"], "research/hold-mix-fees/PLAN.md": "0" * 64}, None) == pinned
    )
    cfg = tmp_path / "cfg"
    shutil.copytree(CONFIG_DIR, cfg)
    (cfg / "costs.yaml").write_text((cfg / "costs.yaml").read_text() + "\n")
    with pytest.raises(R.Refusal, match="config/costs.yaml"):
        N.check_pinned(start["file_hashes"], cfg)


# ------------------------------------------------------------------------------------------------ the dry rerun


def test_a_dry_rerun_pairs_every_run_in_order_and_reproduces_run_0_bit_for_bit(done, run0):
    runs, start = done["runs"], done["start"]
    assert runs["run_id"].tolist() == my_ids(((0.78, 0.5),), {"KRAKEN": [0], "BINANCE": [59]})
    zero = pd.read_parquet(run0 / "runs.parquet").set_index("run_id")
    for row in runs.itertuples(index=False):
        z = zero.loc[row.run_id]
        assert (row.path_hash_0, row.F_0, row.fees_0) == (
            z["path_hash"],
            z["max_drawdown"],
            z["fees_pct_per_year"],
        )
        assert row.reference_reproduced is True and row.status == "ok"
    assert (runs["first_close"] <= N.LAST_CLOSE).all() and (runs["last_close"] <= N.LAST_CLOSE).all()
    assert done["asked"] and all(pd.Timestamp(e) <= N.LAST_CLOSE for e in done["asked"])  # 12.6 (b)
    assert start["reported_run"]["sha256"] == N.run0_sha256(run0) and start["rerun"] == 0
    assert start["nautilus_files"] == {rel: N.current_hash(rel, None) for rel in N.NAUTILUS_FILES}
    assert start["steady"]["min_cash"] == 0.2 and start["min_swap_usd"] == 10.0
    assert start["readings"] == roundtrip(N.READINGS) and start["holdmin_readings"] == roundtrip(
        M.READINGS_PINNED
    )
    log = [json.loads(x) for x in (done["out"] / "tracked" / "RUNLOG.jsonl").read_text().splitlines()]
    assert [(x["rerun"], x.get("event")) for x in log] == [(0, None), (0, "complete")]
    s = done["summary"]
    assert s["status"] == "complete" and s["counts"]["pairs"] == 480 and s["failed_pairs"] == 0
    assert s["report"]["match"]["met"] and s["report"]["app"]["may_show"]


def test_runs_csv_gz_is_runs_parquet_at_full_precision(done):
    runs, rows = done["runs"], done["csv"]
    assert [r["run_id"] for r in rows] == runs["run_id"].tolist() and list(rows[0]) == list(runs.columns)
    for col in runs.columns:
        if col in N.TEXT_COLUMNS or col in N.TIME_COLUMNS or col in N.BOOL_COLUMNS:
            continue
        mine = np.array([math.nan if r[col] is None else r[col] for r in rows], dtype=float)
        np.testing.assert_array_equal(mine, runs[col].to_numpy(dtype=float), err_msg=col)
    data = done["csv_bytes"]
    assert data[4:8] == b"\x00\x00\x00\x00"  # gzip mtime 0
    assert done["summary"]["runs_csv_gz"]["full"]["sha256"] == hashlib.sha256(data).hexdigest()


def test_two_spawned_workers_give_the_same_tables(done, run0, tmp_path):
    out = tmp_path / "w2"
    assert N.main(dry(out, run0, workers=2)) == 0
    assert (out / "tracked" / "runs.csv.gz").read_bytes() == done["csv_bytes"]
    mine = json.loads((out / "tracked" / "summary.json").read_text())
    assert mine == done["summary"]


def test_every_40th_pair_is_rerun_from_scratch_on_both_engines(done):
    """The logged numbers are the engines' own: a few pairs rerun here from the panels."""
    panels = {s: R.load_study_panel(s, catalog_dir=Path("."), config_dir=None, loader=ORIGINAL_LOADER(SEED))
              for s in H.SOURCES}  # fmt: skip
    costs = R.cost_models(None, WALLETS)
    lim = {"min_cash": 0.20, "max_coin": 0.60}
    for row in done["runs"].iloc[::40].itertuples(index=False):
        piece = H.window_slice(panels[row.source], row.first_close, row.last_close,
                               missing=H.MISSING_CLOSES[row.source])  # fmt: skip
        params = R.hold_params(H.mix_targets(row.s, row.f), row.b, int(row.W), None if math.isnan(row.R) else row.R,
                               lim, first_buy_waits=False)  # fmt: skip
        c = costs[(row.V, row.cost)]
        ref = M.hold_mix_min(params, piece, c, min_swap_usd=10.0)
        nt = NK.run(M.hold_mix_min, params, piece, c, min_swap_usd=10.0)
        equity = np.cumprod(1.0 + nt["ret"].to_numpy()[1:])
        f = float(np.min(equity / np.maximum.accumulate(np.maximum(equity, 1.0)) - 1.0))
        assert row.max_drawdown == pytest.approx(f, abs=1e-15)
        assert M.path_hash(ref) == row.path_hash_0 and M.path_hash(nt) == row.path_hash
        assert (row.orders_ref, row.orders_nt) == (len(ref.attrs["orders"]), len(nt.attrs["orders"]))
        assert row.recuts_kept == len(N.kept_recuts(nt))


# --------------------------------------------------------------------- 12.3 - 12.5, recomputed from runs.csv.gz

SRC = {"KRAKEN": 0, "BINANCE": 1}
COST = {"1x": 0, "2x": 1}
SCOPE = {"rolling": 0, "full": 1}


def order_key(r: dict) -> tuple:
    """12.3's tie order, written here: Kraken before Binance, wallet rising, 1x before 2x, window rising with full
    runs last, no reset before the yearly one."""
    return (SRC[r["source"]], r["V"], COST[r["cost"]], SCOPE[r["scope"]], r["window"],
            -1.0 if r["R"] is None or math.isnan(r["R"]) else r["R"])  # fmt: skip


def my_extreme(rows: list[dict], col: str, largest: bool, sign: float = 1.0):
    if not rows or any(r["status"] != "ok" for r in rows):
        return None
    best = None
    for r in sorted(rows, key=order_key):
        x = r[col]
        if x is None or math.isnan(x):
            continue
        x = sign * x
        if best is None or (x > best[0] if largest else x < best[0]):
            best = (x, r["run_id"])
    return None if best is None else {"value": best[0], "run_id": best[1], "runs": len(rows)}


def my_median(rows: list[dict], col: str):
    if not rows or any(r["status"] != "ok" for r in rows):
        return None
    return statistics.median(r[col] for r in rows)


def pick(rows, **equal):
    return [r for r in rows if all(r[k] == v for k, v in equal.items())]


def my_n_star(rows: list[dict], b: float) -> str:
    """Rule B per the app's caps, written here: extra out days of a cap over no cap, pair by pair (mix, window); a
    cap passes at median <= 7 and linear 90th percentile <= 30; the tightest cap with every looser one passing."""
    at = [r for r in rows if r["b"] == b]
    if any(r["status"] != "ok" for r in at):
        return H.MISSING
    none = {(r["s"], r["f"], r["window"]): r["out_days_per_year"] for r in at if r["cap"] == "none"}
    best = None
    for cap in ("8", "4", "2", "1"):
        x = np.array(
            [r["out_days_per_year"] - none[(r["s"], r["f"], r["window"])] for r in at if r["cap"] == cap]
        )
        if not (np.median(x) <= 7.0 and np.percentile(x, 90) <= 30.0):
            break
        best = cap
    return H.MORE_THAN_8 if best is None else best


def my_defaults(rows: list[dict], limit: int) -> dict:
    """Section 9.3 written here (as test_holdfees_run.py states it): per bracket, N_G(b) the largest N over both
    sources, the bracket's wallets and both costs; a band is acceptable when every pool's medians give at most 1
    rebalance a month and 0.25% fees a year at N_G(b) (eligible only when N_G(b) <= L); the widest band of the chain
    from 0.50 down that is acceptable at both costs, else at 1x (the fallback), else none."""
    rolling = [r for r in rows if r["scope"] == "rolling"]
    out = {}
    for name, books in M.BRACKETS.items():
        n_g = {}
        for b in (0.3, 0.5):
            ns = [my_n_star(pick(rolling, source=s, V=v, cost=c), b) for s in H.SOURCES for v in books
                  for c in ("1x", "2x")]  # fmt: skip
            n_g[b] = max(
                ns,
                key=lambda n: (
                    4 if n == H.MORE_THAN_8 else (5 if n == H.MISSING else ("1", "2", "4", "8").index(n))
                ),
            )
        if H.MISSING in n_g.values():
            out[name] = H.MISSING
            continue

        def acceptable(b, costs, n_g=n_g, books=books):
            n = n_g[b]
            if n not in ("1", "2", "4", "8") or int(n) > limit:
                return None
            ok = []
            for s in H.SOURCES:
                for v in books:
                    for c in costs:
                        at = [
                            r for r in pick(rolling, source=s, V=v, cost=c) if r["b"] == b and r["cap"] == n
                        ]
                        ok.append(statistics.median(r["rebalances_per_30d"] for r in at) <= 1.0
                                  and statistics.median(r["fees_pct_per_year"] for r in at) <= 0.25)  # fmt: skip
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

        band, label = chain(("1x", "2x")), M.ROBUST_LABEL
        if band == H.NO_BAND:
            band, label = chain(("1x",)), M.FALLBACK_LABEL
        out[name] = {"n_g": {f"{b:g}": n for b, n in n_g.items()},
                     "default": {"band": band, "cap": n_g.get(band), "label": label} if band != H.NO_BAND
                     else {"band": H.NO_BAND, "cap": None, "label": H.NO_BAND_FLAG}}  # fmt: skip
    return out


def my_report(rows: list[dict], lob0: pd.DataFrame, budget, app: dict) -> dict:
    """12.3 items 2-8 and 12.5 written here from the runs table's rows."""
    out = {"item_2": [], "items_3_4_8": [], "item_5": [], "item_6": [], "item_7": [], "labels": []}
    rolling = [r for r in rows if r["scope"] == "rolling"]
    for b in (0.3, 0.5):
        for cap in CAP_LABELS:
            at = [r for r in rolling if r["b"] == b and r["cap"] == cap]
            for v in WALLETS:
                k1, b1, k2 = (pick(at, source=s, V=v, cost=c) for s, c in (("KRAKEN", "1x"), ("BINANCE", "1x"),
                                                                           ("KRAKEN", "2x")))  # fmt: skip
                entry = {"b": b, "cap": cap, "V": v, "runs": len(k1)}
                for name, pool in (("kraken_1x", k1), ("binance_1x", b1), ("kraken_2x", k2)):
                    entry[name] = {c: my_median(pool, c) for c in ("rebalances_per_30d", "fees_pct_per_year",
                                                                  "gas_pct_per_year", "dist_mean",
                                                                  "out_days_per_year")}  # fmt: skip
                kept, sent = sum(r["kept_swaps"] for r in k1), sum(r["sent_swaps"] for r in k1)
                entry["held_back_share"] = kept / (kept + sent) if kept + sent else None
                out["item_2"].append(entry)
                out["item_7"].append({"b": b, "cap": cap, "V": v,
                                      "gas_usd_per_year_1x": my_median(pick(at, source="KRAKEN", V=v, cost="1x"),
                                                                       "gas_usd_per_year"),
                                      "gas_usd_per_year_2x": my_median(pick(at, source="KRAKEN", V=v, cost="2x"),
                                                                       "gas_usd_per_year")})  # fmt: skip
    lo_rows = [r for r in lob0.to_dict("records") if r["scope"] == "full" and r["V"] in WALLETS]
    for s, f in [m for m in H.MIXES if any(r["s"] == m[0] and r["f"] == m[1] for r in rows)]:
        mix = [r for r in rows if r["s"] == s and r["f"] == f]
        lo = [r for r in lo_rows if r["s"] == s and r["f"] == f]
        for r in lo:
            r["R"] = None if math.isnan(r["R"]) else r["R"]
        for b in (0.3, 0.5):
            for cap in CAP_LABELS:
                at = [r for r in mix if r["b"] == b and r["cap"] == cap]
                mc = [r for r in at if (r["source"], r["scope"], r["V"], r["cost"]) == ("KRAKEN", "rolling", 5000.0,
                                                                                      "1x")]  # fmt: skip
                out["items_3_4_8"].append({
                    "s": s, "f": f, "b": b, "cap": cap,
                    "worst_fall": my_extreme(at, "max_drawdown", True, -1.0),
                    "worst_fall_1x": my_extreme([r for r in at if r["cost"] == "1x"], "max_drawdown", True, -1.0),
                    "worst_day": my_extreme([r for r in at if r["scope"] == "full"], "worst_day", False),
                    "worst_day_limit_only": my_extreme(lo, "worst_day", False),
                    "reshuffled_fall": {"median": statistics.median(r["mc_fall"] for r in mc),
                                        "largest": my_extreme(mc, "mc_fall", True), "windows": len(mc)},
                })  # fmt: skip
        fall = my_extreme([r for r in mix if r["b"] in (0.3, 0.5) and r["cap"] in CAP_LABELS], "max_drawdown",
                          True, -1.0)  # fmt: skip
        label = H.MISSING if fall is None or budget is None else (M.STEADY if fall["value"] <= budget
                                                                  else M.NOT_STEADY)  # fmt: skip
        out["labels"].append({"s": s, "f": f, "fall": None if fall is None else fall["value"], "label": label,
                              "run_id": None if fall is None else fall["run_id"]})  # fmt: skip
    shares = sorted({r["s"] for r in rows})
    for name, books in M.BRACKETS.items():
        d = app[name]["default"] if isinstance(app.get(name), dict) else None
        setting = None if d is None or d["band"] == H.NO_BAND else (d["band"], d["cap"])
        for s in shares:
            got = None
            if setting is not None:
                got = my_extreme([r for r in rows if r["b"] == setting[0] and r["cap"] == setting[1] and r["s"] == s
                                  and r["V"] in books], "max_in_30d", True)  # fmt: skip
            out["item_5"].append({"bracket": name, "s": s, "max_in_30d": got})
    for b in (0.3, 0.5):
        for cap in CAP_LABELS:
            for s in shares:
                at = [r for r in rows if r["b"] == b and r["cap"] == cap and r["s"] == s]
                entry = {"b": b, "cap": cap, "s": s}
                for col in ("max_leg_pct", "max_day_turnover_pct", "first_max_leg_pct", "first_turnover_pct"):
                    entry[col.replace("_pct", "_share")] = my_extreme(at, col, True, 0.01)
                entry["smallest_usd"] = {f"{v:g}": {c: my_extreme(pick(at, V=v), c, False)
                                                    for c in ("min_swap_brf_usd", "min_swap_limit_usd",
                                                              "min_swap_forced_usd")} for v in WALLETS}  # fmt: skip
                out["item_6"].append(entry)
    return out


def close(a, b) -> bool:
    """Equal values, with floats equal to 1e-12 relative (the medians and sums are computed in another order)."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(close(a[k], b[k]) for k in a)
    if isinstance(a, float) and isinstance(b, float):
        return a == pytest.approx(b, rel=1e-12, abs=1e-15)
    return a == b


def test_every_number_of_12_3_to_12_5_is_recomputed_from_runs_csv_gz(done, run0):
    rows, rep = done["csv"], done["summary"]["report"]
    lob0 = pd.read_parquet(run0 / "runs.parquet")
    lob0 = lob0[lob0["comparator"] == "limit-only"]
    budget = rep["labels_12_5"]["budget"]
    assert budget == 0.35 and rep["label"] == N.HYPOTHETICAL and rep["labels_12_5"]["wording"] == N.WORDING
    mine_app = my_defaults(rows, 2)
    app = rep["item_1_defaults"]
    for name, want in mine_app.items():
        got = app["brackets"][name]
        assert (
            got["default"] == want["default"]
            and {b: x["value"] for b, x in got["N_G"].items()} == want["n_g"]
        )
        assert all(x["shown"] == x["value"] for x in got["N_G"].values())  # none above L here
        assert got["boom"] == H.MISSING  # one Kraken window: fewer than 12 kept
    assert app["same_as_reported_run"] is None and app["difference"].startswith("not comparable")
    mine = my_report(rows, lob0, budget, mine_app)
    assert close(roundtrip(mine["item_2"]), rep["item_2_by_setting"])
    assert close(roundtrip(mine["item_7"]), rep["item_7_gas"])
    assert close(roundtrip(mine["item_6"]), rep["item_6_trade_sizes"])
    assert close(roundtrip(mine["items_3_4_8"]), rep["items_3_4_8_by_mix"])
    got5 = [{k: e[k] for k in ("bracket", "s", "max_in_30d")} for e in rep["item_5_trades_30d"]]
    assert close(roundtrip(mine["item_5"]), got5)
    labels = rep["labels_12_5"]["mixes"]
    assert [{k: x[k] for k in ("s", "f", "fall", "label", "run_id")} for x in labels] == roundtrip(
        mine["labels"]
    )
    assert (
        labels[0]["runs"] == 2 * 5 * (2 + 2 * 2) * 4 * 2
    )  # bands x caps x (windows + sources x resets) x ...
    lo = [r for r in lob0.to_dict("records") if r["V"] in WALLETS and r["s"] == 0.78 and r["f"] == 0.5]
    assert labels[0]["limit_only_fall"] == max(-r["max_drawdown"] for r in lo)
    # the match record, by hand
    match = rep["match"]
    assert (match["pairs"], match["expected"], match["failed"], match["inside"]) == (480, 480, 0, 480)
    for col in ("ret_gap", "F_gap", "swap_gap", "leg_cost_gap_usd"):
        assert match["largest"][col] == max(r[col] for r in rows), col


# --------------------------------------------------------------------------------- 12.3 by hand on small tables


def hand_rows(n: int, **cols) -> pd.DataFrame:
    base = {"run_id": [f"r{i}" for i in range(n)], "source": "KRAKEN", "scope": "rolling", "window": 0,
            "R": math.nan, "V": 5000.0, "cost": "1x", "status": "ok", "s": 0.5, "f": 0.5, "b": 0.3, "cap": "1"}  # fmt: skip
    base.update(cols)
    return pd.DataFrame({k: (v if isinstance(v, list) else [v] * n) for k, v in base.items()})


def test_a_maximum_s_run_is_the_first_in_the_pool_s_order():
    """Equal falls: the run first in the order wins, key by key (Kraken before Binance, wallet rising, 1x before 2x,
    rolling before full, window rising, no reset before 365)."""
    cases = [
        ("source", ["BINANCE", "KRAKEN"]),
        ("V", [50000.0, 500.0]),
        ("cost", ["2x", "1x"]),
        ("scope", ["full", "rolling"]),
        ("window", [30, 12]),
        ("R", [365.0, math.nan]),
    ]
    for col, values in cases:
        rows = hand_rows(2, max_drawdown=[-0.3, -0.3], **{col: values})
        assert N._extreme(rows, "max_drawdown", largest=True, sign=-1.0) == {"value": 0.3, "run_id": "r1",
                                                                              "runs": 2}, col  # fmt: skip
    # an earlier key decides before a later one: Kraken 50,000 USD before Binance 500 USD
    rows = hand_rows(2, max_drawdown=[-0.3, -0.3], source=["BINANCE", "KRAKEN"], V=[500.0, 50000.0])
    assert N._extreme(rows, "max_drawdown", largest=True, sign=-1.0)["run_id"] == "r1"
    rows = hand_rows(3, max_drawdown=[-0.3, -0.3000000000000001, math.nan])
    assert N._extreme(rows, "max_drawdown", largest=True, sign=-1.0)["run_id"] == "r1"  # one ulp more wins
    assert N._extreme(rows, "max_drawdown", largest=False, sign=-1.0)["run_id"] == "r0"
    assert N._extreme(hand_rows(1, max_drawdown=math.nan), "max_drawdown", largest=True) is None
    assert N._extreme(hand_rows(0), "max_drawdown", largest=True) is None
    assert N._extreme(hand_rows(2, max_drawdown=[-0.1, -0.2], status=["ok", "failed"]), "max_drawdown",
                      largest=True) is None  # fmt: skip


def test_medians_of_even_counts_and_pooled_shares_by_hand():
    rows = hand_rows(4, x=[1.0, 4.0, 2.0, 10.0])
    assert N._median(rows, "x") == 3.0  # the mean of the middle two
    assert N._median(hand_rows(2, x=[1.0, 2.0], status=["ok", "failed"]), "x") is None
    assert N._median(hand_rows(0, x=[]), "x") is None
    # the held-back share is pooled: (1 + 0) / (1 + 0 + 1 + 9) = 1/11, not the median or mean of the ratios
    cols = {c: 0.0 for c in ("rebalances_per_30d", "fees_pct_per_year", "gas_pct_per_year", "dist_mean",
                             "out_days_per_year")}  # fmt: skip
    rows = hand_rows(2, kept_swaps=[1.0, 0.0], sent_swaps=[1.0, 9.0], **cols)
    entry = next(e for e in N.item_2(rows) if (e["b"], e["cap"], e["V"]) == (0.3, "1", 5000.0))
    assert entry["held_back_share"] == 1.0 / 11.0 and entry["runs"] == 2
    rows = hand_rows(2, kept_swaps=[0.0, 0.0], sent_swaps=[0.0, 0.0], **cols)
    assert next(e for e in N.item_2(rows) if e["V"] == 5000.0 and e["cap"] == "1")["held_back_share"] is None


def test_item_5_uses_the_bracket_s_reported_setting_when_no_band_met_the_conditions():
    rows = hand_rows(3, max_in_30d=[2.0, 3.0, 3.0], V=[500.0, 5000.0, 15000.0], b=0.5, cap="none")
    app = {"status": "ok", "brackets": {
        "up to 5,000 USD": {"default": {"band": H.NO_BAND}, "reported": {"band": 0.5, "cap": "none"}},
        "above 5,000 USD": {"default": {"band": H.NO_BAND}, "reported": None}}}  # fmt: skip
    got = {e["bracket"]: e for e in N.item_5(rows, app)}
    assert got["up to 5,000 USD"]["max_in_30d"] == {"value": 3.0, "run_id": "r1", "runs": 2}
    assert got["above 5,000 USD"]["setting"] is None and got["above 5,000 USD"]["max_in_30d"] is None
    assert all(e["setting"] is None for e in N.item_5(rows, {"status": "MISSING"}))


def test_n_g_is_shown_with_its_number_above_l():
    assert N.shown_n_g("4", 2) == "4 (above the 2 the app sets on its own)"
    assert N.shown_n_g("2", 2) == "2" and N.shown_n_g("1", 2) == "1"
    assert N.shown_n_g(H.MORE_THAN_8, 2) == H.MORE_THAN_8 and N.shown_n_g(H.MISSING, 2) == H.MISSING
    assert N.shown_n_g("4", None) == "4"


# ---------------------------------------------------------------------- 12.4 and 9.3 with a MISSING input


def test_12_4_compares_each_bracket_s_default_with_the_reported_run_s(done):
    runs, rep = done["runs"], done["summary"]["report"]
    returns = done["summary"]["year_returns"]
    returns = {s: {int(y): v for y, v in r.items()} for s, r in returns.items()}
    app = roundtrip(rep["item_1_defaults"]["app_rule"])
    same = N.defaults_block(runs, 2, returns, {"app_rule": app})
    assert same["same_as_reported_run"] is True and same["difference"] == ""
    moved = json.loads(json.dumps(app))
    moved["brackets"]["up to 5,000 USD"]["default"]["cap"] = "2"
    diff = N.defaults_block(runs, 2, returns, {"app_rule": moved})
    assert diff["same_as_reported_run"] is False
    assert diff["difference"]["reported_run"]["up to 5,000 USD"][1] == "2"
    assert set(diff["difference"]["margins"]) == {"rerun", "reported_run"}
    boom = json.loads(json.dumps(app))
    boom["boom"]["labels"]["above 5,000 USD"] = "ROBUST"
    assert N.defaults_block(runs, 2, returns, {"app_rule": boom})["same_as_reported_run"] is False
    assert N.defaults_block(runs, 2, returns, {})["same_as_reported_run"] is None
    assert (
        N.defaults_block(runs, 2, returns, {"app_rule": {"status": H.MISSING}})["same_as_reported_run"]
        is False
    )
    got = N.report(runs, N.FAST, {"app_limit": 2, "budget": 0.35}, returns, {"app_rule": moved},
                   N.run0_limit_only(Path(done["start"]["reported_run"]["dir"])))  # fmt: skip
    assert got["match"]["met"] and got["app"]["may_show"] is False and got["app"]["why"].startswith("12.4")


def test_a_failed_pair_makes_9_3_and_what_it_feeds_missing_never_filled_from_run_0(done, run0):
    runs = done["runs"].copy()
    rep = done["summary"]["report"]
    returns = {s: {int(y): v for y, v in r.items()} for s, r in done["summary"]["year_returns"].items()}
    i = runs.index[runs["run_id"] == "KRAKEN:rolling:0:grid:lab:0.78:0.5:0.3:1:-:500:1x:10"][0]
    for col in N.MEASURES:
        runs.loc[i, col] = math.nan if runs[col].dtype.kind == "f" else None
    runs.loc[i, "status"] = "failed"
    runs.loc[i, "match"] = False
    app0 = roundtrip(rep["item_1_defaults"]["app_rule"])  # the reported run's 9.3, ok
    lob0 = N.run0_limit_only(run0)
    steady = {"app_limit": 2, "budget": 0.35}
    got = N.report(runs, N.FAST, steady, returns, {"app_rule": app0}, lob0)
    d = got["item_1_defaults"]
    assert roundtrip(d["app_rule"])["brackets"]["up to 5,000 USD"]["N_G"]["0.3"] == H.MISSING
    assert d["same_as_reported_run"] is False  # MISSING is never filled from the reported run
    assert got["labels_12_5"]["mixes"][0]["label"] == H.MISSING
    setting = next(e for e in got["items_3_4_8_by_mix"] if (e["b"], e["cap"]) == (0.3, "1"))
    assert (
        setting["worst_fall"] is None and setting["reshuffled_fall"] is not None
    )  # the 5,000 USD pool is whole
    k1 = next(e for e in got["item_2_by_setting"] if (e["b"], e["cap"], e["V"]) == (0.3, "1", 500.0))
    assert k1["kraken_1x"]["fees_pct_per_year"] is None and k1["held_back_share"] is None
    assert k1["kraken_2x"]["fees_pct_per_year"] is not None
    assert not got["match"]["met"] and got["match"]["failed"] == 1 and not got["app"]["may_show"]


def test_the_label_line_at_its_boundary(done, run0):
    runs = done["runs"]
    fall = done["summary"]["report"]["labels_12_5"]["mixes"][0]["fall"]
    returns = {s: {int(y): v for y, v in r.items()} for s, r in done["summary"]["year_returns"].items()}
    lob0 = N.run0_limit_only(run0)
    for budget, label in ((fall, M.STEADY), (math.nextafter(fall, 0.0), M.NOT_STEADY), (None, H.MISSING)):
        got = N.report(runs, N.FAST, {"app_limit": 2, "budget": budget}, returns, {}, lob0)
        assert got["labels_12_5"]["mixes"][0]["label"] == label


# --------------------------------------------------------------------------- one pair: the match rule and triage


@pytest.fixture(scope="module")
def pair():
    """A Kraken window-0 pair at 500 USD, mix (0.20, 0.75), band 0.30, no cap: it keeps coins (re-cuts)."""
    panel = R.load_study_panel("KRAKEN", catalog_dir=Path("."), config_dir=None, loader=ORIGINAL_LOADER(SEED))
    first, last = {k: (a, z) for k, a, z in H.rolling_windows("KRAKEN")}[0]
    piece = H.window_slice(panel, first, last, missing=H.MISSING_CLOSES["KRAKEN"])
    costs = R.cost_models(None, WALLETS)[(500.0, "1x")]
    lim = {"min_cash": 0.20, "max_coin": 0.60}
    params = R.hold_params(
        H.mix_targets(0.20, 0.75), 0.30, H.wait_days(None), None, lim, first_buy_waits=False
    )
    ref = M.hold_mix_min(params, piece, costs, min_swap_usd=10.0)
    nt = NK.run(M.hold_mix_min, params, piece, costs, min_swap_usd=10.0)
    rm = N.reference_measures(ref, params, costs, 0.30, H.wait_days(None))
    N.nautilus_checks(nt, params, piece, costs)
    nm = N.nautilus_measures(nt, params, costs, 0.30, H.wait_days(None))
    return {"piece": piece, "costs": costs, "params": params, "ref": ref, "nt": nt, "rm": rm, "nm": nm,
            "panel": panel}  # fmt: skip


def with_attrs(res: pd.DataFrame, **attrs) -> pd.DataFrame:
    out = res.copy()
    out.attrs = {**res.attrs, **attrs}
    return out


def test_the_match_rule_by_hand_at_each_boundary():
    good = {**dict.fromkeys(N.FLAG_KEYS, True), **dict.fromkeys(N.GAP_KEYS, 0.0), "ret_excess": 0.0,
            "recut_excess": -math.inf}  # fmt: skip
    assert N.inside(good)
    for key in N.GAP_KEYS:
        assert N.inside({**good, key: 1e-6}) and not N.inside({**good, key: math.nextafter(1e-6, 1.0)}), key
        assert not N.inside({**good, key: math.nan}) and not N.inside({**good, key: math.inf}), key
    for key in ("ret_excess", "recut_excess"):
        assert N.inside({**good, key: 0.0}) and not N.inside({**good, key: 5e-324}), key
        assert not N.inside({**good, key: math.nan}), key
    for key in N.FLAG_KEYS:
        assert not N.inside({**good, key: False}) and not N.inside({**good, key: None}), key
    assert N._share_gap(math.nan, math.nan, 1.0) == 0.0 and N._share_gap(1.0, math.nan, 1.0) == math.inf
    assert N._share_gap(0.25, 0.75, 0.01) == 0.005  # percentage points as a share
    assert set(N.SHARE_GAPS) >= {
        "F_gap",
        "fees_gap",
        "gas_gap",
        "worst_day_gap",
        "worst_week_gap",
        "dist_gap",
    }


def test_compare_on_a_real_pair_and_each_measure_at_its_tolerance(pair, monkeypatch):
    ref, nt, rm, nm, piece = pair["ref"], pair["nt"], pair["rm"], pair["nm"], pair["piece"]
    c = N.compare(ref, rm, nt, nm, piece, 500.0)
    assert c["match"] and c["decisions_equal"] and c["split_close"] == -1 and c["recut_excess"] <= 0.0
    assert len(ref.attrs["fills"]) == len(nt.attrs["fills"]) > 3
    # F within 1e-6 (inclusive): the measured gap set as the tolerance passes, one ulp less fails
    bent = {**nm, "max_drawdown": nm["max_drawdown"] + 3e-7}
    gap = N.compare(ref, rm, nt, bent, piece, 500.0)["F_gap"]
    monkeypatch.setattr(N, "TOL_SHARE", gap)
    assert N.compare(ref, rm, nt, bent, piece, 500.0)["match"]
    monkeypatch.setattr(N, "TOL_SHARE", math.nextafter(gap, 0.0))
    assert not N.compare(ref, rm, nt, bent, piece, 500.0)["match"]
    monkeypatch.undo()
    # equal measures must be equal: 12.2's list written out here (code review, finding 9)
    path_keys = ("out_days_per_year", "in_band_share", "longest_out_days", "rebalances", "rebalances_band",
                 "rebalances_limit", "rebalances_reset", "max_in_30d")  # fmt: skip
    assert N.EQUAL_PATH == path_keys and N.EQUAL_COUNTS == ("kept_swaps", "sent_swaps")
    for key in (*path_keys, "kept_swaps", "sent_swaps"):
        bad = {**nm, key: nm[key] + 1}
        got = N.compare(ref, rm, nt, bad, piece, 500.0)
        assert not got["match"] and (got["path_equal"] is False or got["counts_equal"] is False), key
    # the smallest rebalance and first-buy swaps within 1e-6 of the reference wallet's value (finding 9)
    v = np.asarray(ref.attrs["seen_value"], dtype=float)
    for key in ("min_leg_usd", "first_min_leg_usd"):
        assert math.isfinite(rm[key]) and math.isfinite(nm[key]), key
        near = N.compare(ref, rm, nt, {**nm, key: nm[key] + 0.5e-6 * v.min()}, piece, 500.0)
        assert near["match"] and near["min_swap_gap"] <= 1e-6, key
        far = N.compare(ref, rm, nt, {**nm, key: nm[key] + 2e-6 * v.max()}, piece, 500.0)
        assert not far["match"] and far["min_swap_gap"] >= 2e-6, key
    # each row's return within 1e-9 plus unit_step_bound (inclusive)
    t = len(nt) // 2
    ret = nt["ret"].to_numpy().copy()
    ret[t] += 1e-9
    moved = nt.copy()
    moved["ret"] = ret
    moved.attrs = dict(nt.attrs)
    monkeypatch.setattr(N.NK, "unit_step_bound", lambda res, bars, capital: np.zeros(len(bars)))
    d = abs(float(ref["ret"].iloc[t]) - ret[t])
    others = float(np.max(np.delete(np.abs(ref["ret"].to_numpy() - nt["ret"].to_numpy()), t)))
    monkeypatch.setattr(N, "RET_TOL", max(d, others))
    assert N.compare(ref, rm, moved, nm, piece, 500.0)["ret_excess"] == 0.0
    monkeypatch.setattr(N, "RET_TOL", math.nextafter(d, 0.0))
    assert not N.compare(ref, rm, moved, nm, piece, 500.0)["match"]
    # documented difference (3): the same move inside a unit-step bound of 1e-9 at that row
    monkeypatch.setattr(N, "RET_TOL", 1e-9)
    monkeypatch.setattr(N.NK, "unit_step_bound", lambda res, bars, capital: np.full(len(bars), 1e-9))
    assert N.compare(ref, rm, moved, nm, piece, 500.0)["match"]


def test_re_cuts_are_left_out_of_every_swap_measure_and_compared_with_the_pro_rata_share(pair):
    nt, ref, piece = pair["nt"], pair["ref"], pair["piece"]
    booked, swaps = nt.attrs["fills_usd"], nt.attrs["fills"]
    recut = booked["recut"].to_numpy(dtype=bool)
    assert recut.any() and nt.attrs["recuts"]["kept"].any()  # this pair holds kept coins and their re-cuts
    assert len(swaps) == int((~recut).sum())
    assert (booked.loc[recut, "commission_usd"] == 0.0).all()
    usd = swaps["usd"].to_numpy(dtype=float)
    nm = pair["nm"]
    assert nm["min_swap_brf_usd"] >= 10.0 and nm["min_swap_brf_usd"] in usd  # no re-cut is a smallest swap
    assert nm["gas_usd_per_year"] == pytest.approx(
        pair["costs"].gas_usd_per_trade
        * int((swaps["bar"] >= 2).sum())
        * 365.0
        / ((nt.index[-1] - nt.index[0]).total_seconds() / 86400.0),
        rel=1e-12,
    )  # gas: one per swap, no re-cut
    mine, theirs = N.kept_recuts(nt), N.kept_recuts(ref)
    assert mine.keys() == theirs.keys() and mine
    v = ref.attrs["seen_value"]
    for (bar, asset), x in mine.items():
        assert abs(x - theirs[(bar, asset)]) / v[bar - 1] <= NK.TOL
    slack = NK.unit_step_bound(nt, piece, 500.0)
    assert N.recut_excess(ref, nt, slack) <= 0.0
    # one kept re-cut moved by twice its room: outside the rule
    key = next(iter(mine))
    rc = nt.attrs["recuts"].copy()
    j = rc.index[(rc["bar"] == key[0]) & (rc["asset"] == key[1]) & rc["kept"]][0]
    rc.loc[j, "usd"] = rc.loc[j, "usd"] + 2.0 * (NK.TOL + slack[key[0]]) * v[key[0] - 1] + 1e-9
    bent = with_attrs(nt, recuts=rc)
    assert N.recut_excess(ref, bent, slack) > 0.0
    assert not N.compare(ref, pair["rm"], bent, pair["nm"], piece, 500.0)["match"]


def test_the_measures_are_nautilus_s_own_bookings_on_a_500_usd_wallet(pair):
    """#107 on a 500 USD wallet: the fees a year are Nautilus's booked commissions over its own cost column; a fee
    booked 5e-10 USD off the model moves them by its share; 2e-9 off is a ConsistencyError (stop rule 5)."""
    nt, costs, params = pair["nt"], pair["costs"], pair["params"]
    booked = nt.attrs["fills_usd"][~nt.attrs["fills_usd"]["recut"].to_numpy(dtype=bool)]
    gas = costs.gas_usd_per_trade
    model = [u * costs.rate(u) + gas for u in nt.attrs["fills"]["usd"].tolist()]
    commission = booked["commission_usd"].to_numpy(dtype=float)
    assert max(abs(a - b) for a, b in zip(commission, model, strict=True)) <= 1e-12
    rows = booked["bar"].to_numpy()
    cost = nt["cost"].to_numpy()
    years = 365.0 / ((nt.index[-1] - nt.index[0]).total_seconds() / 86400.0)
    v_row = {t: math.fsum(commission[rows == t]) / cost[t] for t in set(rows.tolist())}
    later = [(c, v_row[t]) for t, c in zip(rows.tolist(), commission, strict=True) if t >= 2]
    nm = pair["nm"]
    assert nm["fees_pct_per_year"] == pytest.approx(100.0 * years * math.fsum((c - gas) / v for c, v in later),
                                                    rel=1e-12)  # fmt: skip
    assert nm["gas_pct_per_year"] == pytest.approx(
        100.0 * years * math.fsum(gas / v for _, v in later), rel=1e-12
    )
    assert nm["first_cost_pct"] == 100.0 * cost[1]
    assert nm["fees_pct_per_year"] == pytest.approx(pair["rm"]["fees_pct_per_year"], rel=1e-9)
    # F, the falls and the closeness numbers are Nautilus's own returns and weights (seen_weights)
    equity = np.cumprod(1.0 + nt["ret"].to_numpy()[1:])
    assert nm["max_drawdown"] == pytest.approx(float(np.min(equity / np.maximum.accumulate(np.maximum(equity, 1.0))
                                                            - 1.0)), abs=1e-15)  # fmt: skip
    seen = N.as_seen(nt)
    assert seen["w_BTC"].tolist() == np.asarray(nt.attrs["seen_weights"])[:, 0].tolist()
    # a fee booked off the model: 5e-10 USD moves the fees a year by its share; 2e-9 stops
    i = next(k for k, t in enumerate(rows.tolist()) if t >= 2)
    for delta, ok in ((5e-10, True), (2e-9, False)):
        usd_log = nt.attrs["fills_usd"].copy()
        j = usd_log.index[~usd_log["recut"].to_numpy(dtype=bool)][i]
        usd_log.loc[j, "commission_usd"] += delta
        bent_cost = cost.copy()
        bent_cost[rows[i]] += delta / v_row[rows[i]]
        bent = nt.copy()
        bent["cost"] = bent_cost
        bent.attrs = {**nt.attrs, "fills_usd": usd_log}
        if not ok:
            with pytest.raises(H.ConsistencyError, match="off the cost model"):
                N.nautilus_measures(bent, params, costs, 0.30, H.wait_days(None))
            continue
        got = N.nautilus_measures(bent, params, costs, 0.30, H.wait_days(None))
        assert got["fees_pct_per_year"] - nm["fees_pct_per_year"] == pytest.approx(
            100.0 * years * delta / v_row[rows[i]], rel=1e-3
        )
        assert got["leg_cost_gap_usd"] >= delta - 1e-12
        for key in ("max_drawdown", "rebalances", "kept_swaps", "gas_usd_per_year"):
            assert got[key] == nm[key], key


def test_the_old_reading_of_the_measures_fails_on_a_500_usd_nautilus_run_and_the_rerun_s_returns(pair):
    """#107's lesson on this rule: Kraken window 0, mix (0.20, 0.00), band 0.30, 500 USD at 1x (found by a search over
    synthetic windows): money_metrics' identity of the model-priced fees with Nautilus's booked cost column fails
    there; the rerun's reading returns, with fees equal to the reference's to 1e-9."""
    piece, costs = pair["piece"], pair["costs"]
    lim = {"min_cash": 0.20, "max_coin": 0.60}
    params = R.hold_params(
        H.mix_targets(0.20, 0.0), 0.30, H.wait_days(None), None, lim, first_buy_waits=False
    )
    nt = NK.run(M.hold_mix_min, params, piece, costs, min_swap_usd=10.0)
    fills = nt.attrs["fills"]
    old = nt.copy()
    old.attrs = {**nt.attrs, "fills": fills.assign(cost=[u * costs.rate(u) + costs.gas_usd_per_trade
                                                         for u in fills["usd"].tolist()])}  # fmt: skip
    with pytest.raises(H.ConsistencyError, match="differ from the cost column"):
        H.money_metrics(old, costs)
    N.nautilus_checks(nt, params, piece, costs)
    got = N.nautilus_measures(nt, params, costs, 0.30, H.wait_days(None))
    ref = M.hold_mix_min(params, piece, costs, min_swap_usd=10.0)
    want = N.reference_measures(ref, params, costs, 0.30, H.wait_days(None))
    for key in (
        "fees_pct_per_year",
        "gas_pct_per_year",
        "first_cost_pct",
        "fees_usd_per_year",
        "max_drawdown",
    ):
        assert got[key] == pytest.approx(want[key], rel=1e-9, abs=1e-15), key


def test_no_look_ahead_in_the_nautilus_strategy_the_rerun_runs(pair):
    """Tamper every field from bar cut on, keeping the open of bar cut (the fill price of close cut - 1's decision,
    #96): every row, decision, what the step saw and every swap before cut is the same."""
    piece, costs, params = pair["piece"], pair["costs"], pair["params"]
    a = pair["nt"]
    rng = np.random.default_rng(5)
    for cut in (int(a.attrs["orders"][2]) + 1, 120, 300):
        bad = piece.copy()
        for asset in ("BTC", "ETH"):
            factor = rng.uniform(0.6, 1.4, len(piece) - cut)
            for col in ("open", "high", "low", "close", "volume"):
                vals = bad[(asset, col)].to_numpy(dtype=float).copy()
                lo = cut + 1 if col == "open" else cut
                vals[lo:] = vals[lo:] * factor[lo - cut :]
                bad[(asset, col)] = vals
            row = bad.index[cut]
            bad.loc[row, (asset, "high")] = bad.loc[
                row, [(asset, "open"), (asset, "high"), (asset, "close")]
            ].max()
            bad.loc[row, (asset, "low")] = bad.loc[
                row, [(asset, "open"), (asset, "low"), (asset, "close")]
            ].min()
        b = NK.run(M.hold_mix_min, params, bad, costs, min_swap_usd=10.0)
        pd.testing.assert_frame_equal(a.iloc[:cut], b.iloc[:cut])
        da = {t: x for t, x in N.decisions(a).items() if t < cut}
        db = {t: x for t, x in N.decisions(b).items() if t < cut}
        assert da == db
        assert a.attrs["seen_value"][:cut].tolist() == b.attrs["seen_value"][:cut].tolist()
        assert a.attrs["seen_weights"][:cut].tolist() == b.attrs["seen_weights"][:cut].tolist()
        fa, fb = a.attrs["fills"], b.attrs["fills"]
        pd.testing.assert_frame_equal(fa[fa["bar"] < cut].reset_index(drop=True),
                                      fb[fb["bar"] < cut].reset_index(drop=True))  # fmt: skip
        assert N.decisions(a) != N.decisions(b) or not a.iloc[cut:].equals(b.iloc[cut:])  # the tamper reached


# ------------------------------------------------------------------------------------------------ the triage


def forced(pair, t: int, w_at_t, v_at_t=None) -> pd.DataFrame:
    """A run of the reference engine whose step is handed ``w_at_t`` (and ``v_at_t``) at close t, recorded as what
    it saw there: a hand-built engine run that decides at t on other inputs."""
    real = M.HoldMinStep.decide

    def decide(self, tt, w, value):
        if tt == t:
            return real(self, tt, tuple(w_at_t), value if v_at_t is None else v_at_t)
        return real(self, tt, w, value)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(M.HoldMinStep, "decide", decide)
        res = M.hold_mix_min(pair["params"], pair["piece"], pair["costs"], min_swap_usd=10.0)
    seen_w = np.asarray(res.attrs["seen_weights"], dtype=float).copy()
    seen_v = np.asarray(res.attrs["seen_value"], dtype=float).copy()
    seen_w[t] = w_at_t
    if v_at_t is not None:
        seen_v[t] = v_at_t
    res.attrs["seen_weights"], res.attrs["seen_value"] = seen_w, seen_v
    return res


def knife(pair, t: int, delta: float) -> tuple[tuple, tuple, float]:
    """At close t: BTC at half its target (a band order) and ETH's swap exactly m +- delta USD."""
    ref = pair["ref"]
    v = float(ref.attrs["seen_value"][t])
    t_btc, t_eth = pair["params"]["w_btc"], pair["params"]["w_eth"]
    w_sent = (0.5 * t_btc, t_eth - (10.0 + delta) / v)  # ETH's swap above the minimum: sent
    w_kept = (0.5 * t_btc, t_eth - (10.0 - delta) / v)  # below: kept
    return w_sent, w_kept, v


def test_the_triage_at_each_boundary_on_hand_built_pairs(pair):
    ref = pair["ref"]
    orders = set(np.asarray(ref.attrs["orders"]).tolist())
    t = next(x for x in range(40, 300) if x not in orders and x - 1 not in orders and x + 1 not in orders)
    piece, capital = pair["piece"], 500.0
    # a standing gap: ETH's swap 1e-10 USD on either side of the minimum, on each engine's own inputs
    w_sent, w_kept, v = knife(pair, t, 1e-10)
    a, b = forced(pair, t, w_sent), forced(pair, t, w_kept)
    da, db = N.decisions(a)[t], N.decisions(b)[t]
    assert da[0] == db[0] == "order" and da[3] == (False, False) and db[3] == (False, True)
    gap = N.triage(pair["params"], a, b, t, piece, capital)
    assert (gap["gap_a"], gap["gap_b"], gap["gap_c"], gap["gap_stands"]) == (True, True, True, True)
    rm = N.reference_measures(a, pair["params"], pair["costs"], 0.30, 1)
    c = N.compare(a, rm, b, rm, piece, capital)  # after the first differing decision nothing more is compared
    assert (c["decisions_equal"], c["split_close"], c["match"]) == (False, t, False)
    assert all(c[k] is None for k in ("legs_equal", "counts_equal", "path_equal"))
    assert all(math.isnan(c[k]) for k in (*N.GAP_KEYS, "recut_excess"))
    inputs = json.loads(gap["gap_inputs"])
    assert inputs["close"] == t and [x["test"] for x in inputs["tests"]] == ["minimum ETH"]
    # (c) fails: the swap 1e-8 USD on either side, beyond V x 5e-13 + |T - w| x |dV| (dV = 0)
    w_sent, w_kept, v = knife(pair, t, 1e-8)
    gap = N.triage(pair["params"], forced(pair, t, w_sent), forced(pair, t, w_kept), t, piece, capital)
    assert (gap["gap_a"], gap["gap_b"], gap["gap_c"], gap["gap_stands"]) == (True, True, False, False)
    # (b) fails: Nautilus's record says what the step, fed its own seen inputs, does not decide
    w_sent, w_kept, v = knife(pair, t, 1e-10)
    b = forced(pair, t, w_kept)
    b2 = with_attrs(b, seen_weights=np.where(np.arange(len(b))[:, None] == t, np.asarray(w_sent),
                                             np.asarray(b.attrs["seen_weights"])))  # fmt: skip
    gap = N.triage(pair["params"], forced(pair, t, w_sent), b2, t, piece, capital)
    assert gap["gap_b"] is False and gap["gap_stands"] is False
    # (a) at its boundary: a return before t off by exactly the tolerance holds, one ulp more fails
    a = forced(pair, t, w_sent)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(N.NK, "unit_step_bound", lambda res, bars, cap: np.zeros(len(bars)))
        for extra, want in ((0.0, True), (1.0, False)):
            ret = b["ret"].to_numpy().copy()
            ret[t - 5] = float(a["ret"].iloc[t - 5])
            d = 1e-9
            ret[t - 5] = ret[t - 5] + d
            gap_d = abs(ret[t - 5] - float(a["ret"].iloc[t - 5]))
            mp.setattr(N, "RET_TOL", gap_d if extra == 0.0 else math.nextafter(gap_d, 0.0))
            moved = b.copy()
            moved["ret"] = ret
            moved.attrs = dict(b.attrs)
            assert N.triage(pair["params"], a, moved, t, piece, capital)["gap_a"] is want
    # no deciding test differs: (c) fails
    held, differ = N.deciding_inputs(pair["params"], a, a, t, 0.0)
    assert held is False and differ == []


def test_triage_a_compares_the_legs_and_re_cuts_filled_on_bar_t(pair):
    """12.2 (a) reads rows 0 .. t, so the legs and kept coins' re-cuts filled on bar t (the order at close t - 1) are
    compared (code review, finding 8). At t = 188 the reference's order at close 187 sends ETH and keeps BTC: ETH's
    leg and BTC's kept re-cut fill on bar 188. Moved past their tolerances on the Nautilus side, (a) fails."""
    t = 188
    orders = np.asarray(pair["ref"].attrs["orders"]).tolist()
    assert t - 1 in orders and t not in orders and t + 1 not in orders
    piece, capital, params = pair["piece"], 500.0, pair["params"]
    w_sent, w_kept, _ = knife(pair, t, 1e-10)
    a, b = forced(pair, t, w_sent), forced(pair, t, w_kept)
    fills, rc = b.attrs["fills"], b.attrs["recuts"]
    at_t = fills.index[fills["bar"].to_numpy() == t]
    kept_t = rc.index[(rc["bar"].to_numpy() == t) & rc["kept"].to_numpy(dtype=bool)]
    assert len(at_t) == 1 and len(kept_t) == 1  # ETH's leg and BTC's kept re-cut on bar t
    v_prev = float(a.attrs["seen_value"][t - 1])
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(N.NK, "unit_step_bound", lambda res, bars, cap: np.zeros(len(bars)))
        assert N.triage(params, a, b, t, piece, capital)["gap_stands"] is True
        for share, want in ((0.5e-6, True), (2e-6, False)):  # the leg's USD within 1e-6 of seen_value[t - 1]
            moved = fills.copy()
            moved.loc[at_t, "usd"] += share * v_prev
            assert N.leg_gap(a, with_attrs(b, fills=moved), upto=t - 1) == 0.0
            assert N.triage(params, a, with_attrs(b, fills=moved), t, piece, capital)["gap_a"] is want, share
        for share, want in ((0.5e-9, True), (3e-9, False)):  # the re-cut within nautilus.TOL (+ 0 bound here)
            moved = rc.copy()
            moved.loc[kept_t, "usd"] += share * v_prev
            got = N.triage(params, a, with_attrs(b, recuts=moved), t, piece, capital)
            assert got["gap_a"] is want and got["gap_stands"] is want, share


def band_edge(pair, t: int, delta: float) -> tuple[tuple, tuple, float]:
    """At close t: BTC at the outermost weight under its target still in its band (|w - T| <= b T, one ulp lower is
    out) and ``delta`` further out (out of band); ETH on its target. Returns the two weight pairs and the weight
    difference as the triage computes it."""
    tw, te = pair["params"]["w_btc"], pair["params"]["w_eth"]
    line = 0.30 * tw
    w0 = tw - line
    while abs(w0 - tw) > line:
        w0 = math.nextafter(w0, 1.0)
    while abs(math.nextafter(w0, 0.0) - tw) <= line:
        w0 = math.nextafter(w0, 0.0)
    assert abs(w0 - tw) <= line < abs(math.nextafter(w0, 0.0) - tw)
    w_in, w_out = (w0, te), (w0 - delta, te)
    return w_in, w_out, abs(w_in[0] - w_out[0])


def test_l4_a_band_edge_stands_only_when_the_weight_difference_is_a_documented_one(pair):
    """Amendment L4: (c) for a band edge also needs the engines' weight difference at t within TOL (1e-9) plus
    unit_step_bound at that row. BTC on its band line on the reference and delta further out on NautilusTrader: the
    original (c) holds for any delta (the bound includes the difference itself); L4 decides."""
    ref = pair["ref"]
    orders = set(np.asarray(ref.attrs["orders"]).tolist())
    t = next(x for x in range(40, 300) if x not in orders and x - 1 not in orders and x + 1 not in orders)
    piece, capital, params = pair["piece"], 500.0, pair["params"]
    assert N.WEIGHT_TOL == NK.TOL == 1e-9

    def gap(delta, slack=None):
        w_in, w_out, dw = band_edge(pair, t, delta)
        a, b = forced(pair, t, w_in), forced(pair, t, w_out)
        assert N.decisions(a).get(t) is None and N.decisions(b)[t][:2] == ("order", "band")
        with pytest.MonkeyPatch.context() as mp:
            bound = np.zeros(len(piece)) if slack is None else slack
            mp.setattr(N.NK, "unit_step_bound", lambda res, bars, cap: bound)
            got = N.triage(params, a, b, t, piece, capital)
        tests = json.loads(got["gap_inputs"])["tests"]
        assert [x["test"] for x in tests] == ["band BTC"] and tests[0]["weight_gap"] == dw
        near = all(
            abs(x - tests[0]["line"]) <= y
            for x, y in (
                (tests[0]["reference"], tests[0]["bound_reference"]),
                (tests[0]["nautilus"], tests[0]["bound_nautilus"]),
            )
        )
        assert near and got["gap_a"] and got["gap_b"]  # the original (c) holds; only L4 can fail it
        return got, dw

    got, _ = gap(5e-10)
    assert got["gap_c"] is True and got["gap_stands"] is True
    got, _ = gap(2e-9)
    assert got["gap_c"] is False and got["gap_stands"] is False
    # at the boundary: the tolerance exactly the weight difference holds, one ulp less fails
    _, dw = gap(2e-9)
    for tol, want in ((dw, True), (math.nextafter(dw, 0.0), False)):
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(N, "WEIGHT_TOL", tol)
            assert gap(2e-9)[0]["gap_stands"] is want
    # unit_step_bound at row t counts, and only at row t
    at_t = np.zeros(len(piece))
    at_t[t] = 2e-9
    assert gap(2e-9, slack=at_t)[0]["gap_stands"] is True
    before = np.zeros(len(piece))
    before[t - 1] = 2e-9
    assert gap(2e-9, slack=before)[0]["gap_stands"] is False


def test_l4_a_limit_edge_and_the_weight_gap_by_hand(pair):
    """L4 on a limit: BTC exactly on the coin limit's line (0.60 + LIMIT_TOL, not breached) on the reference and d
    above it on NautilusTrader; with d 5e-10 the difference stands, with 2e-9 it does not (slack 0). The weight gap
    by hand for every test name tests_at gives: None for the minimum's, the coin's |dw| for a coin's test, the larger
    coin's for the cash limit."""
    ref = pair["ref"]
    t = 100
    line = 0.60 + N.LIMIT_TOL
    for d, want in ((5e-10, True), (2e-9, False)):
        w_r, w_n = (line, 0.10), (line + d, 0.10)
        seen = np.asarray(ref.attrs["seen_weights"], dtype=float).copy()
        a = with_attrs(ref, seen_weights=np.where(np.arange(len(seen))[:, None] == t, np.asarray(w_r), seen))
        b = with_attrs(ref, seen_weights=np.where(np.arange(len(seen))[:, None] == t, np.asarray(w_n), seen))
        held, differ = N.deciding_inputs(pair["params"], a, b, t, 0.0)
        assert [x["test"] for x in differ] == ["coin limit BTC"] and differ[0]["weight_gap"] == abs(
            w_n[0] - w_r[0]
        )
        assert differ[0]["weight_bound"] == 1e-9 and held is want and differ[0]["within"] is want
        held, _ = N.deciding_inputs(pair["params"], a, b, t, 2e-9)  # the row's unit_step_bound added
        assert held is True
    w, other = (0.30, 0.20), (0.30 + 3e-10, 0.20 - 7e-10)
    for name in N.tests_at(pair["params"], w, 500.0, other, 500.0):
        got = N.weight_gap(name, w, other)
        if name.startswith(("minimum", "above 0")):
            assert got is None, name
        elif name == "cash limit":
            assert got == max(abs(0.30 - other[0]), abs(0.20 - other[1])), name
        else:
            coin = ("BTC", "ETH").index(name.split()[-1])
            assert got == abs(w[coin] - other[coin]), name


def test_the_step_s_tests_at_their_lines_by_hand():
    lim = {"min_cash": 0.20, "max_coin": 0.60}
    p = R.hold_params(H.mix_targets(0.78, 0.5), 0.30, H.wait_days(None), None, lim, first_buy_waits=False)
    tw = p["w_btc"]  # 0.39 each
    line = 0.30 * tw
    w0 = tw - line
    for _ in range(64):  # the float whose distance from the target is exactly b T
        if abs(w0 - tw) == line:
            break
        w0 = math.nextafter(w0, 0.0 if abs(w0 - tw) < line else 1.0)
    assert abs(w0 - tw) == line
    on = (w0, tw)  # BTC exactly on its band line: not out of band
    got = N.tests_at(p, on, 5000.0, on, 5000.0)
    assert got["band BTC"][0] is False and got["band BTC"][1:3] == (line, line)
    out = (math.nextafter(w0, 0.0), tw)
    assert abs(out[0] - tw) > line and N.tests_at(p, out, 5000.0, out, 5000.0)["band BTC"][0] is True
    # the minimum: u = |T - w| V; exactly 10 USD is big enough, the bound V x 5e-13 + |T - w| |dV|
    w = (tw, tw - 10.0 / 5000.0)
    u = abs(tw - w[1]) * 5000.0
    got = N.tests_at(p, w, 5000.0, w, 5001.0)
    assert got["minimum ETH"] == (u >= 10.0, u, 10.0, 5000.0 * 5e-13 + abs(tw - w[1]) * 1.0)
    assert got["above 0 BTC"][0] is False and got["minimum BTC"][0] is False  # BTC on target: no swap
    # the limits: each at its line plus LIMIT_TOL (strict), the cash limit's bound two rounded weights
    lt = N.LIMIT_TOL
    w = (0.60 + lt, 0.10)
    got = N.tests_at(p, w, 5000.0, (0.60, 0.10), 5000.0)
    assert got["coin limit BTC"][0] is False and got["coin limit BTC"][3] == 5e-13 + abs(w[0] - 0.60)
    w = (math.nextafter(0.60 + lt, 1.0), 0.10)
    assert N.tests_at(p, w, 5000.0, w, 5000.0)["coin limit BTC"][0] is True
    got = N.tests_at(p, (0.41, 0.40), 5000.0, (0.41, 0.39), 5000.0)
    x, x_other = 0.41 + 0.40, 0.41 + 0.39
    assert got["cash limit"] == (x > 1.0 - 0.20 + lt, x, 1.0 - 0.20 + lt, 1e-12 + abs(x - x_other))
    assert got["kept cash limit BTC"][2] == 1.0 - 0.20 - 0.02 + lt


def test_the_helpers_refuse_and_flag_by_hand(pair, run0, tmp_path):
    ref, nt, rm, nm = pair["ref"], pair["nt"], pair["rm"], pair["nm"]
    assert (
        N.current_hash("no/such/file.py", None) is None
        and N.first_split(N.decisions(ref), N.decisions(nt)) is None
    )
    with pytest.raises(R.Refusal, match="holds no real run"):
        N.reported_run([{"script": "run.py", "run": 0, "data": "synthetic"}])
    with pytest.raises(R.Refusal, match="not one 'complete'"):
        N.reported_run([{"script": "run.py", "run": 0, "data": "real"}, {"script": "run.py", "run": 0,
                        "data": "real", "event": "complete"}, {"script": "run.py", "run": 0, "data": "real",
                        "event": "complete"}])  # fmt: skip
    zero = copy_run0(run0, tmp_path / "z")
    edit_start(zero, lambda st: st.pop("panels"))
    with pytest.raises(R.Refusal, match="no file_hashes or panels"):
        N.read_run0(zero, True, SEED)
    fills = nt.attrs["fills"]
    other = with_attrs(nt, fills=fills.assign(asset=fills["asset"].map({"BTC": "ETH", "ETH": "BTC"})))
    assert N.leg_gap(ref, other) == math.inf  # other legs
    assert N.min_leg_gap(ref, nt, rm, {**nm, "min_leg_usd": math.nan}) == math.inf  # NaN on one side
    assert N.min_leg_gap(ref, nt, {**rm, "min_leg_usd": math.nan}, {**nm, "min_leg_usd": math.nan}) <= 1e-6
    with pytest.raises(H.ConsistencyError, match="not the swap log's legs"):
        N.booked_fees(other, pair["costs"])
    # a coin with target 0 has no band test; no limits read, no limit tests
    p0 = {**pair["params"], "w_eth": 0.0, "min_cash": None, "max_coin": None, "headroom": 0.0}
    got = N.tests_at(p0, (0.1, 0.0), 500.0, (0.1, 0.0), 500.0)
    assert "band ETH" not in got and "band BTC" in got and not any("limit" in k for k in got)
    # the replay writes a held close and a close below the minimum as the run does
    times = pair["piece"].index.asi8.tolist()
    seen_w = np.asarray(ref.attrs["seen_weights"], dtype=float).copy()
    seen_v = np.asarray(ref.attrs["seen_value"], dtype=float).copy()
    t0 = int(ref.attrs["orders"][1])
    tw = (pair["params"]["w_btc"], pair["params"]["w_eth"])
    seen_w[t0 + 1] = (tw[0] * 0.5, tw[1])  # out of band the close after an order, inside a 15-day wait
    wait = {**pair["params"], "wait_days": 15}
    assert N.replay(wait, times, seen_w, seen_v, t0 + 1) == ("held",)
    seen_v[t0 + 1] = 1.0  # a wallet of 1 USD: every swap below the minimum
    assert N.replay(pair["params"], times, seen_w, seen_v, t0 + 1) == ("below",)


def test_a_gap_that_stands_is_logged_and_one_that_fails_breaks_the_match(done):
    runs = done["runs"].copy()
    rows = [0, 1]
    runs.loc[rows, "match"] = False
    runs.loc[rows, "gap_stands"] = [True, False]
    runs.loc[rows, "gap_inputs"] = ["{}", "{}"]
    m = N.match_record(runs, N.FAST)
    assert (m["standing_gaps"], m["failing_gaps"], m["met"]) == (1, 1, False)
    assert m["standing"]["wallets"] == [float(runs.loc[0, "V"])]
    runs.loc[1, "gap_stands"] = True
    m = N.match_record(runs, N.FAST)
    assert (m["standing_gaps"], m["failing_gaps"], m["met"]) == (2, 0, True)
    assert not N.match_record(runs.iloc[1:], N.FAST)["met"]  # a pair of the list missing


# ------------------------------------------------------------------------------------------- stops and refusals


@pytest.fixture
def tiny(monkeypatch):
    monkeypatch.setattr(N, "FAST", TINY)


def test_a_reference_run_one_ulp_off_run_0_stops_the_rerun(run0, tmp_path, tiny):
    for col in ("max_drawdown", "fees_pct_per_year", "path_hash"):
        zero = copy_run0(run0, tmp_path / f"z-{col}")
        table = pd.read_parquet(zero / "runs.parquet")
        i = table.index[table["run_id"] == N.expected_ids(TINY)[7]][0]
        table.loc[i, col] = "x" if col == "path_hash" else math.nextafter(table.loc[i, col], 1.0)
        table.to_parquet(zero / "runs.parquet")
        out = tmp_path / f"o-{col}"
        assert N.main(dry(out, zero)) == 3
        assert "the reported run's" in stopped(out, "5")["stop"]["message"]


def test_a_reference_run_that_raises_stops_the_rerun(run0, tmp_path, monkeypatch, tiny):
    monkeypatch.setattr(N.K, "check_keep", lambda res: (_ for _ in ()).throw(RuntimeError("planted")))
    out = tmp_path / "o"
    assert N.main(dry(out, run0)) == 3
    assert "fresh reference run raised" in stopped(out, "5")["stop"]["message"]


@pytest.mark.parametrize("error", [NautilusRunError("planted"), H.ConsistencyError("planted")])
def test_a_nautilus_run_s_own_consistency_error_stops_the_rerun(run0, tmp_path, monkeypatch, tiny, error):
    monkeypatch.setattr(N.NK, "run", lambda *a, **k: (_ for _ in ()).throw(error))
    out = tmp_path / "o"
    assert N.main(dry(out, run0)) == 3
    assert "own check" in stopped(out, "5")["stop"]["message"]


@pytest.mark.parametrize("check", ["check_min", "check_book"])
def test_a_nautilus_run_that_fails_its_checks_stops_the_rerun(run0, tmp_path, monkeypatch, tiny, check):
    calls = []
    real = getattr(N.K if check == "check_book" else N.M, check)

    def spy(res, *a, **k):
        calls.append(len(res))
        if check == "check_book" or "fills_usd" in res.attrs:  # Nautilus runs only (check_min runs on both)
            raise H.ConsistencyError("planted")
        return real(res, *a, **k)

    monkeypatch.setattr(N.K if check == "check_book" else N.M, check, spy)
    out = tmp_path / "o"
    assert N.main(dry(out, run0)) == 3
    assert "fails its checks" in stopped(out, "5")["stop"]["message"] and calls


def test_every_nautilus_run_gets_its_checks_and_a_fee_off_the_model_stops(run0, tmp_path, monkeypatch, tiny):
    seen = {"min": 0, "keep": 0, "book": []}
    real_min, real_keep, real_book = N.M.check_min, N.K.check_keep, N.K.check_book

    def check_min(res, params, m=None):
        seen["min"] += 1
        return real_min(res, params, m)

    def check_keep(res):
        seen["keep"] += 1
        return real_keep(res)

    def check_book(res, piece, costs, tol=1e-12):
        seen["book"].append(tol)
        return real_book(res, piece, costs, tol)

    monkeypatch.setattr(N.M, "check_min", check_min)
    monkeypatch.setattr(N.K, "check_keep", check_keep)
    monkeypatch.setattr(N.K, "check_book", check_book)
    assert N.main(dry(tmp_path / "o", run0)) == 0
    assert (
        seen["min"] == seen["keep"] == 320 and len(seen["book"]) == 160
    )  # both engines; the book on Nautilus's
    assert all(NK.TOL <= tol <= NK.TOL + 1e-6 for tol in seen["book"])
    real_run = N.NK.run

    def off(*a, **k):
        res = real_run(*a, **k)
        log = res.attrs["fills_usd"].copy()
        log.loc[log.index[0], "commission_usd"] += 2e-9
        res.attrs["fills_usd"] = log
        return res

    monkeypatch.setattr(N.NK, "run", off)
    out = tmp_path / "o2"
    assert N.main(dry(out, run0)) == 3
    assert "off the cost model" in stopped(out, "5")["stop"]["message"]


def test_a_failed_nautilus_run_is_logged_counted_and_makes_what_it_feeds_missing(
    run0, tmp_path, monkeypatch, tiny
):
    real_run = N.NK.run
    target = {"n": 0}

    def flaky(rule, params, bars, costs, **k):
        target["n"] += 1
        if target["n"] == 3:
            raise RuntimeError("planted engine failure")
        return real_run(rule, params, bars, costs, **k)

    monkeypatch.setattr(N.NK, "run", flaky)
    out = tmp_path / "o"
    assert N.main(dry(out, run0)) == 0
    got = outputs(out)
    bad = got["runs"][got["runs"]["status"] != "ok"]
    assert len(bad) == 1 and bad["run_id"].iloc[0] == N.expected_ids(TINY)[2]
    assert bad["error"].iloc[0] == "RuntimeError: planted engine failure" and math.isnan(
        bad["max_drawdown"].iloc[0]
    )
    failures = pd.read_parquet(out / "rerun0" / "failures.parquet")
    assert (
        failures["run_id"].tolist() == bad["run_id"].tolist() and "planted" in failures["traceback"].iloc[0]
    )
    rep = got["summary"]["report"]
    assert rep["match"]["failed"] == 1 and not rep["match"]["met"] and not rep["app"]["may_show"]
    assert rep["labels_12_5"]["mixes"][0]["label"] == H.MISSING
    assert got["summary"]["counts"]["pairs"] == 160


@pytest.mark.parametrize("how", ["lost", "twice"])
def test_a_lost_or_doubled_pair_stops_the_rerun_at_the_count(run0, tmp_path, monkeypatch, tiny, how):
    real = N._block

    def block(*a, **k):
        got = real(*a, **k)
        runs = got["runs"]
        got["runs"] = runs.iloc[1:] if how == "lost" else pd.concat([runs, runs.iloc[:1]], ignore_index=True)
        return got

    monkeypatch.setattr(N, "_block", block)
    out = tmp_path / "o"
    assert N.main(dry(out, run0)) == 3
    msg = stopped(out, "5")["stop"]["message"]
    assert (
        f"{how} ['BINANCE:rolling:59" in msg
        and "320" not in msg
        and ("158" if how == "lost" else "162") in msg
    )
    assert (out / "rerun0" / "blocks" / "KRAKEN-rolling-00.runs.parquet").exists()  # the block kept


def test_a_bar_after_the_last_train_close_stops_the_rerun_and_a_request_past_it_is_refused(run0, tmp_path,
                                                                                         monkeypatch, tiny):  # fmt: skip
    def late(seed):
        inner = ORIGINAL_LOADER(seed)

        def loader(instrument, interval, start=None, end=None, catalog_dir=None):
            bars = inner(instrument, interval, start=start, end=end, catalog_dir=catalog_dir)
            extra = bars.iloc[[-1]].copy()
            extra.index = extra.index + pd.Timedelta(days=1)
            return pd.concat([bars, extra])

        return loader

    monkeypatch.setattr(R, "synthetic_bar_loader", late)
    out = tmp_path / "o"
    assert N.main(dry(out, run0)) == 3
    stopped(out, "3")
    asked = []
    guard = N.request_guard(lambda *a, **k: asked.append(k) or "bars")
    for end in (None, "2023-01-01 00:00:01", pd.Timestamp("2023-01-02", tz="UTC")):
        with pytest.raises(N.HoldoutWindowError):
            guard("BTCUSD", "1d", end=end)
    assert asked == []
    assert (
        guard("BTCUSD", "1d", end="2023-01-01") == "bars" and len(asked) == 1
    )  # naive: read as UTC, inclusive


def test_panels_unlike_run_0_s_stop_the_rerun(run0, tmp_path, tiny):
    zero = copy_run0(run0, tmp_path / "z")
    edit_start(zero, lambda s: s["panels"]["BINANCE"].update(hash="0" * 64))
    out = tmp_path / "o"
    assert N.main(dry(out, zero)) == 3
    assert "BINANCE" in stopped(out, "2")["stop"]["message"]


def test_a_file_or_run_0_s_records_changing_during_the_rerun_stop_it(run0, tmp_path, monkeypatch, tiny):
    real_hashes = N.all_hashes
    calls = {"n": 0}

    def moving(pinned, config_dir):
        calls["n"] += 1
        got = real_hashes(pinned, config_dir)
        return {**got, "uv.lock": "moved"} if calls["n"] > 1 else got

    monkeypatch.setattr(N, "all_hashes", moving)
    out = tmp_path / "o"
    assert N.main(dry(out, run0)) == 3
    assert "hashed file changed" in stopped(out, "5")["stop"]["message"]
    monkeypatch.setattr(N, "all_hashes", real_hashes)
    zero = copy_run0(run0, tmp_path / "z")
    real_block = N._block

    def touch(*a, **k):
        (zero / "decision.json").write_text((zero / "decision.json").read_text() + " ")
        return real_block(*a, **k)

    monkeypatch.setattr(N, "_block", touch)
    out = tmp_path / "o2"
    assert N.main(dry(out, zero)) == 3
    assert "reported run's records changed" in stopped(out, "5")["stop"]["message"]


def test_a_crash_is_recorded_and_raised(run0, tmp_path, monkeypatch, tiny):
    monkeypatch.setattr(N, "report", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("planted crash")))
    out = tmp_path / "o"
    with pytest.raises(RuntimeError, match="planted crash"):
        N.main(dry(out, run0))
    summary = json.loads((out / "rerun0" / "summary.json").read_text())
    assert summary["status"].startswith("crashed: RuntimeError") and "planted crash" in summary["traceback"]
    assert (out / "rerun0" / "runs.parquet").exists()  # every pair logged before the crash
    log = [json.loads(x) for x in (out / "tracked" / "RUNLOG.jsonl").read_text().splitlines()]
    assert log[-1]["event"] == "crashed"


def test_the_start_record_and_the_runlog_line_come_before_any_bar(run0, tmp_path, monkeypatch, tiny):
    out = tmp_path / "o"

    def first(*a, **k):
        assert (out / "rerun0" / "start.json").exists() and (out / "tracked" / "start.json").exists()
        log = [json.loads(x) for x in (out / "tracked" / "RUNLOG.jsonl").read_text().splitlines()]
        assert log == [{**log[0], "rerun": 0, "data": "synthetic"}] and "event" not in log[0]
        raise R.Stop("5", "stand-in: no bars")

    monkeypatch.setattr(N, "load_panels", first)
    assert N.main(dry(out, run0)) == 3
    stopped(out, "5")


@pytest.mark.parametrize("how", ["outside", "split"])
def test_a_pair_outside_the_rule_is_triaged_logged_and_does_not_stop_the_rerun(run0, tmp_path, monkeypatch, tiny,
                                                                              how):  # fmt: skip
    """A pair outside the rule with equal decisions cannot stand; one whose decisions differ is triaged by the
    script ((a)-(c)) and logged; neither stops the rerun, and the match rule is not met."""
    real = N.compare
    calls = {"n": 0}

    def bent(ref, rm, nt, nm, piece, capital):
        calls["n"] += 1
        c = real(ref, rm, nt, nm, piece, capital)
        if calls["n"] == 5:
            if how == "outside":
                c.update(F_gap=2e-6, match=False)
            else:  # say the engines first part at the first order after the first buy
                c.update(decisions_equal=False, split_close=int(ref.attrs["orders"][1]), match=False)
        return c

    monkeypatch.setattr(N, "compare", bent)
    out = tmp_path / "o"
    assert N.main(dry(out, run0)) == 0
    got = outputs(out)
    gap = got["runs"].iloc[4]
    assert not gap["match"] and gap["status"] == "ok"
    if how == "outside":
        assert (gap["gap_a"], gap["gap_b"], gap["gap_c"], gap["gap_stands"]) == (False, False, False, False)
        assert gap["gap_inputs"].startswith("no differing decision")
    else:  # the engines decide alike there: (a) and (b) hold, no deciding test differs, so (c) fails
        assert (gap["gap_a"], gap["gap_b"], gap["gap_c"], gap["gap_stands"]) == (True, True, False, False)
        assert json.loads(gap["gap_inputs"])["tests"] == []
    m = got["summary"]["report"]["match"]
    assert (m["failing_gaps"], m["standing_gaps"], m["met"]) == (1, 0, False)
    assert m["gap_runs"] == [{"run_id": gap["run_id"], "stands": False, "inputs": gap["gap_inputs"]}]
    assert m["standing"] == {"settings": [], "wallets": [], "windows": []}
    assert not got["summary"]["report"]["app"]["may_show"]


@pytest.mark.parametrize("workers", [1, 2])
def test_a_stop_in_a_block_keeps_the_blocks_that_returned(run0, tmp_path, tiny, workers):
    """A reference run off run 0 in Kraken's block (the first) or Binance's (the second): with 1 worker the blocks
    before the stopping one are kept; with 2 spawned workers the block still running when another stops finishes
    and is kept too."""
    zero = copy_run0(run0, tmp_path / "z")
    table = pd.read_parquet(zero / "runs.parquet")
    bad = N.expected_ids(TINY)[0 if workers == 2 else 100]  # Kraken's first pair, or one of Binance's
    i = table.index[table["run_id"] == bad][0]
    table.loc[i, "max_drawdown"] = math.nextafter(table.loc[i, "max_drawdown"], 1.0)
    table.to_parquet(zero / "runs.parquet")
    out = tmp_path / "o"
    assert N.main(dry(out, zero, workers=workers)) == 3
    msg = stopped(out, "5")["stop"]["message"]
    assert bad in msg
    kept = sorted(p.name for p in (out / "rerun0" / "blocks").glob("*.runs.parquet"))
    if workers == 1:
        assert kept == ["KRAKEN-rolling-00.runs.parquet"] and "block BINANCE-rolling-59: " in msg
    else:
        assert kept == ["BINANCE-rolling-59.runs.parquet"] and "block KRAKEN-rolling-00: " in msg
        assert len(pd.read_parquet(out / "rerun0" / "blocks" / kept[0])) == 80
    assert (out / "rerun0" / "runs.parquet").exists()  # the pairs that returned are logged


def test_above_45_mb_the_tracked_table_holds_the_1x_rows(run0, tmp_path, monkeypatch, tiny):
    monkeypatch.setattr(N, "COMMIT_LIMIT_BYTES", 1000)
    out = tmp_path / "o"
    assert N.main(dry(out, run0)) == 0
    got = outputs(out)
    assert [r["cost"] for r in got["csv"]] == ["1x"] * 80
    full = got["summary"]["runs_csv_gz"]
    assert full["tracked"] == "the 1x rows" and full["full"]["rows"] == 160
    assert full["full"]["sha256"] == hashlib.sha256(N.csv_bytes(got["runs"])).hexdigest()
    assert full["tracked_sha256"] == hashlib.sha256(got["csv_bytes"]).hexdigest()


def _no_ok(zero: Path) -> None:
    t = pd.read_parquet(zero / "runs.parquet")
    t.loc[t["run_id"] == N.expected_ids(TINY)[0], "status"] = "failed"
    t.to_parquet(zero / "runs.parquet")


def _drop_one(zero: Path) -> None:
    t = pd.read_parquet(zero / "runs.parquet")
    t[t["run_id"] != N.expected_ids(TINY)[0]].to_parquet(zero / "runs.parquet")


def _twice(zero: Path) -> None:
    t = pd.read_parquet(zero / "runs.parquet")
    pd.concat([t, t[t["run_id"] == N.expected_ids(TINY)[0]]], ignore_index=True).to_parquet(
        zero / "runs.parquet"
    )


@pytest.mark.parametrize(
    "case",
    ["workers", "rerun3", "rerun1", "inside_repo", "results", "seed", "real_run0", "missing", "failed", "twice",
     "pinned", "run_py", "config", "timing", "unreadable"],
)  # fmt: skip
def test_dry_refusals_write_nothing(run0, tmp_path, monkeypatch, capsys, tiny, case):
    zero = copy_run0(run0, tmp_path / "z")
    out = tmp_path / "o"
    args, text = dry(out, zero), {
        "workers": "at least 1", "rerun3": "--rerun 3", "rerun1": "no start line of synthetic rerun 0",
        "inside_repo": "never writes", "results": "never writes", "seed": "synthetic seed 7",
        "real_run0": "is not a run of hold-mix-fees on synthetic data", "missing": "holds no run",
        "failed": "failed", "twice": "twice", "pinned": "12.6 (c)", "run_py": "['research/hold-mix-fees/run.py'] differ",
        "config": "config/splits.yaml",
        "timing": "the timing failed", "unreadable": "cannot read"}[case]  # fmt: skip
    if case == "workers":
        args = dry(out, zero, workers=0)
    elif case in ("rerun3", "rerun1"):
        args = [*args, "--rerun", case[-1]]
    elif case == "inside_repo":
        args = dry(STUDY_DIR / "scratch-out", zero)
    elif case == "results":
        args = dry(R.DEFAULT_OUT / "nautilus-test", zero)
    elif case == "seed":
        args = dry(out, zero, seed=8)
    elif case == "real_run0":
        edit_start(zero, lambda s: s.update(data="real"))
    elif case == "missing":
        _drop_one(zero)
    elif case == "failed":
        _no_ok(zero)
    elif case == "twice":
        _twice(zero)
    elif case == "pinned":
        edit_start(zero, lambda s: s["file_hashes"].update({"lab/runner/holdmin.py": "0" * 64}))
    elif case == "run_py":  # L5: run.py changed after the reported run
        edit_start(zero, lambda s: s["file_hashes"].update({"research/hold-mix-fees/run.py": "0" * 64}))
    elif case == "config":
        cfg = tmp_path / "cfg"
        shutil.copytree(CONFIG_DIR, cfg)
        (cfg / "splits.yaml").write_text((cfg / "splits.yaml").read_text() + "\n")
        args = [*args, "--config-dir", str(cfg)]
    elif case == "timing":
        monkeypatch.setattr(N, "measure_throughput", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    elif case == "unreadable":
        (zero / "decision.json").unlink()
    capsys.readouterr()
    before = files(tmp_path)
    assert N.main(args) == 2
    assert text in capsys.readouterr().err
    assert files(tmp_path) == before and not (STUDY_DIR / "scratch-out").exists()
    assert not (R.DEFAULT_OUT / "nautilus-test").exists()


def test_a_dry_rerun_runs_once_and_rerun_1_follows_rerun_0(run0, tmp_path, monkeypatch, capsys, tiny):
    out = tmp_path / "o"
    monkeypatch.setattr(N, "git_state", lambda: dict(DIRTY))
    assert N.main(dry(out, run0)) == 0
    assert (
        json.loads((out / "rerun0" / "start.json").read_text())["git"]["dirty"] is True
    )  # recorded, not refused
    assert N.main(dry(out, run0)) == 2 and "never resumed" in capsys.readouterr().err
    shutil.rmtree(out / "rerun0")
    assert N.main(dry(out, run0)) == 2 and "already records synthetic rerun 0" in capsys.readouterr().err
    assert N.main(dry(out, run0, "--rerun", "1")) == 0  # a dry rerun 1 needs no PLAN.md item
    assert (out / "tracked" / "rerun1" / "runs.csv.gz").exists()
    assert (out / "tracked" / "runs.csv.gz").read_bytes() != b""  # rerun 0's tracked copy kept
    assert N.main(dry(out, run0, "--rerun", "2")) == 0
    assert N.main(dry(out, run0, "--rerun", "3")) == 2


def test_the_rerun_item_is_read_in_section_14_s_list():
    plan = (STUDY_DIR / "PLAN.md").read_text()
    assert not N.rerun_row_present(plan, 1)
    head, tail = plan.split("\n## 15.", 1)
    row = "- **N1 rerun 1 (2027-01-01):** a stand-in item."
    assert N.rerun_row_present(f"{head}\n{row}\n\n## 15.{tail}", 1)
    assert not N.rerun_row_present(f"{head}\n{row}\n\n## 15.{tail}", 2)
    assert not N.rerun_row_present(f"{head}\n\n## 15.{tail}\n{row}\n", 1)
    assert not N.rerun_row_present(plan.replace("**Amendments.**", f"{row}\n**Amendments.**"), 1)
    assert N.amendments_list("no list") is None


# ------------------------------------------------------------------------------- a real rerun on stand-ins


def stand_in_config(dst: Path, **keys) -> Path:
    """A config copy whose steady entry reads as section 13 needs, then ``keys`` set by key (#55)."""
    shutil.copytree(CONFIG_DIR, dst)
    set_steady_budget(dst, "35")
    for key, value in {"min_cash_pct": "20", "max_coin_pct": "60", "hold_mix_max_rebalances_per_30d": "2",
                       "hold_mix_rebalances_per_30d_choices": "[1, 2, 4, 8, none]", **keys}.items():  # fmt: skip
        if key == "max_drawdown_budget_pct":
            set_steady_budget(dst, value)
        else:
            set_steady_key(dst, key, value)
    return dst


@pytest.fixture
def real_env(run0, monkeypatch, tmp_path):
    """Stand-ins for every folder and file a real rerun reads or writes: results/hold-mix-fees (its run0 the
    synthetic run 0 relabelled real), the tracked folder, PLAN.md, run.py's RUNLOG, data/catalog's SNAPSHOT.json,
    the git state, the Steady values (a config copy as section 13 needs, read through run.py's steady_settings) and
    the timing. N.PLAN_GRID is TINY."""
    results, here, run_here, cat = (
        tmp_path / "results",
        tmp_path / "here",
        tmp_path / "runhere",
        tmp_path / "cat",
    )
    zero = copy_run0(run0, results / "run0")
    edit_start(zero, lambda s: s.update(data="real", synthetic_seed=None,
                                        snapshot={"snapshot_id": R.SNAPSHOT_ID,
                                                  "bars_content_sha256": R.BARS_SHA256}))  # fmt: skip
    here.mkdir()
    (here / "PLAN.md").write_text("**Amendments.**\n- **N1 (2026-12-13):** the rerun.\n\n## 15. Code\n")
    run_here.mkdir()
    (run_here / "RUNLOG.jsonl").write_text(
        json.dumps({"script": "run.py", "run": 0, "data": "real"}) + "\n"
        + json.dumps({"script": "run.py", "run": 0, "data": "real", "event": "complete"}) + "\n"
    )  # fmt: skip
    cat.mkdir()
    (cat / catalog.SNAPSHOT_FILE).write_text(json.dumps({"snapshot_id": R.SNAPSHOT_ID,
                                                         "bars_content_sha256": R.BARS_SHA256}))  # fmt: skip
    cfg = stand_in_config(tmp_path / "cfg")
    real_settings = R.steady_settings
    holder = {"cfg": cfg}
    monkeypatch.setattr(
        R, "steady_settings", lambda config_dir, synthetic: real_settings(holder["cfg"], synthetic)
    )
    for name, value in (("RESULTS", results), ("DEFAULT_OUT", results / "nautilus"), ("DEFAULT_RUN0", zero),
                        ("DEFAULT_CATALOG", cat), ("TRACKED", here / "nautilus"), ("PLAN", here / "PLAN.md"),
                        ("PLAN_GRID", TINY)):  # fmt: skip
        monkeypatch.setattr(N, name, value)
    monkeypatch.setattr(R, "HERE", run_here)
    monkeypatch.setattr(N, "git_state", lambda: dict(CLEAN))
    return {"out": results / "nautilus", "run0": zero, "here": here, "holder": holder, "tmp": tmp_path,
            "cat": cat, "run_here": run_here}  # fmt: skip


def real_args(env, *extra) -> list[str]:
    return ["--out-dir", str(env["out"]), "--run0-dir", str(env["run0"]), "--catalog-dir", str(env["cat"]),
            "--workers", "1", *extra]  # fmt: skip


def test_a_real_rerun_on_stand_ins_records_its_start_then_reads_the_bars_once(real_env, monkeypatch, capsys):
    monkeypatch.setattr(
        N, "measure_throughput", lambda *a, **k: {**TINY_TIMING, "cpu_minutes": 480.0}
    )  # starts
    monkeypatch.setattr(catalog, "load_bars", ORIGINAL_LOADER(SEED))  # synthetic bars, on purpose
    out = real_env["out"]
    assert N.main(real_args(real_env)) == 3  # section 3's panel hash: these are not the real bars
    summary = json.loads((out / "rerun0" / "summary.json").read_text())
    assert summary["status"].startswith("stopped: stop rule 5") and "panel hash" in summary["status"]
    start = json.loads((real_env["here"] / "nautilus" / "start.json").read_text())
    assert start["data"] == "real" and start["reported_run"]["run"] == 0 and start["git"] == CLEAN
    assert start["steady"]["as_section_13"] is True and start["steady"]["budget"] == 0.35
    assert start["risk_levels_sha256"] == hashlib.sha256((real_env["holder"]["cfg"] / "risk_levels.yaml")
                                                         .read_bytes()).hexdigest()  # fmt: skip
    assert start["timing"]["cpu_minutes"] == 480.0 and start["snapshot"]["snapshot_id"] == R.SNAPSHOT_ID
    log = [json.loads(x) for x in (real_env["here"] / "nautilus" / "RUNLOG.jsonl").read_text().splitlines()]
    assert [(x["data"], x.get("event")) for x in log] == [("real", None), ("real", "stop rule 5")]
    capsys.readouterr()
    assert N.main(real_args(real_env)) == 2 and "a rerun is never resumed" in capsys.readouterr().err
    shutil.rmtree(out / "rerun0")
    assert N.main(real_args(real_env)) == 2 and "already records real rerun 0" in capsys.readouterr().err
    assert N.main(real_args(real_env, "--rerun", "1")) == 2 and "N1 rerun 1" in capsys.readouterr().err
    plan = real_env["here"] / "PLAN.md"
    plan.write_text(
        plan.read_text().replace("\n\n## 15.", "\n- **N1 rerun 1 (2027-01-01):** a crash.\n\n## 15.")
    )
    assert N.main(real_args(real_env, "--rerun", "1")) == 3  # past every start guard, to the same data stop


@pytest.mark.parametrize(
    "case",
    ["dirty", "out", "run0_dir", "catalog", "config_dir", "not_complete", "run_mismatch", "snapshot", "min_cash",
     "max_coin", "budget30", "budgetTBD", "limit3", "choices", "projection"],
)  # fmt: skip
def test_real_refusals_write_nothing(real_env, monkeypatch, capsys, case):
    env, args = real_env, real_args(real_env)
    text = {"dirty": "dirty", "out": "--out-dir", "run0_dir": "--run0-dir", "catalog": "--catalog-dir",
            "config_dir": "--config-dir", "not_complete": "not one 'complete'", "run_mismatch": "not the reported run",
            "snapshot": "snapshot", "min_cash": "stop rule 11", "max_coin": "stop rule 11",
            "budget30": "stop rule 11", "budgetTBD": "stop rule 11", "limit3": "stop rule 11",
            "choices": "stop rule 11", "projection": "480"}[case]  # fmt: skip
    if case == "dirty":
        monkeypatch.setattr(N, "git_state", lambda: dict(DIRTY))
    elif case == "out":
        args = [*args, "--out-dir", str(env["tmp"] / "elsewhere")]
    elif case == "run0_dir":
        other = copy_run0(env["run0"], env["tmp"] / "other0")
        args = [*args, "--run0-dir", str(other)]
    elif case == "catalog":
        args = [*args, "--catalog-dir", str(env["tmp"])]
    elif case == "config_dir":
        args = [*args, "--config-dir", str(env["holder"]["cfg"])]
    elif case == "not_complete":
        (env["run_here"] / "RUNLOG.jsonl").write_text(
            json.dumps({"script": "run.py", "run": 0, "data": "real"})
        )
    elif case == "run_mismatch":
        edit_start(env["run0"], lambda s: s.update(run=1))
    elif case == "snapshot":
        edit_start(env["run0"], lambda s: s["snapshot"].update(snapshot_id="other"))
    elif case in ("min_cash", "max_coin", "budget30", "budgetTBD", "limit3", "choices"):
        key, value = {"min_cash": ("min_cash_pct", "21"), "max_coin": ("max_coin_pct", "55"),
                      "budget30": ("max_drawdown_budget_pct", "30"), "budgetTBD": ("max_drawdown_budget_pct", "TBD"),
                      "limit3": ("hold_mix_max_rebalances_per_30d", "3"),
                      "choices": ("hold_mix_rebalances_per_30d_choices", "[1, 2, 4, 16, none]")}[case]  # fmt: skip
        env["holder"]["cfg"] = stand_in_config(env["tmp"] / f"cfg-{case}", **{key: value})
    elif case == "projection":
        monkeypatch.setattr(N, "measure_throughput",
                            lambda *a, **k: {**TINY_TIMING, "cpu_minutes": math.nextafter(480.0, 481.0)})  # fmt: skip
    capsys.readouterr()
    before = files(env["tmp"])
    assert N.main(args) == 2
    assert text in capsys.readouterr().err
    assert files(env["tmp"]) == before


# ------------------------------------------------------------------------------------------------ --time


def test_time_writes_its_projection_to_a_scratch_folder_only(tmp_path, monkeypatch, capsys):
    monkeypatch.undo()  # the real timing, on synthetic bars
    monkeypatch.setattr(catalog, "load_bars", _refuse_real_bars)
    monkeypatch.setattr(N, "TIMING_REPS", 1)
    assert N.main(["--time", "--out-dir", str(STUDY_DIR / "t")]) == 2 and not (STUDY_DIR / "t").exists()
    assert N.main(["--time", "--synthetic", "7", "--out-dir", str(tmp_path)]) == 2
    assert N.main(["--time", "--out-dir", str(tmp_path)]) == 0
    assert "N1 projection" in capsys.readouterr().out
    t = json.loads((tmp_path / "timing.json").read_text())["timing"]
    assert t["counts"] == N.expected_counts(N.PLAN_GRID) and t["limit_cpu_minutes"] == 480.0
    assert len(t["cases"]) == 8 and {c["rows"] for c in t["cases"]} == {365, 2190}
    per = {rows: max(c["seconds"] for c in t["cases"] if c["rows"] == rows) for rows in (365, 2190)}
    want = (241_920 * per[365] + 8_640 * per[2190] + 16_200 * t["seconds_per_mc_fall"]) / 60.0
    assert t["cpu_minutes"] == pytest.approx(want, rel=1e-12) and t["wall_minutes_on_4_workers"] == t[
        "cpu_minutes"] / 4.0  # fmt: skip


def test_a_nautilus_run_s_path_measures_read_the_weights_the_step_saw(pair, monkeypatch):
    """12.2: the band and limit tests of path_metrics read seen_weights on NautilusTrader (12 decimals), not the
    full-precision weight columns."""
    nt = pair["nt"]
    seen = np.asarray(nt.attrs["seen_weights"], dtype=float)
    assert not np.array_equal(seen[:, 0], nt["w_BTC"].to_numpy())  # the two differ on this run
    got = []
    real = H.path_metrics

    def spy(res, **k):
        got.append((res["w_BTC"].to_numpy().copy(), res["w_ETH"].to_numpy().copy()))
        return real(res, **k)

    monkeypatch.setattr(H, "path_metrics", spy)
    N.nautilus_measures(nt, pair["params"], pair["costs"], 0.30, H.wait_days(None))
    assert len(got) == 1
    np.testing.assert_array_equal(got[0][0], seen[:, 0])
    np.testing.assert_array_equal(got[0][1], seen[:, 1])
    got.clear()
    N.reference_measures(pair["ref"], pair["params"], pair["costs"], 0.30, H.wait_days(None))
    np.testing.assert_array_equal(
        got[0][0], pair["ref"]["w_BTC"].to_numpy()
    )  # the reference: its own columns


def test_the_reshuffled_fall_is_recomputed_from_a_nautilus_run_s_returns(done):
    """12.3 item 8 on the Kraken 1x 5,000 USD pairs only: -percentile(block_bootstrap_drawdowns(ret[1:], 20, 1000,
    0), 5), written here; NaN on every other pair."""
    from lab.validation.montecarlo import block_bootstrap_drawdowns

    runs = done["runs"]
    pool = (
        (runs["source"] == "KRAKEN")
        & (runs["scope"] == "rolling")
        & (runs["V"] == 5000.0)
        & (runs["cost"] == "1x")
    )
    assert (
        pool.sum() == 10
        and runs.loc[~pool, "mc_fall"].isna().all()
        and runs.loc[pool, "mc_fall"].notna().all()
    )
    row = runs[pool].iloc[3]
    panel = R.load_study_panel("KRAKEN", catalog_dir=Path("."), config_dir=None, loader=ORIGINAL_LOADER(SEED))
    piece = H.window_slice(panel, row["first_close"], row["last_close"], missing=H.MISSING_CLOSES["KRAKEN"])
    params = R.hold_params(H.mix_targets(row["s"], row["f"]), row["b"], int(row["W"]), None,
                           {"min_cash": 0.20, "max_coin": 0.60}, first_buy_waits=False)  # fmt: skip
    nt = NK.run(
        M.hold_mix_min, params, piece, R.cost_models(None, (5000.0,))[(5000.0, "1x")], min_swap_usd=10.0
    )
    dd = block_bootstrap_drawdowns(nt["ret"].to_numpy()[1:], mean_block=20, n_sims=1000, seed=0)
    assert row["mc_fall"] == -float(np.percentile(dd, 5))
