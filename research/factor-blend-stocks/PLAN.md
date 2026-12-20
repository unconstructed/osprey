# factor-blend-stocks (phase 0 study S6, with free data): pre-registration

**Status: FROZEN 2026-12-20 (amendment M1).** Written before any factor return was loaded or computed: only the
file list of the data library was read, to name the files in section 3, and then the files' header lines (M1).
Author: the lead session in the quant-researcher role, directly, to save tokens. Phase 0:
[docs/stocks/phase-0.md](../../docs/stocks/phase-0.md), section 5 (satellite strategies) and section 8 (S6+, which
expected paid data; this study uses free portfolio data instead).

## In plain words

Stock quants mostly do not time the market. They choose **which** stocks to hold, using a few well-tested signals
called factors:

- **Value:** cheap companies (a low share price compared with what the company owns).
- **Momentum:** companies whose shares rose most over the past year.
- **Profitability (quality):** companies that earn the most on what they own.

Each factor has long dry spells, and value and momentum tend to have theirs at different times, so the pros blend
them. This study holds the three in equal thirds and asks one question: does the blend beat simply holding the whole
market, after fund fees and trading costs?

- **Data:** Kenneth French's free data library, the same data the academic papers use. It is built from every listed
  company, including the ones that later went bust, so it has no survivor bias. Big companies only, which is what
  funds can buy.
- **A fair test:** nothing is tuned. Every number is fixed in this plan before any factor return is loaded.
- **Where it is judged:** US stocks 1993-2014, the years after value and momentum were published. Then developed
  markets outside the US, 1991-2014, which the lab has never looked at by factor. Only if both pass: one look at
  2015-2019, then one final exam on 2020 on.
- **In the app** it would mean three funds (for example iShares VLUE, MTUM and QUAL) in place of the plain stock fund.
- **Honest expectation:** the published record says these factors paid over the long run but less after they were
  published, and US factor funds launched in 2013 have mostly trailed the S&P 500, value funds most. The long
  history may pass; the later years may not.

The lab's earlier stock studies (S1-S3 and the exam) all tested market timing, and all failed. This is the lab's
first test of factors.

## 1. Question and hypothesis

- **Question:** does an equal-weight blend of three long-only big-company factor portfolios (value, momentum,
  profitability), after fund fees and trading costs, pass phase 0's satellite gates against the stock market over US
  1993-2014, and does it hold up in developed markets outside the US over 1991-2014?
- **H1:** every gate and criterion of section 6 holds.
- **H0:** the blend's lead over the market is zero after costs; any lead seen is luck, comes from one factor, or
  comes from a few years.

## 2. Prior looks (disclosure; hard rule 5)

1. **The market has been read for every year.** The US market, T-bills and the developed ex US market were read
   1926-2026 by S1's scout, S1-S3, the exam and the stock mixes. This study's benchmark is that market, so its path is
   known.
2. **The factor portfolios have never been loaded by the lab.** No factor return was computed for this plan.
3. **The published record is known to the planner.** The three premia were found on US data (value: Fama and French
   1992; momentum: Jegadeesh and Titman 1993; profitability: Novy-Marx 2013, and Fama and French 2015 for the
   operating profitability these files use), replicated abroad (Fama and French 2012; Asness, Moskowitz and Pedersen
   2013), and shrank after publication (McLean and Pontiff 2016: returns 58% lower after publication, on average over
   97 published predictors). US factor funds launched in 2013 have mostly trailed the S&P 500. So no window is blind
   to the idea. The study measures our long-only, big-company, after-cost version under rules fixed in advance.
4. **Prior stock trials** on these years (S1-S3's searches and their check runs, the stock mixes' grid) tested
   market timing and mixes, not this strategy. They are summed in amendment P1 before run 0 and a Deflated Sharpe at
   that strict count is reported (section 8).

## 3. Data

Kenneth French's data library (`mba.tuck.dartmouth.edu`, already on `lab/data/stocks.py`'s allow-list; free), daily
files, the value-weighted block of each, percent turned into fractions, stored as close-only total-return bars at
16:00 New York, as `lab/data/stocks.py` stores the market.

| Market | Benchmark M | Value V | Momentum Mo | Profitability P |
|---|---|---|---|---|
| US | `F-F_Research_Data_Factors_daily`: Mkt-RF + RF | `6_Portfolios_2x3_daily`: big, high book-to-market | `6_Portfolios_ME_Prior_12_2_Daily`: big, high prior return | `6_Portfolios_ME_OP_2x3_daily`: big, high operating profitability |
| Developed ex US (in USD) | `Developed_ex_US_3_Factors_Daily`: Mkt-RF + RF | `Developed_ex_US_6_Portfolios_ME_BE-ME_daily`: big, high | `Developed_ex_US_6_Portfolios_ME_Prior_250_20_daily`: big, high | `Developed_ex_US_6_Portfolios_ME_OP_Daily`: big, high |

- The anti-blend (section 5) uses the big, **low** third of the same three files.
- Column names are checked by the reader against a pinned list; a file without them stops the build.
- "Big" and the thirds are French's: in the US, above the NYSE median size, with 30/40/30 breakpoints; abroad, the
  largest companies making up 90% of each region's value. French re-forms value and profitability each June and
  momentum each month. Those are his rules, not ours.
- **Windows** (`config/splits_stocks.yaml`): US from 1976-01-01 (the owner's 50-year limit) to 2014-12-31, with
  1993-2014 as the headline and 1976-1992 reported only. Developed ex US from the first day on which the market and
  all six portfolios have a return, to 2014-12-31. **Run 0 reads no row after 2014-12-31.** The catalog stores
  nothing from the test window (2020 on), as `lab/data/stocks.py` does.
- A snapshot id and each file's SHA-256 are recorded at download, and run 0 records them.
- A day with a return in one series of a market and not in another stops the run. Nothing is filled.

## 4. The rule

- **The blend F:** equal thirds of V, Mo and P. The first buy is at the span's first close. At each month-end close,
  if any sleeve is more than 5 points from one third, all three go back to thirds, filled at the next close (the
  app's mixes do the same; engine `lab/runner/plainmix.py`). There is no timing: F is always fully in stocks.
- **Costs, pinned now:**
  - Inside each sleeve, charged daily in its price as a fund's yearly costs are. US value and profitability: 0.25% a
    year (a 0.15% fund fee, as iShares VLUE and QUAL charge, plus 0.10% for the fund's own trading). US momentum:
    0.55% (0.15% + 0.40%, since it trades more). Abroad: 0.45% and 0.90% (a 0.30% fee, as IVLU, IQLT and IMTM
    charge, plus 0.15% and 0.60%). The market fund: 0.05% a year. Each anti-blend sleeve pays what its mirror
    sleeve pays.
  - Our own trades between sleeves: `config/costs_stocks.yaml` (5 bps half-spread, 0.3 bps on sales).
  - At 2x (G8) both are doubled.
  - The trading parts are rough estimates. The break-even cost (the extra yearly cost that would erase F's lead) is
    reported so that a reader can judge them.
- **Free settings: none.** The three factors, the equal weights, the 5-point band and the costs are fixed here.

## 5. Comparators

All run on NautilusTrader (hard rule 3), with the reference engine (`plainmix.py`) equal to 1e-9 on every run as a
check.

- **M, the market fund:** bought at the first close and held. It is the benchmark, and what the app's mixes hold now.
- **V, Mo and P alone**, each held at 100%: the parts.
- **A, the anti-blend:** equal thirds of big growth companies (low book-to-market), big losers (low momentum) and big
  low-profitability companies, run like F. If A also beats M, F's lead does not come from the signals.
- **F at 2x costs.**

## 6. Gates and criteria

Phase 0's satellite gates (`docs/stocks/phase-0.md` section 5: "return at least SPY's with a worst fall no deeper
than SPY's, plus G4 and G6-G8"), measured on US 1993-2014 against M. Sharpe and worst fall as
`lab/validation/stats.py` and `montecarlo.py` compute them on daily returns, as in S1-S3.

- **G1 return:** F's yearly (compound) return is at least M's.
- **G2 worst fall:** F's worst fall is no deeper than M's.
- **G4 bad stretch:** F's Monte Carlo 95th-percentile worst fall (stationary block bootstrap of daily returns, 10,000
  paths of the span's length, mean block 63 trading days, seed 0) is no deeper than M's by the same measure.
  *Adapted (question 1):* phase 0 checks G4 against a level's budget. A satellite replaces part of a mix's stock
  fund, so if it is no worse than the fund it replaces, no level's budget moves.
- **G6 not luck:**
  - (a) A paired stationary block bootstrap of the daily lead F - M (10,000 resamples, mean block 63, seed 0) gives
    a one-sided p <= 0.05, where p = (1 + the number of resamples whose mean lead is at or below 0) / 10,001.
    *Adapted (question 1):* phase 0's "beats random timing" has nothing to shuffle in a fund that never times the
    market.
  - (b) Deflated Sharpe >= 0.95 on F's daily returns, at section 8's count, with the trial Sharpes of this study's
    five 1x runs in the US (F, V, Mo, P, A).
- **G7 not one lucky year:** G1 and G2 still hold with the two calendar years of F's largest lead over M removed.
- **G8 costs doubled:** G1 and G2 still hold at 2x.
- **R abroad:** on developed ex US, G1, G2 and G6 (a) hold against its own market, at 1x.

Criteria:
- **E1 blending helps:** F's worst stretch behind M (the deepest fall of F's value divided by M's value) is
  shallower than V's, Mo's and P's.
- **E2 the signals point the right way:** F beats A by the same paired bootstrap at p <= 0.05.

**Verdict:** CANDIDATE if every gate and criterion holds; then, and only then, the 2015-2019 look runs (section 7).
NO EDGE if G6 (a) fails or R's bootstrap fails. Otherwise NOT A CANDIDATE. A missing number fails; it never passes.

**Reported, not gated:**
- The same numbers on 1976-1992 (before value and momentum were published), and abroad at 2x.
- Each sleeve's yearly return, Sharpe, worst fall and worst stretch behind M.
- The correlations of the three sleeves' daily leads over M: how much blending diversifies.
- F's lead, year by year.
- Our trades and trading costs a year, and the break-even cost.
- The lead's t-statistic, next to Harvey, Liu and Zhu's bar of 3 for factor claims.
- Deflated Sharpe at the strict count of P1.
- A 60% stocks / 40% T-bills mix with F in place of M (Balanced-like): described only.

## 7. The validate look (2015-2019) and the test window (2020 on)

Only on CANDIDATE. The look runs once, by `run.py --validate`, which is refused without a CANDIDATE run 0 and a clean
tree, and writes its RUNLOG line before any 2015 row is read.

- **V-a:** in the US and abroad, F's yearly return is at most 1 point a year below M's (phase 0's G2 bar).
- **V-b:** in the US and abroad, F's worst fall is no deeper than M's.

HOLDS if both hold; otherwise FAILS and the study stops. After HOLDS, the test window (2020 on) is opened once, by
backtest-auditor at sign-off, with the same two checks. It is then burned for this strategy. Nothing reaches
customers without the owner.

## 8. Trial count

This study's runs: F, V, Mo, P and A at 1x, and F at 2x, in each market: 12 runs. None is chosen from the others,
and all are counted. G6 (b) uses these 12, as AGENTS.md counts trials per strategy. The prior stock trials on these
years (timing rules and mixes on the market series, not this strategy) are summed in amendment P1 before run 0, and
a Deflated Sharpe at that strict count is reported next to G6 (b).

## 9. Stop rules

1. A real run 0 needs a clean tree, the full test tier passed on its commit (hard rule 11), and amendments P1 and A1
   written below.
2. Run 0 runs once (RUNLOG). A rerun needs a dated amendment saying why, written before it runs, and never because
   of an outcome.
3. A row after 2014-12-31 in run 0, or a US row before 1976-01-01, stops it.
4. A file whose SHA-256 is not the snapshot's, or a missing column, stops it.
5. NautilusTrader and the reference engine differing by more than 1e-9 on any run stops it.
6. A crash is recorded in the run's summary and raised; what it wrote stays.
7. A real run refuses when A1's projection is above 60 CPU-minutes.
8. A dry run never writes into `results/factor-blend-stocks/` or the repo.

## 10. Code to build, and its tests (when the owner says yes)

- `lab/data/factors.py`: the reader for section 3's files (the value-weighted block, the pinned column names,
  percent to fractions, the 1976 and test-window guards, the snapshot), with tests on hand-made zips.
- `research/factor-blend-stocks/run.py`: the sleeves' prices net of costs, the runs on NautilusTrader with the
  reference check, the gates, the bootstraps and the summary. Its tests: each gate and criterion at its boundary,
  every reported number recomputed from the stored series, tamper-the-future, the guards, and a synthetic dry run
  end to end.
- The full test tier passes on the commit.

## 11. Known weaknesses

- **Paper portfolios are not funds.** French's thirds hold every big company in them; a real fund holds fewer,
  weights them its own way and pays its own trading (charged here as an estimate).
- **Three funds, not one score.** Pros often score each company on all three signals at once. That needs
  company-level data (paid; BACKLOG item 8). Holding three factor funds is what the app can do.
- **Big companies only.** The market includes small companies and the blend does not. That tilt alone can help or
  hurt over a span.
- **Long-only keeps only part of each premium.** The published numbers buy the top third and sell the bottom third
  short; we only buy.
- **Taxes** on the rebalancing sales are not modelled (they are few at a 5-point band).
- **Not blind** (section 2).

## 12. Order of work

1. The owner's yes to this plan and its question (amendment M1 freezes it).
2. Build and test the code on synthetic data.
3. Download the files and record the snapshot.
4. Amendments P1 (prior trials) and A1 (timing).
5. The full test tier on the commit.
6. Run 0, RESULTS.md in plain words, and one backtest-auditor audit.
7. Only on CANDIDATE: the validate look.

## 13. Owner question (to answer before the plan freezes)

1. Accept section 6's two adaptations of phase 0's satellite gates: G4 judged against the market's own bad stretch,
   and G6's luck check by a paired bootstrap against the market in place of random timing? **Recommended: yes.** A
   fund that never times the market has no timing to shuffle, and a satellite no riskier than the fund it replaces
   moves no level's budget.

## Sources

- Kenneth R. French, Data Library: https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html
- Fama and French (1992), "The Cross-Section of Expected Stock Returns", Journal of Finance.
- Jegadeesh and Titman (1993), "Returns to Buying Winners and Selling Losers", Journal of Finance.
- Novy-Marx (2013), "The Other Side of Value: The Gross Profitability Premium", Journal of Financial Economics.
- Fama and French (2015), "A Five-Factor Asset Pricing Model", Journal of Financial Economics.
- Fama and French (2012), "Size, Value, and Momentum in International Stock Returns", Journal of Financial Economics.
- Asness, Moskowitz and Pedersen (2013), "Value and Momentum Everywhere", Journal of Finance.
- McLean and Pontiff (2016), "Does Academic Research Destroy Stock Return Predictability?", Journal of Finance:
  https://ivey.uwo.ca/media/3775549/pontiff.pdf
- Harvey, Liu and Zhu (2016), "... and the Cross-Section of Expected Returns", Review of Financial Studies.

## Amendments (dated rows, appended)

- **M1 (2026-12-20, freeze).** The owner said yes to this plan and to section 13's question ("yes", 2026-12-20,
  10:48 New York): section 6's two adaptations are accepted (G4 against the market's own Monte Carlo bad stretch;
  G6 (a) by a paired bootstrap against the market), and the plan is frozen. To pin the column names, the eight
  files were downloaded once and only their text lines were read (titles, column headers), with each block's row
  count and first and last date. No return was read or computed. What they show: every file's first block is the
  value-weighted one, though the US profitability file titles it "Monthly" over daily rows; abroad, French names
  operating profitability "BO" (`SMALL LoBO` .. `BIG HiBO`); missing values are -99.99 or -999; the developed
  market and the value and profitability files start 1990-07-02 and the developed momentum file 1990-11-01, so the
  developed span starts no earlier than 1990-11-01 (the plain words' "1991" was approximate).
- **R1 (2026-12-20, readings, before any return was loaded).**
  (a) The reader takes each 6-portfolio file's first block, whose title must say "Value Weighted", and checks its
  header against the names above (US and abroad value: `SMALL LoBM, ME1 BM2, SMALL HiBM, BIG LoBM, ME2 BM2, BIG
  HiBM`; momentum: the same with `PRIOR`; US profitability `OP`; abroad `BO`). -99.99 and -999 become missing
  values and are counted, never filled; a row that does not read is dropped and counted.
  (b) The sleeve costs: each row's return becomes (1 + r)(1 - c)^(d / 365.25) - 1, with c the yearly cost and d
  the calendar days since the stored table's previous row (1 for its first row), as a fund's fee accrues by
  calendar day.
  (c) Yearly return: prod(1 + r)^(365.25 / days) - 1 from the span's first to its last close (S1's `cagr`). Worst
  fall: `montecarlo.max_drawdown` of the daily returns. Sharpe (reported only): annualised with the span's own rows
  per calendar year.
  (d) G8 compares F at 2x with M at 1x: the market fund's costs are known, ours are estimates (the stricter
  reading). Abroad at 2x is reported the same way.
  (e) G7: a year's lead is F's compound return in that year minus M's; the two largest leads (ties to the earlier
  year) are removed from both series, and G1 and G2 are recomputed on the rows left, as S1's G7 does.
  (f) The bootstraps use every row of the span (the rows before the first fill have a lead of about 0), with one
  `np.random.default_rng(0)` per bootstrap and `montecarlo.stationary_bootstrap_indices`.
  (g) E1: the worst stretch behind M is `max_drawdown` of the daily returns (1 + r_X) / (1 + r_M) - 1; "shallower"
  is strict.
  (h) The t-statistic is on calendar-month leads (F's month return minus M's): their mean over its standard error
  (ddof 1).
  (i) The 60/40 description: 20% each of V, Mo and P with 40% T-bills, against 60% M with 40% T-bills, the same
  5-point band, T-bills at French's RF with no fee.
  (j) G6 (b): `stats.deflated_sharpe_ratio(F's daily returns, the per-day Sharpes of F, V, Mo, P and A in the US
  at 1x, n_trials=12)`. The 1976-1992 runs and the 60/40 runs describe the same fixed rules on other years or mixes
  and are not counted.
  (k) Trades: the engine's orders and its cost column, per calendar year.
  (l) `run.py --validate` (section 7) is built only if run 0 is CANDIDATE.
- **P1 (2026-12-20, prior stock trials, before run 0).** The trials earlier stock studies ran on these years, from
  their committed `summary.json` files, each counted once:
  S1 trend-switch-stocks 12,700 (11,600 search trials, run 0's 5,800 among them as S1 counted them, plus 1,100
  counted runs);
  S2 drop-guard-stocks 3,247 (2,200 search trials and 1,047 counted runs);
  S3 guard-mix-stocks 3,247 of its own (its 6,494 include S2's 3,247, left out here so they are not counted twice);
  the stock mixes' grids 528 (264 US runs and 264 international runs).
  The guard-mix exam adds none: it ran S3's frozen setting once on 2015-2019, after these years, and chose nothing.
  Prior trials: **19,722**. The strict Deflated Sharpe of section 8 uses 12 + 19,722 = **19,734** trials.
  `run.py`'s `PRIOR_TRIALS` is 19,722. The data snapshot built for this study is `a7080936d54a1963`
  (`reports/data/2026-12-20-factors-a7080936d54a1963.md`: US rows 1976-01-02 to 2019-12-31 with nothing missing;
  developed rows from 1990-07-02, momentum missing on its first 88 rows, through 1990-10-31, as M1 recorded).
- **A1 (2026-12-20, timing, before run 0).** `run.py --time` on synthetic US 1993-2014: 0.32 CPU-seconds a run
  (NautilusTrader and the reference), 0.91 a bootstrap and 1.52 a Monte Carlo; 23 runs, 5 bootstraps and 2 Monte
  Carlos project **0.25 CPU-minutes**, under stop rule 7's 60. `run.py`'s `A1_CPU_MIN` is 0.25.
