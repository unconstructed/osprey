# Hold this mix with measured fees: risk check (PLAN.md 12.7)

`risk-officer`, 2026-12-14. The step after the audit (PASS, fixes F1-F9 applied) and before the owner's OK.

Read: `research/hold-mix-fees/nautilus/NAUTILUS.md`, `research/hold-mix-fees/AUDIT.md`, PLAN.md 9.3, 12.3, 12.5 and
12.7's "App controls", and `docs/app/features.md` "Hold this mix". Numbers are looked up in
`research/hold-mix-fees/nautilus/summary.json`. One count is mine: how many of the 60 windows' reshuffled falls pass
35%. I took it from the logged `mc_fall` column of `nautilus/runs.csv.gz`. No new run.

Every number is **hypothetical: simulated on 2017-2022 prices, in-sample, NautilusTrader, measured costs.**

---

## What I checked, and what I recommend

### 1. The labels stand, with one exception I recommend

12.5's measure gives 4 Steady mixes out of 27. The audit recomputed all 27, so I take the labels as correct by the
measure. For each mix the worst case came from the 30% band, so each label covers every setting a customer can pick.

| Mix (20% crypto) | Worst drop, any offered setting (room to 35%) | Worst drop at the default | Reshuffled fall at the default: median / largest of 60 windows / windows past 35% | Same, 30% band, cap 1 |
|---|---|---|---|---|
| 25% BTC | 34.1% (**0.9**) | 33.6% | 26.1% / 41.8% / 5 | 26.6% / 46.2% / 9 |
| 50% BTC | 31.8% (3.2) | 30.9% | 24.3% / 38.8% / 3 | 24.6% / 42.5% / 6 |
| 75% BTC | 30.7% (4.3) | 25.8% | 22.6% / 37.7% / 2 | 23.1% / 39.7% / 3 |
| all BTC | 29.4% (5.6) | 25.6% | 22.9% / 36.9% / 1 | 22.8% / 38.4% / 2 |

What I recommend:
- **Keep 12.5's labels for 26 of the 27 mixes.** The measure was fixed before the run, and costs barely move it:
  doubling costs adds 0.1-0.2 points to these mixes' falls.
- **Show 20% crypto with 25% BTC under Balanced or Bold, not Steady (question 3).** Its room is 0.9 points, on one
  path of history. You did the same for the Steady dip tool on 2026-12-10: you left out its 25% ceiling, which had
  3.4 points of room and reshuffled falls past 35% in 50 of 196 windows. This mix sits between that ceiling and the
  20% one you kept (5 of 196). 12.5 allows the move: a later change may only move mixes out of Steady. The move must be
  recorded as made after the results, with both labels shown. Steady customers keep three 20%-crypto mixes.
  The 50% BTC mix also has thin room (3.2 points), but its reshuffles pass 35% far less often, so I would keep it.
- **Show the reshuffled fall next to the worst drop (question 2),** as you chose for the Steady dip tool. The worst
  drop still decides the label. At the default, all four Steady mixes have some window whose reshuffled fall passes
  35% (36.9-41.8%), so one number alone would hide that.
- **The label assumes the trades back to the mix go through.** The lab's comparison that trades only at a Steady
  limit fell 44-61% on these four mixes. That is what a paused tool, or one whose trades wait for approval and are
  skipped, can drift towards. The wording below says so.
- **For your existing open question on where Balanced ends and Bold begins (not a new question):** 11 of the 27 mixes
  fell more than Bold's own 60% budget (62-78%). One more mix fell 59.2%. "Balanced or Bold" understates these 11.
  Before launch I recommend the rule I proposed on 2026-11-25: a mix takes the lowest level whose limits allow it and
  whose budget its fall fits. That puts these 11 under Explorer once Explorer is in `config/risk_levels.yaml`.

### 2. The new defaults: 50% band, cap 1, for every wallet size

What changes for risk:
- **Falls do not get worse.** At the default, each Steady mix falls as much as or less than at November's
  small-wallet default (30% band, cap 2): 33.6 vs 34.1, 30.9 vs 30.9, 25.8 vs 27.7 and 25.6 vs 25.8%.
- **The fee margin is thin.** The default passes the 0.25% fee limit only at measured costs. At the worst wallet size
  the fees are 0.191% (5,000 USD), so costs can rise about 31% before it fails. With costs doubled they reach
  0.28-0.38%. The measured costs are one evening of quotes, and the routing is still open. November's small-wallet
  default now fails the limit at measured costs: 0.28% a year at 5,000 USD.
- **The small-wallet default is not settled (NOT ROBUST (boom)).** Up to 5,000 USD, removing the boom years moves
  the default to the 30% band. Without 2019 no band meets the fee limit. This is about which band is cheapest, not
  safety: both bands keep the Steady limits, and their falls are close. Above 5,000 USD it is robust.
- **Bigger single trades.** A wider band lets coins drift further before a trade back. At the default a later trade
  back reaches 33.2% of the wallet and a day's turnover 46.1%. At the 30% band the figures are 22.8% and 36.2%. The
  first buy is up to 52.5% in one swap (70% crypto, 75% BTC). The auto-trading caps below must allow these.
- **Fewer trades and lower fees.** About 2 trades back a year instead of about 5. Our gas is 0.45-0.60 USD a year
  instead of 1.20.

Conditions before launch:
1. **Costs re-measured, then each default's 1x runs rerun on NautilusTrader with the new costs** (PLAN.md 12.7, the
   bracket's pool of 9.3). A default whose median fees then fail 0.25% a year is withdrawn. The app then suggests no
   setting for that bracket until you decide. The fee estimates shown are recomputed on the new costs, and the 10 USD
   minimum is checked against the new gas.
2. **The labels need no rerun** unless the new costs come out above twice today's, the highest level tested.
3. **The labels of the 11 mixes past Bold's 60%** are settled (item 1).
4. *Recommended, as you required for the Steady dip tool:* an app replay of a past crash. It should show a trade back
   on the band, a Steady limit fix that goes through inside the wait, and a swap under 10 USD held back.

### 3. Production controls the app should enforce

I can't set these myself. They follow PLAN.md 12.7 and `summary.json` items 5 and 6.
- **Coins:** BTC (as cbBTC), ETH and USDC only. One check a day.
- **Only what was tested is offered:** the 27 mixes, the 30% and 50% bands, caps of 1, 2, 4, 8 or none, and a reset
  of none or yearly. Labels hold for wallets of 500 USD or more. A missing label is never shown as Steady.
- **10 USD minimum** on each coin's band, reset or first-buy swap, judged when the trade is decided. The router does
  not cancel a swap that fills a little under 10 USD at the next price; that case was tested. Steady limit fixes, and
  a forced swap that keeps a limit, are always sent whole, even inside the wait.
- **Auto-trading permission:**
  - one swap up to 52.5% of the wallet (the first buy), later swaps up to 33.2%, and a day's turnover up to 46.1%;
  - a trade count that allows the customer's cap plus limit fixes (at the default, up to 7 in any 30 days at 78%
    crypto);
  - lower caps would block trades the labels assume.

---

## Draft customer wording

Example mix: 20% crypto, 75% of it BTC. The other mixes' numbers come from `summary.json` (`labels_12_5`,
`items_3_4_8_by_mix`).

> **Hold this mix.** You choose how much of your wallet is crypto and how it splits between BTC and ETH. The rest stays
> in cash (USDC). The app checks your mix once a day and trades back to it when BTC or ETH drifts too far from its
> target. This is your own mix, not one of our strategies, and we don't claim it will beat anything.
>
> **Suggested setting, for every wallet size:** trade back when a coin is 50% off its target, at most once in any 30
> days. For example, if BTC's target is 15% of your wallet, the app trades back when BTC drops below 7.5% or rises
> above 22.5%.
>
> **Fees at this setting:** about 0.14-0.19% of your wallet a year (0.14% at 500 USD, 0.19% at 5,000-15,000 USD, 0.15%
> at 50,000 USD). It traded back about twice a year. We pay the network fee. If trading costs doubled, fees would be
> about 0.28-0.38% a year.
>
> **Tighter option: 30% off target,** at most twice in any 30 days. It keeps your mix closer to target, but it trades
> about 5 times a year and costs more: about 0.22-0.30% of your wallet a year (0.22% at 500 USD, 0.28-0.30% at
> 5,000-15,000 USD, 0.25% at 50,000 USD). That is why we suggest the 50% setting.
>
> **Smallest trade: 10 USD.** If a trade back would swap less than 10 USD of a coin, the app leaves that coin as it is,
> a little off target, until a bigger trade is due. The 10 USD is checked when the app decides to trade. The swap then
> fills at the next price, so it can come out a little under 10 USD. Trades that keep Steady's limits (at least 20% in
> cash, at most 60% in one coin) always go through, whatever their size. In a 500 USD wallet about 1 trade in 7 is
> held back this way; at 5,000 USD, about 1 in 70.
>
> **Steady.** Worst drop in 2017-2022 (any 12 months or the whole period), at any setting offered: 31%. Steady's limit
> is 35%. We also replayed each 12-month period with its days in random order. In the worst period, 1 replay in 20
> dropped 38% or more at the suggested setting, and 40% or more at the riskiest setting offered. A future drop can be
> deeper. These numbers assume the app's trades back to your mix go through. While the tool is paused, or if you skip
> a trade it asks you to approve, your mix can drift and drop further.
>
> *(For a mix above the line:)* **Balanced or Bold, not Steady.** Worst drop in 2017-2022 (any 12 months or the whole
> period), at any setting offered: 45%. That is more than Steady's 35%.
>
> Hypothetical: simulated on 2017-2022 prices (the same years used to choose these settings), with our measured
> trading costs. Past results don't promise future ones.

"The same years used to choose these settings" is my plain version of "in-sample". The lab's exact label stays in the
record.

---

## What I'm asking you

1. **Replace November's defaults with the 50% band and a cap of 1 for every wallet size?** November's defaults were
   30% with a cap of 2 up to 5,000 USD, and 50% with a cap of 1 above. The new default would be withdrawn if
   re-measured costs push its fees past 0.25% a year. *Recommended: yes.*
2. **Show the numbers in the draft above, with the reshuffled fall next to the worst drop, as for the Steady dip
   tool?** *Recommended: yes.*
3. **Show 20% crypto with 25% of it in BTC under Balanced or Bold instead of Steady?** It has 0.9 points of room, and
   three Steady mixes would remain. *Recommended: yes.*

Validate-window looks used: 0
