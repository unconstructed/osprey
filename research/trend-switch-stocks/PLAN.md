# trend-switch-stocks (study S1): pre-registration

**Status: FROZEN 2026-12-14** after the owner's answers to section 13 ("yes to all", recorded in
[reports/director/2026-12-14-owner-answers-trend-switch-stocks.md](../../reports/director/2026-12-14-owner-answers-trend-switch-stocks.md)
and amendment M1, section 14). Written before any return of this study was computed. Later changes are dated
amendments in section 14, never edits. Author: quant-researcher role (the lead session, directly, to save tokens), with risk-officer's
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
- **Substitute (owner, 2026-12-14, Q1):** phase 0 names SPY and a T-bill fund for 1993+. This study uses `MKT` and
  `TBILL` for every year instead (free, one series for the whole century; SPY and the whole market move together
  very closely).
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
| B2 average-exposure mix | One fixed stock share for all of S's span: S's average stock weight over its span (owner, Q2 (a)), rebalanced like the plain mix. Reported beside it, not gated: B2' whose share each calendar year is S's average stock weight over all earlier years of S's span (the first year uses the plain mix's) |
| B3 random timing | S's own out-spells moved to random dates: the switch schedule shifted in time by a random offset (circular, so the number of switches and the days out are kept), 1,000 draws, seeded. G6's p = share of draws with Sharpe >= S's (ties count against S) |
| B4 60/40 | 60% stocks, 40% T-bills, monthly rebalance (bonds when Q1 allows) |

## 8. Gates (phase 0 section 5, owner-approved 2026-12-12)

| # | Gate | Measured here |
|---|---|---|
| G1 | Smaller drops | Worst fall (peak to trough inside the window, the window's first close a peak) at most 2/3 of B1's in each of phase 0's big falls inside S's span: 2000-01-01 .. 2002-12-31 and 2007-07-01 .. 2009-06-30. Phase 0's 2020 and 2022 are test-window only and are judged at the test look. Reported, not gated: 1973-01-01 .. 1974-12-31, 1987-07-01 .. 1987-12-31 (S's span), and 1929-09-01 .. 1932-12-31, 1937-01-01 .. 1938-12-31 (rule run with theta_final over the deep years: in-sample) |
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
fails, never passes. Taxes (owner, Q3): an after-tax estimate is reported, never gated: each sale's realised gain
is taxed at 37% when held under 365 days and 20% otherwise (placeholders; first in, first out lots; losses offset
later gains in the same calendar year only), against buy-and-hold taxed once at 20% at the span's end.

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

## 14. Amendments and details pinned before the freeze

- **M1 (2026-12-14, owner).** "Yes to all" to section 13: Q1 the whole-market index and T-bills (section 3);
  Q2 (a) as the gate, (b) reported (section 7, B2 and B2'); Q3 after-tax estimate reported, not gated (section 8).
- **M2 (2026-12-14, before the freeze; no return computed).** Details the draft left open, pinned now:
  1. **Engine and rule.** `lab/runner/trendswitch.py`: a plain-Python decision (option B) on `portfolio._simulate`,
     so `nautilus_portfolio.run` runs the same decision on NautilusTrader. Panel: `MKT` then `TBILL`, close-only
     (fills at the next close). Costs: `StockCosts` from `config/costs_stocks.yaml` (default 5 bps half-spread for
     both, 0.3 bp sales fee), capital 10,000 USD.
  2. **Orders.** At close t the rule's stock target is s_t = w (state "in") or w (1 - f) ("out"), T-bills 1 - s_t.
     It orders the full target vector when s_t differs from the last ordered target, or at the last close of a
     calendar month (a close whose next row is in another month; the trading calendar is known in advance) when the
     stock weight is more than 0.05 off s_t. Close 0 orders the targets. An order at the last close is not filled.
  3. **Check closes.** daily: every close; weekly: the last close of each ISO week; monthly: the last close of each
     calendar month. The state changes only at check closes; A_t uses the last L closes, every close counted.
  4. **Folds.** Test blocks of whole calendar years: 1947-51, 1952-56, ..., 2007-11, 2012-14 (14 folds, the last
     3 years). Each fold searches every close from 1926-07-01 to its test block's start (expanding). The test run
     starts 400 closes before the block (warmup), as `walk_forward_optimize(warmup=400)`. Search config: N trials
     (A1), 4 blocks, penalty 0.5, 252 periods a year, at least 5 fills, seed 0 (fold i: 1000 i). Searches run on the
     reference engine (scouting, fast); **S is then re-run fold by fold on NautilusTrader** with the chosen
     settings and must equal the reference's out-of-sample returns to 1e-9 (else stop). Every gate reads the
     Nautilus S.
  5. **Second seed.** The whole walk-forward again with seed 7; its S Sharpe and settings are reported (fragility),
     its trials counted; the gates read seed 0.
  6. **theta_final.** A final study on every close 1926-07-01 .. 2014-12-31, seed 99,000; its stable-region pick.
  7. **B3 random timing.** S's per-row stock target path over its span (stitched from the folds) rotated by an
     offset u drawn without replacement from the offsets at least 252 rows from 0 and from the span's length; 1,000
     draws, seed 0; each draw run on NautilusTrader with the order rule of item 2 on the rotated path. p = (1 +
     draws with Sharpe >= S's) / 1,001.
  8. **Trial count for the Deflated Sharpe.** Every search trial of both seeds and the final study, plus every
     counted run (B3's 1,000, the plateau steps, the doubled-cost runs); the trial-Sharpe variance from the search
     trials. PBO: the mean over the 14 seed-0 fold studies (`lab/search/report.py`).
  9. **Plateau.** L, b and f each x0.8 and x1.2 in every fold (L rounded half up, b x0.8 of 0 is 0, f capped at 1.0
     and so marked), the stepped settings run fold by fold on NautilusTrader; each stitched result keeps >= 70% of
     S's Sharpe. c is not stepped.
  10. **Regimes.** Each month of S's span is bull (the market's month return > +2%), bear (< -2%) or sideways. The
      gate, as AGENTS.md words it: no single regime gives more than half of S's total log return. It is computed
      for B1 too. **Known before any run:** a long-only stock rule earns its return in bull months, so B1 and very
      likely S fail this as written; the audit reports it, and the owner decides whether stock gates keep it (phase
      0's G1-G8 have no regime gate of their own). trend-steady's excess version (each regime's excess over B1
      between 0 and half the total excess) is reported beside it.
  11. **G7.** The two best calendar years of S by its own return are removed from every series (S, B1, B2) and
      G1-G3 recomputed on the rest (a G1 window losing all its rows is MISSING, so G7 fails).
  12. **G5.** A buy-back is an order raising the stock target; it whipsaws when an order lowering it follows within
      30 calendar days. Over S's span; share <= 25%.
  13. **Validate look.** theta_final over 2015-01-01 .. 2019-12-31 (400 warmup closes before), once, after the
      train verdict, on NautilusTrader; reported beside B1 and B2 over the same years.
  14. **w = 0.6** reuses every fold's chosen settings (no new search): S, B1, B2 and G1-G5 reported, not gated.
  15. **Stops.** A bar after 2014-12-31 read before the validate look; a Nautilus / reference difference above 1e-9;
      a changed hashed file (the plan, `trendswitch.py`, the study script, the config files) during a run. A stop is
      recorded and nothing is reported.
- **M3 (2026-12-14, after run 0 crashed; no result of run 0 was read).** Run 0 (commit `97fad07`) finished both
  searches and the final study and re-ran S on NautilusTrader (equal to the reference within 1e-9), then crashed in
  the B3 random-timing copies: NautilusTrader refused a fill that would have left the cash account at -1.0e-10 USD.
  The cause is an engine bug, not the rule: the multi-asset runner capped each buy using `Money(cash)`, which
  rounds the exact balance through a float and, for a book of tens of thousands of dollars or more, can round it UP
  by more than the one 1e-12 step it held back (TESTING.md #93; 27 of the 1,000 B3 copies hit it). Fixed in
  `lab/runner/nautilus_portfolio.py` with a regression test. Only the crash's traceback and, for the diagnosis, the
  B3 copies' pass or fail were looked at; no Sharpe, fall or gate value of run 0 was printed or read. **Run 1** reruns
  the whole plan unchanged (same settings, seeds and data) into `results/trend-switch-stocks/run1/`; run 0's 5,800
  logged search trials stay counted in the strict Deflated Sharpe (`prior_run_trials`), as hard rule 8 asks.
