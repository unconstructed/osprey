# buy-the-dip

The owner's dip ladder, a self-directed template for the app: "when crypto falls Y% from its recent high, buy crypto
with X% of my cash, and buy another X% at each further fall of Z%, until at most M% of my cash is used". The study
picks a suggested starting setting of X, Y, Z and M by rules fixed in advance, and measures how it compares with
a monthly schedule of the ladder's own total and with buying that total at once (both cut at the Steady limits). It
claims no edge.

- Plan: [PLAN.md](PLAN.md), the pre-registration (2026-11-24), modelled on protect-gains' plan.
- Status 2026-11-24: **run 0 done** ([RESULTS.md](RESULTS.md)). The rules picked a default of Y 30%, Z 10%, X 25%,
  M 100% ("when crypto falls 30% from its highest close of the past year, buy with 25% of my cash, and another 25% at
  each further 10% fall, up to all of it"), labelled **NOT ROBUST**: on Binance, and on Kraken without the windows that
  touch 2017, no setting passes, and the pick passes its bad-case test at all four start wallets, but only just (its narrowest margin is 0.08 of
  a point, on the worst fall at start D; [RESULTS.md](RESULTS.md)). Against
  a monthly schedule of the same total it was close to a coin flip (ahead in 43-51% of two-year windows, by start
  wallet). Its bad-case fall was about 70% of the wallet, twice the Steady budget (shown, not enforced). Audit: PASS
  ([AUDIT.md](AUDIT.md)). Validate-window looks used: 0 (none planned). The test window is never read.
- History: plan committed with amendments R1 (`risk-officer` confirmed the allowed range and tightened the caps rule)
  and R2 (readings settled after the build's code review). Built and reviewed: `lab/runner/dipbuy.py`,
  [run.py](run.py), `tests/test_dipbuy.py` and `tests/test_dipbuy_run.py` (TESTING.md #71, #72, #74). A1 (36.1
  CPU-minutes) on commit `7d582ef`; run 0 on `e62233e` (90,628 runs, none failed).
- Status 2026-12-08: **amendment run 1 done and audited** ([run1/RESULTS.md](run1/RESULTS.md); audit: PASS for the
  run and its decision, [run1/AUDIT.md](run1/AUDIT.md), with the write-up corrected by its findings 1-5). Every buy
  is now a dollar order that never sells (amendment R3), and the costs are the measured ones, so run 1 differs from
  run 0 in two things at once. The rules picked the same default, Y 30%, Z 10%, X 25%, M 100%, with the same label,
  **NOT ROBUST**: on Binance, and on Kraken without the windows that touch 2017, no setting passes, and the pick
  passes its bad-case test at all four start wallets, but only just (its narrowest margin is 0.10 of a point, on the
  worst fall at start D). Against the capped monthly schedule it was again close to a coin flip (ahead in 93 of 196 runs:
  49 overlapping two-year windows × 4 start wallets; 43-51% by start wallet). Its bad-case fall was about 65-72% of
  the wallet, twice the Steady budget (shown, not enforced), and its fees about three times run 0's (0.21-0.36% of
  the wallet a year, at the measured costs). Every buy passed R3's checks, so no buy sold; legs too small to pay
  their own cost stayed in cash in 208 runs (33 USD in all). The Steady limit fix still sells crypto when a rise
  pushes the wallet past the limits (a median 14-18 times in two years at the default). 90,628 runs, none failed, on
  commit `c7cd497`. SCOUTING. Validate-window looks used: 0.
- Owner's answers, 2026-12-08 ([record](../../reports/director/2026-12-08-owner-answers-buy-the-dip-run1.md)):
  run 1 is the reported result, with no third run; `risk-officer` reviews whether the template belongs at Steady
  (its bad case is about twice Steady's budget); the app gets a minimum buy size, its value to be proposed by
  `risk-officer` (QA finding Q14).
- Owner's answers, 2026-12-09 ([record](../../reports/director/2026-12-09-owner-answers-buy-the-dip-risk.md)), after `risk-officer`'s
  [review](../../reports/risk-officer/2026-12-08-buy-the-dip-steady-fit.md): the template is not a Steady tool (no setting
  kept its bad-case fall within 35%); it is shown under the level its past fall fits, on run 1's numbers only
  Explorer; a Steady version that stops buying at about 20% crypto is to be pre-registered as a new study
  (token estimate first); the app's minimum buy size is 10 USD per swap (`docs/app/features.md`).
- R3 (2026-12-07): QA finding Q6 showed that a ladder buy, a target-weight order filled at the next open, could
  sell a coin or spend more than its piece. The owner decided
  that a buy spends dollars and never sells, and approved the engine change and a rerun the same day
  ([the dated record](../../reports/director/2026-12-07-owner-ok-buy-the-dip-r3.md)). PLAN.md
  section 12, amendment R3: every buy is a dollar order (`lab/runner/dollars.py`), with new checks on every run
  (TESTING.md #91-#93; the build's review and its fixes, 2026-12-08: #94; the fix check, 2026-12-08: #95). Amendment run 1 reads the catalog R3 pins (snapshot `6914f1d7a5c206c8`) and the measured
  costs now in `config/costs.yaml`, so it differs from run 0 in both the order type and the costs. A1 for run 1:
  26.0-28.9 CPU-minutes. Run 0's results above stay on record, unchanged.
- The committed record: run 0's [runs.csv](runs.csv) (one row per run), [decision.json](decision.json) and
  [RUNLOG.jsonl](RUNLOG.jsonl) (every run's lines). Amendment run k's tracked copies go to `run<k>/` in this folder.
- Every number it produces is SCOUTING (a reference engine; run 0 on placeholder costs, run 1 on the measured
  costs), not NautilusTrader.
