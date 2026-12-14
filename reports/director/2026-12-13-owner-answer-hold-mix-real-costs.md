# Owner answer: make "hold this mix" release-ready with real fees (2026-12-13, in chat)

Written by the lead. The owner's words are quoted exactly.

## The question

The lead asked whether "hold this mix" goes in the first release, so that its numbers should be redone now with the
measured fees on NautilusTrader (about 2 million tokens), or wait. The reason given: the app's suggested settings, worst
falls and fee figures for the tool come from the reference engine with the placeholder fees, and the measured fees are
about 3 times higher for a 1,000 USD swap (7.05 USD against 2.10 USD).

## The owner's answer

> yea i think we a should because we need to protect fee slippage we should not be trading if its gonna cost too much in fees

So: yes, now, within about 2 million tokens. And a requirement: the tool must not trade when the fees would cost too
much.

## How the lead reads the requirement (defaults, to be pinned in the plan before any result)

1. **The study's own fee test stays and decides.** hold-mix-cap's rule A already refuses any band whose customer fees
   run above 0.25% of the wallet a year (at 1x and 2x costs, every wallet size). Rerun with the measured fees, it moves
   the defaults towards fewer trades wherever the fees are too high. The current defaults (30% band and a cap of 2 up to
   5,000 USD; 50% and a cap of 1 above) are re-decided by the same rules, not kept by default.
2. **A 10 USD minimum per swap, as for buy-the-dip** (owner, 2026-12-09). A rebalance leg under 10 USD is not sent and
   stays where it is. Steady limit fixes are always sent, as in buy-the-dip-steady. With the measured costs a swap's fee
   is about 0.5-0.7% of its size from 100 to 5,000 USD, and rises only for small swaps, where gas dominates: 1.95% at
   10 USD, 1.2% at 20, 0.75% at 50. So the minimum removes the swaps where fees are out of proportion.
3. **No separate per-trade fee cap** beyond the minimum: above 50 USD the fee rate is flat, so a percentage cap would
   only repeat the minimum. The plan may propose one if its review finds a case the minimum misses.

## Cost

The lead's estimate was about 2 million tokens. The 10 USD minimum adds engine work (the rule needs the wallet's value
in USD, on both engines), so the whole job is likely about 2.5 million. The plan is written first, within the 2 million;
the lead asks the owner once, when the plan is ready, about the final estimate and anything the plan needs.

## Later: the plan and its cost (2026-12-13, in chat)

The plan was written as a new study, `research/hold-mix-fees/` (commit `5d41ddf`). The lead told the owner what it does,
its likely result (wallets up to 5,000 USD probably move to the 50% band with a cap of 1) and its cost: about 2.7
million tokens to build and run (range 2.3-3.2 million), above the lead's 2.5 million guess. The lead asked: "OK to go
ahead with building and running it, at about 2.7 million tokens?" The owner answered:

> yes go ahead

## Later: the cheaper way to finish (2026-12-14, in chat)

The build ran over its share of the estimate (the lead's rough count: about 1.5-2 million tokens on the build, plus about
1 million on planning), and the lead offered two ways to finish: the full way (a separate write-up helper and a full
audit, about 3 million for building and running) or a cheaper way (the lead writes RESULTS.md and NAUTILUS.md, and
`backtest-auditor` checks the numbers the app will show rather than every run, about 2.6-2.8 million). The owner chose:

> cheaper way

The code review and its fixes, the full and deep tiers, run 0 and the NautilusTrader rerun stay as PLAN.md section 14
orders them. The audit of section 12.7 still recomputes every app number and the decisions behind it from the logged
runs; it does not re-derive every run.
