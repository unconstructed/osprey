"""Dollar orders on the multi-asset NautilusTrader runner: ``lab/runner/dollars.py`` on a ``BacktestEngine``.

**What it runs.** :func:`simulate` is ``dollars.simulate(bars, costs, decide)`` on Nautilus: ``decide(t, w, value)`` at
every close returns None, a target vector (``portfolio._simulate``'s order) or a ``dollars.Dollars`` order, and the
order fills at the open of t+1. It extends :mod:`lab.runner.nautilus_portfolio` (one engine, one cash account, BTCX/USDX
and ETHX/USDX, the same quote feed and :class:`lab.costs.fees.DexFeeModel`) and changes none of it: a target order is
sized, sent and booked by ``nautilus_portfolio``'s own strategy code, so a run of target orders only is
``nautilus_portfolio.simulate``'s run (tests).

**A dollar order on Nautilus** (amendment R3's semantics, ``dollars`` module docstring). At the first open quote of
bar t+1 each leg the order asks for (``usd_a > 0``) is one Nautilus market BUY of ``(usd_a - fee_a) / open_a`` units,
rounded down to 1e-12 units (the open as Nautilus rounds it, ``fee_a`` as Nautilus books it), tagged with its intended
notional ``usd_a``, so ``DexFeeModel`` charges ``fee_usd(costs, usd_a) = usd_a * rate(usd_a) + gas``
(``dollars.leg_cost``) in USDC. The USDC therefore falls by ``units x open + fee = usd_a`` to fixed-point precision
(checked on every fill, :data:`USDC_STEP_BOUND`), the coin gains the units, nothing is sold. A leg the order does not
ask for is not sent. The order is checked at its close as ``dollars.Wallet`` checks it at its fill, with the same
messages: ``usd`` two finite floats >= 0; a leg whose cost reaches its size (``dollars.sends`` False) refused; an order
of 0 USD is listed and fills nothing; an order spending more than the USDC balance at close t refused.

**The result** has ``dollars.simulate``'s columns and ``attrs`` (``trade_returns``, ``n_trades``, ``fills``,
``orders``, ``snapshot_id``, ``order_kinds``, ``order_usd``, ``order_targets``), read off the Nautilus balances. A dollar
leg's fill-log row is ``dollars``' (``weight_before`` 0, ``weight_after`` usd / V_open, ``cost`` the cost model's
``leg_cost(usd)``, ``units`` (usd - cost) / open), so ``dollars.check_dollars`` reads it as it reads the reference's;
the commission Nautilus booked (equal to 12 decimals, checked) and the units it bought are in ``fills_usd``
(``notional_usd``, ``commission_usd``, ``units``). ``after_swaps`` holds (fill row, crypto share right after the swaps)
for every dollar fill, from the balances (nothing trades between an open and its close).

**The decision code is the reference's** (the owner's option B, docs/app/technical.md "Strategy settings").
:func:`run` calls a function built on ``dollars.run_overlay`` (``dipsteady.dip_steady``, ``run_dip``, ``run_twin``,
``run_hold``, ``dipbuy.dip_buy``, or ``dollars.run_overlay`` itself) with, for the length of the call and under a
lock, ``dollars.simulate`` replaced by :func:`simulate` and the ladder's step classes (``dipbuy.BuyStep``,
``dipsteady.CeilingStep``) by subclasses whose shadow book is **re-based on the engine's state at every close**
(:class:`_OnEngine`): the step's book takes the engine's weights (to the book's 12 decimals, as the rule sees them in
``nautilus_portfolio``) and the engine's value, so the step's bit-for-bit checks compare the engine with itself and its
``_decide`` runs unchanged on Nautilus's numbers. Nothing in ``dollars.py``, ``dipbuy.py``, ``dipsteady.py``,
``portfolio.py`` or ``protect.py`` is edited (finished studies hash them). The step's ``book_values`` are the engine's
values, and a ``dip_steady`` result's ``after_buy`` is replaced by the engine's ``after_swaps``. A real divergence
between the engines does not pass silently: the strategy checks every fill (commission against the cost model, the
USDC against the legs' USD), and the tests and ``scripts/nautilus_dollars_parity_real.py`` compare every run with the
reference engine. A brake (``protect``) is refused (``ValueError``), as out of scope.

**Documented differences from ``dollars.simulate``** (TESTING.md #104), besides ``nautilus_portfolio``'s for target
orders (round-off legs and re-cuts, ``MIN_LEG``; fill-less orders of a one-coin book; weights seen to 12 decimals):

- a dollar leg buys ``(usd - fee) / open`` rounded DOWN to 1e-12 units, so the USDC falls by ``usd`` less up to one
  unit step at the open (and the coin holds that much less): at most 1e-12 x (open + 2) USD a leg;
- a dollar leg whose units round to 0 (``usd - cost`` below one 1e-12-unit step at the open) cannot be sent: its USD
  stays in USDC and it pays nothing, where the reference pays its cost for less than one step of coin. With gas above
  0 it needs ``usd - cost`` inside a window of 1e-12 x open USD; under the app's 10 USD minimum (the step's, unchanged)
  it never happens;
- the step decides on the engine's state (weights to 12 decimals, the value from the balances), so a decision that
  sits on a boundary to the last bit (a breach at ``LIMIT_TOL``, a cap of round-off size, a part of exactly 10 USD)
  can go the other way;
- an order spending more than the engine's USDC balance at close t is refused, the reference's rule on the engine's
  cash (which can differ from the reference's in its last bits).
"""

from __future__ import annotations

import functools
import math
import threading
from collections.abc import Callable
from decimal import Decimal
from types import SimpleNamespace

import numpy as np
import pandas as pd
from nautilus_trader.config import StrategyConfig
from nautilus_trader.model import Money, OrderSide, Price

from lab.costs.fees import intended_tag
from lab.runner import dipbuy, dipsteady, dollars
from lab.runner import nautilus_portfolio as npf
from lab.runner.dollars import DOLLAR, TARGET, Dollars, leg_cost, sends
from lab.runner.nautilus import MIN_LEG, PRECISION, TOL, USDX, NautilusRunError, _affordable, _units
from lab.runner.portfolio import ASSETS, WEIGHT_COLUMNS
from lab.runner.reference import Costs

__all__ = [
    "BRAKE_REFUSED",
    "MIN_LEG",
    "PRECISION",
    "TOL",
    "NautilusRunError",
    "run",
    "simulate",
    "unit_step_bound",
    "wrap",
]

_M = len(ASSETS)
# The USDC a dollar leg leaves against its usd, per leg: one 1e-12-unit step at the open (the units rounded down), one
# step of the currency held back by ``nautilus._affordable`` and the fixed-point rounding of the notional and the fee.
USDC_STEP_BOUND = 1e-12
_EPS = (
    2.0**-52
)  # the float reading of a balance: the cash before and after a fill, each to half an ulp, twice
BRAKE_REFUSED = "nautilus_dollars: a brake (protect) is not supported on Nautilus; run without one"


class _Strategy(npf._Strategy):
    """``nautilus_portfolio``'s strategy with dollar orders: target orders go through its ``_on_open`` and
    ``_on_buys`` unchanged; a dollar order's legs are bought at the first open quote of the next bar."""

    def setup(self, opens, closes, index, ts_index, decide, costs: Costs) -> _Strategy:
        super().setup(opens, closes, index, ts_index, decide, costs)
        self.dollar: tuple[float, float] | None = None  # the dollar order decided at the last close
        self.dpre = {}  # bar t -> (v_open, cash at the open, legs: {asset: (usd, fee)}) of a dollar fill
        self.dollar_leg = {}  # client order id -> (bar, asset)
        self.kinds: list[str] = []
        self.order_usd: list[tuple[float, float]] = []
        self.vectors: list[tuple[float, float]] = []
        return self

    def _checked(self, order: Dollars, t: int, cash: float) -> tuple[float, float] | None:
        """``dollars.Wallet._dollars``' checks of a dollar order, in its order and with its messages: the legs, or
        None for an order of nothing."""
        usd = list(order.usd)
        if len(usd) != _M or not all(isinstance(u, float) and math.isfinite(u) and u >= 0.0 for u in usd):
            raise ValueError(f"a dollar order's usd must be {_M} finite floats >= 0, got {order.usd!r}")
        for a in range(_M):
            if usd[a] > 0.0 and not sends(usd[a], self.costs):
                raise ValueError(
                    f"a dollar leg of {usd[a]!r} USD of {ASSETS[a]} costs {leg_cost(usd[a], self.costs)!r} USD, its "
                    "whole size or more: the step must not send it"
                )
        spent = 0.0
        for a in range(_M):
            spent += usd[a]
        if not spent > 0.0:
            return None
        if spent > cash:
            raise ValueError(
                f"a dollar order of {spent!r} USD spends more than the USDC at close {t} ({cash!r})"
            )
        return (usd[0], usd[1])

    def _on_close(self, t: int) -> None:
        self.t_close = t
        cash, units = self._balances()
        self.cash_close[t] = cash
        value = cash
        for a in range(_M):
            self.units_close[a][t] = units[a]
            value += units[a] * self.closes[a][t]
        w = tuple(round(units[a] * self.closes[a][t] / value, PRECISION) for a in range(_M))
        order = self.decide(t, w, value)
        self.target = self.dollar = None
        if order is None or t == len(self.index) - 1:  # the last close's decision is never filled
            return
        self.orders.append(t)
        if isinstance(order, Dollars):
            self.kinds.append(DOLLAR)
            self.order_usd.append(tuple(order.usd))
            self.vectors.append(tuple(order.targets))
            self.dollar = self._checked(order, t, cash)
        else:
            self.kinds.append(TARGET)
            self.order_usd.append((math.nan, math.nan))
            self.vectors.append(tuple(order))
            self.target = order

    def _on_open(self, t: int) -> None:
        if self.dollar is None:
            super()._on_open(t)
            return
        usd, self.dollar = self.dollar, None
        self.buys = []
        cash, units = self._balances()
        v_open = cash
        for a in range(_M):
            v_open += units[a] * self.opens[a][t]
        left = Decimal(str(self._account().balance_total(USDX).as_decimal()))
        legs = {}
        for a in range(_M):
            if not usd[a] > 0.0:
                continue
            o, fee = self.opens[a][t], leg_cost(usd[a], self.costs)
            price = Decimal(str(Price(o, PRECISION)))
            booked = Decimal(str(Money(fee, USDX).as_decimal()))
            qty = _units(
                min((Decimal(repr(usd[a])) - booked) / price, _affordable(Money(left, USDX), fee, o))
            )
            if float(qty) == 0.0:  # below one 1e-12-unit step: Nautilus cannot buy it, so it pays nothing
                continue
            order = self.order_factory.market(
                npf.INSTRUMENT_IDS[a], OrderSide.BUY, qty, tags=[intended_tag(usd[a])]
            )
            self.dollar_leg[order.client_order_id] = (t, a)
            self.submit_order(order)
            legs[a] = (usd[a], fee)
            left -= Decimal(str(qty)) * price + booked
        if legs:
            self.dpre[t] = (v_open, cash, legs)


def simulate(bars: pd.DataFrame, costs: Costs, decide: Callable) -> pd.DataFrame:
    """``dollars.simulate(bars, costs, decide)`` on Nautilus (module docstring): the same columns and ``attrs``, plus
    ``fills_usd`` (each leg's booked notional, commission and units) and ``after_swaps``."""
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
    return _result(bars, s)


def _result(bars: pd.DataFrame, s: _Strategy) -> pd.DataFrame:
    n = len(s.index)
    value = [s.cash_close[t] + sum(s.units_close[a][t] * s.closes[a][t] for a in range(_M)) for t in range(n)]
    ret, pos, turnover, cost = [0.0] * n, [0.0] * n, [0.0] * n, [0.0] * n
    weights = [[0.0] * n for _ in range(_M)]
    for t in range(1, n):
        ret[t] = value[t] / value[t - 1] - 1.0
        for a in range(_M):
            weights[a][t] = s.units_close[a][t] * s.closes[a][t] / value[t]
        pos[t] = sum(weights[a][t] for a in range(_M))
    sent = set(s.order_leg) | set(s.dollar_leg)
    if set(s.fills) != sent:
        raise NautilusRunError(f"{len(sent)} orders sent but {len(s.fills)} filled")
    by_leg, recut = {}, 0.0
    for oid, fills in s.fills.items():
        t, a, is_recut = s.order_leg[oid] if oid in s.order_leg else (*s.dollar_leg[oid], False)
        if len(fills) != 1:
            raise NautilusRunError(
                f"the {ASSETS[a]} order on bar {t} filled in {len(fills)} parts, expected 1"
            )
        if is_recut:
            recut += abs(fills[0][2])
        else:
            by_leg[(t, a)] = fills[0]
    if recut != 0.0:
        raise NautilusRunError(f"Nautilus charged {recut} USD for re-cuts, which are free")
    legs_log, dollar_legs, usd_log, fill_open, after_swaps = [], [], [], [], []
    for t in sorted(set(s.pre) | set(s.dpre)):
        # nothing trades between the open and the close, so the close balances are the book right after the fill
        cash_after, units_after = s.cash_close[t], [s.units_close[a][t] for a in range(_M)]
        o = [s.opens[a][t] for a in range(_M)]
        commission_total = 0.0
        if t in s.pre:  # a target order: nautilus_portfolio's sizing and booking
            v_open, drifted, legs, target = s.pre[t]
        else:
            v_open, cash_before, legs = s.dpre[t]
        for a in sorted(legs):
            usd, fee = legs[a]
            qty, px, commission = by_leg[(t, a)]
            if not math.isclose(commission, fee, rel_tol=0.0, abs_tol=1e-9):
                raise NautilusRunError(
                    f"bar {t}: Nautilus charged {commission} USD, the cost model {fee} USD"
                )
            commission_total += commission
            if t in s.pre:
                legs_log.append((t, a, drifted[a], target[a], usd, commission))
            else:  # dollars' fill-log row: the cost model's leg cost (equal to the booked commission to 12 decimals)
                legs_log.append((t, a, 0.0, usd / v_open, usd, fee))
            dollar_legs.append(t not in s.pre)
            usd_log.append((bars.index[t], ASSETS[a], qty * px, commission, qty))
        if t in s.pre:
            v_after = cash_after + sum(units_after[a] * o[a] for a in range(_M))
            turnover[t] = sum(abs(units_after[a] * o[a] / v_after - drifted[a]) for a in range(_M))
        else:
            spent = math.fsum(usd for usd, _ in legs.values())
            bound = math.fsum(USDC_STEP_BOUND * (o[a] + 2.0) for a in legs) + 4.0 * _EPS * cash_before
            fell = cash_before - cash_after
            if abs(fell - spent) > bound:
                raise NautilusRunError(
                    f"bar {t}: the USDC fell by {fell!r}, not the {spent!r} USD the dollar order spent"
                )
            turnover[t] = spent / v_open
            crypto = sum(units_after[a] * o[a] for a in range(_M))
            after_swaps.append((t, crypto / (crypto + cash_after)))
        cost[t] = commission_total / v_open
        fill_open.append(v_open)
    ends = fill_open[1:] + [value[-1]] if fill_open else []
    result = pd.DataFrame(
        {
            "ret": ret,
            "position": pos,
            "turnover": turnover,
            "cost": cost,
            **{col: weights[a] for a, col in enumerate(WEIGHT_COLUMNS)},
        },
        index=bars.index,
        dtype=float,
    )
    k = len(s.orders)
    result.attrs["trade_returns"] = np.asarray(
        [end / start - 1.0 for start, end in zip(fill_open, ends, strict=True)], dtype=float
    )
    result.attrs["n_trades"] = len(fill_open)
    result.attrs["fills"] = dollars._fills(
        bars, s.opens, SimpleNamespace(legs=legs_log, dollar_legs=dollar_legs)
    )
    result.attrs["orders"] = np.asarray(s.orders, dtype=np.int64)
    result.attrs["snapshot_id"] = bars.attrs["snapshot_id"]
    result.attrs["order_kinds"] = np.asarray(s.kinds, dtype=object)
    result.attrs["order_usd"] = np.asarray(s.order_usd, dtype=float).reshape(k, 2)
    result.attrs["order_targets"] = np.asarray(s.vectors, dtype=float).reshape(k, 2)
    cols = list(zip(*usd_log, strict=True)) or [[]] * 5
    result.attrs["fills_usd"] = pd.DataFrame(
        {
            "ts": pd.DatetimeIndex(cols[0], tz="UTC") if usd_log else bars.index[:0],
            "asset": np.asarray(cols[1], dtype=object),
            "notional_usd": np.asarray(cols[2], dtype=float),
            "commission_usd": np.asarray(cols[3], dtype=float),
            "units": np.asarray(cols[4], dtype=float),
        }
    )
    result.attrs["after_swaps"] = np.asarray(after_swaps, dtype=float).reshape(-1, 2)
    return result


# ----------------------------------------------------------------------------------------------- the steps


def unit_step_bound(result: pd.DataFrame, bars: pd.DataFrame, capital: float) -> np.ndarray:
    """Documented difference (1) row by row: how far, as a share of the wallet, a column of this Nautilus run (a
    weight, the position, a return, a share after a buy, a USD amount the step reads off its book) can sit from the
    reference's because Nautilus holds every coin to 1e-12 units (TESTING.md #105).

    A dollar leg buys up to one 1e-12-unit step less coin than ``(usd - cost) / open`` (the units rounded down) and
    leaves that much more USDC. A target-order fill (``nautilus_portfolio``'s: a buy rounded down under a cash cap that
    holds one step back, a sell rounded up, a re-cut) moves each coin by up to two steps. Row t's bound, to first order:
    1e-12 x the steps of every fill on bars <= t, each at twice its coin's highest open or close so far (the coin it
    lacks and the USDC it kept, both priced at most there), over the wallet's value at t or at t - 1, the lower (a
    return reads both). It grows with the coin's price and falls with the wallet: at a BTC price of 70,000 USD a dollar
    leg adds 2.8e-11 of a 5,000 USD wallet and 2.8e-10 of a 500 USD one."""
    n = len(bars)
    value = capital * np.cumprod(1.0 + result["ret"].to_numpy(dtype=float))
    low = np.minimum(value, np.concatenate([value[:1], value[:-1]]))
    kinds = dict(zip((result.attrs["orders"] + 1).tolist(), list(result.attrs["order_kinds"]), strict=True))
    fills = result.attrs["fills"]
    steps = np.zeros((n, _M))
    for bar in sorted(set(fills["bar"].tolist())):
        if kinds[bar] == TARGET:
            steps[bar] += 2.0
    for bar, asset in zip(fills["bar"].tolist(), fills["asset"].tolist(), strict=True):
        if kinds[bar] == DOLLAR:
            steps[bar, ASSETS.index(asset)] += 1.0
    prices = np.stack(
        [
            np.maximum(bars[(a, "open")].to_numpy(dtype=float), bars[(a, "close")].to_numpy(dtype=float))
            for a in ASSETS
        ],
        axis=1,
    )
    high = np.maximum.accumulate(prices, axis=0)
    return 1e-12 * (np.cumsum(steps, axis=0) * 2.0 * high).sum(axis=1) / low


class _OnEngine:
    """A ladder step whose shadow book is the engine's state (module docstring): ``see_value(t, value)`` keeps the
    engine's value at close t, and ``decide(t, w)`` puts the book at close t with the engine's weights and value
    before the step's own ``decide`` (whose ``_sync`` then has nothing to replay and whose checks hold)."""

    def see_value(self, t: int, value: float) -> None:
        self._engine = (t, value)

    def decide(self, t: int, w: tuple[float, ...]):
        seen = getattr(self, "_engine", None)
        if seen is None or seen[0] != t:
            raise NautilusRunError(
                f"close {t}: the step was asked to decide before it saw the engine's value"
            )
        self.book.t, self.book.value, self.book.w = t, seen[1], [float(x) for x in w]
        self.values[t] = seen[1]
        return super().decide(t, w)


_BUY_STEP, _CEILING_STEP = dipbuy.BuyStep, dipsteady.CeilingStep


class EngineBuyStep(_OnEngine, _BUY_STEP):
    """``dipbuy.BuyStep`` deciding on the engine's state."""


class EngineCeilingStep(_OnEngine, _CEILING_STEP):
    """``dipsteady.CeilingStep`` deciding on the engine's state."""


# ----------------------------------------------------------------------------------------------- running

_SWAP_LOCK = threading.RLock()
_OVERLAY = dollars.run_overlay  # the reference overlay, behind the brake refusal


def _overlay(bars, costs, make_step, brake=None, signal=None) -> pd.DataFrame:
    """``dollars.run_overlay`` with no brake; a brake is refused."""
    if brake is not None:
        raise ValueError(BRAKE_REFUSED)
    return _OVERLAY(bars, costs, make_step, None, signal)


def run(rule: Callable, *args, **kwargs) -> pd.DataFrame:
    """``rule(*args, **kwargs)`` with every ``dollars.simulate`` call it makes run on Nautilus (:func:`simulate`) and
    the ladder's steps deciding on the engine's state (module docstring). ``rule`` is ``dollars.run_overlay`` or a
    function built on it (``dipsteady.dip_steady``, ``run_dip``, ``run_twin``, ``run_hold``, ``dipbuy.dip_buy``). The
    modules get their own engine and steps back afterwards, also when the rule raises. ``ValueError`` for a brake, and
    for a function that never reached the engine. A ``dip_steady`` result's ``after_buy`` is the engine's
    ``after_swaps``."""
    fn = _overlay if rule is _OVERLAY else rule
    calls = []

    def on_nautilus(bars, costs, decide):
        calls.append(1)
        return simulate(bars, costs, decide)

    swaps = (
        (dollars, "simulate", on_nautilus),
        (dollars, "run_overlay", _overlay),
        (dipbuy, "BuyStep", EngineBuyStep),
        (dipsteady, "CeilingStep", EngineCeilingStep),
    )
    with _SWAP_LOCK:
        originals = [(module, name, getattr(module, name)) for module, name, _ in swaps]
        for module, name, value in swaps:
            setattr(module, name, value)
        try:
            result = fn(*args, **kwargs)
        finally:
            for module, name, value in originals:
                setattr(module, name, value)
    if not calls:
        raise ValueError(
            f"{getattr(rule, '__name__', rule)!r} is not a dollar-order rule (it never reached the engine)"
        )
    if "after_buy" in result.attrs:
        result.attrs["after_buy"] = result.attrs["after_swaps"].copy()
    return result


def wrap(rule: Callable) -> Callable[..., pd.DataFrame]:
    """``rule`` on Nautilus as a picklable function (a ``functools.partial`` of :func:`run`, for a module-level rule:
    a parallel run). Run it in **spawned** worker processes (``multiprocessing.get_context("spawn")``, as
    ``lab.search.study`` does): a process forked from a parent that has run a Nautilus engine can hang."""
    fn = functools.partial(run, rule)
    fn.__name__ = f"nautilus_{getattr(rule, '__name__', 'rule')}"
    return fn
