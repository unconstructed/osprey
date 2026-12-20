"""blend-steady: an equal-weight blend of published signals on a Steady BTC / ETH / USDC wallet.

Scouting and study code for ``research/blend-steady/PLAN.md``. The decision is plain Python with no Nautilus
import (owner's option B): :func:`monday_targets` turns closes up to each Monday into a target vector, and
:func:`run_targets` applies the trading band and the limit fix through ``portfolio._simulate``'s decision hook, so
``nautilus_portfolio.run(blend_backtest, ...)`` runs the very same decisions on NautilusTrader.

Section numbers refer to the plan.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .portfolio import _breach_test, _prepare, _simulate, check_targets

LOOKBACKS = (28, 91, 182, 364)  # trend lookbacks in rows (section 4 step 1)
TILT_LOOKBACK = 91
TILT_LEAD, TILT_LAG = 1.25, 0.75
VOL_WINDOW = 60
BASE = 0.39  # half of 0.78 = 1 - min_cash - h (section 4 step 4)
BAND = 0.05
ACTIVE_ROW = 365  # rows < 365 hold all USDC (section 4 step 7)
WEEKDAY = 0  # Monday 00:00 UTC close, the bar of Sunday (as trend.py)
HEADROOM = 0.02
TAUS = (0.30, 0.40, 0.50, 0.65, 0.80)
FOLD0_TAU = 0.50
CROWD_FACTOR = 0.5
VARIANTS = ("blend", "trend", "tilt", "vol")


@dataclass(frozen=True)
class Order:
    """A Monday's decision: the target vector (BTC, ETH) and the trend scores it came from."""

    targets: tuple[float, float]
    trend: tuple[float, float]


def _closes(bars: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    return (
        bars[("BTC", "close")].to_numpy(dtype=float),
        bars[("ETH", "close")].to_numpy(dtype=float),
    )


def trend_score(c: np.ndarray, t: int) -> float:
    """T = 1/4 x #{L in LOOKBACKS: c[t] > c[t - L]} (strict); a lookback before row 0 counts as no."""
    return 0.25 * sum(1 for lb in LOOKBACKS if t - lb >= 0 and c[t] > c[t - lb])


def tilts(cb: np.ndarray, ce: np.ndarray, t: int) -> tuple[float, float]:
    """Leader 1.25, other 0.75, by the 91-row return; a tie (or too little history) gives 1.0 each."""
    if t - TILT_LOOKBACK < 0:
        return 1.0, 1.0
    rb = cb[t] / cb[t - TILT_LOOKBACK] - 1.0
    re = ce[t] / ce[t - TILT_LOOKBACK] - 1.0
    if rb > re:
        return TILT_LEAD, TILT_LAG
    if re > rb:
        return TILT_LAG, TILT_LEAD
    return 1.0, 1.0


def basket_sigma(cb: np.ndarray, ce: np.ndarray, t: int) -> float:
    """Annualised sample sd (ddof 1) of the 50/50 basket's VOL_WINDOW daily log returns ending at close t;
    NaN with too little history."""
    if t - VOL_WINDOW < 0:
        return math.nan
    rb = cb[t - VOL_WINDOW + 1 : t + 1] / cb[t - VOL_WINDOW : t] - 1.0
    re = ce[t - VOL_WINDOW + 1 : t + 1] / ce[t - VOL_WINDOW : t] - 1.0
    lr = np.log1p(0.5 * rb + 0.5 * re)
    mean = math.fsum(lr.tolist()) / VOL_WINDOW
    var = math.fsum(((lr - mean) ** 2).tolist()) / (VOL_WINDOW - 1)
    return math.sqrt(var) * math.sqrt(365.0)


def vol_scale(sigma: float, tau: float) -> float:
    """v = min(1, tau / sigma); sigma 0 (or unknown) gives 1."""
    if not math.isfinite(sigma) or sigma <= 0.0:
        return 1.0
    return min(1.0, tau / sigma)


def _check(tau: float, variant: str) -> None:
    if variant not in VARIANTS:
        raise ValueError(f"variant must be one of {VARIANTS}, got {variant!r}")
    if isinstance(tau, bool) or not isinstance(tau, (int, float)) or not math.isfinite(tau) or tau <= 0.0:
        raise ValueError(f"tau must be a positive finite number, got {tau!r}")


def monday_targets(
    bars: pd.DataFrame, tau: float, variant: str = "blend", crowd: np.ndarray | None = None
) -> dict[int, Order]:
    """{row: Order} for every Monday close (rows in 0..n-1), from closes up to that row only (section 4).

    ``crowd`` (C1, section 7): an (n, 2) boolean array; True halves that coin's target at that close."""
    _check(tau, variant)
    cb, ce = _closes(bars)
    n = len(bars)
    if crowd is not None:
        crowd = np.asarray(crowd, dtype=bool)
        if crowd.shape != (n, 2):
            raise ValueError(f"crowd must be an ({n}, 2) boolean array, got shape {crowd.shape}")
    out: dict[int, Order] = {}
    for t in np.flatnonzero(bars.index.day_of_week == WEEKDAY).tolist():
        if t < ACTIVE_ROW:
            out[t] = Order((0.0, 0.0), (0.0, 0.0))
            continue
        tb, te = trend_score(cb, t), trend_score(ce, t)
        kb, ke = tilts(cb, ce, t)
        v = vol_scale(basket_sigma(cb, ce, t), tau)
        if variant == "blend":
            w = (BASE * tb * kb * v, BASE * te * ke * v)
        elif variant == "trend":
            w = (BASE * tb, BASE * te)
        elif variant == "tilt":
            w = (BASE * kb, BASE * ke)
            tb = te = 1.0  # no trend score: only the band orders
        else:
            w = (BASE * v, BASE * v)
            tb = te = 1.0
        if crowd is not None:
            w = (w[0] * (CROWD_FACTOR if crowd[t, 0] else 1.0), w[1] * (CROWD_FACTOR if crowd[t, 1] else 1.0))
        out[t] = Order((float(w[0]), float(w[1])), (tb, te))
    return out


def run_targets(
    bars: pd.DataFrame, orders: Mapping[int, Order], limits: Mapping, costs=None, band: float = BAND
) -> pd.DataFrame:
    """Steps 5 and 6: at a Monday row, order when some coin is more than ``band`` off its target (strict) or the
    trend scores changed since the last order; at any close, a broken limit re-orders the last targets."""
    costs = _prepare(bars, costs)
    min_cash, max_coin = limits["min_cash"], limits["max_coin"]
    for o in orders.values():
        check_targets(*o.targets, min_cash=min_cash, max_coin=max_coin, headroom=HEADROOM)
    breached = _breach_test(min_cash, max_coin)
    state: dict = {"last": None, "trend": None}

    def decide(t: int, w):
        o = orders.get(t)
        if o is not None:
            off = abs(o.targets[0] - w[0]) > band or abs(o.targets[1] - w[1]) > band
            if off or o.trend != state["trend"]:
                state["last"], state["trend"] = o.targets, o.trend
                return o.targets
        if state["last"] is not None and breached(w):
            return state["last"]
        return None

    return _simulate(bars, costs, decide)


def blend_backtest(params: Mapping, bars: pd.DataFrame, costs=None, *, limits: Mapping, crowd=None) -> pd.DataFrame:
    """BacktestFn: ``params`` = {"tau": float, "variant": one of VARIANTS (default "blend")}."""
    extra = set(params) - {"tau", "variant"}
    if extra or "tau" not in params:
        raise ValueError(f"params must hold tau (and optionally variant), got {sorted(params)}")
    orders = monday_targets(bars, params["tau"], params.get("variant", "blend"), crowd)
    return run_targets(bars, orders, limits, costs)


def rotate(orders: Mapping[int, Order], start_row: int, end_row: int, u: int) -> dict[int, Order]:
    """E1's null: the Monday orders at rows in [start_row, end_row) rotated by u places (order j takes the
    decision of order j - u, circularly); rows outside keep their own."""
    rows = sorted(r for r in orders if start_row <= r < end_row)
    w = len(rows)
    out = dict(orders)
    for j, r in enumerate(rows):
        out[r] = orders[rows[(j - u) % w]]
    return out


def crowd_flags(funding_7d: np.ndarray, known: np.ndarray, closes: pd.DatetimeIndex, window_days: int = 365) -> np.ndarray:
    """C1: True at close t when the coin's 7-day mean funding at t is above the 90th percentile (linear) of its own
    7-day means at the closes of the ``window_days`` days before t; False without a full year of history."""
    out = np.zeros(len(closes), dtype=bool)
    vals = np.asarray(funding_7d, dtype=float)
    ok = np.asarray(known, dtype=bool) & np.isfinite(vals)
    for t in range(len(closes)):
        if not ok[t]:
            continue
        lo = closes[t] - pd.Timedelta(days=window_days)
        past = (closes >= lo) & (closes < closes[t]) & ok
        if past.sum() < window_days - 1:
            continue
        out[t] = vals[t] > np.percentile(vals[past], 90)
    return out
