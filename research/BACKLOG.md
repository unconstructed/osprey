# Research backlog (stocks)

Parked by the owner on 2026-12-16: "we are done researching for now". The app launches for alpha with the five
plain stock mixes merged on 2026-12-16 (lab PR #5, app PR #43). Research continues in the background as a
continuous-improvement loop and **never blocks the launch**. The `research-steward` agent
(`.claude/agents/research-steward.md`) works through this list, one item at a time, and comes back with plain-words
suggestions. The owner decides each one.

Status: OPEN (not started), PARKED (waiting for an owner decision), DONE.

## 0. Before acting: check the stock-mixes status against GitHub (owner, 2026-12-16)

The owner saw a contradiction between two sessions' reports and asked for this check first. Facts as checked on
GitHub on 2026-12-16:
- PR #5 (merged) ends at `776b5ca`: the studies and the five mixes on 1990-2026 data.
- The real-fund rerun (`lab/data/funds.py`, `research/stock-mixes/run_funds.py`, RESULTS.md section C,
  `summary_funds.json`, `tests/test_stock_funds.py`) is **finished** but sits only on `claude/trend-switch-stocks`
  at `e966d33`, three commits ahead of the main branch. It is in no PR and not on the main branch.
- Open decision: four of the five mixes are past their bad-stretch budget on real funds (keep, step down, or change
  the budgets). That is item 1.
- The Tiingo key is saved in the Default environment's network settings.

Where an earlier report differed:
- The coordinating session called these results "unfinished". They are finished; only the decision is open.
- Its line "all the studies and results are saved" did not say that the real-fund rerun is on a branch, not on the
  main branch.

## 1. Real-fund check of the five mixes: PARKED, owner decision needed (most urgent)

**What happened:** the five mixes were sized on stand-in data: Treasury-rate bonds and developed-ex-US stocks,
1990-2026. A rerun on real fund prices (Tiingo SPY, VEU then VXUS, BND, BIL, 2007-05 to 2026-12) found four levels
past their drawdown budget on the bad-stretch measure (Monte Carlo 1 in 20):

| Level | Budget | Bad stretch, real funds | Bad stretch, stand-ins |
|---|---|---|---|
| Cash-first | 10% | 9.6% | 8.9% |
| Steady | 20% | 23.2% | 19.5% |
| Balanced | 30% | 32.8% | 26.9% |
| Bold | 40% | 44.7% | 37.9% |
| Explorer | 50% | 50.4% | 44.8% |

Every real fall (2008-09, 2020, 2022) stayed within its budget. The main cause is bonds: BND gained about 7% in
2008, against about 20% for the Treasury stand-in.

**Where it is:** `research/stock-mixes/RESULTS.md` section C, on branch `claude/trend-switch-stocks` (commits
13c29d7, 08a1079 and e966d33; **not merged**). Nothing was changed in the app.

**The owner's choice (not made yet):**
- (a) Step each mix down a notch (less stock) until it fits on real funds.
- (b) Keep the mixes and raise the budgets.
- (c) Judge the mixes by their real falls instead of the bad-stretch measure.

The steward's suggestion was (a): customers hold the real funds, and the goal is protection from big dips.

**Then:** the app's card figures still come from the stand-in data. Once the owner chooses, switch them to real-fund
figures (an app change in `unconstructed/osprey-platform`, with its own PR).

## 2. Final drawdown budgets: OPEN, owner decision

The stock budgets (10/20/30/40/50%) are placeholders. Show the owner, per level, how much yearly return each budget
costs, then ask them to set the real ones. Do this together with item 1.

## 3. Emerging markets: OPEN

VXUS holds emerging markets; the international stand-in (French developed ex-US, from 1990) does not. Find a free
series, or use real VXUS/VEU history (from 2007), and measure the difference.

## 4. The 70/30 US/international split: OPEN

The app's split of the stock part was taken as given and never tested. Test a small pre-registered set of splits.

## 5. Bond duration and 2022: OPEN

A BND-like, shorter-duration bond series in place of the 10-year Treasury stand-in for the long history. Partly
covered by item 1's real-fund run.

## 6. Taxes and measured costs: OPEN

- The after-tax view of rebalancing sales for taxable accounts.
- Replace the placeholder stock costs (`config/costs_stocks.yaml`) with measured ones (data-engineer).

## 7. Gain protection, a new idea: OPEN, low priority

Nothing passed. The trend switch (S1), the drop guards (S2, S3) and the one-time exam of the 60/40 guard all
failed: `research/trend-switch-stocks`, `drop-guard-stocks`, `guard-mix-stocks` and `guard-mix-exam`.

**Every year to 2026 has now been read.** A new idea needs fresh evidence:
- data from 2027 on, as it arrives (forward or paper test, pre-registered now); or
- an independent market that was not looked at (for example, international stocks), pre-registered first.

Ideas noted, not tested on stocks: volatility targeting; a banded or monthly trend switch on a lower-stock mix.

## 8. Satellite strategies: OPEN, needs the owner's OK for paid data

Phase-0 study S6+ (single-stock momentum, quality, value, low volatility) needs a survivorship-free dataset, which
costs money (AGENTS.md hard rule 10).

## Ideas from outside sources (owner, 2026-12-16)

The `research-steward` adds ideas here from its scouting of reputable sources. An idea listed here is not evidence
and is not tested. It becomes a numbered item only when the owner picks it.

Each idea gets:
- **Name and one-line idea.**
- **Source:** authors, title, year and link; peer-reviewed or working paper.
- **What it claims:** the effect, the market and the years.
- **Evidence quality:** replicated by others? Out of sample, or after publication? How many years and markets?
- **Fit for Osprey:** spot only, which risk level, trades a year, costs and taxes, data we could get free.
- **Why it might fail.**
- **Rough cost to test** in tokens, and whether it needs fresh data (every year to 2026 has been read).

Round 1 (2026-12-16, research-steward). Each source below was opened and read (abstract or summary page; the
Cederburg et al. paper and the Vanguard paper in full PDF). The first try was blocked by the network; the owner then
allowed the research sites. Ranked best first.

### A. Threshold rebalancing (rebalance only past a band, not on a calendar)
- **Idea:** check often, but trade only when a fund drifts past a set band, and trade back only to the band's edge.
- **Source:** Zhang, Ahluwalia, Daga and Zi, "The rebalancing edge: Optimizing target-date fund rebalancing through
  threshold-based strategies", Vanguard research, December 2024 (asset-manager research, not peer-reviewed):
  https://corporate.vanguard.com/content/dam/corp/research/pdf/the_rebalancing_edge_optimizing_target_date_fund_rebalancing_through_threshold_based_strategies.pdf
- **What it claims:** for a 60/40 mix, threshold rebalancing beats monthly by about 15-25 bps a year and quarterly by
  about 5-10 bps, mostly from lower trading costs, and keeps the mix closer to target. These are expected values
  from Vanguard's own model, not a backtest.
- **Evidence quality:** one firm's model; the gain is mostly saved costs. No out-of-sample claim.
- **Fit for Osprey:** very good. The live mixes already check monthly with a 5-point band; this asks whether the band
  width and "trade back to the edge, not to target" would cut trades and taxable sales. Spot only, all levels.
  Data: the plain-mix engine and the real-fund prices already in hand.
- **Why it might fail:** our trading costs are already small, so the gain may be a few bps. Taxes matter more than
  costs here, and the paper does not model them.
- **Rough cost to test:** about 150-250k tokens, as a self-directed tool study (no edge claim, describes trades,
  sales and drift for a few pre-registered bands). Every year to 2026 has been read; this picks a setting, not an edge.

### B. A low-volatility stock fund as part of the stock sleeve
- **Idea:** hold some of the stock share in low-volatility stocks (a minimum-volatility index fund).
- **Source:** Blitz and van Vliet, "The Volatility Effect: Lower Risk without Lower Return", ERIM report, 2007, later
  in the Journal of Portfolio Management (peer-reviewed): https://repub.eur.nl/pub/10460
- **What it claims:** low-volatility stocks earned high risk-adjusted returns; a 12% a year alpha spread between
  low- and high-volatility deciles worldwide, 1986-2006, also in the US, Europe and Japan separately, not explained
  by value or size.
- **Evidence quality:** an old, widely replicated anomaly across markets. The years since 2007 are after
  publication, but the 12% is a long-short spread; a long-only fund keeps only part of it.
- **Fit for Osprey:** good. It aims straight at smaller drops at a similar return; spot only; one extra fund
  (for example a minimum-volatility ETF; its history is short). For a long US history, check whether Ken French's
  free data library (`mba.tuck.dartmouth.edu`, already allowed) has portfolios sorted by volatility (not checked).
- **Why it might fail:** the fund tilts to a few sectors and falls behind in strong rallies; the long-only gain may
  be small after the fund's fee; interest-rate sensitivity in 2022.
- **Rough cost to test:** about 200-300k tokens (a new data reader for the French variance portfolios and a
  pre-registered mix study). Every year to 2026 has been read.

### C. Tax-loss harvesting for taxable accounts
- **Idea:** when a fund is below what was paid for it, sell it and buy a similar (not identical) fund, to book a
  tax loss while keeping the market exposure.
- **Source:** Chaudhuri, Burnham and Lo, "An Empirical Evaluation of Tax-Loss-Harvesting Alpha", Financial Analysts
  Journal, 2020 (peer-reviewed; open copy on MIT DSpace): https://dspace.mit.edu/handle/1721.1/135992
- **What it claims:** on the 500 largest US stocks, 1926-2018, at 15% and 35% tax rates, a tax alpha of 1.08% a
  year before trading costs, 0.82% under the wash-sale rule.
- **Evidence quality:** long US history, one market, built on single stocks. Fund-level harvesting, which Osprey
  would do, has fewer losses to book, so expect less.
- **Fit for Osprey:** good for taxable accounts (backlog item 6). It changes no mix, only which fund is held. It
  needs lot-by-lot cost tracking and a pair fund for each holding. Data: Tiingo fund prices, already in hand.
- **Why it might fail:** the gain is a tax deferral, not extra return; it depends on each customer's tax rate; wash
  sales across a customer's other accounts; tax law varies by country.
- **Rough cost to test:** about 300-500k tokens (a lot-tracking engine and tests). Needs owner input on tax rates.

### D. Volatility-managed stock exposure (less stock when volatility is high)
- **Idea:** scale the stock share down after volatile months and back up after calm ones.
- **Source:** Moreira and Muir, "Volatility Managed Portfolios", NBER working paper 22208, 2016 (later in the
  Journal of Finance): https://www.nber.org/papers/w22208. Counter-evidence: Cederburg, O'Doherty, Wang and Yan,
  "On the performance of volatility-managed portfolios", Journal of Financial Economics, 2020:
  https://www.lehigh.edu/~xuy219/research/COWY.pdf
- **What it claims:** Moreira and Muir report higher Sharpe ratios for the market and several factors, taking less
  risk in crises. Cederburg et al. (103 strategies) find that versions an investor could have run in real time
  generally did worse than just holding.
- **Evidence quality:** contested; the out-of-sample check by independent authors is negative.
- **Fit for Osprey:** spot only, but it trades often and makes taxable sales.
- **Overlap:** the lab's vol-steady and downvol-steady (crypto) found no edge, and backlog item 7 lists it as untested
  on stocks. **Not recommended** without fresh data (2027 on).
- **Rough cost to test:** about 250-400k tokens, and only on data from 2027 on.

### E. Trend following over a very long history
- **Idea:** follow trends across markets; claimed to work over more than a century.
- **Source:** AQR Capital Management, "A Century of Evidence on Trend-Following Investing" (journal-article page):
  https://www.aqr.com/Insights/Research/Journal-Article/A-Century-of-Evidence-on-Trend-Following-Investing
- **What it claims:** a trend strategy simulated back to 1880 did well across many economic conditions, not a fluke
  of a few decades (from the page's summary; the full text was not opened).
- **Evidence quality:** long history, but run by a firm that sells trend funds; it is a multi-market futures
  strategy.
- **Fit for Osprey:** poor. The paper's version goes short and uses futures, which the hard rules forbid.
- **Overlap:** the long-only stock trend switch (S1) and the drop guards (S2, S3, the exam) all **failed**.
  **Not recommended.**
- **Rough cost to test:** not proposed.

### F. Gold as a diversifier (weak)
- **Idea:** hold a small gold fund next to stocks and bonds.
- **Source:** Erb and Harvey, "The Golden Dilemma", NBER working paper 18706, 2013 (later in the Financial Analysts
  Journal): https://www.nber.org/papers/w18706
- **What it claims:** gold is an unreliable inflation hedge over practical horizons (only over centuries), and when
  its real price was above average, later real returns were below average.
- **Evidence quality:** the source argues *against* the usual case for gold; it is recorded here as a caution.
- **Fit for Osprey:** spot only, one fund, few trades. Gold is taxed as a collectible in US accounts (higher rate).
- **Why it might fail:** no expected return of its own; the paper's valuation warning.
- **Rough cost to test:** about 150k tokens as one more fund in the plain-mix study. Low priority.

## Not research, for reference

- App follow-ups: `docs/stocks-plan.md` in `unconstructed/osprey-platform` (sections 10-12).
- Crypto lab open work: README.md and TESTING.md (milestone 0, 5.4-5.5).
