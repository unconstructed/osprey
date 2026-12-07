# QA finding Q1 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q1.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Q2: docs/app/technical.md says a cap above hold_mix_max_rebalances_per_30d (2) is refused on save; the same
section, features.md, the config and the owner's record (2026-11-26) say the customer may pick 4, 8 or none."""
import re

import yaml

steady = yaml.safe_load(open("config/risk_levels.yaml"))["steady"]
print("config: max =", steady["hold_mix_max_rebalances_per_30d"], " choices =", steady["hold_mix_rebalances_per_30d_choices"])
for path, pat in (("docs/app/technical.md", r"On save, the customer's cap must be at most that number.{0,200}"),
                  ("docs/app/technical.md", r"Since 2026-11-26 the customer may raise it.{0,120}"),
                  ("docs/app/technical.md", r"\(`hold_mix_max_rebalances_per_30d: 2`\), never from a number in code.{0,60}"),
                  ("docs/app/features.md", r"The customer can pick a cap of 1, 2, 4 or 8.{0,60}"),
                  ("reports/director/2026-11-26-owner-answer-hold-mix-cap-choices.md", r"is no longer a ceiling for the customer")):
    for i, line in enumerate(open(path), 1):
        m = re.search(pat, line)
        if m:
            print(f"{path}:{i}: {m.group(0)}")
above = [c for c in steady["hold_mix_rebalances_per_30d_choices"] if c == "none" or c > steady["hold_mix_max_rebalances_per_30d"]]
print("expected: every choice can be saved; technical.md's save rule refuses:", above)
