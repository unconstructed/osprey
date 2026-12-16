# drop-guard-stocks (study S2): pre-registration

**Status: FROZEN 2026-12-14** after the owner's answers to section 13 ("Yes to both";
[reports/director/2026-12-14-owner-answers-drop-guard-stocks.md](../../reports/director/2026-12-14-owner-answers-drop-guard-stocks.md),
amendments M1 and M2 in section 14). Written before any return of this study was computed. Author: quant-researcher role
(the lead session, directly, to save tokens). Phase 0: [docs/stocks/phase-0.md](../../docs/stocks/phase-0.md),
section 8, S2.

## In plain words

S1's trend switch cut the slow crashes but switched too often (half its buy-backs were sold again within a month)
and gave up about 2 points of return a year. A **drop guard** acts less often: it does nothing until the mix has
already fallen a set amount (for example 15%) from its own high, then moves part of the stocks to T-bills, and buys
back only when the market's trend turns up again. The question is whether that keeps most of the crash protection
with far fewer trades and less return given up.

## 1. Question and hypothesis

- **Question:** does "sell part f of the stocks when the mix is X below its high; buy back when the market closes
  above its L-day average by a band b" pass phase 0's gates G1-G8?
- **H1:** fewer sales than S1 (G5 holds), G1 on the 2000-02 and 2008-09 falls, and G2/G3 against buy-and-hold and
  the average-exposure mix.
- **H0:** the guard sells after most of a fall is done and buys back late, so it gives up return without cutting
  the worst falls enough; random timing with the same sales does as well.

## 2. Prior looks (disclosure; hard rule 5)

1. **The scouting look of 2026-12-14** (outside the lab, every year 1926-2026 including the validate and test
   windows) tried drop guards at 10/15/20% alone and combined with the trend switch: **"drop guards alone were
   weak"**. That is the outcome this study tests, so its result is not a clean first look. No setting below was
   chosen because of it; the box contains the scout's levels and more.
2. **S1 (trend-switch-stocks) run 1**, on the same data and years: its rule, its whipsaw (49.7% re-sold within 30
   days) and its chosen settings (a daily rule near a 130-day average with a 1% band) are known. The buy-back signal
   here is S1's signal; its box (section 5) is the textbook range, not S1's picks.
3. The validate years 2015-2019 are unopened; the owner kept them for S2 (2026-12-14). The test years 2020+ were
   seen by the scout only.

## 3. Data

`MKT` (the whole US market, dividends reinvested) and `TBILL` (1-month T-bill) from Kenneth French, close-only,
snapshot `0c56759286bb1629`, as S1 (owner, 2026-12-14). **Which years** is question 1 (section 13): the owner's
correction relayed on 2026-12-14 limits the stock studies to **1976 onward**. Under it, the search data are
1976-01-01 .. 2014-12-31 and the walk-forward test blocks 1993-2014; without it, S1's 1926-2014 and 1947-2014.

## 4. The rule

The plain mix is stocks w, T-bills 1 - w (w = 1.0 the headline, 0.6 reported). Let V_t be the book's value at
close t and H_t the highest V since the rule last bought back (or since the start).

- **In:** when V_t <= (1 - X) H_t at a close, order stocks w (1 - f) (state "out").
- **Out:** at a check close c (monthly: the last close of each calendar month) when the market closes above its
  L-day average by the band, S_c > A_c (1 + b), order the plain mix again (state "in"); H restarts at that close's V.
- Orders fill at the next close (close-only data), as in S1. Month-end drift rebalancing beyond 5 points, as S1.
- The guard is checked every close (a fall is acted on when it happens); the buy-back is checked monthly, which is
  the anti-whipsaw choice fixed here rather than searched.

## 5. Free settings (4) and the box

| Setting | Box | Why |
|---|---|---|
| X, fall from the high that triggers a sale | 0.05 .. 0.25 | 10-20% are the usual levels; the box covers them and more |
| f, share of stocks moved out | 0.25 .. 1.0 | as S1 |
| L, buy-back average in trading days | 50 .. 300, integer | as S1 |
| b, buy-back band | 0 .. 0.05 | as S1 |

## 6-12. Method, gates, looks, costs, order of work

As S1's frozen plan (sections 6-12 and M2 there), with the rule of section 4 here: the same walk-forward (expanding
search windows, test blocks of 5 calendar years, N trials from A1, two seeds, a final study for theta_final), the
same rivals (B1 buy-and-hold, B2 the average-exposure mix at S's whole-span average stock share, B2' reported, B3
random timing by rotating S's share path, B4 60/40), the same gates G1-G8 plus PBO and the plateau (X, f, L and b
each x0.8 and x1.2), the same Nautilus re-run of S to 1e-9, the same after-tax estimate (reported), costs from
`config/costs_stocks.yaml` doubled for G8, every run logged, and the same stops. The regimes gate is computed and
reported as in S1 (it fails for any long-only stock rule; the owner has not yet ruled on it). Every search trial of
S1 is not counted here (another rule), but S1 is named in this study's audit as a prior look.

New code: the guard needs the book's value at each close, which `portfolio._simulate` does not hand the decision.
`lab/runner/dropguard.py` keeps a shadow book that repeats the engine's value arithmetic and checks it against the
engine's weights at every close (as `lab/runner/dipbuy.py` does), with tests (TESTING.md section 7, the Nautilus
parity test included). Only Nautilus results count.

Validate look: once, theta_final over 2015-2019, after the train verdict, only on a CANDIDATE verdict (the owner
kept these years for S2). Test window: opened once by backtest-auditor, only on CANDIDATE.

## 13. Owner questions (to answer before the plan freezes)

1. **Years.** Use 1976-2014 for S2's search (test blocks 1993-2014), as the owner's relayed correction of
   2026-12-14 says, and update `config/splits_stocks.yaml` to match? *Recommended: yes.* S1's run 1 (1926-2014)
   stays as it ran, marked as made before the correction.
2. **Drop guard alone.** Test the drop guard on its own here, and leave "drop guard on top of the trend switch" to
   S3 (the Osprey mixes)? *Recommended: yes,* since a combined rule would need more than 4 settings.

## 14. Amendments and details pinned before the freeze

- **M1 (2026-12-14, owner).** Q1 yes: data from 1976 on (snapshot `d5c95c2ed84803df`); search on every close
  1976-01-02 .. 2014-12-31, walk-forward test blocks 1993-97, 1998-2002, 2003-07, 2008-12 and 2013-14 (5 folds,
  each searching from 1976 to its block's start). Q2 yes: the drop guard alone.
- **M2 (2026-12-14, before the freeze; no return computed).** Details pinned:
  1. **The value the guard watches** is the mix's value before costs, chained at each close from the weights the
     engine reports at the previous close and the two assets' close-to-close returns (V_t = V_{t-1} (1 + sum_a
     w_a,t-1 r_a,t), V_0 = 1). Costs are a few basis points a trade, far below a 5-25% trigger, and this keeps the
     decision a plain function of what both engines report, so NautilusTrader runs the same decision. The panel
     must be close-only (open = close), as the French bars are.
  2. **Order of a close's checks:** H_t = max(H, V_t) while "in", then the sale test; while "out", the buy-back test
     at month-end check closes only; H is set to V_t at a buy-back close. A sale and a buy-back cannot fall on one
     close. Then month-end drift (more than 5 points off the target) as S1. Close 0 orders the plain mix.
  3. **Search:** N = 200 trials per study (S1's A1 timing: a full run under 0.4 s), seeds 0 and 7, warmup 400 closes,
     the final study on 1976-2014 (seed 99,000). Objective, B1-B4, G1-G8, PBO, plateau, regimes (reported), MC, the
     strict DSR and the after-tax estimate as S1's M2. B3 offsets at least 252 rows from either end, 1,000 draws.
  4. **G1's falls** inside S's span: 2000-01-01 .. 2002-12-31 and 2007-07-01 .. 2009-06-30 (phase 0). Reported: 1987
     (1987-07-01 .. 1987-12-31) with theta_final over the search years (in-sample).
  5. **G5** counts a buy-back re-sold within 30 days, as S1.
  6. **w = 0.6** reuses the fold settings, reported.
  7. **Stops** as S1 (a bar after 2014-12-31 before the validate look, Nautilus vs reference above 1e-9, a hashed
     file changing). The run is `research/drop-guard-stocks/run.py`, results in `results/drop-guard-stocks/`.
