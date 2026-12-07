# QA finding Q16 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q16.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Repro: nautilus_portfolio.run (and so wrap, the picklable BacktestFn) refuses volsteady.vol_backtest and
downvol.downvol_backtest, although their only engine call is portfolio._simulate (through trend.run_states): run swaps
_simulate in the rule's own module only. The same decisions run on Nautilus through run(trend.run_states, ...).
Run from the repo root: uv run python <this file>"""
from lab.runner import downvol as D
from lab.runner import nautilus_portfolio as NP
from lab.runner import trend as T
from lab.runner import volsteady as V
from tests.qa import helpers as H
from tests.qa import scenarios as S

lim, costs, panel = H.steady_limits(), H.costs_at(5_000), S.panel("crash80", seed=0)
prm = {"lookback": 20, "target_vol": 0.6, "crypto_share": 0.6}
for rule in (V.vol_backtest, D.downvol_backtest):
    ref = rule(prm, panel, limits=lim, costs=costs)
    try:
        NP.wrap(rule)(prm, panel, limits=lim, costs=costs)
        print(rule.__name__, "ran on Nautilus (expected)")
    except ValueError as exc:
        print(rule.__name__, "REFUSED:", exc)
    nt = NP.run(T.run_states, panel, ref.attrs["targets"], limits=lim, costs=costs, states=ref.attrs["z"])
    d = max(abs(ref[c] - nt[c]).max() for c in H.ALL_COLUMNS)
    print("   the same targets through run(trend.run_states): largest difference", f"{d:.2e}", "(TOL", NP.TOL, ")")
