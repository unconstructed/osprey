"""Plain fixed mixes with a month-end drift check (research/stock-mixes/PLAN.md section 2).

``plain_mix(params, bars, costs)`` holds ``targets`` (one weight per asset of the panel, summing to 1). The first buy
is ordered at close 0; at each month end (the last close of a New York calendar month) every fund is traded back to
target when ANY fund is more than ``band`` off its target (``band`` 0: every month end). Orders fill at the next
close (close-only bars). The orders run on ``portfolio._simulate``, so ``nautilus_portfolio.run`` runs the same
decision on NautilusTrader. ``attrs`` adds ``order_rows``.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd

from lab.costs.stocks import StockCosts
from lab.runner.portfolio import _simulate, validate_mix_panel  # noqa: F401 - _simulate is swapped by Nautilus
from lab.runner.trendswitch import month_ends

PARAMS = frozenset({"targets", "band"})


def check_params(params: Mapping, assets: tuple[str, ...]) -> tuple[tuple[float, ...], float]:
    """(targets in the panel's asset order, band), or ``ValueError``."""
    if not isinstance(params, Mapping) or set(params) != PARAMS:
        raise ValueError(f"plain_mix: params must have exactly the keys {sorted(PARAMS)}")
    raw = params["targets"]
    if not isinstance(raw, Mapping) or set(raw) != set(assets):
        raise ValueError(f"plain_mix: targets must name exactly the panel's assets {assets}")
    targets = []
    for asset in assets:
        w = raw[asset]
        if isinstance(w, bool) or not isinstance(w, (int, float)) or not 0.0 <= w <= 1.0:
            raise ValueError(f"plain_mix: targets[{asset!r}] must be a number in [0, 1], got {w!r}")
        targets.append(float(w))
    if abs(sum(targets) - 1.0) > 1e-12:
        raise ValueError(f"plain_mix: targets must sum to 1, got {sum(targets)!r}")
    band = params["band"]
    if isinstance(band, bool) or not isinstance(band, (int, float)) or not 0.0 <= band < 1.0:
        raise ValueError(f"plain_mix: band must be a number in [0, 1), got {band!r}")
    return tuple(targets), float(band)


def plain_mix(params: Mapping, bars: pd.DataFrame, costs: StockCosts | None = None) -> pd.DataFrame:
    """The rule as a ``BacktestFn`` (``costs`` None reads ``config/costs_stocks.yaml``)."""
    assets = validate_mix_panel(bars)
    targets, band = check_params(params, assets)
    costs = StockCosts.from_yaml() if costs is None else costs
    ends = month_ends(bars.index)
    rows: list[int] = []

    def decide(t: int, w: tuple) -> tuple | None:
        if not rows or (ends[t] and max(abs(a - b) for a, b in zip(w, targets, strict=True)) > band):
            rows.append(t)
            return targets
        return None

    result = _simulate(bars, costs, decide)
    result.attrs["order_rows"] = np.array(rows, dtype=np.int64)
    return result
