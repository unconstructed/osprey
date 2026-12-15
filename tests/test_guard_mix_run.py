"""research/guard-mix-stocks/run.py (S3): synthetic dry runs in tmp_path only (no catalog read)."""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import math
import sys

import numpy as np
import pandas as pd
import pytest

from lab.config import REPO_ROOT
from lab.costs.stocks import StockCosts
from lab.runner import dropguard as G

PATH = REPO_ROOT / "research" / "guard-mix-stocks" / "run.py"


def load():
    spec = importlib.util.spec_from_file_location("gm_run", PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["gm_run"] = mod  # dataclasses look their module up while being built
    spec.loader.exec_module(mod)
    mod.FAST = dataclasses.replace(mod.FAST, workers=1)  # in-process: spawned workers cannot import gm_run
    return mod


R = load()


@pytest.fixture(scope="module")
def dry(tmp_path_factory):
    out = tmp_path_factory.mktemp("dry")
    R.real_panel = lambda *a, **k: pytest.fail("a dry run read the catalog")
    assert R.main(["--fast", "--out-dir", str(out)]) == 0
    return out, json.loads((out / "summary.json").read_text())


def test_real_folds_are_the_plan_s():
    idx = pd.DatetimeIndex(pd.bdate_range("1976-01-02", "2014-12-31")).tz_localize("America/New_York")
    folds = R.make_folds(idx.tz_convert("UTC"), R.Settings())
    assert len(folds) == 5
    years = idx.year
    spans = [(years[f.test[0]], years[f.test[-1]]) for f in folds]
    assert spans == [(1993, 1997), (1998, 2002), (2003, 2007), (2008, 2012), (2013, 2014)]
    for f in folds:
        assert f.train[0] == 0 and f.train[-1] == f.test[0] - 1  # expanding from 1976, ends right before the block
    assert all(folds[i].test[-1] + 1 == folds[i + 1].test[0] for i in range(4))


def test_the_dry_run_counts_and_verdict(dry):
    out, d = dry
    assert d["snapshot"] == "synthetic" and len(d["folds"]) == 2
    assert d["counts"]["search_trials"] == 2 * 2 * 8 + 8 + 3247  # S2's strict count included (PLAN section 7)
    items = {g: d["gates"][g]["holds"] for g in ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8")}
    items.update({"PBO": d["standing"]["pbo_holds"], "plateau": d["standing"]["plateau_holds"]})
    assert "regimes" not in d["failed"]  # reported, not gated (M1 Q4)
    assert d["failed"] == [k for k, v in items.items() if not v]
    assert d["verdict"] == ("CANDIDATE" if not d["failed"] else "NOT A CANDIDATE")
    for name in ("s3_seed0_wf00", "s3_seed0_wf01", "s3_seed7_wf00", "s3_final"):
        assert (out / name).is_dir()


def test_g1_to_g3_are_recomputed_from_the_series(dry):
    out, d = dry
    series = pd.read_parquet(out / "series.parquet")
    s, b1, b2 = series["s"], series["b1"], series["b2"]
    years = (s.index[-1] - s.index[0]).days / 365.25
    cagr_s = np.prod(1 + s.to_numpy()) ** (1 / years) - 1
    cagr_b1 = np.prod(1 + b1.to_numpy()) ** (1 / years) - 1

    def sh(x):
        x = x.to_numpy()
        return x.mean() / x.std(ddof=1) * math.sqrt(252)

    g = d["gates"]
    assert g["G2"]["cagr_s"] == pytest.approx(cagr_s, rel=1e-12)
    assert g["G2"]["holds"] == (cagr_s >= cagr_b1 - 0.01)
    assert g["G3"]["sharpe_s"] == pytest.approx(sh(s), rel=1e-9)
    assert g["G3"]["holds"] == (sh(s) >= sh(b1) and sh(s) >= sh(b2))
    # the dry run has no 2000-02 or 2008-09 rows: G1 has no window to judge, so it fails (missing never passes)
    assert all(w["s"] is None for w in g["G1"]["windows"].values()) and g["G1"]["holds"] is False
    # G4: the fifth percentile of the block-bootstrap worst falls, against each budget
    p95 = g["G4"]["mc_p95_worst_fall"]
    assert g["G4"]["levels_within"] == [k for k, v in R.BUDGETS.items() if abs(p95) <= v]
    assert g["G4"]["budget"] == 0.30 and g["G4"]["holds"] == (abs(p95) <= 0.30)  # Balanced's budget only


def test_g6_p_is_recomputed_from_the_draws(dry):
    out, d = dry
    b3 = json.loads((out / "b3.json").read_text())
    r0 = pd.Series(b3["r0"])
    r0_sharpe = r0.mean() / r0.std(ddof=1) * math.sqrt(252)
    assert d["gates"]["G6"]["r0_sharpe"] == pytest.approx(r0_sharpe, rel=1e-9)
    p = (1 + sum(x >= d["gates"]["G6"]["r0_sharpe"] for x in b3["sharpes"])) / (len(b3["sharpes"]) + 1)
    assert d["gates"]["G6"]["b3_p"] == p
    offsets = np.array(b3["offsets"])
    n_span = len(r0) + 1
    assert len(set(offsets)) == len(offsets) == 20
    assert offsets.min() >= 252 and offsets.max() < n_span - 252


def test_a_window_drawdown_example_and_g123_by_hand():
    idx = pd.DatetimeIndex(pd.bdate_range("2000-01-03", "2009-12-31")).tz_localize("America/New_York")
    idx = idx + pd.Timedelta(hours=16)
    b1 = pd.Series(0.0, index=idx.tz_convert("UTC"))
    s = b1.copy()
    b1.iloc[100], s.iloc[100] = -0.6, -0.39  # 2000-02: S falls 39%, B1 60%: 0.39 <= 2/3 x 0.6 = 0.4
    b1.iloc[2000], s.iloc[2000] = -0.3, -0.21  # 2008-09 window: 0.21 > 0.2 -> fails
    out = R.g123(s, b1, b1)
    assert out["G1"]["windows"]["2000-02"]["holds"] is True
    assert out["G1"]["windows"]["2008-09"]["holds"] is False and out["G1"]["holds"] is False


def test_b2_prime_and_best_years_by_hand():
    idx = pd.DatetimeIndex(["2001-06-01 20:00", "2001-12-03 21:00", "2002-03-01 21:00", "2003-01-02 21:00"],
                           tz="UTC")
    w = pd.Series([1.0, 0.5, 0.25, 0.75], index=idx)
    assert R.b2_prime(w, idx).tolist() == [0.6, 0.6, 0.75, (1.0 + 0.5 + 0.25) / 3]  # W in the first year
    ret = pd.Series([0.1, 0.1, -0.2, 0.3], index=idx)
    assert R.best_years(ret) == [2001, 2003]
    assert R.without_years(ret, [2001]).tolist() == [-0.2, 0.3]


def test_guards(tmp_path, monkeypatch):
    assert R.main(["--fast"]) == 2
    assert R.main(["--fast", "--out-dir", str(REPO_ROOT / "results" / "x")]) == 2
    monkeypatch.setattr(R, "git_state", lambda: {"commit": "x", "dirty": True})
    assert R.main([]) == 2
    monkeypatch.setattr(R, "git_state", lambda: {"commit": "x", "dirty": False})
    monkeypatch.setattr(R, "HERE", tmp_path)
    (tmp_path / "RUNLOG.jsonl").write_text(json.dumps({"event": "run0_start"}) + "\n")
    assert R.main([]) == 2  # run 0 runs once
    assert R.main(["--validate"]) == 2  # no summary.json yet


def test_a_bar_after_the_train_window_stops(tmp_path):
    bars = R.synthetic_panel(end="2000-01-05")
    with pytest.raises(R.Stop, match="after the train window"):
        R.train(bars, "synthetic", R.FAST, tmp_path, StockCosts.from_yaml())


def test_s_equals_the_reference_walk_forward(dry, tmp_path):
    out, d = dry
    bars = R.synthetic_panel()
    folds = R.make_folds(bars.index, R.FAST)
    S = R.run_s(d["fold_params"], bars, folds, R.FAST, StockCosts.from_yaml())
    series = pd.read_parquet(out / "series.parquet")
    np.testing.assert_array_equal(S["ret"].to_numpy(), series["s"].to_numpy())
    # and the reference engine on the same slices agrees to 1e-9
    for p, f in zip(d["fold_params"], folds, strict=True):
        start = max(0, f.test[0] - R.FAST.warmup)
        ref = G.drop_guard_60(p, bars.iloc[start : f.test[-1] + 1], StockCosts.from_yaml())["ret"]
        ref = ref[ref.index > bars.index[f.test[0]]]
        assert np.abs(ref.to_numpy() - S["ret"].loc[ref.index].to_numpy()).max() <= 1e-9


def test_validate_dry_run(dry, tmp_path):
    out, d = dry
    if d["verdict"] != "CANDIDATE":
        assert R.main(["--fast", "--validate", "--out-dir", str(out)]) == 2  # only a CANDIDATE earns the look
        summary = json.loads((out / "summary.json").read_text())
        summary["verdict"] = "CANDIDATE"
        (out / "summary.json").write_text(json.dumps(summary))
    assert R.main(["--fast", "--validate", "--out-dir", str(out)]) == 0
    v = json.loads((out / "validate.json").read_text())["validate"]
    assert v["theta_final"] == d["theta_final"] and v["span"][0].startswith("2000-01-03")
    checks = {"a_return": v["cagr"]["s"] >= v["cagr"]["b1"] - 0.01, "b_sharpe": v["sharpe"]["s"] >= v["sharpe"]["b1"],
              "c_worst_fall": v["max_drawdown"]["s"] >= v["max_drawdown"]["b1"]}
    assert v["checks"] == checks and v["holds"] == all(checks.values())
    assert v["verdict"] == ("CANDIDATE" if v["holds"] else "NOT A CANDIDATE")


def test_a_rerun_needs_the_previous_run_s_crash_and_its_amendment(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "git_state", lambda: {"commit": "x", "dirty": False})
    monkeypatch.setattr(R, "HERE", tmp_path)
    (tmp_path / "PLAN.md").write_text("plan\n")
    log = tmp_path / "RUNLOG.jsonl"
    log.write_text(json.dumps({"event": "run0_start"}) + "\n")
    assert R.main(["--run", "1"]) == 2  # no crash or stop after run 0's start
    log.write_text(log.read_text() + json.dumps({"event": "crash"}) + "\n")
    assert R.main(["--run", "1"]) == 2  # no amendment M3
    assert R.main(["--run", "-1"]) == 2 and R.main(["--run", "1", "--validate"]) == 2
    (tmp_path / "run0" / "s" / "returns").mkdir(parents=True)
    for i in range(3):
        (tmp_path / "run0" / "s" / "returns" / f"{i}.parquet").write_text("")
    assert R.prior_trials(tmp_path, 1) == 3 and R.prior_trials(tmp_path, 0) == 0


def test_b1_is_the_plain_60_40_and_the_rule_holds_60_percent(dry):
    out, d = dry
    bars = R.synthetic_panel()
    folds = R.make_folds(bars.index, R.FAST)
    first_row = int(folds[0].test[0])
    series = pd.read_parquet(out / "series.parquet")
    b1 = R.span_run(np.full(len(bars) - first_row, 0.6), bars, first_row, StockCosts.from_yaml())["ret"]
    np.testing.assert_array_equal(b1.loc[series.index].to_numpy(), series["b1"].to_numpy())
    S = R.run_s(d["fold_params"], bars, folds, R.FAST, StockCosts.from_yaml())
    assert S["shares"].max() == 0.6 and d["reported"]["avg_stock_weight"] <= 0.6 + 1e-12
    assert all("stock" not in p for p in d["fold_params"])


def test_s2_s_count_is_its_summary_s():
    s2 = json.loads((REPO_ROOT / "research" / "drop-guard-stocks" / "summary.json").read_text())
    assert R.S2_TRIALS == s2["counts"]["search_trials"] + s2["counts"]["counted_runs"]


def test_g4_is_balanced_s_budget_only():
    assert R.g4_holds(-0.30) is True and R.g4_holds(-0.3000001) is False and R.g4_holds(-0.35) is False
