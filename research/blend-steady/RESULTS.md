# blend-steady: run 0 results

**Verdict: NO EDGE.** Run once, 2026-12-20, commit `75872b0` (full tier passed on it: 3,646 tests, 100% branch
coverage of `lab/`), snapshot `849c051a20eea784`, train bars only (tests on 2018-2022, walk-forward from 2017).
Every number below is NautilusTrader, costs on (parity with the reference engine: 1.7e-13). No validate or test bar
was read. Outputs: `results/blend-steady/run0/summary.json` and `oos.parquet`.

## In plain words

The blend did better than holding coins over 2018-2022: it made +259% with a worst fall of 46%, against +18% and a
worst fall of 81% for holding Bitcoin. But it fails the luck checks. Moving its same weekly decisions to random
weeks did as well about 1 time in 8, and against simply holding the same average amount of crypto its lead is not
clearly more than chance (p = 0.15). Almost all of its profit came from bull months. And its three parts turned out
to be nearly the same signal (correlation 0.85-0.97), so blending them added little diversification. It is a
smoother way to hold crypto, not a proven edge.

## Numbers (2018-2022 out of sample, 1,820 days)

| | Return | Worst fall | Sharpe |
|---|---|---|---|
| S, the blend | +259% | -46% | 0.86 |
| S at 2x costs | +216% | -48% | 0.80 |
| X, same average crypto (17% BTC, 19% ETH) | +93% | -47% | 0.59 |
| P1 trend only | +173% | -55% | 0.69 |
| P2 tilt only | +46% | -79% | 0.44 |
| P3 risk sizing only | +119% | -67% | 0.57 |
| B1 hold BTC | +18% | -81% | 0.43 |
| B2 50/50 BTC/USDC, monthly | +55% | -52% | 0.42 |

τ by fold: 0.50 (pinned), 0.80, 0.80, 0.80, 0.40; the final search picks 0.80. About 30 orders a year; costs added up
to 12.5% of the wallet over the five years (sum of per-day costs).

## Gates and criteria

- G1 Sharpe ≥ 1.0: **fail** (0.86). G2 at 2x > 0.5: pass (0.80).
- G3 Deflated Sharpe ≥ 0.95: **fail** (0.000001 at the strict count of 9,747 trials; 0.06 at this study's own 64).
- G4 PBO ≤ 0.25: **fail** (0.65; 0.56 without the all-USDC 2017 rows, audit finding 1).
- G5 plateau: pass (τ steps give Sharpes 0.93 and 0.81, 108% and 94% of S's).
- G6 Monte Carlo 95th-percentile worst fall within 35%: **fail** (71.5%).
- G7 beats B1 and B2: pass.
- G8 regimes: **fail** (bull months 207% of the profit; bear -90%, sideways -18%).
- E1 rotated schedule: **fail** (rank p 0.125 over 207 shifts; needs ≤ 0.05).
- E2 against matched exposure: **fail** (paired bootstrap p 0.15; needs < 0.05).
- E3 beats each part and X: holds. E4: holds.

## Funding check (C1, 2021-2022 only, not gated)

Halving a coin's weight on its 12 "crowded" Mondays lifted the Sharpe over those two years from 0.99 to 1.08.
Too few events and too short a window to mean anything; recorded as a lead only.

## What this tells us

- Trend is the part that carries the result, as in trend-steady; adding tilt and risk sizing on the same two coins
  did not diversify, because all three ride the same crypto cycle.
- A real blend needs signals that are wrong at different times, which two coins cannot give: more assets
  (stocks, bonds, gold) or signal types that are not price trend (funding, carry). That is the honest next step,
  not more tuning of this rule (stop rule: no outcome-driven reruns).

## Audit

`reports/blend-steady/2026-12-20-audit.md`: **PASS** (the run followed the plan as amended and the numbers are
right; NO EDGE stands). Its low findings change no gate; three labels above were corrected from it.
