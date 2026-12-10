# buy-the-dip-steady: the range the app may offer under Steady

*`risk-officer`, 2026-12-10. A recommendation for the owner on run 0 of
[buy-the-dip-steady](../../research/buy-the-dip-steady/RESULTS.md) (audit: PASS, [AUDIT.md](../../research/buy-the-dip-steady/AUDIT.md)).
Nothing here is in force: no config, doc, plan, code or record was changed. Every number is SCOUTING: the lab's
reference engine, Kraken and Binance prices, train years 2017-2022 only.*

## Summary

1. **By the plan's own rules, nothing may be dropped.** All four ceilings (10, 15, 20, 25% crypto) kept every setting's
   worst two-year fall within Steady's 35%, in all four test pools. The rules' answer is the whole candidate range,
   with the default at 25%.
2. **My recommendation goes further, and is yours to accept or not: offer 10-20% under Steady and leave 25% out for
   now.** At 25% the margin is 3.4 points, and the same days in another order broke 35% in a quarter to a third of the
   two-year windows. At 20% the margin is 9.2 points, and reshuffles broke 35% in 5-7 of 196 windows.
3. **Suggested start:** a 20% ceiling, the 10% / 10% / 10% / 100% ladder, 75% of each buy in BTC.
4. **Keep your fall measure (the worst real fall) as decided,** and show the reshuffled fall next to it in the app text.
5. **Nothing reaches customers yet.** It needs the NautilusTrader rerun with dollar buys, which needs dollar orders in
   that engine first.

## What I did

- Read the plan's sections 9, 12, 13 and 15, RESULTS.md, AUDIT.md and your answers of 2026-12-09.
- Recomputed each ceiling's margins, sales, fees and the 10 USD minimum's effect from run 0's table.
- Measured the reshuffled-history fall at more points than the run did: the default ladder at every ceiling and the
  deepest ladder at 20% and 25%, decision pool, 196 runs each. D3's method: 1,000 reshuffles of each run's own daily
  returns in blocks of about 20 days; the number is the fall exceeded in 1 reshuffle in 20. These are my descriptions,
  not run outputs. Every rerun reproduced its logged fall bit for bit, and the 196 at 25% equal the run's record.
- No validate or test bar, no network. Scripts: `/tmp/claude-0/s/314200414048/scratchpad/dipsteady/risk/r1_tables.py`
  and `r2_mc.py` (the session scratchpad, which a reboot clears).

## 1. The range

**What the rules say.** Section 13 lets the range shrink only to meet the 35% test (worst real fall, every setting,
every start, all four pools). It shrinks from the top ceiling down, and never by dropping ladder values or a split.
AGENTS.md lets me narrow only to meet a risk limit. All four ceilings pass, so **no narrowing is allowed and none is
needed.** Under the rules the range is ceilings 10, 15, 20 and 25%, all 54 ladder settings and BTC at 50% or 75%:
432 combinations. The worst falls rise with the ceiling in every pool, so the top is the riskiest end, as the plan
assumed.

**The numbers behind my recommendation** (decision pool unless said; "default ladder" = Y 10%, Z 10%, X 10%, M 100%):

| Ceiling | Worst real fall, any setting, start or pool (margin to 35%) | Default ladder, worst real fall (all pools) | Default ladder, reshuffled fall: median / largest / windows above 35% (of 196) | Deepest ladder, reshuffled: largest / windows above 35% |
|---|---|---|---|---|
| 10% | 12.4% (+22.6) | 11.4% | 12.6% / 18.3% / 0 | not measured |
| 15% | 19.6% (+15.4) | 18.3% | 19.4% / 27.9% / 0 | not measured |
| 20% | 25.8% (+9.2) | 24.4% | 25.0% / 37.3% / 5 | 38.1% / 7 |
| 25% | 31.6% (+3.4) | 30.3% | 31.1% / 44.6% / 50 | 45.7% / 71 |

- The deepest ladder is Y 10%, Z 20%, X 10%, M 100%. It gave each ceiling's worst real fall.
- The run itself measured the reshuffled fall of each ceiling's single worst run: 14.8%, 24.6%, 35.8% and 33.9%.
- At 25%, 5 of the 54 settings came within 5 points of 35%, and 37 within 10. At 20%, none came within 5 points.
- Doubling costs moved the worst fall by at most 0.3 points, and a 500 USD wallet fell about the same. The threat
  is one event: every binding fall comes from windows holding the 2018 crash.

**My recommendation (beyond the rules; your decision): offer 10%, 15% and 20% under Steady, and do not offer 25%
until two things happen: the NautilusTrader rerun is in, and you have settled which fall measure labels self-directed
tools** (still open for "hold this mix"). Why:
- A 3.4-point margin on one path of history is thin for a "Steady" promise. From 20% to 25% the reshuffled fall goes
  from rare (5 of 196 windows) to common (50 of 196).
- Under a Monte Carlo label (section 13, point 6) 25% would almost surely go. Leaving it out now avoids offering a
  ceiling and then taking it away.
- 20% is not proof against every reading. Judged on the worst window, a Monte Carlo label would fail 20% too
  (largest 37.3%), probably leaving 10-15%. Judged on the median window, all four would pass on the runs measured
  (31.1% at 25%).

What 25% would give up (2017-2022, so boom years flatter it): at the default ladder, the median return over two years
is 46% at 25% against 36% at 20%. The share of the starting cash put to work is 0.83 against 0.57.

If you keep 25%, the plan's rules apply as written: the range is 10-25% and the default is 25%.

## 2. The default

- **If you take 10-20%:** the rules give it directly. Section 13, point 4 says the default is the top of what is left,
  with section 9's ladder at that top. At 20% that ladder is again Y 10%, Z 10%, X 10%, M 100%. It sent the most cash
  (median 0.57 of the starting cash, against 0.52 for the next ladder). Its worst real fall in any pool was 24.4%,
  10.6 points inside 35%.
- **If you keep 25%:** the rules make 25% the default. I would still suggest starting customers at 20%. The default is
  what most people keep, and at 25% the default ladder is tied fourth closest to 35% of the 54. This departs from
  section 9's rule, so it is your call.
- **The split.** The plan does not choose a default split. I recommend 75% BTC. At the 20% default it fell 21.2% at
  worst in the decision pool (21.3% across all four pools), against 23.7% for 50/50 (24.4%). Its reshuffled fall stayed under 35% in all 98 windows (largest 34.7%), while 50/50
  went over in 5 of 98 (largest 37.3%). Customers can still pick 50%.

## 3. The reshuffled-history falls above 35%

The owner chose the worst real fall as the deciding measure (amendment O1). I do not change it. Here are the options.

| Option | For | Against |
|---|---|---|
| A. Keep O1; the app shows only the worst real fall | Simple; pre-registered | Hides that the result rests on one ordering of 2018. At 25%, a quarter of reshuffled windows break 35% |
| B. Narrow on the reshuffled fall | Closest to Steady's budget for our strategies (Monte Carlo 95th percentile) | Changes the measure, which only you can do. Needs a reading (worst or median window) and the reshuffled fall of every combination (the run measured 200 of 162,432). Worst window: probably 10-15%; median window: all four, on the runs measured |
| C. Keep O1 for the label; show the reshuffled fall in the app text | Honest, one sentence, no rule change | Two numbers can confuse; the reshuffled one must also come from the NautilusTrader rerun |

**Recommendation: C, together with taking 25% out (question 1).** If you later label "hold this mix" by a Monte Carlo
measure, apply the same measure here: section 13, point 6 then judges the range again from the top.

## 4. Draft customer wording (DRAFT for the owner; numbers from the scouting run, to be replaced by the NautilusTrader rerun)

> **Buy the dip, Steady version.** When the price of your BTC and ETH mix falls 10% below its highest daily close of
> the past year, this tool buys crypto (75% BTC, 25% ETH) with 10% of your cash. It buys another 10% at each further 10% fall, until all
> of that cash is used. It never lets crypto grow past 20% of your wallet. It stops buying at 18%, and if prices rise
> and lift crypto above 20%, it sells back to 18% at the next daily check.
>
> In tests on 2017-2022 prices, the worst drop of the wallet over any two-year period was 21% with these settings,
> and 26% with any settings at this ceiling. If the same days had come in a worse order, the drop could have reached
> about 35% with these settings, and 38% with the riskiest settings tested.
>
> Because it sells into rises, it sold about once a month (a median of 26 times in two years, and up to 8 times in a
> busy month). Trading fees came to about 0.2% of the wallet a year; we pay the network fee.
>
> Each coin purchase must be at least 10 USD. A smaller one stays in your cash. In a 500 USD wallet, about two in
> three purchases were held back this way, so the tool bought much less.
>
> These results are hypothetical and come from past prices. They do not promise future results, and a future drop can
> be deeper.

Per-ceiling figures for the settings screen (worst drop with any settings / sales in two years at the default ladder,
median / buy swaps held back at 500 USD):
- 10%: 12% / 13 / 87%
- 15%: 20% / 20 / 78%
- 20%: 26% / 26 / 68%

At 10% and 500 USD, nearly 9 in 10 buy swaps stay in cash. The app should say plainly that the tool will barely buy
there.

## 5. Before the app shows any of it

1. **Dollar orders on the Nautilus runner** (`lab-engineer`), with a parity test against `dollars.py`. Until then the
   app shows nothing from this study (plan section 12, hard rule 3).
2. **The NautilusTrader rerun:** same bars, costs and 10 USD minimum; the default and each kept ceiling's deepest
   combination (Y 10%, Z 20%, X 10%, M 100%, 50/50, start C or A); each fall within 1e-6 of the wallet of run 0's; a
   kept ceiling above 35% judged again from the top (section 13, point 6). If you say yes to question 3, it also gives
   the reshuffled falls shown. The full and deep tiers must pass on its commit.
3. **Re-measured costs** before launch (one evening of quotes; routing still open). Costs barely move the falls, but
   the 10 USD minimum rests on gas: check it whenever gas is re-measured.
4. **Your answers below,** then I write the allowed ceilings into the `steady` entry of `config/risk_levels.yaml`
   (your approval, hard rule 10; with its tests and the full and deep tiers). I suggest doing it once, after the rerun
   confirms the range.
5. **Production controls** (the app enforces them; I can't set them): section 13's list stands. That covers BTC, ETH
   and USDC only, one check a day, buys capped at c minus 2 points and 58% per coin, the 10 USD minimum per swap, the
   ceiling sale always sent, and no other sale except Steady's limit fix. I add two:
   - **The sale back to the ceiling must never wait for the customer.** You ruled that ceiling sales are always sent,
     never delayed (O1). So the tool should run on Auto-trade only, or its ceiling sales must skip approval (question 4).
   - **Pause** (proposed): a pause stops everything, as the customer asked. While paused, the app says the tested
     falls do not hold, because crypto can rise past the ceiling. On resume, it shows the sale back and asks before
     sending it, as section 13 already asks at switch-on.
6. **Paper model accounts: not required.** AGENTS.md "Self-directed tool studies" sets no gates and approves nothing;
   the 4-week paper step is for our strategies. I do recommend a short paper check of the production controls once
   the rerun exists (default and deepest combination): that the daily sale back fires, the 10 USD minimum holds swaps
   back, and the router refuses a buy past c minus 2 points. The tool's safety rests on that sale. I'll ask with the
   rerun's results.

## Questions for you

1. **Offer only the 10%, 15% and 20% ceilings under Steady for now, and leave 25% out?** Recommended: yes. If no,
   the plan's rules stand: 10-25%, default 25%.
2. **Suggest a 20% ceiling, the 10% / 10% / 10% / 100% ladder and 75% BTC as the starting settings?** Recommended:
   yes.
3. **Show the reshuffled-history fall next to the worst real fall in the app text?** Recommended: yes. Your measure
   (the worst real fall) still decides the label.
4. **Run this tool on Auto-trade only, so the sale back to the ceiling is never held for approval?** Recommended: yes.
