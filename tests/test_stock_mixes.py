"""The stock-mixes study (research/stock-mixes/PLAN.md): the bond series and the data gate
(lab/data/stock_mixes.py) on a fake catalog, the plain-mix rule (lab/runner/plainmix.py) and the run script on
synthetic panels in tmp_path only."""

from __future__ import annotations

import importlib.util
import json
import math
import sys

import numpy as np
import pandas as pd
import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st
from test_stock_data import NOW, built, cfg, french_zip, server  # noqa: F401  (cfg is a fixture)

from lab.config import REPO_ROOT
from lab.costs.stocks import StockCosts
from lab.data import sources, stocks
from lab.data import stock_mixes as SM
from lab.runner import nautilus_portfolio as NP
from lab.runner import plainmix as P
from lab.runner import portfolio as PF
from lab.runner import trendswitch as T
from lab.validation import montecarlo as mc
from lab.validation import stats

PATH = REPO_ROOT / "research" / "stock-mixes" / "run.py"


def load():
    spec = importlib.util.spec_from_file_location("sm_run", PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sm_run"] = mod
    spec.loader.exec_module(mod)
    return mod


R = load()


# ---------- the bond series ----------

def test_par_price_by_hand():
    assert SM.par_price(0.05, 0.05) == pytest.approx(1.0, abs=1e-15)
    assert SM.par_price(0.0, 0.0) == 1.0
    # 20 semiannual coupons of 2% at a 3% half-year rate, written out
    want = sum(0.02 / 1.03 ** k for k in range(1, 21)) + 1.03 ** -20
    assert SM.par_price(0.06, 0.04) == pytest.approx(want, rel=1e-13)
    assert SM.par_price(0.06, 0.04) < 1.0 < SM.par_price(0.02, 0.04)


def test_bond_returns_by_hand_with_a_holiday_and_a_missing_first_yield():
    y = pd.Series([4.0, 4.0, 5.0], index=pd.to_datetime(["2000-01-03", "2000-01-04", "2000-01-06"]))
    dates = pd.to_datetime(["2000-01-03", "2000-01-04", "2000-01-05", "2000-01-06"])
    r = SM.bond_returns(y, dates)
    assert r.iloc[0] == 0.0
    assert r.iloc[1] == pytest.approx(0.04 / 365, rel=1e-12)  # same yield: interest only
    assert r.iloc[2] == pytest.approx(0.04 / 365, rel=1e-12)  # a FRED holiday keeps the last yield
    assert r.iloc[3] == pytest.approx(SM.par_price(0.05, 0.04) - 1 + 0.04 / 365, rel=1e-12)
    # two calendar days of interest over a weekend
    r2 = SM.bond_returns(y, pd.to_datetime(["2000-01-04", "2000-01-06"]))
    assert r2.iloc[1] == pytest.approx(SM.par_price(0.05, 0.04) - 1 + 0.04 * 2 / 365, rel=1e-12)
    with pytest.raises(stocks.StockDataError, match="no yield"):
        SM.bond_returns(y, pd.to_datetime(["1999-12-31", "2000-01-03"]))


def test_bond_returns_never_read_a_later_yield():
    y = pd.Series(np.linspace(3, 6, 40), index=pd.bdate_range("2001-01-01", periods=40))
    dates = y.index[::2]
    base = SM.bond_returns(y, dates)
    tampered = y.copy()
    tampered.loc[dates[10]:] += 1.0
    after = SM.bond_returns(tampered, dates)
    assert base.iloc[:10].equals(after.iloc[:10]) and not base.iloc[10:].equals(after.iloc[10:])


def test_mix_bars_on_the_fake_catalog(tmp_path, cfg):  # noqa: F811
    cat = built(tmp_path, cfg)
    raw = tmp_path / "raw"
    with pytest.raises(stocks.StockDataError, match="no yield"):  # the fake French rows start in 1926, FRED in 1962
        SM.mix_bars("2020-01-02", raw, cat, cfg)
    # a FRED file with a yield before the first day, recorded in the snapshot as the build would
    fred = (raw / "fred_DGS10.csv").read_bytes().replace(b"DGS10\n", b"DGS10\n1920-01-02,4.00\n", 1)
    (raw / "fred_DGS10.csv").write_bytes(fred)
    snap = json.loads((cat / "SNAPSHOT.json").read_text())
    snap["raw"]["fred_DGS10.csv"]["sha256"] = sources.sha256_bytes(fred)
    (cat / "SNAPSHOT.json").write_text(json.dumps(snap))
    out = SM.mix_bars("2020-01-02", raw, cat, cfg)
    assert tuple(out) == ("MKT", "BOND", "TBILL")
    assert all(v.index.equals(out["MKT"].index) for v in out.values())
    # the fake FRED rows: 1.90 on 2019-12-30, 1.92 on 2019-12-31, 1.88 on 2020-01-02; the earlier days carry 4.10 or less
    close = out["BOND"]["close"].to_numpy()
    want = SM.par_price(0.0188, 0.0192) - 1 + 0.0192 * 2 / 365
    assert close[-1] / close[-2] - 1 == pytest.approx(want, rel=1e-12)
    good = (raw / "fred_DGS10.csv").read_bytes()
    (raw / "fred_DGS10.csv").write_bytes(good + b"2020-01-03,1.80\n")
    with pytest.raises(stocks.StockDataError, match="not the snapshot's raw FRED"):
        SM.mix_bars("2020-01-02", raw, cat, cfg)
    (raw / "fred_DGS10.csv").write_bytes(good)
    (raw / "french.zip").write_bytes(french_zip([",Mkt-RF,SMB,HML,RF", "19260701, 1, 0, 0, 0"]))
    with pytest.raises(stocks.StockDataError, match="French"):
        SM.mix_bars("2020-01-02", raw, cat, cfg)


# ---------- the plain-mix rule ----------

def panel(n=400, seed=3, start="2010-01-04"):
    rng = np.random.default_rng(seed)
    days = pd.bdate_range(start, periods=n)
    frames = {a: stocks.index_bars(pd.Series(mu + sd * rng.standard_normal(n), index=days))
              for a, mu, sd in (("MKT", 5e-4, 0.015), ("BOND", 2e-4, 0.005), ("TBILL", 1e-4, 0.0))}
    return PF.make_mix_panel(frames, snapshot_id="t")


MIX = {"MKT": 0.6, "BOND": 0.3, "TBILL": 0.1}


@pytest.mark.parametrize("bad, msg", [
    ({"targets": MIX}, "exactly the keys"),
    ({"targets": {"MKT": 1.0}, "band": 0.05}, "exactly the panel's assets"),
    ({"targets": {**MIX, "MKT": 1.2}, "band": 0.05}, "in \\[0, 1\\]"),
    ({"targets": {**MIX, "MKT": True}, "band": 0.05}, "in \\[0, 1\\]"),
    ({"targets": {**MIX, "MKT": 0.5}, "band": 0.05}, "sum to 1"),
    ({"targets": MIX, "band": 1.0}, "band"),
    ({"targets": MIX, "band": True}, "band"),
    ("x", "exactly the keys"),
])
def test_bad_params_are_refused(bad, msg):
    with pytest.raises(ValueError, match=msg):
        P.plain_mix(bad, panel(30), StockCosts.from_yaml())


def test_orders_follow_the_rule_by_hand():
    bars = panel()
    res = P.plain_mix({"targets": MIX, "band": 0.05}, bars, StockCosts.from_yaml())
    zero = P.plain_mix({"targets": MIX, "band": 0.05}, bars, StockCosts(default_half_spread_bps=0.0))
    ends = T.month_ends(bars.index)
    w = zero[["w_MKT", "w_BOND", "w_TBILL"]].to_numpy()
    want = [0] + [t for t in range(1, len(bars))
                  if ends[t] and np.abs(w[t] - np.array([0.6, 0.3, 0.1])).max() > 0.05]
    assert list(res.attrs["order_rows"]) == want and 1 < len(want) < int(ends.sum())
    monthly = P.plain_mix({"targets": MIX, "band": 0.0}, bars, StockCosts.from_yaml())
    assert list(monthly.attrs["order_rows"]) == [0] + [t for t in range(1, len(bars)) if ends[t]]
    assert (monthly["cost"] > 0).sum() > (res["cost"] > 0).sum()


@settings(max_examples=10, deadline=None)
@given(cut=st.integers(30, 380), seed=st.integers(0, 50))
def test_no_look_ahead(cut, seed):
    bars = panel(seed=seed)
    tampered = bars.copy()
    for a in ("MKT", "BOND"):
        for f in ("open", "high", "low", "close"):
            tampered.loc[tampered.index[cut:], (a, f)] *= 1.3
    params = {"targets": MIX, "band": 0.05}
    a = P.plain_mix(params, bars, StockCosts.from_yaml())
    b = P.plain_mix(params, tampered, StockCosts.from_yaml())
    pd.testing.assert_frame_equal(a.iloc[:cut], b.iloc[:cut], check_exact=True)
    assert [r for r in a.attrs["order_rows"] if r < cut] == [r for r in b.attrs["order_rows"] if r < cut]


@pytest.mark.parametrize("band", [0.05, 0.0])
def test_nautilus_runs_the_same_decision(band):
    bars = panel()
    for costs in (StockCosts.from_yaml(), StockCosts.from_yaml().stressed(2.0)):
        ref = P.plain_mix({"targets": MIX, "band": band}, bars, costs)
        nau = NP.run(P.plain_mix, {"targets": MIX, "band": band}, bars, costs)
        assert np.abs(ref["ret"] - nau["ret"]).max() < NP.TOL
        assert list(ref.attrs["order_rows"]) == list(nau.attrs["order_rows"])


# ---------- the script ----------

def test_the_grid_is_the_plan_s():
    g = R.grid(10)
    assert len(g) == 66 and len({tuple(m.values()) for m in g}) == 66
    assert all(abs(sum(m.values()) - 1) < 1e-12 and min(m.values()) >= 0 for m in g)
    assert {"MKT": 1.0, "BOND": 0.0, "TBILL": 0.0} in g and {"MKT": 0.0, "BOND": 0.0, "TBILL": 1.0} in g
    assert R.LAUNCH_BAND == 0.05 and R.PLAIN_BAND == 0.0 and R.END_DAY == "2026-10-30"
    assert R.Settings() == R.Settings(step=10, mc_block=60, mc_sims=10_000, workers=4)
    assert R.DROPS["2022"] == ("2022-01-01", "2022-12-31") and len(R.DROPS) == 5


def row(s, b, cagr, p95, band=0.05, drops=None):
    return {"targets": {"MKT": s, "BOND": b, "TBILL": round(1 - s - b, 10)}, "band": band, "1x": {"cagr": cagr},
            "mc_p95": p95, "drops": drops or {"2022": -0.01}}


def test_choose_by_hand():
    budgets = dict(zip(R.LEVELS, (0.10, 0.20, 0.30, 0.40, 0.50), strict=True))
    rows = [row(0.0, 0.0, 0.03, -0.001), row(0.2, 0.0, 0.05, -0.10), row(0.1, 0.1, 0.05, -0.09),
            row(0.4, 0.2, 0.07, -0.2000001), row(0.3, 0.3, 0.06, -0.20, drops={"2022": -0.25}),
            row(1.0, 0.0, 0.10, -0.50), row(1.0, 0.0, 0.20, -0.01, band=0.0)]
    c = R.choose(rows, budgets)
    # exactly at the budget fits; a tie in return goes to fewer stocks; the plain-monthly row never counts
    assert c["cash_first"]["mix"]["targets"]["MKT"] == 0.1
    assert c["steady"]["mix"]["targets"]["MKT"] == 0.3 and c["steady"]["drops_past_budget"] == ["2022"]
    assert c["balanced"]["mix"]["targets"]["MKT"] == 0.4 and c["explorer"]["mix"]["targets"]["MKT"] == 1.0
    assert c["bold"]["mix"]["targets"]["MKT"] == 0.4


@pytest.fixture(scope="module")
def dry(tmp_path_factory):
    out = tmp_path_factory.mktemp("mixes")
    assert R.main(["--fast", "--out-dir", str(out)]) == 0
    return out


def test_a_dry_run_is_recomputed_from_its_inputs(dry):
    s = json.loads((dry / "summary.json").read_text())
    runs = pd.read_csv(dry / "runs.csv")
    assert len(runs) == 2 * len(R.grid(50)) and s["runs"] == 4 * len(R.grid(50))
    bars = R.synthetic_panel()
    costs = StockCosts.from_yaml()
    for lvl in R.LEVELS:
        m = s["levels"][lvl]["mix"]
        res = NP.run(P.plain_mix, {"targets": m["targets"], "band": 0.05}, bars, costs)
        ret = res["ret"]
        years = (ret.index[-1] - ret.index[0]).days / 365.25
        assert m["1x"]["cagr"] == pytest.approx(np.prod(1 + ret) ** (1 / years) - 1, rel=1e-12)
        assert m["1x"]["sharpe"] == pytest.approx(stats.annualized_sharpe(ret.to_numpy(), 252), rel=1e-12)
        res2 = NP.run(P.plain_mix, {"targets": m["targets"], "band": 0.05}, bars, costs.stressed(2.0))
        assert m["2x"]["cagr"] == pytest.approx(np.prod(1 + res2["ret"]) ** (1 / years) - 1, rel=1e-12)
        assert m["trades_per_year"] == pytest.approx((len(res.attrs["order_rows"]) - 1) / years)
        assert m["max_drawdown"] == pytest.approx(mc.max_drawdown(ret.to_numpy()))
        for k, (a, b) in R.DROPS.items():
            v = T.window_drawdown(ret, a, b)
            assert (math.isnan(v) and math.isnan(m["drops"][k])) or m["drops"][k] == pytest.approx(v)
        dd = mc.block_bootstrap_drawdowns(ret.to_numpy(), mean_block=60, n_sims=200, seed=0)
        assert m["mc_p95"] == pytest.approx(np.percentile(dd, 5))
        assert -m["mc_p95"] <= s["budgets"][lvl] or lvl == "cash_first"
        assert s["levels"][lvl]["plain_monthly"]["band"] == 0.0
        assert s["levels"][lvl]["plain_monthly"]["targets"] == m["targets"]
    # the choice recomputed from runs.csv
    launch = runs[runs["band"] == 0.05]
    for lvl in R.LEVELS:
        fits = launch[-launch["mc_p95"] <= s["budgets"][lvl]]
        best = fits[fits["cagr_1x"] >= fits["cagr_1x"].max() - 1e-12].sort_values(["MKT", "BOND"]).iloc[0]
        assert s["levels"][lvl]["mix"]["targets"]["MKT"] == best["MKT"]
        assert s["levels"][lvl]["mix"]["targets"]["BOND"] == best["BOND"]
    ex = yaml.safe_load((dry / "mixes.yaml").read_text())
    assert ex["rebalance"] == {"check": "month_end", "band": 0.05}
    assert ex["levels"]["bold"]["targets"] == s["levels"]["bold"]["mix"]["targets"]
    log = [json.loads(x) for x in (dry / "RUNLOG.jsonl").read_text().splitlines()]
    assert [e["event"] for e in log] == ["start", "done"] and log[0]["fast"] is True


def test_card_by_hand():
    m = {"targets": {"MKT": 0.6, "BOND": 0.4, "TBILL": 0.0}, "mc_p95": -0.312, "max_drawdown": -0.333,
         "drops": {"1987": -0.2, "2008-09": -0.333, "2022": -0.21}, "1x": {"cagr": 0.0912},
         "growth_of_10000": 812345.6, "trades_per_year": 1.26}
    c = R.card("balanced", {"mix": m}, 1976, 2026)
    assert c["mix"] == "60% US stocks, 40% bonds, 0% T-bills"
    assert "fell up to 31.2%" in c["bad_stretch"] and "2008-09 drop it fell 33.3%" in c["worst_real_fall"]
    assert "fell 21.0%" in c["fall_2022"] and "9.1% a year" in c["return"]
    assert "$812,346" in c["growth"] and "1.3 times" in c["trades"]


def test_guards(tmp_path, monkeypatch):
    assert R.main(["--fast"]) == 2
    assert R.main(["--fast", "--out-dir", str(REPO_ROOT / "results" / "x")]) == 2
    monkeypatch.setattr(R, "git_state", lambda: ("abc", True))
    assert R.main([]) == 2
    monkeypatch.setattr(R, "git_state", lambda: ("abc", False))
    assert R.main(["--out-dir", str(tmp_path)]) == 2
    runlog = tmp_path / "RUNLOG.jsonl"
    runlog.write_text(json.dumps({"event": "start"}) + "\n")
    monkeypatch.setattr(R, "RUNLOG", runlog)
    assert R.main([]) == 2
    assert not (tmp_path / "x").exists()


def test_a_fund_exactly_on_its_band_does_not_trade():
    # flat prices and no costs: every weight stays exactly on target, so even band 0 orders only the first buy
    days = pd.bdate_range("2010-01-04", periods=90)
    flat = PF.make_mix_panel({a: stocks.index_bars(pd.Series(0.0, index=days)) for a in ("MKT", "BOND", "TBILL")},
                             snapshot_id="t")
    zero = StockCosts(default_half_spread_bps=0.0)
    for band in (0.0, 0.05):
        assert list(P.plain_mix({"targets": MIX, "band": band}, flat, zero).attrs["order_rows"]) == [0]


# ---------- international stocks (PLAN section 7) ----------

def test_to_us_days_by_hand():
    r = pd.Series([0.01, 0.02, -0.01, 0.03, 0.05],
                  index=pd.to_datetime(["2000-01-02", "2000-01-03", "2000-01-04", "2000-01-05", "2000-01-06"]))
    us = pd.to_datetime(["2000-01-03", "2000-01-05", "2000-01-06"])
    out = SM.to_us_days(r, us)
    # 2000-01-02 is before the first US date: dropped; 01-04 (US shut) folds into 01-05
    assert out.iloc[0] == pytest.approx(0.02) and out.iloc[1] == pytest.approx(0.99 * 1.03 - 1)
    assert out.iloc[2] == pytest.approx(0.05) and out.index.equals(us)
    with pytest.raises(stocks.StockDataError, match="no international row"):
        SM.to_us_days(r.drop(pd.Timestamp("2000-01-06")), us)
    with pytest.raises(stocks.StockDataError, match="after the last US date"):
        SM.to_us_days(r, us[:2])


def test_intl_mix_bars_on_the_fake_catalog(tmp_path, cfg, monkeypatch):  # noqa: F811
    cat = built(tmp_path, cfg)
    raw = tmp_path / "raw"
    fred = (raw / "fred_DGS10.csv").read_bytes().replace(b"DGS10\n", b"DGS10\n1920-01-02,4.00\n", 1)
    (raw / "fred_DGS10.csv").write_bytes(fred)
    snap = json.loads((cat / "SNAPSHOT.json").read_text())
    snap["raw"]["fred_DGS10.csv"]["sha256"] = sources.sha256_bytes(fred)
    (cat / "SNAPSHOT.json").write_text(json.dumps(snap))
    intl = tmp_path / "intl"
    intl.mkdir()
    body = french_zip([",Mkt-RF,SMB,HML,RF", "19991230, 5.00, 0, 0, 0.01", "19991231, 1.00, 0, 0, 0.01",
                       "20191231, 2.00, 0, 0, 0.01", "20200101, 3.00, 0, 0, 0.01", "20200102, 4.00, 0, 0, 0.01",
                       "20200103, 9.00, 0, 0, 0.01"])
    (intl / SM.INTL_FILE).write_bytes(body)
    with pytest.raises(stocks.StockDataError, match="not the pinned international"):
        SM.intl_mix_bars("2020-01-02", raw, intl, cat, cfg)
    monkeypatch.setattr(SM, "INTL_SHA256", sources.sha256_bytes(body))
    out = SM.intl_mix_bars("2020-01-02", raw, intl, cat, cfg)
    assert tuple(out) == ("MKT", "INTL", "BOND", "TBILL")
    assert all(v.index.equals(out["MKT"].index) for v in out.values())
    # the span starts at the first US date on or after the file's first day (1999-12-31 in the fake US rows)
    assert str(out["MKT"].index[0].date()) == "1999-12-31" and len(out["MKT"]) == 3
    c = out["INTL"]["close"].to_numpy()
    assert c[1] / c[0] - 1 == pytest.approx(0.0201)  # 2019-12-31
    assert c[2] / c[1] - 1 == pytest.approx(1.0301 * 1.0401 - 1)  # 2020-01-01 (US shut) folds into 01-02; 01-03 cut
    us = SM.mix_bars("2020-01-02", raw, cat, cfg)
    pd.testing.assert_frame_equal(out["MKT"], us["MKT"].iloc[-3:], check_exact=True)
    # a file whose first day is itself a US date starts on that day
    body2 = french_zip([",Mkt-RF,SMB,HML,RF", "19991231, 1.00, 0, 0, 0.01", "20191231, 2.00, 0, 0, 0.01",
                        "20200102, 4.00, 0, 0, 0.01"])
    (intl / SM.INTL_FILE).write_bytes(body2)
    monkeypatch.setattr(SM, "INTL_SHA256", sources.sha256_bytes(body2))
    assert str(SM.intl_mix_bars("2020-01-02", raw, intl, cat, cfg)["INTL"].index[0].date()) == "1999-12-31"


def test_the_intl_grid_splits_each_stock_share_70_30():
    g = R.intl_grid(10)
    assert len(g) == 66 and R.US_SHARE == 0.7
    for m, u in zip(g, R.grid(10), strict=True):
        assert m["MKT"] == pytest.approx(0.7 * u["MKT"]) and m["INTL"] == pytest.approx(0.3 * u["MKT"])
        assert abs(sum(m.values()) - 1) < 1e-12 and R.stock_share(m) == pytest.approx(u["MKT"])
    assert R.APP_FUNDS == {"MKT": "SPY", "INTL": "VXUS", "BOND": "BND", "TBILL": "BIL"}


def test_the_intl_card_skips_a_drop_before_the_span():
    m = {"targets": {"MKT": 0.35, "INTL": 0.15, "BOND": 0.5, "TBILL": 0.0}, "mc_p95": -0.2, "max_drawdown": -0.25,
         "drops": {"1987": float("nan"), "2008-09": -0.25, "2022": -0.2}, "1x": {"cagr": 0.07},
         "growth_of_10000": 1e5, "trades_per_year": 0.5}
    c = R.card("balanced", {"mix": m}, 1990, 2026)
    assert c["mix"] == "35% US stocks, 15% international stocks, 50% bonds, 0% T-bills"
    assert "2008-09 drop" in c["worst_real_fall"]


def test_an_intl_dry_run_is_recomputed(tmp_path):
    assert R.main(["--fast", "--intl", "--out-dir", str(tmp_path)]) == 0
    s = json.loads((tmp_path / "summary.json").read_text())
    assert s["mode"] == "intl" and s["runs"] == 4 * len(R.grid(50))
    bars = R.synthetic_panel(True)
    costs = StockCosts.from_yaml()
    sp = s["sp500_standin"]
    assert sp["targets"] == {"MKT": 1.0, "INTL": 0.0, "BOND": 0.0, "TBILL": 0.0}
    for m in [sp] + [s["levels"][lvl]["mix"] for lvl in R.LEVELS]:
        ret = NP.run(P.plain_mix, {"targets": m["targets"], "band": 0.05}, bars, costs)["ret"]
        years = (ret.index[-1] - ret.index[0]).days / 365.25
        assert m["1x"]["cagr"] == pytest.approx(np.prod(1 + ret) ** (1 / years) - 1, rel=1e-12)
        dd = mc.block_bootstrap_drawdowns(ret.to_numpy(), mean_block=60, n_sims=200, seed=0)
        assert m["mc_p95"] == pytest.approx(np.percentile(dd, 5))
        assert m["drops"]["2022"] == pytest.approx(T.window_drawdown(ret, "2022-01-01", "2022-12-31"))
    runs = pd.read_csv(tmp_path / "runs.csv")
    assert len(runs) == 2 * len(R.grid(50)) and "INTL" in runs
    launch = runs[runs["band"] == 0.05]
    for lvl in R.LEVELS:
        fits = launch[-launch["mc_p95"] <= s["budgets"][lvl]]
        best = fits[fits["cagr_1x"] >= fits["cagr_1x"].max() - 1e-12].sort_values(["MKT", "BOND"]).iloc[0]
        assert s["levels"][lvl]["mix"]["targets"]["INTL"] == best["INTL"]
    ex = yaml.safe_load((tmp_path / "mixes_intl.yaml").read_text())
    assert ex["app_funds"] == {"MKT": "SPY", "INTL": "VXUS", "BOND": "BND", "TBILL": "BIL"}
    assert json.loads((tmp_path / "RUNLOG.jsonl").read_text().splitlines()[0])["mode"] == "intl"


def test_each_real_mode_runs_once(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "git_state", lambda: ("abc", False))
    runlog = tmp_path / "RUNLOG.jsonl"
    runlog.write_text(json.dumps({"event": "start", "mode": "intl"}) + "\n")
    monkeypatch.setattr(R, "RUNLOG", runlog)
    assert R.main(["--intl"]) == 2
    runlog.write_text(json.dumps({"event": "start"}) + "\n")  # the US run's record has no mode
    assert R.main([]) == 2
