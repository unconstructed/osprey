# QA finding Q14 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q14.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Note: a capped ladder buy can leave a few cents to buy and still sends the order, paying gas on both legs
(0.15 USD each at 1x) for less than it buys; no minimum order size exists (dipbuy READINGS_PINNED['caps']: only a cut
leaving <= 1e-9 of the wallet sends nothing).
Run from the repo root: uv run python <this file>"""
import sys

sys.path.insert(0, ".")
from lab.runner import dipbuy as DB  # noqa: E402
from tests.qa import helpers as H  # noqa: E402
from tests.qa import scenarios as S

panel = S.panel("whipsaw", 0)
costs = H.costs_at(5000)
p = {"kind": "dip", "Y": 0.10, "Z": 0.001, "X": 0.25, "M": 1.0, "s0": 0.0, "f": 0.5, **H.limit_params()}
res = DB.dip_buy(p, panel, costs, DB.dip_signal(panel, 0.5))
b = res.attrs["buys"]
fills = res.attrs["fills"]
small = b[(b["sent"] > 0) & (b["sent"] < 2 * costs.gas_usd_per_trade)]
print("expected: no ladder order that pays more gas than it buys")
for row in small.itertuples(index=False):
    legs = fills[fills["bar"] == row.close + 1]
    print(f"actual: close {row.close}: due {row.due:.2f} USD, capped {row.capped:.2f}, sent {row.sent:.4f} USD; "
          f"legs {[(a, s, round(u, 4)) for a, s, u in legs[['asset','side','usd']].values.tolist()]}; "
          f"fees paid {legs['cost'].sum():.4f} USD")
print("orders like this:", len(small), "of", int((b['sent'] > 0).sum()))
