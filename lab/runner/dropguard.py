"""The drop guard for stocks (study S2, ``research/drop-guard-stocks/PLAN.md`` section 4 and M2).

**The decision** (plain Python, no Nautilus import: the owner's option B), on a close-only ``MKT``/``TBILL`` panel.
V is the mix's value before costs, chained from the weights the engine reports at each close (M2 item 1): V_0 = 1,
V_t = V_{t-1} (1 + sum_a w_a,t-1 r_a,t). H is the highest V since the start or the last buy-back.

- "in" (stocks w): H = max(H, V_t); when V_t <= (1 - X) H, order stocks w (1 - f) and go "out".
- "out": at a month-end check close (the last close of each calendar month) with S_c > A_c (1 + b), A the mean of
  the market's last L closes, order stocks w and go "in"; H = V_c.
- Close 0 orders the plain mix; at a month end, a stock weight more than ``DRIFT`` off the target orders it again.

Orders fill at the next close. The orders run on ``portfolio._simulate``, so ``nautilus_portfolio.run`` runs the
same decision on NautilusTrader. Scouting on the reference engine; the study's counted runs go through Nautilus.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

import numpy as np
import pandas as pd

from lab.costs.stocks import StockCosts
from lab.runner.portfolio import _simulate  # noqa: F401 - swapped by nautilus_portfolio.run
from lab.runner.trendswitch import DRIFT, _check_panel, month_ends, moving_average

PARAMS = frozenset({"drop", "move", "lookback", "band", "stock"})


def check_params(params: Mapping) -> dict:
    """``drop`` (X) in (0, 1), ``move`` (f) in [0, 1], ``lookback`` int >= 2, ``band`` in [0, 0.5], ``stock`` (w,
    default 1.0) in [0, 1]; ``ValueError`` otherwise."""
    if not isinstance(params, Mapping):
        raise ValueError(f"params must be a mapping, got {params!r}")
    unknown = sorted(set(params) - PARAMS)
    if unknown:
        raise ValueError(f"unknown params {unknown}")
    missing = sorted({"drop", "move", "lookback", "band"} - set(params))
    if missing:
        raise ValueError(f"missing params {missing}")
    lookback = params["lookback"]
    if isinstance(lookback, bool) or not isinstance(lookback, (int, np.integer)) or lookback < 2:
        raise ValueError(f"lookback must be an int >= 2, got {lookback!r}")
    out = {"lookback": int(lookback)}
    for key, low, high, low_open, default in (("drop", 0.0, 1.0, True, None), ("move", 0.0, 1.0, False, None),
                                               ("band", 0.0, 0.5, False, None), ("stock", 0.0, 1.0, False, 1.0)):
        value = params.get(key, default)
        if isinstance(value, bool) or not isinstance(value, (int, float, np.integer, np.floating)):
            raise ValueError(f"{key} must be a number, got {value!r}")
        value = float(value)
        ok = math.isfinite(value) and (low < value if low_open else low <= value) and value <= high
        if not ok or (key == "drop" and value >= 1.0):
            raise ValueError(f"{key} out of range, got {value!r}")
        out[key] = value
    return out


def drop_guard(params: Mapping, bars: pd.DataFrame, costs: StockCosts | None = None) -> pd.DataFrame:
    """The rule as a ``BacktestFn`` (``costs`` None reads ``config/costs_stocks.yaml``). ``attrs``: the engine's, plus
    ``shares`` (the stock target in force after each close's decision), ``states`` (1 in, 0 out), ``value`` (V),
    ``order_rows``, ``order_shares`` and ``reasons`` ('start', 'sale', 'buyback', 'drift')."""
    p = check_params(params)
    _check_panel(bars)
    for asset in ("MKT", "TBILL"):
        if not np.array_equal(bars[(asset, "open")].to_numpy(), bars[(asset, "close")].to_numpy()):
            raise ValueError("the drop guard needs close-only bars (open = close): M2 item 1")
    costs = StockCosts.from_yaml() if costs is None else costs
    close = np.column_stack([bars[(a, "close")].to_numpy(dtype=float) for a in ("MKT", "TBILL")])
    avg = moving_average(close[:, 0], p["lookback"])
    ends = month_ends(bars.index)
    n = len(bars)
    w_in, w_out = p["stock"], p["stock"] * (1.0 - p["move"])
    shares, states, value = np.empty(n), np.empty(n, dtype=np.int8), np.empty(n)
    rows, targets, reasons = [], [], []
    st = {"in": True, "H": 1.0, "V": 1.0, "w": None, "s": w_in}

    def order(t, s, why):
        st["s"] = s
        rows.append(t)
        targets.append(s)
        reasons.append(why)
        return (s, 1.0 - s)

    def decide(t: int, w: tuple):
        if t == 0:
            st["w"] = w
            shares[0], states[0], value[0] = w_in, 1, 1.0
            return order(0, w_in, "start")
        prev = st["w"]
        r = close[t] / close[t - 1] - 1.0
        st["V"] *= 1.0 + prev[0] * r[0] + prev[1] * r[1]
        st["w"] = w
        v, out = st["V"], None
        if st["in"]:
            st["H"] = max(st["H"], v)
            if v <= (1.0 - p["drop"]) * st["H"]:
                st["in"] = False
                out = order(t, w_out, "sale")
        elif ends[t] and not math.isnan(avg[t]) and close[t, 0] > avg[t] * (1.0 + p["band"]):
            st["in"], st["H"] = True, v
            out = order(t, w_in, "buyback")
        if out is None and ends[t] and abs(w[0] - st["s"]) > DRIFT:
            out = order(t, st["s"], "drift")
        shares[t], states[t], value[t] = st["s"], int(st["in"]), v
        return out

    result = _simulate(bars, costs, decide)
    result.attrs.update({"shares": shares, "states": states, "value": value,
                         "order_rows": np.array(rows, dtype=np.int64), "order_shares": np.array(targets, dtype=float),
                         "reasons": reasons})
    return result


def drop_guard_60(params: Mapping, bars: pd.DataFrame, costs: StockCosts | None = None) -> pd.DataFrame:
    """:func:`drop_guard` on the Balanced mix, 60% stocks (study S3, guard-mix-stocks): ``params`` without ``stock``.
    A module-level rule, so it pickles for a parallel search and NautilusTrader runs it as it runs ``drop_guard``."""
    if "stock" in params:
        raise ValueError("drop_guard_60 fixes stock at 0.6; pass drop, move, lookback and band only")
    return drop_guard({**params, "stock": 0.6}, bars, costs)
