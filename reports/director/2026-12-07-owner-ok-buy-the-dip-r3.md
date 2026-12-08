# Owner OK: buy-the-dip dollar buys (QA finding Q6) and the doc fixes Q4, Q5, Q11, Q15 (2026-12-07, in chat)

Written by the lead on 2026-12-08, after the R3 build's reviews (TESTING.md #94, #95) found that R3 and the study
README cited an approval with no dated record of it. The approval below was given in chat on 2026-12-07, before the
R3 build started (the build's workflow launched at 23:50 UTC that day). The exact time of the message is not kept.

## What the lab asked

After the owner's answers to QA round 1 ([record](2026-12-07-owner-answers-qa-round-1.md)), two jobs waited for an
OK on a token estimate (AGENTS.md "Token cost: warn first"):

1. **Buy-the-dip dollar buys (Q6).** Make the engine support "spend this many dollars" orders that never sell, write
   a dated amendment to `research/buy-the-dip/PLAN.md`, rerun the study as amendment run 1 (run 0 stays on record),
   and have it audited. Estimate given: about 2 million tokens written and about 100 million re-read from cache,
   4 to 8 hours.
2. **The four doc findings Q4, Q5, Q11 and Q15,** fixed now with regression tests. Estimate given: about 100,000
   tokens.

## What the owner said

> "yes to both, go with your recommendations"

## What it covers

- Amendment R3 (`research/buy-the-dip/PLAN.md` section 12), the engine change (`lab/runner/dollars.py`,
  `lab/runner/dipbuy.py`), its tests, the rebuilt data snapshot R3 pins (`6914f1d7a5c206c8`), amendment run 1 on
  the train window, and its audit by `backtest-auditor`.
- Run 1 uses `config/costs.yaml` as it stands (the measured, owner-approved costs of 2026-11-25), so it differs from
  run 0 in both the order type and the costs. The lab recommended reporting run 1 as it is, with that said plainly,
  rather than adding a third run that changes one thing at a time; the owner has not answered that question.
- The doc fixes Q4, Q5, Q11 and Q15: done in `9df4e37`, recorded in `1cf3456`.
- It does not cover Q13 (the brake with the buy-the-dip rule), which stays open, or Q14 (a leg that buys less coin
  than the gas it pays), which waits for the owner's decision.
