"""Throughput of the multi-asset engines for any assets (milestone 3 part C; docs/stocks/runner-plan.md, section 5).

Times one run per core, reference (``portfolio.rebalance_mix``) and NautilusTrader (``nautilus_portfolio.run``), for
2, 5, 9 and 15 assets, on synthetic daily bars as long as 1993-2024 (8,000 rows) and as long as 1926-2024 (26,000
rows), with the stock costs (``config/costs_stocks.yaml``). The rule holds equal weights (90% invested) with a 2% band
checked every day, so it trades about as often as a monthly-ish rebalancer. Prints seconds per run, runs per hour per
core and the fill count. Synthetic data only: nothing is read from the catalog.

    uv run python scripts/mix_throughput.py [--assets 2,5,9,15] [--rows 8000,26000] [--repeat 1]
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lab.costs.stocks import StockCosts  # noqa: E402
from lab.runner import nautilus_portfolio as npf  # noqa: E402
from lab.runner import portfolio as pf  # noqa: E402


def panel(m: int, n: int, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    index = pd.date_range("1926-07-01", periods=n, freq="D", tz="UTC", name="ts")
    frames = {}
    for i in range(m):
        body, gap = rng.normal(0.0003, 0.01, n), rng.normal(0.0, 0.003, n)
        gap[0] = 0.0
        close = 50.0 * np.exp(np.cumsum(body + gap))
        open_ = close / np.exp(body)
        frames[f"F{i:02d}"] = pd.DataFrame(
            {
                "open": open_,
                "high": np.maximum(open_, close) * 1.002,
                "low": np.minimum(open_, close) * 0.998,
                "close": close,
                "volume": np.full(n, 1e6),
            },
            index=index,
        )
    return pf.make_mix_panel(frames, snapshot_id="throughput")


def timed(fn, repeat: int) -> tuple[float, object]:
    best, out = float("inf"), None
    for _ in range(repeat):
        start = time.process_time()
        out = fn()
        best = min(best, time.process_time() - start)
    return best, out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--assets", default="2,5,9,15")
    ap.add_argument("--rows", default="8000,26000")
    ap.add_argument("--repeat", type=int, default=1)
    args = ap.parse_args(argv)
    costs = StockCosts.from_yaml()
    print("assets  rows    fills  reference s/run  runs/h/core  nautilus s/run  runs/h/core  ratio")
    for n in (int(x) for x in args.rows.split(",")):
        for m in (int(x) for x in args.assets.split(",")):
            p = panel(m, n)
            params = {"targets": {a: 0.9 / m for a in pf.panel_assets(p)}, "band": 0.02, "every": 1}
            ref_s, ref = timed(lambda p=p, params=params: pf.rebalance_mix(params, p, costs), args.repeat)
            nt_s, nt = timed(lambda p=p, params=params: npf.run(pf.rebalance_mix, params, p, costs), args.repeat)
            gap = float(np.max(np.abs(nt["ret"].to_numpy() - ref["ret"].to_numpy())))
            print(
                f"{m:6d}  {n:5d}  {ref.attrs['n_trades']:6d}  {ref_s:15.3f}  {3600 / ref_s:11.0f}  "
                f"{nt_s:14.3f}  {3600 / nt_s:11.0f}  {nt_s / ref_s:5.1f}   (max |ret gap| {gap:.1e})",
                flush=True,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
