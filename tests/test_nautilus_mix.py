"""The multi-asset NautilusTrader runner for ANY assets (milestone 3 part C; docs/stocks/runner-plan.md, test 5).

- **parity** with ``lab/runner/portfolio.py`` on drawn panels of 1 to 15 assets, with the DEX ``Costs`` and the stock
  ``StockCosts`` at 1x and 2x, for ``rebalance_mix``, ``random_mix`` and ``scheduled_mix``: every column, order and leg
  to ``nautilus.TOL``;
- **tamper-the-future** and **accounting** against ``test_portfolio.unit_book`` on the Nautilus book;
- :class:`lab.costs.fees.StockFeeModel`: the spread on both sides, the sales fee on SELL orders only, the tag's
  notional, re-cuts free, refusals; the currency codes made per run and their refusals.

The documented differences stay #83, #87 and #88 (round-off legs, fill-less extra orders, 12 decimals): the drawn
targets are 0 or at least 0.001, with the cash 0 or at least 0.001, for the reason of #88, and prices move.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from lab.costs.fees import RECUT_TAG, StockFeeModel, intended_tag, stock_fee_usd
from lab.costs.stocks import StockCosts
from lab.runner import nautilus_portfolio as npf
from lab.runner import portfolio as pf
from lab.runner.interface import RESULT_COLUMNS, validate_result
from lab.runner.nautilus import USDX
from lab.runner.reference import Costs
from tests.test_portfolio import fill_bars_of, random_bars, unit_book
from tests.test_portfolio_mix import closes_panel, tamper_from

TOL = npf.TOL
NAMES = tuple(f"S{i:02d}" for i in range(15))
COST_MODELS = (
    StockCosts(half_spread_bps={"S00": 1.0, "S01": 2.0}, default_half_spread_bps=5.0, sell_fee_bps=0.3),
    StockCosts(half_spread_bps={"S00": 1.0, "S01": 2.0}, default_half_spread_bps=5.0, sell_fee_bps=0.3).stressed(),
    Costs(),
    Costs().stressed(),
)


@st.composite
def moving_mix_panels(draw, max_assets: int = 15) -> pd.DataFrame:
    """1-15 assets, moving prices only (on flat prices portfolio.py trades round-off legs this runner does not send,
    #83 (b))."""
    m = draw(st.integers(1, max_assets))
    n = draw(st.integers(20, 120))
    seed = draw(st.integers(0, 2**31))
    frames = {
        NAMES[i]: random_bars(
            n,
            seed + 11 * i,
            draw(st.sampled_from([0.01, 0.04, 0.1])),
            draw(st.sampled_from([0.0, 0.005, 0.03])),
            draw(st.sampled_from([1.0, 37.5, 400.0, 30_000.0])),
        )
        for i in range(m)
    }
    return pf.make_mix_panel(frames, snapshot_id="nt-mix")


@st.composite
def mix_targets(draw, assets) -> dict[str, float]:
    """Each target 0 or at least 0.001, the cash too (#87 (b), #88)."""
    raw = [draw(st.one_of(st.just(0.0), st.floats(0.05, 1.0))) for _ in assets]
    total = sum(raw)
    invested = draw(st.sampled_from([0.0, 0.5, 0.9, 1.0]))
    w = {a: x * invested / total if total > 0 else 0.0 for a, x in zip(assets, raw, strict=True)}
    w = {a: x for a, x in w.items() if x >= 0.001}
    s = 0.0
    for x in w.values():
        s += x
    assume(s <= 1.0 and (1.0 - s == 0.0 or 1.0 - s >= 0.001))
    return w


@st.composite
def cases(draw):
    panel = draw(moving_mix_panels())
    assets = pf.panel_assets(panel)
    w = draw(mix_targets(assets))
    kind = draw(st.sampled_from(["rebalance", "random", "scheduled"]))
    if kind == "rebalance":
        params = {"targets": w, "band": draw(st.sampled_from([0.0, 0.02, 0.1, 1.0])), "every": draw(st.integers(1, 7))}
        if draw(st.booleans()) and w:
            params["max_asset"] = min(1.0, max(w.values()) + draw(st.sampled_from([0.0, 0.01, 0.1])))
        return panel, pf.rebalance_mix, params
    if kind == "random":
        n_reb = draw(st.integers(0, min(10, len(panel) - 2)))
        return panel, pf.random_mix, {"targets": w, "n_rebalances": n_reb, "seed": draw(st.integers(0, 999))}
    rows = draw(st.lists(st.integers(0, len(panel) - 1), min_size=1, max_size=5, unique=True))
    return panel, pf.scheduled_mix, {"schedule": {r: draw(mix_targets(assets)) for r in rows}}


def columns_of(panel) -> list[str]:
    return [*RESULT_COLUMNS, *(f"w_{a}" for a in pf.panel_assets(panel))]


def assert_parity(ref: pd.DataFrame, nt: pd.DataFrame, panel: pd.DataFrame) -> None:
    """``test_nautilus_portfolio.assert_parity`` for any assets."""
    n = len(ref)
    extra = sorted(set(nt.attrs["orders"].tolist()) - set(ref.attrs["orders"].tolist()))
    assert set(ref.attrs["orders"].tolist()) <= set(nt.attrs["orders"].tolist())
    assert not set(t + 1 for t in extra) & set(nt.attrs["fills"]["bar"].tolist()), extra  # #87 (d)
    assert nt.attrs["n_trades"] == ref.attrs["n_trades"]
    assert list(nt.columns) == list(ref.columns) == columns_of(panel)
    np.testing.assert_allclose(nt.to_numpy(), ref.to_numpy(), rtol=0, atol=TOL)
    np.testing.assert_allclose(nt.attrs["trade_returns"], ref.attrs["trade_returns"], rtol=TOL * n, atol=TOL)
    a, b = nt.attrs["fills"], ref.attrs["fills"]
    assert list(a["bar"]) == list(b["bar"]) and list(a["asset"]) == list(b["asset"])
    np.testing.assert_array_equal(a["price"].to_numpy(), b["price"].to_numpy())
    np.testing.assert_array_equal(a["weight_after"].to_numpy(), b["weight_after"].to_numpy())
    np.testing.assert_allclose(a["weight_before"].to_numpy(), b["weight_before"].to_numpy(), rtol=0, atol=TOL)
    real = (b["weight_after"] - b["weight_before"]).abs().to_numpy() > TOL
    assert list(a["side"][real]) == list(b["side"][real])
    scale = b["usd"].to_numpy() / np.maximum(np.abs(b["weight_after"] - b["weight_before"]).to_numpy(), 1e-300)
    for col in ("usd", "cost"):
        np.testing.assert_allclose(a[col].to_numpy(), b[col].to_numpy(), rtol=TOL, atol=TOL * scale.max(initial=1))
    usd = nt.attrs["fills_usd"]
    assert list(usd["asset"]) == list(a["asset"])
    np.testing.assert_allclose(usd["commission_usd"].to_numpy(), a["cost"].to_numpy(), rtol=0, atol=1e-9)


# ------------------------------------------------------------------------------------------------ parity


@settings(deadline=None)
@given(case=cases(), costs=st.sampled_from(COST_MODELS))
def test_nautilus_equals_portfolio_on_1_to_15_assets(case, costs):
    panel, rule, params = case
    ref = rule(params, panel, costs)
    nt = npf.run(rule, params, panel, costs)
    validate_result(nt, panel)
    assert_parity(ref, nt, panel)


def test_parity_on_15_assets_with_both_cost_models_at_1x_and_2x():
    """Non-vacuity: a busy 15-asset run (every leg trades) agrees at every cost model, and costs move the result."""
    frames = {a: random_bars(200, 3 + i, 0.03, 0.01, 10.0 + 7 * i) for i, a in enumerate(NAMES)}
    panel = pf.make_mix_panel(frames, snapshot_id="busy")
    params = {"targets": {a: 0.06 for a in NAMES}, "band": 0.005, "every": 5}
    finals = []
    for costs in COST_MODELS:
        ref, nt = pf.rebalance_mix(params, panel, costs), npf.run(pf.rebalance_mix, params, panel, costs)
        assert ref.attrs["n_trades"] >= 30 and len(ref.attrs["fills"]) >= 300
        assert_parity(ref, nt, panel)
        finals.append(np.prod(1.0 + nt["ret"].to_numpy()))
    assert finals[1] < finals[0] and finals[3] < finals[2]
    sells = ref.attrs["fills"]["side"] == "sell"
    assert sells.any() and (~sells).any()


@settings(deadline=None)
@given(case=cases(), cut_at=st.floats(0.2, 0.9), seed=st.integers(0, 2**16), costs=st.sampled_from(COST_MODELS))
def test_no_look_ahead(case, cut_at, seed, costs):
    """Every field of every asset changed from bar ``cut`` on, except the opens of ``cut``: every row and order before
    ``cut`` and the legs that fill at its open are unchanged, bit for bit."""
    panel, rule, params = case
    cut = max(1, int(len(panel) * cut_at))
    tampered = tamper_from(panel, cut, seed)
    a, b = npf.run(rule, params, panel, costs), npf.run(rule, params, tampered, costs)
    pd.testing.assert_frame_equal(a.iloc[:cut], b.iloc[:cut])
    np.testing.assert_array_equal(a.attrs["orders"][a.attrs["orders"] < cut], b.attrs["orders"][b.attrs["orders"] < cut])
    la, lb = a.attrs["fills"], b.attrs["fills"]
    pd.testing.assert_frame_equal(la[la["bar"] <= cut].reset_index(drop=True), lb[lb["bar"] <= cut].reset_index(drop=True))


@settings(deadline=None)
@given(case=cases(), costs=st.sampled_from(COST_MODELS))
def test_accounting_equals_an_independent_book(case, costs):
    """The Nautilus book against ``unit_book`` (units and cash, no shared code), to TOL: every column and leg. A leg
    not traded at an order's next open is at most MIN_LEG off target."""
    panel, rule, params = case
    assume(rule is not pf.scheduled_mix)  # one target vector: the book's replay
    result = npf.run(rule, params, panel, costs)
    out, legs, v_open, _, dust = unit_book(panel, params["targets"], result, costs)
    assert (dust <= npf.MIN_LEG * (1 + 1e-6)).all()
    for col in columns_of(panel):
        np.testing.assert_allclose(result[col].to_numpy(), out[col], rtol=0, atol=TOL, err_msg=col)
    log = result.attrs["fills"]
    fills = list(fill_bars_of(result))
    assert list(log["bar"]) == [leg["bar"] for leg in legs]
    assert list(log["asset"]) == [leg["asset"] for leg in legs]
    scale = np.array([v_open[fills.index(leg["bar"])] for leg in legs])
    for col in ("usd", "cost"):
        np.testing.assert_allclose(
            log[col].to_numpy() / scale, [leg[col] for leg in legs] / scale, rtol=0, atol=TOL, err_msg=col
        )


# ----------------------------------------------------------------------------------- stock fees and codes


def test_the_stock_fee_model_charges_the_spread_both_ways_and_the_fee_on_sells_only():
    """Two assets on hand-built paths at the 1-asset-per-code level: bar 1 buys both, bar 2 sells A and buys B; the
    commission Nautilus books is the cost model's, per asset and side."""
    costs = StockCosts(half_spread_bps={"SPY": 1.0}, default_half_spread_bps=4.0, sell_fee_bps=0.5)
    panel = closes_panel({"SPY": [400.0, 440.0, 440.0], "BRK.B": [300.0, 270.0, 270.0]})
    params = {"targets": {"SPY": 0.5, "BRK.B": 0.5}, "band": 0.0, "every": 1}
    ref, nt = pf.rebalance_mix(params, panel, costs), npf.run(pf.rebalance_mix, params, panel, costs)
    assert_parity(ref, nt, panel)
    fills, booked = nt.attrs["fills"], nt.attrs["fills_usd"]
    assert fills["side"].tolist() == ["buy", "buy", "sell", "buy"]
    rates = [1e-4, 4e-4, 1.5e-4, 4e-4]
    for row, commission, rate in zip(fills.itertuples(index=False), booked["commission_usd"], rates, strict=True):
        assert commission == pytest.approx(row.usd * rate, rel=1e-12)


class _Order:
    def __init__(self, tags, side):
        self.tags, self.side = tags, side


class _Instrument:
    def __init__(self, iid):
        self.id = iid


def test_stock_fee_model_by_hand_and_its_refusals():
    from nautilus_trader.model import OrderSide

    costs = StockCosts(half_spread_bps={"SPY": 1.0}, default_half_spread_bps=4.0, sell_fee_bps=0.5)
    model = StockFeeModel(costs, USDX, {"SPYX/USDX.LAB": "SPY", "QQQX/USDX.LAB": "QQQ"})
    spy, qqq = _Instrument("SPYX/USDX.LAB"), _Instrument("QQQX/USDX.LAB")
    tagged = [intended_tag(1000.0)]
    assert model.get_commission(_Order(tagged, OrderSide.BUY), 3, 333.0, spy).as_double() == pytest.approx(0.1)
    assert model.get_commission(_Order(tagged, OrderSide.SELL), 3, 333.0, spy).as_double() == pytest.approx(0.15)
    assert model.get_commission(_Order(tagged, OrderSide.SELL), 3, 333.0, qqq).as_double() == pytest.approx(0.45)
    # untagged (a paper account): the fill's own notional
    assert model.get_commission(_Order([], OrderSide.BUY), 2, 50.0, qqq).as_double() == pytest.approx(0.04)
    assert model.get_commission(_Order([RECUT_TAG], OrderSide.SELL), 2, 50.0, qqq).as_double() == 0.0
    assert stock_fee_usd(costs, "SPY", True, 1000.0) == 1000.0 * costs.rate("SPY", True)
    with pytest.raises(ValueError, match=r"no asset for instrument DIAX/USDX.LAB"):
        model.get_commission(_Order(tagged, OrderSide.BUY), 1, 1.0, _Instrument("DIAX/USDX.LAB"))
    with pytest.raises(ValueError, match="costs must be a StockCosts instance, got Costs"):
        StockFeeModel(Costs(), USDX, {})


def test_currency_codes_are_made_per_run_and_must_be_unique():
    assert npf.currency_code("BTC") == "BTCX" and npf.currency_code("BRK.B") == "BRKBX"
    assert npf.currency_code("spy") == "SPYX" and npf.currency_code("x-1") == "X1X"
    bars = random_bars(20, 1, 0.03, 0.01, 10.0)
    for names in (("BRK.B", "BRKB"), ("spy", "SPY"), ("USD", "SPY")):
        panel = pf.make_mix_panel({names[0]: bars, names[1]: bars.copy()}, snapshot_id="s")
        with pytest.raises(ValueError, match="would not be unique"):
            npf.run(pf.rebalance_mix, {"targets": {names[0]: 0.5}, "band": 0.0, "every": 1}, panel, StockCosts())
    # one process, many runs with other assets (the spike of the plan, kept as a test)
    for k in range(3):
        panel = pf.make_mix_panel({f"Z{k}A": bars, f"Z{k}B": bars.copy()}, snapshot_id="s")
        nt = npf.run(pf.random_mix, {"targets": {f"Z{k}A": 0.5}, "n_rebalances": 3}, panel, StockCosts())
        assert nt.attrs["n_trades"] >= 1 and f"w_Z{k}B" in nt.columns


def test_a_leg_that_rises_less_than_its_fee_share_pays_the_buy_rate_though_nautilus_sells():
    """#90 (found at the deep profile): A's weight rises 1e-6 while B is sold whole, so the fill's fees (0.2% of the
    book) shrink the book more than A grows: Nautilus SELLS a little A. Its fee is still the intended leg's: a buy of
    1e-6 of the book at A's half-spread, without the sales fee, as portfolio.py charges it (the side tag)."""
    costs = StockCosts(default_half_spread_bps=40.0, sell_fee_bps=25.0)
    panel = closes_panel({"A": [10.0] * 5, "B": [20.0] * 5})
    params = {"schedule": {0: {"A": 0.5, "B": 0.5}, 1: {"A": 0.5 + 1e-6}}}
    ref, nt = pf.scheduled_mix(params, panel, costs), npf.run(pf.scheduled_mix, params, panel, costs)
    assert_parity(ref, nt, panel)
    leg = nt.attrs["fills"].query("bar == 2 and asset == 'A'").iloc[0]
    assert leg["side"] == "buy" and leg["cost"] == pytest.approx(leg["usd"] * 40e-4, rel=1e-12)
    booked = nt.attrs["fills_usd"]
    a_after = booked[(booked["ts"] == panel.index[2]) & (booked["asset"] == "A")].iloc[0]
    assert a_after["commission_usd"] == pytest.approx(leg["usd"] * 40e-4, rel=1e-9)
    # the units of A went down: its value after the fill is below its value before
    v1 = 10_000.0 * (1 - 0.0040)  # after the first buy's 40 bp
    assert nt["w_A"].iloc[2] * (1.0 + nt["ret"].iloc[2]) * v1 < 0.5 * v1


def test_the_side_tag_by_hand():
    from nautilus_trader.model import OrderSide

    from lab.costs.fees import side_tag

    costs = StockCosts(default_half_spread_bps=4.0, sell_fee_bps=0.5)
    model = StockFeeModel(costs, USDX, {"AX/USDX.LAB": "A"})
    a = _Instrument("AX/USDX.LAB")
    tags = [intended_tag(1000.0)]
    assert side_tag(True) == "intended_sale=1" and side_tag(False) == "intended_sale=0"
    assert model.get_commission(_Order([*tags, side_tag(False)], OrderSide.SELL), 1, 1.0, a).as_double() == 0.4
    assert model.get_commission(_Order([*tags, side_tag(True)], OrderSide.BUY), 1, 1.0, a).as_double() == 0.45
    with pytest.raises(ValueError, match="carries 2 intended_sale= tags"):
        model.get_commission(_Order([*tags, side_tag(True), side_tag(False)], OrderSide.BUY), 1, 1.0, a)
    with pytest.raises(ValueError, match="intended_sale= must be 0 or 1, got 'x'"):
        model.get_commission(_Order([*tags, "intended_sale=x"], OrderSide.BUY), 1, 1.0, a)


# ------------------------------------------------------------------------------------------------ before 1970

DAY = 86_400 * 10**9


def test_the_engine_clock_by_hand():
    """Nautilus keeps unsigned ns since 1970: a panel from before 1970 runs on a clock moved forward by the fewest whole
    days that put its first close at or after 1970-01-01; gaps between closes are kept; a panel from 1970 on is
    unchanged."""
    late = pd.DatetimeIndex(["1970-01-01", "1970-01-02", "2024-06-28"], tz="UTC")
    assert npf.engine_clock(late) == [int(t) for t in late.as_unit("ns").asi8]
    one = pd.DatetimeIndex(["1969-12-31", "1970-01-01"], tz="UTC")
    assert npf.engine_clock(one) == [0, DAY]  # exactly one day forward
    noon = pd.DatetimeIndex(["1969-12-30 12:00", "1969-12-31 12:00", "1970-01-01 12:00"], tz="UTC")
    assert npf.engine_clock(noon) == [DAY // 2, 3 * DAY // 2, 5 * DAY // 2]  # two days forward, not one and a half
    old = pd.DatetimeIndex(["1926-07-01", "1926-07-02", "1926-07-06", "2024-12-31"], tz="UTC")
    clock = npf.engine_clock(old)
    ns = old.as_unit("ns").asi8
    assert 0 <= clock[0] < DAY and (clock[0] - int(ns[0])) % DAY == 0
    assert np.diff(clock).tolist() == np.diff(ns).tolist()


def test_a_panel_from_1926_runs_and_equals_the_same_bars_dated_from_2000():
    """Stock data reaches back to 1926 (runner plan, section 5): a panel crossing 1970 runs on Nautilus, agrees with
    portfolio.py to TOL, and gives the same numbers bit for bit as the same bars dated from 2000."""
    frames = {a: random_bars(400, 41 + i, 0.02, 0.005, 20.0 + 9 * i) for i, a in enumerate(NAMES[:3])}
    old = pd.date_range("1969-06-01", periods=400, freq="D", tz="UTC", name="ts")  # crosses 1970-01-01
    new = pd.date_range("2000-06-01", periods=400, freq="D", tz="UTC", name="ts")
    p_old = pf.make_mix_panel({a: f.set_axis(old) for a, f in frames.items()}, snapshot_id="old")
    p_new = pf.make_mix_panel({a: f.set_axis(new) for a, f in frames.items()}, snapshot_id="old")
    params = {"targets": {"S00": 0.3, "S01": 0.3, "S02": 0.3}, "band": 0.02, "every": 1}
    costs = COST_MODELS[0]
    ref, nt = pf.rebalance_mix(params, p_old, costs), npf.run(pf.rebalance_mix, params, p_old, costs)
    assert ref.attrs["n_trades"] >= 5
    assert_parity(ref, nt, p_old)
    nt_new = npf.run(pf.rebalance_mix, params, p_new, costs)
    np.testing.assert_array_equal(nt.to_numpy(), nt_new.to_numpy())
    assert list(nt.index) == list(old)
    np.testing.assert_array_equal(nt.attrs["trade_returns"], nt_new.attrs["trade_returns"])
    assert list(nt.attrs["fills"]["ts"]) == list(old[nt.attrs["fills"]["bar"].to_numpy()])


def test_a_full_buy_from_a_large_balance_never_overdraws_the_cash():
    """#93: Money(Decimal) goes through a float, which can round a balance in the tens of thousands up by more than
    one 1e-12 step; the buy cap must use the exact balance. Seen in trend-switch-stocks run 0 (a B3 copy)."""
    from decimal import Decimal

    from nautilus_trader.model import Money, Price

    from lab.runner.nautilus import PRECISION, USDX, _affordable, _units
    from lab.runner.nautilus_portfolio import affordable

    cash, fee, o = Decimal("44912.081369210869152"), 22.46794869741507, 5244.58577409387
    price = Decimal(str(Price(o, PRECISION)))
    paid_fee = Decimal(str(Money(fee, USDX).as_decimal()))
    old = _units(_affordable(Money(cash, USDX), fee, o)).as_decimal()
    new = _units(affordable(cash, fee, o)).as_decimal()
    assert cash - old * price - paid_fee < 0  # the float round trip overdrew (the bug)
    assert cash - new * price - paid_fee >= 0
    # end to end: a book of about 3 million switching all in and all out every week, against the reference
    import dataclasses

    from lab.costs.stocks import StockCosts
    from lab.data.stocks import close_times
    from lab.runner import trendswitch

    rng = np.random.default_rng(36)
    n = 400
    idx = close_times(pd.bdate_range("2001-01-01", periods=n))

    def fr(c):
        return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 0.0}, index=idx)

    bars = pf.make_mix_panel(
        {"MKT": fr(5000 * np.cumprod(1 + rng.normal(0.0003, 0.012, n))),
         "TBILL": fr(250 * np.cumprod(np.full(n, 1.0001)))}, snapshot_id="synthetic")
    shares = np.where((np.arange(n) // 7) % 2 == 0, 1.0, 0.0)
    costs = dataclasses.replace(StockCosts.from_yaml(), capital_usd=2966385.561876765)
    ref = trendswitch.run_shares(shares, bars, costs)
    nau = npf.run(trendswitch.run_shares, shares, bars, costs)
    assert np.abs(ref["ret"].to_numpy() - nau["ret"].to_numpy()).max() <= npf.TOL
