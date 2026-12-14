# Plan: the multi-asset runner for any assets (milestone 3, part C)

**Status: PLAN for the owner, written 2026-12-13. Nothing is built.** The owner approved building this runner
first (phase 0, [section 9](phase-0.md#9-what-needs-the-owner-before-anything-runs), item 5, 2026-12-12), ahead of
TESTING.md section 5. The build waits for the owner's OK on this plan and its token estimate (section 8).

Owner: `lab-engineer` (the engines, `lab/costs/`, the contract and parity tests). No strategy decision logic, no
change to `config/` beyond the new stock cost file the owner approved, no change to gates or tolerances.

## 1. In plain words

The lab already has a multi-asset runner, on the reference engine and on NautilusTrader, and they agree to a
billionth (milestone 3 parts A and B, [report](../../reports/milestone3/2026-11-25-runner.md)). It holds **exactly
two coins, BTC and ETH, plus USDC cash**, and charges the DEX swap costs.

The Osprey stock mixes need **any list of assets** (index funds, bond funds, T-bills, sector funds, later single
stocks), **stock costs** (part of the spread on each trade, a small fee on sales, no commission) and **US dollars as
cash**. This plan widens the same two engines to that, without changing a single number the crypto studies got.

## 2. What exists, and what is fixed to two coins

| Piece | Generic already | Fixed to BTC and ETH |
|---|---|---|
| `portfolio._simulate` (reference) | Its loops run over any number of assets | `ASSETS`, the weight columns, the panel check |
| `portfolio.rebalance`, `random_rebalance`, `check_targets` | | Params `w_btc`, `w_eth`; the limit test adds `w[0] + w[1]` |
| `portfolio.risk_limits` | | The level's coin list must be exactly BTC, ETH and USDC |
| `nautilus_portfolio.simulate` | Its handlers loop over any number of assets | Two currencies and instruments built at import time |
| `Costs` and `DexFeeModel` | | One rate by trade size plus gas per leg: no per-asset or sell-only fee |

`lab/runner/momentum.py` has its own scouting engine for many coins (missing days, a delisting haircut). It is left
as it is: momentum-bold was not a candidate, and single stocks (study S6) are where missing bars and delistings
come back (section 7).

## 3. The design: widen in place, one engine

**Widen `portfolio.py` and `nautilus_portfolio.py`; don't copy them.** One engine pair stays the single source of
fills and costs, so every crypto harness (`holdmix`, `trend`, `protect`, `steady`, `keeprisk`, `dipbuy`, `volsteady`,
`downvol`) keeps running on it, and so does the Nautilus swap in `nautilus_portfolio.run`. A copy would be two engines
to keep in parity forever.

### 3.1 Any assets, read from the panel

- The asset list is read from the panel's columns: any number (at least one), any names, in column order. Cash is
  what isn't invested: USDC in a crypto panel, US dollars in a stock panel. The engine treats both the same.
- Weight columns become `w_<asset>`, one per asset, so a BTC and ETH panel still gives `w_BTC`, `w_ETH`.
- **Every asset has a bar on every row** in this version, as now. A fund that starts later (QQQ in 1999, the real
  estate and communication sector funds in 2015 and 2018) is either left out or the panel starts when it does. Missing
  bars come with single stocks (section 7).
- The two-coin functions (`rebalance`, `random_rebalance`, `check_targets`, `risk_limits` and the harnesses' use of
  `ASSETS`) keep their names, params and results, and refuse any panel that isn't exactly BTC and ETH.

### 3.2 Close-only data

Some data has only daily closes (Kenneth French's market returns since 1926, T-bill returns from FRED). The data step
builds those bars with open = high = low = close. The engine then fills a decision made at close t at **close t+1**:
a full day late, the cautious choice, with nothing new in the engine. A test pins it, and the panel's
`attrs["alignment"]` says so.

### 3.3 Costs per leg, by asset and side

- The engine asks the cost model for each leg's cost given the asset, buy or sell, the traded share and the book's
  value. The existing DEX `Costs` answers with **exactly the operations it uses today**, so crypto results stay equal
  bit for bit, not just to a tolerance.
- New `StockCosts`, beside `Costs`: per-asset half-spread in basis points (with a default), a fee on sales, no
  commission, and `stressed(2.0)` for the doubled-cost runs. It reads the new **`config/costs_stocks.yaml`**, with the
  placeholder values the owner approved on 2026-12-12 (phase 0, section 7: about 1 bp for SPY, QQQ and DIA, 2-5 for
  other large funds; the sales fee as the regulator sets it), marked PLACEHOLDER until `data-engineer` measures them
  from read-only quotes.
- New `StockFeeModel`, beside `DexFeeModel` in `lab/costs/fees.py`: the same formula as a Nautilus fee model, read from
  the order's intended notional (the existing tag), its side and its instrument.

### 3.4 Generic rules and benchmarks (engine-level, like `rebalance` today)

| Rule | What it does | Used for |
|---|---|---|
| `rebalance_mix` | Targets as `{asset: weight}` (the rest is cash), a drift band, a check every N rows, optional limits (least cash, most in one asset) | The level's plain mix, 60/40, customers' own mixes |
| `random_mix` | The same targets, rebalanced at random rows | The luck check |
| `scheduled_mix` | Targets that change on given rows | The average-exposure mix (phase 0, lesson 1) and random-timing copies of a switching rule |

Buy-and-hold of SPY, QQQ or DIA is the existing single-asset `reference.buy_and_hold` on `asset_bars`. The trend
switch, the drop guard and the Osprey mixes are study harnesses (`quant-researcher`), not part of this plan.

### 3.5 Nautilus

- Each run builds one synthetic currency pair per asset (`<CODE>X/USDX`, 12 decimals) and one cash account, as now,
  with the codes made from the asset names (letters and digits only, checked unique). The fee model is the cost
  model's own: `DexFeeModel` for `Costs`, `StockFeeModel` for `StockCosts`.
- **Stocks are booked like the coins, not as Nautilus `Equity` instruments.** In a cash account, Nautilus books
  equities as positions, not balances; that would be a second booking path to prove from scratch. Daily, fractional,
  cash-only backtests need the same fills and fees the synthetic pairs already give to 1e-12. Revisit only if a
  strategy needs exchange features (odd lots, auctions, halts).
- **A short spike first:** check that Nautilus 2.0.0rc9 accepts currencies made at run time for any code, many per
  process, and measure the runtime at 15 assets. If it fails, stop and report before building on it.

## 4. Tests (TESTING.md section 7; hard rule 11; 100% branch coverage stays enforced)

1. **Frozen two-coin outputs.** Before any change, record the current `portfolio._simulate` and Nautilus outputs
   (every column and `attrs`) on fixed panels and params, as exact float strings. After the change they must be
   **equal** (`==`), not close.
2. **Every existing test passes unchanged**, except tests that pin the two-coin limit itself; each one changed is
   listed in the report with its reason.
3. **Reference engine, any assets:** hand-worked cases with 3 assets; accounting against an independent book (the
   existing `unit_book`, widened to N assets); tamper-the-future (every asset, every field from the cut on); one asset
   equals `reference._simulate` operation for operation; reordering the assets changes nothing beyond round-off;
   splitting one holding into two identical assets gives the same book; the close-only rule (fills at the next close).
4. **Stock costs:** hand cases for the per-asset spread, the fee on sales only, and doubled costs.
5. **Nautilus parity** with the reference to `TOL` = 1e-9 on drawn panels of 1 to 15 assets, both cost models, costs
   1x and 2x; tamper-the-future; accounting. The documented differences (#83, #87, #88: round-off legs, fill-less
   extra orders, 12 decimals) stay the only ones. Any new one is written in the code and the TESTING.md bug log, pinned
   by a test and named in the report.
6. **The contract suite** (`tests/contract/`) for the widened runner.

## 5. Throughput

Time one run per core, reference and Nautilus, for 2, 5, 9 and 15 assets, on daily bars as long as 1993-2024 (about
8,000 rows) and as long as 1926-2024 (about 26,000 rows). That sizes the trend-switch study's century-long sweeps.

## 6. Real data

- **Crypto (this plan):** rerun the 24 cases of `scripts/nautilus_portfolio_parity_real.py` (Kraken and Binance, daily
  and hourly, costs 1x and 2x, train closes only). They must match the milestone 3 report. The Kraken and Binance
  catalog is git-ignored, so the build session downloads it again (free; this machine has the disk for it).
- **Stocks (the data step, next):** once the first fund prices are in the catalog, the same check on fund panels
  (train closes only, up to 2014-12-31) closes the runner's stock side.

## 7. Later, not in this plan

- **Missing bars and delistings**, for single stocks (S6, which also needs the paid data): the engine learns "no bar
  today" and a delisting price, and momentum.py's own engine can then move onto it.
- **Whole shares only**, for brokers without fractional shares (SnapTrade): a rounding option.
- **Stock risk levels:** `risk-officer` writes `config/risk_levels_stocks.yaml` (the approved placeholder budgets)
  with the trend-switch study's pre-registration, and a reader for it comes then.

## 8. Build order and cost

One commit per step. The full tier, and the deep tier because `lab/` changes, pass on each commit (hard rule 11).

| # | Step | Rough tokens |
|---|---|---|
| 1 | Baseline: build the environment, run the full tier on the merged head (expect 2,888 passed), freeze the two-coin outputs | 30-60k |
| 2 | Reference engine for any assets, `StockCosts`, `config/costs_stocks.yaml`, the three generic rules, tests 1-4 | 200-300k |
| 3 | The Nautilus spike, then the Nautilus runner for any assets, `StockFeeModel`, tests 5-6 | 150-300k |
| 4 | Throughput, the crypto real-data rerun, docs (AGENTS.md scope and hard rule 9's "assets", TESTING.md, README, HOWTO, dashboard) and the report `reports/milestone3/<date>-any-assets.md` | 60-120k |

About **450-800k tokens**. Machine time is several hours, mostly waiting for the test tiers: one full tier takes about
45 minutes on this machine's 4 cores. The director reviews the desk when milestone 3 closes (after the launch
strategies), not after this part.
