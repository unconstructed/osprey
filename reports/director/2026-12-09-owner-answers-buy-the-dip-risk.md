# Owner answers: buy-the-dip's risk level and a minimum buy size (2026-12-09, in chat)

Written by the lead on 2026-12-09, right after the answer. The exact time of the message is not kept.

## What the lab asked

After `risk-officer`'s review ([2026-12-08-buy-the-dip-steady-fit.md](../risk-officer/2026-12-08-buy-the-dip-steady-fit.md),
asked for in [the owner's answers of 2026-12-08](2026-12-08-owner-answers-buy-the-dip-run1.md)), the lead put four
yes/no questions to the owner in plain words, each with "yes" recommended, and ended with "Yes to all four?":

1. **Stop offering buy-the-dip as a Steady tool?** In run 1 no setting kept its bad-case fall within Steady's 35%
   budget (the smallest was 58.5% on Kraken prices and 41.5% on Binance's).
2. **Show it under the riskiest level instead,** labelled by how far it fell, as the owner decided for "hold this mix"
   ("Label them by risk", 2026-11-22)? On run 1's numbers only Explorer (interim budget 90%) holds every setting. The
   lead named two loose ends for later: Explorer is not yet in `config/risk_levels.yaml`, and Explorer requires a
   stop-loss, which the tool does not have.
3. **Have the researcher design a gentler low-risk version that stops buying at about 20% crypto?** A new study,
   with a cost estimate before it starts.
4. **Set the minimum buy size at 10 USD per coin purchase** (each swap a buy sends), with a warning in the app for
   small wallets?

## What the owner said

> "ok let me know when it's done"

The lab reads this as yes to all four: it answers "Yes to all four?" directly.

## What it covers

1. Buy-the-dip is not a Steady tool. It keeps trading exactly as tested, inside Steady's cash and coin limits.
2. It is shown under the level its past fall fits, by the "Label them by risk" rule. On run 1's numbers that is
   Explorer. Open, for `risk-officer` to propose and the owner to decide: writing Explorer into
   `config/risk_levels.yaml` (an owner-approved change, AGENTS.md hard rule 10), and whether Explorer's stop-loss rule
   applies to a self-directed tool.
3. A Steady version that stops buying at about 20% crypto is to be pre-registered as a new study by
   `quant-researcher` with `risk-officer`. The lab gives the token estimate first and starts only on the owner's OK
   (AGENTS.md "Token cost: warn first").
4. The app plan gets the minimum buy size, in `risk-officer`'s proposed words: each swap a buy sends must be at least
   10 USD; a smaller part stays in USDC and counts as used; limit fixes are always sent; the app warns when the
   settings would send swaps under 10 USD; the 10 USD is checked again whenever gas is re-measured. No lab code
   change and no new run now. QA finding Q14 closes with it. The NautilusTrader rerun of the numbers customers will
   see (AGENTS.md "Self-directed tool studies") uses the minimum.

Every number here is SCOUTING: the reference engine on the 2017-2022 train years.
