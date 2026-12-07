"""The qa-tester's scenario library and helpers (`tests/qa/scenarios.py`, `tests/qa/helpers.py`).

Every daily scenario builds, passes both validators (``portfolio.validate_panel`` and
``interface.validate_bars``), is deterministic per seed and differs across seeds, and has the shape its name
promises. A smoke run per scenario: ``portfolio.rebalance`` at a 50/50 mix (25% BTC, 25% ETH, 50% USDC; band 0.1,
every 1, Steady's limits as read, the 2-point headroom) on ``costs_at(5000)``, checked against the independent
book of coin units and cash (``test_portfolio.unit_book``), and ``reference.buy_and_hold`` on BTC's bars.
Synthetic data only; no number here is a study result.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from hypothesis import given

from lab.runner import portfolio as pf
from lab.runner import reference
from lab.runner.interface import validate_bars, validate_result
from lab.runner.reference import Costs
from tests.qa import helpers as H
from tests.qa import scenarios as S

PRICE = ("open", "high", "low", "close")
SEEDS = (0, 1)
DAY = pd.Timedelta(days=1)


def closes(name, seed=0, asset="BTC", n=None) -> np.ndarray:
    return S.frames(name, seed, n)[asset]["close"].to_numpy()


def peak_to_trough(c: np.ndarray) -> float:
    """The largest fall from a running peak to a later close, as a positive fraction."""
    return float(1.0 - (c / np.maximum.accumulate(c)).min())


# --------------------------------------------------------------------------------------------- the library


def test_the_library_names_every_scenario_of_the_role_file():
    assert set(S.SCENARIOS) == {
        "calm", "crash80", "flash_crash", "flat200", "discrete", "gaps", "missing_close", "diverge",
        "scaled_up", "scaled_down", "whipsaw", "two_bar", "ruin", "hourly_long",
    }  # fmt: skip
    assert S.DAILY_SCENARIOS == tuple(n for n in S.SCENARIOS if n != "hourly_long")


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("name", S.DAILY_SCENARIOS)
def test_every_daily_scenario_passes_both_validators(name, seed):
    panel = S.panel(name, seed)
    pf.validate_panel(panel)
    bars = S.bars(name, seed)
    validate_bars(bars)
    assert len(panel) == len(bars) == S.SCENARIOS[name].default_n
    for idx in (panel.index, bars.index):
        assert idx.unit == "us" and str(idx.tz) == "UTC" and idx.name == "ts"
    assert bars.index.equals(panel.index)
    assert list(bars.columns) == list(pf.FIELDS) and (bars.dtypes == np.float64).all()
    assert bars.attrs == {}
    np.testing.assert_array_equal(panel["BTC"].to_numpy(), bars.to_numpy())
    assert panel.attrs["snapshot_id"] == f"qa-{name}-s{seed}"
    for asset in pf.ASSETS:
        frame = panel[asset]
        assert (frame["volume"] > 0).all()
        assert (frame["high"] >= frame[["open", "close"]].max(axis=1)).all()
        assert (frame["low"] <= frame[["open", "close"]].min(axis=1)).all()
        assert (frame["low"] > 0).all()
    pf.asset_bars(panel, "ETH")  # the ETH single-asset frame reads too


@pytest.mark.parametrize("name", S.DAILY_SCENARIOS)
def test_deterministic_per_seed_and_different_across_seeds(name):
    a, b = S.panel(name, 7), S.panel(name, 7)
    pd.testing.assert_frame_equal(a, b, check_exact=True)
    assert a.attrs == b.attrs
    assert a is not b and not np.shares_memory(a.to_numpy(), b.to_numpy())
    other = S.panel(name, 8)
    assert not np.array_equal(a[("BTC", "close")].to_numpy(), other[("BTC", "close")].to_numpy())
    assert not np.array_equal(a[("ETH", "close")].to_numpy(), other[("ETH", "close")].to_numpy())


@given(S.scenario_cases(max_seed=2**31))
def test_any_drawn_name_and_seed_builds_a_valid_panel(case):
    name, seed = case
    assert name in S.DAILY_SCENARIOS
    pf.validate_panel(S.panel(name, seed))


def test_n_is_checked_and_custom_lengths_build():
    assert len(S.panel("calm", 0, n=50)) == 50
    assert len(S.panel("crash80", 0, n=430)) == 430
    for name, s in S.SCENARIOS.items():
        with pytest.raises(ValueError, match="n must be"):
            S.frames(name, 0, n=s.min_n - 1)
    with pytest.raises(ValueError, match="n must be"):
        S.frames("two_bar", 0, n=3)
    with pytest.raises(ValueError, match="seed"):
        S.frames("calm", -1)
    with pytest.raises(ValueError, match="unknown scenario"):
        S.panel("nope")


# --------------------------------------------------------------------------------------------- the shapes


@pytest.mark.parametrize("seed", SEEDS)
def test_calm_moves_a_little_every_day(seed):
    for asset in pf.ASSETS:
        r = np.diff(np.log(closes("calm", seed, asset)))
        assert np.abs(r).max() < 0.10 and r.std() > 0.005


@pytest.mark.parametrize("seed", SEEDS)
def test_crash80_falls_at_least_75_percent_over_about_a_year(seed):
    panel = S.panel("crash80", seed)
    for asset in pf.ASSETS:
        c = panel[(asset, "close")].to_numpy()
        assert peak_to_trough(c) >= 0.75
        # the knots are exact: the close of 2017-12-17 (row 60) to the close 365 days later (row 425)
        assert 1.0 - c[425] / c[60] == pytest.approx(0.83 if asset == "BTC" else 0.90, rel=1e-12)
    assert panel.index[60] == pd.Timestamp("2017-12-17", tz="UTC")


@pytest.mark.parametrize("seed", SEEDS)
def test_flash_crash_has_one_day_of_minus_35_percent_or_worse_and_recovers_within_a_month(seed):
    fr = S.frames("flash_crash", seed)
    for asset in pf.ASSETS:
        c = fr[asset]["close"].to_numpy()
        r = c[1:] / c[:-1] - 1.0
        crash = np.flatnonzero(r <= -0.35) + 1
        assert len(crash) == 1
        t = int(crash[0])
        assert fr[asset].index[t] == pd.Timestamp("2020-03-12", tz="UTC")
        assert fr[asset]["open"].iloc[t] == c[t - 1]  # the crash happens inside the bar
        assert c[t + 1 : t + 31].max() >= c[t - 1] * (1.0 - 1e-12)


@pytest.mark.parametrize("seed", SEEDS)
def test_flat200_is_flat_for_exactly_200_rows_inside_a_moving_series(seed):
    panel = S.panel("flat200", seed)
    rows = None
    for asset in pf.ASSETS:
        f = panel[asset]
        flat = (f["open"] == f["close"]) & (f["high"] == f["close"]) & (f["low"] == f["close"])
        flat &= f["close"] == f["close"].shift(1)  # the same price as the day before
        idx = np.flatnonzero(flat.to_numpy())
        assert len(idx) == 200 and np.all(
            np.diff(idx) == 1
        )  # the first flat row opens at the last moving close
        assert rows is None or np.array_equal(rows, idx)
        rows = idx
        c = f["close"].to_numpy()
        assert c[: idx[0] - 1].std() > 0 and c[idx[-1] + 1 :].std() > 0


@pytest.mark.parametrize("seed", SEEDS)
def test_discrete_prices_are_cents_with_exact_repeats(seed):
    for asset in pf.ASSETS:
        f = S.frames("discrete", seed)[asset]
        prices = f[list(PRICE)].to_numpy()
        assert np.array_equal(np.round(prices, 2), prices)
        assert np.abs(prices * 100.0 - np.round(prices * 100.0)).max() < 1e-6
        c = f["close"].to_numpy()
        o = f["open"].to_numpy()
        earlier = {}
        far_repeats = 0
        for t, x in enumerate(c):
            if x in earlier and t - earlier[x] > 1:
                far_repeats += 1
            earlier.setdefault(x, t)
        assert far_repeats >= 50  # a close equal, bit for bit, to an earlier close that is not the day before
        assert (o[1:] == c[:-1]).mean() > 0.5  # mostly opens at exactly the previous close
        assert (c[1:] == c[:-1]).sum() >= 10  # flat days


@pytest.mark.parametrize("seed", SEEDS)
def test_gaps_open_up_to_30_percent_away_from_the_previous_close(seed):
    for asset in pf.ASSETS:
        f = S.frames("gaps", seed)[asset]
        g = f["open"].to_numpy()[1:] / f["close"].to_numpy()[:-1] - 1.0
        assert np.abs(g).max() <= 0.30 + 1e-9
        assert g.max() >= 0.30 - 1e-9 and g.min() <= -0.30 + 1e-9
        assert (np.abs(g) > 0.05).sum() >= 30


@pytest.mark.parametrize("seed", SEEDS)
def test_missing_close_lacks_exactly_2018_01_13(seed):
    idx = S.panel("missing_close", seed).index
    steps = np.diff(idx.asi8)
    assert (steps == 2 * DAY.value // 1000).sum() == 1  # microseconds
    assert (steps == DAY.value // 1000).sum() == len(idx) - 2
    assert pd.Timestamp("2018-01-13", tz="UTC") not in idx
    for day in ("2018-01-12", "2018-01-14"):
        assert pd.Timestamp(day, tz="UTC") in idx
    full = pd.date_range(idx[0], idx[-1], freq="D")
    assert full.difference(idx).tolist() == [pd.Timestamp("2018-01-13", tz="UTC")]


@pytest.mark.parametrize("seed", SEEDS)
def test_diverge_sends_btc_up_and_eth_down(seed):
    b, e = closes("diverge", seed, "BTC"), closes("diverge", seed, "ETH")
    assert b[-1] / b[0] >= 2.0 and e[-1] / e[0] <= 0.4


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize(("name", "factor"), [("scaled_up", 1000.0), ("scaled_down", 1.0 / 1000.0)])
def test_scaled_scenarios_are_calm_times_a_factor(name, factor, seed):
    calm, scaled = S.frames("calm", seed), S.frames(name, seed)
    for asset in pf.ASSETS:
        for col in PRICE:
            np.testing.assert_array_equal(scaled[asset][col].to_numpy(), calm[asset][col].to_numpy() * factor)
        np.testing.assert_array_equal(scaled[asset]["volume"].to_numpy(), calm[asset]["volume"].to_numpy())


@pytest.mark.parametrize("seed", SEEDS)
def test_whipsaw_oscillates_12_percent_around_its_level(seed):
    for asset, level in (("BTC", 10_000.0), ("ETH", 300.0)):
        x = closes("whipsaw", seed, asset) / level
        assert 0.86 <= x.min() <= 0.90 and 1.10 <= x.max() <= 1.14
        crossings = int((np.diff(np.sign(x - 1.0)) != 0).sum())
        assert crossings >= 2 * 400 // 21 - 1  # every half period, at most 20 bars a period
        assert peak_to_trough(x) >= 0.18  # each swing falls through a 10% and a 15% brake line


def test_two_bar_is_the_shortest_valid_panel():
    panel = S.panel("two_bar", 3)
    assert len(panel) == 2
    validate_bars(S.bars("two_bar", 3))


@pytest.mark.parametrize("seed", SEEDS)
def test_ruin_falls_99_percent_and_gas_outgrows_a_50_usd_wallet(seed):
    panel = S.panel("ruin", seed)
    for asset in pf.ASSETS:
        assert peak_to_trough(panel[(asset, "close")].to_numpy()) >= 0.99
    params = {
        "w_btc": 0.25,
        "w_eth": 0.25,
        "band": 0.0,
        "every": 1,
        **H.limit_params(),
        "headroom": H.HEADROOM,
    }
    costs = H.costs_at(50)
    with pytest.raises(ValueError, match="it cannot pay them"):
        pf.rebalance(params, panel, costs)
    # the refusal is the independent book's: same bar, every earlier fill paid (test_portfolio.run_checked)
    cut, before = H.run_checked(pf.rebalance, params, panel, costs)
    assert len(cut) < len(panel)
    validate_result(before, cut)


@pytest.fixture(scope="module")
def hourly():
    return S.frames("hourly_long", 0)


def test_hourly_long_is_six_years_of_hourly_bars(hourly):
    for frame in hourly.values():
        validate_bars(frame)
    idx = hourly["BTC"].index
    assert len(idx) == 52_584 and idx.unit == "us"
    assert idx[0] == pd.Timestamp("2017-01-01 01:00", tz="UTC") and idx[-1] == pd.Timestamp(
        "2023-01-01", tz="UTC"
    )
    assert (np.diff(idx.asi8) == 3_600_000_000).all()
    assert hourly["ETH"].index.equals(idx)


# --------------------------------------------------------------------------------------------- the helpers


def test_helpers_read_config_and_reexport_the_independent_checkers():
    assert H.WALLETS == (50, 500, 5_000, 50_000, 1_000_000)
    for capital in H.WALLETS:
        costs = H.costs_at(capital)
        assert costs == Costs.from_yaml(capital_usd=capital) and costs.capital_usd == capital
        double = H.costs_at(capital, stress=2.0)
        assert double == costs.stressed(2.0) and double.gas_usd_per_trade == 2.0 * costs.gas_usd_per_trade
    lim = H.steady_limits()
    assert lim == pf.risk_limits("steady")
    assert H.limit_params() == {"min_cash": lim["min_cash"], "max_coin": lim["max_coin"]}
    for name in ("unit_book", "random_panel", "run_checked", "vector_book", "build_bars", "tamper_from"):
        assert callable(getattr(H, name))
    validate_bars(H.build_bars([100.0, 101.0, 99.5]))
    with pytest.raises(AttributeError):
        _ = H.not_a_helper


# --------------------------------------------------------------------------------------------- smoke runs

MIX = {"w_btc": 0.25, "w_eth": 0.25, "band": 0.1, "every": 1, "headroom": H.HEADROOM}


@pytest.mark.parametrize("name", S.DAILY_SCENARIOS)
def test_smoke_rebalance_and_buy_and_hold_on_every_scenario(name):
    panel = S.panel(name, 0)
    costs = H.costs_at(5_000)
    params = {**MIX, **H.limit_params()}
    result = pf.rebalance(params, panel, costs)
    validate_result(result, panel)
    out, legs, _, _, dust = H.unit_book(panel, H.target_of(params), result, costs)
    assert (out["cost"] < 1.0).all() and (dust <= 1e-12).all()
    for col in H.ALL_COLUMNS:
        np.testing.assert_allclose(result[col].to_numpy(), out[col], rtol=0, atol=1e-12, err_msg=col)
    assert len(result.attrs["fills"]) == len(legs)
    bars = S.bars(name, 0)
    hold = reference.buy_and_hold({}, bars, costs)
    validate_result(hold, bars)
    assert hold.attrs["n_trades"] == (1 if len(bars) > 1 else 0)
