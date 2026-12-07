# QA finding Q12 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q12b.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""nautilus_portfolio.run(holdmix.hold_mix) against portfolio.py at the app's smallest wallets, BTC at real-world
prices: the 'diverge' QA market (BTC x2.5, ETH x0.3 over 400 days) with BTC scaled x5 (BTC 50,000 -> 125,000 USD).
Expected: every column within nautilus_portfolio.TOL = 1e-9 (the parity contract, test_nautilus_portfolio.assert_parity).
Nautilus rounds coin units to 1e-12 (nautilus.py 'Precision': 'a book of 10,000 USD at a price of 100,000 is off by at
most 1e-7 USD per fill' and TOL 'is written down from that'); at 50 USD the same 1e-7 USD is 2e-9 of the wallet."""
import numpy as np

from lab.runner import holdmix as hm
from lab.runner import nautilus_portfolio as npf
from tests.qa import helpers as H
from tests.qa import scenarios as S

panel = S.panel("diverge", seed=0)
for col in ("open", "high", "low", "close"):
    panel[("BTC", col)] = panel[("BTC", col)] * 5.0
print(f"BTC close {panel[('BTC', 'close')].iloc[0]:,.0f} -> {panel[('BTC', 'close')].iloc[-1]:,.0f} USD")
p = dict(w_btc=0.39, w_eth=0.39, band=0.3, wait_days=hm.wait_days(2), headroom=0.02, reset_days=None,
         **H.limit_params())   # the app's default for wallets up to 5,000 USD, 78% crypto
for wallet in (50, 500, 5_000):
    costs = H.costs_at(wallet)
    ref = hm.hold_mix(p, panel, costs)
    nt = npf.run(hm.hold_mix, p, panel, costs)
    same = all(list(ref.attrs[k]) == list(nt.attrs[k]) for k in ("orders", "reasons", "in_wait", "held"))
    d = np.abs(ref[H.ALL_COLUMNS].to_numpy() - nt[H.ALL_COLUMNS].to_numpy()).max(axis=0)
    worst = H.ALL_COLUMNS[int(d.argmax())]
    print(f"wallet {wallet:>5} USD: same decisions {same}, fills {ref.attrs['n_trades']}, largest difference "
          f"{d.max():.2e} in {worst!r} ({d.max() * wallet:.1e} USD); expected <= TOL {npf.TOL:g} -> "
          f"{'EXCEEDS TOL' if d.max() > npf.TOL else 'ok'}")
