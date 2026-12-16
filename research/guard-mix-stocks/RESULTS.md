# guard-mix-stocks (S3): run 0 results (2026-12-15)

**Verdict: NOT A CANDIDATE** (mechanical, PLAN section 8). Failed: G6 (strict Deflated Sharpe) and PBO. Held: G1,
G2, G3, G4 (Balanced's 30%), G5, G7, G8, the plateau. Regimes reported, not gated (M1): long-only, it trails in bull
months as expected.

Run 0 on commit `8f5de94`; the full tier (3587 passed, 100% branch coverage) and the deep tier (3569 passed) passed on
it, and the tree was clean at the start (RUNLOG; `summary.json`'s `dirty` flag is read at the end, after the RUNLOG
line was written, as in S2). Data snapshot `d5c95c2ed84803df` (1976 on); S is the walk-forward out-of-sample result
1993-01 .. 2014-12 (5 folds) on NautilusTrader (equal to the reference within 1e-9), costs on. Numbers:
`summary.json`. The validate look (only on CANDIDATE) is not earned: 2015-2019 stay unread.

## In plain words

At 60% stocks the drop guard nearly passed. It did its job and held up against the plain 60/40, but the luck checks
could not rule out that S2's earlier look at this same setting picked a lucky winner:

- **It cut both big crashes:** 2000-02 fell 16% instead of 29% for a plain 60/40; 2008-09 7% instead of 36%. Its
  worst fall over 1993-2014 was 16%; the Monte Carlo 95th-percentile fall is 18%, well inside Balanced's 30%.
- **It kept the return:** 6.93% a year against 7.14% for the plain 60/40 (G2 allows 1 point less), with a better
  Sharpe: 0.98 against 0.68 (60/40) and 0.74 (a plain mix at its own 48% average stock share).
- **Few whipsaws:** about 2 trades a year; 4 of 25 buy-backs were sold again within 30 days (16%).
- **It held without its best two years** (1995, 2013) and with costs doubled.
- **Random timing did not match it:** p = 0.001 (1 in 1,001), well past the 0.05 bar.
- **Why it fails:** counting every setting tried, S2's 3,247 included, the strict Deflated Sharpe is 0.941 against a
  bar of 0.95. PBO (the chance the search picked an overfit winner) is 0.30 against 0.25. A second search seed gave
  a Sharpe of 0.76, not 0.98: the result depends on which search run you take.

## Gates (S, 1993-2014)

| Gate | Value | Needed | |
|---|---|---|---|
| G1 2000-02 worst fall | 16.2% vs 29.3% (0.55) | <= 0.67 | pass |
| G1 2008-09 worst fall | 7.3% vs 35.6% (0.21) | <= 0.67 | pass |
| G2 yearly return | 6.93% vs 7.14% | >= B1 - 1 point | pass |
| G3 Sharpe | 0.975 vs B1 0.679, B2 0.738 | >= both | pass |
| G4 MC 95th-pct worst fall | 18.1% | <= 30% (Balanced) | pass |
| G5 re-sold within 30 days | 16% (4 / 25) | <= 25% | pass |
| G6 random timing p; DSR | 0.001; 0.941 strict (6,494 counted) | <= 0.05; >= 0.95 | FAIL (DSR) |
| G7 without 1995 and 2013 | G1-G3 hold (Sharpe 0.79 vs 0.55 / 0.61) | G1-G3 hold | pass |
| G8 costs doubled | G1-G3 hold (6.83% vs 7.13%; Sharpe 0.96) | G1-G3 hold | pass |
| PBO | 0.295 | <= 0.25 | FAIL |
| Plateau (each setting x0.8 / x1.2) | lowest 0.89 of S's Sharpe | >= 0.70 | pass |
| Regimes (reported, M1) | bull excess -0.80, bear +0.89 | not gated | - |

Other luck readings (not gates): DSR 0.975 with 1,000 raw trials, 0.9997 with the 6.7 effective trials.

## What this means

- The verdict is mechanical and the plan is frozen: no setting, gate or count is changed after this result.
- The near miss is real and so is the caveat: S2 had already shown the guard beating 60/40 at this share over these
  years, so 1993-2014 was not fresh evidence. That is exactly what the strict count was there to price in.
- 2015-2019 stay unread. Any further stock-guard study would need fresh evidence; the only unread years left are
  2015-2019 and the 2020-on test window.

## Settings found

theta_final: drop 5.1%, move 98% of stocks to T-bills, lookback 275 days, band 2.7%. Fold choices: drop 5.0-5.5%,
move 84-95%. Average stock weight 48%; out of most stocks 24% of the time.
