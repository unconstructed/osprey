# buy-the-dip-steady: risk check of the NautilusTrader numbers and the customer text

*`risk-officer`, 2026-12-12, on HEAD `937f540`. A check for the owner before sign-off, as amendment N1 point 6 asks.
Nothing here is in force. I changed no config, doc, plan, code or record, and ran no backtest. Every number comes from
[rerun1/summary.json](../../research/buy-the-dip-steady/nautilus/rerun1/summary.json) and `rerun1/runs.csv.gz`
(NautilusTrader, 2017-2022 train prices only).*

## What I did

- Read my review of 2026-12-10, your answers of 2026-12-10, NAUTILUS.md, and the parts of AUDIT.md and PLAN.md I
  needed.
- Checked every number in NAUTILUS.md sections 3 and 4 against `summary.json`, and the ones it lacks against
  `runs.csv.gz`. Scripts: `/tmp/claude-0/s/314200414048/scratchpad/dipsteady/risk/n1_check.py` and `n1_check2.py`
  (session scratchpad).
- **Result:** every number matches. I also found two things the text gets wrong (section 2).

## 1. Do the real-engine numbers change my recommendations? No.

On every run, NautilusTrader gave the same falls as the scouting engine, within 8.1e-11 of the wallet. So each number
behind my 2026-12-10 advice is unchanged:

| | 2026-12-10 (scouting) | Rerun 1 (NautilusTrader) |
|---|---|---|
| Worst real two-year fall, any setting: 10% / 15% / 20% / 25% | 12.4 / 19.6 / 25.8 / 31.6% | 12.4 / 19.6 / 25.8 / 31.6% |
| 20%, reshuffled fall: largest for the default ladder, largest for the deepest ladder, runs above 35% | 37.3%, 38.1%, 5 + 7 | 37.3%, 38.1%, 5 + 7 |
| 25%, runs whose reshuffled fall is above 35% (of 392) | 50 + 71 | 50 + 71 |
| Suggested start: worst real fall, reshuffled fall (largest), runs above 35% | 21.3%, 34.7%, 0 of 98 | 21.3%, 34.7%, 0 of 98 |

- **Range 10/15/20%:** stands. 25% stays out. Your condition for bringing it back was the rerun *and* a decision on
  which fall measure labels self-directed tools. The rerun is in. The fall-measure decision is still open in the
  records I read.
- **Suggested start (20%, Y 10 / Z 10 / X 10 / M 100, 75% BTC):** stands. One caution. Its reshuffled fall, 34.7%, is
  only 0.3 points under 35%, and it was measured at 1x costs only. At 2x costs the real fall rose 0.16 points (21.17%
  to 21.33%), so the text should say "about 35%", not "almost 35%".
- **The reshuffled fall:** keep option C. The real fall decides the label (O1), and the app shows the reshuffled fall
  next to it. The rules don't let me narrow on the reshuffled fall, and I don't propose it.

## 2. The customer text (NAUTILUS.md section 4)

**Accurate to the files:** 21% / 26% / 38%; 26 sales (largest 39); 7 sales and 9 trades in the busiest 30 days; fees
0.23% a year (gas apart, 0.10%); at 500 USD, 69% of swaps and 35% of the money held back; settings lines 12/19/13/87,
20/29/20/78 and 26/38/26/68.

**Two statements are wrong, and one is loose:**
1. **"It never lets crypto grow past 20% of your wallet." Not true.** The check is daily. At 20%, crypto was above 20%
   at a daily close on a median of 26 days in two years, and reached 22.9% at most. The tool then sells back.
2. **"until all of that cash is used" contradicts "stops buying at 18%".** The 18% cap stops buying long before the
   cash runs out.
3. **"could have reached almost 35%" reads as a maximum. It is not one.** The figure is the drop that 1 reshuffle in
   20 matched or exceeded, in the worst two-year period. Deeper reshuffles exist.

**Things a customer must be told that the text leaves out:** the limit covers crypto held before the tool; what
switching on with more than 20% does; Auto-trade only; 2017-2022 prices only.

**Replacement text** (all four paragraphs. The fees paragraph is unchanged. Everything stays inside your answers):

> **Buy the dip, Steady version.** When the price of your BTC and ETH mix falls 10% below its highest daily close of
> the past year, this tool buys crypto (75% BTC, 25% ETH) with 10% of your cash. It buys another 10% at each further
> 10% fall. It stops buying when crypto reaches 18% of your wallet, so it may not use all of that cash. Once prices are
> back at their high, it starts again.
>
> The 20% limit counts all the crypto in your wallet, including coins you held before. At each daily check, if rising
> prices have lifted crypto above 20%, it sells back to 18%. So crypto can sit a little above 20% for a day: in our
> tests it reached about 23% at most. If your crypto is above 20% when you turn the tool on, the app shows the sale
> back to 18% and asks you to confirm it first. The tool runs only with Auto-trade, so these sales never wait for your
> approval.
>
> In tests on 2017-2022 prices only, the worst drop of the wallet over any two-year period was 21% with these
> settings, and 26% with any settings offered at this limit. We also replayed each period with its days in random
> orders. In the worst period, 1 replay in 20 dropped about 35% or more with these settings, and 38% or more with the
> riskiest settings offered.
>
> Because it sells into rises, it sold about once a month (a median of 26 times in two years, and up to 7 times in a
> busy month; up to 9 trades, buys and sales together). Trading fees came to about 0.2% of the wallet a year; we pay
> the network fee.
>
> Each coin purchase must be at least 10 USD. A smaller one stays in your cash. In a 500 USD wallet, about 7 in 10
> purchases were held back this way, about a third of the money it meant to spend, so the tool bought less.
>
> These results are hypothetical and come from past prices. They do not promise future results, and a future drop can
> be deeper.

**Settings screen:** keep the three lines. Replace the heading and the 10% note with:

> Worst two-year drop, any settings offered / 1-in-20 drop with the days reshuffled, riskiest settings offered / sales
> back to the limit in two years, median / purchases held back in a 500 USD wallet:
> - 10%: 12% / 19% / 13 / 87%
> - 15%: 20% / 29% / 20 / 78%
> - 20%: 26% / 38% / 26 / 68%
>
> At 10% in a 500 USD wallet, about 9 in 10 purchases are too small and stay in cash. Over two years the tool spent a
> median of about 60 USD.

(Checked: 57.9 USD median, with 68% of the money held back.)

**If a pause also stops the sales back** (my 12-10 proposal; not yet decided), add: "While the tool is paused it does
not sell either, so crypto can rise past the limit and the drops above no longer apply."

## 3. What the config should hold (a proposal for your written approval; not written)

**Add to the `steady` entry of `config/risk_levels.yaml`:**

```yaml
  # The self-directed buy-the-dip tool, Steady version (research/buy-the-dip-steady; owner, 2026-12-10;
  # NautilusTrader rerun N1 rerun 1, 2026-12-12). Crypto ceilings the customer may pick, % of the wallet. Buys stop
  # this many points below the ceiling; above the ceiling at a daily check the tool sells back to that level
  # (always sent; Auto-trade only). 25 fits the plan's test (31.6%) but is not offered (owner, 2026-12-10).
  dip_steady_ceiling_pct_choices: [10, 15, 20]
  dip_steady_ceiling_pct_default: 20
  dip_steady_buy_stop_below_ceiling_pts: 2
  # Fall measure for this tool (amendment O1): the worst real 24-month fall, judged against
  # max_drawdown_budget_pct above. Not the Monte Carlo 95th percentile that budget names for our strategies.
  dip_steady_fall_measure: worst_real_24_month
```

**The export** (`exports/buy-the-dip-steady/config.yaml`, written after the owner approves launch). It holds each
setting's default and its allowed values:
- ceiling 20 (10, 15, 20)
- Y 10 (10, 20, 30)
- Z 10 (5, 10, 20)
- X 10 (10, 25)
- M 100 (25, 50, 100)
- BTC share 75 (50, 75)

These values are fixed and the customer cannot change them: the buy stop 2 points below the ceiling, the 10 USD
minimum, the trim reading, and Auto-trade only. The export also records:
- the Steady limits as read, with the file's SHA-256;
- BTC, ETH and USDC only;
- for each ceiling, the worst real fall and the reshuffled fall above;
- code `a76cefa`, snapshot `6914f1d7a5c206c8`, `runs.csv.gz` SHA-256 `07f824ef…`, config hash `565f8706…`, no model.

Two limits on that record. The worst real falls of the 52 ladders that were not rerun come from run 0's table (the
reference engine; the match covers them). The reshuffled fall exists for the two rerun ladders only.

**Before the app shows the tool:**
1. You accept this check and the text (N1 point 6).
2. Your written OK for the YAML. I then write it in one commit, with the tests it breaks fixed using the "stand-ins for
   recorded state" pattern, and the full and deep tiers passing. As with #55 and #81, this moves the config hash of
   studies that hash that file.
3. The lead records what the app offers and its text in `docs/app/` (AGENTS.md, self-directed tools).
4. **The app enforces these production controls.** I can't set them.
   - Assets and checks: BTC, ETH and USDC only; one check a day.
   - Buys: capped at the ceiling minus 2 points and at 58% per coin; at least 10 USD a swap.
   - Sales: the sale back to the ceiling is always sent, on Auto-trade only; no other sale except Steady's limit fix.
   - Switch-on above the ceiling: the app shows the sale back and asks before sending it.
   - Settings: only the tested values. The text says "any settings offered", so nothing else may be offered.
   - Pause: what it does still needs a decision.
5. **Re-measure costs before launch** (one evening of quotes; the routing is still open). Then check the 10 USD
   minimum against the new gas (TESTING.md #98). Costs barely move the falls, but they do move the 500 USD lines.
6. The paper check in question 3.

## Questions for you

1. **Use the customer text with my changes in section 2?** Recommended: yes. Two statements in the current draft are
   wrong.
2. **Write the three ceilings, the 20% default and the fall measure into `config/risk_levels.yaml` as drafted in
   section 3, with its tests?** Recommended: yes.
3. **Before launch, run the tool on a paper account at the suggested start, and have the app replay a past crash?** The
   replay would show three things working: the daily sale back, the 10 USD minimum, and the router refusing a buy past
   18%. Recommended: yes. The tool's safety rests on that sale.
