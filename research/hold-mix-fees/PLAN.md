# hold-mix-fees: pre-registration

**Status: PRE-REGISTRATION, written 2026-12-13 by `quant-researcher`, before any code, run or result of this study.**
Repo HEAD at writing `132240d`, clean tree before this folder was added. No bar was read for this plan, and no file
under `results/` (hold-mix-cap's run 0 folder is not on this machine).
**Amended 2026-12-13, still before any code or run:** the reviews of `backtest-auditor` and `risk-officer` on `5d41ddf`
are applied in place, and the lead's decisions L1-L3 are pinned (section 14).

This is the follow-up of hold-mix-cap ([../hold-mix-cap/PLAN.md](../hold-mix-cap/PLAN.md), called **HMC** below). The
owner asked on 2026-12-13 to make "hold this mix" release-ready now, with the measured fees, on NautilusTrader, and
added a requirement: "we should not be trading if its gonna cost too much in fees"
([record](../../reports/director/2026-12-13-owner-answer-hold-mix-real-costs.md)). **HMC's sections hold unless this
file changes them.** "HMC 4.2" means that section of HMC's plan, unchanged.

> **Run 0 is SCOUTING:** the lab's reference engine, as in HMC, now with the measured costs and the 10 USD minimum.
> **The numbers the app shows come only from the NautilusTrader rerun** (section 12, amendment N1, pre-registered
> now). They reach the app only after the rerun meets its match rule, after its audit, after `risk-officer`'s check
> and with the owner's OK. Nothing goes into `strategies/`, `reports/<strategy>/` or `exports/`.

## Where this lives, and why

It is a **new study folder**, not a set of amendments to HMC:
- **The change is a product change, not a bug fix.** The owner asked for measured fees and a 10 USD minimum per swap.
  HMC's stop rule 7 allows amendment runs only for bugs (at most 2). Using one here would mean amending a stop rule of a
  finished, audited study after its results.
- **The minimum changes how the rules must be read.** It needs the wallet's value in USD, so the tool's decisions now
  depend on wallet size and costs. HMC 4.6, its consistency stop on that point and several readings of HMC section 9
  no longer hold. Changing them inside HMC would rewrite HMC's `run.py`, its 226 tests and its record.
- **HMC stays as it is:** run 0, RESULTS.md, AUDIT.md, RISK.md and its config hash. Its two amendment runs stay
  available if a bug is ever found in run 0.
- **The desk has done it this way before.** buy-the-dip-steady (a new variant of a tool) was a new study.
  vol-steady and downvol-steady were copied from their parents and adapted. buy-the-dip's R3 was an amendment
  because it fixed a bug (QA finding Q6).

This study keeps HMC's data, grid, windows, metrics, thresholds and rules A-E. Its run 0 reruns HMC's grid with the
measured costs and the minimum. Its amendment N1 (section 12) is the NautilusTrader rerun, modelled on
buy-the-dip-steady's N1.

## In plain words

"Hold this mix" keeps a customer's crypto and cash mix within a drift band. In November the lab simulated it on
2017-2022 prices with made-up (placeholder) fees and the lab's simple simulator. The owner then set the defaults by
wallet size: 30% off target with at most 2 rebalances in any 30 days for wallets up to 5,000 USD, and 50% with at most
1 above that. The measured fees are about 3 times the placeholders for a 1,000 USD swap.

This study does three things:
1. **It adds a 10 USD minimum per swap**, as the buy-the-dip tool has (owner, 2026-12-09). A swap under 10 USD is not
   sent, and that coin is left as it is. A trade back to the mix is made only if the coin that left its band needs a
   swap of at least 10 USD. Fixes of a Steady limit are always sent, whatever their size.
2. **It reruns the November study with the measured fees.** The same rules decide the defaults, with no threshold
   changed. Rule A refuses any band whose typical fees are above 0.25% of the wallet a year. The current defaults are
   decided again, not kept.
3. **It reruns on NautilusTrader every run behind a number the app shows** (every band and cap the app offers, at
   every wallet size). Each NautilusTrader run is paired with the simple simulator's run and must match it. The app's
   defaults, fees, falls and risk labels then come from the NautilusTrader runs.

Train years only (2017-2022). It claims no edge, approves nothing and sets no limit.

## 1. Question and expectations

**Question.** With the measured fees and a 10 USD minimum per swap, which band and cap should the app suggest for each
wallet size? What fees, falls and risk labels does it show, computed on NautilusTrader?

**Expectations, written now so that a surprise shows.** These are arithmetic on HMC run 0's published medians and the
two cost tables, not results:
- **Fee rate per swap, the customer's part** (pool + aggregator + slippage; gas is ours). Placeholders: 15 bps up to
  100 USD, 20 at 1,000, 35 at 10,000 and about 45.5 at 50,000 (extended along the table's last segment). Measured: 45,
  69, 41 and 20. So customer fees should be about 3 times HMC run 0's for 500 and 5,000 USD wallets. For 50,000 USD
  wallets, whose swaps are about 3,000-10,000 USD, they should be about 1.2-2 times.
- **The costliest wallet size lies inside the bracket above 5,000 USD.** The measured rate peaks at 1,000 USD swaps (69
  bps, about 3.4 times the placeholder's 20). A 30% band break on a 20% coin target in a 15,000 USD wallet is a swap of
  about 0.30 × 0.20 × 15,000 = 900 USD. This is why section 5 adds 15,000 USD wallets (`backtest-auditor`'s review),
  from this arithmetic, not from a result.
- **Rule A's fee test (at most 0.25% a year).** HMC run 0's medians at 5,000 USD on Kraken at 1x were 0.09% a year at
  30% with a cap of 2 and 0.06% at 50% with a cap of 1. About 3.2 times those is 0.29% and 0.19%. So at measured costs
  the 50% band likely passes at every wallet size, and 30% sits near the line at 5,000 USD. At doubled costs (about
  0.58% and 0.38%) likely no band passes at 500 or 5,000 USD. If so, the robust default there is "none", and section
  9.3's fallback (measured costs only) decides. **The default for wallets up to 5,000 USD would then move from 30%
  with a cap of 2 to 50% with a cap of 1.**
- **The minimum rarely binds at 5,000 USD and above.** A band break's own swap is more than b × T × V ≥ 0.05 × 0.05 ×
  5,000 = 12.5 USD unless the wallet has fallen below 4,000 USD. At those sizes the minimum mostly holds back the small
  swap of the coin that is still inside its band. At 500 USD, at the 30% band, a band break's own swap is just over
  150 × T USD: under 10 USD for the two mixes with a 5% coin target (7.5 USD), and, once the wallet has halved to 250
  USD, for every coin target of 12.5% or less (at the 50% band, under 8%). Those mixes trade less there and spend more
  days out of band.
- **Little else should move.** Rebalance counts and the recommended caps should move only at 500 USD. Falls should move
  by the fee difference only, tenths of a point. Rule C's evidence for Steady's limit of 2 should not move: closeness
  is unchanged wherever the minimum does not bind.

**What would change the product** (each is reported, and none is a failure of the study):
- No band the app offers meets the conditions for a wallet-size bracket, even at measured costs (section 9.3: the
  owner then decides whether the tool is offered for that bracket).
- The defaults move (expected for wallets up to 5,000 USD, above).
- The minimum holds back so much at 500 USD that a mix with a 5% coin hardly trades.
- A mix's risk label moves across Steady's 35% line.

## 2. Prior looks (disclosure)

| # | When | Who | What was seen | Bearing on this study |
|---|---|---|---|---|
| P1 | 2026-11-21 | HMC run 0 | This study's grid, bars and windows on the reference engine, with placeholder costs and no minimum: RESULTS.md, AUDIT.md, RISK.md, `decision.json`, `runs.csv`, `falls.csv` | Its closeness numbers (days out of band, rebalances, N\*(b)) are known, and they move only where the minimum binds. The thresholds were fixed before it, and are unchanged |
| P2 | 2026-11-22 to 2026-12-13 | the owner | Answers given knowing P1: the defaults by wallet size, Steady's limit of 2, the 30% and 50% bands, the cap choices, labels by risk, the 10 USD minimum (dip tool), the 2026-12-13 answer | They fix the settings the app offers and the inputs of section 9.3 |
| P3 | 2026-12-07 to 2026-12-12 | buy-the-dip run 1, buy-the-dip-steady run 0 and its NautilusTrader rerun | The same snapshot's train bars | The same bars read again; no bearing on this rule |
| P4 | 2026-12-13 | this plan's author | HMC PLAN.md (its header and sections 1-13), RESULTS.md (summary, headline, run record), `docs/app/features.md` "Hold this mix" (HMC run 0's per-band medians and falls), buy-the-dip PLAN.md R3, buy-the-dip-steady PLAN.md N1 and `nautilus/NAUTILUS.md`, `config/*.yaml`, engine docstrings | Section 1's arithmetic uses HMC run 0's published medians |
| P5 | inherited | | HMC 2's L1-L9 | As there |

Not read for this plan: HMC's AUDIT.md and RISK.md (headings only), anything under `results/`, the catalog and
`reports/costs/2026-11-25.md`.

**What this means.**
- **One prior run of this grid** (HMC run 0). It used other costs and had no minimum, so no fee number and no default
  of this study exists yet.
- **Four choices were made knowing HMC run 0.** Section 9.3's offered bands and wallet-size brackets follow the
  owner's decisions, which were made on HMC run 0. Section 12's list of runs follows the settings the app offers.
  **Section 9.3's fallback to measured costs was chosen knowing (section 1) that doubled costs likely reject every
  band at 500 and 5,000 USD.** That is a forking path in plain view; the lead fixed it before any code (L1, section
  14), and after run 0 it can only be dropped. **The label measure of section 12.5 was fixed knowing HMC run 0's
  falls** (published per band in `docs/app/features.md`); the lead fixed it before any code (L2), and a later change
  can only move mixes out of Steady.
- **15,000 USD wallets** (section 5) were added from section 1's arithmetic on the two cost tables, not from a result.
- **Validate-window looks: 0, and the study makes none.**
- Like HMC, this study becomes a prior look for later Steady rebalancing work.

## 3. Data

| Item | Pinned |
|---|---|
| Snapshot | `6914f1d7a5c206c8`, bars hash `c67450287f71e0f647eaed7f78c6a54619026023ba1ae4f9c2c471236c2f4fb9` (the catalog the lead rebuilt on 2026-12-07, `reports/data/2026-12-07-6914f1d7a5c206c8.md`; also used by buy-the-dip run 1 and buy-the-dip-steady). `run.py` refuses to start unless both match `data/catalog/SNAPSHOT.json` |
| Panels | HMC 3, unchanged: Kraken daily (2190 rows, 2018-01-13 missing) and Binance daily (1963 rows from 2017-08-18), loaded through `lab.data.panel.load_panel` with `last_close` 2023-01-01 00:00 UTC; panel hashes `355aabe2…` and `2c1a4257…`, which buy-the-dip's R3 found unchanged on this snapshot. Any other count or hash: stop |
| Never read | Any close after 2023-01-01 00:00 UTC (HMC 3 and stop rule 3) |

## 4. The rule

HMC 4.1-4.5 hold, with the 10 USD minimum added. Changes are in **bold**.

### 4.1 In plain words (the app's version)

Once a day, at the daily close, the tool looks at the wallet.
1. If cash is under 20% or one coin is over 60% (the Steady limits), it trades back to the mix that day, whatever else
   is true. **Every swap of that trade is sent, whatever its size.**
2. Otherwise, if BTC or ETH is more than b off its target (as a share of that target), **and the swap that coin needs
   is at least 10 USD**, it trades back to the mix, unless its last rebalance was less than W days ago (then it waits).
3. Otherwise, with the optional reset: if it has not traded for R days, **and some swap is at least 10 USD**, it trades
   back to the mix (unless it waits, as above).
4. **A trade back to the mix sends every swap of 10 USD or more. A smaller swap is not sent: that coin is left as it
   is, unless leaving it would put the mix past a Steady limit (with HMC's margin h); then it is sent too.** The first
   buy follows the same rule.

### 4.2 The rule exactly

HMC 4.2's inputs, clocks, steps and orders, plus:
- **m = 10.0 USD** (`MIN_SWAP_USD`): the app's minimum per swap (owner, 2026-12-09, for the dip tool; this study
  applies it to this tool). A test pins it equal to `lab.runner.dipsteady.MIN_SWAP_USD`, so the two tools share one
  number. It is not in `config/`. It is a rule, not a cost, so it stays 10 USD at 2x costs.
- **V_t** = the wallet's value in USD at close t, as the engine hands it to the step before the decision. Reference:
  `dollars.simulate`'s value, the capital times the product of (1 + ret) to close t, the engine's own expression,
  unrounded. NautilusTrader: the USDC balance plus each coin's units times its close, from the account, rounded to 12
  decimals as the weights are (the documented difference (1) of 12.2; TESTING.md #107's class). The keep engine pins
  both expressions in its docstring and by a test (section 15.1). **Both engines record, at every close, the exact
  value and weights handed to the step** (attrs `seen_value` and `seen_weights`). The minimum check, every line check
  and the triage of 12.2 read those, never values recomputed afterwards.
- **The nominal swap** of coin a at close t: **u_a = |T_a − w_a(t)| × V_t**, with w_a(t) the weight the rule sees at
  close t. It is judged at close t, on nothing later. A swap is **big enough** when u_a ≥ m. The test is inclusive:
  exactly 10.0 USD is sent, and `nextafter(10, 0)` is not (as `dipsteady` judges it).
- **Sent, kept or neither.** In a band, reset or first-buy order, a coin with T_a > 0 and u_a ≥ m (and u_a > 0) is
  **sent** to T_a. A coin with T_a > 0 and 0 < u_a < m is **kept**. A coin with u_a = 0 (every coin with T_a = 0, whose
  weight is exactly 0) is **neither**: it is not counted in section 8's measures, and in the order it keeps its target
  T_a, as in HMC (for T_a = 0 its leg is exactly 0, as it holds no units), as `dipsteady` treats a part of 0.
- **The Steady limits come before the minimum.** Once the sent and kept coins are decided, the order's nominal targets
  (T_a for a sent or neither coin, w_a(t) for a kept one) must pass `portfolio.check_targets(min_cash, max_coin,
  headroom=h)` with the limits as read and HMC's h = 0.02 (as `dipsteady`'s `targets_check`). If they fail, **every
  kept coin is sent too, whatever its size** (a **forced** swap, counted with section 8's small swaps). A first buy
  cannot fail: a coin left in USDC only adds cash, and the mix itself passes.

At each close t, the first matching step decides (HMC's table, re-ordered so that the minimum comes before the wait):

| Step | Condition at close t | Order | Reason | Counted | Restarts the wait |
|---|---|---|---|---|---|
| 1 | t = 0 | **each sent coin to its target; a kept coin stays in USDC**; no order if no coin is sent | `first` | no | no (sets `last_any`, if an order is sent) |
| 2 | Breach (`portfolio._breach_test`, as HMC) | the full target vector, **every leg of any size: no minimum** | `limit` | yes | yes |
| 3 | **Some coin with T > 0 is out of band (abs(w − T) > b·T, strict) and its u_a ≥ m** | as step 5 | `band` | yes | yes |
| 4 | **A reset is due (ts[t] − `last_any` ≥ R days) and some coin's u_a ≥ m** | as step 5 | `reset` | yes | yes |
| — | Step 3 or 4 matched, `last_reb` is set and ts[t] − `last_reb` < W days | none: **held by the wait** | | | |
| 5 | The order of step 3 or 4 | **each sent coin to its target, each kept coin as it is; if those targets fail `check_targets`, every coin to its target** | | | |
| 6 | otherwise | none | | | |

- **A kept coin is left as it is.** It is not swapped at the fill and pays no gas. In the engines, it is a target order
  with that coin marked "keep": at the fill, the coin's target is its own weight drifted to the open, so its leg is
  exactly 0. The fill's costs are shared pro rata, as `portfolio._simulate` shares them with a coin it did not swap
  (HMC 4.5). Section 15.1 has the engine contract.
- **Below the minimum.** A close where some coin is out of band, or a reset is due, but no swap that would decide it
  is big enough (step 3: no out-of-band coin's u_a ≥ m; step 4: no coin's u_a ≥ m) sends nothing. It is not counted,
  and it moves no clock. It is recorded as **below the minimum**, whether or not a wait runs. HMC's `held` (held by the
  wait) counts only closes where step 3 or 4 matched with the minimum met.
- Unchanged: one order per close at most; a decision at the last close is never sent; every order sets `last_any`,
  and every counted order sets `last_reb`; a limit order inside the wait is flagged; the first buy does not start the
  wait (HMC A1).

### 4.3 Edge cases (pinned)

HMC 4.3 holds, and in addition:
1. **The 10 USD line:** u_a = 10.0 exactly is sent; one ulp under is kept.
2. **A band break whose swap is under 10 USD**, while the other coin's swap is bigger: no order. Step 3 needs the
   out-of-band coin itself to have a big-enough swap, so the tool never trades a coin that is inside its band while
   the coin that left its band cannot be traded. The close is below the minimum, and the next close is judged afresh.
3. **A partial rebalance:** the out-of-band coin's swap is big enough and the other coin's is not. Only the first is
   sent. It counts as one rebalance and restarts the wait. The kept coin may stay off its target, and its days outside
   its band count in D_out. The minimum's cost in closeness shows up in the metrics, and rule B judges it.
4. **A reset whose swaps are all under 10 USD:** no order. `last_any` does not move, so the reset stays due, and it is
   judged again at each close (a description only, on the full runs).
5. **A limit fix is sent whole**, including a swap of a few cents (it pays gas, which is ours; it is counted and reported,
   section 8).
6. **A breach and a band break on one close:** one limit order, sent whole (HMC).
7. **The first buy:** a coin whose first-buy swap T_a × V_0 is under 10 USD stays in USDC. Every later close then sees
   it out of band (its weight is 0), and it is bought by a band order once its swap reaches 10 USD. On the grid this
   never happens: the smallest first-buy swap is 0.05 × 500 = 25 USD. It is pinned and tested by hand on a small wallet.
8. **The swap at the fill differs from the nominal one** (the open moved). A coin judged big enough at close t is sent
   even if its swap at the open is under 10 USD. The decision is the close's, and such legs are counted (section 8).
9. **A coin with target 0** never has a swap and is never out of band (HMC).
10. **The minimum never sends an order that breaks a Steady limit** (`risk-officer`'s review). Example: a 250 USD
    wallet in a 78% mix (BTC and ETH each 39%), 30% band. BTC at 27% is out of band (0.12 > 0.117) with a swap of 30
    USD; ETH at 42% is in band with a swap of 7.5 USD. Keeping ETH would leave cash at 19%, under 20%, so
    `check_targets` fails and ETH's 7.5 USD swap is sent too (forced): cash goes back to 22%. A kept coin can still
    drift into a breach later; that is fixed whole by a limit order (step 2) at the close where it shows.
11. **A band break under the minimum on a close where a reset is due.** Step 3 does not match (the out-of-band coin's
    swap is under 10 USD), so step 4 is judged: if some coin's swap is at least 10 USD, the close is a reset (reason
    `reset`, counted, the wait restarted) that sends every big-enough coin and keeps the out-of-band one, unless
    `check_targets` forces it. The close is not below the minimum.
12. **The reset when no first buy is sent.** `last_any` is unset, and the reset is measured from close 0. It changes no
    order: with no coin bought the wallet is all USDC, V_t never moves, and no swap ever reaches 10 USD. Pinned for
    the code.
13. **A coin with u_a = 0** (the ETH of an f = 1 mix, or a weight exactly on its target) is neither sent nor kept, and
    is not counted (section 4.2).

### 4.4 Execution and costs

HMC 4.5, except for the following:
- **Costs:** `config/costs.yaml` as it is now: the measured costs, owner-approved 2026-11-25. At 1x this is
  `Costs.from_yaml(capital_usd=V)`; at 2x it is `.stressed()`, which doubles every cost, gas included (the minimum
  stays 10 USD). Customer fees leave gas out (gas is ours), as in HMC 8.
- The most gas one rebalance can cost is 2 × 0.30 USD at 2x, 0.12% of a 500 USD wallet.
- The engine is the reference engine with the "keep" order (section 15.1). With no kept coin, it is
  `portfolio._simulate` bit for bit.

### 4.5 The decisions now depend on wallet size and costs (this replaces HMC 4.6)

The minimum reads V_t. So where it binds, the decisions differ between 500, 5,000 and 50,000 USD, and a little between
1x and 2x (costs move V_t). Consequences:
- Each decision reads its closeness numbers and rebalance counts at its own wallet size and cost level (section 9.1).
- HMC's consistency stop "the path hash is equal across the 6 cost settings" now applies only where it must hold. For
  each configuration, the settings in which the minimum never acted (no kept or forced coin and no close below the
  minimum) must have equal path hashes. `holdmin`'s path hash covers each order's kept and forced coins and the closes
  below the minimum, as well as HMC's fields. The no-minimum description (section 5) must have equal paths at 500 and 5,000 USD, and must
  equal `holdmix.hold_mix` bit for bit (section 7).

## 5. The grid

HMC 5, unchanged, every run with the minimum: 27 mixes, the 6 bands (0.05-0.50), the 7 caps (none, 8, 4, 2, 1, 0.5,
0.25), the yearly reset on the full runs, wallets of 500, 5,000 and 50,000 USD, 1x and 2x, and HMC A1's other
first-buy reading as a description.

**One addition: 15,000 USD wallets** (`backtest-auditor`'s review; section 1's arithmetic: their swaps are near 1,000
USD, where the measured slippage peaks). Only what sections 9.2-9.3 and 12 need: the offered bands (0.30, 0.50) × the
caps a customer can pick (1, 2, 4, 8, none) × 27 mixes × the 112 rolling windows × 1x and 2x = **60,480 runs**; the
full runs at those settings, without and with the yearly reset, both sources, 1x and 2x = **2,160 runs**; and
limit-only, 27 × 2 cost levels × (61 + 53) = **6,156 runs** (for 12.5's limit-only falls). Rules A-D of section 9.1
stay at 500, 5,000 and 50,000 USD, where the whole cap grid runs.

**One new description, "no minimum" (M0).** The same rule with m = 0, at the measured costs: Kraken rolling windows,
every mix, band and cap, 500 and 5,000 USD, 1x: 27 × 6 × 7 × 60 × 2 = **136,080 runs**. With m = 0 the rule is HMC's
rule exactly. Rules B and A are applied to it as a description, never in place of the headline. It separates what the
minimum changed (fees saved, days out of band added, a moved default) from what the costs changed.

**No other change, and why:**
- The bands the app offers (30% and 50%) and the caps customers can pick (1, 2, 4, 8, none) are all in the grid.
- The limit-only comparator already shows the fees of trading only at the limits, the widest band there is.
- New bands would change rule C's pool and make the result harder to compare with HMC.

## 6. Windows

HMC 6, unchanged: Kraken windows k = 0-59, Binance k = 8-59, and the full runs, pinned from the calendar.

## 7. Comparators and checks against known answers

HMC 7's comparators (no cap, limit-only), unchanged. HMC's band parity checks against `portfolio.rebalance` no longer
apply (the minimum changes the orders). In their place:
- **M0 identity:** each M0 run at 5,000 USD equals `holdmix.hold_mix` with the same parameters, bit for bit: 27 × 6 ×
  7 × 60 = **68,040 checks**.
- **Limit-only parity:** limit-only sends only the first buy (swaps of at least 25 USD on the grid) and limit fixes
  (always sent), so the minimum never acts. Each limit-only run at 5,000 USD and 1x equals
  `portfolio.rebalance(band = 1.0, every = 1)` bit for bit, as in HMC: 27 × 114 = **3,078 checks**.
- **The cross-check with HMC run 0:** HMC's paths did not depend on costs, so M0 at 5,000 USD on Kraken's windows must
  give HMC's closeness numbers. For each configuration, M0's median, bad tail and worst of D_out, d̄ and rebalances per
  30 days must equal HMC's tracked `../hold-mix-cap/runs.csv` to its 6 significant digits (SHA-256 recorded at start).
  Otherwise stop: the bars or the engine are not HMC's.

## 8. Metrics per run

HMC 8, unchanged, at each run's own wallet size and cost level. New, per run:
- **Kept swaps:** the coins kept as they are in sent band and reset orders (a count, and their nominal USD). A coin
  with u_a = 0 is not counted (section 4.2).
- **Closes below the minimum** (section 4.2), and **partial rebalances** (at least one swap sent and one kept).
- **Held-back share:** kept swaps over kept + sent swaps of band and reset orders (counts; over a pool, pooled sums,
  never a median of ratios: section 12.3).
- **Fills under the minimum:** sent swaps whose swap at the open is under 10 USD (edge case 8).
- **Small swaps the minimum does not stop:** limit-fix legs under 10 USD, and forced swaps (kept coins sent because
  the order would otherwise fail `check_targets`, section 4.2), each apart: count, USD, customer fees and gas a year
  (section 9.4).

## 9. Decision rules

### 9.0 Unchanged

HMC 9's thresholds (EXTRA_OUT_MEDIAN 7 days, EXTRA_OUT_P90 30 days, RATE_MAX 1.0 a month, FEE_MAX 0.25% a year,
CLOSE_SHARE 0.90, VALUE_FACTOR 2), rules A, B, C, D and E, the pre-registered descriptions and A5's boom-year addendum.
FEE_MAX is now judged at the measured costs and at twice them. None of them changes.

### 9.1 Readings that change because of the minimum

Each rule reads its closeness numbers and rebalance counts at the wallet size and cost level of the decision they feed.
HMC took them from the 5,000 USD 1x runs, because they were the same everywhere (HMC 4.6). That is no longer true.
- **Rule B:** N\*(b; s, V, k) per source s, wallet size V and cost level k, from extra_out at (s, V, k).
- **Rule A:** a band is acceptable at (s, V, k) at (b, N\*(b; s, V, k)), with (i) the median rate and (ii) the median
  customer fees at (s, V, k). The primary value b\*(V) is Kraken at 1x, as in HMC.
- **Rule C:** Dist, I, F and C at (s, V, k). The headline is 5,000 USD at 1x, and the value tests at 5,000 USD use I and
  C at their own cost level.
- **Rule D:** N\*_rob(b; V) is the largest N\* over both sources and both cost levels at V, and so is N_up,rob(V) for
  the robust value test; b\*_rob(V) is acceptable at (b, N\*_rob(b; V)) on both sources and both cost levels; the
  CONFLICT flag and the default under the limit are computed per V with N\*_rob(b; V). The headline is at 5,000 USD.
  The labels follow HMC.
- **Rule E** is unchanged, and applies to run 0 only. On the NautilusTrader rerun a failed run makes what it feeds
  MISSING (12.6 (f)), and no pair is dropped.
- **Rules A-D are computed at 500, 5,000 and 50,000 USD,** where the whole cap grid runs. 15,000 USD feeds sections
  9.2-9.3 and the app's numbers only.
- **`holdmin` holds these per-(s, V, k) versions of rules B, A, C and D** (section 15.2). Fed a table where every
  setting carries its 5,000 USD 1x closeness, they give `holdmix`'s output bit for bit.

These are reported as HMC 10 reports them, for the record and for comparison with HMC run 0. **The app's defaults come
from section 9.3**, which reads the owner's decisions.

### 9.2 The cap the app recommends for a band

Customers pick a cap of 1, 2, 4 or 8 rebalances in any 30 days, or no cap. These are read from `config/risk_levels.yaml`
(`hold_mix_rebalances_per_30d_choices`). A real run refuses unless the list is exactly [1, 2, 4, 8, none] and L
(section 9.3) reads 2 and is in it.
- N\*_app(b; s, V, k) = the smallest N in (1, 2, 4, 8) that passes rule B's test, with every looser N of the four
  passing; otherwise "more than 8".
- This equals max(N\*(b), 1). It needs only the runs at the caps a customer can pick.
- "More than 8" is reported as such, never as a number.

### 9.3 The app rule: the defaults by wallet size

Inputs:
- the offered bands O = (0.30, 0.50) (owner, 2026-11-22: no band tighter than 30%; the two tested bands of 30% or
  wider, the lab's reading, as in `docs/app/features.md`);
- the limit L = `hold_mix_max_rebalances_per_30d` as read from `config/risk_levels.yaml` (2), the highest cap the app
  sets on its own;
- the owner's two brackets (2026-11-22): **up to 5,000 USD** = {500, 5,000}, and **above 5,000 USD** = {15,000,
  50,000}.

For each bracket G and each offered band b:
- **N_G(b)** = the largest N\*_app(b; s, V, k) over both sources, both cost levels and the wallet sizes in G.
- b is **eligible** if N_G(b) is a number and N_G(b) ≤ L.
- b is **acceptable at (s, V, k)** if, over the pairs at (b, N_G(b)) on (s, V, k), the median rebalances per 30 days is
  ≤ RATE_MAX and the median customer fees ≤ FEE_MAX (rule A's (i) and (ii)).
- **The default, robust:** the narrowest eligible band that is acceptable at every (s, V, k) with V in G, with every
  wider eligible band also acceptable at all of them. Its cap is N_G(b).
- **Fallback, at measured costs** (the lead's decision L1, section 14): if there is no robust default, the same test
  with acceptability judged at k = 1x only (both sources, every V in G). **N_G(b) and eligibility do not change: N_G(b)
  stays the largest over both cost levels.** The default is then labelled "MEETS THE FEE LIMIT AT MEASURED COSTS, NOT
  WITH COSTS DOUBLED". After run 0 the fallback can only be dropped, never widened.
- **Each default's margin** (`risk-officer`'s review), reported with it: its customer fees at 2x (the median at each
  (s, V) of G) and its **fee headroom**, FEE_MAX over its highest median customer fees at 1x across G's (s, V).
- **If neither:** "NO BAND MET THE CONDITIONS" for G. The app shows no default for that bracket until the owner
  decides. The lab reports the 50% band with N_G(0.50) and its fees.
- The rule is computed on run 0 (reference, for the record) and on the NautilusTrader rerun (for the app, section
  12.4). The boom-year addendum (HMC A5) recomputes it on both, for the report only, next to the headline and never in
  its place; a default that moves without the boom years is labelled "NOT ROBUST (boom)".
- On the rerun, any MISSING input makes the bracket's output MISSING. It is never filled from run 0.

**If the defaults move**, the app rule's output on NautilusTrader replaces the owner's defaults of 2026-11-22, after the
audit, `risk-officer`'s check and the owner's OK (section 12.7). The lead then updates `docs/app/features.md`. Nothing
in `config/` changes: the defaults live in the docs, and L stays 2. If rule C's evidence moves away from 2, it is
reported to the owner as information. The limit in `config/` is the owner's.

### 9.4 Is a per-trade fee cap needed? (the lead's item 3)

No per-trade percentage cap is added. Review, written now:
- With the measured costs, a swap's customer fee rate is 45 bps up to 100 USD, 69 at 1,000, 41 at 10,000 and 20 at
  50,000. So for any swap of 10 USD or more it lies between 0.20% and 0.69% at 1x (0.40-1.38% at 2x). A cap at 1% would
  never bind at 1x.
- Fees out of proportion come from gas (0.15 USD a swap: 1.5% at 10 USD, 15% at 1 USD), and gas is ours. The minimum
  removes every such swap except in limit fixes, which are always sent.
- Annual fees from trading too often are rule A's fee test and the cap, not a per-trade cap.
- **The cases the minimum misses** are a limit fix's small swap and a forced swap (section 4.2, edge case 10). Section
  8 counts both, apart, with their cost. If they are material at the default, the lab says so to the owner. Sending
  limit fixes whole stays the owner's rule, and keeping the Steady limits comes before the minimum.

## 10. What is reported

HMC 10, labelled "SCOUTING, measured costs, train years 2017-2022, reference engine, 10 USD minimum" for run 0. In
addition:
- section 9.3's defaults, each with its margin (fees at 2x, fee headroom) and its boom-year check;
- M0 next to the headline (what the minimum changed);
- the minimum's measures at the defaults;
- section 9.4's small limit-fix swaps;
- HMC run 0's headline next to this one. The difference comes from both the costs and the minimum, and M0 tells the
  two apart.

The app's numbers are reported from the rerun (section 12.3), not from run 0.

## 11. Run count and throughput

| Runs (reference, run 0) | Count |
|---|---|
| Rolling grid: 27 × 6 bands × 7 caps × 6 cost settings × (60 + 52) windows | 762,048 |
| Full runs: 27 × 6 × 7 × 2 resets × 6 cost settings × 2 sources | 27,216 |
| Limit-only: 27 × 6 cost settings × (61 + 53) | 18,468 |
| Other first-buy reading (HMC A1, description): 27 × 6 × 6 finite caps × 112 windows, 5,000 USD, 1x | 108,864 |
| No minimum (M0, description): 27 × 6 × 7 × 60 × 2 wallet sizes, 1x | 136,080 |
| 15,000 USD (section 5): 2 offered bands × 5 caps × 27 × 112 windows × 2 cost levels | 60,480 |
| 15,000 USD full runs: 2 × 5 × 27 × 2 resets × 2 cost levels × 2 sources | 2,160 |
| 15,000 USD limit-only: 27 × 2 cost levels × (61 + 53) | 6,156 |
| **Total logged runs** | **1,121,472** |
| Checks (section 7): M0 identity 68,040 + limit-only parity 3,078 | 71,118 |

**Projection.** HMC run 0 took 3,379 s of wall time on 2 workers for its 929,934 runs and checks, about 7.3 ms a run.
With about 15% more for the value, the minimum and the keep order: (1,121,472 + 71,118) × 7.3 ms × 1.15 ≈ 10,000 s,
**about 170 CPU-minutes**, about 45-50 minutes of wall time on 4 workers.

**Rule before the run (A1):** `run.py --time` times the built engine and rule on synthetic bars and records the
projection in a dated row of section 14. Above **300 CPU-minutes**, the run does not start and the grid is amended
first. (HMC's guard was 240 for a projection of 83. This run is 28% larger, and HMC's actual time came in about 19% over
its projection.)

The NautilusTrader rerun's count and projection are in section 12.1.

## 12. Amendment N1: the NautilusTrader rerun (pre-registered now, before run 0)

It is written now, before any run of this study. Its list of runs depends only on the settings the app offers, not on
any result.

### 12.1 The runs

- **Every run behind a number the app shows or a default it suggests.** The offered bands (0.30, 0.50) × the caps a
  customer can pick (1, 2, 4, 8, none) × the 27 mixes × every rolling window of both sources (60 + 52) × 500, 5,000,
  15,000 and 50,000 USD × 1x and 2x: 2 × 5 × 27 × 112 × 4 × 2 = **241,920 runs**.
- **The full runs** at the same bands and caps, both sources, the four wallet sizes, 1x and 2x (the label reads both,
  12.5), without and with the yearly reset: 2 × 5 × 27 × 2 × 4 × 2 × 2 = **8,640 runs**.
- **Total: 250,560 NautilusTrader runs**, each paired with a **fresh reference run** of the same run. Each has its row in
  run 0 (sections 5 and 11).
- The data and costs are run 0's, with the same snapshot, panels and minimum, and HMC 3's guards.

**Projection.** buy-the-dip-steady's rerun took about 0.08 s a pair on 730-row windows. At about 0.065-0.07 s for a
365-row pair (`backtest-auditor`'s review) and 0.2 s for a 2,190-row pair: 241,920 × 0.07 + 8,640 × 0.2 ≈ 18,700 s,
**about 290-310 CPU-minutes**, about 75-80 minutes of wall time on 4 workers. `nautilus_rerun.py --time` measures it
first on synthetic bars, both engines together. **Above 480 CPU-minutes the rerun does not start, and the lead asks the
owner** (L3, section 14).

### 12.2 The match rule (fixed now)

For each pair, the reference side is a fresh run on the rerun's commit. **It must first reproduce run 0's logged
`path_hash`, F and customer fees bit for bit**, read from the reported run's `runs.parquet` (run 0's, or its amendment
run's) at full precision (its SHA-256 goes in the rerun's start record), or the rerun stops. The NautilusTrader run
then matches when:
- **these are equal:** the order closes, reasons, in-wait flags, closes held by the wait, closes below the minimum,
  each order's kept and forced coins, and the kept-swap counts (so the held-back share);
- **these are within 1e-6:** each sent swap's USD at the fill and the smallest swap (each of the wallet's value at its
  order's close); F, the worst day, the 7-day fall, and the largest swap's and the largest day's turnover's shares of
  the wallet; customer fees and gas a year (in percentage points); and d̄;
- **these are equal:** D_out, the in-band share, the longest spell out of band, the rebalance counts and the most
  trades in any 30 days;
- **each row's return** is within 1e-9 plus `unit_step_bound` (documented difference (3) below), so the reshuffled
  fall (12.3 item 8) is NautilusTrader's own; the largest difference is logged per pair.

**Re-cuts are not swaps.** On NautilusTrader a kept coin's fee share moves it by a zero-commission re-cut (section
15.1). Re-cut fills are left out of the legs, gas, trade sizes and the smallest swap, and each is compared with the
reference's pro-rata share to `TOL` plus `unit_step_bound`.

**Gaps, triaged by the script.** This departs from buy-the-dip-steady's N1, where a gap could stand on the lead's
triage (in the event none had to). Here a gap stands only if the script finds all three:
- (a) the pair matches on every close before the first close where the two engines decide differently;
- (b) at that close, the reference step, handed NautilusTrader's recorded `seen_weights` (12 decimals) and
  `seen_value`, decides as NautilusTrader did;
- (c) the input that decided lies within its derived bound of its line: for the minimum, |u_a − m| ≤ V_t × 5e-13 +
  |T_a − w_a| × |ΔV_t|, with ΔV_t the difference of the two engines' values at close t; for a band edge or a limit,
  the weight within 5e-13 plus the two engines' weight difference at t.

The documented differences behind such gaps (`nautilus_portfolio.py`, `nautilus_dollars.py`, TESTING.md #83, #87,
#104 and #105): (1) the rule sees weights and V to 12 decimals; (2) a leg of at most `MIN_LEG` is not sent; (3) units
are rounded to 1e-12 (`unit_step_bound`). After the first differing decision the pair is not compared further. The
report gives the number of standing gaps and the settings, wallet sizes and windows they touch, and NAUTILUS.md lists
each one. The lead's triage cannot add a standing gap.

**Bugs.** A bug in a file of run 0's config hash (section 13: `holdmin.py`, the reference keep engine, `run.py` and the
rest) needs an amendment run of run 0 first (stop rule 7, within its 2, with its dated row), and the rerun then pairs
against that reported run. A bug in a NautilusTrader file (the NautilusTrader keep module, `nautilus_portfolio.py`,
`nautilus_dollars.py`, `lab/costs/fees.py`: not in run 0's config hash, pinned by hash in the rerun's start record) goes
to `lab-engineer` with a regression test and a dated amendment, and the rerun runs again whole. A bug in the rerun
script is fixed with a regression test and a dated amendment, and the rerun runs again whole. **The match rule is met**
when every pair is inside it or stands as a gap passing (a)-(c). If a gap fails (a)-(c) after the allowed reruns
(section 12.6 (f)), the app shows nothing from this study and the lead asks the owner.

**How a NautilusTrader run's money numbers are measured** (TESTING.md #107, buy-the-dip-steady's "N1 rerun 1",
pinned now). Section 8's money measures are taken on a copy whose fill log and cost column are both the cost model's,
so `holdmix.money_metrics`' identities hold by construction. The fees and gas a year are then NautilusTrader's own
bookings. Every fee it booked must be within 1e-9 USD of the cost model, or the rerun stops. F, the counts and the
closeness numbers come from NautilusTrader's own returns and weights. Checks that compare weights or V with a line (a
band, a limit, the minimum, `check_targets`) read `seen_weights` and `seen_value`, as the rule saw them.

### 12.3 What the app may show (computed from the NautilusTrader runs only)

Every number is computed on the NautilusTrader runs of 12.1, never on run 0, with the pool and statistic pinned here
(`backtest-auditor`'s review). "Median" is `numpy.median` (an even count averages the two middle values). A maximum's
run is the first in the pool's order: Kraken before Binance, wallet size rising, 1x before 2x, window k rising, full
runs last, no reset before the yearly one. Counts and shares of counts are pooled sums over the pool, never medians of
ratios.

1. **The defaults:** section 9.3 for each bracket (band, cap, label and margin), with N_G(b) for each offered band (the
   cap the app recommends when a customer picks that band). Pool: the rolling windows of both sources at both cost
   levels and every wallet size of the bracket. A value of N_G(b) above L is shown with its number and "above the 2 the
   app sets on its own"; "more than 8" is shown as such.
2. **For each offered band and cap, and each wallet size:** rebalances a month, customer fees a year (gas apart, as
   ours), distance from target and days out of band a year: medians over Kraken's 1x windows (27 mixes × 60 = 1,620
   runs), with Binance's (27 × 52 = 1,404) and Kraken's 2x medians next to them. The held-back share: the pooled kept
   swaps over the pooled kept + sent swaps of the same Kraken 1x runs.
3. **For each mix, offered band and cap: the worst real fall.** The largest F over that setting's runs at both cost
   levels: Kraken's and Binance's 12-month windows and full runs (without and with the yearly reset) at the four wallet
   sizes, 928 runs; the 1x-only value next to it. It is reported with the run that gave it.
4. **The worst single day** for each mix and offered setting: the lowest daily return over that setting's full runs
   (both sources, both resets, the four wallet sizes, both cost levels: 32 runs), next to the loss-limit setting.
5. **For each crypto share, at each default:** the most trades back to the mix in any 30 days, limit fixes included
   (for "a Steady limit hit can add trades"): the largest over the default's runs (its band and cap, the bracket's
   wallet sizes, both sources, both cost levels, windows and full runs) and over the mixes of that share.
6. **Trade sizes** for each offered setting and crypto share, for the per-trade and per-day caps of the auto-trading
   permission: the largest swap and the largest day's turnover as a share of the wallet (the largest over the
   setting's runs at every wallet size, both sources, both cost levels, windows and full runs); and, per wallet size,
   the smallest band, reset or first-buy swap in USD at the fill, with the smallest limit-fix and forced swaps apart.
   Re-cuts are not swaps (12.2).
7. **Gas per customer a year** for each offered band and cap and each wallet size (our cost): the median USD a year
   over Kraken's 1x windows, with the 2x median next to it.
8. **The reshuffled fall** (a description, as for the dip tool). For each mix and offered setting, on the Kraken 1x
   5,000 USD windows' own daily returns (`block_bootstrap_drawdowns`, mean_block 20, n_sims 1,000, seed 0; the fall is
   −`numpy.percentile(dd, 5)`), the median and the largest over the 60 windows. It resamples a run's own returns and
   is not a re-run. It decides nothing. It is shown only if `risk-officer` and the owner choose to, as the owner did
   for the dip tool.

Every number is labelled "hypothetical: simulated on 2017-2022 prices, in-sample, NautilusTrader, measured costs".

### 12.4 The defaults on NautilusTrader

Section 9.3 is computed on the rerun's runs, and that value is the app's. It must equal run 0's section 9.3 output. If
the two differ, the lead triages the difference before anything is shown. With every pair matched, a difference can
come only from a gap standing as a documented difference, or from a median within the tolerance of a threshold. Both
values and the cause are reported. Any MISSING input makes the output MISSING (9.3); it is never filled from run 0.

### 12.5 The risk label of a mix (the lab's reading of an open question)

Fixed by the lead before any code or run (L2, section 14), on `risk-officer`'s review.
- **The label number** of a mix is its worst real fall at every setting the app offers: the largest of 12.3 item 3
  over the offered bands and caps, so over their 12-month windows and full runs (the yearly reset counts), both
  sources, the four wallet sizes, at 1x and 2x (9,280 runs a mix).
- **The line** is Steady's `max_drawdown_budget_pct`, read through `portfolio.risk_limits("steady")` (0.35 today), with
  `config/risk_levels.yaml`'s SHA-256 in both start records. The mix is labelled Steady if its number is at most the
  line (exactly the line fits), and "Balanced or Bold" otherwise; where Balanced ends and Bold begins stays open. A
  budget read as TBD makes every label MISSING (a real run refuses it: 12.6 (d), section 13).
- **MISSING is never shown as Steady.** A mix with a failed run in its pool is MISSING, and the app does not offer it
  under Steady until a rerun labels it.
- **The label covers only what was tested.** The app offers only the tested mixes (27), bands (0.30, 0.50), caps (1,
  2, 4, 8, none) and resets (none, yearly), and the label is for wallets of 500 USD or more.
- **Next to each label number,** the report gives the mix's limit-only worst fall: run 0's limit-only runs, the same
  sources, windows, wallet sizes and cost levels (reference engine, a description, not shown in the app).
- **Customer wording:** "worst drop in 2017-2022 (any 12 months or the whole period)".
- The measure was fixed knowing HMC run 0's falls (section 2). A later change can only move mixes out of Steady, and
  is recorded as made after the results, with the labels under both measures shown. The 12-month and full-run falls,
  the 1x-only falls and the reshuffled falls are all reported, so another measure needs no rerun.

### 12.6 Stop rules for the rerun

(a) It runs only from a clean tree, on a commit where the full tier (100% branch coverage), the deep profile and ruff
    pass, with section 15.1's keep order merged on both engines, with its parity tests and its real-data parity check.
(b) Train bars only. The loader is asked for nothing after 2023-01-01, and a close after it stops the rerun. The
    snapshot, bars hash, panel hashes and row counts must be run 0's.
(c) Every `lab/` and `config/` file in run 0's start record must be byte-identical to its SHA-256 there, or the rerun
    refuses (a change needs its own dated amendment first). `uv.lock` and `pyproject.toml` are recorded, not pinned.
    New files (the rerun script and its tests) and the NautilusTrader files (12.2, "Bugs") are pinned by hash in the
    rerun's start record. `risk-officer` makes no edit to `config/risk_levels.yaml` from run 0's start until the
    rerun's start (agreed in its review); a needed edit waits, or gets a dated amendment first.
(d) The start record (commit, clean tree, config hash, snapshot, the SHA-256 of run 0's `start.json` and
    `runs.parquet`, and Steady's limits, budget, L and cap choices as read with `config/risk_levels.yaml`'s SHA-256)
    and a line in `nautilus/RUNLOG.jsonl` are written before any bar is read. A real rerun refuses unless min cash
    reads 0.20, the coin cap 0.60, the budget 0.35, L 2 and the choices [1, 2, 4, 8, none].
(e) The projection guard of section 12.1 (480 CPU-minutes, L3).
(f) Every run is logged, one row per run; a failed one keeps its error and traceback. A failed run makes the numbers it
    feeds MISSING (its setting's medians, and its mix's falls and label). A crashed rerun is run again whole under a
    dated amendment, never resumed. There is one real rerun, plus at most 2 more for a crash, a consistency stop or a
    bug.
(g) Run 0's records are read only.
(h) No validate or test bar, and no network.

### 12.7 Outputs and audit

- The script `research/hold-mix-fees/nautilus_rerun.py` and its tests (section 15.4).
- The full table goes to `results/hold-mix-fees/nautilus/rerun<k>/` (not tracked).
- Tracked, in `research/hold-mix-fees/nautilus/`: NAUTILUS.md (written by the lead: the match, every triaged gap,
  12.3's numbers, 12.4 and 12.5), `runs.csv.gz` (one row per pair: its keys, the NautilusTrader run's measures, run 0's
  values, the fresh reference check and the match result), `start.json` and `RUNLOG.jsonl`.
- `backtest-auditor` audits run 0 and the rerun together in one AUDIT.md (the lead may split it). Then `risk-officer`
  checks the labels and drafts the customer wording, and the owner gives the OK before any number reaches the app.
- `runs.csv.gz` (250,560 rows) is tracked whole if under 45 MB; above that, the tracked copy holds the 1x rows and
  records the full table's rows, bytes and SHA-256 (buy-the-dip-steady's rule).

**App controls, written now for the lead's update of the docs** (`risk-officer`'s review):
- The router sends no band, reset or first-buy swap under 10 USD, except a forced one that keeps a Steady limit (edge
  case 10). A Steady limit fix is always sent whole, also inside the wait.
- The app offers only the tested mixes, bands, caps and resets, and the label is for wallets of 500 USD or more (12.5).
- A MISSING label is never shown as Steady.
- When costs are measured again before launch, each default's 1x runs (its bracket's pool, 9.3) are rerun on
  NautilusTrader with the new costs. A default whose median customer fees then fail FEE_MAX at 1x is withdrawn to
  "NO BAND MET THE CONDITIONS" until the owner decides.

## 13. Logging, outputs and the config hash

HMC 12, with this study's names:
- `results/hold-mix-fees/run<k>/`: `runs.parquet` (1,121,472 rows), `limit_only_bands.parquet`, `checks.parquet` (the
  71,118 checks), `failures.parquet`, `blocks/`, `summary.json`, `decision.json`.
- Tracked, in `research/hold-mix-fees/`: `RUNLOG.jsonl`; `runs.csv.gz` (gzip level 9, mtime 0), with one row per
  configuration, source, wallet size and cost level (closeness now differs by wallet size and cost), HMC's columns
  plus section 8's, and **53,460 rows** (rolling grid 13,608, full runs 27,216, limit-only 3,888, other first-buy
  reading 1,944, M0 2,268, and 15,000 USD 4,536: rolling 1,080, full runs 2,160, limit-only 1,296), checked by
  `run.py`; `falls.csv`; `decision.json`; and RESULTS.md (written by the lead).
- **The start record, before any bar is read:** HMC's fields, plus the minimum, the cap choices and L as read,
  Steady's limits and budget as read with `config/risk_levels.yaml`'s SHA-256, the SHA-256 of
  `../hold-mix-cap/runs.csv`, and `holdmin.READINGS_PINNED`. A real run refuses unless min cash reads 0.20, the coin
  cap 0.60, the budget 0.35, L 2 and the choices [1, 2, 4, 8, none] (stop rule 11); a dry run records them, and with
  the budget TBD its labels are MISSING.
- **The config hash** covers this PLAN.md and `run.py`; `lab/runner/holdmin.py` and the keep engine (section 15.1);
  `holdmix.py`, `dollars.py`, `portfolio.py`, `reference.py`, `interface.py` and `steady.py`; `lab/data/panel.py`,
  `catalog.py` and `external.py`; `lab/config.py`; every `.py` in `lab/validation/`; `config/costs.yaml`,
  `splits.yaml` and `risk_levels.yaml`; `pyproject.toml`; `uv.lock`; and the pinned values (the grid, windows,
  thresholds, h, m and the readings). The NautilusTrader files (the NautilusTrader keep module, `nautilus_portfolio.py`,
  `nautilus_dollars.py`, `lab/costs/fees.py`) are not in it and not in run 0's start record: run 0 does not use them,
  and the rerun pins them by hash (12.6 (c)).
- **Synthetic dry runs** are as HMC 12. They never write into `results/hold-mix-fees/` or the repo.
- **MLflow: none.** There is no Optuna study. The Parquet tables and tracked files are the record, a declared deviation
  as in HMC.

## 14. Stop rules, order of work and amendments

**Stop rules.** HMC 13's rules 1-10 apply, with these changes:
- **1.** The tiers are run at `-n 4`.
- **5.** The data pins are section 3's.
- **7.** At most 2 amendment runs, for a bug, a crash or a consistency stop. Each needs its dated row below, committed
  before the run.
- **8.** The consistency stops are now:
  - section 4.5's path check where the minimum never acted;
  - the M0 identity, and M0's equal paths at 500 and 5,000 USD;
  - the limit-only parity checks;
  - the cross-check with HMC's `runs.csv`;
  - the reasons aligned with the orders, a non-limit order less than W days after the previous counted order, an
    order inside the wait that is not a limit order, and more non-limit orders in some 30 days than ceil(30 / W);
  - **the minimum check, on every run.** From `seen_value` and `seen_weights` at each close: every sent band or reset
    swap has u_a ≥ m; every kept coin has T_a > 0 and 0 < u_a < m; no coin with u_a = 0 is counted; every band order
    has an out-of-band coin with u_a ≥ m; every close below the minimum is one; every limit order is sent whole; no
    band or reset order's nominal targets fail `check_targets`; and every forced coin is one whose keeping would fail
    it;
  - the fees and gas against the cost column;
  - an independent book of coin units and USDC, with kept coins, on every 9th run (each block's first run among them);
  - a slice's row count wrong, or a close after 2023-01-01.
- **9.** The throughput guard is 300 CPU-minutes for run 0 (480 for the rerun, L3).
- **11 (new).** A real run refuses unless Steady's limits, budget, L and cap choices read as section 13 says.

**Order of work.**
1. The lead commits this plan (`5d41ddf`). One review follows (`backtest-auditor` on method and counts;
   `risk-officer` on sections 9.3, 12.3 and 12.5). Its changes come in as dated rows below, before any code (done:
   R1, L1-L3).
2. `lab-engineer` builds the keep order on both engines (section 15.1), with its tests and its real-data parity check.
3. `quant-researcher` builds the rule, `run.py`, `nautilus_rerun.py` and their tests (sections 15.2-15.4). One code
   review and its fix check follow.
4. The full tier, the deep profile and ruff run on the build's commit.
5. A1 (`run.py --time`) and A1-N1 (`nautilus_rerun.py --time`), on synthetic bars, recorded as dated rows.
6. Run 0, then the rerun, on the same commit if nothing changed in between. The lead writes RESULTS.md and
   nautilus/NAUTILUS.md, then comes the audit (12.7), `risk-officer` and the owner's OK, and the lead updates
   `docs/app/features.md`.

**Amendments.** Dated, written in this list and committed before the run they affect.
- **N1 (2026-12-13, with this plan, before any code or run):** the NautilusTrader rerun of section 12.
- **R1 (2026-12-13, before any code or run):** the reviews of `backtest-auditor` and `risk-officer` on `5d41ddf`,
  applied in place: 15,000 USD wallets and the bracket {15,000, 50,000} (sections 1, 5, 9.3, 11, 12.1, 13, 16); sent,
  kept and neither coins, and `check_targets` before the minimum (4.1-4.3, 8, 9.4, stop rule 8); `seen_value` and
  `seen_weights` (4.2, 12.2, 15.1); rules B-D per (s, V, k) in `holdmin`, N_up,rob, rule E on run 0 only, the boom
  label and MISSING on the rerun (9.1, 9.3, 12.4); each default's margin (9.3, 10); the match rule's added measures,
  re-cuts, the triage by the script and the bug path (12.2); every app number's pool and statistic (12.3); the label
  read from `config/` at both cost levels, with the 2x full runs (12.1, 12.5); the refusals on Steady's limits,
  budget and L (12.6, 13, stop rule 11); the app controls (12.7); edge cases 10-13; section 1's slips; the tests of
  section 15.
- **L1 (2026-12-13, lead's decision before any code or run; cannot change after any run 0 number except to become
  stricter):** section 9.3's fallback stands as written. N_G(b) stays the largest over both cost levels; only
  acceptability drops the 2x test. After run 0 it can only be dropped. The lead reports that the owner was told in
  plain words that small wallets would likely move to 50% with a cap of 1, and said "yes go ahead".
- **L2 (2026-12-13, lead's decision before any code or run; cannot change after any run 0 number except to become
  stricter):** the label measure of 12.5: the worst real fall at every setting the app offers (the yearly reset
  counts), at 1x and 2x, over 12-month windows and full runs, read against `max_drawdown_budget_pct` from `config/`.
  It was chosen knowing HMC run 0's falls (section 2). A later change can only move mixes out of Steady, and is
  recorded as made after the results, with the labels under both measures shown.
- **L3 (2026-12-13, lead's decision before any code or run; cannot change after any run 0 number except to become
  stricter):** the rerun's projection guard is 480 CPU-minutes (local compute, no money; about 2 hours on 4 workers),
  pinned before run 0. Above 480 the rerun does not start, and the lead asks the owner.
- **B1 (2026-12-14, lead's decision after the build of sections 15.2 and 15.3 and before any run on real data except
  15.1's and 15.2's parity checks):** the readings the build pinned where this plan leaves room are adopted as written
  in `lab/runner/holdmin.py`'s `READINGS_PINNED` and `research/hold-mix-fees/run.py`'s `INTERPRETATIONS`, each with
  its reason (TESTING.md #109, #110). In short: a band or reset swap of exactly 10 USD is sent, its size read from the
  `seen_value` and `seen_weights` the engine hands the step; an order with no kept coin is the plain target vector; at
  the first buy a kept coin stays in USDC, and no order is sent if every coin would be kept; when keeping a coin
  would fail `check_targets`, both coins are sent (forced); closes below the minimum are listed apart from held
  closes; rules B-D per (s, V, k) by relabelling that setting's rows, rule D per wallet size; the app rule's MISSING
  cases and labels, the fee headroom and the risk label's tie order as pinned; M0's runs logged apart and kept out of
  every decision pool; the independent book on runs 1, 10, 19, ... of each block; the cross-check with HMC's
  `runs.csv` by median, linear 90th percentile and maximum at six significant figures; an L that does not read as 1,
  2, 4 or 8 makes the app rule MISSING. No reading was chosen from real-data results: none existed besides the
  parity checks, which compare engines and decide nothing.
- **L4 (2026-12-14, lead's decision before run 0 and the rerun; it only makes the match rule stricter):** in 12.2's
  triage, step (c) for a band edge or a limit also requires that the two engines' weight difference at that close is
  itself a documented difference: within `TOL` (1e-9) plus `unit_step_bound` at that row, the bound the match rule
  already uses for each row's return. As first written, (c)'s bound for those lines included the very weight
  difference that put the input across the line, so it held whenever that difference alone did; only the minimum's
  bound could fail. A gap that fails the added test does not stand (TESTING.md #113 (e)).
- **L5 (2026-12-14, lead's decision before run 0 and the rerun; it only makes the rerun stricter):** 12.6 (c) is
  read with 12.2: the rerun also refuses unless `research/hold-mix-fees/run.py` has the SHA-256 that the reported run's
  start record holds, as it does for the `lab/` and `config/` files. The rerun uses `run.py` for the Steady settings,
  the panel checks, the runs it rebuilds and 12.4's comparison, so a change to it after run 0 needs an amendment run of
  run 0 first (stop rule 7), as 12.2 says. Found by the code review (TESTING.md #114).
- **R2 (2026-12-14, the code review of the build, before any run on real data):** `backtest-auditor` reviewed
  `holdmin.py`, `run.py` and `nautilus_rerun.py` at `837ae6f` (39 breaks); no wrong number in the code, one missing
  refusal (L5), eight test gaps and three nits, fixed at `871a3b5` (TESTING.md #114). One reading changed with it: the
  app rule's boom label calls a default that is MISSING on either side MISSING, not moved (section 9.3 labels a moved
  default only); `INTERPRETATIONS["app_rule"]` says so. The amendment-run reader's nit (earlier runs read from
  `results/` only) stays open until an amendment run is needed.
- **A1 (2026-12-14, `run.py --time` on synthetic bars, 30 repetitions, on `871a3b5` with the machine idle):** 180.3
  CPU-minutes for run 0's grid, under 300; about 45 minutes on 4 workers. (The builder's 279.8 on 2026-12-13 was
  measured while test runs shared the machine.)
- **A1-N1 (2026-12-14, `nautilus_rerun.py --time` on synthetic bars, same commit, machine idle):** 158.1 CPU-minutes
  for the 250,560 pairs, under 480 (L3); about 40 minutes on 4 workers. (The builder's 232.2 was measured on a busy
  machine.)

## 15. Code to build, and its tests (TESTING.md section 7, hard rule 11)

Each file ships with its tests, and with the builder's hand breaks (each one failing a test) recorded in TESTING.md's bug
log, from row #108. No file that a finished study hashes is edited: `portfolio.py`, `dollars.py`, `holdmix.py`,
`dipsteady.py`, `nautilus_portfolio.py`, `nautilus_dollars.py`, `reference.py` and the others (a real bug excepted,
with its regression test and bug row).

Every test file uses TESTING.md section 7's patterns, including **real prices are discrete** (prices with the few
decimals real quotes have, so that a nominal swap lands exactly on 10 USD and a weight exactly on a band edge or a
limit) and **stand-ins for recorded state** (copies of `../hold-mix-cap/runs.csv` and `config/risk_levels.yaml` in
`tmp_path`, every value set by key, no test depending on what the repo holds today).

### 15.1 The keep order on both engines (`lab-engineer`; for example `lab/runner/keep.py` and `nautilus_keep.py`)

**Contract.**
- `simulate(bars, costs, decide)`, with `decide(t, w, value)` as `dollars.simulate`'s. An order is None, a target
  vector, or a target vector with some coins marked **keep**.
- A kept coin's target at the fill is its weight drifted to the open (the engine's own expression), so its leg is
  exactly 0: no swap and no gas. Its share of the fill's costs follows `portfolio._simulate`'s pro-rata rule.
- On NautilusTrader, a kept coin gets no market order. Its fee share moves it as a zero-commission re-cut
  (`fees.RECUT_TAG`), of whatever size; today's re-cut covers only legs of at most `MIN_LEG`.
- The decision step is handed the engine's weights and value (both to 12 decimals on NautilusTrader), and the engine
  records them at every close (attrs `seen_weights` and `seen_value`). Both expressions are pinned in the docstring
  and by a test (section 4.2).
- A re-cut fill is flagged in the fill log. It is not a swap, and the measures leave it out of legs, gas, trade sizes
  and the smallest swap (12.2).

**Tests.**
- With no kept coin: `dollars.simulate` (so `portfolio._simulate`) bit for bit, and `nautilus_dollars.simulate`'s run.
- A kept coin by hand: no fill-log row, and its units move only by its fee share.
- Accounting against an independent book of coin units and USDC (hypothesis, at zero, 1x and 2x costs and a heavy
  model).
- Tamper-the-future: the open of bar cut kept (#96) and moved too (#105).
- `seen_value` and `seen_weights` by hand on both engines; a re-cut fill flagged and never counted as a leg.
- Parity of the reference and NautilusTrader to `TOL` on drawn panels with kept coins (with `unit_step_bound`), and
  the documented differences by hand.
- A real-data parity script: Kraken and Binance daily (the catalog has no hourly bars), train window only, 1x and 2x,
  the offered settings of 12.1 on a sample of windows. Every disagreement it finds becomes a hand-built regression
  test.

### 15.2 The rule: `lab/runner/holdmin.py` (`quant-researcher`)

**Contents.**
- `MIN_SWAP_USD`.
- The decision step as one plain-Python object that both engines call. This is the owner's option B: the app's
  per-customer check runs the same function.
- `hold_mix_min(params, bars, costs, min_swap_usd=MIN_SWAP_USD)`, on HMC's `hold_mix` parameters.
- Section 8's new measures, the minimum check, sections 9.2-9.3 and 12.5 as pure functions on run tables, and
  `READINGS_PINNED`.
- Per-(s, V, k) versions of HMC's rules B, A, C and D (section 9.1); rule E and the boom-year helpers come from
  `holdmix` unchanged.

**Tests.**
- `MIN_SWAP_USD == dipsteady.MIN_SWAP_USD`.
- **The 10 USD line** on hand-built panels with exact binary numbers (V = 640, T = 0.25, |w − T| = 0.015625 gives u =
  10.0 exactly): 10.0 sent and one ulp less kept.
- Every edge case of section 4.3 by hand: a band break under the minimum (no order, no clock, recorded), a partial
  rebalance (counted, the wait restarted, the kept coin out of band), a reset under the minimum, a limit fix with a 0.50
  USD swap sent, a first-buy swap under 10 USD on a small wallet, and the minimum judged before the wait.
- Edge cases 10-13: the 250 USD example by hand (BTC's 30 USD swap sent, ETH's 7.5 USD swap forced, cash 22% and not
  19%) and a case where keeping passes `check_targets` (ETH kept); a band break under the minimum with a reset due (a
  reset); no first buy (no order ever); an f = 1 mix whose ETH is never sent, kept or counted.
- The minimum check reads `seen_value` and `seen_weights`; fed values recomputed afterwards, it fails a hand case at
  12 decimals.
- The path hash moves with a kept coin, a forced coin or a close below the minimum.
- **Identity:** with m = 0, `holdmix.hold_mix` bit for bit (hypothesis, every attribute), so HMC's identities carry
  over.
- **The per-(s, V, k) rules B, A, C and D equal `holdmix`'s output bit for bit** on a table where every setting
  carries the 5,000 USD 1x closeness.
- The paths are equal across costs and wallet sizes wherever the minimum never acts (hypothesis), and they differ, by
  hand, where it does.
- **Tamper-the-future** (hypothesis; cuts at band orders, kept coins, closes below the minimum and limit fixes, and the
  close after each): every decision and row before the cut is unchanged, and V_t reads nothing after close t.
- **Touch the present:** close t's price moves V_t and the decision at t.
- **Decision parity on NautilusTrader at every close** (orders, reasons and kept coins) on drawn and busy panels.
- The minimum check and every consistency check fire on a broken result.
- The new measures by hand.
- Sections 9.2 and 9.3 on hand-made tables at every boundary: max(N\*, 1); eligibility at exactly L; acceptability at
  exactly RATE_MAX and FEE_MAX; the fallback; NO BAND; the brackets; the wider-band condition.
- The label: exactly the budget as read fits and one ulp more does not; a budget of TBD gives MISSING; a MISSING mix
  is never Steady. Each default's margin (fees at 2x, fee headroom) by hand.

### 15.3 `research/hold-mix-fees/run.py` (`quant-researcher`)

HMC's `run.py`, adapted: the new pins, the minimum, the per-(s, V, k) readings, M0, the new checks, section 9.3 and the
outputs of section 13. Tests: `test_holdmix_run.py`'s list, adapted, plus:
- the snapshot and bars pins;
- the cap-choice and L guards, and the refusals of section 13 on Steady's limits and budget (stand-in configs), with a
  dry run whose budget is TBD giving MISSING labels;
- the 15,000 USD runs, the run counts of section 11 and the 53,460 `runs.csv.gz` rows;
- the HMC cross-check stopping on a changed number;
- the minimum check spied on every run;
- the book on every 9th run, the spied keys compared with the plan's;
- every reported number, sections 9.1-9.3 and M0 included, recomputed from `runs.parquet` by independent code in the
  test.

### 15.4 `research/hold-mix-fees/nautilus_rerun.py` (`quant-researcher`)

buy-the-dip-steady's `nautilus_rerun.py`, adapted. Tests:
- the list of 12.1 written out from its words, with the counts by hand (250,560);
- the triage by the script, (a)-(c), on hand-built pairs at each boundary, and a gap failing it;
- re-cuts left out of every swap measure and compared with the reference's pro-rata share;
- section 9.3 with a MISSING input giving MISSING, never filled from run 0;
- every app number's pool, statistic and tie order of 12.3, by hand on small tables;
- the 480 CPU-minute guard at its boundary, and the refusals of 12.6 (d) on stand-in configs;
- dry reruns with every pair in order and the fresh reference runs equal to run 0's records bit for bit;
- the match rule at each boundary, and each documented difference;
- the measures reading of 12.2 (#107);
- tamper-the-future on the NautilusTrader strategy;
- every number of 12.3-12.5 recomputed from `runs.csv.gz` by an independent statement in the test;
- the stops and refusals of 12.6, and `--time`.

## 16. Known weaknesses, and what is not modelled

HMC 15 holds (in-sample years, exchange candles for Base prices, overlapping windows, the per-coin limit reading),
plus:
- **The costs rest on one evening of quotes** (QA finding Q4). The routing is still open, and the costs are to be
  measured again before launch. The 2x runs are the stress.
- **The minimum is judged on the nominal swap at the close.** The app's router may judge it at execution, a few
  seconds later; the difference is the gap between the close and the next open.
- **A kept coin shares the fill's fees pro rata in the engines.** In a live wallet its units do not move, and the
  difference is at most the fill's cost share, inside h.
- **The 10 USD is fixed.** It is to be checked again whenever gas is measured again (owner, 2026-12-09).
- **Wallets between 5,000 and 50,000 USD are simulated at 15,000 USD only,** the costliest point by section 1's
  arithmetic (swaps near 1,000 USD, where the measured slippage peaks). Other sizes in the bracket are not simulated:
  their swaps lie between those of the sizes simulated around them, and the bracket's default must pass at both 15,000
  and 50,000 USD. Wallets under 500 USD are not simulated, and the label is for wallets of 500 USD or more.
- **The label covers only the tested settings** (12.5); nothing untested is offered.
- **The label measure (12.5)** was fixed by the lead knowing HMC run 0's falls (L2).

## 17. Choices this plan made, and the cost

**Choices** (the lab's defaults; the owner may reverse any of them, and none needs an answer before the build):
1. **A new study folder**, not amendments to HMC (see "Where this lives").
2. **The minimum is per swap,** that is, per coin against USDC. A small swap is kept and the rest of the trade is sent,
   as for the dip tool. Not chosen: skipping the whole trade, or sending small swaps along with the trade. Either would
   differ from a router that never sends a swap under 10 USD for any tool. In the router's words (`risk-officer`'s
   review): it sends no band, reset or first-buy swap under 10 USD, except a forced one that keeps a Steady limit (edge
   case 10), and a Steady limit fix is always sent whole, also inside the wait (12.7).
3. **A band trade needs the coin that left its band to have a swap of at least 10 USD**, so the tool never trades the
   other coin alone (edge case 2).
4. **A partial rebalance counts and restarts the wait.** A trigger with nothing big enough moves no clock.
5. **Limit fixes are sent whole** (the owner's words), and their small swaps are reported (9.4).
6. **No per-trade percentage cap** (9.4).
7. **Each rule reads its numbers at its own wallet size and cost level** (9.1).
8. **The app rule (9.3)** uses the offered bands, L from `config/`, the owner's 5,000 USD line, and **a fallback to
   measured costs when doubled costs leave no band** (fixed by the lead, L1; N_G over both cost levels).
9. **The label number** is the worst real fall with any offered settings, at 1x and 2x, against the budget as read
   (12.5; fixed by the lead, L2).
10. **The NautilusTrader list** is every offered setting at every wallet size, both cost levels and both sources (so
    the defaults are decided on NautilusTrader too), windows and full runs.
11. **Grid unchanged**, plus the M0 description.
12. **One audit** for run 0 and the rerun together.
13. **15,000 USD wallets** for the bracket above 5,000 USD (R1).
14. **The Steady limits come before the minimum** (`check_targets`, edge case 10; R1).
15. **Gaps stand only by the script's triage** (12.2; R1).

**Owner decisions needed before the build: none.** Two may arise later: section 9.3's "NO BAND MET THE CONDITIONS" for
a bracket (whether to offer the tool there at all), and a rerun projected above 480 CPU-minutes (L3).

**Cost (rough).**
- **Compute,** on this machine (no money): run 0 about 170 CPU-minutes (about 45-50 minutes on 4 workers); the rerun
  about 290-310 CPU-minutes (about 75-80 minutes), guarded at 480 (L3); each full tier about 55 minutes, run 2-3
  times; the real-data parity check and the timings, minutes.
- **Tokens, about 3.1 million in all (likely 2.7-3.6 million), most of it re-read from cache** (roughly 0.35 million
  written). It was 2.7 million before the reviews; of the 3.1, about 0.55 million is this plan and its reviews (spent),
  and about 2.55 million the build, both runs, the audit and the docs:

| Step | Tokens |
|---|---|
| This plan | 0.2 million |
| Its two reviews, and applying them | 0.35 million |
| The keep order on both engines, with `seen_value`, re-cut flags, tests and the real-data check | 0.65 million |
| The rule, `run.py`, `nautilus_rerun.py` and their tests (mostly adapted copies; per-(s, V, k) rules, the limits check, the triage) | 1.05 million |
| The code review and fix check | 0.3 million |
| The runs (one long wait each) | 0.05 million |
| RESULTS.md and NAUTILUS.md | 0.15 million |
| The audit | 0.2 million |
| `risk-officer` and the docs | 0.15 million |

This is above the lead's 2.5 million and the 2.7 million the owner approved (commit `906fd1c`), because of the engine
work for kept coins, the size of the NautilusTrader list and the reviews' additions. The list cannot be cut to 1x: the
defaults and the label read both cost levels on NautilusTrader (L1, L2).

## 18. Looks at the data

| Date | Look | Bars read |
|---|---|---|
| 2026-12-13 | This plan | none |
| 2026-12-13 | The reviews applied (R1, L1-L3) | none |

Validate-window looks: 0.
