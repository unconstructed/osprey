# QA finding Q13 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q13.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Note: behind a protect-gains brake the dip ladder is armed afresh at each buy-back (PLAN.md section 5, 'Behind a
brake'; dipbuy READINGS_PINNED['brake']), and the buy-back orders the START's mix. On a long fall the new ladder
triggers at once (I is still far below the year's high) and spends M of the cash again, the brake sells it again
10% lower, and so on; with an all-USDC start the 'buy-back' buys nothing at all.
Run from the repo root: uv run python <this file>"""
import sys

sys.path.insert(0, ".")
from lab.runner import dipbuy as DB  # noqa: E402
from lab.runner import protect as P  # noqa: E402
from lab.runner.protect import wallet_values  # noqa: E402
from tests.qa import helpers as H
from tests.qa import scenarios as S

lim = H.limit_params()
panel = S.panel("crash80", 0)  # BTC -83% / ETH -90% over a year, from row 60 to row 425
costs = H.costs_at(5000)
p = dict(kind="dip", Y=0.10, Z=0.05, X=0.25, M=1.0, s0=0.0, f=0.5, **lim)
sig = DB.dip_signal(panel, 0.5)
brake = P.parse_brake("A", 0.10, "wait30", "counts")
r = DB.dip_buy(p, panel, costs, sig, brake=brake, brake_signal=P.index_signal(panel, 0.5))
plain = DB.dip_buy(p, panel, costs, sig)
backs = r.attrs["buybacks"].tolist()
starts = [lad["start"] for lad in r.attrs["ladders"]]
print("stops:", r.attrs["stops"].tolist())
print("buy-backs:", backs)
print("ladder starts:", starts)
print("ladders started within 1 close of a buy-back:", sum(any(0 < s - b <= 1 for b in backs) for s in starts))
print("buy-back targets:", [tuple(v) for t, why, v in zip(r.attrs["orders"], r.attrs["reasons"], r.attrs["order_targets"], strict=True) if why == "buyback"][:2])
print("expected (owner: 'without draining the cash on a falling market'): at most one ladder spending M of the cash per fall")
print("actual: ladders", len(starts), "; end value with brake", round(wallet_values(r["ret"].to_numpy(), 5000)[-1], 2),
      "; without brake", round(wallet_values(plain["ret"].to_numpy(), 5000)[-1], 2), "; ladders without brake", len(plain.attrs["ladders"]))
