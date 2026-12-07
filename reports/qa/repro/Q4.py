# QA finding Q4 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q4.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Q1 repro: the docs say slippage grows with trade size; the measured table as read falls above 1,000 USD."""
import re
from pathlib import Path

from lab.costs.fees import fee_usd
from lab.runner import momentum as M
from lab.runner.reference import Costs

root = Path(__file__).resolve().parents[0]
for path, pat in (("AGENTS.md", r"slippage \(grows with trade size\)"), ("lab/costs/fees.py", r"slippage that grows with the trade's size")):
    text = Path(path).read_text()
    m = re.search(pat, text)
    line = text[: m.start()].count("\n") + 1 if m else None
    print(f"{path}:{line}: {m.group(0) if m else 'NOT FOUND'}")
c = Costs.from_yaml()
print("measured table (config/costs.yaml as read):", c.slippage_bps)
print("expected (docs): slippage non-decreasing in trade size")
for x in (100, 1000, 10_000, 50_000, 1_000_000):
    print(f"  slippage({x:>9,} USD) = {c.slippage(x):6.2f} bps   all-in rate = {c.rate(x) * 1e4:6.2f} bps")
print("actual: slippage(10,000) < slippage(1,000):", c.slippage(10_000) < c.slippage(1_000))
minor = M.coin_costs().minor
print("small coin (x2): a 48,000 USD swap costs", round(fee_usd(minor, 48_000), 4),
      "USD, a 50,000 USD swap", round(fee_usd(minor, 50_000), 4), "USD (the bigger trade costs fewer dollars)")
