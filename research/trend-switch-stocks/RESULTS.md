# trend-switch-stocks (S1): run 1 results (2026-12-14)

**Verdict: NOT A CANDIDATE** (mechanical, PLAN section 8). Failed: G1, G2, G5, G7, G8, PBO, regimes. Held: G3, G4
(Explorer's budget only), G6, the plateau.

Run 1 (amendment M3, after run 0 crashed on engine bug #93) on commit `f603369`, full and deep tiers passed on it
(3552 and 3534). Data snapshot `0c56759286bb1629` (French market and T-bills), deep + train years only
(1926-07-01 .. 2014-12-31); S is the walk-forward out-of-sample result 1947-01 .. 2014-12, on NautilusTrader (equal to
the reference within 1e-9), costs on. Numbers: `summary.json`. Validate and test windows: not opened.

## In plain words

The switch does what the scout said on the slow bear markets, and it is not luck, but it fails the lab's bar:

- **It cut the slow crashes:** 2008-09 fell 13% instead of 55%; 1973-74 10% instead of 48%. **But not 2000-02:**
  37% instead of 49% (the gate needs two thirds or better, 33%), and 1987 still 16% instead of 33%.
- **It cost too much return:** 9.2% a year against 11.1% for holding the market (the gate allows 1 point).
- **It whipsaws:** about 6 switches a year, and half of its buy-backs (98 of 197) were sold again within 30 days
  (the gate allows a quarter). The search kept choosing a fast daily rule (about a 130-day average, a 1% band),
  not the textbook 200-day or monthly version.
- **Not luck:** random timing with the same switches and time out of the market did worse (p = 0.004); Deflated
  Sharpe 1.00 counting all 12,700 trials. Its return per unit of risk (Sharpe 0.95) beat holding (0.79) and the
  calmer plain mix holding its 72% average stock share (0.91), so the timing adds something; but a plain 60/40
  stock/T-bill mix had a Sharpe of 0.99 with a 36% worst fall, with no timing at all.
- **Taxes would hurt a lot:** with placeholder rates, a taxable account kept 266x its money against 1,028x for
  buy-and-hold over 1947-2014 (before tax 398x against 1,285x).

## Gates (S, 1947-2014)

| Gate | Value | Needed | |
|---|---|---|---|
| G1 2000-02 worst fall | 37.3% vs 49.4% (0.75) | <= 0.67 | FAIL |
| G1 2008-09 worst fall | 13.2% vs 54.6% (0.24) | <= 0.67 | pass |
| G2 yearly return | 9.21% vs 11.08% | >= B1 - 1 point | FAIL |
| G3 Sharpe | 0.948 vs B1 0.786, B2 0.914 | >= both | pass |
| G4 MC 95th-pct worst fall | 41.6% | within a budget | Explorer (50%) only |
| G5 re-sold within 30 days | 49.7% (98 / 197) | <= 25% | FAIL |
| G6 random timing p; DSR | 0.004; 1.00 (12,700 trials) | <= 0.05; >= 0.95 | pass |
| G7 without 1954 and 1958 | G1 and G2 still fail | G1-G3 hold | FAIL |
| G8 costs doubled | G1, G2 and G3 fail (Sharpe 0.900 < B2 0.914) | G1-G3 hold | FAIL |
| PBO (mean over 14 folds) | 0.48 | <= 0.25 | FAIL |
| Plateau (each setting x0.8, x1.2) | worst 0.945 / 0.948 | >= 70% | pass |
| Regimes | bull months give 186% of S's log return (B1: 218%) | <= 50% | FAIL (as PLAN M2.10 expected for any long-only stock rule) |

## Reported, not gated

- Worst falls, S / buy-and-hold / B2: 1973-74 9.9% / 48.2% / 34.1%; 1987 15.8% / 33.1% / 24.3%; worst over the
  whole span 42.1% / 54.6% / 41.4%.
- Deep years, theta_final in-sample (not evidence): 1929-32 30% vs 84%; 1937-38 14% vs 51%.
- Time out of stocks 29%; average stock weight 72%; B2' (earlier years' average) Sharpe 0.90.
- w = 0.6 (60% stocks): Sharpe 1.21 vs its plain mix 0.99, worst fall 25%; G1 2000-02 still fails (0.70), G2 fails
  (7.4% vs 8.7%).
- Seed 7 (fragility): Sharpe 0.986, the same kind of settings (daily, about 130 days, about a 1% band).
- theta_final: daily checks, 144-day average, 1.2% band, 94% of stocks moved out.

## Caveats

The scouting look of 2026-12-14 had seen every year (PLAN section 2). `MKT` is the whole US market, not SPY; close-only
data fills a day late. The fold settings sit near the box's middle on lookback and at its top on `move`.
