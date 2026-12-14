# Owner OK: write Cash-first and Explorer into the settings file; redo protect-gains (2026-12-14, in chat)

Asked: "Should I write Cash-first and Explorer into the risk settings file now (about 200,000 tokens), and then
start 'protect my gains' (about 1-1.5 million tokens)?" The owner said: "yes do both".

## 1. The two levels

- `config/risk_levels.yaml` gains `cash_first` and `explorer`, from the owner's answers of 2026-11-25
  (`reports/risk-officer/2026-11-25-new-risk-levels.md` section 7): Cash-first 90% cash floor, at most 5% per coin,
  the lab's margin 1 point at this level (about 8% crypto), interim budget 25%; Explorer interim budget 90%, a
  stop-loss required at Explorer only.
- This goes ahead before the TESTING.md 5.4 mutation work that AGENTS.md said it waits for: the owner's "yes" lifts
  that wait for these two entries.
- Still open from that proposal (section 6, questions 3 and 5-8): the 10-point spacing between budgets, the caps for
  tokens other than BTC and ETH, the hold-this-mix limit at Cash-first, the label rule, the Explorer vetting.

## 2. protect-gains

The owner was first told it would take about a day because NautilusTrader would need the sell-to-cash brake. A check
the same day showed `nautilus_portfolio.run(protect.protect, ...)` already runs the brake (two busy synthetic runs:
the same stops and orders as the reference, columns within 1.03e-11). The work is therefore: redo the study with the
measured costs and the hold-this-mix default of 2026-12-14 (50% band, at most once a month), then rerun the app's
numbers on NautilusTrader and audit them. Estimate given: about 1-1.5 million tokens.

## Later: the overrun, and "keep going" (2026-12-14, in chat)

The plan step (amendment R5 and N1, `e2bf573`) used about 0.86 million tokens, and the lead put the whole job at
about 3-4 million, well past the 1-1.5 million given. The lead paused and recommended leaving the brake out of the
first release (run 0's cost and whipsaws, V1's failure, fees 3x the placeholders), with a cheaper version (the practice
simulator only, shown as estimates, about 0.7-1 million more) and the full version (about 2-3 million more) as the
alternatives. The owner said: "ok keep going, let me know when it's done".

The lab's reading: keep going with the plan as written (the full version: amendment run 1, then N1 on
NautilusTrader, then a lean audit), about 2-3 million tokens more.

## Later: left out of the first release (2026-12-14, in chat)

After "keep going", the build started (amendment run 1's script and the NautilusTrader rerun). The owner then said:
"You can leave it out but how will users protect their gains?". The lab's reading: "protect my gains" is left out of
the first release, as the lead had recommended. The build was stopped at once; no file of it had been written. The
plan (R5 and N1, `e2bf573`) stays committed for later. The owner's question is answered in chat.

## Later: a drop alert and Move to cash instead (2026-12-14, in chat)

Asked "Should I add a drop alert and a one-tap 'Move to cash' button to the app plan in place of the automatic
brake?", the owner said: "Yes". Written into `docs/app/features.md`: Move to cash (Account, phase 1: one tap sells
every coin to USDC, shows the fees first and pauses the customer's strategies, own rules and hold-this-mix so nothing
buys straight back) and the drop alert (Notifications, phase 1: the customer picks X, suggested 15%; it never trades).
The lab's readings: the pause on Move to cash, the suggested 15%, and the high counted from when the alert is
switched on, adjusted for cash in and out. Neither feature trades by itself, so no study is needed.
