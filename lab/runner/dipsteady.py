"""buy-the-dip-steady: buy-the-dip with a crypto ceiling and the app's 10 USD minimum per swap.

**SCOUTING only** (tests, demos and scouting; never in reports): like :mod:`lab.runner.dipbuy`, it drives
:mod:`lab.runner.dollars`, the reference rebalancer's engine with dollar orders, not NautilusTrader (AGENTS.md hard
rule 3). ``research/buy-the-dip-steady/PLAN.md`` is the contract; section numbers below are that file's, and "BTD" is
``research/buy-the-dip/PLAN.md``. It imports ``dipbuy.py``, ``dollars.py``, ``protect.py`` and ``portfolio.py`` and
edits none of them (finished studies hash them), as ``downvol.py`` holds its measure next to ``volsteady.py``.

The rule (sections 4 and 5)
---------------------------
BTD section 5 with amendment R3, unchanged (the index I, the 365-day high H, the trigger, the lines, the pieces, the
base, re-arming, one order per close, the last close's decision never filled, every buy a dollar order that never
sells), through ``dipbuy.LadderPlan`` and ``dipbuy.ScheduledPlan``, with two changes:

- **The ceiling c,** held as a cash floor L_c written as a literal (:data:`CASH_FLOORS`). A buy is cut by
  ``dipbuy._cap`` with min_cash = L_c (crypto at most c - h after it, on close t's weights). The **fix floor** is L_c
  in the trim reading (a close where cash < L_c beyond ``LIMIT_TOL`` is sold back to L_c + h by ``dipbuy.lambda_fix``,
  replacing that close's buy, whose pieces are "blocked") and Steady's own min cash in the stop-buying-only reading.
- **The 10 USD minimum per swap** (:data:`MIN_SWAP_USD`): each coin's piece part at a close, ``f_a * piece`` after the
  caps (every piece due at that close added up), is held back when it is above 0 and below the minimum. A held part
  stays in USDC (the buys table's ``held``) and its pieces count as used. At close 0 the first buy's part is always
  sent and the piece part is judged alone. Then R3's rule (``dollars.sends``) applies to the whole leg. A fix is a
  target order and is never held back.

The executor
------------
:class:`CeilingStep` is ``dipbuy.BuyStep`` with the cash floor, the fix floor and the minimum: its shadow book, its
``see_value`` and ``bought_back`` are BuyStep's; ``decide`` checks a buy's nominal targets against the cash floor and a
fix's against the fix floor. :func:`dip_steady` runs one run (a dip run or a twin) through ``dollars.run_overlay``.
With the cash floor at Steady's min cash and the minimum at 0 it equals ``dipbuy.dip_buy`` bit for bit (tests).
:func:`run_dip`, :func:`run_twin` and :func:`run_hold` are a run script's calls by ceiling.

Measures (section 8) and rules (section 9)
------------------------------------------
:func:`run_measures` (``dipbuy.run_measures`` plus the new measures, :data:`NEW_MEASURES`), :func:`check_run` (section
10's new checks), and the rules on a runs table: :func:`d1` (the Steady range and the default), :func:`d2` (the
labels), :func:`boom_pool`, :func:`mc_fall`, :func:`mc_runs`, :func:`d3` (the description at the default) and
:func:`ceiling_table` (the description per ceiling). The readings settled where the plan leaves room are
:data:`READINGS_PINNED`.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping

import numpy as np
import pandas as pd

from lab.runner import dipbuy, dollars
from lab.runner import protect as _protect
from lab.runner.dipbuy import (
    HEADROOM,
    SETTINGS,
    LadderPlan,
    ScheduledPlan,
    Setting,
    _cap,
    _scheduled,
    _signal_arrays,
    dip_signal,
    events_hash,
    lambda_fix,
    recent_high,
    window_signal,
)
from lab.runner.dollars import Dollars
from lab.runner.holdmix import ConsistencyError
from lab.runner.portfolio import ASSETS, LIMIT_TOL, WEIGHT_COLUMNS, _breach_test, _prepare, check_targets
from lab.runner.portfolio import validate_panel as _validate_panel
from lab.runner.reference import Costs, _real
from lab.validation import montecarlo

__all__ = [
    "CASH_FLOORS",
    "CEILINGS",
    "MIN_SWAP_USD",
    "POOLS",
    "READINGS",
    "READINGS_PINNED",
    "SETTINGS",
    "CeilingStep",
    "ConsistencyError",
    "Setting",
    "boom_pool",
    "ceiling_table",
    "check_run",
    "d1",
    "d2",
    "d3",
    "dip_signal",
    "dip_steady",
    "events_hash",
    "mc_fall",
    "mc_runs",
    "recent_high",
    "run_dip",
    "run_hold",
    "run_measures",
    "run_twin",
    "starts",
    "window_signal",
]

# ------------------------------------------------------------------------------------------------ pinned values

CEILINGS = (0.10, 0.15, 0.20, 0.25)  # section 7
CASH_FLOORS = {0.10: 0.90, 0.15: 0.85, 0.20: 0.80, 0.25: 0.75}  # L_c written as literals, never 1 - c (section 4)
START_SHARES = {0.10: 0.08, 0.15: 0.13, 0.20: 0.18, 0.25: 0.23}  # c - h written as literals (section 4)
SPLITS = (0.50, 0.75)  # f
MIN_SWAP_USD = 10.0  # the app's minimum per swap (owner, 2026-12-09; section 5)
STEADY_MIN_CASH = dipbuy.STEADY_MIN_CASH  # 0.20: the run refuses other values (stop rule 8)
STEADY_MAX_COIN = dipbuy.STEADY_MAX_COIN  # 0.60
DEPOSIT = dipbuy.DEPOSIT  # 5,000 USD
SMALL_DEPOSIT = 500.0
TRIM = "trim"
STOP = "stop buying only"
READINGS = (TRIM, STOP)
KINDS = dipbuy.KINDS
BUY_REASONS = dipbuy.BUY_REASONS
TIE_TOL = 1e-12  # D1.6
PERCENTILE = 90.0  # Q, the bad case
BUSY_DAYS = 30
MC_BLOCK = 20  # D3's Monte Carlo fall: lab/search/report.py's settings
MC_SIMS = 1000
MC_SEED = 0
MC_PERCENTILE = 5.0
BOOM_MIN_WINDOWS = _protect.BOOM_MIN_WINDOWS  # 12

# The fit pools (section 9), in the order that breaks ties for the largest W: (source, cost, wallet)
POOLS = {
    "KRAKEN 1x 5000": ("KRAKEN", "1x", DEPOSIT),
    "KRAKEN 2x 5000": ("KRAKEN", "2x", DEPOSIT),
    "KRAKEN 1x 500": ("KRAKEN", "1x", SMALL_DEPOSIT),
    "BINANCE 1x 5000": ("BINANCE", "1x", DEPOSIT),
}
DECISION_POOL = "KRAKEN 1x 5000"
BOOM = "boom"

# Outcome words
OK = dipbuy.OK
MISSING = dipbuy.MISSING
FITS = "FITS"
FAILS = "FAILS"
USABLE = "USABLE"
NOT_USABLE = "NOT USABLE"
NO_DEFAULT = dipbuy.NO_DEFAULT
NO_STEADY = "NO STEADY DIP TOOL"
ROBUST = dipbuy.ROBUST
NOT_ROBUST = dipbuy.NOT_ROBUST

READINGS_PINNED = {
    # amendment O1 (section 12): stop rule 9 compares these three with the O1 item word for word
    "decision_reading": "trim",
    "fall_measure": "worst",
    "ceiling_fixes": "always sent",
    # readings this build settles where the plan leaves room, each with its reason
    "cash_floor": "The ceiling is passed as the cash floor L_c from CASH_FLOORS (0.90, 0.85, 0.80, 0.75), never "
    "computed as 1 - c, so every boundary is a cash test (section 4)",
    "fix_floor": "Trim: the fix floor is L_c, judged by portfolio._breach_test(L_c, max_coin) (cash < L_c or a coin > "
    "max_coin, beyond LIMIT_TOL) and sold back by dipbuy.lambda_fix(w, L_c, max_coin). Stop buying only: the fix floor "
    "is Steady's min cash as read, so its fix is BTD's; the caps use L_c in both readings (section 4 (a))",
    "targets_check": "A buy's nominal targets pass check_targets with min_cash = L_c in both readings, a fix's with "
    "the fix floor (L_c in trim, Steady's min cash as read in stop buying only). Sections 5 and 10 say L_c for every "
    "order, but section 4 (a) (O1 is its last change) makes stop buying only's fix Steady's, back to 22% cash, and "
    "such targets cannot pass check_targets with min_cash = L_c: read word for word, every stop-buying-only run with a "
    "fix would stop the run (stop rule 5). In trim, the reading that decides, the two floors are one, so no decision "
    "moves. A plan conflict for the lead's dated amendment before run 0",
    "minimum": "Each coin's piece part is f_a * piece, the piece after the caps (every piece due at the close added "
    "up). A part p with 0 < p < min_usd is held back (exactly min_usd is sent; a part of 0 is neither); the leg is the "
    "first-buy part (close 0) plus the part not held, and R3's dollars.sends then judges the whole leg",
    "reason": "'buy' when a leg is sent at t > 0; at close 0 with a first buy, 'first+buy' when the piece is above 0 "
    "and a sent leg holds its part (not held back), else 'first'; no order when no leg is sent. With min_usd = 0 no "
    "part is held, so this is dipbuy's reason, also for a piece whose parts round to 0 (a subnormal piece)",
    "nominal_targets": "The weights at close t plus (f, 1 - f) * a, a the capped amount before the minimum (BTD R3.2): "
    "a held part does not move them, and they stay inside the cap",
    "buys_columns": "dipbuy.BUY_COLUMNS plus 'held' (USD of the held parts), 'part_BTC' and 'part_ETH' (each coin's "
    "piece part after caps, 0 where none was judged) and 'held_BTC', 'held_ETH'. The result's attrs['held'] stays "
    "protect's (buy-backs held by a tool's wait), another thing",
    "ordered": "due = sent + held + kept + capped + blocked + unfilled at each row; 'ordered (before caps)' is the due "
    "at closes 0 .. n-2 (dipbuy.run_measures' ordered_usd)",
    "active": "A dip run is active when it sent at least one ladder buy leg: an order with reason 'buy' or "
    "'first+buy' (dipbuy.run_measures' orders >= 1); a held or kept piece alone is not active",
    "delta_sent": "delta_sent = math.fsum(buys 'sent') / B_0, B_0 = (1 - s0) * D",
    "days_above": "Days above c: closes 0 .. n-1 with w_BTC + w_ETH > 1 - L_c + LIMIT_TOL (the fix's cash test, "
    "_breach_test(L_c, None)), in both readings; c_max is the largest 'position'",
    "fix_usd": "Fixes are the orders with reason 'limit'; their USD sold is the 'usd' of their fill rows' sell legs (a "
    "fix leg can be a buy when a coin fell overnight below its fix target; it is not counted)",
    "busiest": "The busiest 30 days count order closes (every order but a 'first'-only one, which stands for the start "
    "wallet) and, apart, fix closes, in [t, t + 30 days); the most over any t is reached with t at an order close",
    "held_share": "held_legs / buy_legs: buy_legs are the coin parts above 0 judged by the minimum (closes 0 .. n-2), "
    "held_legs those held back; NaN when no leg was judged",
    "past_stop": "A buy fill past the buy stop: a dollar fill (the first buy included) whose crypto share right after "
    "the swaps, at the open, is above 1 - L_c - h + LIMIT_TOL (the cap's own test, at the open); the share comes from "
    "the step's book, the engine's arithmetic operation for operation",
    "fit": "A ceiling's fit over the pools given: FAILS if a completed dip run has F > b; else MISSING if a run failed or "
    "the ceiling has no run; else FITS (section 9, D1.2). The ceilings are those in the table, in ascending order",
    "usable": "Per start, active windows a and failed runs m against the pool's n windows: NOT USABLE if some start has "
    "2 (a + m) < n; else MISSING if some start has 2 a < n; else USABLE (D1.4)",
    "default": "Among c*'s USABLE settings on the decision pool, the largest median delta_sent (numpy.median over the "
    "setting's runs at c*); every one with best - median <= 1e-12 ties; then the larger Y, Z, X and the smaller M. A "
    "setting whose usability is MISSING makes the default MISSING (unreachable inside the range, D1.4)",
    "d2": "A pool alone is MISSING when it is None or its top is MISSING; moved when its top (or (top, default)) differs "
    "from the headline's, NO STEADY DIP TOOL and NO DEFAULT being values; else MISSING when its own range was cut by "
    "MISSING. NOT ROBUST (the moved pools with their values, then the MISSING ones) before MISSING (the pools, and the "
    "headline's 'cut by MISSING at c') before ROBUST",
    "boom": "The boom pool: the decision pool's windows without those overlapping protect.boom_removals(Kraken's "
    "yearly returns)[0]'s years (protect.windows_without); fewer than 12 kept windows is MISSING",
    "mc": "mc_fall = 0.0 - numpy.percentile(block_bootstrap_drawdowns(ret[1:], mean_block=20, n_sims=1000, seed=0), "
    "5): the fall exceeded in 1 draw in 20",
    "worst_tie": "The largest W's run: the first with F equal to the largest, in the fit pools' order (POOLS), then (Y, "
    "Z, X, M) ascending (section 7's order), (s0, f) ascending (start A to D) and the window ascending",
    "ceiling_default": "'At the default' in the per-ceiling table is theta* run at each ceiling on the decision pool "
    "(theta* is chosen at c* only; its setting exists at every ceiling); None without a default",
    "fits_count": "A setting fits at c when every one of its runs at c in every fit pool completed with F <= b",
    "d3_numbers": "D3 per start: W, Q and the margin b - W per kind (MISSING when a run of it failed); the Monte "
    "Carlo fall's median and largest over the windows (MISSING when a run has none); every other measure's median and "
    "largest over the windows; the held legs, buy legs and held USD summed",
}

NEW_MEASURES = (
    "delta_sent",
    "held_usd",
    "held_legs",
    "buy_legs",
    "held_share",
    "c_max",
    "days_above_c",
    "fixes",
    "fix_sold_usd",
    "busiest_orders_30d",
    "busiest_fixes_30d",
    "buys_past_stop",
    "crypto_after_buy_max",
)
BUY_COLUMNS = (*dipbuy.BUY_COLUMNS, "held", "part_BTC", "part_ETH", "held_BTC", "held_ETH")


def starts(c: float) -> tuple[tuple[float, float], ...]:
    """The four start wallets at ceiling c (section 4): A = (0, 0.50), B = (0, 0.75), C = (c - h, 0.50), D = (c - h,
    0.75), c - h the literal of :data:`START_SHARES`."""
    s = START_SHARES[c]
    return tuple((s0, f) for s0 in (0.0, s) for f in SPLITS)


# ------------------------------------------------------------------------------------------------ the book and the step


class _CeilingBook(dollars.Wallet):
    """The step's shadow book (``dipbuy._Book``'s ``dollars.Wallet``), which also keeps the crypto share right after
    each dollar fill's swaps (READINGS_PINNED['past_stop']): ``after_buy`` holds (fill row, share)."""

    def __init__(self, o, c, costs):
        super().__init__(o, c, costs)
        self.after_buy: list[tuple[int, float]] = []

    def _dollars(self, order, t, g, drift):
        w, value = list(self.w), self.value
        out = super()._dollars(order, t, g, drift)
        if out is not None:  # the engine's swap arithmetic, operation for operation (dollars.Wallet._dollars)
            drifted = [w[a] * (1.0 + g[a]) / drift for a in range(2)]
            v_open = value * drift
            q = [drifted[a] * v_open for a in range(2)]
            paid = 0.0
            for a in range(2):
                if order.usd[a] > 0.0:
                    cost = dollars.leg_cost(order.usd[a], self.costs)
                    paid += cost
                    q[a] += order.usd[a] - cost
            self.after_buy.append((t, (q[0] + q[1]) / (v_open - paid)))
        return out


class CeilingStep(dipbuy.BuyStep):
    """``dipbuy.BuyStep`` with the cash floor (caps), the fix floor and the per-leg minimum (module docstring)."""

    def __init__(self, plan, start, f, limits, costs, o, c, cash_floor: float, fix_floor: float, min_usd: float):
        super().__init__(plan, start, f, {"min_cash": fix_floor, "max_coin": limits["max_coin"]}, costs, o, c)
        self.book = _CeilingBook(o, c, costs)
        self.cash_floor, self.fix_floor, self.min_usd = cash_floor, fix_floor, min_usd

    def decide(self, t: int, w: tuple[float, ...]) -> tuple[float, float] | Dollars | None:
        self._sync(t)
        if list(w) != self.book.w:
            raise ConsistencyError(
                f"close {t}: the engine's weights {tuple(w)} are not the step's book {tuple(self.book.w)}"
            )
        self.asked.append(t)
        out = self._decide(t, w, self.book.value)
        self.sent[t] = out
        if out is not None:
            fix = not isinstance(out, Dollars)
            targets = out if fix else out.targets
            floor = self.fix_floor if fix else self.cash_floor
            try:
                check_targets(targets[0], targets[1], min_cash=floor, max_coin=self.max_coin, headroom=HEADROOM)
            except ValueError as exc:  # section 10: every order's nominal targets pass check_targets
                raise ConsistencyError(f"close {t}: the order's targets fail check_targets: {exc}") from exc
            self.in_wait_at[t] = False
        return out

    def _record(self, t: int, ladder: int, lines: int, due: float, reason: str, **parts) -> None:
        row = dict.fromkeys(("sent", "capped", "blocked", "unfilled", "kept", "held", "part_BTC", "part_ETH"), 0.0)
        row.update(held_BTC=False, held_ETH=False)
        row.update(parts)
        self.buys.append(
            (t, ladder, lines, due, row["sent"], row["capped"], row["blocked"], row["unfilled"], reason, row["kept"])
            + (row["held"], row["part_BTC"], row["part_ETH"], row["held_BTC"], row["held_ETH"])
        )

    def _decide(self, t: int, w: tuple[float, ...], v: float) -> tuple[float, float] | Dollars | None:
        first = t == 0 and self.first
        base = self.targets if t == 0 else (w[0], w[1])
        due, ladder, crossed = self.plan.due(t, base, v)
        if t == self.last:
            if due > 0.0:
                self._record(t, ladder, len(crossed), due, "", unfilled=due)
            return None
        if t > 0 and self.breached(w):
            lam = lambda_fix(w, self.fix_floor, self.max_coin)
            self.reason_at[t] = "limit"
            if due > 0.0:
                self._record(t, ladder, len(crossed), due, "limit", blocked=due)
            return (lam * w[0], lam * w[1])
        a = piece = 0.0
        if due > 0.0:
            want = due / v
            a = _cap(base, want, self.f, self.cash_floor, self.max_coin)
            if a < want and a <= LIMIT_TOL:
                a = 0.0
                if not first:
                    self._record(t, ladder, len(crossed), due, "", capped=due)
                    return None
            else:
                piece = due if a == want else a * v
        elif not first:
            return None
        share = (self.f, 1.0 - self.f)
        firsts = (self.targets[0] * v, self.targets[1] * v) if first else (0.0, 0.0)
        parts = [share[k] * piece for k in range(2)]
        held = [0.0 < parts[k] < self.min_usd for k in range(2)]
        legs = [firsts[k] + (0.0 if held[k] else parts[k]) for k in range(2)]
        send = [dollars.sends(u, self.costs) for u in legs]
        usd = (legs[0] if send[0] else 0.0, legs[1] if send[1] else 0.0)
        bought = piece > 0.0 and any(send[k] and not held[k] for k in range(2))
        if not (send[0] or send[1]):
            reason = ""
        elif first:
            reason = "first+buy" if bought else "first"
        else:
            reason = "buy"
        if piece > 0.0:
            self._record(
                t,
                ladder,
                len(crossed),
                due,
                reason,
                sent=math.fsum(parts[k] for k in range(2) if send[k] and not held[k]),
                capped=due - piece,
                kept=math.fsum(parts[k] for k in range(2) if not send[k] and not held[k]),
                held=math.fsum(parts[k] for k in range(2) if held[k]),
                part_BTC=parts[0],
                part_ETH=parts[1],
                held_BTC=held[0],
                held_ETH=held[1],
            )
        elif due > 0.0:  # the first buy alone: the piece capped to nothing
            self._record(t, ladder, len(crossed), due, reason, capped=due)
        if not reason:
            return None
        self.reason_at[t] = reason
        return Dollars(usd=usd, targets=(base[0] + self.f * a, base[1] + (1.0 - self.f) * a))


# ------------------------------------------------------------------------------------------------ the run

_OWN = ("cash_floor", "reading", "min_usd")


def parse(params) -> dict:
    """The run's params, strictly: ``dipbuy``'s (``kind``, ``s0``, ``f``, ``min_cash`` and ``max_coin`` as read, and
    ``Y``, ``Z``, ``X``, ``M`` or ``total``) plus ``cash_floor`` (L_c, in [min_cash, 1)), ``reading`` (one of
    :data:`READINGS`) and ``min_usd`` (>= 0). The start must pass ``check_targets`` with the cash floor and h."""
    if not isinstance(params, Mapping):
        raise ValueError(f"dip_steady: params must be a dict, got {type(params).__name__}")
    missing = [k for k in _OWN if k not in params]
    if missing:
        raise ValueError(f"dip_steady: missing params {missing}")
    p = dipbuy._parse({k: v for k, v in params.items() if k not in _OWN})
    reading = params["reading"]
    if reading not in READINGS:
        raise ValueError(f"dip_steady: reading must be one of {READINGS}, got {reading!r}")
    steady = p["limits"]["min_cash"]
    floor = _real(params["cash_floor"], "cash_floor", steady, low_inclusive=True, high=1.0)
    min_usd = _real(params["min_usd"], "min_usd", 0.0, low_inclusive=True)
    check_targets(*p["start"], min_cash=floor, max_coin=p["limits"]["max_coin"], headroom=HEADROOM)
    p.update(cash_floor=floor, fix_floor=floor if reading == TRIM else steady, reading=reading, min_usd=min_usd)
    return p


def _factory(p: Mapping, bars: pd.DataFrame, costs: Costs, signal: pd.DataFrame | None):
    o = [bars[(a, "open")].to_numpy(dtype=float).tolist() for a in ASSETS]
    c = [bars[(a, "close")].to_numpy(dtype=float).tolist() for a in ASSETS]
    if p["kind"] == "dip":
        if signal is None:
            raise ValueError("dip_steady: a dip run needs the signal (dip_signal, window_signal)")
        i_close, high, _ = _signal_arrays(signal, bars)

        def plan():
            return LadderPlan(p["setting"], i_close, high)

    else:
        amounts, _ = _scheduled(p["kind"], p["total"], bars.index.asi8)

        def plan():
            return ScheduledPlan(amounts)

    def make() -> CeilingStep:
        return CeilingStep(
            plan(), p["start"], p["f"], p["limits"], costs, o, c, p["cash_floor"], p["fix_floor"], p["min_usd"]
        )

    return make


def dip_steady(
    params: Mapping,
    bars: pd.DataFrame,
    costs: Costs | None = None,
    signal: pd.DataFrame | None = None,
    brake: _protect.Brake | None = None,
    brake_signal: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """One run (a dip run or a twin) through ``dollars.run_overlay`` (:func:`parse` for ``params``). The result is
    ``dipbuy.dip_buy``'s (its ``attrs`` and :data:`BUY_COLUMNS` in ``buys``) plus ``ceiling`` (the cash floor, fix
    floor, reading and minimum) and ``after_buy`` (rows of (fill row, crypto share right after the swaps))."""
    p = parse(params)
    _validate_panel(bars)
    costs = _prepare(bars, costs)
    factory = _factory(p, bars, costs, signal)
    steps: list[CeilingStep] = []

    def make() -> CeilingStep:
        steps.append(factory())
        return steps[-1]

    result = dollars.run_overlay(bars, costs, make, brake, brake_signal)
    step = steps[-1]
    _, lost = _scheduled(p["kind"], p["total"], bars.index.asi8) if p["kind"] != "dip" else ({}, 0.0)
    result.attrs.update(
        kind=p["kind"],
        setting=None if p["setting"] is None else dict(p["setting"]._asdict()),
        start=(p["s0"], p["f"]),
        f=p["f"],
        total=p["total"],
        limits=dict(p["limits"]),
        ceiling={k: p[k] for k in ("cash_floor", "fix_floor", "reading", "min_usd")},
        buys=pd.DataFrame(step.buys, columns=list(BUY_COLUMNS)),
        ladders=[dipbuy._ladder_record(lad) for lad in step.plan.ladders],
        book_values=np.asarray(step.values, dtype=float),
        asked=np.asarray(step.asked, dtype=np.int64),
        bought_back=np.asarray(step.bought, dtype=np.int64),
        lost=lost,
        after_buy=np.asarray(step.book.after_buy, dtype=float).reshape(-1, 2),
    )
    return result


def _grid_params(kind, start, c, reading, limits, min_usd, **extra) -> dict:
    return {
        "kind": kind,
        "s0": start[0],
        "f": start[1],
        "min_cash": limits["min_cash"],
        "max_coin": limits["max_coin"],
        "cash_floor": CASH_FLOORS[c],
        "reading": reading,
        "min_usd": min_usd,
        **extra,
    }


def run_dip(setting, start, c, reading, bars, costs, signal, limits, min_usd=MIN_SWAP_USD) -> pd.DataFrame:
    """A dip run of the grid: ``setting`` (Y, Z, X, M), ``start`` (s0, f), ceiling ``c`` (one of :data:`CEILINGS`)."""
    y, z, x, m = setting
    return dip_steady(_grid_params("dip", start, c, reading, limits, min_usd, Y=y, Z=z, X=x, M=m), bars, costs, signal)


def run_twin(kind, total, start, c, reading, bars, costs, limits, min_usd=MIN_SWAP_USD) -> pd.DataFrame:
    """A dca-same or lump-same twin of a dip run whose ordered total is ``total`` USD (section 6)."""
    if kind not in ("dca", "lump"):
        raise ValueError(f"run_twin: kind must be 'dca' or 'lump', got {kind!r}")
    return dip_steady(_grid_params(kind, start, c, reading, limits, min_usd, total=total), bars, costs)


def run_hold(start, c, reading, bars, costs, limits, min_usd=MIN_SWAP_USD) -> pd.DataFrame:
    """The hold run: the start wallet, then fixes only (section 6)."""
    return dip_steady(_grid_params("hold", start, c, reading, limits, min_usd), bars, costs)


# ------------------------------------------------------------------------------------------------ the checks


def _orders(result: pd.DataFrame) -> tuple[list[int], list[str]]:
    return (
        np.asarray(result.attrs["orders"], dtype=np.int64).tolist(),
        [str(r) for r in result.attrs["reasons"]],
    )


def check_run(result: pd.DataFrame) -> None:
    """Section 10's new checks of one run (no brake), else :class:`ConsistencyError`: every order's nominal targets
    pass ``check_targets`` (READINGS_PINNED['targets_check']); at every close 0 < t < n - 1 the order is a fix
    exactly when the fix floor is breached; every sent part is at least the minimum and every held part below it,
    with the legs' USD the first-buy part plus the parts sent; and each buys row adds up to its due to
    ``dollars.USDC_TOL`` of the wallet at its close."""
    a = result.attrs
    ceiling, limits = a["ceiling"], a["limits"]
    orders, reasons = _orders(result)
    targets = np.asarray(a["order_targets"], dtype=float).reshape(-1, 2).tolist()
    for t, r, w in zip(orders, reasons, targets, strict=True):
        floor = ceiling["fix_floor"] if r == "limit" else ceiling["cash_floor"]
        try:
            check_targets(w[0], w[1], min_cash=floor, max_coin=limits["max_coin"], headroom=HEADROOM)
        except ValueError as exc:
            raise ConsistencyError(f"the order at close {t} ({r}) fails check_targets: {exc}") from exc
    n = len(result)
    breached = _breach_test(ceiling["fix_floor"], limits["max_coin"])
    weights = result[list(WEIGHT_COLUMNS)].to_numpy(dtype=float).tolist()
    fix_at = {t for t, r in zip(orders, reasons, strict=True) if r == "limit"}
    for t in range(1, n - 1):
        if breached(weights[t]) != (t in fix_at):
            raise ConsistencyError(f"close {t}: a breach of the fix floor and a fix do not go together")
    buys = a["buys"]
    usd = dict(zip(orders, np.asarray(a["order_usd"], dtype=float).reshape(-1, 2).tolist(), strict=True))
    v0 = a["book_values"][0]
    firsts = [a["start"][0] * a["f"] * v0, a["start"][0] * (1.0 - a["f"]) * v0]
    min_usd = ceiling["min_usd"]
    for row in buys.to_dict("records"):
        t = int(row["close"])
        total = math.fsum(row[k] for k in ("sent", "held", "kept", "capped", "blocked", "unfilled"))
        if abs(total - row["due"]) > dollars.USDC_TOL * a["book_values"][t]:
            raise ConsistencyError(f"close {t}: the buys row's parts do not add up to its due")
        for k, asset in enumerate(ASSETS):
            part, held = row[f"part_{asset}"], bool(row[f"held_{asset}"])
            first = firsts[k] if t == 0 else 0.0
            if held != (0.0 < part < min_usd):
                raise ConsistencyError(f"close {t}: {asset}'s part {part!r} is held {held} against {min_usd}")
            leg = usd[t][k] if t in usd and reasons[orders.index(t)] in ("first", *BUY_REASONS) else 0.0
            if leg > 0.0 and leg != first + (0.0 if held else part):
                raise ConsistencyError(f"close {t}: {asset}'s leg {leg!r} is not its first-buy part and sent part")


# ------------------------------------------------------------------------------------------------ measures


def busiest(times, days: int = BUSY_DAYS) -> int:
    """The most of ``times`` (microseconds, ascending) in any span [t, t + days)."""
    ts = list(times)
    span = days * dipbuy.DAY_US
    best = j = 0
    for i, start in enumerate(ts):
        while j < len(ts) and ts[j] < start + span:
            j += 1
        best = max(best, j - i)
    return best


def run_measures(result: pd.DataFrame, costs: Costs, signal: pd.DataFrame | None = None) -> dict:
    """``dipbuy.run_measures`` plus section 8's new measures (:data:`NEW_MEASURES`; READINGS_PINNED)."""
    out = dipbuy.run_measures(result, costs, signal)
    a = result.attrs
    floor = a["ceiling"]["cash_floor"]
    buys = a["buys"]
    b0 = (1.0 - a["start"][0]) * costs.capital_usd
    above = _breach_test(floor, None)
    stop = _breach_test(floor, None, HEADROOM)
    weights = result[list(WEIGHT_COLUMNS)].to_numpy(dtype=float).tolist()
    orders, reasons = _orders(result)
    times = result.index.asi8.tolist()
    fills = a["fills"]
    fix_rows = {t + 1 for t, r in zip(orders, reasons, strict=True) if r == "limit"}
    sold = [
        u
        for b, s, u in zip(fills["bar"].tolist(), fills["side"].tolist(), fills["usd"].tolist(), strict=True)
        if b in fix_rows and s == "sell"
    ]
    held_legs = int(buys["held_BTC"].sum()) + int(buys["held_ETH"].sum())
    buy_legs = int((buys["part_BTC"].to_numpy() > 0.0).sum()) + int((buys["part_ETH"].to_numpy() > 0.0).sum())
    after = np.asarray(a["after_buy"], dtype=float).reshape(-1, 2)[:, 1].tolist()
    out.update(
        delta_sent=math.fsum(buys["sent"].tolist()) / b0,
        held_usd=math.fsum(buys["held"].tolist()),
        held_legs=held_legs,
        buy_legs=buy_legs,
        held_share=held_legs / buy_legs if buy_legs else math.nan,
        c_max=float(result["position"].max()),
        days_above_c=sum(1 for w in weights if above(w)),
        fixes=len(fix_rows),
        fix_sold_usd=math.fsum(sold),
        busiest_orders_30d=busiest([times[t] for t, r in zip(orders, reasons, strict=True) if r != "first"]),
        busiest_fixes_30d=busiest([times[t] for t, r in zip(orders, reasons, strict=True) if r == "limit"]),
        buys_past_stop=sum(1 for x in after if stop((x, 0.0))),
        crypto_after_buy_max=max(after) if after else math.nan,
    )
    return out


def mc_fall(ret) -> float:
    """D3's Monte Carlo fall of one run (READINGS_PINNED['mc']): rows 1 .. n-1 of its daily returns."""
    r = np.asarray(ret, dtype=float)
    dd = montecarlo.block_bootstrap_drawdowns(r[1:], mean_block=MC_BLOCK, n_sims=MC_SIMS, seed=MC_SEED)
    return 0.0 - float(np.percentile(dd, MC_PERCENTILE))


# ------------------------------------------------------------------------------------------------ the rules

SETTING_KEYS = dipbuy.SETTING_KEYS


def _of(frame: pd.DataFrame, **equal) -> pd.DataFrame:
    return dipbuy._of(frame, **equal)


def _settings(frame: pd.DataFrame) -> list[tuple[float, ...]]:
    return [tuple(s) for s in dipbuy._settings(frame)]


def _starts(frame: pd.DataFrame) -> list[tuple[float, float]]:
    return dipbuy._starts(frame)


def _at(setting) -> dict:
    return dict(zip(SETTING_KEYS, setting, strict=True))


def _ok(frame: pd.DataFrame) -> np.ndarray:
    return frame["status"].to_numpy() == OK


def _budget(budget) -> float:
    return _real(budget, "budget", 0.0, low_inclusive=False, high=1.0, high_inclusive=True)


def fit_outcome(dips: pd.DataFrame, budget: float) -> str:
    """D1.2 over the dip runs given (READINGS_PINNED['fit'])."""
    if dips.empty:
        return MISSING
    ok = _ok(dips)
    if (dips["F"].to_numpy(dtype=float)[ok] > budget).any():
        return FAILS
    return FITS if ok.all() else MISSING


def combine(outcomes: Iterable[str]) -> str:
    """A ceiling's fit over several pools from each pool's: FAILS if any fails, else MISSING if any is MISSING (or
    there is none), else FITS."""
    seen = list(outcomes)
    if FAILS in seen:
        return FAILS
    return FITS if seen and all(o == FITS for o in seen) else MISSING


def steady_range(outcomes: Mapping[float, str]) -> dict:
    """D1.3: the ceilings from the lowest up to (not including) the first that FAILS or is MISSING."""
    kept: list[float] = []
    cut = None
    for c in sorted(outcomes):
        if outcomes[c] != FITS:
            cut = {"ceiling": c, "outcome": outcomes[c]}
            break
        kept.append(c)
    return {
        "range": kept,
        "top": kept[-1] if kept else NO_STEADY,
        "cut": cut,
        "cut_by_missing": cut["ceiling"] if cut is not None and cut["outcome"] == MISSING else None,
    }


def usability(dips: pd.DataFrame, n: int) -> dict:
    """D1.4 for one setting at one ceiling on one pool of ``n`` windows (READINGS_PINNED['usable'])."""
    per = []
    for s0, f in _starts(dips):
        d = _of(dips, s0=s0, f=f)
        ok = _ok(d)
        active = int((ok & (d["orders"].to_numpy(dtype=float) >= 1.0)).sum())
        per.append({"s0": s0, "f": f, "active": active, "failed": int((~ok).sum())})
    if any(2 * (s["active"] + s["failed"]) < n for s in per):
        label = NOT_USABLE
    elif any(2 * s["active"] < n for s in per):
        label = MISSING
    else:
        label = USABLE
    return {"label": label, "starts": per}


def default_setting(dips: pd.DataFrame) -> dict:
    """D1.5-6 on one pool's dip runs at one ceiling (READINGS_PINNED['default'])."""
    n = len(set(dips["window"].tolist()))
    rows = []
    for s in _settings(dips):
        mine = _of(dips, **_at(s))
        u = usability(mine, n)
        delta = mine["delta_sent"].to_numpy(dtype=float)[_ok(mine)]
        rows.append({**_at(s), "usable": u["label"], "delta_sent_med": float(np.median(delta)) if len(delta) else None})
    out = {"default": MISSING, "settings": rows, "candidates": []}
    if any(r["usable"] == MISSING for r in rows):
        return out
    usable = [r for r in rows if r["usable"] == USABLE]
    if not usable:
        out["default"] = NO_DEFAULT
        return out
    best = max(r["delta_sent_med"] for r in usable)
    cands = [r for r in usable if best - r["delta_sent_med"] <= TIE_TOL]
    pick = max(cands, key=lambda r: (r["Y"], r["Z"], r["X"], -r["M"]))
    out.update(default=tuple(pick[k] for k in SETTING_KEYS), candidates=[tuple(r[k] for k in SETTING_KEYS) for r in cands])
    return out


def _check_pool(name: str, dips: pd.DataFrame) -> None:
    """Every (ceiling, setting, start) of a pool holds one run of every window the pool holds."""
    windows = sorted(set(dips["window"].tolist()))
    keys = dips[["ceiling", *SETTING_KEYS, "s0", "f"]].itertuples(index=False, name=None)
    seen: dict[tuple, list] = {}
    for key, w in zip(keys, dips["window"].tolist(), strict=True):
        seen.setdefault(key, []).append(w)
    for key, ws in seen.items():
        if sorted(ws) != windows:
            raise ValueError(f"d1: pool {name} at {key} does not hold one run per window")


def d1(pools: Mapping[str, pd.DataFrame | None], budget, decision: str) -> dict:
    """D1 (section 9) over ``pools`` (name -> that pool's dip runs of one reading, every ceiling; a run table with
    ``ceiling``, ``Y``, ``Z``, ``X``, ``M``, ``s0``, ``f``, ``window``, ``status``, ``F``, ``orders`` and
    ``delta_sent``). The fit is judged over every pool, usability and the default on ``decision``. With one pool this
    is D1 on that pool alone (D2). A None pool (the boom pool with too few windows) makes the result MISSING."""
    budget = _budget(budget)
    if decision not in pools:
        raise ValueError(f"d1: the decision pool {decision!r} is not among {list(pools)}")
    if any(frame is None for frame in pools.values()):
        return {"top": MISSING, "default": MISSING, "range": [], "cut": None, "cut_by_missing": None, "ceilings": {}}
    for name, frame in pools.items():
        _check_pool(name, frame)
    ceilings = sorted(set().union(*(set(f["ceiling"].tolist()) for f in pools.values())))
    table = {}
    for c in ceilings:
        per = {name: fit_outcome(_of(frame, ceiling=c), budget) for name, frame in pools.items()}
        table[c] = {"outcome": combine(per.values()), "pools": per}
    out = {"ceilings": table, **steady_range({c: v["outcome"] for c, v in table.items()})}
    if out["top"] == NO_STEADY:
        out.update(default=NO_STEADY, settings=[], candidates=[])
    else:
        out.update(default_setting(_of(pools[decision], ceiling=out["top"])))
    return out


def boom_pool(decision: pd.DataFrame, returns: Mapping[int, float]) -> dict:
    """D2's boom pool (READINGS_PINNED['boom']): ``returns`` are BTC's yearly returns on Kraken's closes
    (``holdmix.year_returns``). ``frame`` is None (MISSING) under 12 kept windows."""
    years = _protect.boom_removals(returns)[0]["years"]
    kept = _protect.windows_without(sorted(set(decision["window"].tolist())), years)
    frame = decision[decision["window"].isin(kept).to_numpy()] if len(kept) >= BOOM_MIN_WINDOWS else None
    return {"years": list(years), "kept": kept, "frame": frame}


def _key(value):
    return value if isinstance(value, str) else tuple(value) if isinstance(value, tuple | list) else float(value)


def _label(mine, theirs: Mapping[str, tuple], cut) -> dict:
    """One D2 label: ``theirs`` maps a pool to (its value, its own cut_by_missing), or to None (MISSING)."""
    moved, missing = [], []
    for name, entry in theirs.items():
        if entry is None or entry[0] == MISSING:
            missing.append(f"{name}: {MISSING}")
        elif entry[0] != mine:
            moved.append(f"{name}: {entry[0]}")
        elif entry[1] is not None:
            missing.append(f"{name}: cut by {MISSING} at {entry[1]}")
    if cut is not None:
        missing.append(f"cut by {MISSING} at {cut}")
    if moved:
        label = f"{NOT_ROBUST} ({', '.join(moved + missing)})"
    elif missing:
        label = f"{MISSING} ({', '.join(missing)})"
    else:
        label = ROBUST
    return {"label": label, "moved": moved, "missing": missing}


def d2(headline: Mapping, alone: Mapping[str, Mapping | None]) -> dict:
    """D2's labels (READINGS_PINNED['d2']): ``headline`` is :func:`d1` on the four fit pools, ``alone`` maps each of
    the five pools to :func:`d1` on it alone (None: MISSING). The ceiling's label compares tops, the default's label
    (top, default) pairs."""
    top = _key(headline["top"])
    pair = (top, _key(headline["default"]))
    tops, pairs = {}, {}
    for name, r in alone.items():
        if r is None or r["top"] == MISSING:
            tops[name] = pairs[name] = None
            continue
        tops[name] = (_key(r["top"]), r["cut_by_missing"])
        pairs[name] = (MISSING if r["default"] == MISSING else (_key(r["top"]), _key(r["default"])), r["cut_by_missing"])
    cut = headline["cut_by_missing"]
    ceiling = _label(top, tops, cut)
    default = _label(pair, pairs, cut)
    return {
        "ceiling": top,
        "default": pair[1],
        "ceiling_label": ceiling["label"],
        "default_label": default["label"],
        "pools": {name: None if tops[name] is None else tops[name][0] for name in alone},
        "binding": [name for name in alone if tops[name] is not None and tops[name][0] == top and name in POOLS],
    }


def worst_run(pools: Mapping[str, pd.DataFrame], c: float) -> dict | None:
    """The run with the largest F at ceiling c over ``pools`` (READINGS_PINNED['worst_tie']); None without a
    completed run."""
    rows = []
    for rank, (name, frame) in enumerate(pools.items()):
        mine = _of(frame, ceiling=c)
        mine = mine[_ok(mine)]
        rows.append(mine.assign(_pool=name, _rank=rank))
    both = pd.concat(rows)
    if both.empty:
        return None
    worst = both["F"].max()
    first = both[both["F"].to_numpy() == worst].sort_values(["_rank", *SETTING_KEYS, "s0", "f", "window"]).iloc[0]
    return {
        "pool": first["_pool"],
        "run_id": first["run_id"],
        "setting": tuple(float(first[k]) for k in SETTING_KEYS),
        "s0": float(first["s0"]),
        "f": float(first["f"]),
        "window": int(first["window"]),
        "W": float(worst),
    }


def mc_runs(pools: Mapping[str, pd.DataFrame], headline: Mapping) -> list[str]:
    """The runs D3 needs a Monte Carlo fall for: the default's runs on the decision pool (the first pool) and each
    ceiling's run with the largest W (trim; about 200)."""
    out: list[str] = []
    decision = next(iter(pools.values()))
    if isinstance(headline["default"], tuple):
        out += _of(decision, ceiling=headline["top"], **_at(headline["default"]))["run_id"].tolist()
    for c in sorted(set(decision["ceiling"].tolist())):
        w = worst_run(pools, c)
        if w is not None and w["run_id"] not in out:
            out.append(w["run_id"])
    return out


def _w_q(frame: pd.DataFrame, budget: float) -> dict:
    if frame.empty or not _ok(frame).all():
        return {"W": MISSING, "Q": MISSING, "margin": MISSING}
    f = frame["F"].to_numpy(dtype=float)
    w = float(f.max())
    return {"W": w, "Q": float(np.percentile(f, PERCENTILE)), "margin": budget - w}


def _med_max(values) -> dict:
    x = np.asarray(values, dtype=float)
    x = x[np.isfinite(x)]
    return {"median": float(np.median(x)) if len(x) else None, "largest": float(x.max()) if len(x) else None}


def _held(frame: pd.DataFrame) -> dict:
    legs = int(frame["buy_legs"].sum())
    held = int(frame["held_legs"].sum())
    return {
        "held_legs": held,
        "buy_legs": legs,
        "held_share": held / legs if legs else None,
        "held_usd": math.fsum(frame["held_usd"].tolist()),
    }


D3_MEASURES = (
    "delta_sent",
    "delta",
    "usdc_left",
    "knife_worst",
    "fees_pct_per_year",
    "fixes",
    "fix_sold_usd",
    "busiest_orders_30d",
    "busiest_fixes_30d",
    "days_above_c",
    "c_max",
)


def d3(decision: pd.DataFrame, small: pd.DataFrame | None, headline: Mapping, budget, mc: Mapping[str, float]) -> dict:
    """D3 at the default, per start (READINGS_PINNED['d3_numbers']): ``decision`` is the decision pool's runs of every
    kind (trim; with ``year``, ``run_id`` and the measures and comparisons), ``small`` the 500 USD pool's dip runs,
    ``mc`` the Monte Carlo falls by run id (:func:`mc_runs`, :func:`mc_fall`)."""
    budget = _budget(budget)
    default = headline["default"]
    if not isinstance(default, tuple):
        return {"status": default}
    c = headline["top"]
    at = _at(default)
    here = _of(decision, ceiling=c)
    dips = _of(here[here["kind"].to_numpy() == "dip"], **at)
    out = {"status": OK, "ceiling": c, "setting": at, "budget": budget, "per_start": []}
    for s0, f in _starts(dips):
        d = _of(dips, s0=s0, f=f)
        falls = {"dip": _w_q(d, budget)}
        for kind in ("dca", "lump", "hold"):
            twin = _of(here[here["kind"].to_numpy() == kind], s0=s0, f=f)
            falls[kind] = _w_q(twin if kind == "hold" else _of(twin, **at), budget)
        mcs = [mc.get(r) for r in d["run_id"].tolist()]
        held = {kind: _held(_of(_of(here[here["kind"].to_numpy() == kind], s0=s0, f=f), **at)) for kind in ("dca", "lump")}
        held["dip"] = _held(d)
        if small is not None:
            held["dip_500"] = _held(_of(_of(small, ceiling=c, **at), s0=s0, f=f))
        ok = d[_ok(d)]
        out["per_start"].append(
            {
                "s0": s0,
                "f": f,
                "falls": falls,
                "mc": MISSING if any(x is None for x in mcs) else _med_max(mcs),
                **dipbuy._describe_runs(ok),
                "by_year": {int(y): dipbuy._describe_runs(_of(ok, year=y)) for y in sorted(set(ok["year"].tolist()))},
                "measures": {k: _med_max(ok[k]) for k in D3_MEASURES},
                "held": held,
            }
        )
    return out


def ceiling_table(pools: Mapping[str, pd.DataFrame], budget, default, mc: Mapping[str, float] | None = None) -> list:
    """D3 per ceiling (section 9; both readings, the other on its one pool): the fit and each pool's outcome, the
    largest W with its run and margin (and its Monte Carlo fall when ``mc`` is given), the settings that fit and the
    usable ones, the busiest 30 days at theta* and over the ceiling, and the flag of a ceiling that fits above a
    failing one. ``pools`` are dip runs, the decision pool first; ``default`` is theta* or a word."""
    budget = _budget(budget)
    decision = next(iter(pools.values()))
    ceilings = sorted(set(decision["ceiling"].tolist()))
    n = len(set(decision["window"].tolist()))
    out = []
    failed_below = False
    for c in ceilings:
        per = {name: fit_outcome(_of(frame, ceiling=c), budget) for name, frame in pools.items()}
        outcome = combine(per.values())
        worst = worst_run(pools, c)
        if worst is not None:
            worst["margin"] = budget - worst["W"]
            if mc is not None:
                worst["mc"] = mc.get(worst["run_id"])
        here = _of(decision, ceiling=c)
        fit_n = usable_n = 0
        for s in _settings(here):
            runs = pd.concat([_of(frame, ceiling=c, **_at(s)) for frame in pools.values()])
            fit_n += bool(_ok(runs).all() and (runs["F"].to_numpy(dtype=float) <= budget).all())
            usable_n += usability(_of(here, **_at(s)), n)["label"] == USABLE
        busy = None
        if isinstance(default, tuple):
            mine = _of(here, **_at(default))
            busy = [
                {"s0": s0, "f": f, **_med_max(_of(mine, s0=s0, f=f)["busiest_orders_30d"])} for s0, f in _starts(mine)
            ]
        out.append(
            {
                "ceiling": c,
                "outcome": outcome,
                "pools": per,
                "worst": worst,
                "settings_fit": fit_n,
                "settings_usable": usable_n,
                "busiest_at_default": busy,
                "busiest_largest": _med_max(here["busiest_orders_30d"])["largest"],
                "fits_above_a_failure": outcome == FITS and failed_below,
            }
        )
        failed_below = failed_below or outcome == FAILS
    return out
