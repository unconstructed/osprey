"""QA journeys: the buy-the-dip rule, the customer template (qa-tester round 1, 2026-12-07, base 31ac579, seed 20261207).

A customer writes "when crypto falls Y% from its recent high, buy crypto with X% of my cash, and buy another X% at
each further fall of Z%, until at most M% of my cash is used" (docs/app/features.md, "Buy-the-dip rule"), picks a
starting mix inside the Steady limits, a wallet of 50 to 1,000,000 USD, and runs it with normal or doubled costs, in
every daily market of ``tests/qa/scenarios.py``. Settings are drawn across and beyond the study grid, within what a
template could offer: a tiny X, M = 1, X > M, a tiny Z (one gap crosses many lines), Z = 0, a large Y.

Each journey checks, with code written here from research/buy-the-dip/PLAN.md sections 4-6 and the module docstring
of ``lab/runner/dipbuy.py`` (never with ``dipbuy``'s own checkers):

- the ladder's events (triggers, H*, crossings, re-arms) from I and a brute-force 365-day high, with the base B from
  the independent book and the pieces X * B (the remainder last); a gap through several lines is one order of their
  pieces; the ladder never orders more than M * B;
- money adds up: an independent book of coin units and USDC cash (``helpers.dollar_book``: each buy spends its legs'
  USD and never sells, amendment R3; a limit fix re-cuts to its own target vector) equals every result column to
  1e-12; weights stay in [0, 1];
- limits hold: every order's targets keep the 2-point margin inside the Steady limits; a breach at a close is fixed
  by that close's order; the last close's decision is never sent;
- the twins (dca, lump, hold) are due exactly the dip run's ordered total, and a run that orders nothing has twins
  equal to hold;
- triggers, crossings and re-arms do not depend on the wallet size or the costs (``events_hash``);
- no look-ahead (tamper the future);
- behind a protect-gains brake nothing buys while the wallet is stopped.

Findings of this round are not tested here; each has a strict xfail in the round report.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from hypothesis import HealthCheck, assume, event, example, given, settings
from hypothesis import strategies as st

from lab.runner import dipbuy as DB
from lab.runner import portfolio as pf
from lab.runner import protect as P
from lab.runner.reference import Costs
from tests.qa import helpers as H
from tests.qa import scenarios as S

ROOT = __import__('pathlib').Path(__file__).resolve().parents[2]

# resolve the lazy re-exports at import (importing tests/test_trend.py applies @given; never inside a test)
vector_book, tamper_from, REFUSAL, ALL_COLUMNS = H.vector_book, H.tamper_from, H.REFUSAL, H.ALL_COLUMNS
LIM = H.limit_params()  # Steady as read: min_cash 0.20, max_coin 0.60
HR = H.HEADROOM
DAY_US = 86_400_000_000
TOL = 1e-12

Y_VALUES = (0.01, 0.05, 0.10, 0.20, 0.30, 0.50, 0.90)
Z_VALUES = (0.0, 1e-4, 0.001, 0.01, 0.05, 0.10, 0.20, 0.50)
X_VALUES = (0.001, 0.01, 0.05, 0.10, 0.25, 0.50, 1.0)
M_VALUES = (0.01, 0.10, 0.25, 0.50, 1.0)
S0_VALUES = (0.0, 0.1, 0.3, 0.5, 0.7, 0.78)
F_VALUES = (0.0, 0.25, 0.5, 0.75, 1.0)
SLOW = settings(deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much])


def start_ok(s0: float, f: float) -> bool:
    """The start's first buy keeps the 2-point margin inside Steady's limits (a template offers only these)."""
    return s0 * f <= LIM["max_coin"] - HR and s0 * (1 - f) <= LIM["max_coin"] - HR and 1 - s0 >= LIM["min_cash"] + HR


def params(setting, s0, f, kind="dip", total=None) -> dict:
    p = {"kind": kind, "s0": s0, "f": f, **LIM}
    if kind == "dip":
        p.update(zip(("Y", "Z", "X", "M"), setting, strict=True))
    if total is not None:
        p["total"] = total
    return p


def run_dip(panel, setting, s0, f, costs, **kw):
    return DB.dip_buy(params(setting, s0, f), panel, costs, DB.dip_signal(panel, f), **kw)


def refused_for_gas(exc: ValueError) -> bool:
    """The engine's documented refusal (TESTING.md #49; the QA gotchas: a small wallet runs out of gas)."""
    return H.REFUSAL.search(str(exc)) is not None


# ------------------------------------------------------------------------------------------------ independent oracle


def brute_high(times: np.ndarray, index: np.ndarray) -> np.ndarray:
    """H_t = max I over rows c <= t with times[c] > times[t] - 365 days (PLAN section 5), by brute force."""
    out = np.empty(len(index))
    for t in range(len(index)):
        keep = (times[: t + 1] > times[t] - 365 * DAY_US)
        out[t] = index[: t + 1][keep].max()
    return out


def my_index(panel: pd.DataFrame, f: float) -> np.ndarray:
    """I: chain-linked close to close over the split f, 1 at row 0 (PLAN section 5, 'The index I')."""
    b = panel[("BTC", "close")].to_numpy(dtype=float)
    e = panel[("ETH", "close")].to_numpy(dtype=float)
    out = [1.0]
    for t in range(1, len(b)):
        out.append(out[-1] * (1.0 + (f * (b[t] / b[t - 1] - 1.0) + (1.0 - f) * (e[t] / e[t - 1] - 1.0))))
    return np.asarray(out)


def my_ladders(i_close, high, setting) -> list[dict]:
    """Triggers, lines and crossings from I and H alone, ladder by ladder (PLAN section 5, no brake)."""
    y, z, x, m = setting
    k_lines = math.ceil(m / x - 1e-9)
    out, cur, armed = [], None, True
    for t, (i, h) in enumerate(zip(i_close, high, strict=True)):
        crossed = []
        if cur is not None:
            if i >= h:
                cur["rearm"], cur, armed = t, None, True
            else:
                crossed = [k for k in range(k_lines) if cur["crossed"][k] is None and i <= cur["lines"][k]]
        if armed and i <= (1.0 - y) * h:
            lines = [(1.0 - y) * h * (1.0 - z) ** k for k in range(k_lines)]
            cur = {"start": t, "high": h, "lines": lines, "crossed": [None] * k_lines, "rearm": None}
            out.append(cur)
            armed = False
            crossed = [k for k in range(k_lines) if i <= lines[k]]
        for k in crossed:
            cur["crossed"][k] = t
    return out


def book_of(panel, res, costs):
    """``H.dollar_book``: each ladder or twin buy spends its legs' USD and never sells (amendment R3, Q6); a limit fix
    re-cuts to its own target vector, as ``vector_book``."""
    return H.dollar_book(panel, res, costs)


def check_money(panel, res, costs):
    out, legs, _, value = book_of(panel, res, costs)
    buys = {
        t
        for t, r in zip(res.attrs["orders"].tolist(), res.attrs["reasons"], strict=True)
        if r in ("first", "buy", "first+buy")
    }
    assert all(leg["side"] == "buy" for leg in legs if leg["bar"] - 1 in buys), "a buy sold a coin (Q6)"
    for col in H.ALL_COLUMNS:
        np.testing.assert_allclose(res[col].to_numpy(), out[col], rtol=0, atol=TOL, err_msg=col)
    w = res[list(pf.WEIGHT_COLUMNS)].to_numpy()
    assert (w >= -TOL).all() and (w.sum(axis=1) <= 1 + TOL).all()
    assert np.isfinite(value).all() and (value > 0).all()
    return value, w


def check_limits(res, n):
    orders = res.attrs["orders"].tolist()
    assert all(t < n - 1 for t in orders), "the last close's decision is never sent"
    for vec in res.attrs["order_targets"]:
        assert vec[0] <= LIM["max_coin"] - HR + pf.LIMIT_TOL and vec[1] <= LIM["max_coin"] - HR + pf.LIMIT_TOL
        assert 1 - vec.sum() >= LIM["min_cash"] + HR - pf.LIMIT_TOL
        assert (vec >= 0).all()
    w = res[list(pf.WEIGHT_COLUMNS)].to_numpy()
    reasons = dict(zip(orders, res.attrs["reasons"], strict=True))
    for t in range(1, n - 1):
        cash = 1.0 - w[t].sum()
        if cash < LIM["min_cash"] - pf.LIMIT_TOL or w[t].max() > LIM["max_coin"] + pf.LIMIT_TOL:
            assert reasons.get(t) == "limit", f"a breach at close {t} is not fixed by its order ({reasons.get(t)})"


def check_events(panel, res, setting, s0, f, value, w, capital):
    """Ladders, bases, pieces and the orders against the oracle; returns the dip run's ordered total."""
    n = len(panel)
    i_close = my_index(panel, f)
    np.testing.assert_allclose(DB.dip_signal(panel, f)["I"].to_numpy(), i_close, rtol=1e-12, atol=0)
    sig = DB.dip_signal(panel, f)
    high = brute_high(panel.index.asi8, sig["I"].to_numpy())
    np.testing.assert_array_equal(high, sig["H"].to_numpy())
    mine = my_ladders(sig["I"].to_numpy().tolist(), high.tolist(), setting)
    theirs = res.attrs["ladders"]
    assert [(m["start"], m["high"], m["crossed"], m["rearm"]) for m in mine] == [
        (t["start"], t["high"], t["crossed"], t["rearm"]) for t in theirs
    ]
    buys = res.attrs["buys"]
    assert buys["close"].is_unique, "one order per close"
    y, z, x, m = setting
    k_lines = math.ceil(m / x - 1e-9)
    by_close = {}
    for lad, t in zip(mine, theirs, strict=True):
        st_ = lad["start"]
        base = capital * (1.0 - s0) if st_ == 0 else value[st_] * (1.0 - w[st_].sum())
        assert t["base"] == pytest.approx(base, rel=1e-12, abs=1e-9)
        pieces = [x * t["base"]] * (k_lines - 1) + [(m - (k_lines - 1) * x) * t["base"]]
        assert math.fsum(pieces) <= m * t["base"] * (1 + 1e-12), "never more than M * B"
        for k, c in enumerate(lad["crossed"]):
            if c is not None:
                by_close.setdefault(c, []).append(pieces[k])
    assert sorted(by_close) == buys["close"].tolist()
    for row in buys.itertuples(index=False):
        due = math.fsum(by_close[row.close])
        assert row.lines == len(by_close[row.close])
        assert row.due == pytest.approx(due, rel=1e-12, abs=1e-9)
        parts = row.sent + row.kept + row.capped + row.blocked + row.unfilled  # kept: R3's legs not sent
        assert parts == pytest.approx(row.due, rel=1e-12, abs=1e-9)
        assert min(row.sent, row.kept, row.capped, row.blocked, row.unfilled) >= 0.0
        assert (row.unfilled > 0) == (row.close == n - 1)
    return float(buys.loc[buys["close"] < n - 1, "due"].sum())


# ------------------------------------------------------------------------------------------------ journeys

settings_st = st.tuples(
    st.sampled_from(Y_VALUES), st.sampled_from(Z_VALUES), st.sampled_from(X_VALUES), st.sampled_from(M_VALUES)
)
start_st = st.tuples(st.sampled_from(S0_VALUES), st.sampled_from(F_VALUES)).filter(lambda sf: start_ok(*sf))


@SLOW
@given(
    case=S.scenario_cases(max_seed=10_000),
    setting=settings_st,
    start=start_st,
    capital=st.sampled_from(H.WALLETS),
    stress=st.sampled_from((1.0, 2.0)),
)
@example(case=("crash80", 0), setting=(0.10, 0.001, 0.05, 1.0), start=(0.3, 0.5), capital=5000, stress=1.0)
@example(case=("flash_crash", 0), setting=(0.05, 0.01, 0.10, 1.0), start=(0.0, 0.75), capital=50_000, stress=2.0)
@example(case=("gaps", 0), setting=(0.10, 0.05, 0.10, 1.0), start=(0.3, 0.5), capital=5000, stress=1.0)
@example(case=("missing_close", 3), setting=(0.20, 0.10, 0.25, 0.25), start=(0.78, 0.5), capital=500, stress=1.0)
@example(case=("ruin", 1), setting=(0.30, 0.10, 0.25, 1.0), start=(0.3, 1.0), capital=1_000_000, stress=2.0)
@example(case=("discrete", 2), setting=(0.01, 0.0, 1.0, 0.5), start=(0.0, 0.0), capital=50, stress=1.0)
@example(case=("two_bar", 0), setting=(0.10, 0.10, 0.10, 0.25), start=(0.3, 0.25), capital=5000, stress=1.0)
@example(case=("diverge", 0), setting=(0.05, 0.05, 0.25, 1.0), start=(0.5, 1.0), capital=50_000, stress=1.0)
@example(case=("whipsaw", 1), setting=(0.05, 0.0, 0.5, 1.0), start=(0.7, 0.5), capital=5000, stress=2.0)
def test_a_customer_s_ladder_adds_up_keeps_its_limits_and_follows_the_rule(case, setting, start, capital, stress):
    name, seed = case
    panel = S.panel(name, seed)
    s0, f = start
    costs = H.costs_at(capital, stress)
    try:
        res = run_dip(panel, setting, s0, f, costs)
    except ValueError as exc:
        assert refused_for_gas(exc), exc
        assert capital <= 500 or name == "ruin", f"a {capital} USD wallet refused: {exc}"
        return
    value, w = check_money(panel, res, costs)
    check_limits(res, len(panel))
    check_events(panel, res, setting, s0, f, value, w, capital)
    buys = res.attrs["buys"]
    event(f"ladders: {min(len(res.attrs['ladders']), 3)}")
    event(f"capped: {bool((buys['capped'] > 0).any())}; blocked by a limit fix: {bool((buys['blocked'] > 0).any())}")
    event(f"an order of several lines: {bool((buys['lines'] > 1).any())}")
    event(f"limit fixes: {min(int((res.attrs['reasons'] == 'limit').sum()), 2)}")


@SLOW
@given(case=S.scenario_cases(max_seed=10_000), setting=settings_st, start=start_st)
@example(case=("crash80", 1), setting=(0.30, 0.10, 0.25, 1.0), start=(0.3, 0.5))
@example(case=("whipsaw", 0), setting=(0.10, 0.001, 0.25, 1.0), start=(0.0, 0.5))
def test_triggers_crossings_and_re_arms_ignore_the_wallet_and_the_costs(case, setting, start):
    name, seed = case
    panel = S.panel(name, seed)
    s0, f = start
    zero = replace(Costs.zero(), capital_usd=5000.0)
    runs = [(zero, None)] + [(H.costs_at(c, s), None) for c in (5_000, 1_000_000) for s in (1.0, 2.0)]
    hashes = set()
    for costs, _ in runs:
        res = run_dip(panel, setting, s0, f, costs)
        hashes.add(DB.events_hash(res))
    assert len(hashes) == 1


@SLOW
@given(case=S.scenario_cases(max_seed=10_000), setting=settings_st, start=start_st,
       stress=st.sampled_from((1.0, 2.0)))
@example(case=("crash80", 0), setting=(0.30, 0.10, 0.25, 1.0), start=(0.3, 0.75), stress=1.0)
@example(case=("flat200", 0), setting=(0.10, 0.05, 0.10, 0.25), start=(0.3, 0.5), stress=2.0)
def test_the_twins_are_due_the_dip_run_s_ordered_total(case, setting, start, stress):
    name, seed = case
    panel = S.panel(name, seed)
    s0, f = start
    costs = H.costs_at(50_000, stress)
    dip = run_dip(panel, setting, s0, f, costs)
    n = len(panel)
    buys = dip.attrs["buys"]
    total = float(buys.loc[buys["close"] < n - 1, "due"].sum())
    hold = DB.dip_buy(params(None, s0, f, kind="hold"), panel, costs)
    assert len(hold.attrs["buys"]) == 0
    for kind in ("dca", "lump"):
        twin = DB.dip_buy(params(None, s0, f, kind=kind, total=total), panel, costs)
        tb = twin.attrs["buys"]
        assert math.fsum(tb["due"]) + twin.attrs["lost"] == pytest.approx(total, rel=1e-12, abs=1e-9)
        if kind == "lump" and total > 0:
            assert tb["close"].tolist() == [0]
        if kind == "dca" and total > 0:
            times = panel.index.asi8
            closes = []
            for j in range(12):
                rows = np.flatnonzero(times - times[0] >= 30 * j * DAY_US)
                if len(rows):
                    closes.append(int(rows[0]))
            assert tb["close"].tolist() == sorted(set(closes))
        check_money(panel, twin, costs)
        check_limits(twin, n)
        if total == 0.0:
            for col in H.ALL_COLUMNS:
                np.testing.assert_array_equal(twin[col].to_numpy(), hold[col].to_numpy())


@SLOW
@given(case=S.scenario_cases(max_seed=10_000), setting=settings_st, start=start_st,
       cut_frac=st.floats(0.05, 0.95), tseed=st.integers(0, 2**16))
@example(case=("crash80", 0), setting=(0.10, 0.01, 0.10, 1.0), start=(0.3, 0.5), cut_frac=0.3, tseed=1)
@example(case=("flash_crash", 2), setting=(0.05, 0.01, 0.05, 1.0), start=(0.0, 0.5), cut_frac=0.5, tseed=2)
def test_no_look_ahead_tampering_the_future_changes_nothing_before_it(case, setting, start, cut_frac, tseed):
    name, seed = case
    panel = S.panel(name, seed)
    n = len(panel)
    assume(n >= 4)
    cut = max(1, min(n - 1, int(cut_frac * n)))
    s0, f = start
    costs = H.costs_at(5000)
    a = run_dip(panel, setting, s0, f, costs)
    b = run_dip(H.tamper_from(panel, cut, tseed), setting, s0, f, costs)
    for col in H.ALL_COLUMNS:
        np.testing.assert_array_equal(a[col].to_numpy()[:cut], b[col].to_numpy()[:cut], err_msg=col)
    early = lambda r: [  # noqa: E731
        (t, tuple(v)) for t, v in zip(r.attrs["orders"].tolist(), r.attrs["order_targets"], strict=True) if t < cut
    ]
    assert early(a) == early(b)
    ba, bb = a.attrs["buys"], b.attrs["buys"]
    assert ba[ba["close"] < cut].values.tolist() == bb[bb["close"] < cut].values.tolist()


# ------------------------------------------------------------------------------------------------ behind a brake


@SLOW
@given(
    case=st.sampled_from([("crash80", s) for s in range(3)] + [("flash_crash", s) for s in range(3)]
                         + [("whipsaw", s) for s in range(3)] + [("gaps", s) for s in range(2)]),
    setting=settings_st,
    start=start_st,
    level=st.sampled_from(P.LEVELS["A"]),
    mode=st.sampled_from(P.MODES),
    capital=st.sampled_from((5_000, 50_000, 1_000_000)),
)
@example(case=("crash80", 0), setting=(0.10, 0.05, 0.10, 1.0), start=(0.3, 0.5), level=0.10, mode="wait30",
         capital=5000)
@example(case=("whipsaw", 0), setting=(0.05, 0.01, 0.05, 1.0), start=(0.5, 0.5), level=0.10, mode="rebound0",
         capital=50_000)
def test_nothing_buys_while_a_brake_has_the_wallet_stopped(case, setting, start, level, mode, capital):
    name, seed = case
    panel = S.panel(name, seed)
    n = len(panel)
    s0, f = start
    costs = H.costs_at(capital)
    brake = P.parse_brake("A", level, mode, "counts")
    res = run_dip(panel, setting, s0, f, costs, brake=brake, brake_signal=P.index_signal(panel, f))
    stops, backs = res.attrs["stops"].tolist(), res.attrs["buybacks"].tolist()
    asked = set(res.attrs["asked"].tolist())
    orders = res.attrs["orders"].tolist()
    reasons = dict(zip(orders, res.attrs["reasons"], strict=True))
    fills = res.attrs["fills"]
    buy_closes = set(res.attrs["buys"]["close"].tolist())
    for s in stops:
        later = [b for b in backs if b > s]
        end = later[0] if later else n - 1
        stopped = set(range(s, end + 1))
        assert asked.isdisjoint(stopped), f"the ladder was asked while stopped ({sorted(asked & stopped)[:3]})"
        assert buy_closes.isdisjoint(stopped)
        assert reasons[s] == "stop"
        assert set(fills.loc[fills["bar"] == s + 1, "side"]) <= {"sell"}
        inside = [t for t in orders if s < t < end]
        assert inside == [], f"orders while stopped: {inside}"
        if later:
            assert reasons[end] == "buyback"
    event(f"stops: {min(len(stops), 3)}; buy-backs: {min(len(backs), 3)}")
    check_money(panel, res, costs)
    check_limits(res, n)


# ------------------------------------------------------------------------------------------------ bad input


@pytest.mark.parametrize(
    "bad",
    [
        {"Y": 0.0}, {"Y": 1.0}, {"Z": 1.0}, {"Z": -0.01}, {"X": 0.0}, {"X": 1.5}, {"M": 0.0}, {"M": 1.01},
        {"Y": math.nan}, {"X": math.inf}, {"s0": 1.0}, {"f": 1.2}, {"s0": 0.9, "f": 0.5}, {"s0": 0.7, "f": 1.0},
    ],
)
def test_settings_a_template_must_not_send_are_refused_cleanly(bad):
    p = params((0.10, 0.05, 0.10, 0.25), 0.3, 0.5)
    p.update(bad)
    panel = S.panel("calm", 0, n=30)
    sig = DB.dip_signal(panel, 0.5) if 0.0 <= p["f"] <= 1.0 else None
    with pytest.raises(ValueError):
        DB.dip_buy(p, panel, H.costs_at(5000), sig)


def test_a_customer_with_a_tiny_x_runs_quickly_and_buys_in_many_orders():
    """X = 0.1% with M = 100% is 1,000 lines; on a year-long fall the run stays fast and adds up."""
    panel = S.panel("crash80", 4)
    costs = H.costs_at(1_000_000)
    res = run_dip(panel, (0.05, 0.001, 0.001, 1.0), 0.3, 0.5, costs)
    assert len(res.attrs["ladders"][0]["lines"]) == 1000
    assert len(res.attrs["orders"]) > 20
    value, w = check_money(panel, res, costs)
    check_limits(res, len(panel))
    check_events(panel, res, (0.05, 0.001, 0.001, 1.0), 0.3, 0.5, value, w, 1_000_000)


def test_a_gap_through_several_lines_is_one_order_of_their_pieces():
    """flash_crash: one -42%/-48% close crosses every line of a fine ladder at once: one order, every piece."""
    panel = S.panel("flash_crash", 0)
    costs = H.costs_at(50_000)
    setting = (0.30, 0.02, 0.05, 0.5)
    res = run_dip(panel, setting, 0.0, 0.5, costs)
    buys = res.attrs["buys"]
    assert buys["lines"].max() == 10
    big = buys.loc[buys["lines"].idxmax()]
    lad = res.attrs["ladders"][int(big["ladder"])]
    assert big["due"] == pytest.approx(math.fsum(lad["pieces"][: int(big["lines"])]), rel=1e-12)
    fills = res.attrs["fills"]
    assert len(fills[fills["bar"] == int(big["close"]) + 1]) <= 2  # one order: at most one leg per coin


def test_the_app_docs_say_the_buy_the_dip_study_has_run():
    """QA finding Q15 (round 1, fixed 2026-12-07): features.md's buy-the-dip row said the study was "not yet run" after
    run 0 had run and passed its audit. The row now links run 0's results and audit."""
    assert (ROOT / "research" / "buy-the-dip" / "RESULTS.md").exists()
    assert (ROOT / "research" / "buy-the-dip" / "AUDIT.md").exists()
    (row,) = [
        line
        for line in (ROOT / "docs" / "app" / "features.md").read_text().splitlines()
        if line.startswith("| Buy-the-dip rule")
    ]
    assert "not yet run" not in row
    assert "[RESULTS.md](../../research/buy-the-dip/RESULTS.md)" in row
    assert "[AUDIT.md](../../research/buy-the-dip/AUDIT.md)" in row


def test_q14_the_app_s_10_usd_minimum_holds_back_every_swap_worth_less_than_its_gas():
    """QA finding Q14 (round 1; closed 2026-12-09 by the owner's decision, with no lab code change; TESTING.md #98).
    A capped ladder buy of a few cents was sent and bought less coin than the gas it paid. The owner set a minimum
    buy size in the app: each swap a buy sends must be at least 10 USD, a smaller part stays in USDC, limit fixes are
    always sent, and the 10 USD is checked again whenever gas is re-measured (docs/app/features.md, the buy-the-dip
    row; reports/director/2026-12-09-owner-answers-buy-the-dip-risk.md).

    The lab's engine keeps its tested rule (a leg whose cost reaches its size is kept in USDC), so the finding's legs
    still occur there. This test pins three things: the rule is in the app plan; every leg of Q14's whipsaw case
    that buys less coin than its gas is under 10 USD, so the app would hold it back; and every buy leg of 10 USD or
    more buys at least its gas. It also pins the rule's premise: at the gas in config/costs.yaml, gas is at most
    1.5% of a 10 USD swap. If gas is re-measured higher, this fails, and the minimum is checked again, as the rule
    says."""
    (row,) = [
        line
        for line in (ROOT / "docs" / "app" / "features.md").read_text().splitlines()
        if line.startswith("| Buy-the-dip rule")
    ]
    for words in (
        "Minimum buy size (owner, 2026-12-09):",
        "must be at least 10 USD",
        "it stays in USDC",
        "Limit fixes are always sent",
        "checked again whenever gas is re-measured",
    ):
        assert words in row, words

    costs = H.costs_at(5000)
    assert costs.gas_usd_per_trade / 10.0 <= 0.015

    panel = S.panel("whipsaw", 0)
    p = {"kind": "dip", "Y": 0.10, "Z": 0.001, "X": 0.25, "M": 1.0, "s0": 0.0, "f": 0.5, **H.limit_params()}
    fills = DB.dip_buy(p, panel, costs, DB.dip_signal(panel, 0.5)).attrs["fills"]
    buys = fills[fills["side"] == "buy"]
    bought = buys["usd"] - buys["cost"]  # the coin each leg adds, in USD at the open
    small = buys[bought < costs.gas_usd_per_trade]
    assert len(small) > 0, "the finding's legs still occur in the lab's engine, which keeps its tested rule"
    assert (small["usd"] < 10.0).all()
    assert (bought[buys["usd"] >= 10.0] >= costs.gas_usd_per_trade).all()


def test_q6_a_ladder_buy_only_buys_and_uses_its_piece_of_cash():
    """Q6 (fixed by amendment R3, owner 2026-12-07; was a strict xfail in test_findings.py): a ladder buy spends
    dollars at the next open and never sells, on a gap up (BTC opens at 110.5, ETH at 59.5) and a gap down (both at
    59.5). The legs' USD is exactly the piece sent (PLAN.md sections 5 and 15, docs/app/features.md)."""
    idx = pd.date_range("2020-01-01", periods=5, freq="D", tz="UTC", name="ts")

    def bars(closes, opens):
        c, o = np.asarray(closes, float), np.asarray(opens, float)
        return pd.DataFrame(
            {
                "open": o,
                "high": np.maximum(o, c) * 1.005,
                "low": np.minimum(o, c) * 0.995,
                "close": c,
                "volume": np.full(5, 1000.0),
            },
            index=idx,
        )

    for btc3, eth3 in ((110.5, 59.5), (59.5, 59.5)):
        panel = pf.make_panel(
            {
                "BTC": bars([100, 100, 85, btc3, btc3], [100, 100, 100, btc3, btc3]),
                "ETH": bars([100, 100, 85, eth3, eth3], [100, 100, 100, eth3, eth3]),
            },
            snapshot_id="q",
        )
        p = {"kind": "dip", "Y": 0.10, "Z": 0.10, "X": 0.10, "M": 1.0, "s0": 0.3, "f": 0.5, **LIM}
        res = DB.dip_buy(p, panel, replace(Costs.zero(), capital_usd=5000.0), DB.dip_signal(panel, 0.5))
        row = res.attrs["buys"].iloc[0]
        legs = res.attrs["fills"][res.attrs["fills"]["bar"] == int(row["close"]) + 1]
        assert set(legs["side"]) == {"buy"}, "the ladder never sells (PLAN.md sections 5 and 15)"
        assert legs["usd"].sum() == pytest.approx(row["sent"], rel=1e-12), "buy X% of my cash: the piece"
        assert row["sent"] == pytest.approx(0.10 * 0.70 * 5000.0, rel=1e-12)  # X B, B the cash after the first buy
        check_money(panel, res, replace(Costs.zero(), capital_usd=5000.0))
