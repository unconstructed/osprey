# blend-steady: pre-registration (a blend of published signals)

**Status: PRE-REGISTRATION, not yet run.** Written 2026-12-20 at the owner's request in the project thread ("Let's
explore this thing that you say pros do", then "Go" to the three recommendations: write the full test plan, use the
Steady level with BTC, ETH and USDC, and make funding an extra check). No blend-steady code exists and no bar was read
for it. Building and running it waits for a separate yes from the owner (token cost, AGENTS.md "Token cost: warn
first").

- Risk level **Steady**: coins BTC, ETH and USDC; `min_cash_pct` 20, `max_coin_pct` 60 and the drawdown budget
  `max_drawdown_budget_pct` (35, owner-approved 2026-11-21), all read from `config/risk_levels.yaml`, never typed.
- Spot only, long only, no leverage (hard rule 9).

## In plain words

**The idea.** Professional funds rarely bet on one rule. They take a few signals that each have long published
evidence, turn each into a simple score, and combine them with weights fixed in advance. Each signal is weak and
often wrong; because they are wrong at different times, the blend should be steadier than any part.

**The rule.** Every Monday, for BTC and for ETH:
1. **Trend:** is the price higher than 1, 3, 6 and 12 months ago? Each "yes" is worth a quarter, so the trend score
   is 0, ¼, ½, ¾ or 1.
2. **Leader tilt:** the coin that rose more over the last 3 months gets a bigger slice (62.5%) than the other
   (37.5%).
3. **Risk sizing:** when crypto has been swinging harder than a target level, hold less, in proportion.

The rest of the wallet is USDC. At most 78% is ever in crypto (the Steady limits, with a small safety margin).

**Extra check, not part of the rule:** a "crowded market" warning that halves a coin's slice when futures traders are
paying unusually high funding. Funding data start in 2020, so it is checked on 2021-2022 only.

**What would count as an edge:** the blend beats the same weekly decisions moved to random other weeks; it beats
holding the same average amount of crypto; it beats each of its parts on its own; and it passes the lab's usual
gates, on NautilusTrader, after costs and with costs doubled. Otherwise the verdict is NO EDGE, and we stop.

**What we expect, honestly:** a calmer ride than holding is likely. A clear edge is possible but not likely: the
parts were each tested alone (trend-steady, vol-steady, downvol-steady) and none passed.

## 1. Question and hypothesis

- **Question.** Does an equal-weight blend of trend, leader tilt and risk sizing give a better risk-adjusted return
  than holding the same average mix, after costs, by more than chance, out of sample 2018-2022?
- **H1:** the criteria of section 9 hold. **H0:** the blend's timing is worth no more than the same decisions at
  random weeks, and no more than holding.
- **Why it could persist.** Trend: slow-moving news and flows, and investors who chase or flee price, documented in
  crypto over a decade (see Sources). Leader tilt: cross-sectional crypto momentum (Liu, Tsyvinski and Wu 2022), here
  in its long-only form between two coins. Risk sizing: wild spells cluster and have not paid more on average
  (volatility-managed portfolios, Moreira and Muir 2017). The blend adds nothing new in theory; the claim tested is
  that the parts, weak alone, are wrong at different times.
- **What proves it wrong:** any criterion of section 9 failing.

## 2. Prior looks (disclosure)

This train window is far from fresh. Everything below was seen before this plan was written.

| # | What was seen | By | What it could inform |
|---|---|---|---|
| L1 | trend-steady run 0 (NO EDGE): a 50/50 trend rule's 2018-2022 path, a small lead over holding | lead, owner | Choosing trend as a part; the 4 lookbacks were picked to avoid tuning, not from its results |
| L2 | vol-steady and downvol-steady run 0 (NO EDGE): vol-steady made +210% against +170% for holding (E2 p 0.25) | lead, owner | Choosing risk sizing; the τ range |
| L3 | momentum-bold run 0 (NOT A CANDIDATE): weekly top-20 coin momentum lost to random picks | lead, owner | Restricting the tilt to BTC versus ETH |
| L4 | rebalance-steady, hold-mix-cap, protect-gains, keep-risk-steady, buy-the-dip run 0: falls of held Steady mixes, 2018 and 2022 dominant | lead, owner | That the crypto share drives the fall |
| L5 | dip-timing, including its single validate look, with funding features (NO EDGE) | lead, owner | Funding as a warning, not a signal; validate-window dips |
| L6 | `reports/data/2026-11-20-positioning.md`: Binance BTC and ETH funding from 2020-01 to 2024-06, median 0.0001 per 8 hours, 1st-99th percentile about -0.0002 to 0.0012 | this plan's author, 2026-12-20 | The funding check uses each coin's own past-year percentile, not a level, so these numbers set nothing |
| L7 | Published research (Sources) | everyone | The choice of parts |

Because of L1-L5, the trial count (section 8) includes every earlier search trial on this data.

## 3. Data

- Prices: the Kraken and Binance daily panels of snapshot `1746a21b75683e76` (`lab/data/panel.py: load_panel`), as
  trend-steady's section 3 pins them, with the same bars and panel hashes. Train window only: every request ends at
  2023-01-01 00:00 UTC; a later close stops the run (stop rule 3).
- Funding (extra check only): `lab/data/external.py: load_positioning`, Binance BTCUSDT and ETHUSDT funding prints
  stored with the time they became known; the value used at close t is from prints known strictly before t.
- Costs: `config/costs.yaml` (owner-approved measured costs, 2026-11-25), and doubled for G2.

## 4. The rule

At each Monday close t (the bar of Sunday, as `trend.py`), with closes up to t only:

1. **Trend score** per coin k: T_k = ¼ × #{L in (28, 91, 182, 364) days : close_t > close at row t − L}. Strict; a
   missing earlier close (before the panel starts) counts as "no".
2. **Leader tilt:** r_k = close_t / close_{t−91} − 1. The leader (larger r, ties none) gets tilt 1.25, the other 0.75;
   with a tie both get 1.0.
3. **Risk sizing:** σ = sample standard deviation (ddof 1) of the 50/50 basket's 60 daily log returns ending at t,
   times √365. v = min(1, τ / σ), with τ the one searched parameter (section 5). σ = 0 gives v = 1.
4. **Targets:** w_k = 0.39 × T_k × tilt_k × v; USDC = 1 − w_BTC − w_ETH. So w_k ≤ 0.4875 and crypto ≤ 0.78, inside
   the limits as read with headroom h = 0.02 (`portfolio.check_targets` asserts it at every order, stop rule 7).
5. **Trading band:** the order goes out only when some coin's target differs from its drifted weight at t by more
   than 0.05 (strict), or when either T_k changed since the last order. An order sends the whole target vector.
6. **Limit fix, at every close (not only Mondays):** when the drifted book breaks a Steady limit as read (a coin above
   `max_coin`, or USDC below `min_cash`; judged at the limits, not at limit − h), the last computed targets are
   ordered again at the next open, whatever the band says. Those targets are inside the limits by step 4. A limit fix
   and a Monday order on one close are one order. (Codex review on PR 9, 2026-12-20: drift alone can push cash below
   20% with neither coin moving 0.05.)
7. **Before the first full window** (row < 364 + 1) the rule holds all USDC. Every fold starts its run at row 0
   (harness H0 of trend-steady section 7), so the out-of-sample years always have full windows.

Execution (hard rule 4): decided at close t, filled at the open of t+1. Because the band and the limit fix read the
drifted weights, the rule runs through the engines' decision hook (`decide(t, weights)` of `portfolio.py`'s
simulator, and `nautilus_portfolio.simulate(bars, costs, decide)`), not as a schedule fixed in advance. Between orders
the book drifts as coin units. Start: USD 10,000, all USDC. The decision at the last close is never filled.

**One decision function** (owner's option B): `blend_targets(closes, funding=None)` gives each Monday's targets from
closes only, and `blend_decide(targets, weights, limits)` applies steps 5 and 6. Both are plain Python with no
Nautilus import; both engines call them, and a parity test pins the engines together.

## 5. Parameter and search

- **Free parameter: τ only**, from {0.30, 0.40, 0.50, 0.65, 0.80} (annual volatility). Every other number above is
  pinned now and never searched.
- **Fold 0 is not searched.** Its training rows (0-364, 2017) are all before the first full 12-month window, so the
  rule holds only USDC there and every τ would score the same (Codex review on PR 9, 2026-12-20). Fold 0 uses the
  middle value **τ = 0.50**, pinned now; no fold-0 study is run, and PBO (G4) is the mean over folds 1-4 and the final
  study. Fold 1's training has one active year (2018).
- Folds 1-4 and the final study evaluate **all 5 values** (an exhaustive search, 5 logged trials each), scored by the lab's objective
  (`lab/search/objective.py`), and the choice is `stability.stable_region`'s. If the lab's search cannot run an
  exhaustive categorical study unchanged, the builder writes how it does it as a dated amendment before run 0.
- **Fixed settings:** no setting a customer can change. A customer range would need `risk-officer`'s pre-registration
  by amendment before run 0.

## 6. Walk-forward

As trend-steady section 7: `walk_forward(2190, train_size=365, test_size=365, expanding=True)` on the Kraken panel;
five test years 2018-2022, 1820 kept daily returns, folds 1-4 the same rows as rebalance-steady. S is the stitched
out-of-sample return series, run on **NautilusTrader**; the reference engine runs the same schedules for the parity
check only (hard rule 3, AGENTS.md "Running many simulations" rule 6). Every comparator and luck control below that
reruns a backtest runs on NautilusTrader too.

## 7. Comparators and luck controls

- **R_0** = S's own Monday targets over the span. **E1's null:** the 260 Monday target vectors rotated by u weeks,
  u = 53..259 (207 guarded shifts; trend-steady's guard of 52 weeks), each run from S's book at t0 with the same band
  and limit fix on its own book.
- **X** (matched exposure): BTC and ETH held at S's average weights over the span, rebalanced on S's band rule from
  S's book at t0.
- **Parts alone**, each run as S is (same folds; τ chosen the same way where it applies):
  P1 trend only (w_k = 0.39 × T_k), P2 tilt only (w_k = 0.39 × tilt_k), P3 risk sizing only (w_k = 0.39 × v).
- **Benchmarks:** B1 buy-and-hold BTC; B2 50/50 BTC/USDC rebalanced every 30 days; both from each fold's first row as
  trend-steady's.
- **Funding check C1 (extra, decides nothing about the edge):** the same rule with w_k halved at checks where coin
  k's 7-day mean funding (the last 21 prints known before t) is above the 90th percentile of its own prints of the
  365 days before t. Needs a year of prints, so it runs on 2021-2022 only (folds 3 and 4, at those folds' chosen τ),
  compared with S on the same rows.

## 8. Trial count

- Own trials: 4 folds × 5 values + a final 5 = 25 search trials. Strict count = 30 + plateau steps (2 per fold) + 1
  run at 2x + 3 parts × 25 + C1 = own strict count, pinned by the builder before run 0.
- **Plus every earlier search trial on this data** (L1-L5): rebalance-steady, trend-steady, vol-steady (2,400),
  downvol-steady and dip-timing. The numbers are read from their committed summaries and written here by amendment
  P1 before run 0. G3 uses this total. This makes G3 very hard to pass; it is the honest price of having looked.
- The effective-count DSR is reported next to it.

## 9. Gates and criteria

**Gates** (AGENTS.md defaults on the walk-forward result S; a missing number never passes):

| Gate | Rule |
|---|---|
| G1 | Annualised Sharpe of S ≥ 1.0 |
| G2 | S rerun at 2x costs (same choices): Sharpe > 0.5 |
| G3 | Deflated Sharpe at the strict count of section 8 ≥ 0.95 |
| G4 | Mean PBO over the studies of folds 1-4 and the final study ≤ 0.25 |
| G5 | Plateau: τ × 0.8 and × 1.2 in every fold (fold 0 at 0.40 and 0.60), held fixed over S's span, each keeps ≥ 70% of Sharpe(S) |
| G6 | Monte Carlo 95th-percentile max drawdown of S within the Steady budget as read |
| G7 | Sharpe(S) above B1 and B2 |
| G8 | Regimes as `steady.regime_split`: no regime holds more than half of S's growth |

**Research criteria:**
- **E1** (timing): rank p = (1 + #{shifts with Sharpe ≥ Sharpe(R_0)}) / 208 ≤ 0.05.
- **E2** (better than holding the same amount): paired stationary bootstrap of S − X (10,000 draws, mean block 20,
  seed 0), p < 0.05.
- **E3** (the blend adds something): Sharpe(S) strictly above each of P1, P2 and P3, and above X.
- **E4** (not one year): with each test year removed in turn, S's Sharpe stays above X's.

**Verdict:** CANDIDATE FOR AUDIT only when G1-G8 all pass and E1-E4 hold; NO EDGE when E1 or E2 fails; otherwise NOT
A CANDIDATE, listing what failed. C1 is reported beside the verdict ("the crowding warning helped / did not help on
2021-2022") and never changes it. Either way one `backtest-auditor` audit follows.

**Then:** a CANDIDATE gets one validate look under a later dated amendment (trend-steady section 13's protocol), and
the test window once at sign-off. NO EDGE or NOT A CANDIDATE ends the study: no retuning, no new parts added after
the fact. A changed rule is a new study with its trials counted.

**Reported, not gated:** each fold's τ; total return, worst fall, turnover, fees and orders a year of S, X, P1-P3, B1
and B2; the correlation of the parts' daily returns (does the blend's premise hold?); S without 2018 and without 2022;
walk-forward efficiency; the parity gap between NautilusTrader and the reference.

## 10. Stop rules

1. A real run starts only on a commit where the full test tier passed (hard rule 11), from a clean git tree, after
   amendments P1 (prior trial counts) and A1 (a timing projection) are written below.
2. Data: the snapshot and the bars and panel hashes must be section 3's; a missing close stops the run.
3. A close after 2023-01-01 00:00 UTC returned by a loader stops the run; nothing from it is used; the owner is told.
4. A failing trial is logged and the search goes on; failed trials are counted and listed.
5. S rerun from the chosen τ must equal the walk-forward's out-of-sample returns bit for bit; NautilusTrader and the
   reference must agree to 1e-9 on S, X and every part.
6. Every comparator and shift must hold S's book at t0 exactly.
7. A target outside the limits as read (with h) stops the run.
8. A hashed file (the study scripts, `lab/`, `config/`, this plan) changing during the run stops it.
9. Run 0 runs once. An amendment run k (1..2) needs a dated row below, says why, and counts every earlier trial. A
   rerun to chase a better verdict is not allowed.
10. A real run refuses when its A1 projection is above 120 CPU-minutes.

## 11. Code to build, and its tests (when the owner says yes)

- `lab/runner/blend.py`: `blend_targets` and `blend_decide` (sections 4 and 7's C1), the parts P1-P3, and a `BacktestFn`
  over the engines' decision hook, reference and Nautilus.
- `research/blend-steady/run.py`: the walk-forward, comparators, luck controls, gates, verdict and outputs
  (`results/blend-steady/run<k>/`), with `start.json` and a RUNLOG line written before any bar is read.
- Tests (TESTING.md section 7): every score and target by hand on built price paths (each lookback exactly on its
  boundary, the tie, σ = 0, the band at exactly 0.05, a limit breach by drift alone fixed at the next open, fold 0 pinned); **tamper-the-future** on targets, orders and every result row;
  touch-the-present; live/batch parity of a one-close-at-a-time stream; the limits at the 0.78 maximum; the funding
  value strictly before t; Nautilus parity to 1e-9 with discrete prices; the shifts holding S's book at t0; every
  gate and criterion at its boundary; every reported number recomputed from its inputs on a synthetic dry run; the
  start guards and stop rules. Synthetic data only until run 0.

## 12. Known weaknesses

- G1 asks for a Sharpe of 1.0 after costs; a calm Steady blend may be worth having below that and still fail. The
  gates are the owner's to change, not this study's.
- G3 counts thousands of earlier trials; a real but modest edge will very likely fail it.
- Five test years, two of them long bear markets: few independent spells of trend.
- BTC and ETH move together, so the leader tilt has little room; the parts may be strongly correlated, which is what
  the blend's premise needs not to be.
- Funding covers 2021-2022 only, from Binance perpetuals, not from Base.
- Kraken candles stand in for Base prices.

## 13. Order of work

1. This plan (done, 2026-12-20). **Owner yes needed for steps 2-5.**
2. Build and tests on synthetic data; the full test tier on the build's commit.
3. Amendments P1 and A1.
4. Run 0 on the train window. `RESULTS.md` in plain words.
5. One `backtest-auditor` audit, then the director's review.

Rough cost given to the owner: steps 2-5 about 3-5 million tokens and about an hour of computer time.

## Sources

- Liu, Tsyvinski and Wu, "Common Risk Factors in Cryptocurrency", Journal of Finance 77(2), 2022:
  https://www.nber.org/papers/w25882
- "A Decade of Evidence of Trend Following Investing in Cryptocurrencies": https://arxiv.org/abs/2009.12155
- Time-series and cross-sectional momentum in crypto (AUT working paper):
  https://acfr.aut.ac.nz/__data/assets/pdf_file/0009/918729/Time_Series_and_Cross_Sectional_Momentum_in_the_Cryptocurrency_Market_with_IA.pdf
- Moreira and Muir, "Volatility-Managed Portfolios", Journal of Finance 72(4), 2017.

## Amendments (dated rows, appended)

- **R1** (2026-12-20, before any code, data or run): from the Codex review of PR 9, the limit fix (section 4 step 6),
  the decision hook instead of a fixed schedule, and fold 0 pinned at τ = 0.50 (section 5). No result existed.

**Validate-window looks used: 0.**
- **P1** (2026-12-20, before run 0): prior trials on these train bars, from each study's RESULTS.md strict count:
  rebalance-steady 2,021; trend-steady 2,479; vol-steady 2,449; downvol-steady (own) 2,449; dip-timing 40;
  momentum-bold 245. Total **9,683**, pinned as `PRIOR_TRIALS` in `run.py`. With this study's own 64 runs the strict
  count for G3 is 9,747. Self-directed tool studies (hold-mix-cap, protect-gains, buy-the-dip, keep-risk-steady)
  tuned no strategy, so they are not counted.
- **A1** (2026-12-20, before run 0): `run.py --time` on synthetic bars: 0.13 s per NautilusTrader run, 354 runs,
  about 0.8 CPU-minutes projected, far under stop rule 10's 120.
- **R2** (2026-12-20, before run 0; readings where the plan is loose, the owner's auto-approve of 2026-12-19):
  (a) the catalog was rebuilt on this machine (snapshot `849c051a20eea784`); the Kraken train panel (2,190 rows) and
  the Binance panel (1,963 rows) have exactly the panel hashes the earlier studies pinned, and run.py checks the
  Kraken hash; (b) the τ search is exhaustive over the 5 values inside run.py (no Optuna), the pick by
  `stable_region` with k = 3; (c) X, the parts and B1-B2 run per fold on their own 10,000 USD book from row 0, and
  their kept rows are compared with S's; (d) P1 and P2 have no τ and run once a fold; (e) R_0 is one run from row 0
  with every fold's orders stitched in, and E1 compares kept-row Sharpes of R_0 and its 207 guarded rotations;
  (f) the funding data come from a separate catalog (`data_pos/`, Binance futures funding, daily); C1 is MISSING if
  it is absent. None changes the rule, the gates or the verdict.
