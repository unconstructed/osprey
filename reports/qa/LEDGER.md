# QA coverage ledger

This is the qa-tester's coverage map (`.claude/agents/qa-tester.md`). Each round updates it. The next round should start
with the "Next round's picks" at the bottom and re-run every open finding in `reports/qa/FINDINGS.md`.

## Round 1: 2026-12-07

- **Base commit:** `31ac579`. No file under `lab/`, `config/`, `docs/`, `research/`, `scripts/` or
  `pyproject.toml` has changed since. The round's own commits (`c9c960d`, `1ecd94f`) and its uncommitted work touch
  only `tests/qa/`, `reports/qa/` and the `soak` profile in `tests/conftest.py`.
- **Hypothesis seed:** `20261207`.
- **Data:** synthetic only, from the scenario library. There is no `data/catalog/` here, and no validate or test bar
  was read.
- **Hard rule 11:** the quick tier (`uv run pytest -m "not slow" -n 4`) ran after the round, on `109138d` with the QA suite: 3,671 passed, 17 xfailed, 7 failed (774 s). The same 7 fail on `31ac579` without any QA file, so they are Q18, not caused by the QA suite. The full tier (coverage, slow tests) was not run.
- **Suite:** `tests/qa` has 382 tests: 365 pass and 17 are strict xfails, one per open finding.
  - Fast profile at `-n 4`: 39 s.
  - Soak (300 examples per property, `--hypothesis-seed=20261207`, `-n 4`): 365 passed, 17 xfailed, in 163 s.
- **Lint:** `ruff check tests/qa` is clean. Five files are not ruff-formatted (style only).
- **After the round (owner's answers, 2026-12-07; [record](../director/2026-12-07-owner-answers-qa-round-1.md)):** Q1, Q3 and Q18 closed on `6f1aa8b`. Q6 decided (a buy spends dollars and never sells), its engine fix waiting for an OK on cost. Q13 left open for the owner. The Q1 and Q3 xfails became plain regression tests, so `tests/qa` has 381 tests: 366 pass and 15 are strict xfails. On `6f1aa8b` the full tier passed (3699 passed, 15 xfailed, 100% branch coverage, 2788 s at `-n 4`) and the deep profile too (3681 passed, 15 xfailed, 1097 s). The repro scripts in `reports/qa/repro/` are now ruff-clean (they were not in `109138d`), and all 20 still run.
- **Doc findings closed (owner, 2026-12-07: "fix the four small doc findings now"):** Q4, Q5, Q11 and Q15 on `9df4e37`. Their xfails became plain regression tests, so `tests/qa` has 381 tests: 370 pass and 11 are strict xfails.

## Coverage map

Every row was last tested in round 1 (2026-12-07, `31ac579`, seed `20261207`).

| Feature (as the app names it) | Test file (tests) | Checks that pass | Checks that fail (finding) | Open findings |
|---|---|---|---|---|
| Hold this mix | `test_qa_holdmix.py` (35) | Each cap choice gives its wait (1/2/4/8/none = 30/15/8/4/1 days). Steady limits accept the edge and refuse one point past it. The default for each wallet size. An independent oracle of the rule agrees on 20,790 runs with 0 mismatches. At most N band/reset trades in any 30 days. Limits hold after every fill. The money matches `unit_book` to 1e-12. Doubled costs change no order and never raise the end value. `path_hash` does not depend on wallet or costs. Tamper-the-future. Limit fixes are exempt from the cap but restart the wait. The first buy is not counted. Nautilus gives the same decisions on 11 stress markets. Refusals are the same | Docs agree with themselves (Q1, Q5). Nautilus TOL at a 50 USD wallet (Q12) | Q1, Q5, Q12 |
| Protect my gains | `test_qa_protect.py` (27) | Nothing buys while stopped (spy on the tool and on the dip buyer). A stop sells everything to USDC. Stops and buy-backs match an independent statement of PLAN.md section 5. The index and SMA200. The shortfall below the line is reported. `vector_book` to 1e-12. Limits. The tool's cap with the brake on. Tamper-the-future. With the brake off, or a brake that never fires, the run equals `hold_mix` bit for bit. Determinism. Sweeps of 5,616 journeys and 1,080 with missing closes: 0 failures. 6 of 6 in-memory breaks were caught. Nautilus gives the same events on 1,248 runs | Nautilus TOL at high prices with a small wallet (Q12). Time per bar against history (Q17) | Q12, Q17; Q13 (with the dip rule) |
| Buy-the-dip rule | `test_qa_dipbuy.py` (21) | Money matches an independent coin/USDC book. Limits and limit fixes. Ladder events (I, H, triggers, crossings, re-arms, bases, pieces) match an oracle. A gap through several lines is one order. Twins (dca, lump, hold). `events_hash` is the same at 0, 1x and 2x costs. Tamper-the-future. Behind brake line A, in every mode (counts reading). Bad input is refused cleanly. Tiny X | A ladder buy only buys and moves its piece (Q6). On Nautilus it cannot run (R2/R3, refuted: documented as scouting only) | Q6, Q13, Q14, Q15 |
| Balanced dip buying (`reference.dip_buy` on `reference.py` and `nautilus.py`) | `test_qa_engines_single.py` (20) | About 2,700 engine pairs (seeds 1-3) with no unexplained difference. Benchmarks at every wallet and cost level. Dip journeys match an independent statement. Stop exits at the next open. `validate_result` passes. Refusals are the same. Tamper-the-future on both engines. Determinism and a 2-worker pool. The last close is never filled. Hourly parity on 52,584 bars (3.7e-12) | Band 0 on flat or discrete prices (Q2). TOL at a 50 USD wallet (Q12) | Q2, Q12 |
| Steady rebalancing and the Steady studies' rules | `test_qa_steady.py` (21) | The config's limits match the docs (20%, 60%, 35%, the 2-point margin, the cap choices). Edge targets of the margin. All-cash never trades. The `rebalance` journey (`unit_book`, limits, doubled costs). Tamper-the-future on both engines. Nautilus parity. Six hourly years. Determinism. Trend and its stop variant, vol and downvol (through `run_states`) and keep-risk on both engines | Band 0 on exact prices (Q2). TOL at a 50 USD wallet (Q12). `wrap` of the vol rules (Q16). The technical.md cap on save (Q1) | Q1, Q2, Q12, Q16 |
| Bold momentum | `test_qa_momentum.py` (41) | Universe, ranking and targets match a brute force. Money matches an independent coin-unit book on every row and leg. Delisting proceeds. Small-coin costs. Holdings stay within K and the universe. Doubled costs. Tamper-the-future (rule and null). Prices x 2^-40..2^30. Determinism. Every coin falling. Clean refusals | Ruin through forced sales (Q7). A walk-forward block's first rows (Q8). Nautilus: not run, as there is no Nautilus counterpart | Q7, Q8 |
| The costs a customer pays | `test_qa_costs.py` (113) | Slippage matches an independent interpolation, is exact at the table points and continuous across them. A bigger BTC/ETH swap never costs fewer dollars. The stress multiplier doubles every part. Zero costs charge nothing. The config's values match AGENTS.md. One fill costs the same on reference, Nautilus and `fee_usd` (4e-15). Every leg of a 50/50 (8.2e-11). `DexFeeModel` called directly (4.4e-13). Bar cost equals its legs (2.5e-18). `portfolio` and `nautilus_portfolio` legs (1.3e-11). The small-coin multiplier is exact | Docs say slippage grows with size (Q4). Above the table (Q10). The AGENTS.md block (Q11) | Q4, Q10, Q11 |
| Risk levels and their limits | No file of its own; checks are in `test_qa_steady.py` and `test_qa_holdmix.py` | Steady's limits as read match the docs. The cap choices and their waits | Balanced and Bold limits, and the five-level proposal (Cash-first, Explorer): not tested | Q1 |
| The engines (`interface.py`, `reference.py`, `portfolio.py`, `nautilus.py`, `nautilus_portfolio.py`) | Across the files above; `test_qa_stress.py` (5); `test_qa_scenarios.py` (82) | Parity and accounting as above. Memory stays flat over 30 and over 200 runs. A 2-worker spawn pool matches a serial run bit for bit. Time per bar is flat. Kill and resume counts every trial once | See Q2, Q12, Q16 | Q2, Q12, Q16 |
| Search and MLflow tracking (stress) | `test_qa_stress.py` (5), `stress_bench.py` | 1 against 2 workers. 96 of 96 logged trials re-run exactly. Kill and resume. Every setting at its extremes, all at once | No network traffic (Q3). A killed trial in MLflow (Q9) | Q3, Q9 |
| Scenario library | `test_qa_scenarios.py` (82) | 13 daily scenarios and `hourly_long` build valid panels and bars for every engine. Seeds 0-59. 0 accounting mismatches in a wide smoke run | none | none |

## App features with no code here (not testable in the lab)

These come from docs/app/features.md, "Feature catalog". Each is tested only where the docs say a lab function
decides it:
- Onboarding, wallet recovery, wallet export, connecting an existing wallet.
- Add cash, cash out, cash balance, receive and send crypto.
- Portfolio view, manual buy/sell.
- Recurring buys (DCA). The dca twin in `dipbuy` is a study yardstick, not this feature.
- Sponsored network fees. The lab counts gas as a cost; what the app shows per trade must leave gas out
  (features.md:82). There is no app code to test.
- Strategy library, honest strategy cards, strategy settings (no allowed ranges are pre-registered yet), more
  strategies, strategy leaderboard.
- Rule builder in simple mode, customizable templates, the advanced rule builder, the AI rule builder.
- Trading mode per strategy and rule, one-tap signal approval (Approve mode), auto-trading permission, the
  permission manager, auto-trade notifications.
- Personal limits, loss-limit auto-pause, pause everything. No lab code decides these.
- "Why did this trade happen?", demo mode, weekly recap, AI copilot explanations, education hub.
- Push alerts, in-app inbox and email statements.
- Face ID, keys never touch our servers, privacy and device checks.
- Tax export, richer tax reports.
- Referral program, widgets and watch apps, more chains, brokerage version, performance fees, social / copy trading.

## Stress measurements (round 1 is the baseline)

All readings were taken at load 0.8-2.5 on 4 cores shared with another agent. Hourly Nautilus figures vary up to 2x
between runs.

| Measure | Round 1 (2026-12-07) | Reference figure | Note |
|---|---|---|---|
| `nautilus.run`, daily (3,420 bars), dip_buy | 47,000-69,000 runs/h/core | AGENTS.md: ~60,000 | |
| `nautilus.run`, daily, constant_mix every 30 | 57,000-65,000 runs/h/core | ~60,000 | |
| `nautilus.run`, daily, a fill every bar | 9,500-13,400 runs/h/core | 12,000 | |
| `nautilus.run`, hourly (52,560 bars), dip_buy | 7,000-8,200 runs/h/core | 6,000-8,000 | |
| `nautilus.run`, hourly, constant_mix every 30 | 4,800-6,600 runs/h/core | 6,000-8,000 | The lowest reading is 21% under, at load ~2: inside the 25% rule. Re-measure on a quiet machine |
| `nautilus_portfolio.run`, daily (3,420), rebalance and hold_mix | 25,000-35,000 runs/h/core | none yet | Baseline |
| `nautilus_portfolio.run`, hourly (52,584), rebalance and hold_mix | 2,200-2,900 runs/h/core | none yet | Baseline |
| Reference speed-up over Nautilus | daily 13-21x; hourly 8-16x | 10-25x | Hourly dip_buy 8.3x, hold_mix 8.8x |
| `reference.dip_buy`, daily / hourly | 767,000-1,238,000 / 76,000-82,000 runs/h/core | | |
| `reference.constant_mix` every 30, daily / hourly | 859,000-1,398,000 / 55,000-92,000 | | |
| `portfolio.rebalance`, daily / hourly | 290,000-486,000 / 19,000-35,000 | | |
| `holdmix.hold_mix`, daily / hourly | 232,000-425,000 / 15,000-26,000 | | Nautilus hold_mix: 25 ms per 500-row run; 37-39 us/bar hourly |
| `momentum`, 418 symbols x 1,963 daily rows | 0.075-0.078 CPU-s per run (46,000-48,000 runs/h/core); peak 64 MB | | |
| `dipbuy.dip_buy` | 32 us/bar daily (500 rows); 4.6 us/bar hourly (52,584) | | |
| Time per bar against history (daily 1-8 y, hourly 1-6 y) | Flat for reference, portfolio, hold_mix, nautilus and nautilus_portfolio | Flat | |
| `protect.protect` per bar (A 10%, wait30, hourly) | 24-30 us at 1 y (7 stops); 100-107 us at 6 y (40 stops) | Flat | Q17 |
| Peak memory, one six-year hourly `nautilus_portfolio.run(rebalance)` | VmHWM 538 MB (262 MB before the run) | | |
| RSS over 200 sequential Nautilus runs | No growth (-30 to +42 KB per run) | | An undisposed engine holds ~2.6 MB |
| `run_study`, 24 trials, 1 / 2 workers | 0.34-0.42 s / 1.7-1.8 s wall; 96 of 96 trials re-ran exactly | | 2 workers twice gave identical results in 2 of 3 runs, which is documented |
| Kill and resume, 1 and 2 workers | Every trial counted once. A worker killed while holding the journal lock stalls the resume 30 s, then it recovers. A parent-only kill leaves the workers running to finish their share | | Q9 for MLflow |
| Extremes on `hourly_long` (96 runs) | 94 ok; 2 documented "cannot pay" refusals; at most 10.3 s CPU | | |
| Extremes on every daily scenario (3,136 runs) | 3,128 ok; 8 documented refusals; 29 s CPU | | |
| Worst Nautilus-to-reference differences | One fill 4e-15 of the leg; 50/50 legs 8.2e-11; portfolio legs 1.3e-11; hourly single asset 3.7e-12; Steady rules <= 5e-12 | TOL 1e-9 | Except Q2 and Q12 |
| `tests/qa`, fast profile, `-n 4` | 39 s | Under 3 min | |
| `tests/qa`, soak with seed 20261207, `-n 4` | 165 s | | |

## Not tested in round 1

- **Real data.** Real catalog bars were not used: there is no `data/catalog/`.
- **Risk levels.** No level other than Steady was tested, and nor was the five-level proposal.
- **Hold this mix.**
  - The customer-visible metrics (`path_metrics`, `money_metrics`) were not checked against an independent
    computation.
  - Approve mode, pause everything and the loss-limit pause (no lab code decides them).
  - A wallet crossing 5,000 USD.
  - Nautilus on the full hourly panel.
- **Protect my gains.**
  - The other customer fields of `stop_rows`.
  - Line B and the "separate" reading behind the dip rule.
  - Hourly input.
  - Deposits and withdrawals.
  - Levels outside the pinned values.
- **Buy-the-dip.** It has no Nautilus path, so it was not run on Nautilus. Line B brakes were not tested.
- **Balanced dip buying.** The per-period cap and `stop_loss_required` were not tested, because the strategy is not
  built yet.
- **Steady.**
  - The harness statistics (E1-E9, the G gates).
  - `random_rebalance` and `trend.fresh_customer` on Nautilus.
- **Momentum.**
  - `research/momentum-bold/run.py` end to end.
  - Runs with 1, 2 and 4 workers.
- **Stress.**
  - A 4-worker search.
  - A journal with a cut-off last line.
  - Throughput on a quiet machine.
  - The extremes grid on Nautilus.
  - Memory of the trend, vol and keeprisk executors on Nautilus over hourly bars.
- **Costs.** Fees on untagged orders in a Nautilus run.

## Next round's picks (least covered first)

1. **Risk levels and their limits.** Give them a file of their own. Test the Balanced and Bold entries as read, and
   Cash-first and Explorer once risk-officer writes them. A changed config goes first.
2. **The numbers the app shows.** Check hold this mix's `path_metrics` and `money_metrics` (fees % a year,
   rebalances a month, worst fall, the customer fee and gas split) against an independent computation on both engines.
   Check protect's `stop_rows` customer fields (missed rebound, held days, re-stop).
3. **Engines at real price levels.** Add a `discrete_highprice` scenario (BTC ~100,000, ETH ~3,000, two decimals,
   exact repeats). Run every `portfolio.py` rule through `nautilus_portfolio.run` (rebalance, trend, keeprisk, the
   protect overlay) at 50 and 500 USD. Check fees on untagged orders in a Nautilus run.
4. **Stress not yet run.**
   - A 4-worker search.
   - A journal with a cut-off last line.
   - `uv run python tests/qa/stress_bench.py` on a quiet machine.
   - The extremes grid on `nautilus_portfolio.run`.
   - Trend, vol and keeprisk executors over six hourly years.
5. **Wildcard by seed.** Bold momentum's walk-forward pieces (`stitch_frame`, the null and the benchmarks with
   WARMUP; 1, 2 and 4 workers).

Every round, re-run the open findings (`tests/qa/test_findings.py` does this on each run) and close the fixed ones.
Once `data/catalog/` exists, use real train-window bars.

- 2026-12-08 (lead): `test_no_look_ahead_on_nautilus` failed on a saved draw (`flat200`, a cut inside the flat rows). It was a test bug: the tamper moved the fill bar's open, so a round-off leg the Nautilus runner rightly does not send became a real one. The tamper now keeps that open, as `tests/contract` does, and the fill on the cut bar is compared exactly (TESTING.md #96). No finding was opened or closed.
- 2026-12-08 (lead): Q6 closed. Buy-the-dip's amendment run 1 (R3's dollar buys, commit `c7cd497`) ran on real train bars and passed its audit; 0 of 1,171,368 dollar legs sold a coin. Q14 stays open with a real-data count (272 legs, 94.73 USD over 90,628 runs) for the owner's decision; Q13 stays open.
- 2026-12-08 (lead): the owner's answer on Q14: a minimum buy size in the app (value from risk-officer), no lab code change; Q14 stays open until docs/app/ holds the rule.
- 2026-12-09 (lead): Q14 closed by the owner's decision (a 10 USD minimum per swap in the app, no lab code change). Its strict xfail became the plain regression test `test_qa_dipbuy.py::test_q14_the_app_s_10_usd_minimum_holds_back_every_swap_worth_less_than_its_gas` (TESTING.md #98). Open findings: 9.
