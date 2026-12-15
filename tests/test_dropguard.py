"""lab/runner/dropguard.py: the stock drop guard (study S2). Hand-built and synthetic panels only."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from lab.costs.stocks import StockCosts
from lab.data.stocks import close_times
from lab.runner import dropguard as D
from lab.runner import nautilus_portfolio as NP
from lab.runner import portfolio
from lab.runner.interface import validate_result

ZERO = StockCosts.zero()
P = {"drop": 0.10, "move": 1.0, "lookback": 3, "band": 0.0}


def panel(mkt, tbill=None, start="2001-01-01", opens=None):
    idx = close_times(pd.bdate_range(start, periods=len(mkt)))
    tbill = np.full(len(mkt), 100.0) if tbill is None else np.asarray(tbill, float)

    def fr(c, o=None):
        c = np.asarray(c, float)
        o = c if o is None else np.asarray(o, float)
        hi, lo = np.maximum(o, c), np.minimum(o, c)
        return pd.DataFrame({"open": o, "high": hi, "low": lo, "close": c, "volume": 0.0}, index=idx)

    return portfolio.make_mix_panel({"MKT": fr(mkt, opens), "TBILL": fr(tbill)}, snapshot_id="synthetic")


def walk(n, seed, drift=0.0003, vol=0.012):
    rng = np.random.default_rng(seed)
    return 100 * np.cumprod(1 + rng.normal(drift, vol, n))


def test_check_params():
    assert D.check_params(P) == {**P, "stock": 1.0}
    for bad, msg in [
        ([], "mapping"), ({**P, "x": 1}, "unknown"), ({"drop": 0.1}, "missing"),
        ({**P, "lookback": 1}, "lookback"), ({**P, "lookback": 2.0}, "lookback"), ({**P, "lookback": False}, "lookback"),
        ({**P, "drop": 0.0}, "drop out of range"), ({**P, "drop": 1.0}, "drop out of range"),
        ({**P, "move": 1.5}, "move out of range"), ({**P, "band": "0"}, "band must be a number"),
        ({**P, "stock": float("inf")}, "stock out of range"), ({**P, "band": True}, "band must be a number"),
    ]:
        with pytest.raises(ValueError, match=msg):
            D.check_params(bad)


def test_a_fall_of_exactly_x_sells_and_the_month_end_trend_buys_back():
    # all stocks; T-bills flat; zero costs: V equals the market's level / 100 until the sale
    # 2001-01-01 is a Monday; January 2001 has 23 weekdays (rows 0..22), the last row of January is 22
    mkt = [100.0, 110.0, 105.0, 99.0, 98.0] + [98.0] * 18 + [120.0] * 10
    bars = panel(mkt)
    r = D.drop_guard({**P, "drop": 0.10}, bars, ZERO)
    validate_result(r, bars)
    # H = 1.10 at row 1; row 3: V = 0.99 = (1 - 0.1) x 1.1 exactly? 0.9 * 1.1 = 0.9900000000000001 > 0.99 -> sells
    assert r.attrs["reasons"][:2] == ["start", "sale"] and r.attrs["order_rows"][1] == 3
    # the buy-back waits for the month end (row 22): 98 > A(98, 98, 98) x 1.0? no (equal); next month end is row 32
    # (the last row) where 120 > A = 120: no. So it stays out.
    assert list(r.attrs["reasons"]) == ["start", "sale"]
    assert (r.attrs["states"][3:] == 0).all() and r.attrs["shares"][5] == 0.0
    # 1 ulp less of a fall does not sell
    mkt2 = [100.0, 110.0, 105.0, 110.0 * 0.9 * (1 + 1e-12)] + [110.0] * 5
    r2 = D.drop_guard({**P, "drop": 0.10}, panel(mkt2), ZERO)
    assert list(r2.attrs["reasons"]) == ["start"]


def test_buyback_at_a_month_end_above_the_band_and_h_restarts():
    days = pd.bdate_range("2001-01-01", "2001-03-30")
    n = len(days)
    m = np.full(n, 100.0)
    jan = np.flatnonzero(days.month == 1)
    feb = np.flatnonzero(days.month == 2)
    m[5:] = 80.0  # a 20% fall on row 5: sold (drop 0.1)
    m[feb[0]:] = 90.0
    m[feb[-1]] = 95.0  # Feb's last close: A over 3 closes = (90 + 90 + 95) / 3 = 91.67; 95 > 91.67 x 1.02 = 93.5
    m[feb[-1] + 1:] = 95.0
    r = D.drop_guard({**P, "band": 0.02}, panel(m, start="2001-01-01"), ZERO)
    assert list(r.attrs["reasons"]) == ["start", "sale", "buyback"]
    assert list(r.attrs["order_rows"]) == [0, 5, feb[-1]]
    assert jan[-1] not in r.attrs["order_rows"]  # January's end: 80 is not above its average
    # H restarts at the buy-back's V (out at 0.8, flat after): no new sale on the flat path after it
    assert r.attrs["value"][feb[-1]] == pytest.approx(0.8)
    # with band 0.04: 95 > 91.67 x 1.04 = 95.33? no -> no buy-back
    r = D.drop_guard({**P, "band": 0.04}, panel(m, start="2001-01-01"), ZERO)
    assert list(r.attrs["reasons"]) == ["start", "sale"]


def test_move_half_keeps_half_and_the_value_chains_the_reported_weights():
    m = [100.0, 100.0, 80.0, 70.0, 60.0, 70.0]
    r = D.drop_guard({**P, "move": 0.5, "stock": 0.8}, panel(m), ZERO)
    # the last row counts as a month end: 70 > A(70, 60, 70) = 66.7 buys back there (never filled)
    assert r.attrs["order_shares"].tolist() == [0.8, 0.4, 0.8] and r.attrs["reasons"][2] == "buyback"
    # V by hand: row 2: 1 + 0.8 x (-0.2) = 0.84 -> sells (<= 0.9); filled at row 3's close
    v = [1.0, 1.0, 0.84]
    w = [0.8, 0.8, 0.8 * 0.8 / 0.84]  # weights at the closes (the fill is at row 3)
    w3 = 0.4
    v.append(v[-1] * (1 + w[2] * (70 / 80 - 1)))
    v.append(v[-1] * (1 + w3 * (60 / 70 - 1)))
    np.testing.assert_allclose(r.attrs["value"][:5], v, rtol=1e-12)
    # with zero costs and close-only bars V is the book's value exactly
    np.testing.assert_allclose(r.attrs["value"], np.cumprod(1 + r["ret"].to_numpy()), rtol=1e-12)


def test_month_end_drift_and_refusals():
    days = pd.bdate_range("2001-01-01", "2001-02-28")
    m = np.where(np.arange(len(days)) < 10, 100.0, 200.0)
    r = D.drop_guard({**P, "stock": 0.5}, panel(m), ZERO)
    jan_end = int(np.flatnonzero(days.month == 1)[-1])
    assert list(r.attrs["reasons"]) == ["start", "drift"] and r.attrs["order_rows"][1] == jan_end
    with pytest.raises(ValueError, match="close-only"):
        D.drop_guard(P, panel([100.0, 101.0, 102.0], opens=[100.0, 100.5, 102.0]), ZERO)


@settings(deadline=None)
@example(seed=3, cut=150, drop=0.05, stock=1.0)
@given(seed=st.integers(0, 10_000), cut=st.integers(20, 299), drop=st.sampled_from([0.03, 0.05, 0.1]),
       stock=st.sampled_from([0.6, 1.0]))
def test_no_look_ahead(seed, cut, drop, stock):
    m = walk(300, seed, vol=0.02)
    params = {"drop": drop, "move": 0.75, "lookback": 20, "band": 0.01, "stock": stock}
    t = m.copy()
    t[cut:] *= np.random.default_rng(seed + 1).uniform(0.5, 1.5, 300 - cut)
    a = D.drop_guard(params, panel(m), StockCosts.from_yaml())
    b = D.drop_guard(params, panel(t), StockCosts.from_yaml())
    pd.testing.assert_frame_equal(a.iloc[:cut], b.iloc[:cut])
    for key in ("shares", "states", "value"):
        np.testing.assert_array_equal(a.attrs[key][:cut], b.attrs[key][:cut])
    assert [x for x in a.attrs["order_rows"] if x < cut] == [x for x in b.attrs["order_rows"] if x < cut]


@settings(deadline=None, max_examples=10)
@given(seed=st.integers(0, 10_000), move=st.sampled_from([0.25, 0.5, 1.0]), stock=st.sampled_from([0.6, 1.0]))
def test_nautilus_runs_the_same_decision(seed, move, stock):
    bars = panel(walk(600, seed, vol=0.02), 100 * np.cumprod(np.full(600, 1.0001)))
    params = {"drop": 0.08, "move": move, "lookback": 40, "band": 0.01, "stock": stock}
    for costs in (StockCosts.from_yaml(), StockCosts.from_yaml().stressed(2.0)):
        ref = D.drop_guard(params, bars, costs)
        nau = NP.run(D.drop_guard, params, bars, costs)
        assert np.abs(ref["ret"].to_numpy() - nau["ret"].to_numpy()).max() <= 1e-9
        assert ref.attrs["order_rows"].tolist() == nau.attrs["order_rows"].tolist()
        assert ref.attrs["reasons"] == nau.attrs["reasons"]


def test_default_costs_are_the_stock_file():
    bars = panel(walk(300, 4, vol=0.02))
    a = D.drop_guard(P, bars)
    b = D.drop_guard(P, bars, StockCosts.from_yaml())
    assert a["ret"].equals(b["ret"])


def test_drop_guard_60_is_drop_guard_at_60_percent_and_runs_on_nautilus():
    bars = _panel_for_60()
    p = {"drop": 0.05, "move": 0.5, "lookback": 20, "band": 0.0}
    a = D.drop_guard_60(p, bars, StockCosts.from_yaml())
    b = D.drop_guard({**p, "stock": 0.6}, bars, StockCosts.from_yaml())
    pd.testing.assert_frame_equal(a, b)
    assert a.attrs["shares"].max() == 0.6 and "sale" in a.attrs["reasons"]
    n = NP.run(D.drop_guard_60, p, bars, StockCosts.from_yaml())
    assert np.abs(n["ret"].to_numpy() - a["ret"].to_numpy()).max() <= 1e-9
    with pytest.raises(ValueError, match="fixes stock at 0.6"):
        D.drop_guard_60({**p, "stock": 0.6}, bars)


def _panel_for_60():
    days = pd.bdate_range("2001-01-01", periods=300)
    idx = close_times(pd.DatetimeIndex(days))
    r = np.where(np.arange(300) % 100 < 60, 0.004, -0.012)
    out = {}
    for name, ret in (("MKT", r), ("TBILL", np.full(300, 0.0001))):
        c = 100.0 * np.cumprod(1.0 + ret)
        out[name] = pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 0.0}, index=idx)
    return portfolio.make_mix_panel(out, snapshot_id="synthetic")
