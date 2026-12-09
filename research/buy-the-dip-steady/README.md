# buy-the-dip-steady

A Steady version of the buy-the-dip tool: the same dip ladder ("when crypto falls Y% from its highest price of the
past year, buy crypto with X% of my cash, and another X% at each further fall of Z%, until at most M% of my cash is
used"), plus a crypto ceiling c: buys stop 2 points below c, and, as the plan recommends, a rise above c is sold back
to 2 points below it at the next daily check. Every buy follows the app's 10 USD minimum per swap (each coin's swap at a
check, all pieces added up). The study asks which ceilings (10%, 15%, 20% or 25% crypto) keep the wallet's worst fall
in any two-year period within Steady's 35% over 2017-2022, for every setting a customer can pick, on Kraken and Binance
prices, at double costs and with a 500 USD wallet; and it picks a suggested setting at the highest such ceiling. It
claims no edge.

- **Status 2026-12-09: plan written and revised after two plan reviews, not run.** [PLAN.md](PLAN.md) is a
  pre-registration by `quant-researcher`, reviewed and committed by the lead on 2026-12-09. `risk-officer` and
  `backtest-auditor` both found it ready after fixes; the fixes are in (PLAN.md section 16). `risk-officer` set the
  candidate allowed range (PLAN.md section 13). No code, no run and no market bar exist for this study.
- **Why:** the owner's answer of 2026-12-09, question 3
  ([record](../../reports/director/2026-12-09-owner-answers-buy-the-dip-risk.md)), after `risk-officer`'s review
  ([2026-12-08](../../reports/risk-officer/2026-12-08-buy-the-dip-steady-fit.md)) found buy-the-dip's bad-case fall
  about twice Steady's budget.
- **2026-12-09: the owner said yes to all three questions** (sell back to the ceiling; judge the worst two-year fall;
  ceiling sales always sent) and OK'd step 2 at about 3.5 million tokens
  ([record](../../reports/director/2026-12-09-owner-answers-buy-the-dip-steady-plan.md)); recorded as amendment O1.
- **2026-12-09, the build:** `lab/runner/dipsteady.py`, `run.py` and their tests (61 and 116), two code reviews and
  two fix checks on synthetic data (TESTING.md #99-#102). One plan conflict settled by amendment B1; the timing
  recorded as amendment A1 (125.0 CPU-minutes, under the 240 limit).
- **Next:** the test tiers on the commit, run 0 on the train years, the write-up and one audit.
- **Builds on:** [buy-the-dip](../buy-the-dip/README.md) (its plan, amendment R3's dollar buys, runs 0 and 1) and
  hold-mix-cap's falls ([RISK.md](../hold-mix-cap/RISK.md)). The engines `lab/runner/dipbuy.py` and
  `lab/runner/dollars.py` are not edited; this study gets its own `lab/runner/dipsteady.py` and `run.py`.
- **Scouting only:** the reference engine on the 2017-2022 train years. Nothing reaches the app, the Steady label
  included, until it is rerun on NautilusTrader (PLAN.md section 12 says what that rerun must show).
- Validate-window looks used: 0 (none planned). The test window is never read.
