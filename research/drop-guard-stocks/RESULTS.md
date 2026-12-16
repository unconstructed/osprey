# drop-guard-stocks (S2): run 0 results (2026-12-15)

**Verdict: NOT A CANDIDATE** (mechanical, PLAN section 8). Failed: G2, G3, G6, G7, G8, PBO, regimes. Held: G1, G4
(Bold and Explorer budgets), G5, the plateau.

Run 0 on commit `6d871a5`; the full tier (3572 passed, 100% branch coverage) and the deep tier (3554 passed) passed on
it, and the tree was clean at the start (RUNLOG). Data snapshot `d5c95c2ed84803df` (French market and T-bills, 1976 on,
owner 2026-12-14); S is the walk-forward out-of-sample result 1993-01 .. 2014-12 (5 folds), on NautilusTrader (equal
to the reference within 1e-9), costs on. Numbers: `summary.json` (its `dirty` flag is read at the end, after the
RUNLOG line was written; the start was clean). Validate and test windows: not opened, so the validate look (only on
CANDIDATE) is not earned and 2015-2019 stay unread.

## In plain words

The drop guard does the job it was built for, the big falls, and trades far less than S1, but it gives up too much
return and its edge over random timing is not clear of luck:

- **It cut both big crashes:** 2000-02 fell 22% instead of 49%; 2008-09 12% instead of 54% (G1 passes both, where S1
  failed 2000-02). Its worst fall over 1993-2014 was 22% against 54% for holding the market.
- **Few whipsaws:** about 4 trades a year, and 8 of 43 buy-backs were sold again within 30 days (19%, the gate allows
  25%; S1 had 50%).
- **It cost too much return:** 6.3% a year against 9.4% for holding (the gate allows 1 point). It sat out of most of
  its stocks 38% of the time.
- **Not better per unit of risk than a plain mix:** Sharpe 0.63 against 0.57 for holding but 0.65 for the plain mix
  holding the same 67% average stock share (G3 fails); a plain 60/40 had 0.68.
- **Luck not ruled out:** random timing with the same trades and time out did as well 9.6% of the time (p = 0.096,
  needs 0.05); Deflated Sharpe 0.75 counting all 3,247 trials (needs 0.95). PBO 0.58 (needs 0.25 or less).

## Gates (S, 1993-2014)

| Gate | Value | Needed | |
|---|---|---|---|
| G1 2000-02 worst fall | 21.8% vs 49.2% (0.44) | <= 0.67 | pass |
| G1 2008-09 worst fall | 12.4% vs 53.9% (0.23) | <= 0.67 | pass |
| G2 yearly return | 6.27% vs 9.37% | >= B1 - 1 point | FAIL |
| G3 Sharpe | 0.634 vs B1 0.575, B2 0.654 | >= both | FAIL |
| G4 MC 95th-pct worst fall | 36.3% | within a budget | Bold (40%), Explorer (50%) |
| G5 re-sold within 30 days | 18.6% (8 / 43) | <= 25% | pass |
| G6 random timing p; DSR | 0.096; 0.75 strict (3,247 trials) | <= 0.05; >= 0.95 | FAIL |
| G7 without 1995 and 2013 | G2 and G3 fail | G1-G3 hold | FAIL |
| G8 costs doubled | G2 and G3 fail (Sharpe 0.608) | G1-G3 hold | FAIL |
| PBO (mean over folds) | 0.58 | <= 0.25 | FAIL |
| Plateau (each setting x0.8, x1.2) | worst 0.566 / 0.634 (89%) | >= 70% | pass |
| Regimes | bull months give most of the return | <= 50% | FAIL (as for any long-only stock rule) |

## Reported, not gated

- w = 0.6 (60% stocks): G1, G2 and G3 all hold against the 60/40 mix: 6.8% a year vs 7.1%, Sharpe 0.93 vs 0.68 (and
  0.74 for its own-share mix), worst fall 17% vs 36%. Not a gate (PLAN M2); a lead for S3, not a result.
- 1987 (deep years, theta_final in-sample, not evidence): 15% vs 33%.
- Seed 7 (fragility): Sharpe 0.73, the same kind of settings (a 5-6% trigger, most stocks moved out).
- theta_final: sell 96% of stocks after an 8.8% fall from the high; buy back at a month end when the market is 1.4%
  above its 234-day average. The folds chose falls of 5.5-8.2%, near the box's bottom (5%).
- After tax (placeholder rates): 3.1x the money against 6.2x for holding over 1993-2014.

## Caveats

The scouting look of 2026-12-14 had seen every year and found drop guards weak (PLAN section 2), and S1's results were
known. `MKT` is the whole US market, not SPY; close-only data fills a day late. The folds sit near the bottom of the
drop range, so a box reaching below 5% might have chosen faster triggers.
