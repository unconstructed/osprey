"""The "keep" order on the reference engine: a target-weight order that leaves some coins as they are.

**SCOUTING only** (tests, demos and scouting; never in reports), like :mod:`lab.runner.portfolio` and
:mod:`lab.runner.dollars`, whose engine this extends without changing it (finished studies hash both).
``research/hold-mix-fees/PLAN.md`` section 15.1 is the contract (sections 4.2-4.4 and 12.2 the reasons): the hold-mix
tool with the app's 10 USD minimum sends a swap only when it is big enough, and leaves a smaller one's coin as it is.
:mod:`lab.runner.nautilus_keep` runs the same orders on NautilusTrader.

The API
-------
``simulate(bars, costs, decide)`` runs ``decide(t, w, value)`` at every close t of a BTC + ETH panel
(``portfolio.make_panel``'s format; ``costs.capital_usd`` the deposit) and fills each order at the open of t+1. The
decision at the last close is asked for (the step may record it) but never filled or listed. **Call it through the
module attribute** (``from lab.runner import keep`` then ``keep.simulate(...)``, never ``from lab.runner.keep import
simulate``), so that ``nautilus_keep.run(rule, ...)`` can run the same rule on NautilusTrader (the owner's option B).

``decide(t, w, value)`` is handed, at close t:

- ``w``: the weights (BTC, ETH) at close t, the engine's own floats (``dollars.Wallet.w``; ``(0.0, 0.0)`` at close 0).
- ``value``: the wallet's USD value at close t, the engine's own expression unrounded: ``costs.capital_usd`` times each
  bar's growth, multiplied in bar order (``dollars.Wallet.value``: ``value *= growth``). Because 1 + (g - 1) == g
  exactly for a bar's growth g in [0.5, 2], it equals ``seen_value[t - 1] * (1.0 + ret[t])`` bit for bit on any bar
  that neither halves nor doubles the wallet (pinned by a test); it is ``protect.wallet_values`` to round-off only
  (``np.cumprod`` multiplies in another order).

It returns one of three order forms:

- ``None``: no order.
- **a target vector** ``(T_BTC, T_ETH)``: ``portfolio._simulate``'s order, run with its arithmetic operation for
  operation (``dollars.Wallet``'s target branch). Not validated here, as ``_simulate`` does not (the rule validates).
- **a keep order** :class:`Keep` ``(targets=(T_BTC, T_ETH), keep=(k_BTC, k_ETH))``: ``targets`` are the order's
  nominal targets at close t, a sent coin's target and, for a kept coin, **the weight the step was handed** (``w[a]``:
  :func:`check_keep` holds the two equal; it moves nothing). At the fill a kept coin's target is its own weight drifted
  to the open, ``d_a = w_a (1 + g_a) / drift`` (``Wallet``'s expression, so ``|target - d_a|`` is exactly 0): it has no
  leg, pays no gas and gets no fill-log row, and the fill's costs are shared pro rata, as ``_simulate`` shares them
  with a coin it did not swap: its units fall by ``units x k`` (``k`` the fill's cost over V_open). A keep order with
  no kept coin is its target vector bit for bit. ``Keep`` validates itself (each target a finite number in [0, 1],
  their sum <= 1, each mark a bool); at the fill, the targets with each kept coin's ``d_a`` must sum to at most 1, or
  ``ValueError`` (:data:`ABOVE_WALLET`): a kept coin's weight at the open left no room for the coins it sends.

A ``dollars.Dollars`` order is refused (:data:`DOLLARS_REFUSED`). A fill whose costs reach V_open raises
``portfolio._simulate``'s message.

The result
----------
``dollars.simulate``'s columns (``ret``, ``position``, ``turnover``, ``cost``, ``w_BTC``, ``w_ETH``) and ``attrs``:

- ``trade_returns``, ``n_trades``, ``fills`` (the **swap log**: one row per leg, ``_simulate``'s columns, a keep fill's
  ``weight_after`` its fill target; a kept coin never appears), ``orders`` (the closes of the orders filled or tried
  at the next open), ``snapshot_id``;
- ``order_kinds`` ("target" for every order: a keep order is a target order at the fill, so
  ``nautilus_dollars.unit_step_bound`` reads it), ``order_usd`` (NaN), ``order_targets`` (each order's nominal
  targets);
- ``order_keep`` (bool, one row per order: which coins it kept; ``(False, False)`` for a target vector),
  ``fill_targets`` (one row per order: its targets at the fill, a kept coin's ``d_a``);
- ``seen_value`` (one float per close) and ``seen_weights`` (one row per close): **exactly what ``decide`` was handed**
  at every close, the last included. A check that compares a weight or V with a line (a band, a limit, the minimum,
  ``check_targets``) reads these, never values recomputed afterwards (PLAN.md 4.2, 12.2);
- ``recuts``: each coin a fill moved by its share of the costs without a swap (a kept coin, or a coin exactly on its
  target), one row (:data:`RECUT_COLUMNS`): ``bar``, ``ts``, ``asset``, ``kept``, ``side`` ("sell"), ``units`` (its
  units x k), ``price`` (the open), ``usd`` (``d_a x V_open x k``). Rows only where that is above 0. On
  NautilusTrader the same moves are zero-commission re-cut fills (``nautilus_keep``). **A re-cut is not a swap**:
  it is never in ``fills``, so the measures that read the swap log (``holdmix.money_metrics``, trade sizes, the
  smallest swap, gas) never count it (PLAN.md 12.2).

The checks
----------
:func:`check_keep` (every kept coin: no swap, its nominal target the weight the step saw) and :func:`check_book` (the
run replayed in coin units and USDC cash, a kept coin's units cut pro rata; ``seen_value`` and ``seen_weights``
against the book), each ``ConsistencyError`` on a broken result. Pass ``tol=nautilus.TOL`` plus
``nautilus_dollars.unit_step_bound``'s largest value for a NautilusTrader result.

For the rule (``holdmin``): decide from ``(t, w, value)`` and the step's own earlier decisions only; keep no shadow
book of the wallet (there is nothing to re-base on NautilusTrader, where ``w`` and ``value`` come from the account to
12 decimals). The engine lists an order whose every leg is 0 (no fill), as ``_simulate`` does.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from numbers import Real

import numpy as np
import pandas as pd

from lab.runner import dollars, protect
from lab.runner.dollars import TARGET, Dollars, Wallet
from lab.runner.holdmix import ConsistencyError
from lab.runner.portfolio import ASSETS, WEIGHT_COLUMNS

__all__ = [
    "ABOVE_WALLET",
    "DOLLARS_REFUSED",
    "RECUT_COLUMNS",
    "ConsistencyError",
    "Keep",
    "KeepWallet",
    "check_book",
    "check_keep",
    "parse",
    "recut_frame",
    "simulate",
]

DOLLARS_REFUSED = "keep.simulate: a dollar order is not a keep engine order (use dollars.simulate)"
ABOVE_WALLET = "a keep order's targets at the fill on {when} sum to {total!r}, above the whole wallet"
RECUT_COLUMNS = ("bar", "ts", "asset", "kept", "side", "units", "price", "usd")
_M = len(ASSETS)


def _number(x) -> bool:
    return isinstance(x, Real) and not isinstance(x, bool | np.bool_)


@dataclass(frozen=True)
class Keep:
    """A keep order (module docstring): ``targets`` the nominal (T_BTC, T_ETH) at close t (a kept coin's entry the
    weight the step was handed), ``keep`` which coins are left as they are. Validated on construction."""

    targets: tuple[float, float]
    keep: tuple[bool, bool]

    def __post_init__(self) -> None:
        t, k = self.targets, self.keep
        if (
            not isinstance(t, Sequence)
            or len(t) != _M
            or not all(_number(x) and math.isfinite(x) and 0.0 <= x <= 1.0 for x in t)
        ):
            raise ValueError(f"Keep: targets must be {_M} finite numbers in [0, 1], got {t!r}")
        if float(t[0]) + float(t[1]) > 1.0:
            raise ValueError(f"Keep: targets must sum to at most 1, got {t!r}")
        if not isinstance(k, Sequence) or len(k) != _M or not all(isinstance(x, bool | np.bool_) for x in k):
            raise ValueError(f"Keep: keep must be {_M} bools, got {k!r}")
        object.__setattr__(self, "targets", (float(t[0]), float(t[1])))
        object.__setattr__(self, "keep", (bool(k[0]), bool(k[1])))


def parse(order) -> tuple[object, tuple[bool, bool]] | None:
    """Both engines' reading of a decision: None, or (the target vector as given, the keep marks)."""
    if order is None:
        return None
    if isinstance(order, Dollars):
        raise ValueError(DOLLARS_REFUSED)
    if isinstance(order, Keep):
        return order.targets, order.keep
    return order, (False, False)


def fill_targets(vector, marks: tuple[bool, bool], drifted: Sequence[float], when) -> object:
    """The order's targets at the fill: the vector itself when nothing is kept (bit for bit), else each kept coin at
    its drifted weight; ``ValueError`` when those sum above 1."""
    if not any(marks):
        return vector
    out = tuple(drifted[a] if marks[a] else vector[a] for a in range(_M))
    if out[0] + out[1] > 1.0:
        raise ValueError(ABOVE_WALLET.format(when=when, total=out[0] + out[1]))
    return out


def recut_frame(bars: pd.DataFrame, rows: Sequence[tuple]) -> pd.DataFrame:
    """The ``recuts`` attr from rows ``(bar, asset index, kept, side, units, price, usd)``."""
    cols = list(zip(*rows, strict=True)) or [[]] * 7
    bar = np.asarray(cols[0], dtype=np.int64)
    return pd.DataFrame(
        {
            "bar": bar,
            "ts": bars.index[bar],
            "asset": np.asarray([ASSETS[a] for a in cols[1]], dtype=object),
            "kept": np.asarray(cols[2], dtype=bool),
            "side": np.asarray(cols[3], dtype=object),
            "units": np.asarray(cols[4], dtype=float),
            "price": np.asarray(cols[5], dtype=float),
            "usd": np.asarray(cols[6], dtype=float),
        }
    )


class KeepWallet(Wallet):
    """``dollars.Wallet`` with keep orders: :meth:`fill` turns a keep order into its fill targets at the open (the
    wallet's own drift arithmetic) and runs the target branch unchanged; it records the fill targets and every coin
    the fill moved by its cost share alone (``recut_rows``)."""

    def __init__(self, o, c, costs, index=None):
        super().__init__(o, c, costs, index)
        self.fill_targets: list[tuple[float, float]] = []
        self.recut_rows: list[tuple] = []

    def fill(self, vector, marks: tuple[bool, bool]) -> tuple[float, float, float]:
        """Bar t+1 with the order (vector, marks) decided at close t; returns its growth, turnover and cost."""
        o, c, w = self.o, self.c, self.w
        t = self.t + 1
        g = [o[a][t] / c[a][t - 1] - 1.0 for a in range(_M)]
        wg = 0.0
        for a in range(_M):
            wg += w[a] * g[a]
        drift = 1.0 + wg
        drifted = [w[a] * (1.0 + g[a]) / drift for a in range(_M)]
        when = t if self.index is None else self.index[t]
        target = fill_targets(vector, marks, drifted, when)
        self.fill_targets.append((float(target[0]), float(target[1])))
        before, logged = len(self.fill_open), len(self.legs)
        out = self.advance(target)
        if len(self.fill_open) > before:
            paid = self.fill_open[-1] * out[2]
            swapped = {leg[1] for leg in self.legs[logged:]}
            for a in range(_M):
                usd = drifted[a] * paid
                if a not in swapped and usd > 0.0:
                    self.recut_rows.append((t, a, marks[a], "sell", usd / o[a][t], o[a][t], usd))
        return out


def simulate(bars: pd.DataFrame, costs, decide: Callable[[int, tuple, float], object]) -> pd.DataFrame:
    """Run ``decide(t, w, value)`` at every close (module docstring). With target vectors only (or keep orders that
    keep nothing) the result's columns and ``dollars.simulate``'s attrs equal ``dollars.simulate``'s, so
    ``portfolio._simulate``'s, bit for bit."""
    o = [bars[(asset, "open")].to_numpy(dtype=float).tolist() for asset in ASSETS]
    c = [bars[(asset, "close")].to_numpy(dtype=float).tolist() for asset in ASSETS]
    n = len(bars)
    ret, pos, turnover, cost = [0.0] * n, [0.0] * n, [0.0] * n, [0.0] * n
    weights = [[0.0] * n for _ in range(_M)]
    seen_value = [0.0] * n
    seen_weights = [(0.0, 0.0)] * n
    orders: list[int] = []
    vectors: list[tuple[float, float]] = []
    marks: list[tuple[bool, bool]] = []
    wallet = KeepWallet(o, c, costs, bars.index)

    def ask(t: int):
        w = tuple(wallet.w)
        seen_value[t], seen_weights[t] = wallet.value, w
        return parse(decide(t, w, wallet.value))

    order = ask(0)
    for t in range(1, n):
        if order is None:
            growth, turnover[t], cost[t] = wallet.advance(None)
        else:
            orders.append(t - 1)
            vectors.append(tuple(order[0]))
            marks.append(order[1])
            growth, turnover[t], cost[t] = wallet.fill(*order)
        ret[t] = growth - 1.0
        p = 0.0
        for a in range(_M):
            p += wallet.w[a]
            weights[a][t] = wallet.w[a]
        pos[t] = p
        order = ask(t)
    fill_open = wallet.fill_open
    ends = fill_open[1:] + [wallet.value] if fill_open else []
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
    k = len(orders)
    result.attrs["trade_returns"] = np.asarray(
        [end / start - 1.0 for start, end in zip(fill_open, ends, strict=True)], dtype=float
    )
    result.attrs["n_trades"] = len(fill_open)
    result.attrs["fills"] = dollars._fills(bars, o, wallet)
    result.attrs["orders"] = np.asarray(orders, dtype=np.int64)
    result.attrs["snapshot_id"] = bars.attrs["snapshot_id"]
    result.attrs["order_kinds"] = np.asarray([TARGET] * k, dtype=object)
    result.attrs["order_usd"] = np.full((k, _M), math.nan)
    result.attrs["order_targets"] = np.asarray(vectors, dtype=float).reshape(k, _M)
    result.attrs["order_keep"] = np.asarray(marks, dtype=bool).reshape(k, _M)
    result.attrs["fill_targets"] = np.asarray(wallet.fill_targets, dtype=float).reshape(k, _M)
    result.attrs["seen_value"] = np.asarray(seen_value, dtype=float)
    result.attrs["seen_weights"] = np.asarray(seen_weights, dtype=float).reshape(n, _M)
    result.attrs["recuts"] = recut_frame(bars, wallet.recut_rows)
    return result


# ------------------------------------------------------------------------------------------------ the checks


def check_keep(result: pd.DataFrame) -> None:
    """Every kept coin of every order, from the engine's own outputs, else :class:`ConsistencyError`: its nominal
    target is exactly the weight the step was handed at that close (``seen_weights``), and its order's fill row holds
    no swap of it."""
    a = result.attrs
    orders = np.asarray(a["orders"], dtype=np.int64).tolist()
    marks = np.asarray(a["order_keep"], dtype=bool).reshape(len(orders), _M)
    targets = np.asarray(a["order_targets"], dtype=float).reshape(len(orders), _M)
    seen = np.asarray(a["seen_weights"], dtype=float)
    swapped = set(zip(a["fills"]["bar"].tolist(), a["fills"]["asset"].tolist(), strict=True))
    for i, t in enumerate(orders):
        for c in range(_M):
            if not marks[i, c]:
                continue
            if targets[i, c] != seen[t, c]:
                raise ConsistencyError(
                    f"close {t}: the kept {ASSETS[c]}'s target {targets[i, c]!r} is not the weight the step saw "
                    f"({seen[t, c]!r})"
                )
            if (t + 1, ASSETS[c]) in swapped:
                raise ConsistencyError(f"row {t + 1}: the kept {ASSETS[c]} was swapped")


def check_book(result: pd.DataFrame, bars: pd.DataFrame, costs, tol: float = 1e-12) -> None:
    """Replay the run in coin units and USDC cash, sharing no code with the engine: at each fill row, V_open from the
    units and cash at the opens; a kept coin's target is its own units x open / V_open; each leg the fill log lists
    costs ``usd * rate(usd) + gas`` with ``usd = |target x V_open - units x open|``; every coin is re-cut to its target
    of what is left (a kept coin's units so fall by its cost share alone), the cash holds the rest. Every return,
    weight and V must agree with the engine's to ``tol`` (absolute; V relative), every leg's USD and cost to ``tol``
    of its V_open, every fill row must follow an order and no kept coin may have a leg, and ``seen_value`` and
    ``seen_weights`` must be the book's at every close to ``tol``, else :class:`ConsistencyError`."""
    n = len(bars)
    o = [bars[(x, "open")].to_numpy(dtype=float).tolist() for x in ASSETS]
    c = [bars[(x, "close")].to_numpy(dtype=float).tolist() for x in ASSETS]
    a = result.attrs
    fills = a["fills"]
    legs = {
        (int(b), ASSETS.index(str(x))): (float(u), float(k))
        for b, x, u, k in zip(fills["bar"], fills["asset"], fills["usd"], fills["cost"], strict=True)
    }
    orders = np.asarray(a["orders"], dtype=np.int64).tolist()
    vectors = np.asarray(a["order_targets"], dtype=float).reshape(len(orders), _M).tolist()
    marks = np.asarray(a["order_keep"], dtype=bool).reshape(len(orders), _M).tolist()
    at = {t + 1: (v, m) for t, v, m in zip(orders, vectors, marks, strict=True)}
    turnover = result["turnover"].to_numpy(dtype=float)
    ret = result["ret"].to_numpy(dtype=float)
    weights = result[list(WEIGHT_COLUMNS)].to_numpy(dtype=float)
    seen_v = np.asarray(a["seen_value"], dtype=float)
    seen_w = np.asarray(a["seen_weights"], dtype=float)
    engine_v = protect.wallet_values(ret, costs.capital_usd)
    fill_rows = np.flatnonzero(turnover > 0.0).tolist()
    if not set(fill_rows) <= set(at) or {b for b, _ in legs} != set(fill_rows):
        raise ConsistencyError("a fill row follows no order, or the fill log and the turnover disagree")
    units, cash = [0.0, 0.0], costs.capital_usd
    value = before = costs.capital_usd
    for t in range(n):
        if t and turnover[t] > 0.0:
            vector, mark = at[t]
            vo = cash + sum(units[x] * o[x][t] for x in range(_M))
            target = [units[x] * o[x][t] / vo if mark[x] else vector[x] for x in range(_M)]
            paid = 0.0
            for x in range(_M):
                if (t, x) in legs:
                    if mark[x]:
                        raise ConsistencyError(f"the kept {ASSETS[x]} has a leg on row {t}")
                    usd = abs(target[x] * vo - units[x] * o[x][t])
                    cost = usd * costs.rate(usd) + costs.gas_usd_per_trade
                    if abs(usd - legs[(t, x)][0]) > tol * vo or abs(cost - legs[(t, x)][1]) > tol * vo:
                        raise ConsistencyError(f"the leg of {ASSETS[x]} on row {t} differs from the book's")
                    paid += cost
            after = vo - paid
            units = [target[x] * after / o[x][t] for x in range(_M)]
            cash = (1.0 - (target[0] + target[1])) * after
        if t:
            value = cash + sum(units[x] * c[x][t] for x in range(_M))
            if abs(value / before - 1.0 - ret[t]) > tol or abs(value / engine_v[t] - 1.0) > tol:
                raise ConsistencyError(
                    f"the return or value on row {t} differs from the book of coin units and cash"
                )
            if any(abs(units[x] * c[x][t] / value - weights[t, x]) > tol for x in range(_M)):
                raise ConsistencyError(f"the weights on row {t} differ from the book of coin units and cash")
        if abs(seen_v[t] / value - 1.0) > tol or any(
            abs(units[x] * c[x][t] / value - seen_w[t, x]) > tol for x in range(_M)
        ):
            raise ConsistencyError(f"what the step saw at close {t} is not the book's value and weights")
        before = value
