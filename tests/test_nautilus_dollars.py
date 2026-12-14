"""Dollar orders on the multi-asset NautilusTrader runner (``lab/runner/nautilus_dollars.py``).

- **parity** with ``lab/runner/dollars.py`` (``simulate``) to ``nautilus.TOL``: dollar-only, target-only and mixed
  runs on drawn panels at zero, the test model's, the measured and doubled costs; a target-only run is
  ``nautilus_portfolio.simulate``'s bit for bit;
- **parity of buy-the-dip-steady's runs** (``dipsteady.run_dip``, ``run_twin`` for dca and lump, ``run_hold``) and of
  ``dipbuy.dip_buy`` on the reference's decision code: every order (close, kind, reason, legs within TOL), every
  return and weight, the buys table, the ladders' events, ``after_buy`` and F (``max_drawdown``) within 1e-6;
- **tamper-the-future** (every field from the cut on, the fill open of bar cut kept, TESTING.md #96) and
  **touch-the-present** on Nautilus runs;
- **accounting**: the result read off the balances equals a book of the units and commissions Nautilus booked, and
  ``dollars.check_book`` replays it in floats to TOL; a dollar order never sells and the USDC falls by its USD to
  fixed-point precision; ``dollars.check_dollars`` and ``dipsteady.check_run`` hold on Nautilus results;
- the documented differences (TESTING.md #104) by hand: units rounded down to 1e-12; a leg below one unit step is
  not sent and pays nothing; the step decides on the engine's state;
- refusals with pinned messages (the reference's), a brake refused, the modules get their engine and steps back,
  engine problems stop the run, determinism, and a 2-worker pickled run.

Synthetic data and hand-built paths only; no catalog bar is read.
"""

from __future__ import annotations

import math
import multiprocessing
import pickle
import threading
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from decimal import ROUND_DOWN, Decimal

import numpy as np
import pandas as pd
import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from test_dipsteady import LIM, SMALL, _anchors, _busy, orders, sp, touch
from test_dollars import GAS_ONLY, panel_on
from test_portfolio import random_panel, tamper_from

from lab.runner import dipbuy as DB
from lab.runner import dipsteady as DS
from lab.runner import dollars as DL
from lab.runner import nautilus_dollars as ND
from lab.runner import nautilus_portfolio as npf
from lab.runner import portfolio as pf
from lab.runner import protect as P
from lab.runner.interface import validate_result
from lab.runner.reference import Costs
from lab.validation.montecarlo import max_drawdown

TOL = ND.TOL
D = 5000.0
COSTS = Costs.from_yaml(capital_usd=D)
COSTS_2X = COSTS.stressed(2.0)
ZERO = replace(Costs.zero(), capital_usd=D)
TEST_MODEL = replace(Costs(), capital_usd=D)  # the fixed test cost model (#85)
HEAVY = Costs(pool_fee_bps=30.0, aggregator_fee_bps=10.0, gas_usd_per_trade=2.0, capital_usd=D)
MODELS = (ZERO, TEST_MODEL, COSTS, COSTS_2X, HEAVY)
COLUMNS = ["ret", "position", "turnover", "cost", "w_BTC", "w_ETH"]
F_TOL = 1e-6  # F (the run's max drawdown) between the engines, as a fraction of the wallet


# ------------------------------------------------------------------------------------------------ helpers


def schedule(n: int, seed: int, share: float, kinds=("target", "dollar")) -> dict:
    """A seeded schedule of target and dollar orders (dollar legs fractions of the USDC at the close, decided on the
    engine's own state by :func:`decider`)."""
    rng = np.random.default_rng(seed)
    out = {}
    for t in range(n - 1):
        u = rng.random()
        if u < 0.15 and "target" in kinds:
            w = rng.dirichlet((1.0, 1.0, 1.0))
            out[t] = ("target", (float(w[0]), float(w[1])))
        elif u < 0.45 and "dollar" in kinds:
            out[t] = ("dollar", (float(rng.random()) * share / 2.0, float(rng.random()) * share / 2.0))
    return out


LEG_FLOOR = 1e-6  # of the wallet: far above MIN_LEG (1e-9) and the 1e-12 the rule's cash can be off (#117)


def decider(plan: dict, costs: Costs, arity: int = 3):
    """A decide function for either engine: a target order as planned; a dollar order's legs fractions of the USDC at
    the close (a leg the cost model would not send dropped, and a leg of round-off size, at most ``MIN_LEG`` of the
    wallet: below one 1e-12-unit step Nautilus cannot send it, the documented difference tested by hand in
    ``test_a_leg_below_one_unit_step_is_not_sent_and_the_books_differ_by_that_leg_alone``, #104 (b)). The legs add up
    to at most 0.95 of the USDC the weights show: the rule sees the weights to 12 decimals, so the cash it reads can be
    off the balance by 1e-12 of the wallet (#104 (b)). A leg of at most ``LEG_FLOOR`` (1e-6) of the wallet is dropped,
    not one of at most ``MIN_LEG``: the leg is read from that cash, so a leg within 1e-12 of the wallet of the floor is
    sent on one engine and not the other, and the fills (and the trade returns they split) then differ. At 1e-9 such
    legs are common (zero costs, 0.95 of the USDC spent at every order, #117); at 1e-6 they need a leg within 1e-6 of
    itself of the floor."""

    def decide(t, w, v=None):
        order = plan.get(t)
        if order is None:
            return None
        kind, vec = order
        if kind == "target":
            return vec
        cash = (1.0 - (w[0] + w[1])) * v
        usd = tuple(x * cash if DL.sends(x * cash, costs) and x * cash > LEG_FLOOR * v else 0.0 for x in vec)
        return DL.Dollars(usd=usd, targets=(w[0], w[1]))

    return decide if arity == 3 else (lambda t, w: decide(t, w))


def values_of(res: pd.DataFrame, capital: float) -> np.ndarray:
    return P.wallet_values(res["ret"].to_numpy(dtype=float), capital)


def slack_of(nt: pd.DataFrame, panel: pd.DataFrame | None, capital: float) -> np.ndarray:
    """Per row, what documented difference (1) may add to TOL: ``ND.unit_step_bound`` on drawn panels (whose BTC can
    climb to 9e5, where one 1e-12-unit step is 1.8e-9 of a 500 USD wallet, #105), nothing on the hand-built ones."""
    if panel is None:
        return np.zeros(len(nt))
    return ND.unit_step_bound(nt, panel, capital)


def close_rows(a, b, tol: np.ndarray, what: str) -> None:
    """``|a - b| <= tol`` row by row (``tol`` one number per row of ``a``)."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    tol = np.asarray(tol, dtype=float).reshape((-1,) + (1,) * (a.ndim - 1))
    gap = np.abs(a - b) - tol
    assert not (gap > 0.0).any(), f"{what}: off by {np.max(gap):.3e} more than allowed"


def assert_simulate_parity(ref: pd.DataFrame, nt: pd.DataFrame, capital: float, panel=None) -> None:
    """Same orders, kinds, fills and legs; every column, leg (as a share of the wallet), order USD and trade return
    within TOL, plus the unit-step bound of documented difference (1) when ``panel`` is given."""
    slack = slack_of(nt, panel, capital)
    assert nt.attrs["orders"].tolist() == ref.attrs["orders"].tolist()
    assert list(nt.attrs["order_kinds"]) == list(ref.attrs["order_kinds"])
    assert nt.attrs["n_trades"] == ref.attrs["n_trades"]
    assert nt.attrs["snapshot_id"] == ref.attrs["snapshot_id"]
    close_rows(nt[COLUMNS].to_numpy(), ref[COLUMNS].to_numpy(), TOL + slack, "columns")
    np.testing.assert_allclose(
        nt.attrs["trade_returns"], ref.attrs["trade_returns"], rtol=0, atol=TOL * len(ref) + slack.max()
    )
    v = values_of(ref, capital)
    at = ref.attrs["orders"]
    scale = v[at][:, None] if len(at) else np.ones((0, 1))
    a_usd, b_usd = nt.attrs["order_usd"], ref.attrs["order_usd"]
    assert (np.isnan(a_usd) == np.isnan(b_usd)).all()
    close_rows(np.nan_to_num(a_usd) / scale, np.nan_to_num(b_usd) / scale, TOL + slack[at], "order USD")
    close_rows(nt.attrs["order_targets"], ref.attrs["order_targets"], TOL + slack[at], "order targets")
    a, b = nt.attrs["fills"], ref.attrs["fills"]
    assert list(a["bar"]) == list(b["bar"]) and list(a["asset"]) == list(b["asset"])
    assert list(a["side"]) == list(b["side"])
    np.testing.assert_array_equal(a["price"].to_numpy(), b["price"].to_numpy())
    bars = b["bar"].to_numpy(dtype=np.int64)
    wallet = v[bars - 1] if len(b) else np.ones(0)
    for col in ("usd", "cost"):
        close_rows(a[col].to_numpy() / wallet, b[col].to_numpy() / wallet, TOL + slack[bars], col)
    for col in ("weight_before", "weight_after"):
        close_rows(a[col].to_numpy(), b[col].to_numpy(), TOL + slack[bars], col)


def nrun(panel, p, costs, signal=None) -> pd.DataFrame:
    sig = DB.dip_signal(panel, p["f"]) if signal is None and p["kind"] == "dip" else signal
    return ND.run(DS.dip_steady, p, panel, costs, sig)


def rrun(panel, p, costs, signal=None) -> pd.DataFrame:
    sig = DB.dip_signal(panel, p["f"]) if signal is None and p["kind"] == "dip" else signal
    return DS.dip_steady(p, panel, costs, sig)


def assert_run_parity(ref: pd.DataFrame, nt: pd.DataFrame, capital: float, panel=None) -> None:
    """A ladder run on both engines: the same orders, reasons and events; every column, leg, buys row, value and
    ``after_buy`` share within TOL (USD as a share of the wallet), plus the unit-step bound when ``panel`` is given;
    F within :data:`F_TOL`."""
    assert_simulate_parity(ref, nt, capital, panel)
    slack = slack_of(nt, panel, capital)
    assert [str(r) for r in nt.attrs["reasons"]] == [str(r) for r in ref.attrs["reasons"]]
    x, y = nt.attrs["book_values"], ref.attrs["book_values"]
    close_rows(x / y, np.ones_like(y), TOL + slack, "book values")
    if ref.attrs["kind"] == "dip":
        assert DB.events_hash(nt) == DB.events_hash(ref)
    a, b = nt.attrs["buys"], ref.attrs["buys"]
    exact = [
        c for c in b.columns if not pd.api.types.is_float_dtype(b[c]) or c in ("close", "ladder", "lines")
    ]
    assert a[exact].to_dict("records") == b[exact].to_dict("records")
    rows = b["close"].to_numpy(dtype=np.int64)
    scale = ref.attrs["book_values"][rows] if len(b) else np.ones(0)
    for col in sorted(set(b.columns) - set(exact)):
        close_rows(a[col].to_numpy() / scale, b[col].to_numpy() / scale, TOL + slack[rows], f"buys {col}")
    if "after_buy" in ref.attrs:
        x, y = nt.attrs["after_buy"], ref.attrs["after_buy"]
        assert x[:, 0].tolist() == y[:, 0].tolist()
        close_rows(x[:, 1], y[:, 1], TOL + slack[x[:, 0].astype(np.int64)], "after_buy")
    f_nt, f_ref = max_drawdown(nt["ret"].to_numpy()), max_drawdown(ref["ret"].to_numpy())
    assert abs(f_nt - f_ref) <= F_TOL


def cash_of(res: pd.DataFrame, capital: float) -> np.ndarray:
    return (1.0 - res["position"].to_numpy(dtype=float)) * values_of(res, capital)


def assert_dollar_orders_only_buy(res: pd.DataFrame, panel: pd.DataFrame, capital: float) -> None:
    """Every dollar fill is buys only, the coins' units never fall on its row, and the USDC falls by the legs' USD to
    fixed-point precision (one unit step at the open a leg, the float reading of the cash)."""
    fills = res.attrs["fills"]
    kinds = dict(zip((res.attrs["orders"] + 1).tolist(), res.attrs["order_kinds"].tolist(), strict=True))
    cash = cash_of(res, capital)
    v = values_of(res, capital)
    w = res[["w_BTC", "w_ETH"]].to_numpy()
    c = np.stack([panel[(a, "close")].to_numpy() for a in DL.ASSETS], axis=1)
    units = w * v[:, None] / c
    for row in sorted(set(fills["bar"].tolist())):
        if kinds[row] != "dollar":
            continue
        mine = fills[fills["bar"] == row]
        assert (mine["side"] == "buy").all() and (mine["units"] > 0).all()
        assert (units[row] >= units[row - 1] - 1e-15 * np.abs(units[row - 1])).all()
        bound = sum(1e-12 * (p + 2.0) for p in mine["price"]) + 1e-14 * v[row - 1]
        assert abs(cash[row - 1] - cash[row] - mine["usd"].sum()) <= bound


def booked_book(res: pd.DataFrame, panel: pd.DataFrame, capital: float) -> None:
    """The result from the units and commissions Nautilus booked (``fills_usd``, aligned with the fill log; buys and
    sells from its ``side``): every return and weight to 1e-12. For runs with no re-cut (a free order the log does
    not list: ``nautilus_portfolio``'s)."""
    log, booked = res.attrs["fills"], res.attrs["fills_usd"]
    assert len(log) == len(booked)
    units = {a: 0.0 for a in DL.ASSETS}
    cash, before = capital, capital
    by_bar = {}
    for (bar, asset, side), (notional, commission, qty) in zip(
        log[["bar", "asset", "side"]].itertuples(index=False),
        booked[["notional_usd", "commission_usd", "units"]].itertuples(index=False),
        strict=True,
    ):
        by_bar.setdefault(int(bar), []).append((asset, side, notional, commission, qty))
    c = {a: panel[(a, "close")].to_numpy() for a in DL.ASSETS}
    for t in range(1, len(panel)):
        for asset, side, notional, commission, qty in by_bar.get(t, []):
            sign = 1.0 if side == "buy" else -1.0
            units[asset] += sign * qty
            cash -= sign * notional + commission
        value = cash + sum(units[a] * c[a][t] for a in DL.ASSETS)
        assert abs(value / before - 1.0 - res["ret"].iloc[t]) <= 1e-12
        for a in DL.ASSETS:
            assert abs(units[a] * c[a][t] / value - res[f"w_{a}"].iloc[t]) <= 1e-12
        before = value


@st.composite
def panels(draw, low: int = 20, high: int = 150) -> pd.DataFrame:
    """Moving prices only: on flat prices the reference trades round-off target legs this runner does not send
    (``nautilus_portfolio``'s documented difference, #87 (b))."""
    n = draw(st.integers(low, high))
    seed = draw(st.integers(0, 2**32 - 1))
    vols = tuple(draw(st.sampled_from([0.01, 0.04, 0.1])) for _ in DL.ASSETS)
    gaps = tuple(draw(st.sampled_from([0.0, 0.005, 0.03])) for _ in DL.ASSETS)
    return random_panel(n, seed, vols, gaps)


# ------------------------------------------------------------------------------------------------ simulate parity


@given(panel=panels(), seed=st.integers(0, 2**16), costs=st.sampled_from(MODELS))
def test_target_orders_only_are_nautilus_portfolio_s_run_bit_for_bit_and_the_reference_s_to_tol(
    panel, seed, costs
):
    plan = schedule(len(panel), seed, 1.0, kinds=("target",))
    nt = ND.simulate(panel, costs, decider(plan, costs))
    other = npf.simulate(panel, costs, decider(plan, costs, arity=2))
    for col in COLUMNS:
        assert np.array_equal(nt[col].to_numpy(), other[col].to_numpy()), col
    assert nt.attrs["orders"].tolist() == other.attrs["orders"].tolist()
    assert nt.attrs["trade_returns"].tobytes() == other.attrs["trade_returns"].tobytes()
    pd.testing.assert_frame_equal(nt.attrs["fills"], other.attrs["fills"])
    pd.testing.assert_frame_equal(nt.attrs["fills_usd"].drop(columns="units"), other.attrs["fills_usd"])
    assert set(nt.attrs["order_kinds"]) <= {"target"} and np.isnan(nt.attrs["order_usd"]).all()
    assert len(nt.attrs["after_swaps"]) == 0
    assert_simulate_parity(DL.simulate(panel, costs, decider(plan, costs)), nt, costs.capital_usd)


@given(
    panel=panels(),
    seed=st.integers(0, 2**16),
    costs=st.sampled_from(MODELS),
    share=st.sampled_from([0.2, 0.6, 0.95]),
    kinds=st.sampled_from([("dollar",), ("target", "dollar")]),
)
@example(
    panel=random_panel(120, 3, (0.04, 0.05), (0.03, 0.0)),
    seed=1,
    costs=COSTS,
    share=0.95,
    kinds=("target", "dollar"),
)
@example(  # #117: with legs dropped only at MIN_LEG, a leg near 1e-9 of the wallet filled on one engine alone
    panel=random_panel(120, 5, (0.1, 0.1), (0.0, 0.0)),
    seed=1,
    costs=ZERO,
    share=0.95,
    kinds=("dollar",),
)
def test_dollar_and_mixed_orders_equal_dollars_simulate_and_the_books(panel, seed, costs, share, kinds):
    plan = schedule(len(panel), seed, share, kinds=kinds)
    ref = DL.simulate(panel, costs, decider(plan, costs))
    nt = ND.simulate(panel, costs, decider(plan, costs))
    assert_simulate_parity(ref, nt, costs.capital_usd, panel)
    validate_result(nt, panel)
    DL.check_dollars(nt, panel, costs)
    DL.check_book(nt, panel, costs, tol=TOL + slack_of(nt, panel, costs.capital_usd).max())
    assert_dollar_orders_only_buy(nt, panel, costs.capital_usd)
    if kinds == ("dollar",):
        booked_book(nt, panel, costs.capital_usd)
    # after_swaps: every dollar fill's crypto share right after its swaps, from the book at that open
    dollar_rows = [
        t + 1 for t, k in zip(nt.attrs["orders"], nt.attrs["order_kinds"], strict=True) if k == "dollar"
    ]
    filled = set(nt.attrs["fills"]["bar"].tolist())
    assert nt.attrs["after_swaps"][:, 0].tolist() == [t for t in dollar_rows if t in filled]
    v = values_of(nt, costs.capital_usd)
    for t, share_after in nt.attrs["after_swaps"].tolist():
        t = int(t)
        crypto = sum(
            nt[f"w_{a}"].iloc[t] * v[t] / panel[(a, "close")].iloc[t] * panel[(a, "open")].iloc[t]
            for a in DL.ASSETS
        )
        cash = (1.0 - nt["position"].iloc[t]) * v[t]
        assert share_after == pytest.approx(crypto / (crypto + cash), rel=1e-12, abs=1e-14)


def test_a_dollar_order_by_hand_on_a_gap():
    """``test_dollars``' hand case on Nautilus: 5,000 USD; close 0 a target order of 30% BTC; close 1 a dollar order
    of 600 USD of BTC and 200 USD of ETH, filled at row 2's opens (BTC gaps to 120, ETH 50). Each leg buys
    (usd - fee) / open units rounded down to 1e-12, pays the cost model's fee as its commission, and the USDC falls
    by 800 USD to fixed-point precision; the BTC held is never sold."""
    panel = panel_on([100.0, 100.0, 110.0, 110.0], [50.0] * 4, btc_open=[100.0, 100.0, 120.0, 110.0])
    usd = (600.0, 200.0)

    def decide(t, w, v):
        if t == 0:
            return (0.3, 0.0)
        return DL.Dollars(usd=usd, targets=(w[0] + 0.12, w[1] + 0.04)) if t == 1 else None

    ref, nt = DL.simulate(panel, COSTS, decide), ND.simulate(panel, COSTS, decide)
    assert_simulate_parity(ref, nt, D)
    fee = [DL.leg_cost(u, COSTS) for u in usd]
    booked = nt.attrs["fills_usd"].iloc[1:]
    want = [
        ((Decimal(repr(usd[a])) - Decimal(repr(fee[a])).quantize(Decimal("1e-12"))) / Decimal(p)).quantize(
            Decimal("1e-12"), rounding=ROUND_DOWN
        )
        for a, p in ((0, "120"), (1, "50"))
    ]
    assert booked["units"].tolist() == [float(x) for x in want]
    assert booked["commission_usd"].tolist() == pytest.approx(fee, abs=1e-12)
    assert booked["notional_usd"].tolist() == pytest.approx([usd[0] - fee[0], usd[1] - fee[1]], abs=2e-10)
    mine = nt.attrs["fills"][nt.attrs["fills"]["bar"] == 2]
    assert mine["side"].tolist() == ["buy", "buy"] and mine["usd"].tolist() == list(usd)
    assert mine["cost"].tolist() == fee  # the cost model's leg cost, as dollars' log writes it
    cash = cash_of(nt, D)
    assert abs(cash[1] - cash[2] - 800.0) <= 1e-12 * (120.0 + 50.0 + 4.0) + 1e-14 * D
    assert nt["w_BTC"].iloc[2] > nt["w_BTC"].iloc[1]  # the BTC held is kept, the new units added
    validate_result(nt, panel)
    DL.check_dollars(nt, panel, COSTS)
    DL.check_book(nt, panel, COSTS, tol=TOL)
    assert_dollar_orders_only_buy(nt, panel, D)


def test_the_whole_usdc_can_be_spent_and_never_overdraws():
    """At zero cost a dollar order of the whole 5,000 USD (4,000 of BTC, 1,000 of ETH): the second buy is capped at
    what the cash left can pay in fixed point (``nautilus._affordable``), so the cash ends at most one step above 0."""
    panel = panel_on([100.0] * 4, [50.0] * 4)

    def decide(t, w, v):
        return DL.Dollars(usd=(4000.0, 1000.0), targets=(0.0, 0.0)) if t == 0 else None

    nt = ND.simulate(panel, ZERO, decide)
    assert_simulate_parity(DL.simulate(panel, ZERO, decide), nt, D)
    assert 0.0 <= cash_of(nt, D)[-1] <= 1e-10
    assert nt["position"].iloc[-1] == pytest.approx(1.0, abs=1e-13)
    assert nt.attrs["fills_usd"]["units"].tolist() == [40.0, 19.999999999999]


def test_a_dollar_order_of_nothing_is_an_order_with_no_fill_and_a_run_with_no_order_has_no_fill():
    panel = panel_on([100.0, 101.0, 102.0], [50.0, 51.0, 52.0])
    nt = ND.simulate(
        panel, COSTS, lambda t, w, v: DL.Dollars(usd=(0.0, 0.0), targets=(0.0, 0.0)) if t == 0 else None
    )
    assert nt.attrs["orders"].tolist() == [0] and nt.attrs["n_trades"] == 0 and nt["turnover"].sum() == 0.0
    assert len(nt.attrs["fills"]) == 0 and len(nt.attrs["fills_usd"]) == 0 and (nt["ret"] == 0.0).all()
    assert nt.attrs["order_usd"].tolist() == [[0.0, 0.0]] and nt.attrs["order_kinds"].tolist() == ["dollar"]
    idle = ND.simulate(panel, COSTS, lambda t, w, v: None)
    assert idle.attrs["orders"].tolist() == [] and idle.attrs["order_usd"].shape == (0, 2)
    assert len(idle.attrs["trade_returns"]) == 0 and idle.attrs["after_swaps"].shape == (0, 2)


def test_a_decision_at_the_last_close_is_never_listed_or_checked():
    panel = panel_on([100.0, 101.0, 102.0], [50.0, 51.0, 52.0])
    bad = DL.Dollars(usd=(1e9, 0.0), targets=(0.0, 0.0))  # spends more than the wallet: refused anywhere else
    nt = ND.simulate(panel, COSTS, lambda t, w, v: bad if t == 2 else None)
    assert nt.attrs["orders"].tolist() == [] and nt.attrs["n_trades"] == 0


def test_dollar_orders_are_refused_with_the_reference_s_messages():
    panel = panel_on([100.0] * 4, [50.0] * 4)
    cases = [
        ((-1.0, 0.0), "usd must be 2 finite floats >= 0"),
        ((math.nan, 0.0), "usd must be 2 finite floats >= 0"),
        ((10, 0.0), "usd must be 2 finite floats >= 0"),
        ((10.0,), "usd must be 2 finite floats >= 0"),
        ((4000.0, 1000.5), "spends more than the USDC at close 0 .5000.0."),
        ((0.25, 0.0), "costs 0.25 USD, its whole size or more: the step must not send it"),
    ]
    for usd, message in cases:

        def decide(t, w, v, usd=usd):
            return DL.Dollars(usd=usd, targets=(0.0, 0.0)) if t == 0 else None

        costs = replace(GAS_ONLY, capital_usd=D) if usd == (0.25, 0.0) else COSTS
        with pytest.raises(ValueError, match=message) as ours:
            ND.simulate(panel, costs, decide)
        with pytest.raises(ValueError) as theirs:
            DL.simulate(panel, costs, decide)
        assert str(ours.value) == str(theirs.value)


def test_a_leg_whose_cost_is_exactly_its_size_is_refused_and_one_ulp_more_is_sent_with_no_coin():
    """GAS_ONLY (0.25 USD of gas, no fee): a leg of 0.25 USD is refused (above); one ulp more is sent by both
    engines. Its units, (usd - cost) / 100 = 5.6e-19, are below one 1e-12-unit step, so Nautilus cannot buy them:
    the documented difference, the leg is not sent and pays nothing (the reference pays 0.25 USD of gas)."""
    costs = replace(GAS_ONLY, capital_usd=D)
    up = float(np.nextafter(0.25, 1.0))
    panel = panel_on([100.0] * 4, [50.0] * 4)

    def decide(t, w, v):
        return DL.Dollars(usd=(up, 0.0), targets=(0.0, 0.0)) if t == 0 else None

    ref, nt = DL.simulate(panel, costs, decide), ND.simulate(panel, costs, decide)
    assert ref.attrs["n_trades"] == 1 and ref.attrs["fills"]["cost"].tolist() == [0.25]
    assert nt.attrs["orders"].tolist() == [0] and nt.attrs["n_trades"] == 0 and len(nt.attrs["fills"]) == 0
    assert values_of(nt, D)[-1] == D
    assert values_of(ref, D)[-1] == pytest.approx(D - 0.25, abs=1e-12)


def test_a_leg_below_one_unit_step_is_not_sent_and_the_books_differ_by_that_leg_alone():
    """The documented difference by hand. BTC at 100,000, gas 0.25 USD and no fee: a BTC leg of 0.25 + 5e-8 USD buys
    (usd - 0.25) / 1e5 = 5e-13 BTC in the reference, which rounds down to 0 at 12 decimals, so Nautilus does not send
    it; the ETH leg of the same order is sent. The books then differ by exactly that leg: Nautilus keeps its
    0.25 + 5e-8 USD in USDC, the reference holds the 5e-13 BTC it bought, worth 5.1e-8 USD at the last close of
    102,000, so the gap is 0.25 - 1e-9, to the float precision of a 5,000 USD wallet. At zero cost a leg of 5e-8 USD
    (5e-13 BTC) is not sent either, and the gap is 5e-8 - 5.1e-8 = -1e-9."""
    panel = panel_on([1e5, 1e5, 1.01e5, 1.02e5], [50.0, 50.0, 51.0, 52.0])
    tiny = 0.25 + 5e-8
    for costs, legs, gap in (
        (replace(GAS_ONLY, capital_usd=D), (tiny, 100.0), tiny - 5e-13 * 1.02e5),
        (ZERO, (5e-8, 100.0), 5e-8 - 5e-13 * 1.02e5),
    ):

        def decide(t, w, v, legs=legs):
            return DL.Dollars(usd=legs, targets=(0.0, 0.02)) if t == 0 else None

        ref, nt = DL.simulate(panel, costs, decide), ND.simulate(panel, costs, decide)
        assert ref.attrs["fills"]["asset"].tolist() == ["BTC", "ETH"]
        assert nt.attrs["fills"]["asset"].tolist() == ["ETH"] and nt.attrs["n_trades"] == 1
        assert nt["w_BTC"].iloc[-1] == 0.0 < ref["w_BTC"].iloc[-1] < 1e-10  # 5e-13 BTC: 5e-8 USD of 5,000
        v_nt, v_ref = values_of(nt, D), values_of(ref, D)
        assert ref.attrs["fills"]["units"].iloc[0] == pytest.approx(5e-13, rel=1e-6)
        assert abs((v_nt[-1] - v_ref[-1]) - gap) <= 1e-11  # ten ulps of a 5,000 USD wallet value
        # the ETH held is the same: its USD agrees to TOL of the wallet (its weight differs by the gap's share)
        np.testing.assert_allclose(nt["w_ETH"] * v_nt, ref["w_ETH"] * v_ref, rtol=0, atol=TOL * D)


def test_the_rule_sees_the_engine_s_weights_to_twelve_decimals():
    """Documented difference (3) by hand. Zero costs, flat prices (BTC 100, ETH 50), 5,000 USD: a dollar order of
    1,500.0000000015 USD of BTC at close 0 buys 15.000000000015 BTC on both engines, a weight of 0.3000000000003.
    A rule that buys 100 USD more when BTC's weight is above 0.3 does so at close 1 on the reference, which sees the
    float weight; Nautilus hands it the weight to 12 decimals, exactly 0.3, so it does not. Every weight Nautilus
    hands the rule is already rounded to 12 decimals."""
    panel = panel_on([100.0] * 4, [50.0] * 4)
    seen = {"reference": [], "Nautilus": []}

    def rule(engine):
        def decide(t, w, v):
            seen[engine].append(tuple(w))
            if t == 0:
                return DL.Dollars(usd=(1500.0000000015, 0.0), targets=(0.3, 0.0))
            return DL.Dollars(usd=(100.0, 0.0), targets=(w[0], w[1])) if w[0] > 0.3 else None

        return decide

    ref, nt = DL.simulate(panel, ZERO, rule("reference")), ND.simulate(panel, ZERO, rule("Nautilus"))
    assert nt.attrs["fills_usd"]["units"].tolist() == [
        pytest.approx(15.000000000015, rel=1e-15)
    ]  # booked exactly
    assert seen["reference"][1][0] > 0.3 and seen["Nautilus"][1] == (0.3, 0.0)
    assert ref.attrs["orders"].tolist() == [0, 1, 2] and nt.attrs["orders"].tolist() == [0]  # and again at 2
    assert all(x == round(x, 12) for w in seen["Nautilus"] for x in w)
    np.testing.assert_allclose(nt[COLUMNS].to_numpy()[:2], ref[COLUMNS].to_numpy()[:2], rtol=0, atol=TOL)


def test_the_unit_step_bound_by_hand():
    """``unit_step_bound`` (#105): a dollar order of 600 USD of BTC and 200 USD of ETH at close 0 (one unit step a
    leg), then a target order at close 1 (two steps a coin), on prices that rise and fall. Row t: 1e-12 x the steps
    filled so far x twice each coin's highest open or close so far, over the lower of the wallet's values at t and
    t - 1; 0 before the first fill."""
    panel = panel_on(
        [100.0, 102.0, 120.0, 90.0], [50.0, 49.0, 48.0, 60.0], btc_open=[100.0, 104.0, 110.0, 130.0]
    )

    def decide(t, w, v):
        if t == 0:
            return DL.Dollars(usd=(600.0, 200.0), targets=(0.12, 0.04))
        return (0.3, 0.2) if t == 1 else None

    nt = ND.simulate(panel, COSTS, decide)
    v = values_of(nt, D)
    steps = np.array([[0.0, 0.0], [1.0, 1.0], [3.0, 3.0], [3.0, 3.0]])
    high = np.array([[100.0, 50.0], [104.0, 50.0], [120.0, 50.0], [130.0, 60.0]])
    low = np.minimum(v, np.concatenate([v[:1], v[:-1]]))
    want = 1e-12 * (steps * 2.0 * high).sum(axis=1) / low
    np.testing.assert_allclose(ND.unit_step_bound(nt, panel, D), want, rtol=1e-12, atol=0)
    assert ND.unit_step_bound(ND.simulate(panel, COSTS, lambda t, w, v: None), panel, D).tolist() == [0.0] * 4


# ------------------------------------------------------------------------------------------------ the ladder's runs


KIND = st.sampled_from(["dip", "dip", "dca", "lump", "hold"])
# Two draws the parity test runs as examples, for what the draws seldom reach (#105; the reach is asserted in
# test_the_examples_reach_a_stop_buying_only_fix_and_kept_legs)
STOP_FIX = dict(
    seed=4, n=400, vols=(0.09, 0.09), kind="lump", setting=DB.Setting(0.1, 0.05, 0.1, 1.0), c=0.25, i=3,
    reading=DS.STOP, model=COSTS, wallet=500.0, total=3000.0, min_usd=10.0,
)  # fmt: skip
KEPT_LEGS = dict(
    seed=0, n=300, vols=(0.07, 0.08), kind="dip", setting=DB.Setting(0.1, 0.05, 0.1, 0.25), c=0.1, i=3,
    reading=DS.TRIM, model=HEAVY, wallet=500.0, total=0.0, min_usd=0.0,
)  # fmt: skip


def ladder_params(kind, setting, c, i, reading, total, min_usd=DS.MIN_SWAP_USD) -> dict:
    s0, f = DS.starts(c)[i]
    p = sp(
        kind, setting=tuple(setting), s0=s0, f=f, floor=DS.CASH_FLOORS[c], reading=reading, min_usd=min_usd
    )
    if kind in ("dca", "lump"):
        p["total"] = total
    return p


@given(
    seed=st.integers(0, 2**32 - 1),
    n=st.integers(120, 400),
    vols=st.sampled_from([(0.03, 0.04), (0.07, 0.08), (0.09, 0.09)]),
    kind=KIND,
    setting=st.sampled_from(DS.SETTINGS),
    c=st.sampled_from(DS.CEILINGS),
    i=st.integers(0, 3),
    reading=st.sampled_from(DS.READINGS),
    model=st.sampled_from([ZERO, COSTS, COSTS_2X, HEAVY]),
    wallet=st.sampled_from([5000.0, 500.0]),
    total=st.floats(0.0, 4000.0),
    min_usd=st.sampled_from([DS.MIN_SWAP_USD, 0.0]),
)
@example(  # the busy run of test_dipsteady: every kind of event, the minimum and the fixes
    seed=2, n=500, vols=(0.09, 0.09), kind="dip", setting=DB.Setting(0.1, 0.05, 0.1, 1.0), c=0.25, i=3,
    reading=DS.TRIM, model=COSTS, wallet=500.0, total=0.0, min_usd=10.0,
)  # fmt: skip
@example(
    seed=2, n=500, vols=(0.09, 0.09), kind="dip", setting=DB.Setting(0.1, 0.05, 0.1, 1.0), c=0.25, i=3,
    reading=DS.STOP, model=COSTS, wallet=500.0, total=0.0, min_usd=10.0,
)  # fmt: skip
@example(  # BTC at 9e5, where one 1e-12-unit step is 1.8e-9 of a 500 USD wallet: the bound of #105
    seed=193584, n=252, vols=(0.07, 0.08), kind="dip", setting=DB.Setting(0.3, 0.2, 0.1, 0.25), c=0.2, i=0,
    reading=DS.TRIM, model=COSTS, wallet=500.0, total=0.0, min_usd=10.0,
)  # fmt: skip
@example(
    seed=193584, n=252, vols=(0.07, 0.08), kind="dip", setting=DB.Setting(0.3, 0.2, 0.1, 0.25), c=0.2, i=0,
    reading=DS.TRIM, model=HEAVY, wallet=500.0, total=0.0, min_usd=10.0,
)  # fmt: skip
@example(**STOP_FIX)  # a stop-buying-only fix back to Steady's 20% floor (#105)
@example(**KEPT_LEGS)  # legs whose cost reaches their size, kept in USDC (no minimum, #105)
def test_buy_the_dip_steady_s_runs_on_nautilus_equal_the_reference_engine(
    seed, n, vols, kind, setting, c, i, reading, model, wallet, total, min_usd
):
    panel = random_panel(n, seed, vols)
    costs = replace(model, capital_usd=wallet)
    if costs.gas_usd_per_trade == 0.0:
        # with no gas and no minimum the reference sends a leg of any size, and one below one 1e-12-unit step is
        # documented difference (2), shown by hand (test_a_leg_below_one_unit_step_..., #105)
        min_usd = DS.MIN_SWAP_USD
    p = ladder_params(kind, setting, c, i, reading, total, min_usd)
    ref, nt = rrun(panel, p, costs), nrun(panel, p, costs)
    assert_run_parity(ref, nt, wallet, panel)
    DS.check_run(nt)
    DB.check_values(nt)
    DL.check_dollars(nt, panel, costs)
    DL.check_book(nt, panel, costs, tol=TOL + slack_of(nt, panel, wallet).max())
    assert_dollar_orders_only_buy(nt, panel, wallet)
    validate_result(nt, panel)


def test_the_examples_reach_a_stop_buying_only_fix_and_kept_legs():
    """The parity test's examples reach what they are there for: STOP_FIX a stop-buying-only fix (a 'limit' order
    whose targets keep Steady's 20% cash, not the ceiling's floor) and KEPT_LEGS buys rows with legs kept in USDC."""
    for case, reached in ((STOP_FIX, "fix"), (KEPT_LEGS, "kept")):
        panel = random_panel(case["n"], case["seed"], case["vols"])
        costs = replace(case["model"], capital_usd=case["wallet"])
        keys = ("kind", "setting", "c", "i", "reading", "total", "min_usd")
        ref = rrun(panel, ladder_params(*(case[k] for k in keys)), costs)
        if reached == "fix":
            fixes = [k for k, (_, r) in enumerate(orders(ref)) if r == "limit"]
            assert len(fixes) >= 2
            targets = ref.attrs["order_targets"][fixes]
            # back to Steady's 0.22 of cash, below the ceiling's floor of 0.75
            assert (1.0 - targets.sum(axis=1) < DS.CASH_FLOORS[case["c"]]).all()
        else:
            assert (ref.attrs["buys"]["kept"] > 0).sum() >= 5


@pytest.mark.parametrize("c", DS.CEILINGS)
@pytest.mark.parametrize("reading", DS.READINGS)
def test_the_grid_s_calls_run_on_nautilus_at_every_ceiling(c, reading):
    """``run_dip`` at the default ladder (0.10, 0.10, 0.10, 1.00) and the deepest (0.10, 0.20, 0.10, 1.00), and its
    dca and lump twins and the hold run, from every start at 5,000 and 500 USD with the 10 USD minimum, on a
    730-close panel: every run equal to the reference's (``assert_run_parity``)."""
    panel = random_panel(730, 41, (0.06, 0.07))
    for wallet in (5000.0, 500.0):
        costs = Costs.from_yaml(capital_usd=wallet)
        for start in DS.starts(c):
            sig = DS.window_signal(DS.dip_signal(panel, start[1]), panel.index)
            for setting in ((0.10, 0.10, 0.10, 1.00), (0.10, 0.20, 0.10, 1.00)):
                ref = DS.run_dip(setting, start, c, reading, panel, costs, sig, LIM)
                nt = ND.run(DS.run_dip, setting, start, c, reading, panel, costs, sig, LIM)
                assert_run_parity(ref, nt, wallet)
            total = float(ref.attrs["buys"]["sent"].sum()) or 1000.0
            for kind in ("dca", "lump"):
                ref = DS.run_twin(kind, total, start, c, reading, panel, costs, LIM)
                nt = ND.run(DS.run_twin, kind, total, start, c, reading, panel, costs, LIM)
                assert_run_parity(ref, nt, wallet)
            ref = DS.run_hold(start, c, reading, panel, costs, LIM)
            assert_run_parity(ref, ND.run(DS.run_hold, start, c, reading, panel, costs, LIM), wallet)


@pytest.mark.parametrize("kind", ["dip", "dca", "lump", "hold"])
def test_plain_buy_the_dip_runs_on_nautilus(kind):
    """``dipbuy.dip_buy`` (plain buy-the-dip, Steady's limits) on the same code path: equal to the reference."""
    panel = random_panel(400, 8, (0.08, 0.09))
    p = {"kind": kind, "s0": 0.30, "f": 0.5, **LIM}
    if kind == "dip":
        p.update(Y=0.10, Z=0.05, X=0.10, M=1.00)
    if kind in ("dca", "lump"):
        p["total"] = 1500.0
    sig = DB.dip_signal(panel, 0.5) if kind == "dip" else None
    ref = DB.dip_buy(p, panel, COSTS, sig)
    nt = ND.run(DB.dip_buy, p, panel, COSTS, sig)
    assert_run_parity(ref, nt, D)
    assert "after_buy" not in nt.attrs
    DB.check_values(nt)
    DL.check_book(nt, panel, COSTS, tol=TOL)


def test_the_busy_run_on_nautilus_holds_every_event_and_the_engine_s_shares():
    """The busy run (triggers, re-arms, caps, held parts, fixes) on Nautilus: its ``book_values`` are the engine's
    values, its ``after_buy`` the engine's ``after_swaps``, and the result books like the units Nautilus booked."""
    panel, p = _busy()
    nt, ref = nrun(panel, p, SMALL), rrun(panel, p, SMALL)
    assert_run_parity(ref, nt, 500.0)
    b = nt.attrs["buys"]
    assert (b["held"] > 0).sum() >= 20 and sum(r == "limit" for _, r in orders(nt)) >= 10
    np.testing.assert_allclose(nt.attrs["book_values"], values_of(nt, 500.0), rtol=1e-12, atol=0)
    assert nt.attrs["after_buy"].tobytes() == nt.attrs["after_swaps"].tobytes()
    assert nt.attrs["fills_usd"]["units"].gt(0).all()


# ------------------------------------------------------------------------------------------------ no look-ahead


def tamper_open_too(panel: pd.DataFrame, cut: int, seed: int) -> pd.DataFrame:
    """``tamper_from`` and each coin's open of bar ``cut`` too (the fill price of the order decided at close
    cut - 1), its high and low widened to hold it (#105)."""
    other = tamper_from(panel, cut, seed)
    rng = np.random.default_rng(seed + 1)
    frames = {}
    for a in DL.ASSETS:
        frame = other[a].copy()
        o, h, lo = (frame[f].to_numpy(dtype=float, copy=True) for f in ("open", "high", "low"))
        o[cut] *= float(np.exp(rng.normal(0.0, 0.2)))
        h[cut], lo[cut] = max(h[cut], o[cut]), min(lo[cut], o[cut])
        frame["open"], frame["high"], frame["low"] = o, h, lo
        frames[a] = frame
    out = pf.make_panel(frames, snapshot_id=panel.attrs["snapshot_id"])
    assert all(out[(a, "open")].iloc[cut] != panel[(a, "open")].iloc[cut] for a in DL.ASSETS)
    return out


def _tamper_check(panel, p, cut, seed, costs=SMALL, open_too=False):
    """Tamper from ``cut`` on: nothing decided at a close before ``cut`` moves, and nothing filled before bar ``cut``
    (with ``tamper_from``, which keeps the open of bar ``cut``, the fill at that open neither). With ``open_too``
    the open of bar ``cut`` moves too, so a rule that peeks at the next open changes its decision at close cut - 1."""
    sig = DB.dip_signal(panel, p["f"])
    res = nrun(panel, p, costs, sig)
    other_panel = (tamper_open_too if open_too else tamper_from)(panel, cut, seed)
    other_sig = DB.dip_signal(other_panel, p["f"])
    other = nrun(other_panel, p, costs, other_sig)
    for col in res.columns:
        assert np.array_equal(res[col].to_numpy()[:cut], other[col].to_numpy()[:cut]), col
    filled = cut if open_too else cut + 1  # the fill rows that may not move

    def before(r):
        at = r.attrs["orders"] < cut
        f = r.attrs["fills"]
        return (
            [(t, x) for t, x in orders(r) if t < cut],
            r.attrs["order_targets"][at].tobytes(),
            r.attrs["order_usd"][at].tobytes(),
            [tuple(x) for x in r.attrs["buys"].to_numpy().tolist() if x[0] < cut],
            [tuple(x) for x in r.attrs["after_buy"].tolist() if x[0] < filled],
            f[f["bar"] < filled].to_dict("records"),
            r.attrs["book_values"][:cut].tobytes(),
        )

    assert before(res) == before(other)


def test_no_look_ahead_at_the_anchors_of_the_busy_run():
    """Tamper the future from every third trigger, crossing, re-arm, fix and held-back close of the busy run (and the
    close after each): nothing decided or booked before the cut moves, the fill at the cut's open included."""
    panel, p = _busy()
    anchors = _anchors(DS.dip_steady(p, panel, SMALL, DB.dip_signal(panel, p["f"])))
    assert len(anchors) >= 60
    for i, cut in enumerate(anchors[::6]):
        _tamper_check(panel, p, cut, 2000 + i)
        _tamper_check(panel, p, cut, 3000 + i, open_too=True)


@given(
    seed=st.integers(0, 2**32 - 1),
    c=st.sampled_from(DS.CEILINGS),
    i=st.integers(0, 3),
    kind=KIND,
    reading=st.sampled_from(DS.READINGS),
    data=st.data(),
)
def test_no_look_ahead(seed, c, i, kind, reading, data):
    panel = random_panel(260, seed, (0.07, 0.08))
    p = ladder_params(kind, (0.10, 0.05, 0.10, 0.25), c, i, reading, 1500.0)
    cut = data.draw(st.integers(1, 258))
    _tamper_check(panel, p, cut, seed + 7)
    _tamper_check(panel, p, cut, seed + 8, open_too=True)


@given(seed=st.integers(0, 2**32 - 1), t=st.integers(1, 258), c=st.sampled_from(DS.CEILINGS))
def test_touching_close_t_moves_the_run_at_t_and_nothing_before(seed, t, c):
    panel = random_panel(260, seed, (0.05, 0.05))
    f = 0.5
    sig = DB.dip_signal(panel, f)
    other = touch(panel, t, 2.0 * sig["H"].iloc[t] / sig["I"].iloc[t])
    p = sp(setting=(0.10, 0.05, 0.05, 0.25), s0=DS.START_SHARES[c], f=f, floor=DS.CASH_FLOORS[c])
    res, moved = nrun(panel, p, COSTS, sig), nrun(other, p, COSTS, DB.dip_signal(other, f))
    for col in res.columns:
        assert np.array_equal(res[col].to_numpy()[:t], moved[col].to_numpy()[:t]), col
    assert res["position"].iloc[t] != moved["position"].iloc[t]


# ------------------------------------------------------------------------------------------------ the run wrapper


def test_a_run_is_deterministic():
    panel, p = _busy()
    a, b = nrun(panel, p, SMALL), nrun(panel, p, SMALL)
    for col in a.columns:
        assert a[col].to_numpy().tobytes() == b[col].to_numpy().tobytes()
    for key in ("orders", "order_usd", "order_targets", "after_buy", "book_values"):
        assert a.attrs[key].tobytes() == b.attrs[key].tobytes()
    pd.testing.assert_frame_equal(a.attrs["fills"], b.attrs["fills"])
    pd.testing.assert_frame_equal(a.attrs["buys"], b.attrs["buys"])


def _originals():
    return (DL.simulate, DL.run_overlay, DB.BuyStep, DS.CeilingStep)


def test_a_brake_is_refused_and_every_module_gets_its_engine_and_steps_back():
    before = _originals()
    panel = random_panel(120, 4, (0.05, 0.05))
    p = sp(setting=(0.10, 0.05, 0.10, 0.25), s0=0.08, f=0.5, floor=0.90)
    signal = P.index_signal(panel, 0.5)
    brake = P.parse_brake("A", 0.10, "wait30", "counts")
    with pytest.raises(ValueError, match="a brake .protect. is not supported on Nautilus"):
        ND.run(DS.dip_steady, p, panel, COSTS, DB.dip_signal(panel, 0.5), brake, signal)
    assert _originals() == before

    class Hold:
        targets = (0.0, 0.0)
        reason_at: dict = {}
        in_wait_at: dict = {}
        held: list = []

        def decide(self, t, w):
            return None

    with pytest.raises(ValueError, match="a brake .protect. is not supported on Nautilus"):
        ND.run(DL.run_overlay, panel, COSTS, Hold, brake, signal)
    res = ND.run(DL.run_overlay, panel, COSTS, Hold)  # the overlay itself, with no brake, runs on Nautilus
    assert res.attrs["n_trades"] == 0 and "fills_usd" in res.attrs and res.attrs["brake"] is None
    with pytest.raises(ValueError, match="kind must be one of"):  # bad params raise before any engine
        ND.run(DS.dip_steady, {**p, "kind": "x"}, panel, COSTS)
    assert _originals() == before
    with pytest.raises(ValueError, match="is not a dollar-order rule .it never reached the engine"):
        ND.run(DS.parse, p)
    assert _originals() == before


def test_two_runs_in_threads_take_turns_under_the_swap_lock():
    """``run`` swaps module globals, so runs in two threads of one process take turns (``_SWAP_LOCK``). Rule A, once
    inside ``run``, waits up to 1 s for rule B to start; B, once started, waits for A to finish. Under the lock B
    cannot start before A is done: A runs alone, then B, each equal to the same run alone, and the modules get their
    engine and steps back. Without the lock B would swap in its own engine while A runs, and A's run would never
    reach A's engine (and B would leave A's swaps in place)."""
    panel = random_panel(200, 6, (0.07, 0.08))
    p = sp(setting=(0.10, 0.05, 0.10, 0.25), s0=0.08, f=0.5, floor=0.90)
    sig = DB.dip_signal(panel, 0.5)
    alone = nrun(panel, p, COSTS, sig)
    before = _originals()
    a_in, b_started, a_done = threading.Event(), threading.Event(), threading.Event()
    out = {}

    def rule_a(*args):
        a_in.set()
        out["B started while A ran"] = b_started.wait(1.0)
        try:
            return DS.dip_steady(*args)
        finally:
            a_done.set()

    def rule_b(*args):
        b_started.set()
        a_done.wait(5.0)
        return DS.dip_steady(*args)

    def go(name, rule):
        try:
            out[name] = ND.run(rule, p, panel, COSTS, sig)
        except Exception as exc:  # reported by the assertions below
            out[name] = exc

    threads = [
        threading.Thread(target=go, args=("A", rule_a)),
        threading.Thread(target=go, args=("B", rule_b)),
    ]
    threads[0].start()
    assert a_in.wait(30.0)
    threads[1].start()
    for th in threads:
        th.join(60.0)
    assert out["B started while A ran"] is False
    for name in ("A", "B"):
        assert isinstance(out[name], pd.DataFrame), out[name]
        for col in alone.columns:
            assert out[name][col].to_numpy().tobytes() == alone[col].to_numpy().tobytes(), (name, col)
    assert _originals() == before


def test_a_step_asked_to_decide_before_it_saw_the_engine_s_value_is_an_error():
    o = [[100.0] * 5, [100.0] * 5]
    step = ND.EngineCeilingStep(DB.ScheduledPlan({}), (0.0, 0.0), 0.5, LIM, ZERO, o, o, 0.9, 0.9, 10.0)
    with pytest.raises(ND.NautilusRunError, match="close 0: the step was asked to decide before it saw"):
        step.decide(0, (0.0, 0.0))
    step.see_value(0, D)
    assert step.decide(0, (0.0, 0.0)) is None and step.values[0] == D
    with pytest.raises(ND.NautilusRunError, match="close 1: the step was asked to decide before it saw"):
        step.decide(1, (0.0, 0.0))
    assert issubclass(ND.EngineBuyStep, DB.BuyStep) and issubclass(ND.EngineCeilingStep, DS.CeilingStep)


def test_engine_problems_stop_the_run(monkeypatch):
    panel = random_panel(30, 11, (0.04, 0.04), (0.005, 0.005))
    plan = schedule(30, 3, 0.95)
    run = lambda: ND.simulate(panel, COSTS, decider(plan, COSTS))  # noqa: E731
    assert {k for k, _ in plan.values()} == {"target", "dollar"}
    for handler in ("on_order_denied", "on_order_rejected"):

        def refuse(self, event, handler=handler):
            getattr(ND._Strategy, handler)(self, "a refusal")

        monkeypatch.setattr(ND._Strategy, "on_order_filled", refuse)
        with pytest.raises(ND.NautilusRunError, match="order (denied|rejected): a refusal"):
            run()
    monkeypatch.setattr(ND._Strategy, "on_order_filled", lambda self, event: None)
    with pytest.raises(ND.NautilusRunError, match="orders sent but 0 filled"):
        run()
    monkeypatch.undo()

    original = ND._Strategy.on_order_filled

    def twice(self, event):
        original(self, event)
        original(self, event)

    monkeypatch.setattr(ND._Strategy, "on_order_filled", twice)
    with pytest.raises(ND.NautilusRunError, match="filled in 2 parts"):
        run()
    monkeypatch.undo()

    dollar_only = schedule(30, 3, 0.95, kinds=("dollar",))
    monkeypatch.setattr(ND, "leg_cost", lambda usd, costs: DL.leg_cost(usd, costs) + 1.0)
    with pytest.raises(ND.NautilusRunError, match="Nautilus charged"):
        ND.simulate(panel, COSTS, decider(dollar_only, COSTS))
    monkeypatch.undo()

    units = ND._units
    monkeypatch.setattr(ND, "_units", lambda x: units(x * Decimal("0.999")))
    with pytest.raises(
        ND.NautilusRunError, match="the USDC fell by .*, not the .* USD the dollar order spent"
    ):
        ND.simulate(panel, COSTS, decider(dollar_only, COSTS))
    monkeypatch.undo()

    quotes = npf._quotes
    monkeypatch.setattr(npf, "_quotes", lambda o, c, i: quotes(o, c, i)[:-2])
    with pytest.raises(ND.NautilusRunError, match="stopped at bar 28 of 29"):
        run()


def test_the_fill_checks_fire_at_their_boundaries(monkeypatch):
    """Each fill check by its boundary (#105). The commission check: Nautilus charging the cost model's fee 5e-10 USD
    too high on a target order passes (inside its 1e-9 USD), 2e-9 too high stops the run, on a target and on a dollar
    order, with its own message. The USDC check: a dollar leg bought two 1e-12-unit steps short (its USDC 2e-10 USD
    above the order's at an open near 100, its bound one step at the open a leg) stops the run."""
    from lab.costs import fees

    panel = panel_on([100.0, 101.0, 102.0, 103.0], [50.0, 50.5, 51.0, 51.5])

    def dollar(t, w, v):
        return DL.Dollars(usd=(600.0, 200.0), targets=(0.12, 0.04)) if t == 0 else None

    def target(t, w, v):
        return (0.3, 0.2) if t == 0 else None

    for decide in (dollar, target):
        ND.simulate(panel, COSTS, decide)  # as booked: both pass
    charge = fees.fee_usd
    for extra in (5e-10, 2e-9):
        monkeypatch.setattr(fees, "fee_usd", lambda c, n, extra=extra: charge(c, n) + extra)
        if extra < 1e-9:
            ND.simulate(panel, COSTS, target)
            continue
        for decide in (target, dollar):
            with pytest.raises(ND.NautilusRunError, match="bar 1: Nautilus charged .* USD, the cost model"):
                ND.simulate(panel, COSTS, decide)
    monkeypatch.undo()
    units = ND._units
    monkeypatch.setattr(ND, "_units", lambda x: units(x - Decimal("2e-12")))
    with pytest.raises(ND.NautilusRunError, match="bar 1: the USDC fell by .*, not the 800.0 USD"):
        ND.simulate(panel, COSTS, dollar)


def test_a_re_cut_that_pays_a_commission_stops_a_mixed_run(monkeypatch):
    """``nautilus_portfolio``'s re-cut check holds here: on flat prices a target order leaves a coin at its target
    to round-off, which is re-cut at no cost; a fee model that charges it is refused."""
    from lab.costs import fees

    panel = panel_on([4.0] * 5, [2.0] * 5)
    # the target order at close 2 trades BTC alone and re-cuts ETH (nautilus_portfolio's case); a dollar order follows
    plan = {0: ("target", (0.25, 0.5)), 2: ("target", (0.3, 0.5)), 3: ("dollar", (0.1, 0.0))}
    # with the real tag the run goes through
    nt = ND.simulate(panel, Costs(capital_usd=D), decider(plan, Costs(capital_usd=D)))
    assert list(nt.attrs["order_kinds"]) == [DL.TARGET, DL.TARGET, DL.DOLLAR]
    monkeypatch.setattr(fees, "RECUT_TAG", "not-a-tag")  # the fee model no longer sees the re-cut tag
    with pytest.raises(ND.NautilusRunError, match="for re-cuts, which are free"):
        ND.simulate(panel, Costs(capital_usd=D), decider(plan, Costs(capital_usd=D)))


def test_the_run_pickles_and_runs_in_two_worker_processes():
    fn = ND.wrap(DS.run_dip)
    assert fn.__name__ == "nautilus_run_dip"
    again = pickle.loads(pickle.dumps(fn))
    panel = random_panel(300, 9, (0.07, 0.08))
    jobs = []
    for c in (0.10, 0.25):
        for start in DS.starts(c)[2:]:
            sig = DS.window_signal(DS.dip_signal(panel, start[1]), panel.index)
            jobs.append(((0.10, 0.10, 0.10, 1.00), start, c, DS.TRIM, panel, COSTS, sig, LIM))
    # spawn, as lab.search.study: a process forked after a Nautilus engine ran in its parent can hang (#104 (d))
    with ProcessPoolExecutor(max_workers=2, mp_context=multiprocessing.get_context("spawn")) as pool:
        parallel = list(pool.map(again, *zip(*jobs, strict=True)))
    for job, res in zip(jobs, parallel, strict=True):
        serial = fn(*job)
        for col in res.columns:
            assert res[col].to_numpy().tobytes() == serial[col].to_numpy().tobytes()
        assert res.attrs["orders"].tolist() == serial.attrs["orders"].tolist()
        assert "fills_usd" in res.attrs
