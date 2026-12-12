# buy-the-dip-steady

A Steady version of the buy-the-dip tool: the same dip ladder ("when crypto falls Y% from its highest price of the
past year, buy crypto with X% of my cash, and another X% at each further fall of Z%, until at most M% of my cash is
used"), plus a crypto ceiling c: buys stop 2 points below c, and, as the plan recommends, a rise above c is sold back
to 2 points below it at the next daily check. Every buy follows the app's 10 USD minimum per swap (each coin's swap at a
check, all pieces added up). The study asks which ceilings (10%, 15%, 20% or 25% crypto) keep the wallet's worst fall
in any two-year period within Steady's 35% over 2017-2022, for every setting a customer can pick, on Kraken and Binance
prices, at double costs and with a 500 USD wallet; and it picks a suggested setting at the highest such ceiling. It
claims no edge.

- **Status 2026-12-12: rerun on NautilusTrader complete and audited (PASS, [nautilus/AUDIT.md](nautilus/AUDIT.md)).** Amendment N1's rerun 1 ran 6,114 runs on
  the NautilusTrader dollar runner, each paired with a fresh reference run: every pair inside the match rule (largest
  F gap 8.1e-11), so the numbers equal run 0's. Worst real fall at 10/15/20/25%: 12.4/19.6/25.8/31.6%, every ceiling
  fits; at the suggested start 21.3%, reshuffled at most 34.7%. Rerun 0 stopped on a fee check (TESTING.md #107) with
  no number reported. Write-up: [nautilus/NAUTILUS.md](nautilus/NAUTILUS.md); nothing reaches the app before
  `risk-officer`'s check and the owner's OK.
- **Status 2026-12-10: run 0 complete, written up and audited (PASS; below).** The plan: [PLAN.md](PLAN.md) is a
  pre-registration by `quant-researcher`, reviewed and committed by the lead on 2026-12-09. `risk-officer` and
  `backtest-auditor` both found it ready after fixes; the fixes are in (PLAN.md section 16). `risk-officer` set the
  candidate allowed range (PLAN.md section 13). That was before any code, run or market bar.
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
- **2026-12-09, run 0 (complete):** on `38ada55`, after the full tier (3928 passed, 100% branch coverage), the deep tier (3910 passed) and ruff passed on that commit. 291,008 runs on the train years, 0 failed, 50 minutes. Every ceiling, 10%, 15%, 20% and 25% crypto, fits Steady's 35% in all four fit pools; the worst two-year fall at 25% is 31.6% (Kraken, double costs). Headline ceiling 0.25, default (Y, Z, X, M) = (0.10, 0.10, 0.10, 1.00), both ROBUST. The 'stop buying only' reading fails every ceiling (a description). Records: [decision.json](decision.json), [summary.csv](summary.csv), [runs.csv.gz](runs.csv.gz), [RUNLOG.jsonl](RUNLOG.jsonl).
- **2026-12-10, the write-up and audit** (the lean version, at the owner's OK): [RESULTS.md](RESULTS.md) and
  [AUDIT.md](AUDIT.md). The run PASS, the decision PASS (recomputed independently; 59 runs rerun bit for bit),
  RESULTS.md PASS after 18 small fixes, all applied. Cautions: the 25% ceiling has 3.4 points of room on the real
  path, and the default's Monte Carlo fall is above 35% in 9 to 16 of 49 windows per start (a description).
- **For the app (owner, 2026-12-10):** `risk-officer`'s review ([2026-12-10](../../reports/risk-officer/2026-12-10-buy-the-dip-steady-range.md)) and the owner's answers
  ([record](../../reports/director/2026-12-10-owner-answers-buy-the-dip-steady-range.md)): offer the 10%, 15% and 20%
  ceilings only (25% left out for now, beyond the plan's rules, which keep all four); suggested start 20%, ladder
  10/10/10/100, 75% BTC; the reshuffled fall shown next to the worst real fall; Auto-trade only. The plan's records
  are unchanged.
- **Next:** before the app shows any number, a NautilusTrader rerun, which needs dollar orders in that engine first.
- **Builds on:** [buy-the-dip](../buy-the-dip/README.md) (its plan, amendment R3's dollar buys, runs 0 and 1) and
  hold-mix-cap's falls ([RISK.md](../hold-mix-cap/RISK.md)). The engines `lab/runner/dipbuy.py` and
  `lab/runner/dollars.py` are not edited; this study gets its own `lab/runner/dipsteady.py` and `run.py`.
- **Scouting only:** the reference engine on the 2017-2022 train years. Nothing reaches the app, the Steady label
  included, until it is rerun on NautilusTrader (PLAN.md section 12 says what that rerun must show).
- Validate-window looks used: 0 (none planned). The test window is never read.
