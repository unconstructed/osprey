# hold-mix-fees (COMPLETE: run 0, NautilusTrader rerun, audit PASS, owner's decisions 2026-12-14)

The follow-up of [hold-mix-cap](../hold-mix-cap/README.md) that makes the "hold this mix" tool release-ready (owner, 2026-12-13, [record](../../reports/director/2026-12-13-owner-answer-hold-mix-real-costs.md)). It reruns hold-mix-cap's grid with the measured fees and a 10 USD minimum per swap (a smaller swap is not sent; Steady limit fixes always are), decides the defaults by wallet size again with hold-mix-cap's own rules and thresholds, and reruns on NautilusTrader every run behind a number the app shows (amendment N1). Train years 2017-2022 only (closes up to 2023-01-01 00:00 UTC); validate and test stay unread. Validate-window looks: 0.
The pre-registration, written before any code or result, is [PLAN.md](PLAN.md). Real runs will be logged in `RUNLOG.jsonl` (run 0) and `nautilus/RUNLOG.jsonl` (the rerun), with results in `RESULTS.md` and `nautilus/NAUTILUS.md`.

**Status 2026-12-14.** Run 0 (reference engine, `cd4787e`): 1,121,472 runs, 0 failed ([RESULTS.md](RESULTS.md)). N1
rerun 0 (NautilusTrader, `ecf6365`): 250,560 pairs, all matched ([nautilus/NAUTILUS.md](nautilus/NAUTILUS.md)).
Audit: PASS for the runs and the app's numbers, nine wording fixes applied ([AUDIT.md](AUDIT.md)). `risk-officer`'s
check: [reports/risk-officer/2026-12-14-hold-mix-fees-check.md](../../reports/risk-officer/2026-12-14-hold-mix-fees-check.md).
The defaults moved: 50% with a cap of 1 for every wallet size, meeting the 0.25% fee limit at measured costs, not with
costs doubled. Owner (2026-12-14, [record](../../reports/director/2026-12-14-owner-answers-hold-mix-fees.md)): that
default; any band and cap for customers, with a short risk line; no swap under 10 USD unless the customer switches the
minimum off; the reshuffled fall shown; 20% crypto / 25% BTC under Balanced or Bold. Before launch: re-measured costs
and a NautilusTrader rerun of the default, and of any band other than 30% or 50% before the app shows its numbers.
Validate-window looks: 0.
