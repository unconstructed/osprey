"""Dollar orders beside ``portfolio``'s target-weight orders: the engine of buy-the-dip's amendment R3.

**SCOUTING only** (tests, demos and scouting; never in reports), like :mod:`lab.runner.portfolio`, whose engine this
extends without changing it (finished studies hash ``portfolio.py`` and ``protect.py``). ``research/buy-the-dip/PLAN.md``
section 12, amendment R3 (owner, 2026-12-07, QA finding Q6) is the contract: a buy-the-dip buy spends dollars and never
sells.

Two kinds of order
------------------
A decision at close t (``decide(t, w, value)``: the weights and the USD value at close t) is None (no order), a target
vector (a tuple of BTC and ETH weights: ``portfolio._simulate``'s order, run with its arithmetic operation for
operation) or a :class:`Dollars` order. Either fills at the open of t+1; the decision at the last close is never used.

- **A target order** re-cuts the wallet to its targets at the open of t+1 from the drifted weights, each leg paying
  ``usd * rate(usd) + gas`` and the costs shared pro rata, exactly as ``portfolio._simulate``. Limit fixes, a brake's
  stop (all USDC) and its buy-back stay target orders.
- **A dollar order** ``Dollars(usd=(u_BTC, u_ETH), targets=...)`` spends ``u_a`` USD of USDC on coin a at the open of
  t+1. The leg buys ``(u_a - cost_a) / open_a`` units, ``cost_a = u_a * rate(u_a) + gas`` paid out of the coin it buys
  (:func:`leg_cost`); USDC falls by ``u_BTC + u_ETH``; nothing is ever sold. A leg of 0 USD is not sent. A leg whose
  cost would reach its size (:func:`sends` False) is refused: the step that decides decides which legs it sends (it
  leaves such a leg's USD in USDC). ``targets`` are the order's nominal weights at close t (``portfolio.check_targets``
  reads them; they move nothing).

Dollar fill arithmetic (weight space, as ``_simulate``): with ``drift = 1 + sum(w g)``, the drifted weights
``d_a = w_a (1 + g_a) / drift`` and ``V_open = value * drift``, the coin a holds ``q_a = d_a V_open + u_a - cost_a`` USD
after the swaps (``d_a V_open`` for a leg not sent), the wallet ``after = V_open - paid`` (``paid`` the legs' costs
summed in coin order), the weights right after the swaps ``x_a = q_a / after``; ``k = paid / V_open``, ``ride = 1 +
sum(x h)``, the bar's growth ``drift (1 - k) ride`` and the weights at close t+1 ``x_a (1 + h_a) / ride``. The bar's
``turnover`` is the legs' USD over V_open (``spent / V_open``) and its ``cost`` is ``k``, the legs' costs over V_open.
A dollar order spending more than the USDC at close t raises.

The fill log
------------
``_simulate``'s columns, one row per leg. A target leg is ``_simulate``'s row. A dollar leg has ``side`` "buy",
``usd`` = u_a, ``cost`` = cost_a, ``units`` = ``(u_a - cost_a) / price`` (the units it adds), ``weight_before`` 0.0 and
``weight_after`` ``u_a / V_open`` (the weight its USD adds before costs, so ``usd / |weight change|`` gives V_open to a
rounding or two, as ``holdmix.money_metrics`` reads it; the coin's own weights are the result's ``w_`` columns).
``attrs``: ``_simulate``'s (``trade_returns``, ``n_trades``, ``fills``, ``orders``, ``snapshot_id``) plus
``order_kinds`` ("target" or "dollar" per order), ``order_usd`` (each order's ``(u_BTC, u_ETH)``; NaN for a target
order) and ``order_targets`` (a target order's vector, a dollar order's ``targets``).

The overlay
-----------
:func:`run_overlay` is ``protect.run_overlay`` with ``protect._pass`` copied on this engine (``protect``'s own helpers
read-only: the brake, the stops, the buy-back signal, ``wallet_values``). With target orders only it equals
``protect.run_overlay`` bit for bit (tests). A step with a ``see_value(t, value)`` method is handed the engine's value
before each ``decide(t, w)``. ``order_targets`` holds a dollar order's ``targets``.

The checks
----------
:func:`check_dollars` (every dollar order, from the engine's own outputs: every leg a buy, the USDC change, the units)
and :func:`check_book` (the whole run replayed in coin units and USDC cash; ``protect.check_book`` for both kinds).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from lab.runner import protect
from lab.runner.holdmix import ConsistencyError
from lab.runner.portfolio import ASSETS, WEIGHT_COLUMNS, _fills_frame, _prepare
from lab.runner.reference import Costs

__all__ = [
    "ConsistencyError",
    "Dollars",
    "Wallet",
    "check_book",
    "check_dollars",
    "leg_cost",
    "run_overlay",
    "sends",
    "simulate",
]

TARGET = "target"
DOLLAR = "dollar"
USDC_TOL = 1e-9  # a dollar order's USDC change against the USD it spends, as a share of the wallet at close t
UNITS_TOL = 1e-12  # a dollar leg's units against (usd - cost) / price, relative


@dataclass(frozen=True)
class Dollars:
    """A dollar order (module docstring): ``usd`` the USD to spend on (BTC, ETH) at the next open, ``targets`` the
    order's nominal weights at close t (for ``check_targets`` and ``order_targets``)."""

    usd: tuple[float, float]
    targets: tuple[float, float]


def leg_cost(usd: float, costs: Costs) -> float:
    """A leg's cost in USD: ``usd * costs.rate(usd) + costs.gas_usd_per_trade`` (``_simulate``'s fill-log cost)."""
    return usd * costs.rate(usd) + costs.gas_usd_per_trade


def sends(usd: float, costs: Costs) -> bool:
    """Whether a dollar leg of ``usd`` is sent: ``usd > 0`` and its cost is below its size."""
    return usd > 0.0 and leg_cost(usd, costs) < usd


Order = tuple | Dollars | None


class Wallet:
    """One wallet's value and weights from close to close: ``advance(order)`` runs bar t+1 with the order decided at
    close t. The target branch is ``portfolio._simulate``'s loop body operation for operation; the dollar branch is the
    module docstring's. ``legs`` collects the fill log's rows, ``dollar_legs`` which of them are dollar legs, and
    ``fill_open`` V_open at each fill bar."""

    def __init__(self, o: Sequence[Sequence[float]], c: Sequence[Sequence[float]], costs: Costs, index=None):
        self.o, self.c, self.costs, self.index = o, c, costs, index
        self.t = 0
        self.w = [0.0, 0.0]
        self.value = costs.capital_usd
        self.legs: list[tuple[int, int, float, float, float, float]] = []
        self.dollar_legs: list[bool] = []
        self.fill_open: list[float] = []

    def advance(self, order: Order) -> tuple[float, float, float]:
        """Bar t+1; returns its growth, turnover and cost."""
        o, c, w = self.o, self.c, self.w
        t = self.t + 1
        m = 2
        g = [o[a][t] / c[a][t - 1] - 1.0 for a in range(m)]
        wg = 0.0
        for a in range(m):
            wg += w[a] * g[a]
        drift = 1.0 + wg
        if isinstance(order, Dollars):
            out = self._dollars(order, t, g, drift)
        else:
            out = self._target(order, t, g, drift)
        if out is None:
            r = [c[a][t] / c[a][t - 1] - 1.0 for a in range(m)]
            wr = 0.0
            for a in range(m):
                wr += w[a] * r[a]
            growth = 1.0 + wr
            self.w = [w[a] * (1.0 + r[a]) / growth for a in range(m)]
            out = (growth, 0.0, 0.0)
        self.value *= out[0]
        self.t = t
        return out

    def _target(self, target, t: int, g: list[float], drift: float) -> tuple[float, float, float] | None:
        o, c, costs, w = self.o, self.c, self.costs, self.w
        m = 2
        traded = [0.0] * m
        if target is not None:
            drifted = [w[a] * (1.0 + g[a]) / drift for a in range(m)]
            traded = [abs(target[a] - drifted[a]) for a in range(m)]
        total = 0.0
        for a in range(m):
            total += traded[a]
        if not total > 0.0:
            return None
        h = [c[a][t] / o[a][t] - 1.0 for a in range(m)]
        v_open = self.value * drift
        gas = costs.gas_fraction(v_open)
        k = 0.0
        for a in range(m):
            if traded[a] > 0.0:
                usd = traded[a] * v_open
                rate = costs.rate(usd)
                k += traded[a] * rate + gas
                self.legs.append((t, a, drifted[a], target[a], usd, usd * rate + costs.gas_usd_per_trade))
                self.dollar_legs.append(False)
        if k >= 1.0:
            when = t if self.index is None else self.index[t]
            raise ValueError(
                f"costs of the fill on {when} are {k:.1%} of a portfolio worth {v_open:.4g} USD: "
                "it cannot pay them (raise capital_usd or check the cost model)"
            )
        th = 0.0
        for a in range(m):
            th += target[a] * h[a]
        ride = 1.0 + th
        growth = drift * (1.0 - k) * ride
        self.w = [target[a] * (1.0 + h[a]) / ride for a in range(m)]
        self.fill_open.append(v_open)
        return growth, total, k

    def _dollars(self, order: Dollars, t: int, g: list[float], drift: float) -> tuple[float, float, float] | None:
        o, c, costs, w = self.o, self.c, self.costs, self.w
        m = 2
        usd = list(order.usd)
        if len(usd) != m or not all(isinstance(u, float) and math.isfinite(u) and u >= 0.0 for u in usd):
            raise ValueError(f"a dollar order's usd must be {m} finite floats >= 0, got {order.usd!r}")
        for a in range(m):
            if usd[a] > 0.0 and not sends(usd[a], costs):
                raise ValueError(
                    f"a dollar leg of {usd[a]!r} USD of {ASSETS[a]} costs {leg_cost(usd[a], costs)!r} USD, its whole "
                    "size or more: the step must not send it"
                )
        spent = 0.0
        for a in range(m):
            spent += usd[a]
        if not spent > 0.0:
            return None
        cash = (1.0 - (w[0] + w[1])) * self.value
        if spent > cash:
            raise ValueError(f"a dollar order of {spent!r} USD spends more than the USDC at close {t - 1} ({cash!r})")
        drifted = [w[a] * (1.0 + g[a]) / drift for a in range(m)]
        h = [c[a][t] / o[a][t] - 1.0 for a in range(m)]
        v_open = self.value * drift
        q = [drifted[a] * v_open for a in range(m)]
        paid = 0.0
        for a in range(m):
            if usd[a] > 0.0:
                cost = leg_cost(usd[a], costs)
                paid += cost
                q[a] += usd[a] - cost
                self.legs.append((t, a, 0.0, usd[a] / v_open, usd[a], cost))
                self.dollar_legs.append(True)
        k = paid / v_open
        after = v_open - paid
        x = [q[a] / after for a in range(m)]
        xh = 0.0
        for a in range(m):
            xh += x[a] * h[a]
        ride = 1.0 + xh
        growth = drift * (1.0 - k) * ride
        self.w = [x[a] * (1.0 + h[a]) / ride for a in range(m)]
        self.fill_open.append(v_open)
        return growth, spent / v_open, k


def _fills(bars: pd.DataFrame, o: list[list[float]], wallet: Wallet) -> pd.DataFrame:
    """``portfolio._fills_frame``, with a dollar leg's units the units it adds, ``(usd - cost) / price``."""
    frame = _fills_frame(bars, o, wallet.legs)
    dollar = np.asarray(wallet.dollar_legs, dtype=bool)
    if dollar.any():
        units = frame["units"].to_numpy(dtype=float).copy()
        usd = frame["usd"].to_numpy(dtype=float)
        units[dollar] = (usd[dollar] - frame["cost"].to_numpy(dtype=float)[dollar]) / frame["price"].to_numpy(
            dtype=float
        )[dollar]
        frame["units"] = units
    return frame


def simulate(bars: pd.DataFrame, costs: Costs, decide: Callable[[int, tuple, float], Order]) -> pd.DataFrame:
    """Run ``decide(t, weights at close t, value at close t)`` at every close (module docstring). With target orders
    only, the result equals ``portfolio._simulate``'s bit for bit (``order_kinds`` and ``order_usd`` added)."""
    m = len(ASSETS)
    o = [bars[(asset, "open")].to_numpy(dtype=float).tolist() for asset in ASSETS]
    c = [bars[(asset, "close")].to_numpy(dtype=float).tolist() for asset in ASSETS]
    n = len(bars)
    ret, pos, turnover, cost = [0.0] * n, [0.0] * n, [0.0] * n, [0.0] * n
    weights = [[0.0] * n for _ in range(m)]
    orders: list[int] = []
    kinds: list[str] = []
    order_usd: list[tuple[float, float]] = []
    vectors: list[tuple[float, float]] = []
    wallet = Wallet(o, c, costs, bars.index)
    order = decide(0, tuple(wallet.w), wallet.value)
    for t in range(1, n):
        if order is not None:
            orders.append(t - 1)
            dollar = isinstance(order, Dollars)
            kinds.append(DOLLAR if dollar else TARGET)
            order_usd.append(tuple(order.usd) if dollar else (math.nan, math.nan))
            vectors.append(tuple(order.targets) if dollar else tuple(order))
        growth, turnover[t], cost[t] = wallet.advance(order)
        ret[t] = growth - 1.0
        p = 0.0
        for a in range(m):
            p += wallet.w[a]
            weights[a][t] = wallet.w[a]
        pos[t] = p
        order = decide(t, tuple(wallet.w), wallet.value)
    fill_open = wallet.fill_open
    ends = fill_open[1:] + [wallet.value] if fill_open else []
    trade_returns = [end / start - 1.0 for start, end in zip(fill_open, ends, strict=True)]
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
    result.attrs["trade_returns"] = np.asarray(trade_returns, dtype=float)
    result.attrs["n_trades"] = len(fill_open)
    result.attrs["fills"] = _fills(bars, o, wallet)
    result.attrs["orders"] = np.asarray(orders, dtype=np.int64)
    result.attrs["snapshot_id"] = bars.attrs["snapshot_id"]
    result.attrs["order_kinds"] = np.asarray(kinds, dtype=object)
    result.attrs["order_usd"] = np.asarray(order_usd, dtype=float).reshape(len(orders), 2)
    result.attrs["order_targets"] = np.asarray(vectors, dtype=float).reshape(len(orders), 2)
    return result


# ------------------------------------------------------------------------------------------------ the overlay


def _pass(
    bars: pd.DataFrame,
    costs: Costs,
    step,
    brake: protect.Brake | None,
    arrays: tuple | None,
    stops: Sequence[int],
) -> tuple[pd.DataFrame, dict]:
    """``protect._pass`` on :func:`simulate` (one run of the overlay with the stops ``stops`` known)."""
    times = bars.index.asi8.tolist()
    last = len(times) - 1
    monday = (bars.index.day_of_week.to_numpy() == protect.MONDAY).tolist()
    i_close, _, avg = arrays if arrays is not None else ([], [], [])
    stop_at = set(stops)
    own: dict[int, str] = {}
    own_wait: dict[int, bool] = {}
    sent: dict[int, Order] = {}
    trace = {"buybacks": [], "due": [], "held": [], "stops_seen": []}
    state = {"stopped": False, "sale": -1, "dipped": False, "due": None}
    see = getattr(step, "see_value", None)

    def decide(t: int, w: tuple[float, ...], value: float) -> Order:
        out = _decide(t, w, value)
        if out is not None:
            sent[t] = out
        return out

    def _decide(t: int, w: tuple[float, ...], value: float) -> Order:
        if state["stopped"]:
            if state["due"] is None:
                if protect._buyback_signal(brake, t, state["sale"], times, i_close, avg, monday, state["dipped"]):
                    state["due"] = t
                elif brake.kind == "trend" and protect._is_dip(t, i_close, avg):
                    state["dipped"] = True
            if state["due"] is None or t == last:
                return None
            exempt = brake.reading == "separate"
            if not exempt and step.waiting(t):
                trace["held"].append(t)
                return None
            own[t] = "buyback"
            own_wait[t] = exempt and step.waiting(t)
            step.bought_back(t)
            trace["buybacks"].append(t)
            trace["due"].append(state["due"])
            state.update(stopped=False, sale=-1, dipped=False, due=None)
            return step.targets
        if t in stop_at:
            own[t] = "stop"
            own_wait[t] = False
            trace["stops_seen"].append(t)
            state.update(stopped=True, sale=t, dipped=False, due=None)
            return protect.CASH
        if see is not None:
            see(t, value)
        return step.decide(t, w)

    result = simulate(bars, costs, decide)
    if sorted(trace["stops_seen"]) != sorted(stop_at):
        raise ConsistencyError(
            f"a known stop {sorted(stop_at)} fell while the wallet was stopped in a re-run"
        )
    orders = result.attrs["orders"].tolist()
    result.attrs["reasons"] = np.asarray(
        [own[t] if t in own else step.reason_at[t] for t in orders], dtype=object
    )
    result.attrs["in_wait"] = np.asarray(
        [own_wait[t] if t in own else step.in_wait_at[t] for t in orders], dtype=bool
    )
    result.attrs["held"] = np.asarray(step.held, dtype=np.int64)
    result.attrs["order_targets"] = np.asarray(
        [sent[t].targets if isinstance(sent[t], Dollars) else sent[t] for t in orders], dtype=float
    ).reshape(len(orders), 2)
    return result, trace


def run_overlay(
    bars: pd.DataFrame,
    costs: Costs | None,
    make_step: Callable[[], object],
    brake: protect.Brake | None = None,
    signal: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """``protect.run_overlay`` on :func:`simulate` (module docstring): the same re-running of the stops and the same
    ``attrs``, plus :func:`simulate`'s ``order_kinds`` and ``order_usd``."""
    costs = _prepare(bars, costs)
    if brake is None:
        result, _ = _pass(bars, costs, make_step(), None, None, ())
        result.attrs["brake"] = None
        return result
    if signal is None:
        raise ValueError("run_overlay: a brake needs the index signal (index_signal, signal_rows)")
    arrays = protect._signal_arrays(signal, bars)
    deposit = costs.capital_usd
    n = len(bars)
    stops: list[int] = []
    unfilled: list[int] = []
    passes = 0
    while True:
        result, trace = _pass(bars, costs, make_step(), brake, arrays, stops)
        passes += 1
        if not stops:
            start = 1
        else:
            after = [c for c in trace["buybacks"] if c > stops[-1]]
            start = after[0] + 1 if after else n
        values = protect.wallet_values(result["ret"].to_numpy(dtype=float), deposit)
        nxt = protect.next_stop(values, start, brake, deposit) if start < n else None
        if nxt is None:
            break
        if nxt == n - 1:
            unfilled.append(nxt)
            break
        stops.append(nxt)
    result.attrs["brake"] = brake.record()
    result.attrs["deposit"] = deposit
    result.attrs["stops"] = np.asarray(stops, dtype=np.int64)
    result.attrs["unfilled"] = np.asarray(unfilled, dtype=np.int64)
    result.attrs["buybacks"] = np.asarray(trace["buybacks"], dtype=np.int64)
    result.attrs["buyback_due"] = np.asarray(trace["due"], dtype=np.int64)
    result.attrs["buyback_held"] = np.asarray(trace["held"], dtype=np.int64)
    result.attrs["not_bought_back"] = len(stops) > len(trace["buybacks"])
    result.attrs["passes"] = passes
    return result


# ------------------------------------------------------------------------------------------------ the checks


def _orders_by_fill_row(result: pd.DataFrame) -> dict[int, tuple[str, tuple[float, float]]]:
    a = result.attrs
    orders = np.asarray(a["orders"], dtype=np.int64).tolist()
    kinds = [str(k) for k in a["order_kinds"]]
    usd = np.asarray(a["order_usd"], dtype=float).reshape(len(orders), 2).tolist()
    if len(kinds) != len(orders):
        raise ConsistencyError("order_kinds and orders differ in length")
    return {t + 1: (k, (u[0], u[1])) for t, k, u in zip(orders, kinds, usd, strict=True)}


def check_dollars(result: pd.DataFrame, bars: pd.DataFrame, costs: Costs, tol: float = USDC_TOL) -> None:
    """R3's checks of every dollar order, from the engine's own outputs, else :class:`ConsistencyError`: its fill row
    holds exactly the legs it asked for (USD as asked), each a buy with ``units = (usd - cost) / price`` to
    :data:`UNITS_TOL` relative and ``cost = usd * rate(usd) + gas``; the USDC at close t+1 is the USDC at close t less
    the legs' USD, and each coin's USD at the open of t+1 rose by ``usd - cost`` (0 for a leg not sent), both to ``tol``
    of the wallet at close t (the units and USDC from the result's weights and ``wallet_values``). No dollar order
    sells.

    The :data:`UNITS_TOL` check reads the fill log's units, which :func:`_fills` writes by that formula, so it catches
    a log that is not the engine's; the units a coin actually received (from the weights) are held to ``tol`` of the
    wallet, as is the USDC. :func:`check_book`, which replays the run in coin units and cash, holds both to 1e-12."""
    if not isinstance(costs, Costs):
        raise ValueError(f"check_dollars: costs must be a Costs instance, got {costs!r}")
    by_row = _orders_by_fill_row(result)
    fills = result.attrs["fills"]
    ret = result["ret"].to_numpy(dtype=float)
    pos = result["position"].to_numpy(dtype=float)
    weights = result[list(WEIGHT_COLUMNS)].to_numpy(dtype=float)
    v = protect.wallet_values(ret, costs.capital_usd)
    o = [bars[(a, "open")].to_numpy(dtype=float) for a in ASSETS]
    c = [bars[(a, "close")].to_numpy(dtype=float) for a in ASSETS]
    rows = fills["bar"].to_numpy(dtype=np.int64)
    for row, (kind, asked) in by_row.items():
        if kind != DOLLAR or row >= len(result):
            continue
        mine = fills[rows == row]
        legs = {ASSETS.index(str(x)): i for i, x in enumerate(mine["asset"].tolist())}
        wanted = {a for a in range(2) if asked[a] > 0.0}
        if set(legs) != wanted or len(legs) != len(mine):
            raise ConsistencyError(f"row {row}: the dollar order's legs are not the legs it asked for")
        spent = 0.0
        for a in range(2):
            moved = 0.0
            if a in legs:
                leg = mine.iloc[legs[a]]
                usd, cost, units, price = float(leg["usd"]), float(leg["cost"]), float(leg["units"]), float(leg["price"])
                if str(leg["side"]) != "buy" or not units > 0.0:
                    raise ConsistencyError(f"row {row}: a dollar leg of {ASSETS[a]} sells")
                if usd != asked[a] or cost != leg_cost(usd, costs):
                    raise ConsistencyError(f"row {row}: the {ASSETS[a]} leg's USD or cost is not the order's")
                if abs(units - (usd - cost) / price) > UNITS_TOL * abs(units):
                    raise ConsistencyError(f"row {row}: the {ASSETS[a]} leg's units are not (usd - cost) / price")
                spent += usd
                moved = usd - cost
            before = weights[row - 1, a] * v[row - 1] / c[a][row - 1]
            after = weights[row, a] * v[row] / c[a][row]
            if abs((after - before) * o[a][row] - moved) > tol * v[row - 1]:
                raise ConsistencyError(f"row {row}: the {ASSETS[a]} units moved by other than (usd - cost) / open")
        cash_before = (1.0 - pos[row - 1]) * v[row - 1]
        cash_after = (1.0 - pos[row]) * v[row]
        if abs(cash_before - cash_after - spent) > tol * v[row - 1]:
            raise ConsistencyError(
                f"row {row}: the USDC fell by {cash_before - cash_after!r}, not the {spent!r} USD the order spent"
            )


def check_book(result: pd.DataFrame, bars: pd.DataFrame, costs: Costs, tol: float = 1e-12) -> None:
    """``protect.check_book`` for both kinds of order: replay the run in coin units and USDC cash (a target order
    re-cuts what is left after its legs' costs to its targets; a dollar leg moves its USD from cash and adds
    ``(usd - cost) / open`` units; a leg costs ``usd * rate(usd) + gas``; the legs that trade are the fill log's) and
    require every return, weight and V to agree with the engine to ``tol`` (absolute; V relative), every fill row to
    follow an order, and every leg's USD size and cost to agree to ``tol`` of its V_open."""
    if not isinstance(costs, Costs):
        raise ValueError(f"check_book: costs must be a Costs instance, got {costs!r}")
    n = len(bars)
    o = [bars[(a, "open")].to_numpy(dtype=float).tolist() for a in ASSETS]
    c = [bars[(a, "close")].to_numpy(dtype=float).tolist() for a in ASSETS]
    fills = result.attrs["fills"]
    legs = {
        (int(b), ASSETS.index(str(a))): (float(u), float(k))
        for b, a, u, k in zip(fills["bar"], fills["asset"], fills["usd"], fills["cost"], strict=True)
    }
    by_row = _orders_by_fill_row(result)
    orders = np.asarray(result.attrs["orders"], dtype=np.int64).tolist()
    target_at = {
        t + 1: tuple(w)
        for t, w in zip(orders, np.asarray(result.attrs["order_targets"]).tolist(), strict=True)
    }
    turnover = result["turnover"].to_numpy(dtype=float)
    ret = result["ret"].to_numpy(dtype=float)
    weights = result[list(WEIGHT_COLUMNS)].to_numpy(dtype=float)
    engine_v = protect.wallet_values(ret, costs.capital_usd)
    fill_rows = np.flatnonzero(turnover > 0.0).tolist()
    if not set(fill_rows) <= set(target_at) or {b for b, _ in legs} != set(fill_rows):
        raise ConsistencyError("a fill row follows no order, or the fill log and the turnover disagree")
    units, cash, before = [0.0, 0.0], costs.capital_usd, costs.capital_usd
    for t in range(1, n):
        if turnover[t] > 0.0:
            kind, asked = by_row[t]
            vo = cash + sum(units[a] * o[a][t] for a in range(2))
            if kind == DOLLAR:
                for a in range(2):
                    if (t, a) in legs:
                        usd = asked[a]
                        cost = usd * costs.rate(usd) + costs.gas_usd_per_trade
                        if abs(usd - legs[(t, a)][0]) > tol * vo or abs(cost - legs[(t, a)][1]) > tol * vo:
                            raise ConsistencyError(f"the leg of {ASSETS[a]} on row {t} differs from the book's")
                        cash -= usd
                        units[a] += (usd - cost) / o[a][t]
            else:
                target = target_at[t]
                paid = 0.0
                for a in range(2):
                    if (t, a) in legs:
                        usd = abs(target[a] * vo - units[a] * o[a][t])
                        cost = usd * costs.rate(usd) + costs.gas_usd_per_trade
                        if abs(usd - legs[(t, a)][0]) > tol * vo or abs(cost - legs[(t, a)][1]) > tol * vo:
                            raise ConsistencyError(f"the leg of {ASSETS[a]} on row {t} differs from the book's")
                        paid += cost
                after = vo - paid
                units = [target[a] * after / o[a][t] for a in range(2)]
                cash = (1.0 - (target[0] + target[1])) * after
        value = cash + sum(units[a] * c[a][t] for a in range(2))
        if abs(value / before - 1.0 - ret[t]) > tol or abs(value / engine_v[t] - 1.0) > tol:
            raise ConsistencyError(
                f"the return or value on row {t} differs from the book of coin units and cash"
            )
        if any(abs(units[a] * c[a][t] / value - weights[t, a]) > tol for a in range(2)):
            raise ConsistencyError(f"the weights on row {t} differ from the book of coin units and cash")
        before = value
