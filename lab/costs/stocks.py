"""The US stock and fund cost model (``config/costs_stocks.yaml``), for the multi-asset runner on stock panels.

Osprey's stock trades go through a broker with no commission (Alpaca; docs/stocks/phase-0.md, section 7). A trade
then costs:

- **half the bid-ask spread**, on every buy and every sale, in basis points of the trade's notional, per asset (about
  1 bp for SPY, QQQ and DIA, more for smaller funds); an asset the file does not name pays the ``default``;
- **the regulatory fee on sales** (the SEC's Section 31 fee and FINRA's trading activity fee), in basis points of the
  sale's notional, on sales only;
- no commission and no gas.

So one leg of ``usd`` notional costs ``usd * rate(asset, sell)``, with ``rate = (half_spread + sell_fee if sale) /
1e4``. No size dependence: daily, fractional, liquid funds. ``stressed(k)`` multiplies every cost by ``k`` (finalists
rerun at 2x, AGENTS.md hard rule 6).

The numbers in ``config/costs_stocks.yaml`` are PLACEHOLDERS approved by the owner (2026-12-12) until
``data-engineer`` measures them from read-only quotes. :class:`StockCosts` is pure Python (no Nautilus); the
Nautilus fee model is ``lab.costs.fees.StockFeeModel``.
"""

from __future__ import annotations

import math
import numbers
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from lab.config import load_yaml

__all__ = ["STOCK_COSTS_FILE", "StockCosts"]

STOCK_COSTS_FILE = "costs_stocks"
_BPS = 1e4
_KEYS = ("half_spread_bps", "sell_fee_bps", "stress_multiplier")
DEFAULT_KEY = "default"


def _number(value, name: str, *, positive: bool = False) -> float:
    """``float(value)`` for a finite real number >= 0 (> 0 when ``positive``), else ``ValueError``."""
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError(f"{name} must be a number, got {value!r}")
    x = float(value)
    if not math.isfinite(x) or x < 0.0 or (positive and x == 0.0):
        raise ValueError(f"{name} must be a finite number {'> 0' if positive else '>= 0'}, got {value!r}")
    return x


@dataclass(frozen=True)
class StockCosts:
    """Per-leg stock costs: a half-spread per asset (bps, with a default), a fee on sales (bps), no commission.

    ``half_spread_bps`` maps asset name to bps; it is stored as a sorted tuple of ``(asset, bps)`` pairs so the
    object stays hashable and picklable. ``capital_usd`` is the starting portfolio value (the engines compound from
    it). Invalid values raise ``ValueError``.
    """

    half_spread_bps: tuple[tuple[str, float], ...] = ()
    default_half_spread_bps: float = 5.0
    sell_fee_bps: float = 0.0
    stress_multiplier: float = 2.0
    capital_usd: float = 10_000.0
    # The marker lab/runner/portfolio.py reads to charge per asset and side (it does not import this module).
    per_asset = True  # a class attribute, not a field

    def __post_init__(self) -> None:
        raw = self.half_spread_bps
        pairs = list(raw.items()) if isinstance(raw, Mapping) else list(raw)
        spreads = {}
        for pair in pairs:
            if not isinstance(pair, tuple) or len(pair) != 2:
                raise ValueError(f"half_spread_bps must map asset names to bps, got {raw!r}")
            asset, bps = pair
            if not isinstance(asset, str) or not asset or asset == DEFAULT_KEY:
                raise ValueError(f"half_spread_bps: asset names must be non-empty strings, got {asset!r}")
            if asset in spreads:
                raise ValueError(f"half_spread_bps names {asset!r} twice")
            spreads[asset] = _number(bps, f"half_spread_bps[{asset!r}]")
        object.__setattr__(self, "half_spread_bps", tuple(sorted(spreads.items())))
        object.__setattr__(self, "_spreads", spreads)  # lookup table, not a field
        object.__setattr__(
            self, "default_half_spread_bps", _number(self.default_half_spread_bps, "default_half_spread_bps")
        )
        object.__setattr__(self, "sell_fee_bps", _number(self.sell_fee_bps, "sell_fee_bps"))
        for name in ("stress_multiplier", "capital_usd"):
            object.__setattr__(self, name, _number(getattr(self, name), name, positive=True))

    @classmethod
    def from_yaml(cls, path: str | Path | None = None, capital_usd: float = 10_000.0) -> StockCosts:
        """Costs from ``config/costs_stocks.yaml`` (default) or another ``.yaml`` file with the same keys.

        Every key must be present (``half_spread_bps`` with a ``default`` entry, ``sell_fee_bps``,
        ``stress_multiplier``); a missing one is an error, never a silent default. Other keys (``venue``, notes)
        are ignored.
        """
        if path is None:
            raw = load_yaml(STOCK_COSTS_FILE)
        else:
            p = Path(path)
            if p.suffix != ".yaml":
                raise ValueError(f"costs file must be a .yaml file, got {p}")
            raw = load_yaml(p.stem, p.parent)
        missing = [key for key in _KEYS if key not in raw]
        if missing:
            raise ValueError(f"stock costs config is missing {missing}")
        table = raw["half_spread_bps"]
        if not isinstance(table, Mapping) or DEFAULT_KEY not in table:
            raise ValueError(f"half_spread_bps must map asset names to bps, with a {DEFAULT_KEY!r} entry")
        return cls(
            half_spread_bps=tuple((str(k), v) for k, v in table.items() if k != DEFAULT_KEY),
            default_half_spread_bps=table[DEFAULT_KEY],
            sell_fee_bps=raw["sell_fee_bps"],
            stress_multiplier=raw["stress_multiplier"],
            capital_usd=capital_usd,
        )

    @classmethod
    def zero(cls) -> StockCosts:
        """No spread and no fee: for identities only (a zero-cost backtest is not a result)."""
        return cls(default_half_spread_bps=0.0, sell_fee_bps=0.0)

    def half_spread(self, asset: str) -> float:
        """The asset's half-spread in bps (the ``default`` for an asset the table does not name)."""
        return self._spreads.get(asset, self.default_half_spread_bps)

    def rate(self, asset: str, sell: bool) -> float:
        """Cost of one leg as a fraction of its notional: (half-spread + the sales fee on a sale) / 1e4."""
        return (self.half_spread(asset) + (self.sell_fee_bps if sell else 0.0)) / _BPS

    def stressed(self, k: float | None = None) -> StockCosts:
        """Every cost multiplied by ``k`` (default ``stress_multiplier``)."""
        k = self.stress_multiplier if k is None else _number(k, "k", positive=True)
        return replace(
            self,
            half_spread_bps=tuple((asset, bps * k) for asset, bps in self.half_spread_bps),
            default_half_spread_bps=self.default_half_spread_bps * k,
            sell_fee_bps=self.sell_fee_bps * k,
        )
