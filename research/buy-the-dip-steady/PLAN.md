# buy-the-dip-steady: pre-registration (a dip buyer that stays at Steady's risk)

**Status: PRE-REGISTRATION, revised after two plan reviews and committed by the lead (2026-12-09); the owner's answers recorded as amendment O1 (2026-12-09). Step 2 (build, run, audit) approved. Built, reviewed twice and fix-checked; amendments B1 (readings) and A1 (timing) recorded (2026-12-09). Amendment N1 (2026-12-11) pre-registers the NautilusTrader rerun. Rerun 0 stopped on stop rule 5 with no number reported; rerun 1 complete (2026-12-12), match rule met, audited PASS ([nautilus/NAUTILUS.md](nautilus/NAUTILUS.md), [nautilus/AUDIT.md](nautilus/AUDIT.md)).** Written 2026-12-09
by `quant-researcher`, at the owner's request of 2026-12-09
([record](../../reports/director/2026-12-09-owner-answers-buy-the-dip-risk.md), question 3: "a gentler low-risk
(Steady) version that stops buying at about 20% crypto"). This is step 1 of that job: the plan only. No code, no run
and no market bar exist for this study. Step 2 (build, run, audit) waits for the owner's answers to section 12's three
questions and the owner's OK on its token estimate.

> **SCOUTING ONLY.** Every number will come from the lab's reference engine with dollar buys (`lab/runner/dollars.py`,
> the engine of buy-the-dip's amendment R3), not from NautilusTrader, the trading engine the lab uses for results that
> count (AGENTS.md hard rule 3). Kraken and Binance daily candles stand in for prices on Base, the network where the
> app trades. Nothing here can make anything ready for paper. Nothing from this study reaches the app until it is rerun
> on NautilusTrader, and section 12 fixes now what that rerun must show.

**How this plan is written.** It follows buy-the-dip's plan ([../buy-the-dip/PLAN.md](../buy-the-dip/PLAN.md), "BTD"
below) and its amendments R1, R2 and R3. Where BTD's text applies unchanged it is cited by section, not copied. What is
new here (the crypto ceiling, the 10 USD minimum, the starts, the decision rules) is written out in full.

**Words used.** BTC and ETH are bitcoin and ether. USDC is a coin worth one US dollar (USD); it is the wallet's cash.
"Crypto share" is the part of the wallet's value held in BTC and ETH. "dca" is dollar-cost averaging: buying the same
amount on a fixed monthly schedule. A "pool" is a set of runs that share prices, costs and wallet size. W is a
setting's **worst fall**: the largest drop of the wallet's value from a peak, over all two-year periods. A "Monte
Carlo" fall reshuffles a run's daily returns in blocks many times to see how deep the fall could have been in other
orderings of the same days. An "ulp" is the smallest step a computer number can take; "one ulp more" means "the next
number up". MISSING means a number could not be computed; a rule that needs a MISSING number never passes.

## In plain words

**What the tool does for a customer.** It is buy-the-dip with a ceiling. "When crypto falls Y% from its highest price
of the past year, buy crypto with X% of my cash, and another X% at each further fall of Z%, until at most M% of my cash
is used", as in buy-the-dip, plus: **"at each daily check, keep crypto at most c of my wallet"**. Buys stop 2 points
below c. If a rise takes crypto above c, the next daily check sells back to 2 points below c (the plan's recommended
reading, "trim"; the owner decides, section 12). Every buy follows the app's 10 USD minimum: each coin's swap in a buy,
adding up every piece bought at that check, must be at least 10 USD, or that swap is not sent and its money stays in
cash.

**Why.** Buy-the-dip fell about 60-70% of the wallet in its bad cases, twice what Steady allows (35%). The risk review
of 2026-12-08 found the cause is how much crypto the wallet ends up holding, not the dip rule, and pointed to "about
20% crypto" as the most a Steady wallet can hold.

**What the study asks.** Which ceilings (10%, 15%, 20% or 25% crypto) keep the wallet's worst fall within Steady's 35%
over 2017-2022, for every setting a customer can pick, on two price sources, at double costs and with a small wallet?
At the highest such ceiling, which setting is the suggested start? And how does it compare with buying the same money
monthly, and with just keeping the start wallet?

**What it will decide.** The ceilings that may carry the Steady label (or that none may), a suggested setting at the
highest of them, and labels saying which price source, cost level or wallet size the answer depends on.

**What it won't decide.** It claims no edge and has no luck tests. It does not approve anything for paper or for the
app: the owner decides what the app offers, `risk-officer` set the allowed range (section 13), and the numbers a
customer sees are rerun on NautilusTrader first. It reads no data after 2022 (no validate or test years).

## 1. Question

For a Steady wallet using a dip ladder with a crypto ceiling c:
1. At which ceilings does the wallet's **worst fall** stay within Steady's 35% budget for every setting and every start
   wallet, on Kraken prices at today's costs, at double costs and with a 500 USD wallet, and on Binance prices?
2. At the highest such ceiling, which setting (Y, Z, X, M) is the suggested start, by section 9's rules?
3. How do its falls, gains, costs and trades compare with buying the same money monthly (capped at the same ceiling),
   with buying it all on day one, and with just keeping the start wallet?
4. Would any one price source, cost level or wallet size alone pick another ceiling or setting, and does the pick hold
   without BTC's best year?

**Which fall is judged against 35%, and why.** F is a run's largest fall from a peak of the wallet's value, over its
two-year window (BTD section 8). Two summaries exist: the **bad case** Q, the fall that 1 window in 10 exceeded (the 90th
percentile over the windows), and the **worst fall** W, the largest F over all windows. This plan judges **W** and shows
Q and a Monte Carlo fall next to it (section 9, D3).
- **This is the lab's reading, not a settled rule.** The owner's rule for "hold this mix" ("Label them by risk",
  2026-11-22) shows a mix under Steady only if it did not fall more than 35% in the past. Which number decides that
  label (the past fall or the Monte Carlo 95th-percentile fall that Steady's budget uses for strategies), and over which
  years, bands and caps, is still open (`docs/app/features.md`, "The risk label of a mix"). Hold-mix-cap measured its
  falls over **12-month** windows. The owner's answer of 2026-12-09 that buy-the-dip is not a Steady tool was argued on
  the **bad case** Q.
- **The worst two-year fall is a different and stricter test.** It is at least the bad case, so a ceiling that passes on
  W passes on Q. And it is no looser than this tool's own 12-month falls: every 12-month window that starts by January
  2021 is the first year of one of this study's two-year windows (same start, same rule, same prices, so the same path
  for that year), and a two-year window's fall is at least its first year's.
- **The cost:** W over 49 overlapping windows leans on one event (the 2018 crash). That is a known weakness (section
  15), and it errs on the safe side for a low-risk label.
- **It cannot be switched after the results** (stop rule 10). If the owner later settles the label for self-directed
  tools on another measure, the Steady range is judged again on that measure and can only shrink, from its top
  (section 13, point 6).

The owner answers this before the build (section 12, question 2). The Steady budget's own Monte Carlo test (AGENTS.md
"Validation gates") is not a gate here, since this is a self-directed tool with no gates; it is reported as a
description (D3).

## 2. Prior looks (disclosure)

| # | What was seen | Date | What it informs here |
|---|---|---|---|
| P1 | **buy-the-dip run 0** (BTD, `research/buy-the-dip/RESULTS.md`): the same train years, windows, starts and settings; target-weight buys, placeholder costs. Bad-case falls about 70%, twice the Steady budget | 2026-11-24 | The windows, the settings grid, that the uncapped ladder is far past 35% |
| P2 | **buy-the-dip run 1** (`run1/RESULTS.md`, `run1/AUDIT.md`: PASS): R3's dollar buys, the measured costs, snapshot `6914f1d7a5c206c8`. Bad case 65-72% at the default; a start wallet that just kept 30% crypto fell 59-61% in its bad case (Q_hold at starts C and D), because rises carried its crypto share up to the Steady limit (78%) before the 2018 and 2022 crashes | 2026-12-08 | That a ceiling which only stops buying cannot hold the fall down (section 4, the trim choice); that the boom-year check without the two best years leaves 2 windows (section 9) |
| P3 | **risk-officer's review** (`reports/risk-officer/2026-12-08-buy-the-dip-steady-fit.md`): "the dip rule is not the cause"; the same money bought monthly fell as far; with **no ceiling**, a 10 USD minimum would have held back 0.5% of run 1's swaps and 0.009% of its dollars at 5,000 USD | 2026-12-08 | The ceiling idea; informs the minimum's design. Its effect under a ceiling is not assumed small: the caps cut many refills to a few dollars, and D3 measures the effect |
| P4 | **hold-mix-cap**'s falls of BTC/ETH/USDC mixes kept near a crypto share (`research/hold-mix-cap/RESULTS.md`, `RISK.md`): at 20% crypto, worst 12-month falls of 35% at the default band and up to 42-45% at other bands; every mix with 30% crypto or more fell past 35%; trading back to the mix while prices fell made crash falls deeper, not shallower | 2026-11-21 | The ceiling values (section 7) and the expectation that a ladder refilling toward c falls a little more than a held mix at c |
| P5 | **risk-officer's draft of the new levels** (`reports/risk-officer/2026-11-25-new-risk-levels.md`): from P4, a wallet kept near crypto share s fell roughly 1 − exp(−k·s), with k 2.1-2.7 (derived, not measured) | 2026-11-25 | The pointer below |
| P6 | The 2017-2022 daily prices themselves, through every earlier study (dip-timing, rebalance-steady, trend-steady, vol-steady, downvol-steady, protect-gains, keep-risk-steady) | 2026-11-19 on | Every choice below |

**The pointer from P4-P5,** written down now so the result can be read against it: 1 − exp(−k·c) with k 2.1-2.7
gives about 19-24% at c = 10%, 27-33% at 15%, 34-42% at 20% and 41-49% at 25%. It is a derived guess from 12-month
falls of held mixes, not a measurement of this rule.

**Honesty about these looks.** The ceiling values were chosen knowing P2-P5: they bracket the pointer's crossing of
35%. The train window is far from fresh. That is acceptable for a tool that claims no edge, and every threshold below
is fixed before any run of this study.

## 3. Data

As BTD section 3 with amendment R3's catalog, unchanged:

| Item | Pinned |
|---|---|
| Primary (the decision pool) | Kraken daily `BTC/USD.KRAKEN` and `ETH/USD.KRAKEN` through `lab.data.panel.load_panel("KRAKEN", "1d", last_close=2023-01-01 00:00 UTC)`: 2190 rows, closes 2017-01-02 .. 2023-01-01; close 2018-01-13 is missing and never filled |
| Second source | Binance daily `BTCUSDT`, `ETHUSDT`, the same `last_close`: 1963 rows from 2017-08-18 |
| Snapshot | `6914f1d7a5c206c8`, bars hash `c67450287f71e0f647eaed7f78c6a54619026023ba1ae4f9c2c471236c2f4fb9`; panel hashes (`steady.panel_hash`) Kraken `355aabe22c8a9a8173db6bd954cb7a8c43dd65b2211c04bfe21f509a4572ebc6`, Binance `2c1a42572f08935523f6edf284edf3bd44d8d8f5bc2293a36693f3aeb6c57587`. The run refuses to start unless all match |
| Windows | `protect.rolling_windows`: two-year (24-month) windows starting each month, Kraken k = 0..48 (49), Binance k = 8..48 (41), the same as BTD |
| Costs | `Costs.from_yaml(capital_usd=D)` (1x, the measured costs in `config/costs.yaml`, owner-approved 2026-11-25) and its `.stressed(2.0)` (2x). Only BTC and ETH are traded, so the small-coin multiplier never applies |
| Never read | The validate window (2023-01-01 .. 2024-06-30) and the test window. Every frame is checked: `panel.index.max() <= last_close` |

## 4. The wallet

- **The deposit:** D USD in cash at the window's first close (row 0), no later deposits or withdrawals.
  D = 5,000 USD, except in one of section 9's fit pools at D = 500 USD, where the 10 USD minimum bites hardest.
- **The ceiling c** ∈ {0.10, 0.15, 0.20, 0.25} (section 7). It is held as a **cash floor** L_c = 1 − c, written as the
  literal 0.90, 0.85, 0.80 or 0.75 (never computed as 1 − c), so every boundary test is a cash test: "crypto at most c"
  means "cash at least L_c".
- **Headroom h = 0.02** (`dipbuy.HEADROOM`, as in Steady): buys stop at cash L_c + h, that is crypto c − 2 points.
- **Four start wallets** (letters as in BTD): a starting crypto share s0 ∈ {0, c − h} × BTC's share of the crypto
  f ∈ {0.50, 0.75}. A = (0, 0.50), B = (0, 0.75), C = (c − h, 0.50), D = (c − h, 0.75). The values c − h are pinned as
  literals: 0.08, 0.13, 0.18 and 0.23.
  - These are the two ends of what the tool allows: all cash, and already at the buy stop. A start above c − h is not
    in the grid (the run refuses a start that fails `portfolio.check_targets` with floor L_c and h).
  - With s0 > 0, the first buy is a dollar order of s0 · f · D on BTC and s0 · (1 − f) · D on ETH at close 0, filled at
    row 1's open (R3). It stands for crypto the customer already holds.
  - f also splits every buy between BTC and ETH.
- **Steady's limits still apply, unchanged,** as read from `config/risk_levels.yaml` through
  `portfolio.risk_limits("steady")`: cash at least 20%, each coin at most 60%, budget 35% (stop rule 8). With any
  ceiling of the grid, Steady's cash floor is implied by the ceiling (cash ≥ 75% > 20%), so in the trim reading below
  Steady's limit fix can only fire together with the ceiling's.

**(a) What the ceiling does: trim (the plan's recommendation) or stop buying only.**
- **Trim.** The ceiling is a tighter Steady limit, handled exactly as BTD handles Steady's:
  - **Caps:** a buy is cut so that, on close t's weights and value, cash stays at or above L_c + h (crypto at most
    c − h) and each coin at most 0.60 − h (BTD section 5, "Caps", with min_cash = L_c).
  - **Ceiling fix:** at a decision close t with 0 < t < the last close, where cash < L_c (crypto above c, judged at the
    limit with `portfolio.LIMIT_TOL`, as BTD judges Steady's limits), the order sells both coins in their current
    BTC:ETH proportion, by the factor λ of BTD section 4 with min_cash = L_c, back to crypto c − h. It replaces any buy
    due at that close (its pieces are "blocked"), and it is always sent: limit fixes are always sent (owner,
    2026-12-09), and the minimum never applies to it. No order is decided at the last close (as
    `dipbuy.BuyStep`, which returns before its breach test there).
  - The ceiling holds **at each daily check**, not between checks: an overnight rise can carry crypto past c, and the
    next check sells it back.
  - So in trim, the tool's decision is exactly buy-the-dip's with the cash floor L_c in place of 0.20.
- **Stop buying only.** The caps use L_c + h as above, but the limit fix stays Steady's (cash < 0.20 or a coin > 0.60,
  back to 22% / 58%). Crypto can then drift far above c in rises: a wallet at 18% crypto that sees crypto rise tenfold
  holds about 69% crypto, and the fall is measured with that drift.
- **Which decides.** Trim, unless the owner answers otherwise (section 12, question 1); the other reading is run as a
  description on one pool (section 7). If the owner chooses "stop buying only" before the build, amendment O1 swaps the
  two readings' roles (and runs the four-pool fit on it instead, with the same total count); nothing else changes.
- **Why trim.** P2 shows that a wallet which only keeps its 30% crypto start, never buying, already fell about 60% in
  its bad case, because the 2017 and 2020-21 rises carried it to Steady's 78% before the crashes. A ceiling that only
  stops buying would leave that drift in place, and on that evidence would not fit 35% at any ceiling. Buy-the-dip
  already sells through the Steady limit fix (a median 14-18 times in two years at its default, P2), so a ceiling fix
  adds a tighter limit, not a new kind of trade. But it is a different promise to the customer ("it will sell crypto
  when crypto rises"), so the owner decides. Ceiling fixes are never delayed by a waiting period and are outside any
  trade cap, as Steady's limit fixes are (section 12, question 3); D3 reports how many orders the busiest month needs.

**(b) Behind a protect-gains brake:** as BTD section 5, unchanged (tested, not simulated in the grid).

## 5. The rule (exact)

BTD section 5 with amendment R3, unchanged: the index I (`protect.index_signal(panel, f)`); the recent high H, the
highest I over the closes with t − 365 days < close ≤ t (BTD R2.1: a high exactly 365 days back does not count, close t
does); the trigger, the lines, the pieces (K = ceil(M / X − 1e-9)), the base B at the trigger, re-arming at
`I_t >= H_t`, daily checks, one order per close, the last close's decision never filled, and every buy a **dollar
order** that never sells (R3). Two changes:

1. **The ceiling** (section 4): the caps and, in trim, the fix use the cash floor L_c. Every order's nominal targets
   (R3.2) pass `portfolio.check_targets` with min_cash = L_c, max_coin = 0.60 and h = 0.02.
2. **The 10 USD minimum per swap** (owner, 2026-12-09; `docs/app/features.md`, buy-the-dip row), MIN_SWAP_USD = 10.0,
   pinned in the code:
   - **It is judged on each coin's leg of the buy order at close t,** after the caps, adding up every piece due at that
     close. When one close crosses several lines, BTD sends one order made of several pieces, and the app sends one
     swap per coin for their sum; the minimum judges that swap. It applies the same way to the dca and lump twins'
     orders (one order per close).
   - A leg of at least 10.0 USD is sent (exactly 10.0 is sent). A leg under 10.0 USD is **held back**: its USD stays in
     USDC and is recorded as `held` (a new column of the buys table), and every piece in it counts as used; none is
     carried to a later line. The other coin's leg at the same close is judged on its own.
   - **At close 0** a leg can hold the start wallet's first-buy part and a piece part. The minimum judges the piece
     part alone: the first-buy part is always sent (it is the start wallet, not a buy of the tool), and if the piece
     part is under 10.0 USD only the piece part is held back.
   - A fix is never held back.
   - Then R3's rule applies to the whole leg as before: a leg whose cost reaches its size is "kept" in USDC (it cannot
     happen at 10 USD or more at today's costs, but the code keeps R3's rule so that the identity tests hold).
   - **"Ordered (before caps)"** (R2.3 with R3) = sent + held + kept + capped + blocked. Pieces crossed at the last close
     are "not filled" and are not in it, so every piece due = ordered + not filled.

**Customer wording** (for `risk-officer` and the app, not a rule). Trim: "When crypto falls Y% from its highest close
of the past year, buy crypto with X% of my cash, and another X% at each further fall of Z%, until at most M% of my cash
is used, but never above c − 2 points of crypto. At each daily check, if crypto is above c, sell back to 2 points below
c." If O1 picks the other reading: "... until at most M% of my cash is used; stop buying at c − 2 points of crypto."
(No promise about crypto above c, which only Steady's own limits would sell.)

## 6. Comparators (each run against its own twins, same window, same costs, same ceiling)

BTD section 6 with R3, each twin under the same ceiling, reading and minimum as its dip run:
- **hold:** the start wallet, then only fixes (in trim: kept at most c at each daily check; in stop-buying-only:
  Steady's fix only).
- **dca-same:** the dip run's ordered total (before caps) in 12 monthly pieces (30 calendar days apart), capped.
- **lump-same:** the same total at close 0, capped.

They are yardsticks with a total known only at the window's end, not strategies a customer could follow. A dip run
whose ordered total is 0 has twins equal to hold bit for bit. They run in the decision pool only.

## 7. The grid and the counts

| | Values | Count | Why |
|---|---|---|---|
| c, the ceiling | 0.10, 0.15, 0.20, 0.25 | 4 | Brackets the pointer's crossing of 35% (section 2): two values each side of the owner's "about 20%". 0.10 is the lowest that leaves a tool worth having (buys stop at 8%). At 0.20 the pointer straddles 35% (34-42%); 0.25 is the first value whose whole pointer range (41-49%) is past it |
| Y, Z, X, M | BTD section 7's 54 settings (Y 0.10/0.20/0.30, Z 0.05/0.10/0.20, X 0.10/0.25, M 0.25/0.50/1.00) | 54 | Not reduced: these are the values the app already offers for buy-the-dip (BTD section 13), so a customer sees the same choices plus the ceiling; section 9 requires every one of them to fit; and the runs are cheap (section 12) |
| Starts | A, B, C, D (section 4) | 4 | |
| Readings | trim (decides), stop buying only (described) | 2 | Section 4 (a) |
| Wallet D | 5,000 USD, 500 USD | 2 | |
| Sources and costs | Kraken 1x, Kraken 2x, Binance 1x | 3 | |

Per (c, start, window), the decision pool holds 54 dip runs, 54 dca-same, 54 lump-same and 1 hold: 163 runs.
- **Stage 1, the decision pool** (trim, Kraken 1x, 5,000 USD, with twins): 163 × 4 ceilings × 4 starts × 49 windows
  = **127,792 runs**.
- **Stage 2, the other three fit pools** (trim, dip runs only: the fit needs no twins): 54 × 4 × 4 × (41 Binance 1x +
  49 Kraken 2x + 49 Kraken 1x at 500 USD) = 864 × 139 = **120,096 runs**.
- **The other reading** (stop buying only, Kraken 1x, 5,000 USD, dip runs and hold): 55 × 4 × 4 × 49 = **43,120 runs**.
- **Total: 291,008 runs** (204,768 dip, 42,336 dca-same, 42,336 lump-same, 1,568 hold). D3's Monte Carlo description
  reruns 200 logged runs (section 9); they are checks of logged runs, not new runs, and are not in this count.
- **The `--fast` dry-run grid:** BTD's four `--fast` settings ((0.10, 0.05, 0.10, 1.00), (0.10, 0.10, 0.25, 0.50),
  (0.20, 0.20, 0.10, 0.25), (0.30, 0.05, 0.25, 1.00)), starts A and D, ceilings 0.10 and 0.20, Kraken windows 0, 24
  and 48, Binance windows 8 and 48, both readings, both wallet sizes and both cost levels: 156 + 128 + 60 = **344
  runs**. It must be decision-capable: the tests use a seed, and a `config/` copy whose Steady budget is set by key,
  at which one ceiling fits and one fails (recorded with the build, as BTD's seed 1 was, #72 (d)).

## 8. Measured per run

BTD section 8 with R3, unchanged where they apply: F (the worst fall, `-holdmix.money_metrics(result,
costs)["max_drawdown"]`), F_hold, F_dca and F_lump; the ladders, orders and pieces; the days to the first order; δ (the
USD ordered before caps / B_0, B_0 = (1 − s0) · D); the USD capped, blocked, kept and not filled; T_dca, T_lump, T_hold
and G (the gain per dollar moved against dca-same); the USDC left; the falling knife; fees and gas a year. New:
- **δ_sent:** the USD the ladder actually sent / B_0 (after caps and the minimum). Under a ceiling most of δ is capped,
  so δ_sent is the measure of cash put to work.
- **The crypto share:** its largest value at any close (c_max), and the **days above c** (closes where cash < L_c,
  judged as the fix judges it). In trim each such close before the last is followed by a fix; in stop-buying-only they
  can run for months.
- **Fixes:** the number of ceiling fixes (trim) or Steady limit fixes (both readings) and the USD they sold.
- **Orders in the busiest 30 days:** the most order closes (buys and fixes, at most one per close) in any span
  [t, t + 30 days) of the window; also the most fixes in any such span.
- **The 10 USD minimum:** the buy legs held back, their USD, and their share of all buy legs, in the dip runs and in the
  twins.
- **Buy fills past the buy stop:** buys whose fill left crypto above c − h at the next open (the overnight move can
  carry it a hair past; BTD run 1 counted the same at Steady's limits). A description.

## 9. Decision rules (fixed now, before any result)

The budget b is `max_drawdown_budget` as read (0.35 in a real run; stop rule 8). Percentiles are
`numpy.percentile(..., q)` (linear), medians `numpy.median` (an even count gives the mean of the two middle values).
The four **fit pools** are the trim dip runs of: Kraken 1x at 5,000 USD (the **decision pool**), Kraken 2x at 5,000
USD, Kraken 1x at 500 USD, and Binance 1x at 5,000 USD.

**D1. The Steady range and the default.**
1. **The worst fall:** for each ceiling c, setting θ, start σ and fit pool p, W(c, θ, σ, p) = the largest F over p's
   windows.
2. **A ceiling's fit** has three outcomes, judged over all 54 settings, all 4 starts and all 4 fit pools:
   - **FAILS** if any completed dip run of c has F > b (F = 0.35 exactly does not fail; one ulp more does);
   - otherwise **MISSING** if any dip run of c failed (its F could not be computed);
   - otherwise **FITS**.

   Why every setting: the customer can change Y, Z, X, M and f, so the Steady label must cover each choice (AGENTS.md
   "Settings ranges"), and it stops a ceiling from fitting only because one of 54 settings happened to miss the worst
   day. Why four pools: the label is a risk promise to every customer, on any price source, at double costs (hard rule
   6) and at a small wallet; and section 13 asks the same. The check without BTC's best year is not part of the fit,
   because removing windows can only lower a fall.
3. **The Steady range:** the ceilings from 0.10 upward, in order, up to (not including) the first that FAILS or is
   MISSING. A ceiling above one that fails or is MISSING is out, even if it fits (section 13, point 2): no ceiling is
   offered above one that failed. If the range was cut by a MISSING ceiling, D1 says so ("cut by MISSING at c") and the
   ceiling's label is MISSING (D2). If 0.10 fails or is MISSING, the range is empty: **NO STEADY DIP TOOL**. That is a
   valid result: the app then offers no dip buyer under the Steady label, and RESULTS.md describes how far each
   ceiling fell.
4. **A setting is usable** at c if it is **active** at every start in the decision pool: at least one ladder buy leg
   sent (filled) in at least half of the pool's windows (2 × active windows ≥ windows: 25 of 49). Every ceiling in the
   range has only completed runs in its pools (a failed run would have made it MISSING), so usability there is always
   computed. Elsewhere (descriptions, D2's pools) a setting is NOT USABLE if some start falls short of half even with
   its failed runs counted as active, MISSING if it reaches half only with them counted, and USABLE otherwise.
5. **The default ceiling c\*** is the top of the Steady range. If c\* has no usable setting, the result is **NO
   DEFAULT**: the range stands, the app suggests no start, and RESULTS.md says why.
6. **The default setting θ\*** is, among c\*'s usable settings, the one with the largest median δ_sent over its 196
   decision-pool runs (4 starts × 49 windows): the setting that puts the most cash to work within the ceiling. Every
   candidate at most 1e-12 below the largest (inclusive) ties, and ties go to the larger Y, then the larger Z, the
   larger X and the smaller M (fewer, rarer buys, as BTD).

The other reading runs D1 on its one pool (Kraken 1x, 5,000 USD) as a **description**: which ceiling it would have
picked, and how far each ceiling fell. It decides nothing.

**D2. Labels** (they decide nothing; printed next to the default):
- **D1 on each pool alone.** Five pools: the four fit pools and the **boom pool** (the decision pool without the
  windows that overlap BTC's best calendar year by Kraken's closes, `protect.boom_removals`'s first removal and
  `protect.windows_without`; fewer than 12 windows left gives MISSING). On each pool alone, D1 runs as if that pool were
  the only one: its own range, its top c_p, and its setting θ_p (usability and δ_sent on that pool; 21 of 41 windows
  active on Binance, half of the kept windows on the boom pool).
  - c\* is the lowest of the four fit pools' tops, so each fit pool alone gives c\* or a higher ceiling. The pools
    whose own top is c\* are named **binding**.
  - Removing windows lowers each worst fall, so on the fall alone the boom pool's range is the same or wider. But it
    can also leave a setting active in fewer than half of the windows left, so its top can lose its usable settings
    (NO DEFAULT) and its θ_p can move. A boom pool that allows a higher ceiling means the pick leans on the 2017-2018
    windows.
  - BTD's second boom check (without the two best years) is dropped: by calendar arithmetic alone, with the prior looks'
    two best years (2017 and 2020), it leaves 2 of the 49 windows (k = 12 and 48), under the minimum of 12, so it can
    only be MISSING and would keep any default from ever being ROBUST (as in BTD runs 0 and 1).
- **The ceiling's label:** **ROBUST** if every one of the five pools alone gives c\* (or every pool gives NO STEADY DIP
  TOOL); otherwise **NOT ROBUST**, naming each pool whose own top differs and its top; **MISSING** (naming the pools,
  or "cut by MISSING at c") if a pool's top is MISSING or the range was cut by a MISSING ceiling. Order: NOT ROBUST
  before MISSING before ROBUST. It is the label the owner most needs: which prices, costs or wallet size the ceiling
  depends on.
- **The default's label:** the same, judged on the pair (c\*, θ\*) against each pool's (c_p, θ_p), with NO DEFAULT and
  NO STEADY DIP TOOL each matching only itself.

**D3. The description** (decides nothing). At the default, on the decision pool, per start:
- W and its margin to 35%, and Q; the same for dca-same, lump-same and hold, against the budget as read;
- **the Monte Carlo fall:** for each of the default's 196 decision-pool runs, `lab.validation.montecarlo.
  block_bootstrap_drawdowns` on the run's daily returns, rows 1 .. n − 1 (row 0's return is 0 by the contract), with
  mean_block = 20, n_sims = 1,000 and seed = 0 (the settings `lab/search/report.py` uses for the gates); the fall
  exceeded in 1 draw in 20 is −`numpy.percentile(dd, 5)`. Reported per start as the median and the largest over the
  49 windows;
- T_dca, T_lump, T_hold and G (median, 10th and 90th percentiles, share above 0): **the comparison with monthly
  buying is a description only**; the same by the year of each window's first close;
- δ_sent, δ, the USDC left, the knife, fees a year, the fixes (count, USD sold), the orders and the fixes in the busiest
  30 days, days above c, c_max, and the minimum's held-back legs and USD in the dip runs and the twins at 5,000 USD and,
  for the dip runs, at 500 USD.

Per ceiling (both readings, the other on its one pool):
- the fit outcome and, for each fit pool, its top c_p;
- the largest W over every setting, start and fit pool, with the setting, start, pool and window that gave it, and its
  margin to 35% (section 13, point 4);
- for trim, the same run's Monte Carlo fall, as above (ties for the largest W go to the fit pools in the order listed
  at the top of this section, then section 7's setting order, start A to D, and the earliest window);
- how many settings fit at every start in every fit pool, and how many are usable;
- the orders in the busiest 30 days: at the default (median and largest per start) and the largest over all of that
  ceiling's settings and starts;
- a flag if the ceiling fits while a lower ceiling fails (the falls do not rise with c there).

The 200 Monte Carlo runs are rerun from scratch after the decision; each must reproduce its logged F bit for bit, or
the run stops (stop rule 5).

The app's wording follows from D3, for example: "In 2017-2022 tests, with crypto kept at most 15% of the wallet at each
daily check, the worst fall in any two-year period was K%. Buying on dips beat buying the same money monthly in N% of
periods."

## 10. Checks the run must pass (consistency stops, stop rule 5)

BTD section 10 with R3, applied to every run where it applies: the one-pass recompute of the triggers, crossings and
re-arms from I alone; the twins' totals; a dip run with no order has twins equal to hold bit for bit; R3's dollar
checks on every run (`dollars.check_dollars`) and the book of coin units and cash on every 9th run
(`dollars.check_book`); the counts of section 7 exactly, failures included. New:
- **The ladder's events do not depend on anything but I.** `dipbuy.events_hash` is equal across every run of the same
  source, f, setting and window: every ceiling, start s0, reading, wallet size and cost level.
- **Every order's nominal targets** pass `portfolio.check_targets` with max_coin = 0.60 and h = 0.02: a buy's with
  min_cash = L_c, a fix's with its own fix floor (L_c in trim; Steady's min cash in stop buying only), as amendment B1
  reads it.
- **Trim:** at every decision close t with 0 < t < the last close and cash < L_c (judged as the fix judges it), the
  order is a fix and no buy is sent; at the last close no order is decided.
- **The minimum:** every sent buy leg's piece part is at least 10.0 USD; every held-back leg's piece part is under 10.0
  USD; no first-buy part and no fix is held back; and sent + held + kept + capped + blocked + not filled equals the
  pieces due, to `dollars.USDC_TOL` (1e-9) of the wallet's value at the order's close.
- **An all-cash hold** (starts A and B) never trades and is equal bit for bit across the four ceilings.
- **A config hash** covers `lab/runner/dipsteady.py`, `dipbuy.py`, `dollars.py`, `protect.py`, `portfolio.py`,
  `holdmix.py`, `reference.py`, `trend.py`, `lab/validation/*.py`, the data loaders as in R2 (`panel.py`, `catalog.py`,
  `external.py`, `loaders.py`, `interface.py`, `steady.py`, `lab/config.py`), `config/*.yaml`, `pyproject.toml`,
  `uv.lock`, the study script and this plan. The run stops if any changes during the run.

## 11. Code to build, and its tests (TESTING.md section 7)

- **`lab/runner/dipsteady.py` (new).** It imports `dipbuy.py`, `dollars.py` and `protect.py` and **edits none of them**:
  each is in a finished study's config hash (buy-the-dip runs 0 and 1, protect-gains). It holds the ceiling and the
  minimum as parameters, as `lab/runner/downvol.py` holds its measure next to `volsteady.py`:
  - a buy step: `dipbuy.BuyStep`'s decision with two parameters added, the cap floor and the fix floor (trim: both
    L_c; stop buying only: L_c and Steady's 0.20), and the per-leg minimum. It reuses `dipbuy.LadderPlan`,
    `ScheduledPlan`, `_cap`, `lambda_fix`, `dip_signal`, the measures and `events_hash`, and runs through
    `dollars.run_overlay`;
  - the new measures of section 8 and the rules D1-D3 of section 9;
  - `READINGS_PINNED`, in the config hash and the start record, for the readings O1 fixes (the decision reading, the
    fall measure, the ceiling-fix rule) and any reading the build has to settle.
- **`research/buy-the-dip-steady/run.py` (new).** The grid in its stages, the decisions and the outputs, with
  buy-the-dip's start guards and records (BTD section 11 and R3): the dirty tree; the test-window guard; the snapshot,
  bars and panel hashes; the Steady values as read; the RUNLOG line and start record before any bar; dry runs only in
  scratch folders; the pinned folders; the projection guard; the amendment guard of stop rule 9; stop and crash logging
  with every block that returned kept; amendment runs never writing over run 0's records.

**Tests** (`tests/test_dipsteady.py` and `tests/test_dipsteady_run.py`; synthetic data and hand-built paths only, no
catalog read):
- **Hand-built boundaries, each exact to one ulp:**
  - a buy whose cut leaves cash exactly at L_c + h is sent in full, and one ulp more of buying is cut;
  - in trim, cash exactly at L_c (within `LIMIT_TOL`) gives no fix, and one ulp below the tolerance gives a fix that
    sells back to L_c + h, replaces the buy due at that close and is "blocked"; the same breach on the last close gives
    no order;
  - in stop-buying-only, the same rise gives no sale until Steady's limit, and crypto is held above c;
  - **the minimum per swap:** a coin leg of exactly 10.0 USD is sent and one of `nextafter(10.0, 0)` is held back,
    stays in USDC and is not carried to the next line; two pieces due at one close whose parts for one coin are each
    under 10 USD but add up to at least 10 USD are sent as one swap; a leg of `nextafter(10.0, 0)` USD made of two
    pieces is held back whole, both pieces counted as used; one coin's leg held back while the other's is sent; at
    close 0 the first-buy part is always sent and the piece part is judged alone (a piece part under 10 USD held back
    next to a sent first buy); a fix sale under 10 USD is sent;
  - H's window: a high exactly 365 days back does not count, one 365 days minus one microsecond back does;
  - each of the four floors written as a literal (0.90, 0.85, 0.80, 0.75), and each start c − h passing
    `check_targets`.
- **A buy never takes crypto past the ceiling** (hypothesis): every buy's nominal targets keep cash at or above
  L_c + h (to `LIMIT_TOL`); on paths whose opens equal the previous closes, crypto after every buy fill is at most
  c − h + 1e-12.
- **Tamper the future** (hypothesis, half the cuts at triggers, crossings, re-arms, fixes, held-back legs and the
  close after each): H, the lines, the orders, the buys table and every result row before the cut never change.
  **Touch the present:** changing close t changes I_t, H_t and the crypto share at t, nothing before.
- **Identities, bit for bit:**
  - with no ceiling (cash floor at Steady's 0.20, c = 0.80 in effect) and minimum 0, both readings equal
    `dipbuy.dip_buy` with the Steady limits, for dip runs and twins (hypothesis);
  - trim at floor L_c with minimum 0 equals `dipbuy.dip_buy` with min_cash = L_c (hypothesis);
  - a setting so deep that nothing triggers equals hold; the events equal across ceilings, readings, wallet sizes and
    costs; the orders equal across costs and wallet sizes where no cap, fix or minimum is near (R2.2's reading).
- **An independent one-pass engine** written in the test (coin units and USDC cash, every order decided from sections
  4-6 in the test, the ceiling and the per-leg minimum included) and `dollars.check_book`: every order, reason and leg,
  every return and weight to 1e-12 of the wallet, the amounts sent, held, kept, capped, blocked and not filled.
- **The rules by hand** on hand-made run tables: F = 0.35 fits and one ulp more fails; one setting at one start in one
  fit pool failing makes the ceiling fail; the three outcomes (a completed run over b next to a failed run FAILS; only
  failed runs besides passing ones is MISSING); the chain (0.15 failing with 0.20 fitting gives the range {0.10}; a
  MISSING 0.15 cuts the range there and makes the ceiling label MISSING); NO DEFAULT; NO STEADY DIP TOOL; active at 25
  of 49 (24 fails) and 21 of 41 (20 fails), and exactly half of an even count; usable's three outcomes; the median of
  an even count by hand; δ_sent ties at exactly 1e-12 below the largest (a tie) and one ulp more (not), then Y, Z, X, M;
  c\* as the lowest fit pool's top; both labels and their order; the boom pool's kept windows by hand (k = 12..48, 37
  windows) and its 12-window minimum; the Monte Carlo fall against an independent call and the tie order of the run
  with the largest W; the busiest-30-days count at both ends of the span.
- **The run script:**
  - the start guards and data stops (BTD's list, plus the Steady values as read: 21% cash, 55% coin, a budget of 30%
    or TBD each refused in a real run); the counts by hand (291,008 and 344);
  - every reported number recomputed from the runs table by an independent statement of section 9 in the test; every
    9th run rerun from scratch; `runs.csv` one row per run; workers 1 and 2 byte-identical, the compressed table too;
  - **each pool's own role** (#74): a check pool rigged so another setting ranks first moves only that pool's θ_p,
    while θ\*, the decision pool's numbers and D3 stay on Kraken 1x at 5,000 USD; one dip run in a check pool rigged
    one ulp past b at a ceiling makes that ceiling fail and moves c\*; the same rig in the boom pool moves no fit;
  - **the boom pool exercised** (#77 (b)): a second decision-capable dry run with the boom minimum lowered and a spy on
    D1, checking the boom pool's windows (by an overlap written in the test) and its output;
  - **the boom year from Kraken's closes** (#53, #77): a synthetic case where Kraken's and Binance's closes rank BTC's
    years differently, and the removal follows Kraken's ranking;
  - **the labels recomputed** independently, for the ceiling and the default, with NOT ROBUST and MISSING in both
    orders;
  - **the amendment guard** of stop rule 9 on stand-in plans only: the placeholders refused, one item or the other
    missing, two of either, a phrase outside the amendments list, a phrase that disagrees with the code's pinned
    readings, an A1 projection above 240, "to be written" anywhere in an item, section 13's heading changed or holding
    "to be filled".
- **Stand-ins for recorded state** (#48, #55, #59, #68, #77): no test reads the committed PLAN.md, RUNLOG or any run
  record; config copies set the Steady values by key inside the steady entry.
- **Hand breaks** by the builder (about 30), each failing a test, recorded in the bug log (from row 99, the next free
  number at the time of writing). 100% branch coverage of `dipsteady.py` from its own tests.

## 12. Protocol, stop rules and amendments

**Order of work:**
1. The lead reviews and commits this plan (step 1 ends here; done 2026-12-09).
2. **Plan review:** done 2026-12-09 (section 16). `risk-officer` filled section 13 as a candidate range. The owner
   answers the questions below; the answers, section 13 and the reviews are recorded as dated amendment O1 before any
   code. O1 is the last change to sections 4, 5, 7, 9 and 13 (stop rule 10).
3. The owner's OK on step 2's token estimate (below).
4. Build `dipsteady.py`, `run.py` and the tests; one code review; a fix check if the review finds code bugs.
5. The three tiers on the build's commit: the full tier with 100% branch coverage, the deep profile, ruff and the
   dashboard (stop rule 1).
6. **A1:** `run.py --time` on synthetic bars; the projection guard applies (stop rule 7). It also measures the bytes per
   row of the committed table (section 14). Recorded as amendment A1.
7. **Run 0** on the train window (stage 1, stage 2 and the other reading), then RESULTS.md and one `backtest-auditor`
   audit.
8. After the audit: `risk-officer` narrows the range by section 13's rule if needed, the owner decides what the app
   offers, and the NautilusTrader rerun below runs before anything reaches the app.

**Stop rules:** BTD section 12's 1-7, unchanged (the tiers on a clean tree; the hashes and row counts; a bar after
2023-01-01; a failed run logged, the grid going on, its pools MISSING; a consistency stop is a bug, with a regression
test, a dated amendment and a full rerun; at most 2 amendment runs, a crash rerun and never resumed; the projection
guard at 240 CPU-minutes). New:
8. **The Steady values as read:** min cash 0.20 and max coin 0.60, or any run refuses to start (the caps depend on
   them); budget 0.35, or a real run refuses to start. A dry run records its budget as read, so a test can set one by
   key in a `config/` copy.
9. **A real run 0 refuses** unless (dry runs exempt; tested on stand-in plans only):
   - section 12's amendments list (from the line `**Amendments**` at the start of a line to the line `## 13.`) holds
     exactly one item whose first line starts `- **O1 (2026-` and exactly one whose first line starts `- **A1 (2026-`;
     an item is that line and the indented lines after it (as keep-risk-steady's `amendment_items`, #77);
   - the O1 item holds the exact phrases `Decision reading: <reading>.`, `Fall measure: <measure>.` and
     `Ceiling fixes: <rule>.`, each equal to the code's `READINGS_PINNED` value;
   - the A1 item holds `A1 projection: <x> CPU-minutes.` with x at most 240;
   - neither item holds "to be written" (any case), so the placeholders below can never pass;
   - section 13's heading line is exactly the one below, and section 13 holds no "to be filled" (any case).
10. **Nothing is chosen after a result.** O1 is the last change to sections 4, 5, 7, 9 and 13 (section 13 then changes
    only by its own narrowing rule). After run 0 starts, an amendment run is allowed only for a crash (stop rule 6), a
    consistency stop (stop rule 5), or a code bug found by a review, the audit or QA, each with a regression test. It
    replaces the earlier run only for that bug, and RESULTS.md lists every run and its outcome. Any other change after
    a result (the reading, the fall measure, the every-setting rule, the four pools, h, the minimum, the boom check, the
    usable threshold, a ceiling or a setting) is a new study, with this run disclosed as a prior look. RESULTS.md
    headlines the answer of the rule as pre-registered here.

**What the NautilusTrader rerun must show (fixed now; AGENTS.md hard rule 3 and "Self-directed tool studies").**
- The app shows nothing from this study, the Steady label included, until the rerun exists. It needs dollar orders on
  the Nautilus runner, which it does not have yet (`lab-engineer`, with its own parity test against `dollars.py`).
- The rerun uses the same bars, costs and 10 USD minimum, and covers at least the default and, for each ceiling of the
  range, the combination with the largest W (section 13, point 6).
- The Steady label and every number shown come from the rerun. A ceiling with a rerun fall above 35% is not Steady,
  whatever the reference engine said, and the range is judged again from the top (section 13, point 6).
- Each rerun run's F must agree with this study's logged F to 1e-6 of the wallet. A larger gap is triaged as a bug
  before any number is shown. It stands only if traced to a documented difference between the engines (each listed
  with its cause, as #83 and #87 list theirs); a bug in this study's engine is fixed by an amendment run (stop rule 10).

**No validate look is planned.** As BTD: the study claims no edge and picks a tool's default. A look could come only as
a dated amendment with its own pre-registration, before any validate bar is read for this study.

**Compute projection.** 291,008 runs. At A1's rates for buy-the-dip run 1 (24.1 ms a dip run, 18.7 a dca twin, 14.7 a
lump twin, 12.7 a hold run, every check included), the grid's 204,768 dip runs, 42,336 dca, 42,336 lump and 1,568 hold
runs take about 106 CPU-minutes. Run 1 itself took about 1.36 times its A1 projection (19.6 minutes of wall time on 2
workers against 14.4 projected), so expect about 145 CPU-minutes, about 75 minutes on 2 workers, plus the new checks.
Under the 240 CPU-minute guard. A1 times this build before run 0.

**Step 2's token estimate** (build, code review, fix check, the tiers, A1, run 0, RESULTS.md, audit): about **3.5
million tokens written (3 to 4.5 million) and about 175 million re-read from cache, 8 to 12 hours**. For scale,
buy-the-dip's R3 job (an engine change, its reviews and fix checks, A1, run 1 and an audit) took about 3.1 million
agent tokens written. This job builds a new module and run script about the size of buy-the-dip's first build, plus
the four-pool fit, the labels, the Monte Carlo description and the amendment guard, so it is larger. Most of the cost
is the build and the reviews; the run itself costs few tokens. A leaner option (one review round, no separate fix
check) is about 2.5 million, with more risk of a bug found only at the audit.

**Open questions for the owner** (answer before the build; recorded in O1):
1. **Sell back to the ceiling?** When a rise pushes crypto above c, should the next daily check sell back to 2 points
   below c? Recommended: yes. Otherwise crypto can drift far above the ceiling in a boom, and on buy-the-dip's results
   the fall would not fit 35% at any ceiling.
2. **Which fall decides?** Judge "fits Steady" by the worst fall in any two-year period (hold-this-mix used 12-month
   periods, and its deciding number is still open)? Recommended: yes. It is stricter than the bad case your 2026-12-09
   answer used, it is no looser than 12-month periods, and it cannot be changed after the results.
3. **Ceiling sales like limit fixes?** Are ceiling sales treated like Steady's limit fixes: always sent, never delayed
   by a waiting period, and outside any trade cap? Recommended: yes. Delaying them lets crypto run past c, and the
   whole fall test depends on c holding. The study reports the busiest month's trade count.

Already set by `risk-officer` in section 13, unless the owner objects: the ceilings 10%, 15%, 20% and 25%, and that
every Y, Z, X, M and f choice at a ceiling must fit for the ceiling to be Steady.

**Amendments**
- **O1 (2026-12-09)**: the owner's answers to the three questions above, in chat on 2026-12-09 ("Yes sure go ahead";
  [record](../../reports/director/2026-12-09-owner-answers-buy-the-dip-steady-plan.md)), with the plan reviews of
  2026-12-09 (section 16: `risk-officer` and `backtest-auditor`, both "ready after fixes", 18 findings applied) and
  section 13 as `risk-officer` set it (no objection from the owner). The readings fixed, which the code's
  `READINGS_PINNED` must equal:
  Decision reading: trim.
  Fall measure: worst.
  Ceiling fixes: always sent.
  "trim" is section 4 (a)'s recommended reading (a rise above c is sold back to 2 points below c at the next daily
  check; "stop buying only" is run as a description). "worst" is W, the largest F over a pool's two-year windows
  (sections 1 and 9). "always sent" means ceiling sales are treated like Steady's limit fixes: never delayed by a
  waiting period and outside any trade cap. The owner also gave the OK for step 2 at about 3.5 million tokens written.
  This is the last change to sections 4, 5, 7, 9 and 13 (stop rule 10).
- **B1 (2026-12-09)**: readings the build pinned where this plan leaves room, settled by the lead before any run on
  market data (the build's notes and code review: TESTING.md #99-#101). Each is in the code's `READINGS_PINNED`
  (`lab/runner/dipsteady.py`) or `INTERPRETATIONS` (`run.py`), recorded in the start record and in the config hash. None
  changes the decision reading (trim), the fall measure, the pools, the grid or section 13, and none was chosen after a
  result: no run on market data exists.
  1. **The targets check (sections 5 and 10).** "Every order's nominal targets pass `check_targets` with min_cash = L_c"
     is read as: every **buy's** nominal targets pass with L_c, in both readings; a **fix's** targets pass with its own
     fix floor, which is L_c under trim and Steady's min cash under "stop buying only" (section 4 (a), where a fix goes
     back to Steady's 22% cash and so cannot pass L_c). Under trim, the reading that decides, the two are one. B1
     governs the wording of section 5, point 1; section 5's text is left as it stands, because O1 is the last change
     to sections 4, 5, 7, 9 and 13 (stop rule 10). Section 10 cites B1.
  2. **The minimum and R3's kept rule (section 5).** The minimum is judged first, on each coin's piece part after the
     caps; then R3's `dollars.sends` on the whole leg (the first-buy part plus the part not held back). The twins' dca and
     lump pieces face the same minimum, as section 5 says, so at 500 USD they hold back legs too; that is intended (the
     comparison is with what a customer's own plan could send).
  3. **Close 0's reason.** 'first+buy' when the piece is above 0 and a sent leg holds its part; otherwise 'first'.
  4. **Active (D1.4).** A window is active when at least one ladder buy leg is sent; a held-back piece does not count.
  5. **Past the buy stop and days above c (section 8).** A buy fill is past the stop when crypto right after its swaps,
     at that open, is above c − h + `LIMIT_TOL`; every dollar fill counts, the first buy included. A day is above c by
     the fix's own test (cash below L_c beyond `LIMIT_TOL`), in both readings.
  6. **Stage 3 (section 7).** The "stop buying only" stage runs dip and hold runs only (43,120 runs, section 7's count);
     T_hold is its only comparison.
  7. **The events check (section 10)** compares `dipbuy.events_hash` across every ceiling, start s0, reading, wallet size
     and cost level of the same source, f, setting and window.
  8. **D3's Monte Carlo runs (section 9)** are the default's decision-pool runs and each ceiling's largest-W run on the
     four trim fit pools, each rerun after the decision with its F checked bit for bit.
  9. **The per-ceiling table "at the default" (section 9)** is θ\* of the trim headline run at each ceiling on the
     decision pool; the other reading's table uses the same θ\*.
  10. **MISSING (D1, D2).** A ceiling with no run in a fit pool is MISSING. D2's labels for a pool whose range is cut by
      MISSING, and the headline's own MISSING cut, are as `READINGS_PINNED['d2']` states.
  11. **Names.** The buys table's `held` column (piece parts held back by the minimum) is not the result's
      `attrs['held']` (protect's held buy-backs); both are kept as named.
- **A1 (2026-12-09)**: the timing, by the lead, on the reviewed build (`run.py --time`, synthetic bars only, 20
  repetitions of each kind with every check, the measured costs). Three timings gave 125.0, 124.0 and 124.0
  CPU-minutes for section 7's 291,008 runs and about 200 Monte Carlo reruns (a dip run 28.4 ms, dca 21.4, lump 17.7,
  hold 16.0; the reruns 0.2 CPU-minutes); the largest is recorded. About 63 minutes on 2 workers, under stop rule 7's
  limit. `runs.csv.gz` is about 46.4 bytes a row, about 13.5 MB for the plan's table, so the full table is the
  tracked copy (section 14). A1 projection: 125.0 CPU-minutes.
- **N1 (2026-12-11)**: the NautilusTrader rerun, pre-registered by `quant-researcher` before any rerun or rerun code
  exists (the owner's OK of 2026-12-11; revised the same day after `backtest-auditor`'s check), from the block "What
  the NautilusTrader rerun must show" above, section 13, point 6, and the owner's answers of 2026-12-10
  ([record](../../reports/director/2026-12-10-owner-answers-buy-the-dip-steady-range.md): offer 10%, 15% and 20%
  only; suggested start 20%, Y 10%, Z 10%, X 10%, M 100%, 75% BTC; the reshuffled fall shown next to the worst real
  fall; Auto-trade only). Written knowing run 0's results (RESULTS.md, AUDIT.md, `risk-officer`'s review of
  2026-12-10); the runs below are the ones those rules and answers name. It changes no rule, reading, grid, pool,
  ceiling or record of run 0, and nothing in it is chosen after a rerun result.
  1. **The runs.** Trim only, with run 0's bars (snapshot `6914f1d7a5c206c8`), windows, costs, h = 0.02 and 10 USD
     minimum, over every window of the four fit pools: Kraken 1x 5,000 USD (49), Kraken 2x 5,000 USD (49), Kraken 1x
     500 USD (49) and Binance 1x 5,000 USD (41), 188 windows. Starts as section 4: A (0, 0.50), B (0, 0.75),
     C (c − h, 0.50), D (c − h, 0.75), with c − h = 0.08, 0.13, 0.18, 0.23.
     - **Section 9's default ladder** (Y, Z, X, M) = (0.10, 0.10, 0.10, 1.00) at ceilings 0.10, 0.15, 0.20 and 0.25,
       starts A-D: 16 × 188 = **3,008 dip runs**. They hold run 0's default (0.25), the default ladder at each offered
       ceiling, and the owner's suggested start (0.20, starts B and D: 376 runs).
     - **The deepest ladder** (0.10, 0.20, 0.10, 1.00): run 0's combination with the largest W at every ceiling (start
       C at 0.10, 0.20 and 0.25; start A at 0.15), at the same ceilings and all four starts: **3,008 dip runs**. On run
       0 the worst run of any other setting falls 0.0002 (at 0.10) to 0.0048 (at 0.25) less.
     - **dca-same twins of the suggested start** (0.20, default ladder, starts B and D, Kraken 1x 5,000 USD): **98
       runs**, for T_dca (point 3). No other twin and no hold run: no reported number needs one.
     - **Total: 6,114 NautilusTrader runs** (6,016 dip, 98 dca), plus **6,114 fresh reference runs**, one per pair
       (point 2). Each pair matches run 0's run of the same pool, ceiling, setting, start, window and kind.
  2. **The match rule** (fixed above). Run 0 logged per run only F, `events_hash` and `orders_hash`, so each pair's
     reference side is a fresh `dipsteady.py` run of the same run, on the rerun's commit. That run must first reproduce
     run 0's logged F and both hashes bit for bit, or the rerun stops (stop rule 5). Run 0's F is read from
     `results/buy-the-dip-steady/run0/runs.parquet` (full precision; its SHA-256 in the rerun's start record), never
     from the tracked `runs.csv.gz` or `summary.csv`, which round F to 6 significant digits (up to 5e-7 off, half the
     tolerance). The Nautilus run then matches when |F − F_0| ≤ 1e-6, F_0 being run 0's logged F (F is a share of the
     wallet, so this is 1e-6 of the wallet), and against the fresh reference run: the events (`dipbuy.events_hash`),
     the order closes, each order's kind (dollar or target) and reason, and each buy leg's sent, held-back and kept
     flags are equal, and each order leg's USD is within 1e-6 of the wallet's value at the order's close. Any gap is
     triaged before any number is shown. It stands only if traced to a documented difference between the engines,
     listed in NAUTILUS.md with its cause and its effect on F (as TESTING.md #83 and #87 list theirs). A bug in this
     study's engine (`dipsteady.py`, `dipbuy.py`, `dollars.py`) is fixed by an amendment run (stop rule 10) and the
     rerun is then run again whole; a bug in the Nautilus runner goes to `lab-engineer` with a regression test, and
     the rerun is run again whole. **Meeting the match rule** means all 6,114 pairs inside it with no gap left
     standing, even as a documented engine difference. If the 2 extra reruns allowed (point 5 (f)) are used up and a
     gap is still unexplained, the app shows nothing from this study and the lead asks the owner.
  3. **What the rerun reports for the app**, from its own runs only (F and the other measures as section 8). Per
     ceiling 0.10, 0.15 and 0.20, the offered ones (0.25 is reported for point 4 but never shown: owner, 2026-12-10):
     - the worst real two-year fall: the largest F over the ceiling's 1,504 dip runs in the four pools, with the run
       that gave it (ties broken by section 9's order: the fit pools as listed there, section 7's setting order, start
       A to D, the earliest window), and the largest F of the default ladder's 752;
     - the reshuffled fall by D3's method (section 9) on each of the ceiling's 392 decision-pool dip runs' own daily
       returns (rows 1 .. n − 1; `block_bootstrap_drawdowns`, mean_block 20, n_sims 1,000, seed 0; the fall is
       −`numpy.percentile(dd, 5)`): per ladder, the median and the largest over its 196 runs and how many are above
       35%. It resamples a run's own returns and is not a re-run (AGENTS.md "Running many simulations", rule 6). It
       decides nothing (O1);
     - over the default ladder's 196 decision-pool runs: the sales back to the ceiling in two years (`fixes`, median
       and largest), the most orders in any 30 days, and fees a year (`fees_pct_per_year`, median; gas, which we pay,
       apart as `gas_pct_per_year`);
     - the share of buy swaps held back by the 10 USD minimum at 500 USD: the default ladder's held-back buy legs over
       all its buy legs, summed over its 196 Kraken 1x 500 USD runs.
     At the suggested start (0.20, default ladder, starts B and D): the largest F over its 376 dip runs; its reshuffled
     fall over its 98 decision-pool runs (median, largest, how many above 35%); its sales, busiest 30 days, fees and
     held-back share as above on its own runs; and T_dca over its 98 pairs (median and the share above 0; a
     description). The draft customer wording (`risk-officer`, 2026-12-10, section 4) takes these numbers: "with
     these settings" is the suggested start's; the settings screen shows, per offered ceiling, the worst real fall,
     next to it the larger of the two ladders' largest reshuffled falls, the default ladder's median sales and the
     held-back share. **Wording of the worst fall.** "With any settings" is allowed for the worst real fall only, and
     only if the rerun meets the match rule (point 2). Why that is enough: run 0 ranked every setting by its real
     falls, and the deepest ladder led every other setting by 0.0002, 0.0027, 0.0023 and 0.0048 at 10, 15, 20 and 25%,
     at least 200 times the 1e-6 tolerance, so engines that agree to 1e-6 on 6,114 runs cannot reorder them. Otherwise
     it says "with the riskiest settings tested". The reshuffled fall is always worded "with the riskiest settings
     tested": run 0 has no reshuffled fall for 52 of the 54 ladders and did not rank them by it.
  4. **Section 13, point 6.** A ceiling with any rerun dip run whose F is above 0.35 (exactly 0.35 fits), or with a
     rerun run that failed (MISSING), is not Steady, whatever run 0 said. The range is judged again by section 13's
     rule from the top: that ceiling and every higher one are dropped and logged with the new top's margin to 35%. A
     failing 0.25 narrows only the plan's range (the app does not offer it). If 0.20 is dropped, the suggested start
     is not offered, the app shows nothing from this study, and the lead asks the owner; any new suggested start is
     rerun on NautilusTrader under its own dated amendment before it is shown. If no ceiling is left: NO STEADY DIP
     TOOL. The range is never widened.
  5. **Stop rules for the rerun.** (a) It runs only from a clean tree on a commit where the full tier (100% branch
     coverage), the deep profile and ruff pass, with `lab-engineer`'s dollar orders on the Nautilus runner and their
     parity test against `dollars.py` merged (AGENTS.md hard rule 11). (b) Train bars only: the loader is asked for
     bars up to 2023-01-01, and a close after it stops the rerun (stop rule 3); the snapshot id, bars hash, section 3's
     panel hashes and row counts must be run 0's. (c) The code and the configuration must be run 0's: every `lab/` and
     `config/` file in run 0's start record (`file_hashes`, commit `38ada55`: the 22 files, among them `dipsteady.py`
     and what it reads, `dipbuy.py`, `dollars.py`, `portfolio.py`, `protect.py`, `reference.py`, `holdmix.py`,
     `trend.py`, `interface.py`, `lab/config.py`, `lab/validation/montecarlo.py`, `costs.yaml`, `risk_levels.yaml` and
     `splits.yaml`) byte-identical to its SHA-256 there, and the Steady values as stop rule 8 reads them, or it refuses
     (a change there needs its own dated amendment first). `uv.lock` and `pyproject.toml` are recorded by hash, not
     pinned. The new Nautilus module, the script and their tests are new files, recorded by hash. The Nautilus
     strategy calls `dipsteady.py`'s decision step (option B), so both engines decide with one piece of code.
     (d) The start record (commit, clean tree, the config hash over every file it reads, PLAN.md included, the
     snapshot id, the SHA-256 of run 0's start record and of `run0/runs.parquet`) and a line in `nautilus/RUNLOG.jsonl`
     are written before any bar is read. (e) First, `nautilus_rerun.py --time` times the rerun on synthetic bars
     (AGENTS.md "Running many simulations", rule 5), the 6,114 Nautilus runs and the 6,114 fresh reference runs
     together; the projection is recorded, and above 240 CPU-minutes the real rerun refuses (as stop rule 7).
     (f) Every run is logged, one row per run, a failed one with its error and traceback; a failed or crashed run is
     counted and makes its ceiling MISSING (point 4). A crashed rerun is run again whole under a dated amendment, never
     resumed: one real rerun, and at most 2 more for a crash, a consistency stop or a bug (as stop rule 10). (g) No
     reference result changes: run 0's records (`results/buy-the-dip-steady/run0/`, `decision.json`, `summary.csv`,
     `runs.csv.gz`, RESULTS.md, AUDIT.md and `RUNLOG.jsonl`) are read only. (h) No validate or test bar, and no network.
  6. **Outputs and audit.** The script `research/buy-the-dip-steady/nautilus_rerun.py`, with its tests (TESTING.md
     section 7: the test-window guard, tamper-the-future on the Nautilus strategy, decision parity with `dipsteady.py`
     at every close, the match rule at its boundary, every reported number recomputed from the runs table). The full
     table goes to `results/buy-the-dip-steady/nautilus/` (untracked). Tracked, in
     `research/buy-the-dip-steady/nautilus/`: NAUTILUS.md (the match, every triaged gap, point 4's judgment, point 3's
     numbers and the draft wording filled in), `runs.csv.gz` (one row per pair: its keys, the Nautilus run's
     measures, run 0's F, the fresh reference run's check and the match result), `start.json` and `RUNLOG.jsonl`.
     `backtest-auditor` audits it (`nautilus/AUDIT.md`) before any number reaches the app; then `risk-officer` and the
     owner, as section 13 and the owner's answers of 2026-12-10 say.
- **N1 rerun 1 (2026-12-12)**: rerun 0 (real data, on `4c0a423`) stopped on stop rule 5 after about 2 minutes, before
  any number was reported: the Nautilus run `2:KRAKEN:1x:500:trim:0.1:14:A:dip:0.1:0.1:0.1:1` failed its measures,
  `holdmix.money_metrics`' check that the fees and gas equal the cost column to 1e-12 relative (0.0015397301546722542
  against 0.0015397301546741012). That check holds bit for bit on the reference engine only: Nautilus books each fee
  to 12 decimals, and its cost column is its booked commission over its own V_open, while the script had priced the
  fills by the cost model. A gap in the rerun script, not in either engine (TESTING.md #107). Changed in
  `nautilus_rerun.py` only (READINGS 'measures' and 'checks'): section 8's measures of a Nautilus run are taken on a
  copy whose fill log and cost column are both the cost model's, so `money_metrics`' identities hold by construction,
  and the fees a year and the first buy's cost are then Nautilus's own bookings; F, the sales back to the ceiling and
  the held share were and stay Nautilus's own numbers. `dipsteady.check_run`'s test that a fix comes exactly at a
  breach reads the weights rounded to 12 decimals, as the step saw them on Nautilus. Nothing else changes: the run
  list, the match rule, the checks' tolerances, what is reported and the stop rules are N1's. Rerun 0's partial
  outputs stay in `results/buy-the-dip-steady/nautilus/rerun0/` and its RUNLOG lines stay; no number of rerun 0 is
  reported. Rerun 1 is the first of the two more reruns point 5 (f) allows, run whole on the commit that holds this
  row, after the full and deep tiers pass on it.

## 13. Allowed range (`risk-officer`, 2026-12-09, candidate, set before any result)

*Set by `risk-officer` on 2026-12-09, before any code, run or market bar of this study. It becomes part of the plan with amendment O1 (section 12). Nothing here changes `config/`, the app docs or another study.*

**What this range is.** These are the only values the app may offer for this tool **under the Steady label**. It is a candidate range: every value below is in section 7's grid, so every combination will be simulated. After run 0 the range can only shrink, by the rule below. It never grows.

**Settings a customer can change, and their candidate values.** There are 432 combinations in all (4 ceilings × 54 ladder settings × 2 splits):
- **c, the crypto ceiling:** 10%, 15%, 20% or 25% of the wallet. Buys stop 2 points below c (at 8%, 13%, 18% or 23%). Under trim, a rise above c is sold back to 2 points below c.
- **Y, the first fall,** measured from the past year's highest daily close of the customer's BTC/ETH mix (BTC is bitcoin, ETH is ether): 10%, 20% or 30%.
- **Z, each further fall** below the previous line: 5%, 10% or 20%.
- **X, each piece:** 10% or 25% of the USDC held when the fall starts. USDC is a coin worth one US dollar (USD) and is the wallet's cash.
- **M, the most used per fall:** 25%, 50% or 100% of that USDC.
- **f, BTC's share of each buy:** 50% or 75%. Any other split is untested.

Y, Z, X, M and f keep buy-the-dip's approved values (its plan, section 13, 2026-11-24); the ceiling is the only new setting. No value outside this list is offered.

**Fixed, not customer settings:**
- the reading chosen in O1 (trim recommended);
- the 2-point margin (h = 0.02);
- the 10 USD minimum per swap;
- one check a day, at the 00:00 UTC close (UTC is universal time), with at most one order per close, filled at the next open;
- the 365-day high;
- Steady's own limits.

**The start wallet is a condition, not a setting.** It was tested at the two ends: all USDC, and crypto already at the buy stop (2 points below c), each with BTC at 50% or 75% of the crypto. Wallets in between are untested.
- A wallet whose crypto is between 2 points below c and c itself is a state the tool reaches on its own after any rise, so the tool may be switched on there.
- **A wallet with more than c in crypto at switch-on is outside the tested range.** Under trim, the first daily check would sell it back to 2 points below c. The app shows that sale and asks the customer to confirm it before switching the tool on. It never sells without asking first.
- Under "stop buying only" (if O1 chooses it), such a wallet would never be brought down, so the tool is not offered under Steady to a wallet above c.

**It stays inside Steady's limits, as read** from `config/risk_levels.yaml`: cash at least 20%, each coin at most 60%, a budget of 35%, and the 2-point margin.
- Every ceiling keeps cash at least 75% (at most 25% in crypto). That is far inside Steady's 20% cash floor and 60% coin cap. Steady's own limit fix stays in force, and under trim it can only fire together with the ceiling's fix.
- Every start passes `portfolio.check_targets` with a cash floor of 1 − c and h = 0.02, sitting exactly on the buy stop. Checked: a start at 8% crypto leaves cash at 0.92, which equals 0.90 + 0.02; the same holds at 13%, 18% and 23%.
- **Unlike plain buy-the-dip, the 35% budget is binding here.** It decides which ceilings may be shown under Steady.

**The rule after run 0** (narrowing to meet the budget, fixed now):
1. **The test.** A ceiling fits Steady when its worst fall W stays at or below 35% as read, for every one of the 54 ladder settings and all 4 start wallets (together they cover both values of f). W is the largest fall from a peak of the wallet's value over the pool's two-year windows. The test must pass in **each** of the four pools run 0 measures for every setting:
   - Kraken prices at today's costs, 5,000 USD wallet (the decision pool);
   - Kraken at double costs;
   - Kraken at today's costs, 500 USD wallet;
   - Binance prices at today's costs.

   A fall of exactly 35% fits; anything more does not. A failed run makes its ceiling MISSING: the number could not be computed, and MISSING never passes. The check without BTC's best year is left out, because removing windows can only lower a fall. The 500 USD pool errs on the safe side: it charges the wallet for gas that the lab actually pays.
2. **The ceiling is the setting that narrows, from its top.** A higher ceiling lets the wallet hold more crypto, so the top is the riskiest end by design. The run also reports the measured ranking. Whole values are dropped from 25% downward until every ceiling left fits. A ceiling that fails, or is MISSING, takes every higher ceiling with it, even one that fits: no ceiling is offered above one that failed.
3. **Y, Z, X, M and f are not narrowed.** A ceiling stays only if all of its combinations fit. Dropping ladder values to keep a higher ceiling would mean choosing settings after seeing the results, so it is not used in this study.
4. **Logging.** Each dropped ceiling is logged with the new top ceiling's margin to 35% (35% minus its largest W over every setting, start and pool), and with the setting, start, pool and window that gave that W. Dropped ceilings stay in `runs.csv` and RESULTS.md; nothing is deleted. Section 9's rules are then read on the range that is left: section 9 uses this same test (O1), so the default is the top of the range with D1's setting at it.
5. **If no ceiling fits,** the Steady range is empty. The app offers no dip buyer under the Steady label (NO STEADY DIP TOOL). Plain buy-the-dip stays under the level its fall fits (owner, 2026-12-09). A lower ceiling, or any value not listed here, would need a new study.
6. **Later measurements can only narrow the range.** The numbers a customer sees will be rerun on NautilusTrader with the 10 USD minimum. That rerun covers at least the default and, for each kept ceiling, the combination with the deepest W. The range is judged again, by the same rule and from the top, if either of these happens:
   - a kept ceiling falls more than 35% in that rerun;
   - the owner settles the label for self-directed tools on another measure. This is still open for "hold this mix"; one candidate is the budget's own Monte Carlo 95th-percentile fall (the fall exceeded in 1 of 20 simulated histories).

   The range is never widened without a new study and the owner's written approval.
7. **Ceilings outside the Steady range are not shown under Steady.** Whether the app offers them under another level ("Label them by risk") is the owner's decision after run 0.

**Where the limits will live.** Once the owner approves the range, `risk-officer` writes the allowed ceilings into the `steady` entry of `config/risk_levels.yaml`. That is an owner-approved change (AGENTS.md hard rule 10), made together with the tests it affects, fixed with TESTING.md section 7's "stand-ins for recorded state", in the same way as the hold-this-mix cap choices. The study's fixed numbers (0.90, 0.85, 0.80, 0.75) belong to the study only; they are not production limits.

**Production must ship what was tested.** The app enforces these, through the trade router and the auto-trading permission:
- coins BTC, ETH and USDC only; spot only (no borrowing, no betting on falls);
- one check a day at the 00:00 UTC close, at most one order per close, filled at the next open;
- **buys:** USD amounts from USDC into BTC and ETH in the f split, never selling. Each buy is capped so that, at the decision close's prices, crypto stays at or below 2 points under c, each coin at or below 58% and cash at or above 22%. Each coin's swap must be at least 10 USD; a smaller one stays in USDC and counts as used;
- **the ceiling fix (trim):** when crypto is above c at a daily check (beyond rounding), sell BTC and ETH in their current proportion back to 2 points below c. It is always sent, whatever its size, and replaces that close's buy. The only other sale allowed is Steady's own limit fix;
- the router refuses a buy that would take crypto above c at the fill, and refuses any sale other than a ceiling fix or a Steady limit fix;
- a "protect my gains" brake wins: no buy while it holds the wallet stopped, and the ladder starts afresh after its buy-back;
- one tool per wallet: it does not run alongside "hold this mix" (untested), as for buy-the-dip.

**Notes for the app's wording:**
- The ceiling is checked once a day. Between checks, a rise can carry crypto past c, and the next check sells it back.
- Under trim the tool sells crypto when prices rise, so the customer keeps at most c of any boom's gain. In a long rise it can sell several times a month. The app says so next to the ceiling and shows the fees.
- With small wallets and low ceilings, many refills come to under 10 USD per coin and are held back. The app shows the smallest swap the settings would send (as for buy-the-dip).
- The worst fall shown is hypothetical and in-sample (2017-2022), and the app names the years.

**Earlier looks that informed this range.** All were made before any result of this study; no market data or run table was read for this range.
- Buy-the-dip's plan, section 13 (`risk-officer`, 2026-11-24): the values of Y, Z, X, M and f, carried over unchanged.
- Buy-the-dip runs 0 and 1 (RESULTS.md, and run 1's AUDIT.md; 2026-11-24 and 2026-12-08): no setting stayed within 35%, and a wallet that only kept a 30% crypto start fell about 60% in its bad case.
- `risk-officer`'s review of 2026-12-08: run 1's tables (each setting's bad-case and worst fall by start and pool), and the swaps a 1-50 USD minimum would have held back.
- `risk-officer`'s draft of 2026-11-25: the rough pointer that a wallet kept near crypto share s falls about 1 − exp(−k·s), with k between 2.1 and 2.7.
- Hold-mix-cap's RISK.md (2026-11-21): at 20% crypto, worst 12-month falls of about 35-42%, and 45% over 2018 for an ETH-only mix.
- The 2017-2022 prices themselves, through every earlier study (plan section 2, P6).
- This review (2026-12-09): the plan and README, the owner's answers of 2026-12-09, the buy-the-dip and hold-this-mix rows of `docs/app/features.md`, `config/risk_levels.yaml` and `portfolio.check_targets`.

The ceiling values were chosen knowing these looks, to bracket where the pointer crosses 35%. That is why the candidate range is the whole grid and is fixed now, before any result.

## 14. Outputs

- **RESULTS.md**, whatever the outcome: the plain-words summary; the Steady range, the default and both labels (or NO
  DEFAULT, or NO STEADY DIP TOOL), headlined as the pre-registered rule gives them; D3's description; the table per
  ceiling, setting, start and pool; the other reading's description; every run and every deviation.
- **The committed record** in this folder:
  - `summary.csv`: one row per pool, reading, ceiling, setting and start (4 fit pools × 864 + 864 for the other reading
    = 4,320 rows): W and the window that gave it, Q, active windows, usable, median δ_sent, medians of T_dca and G,
    fixes, the busiest-30-days orders and the minimum's held-back legs and USD; no Sharpe column;
  - `runs.csv.gz`: the full table, one row per run (F, δ, δ_sent, T_dca, T_lump, T_hold, G, c_max, days above c, fixes,
    orders in the busiest 30 days, legs and USD held back), gzip level 9 with a fixed timestamp so that workers 1 and 2
    give byte-identical files. Uncompressed it would be about 65 MB (buy-the-dip's 196 bytes a row, plus the new
    columns), past GitHub's 50 MB warning; compressed it should be well under. A1 measures the bytes per row on the dry
    run: if the projected compressed file is above 45 MB, the committed table is the decision pool only (stage 1,
    127,792 rows) and the full table stays in `results/`, its SHA-256 recorded in `decision.json`. A1 records which;
  - `RUNLOG.jsonl` and `decision.json`.

  Amendment run k's copies go to `run<k>/` (as BTD R3).
- **Not committed:** `results/buy-the-dip-steady/` (git-ignored), the full tables in Parquet.

## 15. Known weaknesses

- **One data period, already seen:** 2017-2022 holds two crashes and two booms, every choice here was informed by
  earlier looks at it (section 2), and there is no validate look.
- **The worst fall leans on one event:** the 49 two-year windows overlap heavily, and the worst falls of most windows
  come from the 2018 crash. The Monte Carlo description (D3) shows how much deeper other orderings of the same days
  could have gone.
- **The deciding measure is the lab's reading** while the owner's measure for self-directed tools is open (section 1);
  another measure can only narrow the range (section 13, point 6).
- **Scouting engine only:** the numbers a customer will see must be rerun on NautilusTrader with dollar buys and the
  10 USD minimum, and the Nautilus runner does not do dollar orders yet (section 12).
- **Costs from one evening of quotes** (`reports/costs/2026-11-25.md`); below 100 USD a swap's slippage was not
  measured. The backtest charges gas, which the lab sponsors, to the wallet, so small wallets look slightly worse than
  a customer's real result.
- **The 10 USD minimum can bite at 5,000 USD too:** under a ceiling, the caps cut many pieces down to a few dollars (at
  a 10% ceiling with f 75%, a further 5% fall makes room of about 19 USD at 5,000 USD, an ETH leg of about 5 USD), so
  the minimum can hold back parts of buys in the dip runs and in the yardsticks alike. D3 measures it.
- **The twins use the run's own total**, known only at the end: they measure timing, not a strategy a customer can run.
- **Two start wallets per split** (all cash, and at the buy stop); one deposit; daily checks only; f 50% or 75% only.
- **Trim sells into rises.** Each ceiling fix is a sale with fees; in a long rise the customer keeps at most c of the
  gain on the crypto, and fixes can come several times a month. That is the point of a Steady ceiling, and it is
  described (fixes, the busiest 30 days, D3), not judged.

## 16. Looks at the data

No look at the data for this study yet.

| # | Date | By | What |
|---|---|---|---|
| P1-P6 | 2026-11-19 .. 2026-12-08 | section 2 | Prior looks, disclosed |
| Plan | 2026-12-09 | `quant-researcher` | No market data and no run table. Read: the owner's answers of 2026-12-09; `risk-officer`'s review of 2026-12-08 and its draft of 2026-11-25 (the derivation of k); BTD's PLAN.md and README; the summary, default and per-start bad-case tables of `run1/RESULTS.md` and its RUNLOG lines; hold-mix-cap's `RISK.md` section 3; `docs/app/features.md`'s buy-the-dip and "hold this mix" rows; the signatures and limit handling of `dipbuy.py`, `dollars.py` and `protect.py` (`overlaps`); `portfolio.risk_limits`; `config/risk_levels.yaml`. Counts and calendar arithmetic only |
| Plan reviews | 2026-12-09 | `risk-officer`, `backtest-auditor` | Both: **ready after fixes**. Neither review's findings cite market data or a run table beyond the records already listed in section 2. See below |
| Revision | 2026-12-09 | `quant-researcher` | No market data and no run table. Read, besides the plan: the two reviews' findings; `docs/app/features.md`'s label lines; the signature of `montecarlo.block_bootstrap_drawdowns` and the bootstrap settings of `lab/search/report.py`; BTD's `--fast` grid in its `run.py`; BTD's R2.1 and R2.3; the file size of BTD's committed `runs.csv`. Counts and calendar arithmetic only |
| Build and code reviews | 2026-12-09 | `quant-researcher`, `backtest-auditor` | Synthetic data and stand-in folders only: no market bar, catalog, results folder or run record of this study read (TESTING.md #99-#102). The A1 timing ran on synthetic bars. Two reviews and two fix checks; one plan conflict, settled by amendment B1 |

**The plan reviews of 2026-12-09.**
- **`risk-officer`** (8 findings; verdict ready after fixes) filled section 13 as a candidate range. Changed: the 10 USD
  minimum is judged per swap, on each coin's leg summed over the pieces at a close, not per piece (sections 5, 10, 11);
  the Steady range is a chain from 10% upward, so a failing or MISSING ceiling removes every ceiling above it (D1);
  "fits Steady" is judged in all four pools, not only the decision pool (D1, D2, section 7); the deciding measure is
  described as the lab's reading while the owner's is open, with a Monte Carlo fall added as a description (sections 1,
  9); a question on ceiling fixes and the busiest-30-days trade count (sections 8, 9, 12); P3 and the minimum's
  weakness reworded (sections 2, 15); c = 0.80 in the identity test; the customer wording says "at each daily check".
- **`backtest-auditor`** (10 findings; verdict ready after fixes). Changed: section 1 and question 2 say that
  hold-this-mix used 12-month windows, that its deciding number is open and that the parent tool's answer was argued on
  the bad case; the range rule is pinned now (section 13 and D1); a new stop rule 10 names the only reasons for an
  amendment run after run 0; the NautilusTrader rerun's requirements are fixed now (section 12); the run-script tests
  for each pool's role, the boom pool, the boom year from Kraken and the labels; the three outcomes of a ceiling and of
  "usable"; exact boundaries (ties inclusive at 1e-12, `numpy.median`, the sum's tolerance, H's window, the minimum at
  close 0, the trim check before the last close, "ordered" without "not filled"); two wording slips; the amendment is
  renamed O1 and its guard pinned (stop rule 9); the committed table, the projection's likely understatement and the
  `--fast` grid.
- **Where the two reviews or the owner's decisions pulled apart, and what was kept:**
  - The auditor asked that a ceiling failing below c\* be shown under the level its fall fits. Kept instead:
    `risk-officer`'s section 13, point 7. The chain rule (fixed now) already keeps any ceiling above a failure out of
    Steady, which was the auditor's concern (no choice of the Steady ceilings after the results). Whether ceilings
    outside the Steady range are offered at all, under another level, is what the app offers, and only the owner
    decides that (AGENTS.md).
  - The auditor asked for a test where one check pool ranks another ceiling while the headline stays on Kraken 1x.
    Since `risk-officer`'s four-pool fit makes every fit pool part of the ceiling's decision (as the owner's Steady
    label is a promise on any prices, costs and wallet), the test is adapted: a check pool moves only its own setting,
    while a check pool's failing fall does move the ceiling (section 11).
  - The owner asked for a version that "stops buying at about 20% crypto". Trim goes further (it also sells back), so
    it stays an owner question (section 12, question 1) rather than the plan's choice.
  - `risk-officer`'s point 6 and the NautilusTrader rule of section 12 say the same thing from two sides; section 13
    is kept word for word, with only the amendment's name changed from P1 to O1.

**Validate-window looks used for buy-the-dip-steady: 0.**
