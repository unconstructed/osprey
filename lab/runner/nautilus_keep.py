"""The "keep" order on NautilusTrader: ``lab/runner/keep.py`` on a ``BacktestEngine``.

**What it runs.** :func:`simulate` is ``keep.simulate(bars, costs, decide)`` on Nautilus: ``decide(t, w, value)`` at
every close returns None, a target vector or a ``keep.Keep`` order (``keep``'s module docstring is the contract), and
the order fills at the open of t+1. It extends :mod:`lab.runner.nautilus_portfolio` (one engine, one cash account,
BTCX/USDX and ETHX/USDX, the same quote feed and :class:`lab.costs.fees.DexFeeModel`) and edits none of it: every order
is sized, sent and booked by ``nautilus_portfolio``'s own strategy code and its ``_result``, so a run of target vectors
only is ``nautilus_portfolio.simulate``'s run, and ``nautilus_dollars.simulate``'s for a ``decide`` that never orders
dollars (tests). Finished studies hash those modules.

**A keep order on Nautilus.** At the first open quote of bar t+1 the strategy reads the account: V_open = USDC +
sum units x open, each coin's drifted weight ``units x open / V_open`` (``nautilus_portfolio``'s expressions, in its
order), and a kept coin's target is that weight, so its leg is exactly 0. ``nautilus_portfolio`` then sends no market
order for it: it is a **re-cut**, a zero-commission order tagged ``fees.RECUT_TAG`` that cuts the coin to its target
of what is left after the other legs' fees, i.e. by its pro-rata share of the fill's costs, as the reference does
without a swap (PLAN.md 15.1). The re-cut is of whatever size (today's re-cuts of ``nautilus_portfolio`` also cover
legs of at most ``MIN_LEG``); a sell is rounded up to 1e-12 units and capped at the balance (``nautilus_portfolio``).
The fill's targets with each kept coin at its weight must sum to at most 1 (``keep.ABOVE_WALLET``, as the reference).

**What the step is handed** (PLAN.md 4.2, documented difference (1) below): at close t, from the account,
``value = USDC + units_BTC x close_BTC + units_ETH x close_ETH`` (summed in that order) and ``w_a = round(units_a x
close_a / value, 12)`` (``nautilus_portfolio``'s weights); the step gets ``w`` and ``round(value, 12)``. Both are
recorded at every close as ``seen_weights`` and ``seen_value``, exactly as handed.

**The result** has ``keep.simulate``'s columns and ``attrs`` (``trade_returns``, ``n_trades``, ``fills``, ``orders``,
``snapshot_id``, ``order_kinds``, ``order_usd``, ``order_targets``, ``order_keep``, ``fill_targets``, ``seen_value``,
``seen_weights``, ``recuts``), read off the Nautilus balances by ``nautilus_portfolio._result``, plus:

- ``fills_usd``: **every fill Nautilus booked**, one row each (``ts``, ``bar``, ``asset``, ``side``, ``units``,
  ``notional_usd``, ``commission_usd``, ``recut``), sorted by bar and coin. **A re-cut fill is flagged** ``recut``
  True; ``fills_usd[~fills_usd.recut]`` is row for row the swap log ``fills`` (bar and coin), which never holds a
  re-cut, so no measure reading ``fills`` counts one as a leg, gas or a trade size (PLAN.md 12.2). Its ``side`` is
  the Nautilus order's, net of the coin's share of the fees, so a buy leg smaller than that share is booked as a sell
  (``nautilus_portfolio`` cuts every coin to its target of what is left); the swap log's ``side`` is the leg's
  weight direction, as the reference's;
- ``recuts`` (``keep.RECUT_COLUMNS``): every re-cut fill, ``kept`` True for a coin the order kept and False for a
  round-off leg of ``nautilus_portfolio``; ``usd`` is units x the open (no commission). Compare a kept coin's row
  with the reference's pro-rata share to ``TOL`` plus :func:`unit_step_bound` (a coin the re-cut rounds to 0 units
  has no row).

**The decision code is the caller's** (the owner's option B, docs/app/technical.md "Strategy settings"):
:func:`run` calls a rule built on ``keep.simulate`` (``holdmin.hold_mix_min``) with, for the length of the call and
under a lock, ``keep.simulate`` replaced by :func:`simulate`, so both engines decide with one piece of code and the
rule's post-processing runs on the Nautilus result.

**Documented differences from ``keep.simulate``** (``nautilus_portfolio``'s and ``nautilus_dollars``'s, TESTING.md
#83, #87, #104, #105 and #108):

1. the step sees the weights and V to 12 decimals, so a decision on a line to the last bits (the 10 USD minimum, a
   band edge, a limit) can go the other way;
2. a leg of at most ``MIN_LEG`` (1e-9 of the wallet) is not sent: a fill whose legs are all that small does not
   happen, and such a leg inside a real fill is a re-cut (the reference sends it and pays its gas);
3. every coin is held to 1e-12 units (:func:`unit_step_bound`): a kept coin's re-cut sells up to one unit step more
   than its share (rounded up), and a re-cut at zero costs can still sell one step.
"""

from __future__ import annotations

import functools
import math
import threading
from collections.abc import Callable

import numpy as np
import pandas as pd
from nautilus_trader.config import StrategyConfig
from nautilus_trader.model import OrderSide

from lab.runner import keep
from lab.runner import nautilus_portfolio as npf
from lab.runner.dollars import TARGET
from lab.runner.nautilus import MIN_LEG, PRECISION, TOL, NautilusRunError
from lab.runner.nautilus_dollars import unit_step_bound
from lab.runner.portfolio import ASSETS

__all__ = ["MIN_LEG", "PRECISION", "TOL", "NautilusRunError", "run", "simulate", "unit_step_bound", "wrap"]

_M = len(ASSETS)


class _Strategy(npf._Strategy):
    """``nautilus_portfolio``'s strategy with keep orders: the step is handed ``(t, w, round(value, 12))``; a keep
    order's kept coins get their drifted weight as their target at the open, and the order then goes through
    ``nautilus_portfolio``'s ``_on_open`` and ``_on_buys`` unchanged."""

    def setup(self, opens, closes, index, ts_index, decide, costs) -> _Strategy:
        super().setup(opens, closes, index, ts_index, decide, costs)
        n = len(index)
        self.marks: tuple[bool, bool] = (False, False)
        self.vectors: list[tuple[float, float]] = []
        self.keeps: list[tuple[bool, bool]] = []
        self.fill_targets: list[tuple[float, float]] = []
        self.kept_at: dict[int, tuple[bool, bool]] = {}  # fill bar -> the marks of its order
        self.sides: dict = {}  # client order id -> "buy" or "sell"
        self.seen_value = [math.nan] * n
        self.seen_weights = [(math.nan, math.nan)] * n
        return self

    def _on_close(self, t: int) -> None:
        self.t_close = t
        cash, units = self._balances()
        self.cash_close[t] = cash
        value = cash
        for a in range(_M):
            self.units_close[a][t] = units[a]
            value += units[a] * self.closes[a][t]
        w = tuple(round(units[a] * self.closes[a][t] / value, PRECISION) for a in range(_M))
        v = round(value, PRECISION)
        self.seen_value[t], self.seen_weights[t] = v, w
        order = keep.parse(self.decide(t, w, v))
        self.target = None
        if order is None or t == len(self.index) - 1:  # the last close's decision is never filled
            return
        self.orders.append(t)
        self.vectors.append(tuple(order[0]))
        self.keeps.append(order[1])
        self.target, self.marks = order

    def _on_open(self, t: int) -> None:
        if self.target is not None:
            cash, units = self._balances()
            o = [self.opens[a][t] for a in range(_M)]
            v_open = cash
            for a in range(_M):
                v_open += units[a] * o[a]
            drifted = [units[a] * o[a] / v_open for a in range(_M)]
            self.target = keep.fill_targets(self.target, self.marks, drifted, self.ts_index[t])
            self.fill_targets.append((float(self.target[0]), float(self.target[1])))
            self.kept_at[t] = self.marks
        super()._on_open(t)

    def on_order_filled(self, event) -> None:
        super().on_order_filled(event)
        self.sides[event.client_order_id] = "buy" if event.order_side == OrderSide.BUY else "sell"


def simulate(bars: pd.DataFrame, costs, decide: Callable) -> pd.DataFrame:
    """``keep.simulate(bars, costs, decide)`` on Nautilus (module docstring): the same columns and ``attrs``, plus
    ``fills_usd`` (every booked fill, re-cuts flagged)."""
    opens = [bars[(a, "open")].to_numpy(dtype=float).tolist() for a in ASSETS]
    closes = [bars[(a, "close")].to_numpy(dtype=float).tolist() for a in ASSETS]
    index = [int(ts) for ts in bars.index.as_unit("ns").asi8]
    engine = npf._engine(costs)
    s = _Strategy(StrategyConfig()).setup(opens, closes, index, bars.index, decide, costs)
    try:
        engine.add_data(npf._quotes(opens, closes, index))
        engine.add_strategy(s)
        engine.run()
    finally:
        engine.dispose()
    if s.error is not None:
        raise s.error
    if s.problems:
        raise NautilusRunError("; ".join(s.problems))
    if s.t_close != len(index) - 1:
        raise NautilusRunError(f"the engine stopped at bar {s.t_close} of {len(index) - 1}")
    result = npf._result(bars, s)  # every fill and commission check of nautilus_portfolio
    k, n = len(s.orders), len(index)
    booked, recuts = [], []
    for oid, ((qty, px, commission),) in s.fills.items():
        t, a, is_recut = s.order_leg[oid]
        booked.append((t, a, s.sides[oid], qty, qty * px, commission, is_recut))
        if is_recut:
            recuts.append((t, a, s.kept_at[t][a], s.sides[oid], qty, px, qty * px))
    booked.sort(key=lambda row: row[:2])
    recuts.sort(key=lambda row: row[:2])
    cols = list(zip(*booked, strict=True)) or [[]] * 7
    bar = np.asarray(cols[0], dtype=np.int64)
    result.attrs["order_kinds"] = np.asarray([TARGET] * k, dtype=object)
    result.attrs["order_usd"] = np.full((k, _M), math.nan)
    result.attrs["order_targets"] = np.asarray(s.vectors, dtype=float).reshape(k, _M)
    result.attrs["order_keep"] = np.asarray(s.keeps, dtype=bool).reshape(k, _M)
    result.attrs["fill_targets"] = np.asarray(s.fill_targets, dtype=float).reshape(k, _M)
    result.attrs["seen_value"] = np.asarray(s.seen_value, dtype=float)
    result.attrs["seen_weights"] = np.asarray(s.seen_weights, dtype=float).reshape(n, _M)
    result.attrs["recuts"] = keep.recut_frame(bars, recuts)
    result.attrs["fills_usd"] = pd.DataFrame(
        {
            "ts": bars.index[bar],
            "bar": bar,
            "asset": np.asarray([ASSETS[a] for a in cols[1]], dtype=object),
            "side": np.asarray(cols[2], dtype=object),
            "units": np.asarray(cols[3], dtype=float),
            "notional_usd": np.asarray(cols[4], dtype=float),
            "commission_usd": np.asarray(cols[5], dtype=float),
            "recut": np.asarray(cols[6], dtype=bool),
        }
    )
    return result


# ----------------------------------------------------------------------------------------------- running

_SWAP_LOCK = threading.RLock()


def run(rule: Callable, *args, **kwargs) -> pd.DataFrame:
    """``rule(*args, **kwargs)`` with every ``keep.simulate`` call it makes (through the module attribute) run on
    Nautilus (:func:`simulate`). ``keep.simulate`` is put back afterwards, also when the rule raises. ``ValueError``
    for a rule that never reached the engine."""
    calls = []

    def on_nautilus(bars, costs, decide):
        calls.append(1)
        return simulate(bars, costs, decide)

    with _SWAP_LOCK:
        original = keep.simulate
        keep.simulate = on_nautilus
        try:
            result = rule(*args, **kwargs)
        finally:
            keep.simulate = original
    if not calls:
        raise ValueError(
            f"{getattr(rule, '__name__', rule)!r} is not a keep-order rule (it never reached the engine)"
        )
    return result


def wrap(rule: Callable) -> Callable[..., pd.DataFrame]:
    """``rule`` on Nautilus as a picklable function (a ``functools.partial`` of :func:`run`, for a module-level rule:
    a parallel run). Run it in **spawned** worker processes (``multiprocessing.get_context("spawn")``): a process
    forked from a parent that has run a Nautilus engine can hang (``nautilus_dollars.wrap``)."""
    fn = functools.partial(run, rule)
    fn.__name__ = f"nautilus_{getattr(rule, '__name__', 'rule')}"
    return fn
