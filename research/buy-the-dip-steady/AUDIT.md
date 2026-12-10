# buy-the-dip-steady run 0: audit

`backtest-auditor`, 2026-12-10. Scope: run 0 (commit `38ada55`, config hash `142ecf83…`, snapshot `6914f1d7a5c206c8`)
and the uncommitted RESULTS.md. Lean audit at the owner's request: samples, not a rebuild of the grid. No validate or
test bar was read, no network was used, and no file other than this one was written in the repo.

## Verdicts

- **The run: PASS.** It followed PLAN.md: the tested commit, a clean tree, the pinned data, section 7's counts, the
  measured costs, the O1 readings. 59 runs rerun from scratch match the log bit for bit.
- **The decision: PASS.** D1 and D2, recomputed by my own code from the runs table, give the same headline: every
  ceiling 0.10-0.25 FITS in all four pools, range [0.10 .. 0.25], c\* = 0.25, default (0.10, 0.10, 0.10, 1.00), both
  labels ROBUST. D3's main numbers and all 200 Monte Carlo falls agree.
- **RESULTS.md: PASS after fixes.** No number that decides anything is wrong. Two passages overstate or misdefine
  things, and about ten small numbers or wordings are off. Exact corrections are below.

## Findings, most serious first

**1. Medium: the plain-words summary reads as if the app could already use this.** "What it means for the app"
starts "The app could offer this tool under Steady at any of the four ceilings". PLAN.md section 12 says the app shows
nothing from this study, the Steady label included, until the NautilusTrader rerun exists, and that rerun needs dollar
orders in that engine first (hard rule 3). The banner says so, but the summary paragraph and the first "In short"
bullet do not. "Less in reshuffled histories" also understates the Monte Carlo result: the default's fall exceeded in
1 reshuffle in 20 is above 35% in 9 to 16 of the 49 windows per start, so in those windows the margin is gone, not
smaller. Fix: fixes 1-3 in the table below.

**2. Medium-low: T is defined wrongly.** RESULTS.md says "T = the dip run's end value minus the twin's, over the
deposit", and "In short" says the dip runs beat monthly buying "by a median of about 3% of the deposit". The code
(`dipbuy.compare_twins`) and BTD section 8 define T = the dip run's end value over the twin's, minus 1: a share of the
twin's end value, not of the deposit. The numbers are right; their meaning is not. Fixes 4 and 5.

**3. Low: "sales = days above c in every run" is not true in every run.** In 4 of the 196 default runs (window 23,
all four starts) there is one more day above 25% than sales. In 2,232 of the 247,888 trim runs the gap is also
exactly 1. I reran window 23 at start A: the extra day is the window's last close (row 730), where the rule decides
no order. The rule worked; the sentence is too strong. The medians and maxima in the table are unchanged. Fixes 6 and 7.

**4. Low: the busiest-30-day medians at the default are partly wrong.** Per start they are 4-5 / 6-7 / 6-7 / 7-9 at
ceilings 0.10 / 0.15 / 0.20 / 0.25, not 5 / 7 / 7 / 7-9. `decision.json` holds the same values I computed. The
maxima (7 / 8 / 10 / 11, and 8 / 9 / 11 / 12 over every setting) are right. Fix 8.

**5. Low: wrong label in the other-reading table.** "Hold at 23%-start W" is the hold run at the c − 2 points start,
which is 8%, 13%, 18% and 23% at the four ceilings. Only at 0.25 is it 23%. Fix 9.

**6. Low: four numbers rounded wrongly.** dca-same's W at start C is 0.32147, so 0.321, not 0.322. By year, 2017's
median F is 0.26748, so 0.267, not 0.268. 2018's median T_hold is 0.09248, so +0.092, not +0.093. In stop-buying-only
at 0.15, 43.47% of runs are past 35%, so 43%, not 44%. Fixes 10-13.

**7. Low: "4 × 40,608 trim dip runs".** The total, 162,432, is right, but the pools are not equal: 42,336 in each
Kraken pool and 35,424 on Binance. Fix 14.

**8. Low: "the default is fifth closest".** The default and (0.2, 0.1, 0.1, 1.0) have the same worst fall to the last
bit, 0.30328781502743807, from the same run cell (Kraken 500 USD, start C, window 11). They tie for fourth. Fix 15.

**9. Nits.** "Roughly 1.25 × c": the worst fall over c runs from 1.24 to 1.31. "The dip runs add 3-7 points": that is
only true for the 23% starts (4-6 points). The all-cash starts go from 0 to the same 29.1% and 25.6%. "About one time
in 20 … in a third of the windows": it is more than one in 20, in 16 of 49 windows. Fixes 16-18.

**10. Notes, no fix required.** (a) RESULTS.md cites its scripts in the session scratchpad, which a reboot clears, so
they are not a durable record. This audit's scripts can rebuild every number checked here, but they live in the same
scratchpad. (b) PLAN.md section 16 still says "No look at the data for this study yet". PLAN.md is in the config hash,
so run 0's look is best recorded in README and RESULTS.md (RESULTS.md does record it), not by editing the plan.

## Cautions for the owner (correct in RESULTS.md, worth keeping in view)

- The pick sits at the top of the grid. c\* = 0.25 is the riskiest ceiling tested, with a 3.4-point margin on one
  2017-2022 path. ROBUST only means that no pool cuts the range.
- The default is one of the riskiest settings. It is tied fourth closest to 35% of the 54, because the rule picks the
  setting that puts the most cash to work.
- Reshuffled histories break the budget often. The default's Monte Carlo fall has a median of 30-33% per start and a
  largest value of 41-45%. At 0.20 the worst-W run's Monte Carlo fall is 35.8%. This is a description and does not
  decide (O1), but under a Monte Carlo label 0.25 and probably 0.20 would be cut.
- The safety comes from the ceiling's sales, as RESULTS.md says. A hold wallet at 23% crypto with only the sales falls
  21.7-22.7%. The same wallet without them ("stop buying only") falls 70%.

## The checklist, as it applies to a self-directed tool study

This study approves nothing and claims no edge, so the validation gates (items 5-10 and 16 as gates) do not apply
(AGENTS.md "Self-directed tool studies"). The audit checks that the plan was followed. The test window is not run:
none is planned (PLAN.md section 12), and the study reads train years only.

| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | Look-ahead | PASS | Tamper test on real bars below; `test_dipsteady.py::test_no_look_ahead_at_the_anchors_of_the_busy_run` and `::test_no_look_ahead_with_cuts_at_the_run_s_own_events`, `test_dipbuy.py::test_the_high_never_reads_the_future_and_reacts_to_the_present` |
| 2 | Survivorship | N/A | BTC and ETH only |
| 3 | Data snooping | PASS | Train only; prior looks disclosed (section 2); validate looks 0; test window untouched |
| 4 | Point in time | PASS | Decisions at close t from closes up to t (365-day high, index), filled at the open of t+1; loader asked to 2023-01-01 only |
| 5-10 | Trades per parameter, plateau, walk-forward, DSR, PBO, CPCV | N/A | No fitted edge; instead every one of 54 settings × 4 starts × 4 pools must fit, which all do |
| 11 | Costs | PASS | Recorded costs equal `config/costs.yaml` at 1x and 2x for 5,000 and 500 USD; 10 USD minimum in code (`MIN_SWAP_USD`) |
| 12 | Doubled costs | PASS (description) | The 2x pool fits; it moves the worst fall by at most 0.26 points |
| 13 | Capacity | N/A | Wallets of 500 and 5,000 USD, far inside the measured sizes |
| 14 | Monte Carlo | REPORTED, above budget | Default 95th-percentile fall above 35% in 9-16 of 49 windows per start; does not decide (O1) |
| 15 | Regimes | REPORTED | Every binding worst fall is in a window holding the 2018 crash; by-year table checked |
| 16 | Benchmarks | REPORTED | dca-same, lump-same and hold numbers checked |
| 17 | Data quality | PASS | Snapshot, bars hash, panel hashes and rows as section 3; one pinned missing Kraken close; snapshot id and commit on every run row |
| 18 | Provenance | PASS for scouting | Commit tested (full and deep tiers, ruff, clean tree); Monte Carlo seed 0; reference engine, not NautilusTrader, so nothing counts for the app yet (hard rule 3), as disclosed |

## What I checked and how

Scripts are in `/tmp/claude-0/s/314200414048/scratchpad/dipsteady/audit/`, run with `uv run python` from the repo root.

- **A. The plan was followed** (`a_plan.py`, and the tier logs in `…/dipsteady/tiers3/`). Commit `38ada55`: the full
  tier gave 3928 passed and 9 xfailed with 100% branch coverage. The deep profile gave 3910 passed and 9 xfailed. Ruff
  was clean, and the status before and after was empty. `git diff 38ada55` touches no file in `run.py`'s
  `frozen_paths()`. Recomputing the file hashes and the config hash with run.py's own functions gives `142ecf83…`,
  equal to `start.json`. Snapshot id, bars hash, panel hashes and rows (2190 and 1963) equal section 3. The last close
  is 2023-01-01 00:00 UTC, and the only missing close is Kraken's 2018-01-13. The RUNLOG holds one start line (clean,
  real) and one 'complete' line. Counts by stage, pool, reading and kind equal section 7 exactly, with 0 failed and
  every run id unique. One commit and one snapshot appear on every row. The recorded costs equal `config/costs.yaml`.
  The readings are trim, worst and always sent; the limits are 0.20 and 0.60 and the budget 0.35. The three tracked
  tables are byte-identical to `results/`, and the SHA-256s quoted in RESULTS.md are right.
- **B. The runs are right** (`b_rerun.py`). 59 logged runs were rerun from scratch with `lab.runner.dipsteady`
  (`run_dip`, `run_twin`, `run_hold`, `run_measures`). The bars came through run.py's guarded loader, and a spy shows
  every request ends at 2023-01-01. Costs and limits were built independently, and the start literals were checked
  against `DS.starts`. The sample covers every kind (30 dip, 9 dca, 8 lump, 12 hold), every pool, both readings and
  every ceiling. It includes on purpose the worst-F run of each ceiling, the default's worst window at each start with
  its three twins, and runs where the minimum held legs back (dip at 500 and 5,000 USD, dca). Every measure column, T
  and G (twins rerun), and the events and orders hashes match bit for bit, with no tolerance. `f_tables.py`: across
  9,720 groups, no two runs of one (source, f, setting, window) have different event hashes. The all-cash holds never
  trade and are equal across ceilings. `runs.csv.gz` matches the parquet to its 6 printed digits.
- **C. The decision** (`c_decide.py`, `c_d3.py`). D1 and D2 were written from section 9: the fit with
  FAILS/MISSING/FITS, the chain from 0.10, usability as 2 × active ≥ windows (active = at least one buy order sent),
  the default by median δ_sent with the 1e-12 tie rule, and each pool alone. The boom pool uses BTC's calendar years
  by bar day on Kraken's closes: 2017 at +1,304% is best, which keeps windows 12-48 (37). Everything matches
  `decision.json`, including every setting's median δ_sent at 0.25. D3: the falls, Q, T and G, the trade, cost and
  ceiling measures, the minimum's counts and the by-year table were recomputed from the runs. The 196 default runs and
  each ceiling's largest-W run were rerun, and their Monte Carlo falls (`block_bootstrap_drawdowns`, block 20, 1,000
  draws, seed 0) equal `decision.json`'s 200 values exactly.
- **D. Look-ahead** (`d_tamper.py`). Run: the worst W at 0.25 shape, (0.1, 0.2, 0.1, 1.0), start C, Kraken window 1,
  at 5,000 USD and 1x. From each of three cuts inside the window (rows 200, 400 and 600), BTC's prices were multiplied
  by 0.55 and ETH's by 1.9, volumes tripled, and the signal recomputed. Every result row before the cut and every order
  decided before it are identical, while later rows move.
- **E. RESULTS.md** (`e_results.py` plus the above). Every table and number was checked against the recomputation.
  The errors are listed above; everything else agrees.

## What I did not check

The other 290,949 runs were not rerun; I rely on the run's own checks (every run checked, the book on every 9th run)
and on the sample. The every-9th book check was not repeated. `summary.csv` was checked for its row count and for no
Sharpe column, not row by row. The protect-gains brake path is not in the grid and was not exercised. No
NautilusTrader comparison was possible: the Nautilus runner has no dollar orders.

## Corrections to RESULTS.md (exact text)

| # | Replace | With |
|---|---|---|
| 1 | `- **Every ceiling fits Steady.**` | `- **Every ceiling fits Steady on the reference engine** (the NautilusTrader rerun must confirm it before the app shows anything).` |
| 2 | `**What it means for the app.** The app could offer this tool under Steady at any of the four ceilings, with every` | `**What it means for the app.** Only if the NautilusTrader rerun (which first needs dollar orders in that engine) confirms these falls could the app offer this tool under Steady at any of the four ceilings, with every` |
| 3 | `and less in reshuffled histories` | `and none in many reshuffled histories (the default's Monte Carlo fall is above 35% in 9 to 16 of the 49 windows per start)` |
| 4 | `T = the dip run's end value minus the twin's, over the deposit` | `T = the dip run's end value over the twin's, minus 1` |
| 5 | `by a median of about 3% of the deposit.` | `ending a median of about 3% above the monthly plan's end value.` |
| 6 | `\| Ceiling sales (= days above 25%) \|` | `\| Ceiling sales (= days above 25% before the last close) \|` |
| 7 | `- Every day above 25% at a check was followed by a sale (sales = days above c in every run).` | `- Every day above 25% at a check before a window's last close was followed by a sale. No order is decided at the last close, so in 4 of the 196 runs (window 23, every start) there is one more day above 25% than sales.` |
| 8 | `5 / 7 / 7 / 7-9 by start at ceilings 0.10 / 0.15 / 0.20 / 0.25` | `4-5 / 6-7 / 6-7 / 7-9 by start at ceilings 0.10 / 0.15 / 0.20 / 0.25` |
| 9 | `Hold at 23%-start W` | `Hold at the c − 2 points start (8 / 13 / 18 / 23%) W` |
| 10 | `0.322 (+0.029)` | `0.321 (+0.029)` |
| 11 | `\| 2017 \| 0.268 \|` | `\| 2017 \| 0.267 \|` |
| 12 | `\| 2018 \| 0.187 \| 0.290 \| +0.038 \| +0.093 \|` | `\| 2018 \| 0.187 \| 0.290 \| +0.038 \| +0.092 \|` |
| 13 | `\| 54 / 54 \| 44% \|` | `\| 54 / 54 \| 43% \|` |
| 14 | `Every one of the 4 × 40,608 trim dip runs completed.` | `Every one of the 162,432 trim dip runs of the four fit pools (42,336 in each Kraken pool, 35,424 on Binance) completed.` |
| 15 | `the default is fifth closest.` | `the default ties for fourth closest with (0.2, 0.1, 0.1, 1.0): both have the same worst run (Kraken 500 USD, start C, window 11, 0.3033).` |
| 16 | `(roughly 1.25 × c)` | `(1.24 to 1.31 × c)` |
| 17 | `The dip runs add 3-7 points to that.` | `At the 23% starts the dip runs add 4-6 points to that (29.1% against 22.7% at C, 25.6% against 21.7% at D); the all-cash starts reach the same 29.1% and 25.6%.` |
| 18 | `past 35% about one time in 20 in a third of the windows` | `past 35% more than one time in 20 in a third of the windows (16 of 49)` |

## Fixes applied (the lead, 2026-12-10)

All 18 corrections in the table above were applied to RESULTS.md as written, except fix 17's wording, which reads
"add about 6 and 4 points" (6.4 at start C, 3.9 at start D) for "add 4-6 points". No number that decides anything
changed.
