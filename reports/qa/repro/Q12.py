# QA finding Q12 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q12.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Q2 repro: nautilus.TOL (1e-9) is derived for a 10,000 USD book at a price of 100,000 (nautilus.py docstring), but the
app offers 50 USD wallets. A buy is rounded down to 1e-12 coin units, which leaves up to 1e-12 x price / book of the
target in cash: 2e-9 of a 50 USD book at BTC 100,000, so position and turnover differ from the reference by more than
TOL. In a 99.6% fall (the ruin scenario) the leftover cash grows against the shrinking coin value and ret differs too."""
import numpy as np
import pandas as pd

from lab.runner import nautilus, reference
from lab.runner.reference import Costs
from tests.qa import scenarios as S

COLS = ["ret", "position", "turnover", "cost"]
n = 30
c = 100_003.17 * np.cumprod(np.r_[1.0, np.full(n - 1, 1.004)])
o = np.r_[c[0], c[:-1]]
idx = pd.date_range("2025-01-01", periods=n, freq="D", tz="UTC", name="ts").as_unit("us")
bars = pd.DataFrame({"open": o, "high": np.maximum(o, c), "low": np.minimum(o, c), "close": c, "volume": 1.0}, index=idx)
for wallet in (50.0, 10_000.0):
    costs = Costs.from_yaml(capital_usd=wallet)
    for rule, p in ((reference.buy_and_hold, {"weight": 0.5}),):
        ref, nt = rule(p, bars, costs), nautilus.run(rule, p, bars, costs)
        d = np.abs(nt[COLS].to_numpy() - ref[COLS].to_numpy()).max(axis=0)
        print(f"wallet {wallet:>8} {rule.__name__:12} expected max diff <= TOL {nautilus.TOL}; actual", dict(zip(COLS, d, strict=True)))
ruin = S.bars("ruin", 0)
costs = Costs.from_yaml(capital_usd=50.0)
ref, nt = reference.buy_and_hold({}, ruin, costs), nautilus.run(reference.buy_and_hold, {}, ruin, costs)
d = np.abs(nt[COLS].to_numpy() - ref[COLS].to_numpy()).max(axis=0)
print("ruin, 50 USD, buy_and_hold: expected max diff <= TOL; actual", dict(zip(COLS, d, strict=True)))
