# QA finding Q2 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q2.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Q1 repro: constant_mix with band 0 decides differently on Nautilus at a close where the price equals the fill open.

BTC at 100,000 USD, the study's default book of 10,000 USD, costs from config/costs.yaml.
Bar 1 fills the first buy at 100,000; bars 1-2 are flat (close == fill open), so the reference's weight is exactly
0.5 at close 1 and close 2 and the band-0 rule sends nothing. Nautilus holds 0.5 + ~1e-11 (the buy is rounded down
to 1e-12 coin units: 1e-12 x 100,000 / 10,000 = 1e-11 of the book, above the 12-decimal rounding of the weight the
rule sees), so it decides to rebalance at close 2 and pays a real leg at bar 3's moved open plus gas.
"""
import numpy as np
import pandas as pd

from lab.runner import nautilus, reference
from lab.runner.reference import Costs

closes = [100_000.0, 100_000.0, 100_000.0, 101_000.0, 101_000.0]
opens = [100_000.0, 100_000.0, 100_000.0, 100_500.0, 101_000.0]
index = pd.date_range("2025-01-01", periods=len(closes), freq="D", tz="UTC", name="ts").as_unit("us")
bars = pd.DataFrame({"open": opens, "high": [max(o, c) for o, c in zip(opens, closes, strict=True)],
                     "low": [min(o, c) for o, c in zip(opens, closes, strict=True)], "close": closes, "volume": 1.0}, index=index)
params = {"weight": 0.5, "every": 1, "band": 0.0}
costs = Costs.from_yaml(capital_usd=10_000.0)
ref = reference.constant_mix(params, bars, costs)
nt = nautilus.run(reference.constant_mix, params, bars, costs)
pd.set_option("display.width", 200)
print("expected (reference) fills:", list(ref.attrs["trades"]["ts"].dt.strftime("%Y-%m-%d")))
print("actual   (Nautilus)  fills:", list(nt.attrs["trades"]["ts"].dt.strftime("%Y-%m-%d")))
print("Nautilus weight at close 2:", repr(nt["position"].iloc[2]), "reference:", repr(ref["position"].iloc[2]))
print("expected cost on bar 3 (reference):", ref["cost"].iloc[3], " actual (Nautilus):", nt["cost"].iloc[3])
print("max |ret| difference:", (nt["ret"] - ref["ret"]).abs().max(), "vs nautilus.TOL", nautilus.TOL)

# The same with the 50/50 monthly benchmark (every 30): flat for 31 bars at 100,000, then moving. The reference
# skips the rebalance at close 30 (weight exactly 0.5) and waits to close 60; Nautilus rebalances at bar 31
# (a small gap at bar 31's open: at a gapless open the leg is below MIN_LEG and nothing is sent).

n = 70
c = np.r_[np.full(31, 100_000.0), 100_000.0 * np.cumprod(np.full(n - 31, 1.01))]
o = np.r_[c[0], c[:-1]]
o[31] = 100_050.0  # a small gap at the open after the flat close (real bars open at the first trade)
idx = pd.date_range("2025-01-01", periods=n, freq="D", tz="UTC", name="ts").as_unit("us")
b2 = pd.DataFrame({"open": o, "high": np.maximum(o, c), "low": np.minimum(o, c), "close": c, "volume": 1.0}, index=idx)
p2 = {"weight": 0.5, "every": 30}
r2 = reference.constant_mix(p2, b2, costs)
n2 = nautilus.run(reference.constant_mix, p2, b2, costs)
print("monthly 50/50, expected (reference) fill bars:", [int(i) for i in np.flatnonzero(r2["turnover"].to_numpy())])
print("monthly 50/50, actual   (Nautilus)  fill bars:", [int(i) for i in np.flatnonzero(n2["turnover"].to_numpy())])
print("monthly 50/50, max |position| difference:", (n2["position"] - r2["position"]).abs().max())
