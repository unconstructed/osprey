# buy-the-dip-steady: results of run 0 (SCOUTING)

> **SCOUTING ONLY.** The lab's reference engine with dollar buys (`lab/runner/dipsteady.py` on
> `lab/runner/dollars.py`), not NautilusTrader. Costs as `config/costs.yaml` holds them (measured, owner-approved
> 2026-11-25). Kraken and Binance daily candles stand in for prices on Base. Train years 2017-2022 only: no validate or
> test bar was read. Nothing here is ready for paper; the numbers a customer sees must first be rerun on NautilusTrader,
> which needs dollar orders in that engine (PLAN.md sections 12 and 13, point 6).
> - **Run:** run 0, the only run. Commit `38ada55`, clean tree, config hash `142ecf83…`, snapshot `6914f1d7a5c206c8`.
>   291,008 runs, 0 failed, 3,033 s on 2 workers (record at the end).
> - **Every number below** was recomputed from `results/buy-the-dip-steady/run0/runs.parquet` (and, for the Monte
>   Carlo falls, `decision.json`'s rerun record) by the scripts `results_numbers.py` and `results_d3.py` in the
>   session scratchpad (`/tmp/claude-0/s/314200414048/scratchpad/dipsteady/`), and agrees with `decision.json`.

## In short

- **Every ceiling fits Steady on the reference engine** (the NautilusTrader rerun must confirm it before the app shows anything). At 10%, 15%, 20% and 25% crypto, every one of the 54 settings, at all 4 start wallets,
  in all 4 test pools (Kraken, Kraken at double costs, Kraken with a 500 USD wallet, Binance) kept its worst two-year
  fall within Steady's 35%. **Steady range: 10% to 25%. Top ceiling c\* = 25%.**
- **Suggested start:** ceiling 25%, Y 10%, Z 10%, X 10%, M 100%: "When crypto falls 10% from its highest close of the
  past year, buy crypto with 10% of my cash, and another 10% at each further fall of 10%, until all of that cash is
  used, but never above 23% crypto. At each daily check, if crypto is above 25%, sell back to 23%."
- **Both labels ROBUST:** each pool on its own, and Kraken without the windows that touch 2017, gives the same ceiling
  and the same setting.
- **The margin at 25% is thin:** the worst fall over everything was 31.6% (Kraken at double costs), 3.4 points under
  35%. At 20% it was 25.8% (9.2 points of room), at 10% 12.4%.
- **The safety comes from the ceiling's sales, not from buying on dips.** The same ladder that only stops buying at the
  ceiling (and does not sell back) fell 70-72% at every ceiling, and fails. With the sales, the default sells a median
  28-32 times in two years.
- **Other orderings of the same days look worse:** reshuffling the default's daily returns (Monte Carlo), the fall
  exceeded 1 time in 20 has a median of 30-33% per start and reaches 41-45% in the worst windows. This describes; it
  does not decide (the deciding measure is the worst real fall, owner's answer O1).
- **Against buying the same money monthly:** ahead in 63-76% of runs by start, ending a median of about 3% above the monthly plan's end value.

## In plain words

**What the tool is.** Buy-the-dip with a ceiling on crypto. It buys BTC and ETH with slices of the customer's USDC
when the BTC/ETH mix falls from its one-year high, and at each daily check it keeps crypto at most c of the wallet:
buys stop 2 points below c, and if a rise carries crypto above c, the next check sells back to 2 points below c (the
"trim" reading, which the owner chose, amendment O1). Every coin swap in a buy must be at least 10 USD, or it is held
back in cash.

**What was tested.** Four ceilings (10, 15, 20, 25%), all 54 ladder settings the app offers for buy-the-dip, four
start wallets (all cash, or already at the buy stop, each with BTC at 50% or 75% of the crypto), in 49 two-year
windows starting each month from January 2017 (41 on Binance, whose data start in August 2017). A ceiling counted as
Steady only if every setting at every start in every pool kept its **worst fall** (the largest drop of the wallet's
value from a peak, in any window) at or below 35%.

**What came out.** All four ceilings pass with room at 10-20% and a small margin at 25%. Since the rule takes the
highest ceiling that passes, the suggested ceiling is 25%, and at 25% the setting that puts the most cash to work is
the fine-grained ladder above (ten small buys, 10% apart). Because the ceiling holds crypto near 23-28% at most, the
wallet stays about three-quarters in USDC: at the end of a window a median 77% of the wallet was still USDC.

**What it means for the app.** Only if the NautilusTrader rerun (which first needs dollar orders in that engine) confirms these falls could the app offer this tool under Steady at any of the four ceilings, with every
ladder choice, under the conditions run 0 tested (trim, the 10 USD minimum, daily checks). Two cautions for the owner:
the 25% ceiling has only 3.4 points of room on the real 2017-2022 path and none in many reshuffled histories (the default's Monte Carlo fall is above 35% in 9 to 16 of the 49 windows per start), so a later
measure (the NautilusTrader rerun, or a Monte Carlo label if the owner chooses one) could cut it (section 13, point
6); and the tool sells into every rise, about once a month on average and up to 9 sales in a busy month.

## The headline, as the pre-registered rules give it

**Steady range: 0.10, 0.15, 0.20, 0.25. c\* = 0.25. Default (Y, Z, X, M) = (0.10, 0.10, 0.10, 1.00). Ceiling label:
ROBUST. Default label: ROBUST.**

### D1: each ceiling's fit

A ceiling FITS when no completed trim dip run of it, in any of the four fit pools, has F > 0.35 and none failed.
W below is the largest F over the pool's windows, then over all 54 settings and 4 starts.

| Ceiling | Fit | W Kraken 1x 5,000 | W Kraken 2x | W Kraken 500 USD | W Binance | Largest W, margin to 35% | Run that gave it (setting Y, Z, X, M; start; pool; window start) | Its Monte Carlo fall |
|---|---|---|---|---|---|---|---|---|
| 0.10 | FITS | 0.1227 | 0.1241 | 0.1243 | 0.1214 | 0.1243, +0.2257 | (0.1, 0.2, 0.1, 1.0), C, Kraken 500 USD, 2017-04 | 0.148 |
| 0.15 | FITS | 0.1946 | 0.1964 | 0.1938 | 0.1884 | 0.1964, +0.1536 | (0.1, 0.2, 0.1, 1.0), A, Kraken 2x, 2017-09 | 0.246 |
| 0.20 | FITS | 0.2563 | 0.2584 | 0.2561 | 0.2447 | 0.2584, +0.0916 | (0.1, 0.2, 0.1, 1.0), C, Kraken 2x, 2017-12 | 0.358 |
| 0.25 | FITS | 0.3134 | 0.3160 | 0.3126 | 0.3045 | 0.3160, +0.0340 | (0.1, 0.2, 0.1, 1.0), C, Kraken 2x, 2017-02 | 0.339 |

- Every one of the 162,432 trim dip runs of the four fit pools (42,336 in each Kraken pool, 35,424 on Binance) completed. At every ceiling all 54 settings fit at every start in every
  pool, and all 54 are usable. No ceiling fits above a failure (no flag).
- The worst falls rise about linearly with c (1.24 to 1.31 × c). They are well below the plan's rough pointer of
  1 − exp(−k·c) with k 2.1-2.7 (41-49% at 25%), because the sales keep crypto from riding a boom to its peak.
- The deepest runs are deep ladders (Z 20%, X 10%, M 100%) in windows that start in 2017 and hold the 2018 crash.
- **Usability at c\* (D1.4):** a setting is usable when it sent at least one ladder buy in at least 25 of the 49
  decision-pool windows at every start. At 0.25 all 54 are usable: the fewest active windows of any setting at any
  start is 49 of 49 (at 0.10 it is 43).
- **The default (D1.6),** by median δ_sent (the USD the ladder sent, over the cash at the start of the run) over its
  196 decision-pool runs at 0.25:

| Setting (Y, Z, X, M) | Median δ_sent | Its largest W at 0.25 |
|---|---|---|
| **(0.10, 0.10, 0.10, 1.00)** | **0.8294** | 0.3033 |
| (0.10, 0.20, 0.10, 1.00) | 0.7125 | 0.3160 |
| (0.20, 0.10, 0.10, 1.00) | 0.7113 | 0.3033 |
| (0.10, 0.05, 0.10, 1.00) | 0.6820 | 0.2544 |
| (0.10, 0.20, 0.10, 0.50) | 0.6519 | 0.2543 |

  The default leads by 0.117, far outside the 1e-12 tie band: no tie rule was needed.

### D2: each pool on its own, and the boom pool

| Pool | Its own top ceiling | Its own setting | Runner-up (median δ_sent) |
|---|---|---|---|
| Kraken 1x 5,000 USD | 0.25 | (0.10, 0.10, 0.10, 1.00), 0.8294 | (0.10, 0.20, 0.10, 1.00), 0.7125 |
| Kraken 2x 5,000 USD | 0.25 | same, 0.8237 | (0.10, 0.20, 0.10, 1.00), 0.7100 |
| Kraken 1x 500 USD | 0.25 | same, 0.6431 | (0.20, 0.10, 0.10, 1.00), 0.6069 |
| Binance 1x 5,000 USD (41 windows) | 0.25 | same, 0.7586 | (0.10, 0.20, 0.10, 1.00), 0.6757 |
| Boom pool (Kraken 1x without BTC's best year) | 0.25 | same, 0.7981 | (0.10, 0.20, 0.10, 1.00), 0.6739 |

- The boom pool removes **2017** (BTC +1,304% on Kraken's closes, the best train year) and keeps windows 12..48
  (37 windows starting January 2018 to January 2021). Its worst falls by ceiling: 0.118, 0.190, 0.255, 0.312; all
  54 settings usable at 0.25.
- All four fit pools are **binding** (each one's own top is 0.25), so both labels are ROBUST. Since 0.25 is the top
  of the grid, ROBUST here means only that no pool cuts the range; the grid cannot show how much higher a ceiling
  would still fit.

## The table per ceiling and per setting

The full table (4,320 rows: pool, reading, ceiling, setting, start, with W and its window, Q, active windows, usable,
median δ_sent, medians of T_dca and G, fixes, busiest-30-days orders, held-back legs) is
[summary.csv](summary.csv); one row per run is [runs.csv.gz](runs.csv.gz).

**Orders in the busiest 30 days** (buys and sales, at most one a day), decision pool: at the default, a median of
4-5 / 6-7 / 6-7 / 7-9 by start at ceilings 0.10 / 0.15 / 0.20 / 0.25, at most 7 / 8 / 10 / 11; over every setting and start
at most 8 / 9 / 11 / 12.

**At c\* = 0.25, the 10 settings closest to the budget** (largest W over all pools and starts):

| Setting | Largest W | Margin | Pool, start, window | Median δ_sent |
|---|---|---|---|---|
| (0.1, 0.2, 0.1, 1.0) | 0.3160 | 0.0340 | Kraken 2x, C, 1 | 0.713 |
| (0.3, 0.2, 0.1, 1.0) | 0.3111 | 0.0389 | Kraken 500, C, 11 | 0.570 |
| (0.2, 0.2, 0.1, 1.0) | 0.3100 | 0.0400 | Kraken 2x, C, 7 | 0.643 |
| (0.2, 0.1, 0.1, 1.0) | 0.3033 | 0.0467 | Kraken 500, C, 11 | 0.711 |
| (0.1, 0.1, 0.1, 1.0), the default | 0.3033 | 0.0467 | Kraken 500, C, 11 | 0.829 |
| (0.3, 0.1, 0.1, 1.0) | 0.2991 | 0.0509 | Kraken 500, C, 3 | 0.622 |
| (0.3, 0.2, 0.1, 0.5) | 0.2837 | 0.0663 | Kraken 500, C, 12 | 0.514 |
| (0.2, 0.2, 0.1, 0.5) | 0.2783 | 0.0717 | Kraken 500, C, 9 | 0.593 |
| (0.3, 0.2, 0.25, 1.0) | 0.2713 | 0.0787 | Kraken 500, D, 6 | 0.518 |
| (0.1, 0.1, 0.1, 0.5) | 0.2583 | 0.0917 | Kraken 2x, C, 11 | 0.559 |

The shallowest setting at 0.25 is (0.2, 0.05, 0.25, 0.5), W 0.2414. The settings that send the most cash
(small pieces, M 100%) are also the ones closest to the budget: the default ties for fourth closest with (0.2, 0.1, 0.1, 1.0): both have the same worst run (Kraken 500 USD, start C, window 11, 0.3033).

**At c\* = 0.25, the 10 settings with the largest median δ_sent:** (0.1, 0.1, 0.1, 1.0) 0.829; (0.1, 0.2, 0.1, 1.0)
0.713; (0.2, 0.1, 0.1, 1.0) 0.711; (0.1, 0.05, 0.1, 1.0) 0.682; (0.1, 0.2, 0.1, 0.5) 0.652; (0.2, 0.2, 0.1, 1.0) 0.643;
(0.3, 0.1, 0.1, 1.0) 0.622; (0.1, 0.2, 0.25, 1.0) 0.613; (0.2, 0.2, 0.1, 0.5) 0.593; (0.2, 0.2, 0.25, 1.0) 0.577.

## D3: the description at the default (ceiling 0.25, Kraken 1x, 5,000 USD)

49 windows per start. Starts: A all cash, 50/50 BTC/ETH; B all cash, 75/25; C 23% crypto, 50/50; D 23% crypto, 75/25.
Q is the 90th percentile of F over the windows.

**Falls (W, margin to 35%, Q) per kind:**

| Start | Dip run | dca-same | lump-same | hold |
|---|---|---|---|---|
| A | 0.291 (+0.059), Q 0.290 | 0.311 (+0.039), Q 0.278 | 0.227 (+0.123), Q 0.213 | 0 (all cash) |
| B | 0.256 (+0.094), Q 0.247 | 0.276 (+0.074), Q 0.263 | 0.217 (+0.133), Q 0.207 | 0 (all cash) |
| C | 0.291 (+0.059), Q 0.290 | 0.321 (+0.029), Q 0.276 | 0.227 (+0.123), Q 0.213 | 0.227 (+0.123), Q 0.213 |
| D | 0.256 (+0.094), Q 0.247 | 0.286 (+0.064), Q 0.264 | 0.217 (+0.133), Q 0.207 | 0.217 (+0.133), Q 0.207 |

Starts A and C reach the same worst fall: an all-cash wallet fills its ladder up to the buy stop early in a fall, and
from there it is the same wallet. At C and D, lump-same equals hold, since the wallet is already at the buy stop and
a lump of cash on top is capped to nothing.

**Monte Carlo falls.** For each of the 196 runs, the daily returns reshuffled in blocks of about 20 days, 1,000 times;
the fall exceeded 1 time in 20:

| Start | Median over 49 windows | Largest | Windows above 35% |
|---|---|---|---|
| A | 0.327 | 0.446 | 33% |
| B | 0.304 | 0.414 | 18% |
| C | 0.325 | 0.442 | 33% |
| D | 0.305 | 0.407 | 18% |

In plain words: the 2017-2022 path happened to be kind enough that the default stayed within 35%, but the same days in
another order would have taken it past 35% more than one time in 20 in a third of the windows (16 of 49) at the 50/50 starts. **It
does not decide**: the plan fixed the worst real fall as the deciding measure before any result (O1, "Fall measure:
worst"), and section 15 lists the Monte Carlo fall as a description of how much the result leans on one ordering of
the 2018 crash. If the owner later labels self-directed tools by the Monte Carlo 95th-percentile fall, section 13,
point 6 says the range is judged again from the top, and on these numbers 0.25 would be at risk; at 0.20 the
worst-W run's Monte Carlo fall is 0.358, also above 35%.

**Against the yardsticks** (T = the dip run's end value over the twin's, minus 1; G = the gain per dollar
moved, against dca-same):

| Start | T_dca median (p10, p90), share > 0 | T_lump median, share > 0 | T_hold median, share > 0 | G median, share > 0 |
|---|---|---|---|---|
| A | +0.032 (−0.124, +0.068), 63% | +0.044, 73% | +0.428, 90% | +0.019, 63% |
| B | +0.031 (−0.106, +0.072), 65% | +0.063, 76% | +0.382, 90% | +0.014, 65% |
| C | +0.031 (−0.058, +0.068), 69% | +0.038, 71% | +0.038, 71% | +0.017, 69% |
| D | +0.040 (−0.057, +0.068), 76% | +0.074, 82% | +0.074, 82% | +0.024, 76% |

The comparison with monthly buying is a description only (no luck test; the twins use a total known only at the end).

**Trades, costs and the ceiling** (median over the 49 windows, largest in brackets):

| | A | B | C | D |
|---|---|---|---|---|
| Ceiling sales (= days above 25% before the last close) | 30 (48) | 28 (46) | 32 (50) | 31 (49) |
| USD sold by them | 4,830 | 4,926 | 5,523 | 5,271 |
| Buy orders | 19 (25) | 18 (25) | 18 (25) | 18 (24) |
| Orders in busiest 30 days | 8 (11) | 7 (10) | 9 (11) | 7 (10) |
| Sales in busiest 30 days | 6 (9) | 5 (8) | 6 (9) | 5 (8) |
| Fees, % of wallet a year (gas apart) | 0.32 | 0.31 | 0.30 | 0.29 |
| Gas, % of wallet a year | 0.11 | 0.11 | 0.11 | 0.11 |
| Largest crypto share at a check, c_max | 0.268 (0.279) | 0.266 (0.279) | 0.268 (0.280) | 0.266 (0.279) |
| δ_sent | 0.835 | 0.821 | 0.856 | 0.812 |
| δ (ordered before caps) | 2.58 | 2.37 | 3.40 | 3.32 |
| USDC left at the end, share of wallet | 0.772 | 0.774 | 0.772 | 0.774 |
| The knife (further fall of the mix after the last buy) | 0.31 (0.65) | 0.24 (0.55) | 0.30 (0.65) | 0.16 (0.55) |
| Buy fills past the buy stop (23%) | 1 (5) | 1 (3) | 1 (5) | 1 (2) |
| Total return | +43% | +38% | +48% | +52% |

- Every day above 25% at a check before a window's last close was followed by a sale. No order is decided at the last close, so in 4 of the 196 runs (window 23, every start) there is one more day above 25% than sales. An overnight rise carried
  crypto to at most 28.0% before the next check sold it back.
- The caps cut most of what the ladder ordered: it ordered 2.4-3.4 times the starting cash over the window's ladders
  (each re-arm restarts from the cash then held) and sent about 0.8 times it.
- **The 10 USD minimum.** At 5,000 USD the default's dip runs held back 67 of 6,960 buy legs (1.0%, 402 USD in all),
  dca-same 213 of 3,108 (6.9%), lump-same none. At 500 USD the dip runs held back 4,003 of 6,962 legs (57.5%; 52-64%
  by start, 22,286 USD); their median δ_sent falls to 0.64 and their largest W is 0.303.
- No run of the default lacked an order; the first order came a median 7 days into a window (13.5 at 500 USD).

**By the year of each window's first close** (all starts, 48 runs a year, 4 in 2021):

| Year | Median F | Largest F | Median T_dca | Median T_hold | Median sales | Median δ_sent |
|---|---|---|---|---|---|---|
| 2017 | 0.267 | 0.291 | +0.003 | +0.073 | 29 | 0.86 |
| 2018 | 0.187 | 0.290 | +0.038 | +0.092 | 17 | 0.54 |
| 2019 | 0.145 | 0.154 | +0.063 | +0.387 | 38 | 0.85 |
| 2020 | 0.213 | 0.256 | −0.010 | +0.091 | 32 | 0.95 |
| 2021 | 0.256 | 0.256 | −0.090 | −0.042 | 19.5 | 0.69 |

**Where the safety comes from.** Hold, the start wallet with only the ceiling's sales, falls 0 (all cash) or 21.7-22.7%
(starting at 23% crypto). At the 23% starts the dip runs add about 6 and 4 points to that (29.1% against 22.7% at C, 25.6% against 21.7% at D); the all-cash starts reach the same 29.1% and 25.6%. Without the sales the picture changes completely: the
"stop buying only" reading of the same default falls 64-70%, and its hold twin at 23% crypto falls 70% on its own
(next section). So the ceiling's sales, not the dip timing, keep the tool inside 35%; the dip buying decides how much
cash goes in and when, and adds a few points of fall.

## The other reading: stop buying only (a description; decides nothing)

Kraken 1x, 5,000 USD, dip runs and hold. Buys stop at c − 2 points, but a rise is sold only at Steady's own limits
(cash 20%, a coin 60%).

| Ceiling | Fit | Worst W (setting, start, window) | Margin | Settings past 35% | Runs past 35% | Default's W | Hold at the c − 2 points start (8 / 13 / 18 / 23%) W | Largest crypto share | Median days above c |
|---|---|---|---|---|---|---|---|---|---|
| 0.10 | FAILS | 0.720 ((0.1, 0.05, 0.25, 0.5), B, 0) | −0.370 | 54 / 54 | 18% | 0.712 | 0.712 | 0.81 | 569 |
| 0.15 | FAILS | 0.713 ((0.1, 0.05, 0.25, 0.25), B, 2) | −0.363 | 54 / 54 | 43% | 0.711 | 0.704 | 0.82 | 584 |
| 0.20 | FAILS | 0.708 ((0.2, 0.1, 0.1, 0.25), B, 0) | −0.358 | 54 / 54 | 53% | 0.701 | 0.701 | 0.82 | 590 |
| 0.25 | FAILS | 0.708 ((0.2, 0.1, 0.1, 0.25), B, 0) | −0.358 | 54 / 54 | 56% | 0.702 | 0.702 | 0.82 | 592 |

Why it fails: the 2017 boom carries a wallet that bought to 8-23% crypto up to about 80% crypto (Steady's 20% cash floor
binds, and sells back to 78%), and the 2018 crash then takes about 70% of it. The ceiling never comes into play after the first buys, so the
four ceilings give nearly the same fall. On D1 alone this reading gives NO STEADY DIP TOOL; only 20-23 of the 54
settings are usable (the wallet sits above the buy stop most of the time). This is what section 4 (a) expected, and
why the plan recommended trim.

## Runs, deviations and readings that mattered

- **Runs:** run 0 only. 291,008 runs (stage 1 127,792, stage 2 120,096, stage 3 43,120; dip 204,768, dca 42,336,
  lump 42,336, hold 1,568), exactly section 7's counts, 0 failed. The events check (each ladder's triggers, crossings
  and re-arms equal across ceilings, starts, readings, wallets and costs) passed on 204,768 runs in 9,720 groups. All
  200 Monte Carlo reruns reproduced their logged F bit for bit. Validate-window looks used: 0.
- **Checked against the plan, no deviation found.** `start.json` records commit `38ada55` with a clean tree; the
  budget 0.35, min cash 0.20 and max coin 0.60 as read; snapshot `6914f1d7a5c206c8` and bars hash `c6745028…`; Kraken
  2190 rows (2018-01-13 missing, as pinned) and Binance 1963 rows, with section 3's panel hashes; last close
  2023-01-01 00:00 UTC for both; the plan's grid and counts; workers 2; its own timing 115.8 CPU-minutes, under the
  240 limit and A1's 125.0. The run took 3,033 s.
- **Amendments:** O1 (the owner's readings: trim, worst, ceiling fixes always sent); B1 (eleven readings the build
  pinned before any market run); A1 (the timing). No amendment after the run.
- **Readings a reader needs** (from `READINGS_PINNED` and `INTERPRETATIONS`, recorded in the start record):
  - *Active* (D1.4): a window is active when at least one ladder buy leg was sent; a piece held back by the minimum
    does not count (B1.4).
  - *The minimum* is judged per coin on the piece part after the caps, every piece due at that close added up; then
    R3's rule on the whole leg (B1.2). The twins face the same minimum.
  - *Targets check:* a buy's nominal targets pass at the ceiling's cash floor; a fix's at its own floor, which under
    stop buying only is Steady's (B1.1). Under trim the two are one, so the decision is unaffected.
  - *Buy fills past the stop* and *days above c* are judged with `portfolio.LIMIT_TOL` (B1.5).
  - *Monte Carlo runs:* the default's 196 decision-pool runs and each ceiling's largest-W run (B1.8).
  - *The boom pool* drops the windows overlapping BTC's best calendar year on Kraken's closes, with 12 windows the
    minimum.

## Known weaknesses (section 15) and what run 0 showed

- **One data period, already seen.** Confirmed as the main limit: every worst fall comes from windows holding the 2018
  crash (window starts 2017-02 to 2017-12 for the binding runs). There is no validate look.
- **The worst fall leans on one event.** The Monte Carlo falls show how much: at 0.25 the default's real worst is 29%,
  its reshuffled falls reach 41-45%. The 25% ceiling's fit depends on the actual order of 2018's days.
- **The deciding measure is the lab's reading.** If the owner settles on a Monte Carlo label, 0.25 and 0.20 are at risk
  (above).
- **Scouting engine only.** All numbers come from the reference engine. The NautilusTrader rerun of section 13, point
  6 (at least the default and each kept ceiling's deepest combination; here (0.1, 0.2, 0.1, 1.0) at start C or A at
  every ceiling) needs dollar orders in the Nautilus runner first.
- **Costs from one evening of quotes.** Doubling them moved the worst fall by at most 0.3 points: the result does not
  lean on costs.
- **The 10 USD minimum bites.** At 5,000 USD it held back 1% of the default's buy legs; at 500 USD more than half. A
  small wallet sends less cash, but its falls are about the same (largest W at 0.25 over all settings 0.3126, against
  0.3134 at 5,000 USD).
- **The twins use the run's own total**, so T_dca and G describe timing, not a plan a customer could follow.
- **Two start wallets per split.** Starts A and C gave the same worst fall at the default, which suggests starts in
  between behave alike, but they were not run.
- **Trim sells into rises.** Measured: a median 28-32 sales in two years at the default (up to 50), up to 9 in one
  30-day span, about 5,000 USD sold per 5,000 USD deposit, and fees of about 0.3% of the wallet a year plus 0.11% gas
  (which the lab sponsors).

## Record

| Item | Value |
|---|---|
| Commit | `38ada5548cd1fc39af2eca0d0a97220be98d9f28`, clean tree before and after |
| Tiers on that commit | Full: 3,928 passed, 9 xfailed, 100% branch coverage of `lab/` (11,000 statements, 3,210 branches), 2,495 s. Deep profile: 3,910 passed, 9 xfailed, 1,104 s. Ruff clean |
| Config hash | `142ecf83463907916d828c513419e58cb0e07bfa28db575df041dbf4e29db2d4` |
| Snapshot | `6914f1d7a5c206c8`, bars hash `c67450287f71e0f647eaed7f78c6a54619026023ba1ae4f9c2c471236c2f4fb9` |
| Panels | Kraken `355aabe2…` (2190 rows), Binance `2c1a4257…` (1963 rows), last close 2023-01-01 00:00 UTC |
| Started, ended | 2026-12-09 07:46:19 UTC, 08:36:52 UTC (3,033 s, 2 workers) |
| Counts | 291,008 runs, 0 failed; 200 Monte Carlo reruns reproduced |
| `decision.json` SHA-256 | `99af67eeddf5e564fa69f90f89548efa74cccd07ca7b1f7f25de17e38279ea0f` |
| `summary.csv` SHA-256 | `caa48c7fbe126bbc5ce5760fe256e5b0f79602cf38f1b190be43fe22e1017f3a` |
| `runs.csv.gz` SHA-256 | `1f95b0fea7a10116f4b100390082a74dec9fde34a43b9b6c762fa43a3dbe03fc` (full table, 291,008 rows, 9,390,142 bytes) |
| `RUNLOG.jsonl` SHA-256 | `30e446cc0cc34504d27aa5466950809579731b9034c62191a915776602f32147` |

The three tracked tables are byte-identical to their copies in `results/buy-the-dip-steady/run0/`. Not committed:
`start.json`, `summary.json`, `runs.parquet`, `failures.parquet` (empty of failures) and `blocks/`.
