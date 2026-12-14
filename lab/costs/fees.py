"""The cost models as NautilusTrader v2 fee models: the DEX swaps of ``config/costs.yaml`` (:class:`DexFeeModel`) and
the US stock trades of ``config/costs_stocks.yaml`` (:class:`StockFeeModel`, milestone 3 part C).

Production trades are swaps on Base through the 0x aggregator. Each swap pays the pool fee, the aggregator fee,
slippage that grows with the trade's size, and gas in USD (sponsored by us, so it is our cost). The rates and the
slippage table are :class:`lab.runner.reference.Costs`, so the reference runner and Nautilus charge the same.

**Slippage is charged as a fee, not as a worse fill price.** ``config/costs.yaml`` gives slippage in bps of the
trade's notional by trade size. Charging it in the commission keeps every fill at the quoted price (the bar's
open) and puts every cost in one number, which the backtest contract reads (``cost``). No fill model is needed:
the runner fills market orders at the top of a book that it sets to the bar's price, with unlimited size.

**Which notional the rates apply to.** By the lab's contract (``lab/runner/interface.py``), a trade's size is
its intended notional: |target weight - drifted weight| x the portfolio's value at the open, and the cost is
taken from the whole book pro rata, so the book holds exactly the target weight after the fill. The order a
runner sends is that trade net of its share of the cost, so its fill notional is slightly smaller. A runner that
follows the contract tags each order with ``intended_usd=<notional>``; the fee is then
``rate(intended) * intended + gas``, which is exactly the reference runner's cost. An untagged order (a paper or
live model account, which sends plain orders) pays the rates on its own fill notional.

**Stocks** (:class:`StockFeeModel`): one leg costs ``notional * StockCosts.rate(asset, sale)``: the asset's half-spread,
plus the regulatory fee on a sale, no gas (``lab/costs/stocks.py``). The notional is read as above, the asset from the
fill's instrument (a map the runner passes). **The side is the leg's intended side** when the order carries the tag
``intended_sale=1`` or ``=0`` (:func:`side_tag`): the lab's contract judges a sale on weights (target below the drifted
weight), like the intended notional. The order sent can differ: a leg whose weight rises by less than its share of the
fill's fees is sent as a small SELL, since the fees come out of the whole book (TESTING.md #90). An untagged order (a
paper or live account) pays by its own side.
"""

from __future__ import annotations

from collections.abc import Mapping

from nautilus_trader.execution import FeeModel
from nautilus_trader.model import Currency, Money, OrderSide

from lab.costs.stocks import StockCosts
from lab.runner.reference import Costs

INTENDED_TAG = "intended_usd="
SIDE_TAG = "intended_sale="
# A re-cut is not a swap: the multi-asset runner (lab/runner/nautilus_portfolio.py) moves a coin that sits at its target
# (to round-off) by its share of the other legs' fees, as the lab's contract shares a fill's cost pro rata. It pays
# nothing; the fill's fees are charged on the legs that trade.
RECUT_TAG = "recut"


def intended_tag(notional_usd: float) -> str:
    """The order tag that carries a trade's intended notional to :class:`DexFeeModel` (exact float repr)."""
    return f"{INTENDED_TAG}{float(notional_usd)!r}"


def fee_usd(costs: Costs, notional_usd: float) -> float:
    """One swap's cost in USD: (pool + aggregator + slippage(notional)) x notional + gas."""
    return costs.rate(notional_usd) * notional_usd + costs.gas_usd_per_trade


def side_tag(sale: bool) -> str:
    """The order tag that carries a stock leg's intended side to :class:`StockFeeModel`."""
    return f"{SIDE_TAG}{int(bool(sale))}"


def _intended_sale(order) -> bool:
    """The tagged intended side (a sale or not), else whether the order is a SELL."""
    tags = [t for t in (order.tags or []) if t.startswith(SIDE_TAG)]
    if len(tags) > 1:
        raise ValueError(f"order carries {len(tags)} {SIDE_TAG} tags, expected at most 1")
    if tags:
        value = tags[0][len(SIDE_TAG) :]
        if value not in ("0", "1"):
            raise ValueError(f"{SIDE_TAG} must be 0 or 1, got {value!r}")
        return value == "1"
    return order.side == OrderSide.SELL


def stock_fee_usd(costs: StockCosts, asset: str, sale: bool, notional_usd: float) -> float:
    """One stock leg's cost in USD: notional x (half-spread of ``asset`` + the sales fee on a sale)."""
    return notional_usd * costs.rate(asset, sale)


def _notional(order, fill_quantity, fill_px) -> float:
    """The tagged intended notional, else the fill's own notional (quantity x price)."""
    tags = [t for t in (order.tags or []) if t.startswith(INTENDED_TAG)]
    if len(tags) > 1:
        raise ValueError(f"order carries {len(tags)} {INTENDED_TAG} tags, expected at most 1")
    if tags:
        value = float(tags[0][len(INTENDED_TAG) :])
        if not value > 0.0:
            raise ValueError(f"intended notional must be positive, got {value}")
        return value
    return float(fill_quantity) * float(fill_px)


class DexFeeModel(FeeModel):
    """Commission of one fill on the Base DEX venue, in ``currency`` (the quote currency of the instrument)."""

    def __init__(self, costs: Costs, currency: Currency) -> None:
        if not isinstance(costs, Costs):
            raise ValueError(f"costs must be a Costs instance, got {type(costs).__name__}")
        self.costs = costs
        self.currency = currency

    def notional(self, order, fill_quantity, fill_px) -> float:
        """The tagged intended notional, else the fill's own notional (quantity x price)."""
        return _notional(order, fill_quantity, fill_px)

    def get_commission(self, order, fill_quantity, fill_px, instrument) -> Money:
        if RECUT_TAG in (order.tags or []):
            return Money(0, self.currency)
        return Money(fee_usd(self.costs, self.notional(order, fill_quantity, fill_px)), self.currency)


class StockFeeModel(FeeModel):
    """Commission of one stock fill, in ``currency``: ``notional * costs.rate(asset, sale)`` (module docstring).

    ``assets`` maps each instrument id (as a string) to the asset name the cost model knows; a fill on an instrument
    it does not name raises ``ValueError``. A re-cut (``RECUT_TAG``) pays nothing.
    """

    def __init__(self, costs: StockCosts, currency: Currency, assets: Mapping[str, str]) -> None:
        if not isinstance(costs, StockCosts):
            raise ValueError(f"costs must be a StockCosts instance, got {type(costs).__name__}")
        self.costs = costs
        self.currency = currency
        self.assets = dict(assets)

    def get_commission(self, order, fill_quantity, fill_px, instrument) -> Money:
        if RECUT_TAG in (order.tags or []):
            return Money(0, self.currency)
        key = str(instrument.id)
        if key not in self.assets:
            raise ValueError(f"no asset for instrument {key} (known: {sorted(self.assets)})")
        sale = _intended_sale(order)
        notional = _notional(order, fill_quantity, fill_px)
        return Money(stock_fee_usd(self.costs, self.assets[key], sale, notional), self.currency)
