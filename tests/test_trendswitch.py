"""lab/runner/trendswitch.py: the stock trend switch (study S1). Synthetic and hand-built panels only."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from lab.costs.stocks import StockCosts
from lab.data.stocks import close_times
from lab.runner import nautilus_portfolio as NP
from lab.runner import portfolio
from lab.runner import trendswitch as T
from lab.runner.interface import validate_result

ZERO = StockCosts.zero()
P = {"lookback": 5, "band": 0.0, "move": 1.0, "check": "daily"}


def panel(mkt, tbill=None, start="2001-01-01"):
    idx = close_times(pd.bdate_range(start, periods=len(mkt)))
    tbill = np.full(len(mkt), 100.0) if tbill is None else np.asarray(tbill, float)

    def fr(c):
        c = np.asarray(c, float)
        return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 0.0}, index=idx)

    return portfolio.make_mix_panel({"MKT": fr(mkt), "TBILL": fr(tbill)}, snapshot_id="synthetic")


def walk(n, seed, drift=0.0003, vol=0.012):
    rng = np.random.default_rng(seed)
    return 100 * np.cumprod(1 + rng.normal(drift, vol, n))


def test_check_params():
    assert T.check_params(P) == {**P, "stock": 1.0}
    assert T.check_params({**P, "stock": 0.6, "band": 0, "move": 1})["stock"] == 0.6
    for bad, msg in [
        ([], "mapping"), ({**P, "x": 1}, "unknown"), ({"lookback": 5}, "missing"),
        ({**P, "lookback": 1}, "lookback"), ({**P, "lookback": True}, "lookback"), ({**P, "lookback": 5.0}, "lookback"),
        ({**P, "check": "hourly"}, "check"), ({**P, "band": 0.6}, "band"), ({**P, "move": -0.1}, "move"),
        ({**P, "move": "1"}, "move must be a number"), ({**P, "stock": float("nan")}, "stock"),
        ({**P, "band": True}, "band must be a number"),
    ]:
        with pytest.raises(ValueError, match=msg):
            T.check_params(bad)


def test_check_mask_by_hand():
    # 2001-01-01 is a Monday; New York dates
    idx = close_times(pd.bdate_range("2001-01-25", "2001-02-06"))
    dates = [d.strftime("%m-%d") for d in idx.tz_convert(T.CLOSE_TZ)]
    assert T.check_mask(idx, "daily").all()
    weekly = [d for d, m in zip(dates, T.check_mask(idx, "weekly"), strict=True) if m]
    assert weekly == ["01-26", "02-02", "02-06"]  # Fridays, and the last row
    monthly = [d for d, m in zip(dates, T.check_mask(idx, "monthly"), strict=True) if m]
    assert monthly == ["01-31", "02-06"]
    assert (T.month_ends(idx) == T.check_mask(idx, "monthly")).all()
    # ISO weeks across a year end: 2004-12-31 (Fri) ends ISO week 53 of 2004
    idx = close_times(pd.bdate_range("2004-12-29", "2005-01-05"))
    assert [d.strftime("%m-%d") for d, m in zip(idx.tz_convert(T.CLOSE_TZ), T.check_mask(idx, "weekly"),
                                                strict=True) if m] == ["12-31", "01-05"]


def test_moving_average_reads_exactly_its_window():
    c = np.array([1.0, 2.0, 3.0, 4.0, 10.0])
    a = T.moving_average(c, 3)
    assert np.isnan(a[:2]).all() and list(a[2:]) == [2.0, 3.0, 17.0 / 3.0]
    assert T.moving_average(np.array([0.1] * 3), 3)[2] == math.fsum([0.1] * 3) / 3


def test_states_by_hand_with_a_band():
    # L = 2: A_t = (c[t-1] + c[t]) / 2
    c = np.array([100.0, 100.0, 90.0, 89.0, 95.0, 99.0, 110.0, 120.0])
    every = np.ones(len(c), bool)
    # band 0: out when c < A; row 2: A = 95, 90 < 95 -> out; row 4: A = 92, 95 > 92 -> in
    assert T.states(c, 2, 0.0, every).tolist() == [1, 1, 0, 0, 1, 1, 1, 1]
    # band 0.05: row 2: 90 < 95 x 0.95 = 90.25 -> out; row 4: A = 92, 95 > 96.6? no; row 5: A = 97, 99 > 101.85? no;
    # row 6: A = 104.5, 110 > 109.725 -> in
    assert T.states(c, 2, 0.05, every).tolist() == [1, 1, 0, 0, 0, 0, 1, 1]
    assert T.states(c, 2, 0.06, every).tolist() == [1, 1, 1, 1, 1, 1, 1, 1]  # 90 < 89.3? no
    # exactly on the line does not switch (strict both ways)
    assert T.states(np.array([100.0, 100.0, 50.0, 75.0]), 3, 0.0, np.ones(4, bool)).tolist() == [1, 1, 0, 0]
    assert T.states(np.array([10.0, 10.0, 10.0]), 2, 0.0, np.ones(3, bool)).tolist() == [1, 1, 1]
    # only check closes change the state
    checks = np.array([1, 1, 0, 1, 0, 0, 0, 1], bool)
    assert T.states(c, 2, 0.0, checks).tolist() == [1, 1, 1, 0, 0, 0, 0, 1]


def test_share_path_and_orders_by_hand():
    c = [100, 100, 100, 100, 100, 80, 70, 70, 120, 130]
    bars = panel(c)
    s, z = T.share_path({**P, "lookback": 3, "move": 0.5, "stock": 0.8}, bars)
    assert z.tolist() == [1, 1, 1, 1, 1, 0, 0, 0, 1, 1]
    assert s.tolist() == [0.8] * 5 + [0.4] * 3 + [0.8] * 2
    r = T.trend_switch({**P, "lookback": 3, "move": 0.5, "stock": 0.8}, bars, ZERO)
    validate_result(r, bars)
    assert r.attrs["order_rows"].tolist() == [0, 5, 8]
    assert r.attrs["order_shares"].tolist() == [0.8, 0.4, 0.8]
    assert (r.attrs["states"] == z).all()
    # close-only bars: the order of close 5 fills at close 6
    assert r["w_MKT"].iloc[5] == pytest.approx(0.8 * 80 / (0.8 * 80 + 0.2 * 100))
    assert r["w_MKT"].iloc[6] == pytest.approx(0.4)


def test_monthly_drift_orders():
    # all T-bill growth 0; stock target 0.5; stocks double inside January, so at its last close w = 2/3 > 0.55
    n = 30
    mkt = np.concatenate([np.full(10, 100.0), np.full(20, 200.0)])
    bars = panel(mkt, start="2001-01-01")
    ends = T.month_ends(bars.index)
    r = T.run_shares(np.full(n, 0.5), bars, ZERO)
    jan_end = int(np.flatnonzero(ends)[0])
    assert r.attrs["order_rows"].tolist() == [0, jan_end]
    assert r["w_MKT"].iloc[jan_end] == pytest.approx(2 / 3)
    # exactly 0.05 off does not order (strict): stocks x 1.5 / (1.5 x 0.45 + 0.55) gives w = ...; use a 0.55 start
    mkt = np.full(n, 100.0)
    r = T.run_shares(np.full(n, 0.5), panel(mkt), ZERO)
    assert r.attrs["order_rows"].tolist() == [0]


def test_run_shares_refuses():
    bars = panel([100.0] * 5)
    for bad in ([0.5] * 4, [0.5, 0.5, 0.5, 0.5, 1.1], [0.5, 0.5, np.nan, 0.5, 0.5]):
        with pytest.raises(ValueError, match="one number"):
            T.run_shares(bad, bars, ZERO)
    swapped = portfolio.make_mix_panel(
        {"TBILL": bars["TBILL"], "MKT": bars["MKT"]}, snapshot_id="synthetic"
    )
    with pytest.raises(ValueError, match="assets must be"):
        T.run_shares([0.5] * 5, swapped, ZERO)


def test_default_costs_are_the_stock_file():
    bars = panel(walk(300, 3))
    a = T.trend_switch(P, bars)
    b = T.trend_switch(P, bars, StockCosts.from_yaml())
    assert a["ret"].equals(b["ret"]) and a["cost"].sum() > 0


@settings(deadline=None)
@given(seed=st.integers(0, 10_000), cut=st.integers(50, 399), lookback=st.integers(2, 60),
       band=st.sampled_from([0.0, 0.01, 0.03]), check=st.sampled_from(T.CHECKS))
def test_no_look_ahead(seed, cut, lookback, band, check):
    mkt = walk(400, seed)
    params = {"lookback": lookback, "band": band, "move": 0.75, "check": check}
    bars = panel(mkt)
    tampered = mkt.copy()
    tampered[cut:] *= np.random.default_rng(seed + 1).uniform(0.5, 1.5, 400 - cut)
    a = T.trend_switch(params, bars, StockCosts.from_yaml())
    b = T.trend_switch(params, panel(tampered), StockCosts.from_yaml())
    assert (a.attrs["states"][:cut] == b.attrs["states"][:cut]).all()
    # decisions up to close cut - 1 fill by close cut: results agree through row cut - 1
    pd.testing.assert_frame_equal(a.iloc[:cut], b.iloc[:cut])


@settings(deadline=None, max_examples=10)
@given(seed=st.integers(0, 10_000), move=st.sampled_from([0.25, 0.5, 1.0]), stock=st.sampled_from([0.6, 1.0]),
       check=st.sampled_from(T.CHECKS))
def test_nautilus_runs_the_same_decision(seed, move, stock, check):
    bars = panel(walk(600, seed), 100 * np.cumprod(np.full(600, 1.0001)))
    params = {"lookback": 40, "band": 0.01, "move": move, "check": check, "stock": stock}
    for costs in (StockCosts.from_yaml(), StockCosts.from_yaml().stressed(2.0)):
        ref = T.trend_switch(params, bars, costs)
        nau = NP.run(T.trend_switch, params, bars, costs)
        assert np.abs(ref["ret"].to_numpy() - nau["ret"].to_numpy()).max() <= 1e-9
        assert ref.attrs["order_rows"].tolist() == nau.attrs["order_rows"].tolist()


def test_a_rule_that_never_leaves_is_the_plain_mix():
    bars = panel(100 * np.cumprod(np.full(300, 1.001)))  # always rising: never out
    r = T.trend_switch({**P, "lookback": 20, "stock": 0.6}, bars, StockCosts.from_yaml())
    plain = T.run_shares(np.full(300, 0.6), bars, StockCosts.from_yaml())
    assert r["ret"].equals(plain["ret"])


def test_window_drawdown_by_hand():
    idx = close_times(pd.bdate_range("2001-01-01", periods=6))
    ret = pd.Series([0.0, 0.1, -0.5, 0.2, 0.0, -0.5], index=idx)
    assert T.window_drawdown(ret, "2001-01-02", "2001-01-05") == pytest.approx(-0.5)
    assert T.window_drawdown(ret, "2001-01-03", "2001-01-03") == pytest.approx(-0.5)  # first close a peak
    assert T.window_drawdown(ret, "2001-01-04", "2001-01-05") == 0.0
    assert math.isnan(T.window_drawdown(ret, "2002-01-01", "2002-12-31"))


def test_whipsaw_share_by_hand():
    idx = close_times(pd.bdate_range("2001-01-01", periods=200))
    rows = [0, 10, 20, 30, 80, 90, 150]
    shares = [1.0, 0.0, 1.0, 0.0, 1.0, 1.0, 0.0]  # buy-backs at 20 (sold at 30: 14 days) and 80 (90 is drift)
    assert T.whipsaw_share(rows, shares, idx) == (2, 1)
    assert T.whipsaw_share([0, 10, 20], [1.0, 0.0, 1.0], idx) == (1, 0)  # the last order a buy-back
    # a sale exactly 30 calendar days later counts; 31 does not
    idx = pd.DatetimeIndex(pd.to_datetime(["2001-01-01", "2001-01-02", "2001-02-01", "2001-03-05", "2001-04-05"],
                                          utc=True))
    assert T.whipsaw_share([0, 1, 2, 3, 4], [1.0, 1.5, 1.0, 1.5, 1.0], idx) == (2, 1)


def test_regimes_by_hand():
    idx = close_times(pd.DatetimeIndex(["2001-01-30", "2001-01-31", "2001-02-27", "2001-02-28", "2001-03-30"]))
    mkt = pd.Series([0.02, 0.01, -0.01, -0.02, 0.0], index=idx)
    reg = T.month_regimes(mkt)
    assert reg.tolist() == ["bull", "bull", "bear", "bear", "sideways"]
    shares = T.regime_shares(pd.Series([0.1, 0.0, 0.05, 0.0, -0.02], index=idx), reg)
    total = math.log1p(0.1) + math.log1p(0.05) + math.log1p(-0.02)
    assert shares["bull"] == pytest.approx(math.log1p(0.1) / total)
    assert shares["sideways"] == pytest.approx(math.log1p(-0.02) / total)
    assert math.isnan(T.regime_shares(pd.Series([-0.1] * 5, index=idx), reg)["bull"])


def test_after_tax_by_hand():
    idx = pd.DatetimeIndex(pd.to_datetime(["2001-01-01", "2001-01-02", "2001-06-01", "2002-06-03", "2003-01-02"],
                                          utc=True))
    prices = [10.0, 10.0, 20.0, 20.0, 30.0]
    # buy 100 units at 10 (fill row 1), sell all at 20 on 2001-06-01 (short: 1000 gain x 0.37 = 370),
    # buy back 50 at 20 on 2002-06-03, hold to 30 (open lot: 500 x 0.20 = 100)
    weights = [0.0, 1.0, 0.0, 1.0, 1.0]
    values = [1000.0, 1000.0, 2000.0, 1000.0, 1500.0]
    out = T.after_tax(prices, [0, 1, 2, 4], [1.0, 0.0, 1.0, 1.0], weights, values, idx)
    assert out == pytest.approx((1500.0 - 370.0 - 100.0) / 1000.0)
    # held a year or more: long rate; a losing year pays nothing
    idx2 = pd.DatetimeIndex(pd.to_datetime(["2001-01-01", "2001-01-02", "2002-01-03", "2002-02-01"], utc=True))
    out = T.after_tax([10.0, 10.0, 20.0, 5.0], [0, 1, 2], [1.0, 0.0, 1.0], [0.0, 1.0, 0.0, 1.0],
                      [1000.0, 1000.0, 2000.0, 500.0], idx2)
    assert out == pytest.approx((500.0 - 1000.0 * 0.20) / 1000.0)
    out = T.after_tax([10.0, 10.0, 5.0], [0, 1], [1.0, 0.0], [0.0, 1.0, 0.0], [1000.0, 1000.0, 500.0], idx2[:3])
    assert out == pytest.approx(0.5)
    # a partial sale, first in first out; an order at the last row is not filled
    out = T.after_tax([10.0, 10.0, 20.0, 20.0], [0, 1, 3], [1.0, 0.5, 0.0], [0.0, 1.0, 0.5, 0.5],
                      [1000.0, 1000.0, 2000.0, 2000.0], idx2)
    assert out == pytest.approx((2000.0 - 50 * 10 * 0.20 - 50 * 10 * 0.20) / 1000.0)
    # an order that leaves the stock units unchanged (all T-bills) is neither a buy nor a sale
    assert T.after_tax([10.0, 10.0, 10.0], [0], [0.0], [0.0, 0.0, 0.0], [1000.0, 1000.0, 1000.0], idx2[:3]) == 1.0
