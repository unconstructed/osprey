"""QA journeys: the single-asset engines and Balanced dip buying (qa-tester round 1, 2026-12-07, base 31ac579, seed 20261207).

A Balanced customer's dip buy ("buys BTC or ETH after a set drop, capped", with a stop-loss; docs/app/features.md and
AGENTS.md "Strategies to build first") is ``reference.dip_buy``: drop, lookback, a cap on the position (``weight``),
a stop, an optional holding period and optional volatility sizing (realised, or a model's forecast column). It and the
benchmarks (buy-and-hold, the 50/50 monthly rebalance, random entries) run on both single-asset engines,
``lab.runner.reference`` and ``lab.runner.nautilus``, at every wallet size the app offers (50 to 1,000,000 USD), with
``config/costs.yaml``'s costs at 1x and 2x, in every daily market of ``tests/qa/scenarios.py``.

Each journey checks, with code written here from the docstrings of ``reference.dip_buy`` and ``nautilus.py``:

- the engines agree: the same fills on the same bars, every column within ``nautilus.TOL`` plus the documented
  12-decimal unit rounding (a buy is rounded down to 1e-12 coin units, at most ~1e-12 x price / book of the weight;
  the observed worst over this round's sweep was 1.6 such steps, the allowance here is 4), and the documented
  ``MIN_LEG`` round-off legs (a reference fill of at most ``MIN_LEG`` of the book that Nautilus does not send);
- a fill the wallet cannot pay is refused by both engines on the same bar, never paid from negative cash;
- ``validate_result`` passes on every output; no NaN or inf;
- the dip buy's fills are exactly those an independent statement of the rule gives: entry at the open after a dip
  close (never at the open after an exit), sized min(cap, vol_target / vol) with the forecast's fallbacks, the stop
  exit at the open after the first close at or below entry open x (1 - stop), the hold exit at entry + hold, and the
  last close's decision never filled;
- no look-ahead on Nautilus too (tamper the future): rows and fills before the cut are bit-identical;
- the same inputs give the same bytes, run twice and in a 2-worker process pool of ``nautilus.wrap(rule)``.

A journey's returns are never study results (AGENTS.md hard rule 3). Findings of this round are not tested here;
each has a strict xfail in the round report (constant_mix with band 0 on Nautilus decides a rebalance the reference
does not at a close that equals the fill open; ``TOL`` does not hold at a 50 USD wallet with BTC at 100,000 USD).
"""

from __future__ import annotations

import math
import multiprocessing
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from lab.runner import nautilus, reference
from lab.runner.interface import RESULT_COLUMNS, validate_result
from tests.qa import helpers as H
from tests.qa import scenarios as S

COLS = list(RESULT_COLUMNS)
STEPS = 4.0  # allowance for the documented 12-decimal unit rounding, in units of 1e-12 x max price / min book
REFUSAL = "it cannot pay them"
STRESS = (
    "crash80",
    "flash_crash",
    "discrete",
    "flat200",
    "gaps",
    "missing_close",
    "scaled_up",
    "scaled_down",
    "ruin",
    "two_bar",
)

BENCHMARKS = (
    ("buy_and_hold", reference.buy_and_hold, {}),
    ("buy_and_hold_half", reference.buy_and_hold, {"weight": 0.5}),
    ("fifty_fifty_monthly", reference.constant_mix, {"weight": 0.5, "every": 30}),
    ("random_entry", reference.random_entry, {"n_trades": 0, "hold": 1}),  # sized to the bars below
)


# ------------------------------------------------------------------------------------------------ helpers


def both(rule, params, bars, costs):
    """``(ref, nt, None)``, or ``(None, None, (ref_msg, nt_msg))`` when either engine refuses."""
    try:
        ref, ref_err = rule(params, bars, costs), None
    except ValueError as exc:
        ref, ref_err = None, str(exc)
    try:
        nt, nt_err = nautilus.run(rule, params, bars, costs), None
    except ValueError as exc:
        nt, nt_err = None, str(exc)
    if ref_err is None and nt_err is None:
        return ref, nt, None
    return None, None, (ref_err, nt_err)


def assert_same_refusal(errors) -> None:
    """Both engines refuse the same unpayable fill, on the same bar (the message's cost share is printed from each
    engine's own book, so only the text up to the share is compared)."""
    ref_err, nt_err = errors
    assert ref_err is not None and nt_err is not None, (
        f"only one engine refused: ref={ref_err!r} nt={nt_err!r}"
    )
    assert REFUSAL in ref_err and REFUSAL in nt_err
    assert ref_err.split(" are ")[0] == nt_err.split(" are ")[0]


def fill_bars(result: pd.DataFrame, bars: pd.DataFrame) -> list[int]:
    return [int(i) for i in bars.index.get_indexer(result.attrs["trades"]["ts"])]


def assert_engines_agree(ref: pd.DataFrame, nt: pd.DataFrame, bars: pd.DataFrame, capital: float) -> None:
    """Same fills on the same bars and every column within TOL plus the documented 12-decimal rounding; a reference
    fill Nautilus skips must be a documented MIN_LEG round-off leg, and the columns are compared up to it (after it
    the books differ by that fill's cost, TESTING.md #83)."""
    for res in (ref, nt):
        validate_result(res, bars)
        assert np.isfinite(res[COLS].to_numpy()).all()
        assert np.isfinite(res.attrs["trade_returns"]).all()
    rf, nf = fill_bars(ref, bars), fill_bars(nt, bars)
    assert set(nf) <= set(rf), f"Nautilus filled on bars the reference did not: {sorted(set(nf) - set(rf))}"
    skipped = sorted(set(rf) - set(nf))
    rlog = ref.attrs["trades"].set_index(bars.index.get_indexer(ref.attrs["trades"]["ts"]))
    for t in skipped:  # documented: a leg of at most MIN_LEG of the book is never sent
        assert rlog.loc[t, "turnover"] <= nautilus.MIN_LEG, f"bar {t}: Nautilus skipped a real fill"
    end = skipped[0] if skipped else len(bars)
    value = capital * np.cumprod(1.0 + ref["ret"].to_numpy()[:end])
    bound = nautilus.TOL + STEPS * 1e-12 * float(bars["close"].max()) / float(value.min())
    diff = np.abs(nt[COLS].to_numpy()[:end] - ref[COLS].to_numpy()[:end])
    assert diff.max(initial=0.0) <= bound, f"engines differ by {diff.max():.3g} > {bound:.3g}"
    nlog = nt.attrs["trades"].set_index(bars.index.get_indexer(nt.attrs["trades"]["ts"]))
    common = [t for t in rf if t < end]
    assert list(nlog.index[nlog.index < end]) == common
    if common:
        np.testing.assert_array_equal(nlog.loc[common, "price"], rlog.loc[common, "price"])
        assert list(nlog.loc[common, "side"]) == list(rlog.loc[common, "side"])
        for col in ("weight_before", "weight_after", "turnover", "cost"):
            np.testing.assert_allclose(nlog.loc[common, col], rlog.loc[common, col], rtol=0, atol=bound)


def realised_vol(close: np.ndarray, window: int) -> np.ndarray:
    """Annualised sample std (ddof 1) of the last ``window`` log returns, sqrt(365); NaN before a full window."""
    vol = np.full(len(close), np.nan)
    lr = np.log(close[1:] / close[:-1])
    for t in range(window, len(close)):
        vol[t] = np.std(lr[t - window : t], ddof=1) * math.sqrt(365.0)
    return vol


def expected_dip_fills(bars: pd.DataFrame, p: dict) -> list[tuple[int, float]]:
    """``(fill bar, target)`` of every fill ``dip_buy`` must make, written from its docstring alone."""
    close, opens = bars["close"].to_numpy(float), bars["open"].to_numpy(float)
    n = len(close)
    drop, lb = p["drop"], p["lookback"]
    stop, hold, cap = p.get("stop"), p.get("hold"), p.get("weight", 1.0)
    signal = [t >= lb and close[t] / close[t - lb : t + 1].max() - 1.0 <= -drop for t in range(n)]
    if p.get("vol_target") is None:
        size = np.full(n, cap)
    else:
        vol = realised_vol(close, p.get("vol_lookback", 20))
        forecast = bars[p["vol_col"]].to_numpy(float) if p.get("vol_col") else None
        if forecast is not None:
            vol = np.where(np.isfinite(forecast), forecast, vol)
        size = np.array([cap if not v > 0 else min(cap, p["vol_target"] / v) for v in vol])
        size[np.isnan(vol)] = np.nan
        if forecast is not None:
            size[np.isfinite(forecast) & (forecast <= 0)] = np.nan
    fills, entry_bar, entry_price, exit_bar = [], None, math.nan, None
    for t in range(n - 1):  # the last close's decision is never filled
        target = None
        if entry_bar is None:
            if exit_bar != t and signal[t] and not math.isnan(size[t]):
                target = float(size[t])
        elif stop and close[t] <= entry_price * (1.0 - stop):
            target = 0.0
        elif hold is not None and t - entry_bar + 1 >= hold:
            target = 0.0
        if target is not None:
            fills.append((t + 1, target))
            if target > 0:
                entry_bar, entry_price = t + 1, opens[t + 1]
            else:
                entry_bar, exit_bar = None, t + 1
    return fills


def assert_dip_rule(
    res: pd.DataFrame, bars: pd.DataFrame, p: dict, atol: float, wallet: float | None = None
) -> None:
    """The fills are the rule's, at the rule's weights. With ``wallet`` (the Nautilus runner), each fill's weight may
    also be off by two 1e-12-coin steps at its price, as a fraction of the wallet before it: the quantity rounded
    down to 12 decimals and the one step ``_affordable`` holds back (#83 (a)). TESTING.md #97: at the ``scaled_up``
    scenario's 12.1 million USD coin on an 11.77 USD wallet one step is 1.03e-6 of the wallet, above a fixed 1e-6."""
    want = expected_dip_fills(bars, p)
    assert fill_bars(res, bars) == [t for t, _ in want]
    log = res.attrs["trades"]
    bound = np.full(len(want), atol)
    if wallet is not None:
        value = wallet * np.cumprod(1.0 + res["ret"].to_numpy())
        bars_at = np.array([t for t, _ in want], dtype=int)
        bound = bound + 2e-12 * log["price"].to_numpy() / value[bars_at - 1]
    off = np.abs(log["weight_after"].to_numpy() - np.array([w for _, w in want]))
    assert (off <= bound + 1e-12 * np.abs([w for _, w in want])).all(), (off - bound).max()
    np.testing.assert_array_equal(log["price"].to_numpy(), bars["open"].to_numpy()[[t for t, _ in want]])


def run_dip_journey(name, seed, wallet, stress, p) -> None:
    bars = S.bars(name, seed)
    if p.get("vol_col"):
        bars = bars.assign(fcast=forecast_column(bars, seed))
    ref, nt, errors = both(reference.dip_buy, p, bars, H.costs_at(wallet, stress))
    if errors:
        assert_same_refusal(errors)
        return
    assert_engines_agree(ref, nt, bars, wallet)
    assert_dip_rule(ref, bars, p, atol=0.0)
    assert_dip_rule(nt, bars, p, atol=1e-6, wallet=wallet)
    assert nt.attrs["n_trades"] == ref.attrs["n_trades"]
    assert len(nt.attrs["trade_returns"]) == len(ref.attrs["trade_returns"])


def forecast_column(bars: pd.DataFrame, seed: int) -> np.ndarray:
    """A point-in-time 'model' forecast: NaN for the first 30 closes (no model yet), an infinite value, a value <= 0
    (no entry may be sized from it), otherwise a seeded annualised volatility in [0.2, 2]."""
    rng = np.random.default_rng(seed)
    f = rng.uniform(0.2, 2.0, len(bars))
    f[:30] = np.nan
    f[rng.integers(0, len(bars), 3)] = np.inf
    f[rng.integers(0, len(bars), 5)] = rng.choice([0.0, -0.5])
    return f


# ---------------------------------------------------------------------------------------------- journeys


@pytest.mark.parametrize("name", S.DAILY_SCENARIOS)
def test_benchmarks_agree_on_both_engines_at_every_wallet_and_cost(name):
    """Buy-and-hold (full and half), the 50/50 monthly rebalance and random entries, every wallet, 1x and 2x."""
    bars = S.bars(name, 0)
    for label, rule, params in BENCHMARKS:
        if label == "random_entry":
            params = {"n_trades": min(4, (len(bars) - 1) // 6), "hold": 5, "seed": 3}
        for wallet in H.WALLETS:
            for stress in (1.0, 2.0):
                ref, nt, errors = both(rule, params, bars, H.costs_at(wallet, stress))
                if errors:
                    assert_same_refusal(errors)
                    continue
                assert_engines_agree(ref, nt, bars, wallet)


DIP = st.fixed_dictionaries(
    {
        "drop": st.sampled_from([0.02, 0.05, 0.1, 0.15, 0.25, 0.4]),
        "lookback": st.sampled_from([1, 3, 7, 14, 30, 60, 90]),
        "stop": st.sampled_from([None, 0.02, 0.05, 0.1, 0.2, 0.4]),
        "hold": st.sampled_from([None, 1, 5, 30, 60]),
        "weight": st.sampled_from([0.1, 0.25, 0.5, 0.75, 1.0]),
    }
)
VOL = st.one_of(
    st.just({}),
    st.fixed_dictionaries(
        {"vol_target": st.sampled_from([0.2, 0.6, 1.5]), "vol_lookback": st.sampled_from([2, 10, 30])}
    ),
    st.fixed_dictionaries({"vol_target": st.sampled_from([0.4, 1.0]), "vol_col": st.just("fcast")}),
)
BALANCED = {"drop": 0.1, "lookback": 20, "stop": 0.1, "hold": 30, "weight": 0.5}


@settings(deadline=None)
@given(
    case=S.scenario_cases(),
    wallet=st.sampled_from(H.WALLETS),
    stress=st.sampled_from([1.0, 2.0]),
    p=DIP,
    vol=VOL,
)
@example(case=("crash80", 0), wallet=50, stress=2.0, p=BALANCED, vol={})
@example(  # #97: one 1e-12-coin step at a 12.1 million USD price is 1.03e-6 of an 11.77 USD wallet
    case=("scaled_up", 206),
    wallet=50,
    stress=2.0,
    p={"drop": 0.05, "lookback": 30, "stop": None, "hold": 1, "weight": 0.1},
    vol={},
)
@example(case=("flash_crash", 1), wallet=500, stress=1.0, p=BALANCED | {"drop": 0.3, "lookback": 2}, vol={})
@example(case=("discrete", 2), wallet=5_000, stress=1.0, p=BALANCED | {"drop": 0.02, "stop": 0.02}, vol={})
@example(case=("flat200", 0), wallet=50_000, stress=2.0, p=BALANCED | {"hold": 1}, vol={})
@example(
    case=("gaps", 4),
    wallet=1_000_000,
    stress=1.0,
    p=BALANCED | {"weight": 1.0},
    vol={"vol_target": 0.6, "vol_lookback": 10},
)
@example(
    case=("missing_close", 0),
    wallet=5_000,
    stress=2.0,
    p=BALANCED,
    vol={"vol_target": 0.4, "vol_col": "fcast"},
)
@example(
    case=("scaled_up", 0), wallet=1_000_000, stress=1.0, p=BALANCED | {"drop": 0.02, "lookback": 3}, vol={}
)
@example(case=("scaled_down", 0), wallet=50, stress=1.0, p=BALANCED | {"drop": 0.02, "lookback": 3}, vol={})
@example(
    case=("ruin", 0), wallet=50, stress=1.0, p=BALANCED | {"drop": 0.05, "lookback": 3, "stop": 0.05}, vol={}
)
@example(case=("two_bar", 0), wallet=500, stress=1.0, p=BALANCED | {"drop": 0.0001, "lookback": 1}, vol={})
@example(
    case=("whipsaw", 5),
    wallet=500,
    stress=2.0,
    p=BALANCED | {"drop": 0.15, "lookback": 7, "stop": 0.05},
    vol={},
)
def test_a_balanced_customer_s_dip_buy_on_both_engines(case, wallet, stress, p, vol):
    """Drop, lookback, cap and stop across their ranges, with and without volatility sizing, at every wallet."""
    name, seed = case
    run_dip_journey(name, seed, wallet, stress, p | vol)


def test_a_stop_exits_at_the_next_open_after_the_stop_bar_on_both_engines():
    """crash80 at a 5,000 USD wallet: every exit before the hold limit is the open after the first close at or below
    the entry open x 0.9; at least one stop fires and no exit fills at its own stop bar."""
    bars = S.bars("crash80", 0)
    p = {"drop": 0.05, "lookback": 5, "stop": 0.1, "weight": 0.5}
    ref, nt, errors = both(reference.dip_buy, p, bars, H.costs_at(5_000))
    assert errors is None
    close, opens = bars["close"].to_numpy(), bars["open"].to_numpy()
    for res in (ref, nt):
        log = res.attrs["trades"]
        entries = [int(i) for i in bars.index.get_indexer(log.loc[log["weight_after"] > 0, "ts"])]
        exits = [int(i) for i in bars.index.get_indexer(log.loc[log["weight_after"] == 0, "ts"])]
        assert len(exits) >= 3
        for e, x in zip(entries, exits, strict=False):
            stop_bar = next(t for t in range(e, len(bars)) if close[t] <= opens[e] * 0.9)
            assert x == stop_bar + 1
            assert close[x - 1] <= opens[e] * 0.9 and (close[e : x - 1] > opens[e] * 0.9).all()


def test_the_last_close_s_decision_is_never_filled():
    """On the 2-bar panel only the decision at close 0 can fill; a dip at the last close never fills."""
    bars = S.bars("two_bar", 0)
    falling = bars.copy()
    falling.iloc[1, falling.columns.get_loc("close")] = falling["low"].iloc[1]  # close 1 at the bar's low
    for res in (
        reference.buy_and_hold({}, bars, H.costs_at(500)),
        nautilus.run(reference.buy_and_hold, {}, bars, H.costs_at(500)),
    ):
        assert fill_bars(res, bars) == [1]
    p = {"drop": 1e-9, "lookback": 1}
    assert falling["close"].iloc[1] < falling["close"].iloc[0]  # a dip at the last close
    for res in (
        reference.dip_buy(p, falling, H.costs_at(500)),
        nautilus.run(reference.dip_buy, p, falling, H.costs_at(500)),
    ):
        assert res.attrs["n_trades"] == 0 and (res["position"] == 0).all()


@pytest.mark.parametrize("wallet", [50, 500])
def test_a_fill_the_ruined_wallet_cannot_pay_is_refused_on_the_same_bar(wallet):
    """ruin (BTC -99.6%) with a fast stop-and-rebuy dip buy at 2x costs: both engines refuse the same fill."""
    bars = S.bars("ruin", 0)
    p = {"drop": 0.02, "lookback": 2, "stop": 0.02, "weight": 1.0}
    ref, nt, errors = both(reference.dip_buy, p, bars, H.costs_at(wallet, 2.0))
    if wallet == 50:
        assert errors is not None
    if errors:
        assert_same_refusal(errors)
    else:
        assert_engines_agree(ref, nt, bars, wallet)


# ---------------------------------------------------------------------------------------- no look-ahead


def tamper_from(bars: pd.DataFrame, cut: int, seed: int) -> pd.DataFrame:
    """Every field of every bar from ``cut`` on moved (OHLC scaled by a per-bar factor, volume doubled), except the
    open of bar ``cut``: that open is the fill price of the order decided at close cut - 1, so the fill on bar
    ``cut`` must not move either (as ``tests/contract``'s ``tamper_from``). Bar ``cut``'s high and low are widened
    to hold the kept open. TESTING.md #96: moving that open too let a real leg appear where the untouched run had
    only a round-off leg, which the Nautilus runner never sends (``MIN_LEG``, #83 (b)); sizing a fill at its own
    open is not look-ahead."""
    out = bars.copy()
    f = np.random.default_rng(seed).uniform(0.5, 1.6, len(bars) - cut)
    fill_open = float(out["open"].iloc[cut])
    for col in ("open", "high", "low", "close"):
        out.iloc[cut:, out.columns.get_loc(col)] = out[col].to_numpy()[cut:] * f
    out.iloc[cut, out.columns.get_loc("open")] = fill_open
    out.iloc[cut, out.columns.get_loc("high")] = max(float(out["high"].iloc[cut]), fill_open)
    out.iloc[cut, out.columns.get_loc("low")] = min(float(out["low"].iloc[cut]), fill_open)
    out.iloc[cut:, out.columns.get_loc("volume")] = out["volume"].to_numpy()[cut:] * 2.0
    return out


LOOKAHEAD_RULES = (
    (reference.dip_buy, {"drop": 0.05, "lookback": 5, "stop": 0.05, "hold": 10, "weight": 0.6}),
    (reference.dip_buy, {"drop": 0.03, "lookback": 3, "vol_target": 0.5, "vol_lookback": 5}),
    (reference.constant_mix, {"weight": 0.5, "every": 30}),
)


@settings(deadline=None)
@given(case=S.scenario_cases(), frac=st.floats(0.05, 0.95), rule_i=st.integers(0, len(LOOKAHEAD_RULES) - 1))
@example(case=("flash_crash", 0), frac=0.5, rule_i=0)
@example(case=("crash80", 0), frac=0.2, rule_i=1)
@example(case=("flat200", 1), frac=0.603515625, rule_i=2)  # #96: a round-off leg at the fill open of bar cut
def test_no_look_ahead_on_nautilus(case, frac, rule_i):
    name, seed = case
    bars = S.bars(name, seed)
    cut = max(1, min(len(bars) - 1, int(frac * len(bars))))
    rule, p = LOOKAHEAD_RULES[rule_i]
    costs = H.costs_at(5_000)
    tampered = tamper_from(bars, cut, seed)
    for runner in (rule, nautilus.wrap(rule)):
        a, b = runner(p, bars, costs), runner(p, tampered, costs)
        pd.testing.assert_frame_equal(a.iloc[:cut], b.iloc[:cut], check_exact=True)
        la, lb = a.attrs["trades"], b.attrs["trades"]
        before = bars.index[cut]
        pd.testing.assert_frame_equal(
            la[la["ts"] < before].reset_index(drop=True),
            lb[lb["ts"] < before].reset_index(drop=True),
            check_exact=True,
        )
        # the order decided at close cut - 1 is sent (or not) whatever comes after it, and fills alike: its fill
        # price, the open of bar cut, is kept (#96)
        assert (la["ts"] == before).any() == (lb["ts"] == before).any()
        pd.testing.assert_frame_equal(
            la[la["ts"] == before].reset_index(drop=True),
            lb[lb["ts"] == before].reset_index(drop=True),
            check_exact=True,
        )


# ------------------------------------------------------------------------------------------ determinism


def _same_bytes(a: pd.DataFrame, b: pd.DataFrame) -> None:
    pd.testing.assert_frame_equal(a, b, check_exact=True)
    np.testing.assert_array_equal(a.attrs["trade_returns"], b.attrs["trade_returns"])
    assert a.attrs["n_trades"] == b.attrs["n_trades"]
    pd.testing.assert_frame_equal(a.attrs["trades"], b.attrs["trades"], check_exact=True)
    pd.testing.assert_frame_equal(a.attrs["fills_usd"], b.attrs["fills_usd"], check_exact=True)


def test_the_same_inputs_give_the_same_bytes_run_twice_and_in_a_two_worker_pool():
    fn = nautilus.wrap(reference.dip_buy)
    tasks = [
        (BALANCED, S.bars("crash80", 0), H.costs_at(50, 2.0)),
        (BALANCED | {"vol_target": 0.6}, S.bars("whipsaw", 1), H.costs_at(5_000)),
        (BALANCED | {"drop": 0.02, "stop": 0.02}, S.bars("discrete", 2), H.costs_at(1_000_000)),
        (BALANCED | {"lookback": 5}, S.bars("gaps", 3), H.costs_at(500, 2.0)),
    ]
    local = [fn(*task) for task in tasks]
    for task, first in zip(tasks, local, strict=True):
        _same_bytes(first, fn(*task))
    with ProcessPoolExecutor(max_workers=2, mp_context=multiprocessing.get_context("spawn")) as pool:
        pooled = list(pool.map(fn, *zip(*tasks, strict=True)))
    for first, other in zip(local, pooled, strict=True):
        _same_bytes(first, other)
