"""The dollar-order engine (``lab/runner/dollars.py``, scouting only; buy-the-dip's amendment R3, owner 2026-12-07,
QA finding Q6).

- **Identities, bit for bit:** with target orders only, ``dollars.simulate`` is ``portfolio._simulate`` (every column,
  ``orders``, ``trade_returns``, ``n_trades`` and the fill log; a refused fill with the same message), and
  ``dollars.run_overlay`` is ``protect.run_overlay`` (the tool copy with no brake and behind brakes of lines A and B,
  every buy-back mode and both readings).
- **A dollar order by hand:** the legs' USD leave the cash, each coin gains ``(usd - cost) / open`` units, nothing is
  sold; the turnover, the cost column, the fill log (``weight_before`` 0, ``weight_after`` usd / V_open, the units
  the leg adds), ``order_kinds`` and ``order_usd``; a leg whose cost is exactly its size is refused and one ulp more
  is sent; a dollar order of 0 USD fills nothing.
- **Accounting** against an independent book of coin units and USDC cash written here (hypothesis: mixed target and
  dollar orders, gaps, 0, 1x and 2x costs), and ``check_book`` / ``check_dollars`` on the same runs.
- **Every check fires** on a broken result, and every refusal has a pinned message.

Synthetic data and hand-built paths only; no catalog bar is read.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from test_portfolio import random_panel
from test_protect import BUSY_B, BUSY_TREND, LIMITS, brake, cases, long_cases, tool

from lab.runner import dollars as DL
from lab.runner import portfolio as pf
from lab.runner import protect as P
from lab.runner.interface import validate_result
from lab.runner.reference import Costs

COSTS = Costs.from_yaml(capital_usd=5000.0)
COSTS_2X = COSTS.stressed(2.0)
ZERO = replace(Costs.zero(), capital_usd=5000.0)
HEAVY = Costs(pool_fee_bps=30.0, aggregator_fee_bps=10.0, gas_usd_per_trade=2.0, capital_usd=5000.0)
GAS_ONLY = Costs(pool_fee_bps=0.0, aggregator_fee_bps=0.0, slippage_bps=((1.0, 0.0),), gas_usd_per_trade=0.25)
COLUMNS = ("ret", "position", "turnover", "cost", "w_BTC", "w_ETH")
D = 5000.0


def days(n: int, start: str = "2020-01-06") -> pd.DatetimeIndex:
    return pd.date_range(start, periods=n, freq="D", tz="UTC", name="ts").as_unit("us")


def bars_on(index, closes, opens=None) -> pd.DataFrame:
    c = np.asarray(closes, dtype=float)
    o = np.concatenate(([c[0]], c[:-1])) if opens is None else np.asarray(opens, dtype=float)
    return pd.DataFrame(
        {"open": o, "high": np.maximum(o, c), "low": np.minimum(o, c), "close": c, "volume": 1.0}, index=index
    )


def panel_on(btc, eth, btc_open=None, eth_open=None) -> pd.DataFrame:
    index = days(len(btc))
    return pf.make_panel(
        {"BTC": bars_on(index, btc, btc_open), "ETH": bars_on(index, eth, eth_open)}, snapshot_id="hand"
    )


def same(a: pd.DataFrame, b: pd.DataFrame, keys=("orders", "trade_returns")) -> None:
    assert a.index.equals(b.index) and list(a.columns) == list(b.columns)
    for col in b.columns:
        assert a[col].to_numpy().tobytes() == b[col].to_numpy().tobytes(), col
    for key in keys:
        assert np.asarray(a.attrs[key]).tobytes() == np.asarray(b.attrs[key]).tobytes(), key
    assert a.attrs["n_trades"] == b.attrs["n_trades"]
    pd.testing.assert_frame_equal(a.attrs["fills"], b.attrs["fills"], check_exact=True)


def book(panel: pd.DataFrame, orders: dict, costs: Costs) -> dict:
    """An independent book of coin units and USDC cash: ``orders`` maps a decision close to ("target", vector) or
    ("dollar", usd legs), filled at the next open. A target order re-cuts what is left after its legs' costs (each
    leg ``usd * rate(usd) + gas``, the legs that move) to its vector; a dollar leg of usd > 0 leaves the cash and adds
    ``(usd - cost) / open`` units of its coin. Returns ret, the weights, turnover, cost and the cash at each close,
    and the trade periods: each fill's wallet value at its open (``fill_open``) to the next fill's, the last to the
    final close (``trade_returns``, as a trade period is defined for ``portfolio._simulate``)."""
    n = len(panel)
    o = [panel[(a, "open")].to_numpy(dtype=float) for a in pf.ASSETS]
    c = [panel[(a, "close")].to_numpy(dtype=float) for a in pf.ASSETS]
    units, cash, value = [0.0, 0.0], costs.capital_usd, costs.capital_usd
    out = {k: np.zeros(n) for k in ("ret", "turnover", "cost", "w_BTC", "w_ETH", "cash")}
    out["cash"][0] = cash
    fill_open = []
    for t in range(1, n):
        order = orders.get(t - 1)
        if order is not None:
            kind, vec = order
            vo = cash + units[0] * o[0][t] + units[1] * o[1][t]
            spent = paid = 0.0
            if kind == "dollar":
                for a in range(2):
                    if vec[a] > 0.0:
                        cost = vec[a] * costs.rate(vec[a]) + costs.gas_usd_per_trade
                        spent, paid = spent + vec[a], paid + cost
                        cash -= vec[a]
                        units[a] += (vec[a] - cost) / o[a][t]
            else:
                for a in range(2):
                    usd = abs(vec[a] * vo - units[a] * o[a][t])
                    if usd > 0.0:
                        spent, paid = spent + usd, paid + usd * costs.rate(usd) + costs.gas_usd_per_trade
                left = vo - paid
                units = [vec[a] * left / o[a][t] for a in range(2)]
                cash = (1.0 - vec[0] - vec[1]) * left
            out["turnover"][t], out["cost"][t] = spent / vo, paid / vo
            if spent > 0.0:
                fill_open.append(vo)
        before, value = value, cash + units[0] * c[0][t] + units[1] * c[1][t]
        out["ret"][t] = value / before - 1.0
        out["w_BTC"][t], out["w_ETH"][t] = units[0] * c[0][t] / value, units[1] * c[1][t] / value
        out["cash"][t] = cash
    ends = [*fill_open[1:], value] if fill_open else []
    out["fill_open"] = fill_open
    out["trade_returns"] = np.asarray([e / s - 1.0 for s, e in zip(fill_open, ends, strict=True)])
    return out


def mixed_orders(n: int, seed: int, share: float) -> dict:
    """A seeded schedule of target and dollar orders (dollar legs a share of the USDC a close holds; checked at the
    close by the decide functions below)."""
    rng = np.random.default_rng(seed)
    orders = {}
    for t in range(n - 1):
        u = rng.random()
        if u < 0.15:
            w = rng.dirichlet((1.0, 1.0, 1.0))
            orders[t] = ("target", (float(w[0]), float(w[1])))
        elif u < 0.45:
            orders[t] = ("dollar", (float(rng.random()) * share / 2.0, float(rng.random()) * share / 2.0))
    return orders


def decider(orders: dict, costs: Costs):
    """A decide function for ``dollars.simulate``: a dollar order's legs are fractions of the USDC at the close,
    a leg the cost model would not send dropped."""

    def decide(t, w, v):
        order = orders.get(t)
        if order is None:
            return None
        kind, vec = order
        if kind == "target":
            return vec
        cash = (1.0 - (w[0] + w[1])) * v
        usd = tuple(x * cash if DL.sends(x * cash, costs) else 0.0 for x in vec)
        orders[t] = ("dollar", usd)
        return DL.Dollars(usd=usd, targets=(w[0], w[1]))

    return decide


# ------------------------------------------------------------------------------------------------ identities


@given(
    seed=st.integers(0, 2**32 - 1),
    n=st.integers(2, 120),
    gaps=st.sampled_from([(0.0, 0.0), (0.01, 0.03), (0.06, 0.06)]),
    costs=st.sampled_from([ZERO, COSTS, COSTS_2X, HEAVY]),
)
@example(seed=7, n=60, gaps=(0.06, 0.06), costs=replace(HEAVY, gas_usd_per_trade=400.0, capital_usd=1000.0))
def test_target_orders_only_equal_portfolio_simulate_bit_for_bit(seed, n, gaps, costs):
    panel = random_panel(n, seed, (0.05, 0.06), gaps)
    orders = {t: vec for t, (kind, vec) in mixed_orders(n, seed, 1.0).items() if kind == "target"}

    def mine(t, w, v):
        return orders.get(t)

    def theirs(t, w):
        return orders.get(t)

    try:
        ref = pf._simulate(panel, costs, theirs)
    except ValueError as exc:
        with pytest.raises(ValueError) as caught:
            DL.simulate(panel, costs, mine)
        assert str(caught.value) == str(exc)
        return
    res = DL.simulate(panel, costs, mine)
    same(res, ref)
    assert res.attrs["snapshot_id"] == ref.attrs["snapshot_id"]
    assert res.attrs["order_kinds"].tolist() == ["target"] * len(ref.attrs["orders"])
    assert np.isnan(res.attrs["order_usd"]).all() and res.attrs["order_usd"].shape == (len(ref.attrs["orders"]), 2)


def _overlay_pair(panel, tp, bp, f, costs):
    params = {**tp, **(bp or {})}
    tool_p, brk = P._parse(params)
    sig = P.index_signal(panel, f) if bp else None
    times = panel.index.asi8.tolist()
    ref = P.protect(params, panel, costs, sig)
    res = DL.run_overlay(panel, costs, lambda: P.ToolStep(tool_p, times), brk, sig)
    return res, ref


SEPARATE_IN_WAIT = (  # 'separate': the first buy-back (close 10) falls inside the tool's 15-day wait (#94)
    random_panel(104, 6, (0.09, 0.09), (0.04, 0.04)),
    tool((0.15, 0.15), LIMITS, band=0.02, wait=15),
    brake("A", 0.05, "rebound+5", "separate"),
    0.5,
)
SEPARATE_WAIT_LAST = (  # 'separate': the buy-back at close 15 falls on the last close of the 15-day wait from 1 (#95)
    random_panel(60, 21, (0.09, 0.09), (0.04, 0.04)),
    tool((0.15, 0.15), LIMITS, band=0.02, wait=15),
    brake("A", 0.05, "rebound0", "separate"),
    0.5,
)
SEPARATE_WAIT_ENDS = (  # 'separate': the buy-back at close 48 falls on the first close the 15-day wait from 33 is over
    random_panel(60, 1, (0.09, 0.09), (0.04, 0.04)),
    tool((0.15, 0.15), LIMITS, band=0.02, wait=15),
    brake("A", 0.05, "rebound0", "separate"),
    0.5,
)


@given(case=cases(), costs=st.sampled_from([ZERO, COSTS, COSTS_2X]))
@example(case=BUSY_B, costs=COSTS)
@example(case=SEPARATE_IN_WAIT, costs=COSTS)
@example(case=SEPARATE_WAIT_LAST, costs=ZERO)
@example(case=SEPARATE_WAIT_ENDS, costs=ZERO)
def test_the_overlay_equals_protect_s_bit_for_bit_with_and_without_a_brake(case, costs):
    panel, tp, bp, f = case
    for brk in (None, bp):
        res, ref = _overlay_pair(panel, tp, brk, f, costs)
        same(res, ref)
        for key, value in ref.attrs.items():
            if key in ("fills", "trade_returns", "orders", "wait_days"):  # wait_days: protect.protect's own
                continue
            mine = res.attrs[key]
            if isinstance(value, np.ndarray):
                assert np.asarray(mine).tobytes() == value.tobytes() and mine.dtype == value.dtype, key
            else:
                assert mine == value, key
        assert set(res.attrs) - set(ref.attrs) == {"order_kinds", "order_usd"}
        assert set(ref.attrs) - set(res.attrs) == {"wait_days"}


@pytest.mark.parametrize("costs", [ZERO, COSTS])
def test_a_separate_buy_back_inside_the_tool_s_wait_is_flagged_as_protect_flags_it(costs):
    """Under 'separate' a buy-back due inside the tool's wait is sent at once and flagged in_wait; the copy flags it as
    protect does. The case is asserted to reach that branch (protect flags the first of its two buy-backs), so a copy
    that never flags it fails here on every run, not only on some hypothesis draws (#94)."""
    panel, tp, bp, f = SEPARATE_IN_WAIT
    res, ref = _overlay_pair(panel, tp, bp, f, costs)
    orders = ref.attrs["orders"].tolist()
    assert ref.attrs["buybacks"].tolist() == [10, 91]
    assert [bool(ref.attrs["in_wait"][orders.index(b)]) for b in (10, 91)] == [True, False]
    same(res, ref)
    for key in ("buybacks", "buyback_due", "buyback_held", "reasons", "in_wait", "order_targets"):
        assert np.asarray(res.attrs[key]).tobytes() == np.asarray(ref.attrs[key]).tobytes(), key


@pytest.mark.parametrize("costs", [ZERO, COSTS])
@pytest.mark.parametrize(
    ("case", "buybacks", "flags", "start", "edge"),
    [
        (SEPARATE_WAIT_LAST, [15], [True], 1, 15),
        (SEPARATE_WAIT_ENDS, [10, 33, 48], [True, False, False], 33, 48),
    ],
    ids=["last-close-inside-the-wait", "first-close-after-the-wait"],
)
def test_a_separate_buy_back_at_either_edge_of_the_tool_s_wait_is_flagged_as_protect_flags_it(
    case, buybacks, flags, start, edge, costs
):
    """The edges of the wait under 'separate'. The tool's 15-day wait starts at close ``start`` (a band order or a
    buy-back; only stops come between), and a buy-back falls on close ``edge``: the last close inside the wait (close
    15, 14 days after the band order at 1: flagged True) or the first close after it (close 48, exactly 15 days after
    the buy-back at 33: flagged False). The copy must flag each as protect does: one that reads the wait one close
    early or one close late flags one of them wrongly (#95, fix check finding C-1; before, only some hypothesis draws
    reached these edges)."""
    panel, tp, bp, f = case
    res, ref = _overlay_pair(panel, tp, bp, f, costs)
    orders, reasons = ref.attrs["orders"].tolist(), ref.attrs["reasons"].tolist()
    assert ref.attrs["buybacks"].tolist() == buybacks
    assert [bool(ref.attrs["in_wait"][orders.index(b)]) for b in buybacks] == flags
    assert reasons[orders.index(start)] in ("band", "buyback")
    assert all(reasons[i] == "stop" for i, t in enumerate(orders) if start < t < edge)
    wait, times = pd.Timedelta(days=15), panel.index
    assert times[edge - 1] - times[start] < wait <= times[edge + 1] - times[start]
    assert (times[edge] - times[start] < wait) is flags[buybacks.index(edge)]
    same(res, ref)
    for key in ("buybacks", "buyback_due", "buyback_held", "reasons", "in_wait", "order_targets"):
        assert np.asarray(res.attrs[key]).tobytes() == np.asarray(ref.attrs[key]).tobytes(), key


@given(case=long_cases())
@example(case=BUSY_TREND)
def test_the_overlay_equals_protect_s_with_the_trend_buy_back(case):
    panel, tp, bp, f = case
    res, ref = _overlay_pair(panel, tp, bp, f, COSTS)
    same(res, ref)
    for key in ("stops", "buybacks", "buyback_due", "buyback_held", "reasons", "in_wait", "order_targets"):
        assert np.asarray(res.attrs[key]).tobytes() == np.asarray(ref.attrs[key]).tobytes(), key
    assert res.attrs["passes"] == ref.attrs["passes"]


def test_the_overlay_needs_a_signal_with_a_brake_and_a_known_stop_while_stopped_is_an_error():
    panel = random_panel(60, 3, (0.09, 0.09))
    tool_p, brk = P._parse({**tool((0.3, 0.3)), **brake()})
    times = panel.index.asi8.tolist()
    with pytest.raises(ValueError, match="a brake needs the index signal"):
        DL.run_overlay(panel, COSTS, lambda: P.ToolStep(tool_p, times), brk, None)
    arrays = P._signal_arrays(P.index_signal(panel, 0.5), panel)
    with pytest.raises(DL.ConsistencyError, match="fell while the wallet was stopped"):
        DL._pass(panel, ZERO, P.ToolStep(tool_p, times), brk, arrays, [3, 4])


def test_a_step_with_see_value_is_handed_the_engine_s_value_before_each_decision():
    panel = random_panel(30, 5)
    seen = []

    class Spy:
        targets = (0.3, 0.3)
        reason_at: dict = {}
        in_wait_at: dict = {}
        held: list = []

        def see_value(self, t, v):
            seen.append((t, v))

        def decide(self, t, w):
            assert seen[-1][0] == t
            if t == 2:
                self.reason_at[t], self.in_wait_at[t] = "buy", False
                return DL.Dollars(usd=(100.0, 50.0), targets=(0.02, 0.01))
            return None

    res = DL.run_overlay(panel, COSTS, Spy)
    v = P.wallet_values(res["ret"].to_numpy(), D)
    assert [t for t, _ in seen] == list(range(30))
    assert [x for _, x in seen] == pytest.approx(v.tolist(), rel=1e-15)
    assert res.attrs["order_targets"].tolist() == [[0.02, 0.01]] and res.attrs["order_kinds"].tolist() == ["dollar"]
    assert res.attrs["reasons"].tolist() == ["buy"]


# ------------------------------------------------------------------------------------------------ by hand


def test_a_dollar_order_by_hand_on_a_gap():
    """5,000 USD, BTC at 100 then a gap to 120 at row 2's open (close 110), ETH flat at 50. Close 0: a target order
    of 30% BTC. Close 1: a dollar order of 600 USD of BTC and 200 USD of ETH. It spends exactly 800 USD of USDC and
    buys (600 - cost) / 120 BTC and (200 - cost) / 50 ETH; the BTC held is never sold."""
    btc = [100.0, 100.0, 110.0, 110.0]
    eth = [50.0, 50.0, 50.0, 50.0]
    panel = panel_on(btc, eth, btc_open=[100.0, 100.0, 120.0, 110.0])
    costs = COSTS
    usd = (600.0, 200.0)

    def decide(t, w, v):
        if t == 0:
            return (0.3, 0.0)
        if t == 1:
            return DL.Dollars(usd=usd, targets=(w[0] + 0.12, w[1] + 0.04))
        return None

    res = DL.simulate(panel, costs, decide)
    rate = [costs.rate(u) for u in usd]
    leg = [usd[a] * rate[a] + costs.gas_usd_per_trade for a in range(2)]
    first = 0.3 * D * costs.rate(0.3 * D) + costs.gas_usd_per_trade
    btc_units = 0.3 * (D - first) / 100.0  # the target order re-cuts what is left after its cost: 30% of it
    cash = 0.7 * (D - first)
    btc_units_2 = btc_units + (usd[0] - leg[0]) / 120.0
    eth_units_2 = (usd[1] - leg[1]) / 50.0
    cash_2 = cash - 800.0
    v1 = cash + btc_units * 100.0
    v2 = cash_2 + btc_units_2 * 110.0 + eth_units_2 * 50.0
    vo = cash + btc_units * 120.0
    assert res["ret"].iloc[2] == pytest.approx(v2 / v1 - 1.0, rel=1e-13)
    assert res["w_BTC"].iloc[2] == pytest.approx(btc_units_2 * 110.0 / v2, rel=1e-13)
    assert res["w_ETH"].iloc[2] == pytest.approx(eth_units_2 * 50.0 / v2, rel=1e-13)
    assert res["turnover"].iloc[2] == pytest.approx(800.0 / vo, rel=1e-13)
    assert res["cost"].iloc[2] == pytest.approx((leg[0] + leg[1]) / vo, rel=1e-13)
    fills = res.attrs["fills"]
    mine = fills[fills["bar"] == 2]
    assert mine["asset"].tolist() == ["BTC", "ETH"] and mine["side"].tolist() == ["buy", "buy"]
    assert mine["usd"].tolist() == list(usd) and mine["cost"].tolist() == leg
    assert mine["units"].tolist() == pytest.approx([(usd[0] - leg[0]) / 120.0, (usd[1] - leg[1]) / 50.0], rel=1e-15)
    assert mine["price"].tolist() == [120.0, 50.0]
    assert mine["weight_before"].tolist() == [0.0, 0.0]
    assert mine["weight_after"].tolist() == pytest.approx([600.0 / vo, 200.0 / vo], rel=1e-15)
    assert res.attrs["orders"].tolist() == [0, 1]
    assert res.attrs["order_kinds"].tolist() == ["target", "dollar"]
    assert np.isnan(res.attrs["order_usd"][0]).all() and res.attrs["order_usd"][1].tolist() == list(usd)
    assert res.attrs["n_trades"] == 2 and len(res.attrs["trade_returns"]) == 2
    # the trade periods run from each fill's V_open to the next one's, the last to the final close: D at row 1's open
    # (nothing held, so V_open is D), vo at row 2's (the dollar fill), v2 at the end (row 3 closes where row 2 does)
    np.testing.assert_allclose(res.attrs["trade_returns"], [vo / D - 1.0, v2 / vo - 1.0], rtol=1e-13, atol=0)
    validate_result(res, panel)
    DL.check_book(res, panel, costs)
    DL.check_dollars(res, panel, costs)


def test_a_leg_whose_cost_is_exactly_its_size_is_refused_and_one_ulp_more_is_sent():
    """GAS_ONLY: no fee or slippage and 0.25 USD of gas, so a leg of 0.25 USD costs exactly its size."""
    assert DL.leg_cost(0.25, GAS_ONLY) == 0.25
    assert not DL.sends(0.25, GAS_ONLY) and not DL.sends(0.0, GAS_ONLY) and not DL.sends(0.1, GAS_ONLY)
    up = float(np.nextafter(0.25, 1.0))
    assert DL.sends(up, GAS_ONLY) and DL.leg_cost(up, GAS_ONLY) == 0.25
    panel = panel_on([100.0] * 4, [50.0] * 4)
    for usd, ok in ((0.25, False), (up, True)):

        def decide(t, w, v, usd=usd):
            return DL.Dollars(usd=(usd, 0.0), targets=(0.0, 0.0)) if t == 0 else None

        if not ok:
            with pytest.raises(ValueError, match="costs 0.25 USD, its whole size or more: the step must not send it"):
                DL.simulate(panel, replace(GAS_ONLY, capital_usd=D), decide)
            continue
        res = DL.simulate(panel, replace(GAS_ONLY, capital_usd=D), decide)
        f = res.attrs["fills"]
        assert f["usd"].tolist() == [up] and f["cost"].tolist() == [0.25]
        assert f["units"].tolist() == [(up - 0.25) / 100.0] and f["units"].iloc[0] > 0.0


def test_a_dollar_order_of_nothing_is_an_order_with_no_fill():
    panel = panel_on([100.0, 101.0, 102.0], [50.0, 51.0, 52.0])

    def decide(t, w, v):
        return DL.Dollars(usd=(0.0, 0.0), targets=(0.0, 0.0)) if t == 0 else None

    res = DL.simulate(panel, COSTS, decide)
    assert res.attrs["orders"].tolist() == [0] and res.attrs["n_trades"] == 0 and res["turnover"].sum() == 0.0
    assert len(res.attrs["fills"]) == 0 and res.attrs["order_usd"].tolist() == [[0.0, 0.0]]
    assert (res["ret"] == 0.0).all()


def test_dollar_orders_are_refused_with_pinned_messages():
    panel = panel_on([100.0] * 4, [50.0] * 4)
    cases_ = [
        ((-1.0, 0.0), "usd must be 2 finite floats >= 0"),
        ((math.nan, 0.0), "usd must be 2 finite floats >= 0"),
        ((10, 0.0), "usd must be 2 finite floats >= 0"),
        ((10.0,), "usd must be 2 finite floats >= 0"),
        ((4000.0, 1000.5), "spends more than the USDC at close 0"),
    ]
    for usd, message in cases_:

        def decide(t, w, v, usd=usd):
            return DL.Dollars(usd=usd, targets=(0.0, 0.0)) if t == 0 else None

        with pytest.raises(ValueError, match=message):
            DL.simulate(panel, COSTS, decide)
    # exactly the whole USDC is allowed (no cash floor in the engine: the step keeps its own)
    res = DL.simulate(panel, ZERO, lambda t, w, v: DL.Dollars(usd=(4000.0, 1000.0), targets=(0, 0)) if t == 0 else None)
    assert res["position"].iloc[-1] == pytest.approx(1.0, abs=1e-15)


def test_a_target_order_costing_exactly_the_whole_wallet_raises_in_both_engines():
    """Two legs of 5,000 USD of gas on 10,000 USD with no fee or slippage: k is exactly 1.0, which leaves nothing.
    ``portfolio._simulate`` refuses it (TESTING.md #39), and so does the copy (#94)."""
    gas = Costs(pool_fee_bps=0.0, slippage_bps=((1.0, 0.0),), gas_usd_per_trade=5000.0)
    assert gas.rate(5000.0) == 0.0 and gas.gas_fraction(10_000.0) == 0.5
    panel = random_panel(30, 6)
    message = r"costs of the fill on .* are 100\.0% of a portfolio worth 1e\+04 USD"
    with pytest.raises(ValueError, match=message):
        pf._simulate(panel, gas, lambda t, w: (0.5, 0.3) if t == 0 else None)
    with pytest.raises(ValueError, match=message):
        DL.simulate(panel, gas, lambda t, w, v: (0.5, 0.3) if t == 0 else None)
    # one ulp less gas is paid: both engines fill it, bit for bit
    less = replace(gas, gas_usd_per_trade=float(np.nextafter(5000.0, 0.0)))
    same(
        DL.simulate(panel, less, lambda t, w, v: (0.5, 0.3) if t == 0 else None),
        pf._simulate(panel, less, lambda t, w: (0.5, 0.3) if t == 0 else None),
    )


def test_a_target_order_the_wallet_cannot_pay_raises_as_simulate_does():
    panel = panel_on([100.0] * 4, [50.0] * 4)
    costs = replace(HEAVY, gas_usd_per_trade=3000.0, capital_usd=5000.0)
    with pytest.raises(ValueError, match=r"costs of the fill on 2020-01-07 00:00:00\+00:00 are 120\.\d% of a portfolio"):
        DL.simulate(panel, costs, lambda t, w, v: (0.5, 0.5) if t == 0 else None)
    wallet = DL.Wallet([[100.0, 100.0]] * 2, [[100.0, 100.0]] * 2, costs)
    with pytest.raises(ValueError, match="costs of the fill on 1 are"):
        wallet.advance((0.5, 0.5))


# ------------------------------------------------------------------------------------------------ accounting


@given(
    seed=st.integers(0, 2**32 - 1),
    n=st.integers(3, 150),
    gaps=st.sampled_from([(0.0, 0.0), (0.02, 0.04), (0.08, 0.08)]),
    costs=st.sampled_from([ZERO, COSTS, COSTS_2X]),
    share=st.sampled_from([0.01, 0.3, 1.0]),
)
@example(seed=11, n=80, gaps=(0.08, 0.08), costs=COSTS, share=1.0)
def test_mixed_runs_equal_an_independent_book_and_dollar_orders_never_sell(seed, n, gaps, costs, share):
    panel = random_panel(n, seed, (0.06, 0.07), gaps)
    orders = mixed_orders(n, seed, share)
    res = DL.simulate(panel, costs, decider(orders, costs))
    want = book(panel, orders, costs)
    for col in ("ret", "turnover", "cost", "w_BTC", "w_ETH"):
        np.testing.assert_allclose(res[col].to_numpy(), want[col], rtol=0, atol=1e-12, err_msg=col)
    v = P.wallet_values(res["ret"].to_numpy(), costs.capital_usd)
    np.testing.assert_allclose((1.0 - res["position"].to_numpy()) * v, want["cash"], rtol=1e-11, atol=1e-9)
    fills = res.attrs["fills"]
    kinds = dict(zip((res.attrs["orders"] + 1).tolist(), res.attrs["order_kinds"].tolist(), strict=True))
    dollar_rows = [b for b in fills["bar"].tolist() if kinds[b] == "dollar"]
    assert set(fills.loc[fills["bar"].isin(dollar_rows), "side"]) <= {"buy"}
    assert res.attrs["n_trades"] == len(want["fill_open"])
    np.testing.assert_allclose(res.attrs["trade_returns"], want["trade_returns"], rtol=0, atol=1e-12)
    validate_result(res, panel)
    DL.check_book(res, panel, costs)
    DL.check_dollars(res, panel, costs)


# ------------------------------------------------------------------------------------------------ the checks fire


def _checked_run():
    panel = random_panel(40, 21, (0.06, 0.06), (0.03, 0.03))
    orders = mixed_orders(40, 21, 1.0)
    res = DL.simulate(panel, COSTS, decider(orders, COSTS))
    assert "dollar" in res.attrs["order_kinds"].tolist() and "target" in res.attrs["order_kinds"].tolist()
    return panel, res


def _broken(res, **attrs):
    out = res.copy()
    out.attrs = {**res.attrs, **attrs}
    return out


def test_check_dollars_and_check_book_fire_on_a_broken_result():
    panel, res = _checked_run()
    DL.check_dollars(res, panel, COSTS)
    DL.check_book(res, panel, COSTS)
    fills = res.attrs["fills"]
    kinds = dict(zip((res.attrs["orders"] + 1).tolist(), res.attrs["order_kinds"].tolist(), strict=True))
    i = next(k for k, b in enumerate(fills["bar"].tolist()) if kinds[b] == "dollar")

    def with_fill(col, value):
        f = fills.copy()
        f.loc[f.index[i], col] = value
        return _broken(res, fills=f)

    cases_ = [
        (with_fill("side", "sell"), "sells"),
        (with_fill("units", -fills["units"].iloc[i]), "sells"),
        (with_fill("usd", fills["usd"].iloc[i] * (1.0 + 1e-15)), "USD or cost is not the order's"),
        (with_fill("cost", fills["cost"].iloc[i] + 1e-9), "USD or cost is not the order's"),
        (with_fill("units", fills["units"].iloc[i] * (1.0 + 1e-11)), "units are not"),
        (_broken(res, fills=fills.drop(fills.index[i])), "legs are not the legs it asked for"),
        (_broken(res, order_kinds=res.attrs["order_kinds"][:-1]), "order_kinds and orders differ"),
    ]
    for broken, message in cases_:
        with pytest.raises(DL.ConsistencyError, match=message):
            DL.check_dollars(broken, panel, COSTS)
    row = fills["bar"].iloc[i]
    w = res.copy()
    w.attrs = res.attrs
    w.loc[w.index[row], "w_BTC"] += 1e-8
    with pytest.raises(DL.ConsistencyError, match="units moved by other than"):
        DL.check_dollars(w, panel, COSTS)
    p = res.copy()
    p.attrs = res.attrs
    p.loc[p.index[row], "position"] -= 1e-8
    with pytest.raises(DL.ConsistencyError, match="the USDC fell by"):
        DL.check_dollars(p, panel, COSTS)
    # a one-legged dollar order (BTC only): the coin it did not buy must not move (#94)
    one_panel = random_panel(20, 4, (0.05, 0.05), (0.02, 0.02))

    def one_leg(t, w, v):
        return (0.2, 0.2) if t == 0 else (DL.Dollars(usd=(800.0, 0.0), targets=(0.0, 0.0)) if t == 3 else None)

    one = DL.simulate(one_panel, COSTS, one_leg)
    assert one.attrs["fills"].query("bar == 4")["asset"].tolist() == ["BTC"]
    DL.check_dollars(one, one_panel, COSTS)
    moved = one.copy()
    moved.attrs = one.attrs
    moved.loc[moved.index[4], "w_ETH"] += 1e-8
    with pytest.raises(DL.ConsistencyError, match="row 4: the ETH units moved by other than"):
        DL.check_dollars(moved, one_panel, COSTS)
    with pytest.raises(ValueError, match="costs must be a Costs instance"):
        DL.check_dollars(res, panel, None)
    with pytest.raises(ValueError, match="costs must be a Costs instance"):
        DL.check_book(res, panel, None)
    # the book
    target_i = next(k for k, b in enumerate(fills["bar"].tolist()) if kinds[b] == "target")
    for k, message in ((i, "differs from the book's"), (target_i, "differs from the book's")):
        f = fills.copy()
        f.loc[f.index[k], "usd"] *= 1.0 + 1e-9
        with pytest.raises(DL.ConsistencyError, match=message):
            DL.check_book(_broken(res, fills=f), panel, COSTS)
    usd = res.attrs["order_usd"].copy()
    usd[res.attrs["order_kinds"] == "dollar"] *= 1.0 + 1e-9
    with pytest.raises(DL.ConsistencyError, match="differs from the book's"):
        DL.check_book(_broken(res, order_usd=usd), panel, COSTS)
    r = res.copy()
    r.attrs = res.attrs
    r.loc[r.index[5], "ret"] += 1e-9
    with pytest.raises(DL.ConsistencyError, match="return or value on row"):
        DL.check_book(r, panel, COSTS)
    w2 = res.copy()
    w2.attrs = res.attrs
    w2.loc[w2.index[5], "w_ETH"] += 1e-9
    with pytest.raises(DL.ConsistencyError, match="the weights on row 5"):
        DL.check_book(w2, panel, COSTS)
    t2 = res.copy()
    t2.attrs = res.attrs
    quiet = next(t for t in range(1, len(t2)) if t2["turnover"].iloc[t] == 0.0)
    t2.loc[t2.index[quiet], "turnover"] = 0.1
    with pytest.raises(DL.ConsistencyError, match="a fill row follows no order"):
        DL.check_book(t2, panel, COSTS)


def test_a_dollar_order_filled_on_the_last_row_is_checked_like_any_other():
    """A dollar order decided at close n-2 fills on the last row; every part of check_dollars covers it (#94)."""
    panel = random_panel(8, 9, (0.05, 0.05), (0.03, 0.03))
    last = len(panel) - 1

    def decide(t, w, v):
        return DL.Dollars(usd=(600.0, 400.0), targets=(0.12, 0.08)) if t == last - 1 else None

    res = DL.simulate(panel, COSTS, decide)
    assert res.attrs["fills"]["bar"].tolist() == [last, last]
    DL.check_dollars(res, panel, COSTS)
    for col, delta, message in (
        ("position", -1e-8, "the USDC fell by"),
        ("w_BTC", 1e-8, "the BTC units moved by other than"),
        ("w_ETH", -1e-8, "the ETH units moved by other than"),
    ):
        broken = res.copy()
        broken.attrs = res.attrs
        broken.loc[broken.index[last], col] += delta
        with pytest.raises(DL.ConsistencyError, match=f"row {last}: {message}"):
            DL.check_dollars(broken, panel, COSTS)
    fills = res.attrs["fills"].copy()
    fills.loc[fills.index[0], "units"] *= 1.0 + 1e-11
    with pytest.raises(DL.ConsistencyError, match=f"row {last}: the BTC leg's units are not"):
        DL.check_dollars(_broken(res, fills=fills), panel, COSTS)


def test_the_overlay_leaves_a_line_crossed_at_the_last_close_unfilled_as_protect_does():
    n = 30
    btc = [100.0, 100.0] + [120.0] * 27 + [90.0]
    panel = panel_on(btc, btc)
    res, ref = _overlay_pair(panel, tool(), brake("A", 0.10, "wait30"), 0.5, ZERO)
    assert res.attrs["stops"].tolist() == [] and res.attrs["unfilled"].tolist() == [n - 1]
    same(res, ref)
    assert res.attrs["passes"] == ref.attrs["passes"] == 1
