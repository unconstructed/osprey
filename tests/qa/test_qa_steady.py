"""QA journeys: Steady rebalancing and the Steady studies' rules (qa-tester round 1, 2026-12-07, base 31ac579, seed
20261207).

A Steady customer picks the settings docs/app/features.md "Steady settings" lists: a crypto share, a BTC/ETH split, a
drift band and a check frequency, at the ends of the Steady limits (78% crypto, 58% in one coin: the limits of
``config/risk_levels.yaml`` less the lab's 2-point margin) and between them, at every wallet size the app knows (50 to
1,000,000 USD), at normal and doubled costs, in every market of ``tests/qa/scenarios.py``. The same customer is run
through the rules of the Steady studies that sit on the same executor: the trend rule and its stop-loss variant
(``trend.trend_backtest``), the volatility rules (``volsteady.vol_backtest``, ``downvol.downvol_backtest``) and the
keep-risk tool (``keeprisk.keep_risk``), each on ``portfolio.py`` and on NautilusTrader
(``nautilus_portfolio.run``).

Checks (each journey runs the ones that apply):

- the limits the code reads are the ones the docs state (20% cash, 60% per coin, 35% budget, the hold-mix keys), and
  the 2-point margin admits exactly 78% crypto and 58% per coin;
- money adds up against the independent books (``tests/test_portfolio.unit_book`` for a constant target,
  ``tests/test_trend.vector_book`` for the rules' target vectors) to 1e-12 of the wallet; no NaN or inf; weights in
  [0, 1] and cash never negative;
- every fill lands on targets that keep the margin, and a limit breached at a close is ordered back at that close and
  filled at the next open, on both engines;
- doubled costs: the same orders and never a higher end value;
- no look-ahead (tamper the future); the same inputs give the same bytes;
- the stop variant sells everything at a stop event and buys nothing while a coin is locked;
- Nautilus reproduces every rule to ``nautilus.TOL``, except the documented differences (TESTING.md #36, #83, #87,
  #88: a leg of round-off size is never sent on Nautilus, so the books part by that leg's gas from that bar on).

``volsteady.vol_backtest`` and ``downvol.downvol_backtest`` cannot be passed to ``nautilus_portfolio.run``: their
modules call ``trend.run_states``, and ``run`` swaps ``_simulate`` only in the rule's own module, so it refuses them
("not a portfolio rule"). Their targets are run here through ``nautilus_portfolio.run(trend.run_states, ...)``, which
is the same executor with the same decisions. Round 1's findings are not tested here; each has a strict xfail in the
round report.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from hypothesis import HealthCheck, assume, example, given, settings
from hypothesis import strategies as st

from lab.runner import downvol as D
from lab.runner import keeprisk as K
from lab.runner import nautilus_portfolio as NP
from lab.runner import portfolio as P
from lab.runner import steady as SD
from lab.runner import trend as T
from lab.runner import volsteady as V
from tests.qa import helpers as H
from tests.qa import scenarios as S

ROOT = Path(__file__).resolve().parents[2]
LIM = H.steady_limits()
MIN_CASH, MAX_COIN = LIM["min_cash"], LIM["max_coin"]
CRYPTO_CAP = 1.0 - MIN_CASH - H.HEADROOM  # 0.78: the most crypto a Steady target may hold
COIN_CAP = MAX_COIN - H.HEADROOM  # 0.58: the most one coin's target may hold
TOL = NP.TOL
MIN_LEG = NP.MIN_LEG
COLS = list(H.ALL_COLUMNS)
STRESS = st.sampled_from([1.0, 2.0])
WALLET = st.sampled_from(H.WALLETS)
SLOW = settings(deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much])


# ------------------------------------------------------------------------------------------------ settings


@st.composite
def steady_settings(draw) -> dict:
    """steady.py's four settings, drawn from the feasible set with the margin: s in (0, 0.78], f such that neither
    coin's target passes 0.58, the band relative to the crypto share (0 to 1: 1 never rebalances after the first
    buy), checks from daily to every 90 rows. The ends are drawn often."""
    s = draw(st.one_of(st.sampled_from([0.05, 0.30, COIN_CAP, 0.60, CRYPTO_CAP]), st.floats(0.01, CRYPTO_CAP)))
    lo, hi = max(0.0, 1.0 - COIN_CAP / s), min(1.0, COIN_CAP / s)
    u = draw(st.one_of(st.sampled_from([0.0, 0.5, 1.0]), st.floats(0.0, 1.0)))
    return {
        "coin_share": s,
        "btc_share": lo + u * (hi - lo),
        "band_rel": draw(st.sampled_from([0.0, 0.02, 0.1, 0.3, 0.5, 1.0])),
        "every": draw(st.sampled_from([1, 2, 7, 30, 90])),
    }


EDGE = {"coin_share": CRYPTO_CAP, "btc_share": 0.5, "band_rel": 0.1, "every": 7}  # 39% + 39%: the cash floor
ONE_COIN = {"coin_share": COIN_CAP, "btc_share": 1.0, "band_rel": 0.0, "every": 1}  # 58% BTC: the coin cap
BOTH_EDGES = {"coin_share": CRYPTO_CAP, "btc_share": COIN_CAP / CRYPTO_CAP, "band_rel": 0.3, "every": 30}


# ------------------------------------------------------------------------------------------------ checks


def breaches(w: np.ndarray) -> np.ndarray:
    """Closes past a Steady limit as ``portfolio.rebalance`` judges them (the limits themselves, LIMIT_TOL)."""
    return (w.sum(axis=1) > 1.0 - MIN_CASH + P.LIMIT_TOL) | (w > MAX_COIN + P.LIMIT_TOL).any(axis=1)


def check_limits(res: pd.DataFrame) -> None:
    """Every fill lands inside the margin; every close past a limit (but the last) is ordered back at that close and
    filled at the next open; weights in [0, 1], cash never negative; nothing NaN or inf."""
    assert np.isfinite(res[COLS].to_numpy()).all()
    w = res[["w_BTC", "w_ETH"]].to_numpy()
    assert (w >= -1e-12).all() and (w.sum(axis=1) <= 1.0 + 1e-12).all()
    fills = res.attrs["fills"]
    if len(fills):
        after = fills.groupby("bar")["weight_after"]
        assert (fills["weight_after"] <= COIN_CAP + P.LIMIT_TOL).all()
        assert (after.sum() <= CRYPTO_CAP + 2 * P.LIMIT_TOL).all()
    orders = set(res.attrs["orders"].tolist())
    filled = set(fills["bar"].tolist()) if len(fills) else set()
    for t in np.flatnonzero(breaches(w)).tolist():
        if t < len(res) - 1:
            assert t in orders, f"close {t} breaches a Steady limit and orders nothing"
            assert t + 1 in filled, f"close {t}'s limit order did not fill at the next open"


def check_book(panel: pd.DataFrame, params: dict, res: pd.DataFrame, costs) -> None:
    out, _, _, _, dust = H.unit_book(panel, H.target_of(params), res, costs)
    assert (np.asarray(dust) <= 1e-12).all()
    for c in COLS:
        np.testing.assert_allclose(res[c].to_numpy(), out[c], rtol=0, atol=1e-12, err_msg=c)


def check_vector_book(panel: pd.DataFrame, res: pd.DataFrame, costs) -> None:
    out, _, _, _ = H.vector_book(panel, res, costs)
    for c in COLS:
        np.testing.assert_allclose(res[c].to_numpy(), out[c], rtol=0, atol=1e-12, err_msg=c)


def round_off_bars(res: pd.DataFrame) -> list[int]:
    """Fill bars where ``portfolio.py`` traded a leg of round-off size (|weight change| <= MIN_LEG): Nautilus never
    sends one (TESTING.md #36, #83, #87, #88)."""
    f = res.attrs["fills"]
    if not len(f):
        return []
    small = (f["weight_after"] - f["weight_before"]).abs() <= MIN_LEG
    return sorted(set(f.loc[small, "bar"].tolist()))


def check_parity(ref: pd.DataFrame, nt: pd.DataFrame) -> None:
    """Nautilus equals portfolio.py to TOL on every column and lists every order of portfolio.py; an extra Nautilus
    order fills nothing (#87 (d)). From the first bar where portfolio.py traded a round-off leg (documented), only the
    bars before it are compared."""
    ro = round_off_bars(ref)
    end = ro[0] if ro else len(ref)
    ref_orders, nt_orders = set(ref.attrs["orders"].tolist()), set(nt.attrs["orders"].tolist())
    assert {t for t in ref_orders if t < end} <= nt_orders
    nt_fills = set(nt.attrs["fills"]["bar"].tolist()) if len(nt.attrs["fills"]) else set()
    extra = {t for t in nt_orders - ref_orders if t + 1 < end}
    assert not {t + 1 for t in extra} & nt_fills, sorted(extra)
    if not ro:
        assert nt.attrs["n_trades"] == ref.attrs["n_trades"]
    np.testing.assert_allclose(nt[COLS].to_numpy()[:end], ref[COLS].to_numpy()[:end], rtol=0, atol=TOL)


def scaled_out_of_tol(name: str, wallet: float) -> bool:
    """Prices x1000 at a wallet under 50,000 USD: the 12-decimal unit step exceeds TOL (round 1's finding on small
    wallets at high prices); not drawn in the parity journeys, which pin everything else."""
    return name == "scaled_up" and wallet < 50_000


# ------------------------------------------------------------------------------------------------ the limits


def test_the_limits_the_code_reads_are_the_ones_the_docs_state():
    assert (MIN_CASH, MAX_COIN, LIM["max_drawdown_budget"]) == (0.20, 0.60, 0.35)
    assert sorted(LIM["coins"]) == ["BTC", "ETH", "USDC"]
    raw = yaml.safe_load((ROOT / "config" / "risk_levels.yaml").read_text())["steady"]
    assert raw["hold_mix_max_rebalances_per_30d"] == 2
    assert raw["hold_mix_rebalances_per_30d_choices"] == [1, 2, 4, 8, None]
    features = (ROOT / "docs" / "app" / "features.md").read_text()
    assert "at least 20% cash, at most 60% per coin, and a drawdown budget of 35%" in features
    assert "up to 80% crypto (78% with the 2-point margin)" in features
    assert "Tighter than Steady's drawdown budget (35%" in features
    # the trend study's customer setting and stop levels, as "What the trend study taught" states them
    assert (min(T.ALLOWED_S), max(T.ALLOWED_S)) == (0.30, 0.60) and "crypto share (30-60%)" in features
    assert T.STOP_LEVELS == (0.20, 0.30, 0.40) and "20/30/40% fall" in features
    for module in (SD, T, V, K):
        assert module.HEADROOM == H.HEADROOM


@pytest.mark.parametrize(
    ("w_btc", "w_eth"),
    [(0.0, 0.0), (COIN_CAP, CRYPTO_CAP - COIN_CAP), (CRYPTO_CAP - COIN_CAP, COIN_CAP), (0.39, 0.39), (COIN_CAP, 0.0),
     (0.0, COIN_CAP)],
)
def test_the_margin_admits_exactly_the_edge_targets(w_btc, w_eth):
    P.check_targets(w_btc, w_eth, min_cash=MIN_CASH, max_coin=MAX_COIN, headroom=H.HEADROOM)
    for bump in ((1e-8, 0.0), (0.0, 1e-8)):
        bad = (w_btc + bump[0], w_eth + bump[1])
        if max(bad) > COIN_CAP + P.LIMIT_TOL or sum(bad) > CRYPTO_CAP + P.LIMIT_TOL:
            with pytest.raises(ValueError, match="break the limits"):
                P.check_targets(*bad, min_cash=MIN_CASH, max_coin=MAX_COIN, headroom=H.HEADROOM)


def test_steady_settings_stop_at_78_percent_crypto_and_58_percent_per_coin():
    for prm in (EDGE, ONE_COIN, BOTH_EDGES):
        SD.steady_backtest(prm, S.panel("two_bar"), limits=LIM, costs=H.costs_at(5_000))
    for prm in ({**EDGE, "coin_share": 0.79}, {**ONE_COIN, "coin_share": 0.59}):
        with pytest.raises(ValueError, match="break the limits"):
            SD.steady_backtest(prm, S.panel("two_bar"), limits=LIM, costs=H.costs_at(5_000))


@pytest.mark.parametrize("engine", ["portfolio", "nautilus"])
def test_an_all_cash_wallet_never_trades_and_never_pays(engine):
    params = {"w_btc": 0.0, "w_eth": 0.0, "band": 0.0, "every": 1, **H.limit_params(), "headroom": H.HEADROOM}
    for name in ("crash80", "ruin", "gaps"):
        panel = S.panel(name, seed=7)
        res = P.rebalance(params, panel, H.costs_at(50)) if engine == "portfolio" else NP.run(
            P.rebalance, params, panel, H.costs_at(50)
        )
        assert res.attrs["n_trades"] == 0 and len(res.attrs["fills"]) == 0
        assert (res[COLS].to_numpy() == 0.0).all()


# ------------------------------------------------------------------------------------------------ portfolio.py


@SLOW
@given(case=S.scenario_cases(), wallet=WALLET, prm=steady_settings())
@example(case=("crash80", 1), wallet=50, prm=ONE_COIN)
@example(case=("ruin", 2), wallet=500, prm=EDGE)
@example(case=("diverge", 3), wallet=1_000_000, prm=BOTH_EDGES)
@example(case=("missing_close", 4), wallet=5_000, prm=EDGE)
@example(case=("two_bar", 0), wallet=50, prm=ONE_COIN)
def test_a_steady_customer_on_portfolio_py(case, wallet, prm):
    """Money adds up, limits hold and are fixed at the next open, and doubled costs give the same orders and never a
    higher end value, at 1x and 2x."""
    name, seed = case
    panel = S.panel(name, seed=seed)
    params = SD.rebalance_params(prm, LIM)
    runs = {}
    for stress in (1.0, 2.0):
        costs = H.costs_at(wallet, stress)
        cut, res = H.run_checked(P.rebalance, params, panel, costs)  # a refusal is checked against the book
        check_book(cut, params, res, costs)
        check_limits(res)
        runs[stress] = (cut, res)
    (cut1, r1), (cut2, r2) = runs[1.0], runs[2.0]
    n = min(len(r1), len(r2))
    o1, o2 = r1.attrs["orders"], r2.attrs["orders"]
    np.testing.assert_array_equal(o1[o1 < n - 1], o2[o2 < n - 1])
    end1, end2 = np.prod(1.0 + r1["ret"].to_numpy()[:n]), np.prod(1.0 + r2["ret"].to_numpy()[:n])
    assert end2 <= end1 * (1.0 + 1e-12)


@SLOW
@given(case=S.scenario_cases(), cut=st.integers(1, 10_000), prm=steady_settings())
@example(case=("flash_crash", 0), cut=100, prm=EDGE)
def test_no_look_ahead_on_portfolio_py(case, cut, prm):
    name, seed = case
    panel = S.panel(name, seed=seed)
    cut = 1 + cut % (len(panel) - 1) if len(panel) > 2 else 1
    params = SD.rebalance_params(prm, LIM)
    costs = H.costs_at(5_000)
    a = P.rebalance(params, panel, costs)
    b = P.rebalance(params, H.tamper_from(panel, cut, seed), costs)
    np.testing.assert_array_equal(a[COLS].to_numpy()[:cut], b[COLS].to_numpy()[:cut])
    oa, ob = a.attrs["orders"], b.attrs["orders"]
    np.testing.assert_array_equal(oa[oa < cut], ob[ob < cut])


# ------------------------------------------------------------------------------------------------ Nautilus


@SLOW
@given(case=S.scenario_cases(), wallet=WALLET, stress=STRESS, prm=steady_settings())
@example(case=("discrete", 1), wallet=5_000, stress=1.0, prm=ONE_COIN)
@example(case=("flat200", 2), wallet=50_000, stress=2.0, prm=ONE_COIN)
@example(case=("crash80", 3), wallet=50, stress=2.0, prm=ONE_COIN)
@example(case=("whipsaw", 4), wallet=500, stress=1.0, prm=BOTH_EDGES)
@example(case=("scaled_up", 5), wallet=1_000_000, stress=1.0, prm=EDGE)
@example(case=("ruin", 6), wallet=50, stress=1.0, prm={**ONE_COIN, "coin_share": 0.6, "btc_share": 0.5})
def test_a_steady_customer_on_nautilus(case, wallet, stress, prm):
    """nautilus_portfolio.run(portfolio.rebalance) equals portfolio.rebalance (documented differences aside), keeps
    the limits the same way, and refuses a fill it cannot pay on the same bar with the same message."""
    name, seed = case
    assume(not scaled_out_of_tol(name, wallet))
    panel = S.panel(name, seed=seed)
    params = SD.rebalance_params(prm, LIM)
    costs = H.costs_at(wallet, stress)
    try:
        ref = P.rebalance(params, panel, costs)
    except ValueError as exc:
        match = H.REFUSAL.fullmatch(str(exc))
        assert match is not None, exc
        with pytest.raises(ValueError) as nt_exc:
            NP.run(P.rebalance, params, panel, costs)
        nt_match = H.REFUSAL.fullmatch(str(nt_exc.value))
        assert nt_match is not None and nt_match[1] == match[1], (str(exc), str(nt_exc.value))
        return
    nt = NP.run(P.rebalance, params, panel, costs)
    check_parity(ref, nt)
    check_limits(nt)


def test_six_years_of_hourly_bars_on_both_engines():
    panel = S.panel("hourly_long")
    params = SD.rebalance_params({"coin_share": 0.6, "btc_share": 0.5, "band_rel": 0.2, "every": 24}, LIM)
    costs = H.costs_at(5_000)
    ref = P.rebalance(params, panel, costs)
    nt = NP.run(P.rebalance, params, panel, costs)
    check_book(panel, params, ref, costs)
    check_limits(ref)
    check_parity(ref, nt)


@pytest.mark.parametrize("engine", ["portfolio", "nautilus"])
def test_the_same_inputs_give_the_same_bytes(engine):
    panel = S.panel("whipsaw", seed=11)
    params = SD.rebalance_params(BOTH_EDGES, LIM)
    run = (lambda: P.rebalance(params, panel, H.costs_at(500))) if engine == "portfolio" else (
        lambda: NP.run(P.rebalance, params, panel, H.costs_at(500))
    )
    a, b = run(), run()
    pd.testing.assert_frame_equal(a[COLS], b[COLS], check_exact=True)
    pd.testing.assert_frame_equal(a.attrs["fills"], b.attrs["fills"], check_exact=True)
    np.testing.assert_array_equal(a.attrs["orders"], b.attrs["orders"])


def test_no_look_ahead_on_nautilus():
    panel = S.panel("flash_crash", seed=3)
    params = SD.rebalance_params(EDGE | {"every": 1, "band_rel": 0.02}, LIM)
    costs = H.costs_at(5_000)
    for cut in (60, 100, 101, 150):
        a = NP.run(P.rebalance, params, panel, costs)
        b = NP.run(P.rebalance, params, H.tamper_from(panel, cut, cut), costs)
        np.testing.assert_array_equal(a[COLS].to_numpy()[:cut], b[COLS].to_numpy()[:cut])


# ------------------------------------------------------------------------------------------------ the study rules


def _lookback(n: int, draw: int) -> int:
    return max(2, min(draw, max(2, n - 1)))


@SLOW
@given(
    case=S.scenario_cases(),
    wallet=WALLET,
    stress=STRESS,
    lookback=st.integers(2, 120),
    buffer=st.sampled_from([0.0, 0.01, 0.05, 0.1]),
    share=st.sampled_from(T.ALLOWED_S),
    stop=st.sampled_from((None, *T.STOP_LEVELS)),
)
@example(case=("crash80", 0), wallet=5_000, stress=1.0, lookback=20, buffer=0.0, share=0.6, stop=0.2)
@example(case=("whipsaw", 1), wallet=50, stress=2.0, lookback=5, buffer=0.0, share=0.6, stop=0.2)
@example(case=("discrete", 3), wallet=5_000, stress=1.0, lookback=30, buffer=0.02, share=0.6, stop=None)
@example(case=("flash_crash", 2), wallet=500, stress=1.0, lookback=10, buffer=0.01, share=0.3, stop=0.4)
def test_the_trend_rule_and_its_stop_on_both_engines(case, wallet, stress, lookback, buffer, share, stop):
    name, seed = case
    assume(not scaled_out_of_tol(name, wallet))
    panel = S.panel(name, seed=seed)
    prm = {"lookback": _lookback(len(panel), lookback), "buffer": buffer, "crypto_share": share}
    if stop is not None:
        prm["stop"] = stop
    costs = H.costs_at(wallet, stress)
    ref = T.trend_backtest(prm, panel, limits=LIM, costs=costs)
    nt = NP.run(T.trend_backtest, prm, panel, limits=LIM, costs=costs)
    check_vector_book(panel, ref, costs)
    for res in (ref, nt):
        check_limits(res)
        tg = res.attrs["targets"]
        assert (tg.sum(axis=1) <= CRYPTO_CAP + P.LIMIT_TOL).all() and (tg <= COIN_CAP + P.LIMIT_TOL).all()
    check_parity(ref, nt)
    if stop is None:
        return
    events = ref.attrs["stop_events"].tolist()
    if not round_off_bars(ref):
        assert nt.attrs["stop_events"].tolist() == events
    locks = np.asarray(ref.attrs["locks"], dtype=bool)  # (n, 2): a coin locked by a stop
    tg = ref.attrs["targets"]
    assert (tg[locks] == 0.0).all()  # nothing bought while locked
    for e in events:
        assert (tg[e] == 0.0).all()  # a stop sells everything to USDC
        if e + 1 < len(panel):
            for res in (ref, nt):
                assert res["position"].iloc[e + 1] <= 1e-9


@SLOW
@given(
    case=S.scenario_cases(),
    wallet=WALLET,
    stress=STRESS,
    lookback=st.integers(2, 60),
    target_vol=st.floats(0.3, 1.2),
    share=st.sampled_from(V.ALLOWED_S),
    downside=st.booleans(),
    daily=st.booleans(),
)
@example(case=("flash_crash", 0), wallet=50, stress=2.0, lookback=10, target_vol=0.3, share=0.6, downside=True,
         daily=True)
@example(case=("ruin", 1), wallet=5_000, stress=1.0, lookback=14, target_vol=0.8, share=0.6, downside=False,
         daily=False)
def test_the_volatility_rules_on_both_engines(case, wallet, stress, lookback, target_vol, share, downside, daily):
    name, seed = case
    assume(not scaled_out_of_tol(name, wallet))
    panel = S.panel(name, seed=seed)
    prm = {"lookback": _lookback(len(panel), lookback), "target_vol": target_vol, "crypto_share": share}
    rule = D.downvol_backtest if downside else V.vol_backtest
    costs = H.costs_at(wallet, stress)
    weekday = None if daily else T.WEEKDAY
    ref = rule(prm, panel, limits=LIM, costs=costs, weekday=weekday)
    nt = NP.run(T.run_states, panel, ref.attrs["targets"], limits=LIM, costs=costs, states=ref.attrs["z"])
    check_vector_book(panel, ref, costs)
    check_limits(ref)
    check_limits(nt)
    check_parity(ref, nt)


@SLOW
@given(
    case=S.scenario_cases(),
    wallet=WALLET,
    stress=STRESS,
    w=st.sampled_from(K.W_VALUES),
    s=st.sampled_from(K.S_VALUES),
    f=st.sampled_from(K.F_VALUES),
    lookback=st.sampled_from([2, 7, 14, 28]),
)
@example(case=("whipsaw", 0), wallet=50, stress=2.0, w=0.08, s=0.6, f=0.75, lookback=14)
@example(case=("missing_close", 1), wallet=1_000_000, stress=1.0, w=0.15, s=0.3, f=0.5, lookback=7)
def test_the_keep_risk_tool_on_both_engines(case, wallet, stress, w, s, f, lookback):
    name, seed = case
    assume(not scaled_out_of_tol(name, wallet))
    panel = S.panel(name, seed=seed)
    prm = {"w": w, "s": s, "f": f, "lookback": lookback}
    costs = H.costs_at(wallet, stress)
    ref = K.keep_risk(prm, panel, limits=LIM, costs=costs)
    nt = NP.run(K.keep_risk, prm, panel, limits=LIM, costs=costs)
    check_vector_book(panel, ref, costs)
    check_limits(ref)
    check_limits(nt)
    check_parity(ref, nt)
    if not round_off_bars(ref):
        assert list(nt.attrs["reasons"]) == list(ref.attrs["reasons"])


def test_the_vol_rules_cannot_be_passed_to_nautilus_portfolio_run_directly():
    """Today's behaviour, recorded: ``run`` refuses them cleanly (round 1's note asks the engines' owner whether it
    should accept them; the journeys above go through ``trend.run_states``)."""
    prm = {"lookback": 20, "target_vol": 0.6, "crypto_share": 0.5}
    for rule in (V.vol_backtest, D.downvol_backtest):
        with pytest.raises(ValueError, match="not a portfolio rule"):
            NP.run(rule, prm, S.panel("calm"), limits=LIM, costs=H.costs_at(5_000))
    assert math.isfinite(TOL)
