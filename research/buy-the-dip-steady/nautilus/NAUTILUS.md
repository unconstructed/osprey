# buy-the-dip-steady on NautilusTrader (amendment N1, rerun 1)

Written by the lead, 2026-12-12, from `rerun1/summary.json` and `rerun1/runs.csv.gz`. **Audited (AUDIT.md,
2026-12-12: PASS)**; its four required fixes are applied. No number below reaches the app before `risk-officer`'s check and
the owner's OK (PLAN.md amendment N1, point 6).

## What ran

- **Rerun 1** of amendment N1 (PLAN.md section 12), on commit `a76cefa`, from a clean tree, after the full tier
  (4036 passed, 9 xfailed, 100% branch coverage of `lab/`), the deep profile (4018 passed, 9 xfailed) and ruff passed
  on that commit. Config hash `565f8706…`. Started 2026-12-12 02:52 UTC, complete 02:54 UTC on 4 workers.
- **Rerun 0** (on `4c0a423`) stopped on stop rule 5 after about 2 minutes, before any number was reported: a fee
  check that holds bit for bit on the reference engine only (TESTING.md #107; the PLAN.md row "N1 rerun 1"). Its
  partial outputs stay in `results/buy-the-dip-steady/nautilus/rerun0/`; none of its numbers is used. Rerun 1 is the
  first of the two more reruns N1 point 5 (f) allows; one is left.
- **The runs, as N1 point 1 lists them:** 6,114 NautilusTrader runs, 0 failed: the default ladder (0.10, 0.10, 0.10,
  1.00) and the deepest ladder (0.10, 0.20, 0.10, 1.00), at ceilings 10%, 15%, 20% and 25%, starts A-D, over the 188
  windows of the four fit pools (Kraken 1x 5,000 USD, Kraken 2x 5,000 USD, Kraken 1x 500 USD, Binance 1x 5,000 USD):
  3,008 runs per ladder; plus 98 dca twins of the suggested start. Each paired with a fresh reference run.
- **Data:** run 0's bars, train window only (closes up to 2023-01-01), snapshot `6914f1d7a5c206c8`; both panels'
  hashes and row counts are run 0's (Kraken 2,190 rows, 2018-01-13 missing; Binance 1,963 rows from 2017-08-18).
  No validate or test bar was read.

## 1. The match (N1 point 2): met

| Check | Result |
|---|---|
| Fresh reference runs reproducing run 0's F, `events_hash` and `orders_hash` bit for bit | 6,114 of 6,114 |
| Pairs inside the match rule (F within 1e-6 of run 0's; events, order closes, order kinds, reasons and leg flags equal; each leg's USD within 1e-6 of the wallet) | **6,114 of 6,114** |
| Largest F gap | 8.1e-11 of the wallet |
| Largest leg USD gap | 1.2e-10 of the wallet |
| Largest fee Nautilus booked off the cost model | 5.0e-13 USD (the check stops at 1e-9) |
| Gaps triaged | none: no pair fell outside the rule |

The two engines made the same decisions on every run, filled them at the same prices and booked the same fees to
round-off. The documented differences of the Nautilus dollar runner (units rounded down to 12 decimals; a leg below
one 12-decimal unit step not sent; decisions on weights to 12 decimals; an order above the cash refused;
`lab/runner/nautilus_dollars.py` and TESTING.md #104, #105) stayed far inside the tolerance on every run. **So "with
any settings" is allowed for the worst real fall** (N1 point 3): run 0 ranked every setting by its real falls, and the
deepest ladder led every other setting by at least 0.0002, 200 times the tolerance.

Every number below that run 0 also logged equals run 0's to round-off: the falls within 8.1e-11, fees a year within
1.4e-10 percentage points, the counts exactly. The reshuffled falls are new: run 0 computed them for only a few runs.

## 2. Section 13, point 6 (N1 point 4): the range stands

| Ceiling | Worst real fall, any settings (the run that gave it) | Outcome |
|---|---|---|
| 10% | 12.4% (Kraken 1x 500 USD, deepest ladder, start C, window 3) | FITS |
| 15% | 19.6% (Kraken 2x 5,000 USD, deepest ladder, start A, window 8) | FITS |
| 20% | 25.8% (Kraken 2x 5,000 USD, deepest ladder, start C, window 11) | FITS |
| 25% | 31.6% (Kraken 2x 5,000 USD, deepest ladder, start C, window 1) | FITS (not offered) |

No rerun run's fall is above 35% and none failed, so no ceiling is dropped: the plan's range stays 10-25%, its top
(25%) 3.40 points inside 35%. The owner's answer of 2026-12-10 names 10%, 15% and 20% for the app, once this audit,
`risk-officer`'s check and the owner's OK are done; 20%, the suggested start's ceiling, stands. The worst falls are each ceiling's largest F over its 1,504 dip runs; ties would be broken by N1's
order, and there were none.

## 3. The numbers for the app (N1 point 3)

**Per offered ceiling** (the settings screen). The reshuffled fall is the larger of the two ladders' largest, over
the ceiling's 196 decision-pool runs each (Kraken 1x 5,000 USD); sales, busiest 30 days and fees are the default
ladder's 196 decision-pool runs; the held-back share is the default ladder's 196 Kraken 1x 500 USD runs.

| Ceiling | Worst real fall, any settings | Reshuffled fall, riskiest settings tested (runs above 35%) | Sales back to the ceiling in 2 years, median (largest) | Most orders in 30 days | Fees a year, median (gas apart) | Buy swaps held back at 500 USD |
|---|---|---|---|---|---|---|
| 10% | 12.4% | 18.8% (0 of 392) | 13 (24) | 7 | 0.10% (0.07%) | 87% |
| 15% | 19.6% | 28.8% (0 of 392) | 20 (37) | 8 | 0.17% (0.09%) | 78% |
| 20% | 25.8% | 38.1% (12 of 392: 5 default, 7 deepest) | 26 (45) | 10 | 0.23% (0.10%) | 68% |
| 25% (not offered) | 31.6% | 45.7% (121 of 392: 50 default, 71 deepest) | 30 (50) | 11 | 0.31% (0.11%) | 57% |

Median reshuffled falls, default ladder: 12.6%, 19.4%, 25.0% and 31.1%.

**At the suggested start** (20%, Y 10%, Z 10%, X 10%, M 100%; starts B and D, 75% BTC):

| Measure | Value |
|---|---|
| Worst real fall, these settings (376 dip runs, four pools) | **21.3%** (Kraken 2x 5,000 USD, start B, window 12) |
| Reshuffled fall (98 decision-pool runs) | median 24.7%, largest **34.7%**, 0 runs above 35% |
| Sales back to the ceiling in 2 years | median 26, largest 39 |
| Most orders in any 30 days | 9 orders, buys and sales together (the most sales in any 30 days: 7) |
| Fees a year, median | 0.23% (gas, which we pay, 0.10%) |
| Buy swaps held back at 500 USD | 69% |
| Against buying the same total in 12 monthly pieces (T_dca = end value / the dca twin's − 1, 98 pairs; a description) | median +2.3%, ahead in 72% of the 98 tests (49 two-year periods, starts B and D) |

## 4. The draft wording, filled in

`risk-officer`'s draft (reports/risk-officer/2026-12-10-buy-the-dip-steady-range.md, section 4), with the rerun's
numbers. Changes from the draft: the busy month is up to 7 sales, and up to 9 trades with buys and sales together
(the draft said 8); the 500 USD sentence counts coin swaps and says how much money that was; the settings screen adds
the reshuffled fall, as the owner's answer 3 asks.

> **Buy the dip, Steady version.** When the price of your BTC and ETH mix falls 10% below its highest daily close of
> the past year, this tool buys crypto (75% BTC, 25% ETH) with 10% of your cash. It buys another 10% at each further
> 10% fall, until all of that cash is used. It never lets crypto grow past 20% of your wallet. It stops buying at 18%,
> and if prices rise and lift crypto above 20%, it sells back to 18% at the next daily check.
>
> In tests on 2017-2022 prices, the worst drop of the wallet over any two-year period was 21% with these settings,
> and 26% with any settings at this ceiling. If the same days had come in a worse order, the drop could have reached
> almost 35% with these settings, and 38% with the riskiest settings tested.
>
> Because it sells into rises, it sold about once a month (a median of 26 times in two years, and up to 7 times in a
> busy month; up to 9 trades, buys and sales together). Trading fees came to about 0.2% of the wallet a year; we pay
> the network fee.
>
> Each coin purchase must be at least 10 USD. A smaller one stays in your cash. In a 500 USD wallet, about 7 in 10
> coin swaps were held back this way, about a third of the money it meant to spend, so the tool bought less.
>
> These results are hypothetical and come from past prices. They do not promise future results, and a future drop can
> be deeper.

Settings screen (worst drop with any settings / worst drop if the days came in a worse order, riskiest settings
tested / sales in two years, median / buy swaps held back at 500 USD):
- 10%: 12% / 19% / 13 / 87%
- 15%: 20% / 29% / 20 / 78%
- 20%: 26% / 38% / 26 / 68%

At 10% and 500 USD, nearly 9 in 10 buy swaps stay in cash; the app should say plainly that the tool will barely buy
there.

## 5. What this does not show

- **Past prices, train years only** (2017-2022). The validate and test years were not read.
- **The reshuffled fall decides nothing** (amendment O1); it is shown next to the real fall at the owner's request.
  At 20%, 12 of the 392 runs of the two ladders reshuffle past 35%; at the suggested start none of its 98 do.
- **T_dca is a description**, not a claim that the tool beats monthly buying.
- **Only two ladders were rerun**, the default and the deepest, as N1 lists: the worst fall "with any settings"
  rests on run 0's ranking of all 54 ladders plus the match, as N1 point 3 explains.
- **The 35% test is the worst real fall, by the owner's choice.** Steady's 35% budget in `config/risk_levels.yaml` is
  written as a Monte Carlo (reshuffled) 95th-percentile fall. For this tool the owner chose the worst real fall
  instead (amendment O1, 'Fall measure: worst'). Measured the reshuffled way, 20% passes at the suggested start
  (34.7%) but not with the riskiest settings tested (38.1%; 12 of 392 runs above 35%).
- **"Any settings" means the settings tested:** the 54 ladders and the four starts the plan tested (crypto at the
  start of 0 or the ceiling minus 2 points, 50% or 75% BTC). The app must not offer other choices under this wording.
- **Auto-trade only** (the owner, 2026-12-10): the sales back to the ceiling must happen at the next daily check.

## Files

- `rerun1/summary.json`: every number above, as the script computed it.
- `rerun1/runs.csv.gz`: one row per pair (6,114): the keys, run 0's F, the fresh reference run's check, the match
  result and the Nautilus run's measures. SHA-256 `07f824ef…` (in `summary.json`).
- `rerun1/start.json`, `start.json` (rerun 0) and `RUNLOG.jsonl`.
- The full tables: `results/buy-the-dip-steady/nautilus/rerun1/` (untracked).
