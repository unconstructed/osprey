# Milestone 3, part C: the multi-asset runner for any assets (2026-12-14)

Author: lab-engineer (built directly, no role agents, as the owner asked). The plan is
[docs/stocks/runner-plan.md](../../docs/stocks/runner-plan.md), owner-approved 2026-12-13. Branch
`claude/runner-any-assets`, from `292452f`. Synthetic data and the crypto train window only: no stock price has
been read, no validate or test bar, and nothing cost money.

## In plain words

The reference engine (`lab/runner/portfolio.py`) and its NautilusTrader twin (`lab/runner/nautilus_portfolio.py`)
now hold **any list of assets** (coins, funds, stocks) with **stock costs** (half the spread on every trade, a small
fee on sales, no gas) or the DEX swap costs. They agree to a billionth on 1 to 15 assets. Every number the crypto
studies got is unchanged: 16 frozen two-coin runs come out bit for bit the same, and the real Kraken and Binance
check matches the earlier report exactly.

## What was built (one commit per step)

| Step | Commit | What |
|---|---|---|
| 1 | `b13fdda`, `ad2927d` | `scripts/freeze_two_coin.py` and `tests/test_two_coin_frozen.py`: 16 two-coin runs (reference and Nautilus; `rebalance` A/B/C and `random_rebalance`; moving, flat-ETH and crash panels; zero, file, doubled and heavy-gas costs), every number stored as an exact float. Also 7 baseline test failures fixed (bug #89, below) |
| 2 | `e7cec4e`, `17f9062` | `portfolio.py`: mix panels (`make_mix_panel`, `validate_mix_panel`, `panel_assets`), a generic `_simulate`, and the rules `rebalance_mix`, `random_mix` and `scheduled_mix`. `lab/costs/stocks.py` (`StockCosts`) and `config/costs_stocks.yaml` (placeholders, below). Close-only bars (open = high = low = close) fill at the next close |
| 3 | `0e5f1d6`, `d6402cb` | `nautilus_portfolio.py`: one `<CODE>X/USDX` pair per asset, made per run; `StockFeeModel` in `lab/costs/fees.py` |
| 4 | `ef61613` | Panels from before 1970 run on Nautilus (bug #91); the contract checks the mix runners' fill logs; `scripts/mix_throughput.py`; this report and the docs |

The two-coin functions (`rebalance`, `random_rebalance`, `check_targets`, `ASSETS`) keep their names, params and
results, and still refuse any panel that isn't exactly BTC and ETH. `risk_limits` is unchanged: stock risk levels
come later (`config/risk_levels_stocks.yaml`, plan section 7).

## Tests

| Check | Result |
|---|---|
| Frozen two-coin outputs (`test_two_coin_frozen.py`, 17) | equal bit for bit on every commit |
| Reference for any assets (`test_portfolio_mix.py`, 40): panels and refusals, a 3-asset fill by hand, identities with `rebalance`, `random_rebalance` and `constant_mix`, accounting against an independent book, tamper-the-future, reordering assets, splitting one asset into two, close-only bars | pass, fast and deep |
| `StockCosts` (`test_stock_costs.py`, 17) | pass |
| Nautilus for any assets (`test_nautilus_mix.py`, 11): parity on 1-15 drawn assets with stock and DEX costs at 1x and 2x, a busy 15-asset run, tamper-the-future, accounting, the stock fee by hand, the side tag, currency codes, the 1970 clock | pass, fast and deep |
| Contract suite: 4 new entries (reference and Nautilus × `rebalance_mix`, `scheduled_mix` ladder) | 503 passed, 0 skipped (was 415) |
| Tolerance | `TOL` = 1e-9, unchanged; largest difference seen about 1e-11 synthetic |

Tier runs (4 cores):

| Commit | Full tier (coverage) | Deep profile |
|---|---|---|
| `ad2927d` (step 1) | 3262 passed, 100% branch, 2519 s | 3244 passed, 973 s |
| `17f9062` (step 2) | 3319 passed, 100% branch, 2101 s | 3301 passed, 810 s |
| `d6402cb` (step 3) | 3412 passed, 4 skipped, 100% branch (10399 statements, 3024 branches), 2195 s | 3394 passed, 4 skipped, 853 s |
| `ef61613` (step 4) | 3418 passed, 100% branch (10404 statements, 3024 branches), 2429 s | 1 failed, 3399 passed, 1059 s: bug #92, a test bug there before this work |
| `c5bb000` (the #92 fix) | 3418 passed, 100% branch (10404 statements, 3024 branches), 2600 s at `-n 4` | 3400 passed, 1059 s at `-n 4` |

The 4 skips at step 3 were the contract's fill-log check, which the mix entries did not feed; step 4 closes that.

## The Nautilus spike (plan step 3, run first)

One process, 30 runs: 15 assets, the same currency codes twice and new codes each run, all booked and disposed
cleanly. A trivial strategy over 8,000 bars took 0.013 s with 2 assets and 0.097 s with 15. It passed, so the build
went on.

## Real data (crypto, train window only)

The Kraken and Binance catalog was downloaded again (free, allowed by the plan): snapshot `c975e92ccde69448`
(the earlier report's was `6cfd6765129440e3`; the downloads are newer, the train closes the same). The 24 cases of
`scripts/nautilus_portfolio_parity_real.py`, on `d6402cb`:

| Source | Closes | Largest difference | Same closes and largest difference as the earlier report |
|---|---|---|---|
| Kraken 1d | 2,190 | 1.7e-13 | yes |
| Binance 1d | 1,963 | 1.0e-12 | yes |
| Kraken 1h | 52,467 | 1.7e-13 | yes |
| Binance 1h | 46,934 | 8.6e-13 | yes |

No disagreement in any case; in every case the Sharpe ratio is the same on both engines to four decimals (for example Kraken 1d, 50/50 with a 5% band: 1.2800 on both).

## Throughput (plan section 5)

`scripts/mix_throughput.py`: equal weights (90% invested), 2% band checked daily, stock costs, synthetic daily
bars from 1926. One run per core:

| Assets | Rows | Fills | Reference s/run | Runs/h/core | Nautilus s/run | Runs/h/core | Nautilus slower by |
|---|---|---|---|---|---|---|---|
| 2 | 8,000 | 207 | 0.017 | 211,841 | 0.229 | 15,718 | 13.5x |
| 5 | 8,000 | 149 | 0.027 | 134,406 | 0.537 | 6,703 | 20.1x |
| 9 | 8,000 | 80 | 0.043 | 83,834 | 0.738 | 4,876 | 17.2x |
| 15 | 8,000 | 36 | 0.069 | 52,321 | 1.110 | 3,245 | 16.1x |
| 2 | 26,000 | 710 | 0.043 | 84,611 | 0.745 | 4,830 | 17.5x |
| 5 | 26,000 | 469 | 0.079 | 45,585 | 1.436 | 2,507 | 18.2x |
| 9 | 26,000 | 241 | 0.127 | 28,335 | 2.428 | 1,483 | 19.1x |
| 15 | 26,000 | 117 | 0.208 | 17,278 | 4.214 | 854 | 20.2x |

The two engines' returns agreed to about 1e-15 in every row. A century-long sweep on Nautilus with 5 funds costs
about 1.4 s a run, so 10,000 runs is about 4 CPU-hours.

## Differences and decisions the owner should know

- **Documented differences** from the reference stay those of #83, #87 and #88 (round-off legs are not sent,
  fill-less extra orders, weights to 12 decimals). Nothing new was added to the list.
- **The side of a stock leg** (bug #90 (b)): every leg is cut to target × (book − fees), so a holding whose weight
  rises by less than its share of the fees reaches Nautilus as a small sell. The fee model now reads the side the
  lab meant from a tag on each order, so the sales fee goes only on real sales, as in the reference.
- **Panels before 1970** (bug #91): Nautilus keeps time as unsigned nanoseconds since 1970 and stopped on 1926 data.
  Such a panel now runs on a clock moved forward by whole days; the results keep the real dates, and post-1970 runs
  are unchanged. The single-asset runner (`lab/runner/nautilus.py`) still has this limit (crypto only, so unused).
- **Test changes that are not bugs:** the bad-panel test of `test_portfolio.py` now expects `asset_bars` to take a
  mix panel (it used to pin the two-coin limit); a monkeypatch in `test_nautilus_portfolio.py` follows the new
  `_quotes` signature. No tolerance or assertion was loosened.
- **Bug #89:** 7 tests on the starting commit still typed the old placeholder costs (pool fee 5 bps, gas 0.10 USD),
  not the measured ones. They now read `config/costs.yaml`.
- **Config hashes of the finished crypto studies move**, because `portfolio.py` changed. All those studies are
  finished; none needs a rerun, since their numbers are unchanged (the frozen outputs).
- **Placeholder stock costs** (`config/costs_stocks.yaml`, marked PLACEHOLDER): half-spread 5 bps by default (the top
  of the approved range), 1 bp for SPY, QQQ and DIA; a sales fee of 0.3 bp (the SEC Section 31 fee plus FINRA TAF,
  about 0.278 bp, rounded up); doubled in the stress test. To be measured before any stock result counts.

## Not done here

- The stock data step and the same parity check on fund panels (plan section 6).
- Missing bars and delistings, whole shares, stock risk levels (plan section 7).
