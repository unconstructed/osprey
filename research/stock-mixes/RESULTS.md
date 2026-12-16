# stock-mixes: results (2026-12-16)

Plain fixed mixes sized for the five risk levels (PLAN.md). Rule: check at each month end, trade every fund back to
target only when one is more than 5 points off. Every run on NautilusTrader, stock costs on (and doubled). Each
level's mix: the highest yearly return whose Monte Carlo 95th-percentile worst fall ("bad stretch, 1 in 20") fits
its placeholder budget. No mix's real fall in any listed drop went past its budget.

## A. With international stocks, as the app holds them (1990-07 .. 2026-10; app funds SPY / VXUS / BND / BIL)

| Level (budget) | SPY | VXUS | BND | BIL | Bad stretch | 2000-02 | 2008-09 | 2020 | 2022 | Return/yr | Trades/yr |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Cash-first (10%) | 7 | 3 | 30 | 60 | 8.9% | 2.3% | 4.5% | 4.0% | 8.2% | 4.3% | 0.2 |
| Steady (20%) | 21 | 9 | 40 | 30 | 19.5% | 6.0% | 14.3% | 8.6% | 15.3% | 6.2% | 0.4 |
| Balanced (30%) | 28 | 12 | 60 | 0 | 26.9% | 9.2% | 18.4% | 10.2% | 21.3% | 7.4% | 0.7 |
| Bold (40%) | 42 | 18 | 40 | 0 | 37.9% | 22.1% | 31.6% | 17.2% | 22.5% | 8.3% | 0.7 |
| Explorer (50%) | 49 | 21 | 30 | 0 | 44.8% | 29.8% | 38.4% | 21.3% | 23.5% | 8.8% | 0.6 |
| S&P 500 stand-in (all US stocks) | 100 | 0 | 0 | 0 | 63.3% | 49.2% | 54.6% | 34.2% | 25.5% | 11.0% | 0 |

## B. US only (1976-01 .. 2026-10; stocks / bonds / T-bills), so 1987 can be shown

| Level | Stocks | Bonds | T-bills | Bad stretch | 1987 | 2000-02 | 2008-09 | 2020 | 2022 | Return/yr |
|---|---|---|---|---|---|---|---|---|---|---|
| Cash-first | 10 | 30 | 60 | 8.5% | 5.2% | 2.2% | 4.4% | 3.7% | 7.7% | 5.9% |
| Steady | 30 | 40 | 30 | 19.3% | 12.6% | 7.4% | 12.8% | 9.4% | 14.9% | 7.8% |
| Balanced | 40 | 60 | 0 | 27.4% | 17.0% | 9.9% | 16.9% | 11.7% | 21.0% | 9.1% |
| Bold | 60 | 40 | 0 | 37.2% | 20.8% | 23.8% | 30.6% | 18.0% | 22.3% | 10.3% |
| Explorer | 80 | 20 | 0 | 49.8% | 26.6% | 36.1% | 43.1% | 27.6% | 24.1% | 11.4% |
| S&P 500 stand-in | 100 | 0 | 0 | 62.0% | 33.1% | 49.2% | 54.6% | 34.2% | 25.5% | 12.2% |

## What it says
- Each step up a level buys about 1 to 1.5 points of yearly return for about 10 more points of possible fall.
- Doubling trading costs moves returns by about 0.01 points: the mixes trade under once a year.
- Plain monthly rebalancing gives the same falls and about 0.1-0.2 points a year less return, with 12 trades a year.
- 2022 is the hard case: bonds fell with stocks, so Balanced (60% bonds) fell 21%, close to Bold's 22.5%.
- With international stocks the Explorer mix is 70% stocks (49 + 21), not 80%: non-US stocks fell further, so 80%
  stocks went past the 50% budget.
- Sharpe here is total return over its swings (T-bill interest not taken off), so the low-risk mixes look better
  than they are on that measure; judge them by falls and return.

## Stand-ins and limits (plain words)
- **Bonds** are a 10-year US Treasury fund rebuilt from daily interest rates, not BND's prices. BND holds shorter and
  partly corporate bonds; it fell about 13% in 2022 against this series' 16%.
- **International** is developed markets outside the US; VXUS also holds emerging markets (about a quarter).
- The 70/30 US/international split was taken as given, not searched.
- **T-bills** are 1-month bills (BIL is similar). Fund fees are not charged.
- The budgets are the placeholders (10/20/30/40/50%). The whole history is used, so these are descriptions of the
  past, not a held-out test; the lab's last unread stock years were spent here by the owner's choice.

## Open research for later
1. Measure real fund prices (SPY, VXUS, BND, BIL from about 2007) and rerun the mixes on them.
2. Emerging markets: a series from 1990s data to match VXUS.
3. Shorter bond duration (BND-like) and its effect on 2022.
4. The owner's final budgets; the cost of each is in the tables above.
5. Taxes on rebalancing sales; measured stock costs (placeholders now).

Files: `summary.json`, `summary_intl.json`, `RUNLOG.jsonl`; the app's mixes in `exports/stock-mixes/mixes.yaml`
(US only) and `mixes_intl.yaml` (SPY/VXUS/BND/BIL); every run in `results/stock-mixes/`.

## C. The five mixes on real fund prices (PLAN.md section 8; 2007-05-30 .. 2026-12-15)

Tiingo's dividend-adjusted closes of SPY, VEU (until VXUS starts, 2011-01-31), VXUS, BND and BIL, fund fees
included. The five mixes as chosen above, nothing re-chosen. In brackets: the same mix in table A.

| Level (budget) | Bad stretch (1 in 20) | 2008-09 | 2020 | 2022 | Return/yr (2x costs) | Trades/yr |
|---|---|---|---|---|---|---|
| Cash-first (10%) | 9.6% (8.9%) | 5.6% (4.5%) | 4.8% (4.0%) | 8.0% (8.2%) | 2.8% (2.8%) | 0.2 |
| Steady (20%) | **23.2%** (19.5%) | 16.9% (14.3%) | 11.3% (8.6%) | 13.8% (15.3%) | 4.5% (4.5%) | 0.4 |
| Balanced (30%) | **32.8%** (26.9%) | 23.7% (18.4%) | 15.8% (10.2%) | 19.4% (21.3%) | 5.5% (5.5%) | 0.6 |
| Bold (40%) | **44.7%** (37.9%) | 36.0% (31.6%) | 20.8% (17.2%) | 21.5% (22.5%) | 6.8% (6.8%) | 0.8 |
| Explorer (50%) | **50.4%** (44.8%) | 41.7% (38.4%) | 24.2% (21.3%) | 22.3% (23.5%) | 7.2% (7.2%) | 0.6 |
| SPY alone | 63.3% | 55.2% | 33.7% | 24.5% | 10.0% | 0 |

- **Flag (PLAN section 8):** on real funds the bad-stretch fall of Steady, Balanced, Bold and Explorer is past its
  budget (bold). Every real fall is still within its budget; Cash-first fits on both counts. Nothing was changed.
- Why worse than the study: mostly bonds. The 10-year Treasury series gained about 20% in 2008, while BND (which also
  holds corporate and mortgage bonds) gained about 7%, so it cushioned the 2008 fall much less; BND also fell 5% in
  two days in March 2020, which the Treasury series did not. And a 19.5-year history holds 2008 in a larger share of
  its days than a 36-year one.
- 2022 is a little milder on real funds: BND holds shorter bonds than the 10-year Treasury series.
- Returns are lower than table A because these years are different years (2007-2026, low interest rates for long),
  and fund fees are included.
