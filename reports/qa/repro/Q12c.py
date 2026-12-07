# QA finding Q12 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q12c.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Q-naut-precision: nautilus_portfolio.run differs from portfolio.py by more than nautilus.TOL (1e-9) when coin
prices are high and the wallet is small (Nautilus books coin quantities to 12 decimals: one 1e-12 unit step of a
coin at price p is p * 1e-12 USD, i.e. p * 1e-12 / wallet of the wallet). Not specific to the brake: hold_mix alone.

Expected (nautilus_portfolio docstring; TESTING.md #87: parity to TOL = 1e-9 except MIN_LEG round-off legs):
max |ret_nautilus - ret_reference| <= 1e-9 with the same orders.
Actual: above 1e-9 at BTC ~1e5 USD (today's price level) with a 50 USD wallet; 1e-7 at BTC ~1e7."""
import numpy as np

from lab.runner import holdmix as hm
from lab.runner import nautilus_portfolio as npf
from lab.runner import portfolio as pf
from lab.runner import protect as P
from lab.runner.nautilus import TOL
from tests.qa import helpers as H
from tests.qa import scenarios as S


def scaled(panel, k):
    frames = {}
    for a in ("BTC", "ETH"):
        df = panel[a].copy()
        for c in ("open", "high", "low", "close"):
            df[c] = df[c] * k
        frames[a] = df
    return pf.make_panel(frames, snapshot_id=f"qa-calm-x{k}")

base = S.panel("calm", seed=0, n=60)
tool = P.tool_params(hm.mix_targets(0.70, 0.5), H.steady_limits())
print("BTC first close", base[("BTC", "close")].iloc[0])
for k in (1, 10, 100, 1000):
    pan = scaled(base, k)
    for wallet in (50, 5_000, 1_000_000):
        costs = H.costs_at(wallet)
        ref = hm.hold_mix(tool, pan, costs)
        nt = npf.run(hm.hold_mix, tool, pan, costs)
        d = max(float(np.max(np.abs(ref[c].to_numpy() - nt[c].to_numpy()))) for c in ("ret", "position", "w_BTC", "w_ETH"))
        same = ref.attrs["orders"].tolist() == nt.attrs["orders"].tolist()
        print(f"BTC ~{pan[('BTC','close')].iloc[0]:.3g}  wallet {wallet:>9,}  max diff {d:.2e}  {'> TOL' if d > TOL else 'ok'}  same orders {same}")
