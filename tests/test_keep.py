"""The keep order on the reference engine (``lab/runner/keep.py``; research/hold-mix-fees/PLAN.md section 15.1).

- **identity:** with no kept coin, ``dollars.simulate`` (so ``portfolio._simulate``) bit for bit, and a keep order
  that keeps nothing is its target vector bit for bit;
- **a kept coin by hand:** no fill-log row, its units cut by its fee share alone, its re-cut row;
- **what the step saw:** ``seen_value`` and ``seen_weights`` by hand, and exactly what ``decide`` was handed;
- **accounting** against the independent book of coin units and USDC (``keep.check_book``) and by the units, on drawn
  panels with continuous and with discrete prices (TESTING.md section 7, "real prices are discrete"), at zero, 1x,
  2x and a heavy cost model;
- **tamper-the-future:** every field from the cut on, the open of bar cut kept (#96) and moved too (#105);
- refusals with pinned messages, and every check firing on a broken result.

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
from test_dollars import bars_on, days, panel_on
from test_portfolio import random_panel, tamper_from

from lab.runner import dollars as DL
from lab.runner import keep as K
from lab.runner import portfolio as pf
from lab.runner.interface import validate_result
from lab.runner.reference import Costs

D = 5000.0
COSTS = Costs.from_yaml(capital_usd=D)
COSTS_2X = COSTS.stressed(2.0)
ZERO = replace(Costs.zero(), capital_usd=D)
HEAVY = Costs(pool_fee_bps=30.0, aggregator_fee_bps=10.0, gas_usd_per_trade=2.0, capital_usd=D)
MODELS = (ZERO, COSTS, COSTS_2X, HEAVY)
GAS_1 = Costs(  # gas only: one USD a leg, no rate, so a leg's cost is exactly 1
    pool_fee_bps=0.0,
    aggregator_fee_bps=0.0,
    slippage_bps=((1.0, 0.0),),
    gas_usd_per_trade=1.0,
    capital_usd=1000.0,
)
COLUMNS = ["ret", "position", "turnover", "cost", "w_BTC", "w_ETH"]
ATTRS = ("trade_returns", "orders", "order_kinds", "order_usd", "order_targets")


# ------------------------------------------------------------------------------------------------ helpers


def discrete_panel(n: int, seed: int, vols=(0.03, 0.04), gap: float = 0.01) -> pd.DataFrame:
    """Prices as real quotes have them (TESTING.md section 7): BTC to 0.1 and ETH to 0.01 USD, flat bars, closes
    that return exactly to an earlier close, and some opens that gap from the previous close."""
    rng = np.random.default_rng(seed)
    frames = {}
    index = days(n)
    for asset, start, digits, vol in (("BTC", 30_000.0, 1, vols[0]), ("ETH", 2_000.0, 2, vols[1])):
        c = [start]
        o = [start]
        for t in range(1, n):
            u = rng.random()
            if u < 0.2:
                c.append(c[-1])
            elif u < 0.3 and t >= 6:
                c.append(c[t - int(rng.integers(2, 6))])
            else:
                c.append(round(c[-1] * math.exp(rng.normal(0.0, vol)), digits))
            o.append(round(c[-2] * math.exp(rng.normal(0.0, gap)), digits) if rng.random() < 0.2 else c[-2])
        frames[asset] = bars_on(index, c, o)
    return pf.make_panel(frames, snapshot_id="discrete")


def make_plan(n: int, seed: int, share: float = 0.35, kinds=("target", "btc", "eth", "both", "none")) -> dict:
    """A seeded schedule over every close (the last included): a target vector, or a keep order keeping BTC, ETH,
    both or none. Drawn targets keep cash at 5% or more; a keep order's sent coins share half the room the kept coins
    leave, so its targets at the fill stay well under the whole wallet on these panels."""
    rng = np.random.default_rng(seed)
    out = {}
    for t in range(n):
        if rng.random() >= share:
            continue
        vec = tuple(float(x) * 0.95 for x in rng.dirichlet((1.0, 1.0, 1.0))[:2])
        out[t] = (kinds[int(rng.integers(0, len(kinds)))], vec)
    return out


MARKS = {"btc": (True, False), "eth": (False, True), "both": (True, True), "none": (False, False)}


def decider(plan: dict, record: list | None = None):
    """A decide function for either engine: a planned target vector, or a keep order whose kept coins' targets are the
    weights the step was handed and whose sent coins share half the room the kept coins leave."""

    def decide(t, w, value):
        if record is not None:
            record.append((t, w, value))
        item = plan.get(t)
        if item is None:
            return None
        kind, vec = item
        if kind == "target":
            return vec
        marks = MARKS[kind]
        room = 1.0 - sum(w[a] for a in range(2) if marks[a])
        return K.Keep(tuple(w[a] if marks[a] else vec[a] * room * 0.5 for a in range(2)), marks)

    return decide


def units_of(res: pd.DataFrame, panel: pd.DataFrame, capital: float) -> np.ndarray:
    v = capital * np.cumprod(np.concatenate(([1.0], 1.0 + res["ret"].to_numpy()[1:])))
    c = np.stack([panel[(a, "close")].to_numpy() for a in pf.ASSETS], axis=1)
    return res[["w_BTC", "w_ETH"]].to_numpy() * v[:, None] / c


def assert_identical(a: pd.DataFrame, b: pd.DataFrame, attrs=ATTRS) -> None:
    assert a.index.equals(b.index) and list(a.columns) == list(b.columns)
    for col in b.columns:
        assert a[col].to_numpy().tobytes() == b[col].to_numpy().tobytes(), col
    for key in attrs:
        assert np.asarray(a.attrs[key]).tobytes() == np.asarray(b.attrs[key]).tobytes(), key
    assert a.attrs["n_trades"] == b.attrs["n_trades"]
    pd.testing.assert_frame_equal(a.attrs["fills"], b.attrs["fills"], check_exact=True)


def hand_run():
    """The by-hand run: 1,000 USD, gas 1 USD a leg and no rate; a first buy of (0.5, 0.25) at close 0, BTC up 20% at
    close 1, then a keep order at close 1 sending BTC back to 0.5 and keeping ETH."""
    panel = panel_on([100.0, 120.0, 120.0, 120.0], [50.0, 50.0, 50.0, 50.0])
    record = []

    def decide(t, w, value):
        record.append((t, w, value))
        if t == 0:
            return (0.5, 0.25)
        if t == 1:
            return K.Keep((0.5, w[1]), (False, True))
        return None

    return panel, decide, record


@st.composite
def drawn(draw, models=MODELS):
    n = draw(st.integers(20, 90))
    seed = draw(st.integers(0, 10**6))
    discrete = draw(st.booleans())
    panel = discrete_panel(n, seed) if discrete else random_panel(n, seed, (0.04, 0.05), (0.01, 0.01))
    plan = make_plan(n, seed + 7, draw(st.sampled_from((0.2, 0.5, 0.9))))
    return panel, plan, draw(st.sampled_from(models))


# ------------------------------------------------------------------------------------------------ identity


@given(drawn())
def test_with_no_kept_coin_it_is_dollars_simulate_bit_for_bit(case):
    panel, plan, costs = case
    targets = {t: v for t, v in plan.items() if v[0] == "target"}
    ref = DL.simulate(panel, costs, decider(targets))
    res = K.simulate(panel, costs, decider(targets))
    assert_identical(res, ref)
    assert (
        not res.attrs["order_keep"].any() and (res.attrs["fill_targets"] == res.attrs["order_targets"]).all()
    )
    a = {t: ("none", v) for t, (_, v) in plan.items()}
    b = {t: ("target", tuple(x * 0.5 for x in v)) for t, (_, v) in plan.items()}
    assert_identical(K.simulate(panel, costs, decider(a)), K.simulate(panel, costs, decider(b)))


# ------------------------------------------------------------------------------------------------ by hand


def test_a_kept_coin_by_hand():
    """No fill-log row for the kept ETH; BTC's leg of exactly (0.6/1.1 - 0.5) x 1097.8 = 49.9 USD pays 1 USD; ETH's
    4.99 units fall by its share of that dollar, 0.25/1.1 of it; the cash by its own share."""
    panel, decide, _ = hand_run()
    res = K.simulate(panel, GAS_1, decide)
    fills = res.attrs["fills"]
    assert fills[["bar", "asset"]].values.tolist() == [[1, "BTC"], [1, "ETH"], [2, "BTC"]]
    assert fills["usd"].iloc[2] == pytest.approx(49.9, rel=1e-13) and fills["cost"].iloc[2] == 1.0
    assert res.attrs["orders"].tolist() == [0, 1]
    assert res.attrs["order_keep"].tolist() == [[False, False], [False, True]]
    w1 = res.attrs["seen_weights"][1]
    assert res.attrs["order_targets"].tolist() == [[0.5, 0.25], [0.5, w1[1]]]
    assert res.attrs["fill_targets"][1].tolist() == [
        0.5,
        w1[1],
    ]  # flat open: the drifted weight is the close's
    units = units_of(res, panel, 1000.0)
    assert units[1].tolist() == pytest.approx([4.99, 4.99], rel=1e-14)
    assert units[2, 1] == pytest.approx(4.99 * (1096.8 / 1097.8), rel=1e-13)
    assert units[3, 1] == units[2, 1]
    assert res["cost"].iloc[2] == pytest.approx(1.0 / 1097.8, rel=1e-13)
    rc = res.attrs["recuts"]
    assert list(rc.columns) == list(K.RECUT_COLUMNS)
    assert rc[["bar", "asset", "kept", "side"]].values.tolist() == [[2, "ETH", True, "sell"]]
    assert rc["usd"].iloc[0] == pytest.approx(0.25 / 1.1, rel=1e-13)
    assert rc["units"].iloc[0] * 50.0 == pytest.approx(rc["usd"].iloc[0], rel=1e-15)
    assert rc["ts"].iloc[0] == panel.index[2] and rc["price"].iloc[0] == 50.0
    K.check_keep(res)
    K.check_book(res, panel, GAS_1)


def test_seen_value_and_seen_weights_by_hand_and_as_handed():
    panel, decide, record = hand_run()
    res = K.simulate(panel, GAS_1, decide)
    v, w = res.attrs["seen_value"], res.attrs["seen_weights"]
    assert v[0] == 1000.0 and w[0].tolist() == [0.0, 0.0]
    assert v[1] == pytest.approx(1097.8, rel=1e-15)
    assert w[1].tolist() == pytest.approx([0.6 / 1.1, 0.25 / 1.1], rel=1e-15)
    assert v[2] == pytest.approx(1096.8, rel=1e-14) and v[3] == v[2]
    assert len(record) == 4  # the last close is asked too
    for t, (tt, ww, vv) in enumerate(record):
        assert tt == t and w[t].tolist() == list(ww) and v[t] == vv


@given(drawn())
def test_the_engine_s_value_and_weights_are_what_the_step_saw(case):
    """``seen_value[t] = seen_value[t - 1] * (1 + ret[t])`` bit for bit on any bar whose growth is in [0.5, 2] (1 +
    (g - 1) is g there), ``seen_weights`` the result's weight columns bit for bit, and both exactly what ``decide``
    was handed."""
    panel, plan, costs = case
    record = []
    res = K.simulate(panel, costs, decider(plan, record))
    v, w = res.attrs["seen_value"], res.attrs["seen_weights"]
    ret = res["ret"].to_numpy()
    assert v[0] == costs.capital_usd and w[0].tolist() == [0.0, 0.0]
    for t in range(1, len(panel)):
        if 0.5 <= 1.0 + ret[t] <= 2.0:
            assert v[t] == v[t - 1] * (1.0 + ret[t])
    assert w[1:].tobytes() == res[["w_BTC", "w_ETH"]].to_numpy()[1:].tobytes()
    assert [r[0] for r in record] == list(range(len(panel)))
    assert np.asarray([r[1] for r in record]).tobytes() == w.tobytes()
    assert np.asarray([r[2] for r in record]).tobytes() == v.tobytes()


def test_a_keep_order_that_keeps_everything_or_holds_nothing_fills_nothing():
    panel = panel_on([100.0] * 5, [50.0] * 5)

    def decide(t, w, value):
        if t == 0:
            return K.Keep((0.0, 0.5), (True, False))  # BTC kept at 0 units: it stays 0, ETH is bought
        return K.Keep((w[0], w[1]), (True, True)) if t == 1 else None

    res = K.simulate(panel, GAS_1, decide)
    assert res.attrs["orders"].tolist() == [0, 1]
    assert res.attrs["fills"]["bar"].tolist() == [1] and res.attrs["fills"]["asset"].tolist() == ["ETH"]
    assert res["w_BTC"].tolist() == [0.0] * 5 and res["turnover"].iloc[2] == 0.0
    assert res.attrs["recuts"].empty  # BTC held nothing; nothing filled at bar 2
    assert res.attrs["fill_targets"][0].tolist() == [0.0, 0.5]
    K.check_keep(res)
    K.check_book(res, panel, GAS_1)


# ------------------------------------------------------------------------------------------------ accounting


def assert_kept_coins_pay_their_share(res: pd.DataFrame, panel: pd.DataFrame, capital: float, tol=1e-12):
    """On every fill row, a kept coin's units fall by exactly its share of the fill's costs (units x cost), it has
    no fill-log row, and its re-cut row is that share in USD at the open."""
    units = units_of(res, panel, capital)
    v = capital * np.cumprod(np.concatenate(([1.0], 1.0 + res["ret"].to_numpy()[1:])))
    fills = set(zip(res.attrs["fills"]["bar"].tolist(), res.attrs["fills"]["asset"].tolist(), strict=True))
    rc = {
        (b, a): u
        for b, a, u in zip(
            res.attrs["recuts"]["bar"], res.attrs["recuts"]["asset"], res.attrs["recuts"]["usd"], strict=True
        )
    }
    cost = res["cost"].to_numpy()
    for t, marks in zip(res.attrs["orders"].tolist(), res.attrs["order_keep"].tolist(), strict=True):
        row = t + 1
        if res["turnover"].iloc[row] == 0.0:
            continue
        for a, asset in enumerate(pf.ASSETS):
            if not marks[a]:
                continue
            assert (row, asset) not in fills
            o = panel[(asset, "open")].iloc[row]
            assert abs(units[row, a] - units[row - 1, a] * (1.0 - cost[row])) * o <= tol * v[row - 1]
            share = units[row - 1, a] * o * cost[row]
            assert abs(rc.get((row, asset), 0.0) - share) <= tol * v[row - 1]


@given(drawn())
@example((random_panel(80, 5, (0.04, 0.05), (0.01, 0.01)), make_plan(80, 12, 0.9), HEAVY))
@example((discrete_panel(80, 21), make_plan(80, 22, 0.9), COSTS_2X))
def test_accounting_equals_an_independent_book_of_coin_units_and_cash(case):
    panel, plan, costs = case
    res = K.simulate(panel, costs, decider(plan))
    validate_result(res, panel)
    K.check_book(res, panel, costs)
    K.check_keep(res)
    assert_kept_coins_pay_their_share(res, panel, costs.capital_usd)
    assert len(res.attrs["order_keep"]) == len(res.attrs["orders"]) == len(res.attrs["fill_targets"])


def test_the_drawn_cases_reach_kept_coins_and_re_cuts():
    """The accounting property's own examples hold kept coins with units, and re-cut rows (so it tests them)."""
    res = K.simulate(discrete_panel(80, 21), COSTS_2X, decider(make_plan(80, 22, 0.9)))
    kept = res.attrs["order_keep"]
    assert kept[:, 0].sum() >= 3 and kept[:, 1].sum() >= 3
    assert (res.attrs["recuts"]["kept"]).sum() >= 4
    panel = discrete_panel(80, 21)
    flat = (panel[("BTC", "close")].diff() == 0.0).sum()
    back = sum(
        panel[("BTC", "close")].iloc[t] in set(panel[("BTC", "close")].iloc[: t - 1]) for t in range(2, 80)
    )
    assert flat >= 8 and back >= 10  # discrete prices: flat bars and exact returns to an earlier close


# ------------------------------------------------------------------------------------------------ tamper


def tamper_open_too(panel: pd.DataFrame, cut: int, seed: int) -> pd.DataFrame:
    """``tamper_from`` and each coin's open of bar ``cut`` too (#105), its high and low widened to hold it."""
    other = tamper_from(panel, cut, seed)
    rng = np.random.default_rng(seed + 1)
    frames = {}
    for a in pf.ASSETS:
        frame = other[a].copy()
        o, h, lo = (frame[f].to_numpy(dtype=float, copy=True) for f in ("open", "high", "low"))
        o[cut] *= float(np.exp(rng.normal(0.0, 0.2)))
        h[cut], lo[cut] = max(h[cut], o[cut]), min(lo[cut], o[cut])
        frame["open"], frame["high"], frame["low"] = o, h, lo
        frames[a] = frame
    return pf.make_panel(frames, snapshot_id=panel.attrs["snapshot_id"])


def before_cut(res: pd.DataFrame, cut: int, filled: int) -> tuple:
    """What was decided at closes before ``cut`` and filled on bars before ``filled``: the orders with their
    targets and marks, what the step saw, the legs and the re-cuts."""
    at = res.attrs["orders"] < cut
    f, rc = res.attrs["fills"], res.attrs["recuts"]
    return (
        res.attrs["orders"][at].tolist(),
        res.attrs["order_targets"][at].tobytes(),
        res.attrs["order_keep"][at].tobytes(),
        res.attrs["seen_value"][:cut].tobytes(),
        res.attrs["seen_weights"][:cut].tobytes(),
        f[f["bar"] < filled].to_numpy().tolist(),
        rc[rc["bar"] < filled].drop(columns="ts").to_numpy().tolist(),
        res.attrs["fill_targets"][res.attrs["orders"] < filled - 1].tobytes(),
    )


def tamper_check(simulate, panel, plan, costs, cut, seed, open_too) -> None:
    res = simulate(panel, costs, decider(plan))
    other_panel = (tamper_open_too if open_too else tamper_from)(panel, cut, seed)
    other = simulate(other_panel, costs, decider(plan))
    for col in COLUMNS:
        assert np.array_equal(res[col].to_numpy()[:cut], other[col].to_numpy()[:cut]), col
    filled = cut if open_too else cut + 1
    assert before_cut(res, cut, filled) == before_cut(other, cut, filled)


@given(drawn(), st.floats(0.1, 0.95), st.booleans())
def test_no_look_ahead(case, frac, open_too):
    panel, plan, costs = case
    cut = max(1, min(len(panel) - 2, int(frac * len(panel))))
    tamper_check(K.simulate, panel, plan, costs, cut, 7, open_too)


# ------------------------------------------------------------------------------------------------ refusals


@pytest.mark.parametrize(
    ("targets", "keep", "match"),
    [
        ((0.5,), (True, False), "targets must be 2 finite numbers in \\[0, 1\\]"),
        ((0.5, math.nan), (True, False), "targets must be 2 finite numbers"),
        ((0.5, 1.5), (True, False), "targets must be 2 finite numbers"),
        ((-0.1, 0.5), (True, False), "targets must be 2 finite numbers"),
        ((True, 0.5), (True, False), "targets must be 2 finite numbers"),
        (np.array([0.5, 0.2]), (True, False), "targets must be 2 finite numbers"),
        ((0.6, 0.5), (True, False), "targets must sum to at most 1"),
        ((0.5, 0.2), (1, 0), "keep must be 2 bools"),
        ((0.5, 0.2), (True,), "keep must be 2 bools"),
        ((0.5, 0.2), "ab", "keep must be 2 bools"),
    ],
)
def test_a_bad_keep_order_is_refused(targets, keep, match):
    with pytest.raises(ValueError, match=match):
        K.Keep(targets, keep)


def test_a_keep_order_is_normalised_to_floats_and_bools():
    order = K.Keep((np.float64(0.25), 0), (np.bool_(True), False))
    assert order.targets == (0.25, 0.0) and type(order.targets[1]) is float
    assert order.keep == (True, False) and type(order.keep[0]) is bool


def test_a_dollar_order_is_refused():
    panel = panel_on([100.0] * 4, [50.0] * 4)
    with pytest.raises(ValueError, match="a dollar order is not a keep engine order"):
        K.simulate(panel, GAS_1, lambda t, w, v: DL.Dollars(usd=(10.0, 0.0), targets=(0.01, 0.0)))


def above_wallet_panel() -> pd.DataFrame:
    """BTC opens at three times its close: a kept BTC at 60% drifts to 1.8 / 2.2 of the wallet at the open."""
    index = days(4)
    btc = bars_on(index, [100.0, 100.0, 300.0, 300.0], [100.0, 100.0, 300.0, 300.0])
    eth = bars_on(index, [50.0] * 4)
    return pf.make_panel({"BTC": btc, "ETH": eth}, snapshot_id="hand")


def above_wallet_decide(t, w, value):
    if t == 0:
        return (0.6, 0.0)
    return K.Keep((w[0], 0.39), (True, False)) if t == 1 else None


def test_targets_at_the_fill_above_the_whole_wallet_are_refused():
    with pytest.raises(
        ValueError, match=r"a keep order's targets at the fill on 2020-01-08 00:00:00\+00:00 sum to "
    ):
        K.simulate(above_wallet_panel(), GAS_1, above_wallet_decide)


def test_a_fill_that_costs_the_whole_wallet_raises_portfolio_s_message():
    panel = panel_on([100.0] * 4, [50.0] * 4)
    with pytest.raises(ValueError, match="cannot pay them"):
        K.simulate(panel, replace(GAS_1, capital_usd=0.9), lambda t, w, v: K.Keep((0.5, 0.0), (False, True)))


# ------------------------------------------------------------------------------------------------ checks fire


def broken(res: pd.DataFrame, **attrs) -> pd.DataFrame:
    out = res.copy()
    out.attrs = {k: (v.copy() if hasattr(v, "copy") else v) for k, v in res.attrs.items()}
    out.attrs.update(attrs)
    return out


def test_check_keep_and_check_book_fire_on_a_broken_result():
    panel, decide, _ = hand_run()
    res = K.simulate(panel, GAS_1, decide)
    targets = res.attrs["order_targets"].copy()
    targets[1, 1] = np.nextafter(targets[1, 1], 1.0)
    with pytest.raises(
        K.ConsistencyError, match="close 1: the kept ETH's target .* is not the weight the step saw"
    ):
        K.check_keep(broken(res, order_targets=targets))
    fills = res.attrs["fills"]
    extra = pd.concat([fills, fills.iloc[[2]].assign(asset="ETH")], ignore_index=True)
    with pytest.raises(K.ConsistencyError, match="row 2: the kept ETH was swapped"):
        K.check_keep(broken(res, fills=extra))
    with pytest.raises(K.ConsistencyError, match="the kept ETH has a leg on row 2"):
        K.check_book(broken(res, fills=extra), panel, GAS_1)
    moved = fills.copy()
    moved.loc[2, "usd"] += 1e-6
    with pytest.raises(K.ConsistencyError, match="the leg of BTC on row 2 differs from the book's"):
        K.check_book(broken(res, fills=moved), panel, GAS_1)
    with pytest.raises(K.ConsistencyError, match="a fill row follows no order"):
        K.check_book(broken(res, fills=fills.iloc[:2]), panel, GAS_1)
    early = broken(res, orders=np.asarray([0, 2]))
    with pytest.raises(K.ConsistencyError, match="a fill row follows no order"):
        K.check_book(early, panel, GAS_1)
    r = res.copy()
    r.attrs = res.attrs
    r.loc[r.index[2], "ret"] += 1e-9
    with pytest.raises(K.ConsistencyError, match="the return or value on row 2 differs"):
        K.check_book(r, panel, GAS_1)
    w = res.copy()
    w.attrs = res.attrs
    w.loc[w.index[3], "w_ETH"] += 1e-9
    with pytest.raises(K.ConsistencyError, match="the weights on row 3 differ"):
        K.check_book(w, panel, GAS_1)
    for key, bump in (("seen_value", 1e-9), ("seen_weights", 1e-9)):
        seen = res.attrs[key].copy()
        seen[2] = seen[2] * (1.0 + bump) + bump
        with pytest.raises(K.ConsistencyError, match="what the step saw at close 2 is not the book's"):
            K.check_book(broken(res, **{key: seen}), panel, GAS_1)
    zero = res.attrs["seen_value"].copy()
    zero[0] = 999.0
    with pytest.raises(K.ConsistencyError, match="what the step saw at close 0"):
        K.check_book(broken(res, seen_value=zero), panel, GAS_1)
