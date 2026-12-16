# Owner answer: "Size the plain mixes" (2026-12-15)

Relayed by the session that started the stock work (cross-session message, 2026-12-15), after the guard-mix exam
failed look 1 (research/guard-mix-exam/RESULTS.md). Recorded here; no work starts until the owner confirms in the
working session (a relayed approval is not enough to act on).

**Decision:** run phase-0 S3 (osprey-stock-mixes) with no gain-protection layer. For each level (Cash-first, Steady,
Balanced, Bold, Explorer) find the plain mix of the core funds, fixed shares rebalanced on a schedule, whose worst falls
fit the level's budget in `config/risk_levels_stocks.yaml` (placeholders 10/20/30/40/50%). Report per level: the shares;
the Monte Carlo 95th-percentile worst fall; the actual fall in 1987, 2000-02, 2008-09, 2020 and 2022 (2022 matters
most: bonds fell with stocks); return and Sharpe with costs on and doubled; rebalance trades a year; the card figures.
Lean: no timing rules, a small pre-registered set of choices.

**Open questions for the owner** (asked in the working session):
1. Size on 1976-2019 and check 2020-on once, or include 2020-on in the sizing.
2. Placeholder budgets as real, or show what each budget costs.
3. Rebalance monthly or by a drift band.
Added by the working session: 4. Bonds. The lab holds no bond fund prices, only FRED's daily 10-year and 5-year
Treasury yields (1976 on, already in the snapshot). A bond fund's return can be rebuilt from those yields (a standard
textbook approximation), or bond ETF prices could be added (from 2002-2003 only).

## Owner's answers (relayed, 2026-12-15; to be confirmed in the working session)

Owner's words: "we should be using as much data as we can. idk how to answer the other two. lets get to a solid
stopping point so we can start alpha testing and launching the app, research will be a continuous kaizen process"

1. Data: every year available, 2020-on included, for the sizing and the customer figures. The lab's last unread stock
   window (2020 on) is spent on this by the owner's choice. Start 1976 unless the owner asks for pre-1976 history.
2. Budgets (proposed default): keep 10/20/30/40/50% for alpha; show what each level costs in return.
3. Rebalancing (proposed default): check monthly, trade back only when a fund is more than 5 points off target;
   plain monthly rebalancing reported alongside.
Scope: launch-ready and lean (one table, card figures, app-readable mix definitions, open research items).

## Owner decision (relayed, 2026-12-15): "Test non-US now"

Told first: non-US needs a new French download starting about 1990 (no 1987), more tokens, a delay; the alternative was
US-only for launch. Wanted: international stocks so the mixes size over SPY/VXUS/BND/BIL (the app's ~70/30 US/intl
stock split), French's developed ex-US daily series from 1990 (it misses VXUS's emerging-markets part), the US-only
1976-on results kept alongside, and each mix's 2000-02, 2008-09, 2020 and 2022 drops next to the S&P 500 stand-in.
To be confirmed in the working session before the download (a new file, even from an allow-listed host).
