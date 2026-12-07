# QA finding Q10 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q10.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Q2 repro: above the largest measured size (50,000 USD) slippage is held at the table's minimum, which the
docstring calls pessimistic."""
import inspect

from lab.runner.reference import Costs

c = Costs.from_yaml()
doc = inspect.getdoc(Costs.slippage)
print("Costs.slippage docstring:", doc.replace("\n", " "))
print("measured table:", c.slippage_bps, "largest measured size", c.slippage_bps[-1][0])
print("expected (pessimistic): slippage beyond the measured sizes no lower than any measured value, i.e. >=",
      max(b for _, b in c.slippage_bps), "bps")
for x in (100, 1000, 50_000, 300_000, 600_000, 1_000_000, 5_000_000):
    print(f"  actual slippage({x:>9,} USD) = {c.slippage(x):5.2f} bps, all-in {c.rate(x) * 1e4:5.2f} bps")
print("a 1,000,000 USD wallet's first buy of 60% (600,000 USD) pays", round(c.rate(600_000) * 600_000 + c.gas_usd_per_trade, 2),
      "USD; a 1,000 USD swap pays", round(c.rate(1000) * 1e4, 2), "bps")
