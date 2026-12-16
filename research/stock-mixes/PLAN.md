# stock-mixes (phase-0 S3, osprey-stock-mixes, plain): pre-registration

Owner decisions: "Size the plain mixes" and the launch defaults, confirmed in the working session 2026-12-15
("Start mix study"; reports/director/2026-12-15-owner-answer-size-plain-mixes.md). No timing rule, no search, no
gates to approve a strategy: this study sizes five fixed mixes for alpha and describes them. Written before any mix
was run on any year.

## 1. Data
- 1976-01-02 .. 2026-10-30 (New York dates): every year the snapshot's raw files hold. **The 2020-on stock window,
  the lab's last unread one, is spent here by the owner's choice** (2015-2019 was spent by the guard-mix exam).
- **US stocks (MKT):** French's market total return; **T-bills (TBILL):** French's 1-month T-bill return. Both as the
  catalog builds them (rows through 2019 equal the catalog bit for bit; `lab/data/stock_mixes.py`).
- **Bonds (BOND):** a 10-year Treasury fund rebuilt from FRED's daily DGS10 yield (the snapshot's raw file, hash
  checked): each day a par bond bought at yesterday's yield y0 is repriced at today's yield y1 (10 years, semiannual
  coupons) plus y0 x days / 365 of interest. A FRED holiday keeps the last yield. A textbook approximation, not a fund's
  price: no fund fees, constant 10-year maturity.

## 2. The mixes (fixed before any run)
Stocks s and bonds b in steps of 10 points, s + b <= 100, T-bills the rest: 66 mixes. Each is held at fixed shares
with the launch rule: **check at each month end; when any fund is more than 5 points off its target, trade every
fund back to target** (band 0.05). The plain monthly rule (band 0: back to target every month end) is reported
alongside. The first buy is at the first close. Stock costs from `config/costs_stocks.yaml` (5 bps half-spread a
leg, 0.3 bps sales fee); every number also with costs doubled. Every run on NautilusTrader (hard rule 3).

## 3. Measures (per mix and rule)
- Budget measure: the Monte Carlo 95th-percentile worst fall (stationary block bootstrap of the mix's daily returns,
  mean block 60 days, 10,000 paths, the history's length, seed 0), as S1-S3.
- Actual worst fall over the whole span, and in each big drop (window's first close a peak): 1987
  (1987-08-01..1987-12-31), 2000-02 (2000-03-01..2002-12-31), 2008-09 (2007-10-01..2009-06-30), 2020
  (2020-02-01..2020-06-30), 2022 (2022-01-01..2022-12-31).
- Yearly return (CAGR) and Sharpe (daily, 252 a year, `lab.validation.stats.annualized_sharpe`), costs 1x and 2x.
- Rebalance trades a year (orders after the first buy, per year).

## 4. Choosing each level's mix
For each level of `config/risk_levels_stocks.yaml` (budgets as read; placeholders 10/20/30/40/50%), among the 66 mixes
under the launch rule at 1x costs: those whose Monte Carlo 95th-percentile worst fall is within the budget; of these,
the highest yearly return; ties (within 1e-12) to the fewer stocks, then the fewer bonds. **A level whose chosen mix's
actual worst fall in any listed drop is deeper than its budget is flagged** (not re-chosen). "What each level costs":
each chosen mix's return next to the next level's.

## 5. Outputs
`results/stock-mixes/` (every run logged), `research/stock-mixes/summary.json`, RESULTS.md (one table of the five
mixes, the card figures in plain words), `exports/stock-mixes/mixes.yaml` (the mixes in a form the app can read:
level, shares, rule, the figures), and a short list of open research items.

## 6. Guards
A dirty tree refuses a real run; the run is logged in RUNLOG.jsonl before data is read; a row after 2026-10-30 stops
it; the full test tier passes on the run's commit (hard rule 11).

## 7. International stocks (owner, 2026-12-15: "Test non-US now"; added after the US-only run, before any
international number was computed)
- **Data:** French's developed-markets ex-US daily market return (`Developed_ex_US_3_Factors_Daily_CSV.zip`,
  Mkt-RF + RF, in US dollars, 1990-07-02 on; SHA-256 `96f4ea8f…` pinned in `lab/data/stock_mixes.py`). It has no
  emerging markets (VXUS holds about a quarter in them) and its closes are earlier in the day than the US close. A
  day the US market was shut folds into the next US day. Span: 1990-07-02 .. 2026-10-30, so no 1987.
- **Mixes:** the same 66, with each stock share split as the app holds it: 70% US, 30% international (not searched).
  Same rule, costs, measures and level choice (ties to the fewer stocks, then the fewer bonds). The all-US-stock mix
  on the same span is reported as the S&P 500 stand-in. The US-only 1976-on results stay as they are.
- **App funds:** MKT -> SPY, INTL -> VXUS, BOND -> BND, TBILL -> BIL (stand-ins: BND is a broad bond fund, shorter than
  the 10-year Treasury series; VXUS adds emerging markets).

## 8. Real fund prices (owner, 2026-12-16: "rerun the mixes on real fund prices"; written before any fund run)
- **Data:** Tiingo's adjusted daily closes of SPY, VEU, VXUS, BND and BIL (`lab/data/funds.py`, files pinned by
  SHA-256), 2007-05-30 (BIL's first day) to 2026-12-15. International is VEU until VXUS's first return day
  (2011-01-31), VXUS after (owner's choice). The fund prices carry each fund's fees.
- **Mixes:** the five chosen in section 7 (`summary_intl.json`), as they are; nothing is re-chosen (owner's choice).
  Same rule (month-end check, 5-point band), stock costs at 1x and 2x, NautilusTrader.
- **Reported per mix:** the Monte Carlo 95th-percentile worst fall (same method; paths are this history's length,
  about 19.5 years, so shallower than section 7's 36-year paths), the worst fall, the 2008-09, 2020 and 2022 drops,
  yearly return and Sharpe at 1x and 2x, trades a year; next to section 7's numbers and to SPY alone. A mix whose
  Monte Carlo fall or a listed drop is past its budget is flagged; nothing is changed because of it.
