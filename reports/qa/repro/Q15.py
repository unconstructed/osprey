# QA finding Q15 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q15.py
"""docs/app/features.md's buy-the-dip row says the study is 'not yet run'; research/buy-the-dip/RESULTS.md says run 0 ran."""
from pathlib import Path

for i, line in enumerate(Path("docs/app/features.md").read_text().splitlines(), 1):
    if line.startswith("| Buy-the-dip rule"):
        print(f"docs/app/features.md:{i}: ...{line[-160:]}")
        print("expected: the row records run 0 (default Y 30%, Z 10%, X 25%, M 100%, NOT ROBUST)")
        print("actual: 'not yet run' in the row:", "not yet run" in line)
print("research/buy-the-dip/RESULTS.md, first lines:")
print("\n".join(Path("research/buy-the-dip/RESULTS.md").read_text().splitlines()[:6]))
