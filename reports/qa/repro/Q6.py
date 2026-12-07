# QA finding Q6 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q6.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Repro: a buy-the-dip ladder 'buy' is a target-weight order, so it is not 'X% of my cash' and can sell a coin.

The ladder's order is the weights at close t plus (f, 1-f) * piece / V_t (PLAN.md section 5; dipbuy docstring),
filled at the open of t+1. Any move between close t and that open is rebalanced into the order, so the cash used is
not the piece, the BTC/ETH split is not f, and a coin can be SOLD, which PLAN.md sections 5 and 15 say the ladder
never does ("The ladder never sells; only a limit fix does"). docs/app/features.md promises "buy crypto with X% of
my cash ... until at most M% of my cash is used".
Run from the repo root: uv run python <this file>"""
import sys
from dataclasses import replace

import numpy as np
import pandas as pd

sys.path.insert(0, ".")
from lab.runner import dipbuy as DB
from lab.runner import portfolio as pf
from lab.runner.reference import Costs

ZERO = replace(Costs.zero(), capital_usd=5000.0)
LIM = {"min_cash": 0.20, "max_coin": 0.60}
idx = pd.date_range("2020-01-01", periods=5, freq="D", tz="UTC", name="ts")


def bars(closes, opens):
    c, o = np.asarray(closes, float), np.asarray(opens, float)
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * 1.005, "low": np.minimum(o, c) * 0.995,
                         "close": c, "volume": np.full(5, 1000.0)}, index=idx)


def ladder_buy(btc_open3, eth_open3):
    """Both coins fall 15% at close 2 (Y 10%: trigger, line 1 crossed, one piece of 10% of the cash); row 3 opens at
    the given prices and closes there."""
    btc = bars([100, 100, 85, btc_open3, btc_open3], [100, 100, 100, btc_open3, btc_open3])
    eth = bars([100, 100, 85, eth_open3, eth_open3], [100, 100, 100, eth_open3, eth_open3])
    panel = pf.make_panel({"BTC": btc, "ETH": eth}, snapshot_id="repro")
    p = {"kind": "dip", "Y": 0.10, "Z": 0.10, "X": 0.10, "M": 1.0, "s0": 0.3, "f": 0.5, **LIM}
    res = DB.dip_buy(p, panel, ZERO, DB.dip_signal(panel, 0.5))
    row = res.attrs["buys"].iloc[0]
    fills = res.attrs["fills"]
    legs = fills[fills["bar"] == int(row["close"]) + 1][["asset", "side", "usd"]]
    net = legs.loc[legs.side == "buy", "usd"].sum() - legs.loc[legs.side == "sell", "usd"].sum()
    return row["sent"], legs, net


print("case 1: row 3 opens BTC +30%, ETH -30% (zero costs)")
piece, legs, net = ladder_buy(110.5, 59.5)
print(legs.to_string(index=False))
print(f"  expected: BTC buy and ETH buy of {piece / 2:.2f} USD each, no sell")
print(f"  actual:   {[(a, s, round(u, 2)) for a, s, u in legs.values.tolist()]}")
print("case 2: row 3 opens both coins -30% (zero costs)")
piece, legs, net = ladder_buy(59.5, 59.5)
print(f"  expected: cash used = the piece, {piece:.2f} USD")
print(f"  actual:   cash used {net:.2f} USD = {net / piece:.3f} x the piece")

print("case 3: tests/qa/scenarios crash80 seed 2 (opens within a few bp of the previous close), 5,000 USD, 1x costs,")
print("         Y 30% Z 20% X 25% M 25%, start 30% crypto, f 0.75: the ladder's cash used against M x B")
sys.path.insert(0, ".")
from tests.qa import helpers as H  # noqa: E402
from tests.qa import scenarios as S  # noqa: E402

panel = S.panel("crash80", 2)
p = {"kind": "dip", "Y": 0.30, "Z": 0.20, "X": 0.25, "M": 0.25, "s0": 0.3, "f": 0.75, **LIM}
res = DB.dip_buy(p, panel, H.costs_at(5000), DB.dip_signal(panel, 0.75))
lad = res.attrs["ladders"][0]
b = res.attrs["buys"]
fills = res.attrs["fills"]
net = 0.0
for c in b.loc[(b["ladder"] == 0) & (b["sent"] > 0), "close"]:
    leg = fills[fills["bar"] == int(c) + 1]
    net += leg.loc[leg.side == "buy", "usd"].sum() - leg.loc[leg.side == "sell", "usd"].sum()
print(f"  expected: at most M x B = {0.25 * lad['base']:.4f} USD (before fees)")
print(f"  actual:   {net:.4f} USD moved from cash into coins ({net / (0.25 * lad['base']):.6f} x M x B)")
