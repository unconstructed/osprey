"""The stock cost model (``lab/costs/stocks.py``, ``config/costs_stocks.yaml``): plan section 4, test 4.

Per leg: half the spread by asset (a default for assets the file does not name), the regulatory fee on sales only, no
commission, no gas; ``stressed(k)`` multiplies every cost. Hand cases, the file as read, refusals, and the engine
charging exactly those numbers per leg and side.
"""

from __future__ import annotations

import pickle

import pytest

from lab.config import load_yaml
from lab.costs.stocks import StockCosts
from lab.runner import portfolio as pf
from tests.test_portfolio_mix import closes_panel


def test_rate_by_asset_and_side_by_hand():
    c = StockCosts(half_spread_bps={"SPY": 1.0, "IEF": 2.5}, default_half_spread_bps=5.0, sell_fee_bps=0.3)
    assert c.half_spread("SPY") == 1.0 and c.half_spread("IEF") == 2.5 and c.half_spread("XLE") == 5.0
    assert c.rate("SPY", False) == 1.0 / 1e4
    assert c.rate("SPY", True) == (1.0 + 0.3) / 1e4
    assert c.rate("XLE", False) == 5.0 / 1e4
    assert c.rate("XLE", True) == 5.3 / 1e4
    assert c.half_spread_bps == (("IEF", 2.5), ("SPY", 1.0))  # stored sorted, hashable
    hash(c)
    assert pickle.loads(pickle.dumps(c)) == c
    assert pickle.loads(pickle.dumps(c)).rate("IEF", True) == c.rate("IEF", True)


def test_stressed_doubles_every_cost_and_zero_is_free():
    c = StockCosts(half_spread_bps={"SPY": 1.0}, default_half_spread_bps=4.0, sell_fee_bps=0.25)
    d = c.stressed()
    assert d.half_spread("SPY") == 2.0 and d.half_spread("QQQ") == 8.0 and d.sell_fee_bps == 0.5
    assert d.rate("SPY", True) == pytest.approx(2 * c.rate("SPY", True), rel=1e-15)
    assert c.stressed(3.0).rate("QQQ", True) == pytest.approx(3 * c.rate("QQQ", True), rel=1e-15)
    assert d.capital_usd == c.capital_usd and d.stress_multiplier == c.stress_multiplier
    z = StockCosts.zero()
    assert z.rate("ANY", True) == 0.0 and z.rate("ANY", False) == 0.0
    with pytest.raises(ValueError, match="k must be a finite number > 0"):
        c.stressed(0.0)


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"half_spread_bps": {"SPY": -1.0}}, r"half_spread_bps\['SPY'\] must be a finite number >= 0"),
        ({"half_spread_bps": {"SPY": float("nan")}}, "must be a finite number"),
        ({"half_spread_bps": {"SPY": "1"}}, "must be a number"),
        ({"half_spread_bps": {"": 1.0}}, "asset names must be non-empty strings"),
        ({"half_spread_bps": {"default": 1.0}}, "asset names must be non-empty strings"),
        ({"half_spread_bps": ((1, 2.0),)}, "asset names must be non-empty strings"),
        ({"half_spread_bps": (("SPY", 1.0), ("SPY", 2.0))}, "names 'SPY' twice"),
        ({"half_spread_bps": ("SPY",)}, "must map asset names to bps"),
        ({"default_half_spread_bps": True}, "must be a number"),
        ({"sell_fee_bps": -0.1}, "sell_fee_bps must be"),
        ({"stress_multiplier": 0.0}, "stress_multiplier must be a finite number > 0"),
        ({"capital_usd": float("inf")}, "capital_usd must be"),
    ],
)
def test_bad_values_raise(kwargs, match):
    with pytest.raises(ValueError, match=match):
        StockCosts(**kwargs)


def test_the_config_file_is_read_as_written():
    raw = load_yaml("costs_stocks")
    c = StockCosts.from_yaml()
    spreads = dict(raw["half_spread_bps"])
    assert c.default_half_spread_bps == float(spreads.pop("default"))
    assert dict(c.half_spread_bps) == {k: float(v) for k, v in spreads.items()}
    assert c.sell_fee_bps == float(raw["sell_fee_bps"]) and c.stress_multiplier == float(raw["stress_multiplier"])
    # the owner-approved placeholders (docs/stocks/phase-0.md, section 7): about 1 bp for SPY, QQQ and DIA,
    # 2-5 for other large funds, the regulatory fee on sales, costs doubled for the stress run
    assert {k: c.half_spread(k) for k in ("SPY", "QQQ", "DIA")} == {"SPY": 1.0, "QQQ": 1.0, "DIA": 1.0}
    assert 2.0 <= c.default_half_spread_bps <= 5.0
    assert 0.0 < c.sell_fee_bps < 1.0
    assert c.stress_multiplier == 2.0
    assert StockCosts.from_yaml(capital_usd=500.0).capital_usd == 500.0


def test_from_yaml_needs_every_key(tmp_path):
    good = "half_spread_bps:\n  default: 3\n  SPY: 1\nsell_fee_bps: 0.2\nstress_multiplier: 2\nvenue: x\n"
    path = tmp_path / "s.yaml"
    path.write_text(good)
    c = StockCosts.from_yaml(path)
    assert c.half_spread("SPY") == 1.0 and c.half_spread("X") == 3.0 and c.sell_fee_bps == 0.2
    path.write_text("half_spread_bps:\n  default: 3\nstress_multiplier: 2\n")
    with pytest.raises(ValueError, match=r"missing \['sell_fee_bps'\]"):
        StockCosts.from_yaml(path)
    path.write_text("half_spread_bps:\n  SPY: 1\nsell_fee_bps: 0\nstress_multiplier: 2\n")
    with pytest.raises(ValueError, match="with a 'default' entry"):
        StockCosts.from_yaml(path)
    path.write_text("half_spread_bps: 3\nsell_fee_bps: 0\nstress_multiplier: 2\n")
    with pytest.raises(ValueError, match="must map asset names to bps"):
        StockCosts.from_yaml(path)
    with pytest.raises(ValueError, match="must be a .yaml file"):
        StockCosts.from_yaml(tmp_path / "s.yml")


def test_the_engine_charges_the_spread_on_both_sides_and_the_fee_on_sales_only():
    """A at 2 bp, B at the 6 bp default, sales 0.5 bp more. Bar 1 buys both from cash; bar 2 sells A and buys B (A
    rose, B fell); doubling the costs doubles every leg's cost."""
    costs = StockCosts(half_spread_bps={"A": 2.0}, default_half_spread_bps=6.0, sell_fee_bps=0.5)
    panel = closes_panel({"A": [10.0, 12.0, 12.0], "B": [10.0, 8.0, 8.0]})
    params = {"targets": {"A": 0.5, "B": 0.5}, "band": 0.0, "every": 1}
    fills = pf.rebalance_mix(params, panel, costs).attrs["fills"]
    assert fills["side"].tolist() == ["buy", "buy", "sell", "buy"]
    rates = [2e-4, 6e-4, 2.5e-4, 6e-4]
    for row, rate in zip(fills.itertuples(index=False), rates, strict=True):
        assert row.cost == pytest.approx(row.usd * rate, rel=1e-14)
    stressed = pf.rebalance_mix(params, panel, costs.stressed()).attrs["fills"]
    for a, b in zip(fills.itertuples(index=False), stressed.itertuples(index=False), strict=True):
        assert b.cost / b.usd == pytest.approx(2.0 * a.cost / a.usd, rel=1e-12)
    free = pf.rebalance_mix(params, panel, StockCosts.zero())
    assert (free["cost"] == 0.0).all() and (free.attrs["fills"]["cost"] == 0.0).all()
