# guard-mix-stocks (study S3): pre-registration

**Status: FROZEN 2026-12-15** after the owner's answers to section 13 ("Yes to all four";
[reports/director/2026-12-15-owner-answers-guard-mix-stocks.md](../../reports/director/2026-12-15-owner-answers-guard-mix-stocks.md),
amendment M1 in section 14). Written before any return of this study
was computed. Author: quant-researcher role (the lead session, directly, to save tokens). Phase 0:
[docs/stocks/phase-0.md](../../docs/stocks/phase-0.md), section 8, S3 (the level mixes with the winners of S1 and S2).

## In plain words

S2's drop guard on an all-stock portfolio cut the big crashes but gave up 3 points of return a year. On a 60% stock,
40% T-bill mix (one of the calmer Osprey levels), the same guard looked better: it kept the return of a plain 60/40 mix
within half a point, beat it per unit of risk and halved its worst falls. **That 60% number was already seen** (S2
reported it, not as a test), so S3 re-runs the guard at 60% as its own study, with the full search and luck checks,
and lets the five unread years 2015-2019 decide.

## 1. Question and hypothesis

- **Question:** at the Balanced level (60% stocks, 40% T-bills), does S2's drop guard pass phase 0's gates G1-G8
  against the level's plain mix (60/40, rebalanced monthly), and does it hold up on 2015-2019?
- **H1:** G1-G8, PBO and the plateau hold over 1993-2014, and over 2015-2019 the guard is not behind the plain 60/40
  by more than G2's 1 point a year, with no new failure.
- **H0:** the 1993-2014 result is S2's seen number again, and random timing with the same sales does as well (G6), or
  the edge vanishes on 2015-2019.

## 2. Prior looks (disclosure; hard rule 5)

1. **S2 run 0 (2026-12-15), the same data and years:** at w = 0.6 with S2's fold settings (searched at w = 1.0), G1,
   G2 and G3 held against the plain 60/40 (6.8% vs 7.1% a year, Sharpe 0.93 vs 0.68, worst fall 17% vs 36%). G6 (luck)
   was not computed at 0.6. This study exists because of that number, so its 1993-2014 result is **not a clean first
   look**; hence section 9.
2. **S1 run 1** (trend switch, 1926-2014) and the scouting look of 2026-12-14 (every year 1926-2026, which found drop
   guards alone weak at 100% stocks).
3. **Unopened:** the validate years 2015-2019 (kept for S2 by the owner; S2 did not earn its look). The test years
   2020+ were seen by the scout only.

## 3. Data

As S2: `MKT` and `TBILL` from Kenneth French, close-only, 1976 on, snapshot `d5c95c2ed84803df`. Search 1976-2014,
walk-forward test blocks 1993-97, 1998-2002, 2003-07, 2008-12, 2013-14.

## 4. The rule

S2's rule (`lab/runner/dropguard.py`, unchanged) with the plain mix fixed at **w = 0.6** stocks, 0.4 T-bills: sell
stocks to 0.6 (1 - f) when the mix's pre-cost value is X below its high; buy back to 0.6 at a month end when the
market closes above its L-day average by b; month-end drift beyond 5 points.

## 5. Free settings (4) and the box

**S2's box, unchanged** (X 0.05-0.25, f 0.25-1.0, L 50-300, b 0-0.05). S2's fold choices sat near the bottom of X;
the box is not widened, so no setting is chosen because of S2's results (question 3).

## 6. Rivals

- **B1, the level's plain mix:** 60/40, rebalanced at month ends beyond 5 points (phase 0, "the level's plain mix").
- **B2, the average-exposure mix:** a plain mix at S's whole-span average stock share. B2' (the earlier years'
  average) reported.
- **B3, random timing:** S's stock-share path rotated, 1,000 draws on NautilusTrader, offsets at least 252 rows.
- **B4, buy-and-hold the market** (100% stocks), reported.

## 7. Gates

Phase 0's G1-G8, PBO <= 0.25 and the plateau, measured against B1 = the plain 60/40:

- **G1:** worst fall in 2000-02 and in 2008-09 at most two-thirds of the plain 60/40's.
- **G2:** yearly return at most 1 point below the plain 60/40's.
- **G3:** Sharpe at least B1's and B2's.
- **G4:** Monte Carlo 95th-percentile worst fall within **Balanced's budget, 30%** (placeholder, owner 2026-12-12).
- **G5-G8** as S2 (G5 re-sold within 30 days <= 25%; G6 random-timing p <= 0.05 and strict DSR >= 0.95, counting
  S2's 3,247 trials as well, since this study is a re-run of S2's rule; G7 without the best two years; G8 doubled
  costs).
- **Regimes:** computed and reported, not gated, unless the owner rules otherwise (question 4).

## 8. Method

As S2 (its PLAN sections 6-12 and M2), with w = 0.6 everywhere: two seeds (0, 7), N = 200 trials per study, the final
study on 1976-2014 (seed 99,000), the stable-region pick for theta_final, S on NautilusTrader equal to the reference
to 1e-9, costs from `config/costs_stocks.yaml`, every trial logged. The script is S2's with w as a fixed setting
(`research/guard-mix-stocks/run.py`), with its own tests.

## 9. The validate look (2015-2019): what decides

Because section 2's look makes 1993-2014 partly known, **the verdict needs both**:

1. **Train verdict CANDIDATE** on 1993-2014 (every gate of section 7 holds; regimes per question 4); then
2. **One validate look:** theta_final (fixed, no search) over 2015-01-01 .. 2019-12-31, with B1 and B2 on the same
   rows. It holds if (a) its yearly return is at most 1 point below the plain 60/40's, (b) its Sharpe is at least
   B1's, and (c) its worst fall is no deeper than the plain 60/40's. 2018's fourth-quarter fall (about 20% for the
   market) is reported.

If the train verdict is not CANDIDATE, the look is not taken and 2015-2019 stay unread. If it is, the look runs once
and the years are spent for every later stock study on this idea. Test window (2020+, holding the 2020 and 2022 falls
of G1): opened once by backtest-auditor, only after both pass.

## 10. Stops

As S2: a bar after 2014-12-31 before the look, Nautilus vs reference above 1e-9, a hashed file changing, a dirty tree.

## 11. Cost

About 200-300k tokens: the script is S2's with one setting fixed, the run takes minutes.

## 13. Owner questions (to answer before the plan freezes)

1. **Level.** Test the guard at Balanced (60% stocks) only, judged against a plain 60/40? *Recommended: yes.* Other
   levels (40%, 80%) would each be another study with their own trial count.
2. **The deciding years.** Because S2 already showed the 60% result, let the unread 2015-2019 decide (section 9), and
   spend them if the train verdict passes? *Recommended: yes.* It is the only clean evidence left before the test
   window.
3. **Box.** Keep S2's search box unchanged, even though S2's choices sat near its 5% edge? *Recommended: yes,* so no
   setting is picked from seen results.
4. **Regimes.** Report the regimes check without gating it for long-only stock mixes? *Recommended: yes;* any mix
   holding stocks earns most in bull months, so it cannot pass as written.

## 14. Amendments

- **M1 (2026-12-15, owner; before any S3 return was computed).** Q1-Q4 yes: Balanced (60% stocks) only, against the
  plain 60/40; 2015-2019 decide (section 9) and are spent if the train verdict is CANDIDATE; S2's box unchanged;
  regimes reported, not gated. Details pinned:
  1. **The rule** is `lab/runner/dropguard.drop_guard_60` (`drop_guard` with `stock` fixed at 0.6; tested equal to
     it bit for bit, and on NautilusTrader to 1e-9). The search's four settings are S2's.
  2. **The strict DSR** counts this study's trials and counted runs plus S2 run 0's 3,247 (2,200 search trials and
     1,047 counted runs, its `summary.json`).
  3. **B1** is the plain 60/40; **B2'** starts at 0.6 in its first year; **B4** is the market held whole (reported).
     G8 doubles B1's and B2's costs as S's.
  4. **G4** holds only within Balanced's 30%; the levels within reach are reported.
  5. **Seeds, N, warmup, folds, B3, Monte Carlo, plateau, stops and reruns** as S2's M2 (N = 200, seeds 0 and 7, the
     final study seed 99,000, B3 1,000 draws at least 252 rows from either end).
  6. **The validate look** (section 9) runs `run.py --validate` once, only on a CANDIDATE train verdict; its verdict
     is CANDIDATE only if checks (a)-(c) all hold. The 2018 fourth quarter (2018-10-01 .. 2018-12-31) is reported.
