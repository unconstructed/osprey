"""The "hold this mix" tool with the app's 10 USD minimum per swap, its measures and the hold-mix-fees study's
decision rules.

**SCOUTING only** on the reference engine (``lab/runner/keep.py``); the same decision step runs on NautilusTrader
through ``lab/runner/nautilus_keep.py`` (the owner's option B: one piece of decision code). ``research/hold-mix-fees/
PLAN.md`` is the contract (sections 4, 8, 9, 12.5 and 15.2; "HMC" is hold-mix-cap's plan, whose rule is
``lab.runner.holdmix``). No existing file is changed: the rule hands its decisions to ``keep.simulate``, called
through the module attribute so that ``nautilus_keep.run(hold_mix_min, ...)`` runs it on NautilusTrader.

The rule (PLAN.md 4.1-4.3)
--------------------------
HMC's rule (``holdmix`` module docstring) with the minimum m (:data:`MIN_SWAP_USD`, 10 USD; ``min_swap_usd=0`` is
HMC's rule exactly). At close t the step is handed the weights w and the wallet's value V (``keep``'s contract) and
reads nothing else: the **nominal swap** of coin a is ``u_a = abs(T_a - w_a) * V``. A coin with ``T_a > 0`` and
``u_a >= m`` (and ``u_a > 0``) is **sent** to T_a; one with ``T_a > 0`` and ``0 < u_a < m`` is **kept** as it is; any
other coin (u_a = 0, or T_a = 0) is **neither** and keeps its target. The first matching step decides:

1. close 0: the first buy, reason ``first``: each sent coin to its target, a kept coin stays in USDC; no order when no
   coin is sent. Not counted; it does not start the wait (``first_buy_waits=True``: the other reading).
2. a Steady limit is breached: the full target vector, every leg of any size, reason ``limit``; counted, restarts
   the wait, flagged ``in_wait`` when sent inside it.
3. some coin with T > 0 is out of band (``abs(w - T) > b * T``) **and its own u >= m**: reason ``band``.
4. a reset is due (R days since the last order of any kind, or since close 0 before any) **and some coin's u >= m**:
   reason ``reset``.
   A close where a coin is out of band, or a reset is due, but neither step 3 nor 4 matches is **below the
   minimum**: no order, no clock moves, listed in ``below_min`` whether or not a wait runs.
   Step 3 or 4 matched inside the wait (W days from the last counted order): no order, listed in ``held``.
5. the order of step 3 or 4: each sent coin to its target, each kept coin as it is (a ``keep.Keep`` order whose kept
   coin's target is the weight the step was handed); if those nominal targets fail ``portfolio.check_targets`` with
   the limits and the headroom h, every kept coin is sent too (**forced**): the full target vector.

An order with no kept coin is the target vector itself, so with no coin ever kept the run is ``holdmix.hold_mix``'s
bit for bit (``min_swap_usd=0``: always). One order per close; a decision at the last close is never sent.

Result: ``keep.simulate``'s DataFrame and attrs (``seen_value`` and ``seen_weights`` included), plus ``reasons``,
``in_wait`` and ``held`` (as ``holdmix``), ``order_forced`` (bool, one row per order: the coins forced) and
``below_min`` (closes 1 .. n-2 below the minimum), and ``min_swap_usd``.

Checks and measures
-------------------
:func:`check_min` (PLAN.md stop rule 8's minimum check, from ``seen_value`` and ``seen_weights`` only, never values
recomputed afterwards) and ``holdmix.check_path`` (inside ``holdmix.path_metrics``) raise :class:`ConsistencyError`.
:func:`min_metrics` is section 8's new measures; ``holdmix.path_metrics``, ``trade_sizes`` and ``money_metrics`` run
unchanged on the result (re-cuts are never in ``fills``). :func:`path_hash` adds the kept and forced coins and the
closes below the minimum to ``holdmix.path_hash``.

The decision rules (PLAN.md 9.1-9.3, 12.5)
-----------------------------------------
Rules B, A, C and D read their closeness numbers and rebalance counts at the wallet size V and cost level k of the
decision they feed. :func:`decide_source_min` runs ``holdmix.decide_source`` once per setting (V, k) on that
setting's rows relabelled as 5,000 USD 1x (:func:`at_setting`), so each rule is HMC's code reading one setting;
:func:`robust_min` is rule D over the per-setting bundles. Fed a table where every setting carries the 5,000 USD 1x
closeness, each per-setting rule equals ``holdmix``'s output at that setting and :func:`robust_min`'s HMC keys equal
``holdmix.robust``'s, bit for bit. :func:`app_cap` (9.2), :func:`app_rule` (9.3) and :func:`risk_labels` (12.5) are
pure functions on run tables. Every threshold is HMC's, inclusive; medians are ``numpy.median``.
"""

from __future__ import annotations

import hashlib
import math
import numbers
from collections.abc import Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from lab.runner import holdmix as H
from lab.runner import keep as K
from lab.runner.holdmix import (
    BANDS,
    BOOKS,
    COST_LABELS,
    FEE_MAX,
    MISSING,
    MORE_THAN_8,
    NO_BAND,
    NO_BAND_FLAG,
    PAIR,
    RATE_MAX,
    REF_BOOK,
    SOURCES,
    ConsistencyError,
)
from lab.runner.portfolio import ASSETS, _breach_test, _prepare, check_targets

__all__ = [
    "APP_CAPS",
    "BRACKETS",
    "MIN_SWAP_USD",
    "OFFERED_BANDS",
    "READINGS_PINNED",
    "WALLETS",
    "ConsistencyError",
    "HoldMinStep",
    "app_cap",
    "app_rule",
    "at_setting",
    "check_min",
    "decide_source_min",
    "descriptions_min",
    "hold_mix_min",
    "min_metrics",
    "path_hash",
    "risk_labels",
    "robust_min",
]

# ------------------------------------------------------------------------------------------------ pinned values

MIN_SWAP_USD = 10.0  # the app's minimum per swap (owner, 2026-12-09; equal to dipsteady.MIN_SWAP_USD, tested)
OFFERED_BANDS = (0.30, 0.50)  # the bands the app offers (owner, 2026-11-22)
APP_CAPS = ("1", "2", "4", "8")  # the caps a customer can pick besides "none", tightest first
X_BOOK = 15000.0  # PLAN.md section 5's added wallet size
WALLETS = (500.0, 5000.0, X_BOOK, 50000.0)
BRACKETS = {"up to 5,000 USD": (500.0, 5000.0), "above 5,000 USD": (X_BOOK, 50000.0)}
ROBUST_LABEL = "MEETS THE FEE LIMIT AT MEASURED AND DOUBLED COSTS"
FALLBACK_LABEL = "MEETS THE FEE LIMIT AT MEASURED COSTS, NOT WITH COSTS DOUBLED"
STEADY = "Steady"
NOT_STEADY = "Balanced or Bold"
LABEL = "SCOUTING, measured costs, train years 2017-2022, reference engine, 10 USD minimum"
_M = len(ASSETS)

READINGS_PINNED = {
    "nominal_swap": "u_a = abs(T_a - w_a) * V at close t, from the (w, V) the engine hands the step (seen_weights, "
    "seen_value); big enough when u_a >= m (inclusive). Sent: T_a > 0 and u_a >= m and u_a > 0; kept: T_a > 0 and "
    "0 < u_a < m; neither otherwise (keeps its target T_a)",
    "reset_some_coin": "Step 4's 'some coin's u_a >= m' is read over both coins: with m > 0 only a coin with T > 0 "
    "can reach it, with m = 0 every coin does, so a reset with m = 0 is HMC's",
    "order_form": "An order with no kept coin is the target vector itself (the same tuple hold_mix returns), so "
    "with no coin kept the run is holdmix.hold_mix's bit for bit; with a kept coin it is keep.Keep(nominal targets, "
    "kept marks)",
    "first_buy": "At close 0 a kept coin stays in USDC (its nominal target the weight 0 the step was handed); no "
    "order when no coin is sent (so targets with no coin above 0 make no first buy, where hold_mix lists an empty "
    "one: the identity holds for targets with a coin above 0, as every grid mix). The first buy's nominal targets "
    "are not passed through check_targets (a coin left in USDC only adds cash)",
    "forced": "When a band or reset order's nominal targets fail portfolio.check_targets (limits and headroom h as "
    "the params give them), the order is the full target vector and attrs['order_forced'] marks the coins that "
    "would have been kept",
    "below_min": "Closes below the minimum are listed in 1 .. n-2, as HMC's held (a decision at the last close is "
    "never sent); a close is listed whether or not a wait runs, and never also in held",
    "check_min": "The minimum check replays every close from seen_value and seen_weights: each order's reason, "
    "in-wait flag, sent, kept and forced coins and nominal targets, each held and each below-minimum close, and "
    "every close with none of them, against the rule; plus holdmix.check_path's counting when a first buy was sent "
    "(with none, no order at all)",
    "measures": "min_metrics: kept and sent swaps of band and reset orders (counts; kept USD the nominal u); partial "
    "rebalances; the held-back share kept / (kept + sent) (NaN without such a swap); closes below the minimum "
    "(and a year, 365 / span); kept coins of the first buy apart; fills under the minimum: fill-log legs of first, "
    "band and reset orders that were not forced whose USD at the open is under m; limit-fix legs under m and forced "
    "legs, each with their count, fill-log USD, customer fees (leg cost - gas) and gas, in USD a year",
    "settings": "Rules B, A and C at (s, V, k) are holdmix.decide_source on that setting's rows relabelled as "
    "5,000 USD 1x (at_setting); rule C's gas percentages are recomputed over V",
    "rule_D": "robust_min: N*_rob(b; V) the largest over both sources and both cost levels at V; b*_rob(V) the "
    "narrowest band acceptable at (b, N*_rob(b; V)) on both sources and cost levels, every wider band too; the app "
    "default the widest over V (HMC); the headline cap N*_rob(band; 5,000 USD); outcome and N_up from rule C at "
    "5,000 USD 1x; the value tests with I and C at 5,000 USD at their own cost level; the top-level CONFLICT and the "
    "default under the limit on the app default with N*_rob(.; 5,000 USD), as HMC, and CONFLICT per V reported "
    "apart; N* compared per V (moved_by_book for V other than 5,000 USD); a moved N* names 'BINANCE' when either "
    "Binance cost level's own N* differs and 'KRAKEN 2x' when Kraken's 2x does",
    "descriptions": "The other first-buy reading at 5,000 USD 1x (its only runs); the limit readings by "
    "decide_source_min; rule B by year and on the non-overlapping windows at 5,000 USD 1x (the headline setting)",
    "app_cap": "N*_app(b; s, V, k) from the runs at caps 1, 2, 4, 8 and none only, rule B's test at each, the "
    "smallest passing with every looser one passing; 'more than 8' otherwise; MISSING on a failed run",
    "app_rule_missing": "A bracket is MISSING when an offered band's N_G(b) is MISSING or the chain of 9.3 reaches "
    "a MISSING acceptability",
    "app_rule_labels": "The robust default is labelled 'MEETS THE FEE LIMIT AT MEASURED AND DOUBLED COSTS'; with "
    "neither, 0.50 is reported with N_G(0.50) (no cap when 'more than 8', as HMC's headline) and its median fees",
    "fee_headroom": "FEE_MAX over the highest median customer fees at 1x across the bracket's (source, wallet "
    "size); inf when that is 0",
    "label_order": "12.5's first run of a maximum: Kraken before Binance, wallet size rising, 1x before 2x, rolling "
    "before full, window k rising, no reset before yearly, then band rising and cap in 1, 2, 4, 8, none order",
}

APP_LABELS = (*APP_CAPS, "none")


def _params(params: Mapping) -> dict:
    """``holdmix``'s validation of the rule's parameters, plus the headroom it checked (``check_targets``)."""
    return {**H._hold_params(params), "headroom": float(params["headroom"])}


def _min_swap(value) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, numbers.Real)
        or not (math.isfinite(value) and value >= 0)
    ):
        raise ValueError(f"min_swap_usd must be a finite number >= 0, got {value!r}")
    return float(value)


# ------------------------------------------------------------------------------------------------ the rule


class HoldMinStep:
    """The decision step (module docstring): ``decide(t, w, value)`` reads only what it is handed and its own
    earlier decisions (no shadow book: on NautilusTrader ``w`` and ``value`` come from the account). It records each
    decision's reason, in-wait flag and forced coins (``records``), the held closes and the closes below the
    minimum. One object per run."""

    def __init__(self, p: Mapping, times: Sequence[int], min_swap_usd: float):
        self.targets = p["targets"]
        self.m = _min_swap(min_swap_usd)
        self.times = list(times)
        self.last = len(self.times) - 1
        self.wait_us = p["wait"] * H.DAY_US
        self.reset_us = None if p["reset"] is None else p["reset"] * H.DAY_US
        self.coins = [(a, x, p["band"] * x) for a, x in enumerate(self.targets) if x > 0.0]
        self.breached = _breach_test(p["min_cash"], p["max_coin"])
        self.limits = {"min_cash": p["min_cash"], "max_coin": p["max_coin"], "headroom": p["headroom"]}
        self.first_buy_waits = p["first_buy_waits"]
        self.records: dict[int, dict] = {}
        self.held: list[int] = []
        self.below: list[int] = []
        self.clock: dict[str, int | None] = {"any": None, "wait": None}

    def swaps(self, w, value) -> list[float]:
        return [abs(self.targets[a] - w[a]) * value for a in range(_M)]

    def _record(self, t: int, reason: str, waiting: bool, forced=(False, False)) -> None:
        self.records[t] = {"reason": reason, "in_wait": waiting, "forced": tuple(forced)}
        self.clock["any"] = self.times[t]
        if reason != "first" or self.first_buy_waits:
            self.clock["wait"] = self.times[t]

    def decide(self, t: int, w: tuple, value: float):
        targets, m = self.targets, self.m
        now = self.times[t]
        u = self.swaps(w, value)
        big = [u[a] >= m and u[a] > 0.0 for a in range(_M)]
        kept = tuple(targets[a] > 0.0 and 0.0 < u[a] < m for a in range(_M))
        if t == 0:
            if not any(targets[a] > 0.0 and big[a] for a in range(_M)):
                return None
            self._record(0, "first", False)
            return (
                K.Keep(tuple(w[a] if kept[a] else targets[a] for a in range(_M)), kept)
                if any(kept)
                else targets
            )
        waiting = self.clock["wait"] is not None and now - self.clock["wait"] < self.wait_us
        if self.breached(w):
            self._record(t, "limit", waiting)
            return targets
        out = [abs(w[a] - x) > lim for a, x, lim in self.coins]
        since = self.times[0] if self.clock["any"] is None else self.clock["any"]
        due = self.reset_us is not None and now - since >= self.reset_us
        if any(o and u[a] >= m for o, (a, _, _) in zip(out, self.coins, strict=True)):
            reason = "band"
        elif due and any(x >= m for x in u):
            reason = "reset"
        else:
            if (any(out) or due) and t < self.last:
                self.below.append(t)
            return None
        if waiting:
            if t < self.last:
                self.held.append(t)
            return None
        if not any(kept):
            self._record(t, reason, False)
            return targets
        nominal = tuple(w[a] if kept[a] else targets[a] for a in range(_M))
        try:
            check_targets(*nominal, **self.limits)
        except ValueError:  # keeping would break a Steady limit (with h): every kept coin is sent too
            self._record(t, reason, False, forced=kept)
            return targets
        self._record(t, reason, False)
        return K.Keep(nominal, kept)


def hold_mix_min(params: Mapping, bars: pd.DataFrame, costs=None, min_swap_usd: float = MIN_SWAP_USD):
    """The rule (module docstring) on a BTC + ETH panel through ``keep.simulate`` (the module attribute). ``params``
    are ``holdmix.hold_mix``'s, validated by its code; ``costs=None`` reads ``config/costs.yaml``."""
    p = _params(params)
    costs = _prepare(bars, costs)
    step = HoldMinStep(p, bars.index.asi8.tolist(), min_swap_usd)
    result = K.simulate(bars, costs, step.decide)
    orders = np.asarray(result.attrs["orders"], dtype=np.int64).tolist()
    rec = step.records
    result.attrs["reasons"] = np.asarray([rec[t]["reason"] for t in orders], dtype=object)
    result.attrs["in_wait"] = np.asarray([rec[t]["in_wait"] for t in orders], dtype=bool)
    result.attrs["held"] = np.asarray(step.held, dtype=np.int64)
    result.attrs["order_forced"] = np.asarray([rec[t]["forced"] for t in orders], dtype=bool).reshape(
        len(orders), _M
    )
    result.attrs["below_min"] = np.asarray(step.below, dtype=np.int64)
    result.attrs["min_swap_usd"] = step.m
    return result


# ------------------------------------------------------------------------------------------- checks and measures


def _fail(message: str):
    raise ConsistencyError(f"minimum check: {message}")


def check_min(result: pd.DataFrame, params: Mapping, min_swap_usd: float | None = None) -> None:
    """PLAN.md stop rule 8's minimum check (READINGS_PINNED['check_min']), from ``seen_value`` and ``seen_weights``
    at each close, never from values recomputed afterwards; :class:`ConsistencyError` on the first break. Checked:
    every sent band or reset swap has u >= m; every kept coin has T > 0 and 0 < u < m; a coin with u = 0 is never
    kept or forced; every band order has an out-of-band coin with u >= m; every close below the minimum is one;
    every limit order is sent whole; no band or reset order's nominal targets fail ``check_targets``; every forced
    coin is one whose keeping would fail it; and the replay of every other close."""
    p = _params(params)
    a = result.attrs
    m = _min_swap(a["min_swap_usd"] if min_swap_usd is None else min_swap_usd)
    step = HoldMinStep(p, result.index.asi8.tolist(), m)
    seen_v = np.asarray(a["seen_value"], dtype=float).tolist()
    seen_w = [tuple(row) for row in np.asarray(a["seen_weights"], dtype=float).tolist()]
    orders = np.asarray(a["orders"], dtype=np.int64).tolist()
    n = len(result)
    if not (len(seen_v) == len(seen_w) == n):
        _fail("seen_value and seen_weights must hold one entry per close")
    k = len(orders)
    reasons = [str(r) for r in a["reasons"]]
    in_wait = [bool(x) for x in a["in_wait"]]
    keep = np.asarray(a["order_keep"], dtype=bool).reshape(k, _M).tolist()
    forced = np.asarray(a["order_forced"], dtype=bool).reshape(k, _M).tolist()
    nominal = np.asarray(a["order_targets"], dtype=float).reshape(k, _M).tolist()
    if not (len(reasons) == len(in_wait) == k):
        _fail("reasons and in-wait flags are not aligned with the orders")
    held, below = set(np.asarray(a["held"]).tolist()), set(np.asarray(a["below_min"]).tolist())
    if held & below or (held | below) & set(orders) or any(not 1 <= t <= n - 2 for t in held | below):
        _fail("held and below-minimum closes must be distinct closes 1 .. n-2 with no order")
    at = {t: i for i, t in enumerate(orders)}
    targets = step.targets
    for t in range(n - 1):
        u = step.swaps(seen_w[t], seen_v[t])
        step.held, step.below, step.records = [], [], {}
        before = dict(step.clock)
        order = step.decide(t, seen_w[t], seen_v[t])
        if t not in at:
            if order is not None or (t in held) != bool(step.held) or (t in below) != bool(step.below):
                _fail(
                    f"close {t}: the rule decides otherwise (an order, a hold or a close below the minimum)"
                )
            continue
        i = at[t]
        if order is None:
            _fail(f"close {t}: an order the rule does not send (clock {before})")
        rec = step.records[t]
        marks = order.keep if isinstance(order, K.Keep) else (False, False)
        vector = order.targets if isinstance(order, K.Keep) else tuple(order)
        if reasons[i] != rec["reason"] or in_wait[i] != rec["in_wait"]:
            _fail(f"close {t}: reason {reasons[i]} / in-wait {in_wait[i]}, the rule says {rec['reason']}")
        if tuple(keep[i]) != tuple(marks) or tuple(forced[i]) != rec["forced"]:
            _fail(f"close {t}: kept {keep[i]} / forced {forced[i]}, the rule says {marks} / {rec['forced']}")
        if any(nominal[i][c] != vector[c] for c in range(_M)):
            _fail(f"close {t}: nominal targets {nominal[i]}, the rule says {vector}")
        if reasons[i] == "limit" and (any(keep[i]) or any(forced[i]) or tuple(nominal[i]) != tuple(targets)):
            _fail(f"close {t}: a limit order not sent whole")
        for c in range(_M):
            if keep[i][c] and forced[i][c]:
                _fail(f"close {t}: {ASSETS[c]} both kept and forced")
            if (keep[i][c] or forced[i][c]) and not (targets[c] > 0.0 and 0.0 < u[c] < m):
                _fail(f"close {t}: {ASSETS[c]} kept or forced with u = {u[c]!r}")
            if reasons[i] in ("band", "reset", "first") and not (keep[i][c] or forced[i][c]):
                if targets[c] > 0.0 and u[c] > 0.0 and u[c] < m:
                    _fail(f"close {t}: {ASSETS[c]} sent with u = {u[c]!r} < m")
        if reasons[i] == "band" and not any(
            abs(seen_w[t][c] - x) > lim and u[c] >= m for c, x, lim in step.coins
        ):
            _fail(f"close {t}: a band order without an out-of-band coin whose swap is big enough")
        if reasons[i] in ("band", "reset"):
            lim = step.limits
            if any(keep[i]):
                try:
                    check_targets(*nominal[i], **lim)
                except ValueError:
                    _fail(f"close {t}: a {reasons[i]} order's nominal targets fail check_targets")
            if any(forced[i]):
                kept_vec = tuple(seen_w[t][c] if forced[i][c] else targets[c] for c in range(_M))
                try:
                    check_targets(*kept_vec, **lim)
                except ValueError:
                    pass
                else:
                    _fail(f"close {t}: forced coins whose keeping passes check_targets")
    if orders and orders[-1] > n - 2:
        _fail("an order at the last close")
    if orders and orders[0] == 0:
        H.check_path(result, wait=p["wait"], first_buy_waits=p["first_buy_waits"])
    elif orders:
        _fail("orders without a first buy")


def _year(result: pd.DataFrame) -> float:
    times = result.index.asi8
    return H.YEAR_DAYS / H._span_days(times)


def min_metrics(result: pd.DataFrame, params: Mapping, costs) -> dict:
    """Section 8's new measures (READINGS_PINNED['measures']), from ``seen_value``, ``seen_weights``, the orders
    and the fill log (re-cuts are never in it)."""
    p = _params(params)
    a = result.attrs
    m = float(a["min_swap_usd"])
    targets = p["targets"]
    seen_v = np.asarray(a["seen_value"], dtype=float)
    seen_w = np.asarray(a["seen_weights"], dtype=float)
    orders = np.asarray(a["orders"], dtype=np.int64).tolist()
    k = len(orders)
    reasons = [str(r) for r in a["reasons"]]
    keep = np.asarray(a["order_keep"], dtype=bool).reshape(k, _M)
    forced = np.asarray(a["order_forced"], dtype=bool).reshape(k, _M)
    kept_n = sent_n = partial = first_kept = 0
    kept_usd = 0.0
    for i, t in enumerate(orders):
        u = [abs(targets[c] - seen_w[t, c]) * seen_v[t] for c in range(_M)]
        if reasons[i] == "first":
            first_kept += int(keep[i].sum())
            continue
        if reasons[i] not in ("band", "reset"):
            continue
        kept_here = [c for c in range(_M) if keep[i, c]]
        sent_here = [
            c for c in range(_M) if not keep[i, c] and targets[c] > 0.0 and u[c] > 0.0
        ]  # forced: sent
        kept_n += len(kept_here)
        sent_n += len(sent_here)
        kept_usd += math.fsum(u[c] for c in kept_here)
        partial += int(bool(kept_here) and bool(sent_here))
    fills = a["fills"]
    bar = fills["bar"].to_numpy(dtype=np.int64)
    asset = fills["asset"].to_numpy()
    usd = fills["usd"].to_numpy(dtype=float)
    cost = fills["cost"].to_numpy(dtype=float)
    gas = float(costs.gas_usd_per_trade)
    by = {t + 1: i for i, t in enumerate(orders)}
    kind = []
    for b, x in zip(bar.tolist(), asset.tolist(), strict=True):
        i = by[b]
        c = ASSETS.index(str(x))
        kind.append("forced" if forced[i, c] else reasons[i])
    kind = np.asarray(kind, dtype=object)
    year = _year(result)
    under = usd < m
    limit_small = (kind == "limit") & under
    forced_legs = kind == "forced"
    first_band_reset = np.isin(kind, ("first", "band", "reset"))

    def money(mask) -> dict:
        return {
            "legs": int(mask.sum()),
            "usd": math.fsum(usd[mask].tolist()),
            "fees_usd_per_year": year * math.fsum((cost[mask] - gas).tolist()),
            "gas_usd_per_year": year * gas * int(mask.sum()),
        }

    ls, fo = money(limit_small), money(forced_legs)
    below = len(a["below_min"])
    return {
        "min_swap_usd": m,
        "kept_swaps": kept_n,
        "kept_usd": kept_usd,
        "sent_swaps": sent_n,
        "held_back_share": kept_n / (kept_n + sent_n) if kept_n + sent_n else math.nan,
        "partial_rebalances": partial,
        "below_min": below,
        "below_min_per_year": year * below,
        "first_kept": first_kept,
        "forced_orders": int(forced.any(axis=1).sum()) if k else 0,
        "fills_under_min": int((first_band_reset & under).sum()),
        "limit_small_legs": ls["legs"],
        "limit_small_usd": ls["usd"],
        "limit_small_fees_usd_per_year": ls["fees_usd_per_year"],
        "limit_small_gas_usd_per_year": ls["gas_usd_per_year"],
        "forced_legs": fo["legs"],
        "forced_usd": fo["usd"],
        "forced_fees_usd_per_year": fo["fees_usd_per_year"],
        "forced_gas_usd_per_year": fo["gas_usd_per_year"],
    }


MIN_KEYS = (
    "min_swap_usd",
    "kept_swaps",
    "kept_usd",
    "sent_swaps",
    "held_back_share",
    "partial_rebalances",
    "below_min",
    "below_min_per_year",
    "first_kept",
    "forced_orders",
    "fills_under_min",
    "limit_small_legs",
    "limit_small_usd",
    "limit_small_fees_usd_per_year",
    "limit_small_gas_usd_per_year",
    "forced_legs",
    "forced_usd",
    "forced_fees_usd_per_year",
    "forced_gas_usd_per_year",
)


def acted(result: pd.DataFrame) -> bool:
    """Whether the minimum acted in a run: a kept or forced coin, or a close below the minimum (PLAN.md 4.5)."""
    a = result.attrs
    return bool(
        np.asarray(a["order_keep"], dtype=bool).any()
        or np.asarray(a["order_forced"], dtype=bool).any()
        or len(a["below_min"])
    )


def path_hash(result: pd.DataFrame) -> str:
    """SHA-256 (hex) of ``holdmix.path_hash`` and, in this order, the parts ``order_keep``, ``order_forced`` (one
    byte per order and coin, 0 or 1) and ``below_min`` (int64 little-endian), each as ``holdmix``'s parts are
    written (name, a zero byte, the 8-byte little-endian length, the bytes)."""
    a = result.attrs
    digest = hashlib.sha256()
    digest.update(H._part("holdmix", H.path_hash(result).encode()))
    digest.update(H._part("order_keep", np.asarray(a["order_keep"], dtype=bool).astype(np.uint8).tobytes()))
    digest.update(
        H._part("order_forced", np.asarray(a["order_forced"], dtype=bool).astype(np.uint8).tobytes())
    )
    digest.update(H._part("below_min", np.asarray(a["below_min"], dtype="<i8").tobytes()))
    return digest.hexdigest()


# ---------------------------------------------------------------------------------- rules B, A, C and D per setting


def at_setting(table: pd.DataFrame, book: float, cost: str) -> pd.DataFrame:
    """The rows at wallet size ``book`` and cost level ``cost``, relabelled as 5,000 USD 1x, so that ``holdmix``'s
    rules (which read their closeness at 5,000 USD 1x) read this setting (READINGS_PINNED['settings'])."""
    rows = table[(table["V"].to_numpy() == float(book)) & (table["cost"].to_numpy() == cost)]
    return rows.assign(V=REF_BOOK, cost="1x")


def _fix_c(rule_c: dict, book: float, cost: str) -> dict:
    out = {**rule_c, "book": float(book), "cost": cost}
    gas = rule_c.get("gas")
    if gas is not None:
        out["gas"] = {cap: {"usd": v["usd"], "pct": 100.0 * v["usd"] / book} for cap, v in gas.items()}
    return out


def decide_source_min(
    runs: pd.DataFrame,
    limit_only: pd.DataFrame,
    *,
    limit_only_bands: pd.DataFrame | None = None,
    books: Sequence[float] = BOOKS,
    costs: Sequence[str] = COST_LABELS,
) -> dict:
    """Rules B, A and C on one source's pool at each setting (V, k) (PLAN.md 9.1): ``settings[f"{V:g}/{k}"]`` holds
    ``N_star`` and ``rule_B`` per band, ``accept`` (``holdmix.acceptable`` at every band and finite cap), ``rule_A``
    and ``rule_C``, each ``holdmix``'s code on :func:`at_setting`'s rows."""
    sources = set(runs["source"]) | set(limit_only["source"])
    if len(sources) != 1:
        raise ValueError(f"decide_source_min needs one source's pool, got {sorted(sources)}")
    ref = H.REF_SETTING
    out = {"source": sources.pop(), "settings": {}}
    for cost in costs:
        for book in books:
            bundle = H.decide_source(
                at_setting(runs, book, cost),
                at_setting(limit_only, book, cost),
                limit_only_bands=None
                if limit_only_bands is None
                else at_setting(limit_only_bands, book, cost),
                books=(REF_BOOK,),
                costs=("1x",),
            )
            out["settings"][H._setting(book, cost)] = {
                "N_star": bundle["N_star"],
                "rule_B": bundle["rule_B"],
                "accept": {b: {c: v[ref] for c, v in caps.items()} for b, caps in bundle["accept"].items()},
                "rule_A": {**bundle["rule_A"][ref], "book": float(book), "cost": cost},
                "rule_C": _fix_c(bundle["rule_C"][ref], book, cost),
            }
    return out


def _larger(caps: Iterable[str]) -> str:
    caps = list(caps)
    if MISSING in caps:
        return MISSING
    return max(caps, key=H._cap_rank)


def _under_limit_v(stars: Mapping, accepted, n_up: str, books: Sequence[float]) -> dict:
    per_book = {}
    for book in books:
        cand = [
            b
            for b in BANDS
            if stars[book][b] in H.FINITE_CAPS and H._cap_rank(stars[book][b]) <= H._cap_rank(n_up)
        ]
        per_book[book] = H._narrowest({b: accepted(b, book) for b in cand})
    widest = H._widest(per_book.values())
    return {
        "b_star": widest,
        "cap": stars[REF_BOOK][widest] if widest in BANDS else None,
        "per_book": per_book,
    }


def robust_min(primary: Mapping, binance: Mapping, books: Sequence[float] = BOOKS) -> dict:
    """Rule D from two :func:`decide_source_min` bundles (Kraken, Binance), per wallet size
    (READINGS_PINNED['rule_D']). The keys of ``holdmix.robust`` hold the same values as there when every setting
    carries the 5,000 USD 1x closeness; ``N_star_by_book``, ``conflict_by_book`` and ``moved_by_book`` are the
    per-wallet-size additions."""
    sources = {"KRAKEN": primary, "BINANCE": binance}

    def own(s: str, book: float, c: str) -> Mapping:
        return sources[s]["settings"][H._setting(book, c)]

    stars = {
        book: {b: _larger(own(s, book, c)["N_star"][b] for s in sources for c in COST_LABELS) for b in BANDS}
        for book in books
    }

    def accepted(b, book):
        n = stars[book][b]
        if n not in H.FINITE_CAPS:
            return n if n == MISSING else False
        values = [own(s, book, c)["accept"][b][n]["acceptable"] for s in sources for c in COST_LABELS]
        return MISSING if MISSING in values else all(values)

    b_star = {book: H._narrowest({b: accepted(b, book) for b in BANDS}) for book in books}
    app = H._widest(b_star.values())
    k_ref, b_ref = own("KRAKEN", REF_BOOK, "1x")["rule_C"], own("BINANCE", REF_BOOK, "1x")["rule_C"]
    outcome, n_up, one_source = H._robust_outcome(k_ref, b_ref)
    tests, value = None, None
    if outcome == H.EVIDENCE:
        tests = {
            f"{s} {c}": H._value_test(
                own(s, REF_BOOK, c)["rule_C"]["I"][n_up], own(s, REF_BOOK, c)["rule_C"]["C"][n_up]
            )
            for s in sources
            for c in COST_LABELS
        }
        value = H.SUPPORTED if all(t == H.SUPPORTED for t in tests.values()) else H.WEAK
    s_ref = stars[REF_BOOK]
    held_back = (
        [b for b in BANDS if H._cap_rank(s_ref[b]) > H._cap_rank(n_up)] if outcome == H.EVIDENCE else None
    )
    conflict = H._conflict(s_ref, app, outcome, n_up)
    under = _under_limit_v(stars, accepted, n_up, books) if conflict is True else None
    conflict_by_book = {book: H._conflict(stars[book], b_star[book], outcome, n_up) for book in books}

    k_stars = {book: own("KRAKEN", book, "1x")["N_star"] for book in books}
    k_c = own("KRAKEN", REF_BOOK, "1x")["rule_C"]
    k_app = H._widest(own("KRAKEN", book, "1x")["rule_A"]["b_star"] for book in books)
    k_conflict = H._conflict(k_stars[REF_BOOK], k_app, k_c["outcome"], k_c["N_up"])
    k_under = None
    if k_conflict is True:
        k_under = _under_limit_v(
            k_stars,
            lambda b, book: own("KRAKEN", book, "1x")["rule_A"]["bands"][b]["acceptable"],
            k_c["N_up"],
            books,
        )
    primary_check = {"conflict": k_conflict, "under_limit": k_under}

    def own_value(s, c, what):
        if what == "outcome":
            r = own(s, REF_BOOK, "1x")["rule_C"]
            return H.outcome_label(r["outcome"], r["N_up"])
        if what == "value_test":
            return own(s, REF_BOOK, c)["rule_C"]["value_test"]
        if what == "app_default":
            return H._widest(own(s, book, c)["rule_A"]["b_star"] for book in books)
        return own(s, what, c)["rule_A"]["b_star"]

    def star_how(book, b):
        base = k_stars[book][b]
        how = []
        if any(own("BINANCE", book, c)["N_star"][b] != base for c in COST_LABELS):
            how.append("BINANCE")
        if own("KRAKEN", book, "2x")["N_star"][b] != base:
            how.append("KRAKEN 2x")
        return how

    rob_label = H.outcome_label(outcome, n_up)
    pri_label = H.outcome_label(k_c["outcome"], k_c["N_up"])
    compared = [
        *((f"N*({b})", k_stars[REF_BOOK][b], s_ref[b], star_how(REF_BOOK, b)) for b in BANDS),
        *(
            (f"b*({book:g})", own("KRAKEN", book, "1x")["rule_A"]["b_star"], b_star[book], book)
            for book in books
        ),
        ("app default", k_app, app, "app_default"),
        ("N_up", pri_label, rob_label, "outcome"),
        ("value test", k_c["value_test"], value, "value_test"),
        ("CONFLICT", k_conflict, conflict, ["rule D, from the values above"]),
        (
            "default under the limit",
            H._under_pair(k_under),
            H._under_pair(under),
            ["rule D, acceptable on both sources at both cost levels"],
        ),
    ]
    other_settings = (("KRAKEN", "2x"), ("BINANCE", "1x"), ("BINANCE", "2x"))
    moved = []
    for name, pv, rv, how in compared:
        if pv == rv:
            continue
        if not isinstance(how, list):
            base = own_value("KRAKEN", "1x", how)
            how = [f"{s} {c}" for s, c in other_settings if own_value(s, c, how) != base]
        moved.append({"value": name, "primary": pv, "robust": rv, "settings": how})
    if one_source:
        moved.append(
            {
                "value": "N_up",
                "primary": pri_label,
                "robust": rob_label,
                "settings": ["one source NO EVIDENCE"],
            }
        )
    moved_by_book = [
        {
            "value": f"N*({b}) at {book:g}",
            "primary": k_stars[book][b],
            "robust": stars[book][b],
            "settings": star_how(book, b),
        }
        for book in books
        if book != REF_BOOK
        for b in BANDS
        if k_stars[book][b] != stars[book][b]
    ]
    values = [*(x for book in books for x in stars[book].values()), *b_star.values(), app, outcome]
    label = MISSING if MISSING in values else (H.NOT_ROBUST if moved or moved_by_book else H.ROBUST)
    band, cap = H._headline_of(app, s_ref)
    return {
        "N_star": s_ref,
        "b_star": b_star,
        "app_default": app,
        "flag": NO_BAND_FLAG if app == NO_BAND else None,
        "outcome": outcome,
        "N_up": n_up,
        "outcome_label": H.outcome_label(outcome, n_up, value),
        "one_source_no_evidence": one_source,
        "value_tests": tests,
        "value_test": value,
        "held_back": held_back,
        "conflict": conflict,
        "under_limit": under,
        "primary_check": primary_check,
        "headline": {"band": band, "cap": "none" if cap == MORE_THAN_8 else cap},
        "label": label,
        "moved": moved,
        "status": H.STATUS,
        "N_star_by_book": stars,
        "conflict_by_book": conflict_by_book,
        "moved_by_book": moved_by_book,
    }


def descriptions_min(
    runs: pd.DataFrame, limit_only: pd.DataFrame, *, limit_only_bands: pd.DataFrame | None = None
) -> dict:
    """HMC section 9's descriptions per source (READINGS_PINNED['descriptions']): ``other_reading`` (rule B and
    rule A at 5,000 USD 1x on the other first-buy reading's pool), ``limit_readings`` (:func:`decide_source_min` on
    the 12 mixes with s >= 0.42 and on the 20 with s <= 0.58), ``years`` and ``non_overlapping`` (rule B's extra_out
    statistics at 5,000 USD 1x by window start year and on the windows 0, 12, 24, 36, 48)."""
    out = {}
    for source in [s for s in SOURCES if s in set(runs["source"])]:
        lab = H.pool(runs, source)
        lo = H.limit_only_pool(limit_only, source)
        lob = None if limit_only_bands is None else H.limit_only_pool(limit_only_bands, source)
        other = H.pool(runs, source, reading="other")
        other_reading = None
        if (other["reading"].to_numpy() == "other").any():
            stars = {b: H.cap_for_band(other, b)["N_star"] for b in BANDS}
            other_reading = {"N_star": stars, "rule_A": H.default_band(other, stars, REF_BOOK, "1x")}
        readings = {}
        for name, keep in (
            ("cash", lambda s: s >= H.CASH_READING_MIN_S),
            ("together", lambda s: s <= H.TOGETHER_READING_MAX_S),
        ):
            kept = H._subset(lab, keep)
            readings[name] = {
                "mixes": len(set(zip(kept["s"], kept["f"], strict=True))),
                "decisions": decide_source_min(
                    kept, H._subset(lo, keep), limit_only_bands=None if lob is None else H._subset(lob, keep)
                ),
            }
        years, non_overlapping = {}, {}
        for b in BANDS:
            extra = H.extra_out(lab, b)
            if extra is None:
                years[b] = non_overlapping[b] = MISSING
                continue
            k = extra.index.get_level_values("window").to_numpy()
            years[b] = {
                int(y): H._extra_stats(extra[2017 + k // 12 == y]) for y in sorted(set(2017 + k // 12))
            }
            chosen = np.isin(k, H.NON_OVERLAPPING)
            non_overlapping[b] = H._extra_stats(extra[chosen]) if chosen.any() else None
        out[source] = {
            "other_reading": other_reading,
            "limit_readings": readings,
            "years": years,
            "non_overlapping": non_overlapping,
            "non_overlapping_windows": sorted(set(lab["window"]) & set(H.NON_OVERLAPPING)),
        }
    return out


# -------------------------------------------------------------------------------- sections 9.2-9.3 and 12.5


def _app_rank(cap: str) -> int:
    return len(APP_CAPS) if cap == MORE_THAN_8 else APP_CAPS.index(cap)


def app_cap(rows: pd.DataFrame, band) -> dict:
    """PLAN.md 9.2 at one source's pool at one (V, k) (``rows``): for each cap 1, 2, 4, 8 the median and 90th
    percentile of extra_out = D_out(N) - D_out(none) over the pairs, passing at <= 7 and <= 30 days; ``N_app`` the
    smallest passing cap with every looser one passing, "more than 8" when 8 fails, MISSING on a failed run."""
    band = float(band)
    r = rows[(rows["b"].to_numpy() == band) & rows["cap"].isin(APP_LABELS).to_numpy()]
    if r.empty:
        raise ValueError(f"no runs at band {band!r} and the caps {APP_LABELS}")
    if H._failed(r):
        return {"band": band, "N_app": MISSING, "pairs": None, "caps": None}
    if r[[*PAIR, "cap"]].duplicated().any():
        raise ValueError("the rows hold two runs for one pair and cap")
    table = r.pivot(index=list(PAIR), columns="cap", values="out_days_per_year")
    if set(table.columns) != set(APP_LABELS) or table.isna().to_numpy().any():
        raise ValueError(f"every pair needs one run at each cap {APP_LABELS}")
    caps = {}
    for cap in APP_CAPS:
        x = (table[cap] - table["none"]).to_numpy(dtype=float)
        median, p90 = float(np.median(x)), float(np.percentile(x, 90))
        caps[cap] = {
            "median": median,
            "p90": p90,
            "passes": median <= H.EXTRA_OUT_MEDIAN and p90 <= H.EXTRA_OUT_P90,
        }
    best = None
    for cap in reversed(APP_CAPS):
        if not caps[cap]["passes"]:
            break
        best = cap
    return {"band": band, "N_app": MORE_THAN_8 if best is None else best, "pairs": len(table), "caps": caps}


def _pool_all(runs: pd.DataFrame) -> pd.DataFrame:
    """Both sources' rolling grid runs of the lab's reading without a reset."""
    return runs[
        (runs["scope"].to_numpy() == "rolling")
        & (runs["comparator"].to_numpy() == "grid")
        & (runs["reading"].to_numpy() == "lab")
        & runs["R"].isna().to_numpy()
    ]


def _at(pool: pd.DataFrame, source: str, book: float, cost: str) -> pd.DataFrame:
    return pool[
        (pool["source"].to_numpy() == source)
        & (pool["V"].to_numpy() == float(book))
        & (pool["cost"].to_numpy() == cost)
    ]


def _medians(rows: pd.DataFrame) -> dict:
    if rows.empty:
        raise ValueError("no runs to take a median of")
    if H._failed(rows):
        return {"rate_median": None, "fees_median": None, "acceptable": MISSING}
    rate = float(np.median(rows["rebalances_per_30d"].to_numpy(dtype=float)))
    fees = float(np.median(rows["fees_pct_per_year"].to_numpy(dtype=float)))
    return {"rate_median": rate, "fees_median": fees, "acceptable": rate <= RATE_MAX and fees <= FEE_MAX}


def app_rule(
    runs: pd.DataFrame, limit, *, brackets: Mapping = BRACKETS, bands: Sequence[float] = OFFERED_BANDS
) -> dict:
    """PLAN.md 9.3 for each wallet-size bracket, from the runs table (both sources' rolling grid runs of the lab's
    reading without a reset are read; ``limit`` = L as read, e.g. 2). Per bracket: ``N_G`` per offered band (the
    largest :func:`app_cap` over both sources, both cost levels and the bracket's wallet sizes), ``eligible``
    (N_G a number <= L), ``acceptable`` at each (source, V, k) for every eligible band (median rebalances a month
    <= RATE_MAX and median customer fees <= FEE_MAX at (b, N_G(b))), the ``default`` (robust; else the fallback at
    1x; else NO BAND MET THE CONDITIONS with 0.50 reported), its ``margin`` (fees at 2x per (source, V) and the fee
    headroom) and MISSING per READINGS_PINNED['app_rule_missing']."""
    if isinstance(limit, bool) or not isinstance(limit, numbers.Integral) or str(int(limit)) not in APP_CAPS:
        raise ValueError(f"limit must be one of the caps {APP_CAPS} as an integer, got {limit!r}")
    lim = str(int(limit))
    pool = _pool_all(runs)
    bands = tuple(float(b) for b in sorted(bands, reverse=True))  # widest first
    out = {}
    for name, books in brackets.items():
        settings = [(s, float(book), c) for s in SOURCES for book in books for c in COST_LABELS]
        caps = {
            b: {f"{s} {book:g} {c}": app_cap(_at(pool, s, book, c), b)["N_app"] for s, book, c in settings}
            for b in bands
        }
        n_g = {b: _larger_app(caps[b].values()) for b in bands}
        eligible = {
            b: n_g[b] in APP_CAPS and _app_rank(n_g[b]) <= _app_rank(lim) if n_g[b] != MISSING else MISSING
            for b in bands
        }
        acc = {}
        for b in bands:
            if eligible[b] is True:
                acc[b] = {}
                for s, book, c in settings:
                    rows = _at(pool, s, book, c)
                    acc[b][f"{s} {book:g} {c}"] = _medians(
                        rows[(rows["b"].to_numpy() == b) & (rows["cap"].to_numpy() == n_g[b])]
                    )
        entry = {
            "wallets": [float(x) for x in books],
            "N_app": caps,
            "N_G": n_g,
            "eligible": eligible,
            "acceptable": acc,
        }

        def chain(costs: Sequence[str], acc=acc, eligible=eligible):
            best = NO_BAND
            for b in bands:
                if eligible[b] is not True:
                    continue
                values = [v["acceptable"] for key, v in acc[b].items() if key.split()[-1] in costs]
                if MISSING in values:
                    return MISSING
                if not all(values):
                    break
                best = b
            return best

        default = {"band": MISSING, "cap": MISSING, "label": MISSING}
        fallback_used = False
        if MISSING not in n_g.values():
            got = chain(COST_LABELS)
            label = ROBUST_LABEL
            if got == NO_BAND:
                got, fallback_used, label = chain(("1x",)), True, FALLBACK_LABEL
            if got == MISSING:
                default = {"band": MISSING, "cap": MISSING, "label": MISSING}
            elif got == NO_BAND:
                default = {"band": NO_BAND, "cap": None, "label": NO_BAND_FLAG}
            else:
                default = {"band": got, "cap": n_g[got], "label": label}
        entry["default"] = default
        entry["fallback_used"] = fallback_used
        entry["margin"] = (
            _margin(pool, books, default["band"], default["cap"]) if default["band"] in bands else None
        )
        reported = None
        if default["band"] == NO_BAND:
            wide = max(bands)
            cap = "none" if n_g[wide] == MORE_THAN_8 else n_g[wide]
            reported = {"band": wide, "cap": cap, "fees": _fees(pool, books, wide, cap)}
        entry["reported"] = reported
        out[name] = entry
    return out


def _larger_app(caps: Iterable[str]) -> str:
    caps = list(caps)
    if MISSING in caps:
        return MISSING
    return max(caps, key=_app_rank)


def _fees(pool: pd.DataFrame, books, band: float, cap: str) -> dict:
    out = {}
    for c in COST_LABELS:
        for s in SOURCES:
            for book in books:
                rows = _at(pool, s, book, c)
                rows = rows[(rows["b"].to_numpy() == band) & (rows["cap"].to_numpy() == cap)]
                out[f"{s} {float(book):g} {c}"] = (
                    None
                    if rows.empty or H._failed(rows)
                    else float(np.median(rows["fees_pct_per_year"].to_numpy(dtype=float)))
                )
    return out


def _margin(pool: pd.DataFrame, books, band: float, cap: str) -> dict:
    """A default's margin (PLAN.md 9.3): its median customer fees at 2x at each (source, V) of the bracket, and the
    fee headroom FEE_MAX over its highest median customer fees at 1x across them."""
    fees = _fees(pool, books, band, cap)
    at_1x = [v for key, v in fees.items() if key.endswith(" 1x")]
    worst = None if None in at_1x else max(at_1x)
    return {
        "fees_2x": {key[:-3]: v for key, v in fees.items() if key.endswith(" 2x")},
        "fees_1x_highest": worst,
        "fee_headroom": None if worst is None else (math.inf if worst == 0.0 else FEE_MAX / worst),
    }


_SOURCE_ORDER = {s: i for i, s in enumerate(SOURCES)}
_COST_ORDER = {c: i for i, c in enumerate(COST_LABELS)}
_SCOPE_ORDER = {"rolling": 0, "full": 1}


def _ordered(rows: pd.DataFrame) -> pd.DataFrame:
    """Rows in 12.5's order (READINGS_PINNED['label_order'])."""
    keys = {
        "_k0": rows["source"].map(_SOURCE_ORDER).to_numpy(),
        "_k1": rows["V"].to_numpy(dtype=float),
        "_k2": rows["cost"].map(_COST_ORDER).to_numpy(),
        "_k3": rows["scope"].map(_SCOPE_ORDER).to_numpy(),
        "_k4": rows["window"].to_numpy(),
        "_k5": rows["R"].fillna(-1.0).to_numpy(dtype=float),
        "_k6": rows["b"].fillna(np.inf).to_numpy(dtype=float),
        "_k7": rows["cap"].map({c: i for i, c in enumerate(APP_LABELS)}).fillna(len(APP_LABELS)).to_numpy(),
    }
    return rows.assign(**keys).sort_values(list(keys), kind="stable").drop(columns=list(keys))


def _worst_fall(rows: pd.DataFrame) -> dict | None:
    if rows.empty or H._failed(rows):
        return None
    rows = _ordered(rows)
    fall = -rows["max_drawdown"].to_numpy(dtype=float)
    i = int(np.argmax(fall))
    run = rows.iloc[i]
    return {"fall": float(fall[i]), "run_id": run.get("run_id"), "runs": len(rows)}


def risk_labels(runs: pd.DataFrame, budget, *, limit_only: pd.DataFrame | None = None) -> list[dict]:
    """PLAN.md 12.5 per mix of ``runs`` (the lab's reading, comparator grid): the label number F = the largest fall
    (-max_drawdown) over the offered bands and caps (1, 2, 4, 8, none), rolling windows and full runs (no reset and
    the yearly one), both sources, every wallet size of :data:`WALLETS` and both cost levels, with the run that gave
    it (the first in READINGS_PINNED['label_order']); ``fall_1x`` the same at 1x only; ``label`` Steady when F <=
    ``budget`` (a fraction as read; exactly the budget fits), "Balanced or Bold" otherwise, MISSING when the budget is
    None or a run of the pool failed. With ``limit_only`` (the limit-only runs), each mix's limit-only worst fall
    over the same sources, windows, wallet sizes and cost levels (a description)."""
    if budget is not None and (
        isinstance(budget, bool) or not isinstance(budget, numbers.Real) or not math.isfinite(budget)
    ):
        raise ValueError(f"budget must be a number or None, got {budget!r}")
    base = runs[
        (runs["comparator"].to_numpy() == "grid")
        & (runs["reading"].to_numpy() == "lab")
        & runs["b"].isin(OFFERED_BANDS).to_numpy()
        & runs["cap"].isin(APP_LABELS).to_numpy()
        & runs["V"].isin(WALLETS).to_numpy()
    ]
    out = []
    for s, f in H.MIXES:
        rows = base[(base["s"].to_numpy() == s) & (base["f"].to_numpy() == f)]
        if rows.empty:
            continue
        worst = _worst_fall(rows)
        worst_1x = _worst_fall(rows[rows["cost"].to_numpy() == "1x"])
        if worst is None or budget is None:
            label = MISSING
        else:
            label = STEADY if worst["fall"] <= budget else NOT_STEADY
        entry = {
            "s": s,
            "f": f,
            "label": label,
            "fall": None if worst is None else worst["fall"],
            "run_id": None if worst is None else worst["run_id"],
            "runs": len(rows),
            "fall_1x": None if worst_1x is None else worst_1x["fall"],
            "run_id_1x": None if worst_1x is None else worst_1x["run_id"],
            "budget": budget,
        }
        if limit_only is not None:
            lo = limit_only[
                (limit_only["comparator"].to_numpy() == "limit-only")
                & (limit_only["s"].to_numpy() == s)
                & (limit_only["f"].to_numpy() == f)
                & limit_only["V"].isin(WALLETS).to_numpy()
            ]
            lw = _worst_fall(lo)
            entry["limit_only_fall"] = None if lw is None else lw["fall"]
            entry["limit_only_run_id"] = None if lw is None else lw["run_id"]
        out.append(entry)
    return out
