# Owner answers: the buy-the-dip-steady plan and step 2 (2026-12-09, in chat)

Written by the lead on 2026-12-09, right after the answer. The exact time of the message is not kept.

## What the lab asked

After the pre-registration of [buy-the-dip-steady](../../research/buy-the-dip-steady/PLAN.md) was written, reviewed by
`risk-officer` and `backtest-auditor` and committed (`f4524fb`), the lead put three yes/no questions to the owner in
plain words, each with "yes" recommended, and asked for an OK on step 2's cost. The message ended with: "Yes to all
three questions, and OK to start step 2 at about 3.5 million tokens?"

1. **When prices rise and push crypto above the limit, should the tool sell back down at the next daily check?**
   Without this, crypto drifts far above the limit in a boom and the falls wouldn't fit.
2. **Should "fits Steady" be judged by the worst fall in any two-year period?** That's stricter than the "bad case"
   used for the old version.
3. **Should those sell-backs always go through, never delayed by a waiting period or a monthly trade cap?** The whole
   safety test depends on the limit holding.

Step 2 (build the tool's code and tests, a code review and a fix check, the test tiers, the timing A1, run 0, the
write-up and one audit) was estimated at about 3.5 million tokens written (3 to 4.5 million) and about 175 million
re-read from cache, over 8 to 12 hours. A leaner option at about 2.5 million was offered and not recommended.

## The owner's answer

"Yes sure go ahead"

## What the lab takes it to cover

- Yes to question 1: the deciding reading is **trim** (PLAN.md section 4 (a)); "stop buying only" stays a description.
- Yes to question 2: the fall that decides is the **worst** fall over the two-year windows (PLAN.md sections 1 and 9).
- Yes to question 3: ceiling sales are treated like Steady's limit fixes: always sent, never delayed, outside any
  trade cap.
- No objection to what `risk-officer` set in section 13 (the ceilings 10%, 15%, 20% and 25%, and that every setting at
  a ceiling must fit): section 13 stands as the candidate range.
- The OK for step 2 at the estimate given (about 3.5 million tokens written), not the leaner option. If the job runs
  well past the estimate, the lead stops and tells the owner (AGENTS.md "Token cost: warn first").

Recorded in PLAN.md section 12 as amendment O1.

## Later: the overrun (2026-12-10, in chat)

Step 2 ran past its estimate: about 5 million tokens by the end of run 0, against about 3.5 million. The lead stopped
before the write-up and audit and asked: "Go ahead with the write-up and audit in the lean version, at about 1 million
more tokens?" (the lean version: one write-up and one independent audit, with no separate fact-check round; the full
version about 2 million more). The owner answered:

"yes go ahead lean version"

So the write-up (RESULTS.md) and one `backtest-auditor` audit (AUDIT.md) run at about 1 million more tokens, about
6 million for step 2 in all.
