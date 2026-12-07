# QA finding Q2 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q2b.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Repro: with a drift band of 0 on prices that return exactly to an earlier fill price (two-decimal prices, as real
quotes are), nautilus_portfolio.run(portfolio.rebalance) sends real trades that portfolio.rebalance does not.

portfolio.py's weight at a close whose price equals the fill price is exactly the target, so band 0 orders nothing.
Nautilus reads the weight from 12-decimal balances (0.579999999999258), the rule sees drift and orders; the next
open gaps, so the order trades a real leg (1.58 USD, paying 0.157 USD) and the next close orders it back.
Documented differences cover round-off legs (never sent) and an order that "fills nothing"; not these.
Run from the repo root: uv run python <this file>"""
import numpy as np

from lab.runner import nautilus_portfolio as NP
from lab.runner import portfolio as P
from tests.qa import helpers as H
from tests.qa import scenarios as S


def documented_end(ref):
    f = ref.attrs["fills"]
    small = ((f["weight_after"] - f["weight_before"]).abs() <= NP.MIN_LEG) | (f["units"] < 1e-12)
    return int(f.loc[small, "bar"].min()) if small.any() else len(ref)


panel = S.panel("discrete", seed=1)
params = {"w_btc": 0.58, "w_eth": 0.0, "band": 0.0, "every": 1, **H.limit_params(), "headroom": 0.02}
for wallet, every in ((5_000, 1), (50, 1), (500, 1), (50_000, 1), (1_000_000, 1), (5_000, 7)):
    costs = H.costs_at(wallet)
    ref = P.rebalance({**params, "every": every}, panel, costs)
    nt = NP.run(P.rebalance, {**params, "every": every}, panel, costs)
    end = documented_end(ref)
    rf = set(ref.attrs["fills"]["bar"].tolist())
    nf = set(nt.attrs["fills"]["bar"].tolist())
    extra = sorted(b for b in nf - rf if b < end)
    print(f"wallet {wallet:>9} every {every}: bars compared 0..{end - 1}; Nautilus fill bars portfolio.py lacks: "
          f"{extra[:8]}{' ...' if len(extra) > 8 else ''} (expected: none)")
costs = H.costs_at(5_000)
ref = P.rebalance(params, panel, costs)
nt = NP.run(P.rebalance, params, panel, costs)
print("close 29: portfolio.py w_BTC", repr(ref["w_BTC"].iloc[29]), "orders at 29:", 29 in ref.attrs["orders"])
print("close 29: Nautilus     w_BTC", repr(nt["w_BTC"].iloc[29]), "orders at 29:", 29 in nt.attrs["orders"])
fn = nt.attrs["fills"]
print(fn[fn["bar"].isin([30, 31])][["bar", "asset", "side", "usd", "cost", "weight_before", "weight_after"]])
d = np.abs(ref["ret"].to_numpy()[:32] - nt["ret"].to_numpy()[:32])
print("largest ret difference on bars 0..31:", f"{d.max():.3e}", "at bar", int(d.argmax()), "TOL", NP.TOL)
