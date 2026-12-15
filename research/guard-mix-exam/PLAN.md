# guard-mix-exam: pre-registration (frozen by `run.py --freeze`; its SHA-256 is in the RUNLOG)

A one-time final exam of S3's drop guard at 60% stocks (`lab.runner.dropguard.drop_guard_60`) against the plain
60/40 mix (owner, 2026-12-15; `reports/director/2026-12-15-owner-answer-guard-mix-exam.md`). No search: one rule, one
setting, two looks, each run once. This plan is frozen (SHA-256 recorded in the RUNLOG) before any row after
2014-12-31 is read.

## 1. What is already known (disclosure)

- S3 run 0 (`research/guard-mix-stocks/RESULTS.md`), 1993-2014: NOT A CANDIDATE. Strict DSR 0.941 (bar 0.95, counting
  6,494 runs including S2's 3,247), PBO 0.30 (bar 0.25); G1-G5, G7, G8, the plateau and random timing (p 0.001) held.
  A second search seed gave Sharpe 0.76 against the primary seed's 0.98.
- **The scouting look:** an earlier scouting session looked at every year to 2026, 2020-2022 included, with other
  drop-guard settings (at 100% stocks and at 50/40/10) and found drop guards weak there. So the 2020-on years are not
  wholly unseen for this idea; this exam's setting was not chosen from that look.
- **The exception:** the owner opens 2015-2019 and the test window for this rule although S3 was not a CANDIDATE
  (the strongest lead; the only unread years). A pass here is evidence for this one setting, not an approval: the
  route to production (paper accounts, owner, export) is unchanged.

## 2. The rule and its one setting

- Rule: `drop_guard_60` (S2's drop guard with stocks fixed at 60%, T-bills the rest), close-only bars, StockCosts from
  `config/costs_stocks.yaml`, NautilusTrader (the reference engine checked equal to 1e-9).
- **Setting-choice rule:** S3's own pre-registered validate setting, theta_final: the stable-region pick of the
  primary seed's (seed 0) final study, as S3's PLAN section 9 fixed before run 0. Not seed 7's, not a fold's, not an
  average: S3's plan named this one before any result, so choosing it adds no choice after results.
  Values (from `research/guard-mix-stocks/summary.json`): drop 0.05062217848158809, move 0.981741983055157,
  lookback 275, band 0.026586440422796332.
- Warm-up: the rule runs from 1976 so its high and lookback are filled; only the look's rows are scored.

## 3. Data

- No new download. The exam reads the snapshot's own raw French file (`data/raw/stocks/french.zip`, SHA-256
  `22ddbe90…` as recorded in snapshot `d5c95c2ed84803df`, downloaded 2026-12-14), whose last row is 2026-10-30.
  The bars are built as the catalog built them (`lab.data.stock_exam.exam_bars`), and every row the catalog holds
  (1976-2019) must equal the stored bars bit for bit (else stop).
- The test-window guard in `lab/data/stocks.py` stays for every other user; only `exam_bars` reads past it, and the
  script writes each look's start line to the RUNLOG before any row after 2014 is read. Each look reads its own end
  date only (look 1 through 2019-12-31; look 2 through 2026-10-30); a row after it stops the look.
- The rule runs from the first row (1976-01-02) on every look, so its high and its moving average are filled; only
  the look's rows are scored.

## 4. Look 1: validate, 2015-01-01 .. 2019-12-31 (run once)

Calm years with no big crash: mainly a check of cost and whipsaw when nothing goes wrong. Same rows for the rule, B1
(the plain 60/40: S3's B1, `trendswitch.run_shares` at 60%, re-cut at a month end when more than 5 points off) and
B2 (the same at the rule's own average stock share over the look). Holds if all of:
- V-a: yearly return at most 1 point below B1's (G2);
- V-b: Sharpe at least B1's (G3 vs B1);
- V-c: worst fall no deeper than B1's;
- V-d: re-sold within 30 days at most 25% of buy-backs, or no buy-back (G5; a buy-back is an order raising the stock
  target, the order in force when the look opens counted as the earlier one);
- V-e: V-a and V-b still hold with costs doubled (G8).
Reported, not judged: B2, the 2018 fourth quarter, trades a year, time out of stocks, the Monte Carlo 95th-percentile
fall against Balanced's 30%.

**Owner, 2026-12-15:** if look 1 fails, the exam stops and the test window stays unread.

## 5. Look 2: test window, 2020-01-01 .. latest (run once, only if look 1 holds)

The real check of the protection. Holds if all of:
- T-G1: in each crash window, the rule's worst fall is at most 2/3 of B1's: 2020 (2020-01-01 .. 2020-12-31, the Covid
  crash) and 2022 (2022-01-01 .. 2022-12-31);
- T-G2: yearly return at most 1 point below B1's;
- T-G3: Sharpe at least B1's and B2's;
- T-G4: Monte Carlo 95th-percentile worst fall (block 60, 10,000 sims, seed 0) within Balanced's 30%;
- T-G5: re-sold within 30 days at most 25%, or no buy-back (as V-d);
- T-G6: random timing: the rule's share path over the look rotated circularly (1,000 distinct offsets, at least 63
  rows from either end, drawn with seed 0) and run as fixed targets; p = (1 + #{rotated Sharpe >= unrotated}) / 1,001
  <= 0.05 (owner, 2026-12-15). Reported, not judged: the Deflated Sharpe as the PSR of the look's returns against
  the Sharpe expected from luck, with S3's trial-Sharpe variance (1.1414537e-4 per period, S3 seed 0's 1,000
  trials) and N = 6,494 + this look's runs;
- T-G8: T-G1 to T-G3 hold with costs doubled.
Reported, not judged: G7 without the best year (the window is short), the regimes, B4 (the market alone).

## 6. Verdicts

- Look 1: HOLDS or FAILS (V-a .. V-e). Look 2: PASS or FAIL (T-G1 .. T-G8 as listed).
- **Exam passed** only if both hold. Anything MISSING fails. Then the rule may go to `backtest-auditor` and
  `risk-officer` for paper accounts; the owner decides.
- A stop or crash spends the look (it is not rerun). Either way the windows are burned for this rule and its close
  variants, and the result is reported in plain words.

## 7. Order of work

1. Owner answers: done (2026-12-15, "Yes to all four"). 2. The data gate with tests. 3. Build `run.py` and its tests from S3's
validate code. 4. Full and deep tiers pass. 5. Freeze this plan. 6. Look 1, once. 7. Look 2, once (if earned).
