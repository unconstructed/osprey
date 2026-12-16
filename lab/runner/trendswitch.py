"""The trend switch for stocks (study S1, ``research/trend-switch-stocks/PLAN.md`` sections 4-5 and M2).

**The decision** (plain Python, no Nautilus import: the owner's option B). On a panel of ``MKT`` (stocks) and
``TBILL`` (T-bills), at each check close t with S_t the market's close and A_t the mean of its last L closes (t
included): state "out" starts when S_t < A_t (1 - b) while "in"; state "in" starts when S_t > A_t (1 + b) while
"out". Before row L - 1 the state is "in". The stock target is s_t = w ("in") or w (1 - f) ("out"), T-bills 1 - s_t.

**The orders** (:func:`run_shares`, M2 item 2): close 0 orders the targets; a close orders the full target vector
when s_t differs from the last ordered stock target, or when it is the last close of a calendar month and the stock
weight is more than :data:`DRIFT` off s_t. A decision at close t fills at the next bar (the next close for
close-only bars). The orders run on ``portfolio._simulate``, so ``nautilus_portfolio.run`` runs this same decision
on NautilusTrader.

Check closes (:func:`check_mask`): every close (``daily``), the last close of each ISO week (``weekly``) or of each
calendar month (``monthly``), by the New York date. A close is the last of its week or month when the next row is in
another one (the trading calendar is known in advance); the last row counts as one.

Also here, for the study's gates: per-window worst falls, the whipsaw share, monthly regimes and the after-tax
estimate. Scouting on the reference engine; the study's counted runs go through ``nautilus_portfolio.run``.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd

from lab.costs.stocks import StockCosts
from lab.runner.portfolio import _simulate, validate_mix_panel  # noqa: F401 - _simulate is swapped by Nautilus
from lab.validation.montecarlo import max_drawdown

ASSETS = ("MKT", "TBILL")
CHECKS = ("daily", "weekly", "monthly")
DRIFT = 0.05
CLOSE_TZ = "America/New_York"
PARAMS = frozenset({"lookback", "band", "move", "check", "stock"})


def check_params(params: Mapping) -> dict:
    """The rule's params (``ValueError`` otherwise): ``lookback`` int >= 2, ``band`` in [0, 0.5], ``move`` (f) in
    [0, 1], ``check`` one of :data:`CHECKS`, ``stock`` (w, default 1.0) in [0, 1]."""
    if not isinstance(params, Mapping):
        raise ValueError(f"params must be a mapping, got {params!r}")
    unknown = sorted(set(params) - PARAMS)
    if unknown:
        raise ValueError(f"unknown params {unknown}")
    missing = sorted({"lookback", "band", "move", "check"} - set(params))
    if missing:
        raise ValueError(f"missing params {missing}")
    lookback = params["lookback"]
    if isinstance(lookback, bool) or not isinstance(lookback, (int, np.integer)) or lookback < 2:
        raise ValueError(f"lookback must be an int >= 2, got {lookback!r}")
    out = {"lookback": int(lookback), "check": params["check"]}
    if out["check"] not in CHECKS:
        raise ValueError(f"check must be one of {CHECKS}, got {out['check']!r}")
    for key, high, default in (("band", 0.5, None), ("move", 1.0, None), ("stock", 1.0, 1.0)):
        value = params.get(key, default)
        if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
            raise ValueError(f"{key} must be a number, got {value!r}")
        value = float(value)
        if not (math.isfinite(value) and 0.0 <= value <= high):
            raise ValueError(f"{key} must be in [0, {high}], got {value!r}")
        out[key] = value
    return out


def _periods(index: pd.DatetimeIndex, check: str) -> np.ndarray:
    local = pd.DatetimeIndex(index).tz_convert(CLOSE_TZ)
    if check == "weekly":
        iso = local.isocalendar()
        return (iso["year"].to_numpy(np.int64) * 100 + iso["week"].to_numpy(np.int64))
    return local.year.to_numpy(np.int64) * 100 + local.month.to_numpy(np.int64)


def check_mask(index: pd.DatetimeIndex, check: str) -> np.ndarray:
    """Boolean mask of the check closes (module docstring)."""
    n = len(index)
    if check == "daily":
        return np.ones(n, dtype=bool)
    period = _periods(index, check)
    last = np.ones(n, dtype=bool)
    last[:-1] = period[1:] != period[:-1]
    return last


def month_ends(index: pd.DatetimeIndex) -> np.ndarray:
    """The last close of each calendar month (New York date); the last row counts as one."""
    return check_mask(index, "monthly")


def moving_average(close: np.ndarray, lookback: int) -> np.ndarray:
    """A_t: the mean of closes t - L + 1 .. t (each window summed on its own, ``math.fsum``); NaN before row L - 1."""
    close = np.asarray(close, dtype=float)
    out = np.full(len(close), np.nan)
    for t in range(lookback - 1, len(close)):
        out[t] = math.fsum(close[t - lookback + 1 : t + 1]) / lookback
    return out


def states(close: np.ndarray, lookback: int, band: float, checks: np.ndarray) -> np.ndarray:
    """1 ("in") or 0 ("out") at each close (module docstring)."""
    avg = moving_average(close, lookback)
    out = np.ones(len(close), dtype=np.int8)
    state = 1
    for t in range(len(close)):
        if checks[t] and not math.isnan(avg[t]):
            if state == 1 and close[t] < avg[t] * (1.0 - band):
                state = 0
            elif state == 0 and close[t] > avg[t] * (1.0 + band):
                state = 1
        out[t] = state
    return out


def share_path(params: Mapping, bars: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """(the stock target s_t at each close, the states) for ``params`` on a ``MKT``/``TBILL`` panel."""
    p = check_params(params)
    _check_panel(bars)
    close = bars[("MKT", "close")].to_numpy(dtype=float)
    z = states(close, p["lookback"], p["band"], check_mask(bars.index, p["check"]))
    s = np.where(z == 1, p["stock"], p["stock"] * (1.0 - p["move"]))
    return s, z


def _check_panel(bars: pd.DataFrame) -> None:
    if validate_mix_panel(bars) != ASSETS:
        raise ValueError(f"the panel's assets must be {ASSETS}")


def run_shares(shares: Sequence[float], bars: pd.DataFrame, costs: StockCosts | None = None) -> pd.DataFrame:
    """Run a stock-target path with the order rule of the module docstring. ``attrs``: the engine's, plus
    ``shares``, ``order_rows`` and ``order_shares`` (the stock target of each order, in row order)."""
    _check_panel(bars)
    shares = np.asarray(shares, dtype=float)
    if shares.shape != (len(bars),) or not (np.isfinite(shares).all() and (shares >= 0).all() and (shares <= 1).all()):
        raise ValueError("shares must be one number in [0, 1] per row")
    costs = StockCosts.from_yaml() if costs is None else costs
    ends = month_ends(bars.index)
    ordered: list[tuple[int, float]] = []

    def decide(t: int, w: tuple) -> tuple | None:
        s = float(shares[t])
        if not ordered or s != ordered[-1][1] or (ends[t] and abs(w[0] - s) > DRIFT):
            ordered.append((t, s))
            return (s, 1.0 - s)
        return None

    result = _simulate(bars, costs, decide)
    result.attrs["shares"] = shares
    result.attrs["order_rows"] = np.array([t for t, _ in ordered], dtype=np.int64)
    result.attrs["order_shares"] = np.array([s for _, s in ordered], dtype=float)
    return result


def trend_switch(params: Mapping, bars: pd.DataFrame, costs: StockCosts | None = None) -> pd.DataFrame:
    """The rule as a ``BacktestFn`` (``costs`` None reads ``config/costs_stocks.yaml``). ``attrs`` adds ``states``."""
    s, z = share_path(params, bars)
    result = run_shares(s, bars, costs)
    result.attrs["states"] = z
    return result


# ---- measures for the gates (PLAN section 8 and M2) ----


def window_drawdown(ret: pd.Series, start, end) -> float:
    """Worst fall (<= 0) of ``cumprod(1 + ret)`` over the rows dated start .. end (New York dates, inclusive), the
    window's first close a peak. NaN when the window holds no row."""
    dates = pd.DatetimeIndex(ret.index).tz_convert(CLOSE_TZ).tz_localize(None).normalize()
    keep = (dates >= pd.Timestamp(start)) & (dates <= pd.Timestamp(end))
    if not keep.any():
        return float("nan")
    return max_drawdown(np.concatenate([[0.0], ret.to_numpy(dtype=float)[keep]]))


def whipsaw_share(order_rows: Sequence[int], order_shares: Sequence[float], index: pd.DatetimeIndex,
                  days: int = 30) -> tuple[int, int]:
    """(buy-backs, those followed by a sale within ``days`` calendar days). A buy-back is an order raising the stock
    target above the previous order's; a sale is an order lowering it (M2 item 12). Drift orders (same target) are
    neither."""
    rows, targets = list(order_rows), list(order_shares)
    buys = whipsaws = 0
    for i in range(1, len(rows)):
        if targets[i] > targets[i - 1]:
            buys += 1
            limit = index[rows[i]] + pd.Timedelta(days=days)
            for j in range(i + 1, len(rows)):
                if index[rows[j]] > limit:
                    break
                if targets[j] < targets[j - 1]:
                    whipsaws += 1
                    break
    return buys, whipsaws


def month_regimes(market_ret: pd.Series, threshold: float = 0.02) -> pd.Series:
    """Each row's regime by its calendar month's market return (New York dates): 'bull' (> threshold), 'bear'
    (< -threshold) or 'sideways'."""
    local = pd.DatetimeIndex(market_ret.index).tz_convert(CLOSE_TZ)
    key = local.year * 100 + local.month
    growth = (1.0 + market_ret).groupby(key).prod() - 1.0
    label = growth.map(lambda g: "bull" if g > threshold else ("bear" if g < -threshold else "sideways"))
    return pd.Series(label.reindex(key).to_numpy(), index=market_ret.index)


def regime_shares(ret: pd.Series, regimes: pd.Series) -> dict:
    """Each regime's share of the total log return (``log1p`` summed); NaN shares when the total is not positive."""
    logs = np.log1p(ret.to_numpy(dtype=float))
    total = math.fsum(logs)
    out = {}
    for name in ("bull", "bear", "sideways"):
        part = math.fsum(logs[(regimes == name).to_numpy()])
        out[name] = part / total if total > 0 else float("nan")
    return out


def after_tax(prices: Sequence[float], order_rows: Sequence[int], order_shares: Sequence[float],
              weights: Sequence[float], values: Sequence[float], index: pd.DatetimeIndex,
              short_rate: float = 0.37, long_rate: float = 0.20) -> float:
    """Placeholder after-tax ending value (PLAN section 8, M1 Q3) of a book that starts at ``values[0]``.

    Stock lots, first in first out, bought or sold at the bar after each order (units from the book's stock weight
    and value there); a sale realises its gain, taxed at ``short_rate`` when held under 365 days, else
    ``long_rate``; a calendar year's net loss offsets that year's gains only. The open lots are taxed at
    ``long_rate`` at the end. Every tax is summed in dollars and taken from the end value, so the growth the paid
    tax would have lost is ignored (this flatters a rule that sells, never buy-and-hold). Returns the after-tax end
    value over the start value.
    """
    prices = np.asarray(prices, dtype=float)
    weights = np.asarray(weights, dtype=float)
    values = np.asarray(values, dtype=float)
    n = len(prices)
    lots: list[list[float]] = []  # [units, cost per unit, fill row]
    year_gain: dict[int, list[float]] = {}
    for row in order_rows:
        fill = row + 1
        if fill >= n:
            continue
        units_before = sum(lot[0] for lot in lots)
        units_after = weights[fill] * values[fill] / prices[fill]
        delta = units_after - units_before
        if delta > 0:
            lots.append([delta, prices[fill], fill])
        elif delta < 0:
            sell = -delta
            year = index[fill].year
            gains = year_gain.setdefault(year, [0.0, 0.0])
            while sell > 1e-15 and lots:
                take = min(sell, lots[0][0])
                held = (index[fill] - index[int(lots[0][2])]).days
                gains[0 if held < 365 else 1] += take * (prices[fill] - lots[0][1])
                lots[0][0] -= take
                sell -= take
                if lots[0][0] <= 1e-15:
                    lots.pop(0)
    tax = 0.0
    for short, long_ in year_gain.values():
        net = short + long_
        if net > 0:
            frac_short = max(short, 0.0) / (max(short, 0.0) + max(long_, 0.0))  # > 0 since net > 0
            tax += net * (frac_short * short_rate + (1.0 - frac_short) * long_rate)
    unrealised = sum(lot[0] * (prices[-1] - lot[1]) for lot in lots)
    tax += max(unrealised, 0.0) * long_rate
    return (values[-1] - tax) / values[0]
