# guard-mix-exam: results

**Verdict: FAILS at look 1 (2015-2019). The exam stops here; look 2 (2020 on) was not run, as the owner decided before the look.**

Run once on 2026-12-15, commit `4a38a72` (plan frozen, owner approved the looks in this session). Rule: S3's frozen setting
(drop 5.06%, move 98.2%, lookback 275 days, band 2.66%), 60/40 mix, run on NautilusTrader from 1976 with stock costs on.

| 2015-2019 | Guard (rule) | Plain 60/40 (B1) |
|---|---|---|
| Return a year | 5.07% | 7.49% |
| Sharpe | 0.80 | 0.90 (B2 0.93) |
| Worst fall | 10.2% | 13.0% (B2 10.5%) |
| 2018 Q4 fall | 6.0% | 12.8% |

- **V-a fails:** 2.4 points a year behind the plain mix (the limit is 1 point).
- **V-b fails:** lower Sharpe than both benchmarks.
- **V-c holds:** worst fall within the Balanced budget (Monte Carlo 95th percentile 16.4%, budget 30%).
- **V-d holds:** 3 sales, 3 buy-backs, none re-sold within 30 days.
- **V-e fails:** with costs doubled, the return and Sharpe still trail (5.0% vs 7.5%; 0.79 vs 0.90).

In plain words: the guard did soften the falls (2018's drop roughly halved), but it sat out about 23% of the time and
missed too much of the climb. In a calm, rising market that cost more than the protection was worth. Records:
`look1.json`, `RUNLOG.jsonl`. The 2015-2019 years are now spent for this rule; 2020 on stays unread.
