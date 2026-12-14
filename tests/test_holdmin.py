"""The hold-mix tool with the app's 10 USD minimum per swap, its checks and measures, and the hold-mix-fees study's
decision rules (``lab/runner/holdmin.py``; research/hold-mix-fees/PLAN.md sections 4, 8, 9, 12.5 and the 15.2 test
list). Synthetic data, hand-built paths and hand-made run tables only; no catalog read."""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from test_holdmix import (
    I_DEFAULT,
    LIMIT_ONLY,
    RUNS,
    STARS_2,
    described_table,
    fake_bundle,
    flat,
    limit_table,
    params,
    path_panel,
    put,
)
from test_nautilus_keep import assert_parity
from test_portfolio import random_panel, tamper_from

from lab.runner import dipsteady as DS
from lab.runner import holdmin as M
from lab.runner import holdmix as H
from lab.runner import keep as K
from lab.runner import nautilus_keep as NK
from lab.runner.reference import Costs

COSTS = Costs.from_yaml(capital_usd=500.0)
WALLET = {book: Costs.from_yaml(capital_usd=book) for book in (500.0, 5000.0, 50000.0)}
ZERO = replace(Costs.zero(), capital_usd=640.0)
DAY_US = H.DAY_US
TIMES = [k * DAY_US for k in range(400)]
ATTRS = ("orders", "reasons", "in_wait", "held", "order_keep", "order_forced", "below_min")


def step_for(
    w_btc, w_eth, band, wait=1, *, reset=None, m=10.0, steady=True, first_buy_waits=None
) -> M.HoldMinStep:
    p = params(w_btc, w_eth, band, wait, steady=steady, reset=reset, first_buy_waits=first_buy_waits)
    return M.HoldMinStep(M._params(p), TIMES, m)


def started(step: M.HoldMinStep, value=1000.0) -> M.HoldMinStep:
    assert step.decide(0, (0.0, 0.0), value) == step.targets
    return step


def run_min(p, panel, costs=COSTS, m=M.MIN_SWAP_USD):
    res = M.hold_mix_min(p, panel, costs, min_swap_usd=m)
    M.check_min(res, p)
    K.check_keep(res)
    return res


def same_decisions(a: pd.DataFrame, b: pd.DataFrame) -> bool:
    for key in ATTRS:
        x, y = np.asarray(a.attrs[key]), np.asarray(b.attrs[key])
        if x.shape != y.shape or not (x.tolist() == y.tolist()):
            return False
    x, y = np.asarray(a.attrs["order_targets"]), np.asarray(b.attrs["order_targets"])
    return x.shape == y.shape and bool(
        np.all(np.abs(x - y) <= NK.TOL)
    )  # a kept coin is kept at the w its engine handed


# ------------------------------------------------------------------------------------------- pinned values


def test_the_minimum_is_the_app_s_and_dipsteady_s():
    assert M.MIN_SWAP_USD == DS.MIN_SWAP_USD == 10.0
    assert M.OFFERED_BANDS == (0.30, 0.50) and M.APP_LABELS == ("1", "2", "4", "8", "none")
    assert M.BRACKETS == {"up to 5,000 USD": (500.0, 5000.0), "above 5,000 USD": (15000.0, 50000.0)}
    assert M.WALLETS == (500.0, 5000.0, 15000.0, 50000.0)
    assert set(M.READINGS_PINNED) >= {"nominal_swap", "forced", "check_min", "rule_D", "label_order"}


@pytest.mark.parametrize("bad", [-1.0, math.inf, math.nan, True, "10"])
def test_a_bad_minimum_is_refused(bad):
    with pytest.raises(ValueError, match="min_swap_usd must be a finite number >= 0"):
        M.HoldMinStep(M._params(params(0.25, 0.25, 0.05, steady=True)), TIMES, bad)


# ------------------------------------------------------------------------------- 4.3 edge cases, by hand


def test_the_10_usd_line_on_exact_binaries():
    """V = 640 and a BTC weight 0.015625 under its target 0.25: u = 10.0 exactly, sent (band order); one ulp
    closer to the target, u is under 10: the coin is kept if another coin sends, else the close is below the
    minimum."""
    w = 0.25 - 0.015625
    assert abs(0.25 - w) * 640.0 == 10.0
    s = started(step_for(0.25, 0.25, 0.05))
    assert s.decide(1, (w, 0.25), 640.0) == (0.25, 0.25) and s.records[1]["reason"] == "band"
    closer = np.nextafter(w, 1.0)
    assert abs(0.25 - closer) * 640.0 < 10.0
    s = started(step_for(0.25, 0.25, 0.05))
    assert s.decide(1, (closer, 0.25), 640.0) is None and s.below == [1] and 1 not in s.records
    s = started(step_for(0.25, 0.25, 0.05))
    order = s.decide(1, (closer, 0.35), 640.0)  # ETH out of band with u = 64: it sends, BTC is kept
    assert isinstance(order, K.Keep) and order.keep == (True, False) and order.targets == (closer, 0.25)
    assert order.targets[0] == closer  # the kept coin's nominal target is exactly the weight handed


def test_the_first_buy_sends_a_coin_whose_swap_is_exactly_10_usd():
    """At close 0 the swaps are T x V: at V = 40 USD, (0.25, 0.25) gives exactly 10.0 USD a coin, both sent; one
    ulp of wallet less gives under 10 a coin: no first buy. (0.25, 0.125) at 40 USD sends BTC's 10 USD and keeps
    ETH's 5 USD in USDC (its nominal target the weight 0 it was handed)."""
    assert 0.25 * 40.0 == 10.0 and 0.25 * np.nextafter(40.0, 0.0) < 10.0
    s = step_for(0.25, 0.25, 0.05)
    assert s.decide(0, (0.0, 0.0), 40.0) == (0.25, 0.25) and s.records[0]["reason"] == "first"
    assert step_for(0.25, 0.25, 0.05).decide(0, (0.0, 0.0), np.nextafter(40.0, 0.0)) is None
    order = step_for(0.25, 0.125, 0.05).decide(0, (0.0, 0.0), 40.0)
    assert isinstance(order, K.Keep) and order.targets == (0.25, 0.0) and order.keep == (False, True)


def test_the_250_usd_example_forces_the_kept_coin_and_a_keeping_that_passes_keeps_it():
    """PLAN.md 4.3: the 78% mix (0.39, 0.39), band 30%, 250 USD: BTC at 27% sends 30 USD; ETH at 42% would keep
    7.5 USD, but (0.39, 0.42) leaves 19% cash, under 20% + h: ETH is forced (the full vector). With ETH at 37% (5
    USD) keeping passes check_targets and ETH is kept."""
    s = started(step_for(0.39, 0.39, 0.30), 250.0)
    assert s.swaps((0.27, 0.42), 250.0) == pytest.approx([30.0, 7.5])
    assert s.decide(1, (0.27, 0.42), 250.0) == (0.39, 0.39)
    assert s.records[1] == {"reason": "band", "in_wait": False, "forced": (False, True)}
    s = started(step_for(0.39, 0.39, 0.30), 250.0)
    order = s.decide(1, (0.27, 0.37), 250.0)
    assert isinstance(order, K.Keep) and order.targets == (0.39, 0.37) and order.keep == (False, True)
    assert s.records[1]["forced"] == (False, False)


def test_a_band_break_under_the_minimum_with_a_reset_due_is_a_reset():
    s = started(step_for(0.25, 0.25, 0.05, reset=30))
    w = (
        0.25 - 0.015,
        0.25 + 0.02,
    )  # BTC out of band (0.015 > 0.0125) with u = 6; ETH out with u = 8: both small
    assert s.decide(29, w, 400.0) is None and s.below == [29]  # no reset due yet: below the minimum
    w2 = (0.25 - 0.015, 0.25 + 0.01)  # ETH in band, u = 4; BTC out, u = 6; a reset due needs some u >= 10
    assert s.decide(30, w2, 400.0) is None and s.below == [29, 30]
    w3 = (0.25 - 0.015, 0.25 + 0.012)  # BTC out (u 15 at 1000 USD): a band order, before the reset
    assert s.decide(31, w3, 1000.0) is not None and s.records[31]["reason"] == "band"
    s = started(step_for(0.25, 0.25, 0.05, reset=30))
    w4 = (0.25 - 0.012, 0.25 + 0.0)  # BTC in band (0.012 < 0.0125) with u = 12: only a reset can send it
    assert s.decide(30, w4, 1000.0) == (0.25, 0.25) and s.records[30]["reason"] == "reset"


def test_no_first_buy_means_no_order_ever_and_every_out_of_band_close_is_below_the_minimum():
    p = params(0.39, 0.39, 0.30, 1, steady=True)
    panel = path_panel(flat(20), flat(20))
    res = run_min(p, panel, replace(Costs.from_yaml(), capital_usd=20.0))  # u = 7.8 a coin at close 0
    assert res.attrs["orders"].tolist() == [] and res.attrs["below_min"].tolist() == list(range(1, 19))
    assert (res[["w_BTC", "w_ETH"]].to_numpy() == 0.0).all()
    s = M.HoldMinStep(M._params(params(0.0, 0.0, 0.30, 1, steady=True)), TIMES, 0.0)
    assert (
        s.decide(0, (0.0, 0.0), 1000.0) is None
    )  # targets with no coin above 0: no first buy at m = 0 either


def test_a_coin_with_target_0_is_never_sent_kept_or_counted():
    p = params(0.5, 0.0, 0.05, 1, steady=True)
    res = run_min(p, random_panel(200, 3), COSTS)
    assert len(res.attrs["orders"]) > 3
    assert (
        not np.asarray(res.attrs["order_keep"])[:, 1].any()
        and not np.asarray(res.attrs["order_forced"])[:, 1].any()
    )
    assert (res["w_ETH"].to_numpy() == 0.0).all()
    assert not (res.attrs["fills"]["asset"] == "ETH").any()


def test_a_limit_breach_is_sent_whole_with_legs_of_any_size_and_restarts_the_wait():
    s = started(step_for(0.39, 0.19, 0.30, 15))
    assert s.decide(1, (0.605, 0.19), 600.0) == (0.39, 0.19)  # BTC above 60%: every leg, whatever its size
    assert s.records[1] == {"reason": "limit", "in_wait": False, "forced": (False, False)}
    assert s.decide(3, (0.39, 0.25), 600.0) is None and s.held == [3]  # a band break inside the wait is held
    assert s.decide(4, (0.61, 0.19), 600.0) == (0.39, 0.19) and s.records[4]["in_wait"] is True


def test_with_first_buy_waits_the_first_buy_starts_the_wait():
    s = started(step_for(0.25, 0.25, 0.05, 15, first_buy_waits=True))
    assert s.decide(5, (0.10, 0.25), 1000.0) is None and s.held == [5]
    s = started(step_for(0.25, 0.25, 0.05, 15))
    assert s.decide(5, (0.10, 0.25), 1000.0) == (0.25, 0.25)


def test_a_decision_at_the_last_close_is_not_listed():
    s = M.HoldMinStep(M._params(params(0.25, 0.25, 0.05, 15, steady=True)), TIMES[:4], 10.0)
    started(s)
    assert s.decide(1, (0.10, 0.25), 1000.0) == (0.25, 0.25)
    assert s.decide(3, (0.10, 0.25), 1000.0) is None and s.held == []  # inside the wait, at the last close
    assert s.decide(3, (0.24, 0.25), 1.0) is None and s.below == []  # below the minimum, at the last close


def test_a_close_below_the_minimum_inside_a_wait_is_listed_and_not_held():
    """4.3: a close below the minimum is recorded whether or not a wait runs (code review of the build, finding 5).
    A band order at close 1 starts a 15-day wait; at close 3 BTC is out of band (0.015 > 0.0125) with u = 6 USD at
    400 USD: below the minimum, never held. The same weights at 1,000 USD (u = 15) are a band break held by the
    wait."""
    s = started(step_for(0.25, 0.25, 0.05, 15))
    assert s.decide(1, (0.10, 0.25), 1000.0) == (0.25, 0.25) and s.records[1]["reason"] == "band"
    w = (0.25 - 0.015, 0.25)
    assert abs(0.25 - w[0]) * 400.0 < 10.0 and s.clock["wait"] == TIMES[1]
    assert s.decide(3, w, 400.0) is None and s.below == [3] and s.held == []
    assert s.decide(4, w, 1000.0) is None and s.held == [4] and s.below == [3]
    p = params(0.25, 0.25, 0.05, 15, steady=True)  # on a run: a close below the minimum inside the wait
    btc = [100.0, 100.0, 60.0, 60.0, 66.0, 66.0, 66.0, 66.0]
    res = run_min(p, path_panel(btc, flat(8)), replace(Costs.zero(), capital_usd=400.0))
    a = res.attrs
    assert a["orders"].tolist() == [0, 2] and a["reasons"].tolist() == ["first", "band"]
    w4, v4 = np.asarray(a["seen_weights"])[4], float(a["seen_value"][4])
    assert abs(0.25 - w4[0]) > 0.0125 and abs(0.25 - w4[0]) * v4 < 10.0  # out of band, under the minimum
    assert a["below_min"].tolist() == [4, 5, 6] and a["held"].tolist() == []


def test_touch_the_present_the_weight_handed_at_close_t_decides():
    a, b = started(step_for(0.25, 0.25, 0.05)), started(step_for(0.25, 0.25, 0.05))
    assert a.decide(1, (0.20, 0.25), 1000.0) == (0.25, 0.25)
    assert b.decide(1, (0.245, 0.25), 1000.0) is None and b.below == []  # in band: nothing


# ------------------------------------------------------------------------- identity with hold_mix at m = 0


MIX = st.sampled_from([m for m in H.MIXES if max(m[0] * m[1], m[0] * (1 - m[1])) > 0])
CAP = st.sampled_from(H.CAPS)


@given(
    seed=st.integers(0, 10_000),
    mix=MIX,
    band=st.sampled_from(H.BANDS),
    cap=CAP,
    reset=st.sampled_from([None, 30, 365]),
    first_buy_waits=st.booleans(),
    book=st.sampled_from([500.0, 5000.0]),
)
@example(seed=1, mix=(0.78, 0.5), band=0.05, cap=None, reset=30, first_buy_waits=False, book=500.0)
def test_with_no_minimum_it_is_hold_mix_bit_for_bit(seed, mix, band, cap, reset, first_buy_waits, book):
    panel = random_panel(200, seed)
    t = H.mix_targets(*mix)
    p = params(*t, band, H.wait_days(cap), steady=True, reset=reset, first_buy_waits=first_buy_waits)
    costs = WALLET[book]
    mine = M.hold_mix_min(p, panel, costs, min_swap_usd=0.0)
    theirs = H.hold_mix(p, panel, costs)
    for col in theirs.columns:
        assert mine[col].to_numpy().tobytes() == theirs[col].to_numpy().tobytes()
    for key in ("orders", "trade_returns", "reasons", "in_wait", "held"):
        assert np.asarray(mine.attrs[key]).tolist() == np.asarray(theirs.attrs[key]).tolist()
    assert (
        mine.attrs["fills"].equals(theirs.attrs["fills"])
        and mine.attrs["n_trades"] == theirs.attrs["n_trades"]
    )
    assert not np.asarray(mine.attrs["order_keep"]).any() and mine.attrs["below_min"].tolist() == []
    M.check_min(mine, p)
    assert H.path_hash(mine) == H.path_hash(theirs)


@given(seed=st.integers(0, 10_000), mix=MIX, band=st.sampled_from(H.BANDS), cap=CAP)
def test_paths_are_equal_across_costs_and_wallets_where_the_minimum_never_acts(seed, mix, band, cap):
    panel = random_panel(150, seed)
    p = params(*H.mix_targets(*mix), band, H.wait_days(cap), steady=True)
    hashes = {}
    for book in (500.0, 5000.0, 50000.0):
        for costs in (WALLET[book], WALLET[book].stressed()):
            res = run_min(p, panel, costs)
            if not M.acted(res):
                hashes[(book, costs.gas_usd_per_trade)] = M.path_hash(res)
    assert len(set(hashes.values())) <= 1


def test_the_minimum_acts_at_500_usd_and_moves_the_path():
    panel = random_panel(365, 21)
    p = params(0.5, 0.25, 0.05, 1, steady=True)
    small, big = run_min(p, panel, WALLET[500.0]), run_min(p, panel, WALLET[50000.0])
    assert M.acted(small) and len(small.attrs["below_min"]) > len(big.attrs["below_min"])
    assert M.path_hash(small) != M.path_hash(big)
    assert np.asarray(small.attrs["order_keep"]).any() and len(small.attrs["below_min"]) > 0


def test_the_path_hash_covers_kept_forced_and_below_minimum_closes():
    panel = random_panel(365, 21)
    res = run_min(params(0.5, 0.25, 0.05, 1, steady=True), panel, WALLET[500.0])
    base = M.path_hash(res)
    assert base == M.path_hash(res)
    for key in ("order_keep", "order_forced"):
        broken = res.copy()
        broken.attrs = dict(res.attrs)
        x = np.asarray(res.attrs[key], dtype=bool).copy()
        x[0, 0] = not x[0, 0]
        broken.attrs[key] = x
        assert M.path_hash(broken) != base
    broken = res.copy()
    broken.attrs = {**res.attrs, "below_min": res.attrs["below_min"][1:]}
    assert M.path_hash(broken) != base


# ----------------------------------------------------------------------------------- tamper the future


def anchors(res: pd.DataFrame) -> list[int]:
    a = res.attrs
    orders = np.asarray(a["orders"]).tolist()
    keep = np.asarray(a["order_keep"], dtype=bool).any(axis=1)
    picks = [orders[i] for i in range(len(orders)) if keep[i] or a["reasons"][i] == "limit"]
    picks += np.asarray(a["below_min"]).tolist()[:3] + orders[1:3]
    return sorted({c for t in picks for c in (t, t + 1) if 1 <= c < len(res) - 1})


@pytest.mark.parametrize("book", [500.0, 5000.0])
def test_no_look_ahead_at_every_anchor_of_a_busy_run(book):
    panel = random_panel(300, 8, vols=(0.06, 0.07))
    p = params(0.5, 0.25, 0.05, 4, steady=True, reset=60)
    res = run_min(p, panel, WALLET[book])
    cuts = anchors(res)
    assert len(cuts) >= 6
    for cut in cuts[:: max(1, len(cuts) // 12)]:
        other = run_min(p, tamper_from(panel, cut, seed=cut), WALLET[book])
        orders = [t for t in res.attrs["orders"].tolist() if t < cut]
        k = len(orders)
        assert other.attrs["orders"].tolist()[:k] == orders
        for key in ("reasons", "in_wait", "order_keep", "order_forced", "order_targets"):
            assert np.asarray(other.attrs[key])[:k].tolist() == np.asarray(res.attrs[key])[:k].tolist()
        for key in ("below_min", "held"):
            mine = [t for t in res.attrs[key].tolist() if t < cut]
            assert [t for t in other.attrs[key].tolist() if t < cut] == mine
        rows = slice(0, cut)
        assert res[["ret", "w_BTC", "w_ETH"]].iloc[rows].equals(other[["ret", "w_BTC", "w_ETH"]].iloc[rows])
        assert (
            np.asarray(res.attrs["seen_value"])[:cut].tolist()
            == np.asarray(other.attrs["seen_value"])[:cut].tolist()
        )


# --------------------------------------------------------------------------------------- NautilusTrader


@given(
    seed=st.integers(0, 5_000),
    mix=MIX,
    band=st.sampled_from(M.OFFERED_BANDS + (0.05,)),
    book=st.sampled_from([500.0, 5000.0]),
)
@example(seed=21, mix=(0.78, 0.5), band=0.05, book=500.0)
def test_nautilus_decides_as_the_reference_on_drawn_panels(seed, mix, band, book):
    panel = random_panel(120, seed)
    p = params(*H.mix_targets(*mix), band, 1, steady=True)
    ref = M.hold_mix_min(p, panel, WALLET[book])
    nt = NK.run(M.hold_mix_min, p, panel, WALLET[book])
    assert same_decisions(ref, nt)
    assert_parity(ref, nt, panel, book)
    M.check_min(nt, p)  # from what NautilusTrader handed the step (12 decimals)
    K.check_keep(nt)


def test_nautilus_decides_as_the_reference_on_a_busy_run():
    panel = random_panel(365, 21)
    p = params(0.5, 0.25, 0.05, 1, steady=True, reset=30)
    ref = M.hold_mix_min(p, panel, WALLET[500.0])
    nt = NK.run(M.hold_mix_min, p, panel, WALLET[500.0])
    assert np.asarray(ref.attrs["order_keep"]).any() and len(ref.attrs["below_min"])
    assert same_decisions(ref, nt)
    assert_parity(ref, nt, panel, 500.0)
    M.check_min(nt, p)


# ------------------------------------------------------------------------------------- the minimum check


def busy():
    panel = random_panel(365, 21)
    p = params(0.5, 0.25, 0.05, 1, steady=True, reset=30)
    return p, run_min(p, panel, WALLET[500.0])


def broken(res, **changes) -> pd.DataFrame:
    out = res.copy()
    out.attrs = {**res.attrs, **changes}
    return out


def test_check_min_reads_what_the_step_was_handed_not_the_result_s_columns():
    p, res = busy()
    fiddled = res.copy()
    fiddled.attrs = dict(res.attrs)
    fiddled["w_BTC"] = 0.0
    M.check_min(fiddled, p)  # the columns are never read
    i = int(np.flatnonzero(np.asarray(res.attrs["order_keep"]).any(axis=1))[0])
    t = int(res.attrs["orders"][i])
    v = np.asarray(res.attrs["seen_value"], dtype=float).copy()
    v[t] *= 100.0  # the kept coin's swap would now be big enough: the rule sends it
    with pytest.raises(H.ConsistencyError, match="minimum check"):
        M.check_min(broken(res, seen_value=v), p)
    w = np.asarray(res.attrs["seen_weights"], dtype=float).round(2)  # values recomputed at two decimals
    with pytest.raises(H.ConsistencyError, match="minimum check"):
        M.check_min(broken(res, seen_weights=w), p)


def _flip(x, i, c=None):
    y = np.asarray(x).copy()
    if c is None:
        y[i] = not y[i] if y.dtype == bool else y[i]
    else:
        y[i, c] = not y[i, c]
    return y


def test_check_min_fires_on_each_kind_of_broken_result():
    p, res = busy()
    a = res.attrs
    keep = np.asarray(a["order_keep"], dtype=bool)
    i = int(np.flatnonzero(keep.any(axis=1))[0])
    c = int(np.flatnonzero(keep[i])[0])
    band_i = int(np.flatnonzero((np.asarray(a["reasons"]) == "band") & ~keep.any(axis=1))[0])
    reasons = np.asarray(a["reasons"], dtype=object).copy()
    reasons[band_i] = "reset"
    targets = np.asarray(a["order_targets"], dtype=float).copy()
    targets[i, c] += 1e-9
    cases = {
        "a reason": {"reasons": reasons},
        "an in-wait flag": {"in_wait": _flip(a["in_wait"], 1)},
        "a kept mark": {"order_keep": _flip(keep, i, c)},
        "a forced mark": {"order_forced": _flip(a["order_forced"], i, c)},
        "a nominal target": {"order_targets": targets},
        "a held close added": {"held": np.asarray([int(a["below_min"][0])])},
        "a below-min close dropped": {"below_min": np.asarray(a["below_min"])[1:]},
        "a below-min close at the last close": {"below_min": np.asarray([len(res) - 1])},
        "short seen values": {"seen_value": np.asarray(a["seen_value"])[:-1]},
        "reasons not aligned": {"reasons": reasons[:-1]},
        "an order dropped": {
            "orders": np.asarray(a["orders"])[1:],
            "reasons": reasons[1:],
            "in_wait": np.asarray(a["in_wait"])[1:],
            "order_keep": keep[1:],
            "order_forced": np.asarray(a["order_forced"])[1:],
            "order_targets": np.asarray(a["order_targets"])[1:],
        },
    }
    for name, change in cases.items():
        with pytest.raises(H.ConsistencyError, match="minimum check"):
            M.check_min(broken(res, **change), p)
        assert name


def _fake(orders, reasons, keep, forced, targets, *, n=5, w=None, v=None, in_wait=None):
    index = pd.DatetimeIndex([pd.Timestamp("2020-01-01", tz="UTC") + pd.Timedelta(days=d) for d in range(n)])
    frame = pd.DataFrame({"ret": np.zeros(n)}, index=index)
    k = len(orders)
    frame.attrs = {
        "orders": np.asarray(orders, dtype=np.int64),
        "reasons": np.asarray(reasons, dtype=object),
        "in_wait": np.asarray(in_wait or [False] * k, dtype=bool),
        "order_keep": np.asarray(keep, dtype=bool).reshape(k, 2),
        "order_forced": np.asarray(forced, dtype=bool).reshape(k, 2),
        "order_targets": np.asarray(targets, dtype=float).reshape(k, 2),
        "held": np.asarray([], dtype=np.int64),
        "below_min": np.asarray([], dtype=np.int64),
        "seen_value": np.asarray(v or [1000.0] * n),
        "seen_weights": np.asarray(w or [(0.0, 0.0)] * n),
        "min_swap_usd": 10.0,
    }
    return frame


def test_check_min_s_explicit_invariants_fire_on_hand_made_results(monkeypatch):
    """The invariants hold whatever the replay says: with the replay made to agree (a step that echoes the result),
    each broken invariant still fails."""
    p = params(0.39, 0.39, 0.30, 1, steady=True)
    t = (0.39, 0.39)
    with pytest.raises(H.ConsistencyError, match="close 0: the rule decides otherwise"):
        M.check_min(_fake([2], ["band"], [0, 0], [0, 0], [t]), p)

    class Echo(M.HoldMinStep):
        plan: dict = {}

        def decide(self, t_, w, value):
            got = self.plan.get(t_)
            if got is None:
                return None
            reason, order, forced = got
            self.records[t_] = {"reason": reason, "in_wait": False, "forced": forced}
            return order

    monkeypatch.setattr(M, "HoldMinStep", Echo)
    first = {0: ("first", t, (False, False))}
    a, b = (0.2, 0.42), (0.2, 0.37)  # at 300 USD: BTC's swap 57 USD, ETH's 9 and 6
    cases = [
        (
            "a limit order not sent whole",
            a,
            {1: ("limit", K.Keep((0.39, 0.42), (False, True)), (False, False))},
        ),
        ("both kept and forced", a, {1: ("band", K.Keep((0.39, 0.42), (False, True)), (False, True))}),
        ("kept or forced with u", a, {1: ("band", K.Keep((0.2, 0.39), (True, False)), (False, False))}),
        ("sent with u", a, {1: ("band", (0.39, 0.39), (False, False))}),
        (
            "nominal targets fail check_targets",
            a,
            {1: ("band", K.Keep((0.39, 0.42), (False, True)), (False, False))},
        ),
        ("keeping passes check_targets", b, {1: ("band", t, (False, True))}),
        ("an order at the last close", a, {4: ("band", t, (False, False))}),
    ]
    for message, w1, plan in [
        *((m, w1, {**first, **pl}) for m, w1, pl in cases),
        ("orders without a first buy", a, {2: ("limit", t, (False, False))}),
    ]:
        Echo.plan = plan
        orders = sorted(plan)
        rows = [plan[o] for o in orders]
        keep = [r[1].keep if isinstance(r[1], K.Keep) else (False, False) for r in rows]
        tg = [r[1].targets if isinstance(r[1], K.Keep) else r[1] for r in rows]
        w = [(0.0, 0.0), w1, (0.39, 0.39), (0.39, 0.39), (0.39, 0.39)]
        fake = _fake(
            orders,
            [r[0] for r in rows],
            keep,
            [r[2] for r in rows],
            tg,
            w=w,
            v=[1000.0, 300.0, 1e3, 1e3, 1e3],
        )
        with pytest.raises(H.ConsistencyError, match=message):
            M.check_min(fake, p)
    Echo.plan = {0: ("first", t, (False, False)), 1: ("band", (0.39, 0.39), (False, False))}
    fake = _fake(
        [0, 1],
        ["first", "band"],
        [(0, 0)] * 2,
        [(0, 0)] * 2,
        [t, t],
        w=[(0, 0), (0.39, 0.39)] + [(0.39, 0.39)] * 3,
    )
    with pytest.raises(H.ConsistencyError, match="without an out-of-band coin"):
        M.check_min(fake, p)


# ----------------------------------------------------------------------------------- the measures by hand


def test_the_measures_by_hand_on_a_partial_rebalance():
    """Zero costs, 640 USD: the first buy sends both coins (160 USD each); BTC doubles at close 2 (w = 1/3 against
    0.25 of 800 USD: u = 66.67) while ETH (0.25 / 1.25 = 0.2, u = 40) sends too; at close 5 BTC moves 3%: ETH is
    kept (u under 10) while BTC is out of band and sends."""
    btc = [100.0, 100.0, 200.0, 200.0, 200.0, 230.0, 230.0, 230.0]
    eth = flat(8)
    p = params(0.25, 0.25, 0.05, 1, steady=True)
    res = run_min(p, path_panel(btc, eth), ZERO)
    a = res.attrs
    v, w = np.asarray(a["seen_value"]), np.asarray(a["seen_weights"])
    mm = M.min_metrics(res, p, ZERO)
    keep = np.asarray(a["order_keep"], dtype=bool)
    kept_usd = sum(
        abs(0.25 - w[t, c]) * v[t] for i, t in enumerate(a["orders"]) for c in range(2) if keep[i, c]
    )
    assert mm["kept_swaps"] == int(keep.sum()) and mm["kept_usd"] == pytest.approx(kept_usd, abs=1e-12)
    assert mm["kept_swaps"] >= 1 and mm["partial_rebalances"] >= 1
    assert mm["held_back_share"] == pytest.approx(mm["kept_swaps"] / (mm["kept_swaps"] + mm["sent_swaps"]))
    assert mm["below_min"] == len(a["below_min"])
    assert mm["below_min_per_year"] == pytest.approx(365.0 / 7.0 * len(a["below_min"]))
    assert mm["first_kept"] == 0 and mm["forced_orders"] == 0 and mm["limit_small_legs"] == 0
    assert set(mm) == set(M.MIN_KEYS)
    nothing = M.min_metrics(run_min(p, path_panel(flat(8), flat(8)), ZERO), p, ZERO)
    assert math.isnan(nothing["held_back_share"]) and nothing["kept_swaps"] == nothing["sent_swaps"] == 0


def test_the_measures_count_forced_and_small_limit_legs_and_first_buy_kept_coins():
    p = params(0.39, 0.39, 0.30, 1, steady=True)
    s = started(step_for(0.39, 0.39, 0.30), 250.0)
    assert s.decide(1, (0.27, 0.42), 250.0) == (0.39, 0.39)  # forced, as by hand above
    res = run_min(
        params(0.39, 0.39, 0.30, 15, steady=True),
        random_panel(365, 5, vols=(0.08, 0.08)),
        replace(COSTS, capital_usd=250.0),
    )
    mm = M.min_metrics(res, params(0.39, 0.39, 0.30, 15, steady=True), replace(COSTS, capital_usd=250.0))
    forced = np.asarray(res.attrs["order_forced"], dtype=bool)
    assert mm["forced_orders"] == int(forced.any(axis=1).sum())
    fills = res.attrs["fills"]
    assert mm["forced_legs"] <= len(fills) and mm["limit_small_legs"] <= len(fills)
    assert p  # the hand case above
    first = M.min_metrics(
        run_min(
            params(0.5, 0.05, 0.30, 1, steady=True), random_panel(30, 2), replace(COSTS, capital_usd=150.0)
        ),
        params(0.5, 0.05, 0.30, 1, steady=True),
        replace(COSTS, capital_usd=150.0),
    )
    assert first["first_kept"] == 1  # 7.5 USD of ETH stays in USDC at the first buy


def test_kept_and_sent_swaps_are_recomputed_from_the_orders_with_forced_coins_sent():
    """Sections 8 and 12.3 item 2 (code review, finding 4): on band and reset orders, a kept coin is a kept swap (its
    u = |T - w| V from what the step saw) and every other coin with a target above 0 and u above 0 is a sent swap,
    forced coins included; the held-back share is kept / (kept + sent). Recomputed here from ``order_keep``,
    ``order_forced``, ``seen_weights`` and ``seen_value`` on a run that holds forced coins."""
    p = params(0.39, 0.39, 0.30, 15, steady=True)
    costs = replace(COSTS, capital_usd=250.0)
    res = run_min(p, random_panel(365, 6, vols=(0.08, 0.08)), costs)
    a = res.attrs
    v, w = np.asarray(a["seen_value"], dtype=float), np.asarray(a["seen_weights"], dtype=float)
    orders = np.asarray(a["orders"]).tolist()
    keep = np.asarray(a["order_keep"], dtype=bool).reshape(len(orders), 2)
    forced = np.asarray(a["order_forced"], dtype=bool).reshape(len(orders), 2)
    kept = sent = partial = forced_sent = 0
    kept_usd = []
    for i, t in enumerate(orders):
        if str(a["reasons"][i]) not in ("band", "reset"):
            continue
        u = [abs(0.39 - w[t, c]) * v[t] for c in range(2)]
        here_kept = [c for c in range(2) if keep[i, c]]
        here_sent = [c for c in range(2) if not keep[i, c] and u[c] > 0.0]
        kept, sent = kept + len(here_kept), sent + len(here_sent)
        forced_sent += sum(1 for c in here_sent if forced[i, c])
        kept_usd += [u[c] for c in here_kept]
        partial += int(bool(here_kept) and bool(here_sent))
    assert forced_sent >= 1 and kept >= 1  # the run holds forced coins (sent) and kept coins
    mm = M.min_metrics(res, p, costs)
    assert (mm["kept_swaps"], mm["sent_swaps"], mm["partial_rebalances"]) == (kept, sent, partial)
    assert mm["kept_usd"] == pytest.approx(math.fsum(kept_usd), rel=1e-12)
    assert mm["held_back_share"] == kept / (kept + sent)


def test_a_fill_of_exactly_10_usd_is_not_under_the_minimum():
    """Fills under the minimum are strictly under 10 USD (code review, finding 10): a band leg of exactly 10.0 USD is
    not counted, one of nextafter(10, 0) is; a first-buy leg of 9 USD is."""
    p = params(0.25, 0.25, 0.05, steady=True)
    res = _fake([0, 2], ["first", "band"], [[False, False]] * 2, [[False, False]] * 2, [(0.25, 0.25)] * 2)
    res.attrs["fills"] = pd.DataFrame(
        {
            "bar": [1, 1, 3, 3],
            "asset": ["BTC", "ETH", "BTC", "ETH"],
            "usd": [250.0, 9.0, 10.0, float(np.nextafter(10.0, 0.0))],
            "cost": [0.15] * 4,
        }
    )
    mm = M.min_metrics(res, p, COSTS)
    assert mm["fills_under_min"] == 2
    res.attrs["fills"].loc[3, "usd"] = 10.0
    assert M.min_metrics(res, p, COSTS)["fills_under_min"] == 1


def test_fills_under_the_minimum_count_first_band_and_reset_legs_only():
    """The fill-log measures recomputed here from the fill log and the orders: a leg is 'forced' when its order
    forced that coin, else its order's reason; fills under the minimum are first, band and reset legs under m (a
    limit leg or a forced leg under m is counted apart). The run must hold forced legs and limit legs under m."""
    p = params(0.39, 0.39, 0.30, 15, steady=True)
    costs = replace(COSTS, capital_usd=250.0)
    res = run_min(p, random_panel(365, 5, vols=(0.08, 0.08)), costs)
    a = res.attrs
    orders = np.asarray(a["orders"]).tolist()
    forced = np.asarray(a["order_forced"], dtype=bool).reshape(len(orders), 2)
    kinds, usd = [], []
    for bar, asset, leg in zip(a["fills"]["bar"], a["fills"]["asset"], a["fills"]["usd"], strict=True):
        i = orders.index(int(bar) - 1)
        c = ("BTC", "ETH").index(str(asset))
        kinds.append("forced" if forced[i, c] else str(a["reasons"][i]))
        usd.append(float(leg))
    under = [x < 10.0 for x in usd]
    mm = M.min_metrics(res, p, costs)
    want_under = sum(1 for k, u in zip(kinds, under, strict=True) if u and k in ("first", "band", "reset"))
    limit_small = [x for k, x, u in zip(kinds, usd, under, strict=True) if u and k == "limit"]
    forced_usd = [x for k, x in zip(kinds, usd, strict=True) if k == "forced"]
    assert limit_small and forced_usd and any(u and k == "forced" for k, u in zip(kinds, under, strict=True))
    assert mm["fills_under_min"] == want_under
    assert (mm["limit_small_legs"], mm["limit_small_usd"]) == (len(limit_small), math.fsum(limit_small))
    assert (mm["forced_legs"], mm["forced_usd"]) == (len(forced_usd), math.fsum(forced_usd))


# --------------------------------------------------------------------- rules B, A, C and D per (s, V, k)


def test_per_setting_rules_are_holdmix_s_on_a_shared_closeness_table():
    mine = M.decide_source_min(RUNS, LIMIT_ONLY)
    theirs = H.decide_source(RUNS, LIMIT_ONLY)
    ref = H.REF_SETTING
    assert mine["source"] == "KRAKEN" and set(mine["settings"]) == {
        H._setting(b, c) for b in H.BOOKS for c in H.COST_LABELS
    }
    for key, got in mine["settings"].items():
        assert got["N_star"] == theirs["N_star"] and got["rule_B"] == theirs["rule_B"]
        assert got["accept"] == {
            b: {c: v[ref] for c, v in caps.items()} for b, caps in theirs["accept"].items()
        }
        book, cost = key.split("/")
        a = {**theirs["rule_A"][ref], "book": float(book), "cost": cost}
        assert got["rule_A"] == a
        c = theirs["rule_C"][ref]
        assert {k: v for k, v in got["rule_C"].items() if k not in ("book", "cost", "gas")} == {
            k: v for k, v in c.items() if k not in ("book", "cost", "gas")
        }
    with pytest.raises(ValueError, match="one source"):
        M.decide_source_min(pd.concat([RUNS, RUNS.assign(source="BINANCE")]), LIMIT_ONLY)


def test_rule_d_on_shared_closeness_tables_is_holdmix_robust():
    k = M.decide_source_min(RUNS, LIMIT_ONLY)
    b = M.decide_source_min(RUNS.assign(source="BINANCE"), LIMIT_ONLY.assign(source="BINANCE"))
    mine = M.robust_min(k, b)
    theirs = H.robust(
        H.decide_source(RUNS, LIMIT_ONLY),
        H.decide_source(RUNS.assign(source="BINANCE"), LIMIT_ONLY.assign(source="BINANCE")),
    )
    assert {key: mine[key] for key in theirs} == theirs
    assert mine["moved_by_book"] == [] and set(mine["N_star_by_book"]) == set(H.BOOKS)


def as_min(bundle: dict) -> dict:
    """A ``holdmix.decide_source`` bundle as ``decide_source_min``'s: every setting carries its own values."""
    settings = {}
    for book in H.BOOKS:
        for cost in H.COST_LABELS:
            key = H._setting(book, cost)
            settings[key] = {
                "N_star": bundle["N_star"],
                "rule_B": None,
                "accept": {b: {c: v[key] for c, v in caps.items()} for b, caps in bundle["accept"].items()},
                "rule_A": bundle["rule_A"][key],
                "rule_C": bundle["rule_C"][key],
            }
    return {"source": bundle.get("source"), "settings": settings}


EIGHTS = dict.fromkeys(H.BANDS, "8")
CONFLICT_STARS = {0.05: "8", 0.1: "8", 0.15: "4", 0.2: "2", 0.3: "2", 0.5: "8"}
UNDER_STARS = {0.05: "2", 0.1: "8", 0.15: "8", 0.2: "2", 0.3: "2", 0.5: "8"}
ROBUST_CASES = {
    "identical": (dict(stars=STARS_2), dict(stars=STARS_2)),
    "conflict": (dict(stars=CONFLICT_STARS), dict(stars=CONFLICT_STARS)),
    "conflict, no band at 500": (
        dict(stars=CONFLICT_STARS, acc=lambda b, cap, book, cost: not (book == 500.0 and b in (0.2, 0.5))),
        dict(stars=CONFLICT_STARS),
    ),
    "no band": (dict(stars={**STARS_2, 0.5: H.MORE_THAN_8}), dict(stars={**STARS_2, 0.5: H.MORE_THAN_8})),
    "above 8": (
        dict(stars=STARS_2, outcome=(H.ABOVE_8, None)),
        dict(stars=STARS_2, outcome=(H.ABOVE_8, None)),
    ),
    "binance eights": (dict(stars=STARS_2), dict(stars=EIGHTS)),
    "kraken eights": (dict(stars=EIGHTS, outcome=(H.EVIDENCE, "2")), dict(stars=STARS_2)),
    "under the limit moves": (
        dict(stars=UNDER_STARS, acc=lambda b, cap, book, cost: b != 0.1),
        dict(stars=UNDER_STARS, acc=lambda b, cap, book, cost: b not in (0.05, 0.1)),
    ),
    "missing acceptability": (
        dict(
            stars=STARS_2, acc=lambda b, cap, book, cost: H.MISSING if (book, cost) == (500.0, "1x") else True
        ),
        dict(stars=STARS_2),
    ),
    "missing outcome": (
        dict(stars={**STARS_2, 0.1: H.MISSING}, outcome=(H.MISSING, None)),
        dict(stars=STARS_2),
    ),
    "one source no evidence": (dict(stars=STARS_2), dict(stars=STARS_2, outcome=(H.NO_EVIDENCE, None))),
    "weak value": (dict(stars=STARS_2, shares={**I_DEFAULT, "2": 0.0}), dict(stars=STARS_2)),
    "kraken b* at 500 moves": (
        dict(stars=STARS_2, acc=lambda b, cap, book, cost: not (book == 500.0 and b < 0.3)),
        dict(stars=STARS_2),
    ),
}


@pytest.mark.parametrize("case", sorted(ROBUST_CASES))
def test_rule_d_from_bundles_whose_settings_share_their_values_is_holdmix_robust(case):
    kw_k, kw_b = ROBUST_CASES[case]
    k, b = fake_bundle(**kw_k), fake_bundle(**kw_b, source="BINANCE")
    theirs = H.robust(k, b)
    mine = M.robust_min(as_min(k), as_min(b))
    assert {key: mine[key] for key in theirs} == theirs


def test_rule_d_s_value_test_reads_c_at_each_cost_level():
    """Rule D's value test at each source and cost level reads that cost level's C (code review, finding 6): at
    N_up = 4, I = 0.9, so a C of 0.5 passes (1 - C >= 2 (1 - I) = 0.2) and a C of 0.9 at Kraken 2x does not: WEAK."""
    spent = {"1x": dict.fromkeys(H.CAP_LABELS, 0.5), "2x": dict.fromkeys(H.CAP_LABELS, 0.9)}
    k, b = fake_bundle(stars=STARS_2, spent=spent), fake_bundle(stars=STARS_2, source="BINANCE")
    r = M.robust_min(as_min(k), as_min(b))
    assert r["N_up"] == "4" and r["value_tests"] == {
        "KRAKEN 1x": H.SUPPORTED,
        "KRAKEN 2x": H.WEAK,
        "BINANCE 1x": H.SUPPORTED,
        "BINANCE 2x": H.SUPPORTED,
    }
    assert r["value_test"] == H.WEAK and r["outcome_label"].endswith(f"value test {H.WEAK}")
    theirs = H.robust(k, b)
    assert {key: r[key] for key in theirs} == theirs
    same = M.robust_min(as_min(fake_bundle(stars=STARS_2)), as_min(b))
    assert same["value_test"] == H.SUPPORTED


def test_rule_d_per_wallet_size_names_a_kraken_2x_move_at_500_usd():
    t = put(RUNS, "out_days_per_year", 100.0, b=0.05, cap="8", V=500.0, cost="2x")
    k = M.decide_source_min(t, LIMIT_ONLY)
    b = M.decide_source_min(RUNS.assign(source="BINANCE"), LIMIT_ONLY.assign(source="BINANCE"))
    r = M.robust_min(k, b)
    assert r["N_star_by_book"][500.0][0.05] != r["N_star"][0.05]
    assert [m["settings"] for m in r["moved_by_book"]] == [["KRAKEN 2x"]]
    assert r["label"] == H.NOT_ROBUST
    tb = put(RUNS.assign(source="BINANCE"), "out_days_per_year", 100.0, b=0.05, cap="8", V=500.0, cost="1x")
    r = M.robust_min(
        M.decide_source_min(RUNS, LIMIT_ONLY), M.decide_source_min(tb, LIMIT_ONLY.assign(source="BINANCE"))
    )
    assert [m["settings"] for m in r["moved_by_book"]] == [["BINANCE"]]


def test_rule_c_s_gas_percentages_are_over_each_wallet_size():
    mine = M.decide_source_min(RUNS, LIMIT_ONLY)
    for book in H.BOOKS:
        gas = mine["settings"][H._setting(book, "1x")]["rule_C"]["gas"]
        assert gas is not None
        for v in gas.values():
            assert v["pct"] == 100.0 * v["usd"] / book
    assert M._fix_c({"gas": None}, 500.0, "1x") == {"gas": None, "book": 500.0, "cost": "1x"}


def test_the_descriptions_are_holdmix_s_with_per_setting_limit_readings():
    ref = RUNS[(RUNS["V"] == 5000.0) & (RUNS["cost"] == "1x") & (RUNS["cap"] != "none")]
    other = put(ref.assign(reading="other"), "out_days_per_year", 3.0, cap="1")
    runs = pd.concat([RUNS, other, LIMIT_ONLY], ignore_index=True)
    lob = limit_table(bands=True)
    mine = M.descriptions_min(runs, runs, limit_only_bands=lob)
    theirs = H.descriptions(runs, runs, limit_only_bands=lob)
    assert mine["KRAKEN"]["other_reading"] is not None
    for source in mine:
        for key in ("other_reading", "years", "non_overlapping", "non_overlapping_windows"):
            assert mine[source][key] == theirs[source][key]
        for name, entry in mine[source]["limit_readings"].items():
            assert entry["mixes"] == theirs[source]["limit_readings"][name]["mixes"]
            got = entry["decisions"]["settings"][H.REF_SETTING]
            assert got["N_star"] == theirs[source]["limit_readings"][name]["decisions"]["N_star"]
    plain = M.descriptions_min(pd.concat([RUNS, LIMIT_ONLY], ignore_index=True), LIMIT_ONLY)
    assert plain["KRAKEN"]["other_reading"] is None
    failed = put(RUNS, "status", "failed", b=0.05, cap="8", window=0)
    assert M.descriptions_min(failed, LIMIT_ONLY)["KRAKEN"]["years"][0.05] == H.MISSING
    assert described_table  # holdmix's own description table is tested in test_holdmix.py


# --------------------------------------------------------------------------------- 9.2 and 9.3: the app


APP_WINDOWS = (0, 1, 2, 3, 4)
APP_MIXES = ((0.5, 0.5), (0.2, 0.0))
EXTRA = {"1": 2.0, "2": 1.0, "4": 0.5, "8": 0.0, "none": 0.0}  # extra_out over 'none' passes at every app cap


def app_table(*, rate=0.5, fees=0.1, extra=EXTRA, fall=0.2) -> pd.DataFrame:
    rows = []
    for source in H.SOURCES:
        for i, (s, f) in enumerate(APP_MIXES):
            for j, k in enumerate(APP_WINDOWS):
                for b in M.OFFERED_BANDS:
                    for cap in M.APP_LABELS:
                        for book in M.WALLETS:
                            for cost in H.COST_LABELS:
                                rows.append(
                                    {
                                        "run_id": f"{source}:{k}:{s}:{f}:{b}:{cap}:{book}:{cost}",
                                        "source": source,
                                        "scope": "rolling",
                                        "comparator": "grid",
                                        "reading": "lab",
                                        "R": math.nan,
                                        "window": k,
                                        "s": s,
                                        "f": f,
                                        "b": b,
                                        "cap": cap,
                                        "V": book,
                                        "cost": cost,
                                        "status": "ok",
                                        "out_days_per_year": extra[cap],
                                        "rebalances_per_30d": rate,
                                        "fees_pct_per_year": fees,
                                        "max_drawdown": -fall,
                                        "pair": i * len(APP_WINDOWS) + j,
                                    }
                                )
    return pd.DataFrame(rows)


APP = app_table()
UP, ABOVE = M.BRACKETS


def test_n_app_is_max_n_star_1_on_holdmix_s_tables():
    ref = RUNS[(RUNS["V"] == 5000.0) & (RUNS["cost"] == "1x")]
    for table in (
        ref,
        put(ref, "out_days_per_year", 50.0, cap="1"),
        put(ref, "out_days_per_year", 50.0, cap="8"),
    ):
        for b in H.BANDS:
            star = H.cap_for_band(table, b)["N_star"]
            want = H.MORE_THAN_8 if star == H.MORE_THAN_8 else ("1" if star in ("0.5", "0.25", "1") else star)
            assert M.app_cap(table, b)["N_app"] == want


def test_app_cap_by_hand_at_its_boundaries():
    rows = APP[(APP["source"] == "KRAKEN") & (APP["V"] == 500.0) & (APP["cost"] == "1x")]
    got = M.app_cap(rows, 0.3)
    assert (
        got["N_app"] == "1"
        and got["pairs"] == 10
        and got["caps"]["1"] == {"median": 2.0, "p90": 2.0, "passes": True}
    )
    seven = put(rows, "out_days_per_year", 7.0, cap="1")
    assert M.app_cap(seven, 0.3)["N_app"] == "1"
    over = put(rows, "out_days_per_year", np.nextafter(7.0, 8.0), cap="1")
    assert M.app_cap(over, 0.3)["N_app"] == "2"
    tail = put(rows, "out_days_per_year", 30.0, cap="2", window=4)
    assert M.app_cap(tail, 0.3)["caps"]["2"]["p90"] <= 30.0 or M.app_cap(tail, 0.3)["N_app"] == "4"
    eight = put(rows, "out_days_per_year", 9.0, cap="8")
    assert M.app_cap(eight, 0.3)["N_app"] == H.MORE_THAN_8
    assert M.app_cap(put(rows, "status", "failed", cap="2", window=1), 0.3)["N_app"] == H.MISSING
    with pytest.raises(ValueError, match="no runs at band"):
        M.app_cap(rows, 0.05)
    with pytest.raises(ValueError, match="two runs for one pair"):
        M.app_cap(pd.concat([rows, rows]), 0.3)
    with pytest.raises(ValueError, match="every pair needs one run"):
        M.app_cap(rows[rows["cap"] != "4"], 0.3)


def test_the_app_rule_by_hand():
    r = M.app_rule(APP, 2)
    assert set(r) == {UP, ABOVE}
    for name in r:
        assert r[name]["N_G"] == {0.5: "1", 0.3: "1"} and r[name]["eligible"] == {0.5: True, 0.3: True}
        assert r[name]["default"] == {"band": 0.3, "cap": "1", "label": M.ROBUST_LABEL}
        assert r[name]["fallback_used"] is False and r[name]["reported"] is None
        m = r[name]["margin"]
        assert m["fees_1x_highest"] == 0.1 and m["fee_headroom"] == pytest.approx(2.5)
        assert set(m["fees_2x"]) == {f"{s} {b:g}" for s in H.SOURCES for b in M.BRACKETS[name]}
    assert r[UP]["wallets"] == [500.0, 5000.0]


def test_the_margin_reads_the_highest_1x_median_across_the_bracket():
    """9.3's margin (code review, finding 3): the fee headroom is FEE_MAX over the highest 1x median of customer fees
    over the bracket's sources and wallet sizes, never the lowest; the 2x medians are listed per (source, V)."""
    t = put(APP, "fees_pct_per_year", 0.2, V=5000.0, cost="1x", source="BINANCE")
    t = put(t, "fees_pct_per_year", 0.05, V=500.0, cost="1x", source="KRAKEN")
    t = put(t, "fees_pct_per_year", 0.07, V=500.0, cost="2x", source="BINANCE")
    r = M.app_rule(t, 2)
    m = r[UP]["margin"]
    assert r[UP]["default"]["band"] == 0.3 and m["fees_1x_highest"] == 0.2
    assert m["fee_headroom"] == H.FEE_MAX / 0.2
    assert m["fees_2x"] == {"KRAKEN 500": 0.1, "KRAKEN 5000": 0.1, "BINANCE 500": 0.07, "BINANCE 5000": 0.1}
    assert r[ABOVE]["margin"]["fees_1x_highest"] == 0.1  # the other bracket's wallets are not read


def test_eligibility_is_at_most_l_inclusive():
    two = app_table(extra={**EXTRA, "1": 50.0})  # N_app = 2 everywhere
    assert M.app_rule(two, 2)[UP]["default"]["cap"] == "2"
    assert M.app_rule(two, 1)[UP]["eligible"] == {0.5: False, 0.3: False}
    assert M.app_rule(two, 1)[UP]["default"]["band"] == H.NO_BAND
    with pytest.raises(ValueError, match="limit must be one of the caps"):
        M.app_rule(APP, 3)
    with pytest.raises(ValueError, match="limit must be one of the caps"):
        M.app_rule(APP, True)


def test_acceptability_at_exactly_rate_max_and_fee_max():
    at = app_table(rate=H.RATE_MAX, fees=H.FEE_MAX)
    assert M.app_rule(at, 2)[UP]["default"]["band"] == 0.3
    over = app_table(rate=np.nextafter(H.RATE_MAX, 2.0))
    assert M.app_rule(over, 2)[UP]["default"]["band"] == H.NO_BAND
    over = app_table(fees=np.nextafter(H.FEE_MAX, 1.0))
    assert M.app_rule(over, 2)[UP]["default"]["band"] == H.NO_BAND


def test_the_fallback_judges_acceptability_at_1x_only_and_n_g_stays_the_largest_over_both():
    t = put(APP, "fees_pct_per_year", 0.3, cost="2x")
    r = M.app_rule(t, 2)[UP]
    assert r["default"] == {"band": 0.3, "cap": "1", "label": M.FALLBACK_LABEL} and r["fallback_used"] is True
    assert r["margin"]["fees_2x"]["KRAKEN 500"] == 0.3
    t2 = put(
        t, "out_days_per_year", 50.0, cap="1", cost="2x", V=500.0, source="BINANCE"
    )  # N_app 2 at 2x only
    assert M.app_rule(t2, 2)[UP]["N_G"] == {0.5: "2", 0.3: "2"}


def test_the_wider_band_condition_and_no_band():
    t = put(APP, "fees_pct_per_year", 0.3, b=0.5)  # 0.50 fails at both costs: 0.30 cannot be the default
    r = M.app_rule(t, 2)[UP]
    assert r["default"] == {"band": H.NO_BAND, "cap": None, "label": H.NO_BAND_FLAG}
    assert r["reported"]["band"] == 0.5 and r["reported"]["cap"] == "1" and r["margin"] is None
    assert r["reported"]["fees"]["KRAKEN 500 1x"] == 0.3
    t = put(APP, "out_days_per_year", 50.0, b=0.5, cap="8")  # 0.50: more than 8, not eligible
    t = put(t, "fees_pct_per_year", 0.3, b=0.3)
    r = M.app_rule(t, 2)[UP]
    assert r["N_G"][0.5] == H.MORE_THAN_8 and r["reported"]["cap"] == "none"
    t = put(APP, "fees_pct_per_year", 0.3, b=0.3)  # 0.30 fails, 0.50 passes: the default is 0.50
    assert M.app_rule(t, 2)[UP]["default"]["band"] == 0.5


def test_the_brackets_decide_apart():
    t = put(APP, "fees_pct_per_year", 0.3, V=500.0)
    r = M.app_rule(t, 2)
    assert r[UP]["default"]["band"] == H.NO_BAND and r[ABOVE]["default"]["band"] == 0.3


def test_a_missing_input_makes_the_bracket_missing():
    r = M.app_rule(put(APP, "status", "failed", b=0.3, cap="2", window=0, V=500.0, cost="1x"), 2)
    assert r[UP]["N_G"][0.3] == H.MISSING and r[UP]["default"] == {
        "band": H.MISSING,
        "cap": H.MISSING,
        "label": H.MISSING,
    }
    assert r[ABOVE]["default"]["band"] == 0.3
    r = M.app_rule(put(APP, "status", "failed", b=0.3, cap="1", window=0, V=15000.0, cost="2x"), 2)
    assert r[ABOVE]["default"]["label"] == H.MISSING


def test_zero_fees_give_an_infinite_headroom():
    r = M.app_rule(app_table(fees=0.0), 2)[UP]
    assert r["margin"]["fee_headroom"] == math.inf


def test_medians_and_fees_refuse_or_mark_what_they_cannot_read():
    with pytest.raises(ValueError, match="no runs to take a median"):
        M._medians(APP.iloc[:0])
    pool = M._pool_all(APP)
    fees = M._fees(pool[pool["V"] != 500.0], (500.0,), 0.3, "1")
    assert set(fees.values()) == {None}
    assert M._larger_app(["1", H.MISSING]) == H.MISSING and M._larger(["2", H.MISSING]) == H.MISSING


# ------------------------------------------------------------------------------------------ 12.5: the label


def test_the_risk_label_at_the_budget_and_one_ulp_above():
    budget = 0.35
    t = put(APP, "max_drawdown", -budget, run_id=APP["run_id"].iloc[3])
    labels = {x["s"]: x for x in M.risk_labels(t, budget)}
    assert {s: x["label"] for s, x in labels.items()} == {0.5: M.STEADY, 0.2: M.STEADY} and labels[0.5][
        "fall"
    ] == budget
    over = put(APP, "max_drawdown", -np.nextafter(budget, 1.0), s=0.5)
    got = {x["s"]: x["label"] for x in M.risk_labels(over, budget)}
    assert got == {0.5: M.NOT_STEADY, 0.2: M.STEADY}
    assert {x["label"] for x in M.risk_labels(APP, None)} == {H.MISSING}
    failed = put(APP, "status", "failed", s=0.2, window=0, b=0.3, cap="1", V=500.0, cost="2x")
    got = {x["s"]: x["label"] for x in M.risk_labels(failed, budget)}
    assert got == {0.5: M.STEADY, 0.2: H.MISSING}  # MISSING is never Steady
    for bad in (True, math.nan, "0.35"):
        with pytest.raises(ValueError, match="budget must be a number or None"):
            M.risk_labels(APP, bad)


def test_the_label_names_the_first_run_of_its_largest_fall_and_the_1x_and_limit_only_falls():
    t = put(APP, "max_drawdown", -0.3, s=0.5, cost="2x")
    t = put(t, "max_drawdown", -0.25, s=0.5, cost="1x", source="BINANCE")
    full = t.iloc[:0]
    labels = {x["s"]: x for x in M.risk_labels(pd.concat([t, full]), 0.35, limit_only=lim_rows())}
    first = labels[0.5]
    assert first["fall"] == 0.3 and first["run_id"] == "KRAKEN:0:0.5:0.5:0.3:1:500.0:2x"
    assert first["fall_1x"] == 0.25 and first["run_id_1x"].startswith("BINANCE:0:0.5:0.5:0.3:1:500.0:1x")
    assert first["limit_only_fall"] == 0.4 and labels[0.2]["limit_only_fall"] == 0.4
    assert first["runs"] == len(M.WALLETS) * 2 * 2 * len(M.APP_LABELS) * 2 * len(APP_WINDOWS)
    order = M._ordered(t.assign(R=math.nan))
    assert order["source"].iloc[0] == "KRAKEN" and order["V"].iloc[0] == 500.0


def lim_rows() -> pd.DataFrame:
    t = limit_table(mixes=APP_MIXES, windows=APP_WINDOWS)
    return t.assign(max_drawdown=-0.4, run_id=[f"lo{i}" for i in range(len(t))])


def test_a_mix_with_no_runs_gets_no_label():
    assert M.risk_labels(APP[APP["s"] == 0.5], 0.35)[0]["s"] == 0.5
    assert len(M.risk_labels(APP[APP["s"] == 0.5], 0.35)) == 1


def test_a_missing_acceptability_makes_the_chain_missing(monkeypatch):
    """A failed run at (b, N_G(b)) already makes N_G MISSING through app_cap; the chain's own MISSING (an
    acceptability that cannot be read) is pinned with _medians made to report it."""
    assert M._medians(put(APP, "status", "failed", window=0))["acceptable"] == H.MISSING
    real = M._medians

    def medians(rows):
        if (rows["V"].to_numpy() == 500.0).all() and (rows["cost"].to_numpy() == "2x").all():
            return {"rate_median": None, "fees_median": None, "acceptable": H.MISSING}
        return real(rows)

    monkeypatch.setattr(M, "_medians", medians)
    r = M.app_rule(APP, 2)
    assert r[UP]["default"] == {"band": H.MISSING, "cap": H.MISSING, "label": H.MISSING}
    assert r[ABOVE]["default"]["band"] == 0.3


def test_check_min_refuses_an_order_the_rule_does_not_send():
    p = params(0.39, 0.39, 0.30, 1, steady=True)
    t = (0.39, 0.39)
    fake = _fake([0, 1], ["first", "band"], [(0, 0)] * 2, [(0, 0)] * 2, [t, t], w=[(0.0, 0.0)] + [t] * 4)
    with pytest.raises(H.ConsistencyError, match="close 1: an order the rule does not send"):
        M.check_min(fake, p)
