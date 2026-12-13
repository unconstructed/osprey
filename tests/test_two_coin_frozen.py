"""The two-coin engines' outputs, frozen before the any-assets change, are still EQUAL (docs/stocks/runner-plan.md,
section 4, test 1).

``tests/fixtures/two_coin_frozen.json`` was written by ``scripts/freeze_two_coin.py`` on commit ``292452f`` (before
``lab/runner/portfolio.py`` and ``nautilus_portfolio.py`` learned any assets). It holds three BTC + ETH panels and
16 runs (``rebalance`` and ``random_rebalance`` on the reference engine and on NautilusTrader, five cost models), every
number as an exact float repr. Each run is repeated here from the fixture's own panel and must give the same strings:
every column, ``trade_returns``, ``n_trades``, ``orders``, ``rebalance_closes``, the fill log, Nautilus's ``fills_usd``
and the set of ``attrs`` keys. Not a tolerance: ``==``.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest

from lab.runner import nautilus_portfolio as npf
from lab.runner import portfolio as pf
from lab.runner.reference import Costs

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / "tests" / "fixtures" / "two_coin_frozen.json").read_text())

_spec = importlib.util.spec_from_file_location("freeze_two_coin", ROOT / "scripts" / "freeze_two_coin.py")
freeze = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(freeze)

COSTS = {
    "default": Costs(),
    "yaml": Costs.from_yaml(),
    "stressed": Costs().stressed(),
    "zero": Costs.zero(),
    "heavy_gas": Costs(pool_fee_bps=30.0, aggregator_fee_bps=10.0, gas_usd_per_trade=25.0),
}


def frozen_panel(name: str) -> pd.DataFrame:
    spec = FIXTURE["panels"][name]
    index = pd.date_range("2021-01-01", periods=spec["n"], freq="D", tz="UTC", name="ts")
    frames = {
        asset: pd.DataFrame({f: [float(x) for x in values] for f, values in fields.items()}, index=index)[
            list(freeze.FIELDS)
        ]
        for asset, fields in spec["data"].items()
    }
    return pf.make_panel(frames, snapshot_id=f"frozen-{name}")


def test_the_fixture_holds_every_planned_case_and_its_panels_are_the_script_s():
    assert [c["id"] for c in FIXTURE["cases"]] == [c[0] for c in freeze.CASES]
    assert {c["engine"] for c in FIXTURE["cases"]} == {"reference", "nautilus"}
    for name in FIXTURE["panels"]:
        rebuilt = freeze.panel_of(name)
        pd.testing.assert_frame_equal(frozen_panel(name), rebuilt, check_exact=True)


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=[c["id"] for c in FIXTURE["cases"]])
def test_two_coin_outputs_are_exactly_the_frozen_ones(case):
    fn = pf.random_rebalance if case["rule"] == "random" else pf.rebalance
    panel, costs = frozen_panel(case["panel"]), COSTS[case["costs"]]
    if case["engine"] == "reference":
        result = fn(dict(case["params"]), panel, costs)
    else:
        result = npf.run(fn, dict(case["params"]), panel, costs)
    got, want = freeze.output_of(result), case["output"]
    assert got.keys() == want.keys()
    for key in want:
        assert got[key] == want[key], key
