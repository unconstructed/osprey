"""The multi-asset reference engine for ANY assets (milestone 3 part C, docs/stocks/runner-plan.md sections 3-4).

``lab/runner/portfolio.py`` takes a mix panel (any assets, read from the columns) and either cost model: the DEX
``Costs`` or the stock ``StockCosts``. Tested here (plan section 4, tests 2-3; the stock costs are
``tests/test_stock_costs.py``, the frozen two-coin outputs ``tests/test_two_coin_frozen.py``):

- the mix panel format and its refusals; ``panel_assets``; ``asset_bars`` on any panel;
- the generic rules ``rebalance_mix``, ``random_mix`` and ``scheduled_mix``: params, refusals, and on a two-coin panel
  ``rebalance_mix`` IS ``rebalance`` and ``random_mix`` IS ``random_rebalance``, bit for bit;
- a hand-worked 3-asset case with stock costs; accounting against the independent book ``test_portfolio.unit_book``
  (widened to any assets) for 1-6 assets and both cost models; tamper-the-future on every field of every asset;
- one asset equals ``reference.constant_mix`` operation for operation; reordering the assets changes nothing beyond
  round-off; splitting one holding into two identical assets gives the same book; close-only bars fill at the next
  close.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from lab.costs.stocks import StockCosts
from lab.runner import portfolio as pf
from lab.runner import reference
from lab.runner.interface import RESULT_COLUMNS, validate_result
from lab.runner.reference import Costs
from tests.test_portfolio import (
    COST_MODELS,
    fill_bars_of,
    random_bars,
    random_panel,
    rebalance_params,
    targets,
    unit_book,
)

STOCK = StockCosts(half_spread_bps={"A": 1.0, "B": 2.0}, default_half_spread_bps=5.0, sell_fee_bps=0.3)
STOCK_MODELS = (STOCK, STOCK.stressed(), StockCosts(default_half_spread_bps=40.0, sell_fee_bps=25.0))
NAMES = ("A", "B", "C", "D", "E", "F")


# ------------------------------------------------------------------------------------------------ helpers


def mix_panel(n: int, seed: int, m: int, vols=None, gaps=None, names=NAMES) -> pd.DataFrame:
    vols = vols or (0.03,) * m
    gaps = gaps or (0.01,) * m
    frames = {names[i]: random_bars(n, seed + 7 * i, vols[i], gaps[i], 10.0 * (i + 1)) for i in range(m)}
    return pf.make_mix_panel(frames, snapshot_id="mix-test")


def closes_panel(closes: dict[str, list[float]]) -> pd.DataFrame:
    """Hand-built panel: open = previous close (no overnight gaps), 0.5% wicks."""
    frames = {}
    for asset, path in closes.items():
        c = np.asarray(path, dtype=float)
        o = np.concatenate([[c[0]], c[:-1]])
        index = pd.date_range("2020-01-01", periods=len(c), freq="D", tz="UTC", name="ts")
        frames[asset] = pd.DataFrame(
            {
                "open": o,
                "high": np.maximum(o, c) * 1.005,
                "low": np.minimum(o, c) * 0.995,
                "close": c,
                "volume": np.full(len(c), 1000.0),
            },
            index=index,
        )
    return pf.make_mix_panel(frames, snapshot_id="hand")


@st.composite
def mix_panels(draw, min_assets: int = 1, max_assets: int = 6) -> pd.DataFrame:
    m = draw(st.integers(min_assets, max_assets))
    n = draw(st.integers(20, 90))
    vols = tuple(draw(st.sampled_from([0.0, 0.01, 0.04, 0.1])) for _ in range(m))
    gaps = tuple(draw(st.sampled_from([0.0, 0.005, 0.03])) for _ in range(m))
    return mix_panel(n, draw(st.integers(0, 2**31)), m, vols, gaps)


@st.composite
def mix_targets(draw, assets) -> dict[str, float]:
    raw = [draw(st.one_of(st.sampled_from([0.0, 0.1, 0.25, 0.5, 1.0]), st.floats(0.0, 1.0))) for _ in assets]
    total = sum(raw)
    scale = draw(st.sampled_from([0.0, 0.5, 0.9, 1.0])) / total if total > 0 else 0.0
    w = {a: x * scale for a, x in zip(assets, raw, strict=True)}
    total = 0.0
    for x in w.values():  # the engine's left-to-right sum (Python's sum() of floats is compensated since 3.12)
        total += x
    assume(total <= 1.0)
    return w


@st.composite
def mix_cases(draw):
    """(panel, rule, params) for the three generic rules on 1-6 assets."""
    panel = draw(mix_panels())
    assets = pf.panel_assets(panel)
    w = draw(mix_targets(assets))
    kind = draw(st.sampled_from(["rebalance", "random", "scheduled"]))
    if kind == "rebalance":
        params = {"targets": w, "band": draw(st.sampled_from([0.0, 0.01, 0.05, 1.0])), "every": draw(st.integers(1, 7))}
        if draw(st.booleans()):
            params["min_cash"] = max(0.0, 1.0 - sum(w.values()) - draw(st.sampled_from([0.0, 0.01, 0.1])))
        if draw(st.booleans()):
            params["max_asset"] = min(1.0, max(w.values()) + draw(st.sampled_from([0.0, 0.01, 0.1])))
        return panel, pf.rebalance_mix, params
    if kind == "random":
        n_reb = draw(st.integers(0, min(10, len(panel) - 2)))
        return panel, pf.random_mix, {"targets": w, "n_rebalances": n_reb, "seed": draw(st.integers(0, 999))}
    rows = draw(st.lists(st.integers(0, len(panel) - 1), min_size=1, max_size=6, unique=True))
    schedule = {r: draw(mix_targets(assets)) for r in rows}
    return panel, pf.scheduled_mix, {"schedule": schedule}


def weight_columns(panel) -> list[str]:
    return [f"w_{a}" for a in pf.panel_assets(panel)]


def tamper_from(panel: pd.DataFrame, cut: int, seed: int) -> pd.DataFrame:
    """Every field of every asset from bar ``cut`` on, except the opens of bar ``cut`` (the fill prices)."""
    rng = np.random.default_rng(seed)
    n = len(panel)
    frames = {}
    for asset in pf.panel_assets(panel):
        o, h, lo, c, v = (panel[(asset, f)].to_numpy(dtype=float, copy=True) for f in pf.FIELDS)
        c[cut:] *= np.exp(rng.normal(0.0, 0.2, n - cut))
        o[cut + 1 :] *= np.exp(rng.normal(0.0, 0.2, n - cut - 1))
        h[cut:] = np.maximum(o, c)[cut:] * (1.0 + rng.uniform(0.0, 0.05, n - cut))
        lo[cut:] = np.minimum(o, c)[cut:] * (1.0 - rng.uniform(0.0, 0.05, n - cut))
        v[cut:] = rng.uniform(1.0, 5000.0, n - cut)
        frames[asset] = pd.DataFrame({"open": o, "high": h, "low": lo, "close": c, "volume": v}, index=panel.index)
    return pf.make_mix_panel(frames, snapshot_id=panel.attrs["snapshot_id"])


def target_dict(rule, params) -> dict[str, float] | None:
    return None if rule is pf.scheduled_mix else params["targets"]


# ------------------------------------------------------------------------------------------- the mix panel


def test_make_mix_panel_keeps_the_frames_order_and_any_names():
    panel = mix_panel(10, 1, 3, names=("SPY", "BRK.B", "x-1"))
    assert pf.panel_assets(panel) == ("SPY", "BRK.B", "x-1")
    assert pf.validate_mix_panel(panel) == ("SPY", "BRK.B", "x-1")
    assert list(panel.columns) == [(a, f) for a in ("SPY", "BRK.B", "x-1") for f in pf.FIELDS]
    assert panel.attrs["instruments"] == {"SPY": "SPY", "BRK.B": "BRK.B", "x-1": "x-1"}
    assert panel.attrs["alignment"]["rule"].startswith("make_mix_panel:")
    one = mix_panel(5, 2, 1)
    assert pf.panel_assets(one) == ("A",)
    # a two-coin panel is a mix panel, and its asset bars are the same either way
    two = random_panel(12, 3)
    assert pf.validate_mix_panel(two) == pf.ASSETS
    pd.testing.assert_frame_equal(pf.asset_bars(two, "ETH"), pf.asset_bars(two, "ETH"))
    bars = pf.asset_bars(panel, "BRK.B")
    assert bars.attrs["asset"] == "BRK.B" and bars.attrs["instrument"] == "BRK.B"
    with pytest.raises(ValueError, match=r"asset must be one of \('SPY', 'BRK.B', 'x-1'\), got 'BTC'"):
        pf.asset_bars(panel, "BTC")
    # the two-coin checks refuse a mix panel
    with pytest.raises(ValueError, match="for assets \\('BTC', 'ETH'\\)"):
        pf.validate_panel(panel)
    with pytest.raises(ValueError, match="for assets"):
        pf.rebalance({"w_btc": 0.5, "w_eth": 0.0, "band": 0.1, "every": 1}, panel, Costs())


def _columns(panel, columns):
    bad = panel.copy()
    bad.columns = pd.MultiIndex.from_tuples(columns, names=["asset", "field"])
    bad.attrs = dict(panel.attrs)
    return bad


def test_bad_mix_panels_raise_with_pinned_messages():
    panel = mix_panel(10, 1, 2)
    with pytest.raises(ValueError, match="panel must be a pandas DataFrame"):
        pf.validate_mix_panel(panel[("A", "close")])
    with pytest.raises(ValueError, match=r"2-level MultiIndex named \('asset', 'field'\)"):
        pf.validate_mix_panel(panel["A"])
    empty = pd.DataFrame(index=panel.index, columns=pd.MultiIndex.from_tuples([], names=["asset", "field"]))
    with pytest.raises(ValueError, match="panel needs at least one asset"):
        pf.validate_mix_panel(empty)
    for bad_name in ("", " A", "A B", "$X", ".A"):
        cols = [(bad_name if a == "B" else a, f) for a, f in panel.columns]
        with pytest.raises(ValueError, match="panel asset names must be letters, digits"):
            pf.validate_mix_panel(_columns(panel, cols))
    split = [(a, f) for a, f in panel.columns if a == "A"][:2] + [(a, f) for a, f in panel.columns if a == "B"]
    split += [(a, f) for a, f in panel.columns if a == "A"][2:]
    with pytest.raises(ValueError, match="each asset in one block with exactly the fields"):
        pf.validate_mix_panel(_columns(panel, split))
    reordered = [("A", f) for f in ("close", "open", "high", "low", "volume")] + list(panel.columns[5:])
    with pytest.raises(ValueError, match="each asset in one block"):
        pf.validate_mix_panel(_columns(panel, reordered))
    bad = panel.copy()
    bad.attrs = {**panel.attrs, "instruments": {"A": "A"}}
    with pytest.raises(ValueError, match=r"attrs\['instruments'\] must map each of \('A', 'B'\)"):
        pf.validate_mix_panel(bad)
    bad.attrs = {**panel.attrs, "bar_type": {"A": "x"}}
    with pytest.raises(ValueError, match=r"attrs\['bar_type'\] must be a bar type string or map each of \('A', 'B'\)"):
        pf.validate_mix_panel(bad)
    bad = panel.copy()
    bad.attrs = dict(panel.attrs)
    bad.iloc[3, bad.columns.get_loc(("B", "close"))] = np.nan
    with pytest.raises(ValueError, match="panel asset B: bars contain NaN"):
        pf.validate_mix_panel(bad)


def test_make_mix_panel_refuses_bad_frames():
    good = random_bars(10, 1, 0.02, 0.01, 10.0)
    with pytest.raises(ValueError, match="frames must map at least one asset name to bars"):
        pf.make_mix_panel({}, snapshot_id="s")
    with pytest.raises(ValueError, match="frames must map at least one"):
        pf.make_mix_panel([good], snapshot_id="s")
    with pytest.raises(ValueError, match="make_mix_panel: every asset needs the same index"):
        pf.make_mix_panel({"A": good, "B": good.iloc[1:]}, snapshot_id="s")
    with pytest.raises(ValueError, match="make_mix_panel: asset B: "):
        pf.make_mix_panel({"A": good, "B": good.assign(close=-1.0)}, snapshot_id="s")
    with pytest.raises(ValueError, match="panel asset names must be"):
        pf.make_mix_panel({"A B": good}, snapshot_id="s")


# ------------------------------------------------------------------------------------------------- the rules


BAD_MIX = {
    "not_a_dict": (pf.rebalance_mix, [1], "params must be a dict"),
    "unknown_key": (pf.rebalance_mix, {"targets": {"A": 0.5}, "band": 0.0, "every": 1, "w_btc": 0.1}, "unknown params"),
    "no_targets": (pf.rebalance_mix, {"band": 0.0, "every": 1}, "missing required param 'targets'"),
    "targets_list": (pf.rebalance_mix, {"targets": [0.5], "band": 0.0, "every": 1}, "targets must map asset names"),
    "unknown_asset": (
        pf.rebalance_mix,
        {"targets": {"SPY": 0.5}, "band": 0.0, "every": 1},
        r"targets name assets the panel does not hold: \['SPY'\] \(panel: \['A', 'B', 'C'\]\)",
    ),
    "negative": (pf.rebalance_mix, {"targets": {"A": -0.1}, "band": 0.0, "every": 1}, r"targets\['A'\] must be in"),
    "above_one": (pf.rebalance_mix, {"targets": {"B": 1.5}, "band": 0.0, "every": 1}, r"targets\['B'\] must be in"),
    "sum_above_one": (
        pf.rebalance_mix,
        {"targets": {"A": 0.5, "B": 0.4, "C": 0.2}, "band": 0.0, "every": 1},
        "targets sum to 1.1, above 1",
    ),
    "no_band": (pf.rebalance_mix, {"targets": {"A": 0.5}, "every": 1}, "missing required param 'band'"),
    "every_0": (pf.rebalance_mix, {"targets": {"A": 0.5}, "band": 0.0, "every": 0}, "every must be >= 1"),
    "min_cash": (
        pf.rebalance_mix,
        {"targets": {"A": 0.5, "B": 0.4}, "band": 0.0, "every": 1, "min_cash": 0.2},
        "break the limits",
    ),
    "max_asset": (
        pf.rebalance_mix,
        {"targets": {"A": 0.5}, "band": 0.0, "every": 1, "max_asset": 0.4},
        "break the limits",
    ),
    "headroom": (
        pf.rebalance_mix,
        {"targets": {"A": 0.5}, "band": 0.0, "every": 1, "max_asset": 0.51, "headroom": 0.02},
        "break the limits",
    ),
    "headroom_alone": (
        pf.rebalance_mix,
        {"targets": {"A": 0.5}, "band": 0.0, "every": 1, "headroom": 0.02},
        "headroom = 0.02 needs a limit",
    ),
    "random_unknown": (pf.random_mix, {"targets": {"A": 0.5}, "n_rebalances": 1, "band": 0}, "unknown params"),
    "random_too_many": (pf.random_mix, {"targets": {"A": 0.5}, "n_rebalances": 39}, "39 rebalances don't fit"),
    "random_bad_seed": (pf.random_mix, {"targets": {"A": 0.5}, "n_rebalances": 1, "seed": -1}, "seed must be >= 0"),
    "schedule_missing": (pf.scheduled_mix, {}, "missing required param 'schedule'"),
    "schedule_list": (pf.scheduled_mix, {"schedule": [{"A": 0.5}]}, "schedule must map row numbers"),
    "schedule_row_float": (pf.scheduled_mix, {"schedule": {1.0: {"A": 0.5}}}, "rows must be ints in 0..39"),
    "schedule_row_bool": (pf.scheduled_mix, {"schedule": {True: {"A": 0.5}}}, "rows must be ints"),
    "schedule_row_out": (pf.scheduled_mix, {"schedule": {40: {"A": 0.5}}}, "rows must be ints in 0..39, got 40"),
    "schedule_row_negative": (pf.scheduled_mix, {"schedule": {-1: {"A": 0.5}}}, "got -1"),
    "schedule_bad_targets": (
        pf.scheduled_mix,
        {"schedule": {0: {"A": 0.5}, 3: {"A": 0.7, "C": 0.4}}},
        r"schedule\[3\] sum to 1.1",
    ),
    "schedule_unknown_asset": (pf.scheduled_mix, {"schedule": {2: {"X": 0.1}}}, r"schedule\[2\] name assets"),
}


@pytest.mark.parametrize("name", list(BAD_MIX))
def test_bad_mix_params_raise_with_pinned_messages(name):
    rule, params, match = BAD_MIX[name]
    with pytest.raises(ValueError, match=match):
        rule(params, mix_panel(40, 5, 3), STOCK)


def test_costs_must_be_a_cost_model_and_default_to_the_crypto_config():
    panel = mix_panel(15, 2, 2)
    params = {"targets": {"A": 0.5, "B": 0.2}, "band": 0.0, "every": 1}
    with pytest.raises(ValueError, match="costs must be a Costs or StockCosts instance or None, got dict"):
        pf.rebalance_mix(params, panel, {"pool_fee_bps": 5})
    default = pf.rebalance_mix(params, panel)
    explicit = pf.rebalance_mix(params, panel, Costs.from_yaml())
    pd.testing.assert_frame_equal(default, explicit)
    with pytest.raises(ValueError, match="needs at least|2-level"):
        pf.rebalance_mix(params, panel["A"], STOCK)


def test_every_result_passes_the_contract_checks_and_has_one_weight_column_per_asset():
    panel = mix_panel(40, 9, 4)
    for rule, params in (
        (pf.rebalance_mix, {"targets": {"A": 0.3, "C": 0.3, "D": 0.2}, "band": 0.02, "every": 3}),
        (pf.random_mix, {"targets": {"B": 0.9}, "n_rebalances": 4, "seed": 1}),
        (pf.scheduled_mix, {"schedule": {0: {"A": 0.5}, 10: {"B": 0.25, "D": 0.25}, 39: {"C": 1.0}}}),
    ):
        for costs in (STOCK, Costs()):
            result = rule(params, panel, costs)
            validate_result(result, panel)
            assert list(result.columns) == [*RESULT_COLUMNS, "w_A", "w_B", "w_C", "w_D"]
            assert result.attrs["snapshot_id"] == "mix-test"
            assert result.attrs["n_trades"] >= 1
            np.testing.assert_allclose(
                result["position"], result[["w_A", "w_B", "w_C", "w_D"]].sum(axis=1), rtol=0, atol=1e-15
            )


def test_scheduled_mix_orders_only_at_its_rows_and_holds_cash_before_the_first():
    panel = mix_panel(30, 4, 3)
    schedule = {5: {"A": 0.6}, 12: {"A": 0.2, "B": 0.4}, 29: {"C": 1.0}}
    result = pf.scheduled_mix({"schedule": schedule}, panel, STOCK)
    assert result.attrs["orders"].tolist() == [5, 12]  # the decision at the last close is never sent
    np.testing.assert_array_equal(fill_bars_of(result), [6, 13])  # the order at the last close is never filled
    assert (result["ret"].iloc[:7].iloc[:6] == 0.0).all() and (result["position"].iloc[:6] == 0.0).all()
    fills = result.attrs["fills"]
    assert fills[fills["bar"] == 6]["asset"].tolist() == ["A"]
    assert fills[fills["bar"] == 13]["asset"].tolist() == ["A", "B"]
    assert fills[fills["bar"] == 13]["side"].tolist() == ["sell", "buy"]
    assert (result["w_C"] == 0.0).all()
    # an empty schedule never trades
    flat = pf.scheduled_mix({"schedule": {}}, panel, STOCK)
    assert flat.attrs["n_trades"] == 0 and (flat["ret"] == 0.0).all()


def test_a_three_asset_case_by_hand_with_stock_costs():
    """A 1 bp, B 2 bp, C the 5 bp default; sales pay 0.3 bp more. Targets A 0.5, B 0.3, C 0.1, cash 0.1; check and
    rebalance every close (band 0). Bar 1 fills the first buy at bar 1's opens (A 100, B 50, C 20), bar 2 the
    rebalance at bar 2's opens (A 110, B 50, C 25: the closes of bar 1)."""
    panel = closes_panel({"A": [100.0, 110.0, 121.0], "B": [50.0, 50.0, 40.0], "C": [20.0, 25.0, 25.0]})
    params = {"targets": {"A": 0.5, "B": 0.3, "C": 0.1}, "band": 0.0, "every": 1}
    result = pf.rebalance_mix(params, panel, STOCK)
    fills = result.attrs["fills"]
    # bar 1: all buys from 10,000 USD of cash: 5000 x 1 bp + 3000 x 2 bp + 1000 x 5 bp = 1.6 USD
    first = fills[fills["bar"] == 1]
    np.testing.assert_allclose(first["usd"], [5000.0, 3000.0, 1000.0], rtol=1e-15)
    np.testing.assert_allclose(first["cost"], [0.5, 0.6, 0.5], rtol=1e-12)
    assert first["side"].tolist() == ["buy"] * 3
    assert result["cost"].iloc[1] == pytest.approx(1.6 / 10_000.0, rel=1e-12)
    after = 10_000.0 - 1.6
    units = {"A": 0.5 * after / 100.0, "B": 0.3 * after / 50.0, "C": 0.1 * after / 20.0}
    v1 = units["A"] * 110.0 + units["B"] * 50.0 + units["C"] * 25.0 + 0.1 * after
    assert v1 == pytest.approx(10_748.28, rel=1e-12)
    assert result["ret"].iloc[1] == pytest.approx(v1 / 10_000.0 - 1.0, rel=1e-12)
    # bar 2: sell A 124.98 USD (1 + 0.3 bp), buy B 224.964 (2 bp), sell C 174.972 (5 + 0.3 bp)
    second = fills[fills["bar"] == 2]
    assert second["side"].tolist() == ["sell", "buy", "sell"]
    np.testing.assert_allclose(second["usd"], [124.98, 224.964, 174.972], rtol=1e-10)
    np.testing.assert_allclose(
        second["cost"], [124.98 * 1.3e-4, 224.964 * 2e-4, 174.972 * 5.3e-4], rtol=1e-10
    )
    v_after = v1 - (124.98 * 1.3e-4 + 224.964 * 2e-4 + 174.972 * 5.3e-4)
    v2 = v_after * (0.5 * 1.1 + 0.3 * 0.8 + 0.1 * 1.0 + 0.1)
    assert result["ret"].iloc[2] == pytest.approx(v2 / v1 - 1.0, rel=1e-12)
    assert result["w_B"].iloc[2] == pytest.approx(0.3 * 0.8 / 0.99, rel=1e-12)
    # the order at the last close is never filled
    assert result.attrs["orders"].tolist() == [0, 1] and result.attrs["n_trades"] == 2


# ---------------------------------------------------------------------- identities with the two-coin engine


@given(panel=st.integers(0, 2**31).map(lambda s: random_panel(60, s)), params=rebalance_params())
def test_rebalance_mix_is_rebalance_on_a_two_coin_panel_bit_for_bit(panel, params):
    mix = {"targets": {"BTC": params["w_btc"], "ETH": params["w_eth"]}, "band": params["band"], "every": params["every"]}
    if "min_cash" in params:
        mix["min_cash"] = params["min_cash"]
    if "max_coin" in params:
        mix["max_asset"] = params["max_coin"]
    for costs in COST_MODELS[:2]:
        a, b = pf.rebalance(params, panel, costs), pf.rebalance_mix(mix, panel, costs)
        pd.testing.assert_frame_equal(a, b, check_exact=True)
        assert a.attrs.keys() == b.attrs.keys()
        for key in ("trade_returns", "orders"):
            np.testing.assert_array_equal(a.attrs[key], b.attrs[key])
        pd.testing.assert_frame_equal(a.attrs["fills"], b.attrs["fills"], check_exact=True)


@given(seed=st.integers(0, 2**31), w=targets(), n_reb=st.integers(0, 20), draw_seed=st.integers(0, 999))
def test_random_mix_is_random_rebalance_on_a_two_coin_panel_bit_for_bit(seed, w, n_reb, draw_seed):
    panel = random_panel(40, seed)
    a = pf.random_rebalance({"w_btc": w[0], "w_eth": w[1], "n_rebalances": n_reb, "seed": draw_seed}, panel, Costs())
    b = pf.random_mix({"targets": {"BTC": w[0], "ETH": w[1]}, "n_rebalances": n_reb, "seed": draw_seed}, panel, Costs())
    pd.testing.assert_frame_equal(a, b, check_exact=True)
    np.testing.assert_array_equal(a.attrs["rebalance_closes"], b.attrs["rebalance_closes"])
    np.testing.assert_array_equal(a.attrs["trade_returns"], b.attrs["trade_returns"])


@given(
    seed=st.integers(0, 2**31),
    w=st.one_of(st.sampled_from([0.25, 0.5, 1.0]), st.floats(0.01, 1.0)),
    every=st.integers(1, 5),
    band=st.sampled_from([0.0, 0.02, 0.1]),
    costs=st.sampled_from(COST_MODELS[:2]),
)
def test_one_asset_equals_reference_constant_mix_operation_for_operation(seed, w, every, band, costs):
    panel = mix_panel(50, seed, 1, vols=(0.04,), gaps=(0.01,))
    mine = pf.rebalance_mix({"targets": {"A": w}, "band": band, "every": every}, panel, costs)
    ref = reference.constant_mix({"weight": w, "every": every, "band": band}, pf.asset_bars(panel, "A"), costs)
    for col in RESULT_COLUMNS:
        np.testing.assert_array_equal(mine[col].to_numpy(), ref[col].to_numpy(), err_msg=col)
    np.testing.assert_array_equal(mine["w_A"].to_numpy(), mine["position"].to_numpy())
    assert mine.attrs["n_trades"] == ref.attrs["n_trades"]
    np.testing.assert_array_equal(mine.attrs["fills"]["price"], ref.attrs["trades"]["price"])


# ------------------------------------------------------------------------------- accounting and look-ahead


@given(case=mix_cases(), costs=st.sampled_from(STOCK_MODELS + COST_MODELS[:2]))
def test_accounting_equals_an_independent_book_for_any_assets(case, costs):
    """Every column, every leg (asset, side, units, price, usd, cost) and the trade returns against
    ``test_portfolio.unit_book`` (units and cash, sharing no code with the engine), to 1e-12 of the book.
    ``scheduled_mix`` changes its targets, so the book replays each order's own targets segment by segment."""
    panel, rule, params = case
    result = rule(params, panel, costs)
    if rule is pf.scheduled_mix:
        _check_schedule_against_book(panel, params["schedule"], result, costs)
        return
    out, legs, v_open, value, dust = unit_book(panel, params["targets"], result, costs)
    _compare(result, out, legs, v_open, value, dust, panel)


def _compare(result, out, legs, v_open, value, dust, panel):
    for col in [*RESULT_COLUMNS, *weight_columns(panel)]:
        np.testing.assert_allclose(result[col], out[col], rtol=0, atol=1e-12, err_msg=col)
    fills = result.attrs["fills"]
    assert len(fills) == len(legs)
    for row, leg in zip(fills.itertuples(index=False), legs, strict=True):
        assert (row.bar, row.asset) == (leg["bar"], leg["asset"])
        vo = v_open[sorted(set(fill_bars_of(result).tolist())).index(row.bar)]
        if leg["usd"] > 1e-12 * vo:
            assert row.side == leg["side"]
        for key in ("usd", "cost"):
            assert getattr(row, key) == pytest.approx(leg[key], rel=0, abs=1e-12 * vo)
        assert row.units * row.price == pytest.approx(leg["units"] * leg["price"], rel=0, abs=1e-12 * vo)
        assert row.price == leg["price"]
    assert (np.abs(dust) <= 1e-12).all()
    growth = np.prod(1.0 + result.attrs["trade_returns"]) if v_open else 1.0
    assert growth == pytest.approx(value[-1] / v_open[0] if v_open else 1.0, rel=1e-11)


def _check_schedule_against_book(panel, schedule, result, costs):
    """Replay a schedule in coin units and cash: each fill swaps to the targets ordered at the close before it."""
    assets = pf.panel_assets(panel)
    o = {a: panel[(a, "open")].to_numpy() for a in assets}
    c = {a: panel[(a, "close")].to_numpy() for a in assets}
    traded = {(int(b), a) for b, a in zip(result.attrs["fills"]["bar"], result.attrs["fills"]["asset"], strict=True)}
    fills = set(fill_bars_of(result).tolist())
    units, cash = dict.fromkeys(assets, 0.0), costs.capital_usd
    prev = cash
    for t in range(1, len(panel)):
        if t in fills:
            target = {a: float(schedule[t - 1].get(a, 0.0)) for a in assets}
            vo = cash + sum(units[a] * o[a][t] for a in assets)
            paid = 0.0
            for a in assets:
                if (t, a) in traded:
                    usd = abs(target[a] * vo - units[a] * o[a][t])
                    sale = target[a] < units[a] * o[a][t] / vo
                    paid += usd * (costs.rate(a, sale) if isinstance(costs, StockCosts) else costs.rate(usd))
                    paid += 0.0 if isinstance(costs, StockCosts) else costs.gas_usd_per_trade
            assert result["cost"].iloc[t] == pytest.approx(paid / vo, rel=0, abs=1e-12)
            after = vo - paid
            units = {a: target[a] * after / o[a][t] for a in assets}
            cash = (1.0 - sum(target.values())) * after
        value = cash + sum(units[a] * c[a][t] for a in assets)
        assert result["ret"].iloc[t] == pytest.approx(value / prev - 1.0, rel=0, abs=1e-12)
        for a in assets:
            assert result[f"w_{a}"].iloc[t] == pytest.approx(units[a] * c[a][t] / value, rel=0, abs=1e-12)
        prev = value


@given(case=mix_cases(), data=st.data())
def test_no_look_ahead_on_any_asset(case, data):
    """Tamper every field of every asset from ``cut`` on (keeping the opens of bar ``cut``): every row before ``cut``,
    the fill on bar ``cut``, the orders before ``cut`` and the fill-to-fill returns closed by ``cut`` are identical."""
    panel, rule, params = case
    cut = data.draw(st.integers(1, len(panel) - 1))
    tampered = tamper_from(panel, cut, data.draw(st.integers(0, 2**16)))
    costs = data.draw(st.sampled_from([STOCK, Costs()]))
    a, b = rule(params, panel, costs), rule(params, tampered, costs)
    cols = [*RESULT_COLUMNS, *weight_columns(panel)]
    np.testing.assert_array_equal(a[cols].to_numpy()[:cut], b[cols].to_numpy()[:cut])
    assert a["turnover"].iloc[cut] == b["turnover"].iloc[cut] and a["cost"].iloc[cut] == b["cost"].iloc[cut]
    fa, fb = a.attrs["fills"], b.attrs["fills"]
    pd.testing.assert_frame_equal(fa[fa["bar"] <= cut], fb[fb["bar"] <= cut])
    oa, ob = a.attrs["orders"], b.attrs["orders"]
    np.testing.assert_array_equal(oa[oa < cut], ob[ob < cut])
    ended = max(0, int((fill_bars_of(a) <= cut).sum()) - 1)
    np.testing.assert_array_equal(a.attrs["trade_returns"][:ended], b.attrs["trade_returns"][:ended])


# ----------------------------------------------------------------------------------------- invariances


@given(panel=mix_panels(min_assets=2), data=st.data())
def test_reordering_the_assets_changes_nothing_beyond_round_off(panel, data):
    assets = pf.panel_assets(panel)
    w = data.draw(mix_targets(assets))
    order = data.draw(st.permutations(assets))
    total = 0.0
    for a in order:
        total += w.get(a, 0.0)
    assume(total <= 1.0)  # a sum of exactly 1 in one order can be 1 + 1 ulp in another, which is refused
    shuffled = pf.make_mix_panel({a: pf.asset_bars(panel, a) for a in order}, snapshot_id="mix-test")
    params = {"targets": w, "band": data.draw(st.sampled_from([0.0, 0.03])), "every": data.draw(st.integers(1, 4))}
    costs = data.draw(st.sampled_from([STOCK, Costs()]))
    a, b = pf.rebalance_mix(params, panel, costs), pf.rebalance_mix(params, shuffled, costs)
    for col in [*RESULT_COLUMNS, *weight_columns(panel)]:
        np.testing.assert_allclose(a[col], b[col], rtol=0, atol=1e-12, err_msg=col)
    assert a.attrs["n_trades"] == b.attrs["n_trades"]
    np.testing.assert_allclose(a.attrs["trade_returns"], b.attrs["trade_returns"], rtol=0, atol=1e-11)
    key = ["bar", "asset"]
    fa = a.attrs["fills"].sort_values(key).reset_index(drop=True)
    fb = b.attrs["fills"].sort_values(key).reset_index(drop=True)
    pd.testing.assert_frame_equal(fa[key], fb[key])
    np.testing.assert_allclose(fa["usd"], fb["usd"], rtol=1e-9, atol=1e-9)


@given(seed=st.integers(0, 2**31), w=st.floats(0.05, 1.0), every=st.integers(1, 5), costs=st.sampled_from(
    [StockCosts(default_half_spread_bps=4.0, sell_fee_bps=0.3), StockCosts.zero(),
     Costs(pool_fee_bps=20.0, slippage_bps=((1.0, 0.0),), gas_usd_per_trade=0.0)]
))
def test_splitting_one_holding_into_two_identical_assets_gives_the_same_book(seed, w, every, costs):
    """With costs proportional to each leg (no gas, no size dependence), A at w equals A and its twin A2 at w/2 each:
    the same returns, costs and turnover, and w_A + w_A2 = w_A (to round-off). Band 0: a band is judged per asset,
    so a split holding drifts half as far from each half-target and a band > 0 would decide differently."""
    bars = random_bars(60, seed, 0.04, 0.01, 100.0)
    one = pf.make_mix_panel({"A": bars, "B": random_bars(60, seed + 1, 0.03, 0.01, 50.0)}, snapshot_id="s")
    two = pf.make_mix_panel(
        {"A": bars, "A2": bars.copy(), "B": random_bars(60, seed + 1, 0.03, 0.01, 50.0)}, snapshot_id="s"
    )
    a = pf.rebalance_mix({"targets": {"A": w * 0.8, "B": 0.2 * w}, "band": 0.0, "every": every}, one, costs)
    b = pf.rebalance_mix(
        {"targets": {"A": w * 0.4, "A2": w * 0.4, "B": 0.2 * w}, "band": 0.0, "every": every}, two, costs
    )
    for col in RESULT_COLUMNS:
        np.testing.assert_allclose(a[col], b[col], rtol=0, atol=1e-12, err_msg=col)
    np.testing.assert_allclose(a["w_A"], b["w_A"] + b["w_A2"], rtol=0, atol=1e-12)
    np.testing.assert_allclose(a["w_B"], b["w_B"], rtol=0, atol=1e-12)


def test_close_only_bars_fill_at_the_next_close():
    """Data with daily closes only comes as bars with open = high = low = close (plan 3.2). A decision at close t
    fills at the open of t+1, which IS close t+1: a full day late. The fill log's price is close t+1, and the fill
    bar's return is (1 + sum w0 g)(1 - cost) with g the close-to-close move and nothing after the fill."""
    rng = np.random.default_rng(5)
    index = pd.date_range("1926-07-01", periods=40, freq="D", tz="UTC", name="ts")
    frames = {}
    for asset, start in (("MKT", 100.0), ("TBILL", 1.0)):
        close = start * np.exp(np.cumsum(rng.normal(0.0, 0.01 if asset == "MKT" else 0.0002, 40)))
        frames[asset] = pd.DataFrame(
            {"open": close, "high": close, "low": close, "close": close, "volume": np.zeros(40)}, index=index
        )
    panel = pf.make_mix_panel(
        frames, snapshot_id="close-only", alignment={"rule": "close-only: open = high = low = close"}
    )
    result = pf.rebalance_mix({"targets": {"MKT": 0.6, "TBILL": 0.4}, "band": 0.01, "every": 5}, panel, STOCK)
    close = {a: panel[(a, "close")].to_numpy() for a in ("MKT", "TBILL")}
    fills = result.attrs["fills"]
    assert len(fills) > 2
    for row in fills.itertuples(index=False):
        assert row.price == close[row.asset][row.bar]  # the close of the fill bar, not of the decision bar
    w = result[["w_MKT", "w_TBILL"]].to_numpy()
    for t in fill_bars_of(result):
        g = [close[a][t] / close[a][t - 1] - 1.0 for a in ("MKT", "TBILL")]
        drift = 1.0 + w[t - 1] @ g
        assert 1.0 + result["ret"].iloc[t] == pytest.approx(drift * (1.0 - result["cost"].iloc[t]), rel=1e-14)
        np.testing.assert_allclose(w[t], [0.6, 0.4], rtol=1e-14)  # nothing moves after a fill at the close
