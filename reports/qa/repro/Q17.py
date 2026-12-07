# QA finding Q17 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q17.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""protect-my-gains time per bar against history length (hourly_long prefixes): the re-running costs one full pass per
stop (protect.py module docstring), so a brake that fires often grows ~ stops x bars."""
import os
import time

from lab.runner import protect as P
from tests.qa import helpers as H
from tests.qa import scenarios as S

ph = S.panel("hourly_long")
lim = H.steady_limits()
c = H.costs_at(5000)
tool = P.tool_params((0.58, 0.20), lim, band=0.3, wait=1)
for n in (8_760, 17_520, 35_040, 52_584):
    piece = ph.iloc[:n]
    sig = P.index_signal(piece, 0.58 / 0.78)
    t = time.process_time()
    r = P.protect({**tool, "line": "A", "level": 0.10, "mode": "wait30", "reading": "counts"}, piece, c, sig)
    s = time.process_time() - t
    print(f"n {n:6}  stops {len(r.attrs['stops']):3}  cpu {s:6.2f}s  us/bar {1e6*s/n:7.1f}  us/bar/stop {1e6*s/n/max(1,len(r.attrs['stops'])):5.2f}  load {os.getloadavg()[0]:.2f}", flush=True)
