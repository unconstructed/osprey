# QA finding Q5 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q5.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Q3: is a limit fix a 'counted' rebalance? The docs and the code say both.
Prints the passages, then one run of the app default above 5,000 USD (50% band, cap 1) at 78% crypto on the QA
'crash80' market: check_path (the cap the code enforces) leaves limit fixes out, path_metrics' 'counted orders'
(max_in_30d, rebalances_per_30d) puts them in."""
import re

from lab.runner import holdmix as hm
from tests.qa import helpers as H
from tests.qa import scenarios as S


def show(path, pattern):
    for i, line in enumerate(open(path), 1):
        m = re.search(pattern, line)
        if m:
            s = max(0, m.start() - 60)
            print(f"  {path}:{i}: ...{line[s:m.end() + 80].strip()}...")

print("Says limit fixes are NOT among the cap's rebalances:")
show("config/risk_levels.yaml", r"they are not among")
show("docs/app/features.md", r"They are not among the 2")
show("docs/app/features.md", r"At most 2 rebalances in any 30 days")
print("Calls limit fixes counted rebalances:")
show("lab/runner/holdmix.py", r"Counted; it restarts the wait")
show("lab/runner/holdmix.py", r"the most counted orders in any")
show("docs/app/features.md", r"up to 7 rebalances in 30 days")

panel = S.panel("crash80", seed=0)
p = dict(w_btc=0.39, w_eth=0.39, band=0.5, wait_days=hm.wait_days(1), headroom=0.02, reset_days=None, **H.limit_params())
r = hm.hold_mix(p, panel, H.costs_at(50_000))
hm.check_path(r, wait=p["wait_days"])  # passes: the cap of 1 holds for band and reset trades
m = hm.path_metrics(r, targets=(0.39, 0.39), band=0.5, wait=p["wait_days"], **H.limit_params())
print(f"crash80, 78% crypto, 50% band, cap 1: reasons {dict(zip(*__import__('numpy').unique(r.attrs['reasons'], return_counts=True), strict=True))}")
print("  check_path: passes (band/reset trades in any 30 days <= 1)")
print(f"  path_metrics max_in_30d ('the most counted orders in any 30 days') = {m['max_in_30d']} (cap the customer picked: 1)")
print(f"  path_metrics rebalances = {m['rebalances']} of which limit fixes = {m['rebalances_limit']}")
