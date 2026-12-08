# Owner answers: QA round 1 (2026-12-07, in chat)

## What the owner said

After the first qa-tester round ([report](../qa/2026-12-07.md), [findings](../qa/FINDINGS.md)), the lab asked five
questions. The owner answered:

> "yes to all, go with your recommendations"

The questions and the recommendations the owner accepted:

| # | Question | Recommendation accepted | Finding |
|---|---|---|---|
| 0 | Should the 7 failing tests be fixed now, as tests-only fixes like TESTING.md #86? | Yes, before anything else runs on main | Q18 |
| 1 | Should the lab turn off MLflow's usage tracking with one setting? | Yes | Q3 |
| 2 | Should technical.md say customers may save a cap of 1, 2, 4, 8 or none, as decided on 2026-11-26? | Yes | Q1 |
| 3 | Should a buy-the-dip "buy" mean "spend this many dollars" (it never sells) rather than "move to these weights"? | Dollars for the app, and the docs fixed either way | Q6 |
| 4 | When the brake buys back for a buy-the-dip customer who started all in cash, should it buy crypto, and should it wait before starting a new dip ladder? | Decide before the app combines the two tools | Q13 |

## What was done (2026-12-07)

- **Q18, done.** Tests only, nothing narrowed: TESTING.md #89. Each of the 7 tests now reads the costs from
  `config/costs.yaml`, or tells the 2x setting from 1x by gas, as #86 did. The hand computation of
  `test_coin_costs_read_the_small_coin_multiplier` runs on a fixed cost file with the placeholder values it pinned
  before. The two "zero-fee copy" tests that passed for the wrong reason now change a fee that is not already 0.
- **Q3, done.** `lab/tracking/__init__.py` sets `MLFLOW_DISABLE_TELEMETRY=true` before any module of the package
  imports MLflow (TESTING.md #90). A new test, `tests/test_tracking.py::test_logging_a_study_sends_no_telemetry`,
  runs a study and logs it in a fresh process with the CI variables removed. The process makes no network request,
  whether the shell leaves the switch unset or sets it to `false`. On the old code the test sees MLflow's requests.
  No study's config hash covers `lab/tracking/`.
- **Q1, done.** `docs/app/technical.md`'s save rule now names the choices: 1, 2, 4 or 8 rebalances in any 30 days,
  or none. It adds that the app never sets a cap above 2 on its own. Four sentences in features.md, product.md and
  README.md that said "any cap up to 2" are now dated before 2026-11-26. A plain regression test pins this:
  `tests/qa/test_qa_holdmix.py::test_the_app_docs_let_the_customer_save_every_cap_the_config_offers`.
- **Q6, decided, fix pending.** In the app, a ladder buy spends a number of dollars, split f / (1 - f) between BTC and
  ETH at the fill. It never sells. A limit fix stays the only order that sells. The lab's `lab/runner/dipbuy.py` sends
  target weights today (PLAN.md section 5), so it does not yet make the app's decisions. Changing it changes
  buy-the-dip's engine, which run 0 is hashed on. The work belongs to `quant-researcher` and needs:
  - a dated amendment to `research/buy-the-dip/PLAN.md`;
  - the engine change, with its tests;
  - a rerun of the study as a new run, with run 0 kept on record.
  It waits for the owner's OK on a token estimate (AGENTS.md "Token cost: warn first"). **Update:** the owner gave
  that OK the same day: [2026-12-07-owner-ok-buy-the-dip-r3.md](2026-12-07-owner-ok-buy-the-dip-r3.md). The docs already say
  "buy ... with X% of my cash", which is the dollars reading, so they need no change for the decision itself.
- **Q13, open.** The owner will decide before the app combines the brake (protect my gains) with the buy-the-dip
  rule. Until then, `READINGS_PINNED['brake']` stays the lab's reading. It is used in tests only, not in the study's
  grid.
