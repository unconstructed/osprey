"""The stock final exam (research/guard-mix-exam/): its data gate (lab/data/stock_exam.py) on a fake catalog and its
script on synthetic panels in tmp_path only. No real row after 2014 is read here."""

from __future__ import annotations

import importlib.util
import json
import sys

import numpy as np
import pandas as pd
import pytest
from test_stock_data import NOW, built, cfg, french_zip, server  # noqa: F401  (cfg is a fixture)

from lab.config import REPO_ROOT
from lab.costs.stocks import StockCosts
from lab.data import sources, stock_exam, stocks
from lab.runner import dropguard as G
from lab.runner import trendswitch as T
from lab.validation import montecarlo as mc

PATH = REPO_ROOT / "research" / "guard-mix-exam" / "run.py"


def load():
    spec = importlib.util.spec_from_file_location("gx_run", PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["gx_run"] = mod  # dataclasses look their module up while being built
    spec.loader.exec_module(mod)
    return mod


X = load()


# ---------- the data gate ----------

def test_exam_bars_read_past_the_cut_and_equal_the_catalog_before_it(tmp_path, cfg):  # noqa: F811
    cat = built(tmp_path, cfg)
    raw = tmp_path / "raw"
    out = stock_exam.exam_bars("2020-01-02", raw, cat, cfg)
    for asset in ("MKT", "TBILL"):
        stored = pd.read_parquet(cat / "bars" / f"{asset}.parquet")
        assert len(out[asset]) == len(stored) + 1  # the 2020-01-02 row, past the catalog's cut
        pd.testing.assert_frame_equal(out[asset].iloc[: len(stored)], stored, check_exact=True)
    assert out["MKT"]["close"].iloc[-1] == out["MKT"]["close"].iloc[-2] * 1.0901
    # an end before the last row returns nothing after it
    short = stock_exam.exam_bars("1999-12-31", raw, cat, cfg)
    assert short["MKT"].index[-1] == stocks.close_times(pd.DatetimeIndex(["1999-12-31"]))[0]


def test_exam_bars_refuse_another_raw_file_a_changed_catalog_and_a_zoned_end(tmp_path, cfg):  # noqa: F811
    cat = built(tmp_path, cfg)
    raw = tmp_path / "raw"
    with pytest.raises(ValueError, match="New York date"):
        stock_exam.exam_bars(pd.Timestamp("2020-01-02", tz="UTC"), raw, cat, cfg)
    with pytest.raises(stocks.StockDataError, match="fewer than 2"):
        stock_exam.exam_bars("1926-07-01", raw, cat, cfg)
    good = (raw / "french.zip").read_bytes()
    (raw / "french.zip").write_bytes(french_zip([",Mkt-RF,SMB,HML,RF", "19260701, 1, 0, 0, 0"]))
    with pytest.raises(stocks.StockDataError, match="not the snapshot's raw"):
        stock_exam.exam_bars("2020-01-02", raw, cat, cfg)
    (raw / "french.zip").write_bytes(good)
    # stored bars that differ from the raw file's (the snapshot rewritten to match them) are refused
    path = cat / "bars" / "TBILL.parquet"
    frame = pd.read_parquet(path)
    frame.iloc[-1, :4] = frame.iloc[-1, :4] * (1 + 1e-15)
    frame.to_parquet(path)
    snap = json.loads((cat / "SNAPSHOT.json").read_text())
    snap["stored"]["bars/TBILL.parquet"]["sha256"] = sources.sha256_file(path)
    (cat / "SNAPSHOT.json").write_text(json.dumps(snap))
    with pytest.raises(stocks.StockDataError, match="TBILL: the rows through the catalog"):
        stock_exam.exam_bars("2020-01-02", raw, cat, cfg)


def test_the_catalog_loaders_still_refuse_the_test_window(tmp_path, cfg):  # noqa: F811
    cat = built(tmp_path, cfg)
    with pytest.raises(stocks.TestWindowError):
        stocks.load_stock_bars("MKT", "2020-01-02", cat)


# ---------- pinned values ----------

def test_theta_is_s3_s_theta_final_and_a_changed_one_stops(tmp_path):
    X.check_theta()
    s3 = json.loads(X.S3_SUMMARY.read_text())
    assert X.THETA == s3["theta_final"]
    assert X.S3_COUNTED == s3["gates"]["G6"]["trials_counted"]
    other = tmp_path / "s.json"
    other.write_text(json.dumps({"theta_final": {**X.THETA, "lookback": 274}}))
    with pytest.raises(X.Stop, match="not S3's theta_final"):
        X.check_theta(other)


def test_the_looks_are_the_plan_s():
    assert (X.REAL[1].first, X.REAL[1].end) == ("2015-01-01", "2019-12-31")
    assert X.REAL[2].first == "2020-01-01" and X.REAL[1].crashes == {}
    assert X.REAL[2].crashes == {"2020": ("2020-01-01", "2020-12-31"), "2022": ("2022-01-01", "2022-12-31")}
    assert X.W == 0.6 and X.BUDGET == 0.30 and X.RULE is G.drop_guard_60
    settings = X.Settings()
    assert (settings.b3_draws, settings.b3_min_offset, settings.mc_block, settings.mc_sims) == (1000, 63, 60, 10_000)


# ---------- the order of the looks ----------

def test_may_open_by_hand(tmp_path):
    plan = tmp_path / "PLAN.md"
    plan.write_text("plan")
    sha = X.plan_sha(plan)
    freeze = {"event": "freeze", "plan_sha256": sha}
    assert "not frozen" in X.may_open(1, [], plan)
    assert "not frozen" in X.may_open(1, [freeze, freeze], plan)
    assert X.may_open(1, [freeze], plan) is None
    assert "runs once" in X.may_open(1, [freeze, {"event": "look1_start"}], plan)
    assert "only after look 1 held" in X.may_open(2, [freeze], plan)
    assert "only after look 1 held" in X.may_open(2, [freeze, {"event": "look1_start"},
                                                      {"event": "look1_done", "verdict": "FAILS"}], plan)
    held = [freeze, {"event": "look1_start"}, {"event": "look1_done", "verdict": "HOLDS"}]
    assert X.may_open(2, held, plan) is None
    assert "runs once" in X.may_open(2, [*held, {"event": "look2_start"}], plan)
    plan.write_text("plan, edited")
    assert "changed since the freeze" in X.may_open(1, [freeze], plan)


def test_the_script_s_guards_and_order(tmp_path, capsys):
    out = tmp_path / "x"
    assert X.main(["--look", "1", "--freeze", "--fast", "--out-dir", str(out)]) == 2
    assert X.main(["--look", "1", "--fast", "--out-dir", str(REPO_ROOT / "results" / "x")]) == 2
    assert X.main(["--look", "1", "--out-dir", str(out)]) == 2
    assert X.main(["--look", "1", "--fast", "--out-dir", str(out)]) == 2  # not frozen
    assert not (out / "RUNLOG.jsonl").exists()
    assert X.main(["--freeze", "--fast", "--out-dir", str(out)]) == 0
    assert X.main(["--freeze", "--fast", "--out-dir", str(out)]) == 2
    assert X.main(["--look", "2", "--fast", "--out-dir", str(out)]) == 2  # look 1 first
    assert X.main(["--look", "1", "--fast", "--out-dir", str(out)]) == 0
    assert X.main(["--look", "1", "--fast", "--out-dir", str(out)]) == 2  # once
    evs = [json.loads(x)["event"] for x in (out / "RUNLOG.jsonl").read_text().splitlines()]
    assert evs == ["freeze", "look1_start", "look1_done"]
    look1 = json.loads((out / "look1.json").read_text())
    assert look1["verdict"] in ("HOLDS", "FAILS") and look1["theta"] == X.THETA
    if look1["verdict"] == "FAILS":
        assert X.main(["--look", "2", "--fast", "--out-dir", str(out)]) == 2


def test_a_stop_spends_the_look(tmp_path, monkeypatch):
    out = tmp_path / "x"
    assert X.main(["--freeze", "--fast", "--out-dir", str(out)]) == 0
    monkeypatch.setattr(X, "synthetic_panel", lambda end: (_ for _ in ()).throw(X.Stop("planted")))
    assert X.main(["--look", "1", "--fast", "--out-dir", str(out)]) == 3
    monkeypatch.undo()
    assert X.main(["--look", "1", "--fast", "--out-dir", str(out)]) == 2
    evs = [json.loads(x) for x in (out / "RUNLOG.jsonl").read_text().splitlines()]
    assert [e["event"] for e in evs] == ["freeze", "look1_start", "stop"] and "planted" in evs[-1]["why"]
    assert not (out / "look1.json").exists()


def test_a_row_after_the_look_s_end_stops_it(tmp_path, monkeypatch):
    out = tmp_path / "x"
    assert X.main(["--freeze", "--fast", "--out-dir", str(out)]) == 0
    real = X.synthetic_panel
    monkeypatch.setattr(X, "synthetic_panel", lambda end: real("2000-03-31"))
    assert X.main(["--look", "1", "--fast", "--out-dir", str(out)]) == 3
    assert "a row after 1999-12-31" in (out / "RUNLOG.jsonl").read_text()


# ---------- the numbers, recomputed ----------

COSTS = StockCosts.from_yaml()


@pytest.fixture(scope="module")
def panel():
    return X.synthetic_panel("2009-12-31")


def test_the_rule_runs_from_1976_and_nautilus_equals_the_reference(panel):
    first = int(np.searchsorted(panel.index, pd.Timestamp("2000-01-01", tz="UTC")))
    run = X.rule_run(panel, first, COSTS)
    ref = G.drop_guard_60(X.THETA, panel, COSTS)
    np.testing.assert_allclose(run["ret"].to_numpy(), ref["ret"].to_numpy()[first:], atol=1e-9)
    assert run["ret"].index[0] == panel.index[first]
    assert len(run["path"]) == len(panel) - first + 1
    np.testing.assert_array_equal(run["path"], ref.attrs["shares"][first - 1:])


def test_no_look_ahead_a_later_tamper_moves_nothing_before_it(panel):
    first = int(np.searchsorted(panel.index, pd.Timestamp("2000-01-01", tz="UTC")))
    cut = first + 300
    tampered = panel.copy()
    tampered.iloc[cut:, :] = tampered.iloc[cut:, :].to_numpy() * 0.5
    tampered.attrs = panel.attrs
    a = X.rule_run(panel, first, COSTS)
    b = X.rule_run(tampered, first, COSTS)
    n = cut - first
    np.testing.assert_array_equal(a["ret"].to_numpy()[:n], b["ret"].to_numpy()[:n])
    np.testing.assert_array_equal(a["path"][: n + 1], b["path"][: n + 1])


def test_look_one_s_checks_are_recomputed(panel):
    look = X.FAST[1]
    bars = panel.loc[: pd.Timestamp("2000-01-01", tz="UTC")]
    bars.attrs = panel.attrs
    res = X.look_one(bars, look, COSTS, X.FAST_SETTINGS)
    first = int(np.searchsorted(bars.index, pd.Timestamp(look.first, tz="UTC")))
    ref = G.drop_guard_60(X.THETA, bars, COSTS)
    s = ref["ret"].iloc[first:]
    avg = float(ref["w_MKT"].iloc[first:].mean())
    b1 = T.run_shares(np.full(len(bars) - first + 1, 0.6), bars.iloc[first - 1:], COSTS)["ret"].iloc[1:]
    b2 = T.run_shares(np.full(len(bars) - first + 1, avg), bars.iloc[first - 1:], COSTS)["ret"].iloc[1:]
    n = res["numbers"]
    assert n["G2"]["cagr_s"] == pytest.approx(X.cagr(s), abs=1e-9)
    assert n["G2"]["cagr_b1"] == pytest.approx(X.cagr(b1), abs=1e-9)
    assert n["G3"]["sharpe_b2"] == pytest.approx(X.sharpe(b2), abs=1e-7)
    assert res["checks"]["V-a"] == (X.cagr(s) >= X.cagr(b1) - 0.01)
    assert res["checks"]["V-b"] == (X.sharpe(s) >= X.sharpe(b1))
    assert res["checks"]["V-c"] == (mc.max_drawdown(s.to_numpy()) >= mc.max_drawdown(b1.to_numpy()))
    x2 = COSTS.stressed(2.0)
    s2 = G.drop_guard_60(X.THETA, bars, x2)["ret"].iloc[first:]
    b12 = T.run_shares(np.full(len(bars) - first + 1, 0.6), bars.iloc[first - 1:], x2)["ret"].iloc[1:]
    assert res["checks"]["V-e"] == (X.cagr(s2) >= X.cagr(b12) - 0.01 and X.sharpe(s2) >= X.sharpe(b12))
    assert n["costs_x2"]["G2"]["cagr_s"] == pytest.approx(X.cagr(s2), abs=1e-9)
    assert n["costs_x2"]["G3"]["sharpe_b1"] == pytest.approx(X.sharpe(b12), abs=1e-7)
    assert res["reported"]["max_drawdown"]["s"] == pytest.approx(mc.max_drawdown(s.to_numpy()), abs=1e-9)
    assert res["holds"] == all(res["checks"].values())
    assert res["verdict"] == ("HOLDS" if res["holds"] else "FAILS")


def test_look_two_s_gates_are_recomputed(panel):
    look = X.FAST[2]
    res = X.look_two(panel, look, COSTS, X.FAST_SETTINGS)
    first = int(np.searchsorted(panel.index, pd.Timestamp(look.first, tz="UTC")))
    ref = G.drop_guard_60(X.THETA, panel, COSTS)
    s = ref["ret"].iloc[first:]
    b1 = T.run_shares(np.full(len(panel) - first + 1, 0.6), panel.iloc[first - 1:], COSTS)["ret"].iloc[1:]
    g = res["gates"]
    for name, (a, b) in look.crashes.items():
        ds, db = T.window_drawdown(s, a, b), T.window_drawdown(b1, a, b)
        assert g["T-G1"]["windows"][name]["s"] == pytest.approx(ds, abs=1e-9)
        assert g["T-G1"]["windows"][name]["holds"] == (db < 0 and abs(ds) <= 2 / 3 * abs(db))
    t6 = g["T-G6"]
    assert t6["b3_p"] == (1 + sum(x >= t6["r0_sharpe"] for x in t6["sharpes"])) / (len(t6["sharpes"]) + 1)
    assert len(set(t6["offsets"])) == len(t6["offsets"]) == 20
    n_path = len(panel) - first + 1
    assert all(63 <= u < n_path - 63 for u in t6["offsets"])
    u = t6["offsets"][0]
    path = ref.attrs["shares"][first - 1:]
    again = T.run_shares(np.roll(path, u), panel.iloc[first - 1:], COSTS)["ret"].iloc[1:]
    assert t6["sharpes"][0] == pytest.approx(X.sharpe(again), abs=1e-7)
    p95 = float(np.percentile(mc.block_bootstrap_drawdowns(s.to_numpy(), mean_block=60, n_sims=500, seed=0), 5))
    assert g["T-G4"]["mc_p95_worst_fall"] == pytest.approx(p95, abs=1e-9)
    assert g["T-G4"]["holds"] == (abs(p95) <= 0.30)
    assert g["T-G8"]["holds"] == all(g["T-G8"][k]["holds"] for k in ("G1", "G2", "G3"))
    assert res["failed"] == [k for k, v in g.items() if not v["holds"]]
    assert res["verdict"] == ("PASS" if not res["failed"] else "FAIL")
    rep = res["reported"]["dsr"]
    assert rep["n_trials"] == 6494 + 1 + 2 + 1 + 20 + 3


def test_whipsaw_and_g1_by_hand():
    idx = pd.date_range("2020-01-01", periods=100, freq="D", tz="UTC")
    assert X.whipsaw([(0, 0.6)], idx) == {"buybacks": 0, "resold_within_30d": 0, "share": None, "holds": True}
    w = X.whipsaw([(0, 0.6), (5, 0.01), (10, 0.6), (20, 0.01), (60, 0.6)], idx)
    assert (w["buybacks"], w["resold_within_30d"], w["holds"]) == (2, 1, False)
    s = pd.Series([0.0, -0.1, 0.0, 0.0], index=idx[:4])
    b1 = pd.Series([0.0, -0.15, 0.0, 0.0], index=idx[:4])
    win = X.g123(s, b1, b1, {"w": ("2020-01-01", "2020-01-04")})["G1"]["windows"]["w"]
    assert win["holds"] is True and win["ratio"] == pytest.approx(0.1 / 0.15)
    b1 = pd.Series([0.0, -0.14, 0.0, 0.0], index=idx[:4])
    assert X.g123(s, b1, b1, {"w": ("2020-01-01", "2020-01-04")})["G1"]["holds"] is False


def test_v_checks_at_their_boundaries():
    def g(c_s, c_b, sh_s, sh_b):
        return {"G2": {"cagr_s": c_s, "cagr_b1": c_b}, "G3": {"sharpe_s": sh_s, "sharpe_b1": sh_b}}
    ok = {"holds": True}
    base = X.v_checks(g(0.05, 0.06, 0.7, 0.7), g(0.05, 0.06, 0.7, 0.7), -0.2, -0.2, ok)
    assert base == {"V-a": True, "V-b": True, "V-c": True, "V-d": True, "V-e": True}
    assert not X.v_checks(g(0.0499, 0.06, 0.7, 0.7), g(0.05, 0.06, 0.7, 0.7), -0.2, -0.2, ok)["V-a"]
    assert not X.v_checks(g(0.05, 0.06, 0.69, 0.7), g(0.05, 0.06, 0.7, 0.7), -0.2, -0.2, ok)["V-b"]
    assert not X.v_checks(g(0.05, 0.06, 0.7, 0.7), g(0.05, 0.06, 0.7, 0.7), -0.2001, -0.2, ok)["V-c"]
    assert not X.v_checks(g(0.05, 0.06, 0.7, 0.7), g(0.05, 0.06, 0.7, 0.7), -0.2, -0.2, {"holds": False})["V-d"]
    assert not X.v_checks(g(0.05, 0.06, 0.7, 0.7), g(0.0499, 0.06, 0.7, 0.7), -0.2, -0.2, ok)["V-e"]
    assert not X.v_checks(g(0.05, 0.06, 0.7, 0.7), g(0.05, 0.06, 0.69, 0.7), -0.2, -0.2, ok)["V-e"]
