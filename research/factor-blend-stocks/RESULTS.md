# factor-blend-stocks: run 0 results

**Verdict: NO EDGE** (failed R, the check abroad). Run once, 2026-12-20, commit `7a3d520` (full tier passed on it:
3,676 tests, 100% branch coverage of `lab/`, ruff clean), snapshot `a7080936d54a1963`, rows through 2014-12-31 only
(2015-2019 is stored and was not used: the loader reads the stored file and drops every row after 2014 in memory;
nothing from 2020 on is stored). Every number below is NautilusTrader with
costs on; the reference engine reran every mix and agreed within 1e-9 (stop rule 5). Outputs:
`results/factor-blend-stocks/run0/` (`summary.json`, `series_us.parquet`, `series_deep.parquet`,
`series_dev.parquet`); a byte-identical copy of `summary.json` is `research/factor-blend-stocks/summary.json`.
**Audit: PASS** (`reports/factor-blend-stocks/2026-12-20-audit.md`): the run followed the frozen plan, ran once, and
98 reported numbers recompute from the stored series. Its findings are applied below (see "Audit findings").

## In plain words

This is the first of our studies to pass every US check, but by our own rules it is still NO EDGE. In the US, the
blend of cheap, rising and profitable big companies beat the whole market from 1993 to 2014: 11.3% a year against
9.5%, with the same worst fall (about -54%). It kept a higher return and a matching worst fall with costs doubled and
with its two best years removed, and it passed both luck checks at normal costs (at doubled costs the luck check gives
p = 0.064, just over the bar). It also led in 1976-1992 (16.6% against 14.7%), but those are largely the years the
original value and momentum research was built on, so that is weak extra evidence. And the blending worked the way the
pros say it should: the three parts moved differently (their leads were correlated -0.28 to +0.13), so the blend's worst stretch
behind the market was -13%, against -40% for value alone.

But the rule we fixed in advance also asks for the same result abroad, and there it was too weak. In developed
markets outside the US the blend made 6.5% a year against 5.8%, and a lead that small could be luck about 1 time in
11 (we need better than 1 in 20). With costs doubled the lead abroad disappears. So, by our own rules, this is not a
proven edge, and the 2015-2019 look does not run. Two more warnings point the same way: counting all 19,734 stock
trials the lab has ever run, the luck-adjusted score is 0.87 (0.95 needed), and the US lead shrank after 2008
(it trailed in 2009, 2010 and 2011 and led by under 2.2 points a year in 2012-2014), as research on published
factors predicts.

## Numbers (US, 1993-2014, 5,541 trading days)

| | Return a year | Worst fall | Sharpe | Worst stretch behind M |
|---|---|---|---|---|
| F, the blend (thirds of V, Mo, P) | 11.3% | -54.3% | 0.66 | -13.0% |
| M, the market | 9.5% | -54.6% | 0.58 | 0 |
| V, value (big, cheap) | 10.3% | -68.3% | 0.54 | -39.6% |
| Mo, momentum (big, rising) | 12.0% | -50.3% | 0.68 | -19.0% |
| P, profitability (big, profitable) | 10.7% | -44.4% | 0.67 | -14.9% |
| A, the opposite thirds | 7.2% | -67.9% | 0.44 | -46.1% |
| F at 2x costs | 10.9% | -54.5% | 0.64 | -14.1% |

| Gate or criterion | Value | Needed | |
|---|---|---|---|
| G1 return | 11.3% vs 9.5% | at least M's | pass |
| G2 worst fall | -54.3% vs -54.6% | no deeper than M's | pass |
| G4 bad stretch (Monte Carlo 95th percentile) | -62.9% vs -65.6% | no deeper than M's | pass |
| G6 (a) paired bootstrap of F - M | p = 0.026 | <= 0.05 | pass |
| G6 (b) Deflated Sharpe, 12 trials | 0.988 | >= 0.95 | pass |
| G7 without the two best years (2000, 2005) | 11.6% vs 10.9% a year over the 20 years kept (the script spreads them over 22: 10.5% vs 9.9%); -54.3% vs -54.6% | G1 and G2 | pass |
| G8 at 2x costs | 10.9% vs 9.5%; -54.5% vs -54.6% | G1 and G2 | pass |
| **R abroad (developed ex US, 1990-11-01 to 2014)** | 6.5% vs 5.8%; -59.1% vs -59.2%; **p = 0.090** | G1, G2 and p <= 0.05 | **fail** |
| E1 blending helps | -13.0% vs -39.6% (V), -19.0% (Mo), -14.9% (P) | shallower than each | pass |
| E2 F beats A | p = 0.027 | <= 0.05 | pass |

Reported, not gated:
- **1976-1992:** F 16.6% a year, M 14.7%, worst falls -32.6% and -33.1%; p = 0.002 for F - M. Here value alone did
  best (17.2%). These are largely the years the original value and momentum papers studied (value was already
  published in 1977 and 1985), so this is not an independent test.
- **Abroad, by sleeve:** V 7.0%, Mo 6.1%, P 6.0%, A 2.8%; at 2x costs F 5.85% against M 5.84%, with a worst fall
  0.25 points deeper than M's (G2 at 2x fails abroad). Break-even cost abroad 0.63% a year, against fees of 0.45-0.90%.
- **Correlations of the sleeves' daily leads over M:** US V/Mo -0.24, V/P -0.28, Mo/P 0.13; abroad -0.13, -0.26 and
  0.29; 1976-1992 -0.06, -0.34 and 0.22. Unlike the crypto blend (0.85-0.97), these are different signals.
- **Year by year (US):** F trailed M in 7 of 22 years (1994, 1999, 2003, 2006, 2009, 2010, 2011). Its best year was
  2000 (+15.6 points). Abroad it trailed in 9 of 25 years (1990 is two months).
- **Lead t-statistic on calendar months:** US 1.78, abroad 1.20, 1976-1992 2.50; all under Harvey, Liu and Zhu's bar
  of 3 for a factor claim. At 2x costs (the audit's recompute): US bootstrap p = 0.064, t = 1.35.
- **Deflated Sharpe at the strict count of P1** (12 + 19,722 = 19,734 trials): 0.865.
- **Trades:** about one rebalance every three years (7 orders in 22 years in the US), trading costs about 0.004% a
  year; the fund fees are the cost that matters. Break-even cost in the US: 1.56% a year.
- **A 60/40 mix with F in place of M:** 8.3% a year against 7.2%, worst fall -35.3% against -36.2% (described only).

## What this means and what does not happen next

- Section 6's verdict rule makes this NO EDGE, because R's bootstrap failed. Section 7's 2015-2019 look runs only
  for a CANDIDATE, so it does not run, and the validate and test windows stay unread for this idea.
- No amendment run: nothing crashed or stopped, and a rerun with other rules after seeing these numbers is exactly the
  outcome-driven rerun the lab's rules forbid. A different idea needs a new plan written before any of its results.
- The numbers are paper portfolios from the Kenneth French library with our cost estimates (section 11 of the plan).
  The yearly costs include an estimate of the funds' own trading, but there is no fund tracking error, and US factor
  funds launched in 2013 have mostly trailed the S&P 500.
- Validate-window looks used: 0.

## Audit findings (2026-12-20, after run 0)

1. **French's momentum portfolios are re-formed daily, not monthly** as plan section 3 says (both momentum files say
   "The portfolios are constructed daily"). A daily re-formed top third trades far more than a real momentum fund (MTUM
   rebalances twice a year), so the momentum sleeve's trading estimate is probably too low. The US luck pass depends
   on it: G6 (a)'s p goes over 0.05 with about 0.25% a year more cost on the blend. The verdict does not change: more
   cost only makes NO EDGE more certain. The plan is frozen, so this is recorded here and in the audit.
2. The wording fixes above: the doubled-cost result (return and worst fall only; the luck check at 2x gives 0.064),
   1976-1992 as weak evidence, G7 over the 20 years kept, "not used" for 2015-2019, the funds' own trading estimate,
   and no ranking of this study against the others.
3. Process notes: `summary.json` does not record the largest NautilusTrader-to-reference difference (stop rule 5 was
   enforced at 1e-9; the audit's own numpy simulation reproduced F and A within 3e-15), and R1 was committed together
   with the data build, so git alone cannot show it was written first.
4. For a future factor study: price momentum for daily re-forming, or use a monthly or half-yearly momentum series.
