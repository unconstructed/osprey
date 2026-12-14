# hold-mix-fees: audit of run 0 and the NautilusTrader rerun (PLAN.md 12.7)

`backtest-auditor`, 2026-12-14, on HEAD `6dd6748`. This is the owner's "cheaper way"
(`reports/director/2026-12-13-owner-answer-hold-mix-real-costs.md`, last section). I recomputed the app's numbers and
the decisions behind them from the logged rows, using my own code and not the study's decision functions. I did not
re-derive every run. The scripts are in the session scratchpad (`audit/a1.py` to `a5.py`) and are not committed.

## Verdict

| | Verdict |
|---|---|
| Run 0 (reference engine) and N1 rerun 0 (NautilusTrader): process, pins, counts, the match | **PASS** |
| The app's numbers and decisions (`nautilus/summary.json`: 9.3 defaults, N_G, margins, boom labels, 12.3 items 2-8, 12.5 labels) | **PASS**: every one I recomputed equals the logged report |
| The write-ups | **FIX FIRST**: NAUTILUS.md states three things the data contradict (F1-F3), and its November comparison is misleading (F4). RESULTS.md has one wrong range (F5). Fix them before `risk-officer` and the owner read these files. No decision changes |

## What I recomputed, and how

1. **Process.** Both runs ran on clean trees (`dirty: false` in both start records and RUNLOG lines): run 0 on `cd4787e`,
   the rerun on `ecf6365`. `git diff --stat cd4787e ecf6365` shows only run 0's four tracked outputs. The full tier
   (4,272 passed, 9 xfailed, 100% branch), the deep profile (4,254 passed) and ruff passed on `cd4787e` (the logs).
   They were not rerun on `ecf6365`, which has the same code. The tests that touch the study folder use stand-ins
   (`real_folders` redirects `R.HERE`).
   - **Pins:** the rerun's start record holds the SHA-256 of run 0's `start.json`, `runs.parquet` and `decision.json`,
     and each equals the file. All 20 pinned files (`lab/`, `config/` and `run.py`, L5) hash the same at `cd4787e`, at
     `ecf6365` and in both start records. The 6 NautilusTrader files match their recorded hashes.
   - **Data:** snapshot `6914f1d7a5c206c8` and the same bars hash in both runs. Panels: Kraken 2,190 rows, Binance
     1,963, the same hashes. No close after 2023-01-01 in either table.
   - **Counts:** run 0 has 1,121,472 rows, and each of section 11's eight rows matches its comparator, reading, wallet
     size and scope. The rerun has 250,560 rows (241,920 rolling + 8,640 full): every key once, 60 + 52 windows,
     9,280 runs a mix, 16,200 reshuffled falls. Both runs: 0 failed, and RUNLOG start and 'complete' lines.
2. **The match (12.2).** Every flag in the table is True (`match`, `reference_reproduced`, decisions, legs, counts,
   paths). No gap columns are set. Every 1e-6 measure is at most 2.1e-9, every return is within 1e-9 plus its bound,
   and the largest booked-fee gap is 9.1e-13 USD. **My own check:** I joined each NautilusTrader row to run 0's logged
   row for the same `run_id`.
   - `path_hash_0`, `F_0` and `fees_0` equal run 0's values.
   - 16 exact measures (rebalances by reason, held, below the minimum, kept and sent swaps, the most trades in any 30
     days, D_out, the in-band share, the longest spell, forced orders, partial rebalances, legs) differ in 0 rows.
   - F, fees, gas, d̄, the worst day, the worst week, the largest swap and the largest day's turnover differ by at most
     2.1e-9.
3. **The app rule (9.3), my own code, on the NautilusTrader rows and again on run 0's rows at the same settings.**
   - *My code:* rule B's N\*_app from `out_days_per_year` at caps 1, 2, 4 and 8 minus no cap (median ≤ 7, linear 90th
     percentile ≤ 30, every looser cap passing), per source, wallet size and cost level; then N_G, eligibility,
     acceptability at (b, N_G(b)), the robust test, the L1 fallback and the margins.
   - *Result on both engines:* N_G(30%) = 2 and N_G(50%) = 1 in both brackets. Both defaults are 50% with cap 1,
     "MEETS THE FEE LIMIT AT MEASURED COSTS, NOT WITH COSTS DOUBLED". Fee headroom is 1.306 (highest 1x median 0.1914%,
     Kraken 5,000 USD) and 1.324 (0.1889%, Kraken 15,000 USD). The 2x medians are 0.229-0.383% and 0.261-0.378%.
   - *Boom check:* years ranked on Kraken's BTC returns (2017 first, then 2020); windows kept by the 12-month overlap.
     Up to 5,000 USD the default moves to (30%, 2) without the best year and to (30%, 1) without the best two:
     **NOT ROBUST (boom)**. Above 5,000 USD it stays in all 8 removals: **ROBUST (boom)**. All of this equals the
     summary.
4. **12.3 items 2, 5, 6, 7 and 4** at (50%, cap 1) and (30%, cap 2), every wallet size, by the pools of 12.3. Every
   figure in NAUTILUS.md's table matches after rounding. Held-back shares at the default: 784/5,733, 76/5,579, 35/5,579
   and 8/5,579. Item 5: 1, 2, 2, 3, 2, 4 and 7 trades at 20-78% crypto, the same in both brackets. Item 4: 6.45-8.56%,
   and 9.29% for all ETH.
5. **Labels (12.5).** For each mix: the largest F over its 9,280 runs, against 0.35 as read. 4 Steady mixes (20%
   crypto with 25-100% BTC: 34.14 / 31.81 / 30.66 / 29.37%). The ranges and the named runs equal the summary's for all
   27 mixes, and run 0's reference rows give the same numbers to 7.6e-12.
   **Item 8:** I rebuilt the 60 Kraken 1x 5,000 USD NautilusTrader runs of mix (20% crypto, 25% BTC) at the default
   (`nautilus_keep.run` with `holdmin.hold_mix_min`). These 60 runs are the only engine runs in this audit; the
   bootstrap needs their returns. My own call, `block_bootstrap_drawdowns(r[1:], mean_block=20, n_sims=1000,
   seed=0)` with fall = -p5, gives a median of 26.12% and a largest of 41.79%. These equal the logged `mc_fall` exactly,
   and F from the rebuilt returns equals the logged F exactly. The four Steady mixes' logged values give medians of
   22.6-26.1% and largest values of 36.9-41.8%, as NAUTILUS.md says.
6. **RESULTS.md (run 0) from run 0's rows.**
   - Rule A and rule B: the table and N\* per band, source, wallet size and cost level, including Binance's
     "1 every 60 days" at 50%.
   - Rule D: no robust band at any wallet size.
   - M0: (30%, 2) at 0.219% and (50%, 1) at 0.191%.
   - The minimum at the defaults: 321 small limit-fix swaps (48.15 USD of gas), 270, 25; 15 closes below the
     minimum; 1 forced swap; 0.03 USD a year.
   - The labels on the reference engine; Binance 500 2x at 0.217%; the timings 195.8 and 188.9.
   - HMC's 30% band at 5,000 USD was 0.0865% (HMC `decision.json`). Rule C's labels and the 1,134-configuration
     cross-check I read from `decision.json` and did not recompute.

## Findings, each with its fix

**F1 (NAUTILUS.md lines 17-18 and 87-90): fills under 10 USD did happen.** The doc says "No band, reset or first-buy
swap under 10 USD was sent at any wallet size", and gives item 6's smallest swaps as 10.01 / 10.04 / 10.12 / 12.35 USD.
Those four figures are the 20%-crypto row only. Over all mixes at the default (25,056 runs), 3 swaps filled under
10 USD, all at 500 USD and 2x. The smallest per wallet size are 9.98 USD at 500 (60% crypto, 75% BTC), 10.04 at 5,000,
10.12 at 15,000 and 10.50 at 50,000 (40% crypto). Over both offered bands, 438 fills in 436 runs came in under 10 USD,
the smallest 2.29 USD (30% band, cap 1, 15,000 USD, 40% crypto). These are edge case 8, not a broken rule: the minimum
is judged at the deciding close, and the swap shrank when the price moved by the next open (`check_min` and the match
held). Fixes:
- Replace lines 17-18 with: "**The 10 USD minimum holds at the close that decides.** A swap can fill a little smaller
  at the next open (PLAN.md edge case 8). At the default 3 of 25,056 runs had one, the smallest 9.98 USD, at 500 USD
  with doubled costs; over both offered bands, 438 swaps. The minimum holds back about 14% of swaps in a 500 USD
  wallet, about 1% at 5,000 USD and under 1% above."
- Replace line 88's figures with: "...was 9.98 USD at 500 USD (60% crypto), 10.04 at 5,000, 10.12 at 15,000 and 10.50
  at 50,000 (40% crypto), at the fill. 3 default swaps filled under 10 USD (edge case 8); the full table, per crypto
  share and setting, is in `summary.json`."

**F2 (NAUTILUS.md line 87): the first buy is not always the largest swap.** The doc says "The first buy is the largest
swap (the crypto share of the wallet)". At the default, for 9 of 27 mixes a later trade back to the mix is larger than
the first buy: up to 33.2% of the wallet (30% crypto, all ETH), and 26.5% at 20% crypto all ETH. The first buy's
largest swap is also the larger coin's target, not the crypto share. Replace with: "The largest single swap at the
default is 52.5% of the wallet: the first buy of the larger coin in a 70%-crypto mix (25% or 75% BTC). Later trades back to the mix
reach 33.2% (30% crypto, all ETH), more than the first buy in 9 of 27 mixes. The auto-trading caps should use
`summary.json`'s item 6 maxima." This item feeds the per-trade and per-day caps.

**F3 (NAUTILUS.md line 15): the fee range is wrong.** "A median 0.12-0.19% of the wallet a year in fees". The Kraken
1x medians at the default are 0.141-0.191%, and Binance's 0.115-0.162%. Replace with "a median 0.14-0.19% of the
wallet a year in fees on Kraken's prices (0.11-0.16% on Binance's)".

**F4 (NAUTILUS.md lines 20-21 and 117-118): the November comparison gives one cause for three.** November's "2 of 27"
came from another measure: 12-month windows only, a 5,000 USD wallet, placeholder costs, and every tested band and cap
(HMC AUDIT.md). On this study's run 0 rows:
- 12.5's measure over every tested band and cap leaves 1 Steady mix (20% crypto, 75% BTC, 33.6%).
- November's measure leaves 3.
- 12.5 at the offered settings (L2) gives 4.

Replace the two passages with: "Steady labels go from November's 2 to 4. The measure changed (now every offered
setting, full runs and 12-month windows, four wallet sizes, 1x and 2x), and so did the costs and the minimum. Most of
the gain comes from counting only the two offered bands and the caps a customer can pick (L2): on this run's reference
rows, every tested band and cap would leave 1 mix Steady."

**F5 (RESULTS.md line 85): the held-back range above 5,000 USD is wrong.** It reads "0.2-0.6%". The values are Kraken
1x 0.63% at 15,000 USD and 0.14% at 50,000 USD (8 of 5,579; NAUTILUS.md shows 0.1%), and Binance 1x 0.62% and 0.25%.
Replace with "0.1-0.6% (both sources)".

**F6 (RESULTS.md line 22): one expectation did not come true.** "Everything came out as section 1 of the plan
expected" contradicts the table at line 110. Replace with "Everything came out as section 1 expected, except that at
doubled costs the 50% band still passes at 500 USD on Binance's prices (0.217%)."

**F7 (RESULTS.md line 66): the reason for "none" is overstated.** "(no band passes at 2x, ...)" is not true on
Binance: the table above shows 50% passing at 500 and 50,000 USD 2x. Replace with "(at 2x no band passes on Kraken's
prices at any wallet size, so ...)".

**F8 (NAUTILUS.md lines 60-62, RESULTS.md lines 50-51): 2019 is not a boom removal.** Both list "without 2019, no band"
among the boom-year moves. 2019 is a per-year check, and the label reads only the best-year and best-two-years
removals. Add "(a per-year check, not one of the two the label reads)" after "without 2019".

**F9 (NAUTILUS.md line 32): the run time is off by 0.1 minutes.** "52.7 minutes" should be "52.6 minutes" (3,153.6 s;
the RUNLOG has 12:05:05.9 to 12:57:39.5).

## Notes (no fix needed)

- The tracked `nautilus/summary.json` equals the results copy except for the `runtime_s` line. NAUTILUS.md does not
  claim the two are byte-identical.
- The `path_hash` column of a NautilusTrader row is NautilusTrader's own and differs from run 0's on every row. 12.2
  does not use it: the decision columns decide, and I compared those directly (item 2 above).
- The small-wallet default is NOT ROBUST (boom), and both defaults pass the fee limit at measured costs only (headroom
  1.31 and 1.32; doubled costs reach 0.38%). Both documents say so. `risk-officer` should weigh this, with 12.7's
  rule that each default is rerun on re-measured costs before launch.

Validate-window looks used: 0

## Fixes applied (the lead, 2026-12-14)

F1-F9 applied to NAUTILUS.md and RESULTS.md with the replacement text above (F8's note added in both files). No number
in `decision.json`, `summary.json` or the tables changed.
