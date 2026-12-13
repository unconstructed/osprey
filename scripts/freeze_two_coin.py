"""Freeze the two-coin engines' outputs before the any-assets change (docs/stocks/runner-plan.md, section 4, test 1).

Writes ``tests/fixtures/two_coin_frozen.json``: three fixed BTC + ETH panels (every value as an exact float repr) and
the full output of ``portfolio.rebalance`` and ``portfolio.random_rebalance`` (reference) and of the same rules on
NautilusTrader (``nautilus_portfolio.run``): every column, ``trade_returns``, ``n_trades``, ``orders``,
``rebalance_closes``, the fill log and Nautilus's ``fills_usd``. ``tests/test_two_coin_frozen.py`` recomputes every
case and requires each number to be EQUAL (``==``) to the frozen one, not close.

Run once, on the commit before the change (milestone 3 part C, step 1). Rerunning it after the change would freeze
the new code's outputs and defeat the test, so it refuses to overwrite the fixture unless ``--force``.

    uv run python scripts/freeze_two_coin.py
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lab.runner import nautilus_portfolio as npf  # noqa: E402
from lab.runner import portfolio as pf  # noqa: E402
from lab.runner.reference import Costs  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "two_coin_frozen.json"
FIELDS = ("open", "high", "low", "close", "volume")


def _bars(n: int, seed: int, vol: float, gap: float, start: float, crash: float = 0.0) -> dict[str, list[float]]:
    rng = np.random.default_rng(seed)
    body = rng.normal(0.0, vol, n)
    gaps = rng.normal(0.0, gap, n)
    gaps[0] = 0.0
    if crash:
        gaps[n // 2] = math.log(1.0 - crash)
    log_close = math.log(start) + np.cumsum(gaps + body)
    close = np.exp(log_close)
    open_ = np.exp(log_close - body)
    wick = rng.uniform(0.0, 0.02, (2, n))
    return {
        "open": open_.tolist(),
        "high": (np.maximum(open_, close) * (1.0 + wick[0])).tolist(),
        "low": (np.minimum(open_, close) * (1.0 - wick[1])).tolist(),
        "close": close.tolist(),
        "volume": rng.uniform(100.0, 1000.0, n).tolist(),
    }


PANELS = {
    "moving": (120, {"BTC": _bars(120, 11, 0.04, 0.01, 30_000.0), "ETH": _bars(120, 12, 0.05, 0.01, 2_000.0)}),
    "flat_eth": (90, {"BTC": _bars(90, 21, 0.03, 0.005, 40_000.0), "ETH": _bars(90, 22, 0.0, 0.0, 2_000.0)}),
    "crash": (
        60,
        {"BTC": _bars(60, 31, 0.05, 0.02, 20_000.0, 0.4), "ETH": _bars(60, 32, 0.06, 0.02, 1_500.0, 0.5)},
    ),
}

COSTS = {
    "default": Costs(),
    "yaml": Costs.from_yaml(),
    "stressed": Costs().stressed(),
    "zero": Costs.zero(),
    "heavy_gas": Costs(pool_fee_bps=30.0, aggregator_fee_bps=10.0, gas_usd_per_trade=25.0),
}

REB_A = {"w_btc": 0.4, "w_eth": 0.3, "band": 0.02, "every": 3}
REB_B = {"w_btc": 0.5, "w_eth": 0.25, "band": 0.0, "every": 1, "min_cash": 0.2, "max_coin": 0.55}
REB_C = {"w_btc": 0.6, "w_eth": 0.0, "band": 0.05, "every": 7}
RAND = {"w_btc": 0.3, "w_eth": 0.3, "n_rebalances": 10, "seed": 3}

# (case id, engine, rule, params, panel, costs)
CASES = [
    (f"{engine}/{rule}/{pname}/{cname}", engine, rule, params, pname, cname)
    for engine in ("reference", "nautilus")
    for rule, params, pname, cname in (
        ("rebalance_a", REB_A, "moving", "default"),
        ("rebalance_a", REB_A, "moving", "yaml"),
        ("rebalance_b", REB_B, "moving", "stressed"),
        ("rebalance_b", REB_B, "flat_eth", "default"),
        ("rebalance_c", REB_C, "crash", "yaml"),
        ("rebalance_a", REB_A, "crash", "zero"),
        ("random", RAND, "moving", "heavy_gas"),
        ("random", RAND, "flat_eth", "yaml"),
    )
]


def panel_of(name: str) -> pd.DataFrame:
    n, data = PANELS[name]
    index = pd.date_range("2021-01-01", periods=n, freq="D", tz="UTC", name="ts")
    frames = {a: pd.DataFrame({f: data[a][f] for f in FIELDS}, index=index) for a in ("BTC", "ETH")}
    return pf.make_panel(frames, snapshot_id=f"frozen-{name}")


def run_case(engine: str, rule: str, params: dict, pname: str, cname: str) -> pd.DataFrame:
    fn = pf.random_rebalance if rule == "random" else pf.rebalance
    panel, costs = panel_of(pname), COSTS[cname]
    if engine == "reference":
        return fn(dict(params), panel, costs)
    return npf.run(fn, dict(params), panel, costs)


def _floats(values) -> list[str]:
    return [repr(float(v)) for v in values]


def output_of(result: pd.DataFrame) -> dict:
    """Every number of a result as exact strings (``repr`` of a float round-trips exactly)."""
    out = {"columns": {c: _floats(result[c]) for c in result.columns}}
    attrs = result.attrs
    out["trade_returns"] = _floats(attrs["trade_returns"])
    out["n_trades"] = int(attrs["n_trades"])
    out["orders"] = [int(x) for x in attrs["orders"]]
    out["snapshot_id"] = attrs["snapshot_id"]
    if "rebalance_closes" in attrs:
        out["rebalance_closes"] = [int(x) for x in attrs["rebalance_closes"]]
    for key in ("fills", "fills_usd"):
        if key in attrs:
            frame = attrs[key]
            out[key] = {
                c: _floats(frame[c]) if pd.api.types.is_float_dtype(frame[c]) else [str(v) for v in frame[c]]
                for c in frame.columns
            }
    out["attr_keys"] = sorted(attrs)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--force", action="store_true", help="overwrite an existing fixture (defeats the test)")
    args = ap.parse_args(argv)
    if FIXTURE.exists() and not args.force:
        print(f"{FIXTURE} exists: refusing to refreeze (see the docstring)", file=sys.stderr)
        return 2
    fixture = {
        "panels": {
            name: {"n": n, "data": {a: {f: _floats(v) for f, v in fields.items()} for a, fields in data.items()}}
            for name, (n, data) in PANELS.items()
        },
        "cases": [
            {
                "id": cid,
                "engine": engine,
                "rule": rule,
                "params": params,
                "panel": pname,
                "costs": cname,
                "output": output_of(run_case(engine, rule, params, pname, cname)),
            }
            for cid, engine, rule, params, pname, cname in CASES
        ],
    }
    FIXTURE.write_text(json.dumps(fixture, indent=0, sort_keys=True) + "\n")
    print(f"wrote {len(CASES)} cases to {FIXTURE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
