"""The keep order on NautilusTrader (``lab/runner/nautilus_keep.py``; research/hold-mix-fees/PLAN.md section 15.1).

- **identity:** with no kept coin, ``nautilus_dollars.simulate``'s run (so ``nautilus_portfolio.simulate``'s) bit for
  bit;
- **a kept coin by hand:** no market order for it, a zero-commission re-cut flagged in ``fills_usd`` and ``recuts``
  and never in the swap log, its units cut by its fee share rounded up to one 1e-12-unit step;
- ``seen_value`` and ``seen_weights`` by hand: the account's value and weights to 12 decimals, exactly as handed;
- **parity** with ``keep.simulate`` to ``nautilus.TOL`` plus ``unit_step_bound`` on drawn panels with kept coins,
  continuous and discrete prices, at zero, 1x, 2x and a heavy cost model: orders, marks, legs, columns, what the step
  saw, each kept coin's re-cut against the reference's pro-rata share, and ``keep.check_book`` and ``check_keep`` on
  the Nautilus run;
- **tamper-the-future** on Nautilus runs (the open of bar cut kept, #96, and moved too, #105);
- the documented differences by hand (12 decimals, ``MIN_LEG``, the unit step), refusals with the reference's
  messages, ``run`` and ``wrap``, and engine problems stopping the run.

Synthetic data and hand-built paths only; no catalog bar is read.
"""

from __future__ import annotations

import pickle
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from test_dollars import panel_on
from test_keep import (
    COSTS,
    COSTS_2X,
    GAS_1,
    HEAVY,
    ZERO,
    above_wallet_decide,
    above_wallet_panel,
    decider,
    discrete_panel,
    drawn,
    hand_run,
    make_plan,
    tamper_check,
    units_of,
)
from test_portfolio import random_panel

from lab.runner import dollars as DL
from lab.runner import keep as K
from lab.runner import nautilus_dollars as ND
from lab.runner import nautilus_keep as NK
from lab.runner import nautilus_portfolio as npf
from lab.runner.interface import validate_result

TOL = NK.TOL
COLUMNS = ["ret", "position", "turnover", "cost", "w_BTC", "w_ETH"]
BOOKED = ("ts", "bar", "asset", "side", "units", "notional_usd", "commission_usd", "recut")


def toy_rule(plan, bars, costs):
    """A rule built on ``keep.simulate`` through the module attribute, as ``holdmin`` will be."""
    return K.simulate(bars, costs, decider(plan))


def values_of(res: pd.DataFrame, capital: float) -> np.ndarray:
    return capital * np.cumprod(np.concatenate(([1.0], 1.0 + res["ret"].to_numpy()[1:])))


def close_rows(a, b, tol, what: str) -> None:
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    tol = np.asarray(tol, dtype=float).reshape((-1,) + (1,) * (a.ndim - 1))
    gap = np.abs(a - b) - tol
    assert not (gap > 0.0).any(), f"{what}: {np.abs(a - b).max():.3e} beyond the tolerance"


def kept_recuts(res: pd.DataFrame) -> dict:
    rc = res.attrs["recuts"]
    sign = np.where(rc["side"] == "sell", 1.0, -1.0)
    rows = zip(rc["bar"].tolist(), rc["asset"].tolist(), (rc["usd"] * sign).tolist(), rc["kept"], strict=True)
    return {(b, a): u for b, a, u, k in rows if k}


def assert_parity(ref: pd.DataFrame, nt: pd.DataFrame, panel: pd.DataFrame, capital: float) -> None:
    """The same orders, marks, fill bars, coins and sides; every column, leg (as a share of the wallet), target, value
    and weight the step saw, and every kept coin's re-cut (against the reference's pro-rata share) within TOL plus the
    unit-step bound of documented difference (3)."""
    slack = NK.unit_step_bound(nt, panel, capital)
    assert nt.attrs["orders"].tolist() == ref.attrs["orders"].tolist()
    assert nt.attrs["order_keep"].tolist() == ref.attrs["order_keep"].tolist()
    assert (
        list(nt.attrs["order_kinds"]) == list(ref.attrs["order_kinds"])
        and nt.attrs["n_trades"] == ref.attrs["n_trades"]
    )
    assert (
        np.isnan(nt.attrs["order_usd"]).all() and nt.attrs["order_usd"].shape == ref.attrs["order_usd"].shape
    )
    close_rows(nt[COLUMNS].to_numpy(), ref[COLUMNS].to_numpy(), TOL + slack, "columns")
    at = ref.attrs["orders"]
    close_rows(nt.attrs["order_targets"], ref.attrs["order_targets"], TOL + slack[at], "order targets")
    close_rows(nt.attrs["fill_targets"], ref.attrs["fill_targets"], TOL + slack[at + 1], "fill targets")
    v = values_of(ref, capital)
    close_rows(nt.attrs["seen_value"] / ref.attrs["seen_value"], np.ones(len(v)), TOL + slack, "seen value")
    close_rows(nt.attrs["seen_weights"], ref.attrs["seen_weights"], TOL + slack, "seen weights")
    a, b = nt.attrs["fills"], ref.attrs["fills"]
    assert a[["bar", "asset", "side"]].to_numpy().tolist() == b[["bar", "asset", "side"]].to_numpy().tolist()
    rows = b["bar"].to_numpy(dtype=np.int64)
    for col in ("usd", "cost"):
        close_rows(a[col] / v[rows - 1], b[col] / v[rows - 1], TOL + slack[rows], f"legs {col}")
    mine, theirs = kept_recuts(nt), kept_recuts(ref)
    for key in sorted(set(mine) | set(theirs)):
        gap = abs(mine.get(key, 0.0) - theirs.get(key, 0.0)) / v[key[0] - 1]
        assert gap <= TOL + slack[key[0]], f"re-cut {key}: {gap:.3e}"
    booked = nt.attrs["fills_usd"]
    swaps = booked[~booked["recut"]]
    # the booked side is the Nautilus order's, net of the coin's share of the fees: a buy leg smaller than its share
    # is a sell order (nautilus_portfolio sizes every coin to its target of what is left), so only bars and coins align
    assert swaps[["bar", "asset"]].to_numpy().tolist() == a[["bar", "asset"]].to_numpy().tolist()
    assert (booked.loc[booked["recut"], "commission_usd"] == 0.0).all()


# ------------------------------------------------------------------------------------------------ identity


@given(drawn(models=(ZERO, COSTS, COSTS_2X, HEAVY)))
def test_with_no_kept_coin_it_is_nautilus_dollars_run_bit_for_bit(case):
    panel, plan, costs = case
    targets = {t: v for t, v in plan.items() if v[0] == "target"}
    ref = ND.simulate(panel, costs, decider(targets))
    nt = NK.simulate(panel, costs, decider(targets))
    for col in COLUMNS:
        assert nt[col].to_numpy().tobytes() == ref[col].to_numpy().tobytes(), col
    for key in ("trade_returns", "orders", "order_kinds", "order_usd", "order_targets"):
        assert np.asarray(nt.attrs[key]).tobytes() == np.asarray(ref.attrs[key]).tobytes(), key
    assert nt.attrs["n_trades"] == ref.attrs["n_trades"]
    pd.testing.assert_frame_equal(nt.attrs["fills"], ref.attrs["fills"], check_exact=True)
    swaps = nt.attrs["fills_usd"][~nt.attrs["fills_usd"]["recut"]].reset_index(drop=True)
    pd.testing.assert_frame_equal(
        swaps[["ts", "asset", "notional_usd", "commission_usd", "units"]],
        ref.attrs["fills_usd"][["ts", "asset", "notional_usd", "commission_usd", "units"]],
        check_exact=True,
    )
    assert not nt.attrs["order_keep"].any() and not nt.attrs["recuts"]["kept"].any()


# ------------------------------------------------------------------------------------------------ by hand


def test_a_kept_coin_by_hand_on_nautilus():
    """The by-hand run of ``test_keep``: ETH gets no market order; a zero-commission re-cut sells its share of BTC's
    1 USD of gas, 0.25 / 1.1 USD at 50, rounded up to 1e-12 units; it is flagged and never a leg."""
    panel, decide, _ = hand_run()
    nt = NK.simulate(panel, GAS_1, decide)
    ref = K.simulate(panel, GAS_1, hand_run()[1])
    assert nt.attrs["fills"][["bar", "asset"]].values.tolist() == [[1, "BTC"], [1, "ETH"], [2, "BTC"]]
    booked = nt.attrs["fills_usd"]
    assert list(booked.columns) == list(BOOKED)
    assert booked[["bar", "asset", "side", "recut"]].values.tolist() == [
        [1, "BTC", "buy", False],
        [1, "ETH", "buy", False],
        [2, "BTC", "sell", False],
        [2, "ETH", "sell", True],
    ]
    assert booked["commission_usd"].tolist() == [1.0, 1.0, 1.0, 0.0]
    assert booked["units"].iloc[:2].tolist() == [4.99, 4.99]
    rc = nt.attrs["recuts"]
    assert rc[["bar", "asset", "kept", "side"]].values.tolist() == [[2, "ETH", True, "sell"]]
    qty = rc["units"].iloc[0]
    assert qty == booked["units"].iloc[3] and rc["usd"].iloc[0] == qty * 50.0
    share = 0.25 / 1.1 / 50.0  # ETH's share of the 1 USD fee, in units
    assert share - 1e-15 <= qty <= share + 1e-12 + 1e-15  # rounded up to one unit step
    units = units_of(nt, panel, 1000.0)
    assert units[2, 1] == pytest.approx(4.99 - qty, abs=1e-15)
    K.check_keep(nt)
    K.check_book(nt, panel, GAS_1, tol=TOL)
    assert abs(rc["usd"].iloc[0] - ref.attrs["recuts"]["usd"].iloc[0]) <= 1e-12 * 50.0 + 1e-13


def test_seen_value_and_seen_weights_by_hand_on_nautilus():
    """At close 1 the account holds 249.5 USDC and 4.99 of each coin: value 249.5 + 4.99 x 120 + 4.99 x 50, summed in
    that order and rounded to 12 decimals; weights 598.8 / 1097.8 and 249.5 / 1097.8 to 12 decimals."""
    panel, decide, record = hand_run()
    nt = NK.simulate(panel, GAS_1, decide)
    v, w = nt.attrs["seen_value"], nt.attrs["seen_weights"]
    assert v[0] == 1000.0 and w[0].tolist() == [0.0, 0.0]
    assert v[1] == round(249.5 + 4.99 * 120.0 + 4.99 * 50.0, 12) and v[1] == pytest.approx(1097.8, abs=1e-12)
    assert w[1].tolist() == [0.545454545455, 0.227272727273]
    assert all(round(x, 12) == x for x in v) and all(round(x, 12) == x for x in w.ravel())
    assert len(record) == 4
    for t, (tt, ww, vv) in enumerate(record):
        assert tt == t and w[t].tolist() == list(ww) and v[t] == vv


def test_a_coin_on_its_target_is_re_cut_and_not_kept():
    """On flat prices a target vector re-cuts ETH to 0.3 while BTC sits exactly on 0.5: BTC has no leg and gives its
    share of ETH's 1 USD of gas, 0.5 USD, on both engines (the reference's pro-rata cut, Nautilus's zero-commission
    re-cut), and the row is not a kept coin's."""
    panel = panel_on([100.0] * 4, [50.0] * 4)

    def decide(t, w, value):
        return (0.5, 0.25) if t == 0 else (0.5, 0.3) if t == 1 else None

    for res in (K.simulate(panel, GAS_1, decide), NK.simulate(panel, GAS_1, decide)):
        assert res.attrs["fills"][["bar", "asset"]].values.tolist() == [[1, "BTC"], [1, "ETH"], [2, "ETH"]]
        rc = res.attrs["recuts"]
        assert rc[["bar", "asset", "kept", "side"]].values.tolist() == [[2, "BTC", False, "sell"]]
        assert rc["usd"].iloc[0] == pytest.approx(0.5, abs=1e-12 * 100.0 + 1e-13)
        assert not res.attrs["order_keep"].any()
    booked = NK.simulate(panel, GAS_1, decide).attrs["fills_usd"]
    assert booked["recut"].tolist() == [False, False, True, False]
    assert booked.loc[booked["recut"], "asset"].tolist() == ["BTC"]


def test_a_run_with_no_order_has_empty_tables():
    panel = panel_on([100.0] * 3, [50.0] * 3)
    nt = NK.simulate(panel, GAS_1, lambda t, w, v: None)
    assert nt.attrs["fills_usd"].empty and list(nt.attrs["fills_usd"].columns) == list(BOOKED)
    assert nt.attrs["recuts"].empty and list(nt.attrs["recuts"].columns) == list(K.RECUT_COLUMNS)
    assert nt.attrs["order_keep"].shape == (0, 2) and nt.attrs["fill_targets"].shape == (0, 2)
    assert nt.attrs["seen_value"].tolist() == [1000.0] * 3


# ------------------------------------------------------------------------------------------------ parity


@given(drawn())
@example((random_panel(80, 5, (0.04, 0.05), (0.01, 0.01)), make_plan(80, 12, 0.9), HEAVY))
@example((discrete_panel(80, 21), make_plan(80, 22, 0.9), COSTS_2X))
@example((discrete_panel(60, 4), make_plan(60, 5, 0.9), replace(ZERO, capital_usd=500.0)))
@example(
    (random_panel(20, 4, (0.04, 0.05), (0.01, 0.01)), make_plan(20, 11, 0.9), HEAVY)
)  # a buy leg sold net
def test_nautilus_equals_the_reference_with_kept_coins(case):
    panel, plan, costs = case
    ref = K.simulate(panel, costs, decider(plan))
    nt = NK.simulate(panel, costs, decider(plan))
    assert_parity(ref, nt, panel, costs.capital_usd)
    slack = NK.unit_step_bound(nt, panel, costs.capital_usd)
    validate_result(nt, panel)
    K.check_keep(nt)
    K.check_book(nt, panel, costs, tol=TOL + slack.max())


def test_the_parity_examples_reach_kept_coins_re_cuts_and_discrete_prices():
    panel = discrete_panel(80, 21)
    nt = NK.simulate(panel, COSTS_2X, decider(make_plan(80, 22, 0.9)))
    kept = nt.attrs["recuts"]
    assert kept["kept"].sum() >= 4 and (kept.loc[kept["kept"], "side"] == "sell").all()
    assert nt.attrs["order_keep"].any(axis=1).sum() >= 6
    assert (panel[("BTC", "close")].diff() == 0.0).sum() >= 8
    net = NK.simulate(random_panel(20, 4, (0.04, 0.05), (0.01, 0.01)), HEAVY, decider(make_plan(20, 11, 0.9)))
    booked = net.attrs["fills_usd"]
    swaps = booked[~booked["recut"]]
    assert (
        swaps["side"].to_numpy() != net.attrs["fills"]["side"].to_numpy()
    ).sum() == 1  # booked net of its fee


@given(drawn(models=(COSTS, HEAVY)), st.floats(0.1, 0.95), st.booleans())
def test_no_look_ahead_on_nautilus(case, frac, open_too):
    panel, plan, costs = case
    cut = max(1, min(len(panel) - 2, int(frac * len(panel))))
    tamper_check(NK.simulate, panel, plan, costs, cut, 7, open_too)


# ------------------------------------------------------------------------------------------------ differences


def test_the_step_sees_twelve_decimals_and_can_decide_otherwise():
    """Documented difference (1): at close 1 the reference hands BTC's weight 6/11 = 0.54545454545454...; Nautilus
    hands it to 12 decimals, 0.545454545455. A rule that orders at 0.545454545455 or more orders on Nautilus only."""
    panel = hand_run()[0]
    line = 0.545454545455

    def decide(t, w, value):
        if t == 0:
            return (0.5, 0.25)
        return K.Keep((0.5, w[1]), (False, True)) if t == 1 and w[0] >= line else None

    ref, nt = K.simulate(panel, GAS_1, decide), NK.simulate(panel, GAS_1, decide)
    assert ref.attrs["seen_weights"][1, 0] < line == nt.attrs["seen_weights"][1, 0]
    assert ref.attrs["orders"].tolist() == [0] and nt.attrs["orders"].tolist() == [0, 1]


def test_a_sent_leg_of_at_most_min_leg_is_not_sent():
    """Documented difference (2): on flat prices a keep order sends BTC 5e-10 of the wallet above its weight. The
    reference sends that leg and pays 1 USD of gas, and ETH gives its share; Nautilus sends nothing. The books then
    differ by that dollar alone."""
    panel = panel_on([100.0] * 4, [50.0] * 4)

    def decide(t, w, value):
        if t == 0:
            return (0.5, 0.25)
        return K.Keep((w[0] + 5e-10, w[1]), (False, True)) if t == 1 else None

    ref, nt = K.simulate(panel, GAS_1, decide), NK.simulate(panel, GAS_1, decide)
    assert ref.attrs["n_trades"] == 2 and nt.attrs["n_trades"] == 1
    assert ref.attrs["fills"]["bar"].tolist() == [1, 1, 2] and nt.attrs["fills"]["bar"].tolist() == [1, 1]
    assert ref.attrs["recuts"]["asset"].tolist() == ["ETH"] and nt.attrs["recuts"].empty
    v_ref, v_nt = values_of(ref, 1000.0), values_of(nt, 1000.0)
    assert v_nt[3] - v_ref[3] == pytest.approx(1.0, abs=1e-9)


# ------------------------------------------------------------------------------------------------ refusals


def test_refusals_carry_the_reference_s_messages():
    panel = panel_on([100.0] * 4, [50.0] * 4)
    for engine in (K.simulate, NK.simulate):
        with pytest.raises(ValueError, match="a dollar order is not a keep engine order"):
            engine(panel, GAS_1, lambda t, w, v: DL.Dollars(usd=(10.0, 0.0), targets=(0.01, 0.0)))
        with pytest.raises(ValueError, match="Keep: targets must sum to at most 1"):
            engine(panel, GAS_1, lambda t, w, v: K.Keep((0.6, 0.5), (False, False)))
        with pytest.raises(
            ValueError, match=r"targets at the fill on 2020-01-08 00:00:00\+00:00 sum to 1\.2"
        ):
            engine(above_wallet_panel(), GAS_1, above_wallet_decide)
        with pytest.raises(ValueError, match="cannot pay them"):
            engine(panel, replace(GAS_1, capital_usd=0.9), lambda t, w, v: K.Keep((0.5, 0.0), (False, True)))


# ------------------------------------------------------------------------------------------------ run and wrap


def test_run_puts_the_rule_on_nautilus_and_gives_keep_simulate_back():
    panel = discrete_panel(40, 3)
    plan = make_plan(40, 4, 0.5)
    original = K.simulate
    out = NK.run(toy_rule, plan, panel, COSTS)
    assert K.simulate is original
    direct = NK.simulate(panel, COSTS, decider(plan))
    for col in COLUMNS:
        assert out[col].to_numpy().tobytes() == direct[col].to_numpy().tobytes()
    assert out.attrs["order_keep"].any()

    def raising(bars, costs):
        K.simulate(bars, costs, lambda t, w, v: None)
        raise RuntimeError("the rule fails after the engine")

    with pytest.raises(RuntimeError, match="the rule fails"):
        NK.run(raising, panel, COSTS)
    assert K.simulate is original
    with pytest.raises(ValueError, match="'<lambda>' is not a keep-order rule"):
        NK.run(lambda: pd.DataFrame())
    fn = pickle.loads(pickle.dumps(NK.wrap(toy_rule)))
    assert NK.wrap(toy_rule).__name__ == "nautilus_toy_rule"
    again = fn(plan, panel, COSTS)
    assert again["ret"].to_numpy().tobytes() == direct["ret"].to_numpy().tobytes()


def test_engine_problems_stop_the_run(monkeypatch):
    panel = discrete_panel(30, 11)
    plan = make_plan(30, 3, 0.9)
    go = lambda: NK.simulate(panel, COSTS, decider(plan))  # noqa: E731
    for handler in ("on_order_denied", "on_order_rejected"):

        def refuse(self, event, handler=handler):
            getattr(NK._Strategy, handler)(self, "a refusal")

        monkeypatch.setattr(NK._Strategy, "on_order_filled", refuse)
        with pytest.raises(NK.NautilusRunError, match="order (denied|rejected): a refusal"):
            go()
    monkeypatch.undo()
    quotes = npf._quotes
    monkeypatch.setattr(npf, "_quotes", lambda o, c, i: quotes(o, c, i)[:-2])
    with pytest.raises(NK.NautilusRunError, match="stopped at bar 28 of 29"):
        go()
