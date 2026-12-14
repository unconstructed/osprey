# hold-mix-fees: run 0 results (SCOUTING, reference engine)

Written by the lead (owner's "cheaper way", 2026-12-14). Every number here is from run 0 on the **reference engine**
and is labelled "SCOUTING, measured costs, train years 2017-2022, reference engine, 10 USD minimum". **The numbers
the app may show come from the NautilusTrader rerun**, in [nautilus/NAUTILUS.md](nautilus/NAUTILUS.md) (PLAN.md
section 12.3), not from this file. Sources: `decision.json`, `runs.csv.gz` and `falls.csv` in this folder (byte
copies of `results/hold-mix-fees/run0/`), and run 0's `summary.json` and `start.json`.

## In plain words

- With the measured fees, **every wallet size gets the same suggested setting: rebalance when a coin is 50% off its
  target, at most once in any 30 days.** Wallets up to 5,000 USD move from the owner's November default (30%, at most
  2 in 30 days). Wallets above 5,000 USD keep theirs.
- The reason is fees. At 5,000 USD the 30% band costs a median 0.28% of the wallet a year on Kraken prices (0.26% on
  Binance's), over the 0.25% fee limit. The 50% band costs 0.19% (0.15%).
- The setting passes the fee limit at today's measured fees, **not if fees doubled** (then its median reaches 0.38% at
  5,000 USD). So both defaults carry the label "MEETS THE FEE LIMIT AT MEASURED COSTS, NOT WITH COSTS DOUBLED", as
  the plan's fallback (L1) allows.
- **The 10 USD minimum changed no decision.** The fees did. It holds back about 14% of swaps in a 500 USD wallet,
  under 2% at 5,000 USD, and almost none above.
- Only 4 of the 27 mixes stay within Steady's 35% worst fall: the 20%-crypto mixes that hold some BTC.
- Everything came out as section 1 expected, except that at doubled costs the 50% band still passes at 500 USD on
  Binance's prices (0.217%).

## Run record

| | |
|---|---|
| Commit | `cd4787e` (clean tree) |
| Tiers on that commit | full 4,272 passed, 9 xfailed, 100% branch coverage of `lab/` (12,086 statements, 3,564 branches), 3,048 s at `-n 4`; deep profile 4,254 passed, 9 xfailed, 1,273 s; ruff clean; the tree clean before and after |
| Config hash | `5b222f7007892951…` |
| Data | snapshot `6914f1d7a5c206c8`, train closes only (up to 2023-01-01), Kraken and Binance daily |
| A1 projection | 180.3 CPU-minutes on an idle machine (PLAN.md row A1); the start record's own timing 195.8, under 300 |
| Run | 2026-12-14 11:10-12:04 UTC, 4 workers, 3,214 s (grid 3,068 s) |
| Runs | 1,121,472 logged, **0 failed**; 71,118 checks; counts equal to section 11 in every row |
| Checks passed | the minimum check, the keep check and the fee check on every run; 1,269,216 path checks; 124,608 independent books; the M0 identity (68,040) and limit-only parity (3,078); the HMC cross-check **equal** on all 1,134 configurations |
| Steady as read | min cash 0.20, coin cap 0.60, budget 0.35, L 2, cap choices [1, 2, 4, 8, none] |

## The app rule (section 9.3), by wallet-size bracket

| Bracket | Default | Cap for 30% / 50% (N_G) | Label | Highest 1x median fees | Fee headroom | Fees at 2x (median) |
|---|---|---|---|---|---|---|
| Up to 5,000 USD | 50%, cap 1 | 2 / 1 | MEETS THE FEE LIMIT AT MEASURED COSTS, NOT WITH COSTS DOUBLED | 0.191% a year (Kraken 5,000) | 1.31 | 0.23-0.38% |
| Above 5,000 USD | 50%, cap 1 | 2 / 1 | the same | 0.189% (Kraken 15,000) | 1.32 | 0.26-0.38% |

Both brackets needed the fallback: at doubled costs no offered band meets the 0.25% fee limit at 5,000 or 15,000
USD. The 30% band fails at measured costs at 5,000 USD (0.282% Kraken, 0.257% Binance) and 15,000 USD (0.298%,
0.275%); it passes at 500 USD (0.216%, 0.195%) and 50,000 USD (0.249%, 0.230%).

**Boom-year check (for the report only).** Above 5,000 USD: ROBUST (boom), the default stays in all 8 removals. Up to
5,000 USD: **NOT ROBUST (boom)**. Without 2017, or without the best year, it moves to 30% with a cap of 2; without the
best two years, to 30% with a cap of 1; without 2019 (a per-year check, not one of the two the label
reads), no band meets the conditions.

## Rules A-D per source, wallet size and cost level

Rule A's band b* and its cap (NNN = no band passes):

| | 500 1x | 500 2x | 5,000 1x | 5,000 2x | 50,000 1x | 50,000 2x |
|---|---|---|---|---|---|---|
| Kraken | 30%, 2 | NNN | 50%, 1 | NNN | 30%, 2 | NNN |
| Binance | 20%, 2 | 50%, 1 every 60 days | 50%, 1 every 60 days | NNN | 30%, 2 | 50%, 1 every 60 days |

- Rule B's caps by band (N\*), the same at both cost levels: Kraken 8 at 10%, 4 at 15% and 20%, 2 at 30%, 1 at 50%,
  at every wallet size. Binance the same except 2 at 20% (500 and 5,000 USD) and 1 every 60 days at 50%, which the
  app rule rounds up to 1 (N\*_app = max(N\*, 1), section 9.2). 5%: more than 8 everywhere.
- Rule D (5,000 USD headline): band 50%, cap 1, **NOT ROBUST** (at 2x no band passes on Kraken's prices at any wallet
  size, so the robust b* is "none" at every wallet size). Rule C: EVIDENCE FOR A LIMIT AT 2, value test SUPPORTED on both sources at both cost levels.
  Steady's limit of 2 is unchanged.

## What the minimum changed (M0, no minimum, Kraken 1x)

| | Rule A with the minimum | Without (M0) | Fees at the chosen band, with / without |
|---|---|---|---|
| 500 USD | 30%, cap 2 | 30%, cap 2 | 0.216% / 0.219% |
| 5,000 USD | 50%, cap 1 | 50%, cap 1 | 0.191% / 0.191% |

The same bands and caps with and without the minimum. The defaults moved because of the measured fees.

**The minimum at the defaults (50%, cap 1),** pooled over each setting's windows:

| | Swaps held back (share of kept + sent) | Small limit-fix swaps (under 10 USD, always sent) |
|---|---|---|
| Kraken 500 1x | 13.7% (784 of 5,733) | 321 swaps over 1,620 window-years; 48 USD of our gas in all |
| Binance 500 1x | 14.5% | 270 over 1,404 |
| Kraken 5,000 1x | 1.4% | 25 over 1,620 |
| 15,000 and 50,000 USD | 0.1-0.6% (both sources) | 1-10 |

A close where the minimum held back the coin that left its band came 15 times in 1,620 Kraken 500 USD windows, and
never at 5,000 USD or above. One forced swap (a coin that had to be sent to keep a Steady limit) in 1,620. Section
9.4's small limit-fix swaps cost us about 0.03 USD of gas per customer a year at 500 USD: immaterial.

## Compared with hold-mix-cap run 0 (November, placeholder fees, no minimum)

- The rule D headline is the same: 50%, cap 1.
- The owner's November default of 30% with a cap of 2 for wallets up to 5,000 USD was read from that study's tables
  at placeholder fees, where the 30% band cost about 0.09% a year at 5,000 USD. At measured fees it costs 0.28%.
- The HMC cross-check (M0 against HMC run 0's `runs.csv`) is equal on all 1,134 configurations. Closeness numbers
  (days out of band, rebalances) are unchanged wherever the minimum does not bind.

## Risk labels on the reference engine (section 12.5's measure, for the record)

4 of 27 mixes are Steady (worst real fall at most 35%): 20% crypto with 25% (34.1%), 50% (31.8%), 75% (30.7%) and
100% (29.4%) of it in BTC. 20% crypto all in ETH fell 40.4%; every mix with 30% crypto or more fell 38.8-78.3%. **The
app's labels come from the NautilusTrader rerun** (NAUTILUS.md).

## Expectations against results (PLAN.md section 1)

| Expected | Result |
|---|---|
| 30% band about 0.29% and 50% about 0.19% a year at 5,000 USD, Kraken 1x | 0.282% and 0.191% |
| At 2x no band passes at 500 or 5,000 USD | True at 5,000 on both sources and at 500 on Kraken; Binance 500 2x passes at 50% (0.217%) |
| The default for wallets up to 5,000 USD moves to 50%, cap 1 | Yes |
| The minimum rarely binds at 5,000 USD and above | 1.4% of swaps held back at 5,000, under 1% above |
| Rule C's evidence for 2 does not move | It does not |

## Readings, deviations and weaknesses

- No deviation from PLAN.md. The readings used are those pinned in `holdmin.READINGS_PINNED` and `run.py`'s
  `INTERPRETATIONS` (amendment B1), recorded in `start.json`.
- The defaults pass the fee limit at measured costs only, and the small-wallet default is NOT ROBUST to the boom
  years. Both are labelled, as the plan requires.
- The costs are one evening of quotes (`reports/costs/2026-11-25.md`). Before launch each default's 1x runs are rerun
  with new costs, and a default that then fails the fee limit is withdrawn (PLAN.md 12.7).
- In-sample: the defaults are chosen and described on the same 2017-2022 years. No validate or test bar was read.
  Validate-window looks used: 0.

## Files

- `decision.json`, `runs.csv.gz` (53,460 rows), `falls.csv`: tracked copies of run 0's outputs.
- `RUNLOG.jsonl`: run 0's start and end lines.
- Full tables: `results/hold-mix-fees/run0/` (not tracked).
