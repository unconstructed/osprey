# Owner answers: "hold this mix" with measured fees and the 10 USD minimum (2026-12-14, in chat)

Written by the lead from the owner's words in chat. The questions came from the hold-mix-fees study
([research/hold-mix-fees/RESULTS.md](../../research/hold-mix-fees/RESULTS.md),
[nautilus/NAUTILUS.md](../../research/hold-mix-fees/nautilus/NAUTILUS.md), `AUDIT.md`: PASS) and `risk-officer`'s check
([reports/risk-officer/2026-12-14-hold-mix-fees-check.md](../risk-officer/2026-12-14-hold-mix-fees-check.md)).

## What was asked

The lead asked three questions, recommending yes to each:
1. Replace November's defaults with "50% off, once a month" for every wallet size, withdrawn if re-measured fees push
   it past the 0.25% limit?
2. Show customers the "if the same days came in a worse order" drop (the reshuffled fall) next to the real worst drop,
   as for the Steady buy-the-dip?
3. Move the 20% crypto / 25% Bitcoin mix out of Steady (0.9 points under the 35% line)?

The owner asked how often the app would trade (about 2-3 trades back to the mix a year at the default; 5-8 at 30%
with a cap of 2), why Kraken prices are used (historical prices only; trades are on Base through 0x from the Privy
wallet), and said:

> I feel like that's not really enough trades to feel automated you know..?

The lead offered two ways: (1) keep "50% off, once a month" as the default and make the daily checking visible in the
app (recommended), or (2) make 30% with a cap of 2 the default and raise the fee limit to about 0.30% for mid-size
wallets. After asking what "50% off" means, the owner answered:

> go with whatever the recommendation is and allow the user to customize to whatever they want just tell em the risk
> without being too verbose we should never allow a trade that looses more money in fees than the trade is worth but
> the use can if they wanna

## The decisions, as the lead reads them

1. **The default is the recommendation:** a drift band of 50% with a cap of 1 rebalance in any 30 days, for every
   wallet size. It replaces the owner's defaults of 2026-11-22 (30% with a cap of 2 up to 5,000 USD). It is labelled
   "meets the fee limit at measured costs, not with costs doubled", and is withdrawn if the costs re-measured before
   launch push its median fees past 0.25% of the wallet a year (PLAN.md 12.7). The app makes the daily checking
   visible (for example "checked today, your mix is on target", a drift meter, the earliest date of the next trade and
   a notice when it trades). The lead read "whatever the recommendation is" as yes to the other two recommendations
   as well: the reshuffled fall is shown next to the worst real drop (the worst real drop decides the label), and the
   20% crypto / 25% BTC mix is shown under Balanced or Bold, not Steady.
2. **The customer can customize whatever they want:** any drift band and any cap, not only the 30% and 50% bands
   offered until now (this lifts "no band tighter than 30%", owner 2026-11-22). The app shows the risk of the chosen
   setting in a line or two (its worst real drop, its label and its fees a year), not a long explanation. `config/` is
   unchanged: 2 stays the highest cap the app sets on its own.
3. **Fees never more than a trade is worth, unless the customer chooses otherwise.** By default the app sends no swap
   under 10 USD (the minimum already in the study), so the fees, gas included, are at most about 2% of a swap. The
   customer can lower the minimum or switch it off; the app then says in one line what share of a small swap goes to
   fees. A Steady limit fix is always sent, whatever its size.

## What follows from it (the lead's notes)

- **Settings the lab has not confirmed on NautilusTrader.** Only the 30% and 50% bands (caps 1, 2, 4, 8, none; resets
  none and yearly) were rerun on NautilusTrader. Before the app shows numbers for any other band (5-20% were tested on
  the reference engine only), those bands need a NautilusTrader rerun. The lead estimates its cost before starting.
- **The label of a chosen setting.** With every band offered, the label of a mix follows the customer's chosen
  setting (the lab's reading of "tell em the risk"). At the default, the Steady mixes are 20% crypto with 50%, 75% or
  all of it in BTC.
- **Gas on small swaps is ours.** A customer who switches the minimum off makes swaps whose gas (0.15 USD) we pay.
- **Before launch** (from `risk-officer`'s check): re-measure costs and rerun each default's 1x runs; settle the labels
  of the 11 mixes that fell more than Bold's 60%; size the auto-trading caps for the largest swaps (a first buy up to
  52.5% of the wallet, a day's turnover up to 46.1%); the router judges the minimum at the deciding close and does not
  cancel a swap that fills a little under; and a replay of a past crash in the app, as for the dip tool.
- The buy-the-dip tools at first kept their fixed 10 USD minimum (owner, 2026-12-09); see the later answer below.

Nothing in `config/` changed. The lead updates `docs/app/features.md`.

## Later: the same opt-out for buy-the-dip (2026-12-14, in chat)

The lead's report said that buy-the-dip kept its fixed 10 USD minimum and asked the owner to say if they wanted the
same opt-out there. The owner answered:

> yes give buy the dip the same opt out

So both buy-the-dip versions (Explorer and Steady) keep 10 USD as the default minimum per swap, and the customer can
lower it or switch it off, with one line on what share of a small swap goes to fees. Limit fixes and, in the Steady
version, the sale back to the ceiling are always sent; the buy stop at the ceiling minus 2 points does not depend on
the minimum. The numbers shown to customers were simulated with the minimum on: with it off, a small wallet buys more
and pays a bigger share in fees, like the larger wallets the lab tested. The lead updated `docs/app/features.md` (the
buy-the-dip row and the Steady version's customer text and controls). Nothing in `config/` changed.

## Later: other bands get a warning, not a rerun (2026-12-14, in chat)

Asked whether to rerun the bands other than 30% and 50% on NautilusTrader (about 1-1.5M tokens), the owner said:
"no we dont need to run it for every band just warn them".

The lab's reading: for a band other than 30% or 50% the app shows no past numbers and no risk label, only the line
"This setting hasn't been tested. A tighter band trades more often and pays more in fees." No number from the
practice simulator is shown for those bands (hard rule 3: numbers customers see come from NautilusTrader).
Written into `docs/app/features.md`.

Then, the same day: "we should be able to estimate the fees a band would cost and estimate the number of trades".
The lab already had both for every tested band (5%, 10%, 15%, 20%, 30% and 50%, every cap and wallet size, measured
costs, the 10 USD minimum) from hold-mix-fees run 0 on the practice simulator. The warning is replaced by those
estimates, marked as estimates; no worst drop or label is shown for those bands. The lab's reading: this is an
exception to hard rule 3 for these two numbers, which the owner's words ask for; the practice simulator matched
NautilusTrader on all 250,560 runs of the 30% and 50% bands. Written into `docs/app/features.md`, with where each
number comes from and the rule for a band between two tested ones (the next tighter band's numbers).
