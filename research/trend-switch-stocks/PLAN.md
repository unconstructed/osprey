# trend-switch-stocks (study S1): pre-registration

**Status: DRAFT, not frozen (2026-12-14).** Written before any return of this study was computed. It freezes when
the owner answers section 13 and the answers are written in as a dated amendment; nothing in sections 4-11 runs
before that. Author: quant-researcher role (the lead session, directly, to save tokens), with risk-officer's
budgets as the owner approved them (config/risk_levels_stocks.yaml). Phase 0: [docs/stocks/phase-0.md](../../docs/stocks/phase-0.md).

## In plain words

The owner wants a way to protect customers' stock gains from the big falls. The best-known candidate is a **trend
switch**: when the US stock market closes below its long average price (for example its 200-day average), move part
of the stocks into T-bills; move back when it closes above again. This study asks whether that really cuts the big
falls, after costs, without giving up too much return, and whether it beats the two honest rivals: simply holding a
calmer mix (less stock, no timing) and the same number of switches at random dates. It uses a century of free US
market data, so it sees many crashes (1929-32, 1937, 1973-74, 1987, 2000-02, 2008-09), not just a few.

## 1. Question and hypothesis

- **Question:** does moving a part f of the stocks to T-bills while the market is below its L-day average (with a
  band b against whipsaw, checked at frequency c) pass phase 0's gates G1-G8?
- **H1:** it cuts the worst fall of each big bear market to at most two thirds of buy-and-hold's (G1), costs at most
  1 point of yearly return (G2), and has a better Sharpe than both buy-and-hold and the average-exposure mix (G3).
- **H0:** any drop protection it shows comes from holding less stock on average, or from luck in where its switches
  fall; random-timing copies with the same switches and time out of the market do as well.

## 2. Prior looks (disclosure; hard rule 5)

1. **A scouting look outside this repo, 2026-12-14** (another Claude session, at the owner's request): a simple daily
   simulator on French market and T-bill returns and a Treasury-yield bond model over **1926-2026 and 1976-2026,
   i.e. every year, including this study's validate (2015-2019) and test (2020+) windows**. It tried a 200-day switch
   moving 50/80/100% of stocks to T-bills, the same with a 2% band, a 10-month monthly version, a drop guard at
   10/15/20% and a combination, on 100% stocks and a 50/40/10 mix, at 0.05% per trade. Broad findings: the switches
   roughly halved the slow bear markets (2000-02, 2008-09, 2022) for about 0.8-1.9 points of yearly return; the
   unbanded daily 200-day rule whipsawed (about 3 sells a year, two thirds of buy-backs sold again within a month),
   the banded and monthly versions much less; nothing helped against 1987-style one-day crashes; drop guards alone
   were weak; random timing did not match the trend rules. **Consequences:** (a) the test window has been seen by a
   scouting look, so its final run is weaker evidence than a clean holdout, and the audit report must say so; (b) no
   setting below was chosen because of that look: the box is the one the literature uses (200 days, 10 months, bands
   0-5%), wide enough to contain every setting the scout tried and more; (c) the validate look (section 9) is
   likewise not clean.
2. The crypto studies trend-steady and protect-gains (phase 0, section 2): the same idea on crypto. Their lessons
   shape the rivals (the average-exposure mix) and G5 (whipsaw), not the box.
3. The data step (snapshot `0c56759286bb1629`, [report](../../reports/data/2026-12-14-stocks-0c56759286bb1629.md))
   read the stored data for counts, gaps and one-day outliers only. No strategy number was computed.

## 3. Data

- `MKT`: the whole US stock market, dividends reinvested (Kenneth French, CRSP value-weighted), daily from
  1926-07-01. `TBILL`: the 1-month T-bill (French's RF). Both close-only bars from `lab.data.stocks`, snapshot
  `0c56759286bb1629`; a decision at close t fills at close t+1 (a full day late: the cautious choice).
- **Substitute, pending the owner (section 13, Q1):** phase 0 names SPY and a T-bill fund for 1993+. This plan uses
  `MKT` and `TBILL` for every year instead (free, one series for the whole century; SPY and the whole market move
  together very closely). If the owner wants funds, the plan is amended before any run.
- Windows (`config/splits_stocks.yaml`): deep 1926-07-01 .. 1992-12-31 and train 1993 .. 2014 are the search data;
  validate 2015 .. 2019 is looked at once (section 9); test 2020+ is opened once by backtest-auditor at sign-off.

## 4. The rule

At each check close t (frequency c), with S_t the market's close and A_t the mean of its last L closes (t included):

- **State "out"** starts when S_t < A_t x (1 - b) while "in"; **state "in"** starts when S_t > A_t x (1 + b) while
  "out". The first L - 1 closes hold the plain mix (state "in").
- Targets: "in" = the plain mix (stocks w, T-bills 1 - w); "out" = stocks w x (1 - f), T-bills the rest.
- An order fills at the next close. Between orders the book drifts; the plain mix is rebalanced to target at each
  month's last check close if a holding is more than 5 points off (the same for the rule and for every benchmark).
- S1's mixes: **w = 1.0** (all stocks, the hardest case) is the headline; w = 0.6 (stocks and T-bills) is reported.
  A bond mix waits for bond data (Q1).

## 5. Free settings (4) and the search box

| Setting | Box | Why |
|---|---|---|
| L, lookback in trading days | 50 .. 300, integer | 200 days is the textbook value; 10 months is about 210 |
| b, band | 0 .. 0.05 | 0 = no band; 2-3% is the usual anti-whipsaw band |
| f, share of stocks moved out | 0.25 .. 1.0 | "what part, at each level" (phase 0, S1) |
| c, check frequency | daily, weekly (Friday), monthly (last trading day) | monthly is the 10-month version |

## 6. Objective, walk-forward and selection

- Objective: the lab's (`lab/search/objective.py`): mean annualised Sharpe over time blocks minus 0.5 x their
  spread, after costs, on each fold's past data.
- Walk-forward: expanding search window from 1926-07-01; test blocks of 5 years from 1947 to 2014 (14 folds; the
  first fold searches 1926-1946). Per fold an Optuna TPE study of N trials (N set by the throughput check A1,
  default 200), seed 1000 x fold. The stitched out-of-sample result **S** (1947-2014) is what the gates judge.
- Final choice theta_final: the stable-region pick (`lab/search/stability.py`) of a final study on 1926-2014.
- Every trial logged (hard rule 8), with the snapshot id, commit and seed.

## 7. Rivals and luck controls (all on NautilusTrader for counted runs; AGENTS.md rule 6)

| Rival | What it is |
|---|---|
| B1 buy-and-hold | The plain mix, no switching |
| B2 average-exposure mix | The plain mix scaled to S's average stock share (definition: Q2) |
| B3 random timing | S's own out-spells moved to random dates: the switch schedule shifted in time by a random offset (circular, so the number of switches and the days out are kept), 1,000 draws, seeded. G6's p = share of draws with Sharpe >= S's (ties count against S) |
| B4 60/40 | 60% stocks, 40% T-bills, monthly rebalance (bonds when Q1 allows) |

## 8. Gates (phase 0 section 5, owner-approved 2026-12-12)

| # | Gate | Measured here |
|---|---|---|
| G1 | Smaller drops | Worst fall at most 2/3 of B1's in each big fall inside S's span: 1973-74, 1987, 2000-02, 2008-09 (phase 0 names 2000-02, 2008-09, 2020, 2022; the last two are test-window only). 1929-32 and 1937-38 are in fold 0's search data and are reported, not gated |
| G2 | Index-like return | Yearly return of S at most 1 point below B1's |
| G3 | Better per risk | Sharpe of S >= B1's and >= B2's |
| G4 | Within budget | Monte Carlo 95th-percentile worst fall (stationary block bootstrap, block 60 days, 10,000 draws, seed 0) of S, reported against each level's budget; the levels it fits are named |
| G5 | No whipsaw | At most 25% of buy-backs followed by a sale within 30 days |
| G6 | Not luck | B3's p <= 0.05, and Deflated Sharpe >= 0.95 counting every trial |
| G7 | Not one lucky year | G1-G3 still hold without the two best calendar years of S |
| G8 | Costs doubled | G1-G3 still hold with `config/costs_stocks.yaml` stressed x2 |

Plus the lab's standing gates where phase 0 keeps them: PBO <= 0.25 over the fold studies, the plateau (each numeric
setting x0.8 and x1.2 keeps >= 70% of S's Sharpe), regimes (no single regime gives most of the profit).

Verdict: **CANDIDATE** when every gate holds, **NOT A CANDIDATE** otherwise (each failure named); a missing number
fails, never passes. Taxes: section 13, Q3.

## 9. Validate and test looks

- Validate (2015-2019): run once, theta_final only, after the train verdict is written; logged in the study
  README. Not a clean look (section 2).
- Test (2020+): opened once by backtest-auditor at sign-off, only on CANDIDATE.

## 10. Costs

`config/costs_stocks.yaml` (placeholders, owner-approved): the default half-spread of 5 bps applies to `MKT` and
`TBILL` (they are not SPY), plus the 0.3 bp sales fee; doubled for G8.

## 11. Order of work and stop rules

1. Owner answers section 13; amendment written; PLAN frozen (its SHA-256 recorded).
2. Build `lab/runner/trendswitch.py` (decision function, plain Python, no Nautilus import; option B) and the study
   script, with tests (TESTING.md section 7: tamper-the-future, hand-built paths, identities with
   `portfolio.scheduled_mix`, parity with the Nautilus runner). Full tier passes on that commit.
3. A1: time one run on each engine; set N so the whole run stays under about 4 CPU-hours.
4. Run 0 (search, S, rivals, gates) on train + deep only. Every run logged. Results, then the audit.
5. Stops: any bar after 2019-12-31 read in steps 3-4; a disagreement between the reference and Nautilus above 1e-9;
   a changed hashed file during a run. A stop is recorded, nothing is reported.

## 12. Known weaknesses

- The test window was seen by the scout (section 2).
- `MKT` is the whole market, not SPY; close-only data fills a full day late (conservative, but not what a customer
  gets).
- 14 folds of 5 years hold few independent bear markets; the DSR and G6 will be strict, which is the intent.

## 13. Owner questions (to answer before the plan freezes)

1. **Data.** Run S1 on the free whole-market index and T-bill returns (1926-2019) instead of SPY and a T-bill fund?
   *Recommended: yes.* The alternatives are pasting SPY through the FMP connector (about 400k tokens, 1993+ only)
   or a paid data plan. Bond funds are not available free either; a bond mix would use a bond return built from
   FRED's 5-year Treasury yield (a stated model, not a fund).
2. **The average-exposure rival (G3).** Phase 0 defines it with each year's own average stock share, which knows
   in advance how much stock the rule held in each crash year, so it partly sees the crashes coming (in the scout it
   beat every rule for that reason alone). Options: (a) the whole-period average share as one fixed weight (as the
   crypto studies did); (b) the average share from earlier years only, updated each year; (c) phase 0 as written.
   *Recommended: (a) as the gate, (b) reported beside it.*
3. **Taxes.** Each switch to T-bills is a sale. Phase 0 section 4 asks for an after-tax estimate with placeholder
   rates. *Recommended: report it (37% on gains held under a year, 20% over, as placeholders), not a gate,* since
   many customers will use tax-free accounts.
