# hold-mix-fees: the NautilusTrader rerun (amendment N1) and what the app may show

Written by the lead (owner's "cheaper way", 2026-12-14). Every number below is from the NautilusTrader runs of N1
rerun 0 (PLAN.md section 12) and is labelled **"hypothetical: simulated on 2017-2022 prices, in-sample, NautilusTrader,
measured costs"**. Source: `summary.json` and `runs.csv.gz` in this folder (one row per pair; the full table in
`results/hold-mix-fees/nautilus/rerun0/`). Nothing here reaches the app before the audit, `risk-officer`'s check and the
owner's OK (12.7).

## In plain words

- **The two engines agree.** All 250,560 NautilusTrader runs matched their reference runs, inside the match rule, with
  no gap to triage.
- **The defaults are the same as run 0's:** for every wallet size, rebalance when a coin is 50% off target, at most
  once in any 30 days. They pass the 0.25% fee limit at measured fees, not with fees doubled.
- **What a customer pays at the default:** a median 0.14-0.19% of the wallet a year in fees on Kraken's prices
  (0.11-0.16% on Binance's), plus our gas of about 0.45-0.60 USD a year. The tool trades back to the mix about twice a year.
- **The 10 USD minimum holds at the close that decides.** A swap can fill a little smaller at the next open (PLAN.md
  edge case 8). At the default 3 of 25,056 runs had one, the smallest 9.98 USD, at 500 USD with doubled costs; over
  both offered bands, 438 swaps. The minimum holds back about 14% of swaps in a 500 USD wallet, about 1% at 5,000 USD
  and under 1% above.
- **Risk labels:** 4 of the 27 mixes are Steady (20% crypto with a quarter or more of it in BTC); the other 23 are
  Balanced or Bold. In November 2 mixes counted as Steady; the measure, the costs and the minimum have all changed
  since (below).

## Run record

| | |
|---|---|
| Commit | `ecf6365`: `cd4787e`'s code (full tier, deep profile and ruff passed there) plus run 0's tracked outputs only |
| Reported run | run 0 (`results/hold-mix-fees/run0/`), its `start.json` and `runs.parquet` SHA-256 and every pinned `lab/`, `config/` and `run.py` file checked (12.6 (c), L5) |
| Config hash | `6fa15eee3d34315d…` |
| Data | snapshot `6914f1d7a5c206c8`, train closes only, the same panels as run 0 |
| A1-N1 projection | 158.1 CPU-minutes on an idle machine (PLAN.md row A1-N1); the start record's own timing 188.9, under 480 |
| Run | 2026-12-14 12:05-12:57 UTC, 4 workers, 52.6 minutes |
| Pairs | 250,560 (241,920 rolling + 8,640 full), **0 failed**; 16,200 reshuffled falls |

## The match (12.2)

All 250,560 pairs inside the match rule; 0 standing gaps, 0 failing gaps. Largest differences between the engines:

| Measure | Largest gap |
|---|---|
| A day's return | 3.4e-11 (the largest unit-step bound added: 1.6e-8) |
| Worst fall F | 1.4e-10 |
| Customer fees a year | 2.9e-10 |
| Gas a year | 7.0e-11 |
| Distance from target | 2.1e-9 |
| Largest swap, largest day's turnover, smallest swap | 2.0e-10, 1.7e-10, 2.1e-10 |
| A booked fee against the cost model | 9.1e-13 USD |

The match rule's exact equalities (PLAN.md 12.2) held on every pair.

## 12.4 The defaults on NautilusTrader

Equal to run 0's section 9.3 output (`same_as_reported_run`: true; no difference to triage).

| Bracket | Default | App's cap for 30% / 50% | Label | Highest 1x median fees | Fee headroom | Fees at 2x (median) | Boom check |
|---|---|---|---|---|---|---|---|
| Up to 5,000 USD | 50%, cap 1 | 2 / 1 | MEETS THE FEE LIMIT AT MEASURED COSTS, NOT WITH COSTS DOUBLED | 0.191% | 1.31 | 0.23-0.38% | **NOT ROBUST (boom)** |
| Above 5,000 USD | 50%, cap 1 | 2 / 1 | the same | 0.189% | 1.32 | 0.26-0.38% | ROBUST (boom) |

The small-wallet default moves without the boom years: to 30% with a cap of 2 without 2017 or without the best year,
to 30% with a cap of 1 without the best two, and to no band without 2019 (a per-year check, not one of the two the label reads). The default above 5,000 USD stays in all 8
removals.

## 12.3 What the app may show, at the two offered bands

**Item 2 and item 7: per wallet size, medians over Kraken's 1x 12-month windows** (Binance's and Kraken 2x fees next
to them; gas is ours):

| Band, cap | Wallet | Rebalances a month | Customer fees a year | Binance 1x | Kraken 2x | Days out of band a year | Held back | Our gas a year |
|---|---|---|---|---|---|---|---|---|
| **50%, 1 (default)** | 500 | 0.16 | 0.141% | 0.115% | 0.281% | 2 | 13.7% | 0.45 USD |
| | 5,000 | 0.16 | 0.191% | 0.153% | 0.383% | 2 | 1.4% | 0.60 USD |
| | 15,000 | 0.16 | 0.189% | 0.162% | 0.378% | 2 | 0.6% | 0.60 USD |
| | 50,000 | 0.16 | 0.145% | 0.130% | 0.290% | 2 | 0.1% | 0.60 USD |
| 30%, 2 (customer's option) | 500 | 0.41 | 0.216% | 0.195% | 0.432% | 6 | 19.4% | 1.20 USD |
| | 5,000 | 0.41 | 0.282% | 0.257% | 0.563% | 5 | 1.9% | 1.20 USD |
| | 15,000 | 0.41 | 0.298% | 0.275% | 0.597% | 5 | 0.6% | 1.20 USD |
| | 50,000 | 0.41 | 0.249% | 0.230% | 0.498% | 5 | 0.1% | 1.20 USD |

At 5,000 and 15,000 USD the 30% band costs more than the 0.25% limit even at measured fees. The app shows each
setting's fee estimate; the default is the 50% band.

**Item 5: the most trades back to the mix in any 30 days at the default** (limit fixes included), the largest over the
default's runs and the mixes of each crypto share: 1 at 20% crypto, 2 at 30-40% and 60%, 3 at 50%, 4 at 70%, 7 at 78%.
Near the Steady limits, limit fixes add trades, as in November.

**Item 6: trade sizes at the default.** The largest single swap at the default is 52.5% of the wallet: the first buy
of the larger coin in a 70%-crypto mix (25% or 75% BTC). Later trades back to the mix reach 33.2% (30% crypto, all
ETH), more than the first buy in 9 of 27 mixes. The auto-trading caps should use `summary.json`'s item 6 maxima. The
smallest band, reset or first-buy swap was 9.98 USD at 500 USD (60% crypto), 10.04 at 5,000, 10.12 at 15,000 and
10.50 at 50,000 (40% crypto), at the fill. 3 default swaps filled under 10 USD (edge case 8); the full table, per
crypto share and setting, is in `summary.json` (`item_6_trade_sizes`).

## 12.5 Risk labels (the worst real fall at every offered setting, both sources, both cost levels, 9,280 runs a mix)

Customer wording: "worst drop in 2017-2022 (any 12 months or the whole period)". Line: Steady's 35% as read.

| Crypto share | Mix (BTC share of the crypto) | Worst drop | Label |
|---|---|---|---|
| 20% | 25% / 50% / 75% / 100% BTC | 34.1% / 31.8% / 30.7% / 29.4% | **Steady** |
| 20% | all ETH | 40.4% | Balanced or Bold |
| 30% | any | 38.8-51.3% | Balanced or Bold |
| 40-78% | any | 49.2-78.3% | Balanced or Bold |

At the default (50%, cap 1) alone the 20%-crypto mixes fell 25.6-35.5%; the label takes the worst offered setting,
which is the 30% band for every Steady mix. 20% crypto with 25% BTC is 0.9 points inside the line.

**Item 8, the reshuffled fall** (a description; shown only if `risk-officer` and the owner choose): at the default, on
the Kraken 1x 5,000 USD windows, the four Steady mixes' median reshuffled fall is 22.6-26.1% and the largest over the
60 windows 36.9-41.8%, past 35%.

**Item 4, the worst single day** at the default for the Steady mixes: 6.5-8.6% (all ETH at 20% crypto: 9.3%).

## Compared with November (hold-mix-cap, placeholder fees, reference engine)

- The default above 5,000 USD is unchanged: 50%, cap 1.
- The default up to 5,000 USD moves from 30% with a cap of 2 to 50% with a cap of 1, because of the measured fees.
  That is the owner's aim of not trading when fees cost too much.
- Steady labels go from November's 2 to 4. The measure changed (now every offered setting, full runs and 12-month
  windows, four wallet sizes, 1x and 2x), and so did the costs and the minimum. Most of the gain comes from counting
  only the two offered bands and the caps a customer can pick (L2): on this run's reference rows, every tested band
  and cap would leave 1 mix Steady.

## Known weaknesses

- The defaults pass the fee limit at measured costs only. The costs are one evening of quotes. PLAN.md 12.7 requires a
  NautilusTrader rerun of each default's 1x runs with re-measured costs before launch, and a default that then fails
  the fee limit is withdrawn.
- The small-wallet default is NOT ROBUST to the boom years.
- In-sample: chosen and described on 2017-2022 only. No validate or test bar read; validate-window looks used: 0.
- One mix (20% crypto, 25% BTC) is 0.9 points inside Steady's line.

## Files

- `summary.json`: the rerun's report (12.3-12.5 in full, the match record).
- `runs.csv.gz`: one row per pair (250,560 rows, 35.8 MB, tracked whole).
- `start.json`, `RUNLOG.jsonl`: the start record and the rerun's start and end lines.
