# buy-the-dip: results of amendment run 1 (SCOUTING)

> **SCOUTING ONLY.** The reference engine with amendment R3's dollar buys (`lab/runner/dipbuy.py` on
> `lab/runner/dollars.py`), not NautilusTrader. The measured costs that `config/costs.yaml` holds since 2026-11-25
> (owner-approved; one evening of quotes, [reports/costs/2026-11-25.md](../../../reports/costs/2026-11-25.md)). Kraken
> and Binance daily candles stand in for Base prices. Train years 2017-2022 only.
> - **Run 1 differs from run 0 in two things at once:** every buy is now a dollar order that never sells (R3), and the
>   costs are the measured ones (run 0 read the placeholders). No difference between the two runs can be put down to
>   R3 alone (PLAN.md R3, "Costs").
> - **Data:** snapshot `6914f1d7a5c206c8` ([report](../../../reports/data/2026-12-07-6914f1d7a5c206c8.md)), bars hash
>   `c6745028…`. The train panels' hashes equal PLAN.md section 3's (Kraken 2190 rows, Binance 1963), as run 0's did.
> - **Commit and tiers:** run on `c7cd497` with a clean tree. On that commit the full tier passed (3750 passed and 10
>   xfailed, the open QA findings; 100% branch coverage of `lab/`, 10,503 statements and 3,056 branches; 3604 s at
>   `-n 4`), the deep profile passed (3732 passed, 10 xfailed, 1451 s), ruff was clean, the dashboard tests (86) ran in
>   the full tier, and the tree was clean before and after.
> - **Checked:** every number below was recomputed from `results/buy-the-dip/run1/` (`runs.parquet`,
>   `ladders.parquet`, `decision.json`, `start.json`, `summary.json`) with scratch code that shares nothing with
>   `dipbuy.py` or `run.py`. It agrees with `decision.json` exactly: D1 in all four pools, D2's label, every D3 number
>   and the three per-setting tables. Run 0's numbers come from its tracked [decision.json](../decision.json) and
>   [runs.csv](../runs.csv). The exception: three counts the tables cannot give (buy fills past the caps, kept legs,
>   Q14 legs) come from a rerun with the lab's engine, every run checked against `runs.parquet` (Record), and agree
>   with the audit's own book.
> - Written 2026-12-08, before run 1's audit. The audit, [AUDIT.md](AUDIT.md): PASS for the run and its decision; it
>   sent this write-up back for its findings 1-5, none of which changes a decided number. It claims no edge.
>   Validate-window looks used: 0. Both panels end at the 2023-01-01 close, the last train close (`start.json`).
> - **Revised 2026-12-08, after the audit and a fact-check.** Each point was reproduced before the change. Fixed: 93 of
>   196 counts runs, not windows; a buy can land a hair past 22% USDC or 58% in a coin at its fill (never past 20% and
>   60%); the default passes at all four starts, 0.10 being its narrowest margin; the 1x/2x rise has two causes; the
>   limit fix's sales stated next to "never sell"; the exact kept-leg (270) and Q14-leg (272) counts; smaller points
>   (the worst knife at starts A and C, 2019's median knife 27%, start A's 90th percentile, the kept-leg sizes); the
>   audit pointers. The three counts come from a rerun of all 90,628 runs with the lab's engine (Record). No number
>   the rules decide moved.

## In short

- **The same suggested start as run 0:** Y 30%, Z 10%, X 25%, M 100%. As the app would say it: "When crypto falls 30%
  from its highest close of the past year, buy crypto with 25% of my cash, and buy another 25% at each further fall of
  10%, until at most 100% of my cash is used."
- **Label: NOT ROBUST, as in run 0.** On Binance's prices, and on Kraken without the two-year windows that touch 2017,
  no setting passes the rules. The pick passes its bad-case test at all four start wallets, but only just: its
  narrowest margin is 0.10 of a point (0.097), on the worst fall at start D.
- **Buys now spend dollars and never sell** (amendment R3). Every buy of all 90,628 runs passed the new checks. Legs
  too small to pay their own cost were kept in cash in 208 runs, 33 USD in all. The wallet still sells crypto through
  the Steady limit fix when a rise pushes it past the limits: a median 14-18 times in two years at the default.
- **Against a monthly schedule of the same total** (cut at the Steady limits): ahead in 93 of 196 runs (49
  overlapping two-year windows × 4 start wallets; 47%, 43-51% by start wallet). About a coin flip, as in run 0.
- **Bad-case fall:** about 65-72% of the wallet, twice the Steady budget of 35% (shown, not enforced).
- **Fees:** about three times run 0's (0.21-0.36% of the wallet a year, against 0.07-0.11%), in line with the
  measured costs (69 bps a swap at 1,000 USD, against the placeholders' 20).
- **Caveat:** run 1 changed the buys and the costs at once, so it cannot say which change moved which number.

## Default: Y 30%, Z 10%, X 25%, M 100%. Label: NOT ROBUST

`decision.json`: default (0.30, 0.10, 0.25, 1.00), label "NOT ROBUST (boom: without the best 1, Binance, boom: without
the best 2: MISSING)". The same default and the same label as run 0.

## In plain words

**The default setting.** Its four buy lines sit 30%, 37%, 43% and 49% below the past year's highest close of the
BTC/ETH mix. A buy is sized at the close so as not to take the wallet below 22% USDC (the Steady limit of 20% plus a
2-point margin) or a coin above 58%. Filled at the next open, it can land a little past those, because prices move
overnight: at worst 21.9% USDC and 58.2% in a coin, over all settings. It never went past the Steady limits of 20% and
60%. Over a run the caps cut a median 26-37% of what the ladder ordered, by start wallet.

**What it did in 2017-2022.** Kraken prices, 49 two-year windows (one starting each month, January 2017 to January
2021), a 5,000 USD deposit, four start wallets: 196 runs. The four start wallets are:
- **A:** all USDC, each buy split 50% BTC / 50% ETH;
- **B:** all USDC, each buy split 75% BTC / 25% ETH;
- **C:** 30% crypto at the start, 50/50;
- **D:** 30% crypto at the start, 75/25.

The findings:
- **It bought in every window.** So did all 54 settings, at every start, in every pool: every two-year window of
  2017-2022 held a 30% fall from a one-year high.
  - At the default a window held a median of 2 ladders (2 or 3) and 7 buy orders (4 to 9).
  - In 100 of the 196 runs the ladder's first order came on the window's first day, because the mix was already 30%
    below its one-year high. These are the windows starting February 2018 to May 2019 and September 2019 to May 2020
    (k = 13..28 and 32..40), at every start.
  - In 58 of those 100 runs all four lines were already crossed, so the whole ladder went in as one order that day
    (windows starting April 2018, June 2018 to May 2019 and April 2020, and January 2020 at the 50/50 starts).
- **The two yardsticks are the ladder's own total on a schedule, cut at the Steady limits.** Each run is compared with
  twins that order the same total the ladder ordered (before the caps), with the same caps and limit fixes. Since R3
  the twins' pieces are dollar orders too.
  - **dca-same** orders it in 12 pieces 30 days apart. At the default the limits cut every one of these twins (196 of
    196), by a median 36-47% of its total, by start. It got less money into crypto than the ladder in 173 of the 196
    runs (a median 84% of what the ladder sent).
  - **lump-same** orders the total on day one. The limits cut it harder still (a median 46-65%); it sent a median 61%
    of what the ladder sent.
- **Against dca-same** (the capped monthly schedule):
  - it ended ahead in 93 of 196 runs (47% over the four start wallets; 43-51% by start wallet);
  - the median difference in end value was small: −3.5% to +0.3% by start;
  - single windows swung widely. At start A, 1 window in 10 ended 65% or more behind, and 1 in 10 about 39% or more
    ahead (the 10th and 90th percentiles are −65.3% and +38.8%);
  - per dollar it ordered (before the limits cut it), it ended a median 1.1 cents behind (G̃ = −0.0106).
- **Against lump-same** (the same total on day one, capped): ahead in 122 of 196 runs (62%), median +5%.
  - It fell behind mostly in the windows starting in 2017 (8 or 9 of the 12, by start; it was ahead in the June and
    July 2017 windows at every start) and in every window from June 2020 on. There it mostly waited with cash while
    prices rose.
  - It also trailed in the April 2018 window (all four starts) and the May 2020 window (three starts). In both it
    bought on day one.
- **Against keeping the start wallet** ("hold"):
  - for an all-USDC start, hold means keeping the cash. The ladder ended ahead in 65-67% of windows, median +60% to
    +61%;
  - for a 30%-crypto start, it ended ahead in 61-71%, median +22% to +28%.
- **How much cash it put to work.**
  - It ordered a median 1.73 times the starting cash (δ). That counts the amounts the limits then cut: 36% of all it
    ordered, pooled.
  - It actually sent a median 1.12 times the starting cash into crypto. That is more than 100% because sales by the
    limit fix refill the cash, and later ladders spend it again.
  - At the end of a window a median 26% of the wallet was USDC. Buys are sized to stop at 22% USDC; the Steady limit
    is 20%. Valued at the open right after the fill, 118 of the default's 1,146 ladder buy fills (not counting the
    orders placed on a window's first day; with them, 1,246 fills and the same counts) left a little less than 22%
    (the lowest 21.98%), and 40 left a coin a little above 58% (the highest 58.03%). 53 of the 196 runs ended between 20% and 22%, and none below 20%.
- **It also sold, through the limit fix only.** With M = 100% the wallet sits near the Steady limits, so a rise pushes
  it past them. The limit fix then sells crypto, in its BTC:ETH proportion, until cash is back to at least 22% and each
  coin is at most 58%: a median 14-18 sales per two-year window. The ladder's own buys never sell (R3).
- **Costs (measured).** Customer fees were a median 0.21-0.36% of the wallet a year, by start, and gas (sponsored by
  us) about 0.04%. Fees a year leave out a window's first fill (the start purchase at C and D). In the 50 all-USDC runs
  whose ladder bought on day one, that first ladder buy (a median 0.46% of the wallet) falls there too, so those runs
  show a median 0.21% a year against 0.39% for the other 48 all-USDC runs.
- **The bad-case fall** (Q: the fall from a peak that 1 window in 10 exceeded):
  - 65% to 72% by start, about twice the Steady budget of 35%. The budget is shown here, not enforced;
  - the worst window fell 74%, and every one of the 196 runs fell more than 35% at some point (the smallest worst
    fall was 42%);
  - dca-same was a little worse (Q 69-75%), and lump-same a little better (64-69%);
  - a wallet that only held its 30% crypto start also fell further than the budget (Q 59-61%). In a rise its crypto
    share grows, and the limit fix sells only back to 22% cash (or 58% in BTC at the 75/25 start), so it can meet a
    crash at up to about 78% crypto.
- **The falling knife.** After a ladder's last buy, the BTC/ETH mix fell a median 14% further (50/50 split; 8% for
  75/25) before its next one-year high (or the window's end). The worst was 76%: the first ladder of the window
  starting 2018-03-02 (starts A and C, which share the 50/50 mix), which bought its last piece in mid-March 2018 and
  then rode the 2018 crash. The mix's next one-year high came only on 2019-06-27.

**The app's wording** (PLAN.md section 9's example, filled in from D3 as run 0's was): "In 2017-2022 tests, about half
the time (**43-51%** of two-year periods, by start wallet), buying on dips ended ahead of a monthly schedule of the same
total, cut at the Steady limits. After its last buy, the BTC/ETH mix fell up to **76%** (a 50/50 split) or **68%**
(75/25) further."
- It must not say "the same money spread monthly": the monthly yardstick was cut by the limits in every window.
- 47% is the pooled figure (93 of 196 runs over four start wallets); the 49 windows overlap heavily.
- Two facts belong next to it: the bad-case fall was about 70% of the wallet, twice the Steady budget; and the default
  is NOT ROBUST.

**Why NOT ROBUST.**
- The rules pick a default only among settings whose bad-case falls are no deeper than their dca-same twins', at all
  four starts. On Kraken, 10 of the 54 settings passed. Among them the default trailed dca-same least per dollar
  ordered (its G̃, the median G, is the least negative).
- Doubled costs gave the same default.
- But the bad-case test rests on the windows starting May to December 2017, where dca-same bought into the late-2017
  top. In the windows starting January to April 2017 the ladder fell deeper than dca-same at the 30%-crypto starts.
  Binance's windows start in September 2017. On Binance, and on Kraken without the windows that touch 2017, no setting
  passes, so there is no default.
- Without both 2017 and 2020, only 2 windows are left: too few to decide (MISSING).

**So:** (30%, 10%, 25%, 100%) is again the best of the 54 settings by the rules fixed before run 0, and again an
isolated, knife-edge pick.
- Its bad-case test holds only narrowly (start D: 71.22% against 71.32%, a margin of 0.10 of a point), and only with
  the 2017 windows.
- None of its five one-step neighbours in the grid passes that test. One of them, (30%, 5%, 25%, 100%), fails it by
  0.04 of a point.
- Had start D's margin gone the other way, the rules would have named (10%, 20%, 25%, 100%).
- Against the capped monthly schedule it is close to a coin flip, and its bad-case fall is far beyond the Steady
  budget.

## Run 1 against run 0

Read this with the caveat above: run 1 changed the order type (R3) and the costs together, so a difference here can
come from either, or from both. Run 0's numbers are from its tracked `decision.json` and `runs.csv`.

| At the default, Kraken 1x (196 runs) | Run 0: placeholder costs, target-weight buys | Run 1: measured costs, dollar buys |
|---|---|---|
| Default (D1) | (30%, 10%, 25%, 100%) | the same |
| Label (D2) | NOT ROBUST (boom without 2017; Binance; boom without 2017 and 2020 MISSING) | the same, check by check |
| Usable settings | 10 of 54 | 10 of 54 (one out, one in: below) |
| G̃, median gain per dollar ordered against dca-same | −0.0057 | −0.0106 |
| Narrowest bad-case margin (start D, worst fall against dca-same's) | 71.19% / 71.27% (0.08 of a point) | 71.22% / 71.32% (0.10 of a point) |
| Ahead of dca-same | 94 of 196 (48%); 43-51% by start | 93 of 196 (47%); 43-51% by start |
| Median T_dca, by start | −3.4% to +0.3% | −3.5% to +0.3% |
| Ahead of lump-same | 122 of 196 (62%) | 122 of 196 (62%) |
| Ahead of hold | 131 of 196 | 130 of 196 |
| Q, the bad-case fall, by start | 64.7% to 72.4% | 64.8% to 72.4% |
| Q_dca, by start | 68.6% to 74.6% | 68.6% to 74.7% |
| Worst single fall | 74.1% | 74.1% |
| Knife: median / worst | 14.0% / 76.4% | 14.0% / 76.4% |
| Median δ (ordered over starting cash) | 1.73 | 1.73 |
| Median sent over starting cash | 1.12 | 1.12 |
| Median USDC left at the end | 25.9% | 25.9% |
| Median share of the order cut by the caps, by start | 27-37% | 26-37% |
| Limit-fix sales a window, median by start | 14-18 | 14-18 |
| Customer fees, % of the wallet a year, median by start | 0.07-0.11% | 0.21-0.36% |
| Gas (ours), % of the wallet a year, median by start | 0.02-0.03% | 0.04% |
| Kraken 1x/2x pairs whose sent orders differ | 63 of 10,584 | 1,358 of 10,584 |

- **The ladder's own decisions did not move.** In all 30,024 dip runs the number of ladders and the day of the first
  ladder order are run 0's. They come from the index of the mix alone, and the train panels are the same. What moved is
  how much each buy got in and where the limit fixes fell: the number of buy orders differs from run 0's in 145 dip
  runs, and the number of limit fixes in 2,241.
- **The usable set swapped one setting.**
  - Out: (10%, 10%, 25%, 50%). Its worst fall at start D is now 70.08% against dca-same's 70.04% (run 0: 69.61%
    against 70.00%).
  - In: (10%, 5%, 10%, 25%). Its worst fall at start B is now 69.39% against 69.77% (run 0: 70.38% against 69.74%).
- **The D2 checks** gave the same outcome in every pool: Kraken 2x the same default, Binance and Kraken without 2017
  NO DEFAULT, Kraken without 2017 and 2020 MISSING.
- **Fees** follow the cost model: the measured costs charge 69 bps a swap at 1,000 USD (15 bps for 0x plus 54 bps of
  slippage) and 0.15 USD of gas, where the placeholders charged 20 bps (5 + 15) and 0.10 USD.

## R3 on real data: dollar buys

R3 (PLAN.md section 12) makes every buy a dollar order: the first buy, each ladder buy, and the twins' pieces. Decided at
a close, it spends a fixed number of dollars at the next open, split f to BTC and 1 − f to ETH. Each leg's cost comes
out of the coin it buys, and the order never sells. Only the limit fix sells.

- **Buys never sold.** The run checked every dollar order of every run (`dollars.check_dollars`): every leg is a buy,
  the fill row holds exactly the legs the order sent, each leg's USD and cost are the order's, the units bought are
  (USD − cost) / open, and the USDC fell by exactly the order's USD (to 1e-9 of the wallet). A failed check stops the
  whole run (stop rule 5).
  - Run 1 completed: the RUNLOG's ending line and `summary.json` say "complete", 0 runs failed, and
    `failures.parquet` is empty. So every check passed.
  - That covers 580,115 buy orders that carried a piece (236,457 ladder orders, 313,634 dca-same and 30,024 lump-same
    orders), plus the start purchases of the 45,314 runs that begin at 30% crypto (alone, or in one order with a piece
    at close 0).
  - The book of coin units and cash (`dollars.check_book`) ran on every 9th run of each block, starting with its
    first: 73 of each block's 652 runs, 10,147 runs in all. That count comes from `run.py`'s counter; the tables do
    not mark which runs were booked.
  - The tables hold no fill log, so this file cannot show "never sold" from the tables alone; it rests on those
    checks. The audit's own rebuild is the independent test: 0 of the 1,171,368 dollar legs sold a coin (the
    revision's rerun gives the same count). What the tables do show: in every run of every kind the
    money sent never exceeded the money ordered, and ordered = sent + kept + capped + blocked to within 1.5e-11 USD
    (2.2e-16 of the amount).
- **Kept legs.** A leg whose cost reaches its size is not sent; its dollars stay in USDC and are recorded as kept. At
  the measured costs that is any leg of 0.15068 USD or less at 1x (0.30272 USD at 2x): below 100 USD a leg pays 0.45%
  plus 0.15 USD of gas (0.9% plus 0.30 USD at 2x).
  - It happened in **208 runs** (19 dip runs and 189 dca-same twins; no lump-same or hold run), **32.85 USD in all**:
    at most 0.58 USD in a run, at most 0.013% of a run's ordered total, and 1e-7 of the 335.7 million USD the runs
    sent.
  - By pool: Kraken 1x 36 runs (3.07 USD), Kraken 2x 104 runs (21.47 USD), Binance 1x 68 runs (8.31 USD).
  - 200 of the 208 are at the 75/25 split, where the ETH leg is a quarter of the amount, and every one of them also
    had a cap cut: a cap cut the piece to a sliver.
  - At the default: 7 runs, all dca-same twins; 2 of them in the decision pool (0.15 USD together).
  - The tables log each run's kept USD, not its number of legs. A rerun of the runs counts them: **270 kept legs**
    (146 runs kept one leg and 62 kept two), as the audit found.
- **The 1x/2x check.** The ladder's own decisions (triggers, line crossings, re-arms) were equal in all 10,584 Kraken
  pairs at 1x and 2x, as the stop rule requires. The orders actually sent differed in 1,358 pairs (12.8%), against 63
  (0.6%) in run 0. Two things act together here. R3 lets the costs move the weights (its reading 5): each leg's cost
  now comes out of the coin it buys, so the weights after a buy depend on the cost level, and a cap or a limit fix
  can fall on another close. And the measured costs are larger, so 1x and 2x lie further apart (69 against 138 bps a
  swap at 1,000 USD, where the placeholders gave 20 against 40). So more pairs part; the rise cannot be put down to R3
  alone. Details are in "The 1x/2x cost check" below.
- **QA finding Q14 stays open, but it does not matter here.** A leg a little larger than its cost is still sent and
  can buy less coin than the gas it pays. The tables do not log legs; a rerun of the runs counts them, as the audit
  did: **272 of the 1,171,368 sent dollar legs**, in 247 runs (15 legs in dip runs, 257 in dca-same twins, none in
  lump-same or hold). By pool: Kraken 1x 83, Binance 1x 59, Kraken 2x 130. 94.73 USD in all; each leg at most
  0.30 USD at 1x and 0.60 USD at 2x.
- **The caps at the fill.** A buy is sized at close t, on the close-t weights, but fills at the next open. Over all 54
  settings on Kraken 1x there were 77,790 ladder buy fills, not counting the orders placed on a window's first day (with them,
  84,306 fills and the same counts below). Valued at the open
  right after the fill, 4,505 left the wallet below 22% USDC (the lowest 21.92%) and 2,854 left a coin above 58% (the
  highest 58.20%). None went below 20% USDC or above 60% in a coin, the Steady limits. (Limit fixes are target
  orders: they hold their targets exactly at the open.)

## The default and the robustness checks (D1, D2)

**D1 on the decision pool** (Kraken 1x, 49 windows). Every setting was active: it filled at least one ladder order in
all 49 windows at every start, so rule 1 never bound. 10 of 54 settings kept both Q ≤ Q_dca and max F ≤ max F_dca at
all four starts:

| Y | Z | X | M | G̃ | Median δ | |
|---|---|---|---|---|---|---|
| 30% | 10% | 25% | 100% | −0.0106 | 1.73 | **the default** (the only candidate within 1e-12 of the best G̃) |
| 10% | 20% | 25% | 100% | −0.0195 | 2.82 | |
| 10% | 5% | 25% | 100% | −0.0377 | 4.46 | |
| 10% | 5% | 25% | 50% | −0.1332 | 2.75 | |
| 10% | 5% | 10% | 50% | −0.1725 | 1.89 | |
| 20% | 5% | 25% | 50% | −0.2755 | 1.34 | |
| 10% | 5% | 10% | 25% | −0.3935 | 1.17 | new in run 1 |
| 20% | 5%, 10%, 20% | 25% | 25% | −0.5036 | 0.77 | the same runs: with X = M there is one line, so Z changes nothing |

- **Every usable setting has a negative G̃:** in the median run, each ended behind its dca-same twin, per dollar it
  ordered (before the limits cut it). The default trails least.
- **Five settings had a positive G̃** (up to +0.032, at Y 30%, Z 10%, X 10%, M 100%). None was usable: each had a
  deeper bad-case fall than dca-same at one or more starts.
- **The default sits at a corner of the range:** the largest Y, X and M on offer.
- **It is an isolated passing point.** Each of its five one-step neighbours in the grid fails the bad-case test:
  - Y 20%: (20%, 10%, 25%, 100%) has the deeper worst fall at B (72.27% against 70.02%) and D (72.37% against
    71.40%);
  - Z 5%: (30%, 5%, 25%, 100%) at D, by 0.04 of a point (71.55% against 71.51%);
  - Z 20%: (30%, 20%, 25%, 100%) at D (76.06% against 71.01%);
  - X 10%: (30%, 10%, 10%, 100%) fails Q at A, C and D, and the worst fall at A and D;
  - M 50%: (30%, 10%, 25%, 50%) fails Q at A and the worst fall at D.
- **Its narrowest margin** is start D's worst fall: 71.22% against dca-same's 71.32%, 0.10 of a point, in a comparison
  of two single windows (the ladder's worst is window 0, dca-same's window 10). Had it gone the other way, D1 would have
  named the next usable setting, (10%, 20%, 25%, 100%) (G̃ −0.0195).

**D2, check by check.** The default's own numbers in each pool (Q / Q_dca; max F / max F_dca, in %; a failing pair
in bold):

| Pool | Windows | D1 gives (Y, Z, X, M in %) | Usable settings | Default's G̃ | A: Q / Q_dca; max F / F_dca | B | C | D |
|---|---|---|---|---|---|---|---|---|
| Kraken 1x (decision) | 49 | (30, 10, 25, 100) | 10 | −0.0106 | 70.76 / 73.42; 72.49 / 75.65 | 64.77 / 68.64; 66.28 / 69.76 | 72.40 / 74.65; 74.15 / 78.80 | 67.27 / 68.87; 71.22 / 71.32 |
| Kraken 2x | 49 | (30, 10, 25, 100) | 10 | −0.0118 | 70.80 / 73.45; 72.78 / 75.76 | 64.88 / 68.70; 66.33 / 69.76 | 72.44 / 74.69; 74.19 / 78.83 | 67.34 / 68.89; 71.27 / 71.37 |
| Binance 1x | 41 | NO DEFAULT | 0 | −0.0040 | 64.35 / 66.54; 71.13 / 75.47 | **62.49 / 60.34**; 65.25 / 68.70 | 65.61 / 72.76; 71.20 / 78.60 | **64.59 / 63.85**; 65.75 / 71.05 |
| Kraken 1x without 2017 | 37 | NO DEFAULT | 0 | −0.0126 | **64.39 / 61.42**; 65.43 / 66.69 | **62.53 / 59.36**; **65.30 / 62.19** | **65.33 / 63.44**; 65.69 / 73.05 | **63.34 / 59.57**; **65.47 / 63.95** |

- **2x costs (Kraken 2x, 49 windows): the same default.** The same 10 settings were usable; the default's G̃ is
  −0.0118. Start D's margin is 71.27% against 71.37%.
- **Binance (1x, 41 windows, starting September 2017 to January 2021): NO DEFAULT, so it moved.** No setting was
  usable. Every setting was active in all 41 windows at every start, so the failures are all in the bad-case test:
  - the Q condition (Q ≤ Q_dca) held at all four starts for **one** setting, (30%, 5%, 10%, 50%), which failed the
    worst-fall condition at B (63.13% against 62.56%). The Q condition failed most at the 75%-BTC starts: it held at
    start D for 6 of 54 settings, at B for 20, at A for 31 and at C for 34;
  - the worst-fall condition (max F ≤ max F_dca) held at all four starts for 29 settings;
  - **the default** passed both conditions at A and C, and failed Q at B (62.49% against 60.34%) and D (64.59%
    against 63.85%);
  - six settings failed at one start only: (20%, 20%, 10%, 100%) on Q at D, 64.34% against 62.14%;
    (30%, 5%, 10%, 50%) on the worst fall at B, 63.13% against 62.56%; (30%, 5%, 25%, 50%) on Q at D, 62.67% against
    62.14%; (30%, 5%, 25%, 100%) on Q at B, 60.41% against 60.21%; (30%, 20%, 10%, 100%) on Q at D, 62.95% against
    61.14%; (30%, 20%, 25%, 100%) on Q at D, 65.55% against 62.36%;
  - a description (decides nothing; this file's recompute, not in `decision.json`): Kraken's own runs on Binance's 41
    windows (k = 8..48) also give NO DEFAULT, and the default fails at the same starts (Q at B, 62.53% against 60.52%,
    and at D, 64.35% against 63.95%). So the windows Binance lacks (starting January to August 2017) are enough to
    move it; Binance's prices are not needed for the move. The counts differ a little: the Q condition held at start D
    for 3 settings on Kraken's k = 8..48 against 6 on Binance, and the worst-fall condition at A for 35 against 37.
- **Without BTC's best year (2017, +1,304% on Kraken): NO DEFAULT, so it moved.** The windows that touch 2017 are
  k = 0..11; 37 remain (k = 12..48, starting January 2018 to January 2021).
  - No setting was usable. The Q condition held at all four starts for no setting; at start C it held for 1 setting
    and at D for none. The worst-fall condition held at all four starts for 3.
  - The default failed Q at all four starts (A 64.39% against 61.42%, B 62.53% / 59.36%, C 65.33% / 63.44%, D
    63.34% / 59.57%), and the worst fall at B and D.
- **Without the two best years (2017 and 2020, +304%): MISSING.** Every window from k = 13 to 47 touches 2020, and
  k = 0..11 touch 2017. Only k = 12 (2018-2019) and k = 48 (2021-2022) remain: 2 windows, fewer than the 12 the rule
  needs.
- BTC's calendar-year returns on Kraken, as ranked before any backtest (`start.json`): 2017 +1,304%, 2020 +304%, 2019
  +94%, 2021 +59%, 2022 −64%, 2018 −74%. The same as run 0's (the same train panels).

**What the checks say together** (a description from `runs.parquet`, at the default):
- In every window starting from May to December 2017 (k = 4..11), at all four starts, dca-same's worst fall was deeper
  than the ladder's by at least 1.26 points. dca-same's monthly pieces through 2017 bought into the late-2017 top.
- In the windows starting January to April 2017 (k = 0..3) it went the other way at the 30%-crypto starts: the
  ladder's worst fall was the deeper one, by 0.3 to 8.0 points (and at start A in the January and February 2017
  windows). So the windows that carry the test are those starting May to December 2017.
- The ladder's worst fall was the deeper one in 20 to 24 of the 49 windows (by start), always including the windows
  starting from March 2020 on (k = 38..48). In those from June 2020 on (k = 41..48) it waited with cash through the
  2020-21 rise (its first ladder order came 138 to 352 days in) and bought in the 2021-22 falls.
- Remove the 2017 windows, or only the January-August 2017 ones that Binance lacks, and Q tips against the ladder at
  some start (above).

## D3: the description at the default (Kraken 1x)

What each measure means:
- **G:** the end value against dca-same, per dollar the ladder ordered before the limits cut it:
  (V_end − V_end(dca-same)) / ordered. Over the runs with a ladder order (all 49 here).
- **T_dca, T_lump, T_hold:** how much more (or less) the ladder's wallet was worth at the window's end than dca-same,
  lump-same and hold. For an all-USDC start, hold is the cash, so T_hold is the ladder wallet's own gain.
- **Q of each kind:** the 90th percentile of its 49 worst falls from a peak (1 window in 10 fell further).
- **The knife:** after a ladder's last buy, the further fall of the BTC/ETH mix from its price at that buy's fill (the
  next open) to its lowest close before the next one-year high (or the window's end). Positive is a further fall.
  Over every ladder that sent an order.
- **δ:** the money the ladder ordered (before the limits cut it) over the starting cash B_0 = (1 − s0) × 5,000 USD.
  Since R3, "ordered" is sent + kept + capped + blocked.
- **USDC left:** the wallet's USDC share at the last close.

**Per start** (the default's runs; median [10th, 90th percentile], share of the 49 windows above 0):

| Start | n | G: median [p10, p90], share > 0 | T_dca | T_lump | T_hold |
|---|---|---|---|---|---|
| A | 49 | −0.003 [−1.024, +0.436], 49% | −0.6% [−65.3%, +38.8%], 49% | +4.6% [−75.1%, +21.0%], 61% | +61.1% [−31.3%, +744.5%], 65% |
| B | 49 | −0.026 [−0.907, +0.375], 43% | −3.5% [−58.7%, +31.7%], 43% | +5.4% [−66.4%, +23.6%], 61% | +60.1% [−27.5%, +602.5%], 67% |
| C | 49 | +0.003 [−0.597, +0.249], 51% | +0.3% [−38.9%, +15.0%], 51% | +4.6% [−41.1%, +14.1%], 63% | +28.3% [−14.3%, +85.7%], 61% |
| D | 49 | −0.007 [−0.596, +0.272], 47% | −0.5% [−35.5%, +12.6%], 47% | +5.0% [−37.8%, +15.8%], 63% | +21.7% [−8.7%, +79.7%], 71% |

- G and T_dca have the same sign in every run, so their shares above 0 match.
- Across the 196 runs: ahead of dca-same in 93 (47%), of lump-same in 122 (62%), of hold in 130 (66%).

**Bad case, knife and cash, per start** (against the Steady budget as read, 35%; shown, not enforced):

| Start | Q | Q_dca | Q_lump | Q_hold | Knife median | Knife worst | Median δ | Median USDC left |
|---|---|---|---|---|---|---|---|---|
| A | 70.8% | 73.4% | 69.0% | 0.0% | 14.0% | 76.4% | 1.44 | 23.7% |
| B | 64.8% | 68.6% | 63.7% | 0.0% | 7.7% | 67.7% | 1.50 | 29.1% |
| C | 72.4% | 74.7% | 69.0% | 61.2% | 14.0% | 76.4% | 1.95 | 24.4% |
| D | 67.3% | 68.9% | 63.7% | 59.4% | 7.7% | 67.7% | 1.91 | 29.0% |

- Above the 35% budget (`above_budget` in `decision.json`): Q, Q_dca and Q_lump at every start, and Q_hold at C and
  D. Q_hold is 0 at A and B, where hold is cash.
- The knife reads the BTC/ETH mix only, so starts with the same split share it: 14.0% median and 76.4% worst at the
  50/50 split, 7.7% and 67.7% at 75/25. Over all four starts (446 ladders, all with an order sent) the median is
  14.0% and the worst 76.4%, as `decision.json` gives them.
- By the year the ladder started, the worst knives were 2018's (median 66%, worst 76%), then 2022's (median 42%,
  worst 48%) and 2019's (median 27%, worst 30%). Ladders started in 2017 never saw the mix fall below their last buy's
  price.
- More on the cash (a description): the ladder sent a median 1.06-1.16 times the starting cash, and the caps cut a
  median 26-37% of each run's ordered amount. Nothing was blocked by a limit fix, nothing was kept, and no line was
  left "not filled" at the default. Ladders per window: 2 or 3; buy orders 4 to 9 (median 7); pieces filled median 8;
  limit-fix sales a median 14-18 (dca-same 13-16, lump-same 13-15).

**By the year of each window's first close** (median [10th, 90th percentile], share above 0; 12 windows a year, and
2021 holds only window 48):

| Start | Year | n | G | T_dca | T_lump | T_hold |
|---|---|---|---|---|---|---|
| A | 2017 | 12 | +0.030 [−1.858, +0.349], 58% | +5.1% [−70.8%, +50.0%], 58% | −35.4% [−82.2%, +18.1%], 25% | +60.0% [−24.6%, +145.0%], 75% |
| A | 2018 | 12 | −0.264 [−0.557, +0.007], 17% | −24.8% [−33.0%, +1.2%], 17% | +4.7% [+2.9%, +15.1%], 92% | −3.2% [−29.5%, +81.7%], 50% |
| A | 2019 | 12 | +0.182 [+0.011, +1.405], 92% | +7.9% [+0.4%, +38.9%], 92% | +6.5% [+5.1%, +21.8%], 100% | +623.4% [+479.5%, +845.2%], 100% |
| A | 2020 | 12 | −0.407 [−1.261, +0.314], 33% | −43.7% [−72.7%, +19.8%], 33% | −65.7% [−77.4%, +22.0%], 33% | −14.0% [−35.2%, +826.8%], 42% |
| A | 2021 | 1 | −0.118 [−0.118, −0.118], 0% | −20.8% [−20.8%, −20.8%], 0% | −52.5% [−52.5%, −52.5%], 0% | −38.0% [−38.0%, −38.0%], 0% |
| B | 2017 | 12 | −0.010 [−1.194, +0.297], 42% | −0.9% [−60.7%, +31.7%], 42% | −42.4% [−73.9%, +7.1%], 25% | +56.9% [−13.3%, +146.5%], 75% |
| B | 2018 | 12 | −0.115 [−0.428, +0.018], 17% | −14.6% [−27.1%, +2.9%], 17% | +6.7% [+5.1%, +12.7%], 92% | +15.7% [−15.1%, +85.9%], 58% |
| B | 2019 | 12 | +0.166 [−0.061, +1.433], 83% | +8.4% [−2.6%, +38.7%], 83% | +10.0% [+5.8%, +23.6%], 100% | +524.4% [+367.4%, +688.5%], 100% |
| B | 2020 | 12 | −0.448 [−1.008, +0.278], 33% | −38.6% [−66.2%, +19.1%], 33% | −58.2% [−71.1%, +24.7%], 33% | −12.4% [−32.8%, +592.7%], 42% |
| B | 2021 | 1 | −0.046 [−0.046, −0.046], 0% | −9.3% [−9.3%, −9.3%], 0% | −42.3% [−42.3%, −42.3%], 0% | −38.0% [−38.0%, −38.0%], 0% |
| C | 2017 | 12 | −0.036 [−0.577, +0.221], 42% | −3.3% [−41.7%, +23.2%], 42% | −26.0% [−40.1%, +13.6%], 25% | +0.9% [−12.2%, +65.2%], 50% |
| C | 2018 | 12 | −0.144 [−0.427, +0.024], 25% | −14.3% [−22.0%, +1.1%], 25% | +4.7% [+3.1%, +8.0%], 92% | −0.1% [−21.1%, +39.5%], 50% |
| C | 2019 | 12 | +0.125 [+0.028, +1.142], 100% | +5.8% [+0.8%, +17.9%], 100% | +6.3% [+5.1%, +14.6%], 100% | +78.3% [+76.1%, +92.0%], 100% |
| C | 2020 | 12 | −0.443 [−0.838, +0.187], 42% | −31.9% [−42.3%, +11.7%], 42% | −40.5% [−43.4%, +14.7%], 42% | −0.5% [−6.0%, +92.2%], 50% |
| C | 2021 | 1 | −0.197 [−0.197, −0.197], 0% | −21.6% [−21.6%, −21.6%], 0% | −35.4% [−35.4%, −35.4%], 0% | −17.8% [−17.8%, −17.8%], 0% |
| D | 2017 | 12 | −0.007 [−0.594, +0.191], 50% | −0.7% [−34.2%, +16.5%], 50% | −21.5% [−36.3%, +4.1%], 33% | +11.0% [−4.0%, +48.2%], 75% |
| D | 2018 | 12 | −0.067 [−0.282, +0.017], 33% | −7.2% [−17.0%, +1.8%], 33% | +6.4% [+5.0%, +8.8%], 92% | +11.7% [−9.3%, +41.0%], 67% |
| D | 2019 | 12 | +0.143 [−0.021, +0.876], 75% | +6.4% [−0.6%, +16.1%], 75% | +10.0% [+5.3%, +17.1%], 100% | +75.7% [+69.6%, +92.7%], 100% |
| D | 2020 | 12 | −0.393 [−0.648, +0.204], 33% | −29.7% [−38.3%, +8.5%], 33% | −35.6% [−39.5%, +14.6%], 33% | −1.3% [−8.3%, +91.5%], 50% |
| D | 2021 | 1 | −0.111 [−0.111, −0.111], 0% | −14.5% [−14.5%, −14.5%], 0% | −31.0% [−31.0%, −31.0%], 0% | −21.8% [−21.8%, −21.8%], 0% |

What the years show (descriptions):
- **Windows starting in 2019** were the ladder's best against dca-same: ahead in 75-100% of them, median +6% to +8%.
- **Windows starting in 2018 and 2020** were its worst: ahead in 17-42%.
  - In 11 of the 12 windows starting in 2018 (February to December) it bought on the window's first day; from the
    April window on (May aside) that first order took all four lines at once. The fall went on for months: at start A
    the mix fell another 26-75% after those whole-ladder orders, while dca-same's later pieces bought lower.
  - From June 2020 it waited with cash through the rise.
- **Windows starting in 2017** were mixed against dca-same (42-58% ahead), and mostly behind lump-same (25-33% ahead):
  money put in at once in early 2017 rode the 2017 rise.
- The overlapping windows share their years, so these rows are not independent: one crash or one boom stands behind
  many windows.

## The full table per setting and start (Kraken 1x, the decision pool)

- **Starts:** A all USDC, f 50%; B all USDC, f 75%; C 30% crypto, f 50%; D 30% crypto, f 75% (f is BTC's share of each
  buy).
- **Active:** every setting filled at least one ladder order in **49 of 49** windows at every start, so the column is
  left out.
- **The cells** are in % (Q / Q_dca, and max F / max F_dca, the worst fall over the 49 windows). A pair that fails D1's
  condition (the ladder's number above dca-same's) is in bold.
- **G̃** is the median G over the setting's 196 runs with an order (all of them here). **Median δ** is over its 196
  runs.
- Rows with X = M have one line, so Z changes nothing and their numbers repeat.

| Y | Z | X | M | Usable | Why not | G̃ | median δ | A: Q / Q_dca | A: max F / F_dca | B: Q / Q_dca | B: max F / F_dca | C: Q / Q_dca | C: max F / F_dca | D: Q / Q_dca | D: max F / F_dca |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 10 | 5 | 10 | 25 | yes | - | −0.3935 | 1.17 | 70.86 / 71.30 | 73.10 / 75.30 | 62.94 / 66.33 | 69.39 / 69.77 | 71.12 / 72.74 | 72.40 / 77.30 | 64.02 / 66.96 | 69.24 / 69.61 |
| 10 | 5 | 10 | 50 | yes | - | −0.1725 | 1.89 | 70.06 / 73.05 | 71.65 / 75.43 | 63.18 / 68.87 | 69.50 / 70.10 | 70.48 / 74.38 | 71.66 / 78.24 | 65.73 / 68.63 | 69.70 / 70.05 |
| 10 | 5 | 10 | 100 | no | max F at B,D | −0.0559 | 2.89 | 71.52 / 73.84 | 73.66 / 76.27 | 67.94 / 69.22 | **72.39 / 70.90** | 72.76 / 74.52 | 73.68 / 78.91 | 68.65 / 69.42 | **72.43 / 71.45** |
| 10 | 5 | 25 | 25 | no | max F at B,D | −0.3740 | 1.40 | 70.88 / 71.80 | 71.79 / 75.43 | 62.37 / 66.60 | **70.53 / 69.98** | 71.18 / 73.06 | 72.50 / 77.36 | 63.63 / 67.47 | **70.44 / 69.59** |
| 10 | 5 | 25 | 50 | yes | - | −0.1332 | 2.75 | 71.43 / 72.93 | 73.11 / 76.72 | 64.48 / 69.01 | 68.91 / 70.84 | 71.64 / 74.59 | 73.35 / 78.62 | 65.29 / 68.74 | 69.93 / 70.90 |
| 10 | 5 | 25 | 100 | yes | - | −0.0377 | 4.46 | 70.47 / 74.14 | 72.06 / 77.58 | 66.08 / 69.56 | 69.95 / 71.43 | 71.00 / 74.53 | 72.10 / 78.78 | 66.39 / 69.57 | 70.06 / 71.64 |
| 10 | 10 | 10 | 25 | no | Q at A; max F at D | −0.3856 | 1.01 | **71.60 / 71.15** | 73.74 / 75.08 | 62.57 / 65.91 | 69.65 / 69.97 | 72.04 / 72.76 | 72.70 / 76.78 | 63.86 / 66.43 | **70.21 / 69.64** |
| 10 | 10 | 10 | 50 | no | max F at B,D | −0.1974 | 1.50 | 72.56 / 72.57 | 74.67 / 75.42 | 66.00 / 68.44 | **72.21 / 70.03** | 73.35 / 73.79 | 74.77 / 77.81 | 67.80 / 68.61 | **72.42 / 70.25** |
| 10 | 10 | 10 | 100 | no | Q at A; max F at A,B,D | −0.0018 | 2.14 | **74.00 / 72.97** | **75.98 / 75.51** | 67.10 / 69.04 | **72.77 / 70.27** | 74.57 / 74.64 | 76.08 / 78.63 | 68.35 / 68.84 | **72.93 / 71.02** |
| 10 | 10 | 25 | 25 | no | max F at B,D | −0.3740 | 1.40 | 70.88 / 71.80 | 71.79 / 75.43 | 62.37 / 66.60 | **70.53 / 69.98** | 71.18 / 73.06 | 72.50 / 77.36 | 63.63 / 67.47 | **70.44 / 69.59** |
| 10 | 10 | 25 | 50 | no | max F at D | −0.1513 | 2.39 | 71.52 / 72.93 | 73.09 / 76.76 | 63.12 / 68.79 | 69.92 / 70.47 | 71.62 / 74.59 | 73.34 / 78.62 | 63.53 / 68.63 | **70.08 / 70.04** |
| 10 | 10 | 25 | 100 | no | Q at B,D; max F at B,D | −0.0433 | 3.57 | 72.11 / 73.91 | 73.47 / 77.64 | **69.64 / 69.54** | **72.19 / 71.58** | 72.75 / 74.51 | 73.50 / 78.84 | **70.10 / 69.45** | **72.29 / 71.52** |
| 10 | 20 | 10 | 25 | no | Q at A,C; max F at B,D | −0.4553 | 0.83 | **71.30 / 68.30** | 74.43 / 74.66 | 62.36 / 64.24 | **72.00 / 69.73** | **72.24 / 71.51** | 73.19 / 75.61 | 65.30 / 65.81 | **72.24 / 70.54** |
| 10 | 20 | 10 | 50 | no | Q at A,B,C,D; max F at B,D | −0.1615 | 1.13 | **72.34 / 71.31** | 75.08 / 75.50 | **67.44 / 66.85** | **73.59 / 69.65** | **73.11 / 73.01** | 75.14 / 76.72 | **69.00 / 68.17** | **74.08 / 69.61** |
| 10 | 20 | 10 | 100 | no | Q at A,B,C,D; max F at A,B,C,D | +0.0292 | 1.35 | **75.62 / 73.10** | **78.60 / 75.55** | **68.82 / 68.32** | **75.35 / 69.78** | **76.77 / 74.58** | **79.06 / 78.40** | **70.45 / 68.78** | **75.80 / 70.13** |
| 10 | 20 | 25 | 25 | no | max F at B,D | −0.3740 | 1.40 | 70.88 / 71.80 | 71.79 / 75.43 | 62.37 / 66.60 | **70.53 / 69.98** | 71.18 / 73.06 | 72.50 / 77.36 | 63.63 / 67.47 | **70.44 / 69.59** |
| 10 | 20 | 25 | 50 | no | Q at D; max F at D | −0.1611 | 2.01 | 72.64 / 73.05 | 74.25 / 75.66 | 68.23 / 68.87 | 70.06 / 70.18 | 72.86 / 73.95 | 73.80 / 78.22 | **68.49 / 68.48** | **70.20 / 70.06** |
| 10 | 20 | 25 | 100 | yes | - | −0.0195 | 2.82 | 72.89 / 73.39 | 74.45 / 76.02 | 68.27 / 69.37 | 70.57 / 70.98 | 73.11 / 74.53 | 74.52 / 78.94 | 68.42 / 69.43 | 70.71 / 71.26 |
| 20 | 5 | 10 | 25 | no | Q at A; max F at B,D | −0.5399 | 0.62 | **70.29 / 68.66** | 72.45 / 73.93 | 62.62 / 63.94 | **71.01 / 69.63** | 70.85 / 70.88 | 72.31 / 75.75 | 63.72 / 64.79 | **70.72 / 70.70** |
| 20 | 5 | 10 | 50 | no | Q at D; max F at B,D | −0.3387 | 1.15 | 71.33 / 72.08 | 74.91 / 75.42 | 66.95 / 68.41 | **72.42 / 69.77** | 71.79 / 73.09 | 75.05 / 77.40 | **69.02 / 68.60** | **72.64 / 69.57** |
| 20 | 5 | 10 | 100 | no | max F at B | −0.0395 | 1.95 | 71.28 / 73.44 | 73.98 / 75.73 | 66.15 / 68.91 | **71.05 / 70.34** | 72.64 / 74.57 | 74.18 / 78.84 | 67.94 / 69.24 | 71.17 / 71.33 |
| 20 | 5 | 25 | 25 | yes | - | −0.5036 | 0.77 | 70.59 / 70.95 | 72.71 / 74.65 | 62.52 / 63.93 | 68.79 / 69.63 | 70.62 / 72.31 | 72.12 / 75.56 | 63.18 / 64.69 | 70.18 / 70.44 |
| 20 | 5 | 25 | 50 | yes | - | −0.2755 | 1.34 | 69.45 / 72.27 | 72.07 / 75.54 | 61.76 / 68.85 | 69.70 / 69.95 | 70.49 / 74.10 | 72.46 / 77.89 | 64.09 / 68.61 | 69.86 / 70.16 |
| 20 | 5 | 25 | 100 | no | max F at B,D | −0.0921 | 2.43 | 71.93 / 73.39 | 73.91 / 75.66 | 68.67 / 69.30 | **71.70 / 70.18** | 72.74 / 74.51 | 74.06 / 78.89 | 69.20 / 69.25 | **71.70 / 71.35** |
| 20 | 10 | 10 | 25 | no | Q at A,C; max F at B,D | −0.5618 | 0.61 | **71.41 / 67.89** | 73.93 / 73.95 | 62.41 / 63.99 | **70.90 / 69.44** | **71.77 / 70.90** | 73.92 / 75.79 | 64.20 / 64.54 | **71.94 / 70.44** |
| 20 | 10 | 10 | 50 | no | max F at B,D | −0.2664 | 1.04 | 71.15 / 71.74 | 74.39 / 75.40 | 66.05 / 67.48 | **70.83 / 69.61** | 72.77 / 73.06 | 74.42 / 76.78 | 67.13 / 68.21 | **72.41 / 69.61** |
| 20 | 10 | 10 | 100 | no | Q at A,C; max F at A,B,D | +0.0004 | 1.57 | **74.70 / 73.08** | **77.28 / 75.55** | 67.30 / 68.35 | **75.08 / 69.78** | **75.77 / 74.67** | 77.48 / 78.45 | 68.29 / 68.60 | **76.79 / 70.70** |
| 20 | 10 | 25 | 25 | yes | - | −0.5036 | 0.77 | 70.59 / 70.95 | 72.71 / 74.65 | 62.52 / 63.93 | 68.79 / 69.63 | 70.62 / 72.31 | 72.12 / 75.56 | 63.18 / 64.69 | 70.18 / 70.44 |
| 20 | 10 | 25 | 50 | no | Q at B,D; max F at B,D | −0.2963 | 1.35 | 72.22 / 72.27 | 74.26 / 75.55 | **68.72 / 68.41** | **70.12 / 70.03** | 72.93 / 73.90 | 74.26 / 77.75 | **68.74 / 68.61** | **70.23 / 70.23** |
| 20 | 10 | 25 | 100 | no | max F at B,D | −0.0705 | 2.35 | 72.41 / 73.39 | 74.47 / 75.71 | 68.36 / 69.05 | **72.27 / 70.02** | 73.21 / 74.52 | 74.61 / 78.87 | 68.40 / 69.13 | **72.37 / 71.40** |
| 20 | 20 | 10 | 25 | no | Q at A,C,D; max F at A,B,D | −0.5214 | 0.58 | **71.20 / 66.30** | **73.96 / 73.29** | 62.08 / 63.64 | **70.97 / 69.47** | **71.42 / 70.63** | 73.90 / 74.99 | **64.20 / 63.76** | **72.05 / 70.94** |
| 20 | 20 | 10 | 50 | no | Q at A,B,C,D; max F at A,B,C,D | −0.2981 | 0.84 | **73.71 / 70.79** | **76.75 / 74.07** | **66.89 / 64.45** | **73.69 / 69.63** | **74.30 / 72.83** | **76.63 / 75.62** | **67.67 / 67.10** | **74.67 / 70.53** |
| 20 | 20 | 10 | 100 | no | Q at A,B,C,D; max F at A,B,C,D | −0.0692 | 1.05 | **76.35 / 73.19** | **79.66 / 75.50** | **68.33 / 68.06** | **74.86 / 69.73** | **77.06 / 74.32** | **79.58 / 78.37** | **69.02 / 68.56** | **75.81 / 69.71** |
| 20 | 20 | 25 | 25 | yes | - | −0.5036 | 0.77 | 70.59 / 70.95 | 72.71 / 74.65 | 62.52 / 63.93 | 68.79 / 69.63 | 70.62 / 72.31 | 72.12 / 75.56 | 63.18 / 64.69 | 70.18 / 70.44 |
| 20 | 20 | 25 | 50 | no | Q at D; max F at B,D | −0.3016 | 1.34 | 71.39 / 72.26 | 75.06 / 75.40 | 66.88 / 68.32 | **72.29 / 70.03** | 72.21 / 73.90 | 75.20 / 77.78 | **68.94 / 68.61** | **72.42 / 70.23** |
| 20 | 20 | 25 | 100 | no | max F at B,D | −0.0116 | 2.00 | 71.82 / 72.82 | 74.14 / 75.74 | 67.53 / 69.03 | **71.38 / 70.30** | 72.72 / 74.61 | 74.29 / 78.62 | 68.25 / 68.95 | **71.52 / 71.00** |
| 30 | 5 | 10 | 25 | no | Q at A,C; max F at D | −0.5331 | 0.44 | **72.02 / 67.24** | 72.02 / 73.55 | 62.12 / 63.89 | 62.12 / 69.51 | **71.63 / 70.55** | 73.84 / 74.71 | 63.34 / 64.05 | **73.31 / 70.71** |
| 30 | 5 | 10 | 50 | no | Q at B; max F at D | −0.2961 | 0.87 | 70.74 / 71.40 | 70.81 / 75.37 | **66.25 / 64.99** | 66.25 / 69.64 | 72.44 / 73.00 | 74.30 / 77.13 | 67.15 / 68.30 | **73.34 / 69.64** |
| 30 | 5 | 10 | 100 | no | max F at D | +0.0106 | 1.61 | 72.40 / 73.32 | 72.40 / 75.55 | 66.30 / 68.42 | 66.30 / 69.63 | 72.89 / 74.69 | 74.60 / 78.61 | 67.18 / 68.61 | **72.95 / 71.03** |
| 30 | 5 | 25 | 25 | no | Q at A,C; max F at D | −0.5495 | 0.44 | **71.93 / 67.18** | 71.93 / 73.32 | 62.27 / 64.05 | 62.27 / 69.50 | **72.01 / 70.54** | 73.20 / 74.88 | 63.33 / 65.03 | **72.77 / 70.57** |
| 30 | 5 | 25 | 50 | no | max F at D | −0.3303 | 0.92 | 71.29 / 71.94 | 71.66 / 75.49 | 66.43 / 68.37 | 67.56 / 69.60 | 71.58 / 73.02 | 75.05 / 77.13 | 67.27 / 68.61 | **72.57 / 69.60** |
| 30 | 5 | 25 | 100 | no | max F at D | −0.0508 | 1.82 | 72.36 / 73.48 | 72.81 / 75.72 | 64.96 / 69.05 | 67.49 / 70.31 | 72.66 / 74.56 | 74.58 / 78.88 | 67.55 / 69.17 | **71.55 / 71.51** |
| 30 | 10 | 10 | 25 | no | Q at A,C,D; max F at D | −0.5019 | 0.44 | **71.05 / 66.18** | 71.05 / 73.24 | 62.07 / 62.33 | 62.07 / 69.47 | **71.37 / 70.25** | 72.35 / 73.45 | **63.80 / 63.61** | **73.86 / 70.94** |
| 30 | 10 | 10 | 50 | no | Q at A,B,D; max F at D | −0.1711 | 0.79 | **72.07 / 67.84** | 72.07 / 75.24 | **67.16 / 64.14** | 67.16 / 69.47 | 72.43 / 72.89 | 74.48 / 75.39 | **68.00 / 67.21** | **73.33 / 70.54** |
| 30 | 10 | 10 | 100 | no | Q at A,C,D; max F at A,D | +0.0315 | 1.31 | **75.53 / 73.12** | **75.53 / 75.47** | 68.01 / 68.48 | 68.01 / 69.74 | **75.65 / 74.50** | 78.15 / 78.38 | **69.11 / 68.32** | **77.25 / 70.81** |
| 30 | 10 | 25 | 25 | no | Q at A,C; max F at D | −0.5495 | 0.44 | **71.93 / 67.18** | 71.93 / 73.32 | 62.27 / 64.05 | 62.27 / 69.50 | **72.01 / 70.54** | 73.20 / 74.88 | 63.33 / 65.03 | **72.77 / 70.57** |
| 30 | 10 | 25 | 50 | no | Q at A; max F at D | −0.3433 | 0.90 | **72.13 / 71.94** | 72.68 / 75.42 | 66.53 / 67.68 | 66.77 / 69.95 | 72.60 / 73.03 | 74.56 / 77.13 | 67.03 / 68.39 | **72.56 / 69.61** |
| 30 | 10 | 25 | 100 | **yes (default)** | - | −0.0106 | 1.73 | 70.76 / 73.42 | 72.49 / 75.65 | 64.77 / 68.64 | 66.28 / 69.76 | 72.40 / 74.65 | 74.15 / 78.80 | 67.27 / 68.87 | 71.22 / 71.32 |
| 30 | 20 | 10 | 25 | no | Q at A,B,C,D; max F at C,D | −0.4037 | 0.44 | **67.91 / 62.35** | 67.91 / 71.32 | **58.52 / 57.97** | 58.52 / 69.39 | **70.91 / 67.63** | **73.73 / 72.65** | **63.65 / 62.99** | **73.85 / 70.97** |
| 30 | 20 | 10 | 50 | no | Q at A,C,D; max F at C,D | −0.2645 | 0.65 | **72.31 / 67.53** | 72.31 / 73.92 | 63.54 / 63.63 | 63.54 / 69.48 | **73.61 / 72.57** | **75.31 / 74.20** | **67.67 / 67.02** | **76.73 / 70.56** |
| 30 | 20 | 10 | 100 | no | Q at A,C,D; max F at D | −0.0431 | 0.83 | **74.70 / 72.19** | 74.70 / 75.39 | 65.15 / 66.09 | 65.15 / 69.50 | **75.76 / 73.70** | 77.86 / 77.95 | **68.72 / 68.22** | **77.72 / 69.64** |
| 30 | 20 | 25 | 25 | no | Q at A,C; max F at D | −0.5495 | 0.44 | **71.93 / 67.18** | 71.93 / 73.32 | 62.27 / 64.05 | 62.27 / 69.50 | **72.01 / 70.54** | 73.20 / 74.88 | 63.33 / 65.03 | **72.77 / 70.57** |
| 30 | 20 | 25 | 50 | no | max F at D | −0.2733 | 0.86 | 70.64 / 71.34 | 70.64 / 75.35 | 65.70 / 67.11 | 66.46 / 69.63 | 71.32 / 73.00 | 74.08 / 77.13 | 67.13 / 68.30 | **73.45 / 69.65** |
| 30 | 20 | 25 | 100 | no | max F at D | +0.0178 | 1.50 | 71.62 / 73.04 | 71.62 / 75.44 | 66.85 / 68.36 | 67.17 / 69.63 | 72.12 / 74.71 | 74.21 / 78.63 | 67.87 / 68.60 | **76.06 / 71.01** |

Summary of the decision pool:
- 10 settings usable;
- Q ≤ Q_dca held at all four starts for 26 settings, and max F ≤ max F_dca for 10. The worst-fall condition is the
  one that binds;
- by start, Q ≤ Q_dca held for 32 settings at A, 45 at B, 37 at C and 38 at D; max F ≤ max F_dca for 47 at A, 30 at
  B, 49 at C and 11 at D;
- 8 settings failed at one start only (7 at D, 1 at B), all on the worst fall (one of them on Q too).

## Why each setting is usable or not, in each pool

One row per setting. "Q at B,D" means Q > Q_dca at starts B and D; "max F at D" means max F > max F_dca at D. No
setting failed the Active rule in any pool. Kraken without 2017 is the boom check's pool (windows 12..48); the check
without 2017 and 2020 has no pool (2 windows, MISSING).

| Y | Z | X | M | Kraken 1x (decision) | Kraken 2x | Binance 1x | Kraken without 2017 |
|---|---|---|---|---|---|---|---|
| 10 | 5 | 10 | 25 | usable (G̃ −0.3935) | usable (G̃ −0.3791) | Q at A,B,C,D; max F at A,B | Q at A,B,C,D; max F at A,B,C,D |
| 10 | 5 | 10 | 50 | usable (G̃ −0.1725) | usable (G̃ −0.1683) | Q at A,B,D | Q at A,B,C,D; max F at A,B,D |
| 10 | 5 | 10 | 100 | max F at B,D | max F at B,D | Q at B,D | Q at A,B,C,D; max F at B,D |
| 10 | 5 | 25 | 25 | max F at B,D | max F at B,D | Q at A,B,D; max F at B | Q at A,B,C,D |
| 10 | 5 | 25 | 50 | usable (G̃ −0.1332) | usable (G̃ −0.1308) | Q at A,B | Q at A,B,C,D; max F at A,C |
| 10 | 5 | 25 | 100 | usable (G̃ −0.0377) | usable (G̃ −0.0369) | Q at A,B | Q at A,B,D; max F at A,B,D |
| 10 | 10 | 10 | 25 | Q at A; max F at D | Q at A; max F at D | Q at A,B,C,D; max F at A,B | Q at A,B,C,D; max F at A,B,C,D |
| 10 | 10 | 10 | 50 | max F at B,D | max F at B,D | Q at A,B,D | Q at A,B,C,D; max F at A,B,D |
| 10 | 10 | 10 | 100 | Q at A; max F at A,B,D | Q at A; max F at A,B,D | Q at A,B,D | Q at A,B,C,D; max F at A,B,D |
| 10 | 10 | 25 | 25 | max F at B,D | max F at B,D | Q at A,B,D; max F at B | Q at A,B,C,D |
| 10 | 10 | 25 | 50 | max F at D | max F at D | Q at A,B,C | Q at A,B,C,D; max F at A,B,C,D |
| 10 | 10 | 25 | 100 | Q at B,D; max F at B,D | Q at B,D; max F at B,D | Q at A,B,D | Q at A,B,C,D; max F at A,B,D |
| 10 | 20 | 10 | 25 | Q at A,C; max F at B,D | Q at A,C; max F at B,D | Q at A,B,C,D; max F at A,B | Q at A,B,C,D; max F at A,B,C,D |
| 10 | 20 | 10 | 50 | Q at A,B,C,D; max F at B,D | Q at A,B,C,D; max F at B,D | Q at A,B,C,D; max F at A,B,D | Q at A,B,C,D; max F at A,B,C,D |
| 10 | 20 | 10 | 100 | Q at A,B,C,D; max F at A,B,C,D | Q at A,B,C,D; max F at A,B,C,D | Q at A,B,D; max F at A,B,D | Q at A,B,C,D; max F at A,B,D |
| 10 | 20 | 25 | 25 | max F at B,D | max F at B,D | Q at A,B,D; max F at B | Q at A,B,C,D |
| 10 | 20 | 25 | 50 | Q at D; max F at D | max F at D | Q at A,B | Q at A,B,C,D; max F at A,B,D |
| 10 | 20 | 25 | 100 | usable (G̃ −0.0195) | usable (G̃ −0.0206) | Q at B,D | Q at A,B,C,D; max F at B,D |
| 20 | 5 | 10 | 25 | Q at A; max F at B,D | Q at A; max F at B,D | Q at C,D; max F at A,B | Q at C,D; max F at A,B,C,D |
| 20 | 5 | 10 | 50 | Q at D; max F at B,D | Q at D; max F at B,D | Q at A,B,D | Q at A,B,C,D; max F at A,B,D |
| 20 | 5 | 10 | 100 | max F at B | max F at B | Q at B,D | Q at A,B,C,D; max F at B,D |
| 20 | 5 | 25 | 25 | usable (G̃ −0.5036) | usable (G̃ −0.5006) | Q at B,C,D; max F at A,B | Q at B,C,D; max F at A,B,C,D |
| 20 | 5 | 25 | 50 | usable (G̃ −0.2755) | usable (G̃ −0.2733) | Q at A,B,D | Q at A,B,C,D; max F at A,B,D |
| 20 | 5 | 25 | 100 | max F at B,D | max F at B,D | Q at B,D; max F at B | Q at A,B,C,D; max F at B,D |
| 20 | 10 | 10 | 25 | Q at A,C; max F at B,D | Q at A,C; max F at B,D | Q at C,D; max F at A,B | Q at C,D; max F at A,B,C,D |
| 20 | 10 | 10 | 50 | max F at B,D | max F at B,D | Q at A,B,D; max F at B | Q at A,B,C,D; max F at A,B,D |
| 20 | 10 | 10 | 100 | Q at A,C; max F at A,B,D | Q at A,C; max F at A,B,D | Q at A,B,D | Q at A,B,C,D; max F at A,B,D |
| 20 | 10 | 25 | 25 | usable (G̃ −0.5036) | usable (G̃ −0.5006) | Q at B,C,D; max F at A,B | Q at B,C,D; max F at A,B,C,D |
| 20 | 10 | 25 | 50 | Q at B,D; max F at B,D | Q at D; max F at B,D | Q at A,B,D | Q at A,B,C,D; max F at A,B,D |
| 20 | 10 | 25 | 100 | max F at B,D | max F at B,D | Q at B,D | Q at A,B,C,D; max F at B,D |
| 20 | 20 | 10 | 25 | Q at A,C,D; max F at A,B,D | Q at A,C,D; max F at A,B,D | Q at C,D; max F at A,B | Q at C,D; max F at A,B,C,D |
| 20 | 20 | 10 | 50 | Q at A,B,C,D; max F at A,B,C,D | Q at A,B,C,D; max F at A,B,C,D | Q at C,D; max F at B | Q at C,D; max F at A,B,C,D |
| 20 | 20 | 10 | 100 | Q at A,B,C,D; max F at A,B,C,D | Q at A,B,C,D; max F at A,B,C,D | Q at D | Q at C,D; max F at A,B,D |
| 20 | 20 | 25 | 25 | usable (G̃ −0.5036) | usable (G̃ −0.5006) | Q at B,C,D; max F at A,B | Q at B,C,D; max F at A,B,C,D |
| 20 | 20 | 25 | 50 | Q at D; max F at B,D | Q at D; max F at B,D | Q at A,B,D | Q at A,B,C,D; max F at A,B,D |
| 20 | 20 | 25 | 100 | max F at B,D | max F at B,D | Q at B,D | Q at A,B,C,D; max F at A,B,D |
| 30 | 5 | 10 | 25 | Q at A,C; max F at D | Q at A,C; max F at D | Q at C,D; max F at A | Q at C,D; max F at C,D |
| 30 | 5 | 10 | 50 | Q at B; max F at D | Q at B; max F at D | max F at B | Q at C,D; max F at D |
| 30 | 5 | 10 | 100 | max F at D | max F at D | Q at B,D | Q at A,B,C,D; max F at B,D |
| 30 | 5 | 25 | 25 | Q at A,C; max F at D | Q at A,C; max F at D | Q at C,D; max F at A,B | Q at C,D; max F at C,D |
| 30 | 5 | 25 | 50 | max F at D | max F at D | Q at D | Q at C,D; max F at D |
| 30 | 5 | 25 | 100 | max F at D | max F at D | Q at B | Q at A,B,C,D; max F at B |
| 30 | 10 | 10 | 25 | Q at A,C,D; max F at D | Q at A,C,D; max F at D | Q at C,D | Q at C,D; max F at C,D |
| 30 | 10 | 10 | 50 | Q at A,B,D; max F at D | Q at A,B,D; max F at D | Q at C,D; max F at A | Q at C,D; max F at C,D |
| 30 | 10 | 10 | 100 | Q at A,C,D; max F at A,D | Q at A,C,D; max F at A,D | Q at A,D | Q at A,C,D; max F at A,D |
| 30 | 10 | 25 | 25 | Q at A,C; max F at D | Q at A,C; max F at D | Q at C,D; max F at A,B | Q at C,D; max F at C,D |
| 30 | 10 | 25 | 50 | Q at A; max F at D | Q at A; max F at D | Q at D; max F at B | Q at C,D; max F at D |
| 30 | 10 | 25 | 100 | usable (G̃ −0.0106) | usable (G̃ −0.0118) | Q at B,D | Q at A,B,C,D; max F at B,D |
| 30 | 20 | 10 | 25 | Q at A,B,C,D; max F at C,D | Q at A,B,C,D; max F at C,D | Q at C,D | Q at C,D; max F at C,D |
| 30 | 20 | 10 | 50 | Q at A,C,D; max F at C,D | Q at A,C,D; max F at C,D | Q at C,D | Q at C,D; max F at C,D |
| 30 | 20 | 10 | 100 | Q at A,C,D; max F at D | Q at A,C,D; max F at D | Q at D | Q at C,D; max F at D |
| 30 | 20 | 25 | 25 | Q at A,C; max F at D | Q at A,C; max F at D | Q at C,D; max F at A,B | Q at C,D; max F at C,D |
| 30 | 20 | 25 | 50 | max F at D | max F at D | Q at D; max F at A,B | Q at C,D; max F at D |
| 30 | 20 | 25 | 100 | max F at D | max F at D | Q at D | Q at A,B,C,D; max F at B,D |

## The 1x/2x cost check and the counts

**The cost check** (PLAN.md section 10, read as amendments R2.2 and R3 reading 5 settle it):
- 10,584 pairs of Kraken dip runs, the same setting, start and window at 1x and at 2x costs.
- The ladder's own decisions (its triggers, line crossings and re-arms, `events_hash`) were equal in all 10,584
  pairs. They come from the index and its one-year high alone, which hold no cost. A difference would have stopped the
  run (stop rule 5).
- The orders actually sent (their closes and reasons, `orders_hash`) differed in 1,358 pairs (12.8%), a description:
  - 37 differ in the number of buy orders and 431 in the number of limit fixes (14 in both). The other 904 have the
    same counts, with an order on another close or with another reason;
  - of the 431 with another number of limit fixes, 412 have fewer at 2x;
  - they spread over all 54 settings, all 49 windows and all four starts; 31 are at the default;
  - the twins differ too: 1,698 dca-same and 1,821 lump-same pairs of 10,584, and 9 hold pairs of 196 (hold's start
    purchase is a dollar order too);
  - run 0 had 63 such pairs (0.6%). Two things act together. R3 lets the costs move the weights (reading 5): a dollar
    leg's cost comes out of the coin it buys, so the weights after every buy depend on the cost level. (Run 0's target
    orders held their targets exactly after a fill, at any cost: TESTING.md #42.) And the measured costs are larger,
    so 1x and 2x lie further apart (69 against 138 bps at 1,000 USD; the placeholders gave 20 against 40). So more
    pairs part, and the rise cannot be put down to R3 alone. The audit traced every one of the 1,358 to a cap or a
    limit fix, never to the ladder's own decisions ([AUDIT.md](AUDIT.md), section 4).

**The counts** (all as section 7 requires, 0 failed):

| Pool | Dip | dca-same | lump-same | Hold | Runs |
|---|---|---|---|---|---|
| Stage 1: Kraken 1x (49 windows) | 10,584 | 10,584 | 10,584 | 196 | **31,948** |
| Stage 2: Binance 1x (41 windows) | 8,856 | 8,856 | 8,856 | 164 | 26,732 |
| Stage 2: Kraken 2x (49 windows) | 10,584 | 10,584 | 10,584 | 196 | 31,948 |
| Total | 30,024 | 30,024 | 30,024 | 556 | **90,628** (stage 2: 58,680) |

- 118,764 ladders logged (Kraken 1x 41,940; Kraken 2x 41,940; Binance 34,884), the same as run 0; 394 of them sent no
  order (run 0: 401).
- No dip run in any pool had an ordered total of 0, so the "twins equal hold" check (section 10, R2.4) never applied.
- Each twin's ordered total equals its dip run's: exactly for lump-same, and to 1.5e-16 of the amount for dca-same
  (its 12 pieces summed back).
- Every window held all its calendar closes except Kraken's one pinned missing close, 2018-01-13 (729 to 731 rows a
  window).
- The tracked [runs.csv](runs.csv) holds the 90,628 runs, one row each, with run 0's columns plus `kept_usd`, and no
  Sharpe, end-value or total-return column. Its numbers equal `runs.parquet`'s to the 6 significant digits it prints.
  The tracked [decision.json](decision.json) is byte-identical to the run's.

## Deviations and readings

**Deviations from the plan: none found.** Checked against PLAN.md as amended (R1, R2, A1, R3, A1 for run 1 and the
amendment run 1 entry):
- the grid (54 settings, 4 starts, 49 Kraken and 41 Binance windows, 1x and 2x) and the counts;
- the data pins in `start.json`: R3's snapshot `6914f1d7a5c206c8` and bars hash `c6745028…` (both enforced for
  amendment runs), and PLAN.md section 3's panel hashes `355aabe2…` (2190 rows) and `2c1a4257…` (1963 rows); run 0's
  pins recorded beside them;
- the Steady limits as read (cash ≥ 20%, each coin ≤ 60%, budget 35%);
- the costs as read (`start.json`): at 1x pool fee 0, 0x fee 15 bps, slippage 30, 54, 26 and 5 bps at 100, 1,000,
  10,000 and 50,000 USD, gas 0.15 USD; at 2x every one doubled;
- run 0 read from the RUNLOG (its results folder is not on this machine): one start line and one 'complete' line, its
  tracked copies present, as R3 requires;
- D1-D3 recomputed from the runs, with identical results;
- the outputs of section 14, with run 1's tracked copies in `run1/` and run 0's unchanged.

The run's own start-up re-timing projected 41.6 CPU-minutes, above A1 for run 1 (26.0-28.9) and under the 240 limit.
The run took 1178.8 s on 2 workers (the grid 1173.6 s).

**Readings that matter** (pinned before any run in `dipbuy.READINGS_PINNED` and `run.py`'s `INTERPRETATIONS`, both
in the config hash and the start record, and settled in PLAN.md amendments R2 and R3):
- **R3, dollar buys.** Every buy spends f × amount USD on BTC and (1 − f) × amount on ETH at the next open; each leg's
  cost comes out of its coin; the USDC falls by exactly the amount. The caps are unchanged: judged at close t on the
  close-t weights, and the nominal targets are what R1 checks. Limit fixes stay target-weight orders.
- **R3, kept legs.** A leg of 0 USD, or one whose cost reaches its size, is not sent; its USD stays in USDC as "kept".
  So "ordered (before caps)" is sent + kept + capped + blocked. A start-purchase leg that is not sent is recorded
  nowhere; the grid never reaches one (its legs are 375 USD or more).
- **R3, costs move the weights** (reading 5). With that and the larger measured costs together, more 1x/2x pairs send
  different orders (above).
- **The one-year high's window** (R2.1): H_t uses the closes with t − 365 days < close ≤ t, 365 daily closes, close t
  included. Run 0's audit measured the other reading's effect (8 of 30,024 dip runs); run 1 was not rerun under it.
- **"Ordered (before caps)"** (R2.3) feeds δ, G and the twins. So δ counts money the limits never let in: at the
  default 1.44-1.95 times the starting cash, while the ladder sent 1.06-1.16 times. The twins order the same total,
  and the limits cut them harder (dca-same by a median 36-47%, lump-same by 46-65%), so they got less money into
  crypto and ended holding more cash (median USDC left: the ladder 24-29%, dca-same 30.5-39.5%, lump-same 36-43%; 39-57%
  of the ladder's runs ended below 25% USDC, against 16-20% of the twins'). T_dca and T_lump mix when the money went
  in with how much of it got in.
- **The cost check** reads "order closes equal at 1x and 2x" as the ladder's decisions (R2.2; above).
- **Smaller readings** (unchanged from run 0): the knife from the open of the last order's fill row through the re-arm
  close (or the last close), signed; G̃ over the runs with an order (all of them here); the median δ over every run of
  the setting; Active as 2 × active windows ≥ windows (never binding here); D1 MISSING on any failed run (none
  failed); D3 at the default only; a window's year is the calendar year of its first close; the boom years ranked on
  Kraken's BTC closes by bar day, written into `start.json` before any backtest.

## Known weaknesses (PLAN.md section 15, and what this run showed)

- **Two changes at once.** Run 1 changed the order type and the costs together, so no difference from run 0 can be
  put down to R3 alone.
- **Not fresh data,** and no validate look. Every price of 2017-2022 had been seen through earlier studies and run 0.
- **Overlapping windows:** 49 two-year windows a month apart. One crash (2018, 2022) or one boom (2017, 2020-21)
  stands behind many windows. The D2 checks show how much the default leans on the 2017 windows.
- **The twins use the run's own total,** known only at the end, and at M = 100% that total is above the starting cash,
  so the twins are capped too. They are yardsticks, not strategies a customer could follow.
- **One wallet size** (5,000 USD), no later deposits, one lookback for the high (365 days), daily checks only.
- **The ladder never sells except by the limit fix.** At the default the limit fix sold a median 14-18 times a window.
- **f is 50% or 75% only;** other BTC/ETH splits are untested.
- **The default sits at a corner of the range** (the largest Y, X and M), and its bad-case margin is thin (start D:
  71.22% against 71.32%). It is an isolated passing point, and it is picked in sample, on the same 49 windows it is
  described on.
- **Small legs.** Legs of a few cents are kept in cash (R3: 270 legs in this run); legs a little larger are still sent
  and can buy less coin than the gas they pay (QA finding Q14, open: 272 legs here, 94.73 USD in all). The tables
  count kept USD, not legs; both counts come from a rerun.
- **Caps judged at the close.** A buy is sized on the close's weights and filled at the next open, so it can land a
  hair past 22% USDC or 58% in a coin (at worst 21.9% and 58.2%), never past the Steady limits.
- **The scouting engine, the measured costs from one evening of quotes, and exchange candles,** not NautilusTrader and
  not Base prices. The costs are to be re-measured before launch.

## Record

- **The run:** amendment run 1, 2026-12-08 04:18:52 to 04:38:31 UTC, on commit `c7cd497` with a clean tree
  (`start.json` and the [RUNLOG](../RUNLOG.jsonl)). Command: `uv run python research/buy-the-dip/run.py --amendment 1
  --workers 2`.
  - Config hash `d75775c6f8f1d4e1…`, snapshot `6914f1d7a5c206c8`, 2 workers (forked), 1178.8 s (the grid 1173.6 s).
  - 90,628 runs (31,948 in stage 1 and 58,680 in stage 2), 0 failed; 118,764 ladders logged; 139 blocks.
  - Trigger: QA finding Q6 and the owner's decision of 2026-12-07
    ([the dated record](../../../reports/director/2026-12-07-owner-ok-buy-the-dip-r3.md)). The first of at most 2
    amendment runs (stop rule 6).
- **Before the run:**
  - PLAN.md amendment R3 and the R3 build, its review and fix check (TESTING.md #91-#95), and two test fixes found
    on the way, with no code change (#96, #97);
  - A1 for run 1: 26.0-28.9 CPU-minutes projected, under the 240 limit;
  - on `c7cd497`: the full tier, the deep profile, ruff and the dashboard tests passed (banner).
- **Outputs:**
  - `results/buy-the-dip/run1/` (git-ignored): `start.json`, `summary.json`, `decision.json`, `runs.parquet`,
    `ladders.parquet`, `failures.parquet` (empty) and `blocks/` (139 blocks);
  - tracked: [decision.json](decision.json) and [runs.csv](runs.csv) in this folder, and the shared
    [RUNLOG.jsonl](../RUNLOG.jsonl). Run 0's [RESULTS.md](../RESULTS.md), [AUDIT.md](../AUDIT.md),
    [decision.json](../decision.json), [runs.csv](../runs.csv) and RUNLOG lines are unchanged.
- **This file:**
  - every number recomputed from run 1's `runs.parquet`, `ladders.parquet`, `decision.json`, `start.json` and
    `summary.json` by scratch code written from PLAN.md sections 8-9, R2 and R3, using pandas and numpy only;
  - it agrees with `decision.json` exactly: D1 in all four pools (every setting's G̃, median δ and usable flag, and
    every cell of the 216-row tables), D2's label, D3 (every number, per start and by year) and the three per-setting
    tables; T_dca, T_lump, T_hold, G and δ were also recomputed from the runs' end values and ordered totals, with no
    difference;
  - run 0's side of the comparison is from its tracked `decision.json` and `runs.csv`;
  - the draft reran nothing with `dipbuy.py`. So run 0's descriptions that came from such reruns (the time-average
    crypto share, dca-same's first cut, the index around the worst knife, the share of each ladder cut by the caps)
    are not repeated here;
  - the draft read no bar itself. One scratch import picked up, by mistake, a module of the same name that
    `backtest-auditor` had just written in the shared scratch folder, and ran its guarded train-panel load once
    (requests ending 2023-01-01, as its own report shows). Nothing from it was used here;
  - the revision after the audit reran all 90,628 runs once with the lab's engine (`dipbuy.dip_buy`, as `run.py`
    calls it), only to count three things the tables cannot: the ladder buy fills that land past the caps at the
    next open, the kept legs and the Q14 legs. Every rerun's end value and order hash equal `runs.parquet`'s. It
    read the train panels through `run.py`'s own guarded loader (`load_panel`, last close 2023-01-01, a later close
    refused), and their hashes equal section 3's. Its scratch code is in its own folder of the session scratchpad
    (`run1audit/qrfix/`) and imports nothing from the auditor's.
- **Audit:** [AUDIT.md](AUDIT.md), by `backtest-auditor`, 2026-12-08: PASS for the run and its decision. It sent the
  draft back for five points (findings 1-5), none of which changes a decided number. They are fixed in this file,
  together with a fact-check's smaller points (the note at the end of the banner).
- **Validate-window looks used for buy-the-dip: 0.** None is planned (section 12). The test window was not read.
