# Owner answers: what the app offers from buy-the-dip-steady (2026-12-10, in chat)

Written by the lead on 2026-12-10, right after the answer. The exact time of the message is not kept.

## What the lab asked

After `risk-officer`'s review ([2026-12-10-buy-the-dip-steady-range.md](../risk-officer/2026-12-10-buy-the-dip-steady-range.md)),
asked for by the owner on 2026-12-10, on run 0 of
[buy-the-dip-steady](../../research/buy-the-dip-steady/RESULTS.md) (audit: PASS), the lead put four yes/no questions
to the owner in plain words, each with "yes" recommended, and ended with "Yes to all four?":

1. **Offer only the 10%, 15% and 20% crypto limits under Steady, and leave 25% out for now?** The plan's section 13
   rules keep all four (every ceiling fits; the worst two-year falls were 12.4%, 19.6%, 25.8% and 31.6%). Leaving 25%
   out is the owner's choice beyond those rules: its margin is 3.4 points, and the default ladder's reshuffled fall
   went past 35% in 50 of 196 windows at 25% against 5 at 20%. If no, the plan's rules stood: 10-25%, default 25%.
2. **Suggest a 20% limit, 10% buys at each 10% fall (Y 10%, Z 10%, X 10%, M 100%) and 75% BTC as the starting
   settings?** Its worst two-year fall was 21.3% across the four pools, and none of its reshuffled windows went past
   35% (largest 34.7%).
3. **Show customers the reshuffled-history fall next to the real worst fall?** The owner's measure, the worst real
   two-year fall (amendment O1), still decides the label.
4. **Run this tool only on Auto-trade?** The tool's safety rests on the sale back to the limit, which O1 says is
   always sent; with "Approve each trade" it could wait for the customer.

## What the owner said

> "yes to all four"

## What it covers

1. The app offers the Steady version of buy-the-dip with crypto limits of 10%, 15% and 20% only. 25% is left out
   until the NautilusTrader rerun is in and the owner has settled which fall measure labels self-directed tools
   (still open for "hold this mix"). The plan's own range stays as recorded (10-25%, all four fit); this is a
   narrowing for the app by the owner's decision, not by the plan's rules, and no record changes.
2. The suggested start is a 20% ceiling, ladder Y 10%, Z 10%, X 10%, M 100%, 75% BTC. This is section 9's default
   ladder at the top of the offered range; the split is the owner's choice (the plan chose none). Customers can change
   every setting inside the offered range, 50% BTC included.
3. The app text shows the worst real two-year fall and, next to it, the reshuffled-history fall (the same days in
   another order), both from the NautilusTrader rerun. The label is still judged on the worst real fall.
4. The tool runs on Auto-trade only, so the sale back to the ceiling is never held for approval.

Not decided here, and not changed: `config/risk_levels.yaml`. `risk-officer` suggested writing the allowed ceilings
into its `steady` entry once, after the NautilusTrader rerun confirms the range, with the owner's approval then
(AGENTS.md hard rule 10). The customer wording in the review is a draft, to be filled with the rerun's numbers.

Every number here is SCOUTING: the reference engine on the 2017-2022 train years. Nothing reaches customers until
the NautilusTrader rerun, which needs dollar orders in that engine first.
