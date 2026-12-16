# Research backlog (stocks)

Parked by the owner on 2026-12-16: "we are done researching for now". The app launches for alpha with the five
plain stock mixes merged on 2026-12-16 (lab PR #5, app PR #43). Research continues in the background as a
continuous-improvement loop and **never blocks the launch**. The `research-steward` agent
(`.claude/agents/research-steward.md`) works through this list, one item at a time, and comes back with plain-words
suggestions. The owner decides each one.

Status: OPEN (not started), PARKED (waiting for an owner decision), DONE.

## 0. Before acting: check the stock-mixes status against GitHub (owner, 2026-12-16)

The owner saw a contradiction between two sessions' reports and asked for this check first. Facts as checked on
GitHub on 2026-12-16:
- PR #5 (merged) ends at `776b5ca`: the studies and the five mixes on 1990-2026 data.
- The real-fund rerun (`lab/data/funds.py`, `research/stock-mixes/run_funds.py`, RESULTS.md section C,
  `summary_funds.json`, `tests/test_stock_funds.py`) is **finished** but sits only on `claude/trend-switch-stocks`
  at `e966d33`, three commits ahead of the main branch. It is in no PR and not on the main branch.
- Open decision: four of the five mixes are past their bad-stretch budget on real funds (keep, step down, or change
  the budgets). That is item 1.
- The Tiingo key is saved in the Default environment's network settings.

Where an earlier report differed:
- The coordinating session called these results "unfinished". They are finished; only the decision is open.
- Its line "all the studies and results are saved" did not say that the real-fund rerun is on a branch, not on the
  main branch.

## 1. Real-fund check of the five mixes: PARKED, owner decision needed (most urgent)

**What happened:** the five mixes were sized on stand-in data: Treasury-rate bonds and developed-ex-US stocks,
1990-2026. A rerun on real fund prices (Tiingo SPY, VEU then VXUS, BND, BIL, 2007-05 to 2026-12) found four levels
past their drawdown budget on the bad-stretch measure (Monte Carlo 1 in 20):

| Level | Budget | Bad stretch, real funds | Bad stretch, stand-ins |
|---|---|---|---|
| Cash-first | 10% | 9.6% | 8.9% |
| Steady | 20% | 23.2% | 19.5% |
| Balanced | 30% | 32.8% | 26.9% |
| Bold | 40% | 44.7% | 37.9% |
| Explorer | 50% | 50.4% | 44.8% |

Every real fall (2008-09, 2020, 2022) stayed within its budget. The main cause is bonds: BND gained about 7% in
2008, against about 20% for the Treasury stand-in.

**Where it is:** `research/stock-mixes/RESULTS.md` section C, on branch `claude/trend-switch-stocks` (commits
13c29d7, 08a1079 and e966d33; **not merged**). Nothing was changed in the app.

**The owner's choice (not made yet):**
- (a) Step each mix down a notch (less stock) until it fits on real funds.
- (b) Keep the mixes and raise the budgets.
- (c) Judge the mixes by their real falls instead of the bad-stretch measure.

The steward's suggestion was (a): customers hold the real funds, and the goal is protection from big dips.

**Then:** the app's card figures still come from the stand-in data. Once the owner chooses, switch them to real-fund
figures (an app change in `unconstructed/osprey-platform`, with its own PR).

## 2. Final drawdown budgets: OPEN, owner decision

The stock budgets (10/20/30/40/50%) are placeholders. Show the owner, per level, how much yearly return each budget
costs, then ask them to set the real ones. Do this together with item 1.

## 3. Emerging markets: OPEN

VXUS holds emerging markets; the international stand-in (French developed ex-US, from 1990) does not. Find a free
series, or use real VXUS/VEU history (from 2007), and measure the difference.

## 4. The 70/30 US/international split: OPEN

The app's split of the stock part was taken as given and never tested. Test a small pre-registered set of splits.

## 5. Bond duration and 2022: OPEN

A BND-like, shorter-duration bond series in place of the 10-year Treasury stand-in for the long history. Partly
covered by item 1's real-fund run.

## 6. Taxes and measured costs: OPEN

- The after-tax view of rebalancing sales for taxable accounts.
- Replace the placeholder stock costs (`config/costs_stocks.yaml`) with measured ones (data-engineer).

## 7. Gain protection, a new idea: OPEN, low priority

Nothing passed. The trend switch (S1), the drop guards (S2, S3) and the one-time exam of the 60/40 guard all
failed: `research/trend-switch-stocks`, `drop-guard-stocks`, `guard-mix-stocks` and `guard-mix-exam`.

**Every year to 2026 has now been read.** A new idea needs fresh evidence:
- data from 2027 on, as it arrives (forward or paper test, pre-registered now); or
- an independent market that was not looked at (for example, international stocks), pre-registered first.

Ideas noted, not tested on stocks: volatility targeting; a banded or monthly trend switch on a lower-stock mix.

## 8. Satellite strategies: OPEN, needs the owner's OK for paid data

Phase-0 study S6+ (single-stock momentum, quality, value, low volatility) needs a survivorship-free dataset, which
costs money (AGENTS.md hard rule 10).

## Ideas from outside sources (owner, 2026-12-16)

The `research-steward` adds ideas here from its scouting of reputable sources. An idea listed here is not evidence
and is not tested. It becomes a numbered item only when the owner picks it.

Each idea gets:
- **Name and one-line idea.**
- **Source:** authors, title, year and link; peer-reviewed or working paper.
- **What it claims:** the effect, the market and the years.
- **Evidence quality:** replicated by others? Out of sample, or after publication? How many years and markets?
- **Fit for Osprey:** spot only, which risk level, trades a year, costs and taxes, data we could get free.
- **Why it might fail.**
- **Rough cost to test** in tokens, and whether it needs fresh data (every year to 2026 has been read).

(None yet.)

**Scouting round 1 (2026-12-16): blocked, no idea recorded.** WebSearch worked, but every WebFetch was refused
by this environment's network (DNS lookup refused for the host), and direct downloads got HTTP 403 from the proxy.
The rule is to record ideas only from pages actually opened, so nothing above was added. Hosts refused:
`www.nber.org`, `papers.ssrn.com`, `www.lehigh.edu`, `corporate.vanguard.com`, `dspace.mit.edu`, `repub.eur.nl`,
`www.aqr.com`, `www.aaii.com`, `www.msci.com`.

Leads to open next round. These are search hits only: they are not cited and nothing is claimed for them.
- Volatility scaling of the stock part: Moreira and Muir (NBER w22208), checked against Cederburg, O'Doherty, Wang
  and Yan (JFE 2020). Overlaps vol-steady and downvol-steady (crypto, NO EDGE) and backlog item 7.
- Threshold rebalancing bands, for few trades and low taxes: Vanguard's rebalancing research. Relevant to the live
  mixes' 5-point band.
- Tax-loss harvesting for taxable accounts: Chaudhuri, Burnham and Lo (FAJ 2020; open copy on MIT DSpace).
  Relevant to item 6.
- Low-volatility stocks as an index fund: Blitz and van Vliet (2007) and its 2020 follow-up.
- Gold as a diversifier: Erb and Harvey, "The Golden Dilemma" (NBER w18706).
- Trend following over a century: Hurst, Ooi and Pedersen (AQR). Overlaps S1 and the drop guards, which failed.

## Not research, for reference

- App follow-ups: `docs/stocks-plan.md` in `unconstructed/osprey-platform` (sections 10-12).
- Crypto lab open work: README.md and TESTING.md (milestone 0, 5.4-5.5).
