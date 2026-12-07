# QA finding Q11 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q11.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Q3 repro: AGENTS.md's quoted config/costs.yaml block lacks small_coin_cost_multiplier, which the file holds."""
import re
from pathlib import Path

import yaml

text = Path("AGENTS.md").read_text()
m = re.search(r"```yaml\n(# config/costs\.yaml[^\n]*\n.*?)```", text, re.S)
doc = yaml.safe_load(m.group(1))
raw = yaml.safe_load(Path("config/costs.yaml").read_text())
print("expected: the quoted block's keys = the file's keys:", sorted(raw))
print("actual:   AGENTS.md block keys:", sorted(doc))
print("in the file only:", sorted(set(raw) - set(doc)), "value", raw.get("small_coin_cost_multiplier"))
