# Audit: buy-the-dip-steady on NautilusTrader (amendment N1, rerun 1)

`backtest-auditor`, 2026-12-12, on HEAD `0575f15` (the rerun ran on `a76cefa`). A lean audit, as asked: no hand
breaks, no test-tier runs (the lead's full tier, deep profile and ruff on `a76cefa` are taken as given). My scripts
are in the session scratchpad, not committed.

## Verdict

- **The rerun: PASS.** It ran as N1 says, on the pinned code and data, and the match rule is met on all 6,114 pairs.
- **NAUTILUS.md's numbers: PASS.** Every number in it equals my own recomputation. Four sentences need fixing before
  the text goes to `risk-officer` and the owner (required fixes 1-4 below); none changes a number or a decision.

Nothing here approves anything for the app: `risk-officer`'s check and the owner's OK come next (N1 point 6).

## What I checked

1. **Process.** `rerun1/start.json` and the RUNLOG start line: commit `a76cefa`, `dirty: false`, no changes, snapshot
   `6914f1d7a5c206c8`, config hash `565f8706…`, start and RUNLOG line at the same second (02:52:14 UTC), ending
   "complete". Run 0's `start.json` and `runs.parquet` SHA-256 equal the start record's (`6645a65d…`, `4f5207f3…`).
   The 22 pinned `lab/` and `config/` files are exactly run 0's 22, and each is byte-identical to run 0's hash at
   `a76cefa` (and still at HEAD). Every other recorded file (PLAN.md, the script, run.py, tests, `uv.lock`,
   `pyproject.toml`) equals its hash at `a76cefa`; PLAN.md at `a76cefa` holds the "N1 rerun 1" row. Since `a76cefa`
   only status lines, NAUTILUS.md and the rerun's outputs changed. Panels: both sources' rows, hash, first and last
   close and missing closes equal run 0's (Kraken 2,190 rows, last close 2023-01-01 00:00, 2018-01-13 missing;
   Binance 1,963). Timing projection 7.8 CPU-minutes (limit 240). Rerun 0's stop (stop rule 5, the fee identity of
   TESTING.md #107) is in the RUNLOG and its summary has no report; no rerun 0 number is used.
2. **The run list.** Built from N1 point 1 in my own code: 6,114 runs (6,016 dip, 98 dca). The table holds exactly
   that set, 6,114 unique run ids, 0 failed, 0 errors, `failures.parquet` empty; every run id is run 0's trim run of
   the same pool, ceiling, setting, start, window and kind.
3. **The match rule**, recomputed: logged F_0 equals run 0's F bit for bit on all 6,114; every fresh reference run
   reproduced run 0 (F_ref = F_0 bit for bit). Largest |F − F_0| 8.1e-11 (limit 1e-6); events (dip runs), order
   closes, kinds, reasons and leg flags equal on all; largest leg USD gap 1.2e-10 of the wallet (limit 1e-6);
   largest booked fee off the cost model 5.0e-13 USD. **Met, no gap.** The tracked `runs.csv.gz` (SHA-256
   `07f824ef…`, as summary.json says) equals the full-precision table on every float column.
4. **Rerun from scratch at HEAD.** Four whole blocks (Kraken 1x 5,000 USD window 11, with its 2 dca twins; Kraken 2x
   5,000 USD window 11; Kraken 1x 500 USD window 3; Binance window 30): 130 pairs, through the script's own block
   function with the real panels. All 80 columns of all 130 rows equal the logged table bit for bit. On four Nautilus
   runs (among them the worst runs at 10% and 20%) I computed F as the largest fall of the wallet and the reshuffled
   fall with `block_bootstrap_drawdowns` (rows 1..n−1, mean block 20, 1,000 sims, seed 0, −5th percentile) in my
   own code: both equal the logged values bit for bit.
5. **Point 3 and point 4, recomputed** from `runs.parquet` in my own code: per ceiling the worst real fall and its
   run (tie order pool, Y, Z, X, M, start, window; no ties), the default ladder's largest, both ladders' reshuffled
   median, largest and count above 35%, the default ladder's sales (median, largest), busiest 30 days, fees and gas
   a year, the held-back share at 500 USD (held legs over buy legs, summed); the suggested start's worst fall,
   reshuffled fall, usage and T_dca (median +2.34%, 72.4% above 0; also rebuilt from each pair's end values). Every
   value equals summary.json exactly. Point 4: all four ceilings FIT (worst 12.4%, 19.6%, 25.8%, 31.6%), range
   10-25%, margin 3.40 points, offered 10%, 15%, 20%. From run 0's table I also confirmed N1's reason for "with any
   settings": the deepest ladder had the largest fall of all 54 settings at every ceiling, ahead by 0.0002, 0.0027,
   0.0023 and 0.0048, far above the 8.1e-11 gap. So "with any settings" is allowed for the worst real fall.
6. **NAUTILUS.md**, line by line against summary.json and my numbers. All figures match (falls, reshuffled falls
   with 12 of 392 and 121 of 392 above 35%, sales, busiest 30 days, fees, held-back shares, the suggested start,
   T_dca, the match table). Wording follows N1: "with any settings" only for the worst real fall, the reshuffled
   fall "with the riskiest settings tested" (the suggested start's own reshuffled fall as "with these settings", as
   N1 allows), nothing called approved. Against run 0 the Nautilus measures agree to round-off: counts (sales,
   busiest 30 days, held and buy legs) exactly; F within 8.1e-11; fees a year within 1.4e-10 percentage points
   (1.5e-9 relative).

## Required fixes (NAUTILUS.md)

1. **Lines 42-43, the precision claim is too strong.** Fees a year agree to 1.5e-9 relative, not about 1e-10, and
   run 0 has no reshuffled fall for most of these runs, so "every number below equals run 0's" is not true of the
   reshuffled falls. Replace with: "Every number below that run 0 also logged equals run 0's to round-off: the falls
   within 8.1e-11, fees a year within 1.4e-10 percentage points, the counts exactly. The reshuffled falls are new:
   run 0 computed them for only a few runs."
2. **Line 81, "9 (of which at most 7 sales)".** The 7 is the most sales in any 30 days, which need not fall in the
   same 30 days as the 9 orders. Replace with: "9 orders, buys and sales together (the most sales in any 30 days: 7)".
3. **Line 102 (customer text), "it sold about once a month (... and up to 9 orders in a busy month)".** A reader takes
   this as up to 9 sales; the 9 counts buys and sales, and the most sales in 30 days was 7. Replace with: "it sold
   about once a month (a median of 26 times in two years, and up to 7 times in a busy month; up to 9 trades, buys
   and sales together)". Line 89-90's note on the change from the draft should then say the same.
4. **Lines 105-106 (customer text), "about two in three purchases were held back ... so the tool bought much
   less".** The 69% counts coin swaps (each buy is up to two swaps, one per coin), not purchases, and by money about a third was held back: at the suggested start's 98 runs at 500 USD, held USD
   over held plus sent USD is 35%. Replace with: "In a 500 USD wallet, about 7 in 10 coin swaps were held back this
   way, about a third of the money it meant to spend, so the tool bought less."

## Suggestions

1. **Line 100, "about 35% with these settings".** The value is 34.7%, under the 35% line, and none of the 98 runs is
   above it; "about 35%" can read as at the limit. Suggest "almost 35%".
2. **Section 5, add a line on the budget.** Plain words for the owner: "Steady's 35% budget in
   `config/risk_levels.yaml` is written as a Monte Carlo (reshuffled) 95th-percentile fall. For this tool the owner
   chose the worst real fall instead (amendment O1, 'Fall measure: worst'). Measured the reshuffled way, 20% passes at
   the suggested start (34.7%) but not with the riskiest settings tested (38.1%; 12 of 392 runs above 35%)."
3. **Section 5, the scope of "any settings".** Add: "'Any settings' means the 54 ladders and the four starts the
   plan tested (crypto at the start of 0 or the ceiling minus 2 points, 50% or 75% BTC). The app must not offer other
   choices under this wording."
4. **Line 84, "ahead in 72% of the two-year periods".** The 98 pairs are 49 periods times 2 starts. Suggest "ahead
   in 72% of the 98 tests (49 two-year periods, starts B and D)".
5. **Line 55, "The app offers 10%, 15% and 20%".** Suggest "The owner's answer of 2026-12-10 names 10%, 15% and 20%
   for the app, once this audit, `risk-officer`'s check and the owner's OK are done."
6. **Line 3, status.** After the fixes, change "Audit pending" to "Audited (AUDIT.md, 2026-12-12: PASS)".
