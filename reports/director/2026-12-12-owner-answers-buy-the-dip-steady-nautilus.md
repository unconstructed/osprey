# Owner answers: buy-the-dip-steady after the NautilusTrader rerun (2026-12-12, in chat)

Written by the lead from the owner's words in chat. The questions came from `risk-officer`'s final check
([reports/risk-officer/2026-12-12-buy-the-dip-steady-nautilus-check.md](../risk-officer/2026-12-12-buy-the-dip-steady-nautilus-check.md)),
after the NautilusTrader rerun passed its audit
([research/buy-the-dip-steady/nautilus/NAUTILUS.md](../../research/buy-the-dip-steady/nautilus/NAUTILUS.md),
`AUDIT.md`: PASS).

The lead asked:

1. Use the corrected customer text? (The draft said "it never lets crypto grow past 20%", which is untrue: crypto
   closed above the ceiling on a median of 26 days in two years, at most 22.9%, before the daily sale back; and
   "until all of that cash is used" contradicts the 18% buy stop.)
2. Write the allowed limits (10%, 15%, 20%) and the 20% default into the risk settings file, with tests?
3. Before launch, test the tool on a paper account at the suggested settings, and add an app demo that replays a
   past crash to show the daily sale back to the limit, the 10 USD minimum and the buy stop working?

The owner answered: **"yes to all three"**.

What follows:

- (1) `docs/app/` takes `risk-officer`'s corrected text (section 2 of the check).
- (2) `risk-officer` writes the `steady` entry's buy-the-dip keys into `config/risk_levels.yaml` as drafted in
  section 3 of the check, with tests that read them; the full and deep tiers run on the commit. This moves the
  config hash of studies that hash that file, as #55 and #81 did. Amendment N1's pin of `risk_levels.yaml` (point
  5 (c)) means any later N1 rerun needs its own dated amendment first; none is planned.
- (3) A launch requirement, recorded in `docs/app/`: a paper-account check at the suggested settings and an app
  replay of a past crash, before the tool is offered. Nothing runs now.
- Still open, not asked: what "pause" does for this tool. If a pause also stops the sales back to the ceiling, the
  customer text needs one more sentence (the check gives it).
