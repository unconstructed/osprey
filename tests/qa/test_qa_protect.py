"""QA journeys: "protect my gains", the brake (qa-tester round 1, 2026-12-07, base 31ac579, seed 20261207).

A customer holds a mix with "hold this mix" underneath (a mix the Steady limits allow, a 30% or 50% band, a cap of
1, 2, 4 or 8 rebalances in 30 days or none), switches the brake on (line A, X from 0.10 to 0.40, the range
risk-officer confirmed in research/protect-gains/PLAN.md section 12; or line B at one of its five pinned levels), picks
a buy-back mode (rebound -5% / 0 / +5%, trend, or a customer's own wait of 30 or 180 days) and a reading of the
tool's limit (``separate`` or ``counts``), with a wallet of 50 to 1,000,000 USD at normal or doubled costs, in every
market of ``tests/qa/scenarios.py``. A second customer runs the buy-the-dip rule (``dipbuy.dip_buy``) under the
brake.

The promises checked, from docs/app/features.md ("Protect my gains", "Buy-the-dip rule") and PLAN.md sections 4, 5
and 12, each with code written here and never with ``protect``'s own checks:

- the brake brakes: while the wallet is stopped the inner step (the tool, the dip buyer) is never asked (a spy),
  no order and no fill falls between a stop and its buy-back, and the wallet holds no coin over those closes;
- a stop sells everything to USDC (both weights exactly 0 at the fill, every leg a sell);
- stops and buy-backs follow section 5, found again by a one-pass statement of the rules written here
  (``my_events``): line A and B, H restarting after a buy-back, rebound's 7-day minimum and I_c >= (1 + r) I_t,
  trend's Monday with I > 1.02 SMA200 after a dip, wait-D, the ``counts`` reading's hold, the last close;
- a sale below its line is reported (``protect.stop_rows``) and equals an independent replay (H, the line, the sale
  value and the shortfall);
- money adds up against the independent book of coin units and USDC cash (``tests/test_trend.vector_book``, fed
  each order's own target vector), and nothing goes negative; every order's targets pass the Steady limits with
  the 2-point margin, and a limit breach at a close is fixed at that close (or the brake sells);
- the tool's cap: at most N counted trades in any 30 days (``counts``: band, reset and buy-back; ``separate``: band
  and reset);
- no look-ahead (tamper the future after a stop);
- with the brake off, or a brake that never fires, the result is ``hold_mix``'s bit for bit; the same inputs give
  the same bytes;
- ``nautilus_portfolio.run`` reproduces the brake runs to ``nautilus.TOL`` with the same stops and buy-backs.

Findings of this round are not tested here; each has a strict xfail in the round report.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from lab.runner import dipbuy as DB
from lab.runner import holdmix as hm
from lab.runner import nautilus_portfolio as npf
from lab.runner import portfolio as pf
from lab.runner import protect as P
from lab.runner.nautilus import TOL
from tests.qa import helpers as H
from tests.qa import scenarios as S

DAY_US = 86_400_000_000
LIMITS = H.steady_limits()
B_GAINS = {0.40: 0.20, 0.50: 0.25, 0.60: 1.0 / 3.0, 0.70: 0.50, 0.80: 1.00}  # PLAN.md R3, pinned values
A_LEVELS = (0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40)  # PLAN.md section 12: X from 0.10 to 0.40
MODES = {  # PLAN.md section 5
    "rebound-5": ("rebound", -0.05),
    "rebound0": ("rebound", 0.0),
    "rebound+5": ("rebound", 0.05),
    "trend": ("trend", None),
    "wait30": ("wait", 30),
    "wait180": ("wait", 180),
}
CAPS = (1, 2, 4, 8, None)  # Steady's hold_mix_rebalances_per_30d_choices
BANDS = (0.30, 0.50)  # the bands the app offers for hold this mix
SCENARIOS = tuple(n for n in S.DAILY_SCENARIOS)
STRESS = ("flash_crash", "gaps", "whipsaw", "discrete", "missing_close", "crash80")
RESULT_COLUMNS = ("ret", "position", "turnover", "cost", "w_BTC", "w_ETH")
# loaded at import: the checkers' modules define @given tests, which may not be imported inside one
VECTOR_BOOK = H.vector_book
TAMPER_FROM = H.tamper_from


# ------------------------------------------------------------------------------------------------ the customer


def mix_ok(s: float, f: float) -> bool:
    try:
        pf.check_targets(
            s * f,
            s * (1.0 - f),
            min_cash=LIMITS["min_cash"],
            max_coin=LIMITS["max_coin"],
            headroom=H.HEADROOM,
        )
    except ValueError:
        return False
    return True


MIX_GRID = tuple(
    (s, f) for s in (0.10, 0.30, 0.50, 0.70, 0.78) for f in (0.0, 0.25, 0.50, 0.75, 1.0) if mix_ok(s, f)
)


def tool_of(s: float, f: float, band: float = 0.30, cap=2, reset=None) -> dict:
    return P.tool_params(hm.mix_targets(s, f), LIMITS, band=band, wait=hm.wait_days(cap), reset=reset)


def brake_of(line: str, level: float, mode: str, reading: str) -> dict:
    return {"line": line, "level": level, "mode": mode, "reading": reading}


class Spy:
    """A ``protect.Step`` wrapping another: records every close it is asked at (``decide``)."""

    def __init__(self, inner):
        self.inner = inner
        self.asked: list[int] = []

    targets = property(lambda self: self.inner.targets)
    reason_at = property(lambda self: self.inner.reason_at)
    in_wait_at = property(lambda self: self.inner.in_wait_at)
    held = property(lambda self: self.inner.held)

    def waiting(self, t):
        return self.inner.waiting(t)

    def bought_back(self, t):
        self.inner.bought_back(t)

    def decide(self, t, w):
        self.asked.append(t)
        return self.inner.decide(t, w)


def run_with_spy(panel, costs, tool: dict, brake: dict | None, signal):
    """``protect.protect``'s run through ``run_overlay`` with a spy on the tool; returns (result, spy of the last
    pass)."""
    p = hm._hold_params(tool)
    times = panel.index.asi8.tolist()
    spies: list[Spy] = []

    def make():
        spies.append(Spy(P.ToolStep(p, times)))
        return spies[-1]

    br = None if brake is None else P.parse_brake(**brake)
    res = P.run_overlay(panel, costs, make, br, signal if br is not None else None)
    res.attrs["wait_days"] = p["wait"]
    return res, spies[-1]


# ------------------------------------------------------------------------------------------------ independent checks


def my_index(panel: pd.DataFrame, f: float) -> tuple[np.ndarray, np.ndarray]:
    """I (chain-linked, PLAN.md section 5) and SMA200 by math.fsum, written here."""
    cb, ce = (panel[(a, "close")].to_numpy(dtype=float) for a in ("BTC", "ETH"))
    n = len(cb)
    i = np.ones(n)
    for c in range(1, n):
        i[c] = i[c - 1] * (1.0 + f * (cb[c] / cb[c - 1] - 1.0) + (1.0 - f) * (ce[c] / ce[c - 1] - 1.0))
    sma = np.full(n, np.nan)
    for c in range(199, n):
        sma[c] = math.fsum(i[c - 199 : c + 1]) / 200.0
    return i, sma


def wallet(res, deposit: float) -> np.ndarray:
    r = res["ret"].to_numpy(dtype=float)
    return np.cumprod(np.concatenate(([deposit], 1.0 + r[1:])))


def fires(line: str, level: float, v: float, high: float, d: float) -> bool:
    if line == "A":
        return v <= (1.0 - level) * high
    return high >= (1.0 + B_GAINS[level]) * d and v <= d + level * (high - d)


def line_at(line: str, level: float, high: float, d: float) -> float:
    if line == "A":
        return (1.0 - level) * high
    return d + level * (high - d) if high >= (1.0 + B_GAINS[level]) * d else math.nan


def my_events(res, signal: pd.DataFrame, brake: dict, wait_days: int) -> dict:
    """The stops and buy-backs of section 5 in one pass, written here from PLAN.md (not from protect.py)."""
    d = res.attrs["deposit"]
    v = wallet(res, d)
    times = res.index.asi8
    n = len(v)
    i_close = signal["I"].to_numpy(dtype=float)
    sma = signal["sma"].to_numpy(dtype=float)
    monday = res.index.day_of_week.to_numpy() == 0
    kind, point = MODES[brake["mode"]]
    tool_starts = [
        int(t)
        for t, r in zip(res.attrs["orders"], res.attrs["reasons"], strict=True)
        if r in ("limit", "band", "reset")
    ]
    out = {"stops": [], "unfilled": [], "buybacks": [], "buyback_due": [], "buyback_held": []}
    start = 1
    while start < n:
        high, stop = -math.inf, None
        for t in range(start, n):
            high = max(high, v[t])
            if fires(brake["line"], brake["level"], v[t], high, d):
                stop = t
                break
        if stop is None:
            break
        if stop == n - 1:
            out["unfilled"].append(stop)
            break
        out["stops"].append(stop)
        due = None
        for c in range(stop + 1, n):
            days = (times[c] - times[stop]) / DAY_US
            if kind == "wait":
                ok = days >= point
            elif days < 7:
                ok = False
            elif kind == "rebound":
                ok = i_close[c] >= (1.0 + point) * i_close[stop]
            else:
                dips = [
                    u for u in range(stop + 1, c) if not math.isnan(sma[u]) and i_close[u] <= 1.02 * sma[u]
                ]
                ok = bool(monday[c] and not math.isnan(sma[c]) and i_close[c] > 1.02 * sma[c] and dips)
            if ok:
                due = c
                break
        if due is None:
            break
        sent = None
        for c in range(due, n - 1):
            if brake["reading"] == "counts":
                starts = [times[u] for u in tool_starts if u < c] + [times[u] for u in out["buybacks"]]
                if starts and times[c] - max(starts) < wait_days * DAY_US:
                    out["buyback_held"].append(c)
                    continue
            sent = c
            break
        if sent is None:
            break
        out["buybacks"].append(sent)
        out["buyback_due"].append(due)
        start = sent + 1
    return out


def with_targets(res) -> pd.DataFrame:
    """A shallow copy with ``attrs["targets"]`` (n x 2: each order's own target vector at its decision close) for
    ``vector_book``."""
    out = res.copy()
    out.attrs = dict(res.attrs)
    vec = np.full((len(res), 2), np.nan)
    for t, w in zip(
        res.attrs["orders"].tolist(), np.asarray(res.attrs["order_targets"]).tolist(), strict=True
    ):
        vec[t] = w
    out.attrs["targets"] = vec
    return out


def check_money(res, panel, costs) -> None:
    if "order_kinds" in res.attrs:  # the dip buyer: dollar buys (amendment R3, Q6)
        out, legs, v_open, value = H.dollar_book(panel, res, costs)
    else:
        out, legs, v_open, value = VECTOR_BOOK(panel, with_targets(res), costs)
    for col in RESULT_COLUMNS:
        np.testing.assert_allclose(res[col].to_numpy(), out[col], rtol=0, atol=1e-12, err_msg=col)
    np.testing.assert_allclose(wallet(res, costs.capital_usd), value, rtol=1e-12, atol=0)
    w = res[["w_BTC", "w_ETH"]].to_numpy()
    assert (w >= 0.0).all() and (w <= 1.0).all()
    assert (w.sum(axis=1) <= 1.0 + 1e-12).all(), "cash below zero"
    fills = res.attrs["fills"]
    for leg, (_, row) in zip(legs, fills.iterrows(), strict=True):
        assert leg["bar"] == row["bar"] and leg["asset"] == row["asset"]
        assert abs(leg["cost"] - row["cost"]) <= 1e-12 * max(1.0, row["usd"]), (leg, dict(row))


def stopped_spans(res) -> list[tuple[int, int]]:
    """(stop close s, last close the wallet is out c): c is the buy-back's close, or the last close."""
    stops = res.attrs["stops"].tolist()
    bbs = res.attrs["buybacks"].tolist()
    n = len(res)
    return [(s, bbs[j] if j < len(bbs) else n - 1) for j, s in enumerate(stops)]


def check_brake(
    res, panel, signal, spy_asked, brake: dict, wait_days: int, *, tool_reasons=("limit", "band", "reset")
):
    """The brake's promises, with code written here."""
    n = len(res)
    orders = res.attrs["orders"].tolist()
    reasons = [str(r) for r in res.attrs["reasons"]]
    targets = np.asarray(res.attrs["order_targets"])
    turnover = res["turnover"].to_numpy()
    w = res[["w_BTC", "w_ETH"]].to_numpy()
    fills = res.attrs["fills"]
    mine = my_events(res, signal, brake, wait_days)
    for key, value in mine.items():
        assert np.asarray(res.attrs[key]).tolist() == value, (key, np.asarray(res.attrs[key]).tolist(), value)
    asked = set(spy_asked)
    for s, c in stopped_spans(res):
        # the stop: all USDC, every leg a sell, the wallet out until the buy-back fills
        k = orders.index(s)
        assert reasons[k] == "stop" and tuple(targets[k]) == (0.0, 0.0)
        assert w[s + 1, 0] == 0.0 and w[s + 1, 1] == 0.0
        legs = fills[fills["bar"] == s + 1]
        assert (legs["side"] == "sell").all()
        assert (w[s + 1 : c + 1] == 0.0).all(), "a coin held while stopped"
        assert (turnover[s + 2 : c + 1] == 0.0).all(), "a fill while stopped"
        assert not [t for t in orders if s < t < c], "an order while stopped"
        assert not asked & set(range(s, c + 1)), f"the inner step was asked while stopped ({s}..{c})"
        if c < n - 1 and c in res.attrs["buybacks"].tolist():
            kb = orders.index(c)
            assert reasons[kb] == "buyback"
            pf.check_targets(
                *targets[kb], min_cash=LIMITS["min_cash"], max_coin=LIMITS["max_coin"], headroom=H.HEADROOM
            )
    # every tool order falls outside the stopped spans; every order's targets meet the limits with the margin
    for t, r, tw in zip(orders, reasons, targets.tolist(), strict=True):
        if r in tool_reasons:
            assert all(not (s <= t <= c) for s, c in stopped_spans(res))
        pf.check_targets(*tw, min_cash=LIMITS["min_cash"], max_coin=LIMITS["max_coin"], headroom=H.HEADROOM)
    # a limit breach at a close is fixed at that close (a limit fix, or the brake's sale)
    breach = pf._breach_test(LIMITS["min_cash"], LIMITS["max_coin"])
    for t in range(1, n - 1):
        if breach(tuple(w[t])):
            assert t in orders and reasons[orders.index(t)] in ("limit", "stop"), (
                f"breach at close {t} not fixed"
            )


def check_cap(res, cap, reading: str) -> None:
    """At most N counted trades in any 30 days (half-open), for a cap of N."""
    if cap is None:
        return
    counted = ("band", "reset", "buyback") if reading == "counts" else ("band", "reset")
    times = res.index.asi8
    ts = sorted(
        times[t] for t, r in zip(res.attrs["orders"], res.attrs["reasons"], strict=True) if r in counted
    )
    for j, a in enumerate(ts):
        inside = [b for b in ts[j:] if b - a < 30 * DAY_US]
        assert len(inside) <= cap, (cap, reading, len(inside))


def check_shortfall(res, panel, signal, brake: dict) -> None:
    """protect.stop_rows against a replay written here: H, the line, V at the sale and the shortfall below the
    line."""
    rows = P.stop_rows(res, panel, signal)
    d = res.attrs["deposit"]
    v = wallet(res, d)
    restarts = [1, *(c + 1 for c in res.attrs["buybacks"].tolist())]
    assert [r["stop"] for r in rows] == res.attrs["stops"].tolist()
    for j, row in enumerate(rows):
        s = row["stop"]
        high = max(v[restarts[j] : s + 1])
        line = line_at(brake["line"], brake["level"], high, d)
        assert row["high"] == pytest.approx(high, rel=1e-12)
        assert row["line_value"] == pytest.approx(line, rel=1e-12)
        assert row["v_stop"] <= line * (1 + 1e-12)
        assert row["v_sale"] == pytest.approx(v[s + 1], rel=1e-12)
        assert row["overshoot"] == pytest.approx((line - v[s + 1]) / line, rel=1e-9, abs=1e-12)


def same_bytes(
    a: pd.DataFrame, b: pd.DataFrame, keys=("orders", "reasons", "in_wait", "held", "n_trades")
) -> None:
    assert a.index.equals(b.index) and list(a.columns) == list(b.columns)
    for col in a.columns:
        assert a[col].to_numpy().tobytes() == b[col].to_numpy().tobytes(), col
    for key in keys:
        assert [str(x) for x in np.atleast_1d(a.attrs[key])] == [
            str(x) for x in np.atleast_1d(b.attrs[key])
        ], key
    assert a.attrs["fills"].equals(b.attrs["fills"])


def journey(
    name, seed, s, f, band, cap, line, level, mode, reading, wallet_usd, stress, tamper_seed=None, reset=None
):
    panel = S.panel(name, seed=seed)
    costs = H.costs_at(wallet_usd, stress)
    signal = P.index_signal(panel, f)
    tool = tool_of(s, f, band, cap, reset)
    brake = brake_of(line, level, mode, reading)
    try:
        res, spy = run_with_spy(panel, costs, tool, brake, signal)
    except ValueError as exc:  # the documented refusal of a fill the wallet cannot pay (TESTING.md #49)
        assert H.REFUSAL.search(str(exc)), exc
        return None
    wait = hm.wait_days(cap)
    check_money(res, panel, costs)
    check_brake(res, panel, signal, spy.asked, brake, wait)
    check_shortfall(res, panel, signal, brake)
    check_cap(res, cap, reading)
    # the public entry point gives the same bytes, twice
    again = P.protect({**tool, **brake}, panel, costs, signal)
    same_bytes(res, again)
    for key in ("stops", "buybacks", "buyback_due", "buyback_held", "unfilled"):
        assert res.attrs[key].tolist() == again.attrs[key].tolist()
    if not len(res.attrs["stops"]) and not len(res.attrs["unfilled"]):
        same_bytes(res, hm.hold_mix(tool, panel, costs))  # a brake that never fires changes nothing
    if tamper_seed is not None and len(res.attrs["stops"]):
        s0 = int(res.attrs["stops"][0])
        cut = min(len(panel) - 1, s0 + 1 + tamper_seed % 15)
        for k in range(
            5
        ):  # a tampered market can ruin a small wallet: the documented refusal, then another tamper
            bent = TAMPER_FROM(panel, cut, tamper_seed + k)
            try:
                other = P.protect({**tool, **brake}, bent, costs, P.index_signal(bent, f))
                break
            except ValueError as exc:
                assert H.REFUSAL.search(str(exc)), exc
        else:
            return res
        for col in res.columns:
            assert res[col].to_numpy()[:cut].tobytes() == other[col].to_numpy()[:cut].tobytes(), col
        for key in ("orders", "stops", "buybacks"):
            a = [t for t in res.attrs[key].tolist() if t < cut]
            b = [t for t in other.attrs[key].tolist() if t < cut]
            assert a == b, key
    return res


# ------------------------------------------------------------------------------------------------ the journeys


def test_my_index_is_protect_s_index():
    for name in ("calm", "missing_close", "gaps", "discrete"):
        panel = S.panel(name, seed=3)
        for f in (0.0, 0.5, 0.75, 1.0):
            i, sma = my_index(panel, f)
            sig = P.index_signal(panel, f)
            np.testing.assert_allclose(sig["I"].to_numpy(), i, rtol=1e-12)
            np.testing.assert_allclose(sig["sma"].to_numpy(), sma, rtol=1e-12)


settings_strategy = st.tuples(
    st.sampled_from(MIX_GRID),
    st.sampled_from(BANDS),
    st.sampled_from(CAPS),
    st.one_of(
        st.tuples(st.just("A"), st.one_of(st.sampled_from(A_LEVELS), st.floats(0.10, 0.40))),
        st.tuples(st.just("B"), st.sampled_from(tuple(B_GAINS))),
    ),
    st.sampled_from(tuple(MODES)),
    st.sampled_from(("separate", "counts")),
    st.sampled_from(H.WALLETS),
    st.sampled_from((1.0, 2.0)),
)


@settings(deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    case=S.scenario_cases(),
    cfg=settings_strategy,
    tamper_seed=st.integers(0, 10_000),
    reset=st.sampled_from((None, 365, 90)),
)
@example(
    case=("flash_crash", 0),
    cfg=((0.70, 0.75), 0.30, 2, ("A", 0.10), "rebound0", "counts", 5_000, 1.0),
    tamper_seed=3,
    reset=None,
)
@example(
    case=("gaps", 1),
    cfg=((0.70, 0.50), 0.30, 2, ("A", 0.10), "wait30", "separate", 50, 2.0),
    tamper_seed=4,
    reset=None,
)
@example(
    case=("whipsaw", 1),
    cfg=((0.50, 0.50), 0.50, 8, ("A", 0.10), "rebound0", "counts", 500, 1.0),
    tamper_seed=5,
    reset=None,
)
@example(
    case=("whipsaw", 2),
    cfg=((0.78, 0.50), 0.30, 1, ("A", 0.15), "trend", "counts", 50_000, 1.0),
    tamper_seed=6,
    reset=None,
)
@example(
    case=("crash80", 1),
    cfg=((0.70, 0.50), 0.30, None, ("B", 0.40), "wait30", "separate", 1_000_000, 1.0),
    tamper_seed=7,
    reset=None,
)
@example(
    case=("missing_close", 1),
    cfg=((0.30, 0.75), 0.30, 4, ("A", 0.10), "rebound-5", "counts", 5_000, 1.0),
    tamper_seed=8,
    reset=None,
)
@example(
    case=("discrete", 1),
    cfg=((0.50, 0.50), 0.30, 2, ("A", 0.10), "rebound+5", "separate", 5_000, 1.0),
    tamper_seed=9,
    reset=None,
)
@example(
    case=("ruin", 0),
    cfg=((0.50, 0.50), 0.30, 2, ("A", 0.40), "wait180", "counts", 500, 2.0),
    tamper_seed=10,
    reset=None,
)
@example(
    case=("two_bar", 0),
    cfg=((0.50, 0.50), 0.30, 2, ("A", 0.10), "trend", "counts", 50, 1.0),
    tamper_seed=11,
    reset=None,
)
def test_a_customer_with_the_brake_on_hold_this_mix(case, cfg, tamper_seed, reset):
    name, seed = case
    (s, f), band, cap, (line, level), mode, reading, wallet_usd, stress = cfg
    journey(name, seed, s, f, band, cap, line, level, mode, reading, wallet_usd, stress, tamper_seed, reset)


@pytest.mark.parametrize("name", STRESS)
@pytest.mark.parametrize("reading", ("separate", "counts"))
def test_every_mode_and_line_on_the_stress_markets(name, reading):
    """Every buy-back mode at both line types' tightest level and one more, on the markets that sell below the line
    (flash_crash, gaps), re-stop (whipsaw), repeat prices (discrete) or skip a close (missing_close)."""
    for mode in MODES:
        for line, level in (("A", 0.10), ("A", 0.25), ("B", 0.40), ("B", 0.80)):
            journey(name, 1, 0.70, 0.50, 0.30, 2, line, level, mode, reading, 5_000, 1.0)


def test_the_brake_off_is_hold_this_mix_bit_for_bit():
    for name in SCENARIOS:
        panel = S.panel(name, seed=2)
        for wallet_usd in (50, 5_000, 1_000_000):
            costs = H.costs_at(wallet_usd)
            for band, cap in ((0.30, 2), (0.50, None), (0.30, 8)):
                tool = tool_of(0.70, 0.75, band, cap)
                same_bytes(P.protect(tool, panel, costs), hm.hold_mix(tool, panel, costs))


def test_sales_below_the_line_on_a_flash_crash_and_gap_opens_are_reported():
    """The flash crash and the gap opens sell below the line; stop_rows says by how much."""
    seen = 0
    for name in ("flash_crash", "gaps"):
        for seed in range(4):
            panel = S.panel(name, seed=seed)
            signal = P.index_signal(panel, 0.5)
            for level in (0.10, 0.20):
                res = P.protect(
                    {**tool_of(0.70, 0.5), **brake_of("A", level, "wait30", "counts")},
                    panel,
                    H.costs_at(5000),
                    signal,
                )
                rows = P.stop_rows(res, panel, signal)
                seen += sum(r["overshoot"] > 0.05 for r in rows)
    assert seen > 0, "no sale fell more than 5% below its line: the markets do not exercise the shortfall"


def test_a_dip_buyer_never_buys_while_the_brake_has_the_wallet_stopped():
    """docs/app/features.md "Buy-the-dip rule": it never buys while a brake has the wallet stopped."""
    stopped_total = 0
    for name in ("crash80", "flash_crash", "whipsaw", "gaps", "missing_close"):
        panel = S.panel(name, seed=1)
        for (s0, f), (line, level), mode in (
            ((0.30, 0.50), ("A", 0.10), "wait30"),
            ((0.0, 0.75), ("A", 0.20), "rebound0"),
            ((0.30, 0.75), ("B", 0.40), "trend"),
        ):
            params = {
                "kind": "dip",
                "Y": 0.10,
                "Z": 0.05,
                "X": 0.10,
                "M": 1.00,
                "s0": s0,
                "f": f,
                "min_cash": LIMITS["min_cash"],
                "max_coin": LIMITS["max_coin"],
            }
            costs = H.costs_at(5000)
            brake = brake_of(line, level, mode, "counts")
            bsig = P.index_signal(panel, f)
            res = DB.dip_buy(params, panel, costs, DB.dip_signal(panel, f), P.parse_brake(**brake), bsig)
            check_money(res, panel, costs)
            asked = set(res.attrs["asked"].tolist())
            orders = res.attrs["orders"].tolist()
            reasons = [str(r) for r in res.attrs["reasons"]]
            for s, c in stopped_spans(res):
                stopped_total += c - s
                assert not asked & set(range(s, c + 1))
                assert not [t for t in orders if s < t < c]
                assert (res[["w_BTC", "w_ETH"]].to_numpy()[s + 1 : c + 1] == 0.0).all()
                assert (res["turnover"].to_numpy()[s + 2 : c + 1] == 0.0).all()
            for _t, r, tw in zip(
                orders, reasons, np.asarray(res.attrs["order_targets"]).tolist(), strict=True
            ):
                if r == "buyback":
                    assert tuple(tw) == DB.start_targets(s0, f)
            # the stops and buy-backs follow section 5 (the dip buyer has no wait)
            mine = my_events(res, bsig, brake, 1)
            assert res.attrs["stops"].tolist() == mine["stops"]
            assert res.attrs["buybacks"].tolist() == mine["buybacks"]
    assert stopped_total > 100


@pytest.mark.parametrize("name", ("flash_crash", "whipsaw", "gaps", "missing_close"))
def test_nautilus_reproduces_the_brake(name):
    """AGENTS.md: a number the app shows a customer must reproduce on NautilusTrader."""
    panel = S.panel(name, seed=1)
    signal = P.index_signal(panel, 0.5)
    for mode, reading, wallet_usd in (
        ("trend", "counts", 500),
        ("wait30", "separate", 5_000),
        ("rebound0", "counts", 50_000),
    ):
        params = {**tool_of(0.70, 0.5), **brake_of("A", 0.10, mode, reading)}
        costs = H.costs_at(wallet_usd)
        ref = P.protect(params, panel, costs, signal)
        nt = npf.run(P.protect, params, panel, costs, signal)
        for col in RESULT_COLUMNS:
            np.testing.assert_allclose(nt[col].to_numpy(), ref[col].to_numpy(), rtol=0, atol=TOL, err_msg=col)
        for key in ("orders", "stops", "buybacks", "buyback_held", "unfilled"):
            assert nt.attrs[key].tolist() == ref.attrs[key].tolist(), key


DIP_SETTINGS = tuple(
    (y, z, x, m)
    for y in (0.10, 0.20, 0.30)
    for z in (0.05, 0.10, 0.20)
    for x in (0.10, 0.25)
    for m in (0.25, 0.50, 1.00)
)


@settings(deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    case=S.scenario_cases(),
    setting=st.sampled_from(DIP_SETTINGS),
    start=st.sampled_from(((0.0, 0.50), (0.0, 0.75), (0.30, 0.50), (0.30, 0.75))),
    lvl=st.one_of(
        st.tuples(st.just("A"), st.sampled_from(A_LEVELS)),
        st.tuples(st.just("B"), st.sampled_from(tuple(B_GAINS))),
    ),
    mode=st.sampled_from(tuple(MODES)),
    wallet_usd=st.sampled_from(H.WALLETS),
    stress=st.sampled_from((1.0, 2.0)),
    tamper_seed=st.integers(0, 10_000),
)
@example(
    case=("crash80", 1),
    setting=(0.10, 0.05, 0.10, 1.00),
    start=(0.30, 0.50),
    lvl=("A", 0.10),
    mode="wait30",
    wallet_usd=5_000,
    stress=1.0,
    tamper_seed=1,
)
@example(
    case=("flash_crash", 0),
    setting=(0.20, 0.10, 0.25, 0.50),
    start=(0.0, 0.75),
    lvl=("A", 0.10),
    mode="rebound-5",
    wallet_usd=50,
    stress=2.0,
    tamper_seed=2,
)
@example(
    case=("whipsaw", 3),
    setting=(0.10, 0.05, 0.10, 0.25),
    start=(0.30, 0.75),
    lvl=("A", 0.10),
    mode="rebound0",
    wallet_usd=1_000_000,
    stress=1.0,
    tamper_seed=3,
)
def test_a_customer_with_the_dip_buyer_under_the_brake(
    case, setting, start, lvl, mode, wallet_usd, stress, tamper_seed
):
    """The buy-the-dip rule under the brake: the ladder is never asked while stopped, nothing fills while stopped,
    a buy-back goes to the start's targets, stops and buy-backs follow section 5, money adds up, the reading makes no
    difference (the ladder has no wait) and there is no look-ahead."""
    name, seed = case
    (y, z, x, m), (s0, f), (line, level) = setting, start, lvl
    panel = S.panel(name, seed=seed)
    params = {
        "kind": "dip",
        "Y": y,
        "Z": z,
        "X": x,
        "M": m,
        "s0": s0,
        "f": f,
        "min_cash": LIMITS["min_cash"],
        "max_coin": LIMITS["max_coin"],
    }
    costs = H.costs_at(wallet_usd, stress)
    dsig, bsig = DB.dip_signal(panel, f), P.index_signal(panel, f)

    def run(bars, reading, ds=dsig, bs=bsig):
        return DB.dip_buy(params, bars, costs, ds, P.parse_brake(line, level, mode, reading), bs)

    try:
        res = run(panel, "counts")
    except ValueError as exc:
        assert H.REFUSAL.search(str(exc)), exc
        return
    check_money(res, panel, costs)
    orders = res.attrs["orders"].tolist()
    reasons = [str(r) for r in res.attrs["reasons"]]
    asked = set(res.attrs["asked"].tolist())
    w = res[["w_BTC", "w_ETH"]].to_numpy()
    for s, c in stopped_spans(res):
        assert not asked & set(range(s, c + 1)), "the dip buyer was asked while stopped"
        assert not [t for t in orders if s < t < c], "an order while stopped"
        assert (w[s + 1 : c + 1] == 0.0).all() and (res["turnover"].to_numpy()[s + 2 : c + 1] == 0.0).all()
    for _t, r, tw in zip(orders, reasons, np.asarray(res.attrs["order_targets"]).tolist(), strict=True):
        pf.check_targets(*tw, min_cash=LIMITS["min_cash"], max_coin=LIMITS["max_coin"], headroom=H.HEADROOM)
        if r == "buyback":
            assert tuple(tw) == DB.start_targets(s0, f)
    mine = my_events(res, bsig, brake_of(line, level, mode, "counts"), 1)
    for key in ("stops", "buybacks", "unfilled"):
        assert res.attrs[key].tolist() == mine[key], key
    same_bytes(res, run(panel, "separate"), keys=("orders", "reasons", "n_trades"))
    if len(res.attrs["stops"]):
        cut = min(len(panel) - 1, int(res.attrs["stops"][0]) + 1 + tamper_seed % 15)
        for k in range(5):
            bent = TAMPER_FROM(panel, cut, tamper_seed + k)
            try:
                other = run(bent, "counts", DB.dip_signal(bent, f), P.index_signal(bent, f))
                break
            except ValueError as exc:
                assert H.REFUSAL.search(str(exc)), exc
        else:
            return
        for col in res.columns:
            assert res[col].to_numpy()[:cut].tobytes() == other[col].to_numpy()[:cut].tobytes(), col
        for key in ("orders", "stops", "buybacks"):
            assert [t for t in res.attrs[key].tolist() if t < cut] == [
                t for t in other.attrs[key].tolist() if t < cut
            ]


def test_line_b_can_sell_below_the_deposit_on_a_crash_day_and_says_so():
    """PLAN.md section 12: line B can sell below the deposit on a crash day (the check is daily), so the app must not
    promise "never below your deposit"; stop_rows reports the sale below D and by how much."""
    path = [100.0 * 1.02**k for k in range(31)] + [100.0 * 1.02**30 * 0.30] * 10  # +81%, then a -70% day
    bars = H.build_bars(path, start="2021-01-04")
    panel = pf.make_panel({"BTC": bars, "ETH": bars.copy()}, snapshot_id="qa-crash-day")
    signal = P.index_signal(panel, 0.5)
    costs = H.costs_at(5_000)
    res, spy = run_with_spy(panel, costs, tool_of(0.70, 0.5), brake_of("B", 0.40, "wait30", "counts"), signal)
    check_money(res, panel, costs)
    check_brake(res, panel, signal, spy.asked, brake_of("B", 0.40, "wait30", "counts"), 15)
    check_shortfall(res, panel, signal, brake_of("B", 0.40, "wait30", "counts"))
    (row,) = P.stop_rows(res, panel, signal)
    v = wallet(res, 5_000)
    assert row["below_d"] and v[row["stop"] + 1] < 5_000
    assert row["sale_vs_d"] == pytest.approx(v[row["stop"] + 1] / 5_000 - 1.0, rel=1e-12)
    assert row["overshoot"] > 0.3


@pytest.mark.parametrize("name,seed", [("whipsaw", 2), ("calm", 2), ("calm", 5), ("diverge", 0)])
def test_trend_buy_backs_where_the_1_02_band_decides(name, seed):
    """Markets where trend's buy-back moves if the 1.02 x SMA200 band is read as 1.0 (found by search this round):
    the one-pass statement of section 5 in ``my_events`` must agree with the overlay here."""
    for level in (0.10, 0.15):
        for reading in ("separate", "counts"):
            journey(
                name, seed, 0.70, 0.5, 0.30, 2, "A", level, "trend", reading, 5_000, 1.0, tamper_seed=seed
            )
