# buy-the-dip: audit of amendment run 1 (SCOUTING)

`backtest-auditor`, 2026-12-08. This file audits amendment run 1. In that run every buy is a dollar order that never
sells (amendment R3, PLAN.md section 12), and the costs are the measured ones. The run covers the train years
2017-2022 only. I checked it against the plan as amended (R1, R2, A1, R3, and A1 for run 1). I also checked the
lead's draft write-up against the run's outputs: [RESULTS.md](RESULTS.md), the README's status, the PLAN.md section 16
row and the `docs/app/features.md` row. I changed no code, no test and nothing in `config/` or `results/`. I did not
touch run 0's five record files or the draft. I did my own recompute first and read RESULTS.md only after it. My
scratch scripts are in the session scratchpad, folder `run1audit/`. Later the same day I reread the lead's revision
of the write-up, and fixed three wording points that a fact-check found in this file (Record).

> Every number here is SCOUTING. It comes from the lab's reference engine with R3's dollar buys, not from
> NautilusTrader. The costs are the measured ones (one evening of quotes; to be measured again before launch).
> Kraken and Binance daily candles stand in for Base prices. Nothing here makes anything ready for paper.

## Result

**PASS for the run and its decision.** Run 1 followed the protocol. I wrote the ladder, its twins, the caps, the limit
fix and a wallet with dollar orders myself, from PLAN.md. I reran **all 90,628 runs** with that code, which shares
nothing with the lab's. Every run matches `runs.parquet` to round-off. The largest gaps are on two amounts that come
from subtracting nearly equal numbers (a cap minus a weight):
- the amount the caps cut: at most 1.3e-11 of the cut on cuts of 1 USD or more, and at most 1.1e-11 USD on the 41
  smaller cuts;
- the amount kept in cash: at most 8.7e-12 USD. Every kept amount is under 0.58 USD, so that is up to 1.6e-10 of the
  amount.

Everything else is within 1.6e-13. Every order hash (90,628) and every ladder event hash (30,024) is equal. My own
statement of the decision rules gives the same answer on my runs and on the run's:

- **default (Y, Z, X, M) = (30%, 10%, 25%, 100%)**, the same as run 0;
- **label "NOT ROBUST (boom: without the best 1, Binance, boom: without the best 2: MISSING)"**, the same as run 0.

**R3 holds on real data.** I checked the lab's engine against my own book of coin units and cash on every run. Not one
of the 1,171,368 dollar legs sold a coin. Each leg added exactly (USD − cost) / open units, and the USDC fell by
exactly what was sent. The only sales are limit fixes, which the plan allows.

Two things the owner should know:
- **The default is a knife-edge pick again.** Its narrowest margin on the bad-case test is **0.097 of a point**, at
  start D. That is a comparison of two single windows. None of its five one-step neighbours passes. One of them fails
  by 0.039 of a point. RESULTS.md says this correctly.
- **Its bad case is about twice the Steady budget.** The fall from a peak that 1 window in 10 exceeds (Q) is 65-72%
  of the wallet, against a 35% budget. The plan shows the budget but does not enforce it.

**Run 1 changed two things at once:** the order type and the costs. So no difference from run 0 can be put down to
R3 alone. RESULTS.md says so.

**The write-up is final.** My first read sent five things back (findings 1-5): a count of runs called "two-year
windows", a claim about the cash floor that was slightly too strong, a few small precision points, the records, and
the app row's "no buy sold". The lead fixed all five, in RESULTS.md, the README, PLAN.md section 16, the `features.md`
row and TESTING.md. I read them again; each finding below says where it is fixed. Every table in RESULTS.md is still
right, cell for cell, and every number the revision added checks out (section 6). None of the fixes moved a number
the rules decide.

**The tool:** no validate look is planned, and the test window was never read.

## What I checked

### 1. Protocol

| Check | Finding | Evidence |
|---|---|---|
| One amendment run, for a reason fixed beforehand | PASS | `RUNLOG.jsonl` has 4 lines: run 0's start and "complete" (unchanged), then run 1's start (2026-12-08 04:18:52 UTC, commit `c7cd497`, config hash `d75775c6…`, `dirty: false`, `fast: false`, snapshot `6914f1d7a5c206c8`) and "complete" (04:38:31 UTC). The trigger is QA finding Q6, a code bug, and the owner's decision of 2026-12-07 ([dated record](../../../reports/director/2026-12-07-owner-ok-buy-the-dip-r3.md)). Run 0's result did not trigger it. This is the first of at most 2 amendment runs (stop rule 6) |
| Clean tree, right commit, code unchanged | PASS | `start.json` has commit `c7cd497`, `git.dirty: false`, no changes. Its 25 hashed files equal the files at `c7cd497`. I recomputed the config hash: `d75775c6…` again. The commits since, `e21a32c` and `fa8184a`, touch only `RUNLOG.jsonl` and `run1/decision.json` and `run1/runs.csv`. Today, 24 of the 25 hashed files still match. The 25th, PLAN.md, differs only by the lead's three uncommitted section 16 rows (finding 4) |
| Run 0 read from the RUNLOG | PASS | Run 0's results folder is not on this machine. `start.json` records run 0 as read from the RUNLOG: one start line and one "complete" line. It also records the SHA-256 of run 0's tracked `decision.json` and `runs.csv`, and both equal today's files. Run 0's RESULTS.md and AUDIT.md are unchanged |
| A1 before the run | PASS | A1 for run 1 projected 26.0-28.9 CPU-minutes. The run's own timing at its start gave 41.6 CPU-minutes, above the projection but well under the 240 limit. The run took 1178.8 s on 2 workers |
| Tiers on the run's commit (hard rule 11) | PASS | On `c7cd497` the full tier passed: 3,750 passed and 10 xfailed (the open QA findings), with 100% branch coverage of `lab/` (10,503 statements, 3,056 branches), in 3,604 s. The deep profile also passed: 3,732 passed and 10 xfailed, in 1,451 s. Ruff was clean. The tree was clean before and after. The tiers ended at 04:18:35 UTC, just before the run. I read the logs, in the session scratchpad (`tiers2/`). TESTING.md section 3 now records them, with these numbers (finding 4, fixed). The earlier tier on `2f4f00a` failed 2 deep tests. `c7cd497` is their fix (#97): a test-only change with a written reason |
| Data | PASS | Snapshot `6914f1d7a5c206c8` and bars hash `c6745028…` equal R3's pins. My load gives the Kraken panel: 2,190 rows from 2017-01-02 to 2023-01-01, hash `355aabe2…`, with one missing close, 2018-01-13. It gives the Binance panel: 1,963 rows from 2017-08-18, hash `2c1a4257…`. Both hashes equal PLAN.md section 3's, so the bars are run 0's bars. BTC's yearly returns on Kraken equal `start.json`'s |
| No bar after 2023-01-01 00:00 UTC | PASS | `run.py` loads through `load_panel(last_close=2023-01-01)` behind a guard that refuses later closes. My own loads went through a loader that refuses a request with no end or a later end, and refuses any later close. It received 4 requests (BTC and ETH, Kraken and Binance), each ending exactly 2023-01-01 |
| Costs and limits as read | PASS | `start.json`: pool fee 0, 0x fee 15 bps, slippage 30, 54, 26 and 5 bps at 100, 1,000, 10,000 and 50,000 USD, and gas 0.15 USD; 2x doubles all of them. These are `config/costs.yaml`'s measured values, with no placeholder. The Steady limits are 20% cash and 60% a coin, with a 35% budget |
| Counts | PASS | 30,024 dip runs, 30,024 of each twin and 556 hold runs: 90,628 runs (31,948 in stage 1 and 58,680 in stage 2). No run id repeats. Every row carries the snapshot `6914f1d7a5c206c8` and commit `c7cd497`. Windows have 729-731 rows. 118,764 ladders were logged |
| No failed run | PASS | `status` is ok on all rows, and `failures.parquet` and every block's failures are empty |
| Outputs | PASS | The 139 block files, put together, equal `runs.parquet`, and their ladders equal `ladders.parquet`. `run1/decision.json` is byte-identical to the results copy. `run1/runs.csv` has 90,628 rows, no Sharpe, end-value or total-return column, and values equal to `runs.parquet` to its 6 significant digits |
| No validate look, test window unread | PASS | None is planned (section 12). No validate folder exists. Validate-window looks used: 0 |

### 2. The decisive numbers, recomputed with my own code

**What I wrote myself**, from PLAN.md sections 4-10 and R3, with no code shared with `dipbuy.py`, `dollars.py`,
`portfolio.py` or `run.py`:
- **the windows**, from the calendar;
- **the one-year high H**, as R2.1 reads it;
- **the ladder:** its trigger, lines, pieces and K, the crossings and the re-arm;
- **the caps (R1)** and the limit fix's λ;
- **R3's wallet:** a dollar order spends its USD at the next open, each leg pays its cost out of the coin it buys, and
  a leg whose cost reaches its size stays in USDC as "kept";
- **the twins:** dca-same, lump-same and hold;
- **every measure.**

From the lab I used only `load_panel` (behind my guard), `steady.panel_hash`, and `protect.index_signal` for the index
I, which the plan allows. My own chain-linked index equals it bit for bit on both sources and both BTC/ETH splits.

| What | Mine against the run's | Match |
|---|---|---|
| All 90,628 runs | Largest gap per measure: F 3.9e-15; end value 9.7e-15 (relative); ordered, sent, blocked and not filled ≤ 3.0e-14 (relative); kept 8.7e-12 USD (every kept amount is under 0.58 USD, so up to 1.6e-10 of the amount); capped 1.3e-11 (relative, on cuts of 1 USD or more; 1.1e-11 USD on the 41 smaller cuts); δ 8.9e-14; T_dca, T_lump, T_hold and G ≤ 1.6e-13 (G 1.54e-13); fees, gas and the first fill's cost ≤ 4.9e-15. These are identical in every run: ladders, ladders filled, orders, pieces, lines not filled, limit fixes, rows, the worst knife and the day of the first order. Missing values fall in the same places | yes |
| Hashes | Order hash equal in 90,628 of 90,628 runs; event hash equal in 30,024 of 30,024 dip runs | yes |
| All 118,764 ladders | Start, lines, lines crossed, orders, first and last order, and re-arm all identical. High and knife: gap 0. Base: 1.4e-14 (relative) | yes |
| D1 on Kraken 1x (49 windows) | Default (30%, 10%, 25%, 100%). 10 of 54 settings usable; the runner-up is (10%, 20%, 25%, 100%), G̃ −0.0195. Every setting was active in all 49 windows at every start, so the activity rule never bound. The 216-row table matches to 1.9e-15, and every setting's G̃ and median δ to 1.9e-14 | yes |
| D2 | Kraken 2x: the same default, with the same 10 usable settings. Binance (41 windows): NO DEFAULT. Without 2017 (37 windows): NO DEFAULT. Without 2017 and 2020: only windows 12 and 48 remain, so MISSING. The label is the same, word for word | yes |
| D3 at the default | 520 values, per start and by year, all within 3.4e-14 | yes |

**How the default passes D1** (Kraken 1x, in %; margin = dca-same minus the ladder):

| Start | Q / Q_dca | Margin | Worst fall / dca-same's | Margin |
|---|---|---|---|---|
| A: all USDC, buys 50/50 | 70.76 / 73.42 | 2.66 | 72.49 / 75.65 | 3.16 |
| B: all USDC, buys 75/25 | 64.77 / 68.64 | 3.86 | 66.28 / 69.76 | 3.48 |
| C: 30% crypto, 50/50 | 72.40 / 74.65 | 2.25 | 74.15 / 78.80 | 4.65 |
| D: 30% crypto, 75/25 | 67.27 / 68.87 | 1.60 | 71.22 / 71.32 | **0.097** |

At start D the ladder's worst window is window 0 (from 2017-01), and dca-same's is window 10 (from 2017-11). At 2x
costs D's margin is 0.096. Every one-step neighbour fails:
- Z 5% fails on the worst fall at D, by 0.039;
- Y 20% fails on the worst fall at B, by 2.25, and at D, by 0.98;
- Z 20% fails on the worst fall at D, by 5.05;
- X 10% fails Q at A, C and D (by 2.42, 1.15 and 0.79) and the worst fall at A and D;
- M 50% fails Q at A, by 0.19, and the worst fall at D, by 2.95.

**Can anything change the default or its label?** Not under the plan's rules:
- the arithmetic reproduces;
- doubled costs give the same default;
- the label needs only one moved check, and two move.

But a small change in data or costs could turn the default into NO DEFAULT, or into the runner-up (finding 6).

### 3. R3 on real data: no buy sold

I reran the lab's engine (`dipbuy.dip_buy`, as `run.py` calls it) for all 90,628 runs, and compared its fill log and
book with my own book. That covers 3,161,038 legs: 1,171,368 dollar legs in 585,757 dollar orders, and 1,989,670
target legs from limit fixes and target orders.
- **Dollar legs that sold a coin: 0.** No coin's units fell on a dollar-fill row.
- **Sent legs whose cost reached their size: 0.** Leg sets that differ from mine: 0.
- **Units:** the units each leg added equal (USD − cost) / open exactly (gap 0).
- **Leg USD and units against mine:** within 2.7e-11 and 8.7e-10 of the leg (the larger gaps on tiny legs).
- **Every dollar-fill row:** units received match to 8.2e-16 of the wallet, and the USDC fell by the legs' USD to
  1.1e-15 of the wallet.
- **The engine's book against mine:** on every row of every run, units match to 5.1e-15 of the wallet and cash to
  9.7e-15.
- **Kept legs:** 208 runs, 32.85 USD in all, at most 0.58 USD in a run. These equal `kept_usd` to 8.7e-12 USD.
- **At the default** (Kraken 1x), in its 196 dip runs (the ladder's own buys): 2,588 dollar legs, a median 312.5 USD
  each. The largest is 3,348 USD and none is above 10,000 USD. 14.7% are under 100 USD, where the slippage table is
  held flat at its 100 USD value. Counting its twins' runs too (dca-same and lump-same): 6,717 legs, a median 252 USD,
  21.2% under 100 USD, and the same largest leg.

My count of dollar orders agrees with RESULTS.md's count:
- RESULTS.md: 580,115 buy orders that carried a piece;
- plus 278 hold start purchases;
- plus 5,364 start purchases of 30%-crypto dip runs that bought nothing at close 0 (15,012 − 9,648);
- total 585,757.

### 4. The 1x/2x check (section 10, read as R2.2 and R3 reading 5)

- **The ladder's own decisions:** in all 10,584 Kraken pairs, the triggers, crossings and re-arms are equal, in my
  runs and in the run's.
- **The orders sent** differ in 1,358 pairs, the same pairs as `orders_differ_1x_2x`. At the first close where the two
  costs' orders part:
  - 1,343 have a limit fix at one cost level only: 1,298 at 1x only and 45 at 2x only;
  - 12 have a cap that leaves nothing at one level;
  - 3 have a kept leg next to a cap;
  - none has any other cause.

So every difference is a cap or a limit fix, as reading 5 allows, and none is a change in the ladder's own decisions.
The mechanism: a dollar leg pays its cost out of its coin. At 1x the wallet keeps a little more crypto, so it reaches
the limit fix a close earlier.

### 5. Look-ahead and tamper checks

- **The rule.** The decision at close t reads I_t and H_t (closes up to t) and the wallet at close t. The order fills
  at the open of t+1. My rebuild decides the same way and equals the engine's runs.
- **One known look-ahead, by design, in the yardstick.** The twins use the dip run's total for the whole window, which
  is known only at its end (PLAN.md sections 6 and 15). It is not part of the rule a customer runs.
- **Tamper the future:** 300 cases on the lab's `dip_buy`, on real Kraken train bars, seed 20261208. That is 296 dip
  cases and 4 hold cases, over 94 runs.
  - Cuts fall at trigger, crossing, re-arm and limit-fix closes, and at the close after each.
  - From the cut on, every price was multiplied by random factors from 0.5 to 1.5, volume was multiplied by 3, and the
    signal was recomputed.
  - In all 300 cases, everything before the cut stayed identical: result rows, orders (with reasons, targets, USD and
    kinds), the buys table, the signal rows and the events. Later rows moved in all 300.
- **Touch the present.** I doubled both closes at 6 dates. I moved on that close and nothing earlier moved. H moved
  only where the new I set a new one-year high (3 of 6).

### 6. The draft, claim by claim

- **Tables.** I parsed every table in RESULTS.md and compared each cell with `decision.json`:
  - the full per-setting table (54 rows: usable, the reason, G̃, median δ, 16 numbers and the bold marks);
  - the per-pool reasons (54 × 4);
  - the D2 table;
  - the usable table;
  - D3 per start and by year (20 rows).

  **0 mismatches.**
- **Prose.** I recomputed each number in the prose from `runs.parquet`, `ladders.parquet` and run 0's tracked
  `runs.csv` and `decision.json`. These are right:
  - the 100 day-one runs (windows k = 13..28 and 32..40), and the 58 whole-ladder orders with their windows;
  - the twins' caps: dca-same cut by a median 36-47% and lump-same by 46-65%; dca-same sent less than the ladder in
    173 runs, a median 84% of what the ladder sent;
  - the ladder ahead of dca-same in 93 runs, of lump-same in 122 and of hold in 130;
  - which windows trailed lump-same;
  - δ 1.73 and 36% capped (pooled); 1.12 times the starting cash sent; 26% USDC left; 53 runs ending between 20% and
    22% USDC;
  - limit fixes 14-18 a window;
  - fees 0.21-0.36% of the wallet a year, gas about 0.04%, and the day-one split (0.46%, 0.21% and 0.39%);
  - F from 41.7% to 74.1%;
  - the knife by split and by start year, and the worst ladder (re-armed 2019-06-27);
  - Binance's counts, and Kraken on Binance's windows;
  - the per-window comparison of worst falls (at least 1.26 points in k = 4..11; 0.3-8.0 points the other way in
    k = 0..3 at C and D; 20-24 windows, always including k = 38..48; first orders 138-352 days in);
  - the counts and the identities;
  - the 1x/2x details (37, 431, 14, 412 and 904; the twins' 1,698, 1,821 and 9);
  - the kept legs by pool;
  - every run 0 against run 1 row, including 145 dip runs with another number of buy orders and 2,241 with another
    number of limit fixes;
  - the swap of one usable setting.
- **What is wrong or misleading** is in findings 1-5.
- **The revision.** After the lead revised the write-up, I parsed every table again: 0 mismatches. I rechecked each
  number the revision added. From the outputs: the kept amounts (208 runs, 32.85 USD, at most 0.013% of a run's
  ordered total, 1e-7 of the 335.7 million USD sent, and by pool), the knife by start year, and start A's 10th and
  90th percentiles. From my own book: the 270 kept legs, the 272 Q14 legs and the fills past the caps (4,505 and
  2,854; 118 and 40 at the default). All are right.

## Findings

Severity:
- **blocking:** the run or its decision cannot stand;
- **should fix:** the write-up says something the outputs do not support, or a record is missing;
- **note:** worth knowing; no change required.

**No finding is blocking.**

**1. Should fix: 196 runs are called "two-year windows".**
- **Where:** RESULTS.md's "In short" says "ahead in 93 of 196 two-year windows". The README's run-1 status says the
  same.
- **The problem:** there are 49 two-year windows. 196 is the number of runs: 49 windows × 4 start wallets. The body of
  RESULTS.md has it right ("ended ahead in 93 of 196 runs").

**Fix:** "ahead in 93 of 196 runs (49 overlapping two-year windows, 4 start wallets)".

**Status: fixed** in RESULTS.md's "In short" and in the README.

**2. Should fix: a buy can land a hair past 22% USDC and 58% in a coin.**
- **What RESULTS.md says:** "A buy never takes the wallet below 22% USDC (the Steady limit of 20% plus a 2-point
  margin), or a coin above 58%."
- **The problem:** the caps are judged on the weights at close t, but the buy fills at the next open's prices. I
  valued my own book right after each ladder buy fill, at that open. All Kraken 1x ladder buy fills, not counting orders
  decided at a window's first close (they fill on its second row; no fill is ever on the first):
  - 77,790 fills in all;
  - 4,505 left the wallet below 22% USDC (lowest 21.92%);
  - 2,854 left a coin above 58% (highest 58.20%).
- **At the default:**
  - 118 of 1,146 fills left the wallet below 22% (lowest 21.98%);
  - 40 left a coin above 58% (highest 58.03%).
- **Counting the orders decided at a window's first close too** (6,516 more fills, 100 of them at the default)
  changes nothing: none of them landed below 22% or above 58%. The totals are then 84,306 fills (1,246 at the default)
  with the same breaches.
- **What does hold:** none reached the Steady limits of 20% cash or 60% in a coin.

**Fix:** "A buy is sized at the close so as not to take the wallet below 22% USDC or a coin above 58%. Filled at the
next open, it can land a little past those (at worst 21.9% and 58.2%), but never past the Steady limits of 20% and
60%."

**Status: fixed** in RESULTS.md ("In plain words", "The caps at the fill" and "Known weaknesses"), with these counts.
Its "not counting a window's first day" means orders placed that day, as RESULTS.md uses the phrase elsewhere, so it
is right.

**3. Should fix: small precision points.**
- **(a) "The pick passes its bad-case test by 0.10 of a point at one start wallet"** (RESULTS.md's "In short" and the
  README). This reads as if it passed at one start only. It passes at all four, and 0.10 is its narrowest margin.
  **Fix:** "its narrowest margin on the bad-case test is 0.10 of a point (0.097), at start D".
- **(b) The worst knife "(start A)".** The knife reads the BTC/ETH index, so the same ladder has the same 76.4% knife at
  start C. **Fix:** "(starts A and C)".
- **(c) "There were at least 230 such legs"** (kept legs). The bound is computed right. My book gives the exact count:
  **270 kept legs**. 146 runs kept one leg and 62 kept two. **Fix:** quote 270, from this audit.
- **(d) "QA finding Q14 stays open ... The tables cannot count those legs."** My book counts them. **272 of the
  1,171,368 sent dollar legs** bought less coin than the gas they paid (USD − cost < gas):
  - they are in 247 runs: 15 in dip runs and 257 in dca-same twins, none in lump-same or hold;
  - by pool: 83 on Kraken 1x, 59 on Binance 1x and 130 on Kraken 2x;
  - each was at most 0.30 USD at 1x and 0.60 USD at 2x, and 94.7 USD in all.

  **Fix:** quote the count. Q14 stays open, but it is immaterial in this run.

**Status: all four fixed** in RESULTS.md, and (a) in the README too: (a) "its narrowest margin is 0.10 of a point
(0.097), on the worst fall at start D"; (b) "starts A and C"; (c) 270 kept legs; (d) 272 legs in 247 runs, by pool,
with Q14 kept open.

**4. Should fix (records).**
- **The tiers on `c7cd497`** (hard rule 11) are not in TESTING.md. Section 3's last full run is still `6f1aa8b`
  (2026-12-07). RESULTS.md's banner quotes the tier numbers, but the only evidence is in the session scratchpad.
  **Fix:** add the full tier and the deep profile on `c7cd497` to TESTING.md section 3, with the numbers in this file's
  protocol table.
- **"Audit: to come"** in RESULTS.md, the README and the `features.md` row should point here, with the result: PASS
  for the run and its decision, and the write-up corrected by findings 1-5.
- **PLAN.md section 16** needs a row for this audit, as it has one for run 0's. The lead's uncommitted "Run 1" row
  already changes PLAN.md's SHA-256 from the one in run 1's start record. That does not affect run 1: it is complete,
  and its own end-of-run hash check passed. An amendment run 2 would record the new hash.

**Status: fixed.** TESTING.md section 3 records the full tier and the deep profile on `c7cd497`, with the numbers in
the logs (its 18 slow tests are 3,750 − 3,732, and pytest collects the 86 dashboard tests in the full tier).
RESULTS.md, the README and the `features.md` row point here. PLAN.md section 16 has rows for run 1, this audit and the
write-up fix.

**5. Should fix (app wording, for `risk-officer`): "no buy sold" next to a template that still sells.**
- **What the `features.md` row says:** "no buy sold". That is true of the buys.
- **The problem:** at Steady the wallet still sells. With M = 100% a rise pushes the wallet past the limits, and the
  limit fix sells crypto: a median 14-18 times per two-year window at the default, by start. The twins sold too:
  dca-same 13-16 times and lump-same 13-15. A reader of the row will take "no buy sold" as "it never sells".

**Fix:** add, for example: "The Steady limits still sell crypto when a rise pushes the wallet past them (a median
14-18 times in two years at this setting)."

**Status: fixed** in the `features.md` row, with that sentence. The README says the same.

**6. Note: the knife-edge default, stated correctly.** RESULTS.md gives:
- the 0.10 margin at start D;
- the five failing neighbours, including the one that fails by 0.04;
- the runner-up, (10%, 20%, 25%, 100%).

My numbers agree (section 2). The default is an isolated passing point, at a corner of the range (the largest Y, X and
M). It is picked in sample, on the same 49 windows it is described on. A small change in data or costs could turn the
result into NO DEFAULT or the runner-up, whose G̃ is −0.0195. NOT ROBUST already says much of this. No change is
needed beyond finding 3(a).

**7. Note: what changed from run 0, and why.**
- **The draft's caveat is right.** Run 1 changed the order type and the costs together. The same default and label
  came back, but:
  - the default's G̃ moved from −0.0057 to −0.0106;
  - the usable set swapped one setting: (10%, 10%, 25%, 50%) is out and (10%, 5%, 10%, 25%) is in.

  Neither change can be put down to R3 alone.
- **The 1x/2x pairs:** 63 differed in run 0, and 1,358 differ in run 1. "R3's reading 5 expected more" explains why
  differences can now happen: the costs now move the weights. It does not explain how many. The number also depends
  on how far apart the 1x and 2x costs are. The measured costs are 69 bps against 138 bps at 1,000 USD; the
  placeholders were 20 against 40. So the two changes act together here too. **Suggested wording:** "R3 lets the costs
  move the weights, and the measured costs are larger, so more pairs part".
- **The fees:** "in line with the measured costs" is fair. At the default's median leg (312 USD) the measured rate is
  about 3.3 times the placeholders' before gas (57 against 17 bps), and about 3.0 times with gas. The fees a year are
  3.0-3.2 times run 0's at the default, by start (0.21-0.36% against 0.07-0.11%).

**8. Note, for `risk-officer`: most of the range fails the plan's own bad-case test, and all of it is past the
budget.** This is the same picture as run 0's finding 9:
- **Kraken:** 44 of the 54 combinations fell deeper than dca-same at some start.
- **Binance, and Kraken without 2017:** all 54 did.
- **Against the budget:** the smallest Q of any combination, at any start, is 58.5% on Kraken (41.5% on Binance).
  Both are above the 35% budget. A wallet that only holds its 30%-crypto start has a Q of 59-61%.
- **At the default:** every one of the 196 runs fell more than 35% at some point (the smallest worst fall was 41.7%).

The budget is shown, not enforced (section 13), so this changes no rule. But no combination can be presented as inside
the Steady budget.

**9. Note: kept legs are immaterial and recorded right.** In 208 runs, 32.85 USD in all:
- 19 dip runs and 189 dca-same twins;
- 200 of them at the 75/25 split, and every one of the 208 also had a cap cut.

At the default only 7 runs kept anything, all dca-same twins; 2 of them in the decision pool, 0.15 USD together.

**10. Note (process): the two recomputes shared a scratch folder.**
- **What happened:** the lead's recompute scratch was a subfolder of mine (`run1audit/qr/`). One of its early imports
  picked up my `load.py` by its name and ran it once. The `.pyc` file of an import, made at 04:41:40 UTC, shows it.
  That run wrote my `panels.pkl` and `load_report.json` at 04:41:41, through my guard. Its four requests end
  2023-01-01, as RESULTS.md's record says.
- **The effect: none.** I reloaded the panels through the same guard into a fresh folder. The new `panels.pkl` is
  byte-identical (SHA-256 `3246c6d5…`), and so is the load report.
- **Independence:** none of my scripts imports the lead's code. The lead's helpers import nothing from `lab/`,
  `run.py` or my scripts.
- **For next time:** give each agent its own scratch root.
- **It happened again, harmlessly.** The write-up fix (`qrfix/`) and the fact-check of this file (`fc/`) also worked
  inside my folder. This time nothing of mine was imported: their compiled files are their own, and my scripts'
  compiled files all date from before 04:58 UTC.

**11. Note: other.**
- **Timing:** the start-up timing (41.6 CPU-minutes) came in above A1's projection (26-29), but well under the 240
  limit. RESULTS.md says so.
- **The #97 tolerance change** (on `c7cd497`, test-only, made before the run with a written reason) fits what I saw:
  independent computations of the capped amount part by up to 1.3e-11 of the cut (and by up to 1.1e-11 USD on cuts
  and kept amounts under 1 USD). That is round-off on a difference of two nearly equal numbers, not a logic
  difference.

## Checklist (backtest-auditor), adapted to a tool-default study with no edge claim

This is a self-directed tool study (AGENTS.md "Self-directed tool studies"). It picks a suggested starting setting by
its own rules, fixed in advance, and it claims no edge. So the validation gates and the per-combination gate table do
not apply. Each item below says what stands in for it.

| # | Item | Result | Evidence |
|---|---|---|---|
| 1 | Look-ahead | PASS | All 90,628 runs rebuilt by independent code to round-off. 300 tamper cases unchanged before the cut, 6 touch-the-present cases. The twins' total is known only at the window's end: a yardstick by design (PLAN.md sections 6 and 15), not part of the rule |
| 2 | Survivorship | N/A | BTC, ETH and USDC only |
| 3 | Data snooping | PASS (disclosed) | The same train years were seen by run 0 and its audit (PLAN.md section 16). This amendment run was triggered by a code bug (Q6) and the owner's dated decision, not by run 0's result. It is the first of at most 2 (stop rule 6). Validate-window looks used: 0. The test window was not read |
| 4 | Point-in-time inputs | PASS | I and H use closes up to t. B, the caps and the limit fix use the wallet at close t. Fills are at the next open |
| 5 | Parameters vs trades | N/A (no edge claim) | 4 settings, picked from a pre-registered grid of 54. At the default a window holds a median 7 buy orders and 14-18 limit-fix sales, by start. The 49 windows overlap heavily (about six independent years) |
| 6 | Plateau | FLAG (not a plan gate; there is no Sharpe) | None of the default's one-step grid neighbours passes D1's bad-case test. The default's margin at start D is 0.097 of a point (findings 3(a) and 6) |
| 7 | Walk-forward | N/A | Nothing is fitted. D1 picks in sample, on the same windows, and no out-of-sample look is planned |
| 8 | DSR, total trial count | N/A | No edge claim and no Sharpe. The grid has 54 settings. Across runs 0 and 1, 181,256 runs were logged, and none failed |
| 9 | PBO | N/A | As item 8 |
| 10 | CPCV distribution | N/A | Not in the plan. D3 reports each measure's 10th, 50th and 90th percentiles over the windows, by start and by year |
| 11 | Cost model | PASS | `config/costs.yaml`'s measured values as read (pool 0, 0x 15 bps, slippage 30/54/26/5 bps, gas 0.15 USD). No placeholder is left. My own cost function from those numbers reproduces every run. The values come from one evening of quotes, to be measured again before launch |
| 12 | Doubled costs | PASS | Kraken 2x gives the same default and the same 10 usable settings, G̃ −0.0118. Start D's margin is 0.096 |
| 13 | Capacity | N/A (scouting) | At the default, the ladder's own dollar legs (its 196 dip runs) are a median 312.5 USD and at most 3,348 USD; none is above 10,000 USD. 14.7% are under 100 USD, where the measured table is held flat. With the twins: a median 252 USD, 21.2% under 100 USD. The measured sizes span 100-50,000 USD |
| 14 | Bad case against the budget | FAIL (shown, not enforced) | There is no Monte Carlo in this plan. At the default, Q is 65-72% against the 35% budget, and every run fell more than 35%. Every combination is above the budget (finding 8) |
| 15 | Regimes | FLAG | NOT ROBUST: without the windows touching 2017 there is no default. Against dca-same, by the year a window starts: 2019 starts were ahead in 75-100%, by start wallet; 2018 and 2020 starts in only 17-42%; the one 2021 start in none |
| 16 | Benchmarks | N/A (the plan's own yardsticks) | The plan compares with dca-same, lump-same and hold, not with BTC buy-and-hold or a 50/50 rebalance. The ladder was ahead of dca-same in 93 of 196 runs (43-51% by start), of lump-same in 122 (median +5%), and of hold in 130 |
| 17 | Data quality and snapshot | PASS | The snapshot, the bars hash and both panel hashes reproduce. The one pinned missing close is Kraken's 2018-01-13. Every run row carries the snapshot id and the commit |
| 18 | Provenance | PASS for the run, with one item open by design | The engine is the reference engine, so every number is SCOUTING. Before the app shows a default or a fall to a customer, it must be rerun on NautilusTrader (hard rule 3; AGENTS.md "Self-directed tool studies"), and that is not done yet. Every run records its snapshot and commit. The grid has no randomness, so there is no seed. This study runs no Optuna search, so there are no MLflow trials. The full tier passed on the run's commit, and TESTING.md section 3 records it |

**Settings ranges:** the allowed range (PLAN.md section 13) was set by `risk-officer` before any result. Because this
is a tool study with no gates, there is no per-combination gate table. Finding 8 gives the range-wide bad-case numbers.

**Final test window: not run, and not part of this study.** It claims no edge and picks a tool's default. No validate
look is planned (PLAN.md section 12), and the test window stays unread for buy-the-dip.

**Verdict:**
- **The run and its decision: PASS.** The default (30%, 10%, 25%, 100%) and its label NOT ROBUST stand as computed.
- **The write-up: final.** Findings 1-4 are fixed in RESULTS.md, the README, the PLAN.md section 16 rows and
  TESTING.md, and finding 5 in the `features.md` row. None of them changed a decided number.
- **For `risk-officer`:** finding 8 (the whole range is past the Steady budget), with the app row as now worded
  (finding 5).

## Record

- **Audited:**
  - amendment run 1, 2026-12-08 from 04:18:52 to 04:38:31 UTC, commit `c7cd497`, config hash `d75775c6…`, snapshot
    `6914f1d7a5c206c8`;
  - its outputs in `results/buy-the-dip/run1/` (read only), the tracked `RUNLOG.jsonl`, and `run1/decision.json` and
    `run1/runs.csv`;
  - the draft `run1/RESULTS.md`, and the lead's uncommitted changes to the README, the PLAN.md section 16 row and
    the `docs/app/features.md` row;
  - after the audit, the lead's revision of all of these, and the TESTING.md section 3 entry for `c7cd497`.
- **My recompute:**
  - my own ladder, twins, caps, limit fix, dollar wallet and costs, run over all 90,628 runs;
  - my own statement of D1-D3, run on my runs and on the run's;
  - the lab's engine on all 90,628 runs, checked against my book;
  - 300 tamper cases and 6 touch-the-present cases on the lab's `dip_buy`;
  - every table cell and the prose claims of the draft, checked against the outputs;
  - for findings 2 and 3: the kept legs, the Q14 legs and the wallet right after each ladder buy fill, all counted
    with my own book.
- **Bars read:** only through guards that refuse a request or a close after 2023-01-01 00:00 UTC.
  - My loads, and the one by the lead's stray import (finding 10), each asked for BTC and ETH on Kraken and Binance,
    ending 2023-01-01. The engine check and the tamper check loaded through their own guards.
  - No validate or test bar was requested or received.
- **Tier logs read:** the full tier, the deep profile, ruff and the tree state on `c7cd497` (session scratchpad,
  `tiers2/`).
- **Revised 2026-12-08, after a fact-check of this file.** It found three wording points. I reproduced each with my own
  code before changing anything:
  - the kept amount's gap (8.7e-12 USD) was not "within 1.5e-13", and G's largest gap is 1.54e-13 (the result and
    section 2);
  - finding 2 leaves out the fills of orders decided at a window's first close, not fills on a first row (there are
    none);
  - the default's leg sizes in section 3 and item 13 are its dip runs' only.

  The rechecks read no new bar: they reused my guarded load. No verdict and no decided number moved.
- **Written:** this file only, plus scratch scripts in the session scratchpad (`run1audit/`).
- **Not changed:** code, tests, `config/`, `results/`, run 0's RESULTS.md, AUDIT.md, `decision.json`, `runs.csv` and
  RUNLOG lines, and the draft.
- **Validate-window looks used for buy-the-dip: 0.** The test window was not read.
