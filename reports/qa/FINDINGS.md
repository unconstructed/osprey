# QA findings

This file lists every finding of the qa-tester (`.claude/agents/qa-tester.md`), open and closed. Each open finding has a strict
xfail in `tests/qa/test_findings.py`, and its reason starts with the finding's id. Each finding has a repro script in
`reports/qa/repro/`; run it from the repo root.

Severity:
- critical: wrong money.
- major: docs and code disagree on something a customer sees, engines disagree beyond documented differences, or a hard rule is broken.
- minor: a crash on input the app never sends, a slowdown, or a smaller gap.
- note: worth knowing.

The fixer logs the bug in TESTING.md section 4 and sets the status here to "closed (<commit>)".

Round 1: 2026-12-07, base commit `31ac579`, hypothesis seed `20261207`, synthetic data only (no `data/catalog/`).
Each finder reproduced their finding twice. A reproduce skeptic confirmed every finding. Most were also read against the
docs and the TESTING.md bug log by a spec skeptic. Duplicates found by several journeys are merged here, and their sources are named.

## Open

| Id | Found | Feature | Severity | Kind | One line | Repro | Owner | Status |
|---|---|---|---|---|---|---|---|---|
| Q2 | 2026-12-07 | The engines (Nautilus, band 0) | major | engine-difference | At a close equal to the last fill price, a band-0 rule trades on Nautilus where the reference does not. The 1e-12-unit rounding survives the 12-decimal weight the rule sees, so Nautilus sends a real leg that pays gas, in both `nautilus.py` and `nautilus_portfolio.py` | `uv run python reports/qa/repro/Q2.py`; `uv run python reports/qa/repro/Q2b.py` | lab-engineer | open |
| Q7 | 2026-12-07 | Bold momentum | minor | code-bug | When a book is force-sold to exactly 0 USD (every holding delisted for less than its gas, 50 USD wallet, K = 3), the engine divides 0 by 0. The result is NaN rows with no error, or a "nan%" refusal | `uv run python reports/qa/repro/Q7.py` | quant-researcher | open |
| Q8 | 2026-12-07 | Bold momentum | minor | code-bug | `WARMUP` = 200 leaves the `btc_sma200` filter off at the Monday that sets a walk-forward block's first kept rows, so 1 to 5 rows hold only USDC | `uv run python reports/qa/repro/Q8.py` | quant-researcher | open |
| Q9 | 2026-12-07 | Search and MLflow tracking | minor | code-bug | A trial left RUNNING by a killed search worker is counted by the walk-forward (DSR) but is never logged to MLflow, on this or any later call | `uv run python reports/qa/repro/Q9.py` (add `--kill` for a real SIGTERM) | lab-engineer | open |
| Q10 | 2026-12-07 | The costs a customer pays | note | doc-mismatch | Above 50,000 USD, slippage is held at 5 bps, the lowest value on the measured curve, and `Costs.slippage`'s docstring calls this "pessimistic". Nothing was measured above 50,000 USD | `uv run python reports/qa/repro/Q10.py` | lab-engineer | open |
| Q12 | 2026-12-07 | The engines (Nautilus precision) | note | engine-difference | `nautilus.TOL` (1e-9) is derived for a 10,000 USD book. At a 50 USD wallet with BTC near 100,000 USD, both Nautilus runners differ from the reference by up to 1.7e-9 (4e-8 at BTC 1e7). The decisions are identical and the money is under 1e-7 USD | `uv run python reports/qa/repro/Q12.py`; `Q12b.py`; `Q12c.py` | lab-engineer | open |
| Q13 | 2026-12-07 | Buy-the-dip rule with protect my gains | note | doc-mismatch | Behind a brake, the dip rule's buy-back restores only the start's mix, which is nothing for an all-USDC start. It also re-arms the ladder, which re-triggers at once: 9 ladders after 9 buy-backs on crash80, against 1 without the brake | `uv run python reports/qa/repro/Q13.py` | quant-researcher | open: the owner decides before the app combines the two tools (2026-12-07) |
| Q16 | 2026-12-07 | Steady studies' rules on Nautilus | note | code-bug | `nautilus_portfolio.run` and `wrap` refuse `volsteady.vol_backtest` and `downvol.downvol_backtest` ("not a portfolio rule"). The same decisions run through `run(trend.run_states, ...)` and agree to 2.5e-12 | `uv run python reports/qa/repro/Q16.py` | lab-engineer | open |
| Q17 | 2026-12-07 | Protect my gains (stress) | note | perf | Run time per bar grows with history. Each stop triggers a full re-run, so total time is about stops x bars: 24-30 us/bar for 1 hourly year (7 stops), 100-107 us/bar for 6 years (40 stops) | `uv run python reports/qa/repro/Q17.py` | quant-researcher | open |

## Details of the open findings

- **Q2** (found by the Balanced dip-buying and Steady journeys).
  - Single asset: `constant_mix` with band 0, BTC at 100,000 USD, a 10,000 USD book. At a flat close Nautilus sees a
    weight of 0.49999999999696. It fills bars 1, 3 and 4 where the reference fills only 1 and 4: a ret difference of
    2.7e-5. The monthly 50/50 benchmark (constant_mix every 30) fills a month early.
  - Multi-asset: `rebalance` with w_btc 0.58 and band 0 on `discrete` seed 1, at 5,000 USD. Nautilus also fills bars
    30 and 31 (1.58 USD legs, 0.157 USD cost each): a ret difference of 3.2e-5.
  - Reach: wallets of 50 to 5,000 USD show it; at 50,000 USD and above the rounding absorbs it.
  - The rounding comment at `nautilus.py`:220-224, TESTING.md #83 (d) and #87 (d) claim parity in this case.
  - Band 0 is in no study's search box and is not a customer setting. The 50/50 monthly benchmark uses it, and
    exact repeats of a fill price are rare on real data.
- **Q4**. Expected (AGENTS.md:154, `lab/costs/fees.py`:4): slippage does not fall with size. Actual, as read from the
  config: 54 bps at 1,000 USD, 26 at 10,000 and 5 at 50,000. The falling shape comes from 0x's LunarBase source at
  small sizes (reports/costs/2026-11-25.md:48, 62). `tests/test_costs.py::test_slippage_grows_with_size` pins growth on
  the placeholder `Costs()` only. Probable fix: make the docs describe the measured table.
- **Q5**. `config/risk_levels.yaml`:9 and features.md:150 say limit fixes are not among the cap's trades.
  `holdmix.py`:18 says "Counted; it restarts the wait", `path_metrics` counts them, and features.md:76 and 452 say both.
  The behaviour itself is consistent: `check_path` leaves limit fixes out, and 20,790 runs agree with an oracle. Only
  the words differ, plus a metric named as if it measured the cap.
- **Q6**. `dipbuy.py`:614 sends the weights at close t plus (f, 1-f) x piece / V_t, as PLAN.md:128-130 pins.
  `portfolio._simulate` then fills |target - drifted| x V_open. PLAN.md:89, 136 and 471 say "the ladder never sells".
  On real 24/7 opens the overshoot is about 1.0003x M x B; the large effects need ±30% gaps at the open.
- **Q7**. `momentum.py`:414 caps a forced sale's fee at its proceeds, so the book can reach exactly 0. Lines 426, 436,
  446 and 447 then divide by it. TESTING.md rule 5 counts a divide-by-zero inside `lab/` as a bug. Expected: finite
  values (return -1 on the ruin row, then 0), or a clean refusal on the ruin row.
- **Q8**. `_risk_on` needs t >= 199 (`momentum.py`:253-256), but the Monday that decides a block's first kept rows is
  at slice row 193-198. Blocks starting Wednesday to Sunday keep 5 to 1 rows in USDC that a continuous run holds in
  coins. Run 0 is not affected, since no fold chose `btc_sma200`. A `WARMUP` of 206 closes the gap; changing it needs a
  dated amendment before any rerun.
- **Q9**. `mlflow_log.py`:16 and :106-110 skip any trial that is not FINISHED, and no Optuna heartbeat is set, so a
  killed trial stays RUNNING for good. `walkforward.py`:41 still counts it. The journal, DSR and PBO are unaffected,
  but MLflow fails hard rule 8 for that trial.
- **Q10**. `lab/runner/reference.py`:215 says "pessimistic: never extended downward", and `tests/test_costs.py`:77-80
  pins that. A 1,000,000 USD wallet's 600,000 USD first buy pays 20 bps all-in, less than a 100 USD swap (45 bps). The
  cost report's direct-route impact at 50,000 USD is already 16-22 bps.
- **Q11**. `config/costs.yaml`:13 holds `small_coin_cost_multiplier: 2.0` (owner, 2026-11-25), and
  `momentum.coin_costs` requires it. Every value the AGENTS.md block does quote matches the file.
- **Q12** (found by the hold-this-mix, protect, Balanced and Steady journeys). One 1e-12-unit step moves the weight by
  about 1e-12 x price / wallet. Measured differences:
  - 1.72e-9: single asset, 50 USD, BTC ~100,000.
  - 1.47e-9: hold this mix, 50 USD, BTC up to 125,000.
  - 4.4e-8: BTC ~1e7, 50 USD.
  - 1.7e-9: BTC ~1e7, 5,000 USD.
  - In the protect sweep, 44 of 1,248 runs (all `scaled_up`) were past TOL, with identical events.

  `nautilus.py`:23-25 derives TOL for one book size only. Fix direction: state TOL as a function of price / wallet, or
  document the range where it holds.
- **Q13**. This is the pinned reading `READINGS_PINNED['brake']` (`dipbuy.py`:552-557; PLAN.md section 5, "Behind a
  brake"; tests only, not in the grid). It conflicts with features.md:316 ("buys back automatically") and with
  PLAN.md's own reason for the 365-day high. The owner should settle it before the app combines the two tools.
- **Q14**. In `dipbuy.py`:602-614 the only floor is `a <= LIMIT_TOL`, and `READINGS_PINNED['caps']` documents that
  floor. The verifier therefore reads this as pinned design with no minimum order size, not a code bug. It was not seen
  at the suggested default (0 of 129 orders). At 50 USD with X = 1%, a whipsaw drained a wallet to 0.07 USD through gas.
- **Q15**. features.md:292 disagrees with `research/buy-the-dip/RESULTS.md` (run 0 on e62233e, AUDIT.md PASS).
  RESULTS.md also notes that the caps keep 22% in USDC, so "M = 100% of my cash" can never be reached; the row says
  neither.
- **Q16**. `nautilus_portfolio.py`:404-414 swaps `_simulate` only in the rule's own module, but `volsteady` and
  `downvol` reach it through `trend.run_states`. Both modules are documented as scouting only. The verifier reads this
  as a missing capability rather than a bug; it matters once these rules need a Nautilus result (hard rule 3).
- **Q17**. `protect.py`:36-38 finds stops by re-running (`run_overlay`'s loop at :646-660). This is harmless for the
  studies' 24-month daily windows. It matters for long hourly runs and for any long backtest the app shows a customer.
  The slowest extreme run took 10.3 s of CPU. The owner may accept it as design.

## Unconfirmed

None this round. The soak (300 examples a property, seed 20261207) found no new failure.

## Refuted (do not file again unless the docs or the code change)

- **R1** (hold this mix): "the config's no-cap choice `none` is refused by `holdmix.wait_days`". Refuted:
  - No code under `lab/`, `research/` or `scripts/` reads `hold_mix_rebalances_per_30d_choices`.
  - The config comment documents "none = no cap", and `tests/test_portfolio.py`:721 and 728 pin the string and its
    mapping to None.
  - The readers that docs/app names are the app's rule engine and trade router, not `wait_days`.

  Documented as: `config/risk_levels.yaml`:13-15; `tests/test_portfolio.py`:721, 728; the `wait_days` docstring
  (None = no cap).
- **R2** (protect my gains): "the buy-the-dip rule, alone or behind the brake, cannot run on NautilusTrader". Refuted
  as a finding: no doc says it runs on Nautilus, and no buy-the-dip number is shown to customers yet. The Nautilus rerun
  before the app shows one (hard rule 3) is still a step to do, and it needs `BuyStep`'s bit-exact shadow book
  reworked. Documented as: `research/buy-the-dip/PLAN.md`:7-9 (SCOUTING ONLY, Nautilus work on hold); README.md:23;
  RESULTS.md:4, 544; `dipbuy.py`:3-4, 31-36; `nautilus_portfolio.py`:10-12, 38.
- **R3** (buy-the-dip rule): the same subject as R2, filed again by the dip journey ("refused by
  `nautilus_portfolio.run`, ConsistencyError at close 1 through the overlay"). Refuted for the same reasons; also
  AUDIT.md:10.
- **R4** (protect my gains): "rebound-5 buys back while the market still falls, but features.md says 'when the market
  turns up'". Refuted: in features.md:316, "turns up" describes the trend mode (PLAN.md:33). Rebound is not an offered
  mode, only a test result. The behaviour is as PLAN.md section 5 pins it (I_c >= 0.95 I_t after 7 days). If the owner
  ever offers rebound modes, the app text needs its own wording for them. Documented as:
  `research/protect-gains/PLAN.md`:32-34, 115; features.md:316.

## Closed

| Id | Found | Feature | Severity | Kind | One line | Repro | Owner | Status |
|---|---|---|---|---|---|---|---|---|
| Q1 | 2026-12-07 | Hold this mix (docs) | major | doc-mismatch | `docs/app/technical.md`:115 refuses on save any cap above 2, but the config, technical.md:113, features.md:151 and the owner (2026-11-26) let the customer pick 4, 8 or none | `uv run python reports/qa/repro/Q1.py` | director | closed (6f1aa8b) |
| Q3 | 2026-12-07 | Search and MLflow tracking | major | config-mismatch | `lab.tracking.mlflow_log.log_study` sends a request to `config.mlflow-telemetry.io`, because MLflow 3.18 telemetry is on by default. This breaks AGENTS.md's network rule | `uv run python reports/qa/repro/Q3.py` | lab-engineer | closed (6f1aa8b) |
| Q18 | 2026-12-07 | The test tiers (after the engine-branch merge) | major | test bug (tier) | The quick tier fails on the merge commit `a407f7b` (and `31ac579`): 7 existing tests in test_momentum.py, test_momentum_run.py, test_protect_run.py, test_volsteady_scripts.py and test_downvol_scripts.py (2 each in the last two) still expect the placeholder costs (pool fee 5 bps, gas 0.10 USD) the merge replaced with the measured ones. Nothing run on main since the merge counts until they are fixed (hard rule 11) | `uv run pytest -p no:cacheprovider tests/test_momentum.py::test_coin_costs_read_the_small_coin_multiplier` (the other six are listed in the details) | lab-engineer, with each study's owner | closed (6f1aa8b) |
| Q4 | 2026-12-07 | The costs a customer pays | minor | doc-mismatch | AGENTS.md "Costs" and the `fees.py` docstring say slippage grows with trade size. The measured table falls above 1,000 USD (30/54/26/5 bps), and a 50,000 USD small-coin swap costs fewer dollars than a 48,000 USD one | `uv run python reports/qa/repro/Q4.py` | director | closed (9df4e37) |
| Q5 | 2026-12-07 | Hold this mix | minor | doc-mismatch | "Counted" means two things. The config and features.md say limit fixes are not among the cap's trades, but `holdmix`'s docstring and `path_metrics` call them counted (with cap 1, `max_in_30d` shows 4) | `uv run python reports/qa/repro/Q5.py` | director | closed (9df4e37) |
| Q11 | 2026-12-07 | The costs a customer pays | note | doc-mismatch | AGENTS.md's quoted `config/costs.yaml` block leaves out `small_coin_cost_multiplier: 2.0`, and AGENTS.md never says that small coins pay pool fee and slippage x2 | `uv run python reports/qa/repro/Q11.py` | director | closed (9df4e37) |
| Q15 | 2026-12-07 | Buy-the-dip rule (docs) | note | doc-mismatch | `docs/app/features.md`'s buy-the-dip row says the study is "not yet run". Run 0 ran and was audited (default Y 30% Z 10% X 25% M 100%, NOT ROBUST) | `uv run python reports/qa/repro/Q15.py` | director | closed (9df4e37) |
| Q6 | 2026-12-07 | Buy-the-dip rule | minor | doc-mismatch | A ladder "buy" is a target-weight order filled at the next open. It can sell a coin, use up to 5.7x its piece on gap opens, and exceed M x B by a hair. PLAN.md and features.md say the ladder never sells and buys X% of the cash | `uv run python reports/qa/repro/Q6.py` | quant-researcher | closed (`c7cd497`, the commit buy-the-dip's amendment run 1 ran on; fixed in code by amendment R3, `408cdfc`-`50be60c`): every buy is a dollar order that never sells (`lab/runner/dollars.py`, TESTING.md #91-#95); on real train data run 1's audit found 0 of 1,171,368 dollar legs selling a coin; regression test `tests/qa/test_qa_dipbuy.py::test_q6_a_ladder_buy_only_buys_and_uses_its_piece_of_cash` |
| Q14 | 2026-12-07 | Buy-the-dip rule | note | code-bug | A capped ladder buy of a few cents is still sent and pays more gas than it buys: 0.16 USD sent against 0.30 USD of fees, and it also sold ETH | `uv run python reports/qa/repro/Q14.py` | quant-researcher | closed (2026-12-09, by the owner's decision, no lab code change): the app gets a minimum buy size of 10 USD per swap (a smaller part stays in USDC; limit fixes always sent), in `docs/app/features.md`'s buy-the-dip row; the strict xfail is now the plain regression test `tests/qa/test_qa_dipbuy.py::test_q14_the_app_s_10_usd_minimum_holds_back_every_swap_worth_less_than_its_gas` (TESTING.md #98) |

### Details of the closed findings

- **Q14** (closed on 2026-12-09, [the owner's answers](../director/2026-12-09-owner-answers-buy-the-dip-risk.md), on `risk-officer`'s [review](../risk-officer/2026-12-08-buy-the-dip-steady-fit.md)). In buy-the-dip run 1, 272 of 1,171,368 buy legs (94.73 USD in all, each at most 0.60 USD) bought less coin than the gas they paid. Gas is ours (we sponsor it), so these swaps mostly cost the business. The owner set a minimum of 10 USD per swap in the app plan: at today's 0.15 USD gas that is at most 1.5% of a swap, and in run 1 it would have held back 0.5% of the dip rule's swaps (0.009% of its dollars) on Kraken prices. The lab's engine keeps its tested rule (a leg whose cost reaches its size stays in USDC), and the NautilusTrader rerun of the numbers customers see uses the minimum. The regression test pins the rule in the app plan, that every leg of the finding's case is under 10 USD, and the 1.5% premise, so a re-measured gas above 0.15 USD fails it and the minimum is checked again.

- **Q6** (closed on `c7cd497`). The owner's answer of 2026-12-07 ("yes to both, go with your recommendations"; [the dated record](../director/2026-12-07-owner-ok-buy-the-dip-r3.md)): buy-the-dip's amendment R3 makes every buy (the first buy, each ladder piece, the dca and lump pieces) a dollar order that spends its USD at the next open, pays its cost out of the coin and never sells; a leg whose cost reaches its size stays in USDC. Limit fixes stay target orders and may still sell, as the Steady limits require. Built and reviewed in `408cdfc`-`50be60c` (TESTING.md #91-#95); amendment run 1 ran on `c7cd497` on real train bars (90,628 runs, none failed). Its audit rebuilt every run with its own book: 0 of 1,171,368 dollar legs sold a coin, and the USDC fell by exactly each order's USD ([research/buy-the-dip/run1/AUDIT.md](../../research/buy-the-dip/run1/AUDIT.md)). The plain regression test `tests/qa/test_qa_dipbuy.py::test_q6_a_ladder_buy_only_buys_and_uses_its_piece_of_cash` replaces the strict xfail.

- **Q4, Q5, Q11 and Q15** (closed on `9df4e37`, the owner's answer of 2026-12-07: "fix the four small doc findings now"). Q4: AGENTS.md, HOWTO.md and the `fees.py` docstring no longer say slippage grows with trade size; AGENTS.md describes the measured shape (highest near 1,000 USD, falling above it) and the small-coin dollar dip between 48,000 and 50,000 USD. Q11: AGENTS.md quotes `small_coin_cost_multiplier` and says what it does. Q5: features.md defines a rebalance (band and reset trades, the cap's word) and a trade back to the mix (every order after the first buy, limit fixes included: the code's "counted orders"); `holdmix.py` is unchanged, since four studies hash it. Q15: features.md's buy-the-dip row links run 0's results and audit. Each strict xfail became a plain regression test (`test_qa_costs.py`, `test_qa_holdmix.py`, `test_qa_dipbuy.py`), and each fails on the docs before the fix.

- **Q1** (found by the hold-this-mix and Steady journeys). technical.md:115 says: "On save, the customer's cap must
  be at most that number ... Anything else is refused." "That number" is `hold_mix_max_rebalances_per_30d: 2`
  (line 114). Line 115 dates from c39c21c (2026-11-24); lines 113-114 were rewritten on 2026-11-26. features.md:64
  ("any cap up to Steady's limit of 2") is stale in the same way, and features.md:66 corrects it. Expected: the save
  rule bounds the cap by `hold_mix_rebalances_per_30d_choices`. Probable fix: the docs.
  - **Fixed (2026-12-07, owner's answer):** technical.md's save rule names the choices (1, 2, 4 or 8 rebalances in any 30 days, or none) and says the app never sets a cap above 2 on its own. The "any cap up to 2" sentences in features.md, product.md and README.md are dated before 2026-11-26. Regression test: `tests/qa/test_qa_holdmix.py::test_the_app_docs_let_the_customer_save_every_cap_the_config_offers`.
- **Q3**. MLflow 3.18 turns telemetry off only when `MLFLOW_DISABLE_TELEMETRY` or `DO_NOT_TRACK` is set, or when CI
  or testing variables are present at import. Nothing in the repo sets them. With the variable set, the repro makes 0
  requests. The proxy refused the request here (HTTP 403). This breaks a repo hard rule rather than a customer number,
  so the owner may re-rank it.
  - **Fixed (2026-12-07, owner's answer; TESTING.md #90):** `lab/tracking/__init__.py` sets `MLFLOW_DISABLE_TELEMETRY=true` before the package imports MLflow. Regression test: `tests/test_tracking.py::test_logging_a_study_sends_no_telemetry` (a fresh process with the CI variables removed, the switch unset or set to `false` by the shell: no request).
- **Q18** (found by the lead after the round, running the quick tier). The 7 failures, each also failing on `31ac579`: `test_momentum.py::test_coin_costs_read_the_small_coin_multiplier` (expects 1,000 x (10 + 30) / 1e4 + 0.10 = 4.1 USD, gets 12.45 with the measured table); `test_momentum_run.py::test_the_dry_run_records_and_counts`; `test_protect_run.py::test_the_start_record_and_the_runlog_line_exist_before_any_bar_is_read` (expects a 2x pool fee of 10 bps; the measured pool fee is 0, so 2x is 0); `test_volsteady_scripts.py` and `test_downvol_scripts.py`: `test_the_plain_bundle_s_comparators_match_s_and_its_checks_stop` ("DID NOT RAISE Stop") and `test_stop_rule_13_at_the_grid_steps_and_the_book_sizes[... s = 0.30 orders differently at 2x]` (exit 0, expected 3). The 2x faults are injected by telling 2x from 1x by the pool fee, which is 0 at both since the measured costs: the class of TESTING.md #86, in tests written on main after the engine branch forked, so #86's fixes never reached them. Probable fix: tests only, as in #86 (tell 2x by gas; pin a fixed cost model where a test computes by hand). No `lab/` code is implicated, but per TESTING.md rule 1 the owner triages it.
  - **Fixed (2026-12-07, owner's answer; TESTING.md #89):** tests only, nothing narrowed. The costs are read from `config/costs.yaml`, 2x is told from 1x by gas, and the hand computation runs on a fixed cost file with the placeholder values it pinned. The two "zero-fee copy" tests in the volsteady and downvol scripts now change a fee that is not already 0.
