# Buy-the-dip: does it belong at Steady? And a minimum buy size

*`risk-officer`, 2026-12-08. A recommendation for the owner. Nothing here is in force: no config, range, doc, code or
record was changed. Asked for in [the owner's answers of 2026-12-08](../director/2026-12-08-owner-answers-buy-the-dip-run1.md).*

## Summary

1. **It does not fit Steady.** In the 2017-2022 tests, every one of the 54 settings fell about twice as far as Steady
   allows (35%) in its bad case, at every start wallet, on both price sources and at double costs.
2. **The dip rule is not the cause.** A Steady wallet that only keeps its 30% crypto start already fell about 60% in the
   bad case. Putting the same money in monthly fell as far as the dip rule did.
3. **No narrowing fixes it, and Bold (60%) does not fit either.** The only level whose budget its history fits is
   Explorer (90%, interim).
4. **What I did:** read run 1's existing tables (no new backtest, no new market data) and measured each setting's fall
   against each level's budget, and how much a minimum buy size would hold back.
5. **What I'm asking:** take it out of Steady and label it by its fall, as you decided for "hold this mix"; and set a
   minimum of 10 USD for each swap a buy sends. The questions are at the end.

## What I did

- Measured, for each of the 54 settings and 4 start wallets, the bad-case fall (the fall from a peak that 1 two-year
  window in 10 exceeded) and the worst fall. I compared them with each level's budget, on Kraken prices, Kraken at double
  costs, and Binance prices.
- Compared the falls with three yardsticks that hold the same kind of wallet: the same money bought monthly, the same
  money bought on day one, and just keeping the start wallet.
- Counted how many swaps, and how many dollars, a minimum buy size of 1 to 50 USD would have held back in run 1.
- Read only run 1's existing outputs and the docs. I ran no backtest and read no market data.

## Recommendation

**Take buy-the-dip out of Steady.** Keep how it trades exactly as tested: inside Steady's cash and coin limits, with the
limit fix that sells back to them. But show it under the level its fall fits, by the rule you set for "hold this mix"
on 2026-11-22 ("label them by risk"). On run 1's numbers that is Explorer (interim budget 90%), and no lower level fits.

If you want a dip buyer that really is Steady, it needs a new version that stops buying at a much lower crypto share.
By the hold-mix study's numbers that is about 20% crypto. The researcher would pre-register it as a new study.

**A minimum of 10 USD per swap.** Each coin's part of a buy is one swap. A part under 10 USD is not sent and stays in
USDC, as the tested rule already does for a part too small to pay its own cost.

---

## Details

All numbers are SCOUTING: the reference engine, not NautilusTrader; 2017-2022 train years, in-sample; daily exchange
candles standing in for Base prices; the measured costs. Like run 1, the windows are two years long, starting each month
(Kraken 49 windows, Binance 41) with a 5,000 USD deposit. The start wallets are:

- **A:** all USDC, 50/50 BTC/ETH;
- **B:** all USDC, 75/25;
- **C:** 30% crypto, 50/50;
- **D:** 30% crypto, 75/25.

"Bad-case fall" is Q, the 90th percentile of each run's worst fall over the windows (PLAN.md section 9). A level's
budget is defined as the Monte Carlo 95th-percentile fall of an audited strategy. That usually comes out deeper than the
history, so these numbers flatter the fit.

### 1. Does it fit Steady (35%)?

**No setting fits, anywhere.** On Q alone, before even the worst fall:

- **Steady (35%):** 0 of 54 settings fit, at every start, in all three pools.
- **Balanced (TBD; tested at 50% for illustration):**
  - Kraken: 0 of 54 at every start;
  - Binance: 6 settings at start A and 11 at B (1 and 3 if the worst fall must fit too), 0 at C and D.
- **Bold (60%, set):** no setting fits at all four starts in any pool.
  - Kraken: one setting fits at one start: Y 30%, Z 20%, X 10%, M 25% at start B (Q 58.5%).
  - Binance: 4 settings at A and 7 at B fit on both Q and the worst fall; 0 at C and D.
- **Explorer (90%, interim):** all 54 fit at every start in every pool. The deepest worst fall was 79.7% (Kraken 2x,
  start A).

**The smallest bad-case fall of any setting** was 58.5% on Kraken and 41.5% on Binance, both at
(Y 30%, Z 20%, X 10%, M 25%) with an all-USDC start. These match the audit's finding 8.

| Kraken 1x | A | B | C | D |
|---|---|---|---|---|
| Q, smallest of the 54 | 67.9% | 58.5% | 70.5% | 63.2% |
| Q, median of the 54 | 71.6% | 65.9% | 72.2% | 67.2% |
| Q, largest of the 54 | 76.4% | 69.6% | 77.1% | 70.5% |
| Worst fall, largest of the 54 | 79.7% | 75.4% | 79.6% | 77.7% |

Kraken at double costs is within 0.1 of a point of these numbers.

| Binance 1x | A | B | C | D |
|---|---|---|---|---|
| Q, smallest | 41.5% | 41.9% | 61.8% | 61.0% |
| Q, median | 62.6% | 60.3% | 64.4% | 62.7% |
| Q, largest | 68.5% | 67.0% | 70.9% | 68.0% |

**At the suggested setting** (Y 30%, Z 10%, X 25%, M 100%):

| Q (worst fall) | A | B | C | D |
|---|---|---|---|---|
| Kraken 1x | 70.8% (72.5%) | 64.8% (66.3%) | 72.4% (74.2%) | 67.3% (71.2%) |
| Kraken 2x | 70.8% (72.8%) | 64.9% (66.3%) | 72.4% (74.2%) | 67.3% (71.3%) |
| Binance 1x | 64.4% (71.1%) | 62.5% (65.3%) | 65.6% (71.2%) | 64.6% (65.8%) |

- Every run at this setting fell more than 35% at some point: 196 of 196 on Kraken and 164 of 164 on Binance. The
  smallest worst fall was 41.6-41.7%.
- Over all 54 settings, 10,064 of 10,584 Kraken 1x runs fell more than 35%, and 3,720 more than 60%.

### 2. How much of the fall is just owning crypto through 2018 and 2022?

Most of it. The fall comes from how much crypto Steady's limits let the wallet hold, not from when the rule buys.

- **Keeping the start wallet (hold), 30% crypto:**
  - Q was 61.2% (C) and 59.4% (D) on Kraken, and 59.1% and 55.5% on Binance;
  - its worst fall was 70-71% on Kraken;
  - 36 of 49 Kraken windows fell more than 35%.
- **Why hold falls so far:** in a boom (2017, 2020-21) the crypto grows. The limit fix sells only back to 22% cash
  (78% crypto), so the wallet meets the 2018 or 2022 crash nearly fully in crypto.
- **What the dip rule adds on top of that, on Q:**
  - Kraken: a median 11.0 points at C (range 9.3-15.9) and 7.8 at D (3.8-11.1);
  - Binance: 5.3 and 7.2.
- **Seen the other way round:** holding the start wallet alone accounts for about 85-88% of the dip rule's bad-case fall
  (61.2 of 72.2 at C, 59.4 of 67.2 at D, Kraken medians).
- **Against the same money bought on a schedule, the dip rule is no riskier.** On Kraken, its Q is a median 0.4-1.5
  points below the same total bought monthly (dca-same), at every start. At the suggested setting:
  - monthly: 68.6-74.7%;
  - day one: 63.7-69.0%;
  - the dip rule: 64.8-72.4%.
- **For the all-USDC starts,** hold is cash and falls 0%. Any way of putting that much cash into crypto falls as far as
  the dip rule.

**By when the window starts** (suggested setting, Kraken 1x, start C; median worst fall, dip rule against hold):

| Window starts in | Dip rule | Hold (30% crypto) | Windows |
|---|---|---|---|
| 2017 | 71.7% | 60.1% | 12 |
| 2018 | 56.6% | 25.7% | 12 |
| 2019 | 46.0% | 39.1% | 12 |
| 2020 | 58.2% | 51.6% | 12 |
| 2021 | 65.7% | 50.6% | 1 |

- **Windows starting in 2017 and 2020-21** hold a boom and then a crash: hold alone falls 50-60%.
- **Windows starting in 2018** start after the top. There the dip rule's own buying adds most of the fall: it spends the
  cash on the way down and rides the rest of the crash. That is the "falling knife" RESULTS.md describes.

### 3. Options, with their trade-offs

**(c) Narrow the settings at Steady: not possible.** Narrowing may only drop whole values from a setting's riskiest
end. But for every value of every setting, the best setting with that value still has a bad case of 70.5-71.0% at its
worst start on Kraken. On Binance it is 61.8-65.3%. Even the start wallet alone (hold, 59-61%) is past 35%, and no
setting can go below that. The audit's finding 8 says the same.

**(a) Keep it at Steady with a plain worst-case warning: not recommended.**
- **For:** nothing new to decide; it runs on a Steady wallet with Steady's limits.
- **Against:**
  - every setting would need the warning, because none fits;
  - it puts a 65-72% bad-case fall (74% worst at the suggested setting) under a 35% label;
  - it goes against the rule you set for "hold this mix", where a mix that fell more than 35% is shown as Balanced or
    Bold, not Steady. Under that rule, a Steady wallet that just held 30% crypto would itself be past the line.

**(b) Move it to another level.**
- **Balanced:** its budget is TBD and needs your decision first. It must sit between Steady's 35% and Bold's 60%, and on
  Kraken nothing fits below 58.5%. It also requires a stop-loss, which the tool does not have.
- **Bold (60%, set):** it does not fit. The suggested setting's bad case is 65-72%, and no setting fits at all four
  start wallets. Bold's coin list in the file is also still empty.
- **Explorer (90%, interim, owner-approved, not yet in the file):** it fits, with the deepest fall 79.7%. But:
  - Explorer is written into the file only after the TESTING.md 5.4 work (AGENTS.md "Risk levels");
  - Explorer requires a stop-loss (your answer of 2026-11-25), which the tool does not have. Whether a self-directed
    tool needs one, or whether "protect my gains" can serve, is open, as it is for "hold this mix" at Balanced;
  - a BTC/ETH-only tool shown next to small-token strategies may confuse customers. The app's wording would need to
    explain that the label is about the size of the fall.
- **Moving the label does not change how it trades.** It keeps Steady's cash and coin limits, which are what was tested
  (PLAN.md section 13, "Production must ship what was tested").

**(d) Not in the brief: a Steady version with its own crypto ceiling.**
- Only this makes a dip buyer fit Steady.
- From the hold-mix study's measured falls (my 2026-11-25 draft, method there), a wallet kept near a share s of crypto
  fell roughly 1 − exp(−k·s), with k between 2.1 and 2.7. A 35% fall then means at most about 16-20% crypto. That is a
  derived pointer, not a measurement.
- Run 1 cannot answer it: it needs a new pre-registered study. The lead gives a token estimate before it starts.
- **This is also Steady's own problem, flagged in my draft (point 6):** Steady's limits allow 78% crypto, which does not
  fit Steady's 35% budget. Tightening Steady's limits would change "hold this mix" too, so I have not asked it here.

### 4. A minimum buy size

**Proposal: 10 USD per swap.** A buy of a BTC/ETH split sends two swaps, one per coin, so the minimum applies to each
coin's part (each leg), not to the whole buy (the order).

**Rules for a part under 10 USD:**
- it is not sent and stays in USDC;
- that part of the buy counts as used, not carried to the next line. This is what the tested rule already does for a
  part too small to pay its own cost (amendment R3's "kept" legs). Only the threshold is higher.

**Where it does not apply:** limit-fix sales are always sent, because they restore a Steady limit. Hold-this-mix never
holds back a limit fix either.

**Why per swap and not per buy:**
- each swap pays its own gas;
- at a 75/25 split, a 10 USD buy still sends a 2.50 USD ETH swap, where gas (0.15 USD) is 6% of what it buys;
- per swap keeps the tested mechanism unchanged.

**Why 10 USD:**
- At today's measured gas of 0.15 USD (`config/costs.yaml`), gas is at most 1.5% of a swap. The customer's own fee and
  slippage below 100 USD are 0.45% (15 + 30 bps).
- It is 33 times the largest of QA finding Q14's 272 legs (each at most 0.30 USD at normal costs), so it ends Q14 with
  a wide margin.
- At the tested 5,000 USD wallet it holds back almost nothing (table below).
- The cost table's smallest measured size is 100 USD; below it the lab holds 30 bps flat. Costs below 100 USD were not
  measured.

**What each minimum would have held back in run 1** (the dip rule's own swaps, Kraken 1x, 10,584 runs, 172,678 swaps):

| Minimum per swap | Gas as % of a swap at the minimum | Swaps held back | Share of swaps | USD held back | Share of USD | Runs touched | Most in one run (% of wallet) | Gas saved (ours) |
|---|---|---|---|---|---|---|---|---|
| 1 USD | 15% | 26 | 0.02% | 16 | < 0.001% | 19 | 0.02% | 3.90 USD |
| 5 USD | 3% | 354 | 0.21% | 1,148 | 0.002% | 232 | 0.20% | 53 USD |
| **10 USD** | **1.5%** | **861** | **0.50%** | **5,044** | **0.009%** | **600** | **0.78%** | **129 USD** |
| 25 USD | 0.6% | 4,909 | 2.84% | 79,280 | 0.13% | 2,115 | 4.84% | 736 USD |
| 50 USD | 0.3% | 14,254 | 8.25% | 441,817 | 0.75% | 3,921 | 14.7% | 2,138 USD |

- **Other pools:** Binance 1x and Kraken 2x give nearly the same shares (10 USD: 0.43% and 0.51% of swaps, 0.009% of
  dollars).
- **At the suggested setting** (all three pools, 556 runs): 10 USD holds back 10 swaps (0.14%), 75 USD in all, and at
  most 0.33% of a wallet in one run.
- **What it costs the customer:** the held-back dollars stay in USDC instead of buying crypto, so the customer gains or
  loses what that crypto would have done. At 10 USD that is at most 0.78% of the wallet over two years, and usually
  nothing. The customer also saves the 0.45% fee on those swaps.
- **These counts are first-order.** They are the swap sizes run 1 sent. With a minimum in place, later cash and
  decisions would differ slightly. Before customers see a number, the tool is rerun on NautilusTrader (AGENTS.md
  "Self-directed tool studies"), and that rerun should include the minimum.

**Who pays gas.**
- AGENTS.md says we sponsor gas: it is our cost, not the customer's. The backtest still charges it to the wallet, out
  of the coins bought (about 0.04% of the wallet a year). So the backtest slightly understates what the customer keeps.
- So a tiny swap mostly costs us: about 0.15 USD to move a few cents. QA finding Q14 is about our money, not the
  customer's.
- On the tested 5,000 USD wallets the gas saved is small: 129 USD over 10,584 two-year runs at 10 USD. The minimum is
  mainly about not sending pointless swaps.

**Small wallets.** The study simulated 5,000 USD only. A smaller wallet's swaps are smaller in proportion (the rule
decides on shares of the wallet), so a 10 USD minimum on a W USD wallet holds back roughly what a 10 × 5,000 / W USD
minimum holds back here. This is derived, not measured:
- at 2,000 USD it holds back about 2.8% of swaps and 0.14% of dollars;
- at 1,000 USD, about 8% of swaps and 0.75% of dollars;
- at 500 USD, about 25% of swaps and 4.4% of dollars.

So below about 1,000 USD the minimum starts to change what the tool does. The app should show the smallest swap the
chosen settings would send.

**Proposed sentence for the app plan** (the buy-the-dip row in `docs/app/features.md`):

> Minimum buy size (owner, <date>): each swap a buy sends (each coin's part of it) must be at least 10 USD. A smaller
> part is not sent: it stays in USDC and that part of the buy counts as used, as in the lab's tested rule. Limit fixes
> are always sent. Next to the settings, the app shows the smallest swap they would send at the wallet's current cash,
> and says when it is under 10 USD. The 10 USD is checked again whenever gas is re-measured (at today's 0.15 USD, gas
> is at most 1.5% of a swap).

### 5. The audit's findings for me

- **Finding 5 ("no buy sold" next to a tool that still sells):** fixed in the `features.md` row before this review. I
  agree with its wording. If the label moves, the sentence still holds, because the tool keeps Steady's limits.
- **Finding 8 (most of the range fails the bad-case test, and all of it is past the budget):** confirmed here, with
  every setting at every start in all three pools. This review is my answer to it.

### Record

- **Inputs:**
  - `results/buy-the-dip/run1/runs.parquet` and `decision.json` (run 1, commit `c7cd497`, snapshot `6914f1d7a5c206c8`);
  - `config/costs.yaml` and `config/risk_levels.yaml` as committed at `0b0bb17`;
  - the per-swap sizes from the fact-check's per-leg table of run 1, `run1audit/fc/rr_legs.parquet` in the session
    scratchpad, with the ladder buys from `rr_buys.pkl` in the same folder. That table comes from the post-audit rerun
    of all 90,628 runs with the lab's engine, whose end values and order hashes equal `runs.parquet`'s (RESULTS.md
    "Record"). Checked here:
    - it holds 1,171,368 legs, the audit's count;
    - with the costs read from `config/costs.yaml`, it gives the audit's 272 Q14 legs and 94.73 USD;
    - every run's legs add up to `runs.parquet`'s `sent_usd` plus the first buy, to within 4e-12 USD, in all 90,628
      runs.
- **That table is not committed** and sits in the session scratchpad, which can be cleared. Rebuilding it means rerunning
  the engine, which is a decision for the lead.
- **Scripts:** `/tmp/claude-0/s/314200414048/scratchpad/riskreview/fit.py` (sections 1-3; output `fit.json` and
  `table_<source>_<cost>.csv`) and `legs.py` (section 4; output `legs_table.csv`).
- No randomness. No backtest was run, no market bar was read, and nothing from the validate or test windows was used.
- Nothing in `config/`, `docs/app/`, code, tests, ranges or run records was changed.

## Questions for you

1. Stop showing buy-the-dip as a Steady tool? **I recommend yes.** No setting fits Steady's 35%, and narrowing cannot
   fix that.
2. Label it by its past fall, by the same rule as "hold this mix"? **I recommend yes.** On these numbers that means
   Explorer, which still has to be written into the risk file and needs an answer on stop-losses for self-directed
   tools.
3. Ask the researcher for a Steady version of the tool that stops buying at about 20% crypto (a new study, with a token
   estimate first)? **I recommend yes,** if you want a dip buyer for Steady customers.
4. Set the app's minimum buy size at 10 USD per swap? A smaller part stays in USDC, limit fixes are always sent, and the
   app warns when the settings would send swaps under 10 USD. **I recommend yes.**

## What's next

- On yes to 4: the lead writes the sentence above into `docs/app/features.md`, and QA finding Q14 closes. Waits on 4.
- On yes to 1-2: the lead updates the `features.md` row and the plan's labels. I add buy-the-dip to the open items for
  the label rule and for Explorer's stop-loss rule. Waits on 1-2.
- On yes to 3: the researcher drafts a pre-registration with me, and the lead gives the token estimate. Waits on 3.
