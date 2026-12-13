# Stocks, phase 0: what "win" means, before any test

**Status: APPROVED by the owner on 2026-12-12 ("yes to all" to section 9). Written the same day. No stock data has
been read, no code written, no study run.** The approved changes to `config/` and AGENTS.md are made with the first
build step, each with its own token estimate and the owner's OK. Once approved, each
study below gets its own pre-registration (`research/<study>/PLAN.md`) before any data is read, as every study here
does.

The app side of this plan is `docs/stocks-plan.md` in `unconstructed/osprey-platform` (agreed with the owner on
2026-12-12): Osprey becomes a stock app without being a broker (Alpaca first, SnapTrade later), with a risk quiz, five
Osprey stock mixes, customers' own mixes and rules, and every strategy going through this lab.

## 1. The goal, in plain words

The owner's goal (2026-12-12): **index-like returns without the big drops.** Beating the index outright is a stretch
goal. Protecting gains from large drops is the priority.

Each Osprey stock mix has three layers (platform plan, section 4):

1. **Core:** index funds (US stocks, international stocks, bonds) and T-bills.
2. **Gain protection:** a **trend switch** (S&P 500 below its 200-day average: part of the stocks to T-bills) and a
   **drop guard** (the mix falls X% from its own high: part of it to T-bills until the trend turns up).
3. **Satellite:** strategies the lab approves (momentum, quality, ...), larger at higher levels.

The lab's job: find out whether layer 2 really cuts the big drops without giving back too much return, set each
level's numbers, and test satellite ideas.

## 2. What the crypto studies already taught us

Two scouting studies tested the same ideas on crypto (2017-2022). Both are honest warnings:

- **trend-steady** ([RESULTS](../../research/trend-steady/RESULTS.md)): the trend rule stepped aside in the 2018 and
  2022 crashes (worst fall −37% against −61%), but about 1 in 12 randomly timed copies did as well, it lost to plain
  holding in the bull years, and **simply holding its average amount of crypto, with no timing, did even better**.
- **protect-gains** ([RESULTS](../../research/protect-gains/RESULTS.md)): only "sell 10% below the high, buy back when
  the trend turns up" protected well (a bad two-year fall of 26% instead of 65%), but it **whipsawed**: after 36% of
  its buy-backs it sold again within a month. No default was set.

What carries over to stocks:

1. **The real rival is a calmer plain mix, not the S&P 500.** Gain protection must beat a plain mix that holds the
   same *average* share of stocks with no timing. If it doesn't, the customer should just hold less stock.
2. **Whipsaw is the failure to watch.** The same re-sell rule (at most 25% of buy-backs followed by a sale within 30
   days) applies.
3. **Random-timing copies** are the luck check.

Why stocks may differ: trend filters on the US stock market have far longer evidence (decades, many crashes) than
crypto, and stocks move less, so a line is crossed less often. That is a reason to test, not a result.

## 3. Benchmarks

Every stock result is compared, with dividends reinvested and costs on, against:

| Benchmark | What it is |
|---|---|
| **SPY** | S&P 500 |
| **QQQ** | Nasdaq-100 (from 1999) |
| **DIA** | Dow Jones Industrial Average (from 1998) |
| **The level's plain mix** | That level's core held at fixed weights, rebalanced monthly, with no protection |
| **The average-exposure mix** | A plain mix holding the strategy's own average share of stocks each year, no timing (lesson 1) |
| **60/40** | 60% US stocks, 40% bonds, monthly rebalance: the standard "balanced" yardstick |
| **Random timing** | The same number of switches, at random dates (the luck check) |

## 4. Measures

Reported for every run: yearly return, Sharpe (return for the risk taken), worst fall from a high, time to get back
to the old high, Monte Carlo 95th-percentile worst fall, trades and switches a year, time out of the market, the
re-sell share (lesson 2), and an after-tax estimate (short-term gains cost more than long-term ones in a taxable
account; placeholder rates).

## 5. Proposed gates (owner decides)

The crypto gates (AGENTS.md "Validation gates") start with an out-of-sample **Sharpe ≥ 1.0**. That suits a crypto
strategy, not an index mix: the S&P 500 itself has averaged a Sharpe of roughly 0.4-0.6 over the long run, so no
"index-like" mix would pass. **Proposal:** stock gates are measured **against the benchmarks** instead. Every other
crypto gate stays (walk-forward, Deflated Sharpe counting every trial, PBO, parameter plateau, Monte Carlo, regimes,
the one-time test window, Nautilus for every result that counts).

**Gain protection and the Osprey mixes** (the realistic goal):

| # | Gate | Proposed value |
|---|---|---|
| G1 | **Smaller drops** | Worst fall at most two-thirds of the level's plain mix's, in each of the big falls counted on its own (2000-02, 2008-09, 2020, 2022) |
| G2 | **Index-like return** | Yearly return no more than 1 percentage point below the level's plain mix, over the walk-forward |
| G3 | **Better per risk** | Sharpe at least the plain mix's **and** the average-exposure mix's |
| G4 | **Within budget** | Monte Carlo 95th-percentile worst fall within the level's drawdown budget (section 7) |
| G5 | **No whipsaw** | At most 25% of buy-backs followed by a sale within 30 days |
| G6 | **Not luck** | Beats random timing at p ≤ 0.05, and Deflated Sharpe ≥ 0.95 counting every trial |
| G7 | **Not one lucky year** | G1-G3 still hold without the best two years |
| G8 | **Costs doubled** | G1-G3 still hold |

**Satellite strategies** (the stretch goal): over the walk-forward, return at least SPY's with a worst fall no deeper
than SPY's, plus G4 and G6-G8.

## 6. Data

The first round uses **funds (ETFs) and the market as a whole, not single stocks.** That avoids the survivorship trap
(free single-stock data mostly holds only today's survivors, which flatters every strategy) and needs no paid data.

| Need | Candidates (`data-engineer` checks each, the owner approves each source) | Cost |
|---|---|---|
| A century of US market and T-bill returns, to test the trend switch through many crashes | Kenneth French's data library (daily since 1926) | Free |
| T-bill and bond yields | FRED (the St. Louis Fed's public data) | Free |
| Daily ETF prices with dividends: SPY (1993), QQQ (1999), DIA (1998), bonds, T-bills, international, the 11 sector funds | Alpaca's free data (only from about 2016), FMP or Alpha Vantage (both connected to the owner's sessions; plans and limits to check) | Free to low |
| Single stocks, including delisted ones, and index membership on each past date | A survivorship-free dataset (for example Norgate or Sharadar) | A few hundred USD a year: **later, owner's OK** |

The usual pipeline applies: raw files hashed, one schema, quality checks, the Nautilus catalog and `SNAPSHOT.json`.

## 7. Splits, costs and risk levels (new files, owner approves)

**Splits** (`config/splits_stocks.yaml`; the crypto splits are unchanged):

| Window | Dates | Why |
|---|---|---|
| Deep history (trend switch only) | 1926-1992, market data | Dozens of crashes the ETFs never saw |
| Train | 1993-2014 | Includes the dot-com crash and 2008 |
| Validate | 2015-2019 | |
| Test, run once | 2020 to latest | Holds the 2020 and 2022 falls back for the final check |

**Costs** (`config/costs_stocks.yaml`, placeholders until measured from read-only Alpaca quotes): no commission
(Alpaca); half the spread on each trade, about 1 basis point for SPY, QQQ and DIA, 2-5 for other large funds and large
stocks; the small regulatory fee on sales; costs doubled for the stress run, as for crypto.

**Drawdown budgets** (`config/risk_levels_stocks.yaml`, `risk-officer` drafts, owner approves; placeholders):
Cash-first 10%, Steady 20%, Balanced 30%, Bold 40%, Explorer 50% (Monte Carlo 95th-percentile worst fall). For scale:
the S&P 500 fell about 55% in 2008-09.

## 8. Studies, in order

Each is pre-registered (at most 4 free settings, as now) before any data is read.

| # | Study | Question | Data |
|---|---|---|---|
| S1 | **trend-switch-stocks** | Does moving part of the stocks to T-bills when the S&P 500 is below its 200-day average (or 10-month average) pass G1-G8? What part, at each level? | French 1926+, then ETFs |
| S2 | **drop-guard-stocks** | Does "sell X% below the mix's high, buy back when the trend turns up" pass, alone or on top of S1? | ETFs |
| S3 | **osprey-stock-mixes** | The five level mixes with the winners of S1 and S2: their numbers, worst falls and the card figures customers see | ETFs |
| S4 | **dual-momentum** | US stocks, international or bonds, whichever rose most over 12 months | ETFs |
| S5 | **sector-rotation** | The top 3 of the 11 sector funds by 6-12 month momentum, monthly | ETFs |
| S6+ | Single-stock momentum, quality and value, low volatility | Satellite candidates | Paid data, later |

Settings customers can change (for example the drop guard's X) are gated at every allowed value, as AGENTS.md
"Settings ranges" requires.

## 9. What needs the owner before anything runs

**All five approved by the owner, 2026-12-12.** Stocks stay in this lab, not a separate one (section 11).

1. **Widen the lab to stocks and ETFs:** spot only, no leverage, shorting or options, as now (hard rule 9 reads "coins
   on the risk level's list" and would say "assets").
2. **The new data sources** in section 6 (all free at first).
3. **The stock splits, costs and drawdown budgets** in section 7.
4. **The stock gates** in section 5, in place of "Sharpe ≥ 1.0" for stock mixes.
5. **Priority against the open crypto work.** The lab's first work order is still TESTING.md 5.4-5.5 (milestone 0),
   and results that count need the multi-asset Nautilus runner (milestone 3), which is not built. Proposal: build that
   runner **for any assets, not only BTC, ETH and USDC**, so one piece of work serves crypto and stocks. Until then,
   S1-S3 can scout on a reference engine (marked SCOUTING, like the crypto studies), and nothing goes to customers.

## 10. Rough token costs

| Work | Rough tokens |
|---|---|
| Data: French, FRED and ETF prices into the catalog, with quality checks | 200-400k |
| The reference portfolio engine for any assets (scouting) | 150-300k |
| The multi-asset Nautilus runner for any assets (milestone 3) | 500k-1M |
| S1, S2, S3 (plans, runs, audits) | 700k-1.2M |
| S4, S5 | 400-700k |

About **2-3.5M tokens** to reach audited Osprey stock mixes, in steps, each with its own estimate and the owner's OK.

## 11. One lab for crypto and stocks

Owner's question, 2026-12-12: a separate lab for stocks? **No: the same lab, separated by asset class where it
matters.**

- **Shared:** the method and its code (walk-forward search, Deflated Sharpe, PBO, Monte Carlo, the Nautilus runners,
  MLflow logging, the test tiers), the hard rules and the desk roles. A copy would drift and double the testing.
- **Per asset class:** splits, costs and risk levels (`config/*_stocks.yaml` beside the crypto files), data sources,
  benchmarks and gates (section 5), and each study's folder in `research/`.
- **Revisit** only if stocks ever need a different team, compliance regime or compute.
