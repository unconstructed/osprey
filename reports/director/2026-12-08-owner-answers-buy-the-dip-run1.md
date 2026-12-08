# Owner answers: buy-the-dip amendment run 1 (2026-12-08, in chat)

Written by the lead on 2026-12-08, right after the answer. The exact time of the message is not kept.

## What the lab asked

After amendment run 1 passed its audit ([research/buy-the-dip/run1/AUDIT.md](../../research/buy-the-dip/run1/AUDIT.md)),
the lead put three yes/no questions to the owner, each with "yes" recommended. In the plain words the owner asked for:

1. **Keep this re-run as the official result?** It changed two things at once: the bug fix (buys spend dollars and
   never sell, amendment R3) and the real trading costs. So we can't say which one caused which difference, but the
   suggested settings came out the same either way.
2. **Have the risk reviewer (`risk-officer`) decide whether this tool belongs in the "Steady" level at all?** Its
   bad-case fall (65-72% of the wallet; the fall 1 window in 10 exceeds) is about twice Steady's 35% budget, and
   so is every setting in the range.
3. **Add a minimum buy size in the app?** Out of 1,171,368 buy legs in run 1, 272 (about 95 USD in all, each at
   most 0.60 USD) cost more in gas than the coin they bought (QA finding Q14).

## What the owner said

> "yea sure"

## What it covers

1. Run 1 is buy-the-dip's reported result: default Y 30%, Z 10%, X 25%, M 100%, labelled NOT ROBUST, SCOUTING
   ([run1/RESULTS.md](../../research/buy-the-dip/run1/RESULTS.md)). Run 0 stays on record, unchanged. No third run
   that changes one thing at a time.
2. `risk-officer` reviews whether the buy-the-dip template belongs at Steady, and what would have to change if it
   does not (another level, or a narrower range). It writes a recommendation; it changes no config and no range
   without the owner's written approval.
3. The app gets a minimum buy size for the buy-the-dip template, so a leg too small to be worth its gas is not sent.
   The value is not set yet: `risk-officer` proposes it with the review in 2, from `config/costs.yaml` and run 1's
   counts, for the owner to approve. No lab code changes and no new run (QA finding Q14 stays open until the rule
   is written into `docs/app/`).

Before `risk-officer` starts, the lab gives the owner a token estimate and waits for an OK (AGENTS.md "Token cost:
warn first").
