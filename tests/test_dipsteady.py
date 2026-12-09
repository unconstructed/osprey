"""buy-the-dip-steady's engine, measures and rules: ``lab/runner/dipsteady.py``.

``research/buy-the-dip-steady/PLAN.md`` is the contract (section numbers are that file's; BTD is buy-the-dip's PLAN.md);
section 11 lists these tests. Synthetic data and hand-built paths only, no catalog read. Most hand-built paths hand the
ladder a signal (I, H) written in the test, so every boundary is an exact float while the prices move the wallet. The
ladder, the twins' schedules, the caps and the dollar engine are ``dipbuy.py``'s and ``dollars.py``'s and are tested in
``test_dipbuy.py`` and ``test_dollars.py``; this file tests the ceiling, the per-leg minimum, the new measures, the
rules D1-D3 and the module's identities with ``dipbuy.dip_buy``.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from test_dipbuy import bars_on, check_money, days, hand_signal, nxt, panel_on, path
from test_portfolio import random_panel, tamper_from

from lab.runner import dipbuy as DB
from lab.runner import dipsteady as DS
from lab.runner import dollars as DL
from lab.runner import portfolio as pf
from lab.runner import protect as P
from lab.runner.reference import Costs
from lab.validation import montecarlo

LIM = {"min_cash": 0.20, "max_coin": 0.60}  # Steady's limits (test_portfolio pins the real file)
COSTS = Costs.from_yaml(capital_usd=5000.0)
COSTS_2X = COSTS.stressed(2.0)
ZERO = replace(Costs.zero(), capital_usd=5000.0)
HEAVY = Costs(pool_fee_bps=30.0, aggregator_fee_bps=10.0, gas_usd_per_trade=2.0, capital_usd=5000.0)
DAY_US = 86_400_000_000
H = 0.02
OWN = ("cash_floor", "reading", "min_usd")


# ------------------------------------------------------------------------------------------------ helpers


def zero(capital: float) -> Costs:
    return replace(Costs.zero(), capital_usd=capital)


def sp(
    kind="dip",
    setting=(0.10, 0.10, 0.10, 0.25),
    s0=0.0,
    f=0.5,
    floor=0.80,
    reading=DS.TRIM,
    min_usd=10.0,
    total=None,
    limits=LIM,
) -> dict:
    p = {"kind": kind, "s0": s0, "f": f, **limits, "cash_floor": floor, "reading": reading, "min_usd": min_usd}
    if kind == "dip":
        p.update(zip(("Y", "Z", "X", "M"), setting, strict=True))
    if total is not None:
        p["total"] = total
    return p


def plain(p: dict, **over) -> dict:
    """``dipbuy.dip_buy``'s params from a run's (the ceiling's keys dropped)."""
    return {**{k: v for k, v in p.items() if k not in OWN}, **over}


def srun(panel, p, costs=ZERO, signal=None, **kw) -> pd.DataFrame:
    sig = DB.dip_signal(panel, p["f"]) if signal is None and p["kind"] == "dip" else signal
    return DS.dip_steady(p, panel, costs, sig, **kw)


def rows(res) -> list[dict]:
    return res.attrs["buys"].to_dict("records")


def orders(res) -> list[tuple[int, str]]:
    return list(zip(res.attrs["orders"].tolist(), [str(r) for r in res.attrs["reasons"]], strict=True))


def flat(n: int, index=None) -> pd.DataFrame:
    idx = days(n) if index is None else index
    return panel_on(idx, [100.0] * len(idx))


def no_gap(n: int, seed: int, vols=(0.06, 0.07)) -> pd.DataFrame:
    """random_panel's closes with every open equal to the previous close (no overnight gap)."""
    src = random_panel(n, seed, vols)
    frames = {a: bars_on(src.index, src[(a, "close")].to_numpy()) for a in pf.ASSETS}
    return pf.make_panel(frames, snapshot_id="no-gap")


def same_run(a: pd.DataFrame, b: pd.DataFrame) -> None:
    """Two runs bit for bit: every result column, every order, reason, target and leg, the fill log."""
    assert list(a.columns) == list(b.columns)
    for col in a.columns:
        assert np.array_equal(a[col].to_numpy(), b[col].to_numpy()), col
    assert a.attrs["orders"].tolist() == b.attrs["orders"].tolist()
    assert [str(r) for r in a.attrs["reasons"]] == [str(r) for r in b.attrs["reasons"]]
    assert a.attrs["order_targets"].tobytes() == b.attrs["order_targets"].tobytes()
    assert a.attrs["order_usd"].tobytes() == b.attrs["order_usd"].tobytes()
    assert a.attrs["fills"].to_dict("records") == b.attrs["fills"].to_dict("records")


def touch(panel: pd.DataFrame, t: int, k: float) -> pd.DataFrame:
    """Both coins' close of row t times k, the row's high and low widened to hold it; nothing else moves."""
    frames = {}
    for a in pf.ASSETS:
        cols = {f: panel[(a, f)].to_numpy(dtype=float, copy=True) for f in ("open", "high", "low", "close", "volume")}
        cols["close"][t] *= k
        cols["high"][t] = max(cols["high"][t], cols["close"][t])
        cols["low"][t] = min(cols["low"][t], cols["close"][t])
        frames[a] = pd.DataFrame(cols, index=panel.index)
    return pf.make_panel(frames, snapshot_id=panel.attrs["snapshot_id"])


# ------------------------------------------------------------------------------------------------ an independent engine


def one_pass(panel: pd.DataFrame, signal: pd.DataFrame | None, p: dict, costs: Costs) -> dict:
    """An independent engine: coin units and USDC cash, every order decided here from sections 4-6 and BTD R3 (the
    ladder, the twins' schedules, the cap at the cash floor L_c, the fix at the fix floor (trim: L_c; stop buying
    only: Steady's min cash), the 10 USD minimum per coin part, one order per close, the last close never filled).
    A buy spends dollars at the next open: each coin's leg (the first buy's part at close 0 plus its piece part when
    that part is not held back) leaves the cash and adds (usd - cost) / open units; a leg whose cost reaches its size
    is not sent. A fix re-cuts the wallet to its targets after its legs' costs."""
    n = len(panel)
    o = [panel[(a, "open")].to_numpy(dtype=float) for a in pf.ASSETS]
    c = [panel[(a, "close")].to_numpy(dtype=float) for a in pf.ASSETS]
    times = panel.index.asi8
    kind, s0, f = p["kind"], p["s0"], p["f"]
    cap_floor = p["cash_floor"]
    fix_floor = cap_floor if p["reading"] == DS.TRIM else p["min_cash"]
    mc, minimum = p["max_coin"], p["min_usd"]
    share = (f, 1.0 - f)
    first = (s0 * f, s0 * (1.0 - f))
    sched: dict[int, float] = {}
    if kind == "lump" and p["total"] > 0:
        sched[0] = p["total"]
    if kind == "dca" and p["total"] > 0:
        listed: dict[int, list[float]] = {}
        for j in range(12):
            later = [r for r in range(n) if times[r] - times[0] >= 30 * j * DAY_US]
            if later:
                listed.setdefault(later[0], []).append(p["total"] / 12)
        sched = {k: math.fsum(v) for k, v in listed.items()}
    if kind == "dip":
        y, z, x, m = (p[k] for k in ("Y", "Z", "X", "M"))
        k_lines = math.ceil(m / x - 1e-9)
        i_close, high = signal["I"].to_numpy(dtype=float), signal["H"].to_numpy(dtype=float)
    units, cash, value = [0.0, 0.0], costs.capital_usd, costs.capital_usd
    ret, weights = np.zeros(n), np.zeros((n, 2))
    out = {"orders": [], "reasons": [], "targets": [], "usd": [], "triggers": [], "crossings": [], "rearms": []}
    out.update(dict.fromkeys(("sent", "held", "capped", "blocked", "unfilled", "kept"), 0.0), bases=[], held_legs=0)
    lad, armed, pending = None, True, None
    for t in range(n):
        w = [0.0, 0.0]
        if t > 0:
            before = value
            if pending is not None and pending[0] == "dollar":
                for a in range(2):
                    usd = pending[1][a]
                    if usd > 0.0:
                        cash -= usd
                        units[a] += (usd - usd * costs.rate(usd) - costs.gas_usd_per_trade) / o[a][t]
            elif pending is not None:
                vec = pending[1]
                vo = cash + units[0] * o[0][t] + units[1] * o[1][t]
                paid = 0.0
                for a in range(2):
                    usd = abs(vec[a] * vo - units[a] * o[a][t])
                    if usd > 0.0:
                        paid += usd * costs.rate(usd) + costs.gas_usd_per_trade
                left = vo - paid
                units = [vec[a] * left / o[a][t] for a in range(2)]
                cash = (1.0 - vec[0] - vec[1]) * left
            value = cash + units[0] * c[0][t] + units[1] * c[1][t]
            ret[t] = value / before - 1.0
            w = [units[a] * c[a][t] / value for a in range(2)]
            weights[t] = w
        pending = None
        base = first if t == 0 else w
        due = 0.0
        if kind == "dip":
            i, hi = i_close[t], high[t]
            now = []
            if lad is not None and i >= hi:
                out["rearms"].append(t)
                lad, armed = None, True
            elif lad is not None:
                now = [k for k in range(k_lines) if not lad["crossed"][k] and i <= lad["lines"][k]]
            if armed and i <= (1.0 - y) * hi:
                b = value * (1.0 - (base[0] + base[1]))
                lad = {
                    "lines": [(1.0 - y) * hi * (1.0 - z) ** k for k in range(k_lines)],
                    "crossed": [False] * k_lines,
                    "pieces": [x * b] * (k_lines - 1) + [(m - (k_lines - 1) * x) * b],
                }
                out["triggers"].append((t, float(hi)))
                out["bases"].append(b)
                armed = False
                now = [k for k in range(k_lines) if i <= lad["lines"][k]]
            for k in now:
                lad["crossed"][k] = True
                out["crossings"].append((len(out["triggers"]) - 1, k + 1, t))
            due = math.fsum(lad["pieces"][k] for k in now) if now else 0.0
        else:
            due = sched.get(t, 0.0)
        if t == n - 1:
            out["unfilled"] += due
            continue
        target = reason = None
        opening = t == 0 and s0 > 0.0
        crypto = w[0] + w[1]
        if t > 0 and (crypto > 1.0 - fix_floor + 1e-9 or w[0] > mc + 1e-9 or w[1] > mc + 1e-9):
            lam = min([1.0] + [(mc - H) / w[a] for a in range(2) if w[a] > 0.0] + [(1.0 - fix_floor - H) / crypto])
            target, reason, nominal = ("target", (lam * w[0], lam * w[1])), "limit", (lam * w[0], lam * w[1])
            out["blocked"] += due
        elif due > 0.0 or opening:
            piece = a_ = 0.0
            if due > 0.0:
                want = due / value
                rooms = [want, 1.0 - cap_floor - H - (base[0] + base[1])]
                rooms += [(mc - H - base[a]) / share[a] for a in range(2) if share[a] > 0.0]
                a_ = min(rooms)
                if a_ < want and a_ <= 1e-9:
                    a_ = 0.0
                    out["capped"] += due
                else:
                    piece = due if a_ == want else a_ * value
                    out["capped"] += due - piece
            parts = [share[a] * piece for a in range(2)]
            held = [0.0 < parts[a] < minimum for a in range(2)]
            legs = [(first[a] * value if opening else 0.0) + (0.0 if held[a] else parts[a]) for a in range(2)]
            ok = [u > 0.0 and u * costs.rate(u) + costs.gas_usd_per_trade < u for u in legs]
            out["held"] += sum(parts[a] for a in range(2) if held[a])
            out["held_legs"] += sum(held)
            out["sent"] += sum(parts[a] for a in range(2) if ok[a] and not held[a])
            out["kept"] += sum(parts[a] for a in range(2) if not ok[a] and not held[a])
            if any(ok):
                target = ("dollar", tuple(legs[a] if ok[a] else 0.0 for a in range(2)))
                nominal = (base[0] + f * a_, base[1] + (1.0 - f) * a_)
                bought = piece > 0.0 and any(ok[a] and not held[a] for a in range(2))
                reason = ("first+buy" if bought else "first") if opening else "buy"
        if target is not None:
            pending = target
            out["orders"].append(t)
            out["reasons"].append(reason)
            out["targets"].append(nominal)
            out["usd"].append(target[1] if target[0] == "dollar" else (math.nan, math.nan))
    out["crossings"].sort(key=lambda e: (e[0], e[2], e[1]))
    out.update(ret=ret, weights=weights, value=value)
    return out


def same_as_one_pass(res, panel, p, costs, signal=None) -> dict:
    """Every order, reason, target and leg, every return and weight, the events and the amounts against
    :func:`one_pass`, to 1e-12 of the wallet."""
    want = one_pass(panel, signal, p, costs)
    assert res.attrs["orders"].tolist() == want["orders"]
    assert [str(r) for r in res.attrs["reasons"]] == want["reasons"]
    np.testing.assert_allclose(
        res.attrs["order_targets"].reshape(-1, 2), np.reshape(want["targets"], (-1, 2)), rtol=0, atol=1e-12
    )
    np.testing.assert_allclose(res["ret"].to_numpy(), want["ret"], rtol=0, atol=1e-12)
    np.testing.assert_allclose(res[list(pf.WEIGHT_COLUMNS)].to_numpy(), want["weights"], rtol=0, atol=1e-12)
    got, exp = res.attrs["order_usd"].reshape(-1, 2), np.reshape(want["usd"], (-1, 2))
    assert np.array_equal(np.isnan(got), np.isnan(exp))
    wallet = costs.capital_usd * np.cumprod(1.0 + res["ret"].to_numpy())
    bound = 1e-12 * wallet[np.asarray(res.attrs["orders"], dtype=int)][:, None]
    assert (np.abs(np.where(np.isnan(exp), 0.0, got - exp)) <= bound).all()
    b = res.attrs["buys"]
    for key in ("sent", "held", "kept", "capped", "blocked", "unfilled"):
        assert math.fsum(b[key]) == pytest.approx(want[key], rel=1e-9, abs=1e-9), key
    assert int(b["held_BTC"].sum() + b["held_ETH"].sum()) == want["held_legs"]
    if p["kind"] == "dip":
        ev = DB.run_events(res)
        assert ev["triggers"] == want["triggers"] and ev["crossings"] == want["crossings"]
        assert ev["rearms"] == want["rearms"]
        np.testing.assert_allclose([lad["base"] for lad in res.attrs["ladders"]], want["bases"], rtol=1e-12)
    return want


# ------------------------------------------------------------------------------------------------ pinned values


def test_the_pinned_values_are_the_plan_s():
    pinned = DS.READINGS_PINNED
    assert pinned["decision_reading"] == "trim"
    assert pinned["fall_measure"] == "worst"
    assert pinned["ceiling_fixes"] == "always sent"
    assert all(isinstance(v, str) and v for v in pinned.values())
    assert DS.CEILINGS == (0.10, 0.15, 0.20, 0.25)
    assert DS.CASH_FLOORS == {0.10: 0.90, 0.15: 0.85, 0.20: 0.80, 0.25: 0.75}
    assert DS.START_SHARES == {0.10: 0.08, 0.15: 0.13, 0.20: 0.18, 0.25: 0.23}
    assert DS.SPLITS == (0.50, 0.75) and DS.MIN_SWAP_USD == 10.0 and DS.READINGS == ("trim", "stop buying only")
    assert (DS.STEADY_MIN_CASH, DS.STEADY_MAX_COIN, DS.DEPOSIT, DS.SMALL_DEPOSIT) == (0.20, 0.60, 5000.0, 500.0)
    assert DS.HEADROOM == 0.02 and DS.TIE_TOL == 1e-12 and DS.PERCENTILE == 90.0 and DS.BUSY_DAYS == 30
    assert (DS.MC_BLOCK, DS.MC_SIMS, DS.MC_SEED, DS.MC_PERCENTILE) == (20, 1000, 0, 5.0)
    assert DS.BOOM_MIN_WINDOWS == 12
    assert list(DS.POOLS) == ["KRAKEN 1x 5000", "KRAKEN 2x 5000", "KRAKEN 1x 500", "BINANCE 1x 5000"]
    assert DS.POOLS["KRAKEN 1x 500"] == ("KRAKEN", "1x", 500.0) and DS.DECISION_POOL == "KRAKEN 1x 5000"
    assert DS.BUY_COLUMNS == (*DB.BUY_COLUMNS, "held", "part_BTC", "part_ETH", "held_BTC", "held_ETH")
    assert len(DS.NEW_MEASURES) == 13 and DS.SETTINGS == DB.SETTINGS and len(DS.SETTINGS) == 54
    for c in DS.CEILINGS:
        floor = DS.CASH_FLOORS[c]
        assert 1.0 - DS.START_SHARES[c] == floor + H  # c - h leaves cash at exactly L_c + h
        assert DS.starts(c) == ((0.0, 0.5), (0.0, 0.75), (DS.START_SHARES[c], 0.5), (DS.START_SHARES[c], 0.75))
        for s0, f in DS.starts(c):
            pf.check_targets(s0 * f, s0 * (1.0 - f), min_cash=floor, max_coin=0.60, headroom=H)
        with pytest.raises(ValueError):  # one step more crypto than c - h fails the check
            pf.check_targets(DS.START_SHARES[c] + 1e-6, 0.0, min_cash=floor, max_coin=0.60, headroom=H)


def test_parameters_are_refused_with_pinned_messages():
    panel = flat(8)
    sig = DB.dip_signal(panel, 0.5)
    bad = [
        ([1, 2], "params must be a dict"),
        ({k: v for k, v in sp().items() if k != "reading"}, r"missing params \['reading'\]"),
        (sp(reading="trim only"), "reading must be one of"),
        (sp(floor=0.19), "cash_floor"),
        (sp(floor=1.0), "cash_floor"),
        (sp(min_usd=-1.0), "min_usd"),
        (sp(min_usd=math.nan), "min_usd"),
        (sp(s0=0.10, floor=0.90), "check_targets|cash|limit"),
        (sp(kind="hold", setting=None, total=5.0), "takes no total"),
    ]
    for p, match in bad:
        with pytest.raises(ValueError, match=match):
            DS.dip_steady(p, panel, ZERO, sig)
    with pytest.raises(ValueError, match="a dip run needs the signal"):
        DS.dip_steady(sp(), panel, ZERO, None)
    with pytest.raises(ValueError, match="kind must be 'dca' or 'lump'"):
        DS.run_twin("hold", 100.0, (0.0, 0.5), 0.10, DS.TRIM, panel, ZERO, LIM)
    DS.dip_steady(sp(floor=0.20, s0=0.30), panel, ZERO, sig)  # Steady's own floor is allowed


def test_h_s_window_is_365_days_by_close_time():
    """A high exactly 365 days back does not count; one 365 days minus one microsecond back does (BTD section 5)."""
    assert DS.recent_high([0, 365 * DAY_US], [2.0, 1.0]).tolist() == [2.0, 1.0]
    assert DS.recent_high([0, 365 * DAY_US - 1], [2.0, 1.0]).tolist() == [2.0, 2.0]
    assert DS.recent_high([0, 1, 365 * DAY_US], [2.0, 1.5, 1.0]).tolist() == [2.0, 2.0, 1.5]


# ------------------------------------------------------------------------------------------------ the ceiling


@pytest.mark.parametrize("c", DS.CEILINGS)
def test_a_buy_up_to_l_c_plus_h_is_sent_in_full_and_one_ulp_more_is_cut(c):
    """All USDC, flat prices, no costs, a 4096 USD wallet: a piece of exactly the room 1 - L_c - h is sent whole and
    leaves cash exactly at L_c + h; one ulp more of buying is cut to the room."""
    floor = DS.CASH_FLOORS[c]
    room = (1.0 - floor - H) - 0.0
    n = 5
    idx = days(n)
    panel = flat(n, idx)
    sig = hand_signal(idx, [1.0, 0.9, 0.9, 0.9, 0.9], [1.0] * n)
    full = srun(panel, sp(setting=(0.10, 0.10, room, room), floor=floor), zero(4096.0), sig)
    r = rows(full)[0]
    assert (r["close"], r["due"], r["sent"], r["capped"]) == (1, room * 4096.0, room * 4096.0, 0.0)
    assert full.attrs["order_targets"].tolist() == [[0.5 * room, 0.5 * room]]
    assert full.attrs["after_buy"].tolist() == [[2.0, room]] and full["position"].iloc[2] == room
    assert 1.0 - full["position"].iloc[2] == pytest.approx(floor + H, abs=1e-15)
    more = nxt(room, 1.0)
    cut = srun(panel, sp(setting=(0.10, 0.10, more, more), floor=floor), zero(4096.0), sig)
    r = rows(cut)[0]
    assert r["due"] == more * 4096.0 and r["sent"] == room * 4096.0 and r["capped"] > 0.0
    assert r["capped"] == r["due"] - r["sent"]
    assert cut.attrs["order_targets"].tolist() == [[0.5 * room, 0.5 * room]]
    same_run(full, cut)  # the cut buy is the full buy
    DS.check_run(full)
    DS.check_run(cut)


def _step(n: int, floor: float, fix: float, amounts=None, min_usd=10.0) -> DS.CeilingStep:
    o = [[100.0] * n, [100.0] * n]
    return DS.CeilingStep(DB.ScheduledPlan(amounts or {}), (0.0, 0.0), 0.5, LIM, ZERO, o, o, floor, fix, min_usd)


@pytest.mark.parametrize("c", DS.CEILINGS)
def test_in_trim_cash_at_l_c_within_the_tolerance_gives_no_fix_and_one_ulp_below_a_fix_that_blocks_the_buy(c):
    """The fix floor's boundary on the step's own decision (exact weights): crypto exactly 1 - L_c + LIMIT_TOL is no
    breach, so the due buy goes ahead (capped by the ceiling); one ulp more is a fix back to cash L_c + h that replaces
    the buy, whose piece is 'blocked'; the same breach on the last close sends nothing and leaves the piece unfilled."""
    floor = DS.CASH_FLOORS[c]
    edge = 1.0 - floor - 0.0 + pf.LIMIT_TOL
    step = _step(6, floor, floor, {2: [50.0], 3: [50.0], 5: [50.0]})
    assert step._decide(2, (edge, 0.0), 1000.0) is None  # not a fix; the buy is capped to nothing
    assert rows_of(step)[-1]["capped"] == 50.0 and 2 not in step.reason_at
    fix = step._decide(3, (nxt(edge, 1.0), 0.0), 1000.0)
    lam = DB.lambda_fix((nxt(edge, 1.0), 0.0), floor, 0.60)
    assert fix == (lam * nxt(edge, 1.0), 0.0) and step.reason_at[3] == "limit"
    assert 1.0 - fix[0] == pytest.approx(floor + H, abs=1e-15)
    assert rows_of(step)[-1] == {**rows_of(step)[-1], "close": 3, "due": 50.0, "blocked": 50.0, "reason": "limit"}
    assert step._decide(4, (nxt(edge, 1.0), 0.0), 1000.0) == fix  # no piece due: a fix all the same, no buys row
    assert [r["close"] for r in rows_of(step)] == [2, 3]
    assert step._decide(5, (nxt(edge, 1.0), 0.0), 1000.0) is None  # the last close
    assert rows_of(step)[-1] == {**rows_of(step)[-1], "close": 5, "unfilled": 50.0, "blocked": 0.0}
    last = _step(6, floor, floor)
    assert last._decide(5, (0.99, 0.0), 1000.0) is None and last.buys == []


def rows_of(step) -> list[dict]:
    return [dict(zip(DS.BUY_COLUMNS, r, strict=True)) for r in step.buys]


def _rise(n, at, price=200.0, later=None):
    idx = days(n)
    closes = path(n, **{f"r{at}": price}) if later is None else path(n, **{f"r{at}": price, f"r{later[0]}": later[1]})
    return panel_on(idx, closes)


def test_a_fix_replaces_the_buy_due_at_its_close_and_on_the_last_close_nothing_is_sent():
    """A dca twin at ceiling 0.25 from start C (0.23 crypto): both coins double at close 30, a dca close. Trim sells
    back to cash 0.77 at close 30 and the piece due there is blocked; on a 31-close window close 30 is the last close:
    no order, the piece not filled."""
    p = sp("dca", s0=0.23, f=0.5, floor=0.75, total=1200.0)
    res = srun(_rise(60, 30), p, ZERO)
    assert (30, "limit") in orders(res)
    row = next(r for r in rows(res) if r["close"] == 30)
    assert (row["due"], row["blocked"], row["sent"], row["reason"]) == (100.0, 100.0, 0.0, "limit")
    assert res["position"].iloc[31] == pytest.approx(0.23, abs=1e-12)
    # close 0's piece is capped to nothing (start C sits at the buy stop) and close 30's is blocked: parts of 0, so
    # no buy leg and no held share (a part of 0 is neither sent nor held)
    assert [(r["part_BTC"], r["part_ETH"]) for r in rows(res)] == [(0.0, 0.0), (0.0, 0.0)]
    m = DS.run_measures(res, ZERO)
    assert (m["buy_legs"], m["held_legs"]) == (0, 0) and math.isnan(m["held_share"])
    DS.check_run(res)
    check_money(res, _rise(60, 30), ZERO)
    end = srun(_rise(31, 30), p, ZERO)
    assert [t for t, _ in orders(end)] == [0]
    assert rows(end)[-1] == {**rows(end)[-1], "close": 30, "unfilled": 100.0, "blocked": 0.0, "sent": 0.0}
    DS.check_run(end)


def test_stop_buying_only_sells_nothing_until_steady_s_limit_and_holds_crypto_above_c():
    """The same rise read as stop buying only: no sale at close 30, crypto held at about 0.374 above c = 0.25, the
    piece due there capped to nothing (the cap still reads L_c); a later rise to 20x the start passes Steady's 80% and
    is sold back to cash 0.22, Steady's own fix."""
    panel = _rise(60, 30, 200.0, (40, 2000.0))
    trim = srun(panel, sp("dca", s0=0.23, f=0.5, floor=0.75, total=1200.0), ZERO)
    stop = srun(panel, sp("dca", s0=0.23, f=0.5, floor=0.75, total=1200.0, reading=DS.STOP), ZERO)
    assert [t for t, r in orders(trim) if r == "limit"] == [30, 40]
    assert [t for t, r in orders(stop) if r == "limit"] == [40]
    assert stop.attrs["ceiling"] == {"cash_floor": 0.75, "fix_floor": 0.20, "reading": DS.STOP, "min_usd": 10.0}
    x = stop["position"].to_numpy()
    assert (x[30:40] > 0.25 + 1e-9).all() and x[30] == pytest.approx(0.46 / 1.23, abs=1e-12)
    row = next(r for r in rows(stop) if r["close"] == 30)
    assert (row["capped"], row["sent"], row["blocked"]) == (100.0, 0.0, 0.0)
    assert x[41] == pytest.approx(0.78, abs=1e-12)
    # READINGS_PINNED['targets_check'] (a plan conflict for the lead): section 10 says every order's targets pass
    # check_targets with min_cash = L_c, but this fix is section 4 (a)'s Steady fix back to cash 0.22, which cannot;
    # the run judges a fix at its own fix floor (Steady's 0.20 here) and passes check_run
    fix = [k for k, (_, r) in enumerate(orders(stop)) if r == "limit"]
    w = stop.attrs["order_targets"][fix[0]].tolist()
    assert w == pytest.approx([0.39, 0.39], abs=1e-12)
    with pytest.raises(ValueError, match="min_cash = 0.75"):
        pf.check_targets(w[0], w[1], min_cash=0.75, max_coin=0.60, headroom=H)
    pf.check_targets(w[0], w[1], min_cash=0.20, max_coin=0.60, headroom=H)
    for res in (trim, stop):
        DS.check_run(res)
        check_money(res, panel, ZERO)
    m = DS.run_measures(stop, ZERO)
    assert m["days_above_c"] == 30 and m["fixes"] == 1 and m["c_max"] == x.max()


# ------------------------------------------------------------------------------------------------ the minimum per swap


def test_a_coin_leg_of_exactly_10_usd_is_sent_and_one_ulp_less_is_held_back_and_not_carried():
    n = 6
    idx = days(n)
    panel = flat(n, idx)
    once = hand_signal(idx, [1.0, 0.9, 0.9, 0.9, 0.9, 0.9], [1.0] * n)
    sent = srun(panel, sp(setting=(0.10, 0.10, 0.125, 0.125)), zero(160.0), once)
    assert orders(sent) == [(1, "buy")] and sent.attrs["order_usd"].tolist() == [[10.0, 10.0]]
    r = rows(sent)[0]
    assert (r["part_BTC"], r["held_BTC"], r["held"], r["sent"]) == (10.0, False, 0.0, 20.0)
    # one ulp less wallet: each part is nextafter(10, 0); two lines on two closes, each held whole, not carried
    small = nxt(160.0, 0.0)
    twice = hand_signal(idx, [1.0, 0.9, 0.81, 0.81, 0.81, 0.81], [1.0] * n)
    held = srun(panel, sp(setting=(0.10, 0.10, 0.125, 0.25)), zero(small), twice)
    assert orders(held) == []
    assert [(r["close"], r["due"], r["held"], r["part_BTC"], r["held_BTC"], r["held_ETH"]) for r in rows(held)] == [
        (1, nxt(20.0, 0.0), nxt(20.0, 0.0), nxt(10.0, 0.0), True, True),
        (2, nxt(20.0, 0.0), nxt(20.0, 0.0), nxt(10.0, 0.0), True, True),
    ]
    assert (held["ret"] == 0.0).all() and (held["position"] == 0.0).all()  # the USD stays in USDC
    assert DB.run_events(held)["crossings"] == [(0, 1, 1), (0, 2, 2)]
    DS.check_run(held)


def test_two_pieces_at_one_close_add_up_to_one_swap_and_two_one_ulp_short_are_held_whole():
    n = 6
    idx = days(n)
    panel = flat(n, idx)
    gap = hand_signal(idx, [1.0, 0.8, 0.8, 0.8, 0.8, 0.8], [1.0] * n)  # through both lines (0.9, 0.81) at close 1
    one = srun(panel, sp(setting=(0.10, 0.10, 0.0625, 0.125)), zero(160.0), gap)  # two pieces of 10 USD
    assert orders(one) == [(1, "buy")] and one.attrs["order_usd"].tolist() == [[10.0, 10.0]]
    assert [(r["due"], r["lines"], r["sent"]) for r in rows(one)] == [(20.0, 2, 20.0)]
    short = srun(panel, sp(setting=(0.10, 0.10, 0.0625, 0.125)), zero(nxt(160.0, 0.0)), gap)
    assert orders(short) == []
    r = rows(short)[0]
    assert (r["due"], r["lines"], r["held"], r["part_ETH"], r["held_ETH"]) == (
        nxt(20.0, 0.0),
        2,
        nxt(20.0, 0.0),
        nxt(10.0, 0.0),
        True,
    )
    assert DB.run_events(short)["crossings"] == [(0, 1, 1), (0, 2, 1)]  # both pieces counted as used
    DS.check_run(short)


def test_one_coin_s_leg_held_back_while_the_other_s_is_sent():
    n = 6
    idx = days(n)
    sig = hand_signal(idx, [1.0, 0.9, 0.9, 0.9, 0.9, 0.9], [1.0] * n)
    res = srun(flat(n, idx), sp(setting=(0.10, 0.10, 0.125, 0.125), f=0.75), zero(nxt(320.0, 0.0)), sig)
    piece = 0.125 * nxt(320.0, 0.0)
    assert orders(res) == [(1, "buy")] and res.attrs["order_usd"].tolist() == [[0.75 * piece, 0.0]]
    r = rows(res)[0]
    assert (r["part_ETH"], r["held_ETH"], r["held"]) == (nxt(10.0, 0.0), True, nxt(10.0, 0.0))
    assert (r["part_BTC"], r["held_BTC"], r["sent"]) == (0.75 * piece, False, 0.75 * piece)
    assert res.attrs["order_targets"].tolist() == [[0.75 * 0.125, 0.25 * 0.125]]  # nominal: the hold does not move it
    assert res[pf.WEIGHT_COLUMNS[1]].iloc[-1] == 0.0
    DS.check_run(res)


def test_at_close_0_the_first_buy_is_sent_and_the_piece_part_is_judged_alone():
    """Ceiling 0.25, start (0.10, 0.5) on a 1000 USD wallet, a trigger at close 0 with X = M = 0.01: the first buy's
    legs (50 USD each) are sent, the piece's parts (4.5 USD each) held back; the order is 'first'."""
    n = 6
    idx = days(n)
    sig = hand_signal(idx, [0.9] * n, [1.0] * n)
    res = srun(flat(n, idx), sp(setting=(0.10, 0.10, 0.01, 0.01), s0=0.10, floor=0.75), zero(1000.0), sig)
    assert orders(res) == [(0, "first")] and res.attrs["order_usd"].tolist() == [[50.0, 50.0]]
    r = rows(res)[0]
    assert (r["close"], r["due"], r["held"], r["part_BTC"], r["held_BTC"], r["reason"]) == (0, 9.0, 9.0, 4.5, True, "first")
    assert res.attrs["order_targets"].tolist() == [[0.05 + 0.5 * 0.009, 0.05 + 0.5 * 0.009]]
    DS.check_run(res)
    big = srun(flat(n, idx), sp(setting=(0.10, 0.10, 0.10, 0.10), s0=0.10, floor=0.75), zero(1000.0), sig)
    assert orders(big) == [(0, "first+buy")] and big.attrs["order_usd"].tolist() == [[95.0, 95.0]]


def test_a_fix_sale_under_10_usd_is_sent():
    """A 100 USD wallet at ceiling 0.10 from start C (0.08): both coins up 50% at close 3; the fix sells about 1.84
    USD of each coin, under the minimum, and is sent (section 5: fixes are never held back)."""
    n = 6
    panel = panel_on(days(n), path(n, r3=150.0))
    res = srun(panel, sp("hold", s0=0.08, floor=0.90), zero(100.0))
    assert orders(res) == [(0, "first"), (3, "limit")]
    sold = res.attrs["fills"][res.attrs["fills"]["bar"] == 4]
    assert sold["side"].tolist() == ["sell", "sell"] and (sold["usd"] < 10.0).all()
    assert sold["usd"].tolist() == pytest.approx([(0.06 - 0.04 * 1.04) * 100.0] * 2, abs=1e-12)
    DS.check_run(res)


def test_a_first_buy_whose_piece_is_capped_to_nothing_goes_alone():
    n = 6
    idx = days(n)
    sig = hand_signal(idx, [0.9] * n, [1.0] * n)
    res = srun(flat(n, idx), sp(setting=(0.10, 0.10, 0.10, 0.10), s0=0.23, floor=0.75), zero(1000.0), sig)
    assert orders(res) == [(0, "first")]
    r = rows(res)[0]
    assert (r["close"], r["sent"], r["reason"]) == (0, 0.0, "first") and r["capped"] == r["due"] == 0.1 * 1000.0 * 0.77
    later = hand_signal(idx, [1.0, 1.0, 0.9, 0.9, 0.9, 0.9], [1.0] * n)
    res = srun(flat(n, idx), sp(setting=(0.10, 0.10, 0.10, 0.10), s0=0.23, floor=0.75), zero(1000.0), later)
    assert orders(res) == [(0, "first")] and [r["close"] for r in rows(res)] == [2]
    assert rows(res)[0]["capped"] == rows(res)[0]["due"] > 0.0 and rows(res)[0]["reason"] == ""


@pytest.mark.parametrize("min_usd", [0.0, 10.0])
def test_a_cut_leaving_only_round_off_sends_nothing_with_or_without_the_minimum(min_usd):
    """BTD R1's round-off rule at the cash floor: crypto 5e-10 under 1 - L_c - h leaves room for 5e-10 of the wallet,
    at most LIMIT_TOL, so the whole piece is capped and nothing is sent (not a 5e-7 USD buy held back or sent); 2e-9
    of room is a buy of what fits."""
    room = (1.0 - 0.80 - H) - 0.0
    step = _step(6, 0.80, 0.80, {2: [50.0], 3: [50.0]}, min_usd=min_usd)
    assert step._decide(2, (room - 5e-10, 0.0), 1000.0) is None
    assert rows_of(step)[-1] == {**rows_of(step)[-1], "close": 2, "capped": 50.0, "held": 0.0, "sent": 0.0}
    out = step._decide(3, (room - 2e-9, 0.0), 1000.0)
    a = DB._cap((room - 2e-9, 0.0), 0.05, 0.5, 0.80, 0.60)
    assert 0.0 < a <= 2e-9 and rows_of(step)[-1]["capped"] == 50.0 - a * 1000.0
    if min_usd:
        assert out is None and rows_of(step)[-1]["held"] == a * 1000.0
    else:
        assert out.usd == (0.5 * a * 1000.0, 0.5 * a * 1000.0)


def test_a_leg_whose_cost_reaches_its_size_is_kept_and_a_first_buy_alone_with_no_leg_sent_is_no_order():
    """R3 after the minimum: with 12 USD of gas a 10 USD part passes the minimum but is kept in USDC; a start whose
    first-buy legs cannot pay their gas sends nothing at close 0 and records no buys row."""
    n = 6
    idx = days(n)
    gas = replace(Costs.zero(), gas_usd_per_trade=12.0, capital_usd=160.0)
    sig = hand_signal(idx, [1.0, 0.9, 0.9, 0.9, 0.9, 0.9], [1.0] * n)
    res = srun(flat(n, idx), sp(setting=(0.10, 0.10, 0.125, 0.125)), gas, sig)
    assert orders(res) == []
    r = rows(res)[0]
    assert (r["kept"], r["held"], r["sent"], r["reason"]) == (20.0, 0.0, 0.0, "")
    tiny = srun(flat(n, idx), sp("hold", s0=0.10), replace(gas, capital_usd=100.0))
    assert orders(tiny) == [] and rows(tiny) == []


# ------------------------------------------------------------------------------------------------ the ceiling, drawn

SETTINGS = st.sampled_from(DS.SETTINGS)
CEILING = st.sampled_from(DS.CEILINGS)


@given(seed=st.integers(0, 2**32 - 1), c=CEILING, setting=SETTINGS, i=st.integers(0, 3), reading=st.sampled_from(DS.READINGS))
def test_a_buy_never_takes_crypto_past_the_ceiling(seed, c, setting, i, reading):
    """Every buy's nominal targets keep cash at or above L_c + h (to LIMIT_TOL); on paths whose opens equal the
    previous closes, crypto right after every buy fill is at most c - h + 1e-12."""
    panel = no_gap(260, seed)
    s0, f = DS.starts(c)[i]
    res = srun(panel, sp(setting=tuple(setting), s0=s0, f=f, floor=DS.CASH_FLOORS[c], reading=reading), COSTS)
    floor = DS.CASH_FLOORS[c]
    for (t, r), w in zip(orders(res), res.attrs["order_targets"].reshape(-1, 2).tolist(), strict=True):
        if r != "limit":
            assert 1.0 - (w[0] + w[1]) >= floor + H - pf.LIMIT_TOL, t
    after = res.attrs["after_buy"]
    assert (after[:, 1] <= (1.0 - floor - H) + 1e-12).all()
    assert DS.run_measures(res, COSTS)["buys_past_stop"] == 0
    DS.check_run(res)


# ------------------------------------------------------------------------------------------------ no look-ahead

BUSY = {"seed": 2, "n": 500, "vols": (0.09, 0.09), "setting": (0.1, 0.05, 0.1, 1.0), "start": (0.23, 0.75), "c": 0.25}
SMALL = Costs.from_yaml(capital_usd=500.0)


def _busy():
    panel = random_panel(BUSY["n"], BUSY["seed"], BUSY["vols"])
    s0, f = BUSY["start"]
    return panel, sp(setting=BUSY["setting"], s0=s0, f=f, floor=DS.CASH_FLOORS[BUSY["c"]])


def _anchors(res) -> list[int]:
    ev = DB.run_events(res)
    marks = {t for t, _ in ev["triggers"]} | {c for _, _, c in ev["crossings"]} | set(ev["rearms"])
    marks |= {t for t, r in orders(res) if r == "limit"}
    marks |= {int(r["close"]) for r in rows(res) if r["held"] > 0.0}
    return sorted({m + d for m in marks for d in (0, 1) if 1 <= m + d < len(res) - 1})


def _tamper_check(panel, p, cut, seed, costs=SMALL):
    sig = DB.dip_signal(panel, p["f"])
    res = srun(panel, p, costs, sig)
    other_panel = tamper_from(panel, cut, seed)
    other_sig = DB.dip_signal(other_panel, p["f"])
    other = srun(other_panel, p, costs, other_sig)
    for col in res.columns:
        assert np.array_equal(res[col].to_numpy()[:cut], other[col].to_numpy()[:cut]), col
    assert sig.iloc[:cut].equals(other_sig.iloc[:cut])

    def before(r):
        ev = DB.run_events(r)
        at = r.attrs["orders"] < cut
        return (
            [e for e in ev["triggers"] if e[0] < cut],
            [e for e in ev["crossings"] if e[2] < cut],
            [e for e in ev["rearms"] if e < cut],
            [(t, x) for t, x in orders(r) if t < cut],
            r.attrs["order_targets"][at].tobytes(),
            r.attrs["order_usd"][at].tobytes(),
            [tuple(x) for x in r.attrs["buys"].to_numpy().tolist() if x[0] < cut],
            [tuple(x) for x in r.attrs["after_buy"].tolist() if x[0] <= cut],
        )

    assert before(res) == before(other)
    lines = {lad["start"]: lad["lines"] for lad in res.attrs["ladders"] if lad["start"] < cut}
    assert lines == {lad["start"]: lad["lines"] for lad in other.attrs["ladders"] if lad["start"] < cut}


def test_the_busy_run_triggers_crosses_re_arms_caps_fixes_and_holds_back():
    panel, p = _busy()
    res = srun(panel, p, SMALL)
    ev = DB.run_events(res)
    b = res.attrs["buys"]
    assert len(ev["triggers"]) >= 5 and len(ev["rearms"]) >= 4 and len(ev["crossings"]) >= 40
    assert (b["capped"] > 0).any() and (b["held"] > 0).sum() >= 20 and (b["sent"] > 0).sum() >= 10
    assert sum(r == "limit" for _, r in orders(res)) >= 10
    DS.check_run(res)
    check_money(res, panel, SMALL)


def test_no_look_ahead_at_the_anchors_of_the_busy_run():
    """Tamper the future from every trigger, crossing, re-arm, fix and held-back close of the busy run (every third
    one, and the close after each): nothing decided or booked before the cut moves."""
    panel, p = _busy()
    anchors = _anchors(srun(panel, p, SMALL))
    assert len(anchors) >= 60
    for i, cut in enumerate(anchors[::3]):
        _tamper_check(panel, p, cut, 1000 + i)


@given(
    seed=st.integers(0, 2**32 - 1),
    c=CEILING,
    setting=SETTINGS,
    i=st.integers(0, 3),
    reading=st.sampled_from(DS.READINGS),
    data=st.data(),
)
def test_no_look_ahead_with_cuts_at_the_run_s_own_events(seed, c, setting, i, reading, data):
    panel = random_panel(260, seed, (0.07, 0.08))
    s0, f = DS.starts(c)[i]
    p = sp(setting=tuple(setting), s0=s0, f=f, floor=DS.CASH_FLOORS[c], reading=reading)
    anchors = _anchors(srun(panel, p, SMALL))
    cut = data.draw(st.sampled_from(anchors) if anchors and data.draw(st.booleans()) else st.integers(1, 258))
    _tamper_check(panel, p, cut, seed + 7)


@given(seed=st.integers(0, 2**32 - 1), t=st.integers(1, 258), c=CEILING, f=st.sampled_from(DS.SPLITS))
def test_touching_close_t_moves_i_h_and_the_share_at_t_and_nothing_before(seed, t, c, f):
    panel = random_panel(260, seed, (0.05, 0.05))
    sig = DB.dip_signal(panel, f)
    k = 2.0 * sig["H"].iloc[t] / sig["I"].iloc[t]  # I_t is linear in row t's closes: it becomes twice the old high
    other = touch(panel, t, k)
    other_sig = DB.dip_signal(other, f)
    p = sp(setting=(0.10, 0.05, 0.05, 0.25), s0=DS.START_SHARES[c], f=f, floor=DS.CASH_FLOORS[c])
    res, moved = srun(panel, p, COSTS, sig), srun(other, p, COSTS, other_sig)
    assert sig.iloc[:t].equals(other_sig.iloc[:t])
    assert other_sig["I"].iloc[t] == pytest.approx(2.0 * sig["H"].iloc[t], rel=1e-12)
    assert other_sig["H"].iloc[t] == other_sig["I"].iloc[t] != sig["H"].iloc[t]
    for col in res.columns:
        assert np.array_equal(res[col].to_numpy()[:t], moved[col].to_numpy()[:t]), col
    assert res["position"].iloc[t] != moved["position"].iloc[t]


# ------------------------------------------------------------------------------------------------ identities

KIND = st.sampled_from(["dip", "dip", "dca", "lump", "hold"])


def _kind_params(kind, setting, s0, f, total, **kw) -> dict:
    p = sp(kind, setting=tuple(setting), s0=s0, f=f, **kw)
    if kind in ("dca", "lump"):
        p["total"] = total
    return p


@given(
    seed=st.integers(0, 2**32 - 1),
    kind=KIND,
    setting=SETTINGS,
    start=st.sampled_from(DB.STARTS),
    reading=st.sampled_from(DS.READINGS),
    costs=st.sampled_from([ZERO, COSTS, COSTS_2X]),
    total=st.floats(0.0, 4000.0),
)
@example(  # a subnormal lump piece: its parts round to 0, and the order is still 'first+buy', as dipbuy's
    seed=0,
    kind="lump",
    setting=DB.Setting(0.1, 0.05, 0.1, 0.25),
    start=(0.3, 0.5),
    reading=DS.TRIM,
    costs=ZERO,
    total=5e-324,
)
def test_with_no_ceiling_and_no_minimum_both_readings_are_dip_buy_bit_for_bit(seed, kind, setting, start, reading, costs, total):
    panel = random_panel(260, seed, (0.07, 0.08))
    p = _kind_params(kind, setting, *start, total, floor=0.20, reading=reading, min_usd=0.0)
    sig = DB.dip_signal(panel, start[1]) if kind == "dip" else None
    mine, theirs = srun(panel, p, costs, sig), DB.dip_buy(plain(p), panel, costs, sig)
    same_run(mine, theirs)
    assert mine.attrs["buys"][list(DB.BUY_COLUMNS)].to_dict("records") == theirs.attrs["buys"].to_dict("records")
    assert (mine.attrs["buys"]["held"] == 0.0).all()


@given(
    seed=st.integers(0, 2**32 - 1),
    kind=KIND,
    setting=SETTINGS,
    c=CEILING,
    i=st.integers(0, 3),
    costs=st.sampled_from([ZERO, COSTS, COSTS_2X]),
    total=st.floats(0.0, 4000.0),
)
def test_trim_at_l_c_with_no_minimum_is_dip_buy_with_min_cash_l_c_bit_for_bit(seed, kind, setting, c, i, costs, total):
    panel = random_panel(260, seed, (0.07, 0.08))
    s0, f = DS.starts(c)[i]
    floor = DS.CASH_FLOORS[c]
    p = _kind_params(kind, setting, s0, f, total, floor=floor, min_usd=0.0)
    sig = DB.dip_signal(panel, f) if kind == "dip" else None
    mine = srun(panel, p, costs, sig)
    theirs = DB.dip_buy(plain(p, min_cash=floor), panel, costs, sig)
    same_run(mine, theirs)
    assert mine.attrs["buys"][list(DB.BUY_COLUMNS)].to_dict("records") == theirs.attrs["buys"].to_dict("records")


@given(seed=st.integers(0, 2**32 - 1), c=CEILING, i=st.integers(0, 3), reading=st.sampled_from(DS.READINGS))
def test_a_setting_so_deep_nothing_triggers_is_hold_bit_for_bit(seed, c, i, reading):
    panel = random_panel(260, seed, (0.05, 0.05))
    start = DS.starts(c)[i]
    sig = DB.dip_signal(panel, start[1])
    deep = DS.run_dip((0.99, 0.10, 0.10, 0.25), start, c, reading, panel, COSTS, sig, LIM)
    hold = DS.run_hold(start, c, reading, panel, COSTS, LIM)
    assert DB.run_events(deep) == {"triggers": [], "crossings": [], "rearms": []}
    same_run(deep, hold)
    assert hold.attrs["kind"] == "hold" and hold.attrs["setting"] is None and rows(deep) == rows(hold) == []


@given(seed=st.integers(0, 2**32 - 1), setting=SETTINGS, i=st.integers(0, 3))
@example(seed=19, setting=DB.Setting(0.2, 0.1, 0.05, 0.25), i=0)  # quiet: orders at 18, 25, 26, 28, 29 in every run
def test_the_events_never_depend_on_the_ceiling_reading_wallet_or_costs_and_quiet_orders_never_on_costs(seed, setting, i):
    """The triggers, crossings and re-arms come from I alone: equal over every ceiling, reading, cost model and
    wallet size. The orders are equal across costs and wallet sizes (at one ceiling) where no cap, fix, held part or
    kept leg fires in any of the runs (BTD R2.2's reading)."""
    panel = random_panel(260, seed, (0.07, 0.08))
    f = DS.SPLITS[i % 2]
    sig = DB.dip_signal(panel, f)
    hashes = set()
    for c in DS.CEILINGS:
        s0 = 0.0 if i < 2 else DS.START_SHARES[c]
        for reading in DS.READINGS:
            hashes.add(DS.events_hash(DS.run_dip(setting, (s0, f), c, reading, panel, COSTS, sig, LIM)))
        if c == DS.CEILINGS[seed % 4]:
            for costs in (ZERO, COSTS_2X, SMALL, HEAVY):
                hashes.add(DS.events_hash(DS.run_dip(setting, (s0, f), c, DS.STOP, panel, costs, sig, LIM)))
    assert len(hashes) == 1
    runs = [DS.run_dip(setting, (0.0, f), 0.25, DS.TRIM, panel, m, sig, LIM) for m in (ZERO, COSTS, COSTS_2X, SMALL)]
    quiet = all(
        not any((r.attrs["buys"][k] > 0).any() for k in ("capped", "blocked", "held", "kept"))
        and "limit" not in [str(x) for x in r.attrs["reasons"]]
        for r in runs
    )
    if quiet:
        assert all(orders(r) == orders(runs[0]) for r in runs)
    if (seed, tuple(setting), i) == (19, (0.2, 0.1, 0.05, 0.25), 0):  # the @example (hypothesis also draws seed 19)
        assert quiet and [t for t, _ in orders(runs[0])] == [18, 25, 26, 28, 29]


def test_the_grid_s_calls_are_dip_steady_with_the_ceiling_s_floor_and_the_10_usd_minimum():
    """run_dip, run_twin and run_hold pass L_c from CASH_FLOORS and the minimum of 10 USD; a twin of a dip run is given
    the dip run's ordered total (section 6), which it orders in its pieces."""
    panel = random_panel(400, 9, (0.07, 0.08))
    start, c = DS.starts(0.15)[2], 0.15
    sig = DB.dip_signal(panel, start[1])
    dip = DS.run_dip(DB.Setting(0.1, 0.05, 0.05, 0.5), start, c, DS.TRIM, panel, COSTS, sig, LIM)
    p = sp(setting=(0.1, 0.05, 0.05, 0.5), s0=start[0], f=start[1], floor=0.85)
    same_run(dip, srun(panel, p, COSTS, sig))
    assert dip.attrs["ceiling"] == {"cash_floor": 0.85, "fix_floor": 0.85, "reading": DS.TRIM, "min_usd": 10.0}
    total = DS.run_measures(dip, COSTS, sig)["ordered_usd"]
    assert total > 0.0
    for kind in ("dca", "lump"):
        twin = DS.run_twin(kind, total, start, c, DS.TRIM, panel, COSTS, LIM)
        same_run(twin, srun(panel, sp(kind, s0=start[0], f=start[1], floor=0.85, total=total), COSTS))
        assert math.fsum(twin.attrs["buys"]["due"]) == pytest.approx(total, rel=1e-12)
        assert twin.attrs["total"] == total and twin.attrs["kind"] == kind
    hold = DS.run_hold(start, c, DS.STOP, panel, COSTS, LIM, min_usd=0.0)
    same_run(hold, srun(panel, sp("hold", s0=start[0], f=start[1], floor=0.85, reading=DS.STOP, min_usd=0.0), COSTS))
    assert hold.attrs["ceiling"]["fix_floor"] == 0.20


# ------------------------------------------------------------------------------------------------ the one-pass engine

MODELS = st.sampled_from([ZERO, COSTS, COSTS_2X, HEAVY])


@given(
    seed=st.integers(0, 2**32 - 1),
    n=st.integers(120, 400),
    vols=st.sampled_from([(0.03, 0.04), (0.07, 0.08), (0.09, 0.09)]),
    kind=KIND,
    setting=SETTINGS,
    c=CEILING,
    i=st.integers(0, 3),
    reading=st.sampled_from(DS.READINGS),
    model=MODELS,
    wallet=st.sampled_from([5000.0, 500.0]),
    min_usd=st.sampled_from([10.0, 10.0, 0.0]),
    total=st.floats(0.0, 4000.0),
)
@example(  # the busy run: every kind of event, the minimum and the fixes
    seed=2,
    n=500,
    vols=(0.09, 0.09),
    kind="dip",
    setting=DB.Setting(0.1, 0.05, 0.1, 1.0),
    c=0.25,
    i=3,
    reading=DS.TRIM,
    model=COSTS,
    wallet=500.0,
    min_usd=10.0,
    total=0.0,
)
@example(  # the same, read as stop buying only
    seed=2,
    n=500,
    vols=(0.09, 0.09),
    kind="dip",
    setting=DB.Setting(0.1, 0.05, 0.1, 1.0),
    c=0.25,
    i=3,
    reading=DS.STOP,
    model=COSTS,
    wallet=500.0,
    min_usd=10.0,
    total=0.0,
)
def test_every_run_equals_an_independent_one_pass_engine_and_its_book(
    seed, n, vols, kind, setting, c, i, reading, model, wallet, min_usd, total
):
    panel = random_panel(n, seed, vols)
    costs = replace(model, capital_usd=wallet)
    s0, f = DS.starts(c)[i]
    p = _kind_params(kind, setting, s0, f, total, floor=DS.CASH_FLOORS[c], reading=reading, min_usd=min_usd)
    sig = DB.dip_signal(panel, f) if kind == "dip" else None
    res = srun(panel, p, costs, sig)
    same_as_one_pass(res, panel, p, costs, sig)
    check_money(res, panel, costs)
    DS.check_run(res)
    DB.check_values(res)


# ------------------------------------------------------------------------------------------------ the checks fire


def _broken(res, **change) -> pd.DataFrame:
    out = res.copy()
    out.attrs = {**res.attrs, **change}
    return out


def test_check_run_fires_on_a_broken_result():
    panel, p = _busy()
    res = srun(panel, p, SMALL)
    DS.check_run(res)
    targets = res.attrs["order_targets"].copy()
    first_buy = next(k for k, (_, r) in enumerate(orders(res)) if r == "buy")
    targets[first_buy] = (0.5, 0.0)
    with pytest.raises(DS.ConsistencyError, match="fails check_targets"):
        DS.check_run(_broken(res, order_targets=targets))
    reasons = np.array([str(r) for r in res.attrs["reasons"]], dtype=object)
    reasons[[k for k, r in enumerate(reasons) if r == "limit"][0]] = "buy"
    targets = res.attrs["order_targets"].copy()
    with pytest.raises(DS.ConsistencyError, match="a breach of the fix floor and a fix do not go together"):
        DS.check_run(_broken(res, reasons=reasons, order_targets=targets * 0.0))
    b = res.attrs["buys"].copy()
    k = int(b.index[b["sent"] > 0][0])
    b.loc[k, "sent"] += 1e-3
    with pytest.raises(DS.ConsistencyError, match="do not add up to its due"):
        DS.check_run(_broken(res, buys=b))
    b = res.attrs["buys"].copy()
    k = int(b.index[b["held"] > 0][0])
    b.loc[k, "held_BTC"] = not b.loc[k, "held_BTC"]
    with pytest.raises(DS.ConsistencyError, match="is held"):
        DS.check_run(_broken(res, buys=b))
    usd = res.attrs["order_usd"].copy()
    usd[first_buy, 0] += 1e-9
    with pytest.raises(DS.ConsistencyError, match="is not its first-buy part and sent part"):
        DS.check_run(_broken(res, order_usd=usd))
    # stop buying only: a buy's targets are judged at L_c (0.75), not at the fix floor (Steady's 0.20). (0.30, 0)
    # passes Steady's limits and fails L_c
    stop = srun(panel, {**p, "reading": DS.STOP}, SMALL)
    assert stop.attrs["ceiling"]["fix_floor"] == 0.20
    DS.check_run(stop)
    targets = stop.attrs["order_targets"].copy()
    targets[next(k for k, (_, r) in enumerate(orders(stop)) if r == "buy")] = (0.30, 0.0)
    pf.check_targets(0.30, 0.0, min_cash=0.20, max_coin=0.60, headroom=H)
    with pytest.raises(DS.ConsistencyError, match=r"fails check_targets: .*min_cash = 0\.75"):
        DS.check_run(_broken(stop, order_targets=targets))


def test_the_step_s_book_and_targets_checks_raise(monkeypatch):
    panel, p = _busy()
    original = DS._CeilingBook.advance

    def off(self, order):
        out = original(self, order)
        if self.t == 3:
            self.w = [self.w[0] * (1.0 + 1e-15), self.w[1]]
        return out

    monkeypatch.setattr(DS._CeilingBook, "advance", off)
    with pytest.raises(DS.ConsistencyError, match="are not the step's book|is not the step's book"):
        srun(panel, p, SMALL)
    monkeypatch.setattr(DS._CeilingBook, "advance", original)
    monkeypatch.setattr(DS, "_cap", lambda w, amount, f, min_cash, max_coin: amount)  # the cap switched off
    for reading in DS.READINGS:  # a buy is judged at L_c (0.75) in both readings, never at stop buying only's 0.20
        with pytest.raises(DS.ConsistencyError, match=r"the order's targets fail check_targets: .*min_cash = 0\.75"):
            srun(panel, {**p, "reading": reading}, SMALL)


def test_the_book_records_no_share_for_a_dollar_order_of_nothing():
    o = [[100.0, 100.0, 100.0], [100.0, 100.0, 100.0]]
    book = DS._CeilingBook(o, o, ZERO)
    book.advance(DL.Dollars(usd=(0.0, 0.0), targets=(0.0, 0.0)))
    assert book.after_buy == [] and book.w == [0.0, 0.0]
    book.advance(DL.Dollars(usd=(100.0, 0.0), targets=(0.02, 0.0)))
    assert book.after_buy == [(2, 0.02)]


# ------------------------------------------------------------------------------------------------ behind a brake


def test_a_dip_run_behind_a_brake_is_not_asked_while_stopped():
    n = 120
    c = [100.0] * 5 + [100.0 - 4.0 * k for k in range(1, 11)] + [60.0] * 105
    panel = panel_on(days(n), c)
    brake = P.parse_brake("A", 0.10, "wait30", "counts")
    p = sp(setting=(0.05, 0.05, 0.05, 0.25), s0=0.23, f=0.5, floor=0.75)
    res = srun(panel, p, COSTS, brake=brake, brake_signal=P.index_signal(panel, 0.5))
    stop, back = res.attrs["stops"].tolist(), res.attrs["buybacks"].tolist()
    assert len(stop) == 1 and len(back) == 1
    asked = set(res.attrs["asked"].tolist())
    assert not any(stop[0] < t < back[0] for t in asked)
    assert all(t in asked for t, r in orders(res) if r == "buy")
    DB.check_values(res)
    check_money(res, panel, COSTS)


# ------------------------------------------------------------------------------------------------ the measures


def _measured():
    """A 1000 USD wallet at ceiling 0.20 (trim), start (0.10, 0.5), no costs. Close 2: a piece of 90 USD capped to
    80 (crypto 0.18) fills at an open 30% up (crypto 210 / 1030 right after it, past the stop); close 3 fixes it (0.2039
    > 0.20); close 7 a rise to 160 fixes again; close 10 a fall to 100 and a piece; close 14 a fall to 90 and close
    15's piece capped to a few USD, held back."""
    n = 50
    idx = days(n)
    closes = [100.0] * 3 + [130.0] * 4 + [160.0] * 3 + [100.0] * 4 + [90.0] * 36
    opens = [closes[0], *closes[:-1]]
    opens[3] = 130.0
    panel = pf.make_panel({a: bars_on(idx, closes, opens) for a in pf.ASSETS}, snapshot_id="hand")
    i = [1.0, 1.0] + [0.9] * 8 + [0.85] * 5 + [0.80] * 35
    sig = hand_signal(idx, i, [1.0] * n)
    p = sp(setting=(0.10, 0.05, 0.1, 1.0), s0=0.10, f=0.5, floor=0.80)
    return panel, sig, p, srun(panel, p, zero(1000.0), sig)


def test_the_measures_by_hand():
    panel, sig, p, res = _measured()
    m = DS.run_measures(res, zero(1000.0), sig)
    assert [t for t, _ in orders(res)] == [0, 2, 3, 7, 10]
    assert [r for _, r in orders(res)] == ["first", "buy", "limit", "limit", "buy"]
    b = rows(res)
    assert [r["close"] for r in b] == [2, 10, 15]
    assert b[2]["held_BTC"] and b[2]["held_ETH"] and 0.0 < b[2]["part_BTC"] < 10.0
    assert m["delta_sent"] == math.fsum([b[0]["sent"], b[1]["sent"], b[2]["sent"]]) / 900.0
    assert b[0]["sent"] == pytest.approx(80.0, abs=1e-12)
    assert m["held_usd"] == b[2]["held"] and (m["held_legs"], m["buy_legs"]) == (2, 6)
    assert m["held_share"] == 2 / 6
    x = res["position"].to_numpy()
    assert m["c_max"] == x.max() and m["days_above_c"] == 2 and (x > 0.20 + pf.LIMIT_TOL).sum() == 2
    assert m["fixes"] == 2 and m["busiest_fixes_30d"] == 2 and m["busiest_orders_30d"] == 4
    fills = res.attrs["fills"]
    sold = fills[fills["bar"].isin([4, 8]) & (fills["side"] == "sell")]["usd"]
    assert m["fix_sold_usd"] == math.fsum(sold) and sold.tolist()[:2] == pytest.approx([12.3, 12.3], abs=1e-12)
    assert m["buys_past_stop"] == 1
    assert m["crypto_after_buy_max"] == pytest.approx(210.0 / 1030.0, abs=1e-15)
    assert res.attrs["after_buy"][:, 0].tolist() == [1.0, 3.0, 11.0]
    for key in ("F", "orders", "sent_usd", "delta", "usdc_left"):  # dipbuy's measures are kept
        assert key in m
    assert m["orders"] == 2
    DS.check_run(res)


@pytest.mark.parametrize("reading", DS.READINGS)
def test_a_buy_fill_between_c_minus_h_and_c_is_past_the_stop_and_not_above_c(reading):
    """Ceiling 0.20, start (0.10, 0.5), 1000 USD, no costs: close 2's piece of 90 USD is capped to 80 (nominal crypto
    0.18), and both coins open 10% up at row 3, so crypto right after the fill is (110 + 80) / 1010 = 0.188: past the
    buy stop (c - h = 0.18) and below c, so no fix and no close above c. The stop is judged from the cash floor in
    both readings (in stop buying only the fix floor is Steady's 0.20)."""
    res, sig = _gap_up(110.0, zero(1000.0), reading)
    assert orders(res) == [(0, "first"), (2, "buy")]
    assert rows(res)[0]["sent"] == pytest.approx(80.0, abs=1e-12)
    assert res.attrs["after_buy"][1, 0] == 3.0
    assert res.attrs["after_buy"][1, 1] == pytest.approx(190.0 / 1010.0, abs=1e-15)
    m = DS.run_measures(res, zero(1000.0), sig)
    assert m["buys_past_stop"] == 1 and m["days_above_c"] == 0 and m["fixes"] == 0
    x = res["position"].to_numpy()
    assert ((x[3:] > 0.18 + 1e-9) & (x[3:] < 0.20)).all() and m["c_max"] == x.max()
    DS.check_run(res)


def _gap_up(up: float, costs: Costs, reading=DS.TRIM):
    """The path of the test above with row 3 opening (and closing) at ``up``."""
    n = 8
    idx = days(n)
    closes = [100.0] * 3 + [up] * 5
    panel = pf.make_panel({a: bars_on(idx, closes, closes) for a in pf.ASSETS}, snapshot_id="hand")
    sig = hand_signal(idx, [1.0, 1.0] + [0.9] * 6, [1.0] * n)
    p = sp(setting=(0.10, 0.05, 0.1, 0.1), s0=0.10, f=0.5, floor=0.80, reading=reading)
    return srun(panel, p, costs, sig), sig


GAS_1 = replace(Costs.zero(), gas_usd_per_trade=1.0, capital_usd=1000.0)


@pytest.mark.parametrize(("up", "past"), [(110.0, 1), (102.3, 1), (102.0, 0)])
def test_the_share_right_after_a_buy_is_over_the_wallet_after_its_costs(up, past):
    """The path above with 1 USD of gas a leg. Right after a buy's swaps the wallet is its value at the open less the
    legs' costs, so the share is the coins over coins plus USDC, by hand from the fill log: each coin's units so far
    times the open, and 1000 USD less every leg's USD so far. At 102.3 the costs decide: the share is 0.18021, past
    the stop (c - h = 0.18), while the coins over the value at the open before the costs give 0.17985."""
    res, sig = _gap_up(up, GAS_1)
    fills = res.attrs["fills"]
    assert (fills["side"] == "buy").all() and sorted(set(fills["bar"].tolist())) == [1, 3]
    after = res.attrs["after_buy"].tolist()
    assert [row for row, _ in after] == [1.0, 3.0]
    for row, share in after:
        b = int(row)
        upto = fills[fills["bar"].to_numpy() <= b]
        coins = 0.0
        for a in pf.ASSETS:  # each coin's units so far at its price at row b's open
            here = fills[(fills["bar"].to_numpy() == b) & (fills["asset"].to_numpy() == a)]
            coins += float(upto[upto["asset"] == a]["units"].sum()) * float(here["price"].iloc[0])
        usdc = 1000.0 - math.fsum(upto["usd"].tolist())
        paid = math.fsum(fills[fills["bar"].to_numpy() == b]["cost"].tolist())
        assert paid == 2.0
        assert share == pytest.approx(coins / (coins + usdc), abs=1e-15)
        if b == 3 and up == 102.3:
            assert coins / (coins + usdc) > 0.18 + 1e-4 and coins / (coins + usdc + paid) < 0.18 - 1e-4
    m = DS.run_measures(res, GAS_1, sig)
    assert m["buys_past_stop"] == past and m["fixes"] == 0
    DS.check_run(res)


def test_a_run_with_no_buy_leg_has_no_held_share_and_no_share_after_a_buy():
    res = srun(flat(10), sp("hold", s0=0.0), ZERO)
    m = DS.run_measures(res, ZERO)
    assert math.isnan(m["held_share"]) and math.isnan(m["crypto_after_buy_max"])
    assert (m["buy_legs"], m["held_legs"], m["fixes"], m["busiest_orders_30d"], m["buys_past_stop"]) == (0, 0, 0, 0, 0)


def test_buy_legs_count_only_parts_above_0():
    """A dca twin at ceiling 0.10 from start B (0, 0.75), 1200 USD in 12 pieces, a 500 USD wallet at the measured
    costs: 5 pieces are capped to nothing (parts of 0, no buy leg), 2 are sent and the rest held back. With f = 0.75
    a piece above 0 has two parts above 0, so the buy legs are twice the pieces left after the caps."""
    res = srun(random_panel(730, 4), sp("dca", s0=0.0, f=0.75, floor=0.90, total=1200.0), SMALL)
    b = res.attrs["buys"]
    piece = (b["sent"] + b["held"] + b["kept"]).to_numpy()  # each piece after the caps
    parts = b[["part_BTC", "part_ETH"]].to_numpy()
    assert int((piece == 0.0).sum()) == 5 and (parts[piece == 0.0] == 0.0).all()
    assert int((b["sent"].to_numpy() > 0.0).sum()) == 2
    m = DS.run_measures(res, SMALL)
    assert m["buy_legs"] == 2 * int((piece > 0.0).sum()) == 14
    assert m["held_legs"] == int(b["held_BTC"].sum()) + int(b["held_ETH"].sum()) == 12
    assert m["held_share"] == 12 / 14


def test_a_fix_s_buy_leg_is_not_counted_in_the_usd_sold():
    """A hold from (0.23, 0.5) at ceiling 0.25 with no costs: 5.75 units of each coin at 100. Both coins close at 150
    on close 3 (crypto 1725 / 5575, above c), so the fix targets 0.115 of each; BTC opens at 90 on row 4 and ETH at
    150, so the wallet is 3850 + 517.5 + 862.5 = 5230 and each target 601.45: the fix buys 83.95 USD of BTC and sells
    261.05 USD of ETH. Only the sale is USD sold."""
    n = 8
    idx = days(n)
    btc = bars_on(idx, [100.0] * 3 + [150.0] + [90.0] * 4, [100.0] * 4 + [90.0] * 4)
    eth = bars_on(idx, [100.0] * 3 + [150.0] * 5, [100.0] * 4 + [150.0] * 4)
    panel = pf.make_panel({"BTC": btc, "ETH": eth}, snapshot_id="hand")
    res = srun(panel, sp("hold", s0=0.23, f=0.5, floor=0.75), ZERO)
    assert orders(res) == [(0, "first"), (3, "limit")]
    assert res.attrs["order_targets"][1].tolist() == pytest.approx([0.115, 0.115], abs=1e-12)
    fix = res.attrs["fills"][res.attrs["fills"]["bar"] == 4]
    assert fix[["asset", "side"]].values.tolist() == [["BTC", "buy"], ["ETH", "sell"]]
    assert fix["usd"].tolist() == pytest.approx([83.95, 261.05], abs=1e-9)
    m = DS.run_measures(res, ZERO)
    assert m["fixes"] == 1 and m["fix_sold_usd"] == float(fix["usd"].iloc[1])
    DS.check_run(res)


def test_the_busiest_30_days_leave_out_a_first_only_order_and_count_a_first_plus_buy():
    """A lump twin of 1000 USD at ceiling 0.25 on a doubling at close 10 (a fix there). From 8% crypto the first buy
    and a piece are one order at close 0 ('first+buy'), counted: 2 orders in 30 days. From 23% the piece is capped to
    nothing and close 0's order is the first buy alone ('first'), left out: 1."""
    panel = _rise(40, 10)
    both = srun(panel, sp("lump", s0=0.08, f=0.5, floor=0.75, total=1000.0), ZERO)
    assert orders(both) == [(0, "first+buy"), (10, "limit")]
    assert DS.run_measures(both, ZERO)["busiest_orders_30d"] == 2
    alone = srun(panel, sp("lump", s0=0.23, f=0.5, floor=0.75, total=1000.0), ZERO)
    assert orders(alone) == [(0, "first"), (10, "limit")]
    assert DS.run_measures(alone, ZERO)["busiest_orders_30d"] == 1


def test_the_busiest_30_days_count_both_ends_of_the_span():
    span = 30 * DAY_US
    assert DS.busiest([]) == 0
    assert DS.busiest([0, span - 1]) == 2
    assert DS.busiest([0, span]) == 1
    assert DS.busiest([0, 1, span, span + 1, span + 2]) == 3
    assert DS.busiest([0, 7 * DAY_US], days=7) == 1 and DS.busiest([0, 7 * DAY_US - 1], days=7) == 2


def test_the_monte_carlo_fall_against_an_independent_call():
    rng = np.random.default_rng(3)
    ret = np.concatenate([[0.0], rng.normal(0.0, 0.03, 400)])
    dd = montecarlo.block_bootstrap_drawdowns(ret[1:], mean_block=20, n_sims=1000, seed=0)
    assert DS.mc_fall(ret) == -float(np.percentile(dd, 5.0))
    other = ret.copy()
    other[0] = 0.5  # row 0 is never read
    assert DS.mc_fall(other) == DS.mc_fall(ret) > 0.0


# ------------------------------------------------------------------------------------------------ the rules

SA = (0.10, 0.05, 0.05, 0.25)
SB = (0.20, 0.10, 0.10, 0.50)
TWO = ((0.0, 0.5), (0.0, 0.75))


def table(ceilings=DS.CEILINGS, settings=(SA, SB), starts=TWO, windows=range(4), F=0.1, delta=0.5, kind="dip"):
    out = []
    for c in ceilings:
        for s in settings:
            for s0, f in starts:
                for w in windows:
                    out.append(
                        {
                            "ceiling": c,
                            **dict(zip(("Y", "Z", "X", "M"), s, strict=True)),
                            "s0": s0,
                            "f": f,
                            "window": w,
                            "status": DS.OK,
                            "F": F,
                            "orders": 1.0,
                            "delta_sent": delta,
                            "run_id": f"{kind}-{c}-{s}-{s0}-{f}-{w}",
                            "kind": kind,
                            "year": 2017 + w // 12,
                            "busiest_orders_30d": 2.0,
                            "buy_legs": 2,
                            "held_legs": 0,
                            "held_usd": 0.0,
                        }
                    )
    return pd.DataFrame(out)


def put(frame, col, value, **where) -> pd.DataFrame:
    out = frame.copy()
    mask = np.ones(len(out), dtype=bool)
    for k, v in where.items():
        mask &= out[k].to_numpy() == v
    assert mask.any()
    out.loc[mask, col] = value
    return out


def at(s) -> dict:
    return dict(zip(("Y", "Z", "X", "M"), s, strict=True))


def test_fit_35_percent_fits_and_one_ulp_more_fails_and_the_three_outcomes():
    t = table(ceilings=(0.10,))
    assert DS.fit_outcome(put(t, "F", 0.35, window=2), 0.35) == DS.FITS
    assert DS.fit_outcome(put(t, "F", nxt(0.35, 1.0), window=2), 0.35) == DS.FAILS
    failed = put(t, "status", "failed", window=1)
    assert DS.fit_outcome(failed, 0.35) == DS.MISSING
    assert DS.fit_outcome(put(failed, "F", 0.36, window=3), 0.35) == DS.FAILS
    assert DS.fit_outcome(put(t, "F", 0.99, window=1, status="ok").pipe(put, "status", "failed", window=1), 0.35) == DS.MISSING
    assert DS.fit_outcome(t.iloc[:0], 0.35) == DS.MISSING
    assert DS.combine([DS.FITS, DS.FITS]) == DS.FITS
    assert DS.combine([DS.FITS, DS.MISSING]) == DS.MISSING
    assert DS.combine([DS.MISSING, DS.FAILS]) == DS.FAILS and DS.combine([]) == DS.MISSING


def _pools(**frames):
    base = {name: table() for name in DS.POOLS}
    base.update(frames)
    return base


def test_one_setting_at_one_start_in_one_check_pool_failing_fails_the_ceiling():
    rigged = put(table(), "F", nxt(0.35, 1.0), ceiling=0.20, Y=0.20, s0=0.0, f=0.75, window=3)
    out = DS.d1(_pools(**{"KRAKEN 2x 5000": rigged}), 0.35, DS.DECISION_POOL)
    assert out["ceilings"][0.20] == {
        "outcome": DS.FAILS,
        "pools": {name: DS.FAILS if name == "KRAKEN 2x 5000" else DS.FITS for name in DS.POOLS},
    }
    assert out["range"] == [0.10, 0.15] and out["top"] == 0.15 and out["cut"] == {"ceiling": 0.20, "outcome": DS.FAILS}
    assert out["cut_by_missing"] is None


def test_the_chain_stops_at_the_first_failing_or_missing_ceiling():
    fails = put(table(), "F", 0.5, ceiling=0.15, window=0)
    out = DS.d1({"P": fails}, 0.35, "P")
    assert out["ceilings"][0.20]["outcome"] == DS.FITS and out["range"] == [0.10] and out["top"] == 0.10
    missing = put(table(), "status", "failed", ceiling=0.15, window=0)
    out = DS.d1({"P": missing}, 0.35, "P")
    assert out["range"] == [0.10] and out["cut_by_missing"] == 0.15
    assert DS.steady_range({0.10: DS.FITS, 0.15: DS.FITS}) == {"range": [0.10, 0.15], "top": 0.15, "cut": None, "cut_by_missing": None}
    none = DS.d1({"P": put(table(), "F", 0.4, ceiling=0.10, window=1)}, 0.35, "P")
    assert none["top"] == DS.NO_STEADY and none["default"] == DS.NO_STEADY and none["range"] == []


def test_active_and_usable_at_their_boundaries():
    def one(n, active, failed=0):
        t = table(ceilings=(0.10,), settings=(SA,), starts=((0.0, 0.5),), windows=range(n))
        t["orders"] = [1.0 if w < active else 0.0 for w in range(n)]
        for w in range(active, active + failed):
            t = put(t, "status", "failed", window=w)
        return DS.usability(t, n)["label"]

    assert one(49, 25) == DS.USABLE and one(49, 24) == DS.NOT_USABLE
    assert one(41, 21) == DS.USABLE and one(41, 20) == DS.NOT_USABLE
    assert one(48, 24) == DS.USABLE and one(48, 23) == DS.NOT_USABLE
    assert one(49, 24, failed=1) == DS.MISSING and one(49, 23, failed=1) == DS.NOT_USABLE
    t = table(ceilings=(0.10,), settings=(SA,), windows=range(4))
    t = put(t, "orders", 0.0, f=0.75, window=0).pipe(put, "orders", 0.0, f=0.75, window=1).pipe(put, "orders", 0.0, f=0.75, window=2)
    u = DS.usability(t, 4)
    assert u["label"] == DS.NOT_USABLE and u["starts"] == [
        {"s0": 0.0, "f": 0.5, "active": 4, "failed": 0},
        {"s0": 0.0, "f": 0.75, "active": 1, "failed": 0},
    ]


def test_the_default_by_the_median_delta_sent_with_ties_at_1e_12():
    t = table(ceilings=(0.10,), windows=range(4))
    t = put(t, "delta_sent", 0.1, **at(SA), window=0).pipe(put, "delta_sent", 0.3, **at(SA), window=1)
    t = t.pipe(put, "delta_sent", 0.2, **at(SA), window=2).pipe(put, "delta_sent", 0.4, **at(SA), window=3)
    d = DS.default_setting(t)
    med = {(r["Y"], r["Z"], r["X"], r["M"]): r["delta_sent_med"] for r in d["settings"]}
    assert med[SA] == 0.25 and med[SB] == 0.5 and d["default"] == SB  # the median of an even count by hand
    tie = 1e-12
    ulp = nxt(tie, 1.0) - tie
    for other, picked in ((0.0, SB), (-ulp, SA)):
        u = put(t, "delta_sent", tie, **at(SA)).pipe(put, "delta_sent", other, **at(SB))
        assert DS.default_setting(u)["default"] == picked
    s = [(0.10, 0.05, 0.05, 0.25), (0.20, 0.05, 0.05, 0.25), (0.10, 0.10, 0.05, 0.25), (0.10, 0.05, 0.10, 0.25), (0.10, 0.05, 0.05, 0.50)]
    for pair, picked in (((s[0], s[1]), s[1]), ((s[0], s[2]), s[2]), ((s[0], s[3]), s[3]), ((s[0], s[4]), s[0])):
        d = DS.default_setting(table(ceilings=(0.10,), settings=pair))
        assert d["default"] == picked and sorted(d["candidates"]) == sorted(pair)
    # the keys' order: each tied pair differs in two keys in opposite directions, so Y comes before Z, Z before X
    # and X before M; the first of each pair is picked, whichever comes first in the table, by D1 too
    for first, second in (
        ((0.20, 0.05, 0.05, 0.25), (0.10, 0.20, 0.05, 0.25)),
        ((0.10, 0.10, 0.05, 0.25), (0.10, 0.05, 0.25, 0.25)),
        ((0.10, 0.05, 0.25, 1.00), (0.10, 0.05, 0.10, 0.25)),
    ):
        for pair in ((first, second), (second, first)):
            assert DS.default_setting(table(ceilings=(0.10,), settings=pair))["default"] == first
            out = DS.d1({"P": table(settings=pair)}, 0.35, "P")
            assert out["top"] == 0.25 and out["default"] == first


def test_no_default_and_a_missing_default():
    t = table(ceilings=(0.10,))
    t["orders"] = 0.0
    assert DS.default_setting(t)["default"] == DS.NO_DEFAULT
    out = DS.d1({"P": table(ceilings=(0.10,)).assign(orders=0.0)}, 0.35, "P")
    assert out["top"] == 0.10 and out["default"] == DS.NO_DEFAULT
    m = put(table(ceilings=(0.10,)), "status", "failed", **at(SA))
    d = DS.default_setting(m)
    assert d["default"] == DS.MISSING
    assert next(r for r in d["settings"] if r["Y"] == 0.10)["delta_sent_med"] is None


def test_c_star_is_the_lowest_fit_pool_s_top_and_the_labels_in_their_order():
    pools = _pools(**{"BINANCE 1x 5000": put(table(), "F", 0.4, ceiling=0.20, window=1)})
    head = DS.d1(pools, 0.35, DS.DECISION_POOL)
    assert head["top"] == 0.15 and head["default"] == SB
    alone = {name: DS.d1({name: frame}, 0.35, name) for name, frame in pools.items()}
    alone["boom"] = DS.d1({"boom": pools[DS.DECISION_POOL]}, 0.35, "boom")
    out = DS.d2(head, alone)
    moved = ["KRAKEN 1x 5000: 0.25", "KRAKEN 2x 5000: 0.25", "KRAKEN 1x 500: 0.25", "boom: 0.25"]
    assert out["ceiling"] == 0.15 and out["default"] == SB
    assert out["ceiling_label"] == f"NOT ROBUST ({', '.join(moved)})"
    assert out["binding"] == ["BINANCE 1x 5000"]
    assert out["pools"] == {**dict.fromkeys(DS.POOLS, 0.25), "BINANCE 1x 5000": 0.15, "boom": 0.25}
    # a boom pool with the headline's top too is not binding: binding names the fit pools only
    boom_too = {**alone, "boom": DS.d1({"boom": pools["BINANCE 1x 5000"]}, 0.35, "boom")}
    out = DS.d2(head, boom_too)
    assert out["pools"]["boom"] == 0.15 == out["ceiling"] and out["binding"] == ["BINANCE 1x 5000"]
    # NOT ROBUST lists the moved pools, then the MISSING ones
    alone["KRAKEN 1x 500"] = None
    assert DS.d2(head, alone)["ceiling_label"].startswith("NOT ROBUST (KRAKEN 1x 5000: 0.25, KRAKEN 2x 5000: 0.25, boom: 0.25, KRAKEN 1x 500: MISSING")
    # all at one top: the default label compares (top, default); MISSING before ROBUST
    flat_pools = {name: table() for name in DS.POOLS}
    head = DS.d1(flat_pools, 0.35, DS.DECISION_POOL)
    alone = {name: DS.d1({name: frame}, 0.35, name) for name, frame in flat_pools.items()}
    alone["boom"] = DS.d1({"boom": None}, 0.35, "boom")
    out = DS.d2(head, alone)
    assert out["ceiling_label"] == out["default_label"] == "MISSING (boom: MISSING)"
    alone["boom"] = alone[DS.DECISION_POOL]
    assert DS.d2(head, alone)["ceiling_label"] == DS.ROBUST
    other = put(table(), "delta_sent", 0.9, **at(SA))
    alone["KRAKEN 1x 500"] = DS.d1({"x": other}, 0.35, "x")
    out = DS.d2(head, alone)
    assert out["ceiling_label"] == DS.ROBUST
    assert out["default_label"] == f"NOT ROBUST (KRAKEN 1x 500: {(0.25, SA)})"
    cut = DS.d1({"x": put(table(), "status", "failed", ceiling=0.25, window=0)}, 0.35, "x")
    alone["KRAKEN 1x 500"] = cut
    out = DS.d2(DS.d1({"x": put(table(), "status", "failed", ceiling=0.25, window=0)}, 0.35, "x"), alone)
    assert out["ceiling"] == 0.20
    assert out["ceiling_label"].startswith("NOT ROBUST (KRAKEN 1x 5000: 0.25")
    assert out["ceiling_label"].endswith("KRAKEN 1x 500: cut by MISSING at 0.25, cut by MISSING at 0.25)")
    mdef = dict(alone[DS.DECISION_POOL], default=DS.MISSING)
    out = DS.d2(DS.d1(flat_pools, 0.35, DS.DECISION_POOL), {"KRAKEN 1x 5000": mdef})
    assert (out["ceiling_label"], out["default_label"]) == (DS.ROBUST, "MISSING (KRAKEN 1x 5000: MISSING)")
    nothing = DS.d1({"x": put(table(), "F", 0.4, ceiling=0.10, window=1)}, 0.35, "x")
    out = DS.d2(nothing, {"x": nothing})
    assert out["ceiling"] == DS.NO_STEADY and out["ceiling_label"] == DS.ROBUST and out["default"] == DS.NO_STEADY


def test_d1_refuses_a_decision_pool_it_does_not_hold_and_a_pool_without_a_run_per_window():
    with pytest.raises(ValueError, match="the decision pool"):
        DS.d1({"P": table()}, 0.35, "Q")
    with pytest.raises(ValueError, match="does not hold one run per window"):
        DS.d1({"P": table().iloc[1:]}, 0.35, "P")
    with pytest.raises(ValueError, match="budget"):
        DS.d1({"P": table()}, 0.0, "P")
    assert DS.d1({"P": table(), "boom": None}, 0.35, "P")["top"] == DS.MISSING


def test_the_boom_pool_s_kept_windows_and_its_12_window_minimum():
    returns = {2017: 13.0, 2018: -0.7, 2019: 0.9, 2020: 3.0, 2021: 0.6, 2022: -0.6}
    t = table(ceilings=(0.10,), settings=(SA,), starts=((0.0, 0.5),), windows=range(49))
    out = DS.boom_pool(t, returns)
    assert out["years"] == [2017] and out["kept"] == list(range(12, 49)) and len(out["kept"]) == 37
    assert sorted(set(out["frame"]["window"])) == list(range(12, 49))
    with_2020 = DS.boom_pool(t, {**returns, 2017: 0.1})
    assert with_2020["years"] == [2020] and with_2020["kept"] == [*range(0, 13), 48]  # 24-month windows: k = 13..47 overlap 2020
    edge = DS.boom_pool(table(ceilings=(0.10,), settings=(SA,), starts=((0.0, 0.5),), windows=range(24)), returns)
    assert edge["kept"] == list(range(12, 24)) and edge["frame"] is not None
    short = DS.boom_pool(table(ceilings=(0.10,), settings=(SA,), starts=((0.0, 0.5),), windows=range(23)), returns)
    assert len(short["kept"]) == 11 and short["frame"] is None


def test_the_run_with_the_largest_w_and_its_tie_order():
    a = put(table(), "F", 0.3, ceiling=0.15, **at(SB), s0=0.0, f=0.75, window=2)
    b = put(table(), "F", 0.3, ceiling=0.15, **at(SA), s0=0.0, f=0.75, window=3)
    b = put(b, "F", 0.3, ceiling=0.15, **at(SA), s0=0.0, f=0.75, window=1)
    w = DS.worst_run({"first": a, "second": b}, 0.15)
    assert (w["pool"], w["setting"], w["f"], w["window"], w["W"]) == ("first", SB, 0.75, 2, 0.3)
    w = DS.worst_run({"second": b, "first": a}, 0.15)
    assert (w["pool"], w["setting"], w["window"]) == ("second", SA, 1)
    c = put(b, "F", 0.3, ceiling=0.15, **at(SA), s0=0.0, f=0.5, window=3)
    assert DS.worst_run({"second": c}, 0.15)["f"] == 0.5
    failed = put(table(), "status", "failed", ceiling=0.15)
    assert DS.worst_run({"x": put(failed, "F", 0.9, ceiling=0.15)}, 0.15) is None
    # start B (0, 0.75) before start C (0.13, 0.5): (s0, f) ascending, s0 before f
    bc = table(starts=((0.0, 0.75), (0.13, 0.5)))
    for s0, f in ((0.13, 0.5), (0.0, 0.75)):
        bc = put(bc, "F", 0.3, ceiling=0.15, **at(SA), s0=s0, f=f, window=2)
    w = DS.worst_run({"P": bc}, 0.15)
    assert (w["s0"], w["f"], w["window"]) == (0.0, 0.75, 2)


def test_the_monte_carlo_runs_and_the_ceiling_table():
    pools = _pools(**{"KRAKEN 2x 5000": put(table(), "F", 0.4, ceiling=0.25, **at(SA), s0=0.0, f=0.5, window=1)})
    pools[DS.DECISION_POOL] = put(pools[DS.DECISION_POOL], "F", 0.2, ceiling=0.20, **at(SB), s0=0.0, f=0.5, window=0)
    head = DS.d1(pools, 0.35, DS.DECISION_POOL)
    assert head["top"] == 0.20 and head["default"] == SB
    runs = DS.mc_runs(pools, head)
    defaults = DS._of(pools[DS.DECISION_POOL], ceiling=0.20, **at(SB))["run_id"].tolist()
    assert runs[: len(defaults)] == defaults and len(runs) == len(defaults) + 3  # 0.20's worst is one of the default's
    assert runs[-1] == "dip-0.25-" + str(SA) + "-0.0-0.5-1"
    worst = [DS.worst_run(pools, c)["run_id"] for c in DS.CEILINGS]
    assert worst[2] in defaults and DS.mc_runs(pools, {"top": DS.NO_STEADY, "default": DS.NO_STEADY}) == worst
    mc = dict.fromkeys(runs, 0.25)
    out = DS.ceiling_table(pools, 0.35, head["default"], mc)
    assert [r["ceiling"] for r in out] == list(DS.CEILINGS)
    assert [r["outcome"] for r in out] == [DS.FITS, DS.FITS, DS.FITS, DS.FAILS]
    top = out[3]
    assert top["worst"]["pool"] == "KRAKEN 2x 5000" and top["worst"]["margin"] == 0.35 - 0.4 and top["worst"]["mc"] == 0.25
    assert (top["settings_fit"], top["settings_usable"]) == (1, 2) and out[0]["settings_fit"] == 2
    assert out[2]["busiest_at_default"] == [
        {"s0": 0.0, "f": 0.5, "median": 2.0, "largest": 2.0},
        {"s0": 0.0, "f": 0.75, "median": 2.0, "largest": 2.0},
    ]
    assert out[1]["busiest_largest"] == 2.0 and not any(r["fits_above_a_failure"] for r in out)
    plain_out = DS.ceiling_table(pools, 0.35, DS.NO_DEFAULT)
    assert plain_out[0]["busiest_at_default"] is None and "mc" not in plain_out[0]["worst"]
    hole = {"P": put(table(), "F", 0.4, ceiling=0.15, window=0)}
    flags = [r["fits_above_a_failure"] for r in DS.ceiling_table(hole, 0.35, DS.NO_DEFAULT)]
    assert flags == [False, False, True, True]
    gap = DS.ceiling_table({"P": put(table(), "status", "failed", ceiling=0.15, window=0)}, 0.35, DS.NO_DEFAULT)
    assert [r["outcome"] for r in gap] == [DS.FITS, DS.MISSING, DS.FITS, DS.FITS]
    assert not any(r["fits_above_a_failure"] for r in gap)  # a MISSING ceiling below is not a failure
    empty = {"P": put(table(), "status", "failed", ceiling=0.10)}
    assert DS.ceiling_table(empty, 0.35, DS.NO_DEFAULT)[0]["worst"] is None


def _d3_frame():
    dips = table(ceilings=(0.20,), windows=range(4))
    dips["F"] = [0.1, 0.2, 0.3, 0.4] * (len(dips) // 4)
    for col in ("G", "T_dca", "T_lump", "T_hold", "delta", "usdc_left", "knife_worst", "fees_pct_per_year"):
        dips[col] = 0.01
    for col in ("fixes", "fix_sold_usd", "busiest_fixes_30d", "days_above_c", "c_max"):
        dips[col] = 1.0
    dips["year"] = [2017, 2017, 2018, 2018] * (len(dips) // 4)
    dips = put(dips, "held_legs", 1, window=3)
    dips = put(dips, "held_usd", 4.5, window=3)
    twins = [table(ceilings=(0.20,), windows=range(4), kind=k).assign(F=0.05) for k in ("dca", "lump")]
    hold = table(ceilings=(0.20,), settings=(SA,), windows=range(4), kind="hold").assign(F=0.5)
    return pd.concat([dips, *twins, hold], ignore_index=True)


def test_d3_at_the_default_by_hand():
    frame = _d3_frame()
    head = {"top": 0.20, "default": SB}
    small = table(ceilings=(0.20,), windows=range(4)).pipe(put, "held_legs", 2, **at(SB))
    mc = {r: 0.1 + 0.01 * k for k, r in enumerate(frame["run_id"])}
    out = DS.d3(frame, small, head, 0.35, mc)
    assert out["status"] == DS.OK and out["ceiling"] == 0.20 and out["setting"] == at(SB) and out["budget"] == 0.35
    first = out["per_start"][0]
    assert (first["s0"], first["f"]) == (0.0, 0.5)
    assert first["falls"]["dip"] == {"W": 0.4, "Q": float(np.percentile([0.1, 0.2, 0.3, 0.4], 90.0)), "margin": 0.35 - 0.4}
    assert first["falls"]["dca"]["W"] == 0.05 and first["falls"]["hold"]["W"] == 0.5
    ids = DS._of(frame[frame["kind"] == "dip"], **at(SB), s0=0.0, f=0.5)["run_id"].tolist()
    assert first["mc"] == {"median": float(np.median([mc[r] for r in ids])), "largest": max(mc[r] for r in ids)}
    assert first["held"]["dip"] == {"held_legs": 1, "buy_legs": 8, "held_share": 1 / 8, "held_usd": 4.5}
    assert first["held"]["dip_500"]["held_legs"] == 8 and first["held"]["dca"]["held_share"] == 0.0
    assert first["measures"]["c_max"] == {"median": 1.0, "largest": 1.0}
    assert sorted(first["by_year"]) == [2017, 2018] and first["G"]["n"] == 4
    failed = put(frame, "status", "failed", kind="dca", window=0)
    out = DS.d3(failed, None, head, 0.35, {})
    assert out["per_start"][0]["falls"]["dca"] == {"W": DS.MISSING, "Q": DS.MISSING, "margin": DS.MISSING}
    assert out["per_start"][0]["mc"] == DS.MISSING and "dip_500" not in out["per_start"][0]["held"]
    assert DS.d3(frame, None, {"top": 0.20, "default": DS.NO_DEFAULT}, 0.35, {}) == {"status": DS.NO_DEFAULT}
    none = frame.assign(buy_legs=0)
    assert DS.d3(none, None, head, 0.35, mc)["per_start"][0]["held"]["dip"]["held_share"] is None
    nan = frame.assign(c_max=math.nan)
    assert DS.d3(nan, None, head, 0.35, mc)["per_start"][0]["measures"]["c_max"] == {"median": None, "largest": None}
