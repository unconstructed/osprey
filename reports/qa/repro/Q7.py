# QA finding Q7 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q7.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Finding: a Bold book whose every held coin is force-sold for less than its leg cost reaches 0 USD; the engine then
divides by zero (RuntimeWarning, NaN position and return) and refuses the next fill with "nan% of a book worth 0 USD".

Market: BTC flat; three small coins rise to Monday row 98 (the rule, K = 3, buys all three at row 99's open), fall
99.95% over rows 100-102, and their data ends after row 102 (delisted), so row 103 force-sells all three at their last
close x 0.7. At a 50 USD wallet each holding is then worth ~0.003 USD x 0.7, below the 0.15 USD gas, so each sale's
cost is capped at its proceeds and the book is exactly 0.
Run from the repo root: uv run python <this file>
"""
import warnings

import numpy as np
import pandas as pd

from lab.runner import momentum as M


def coin(closes, qv=1e6):
    idx = pd.date_range("2020-01-06", periods=len(closes), freq="D", tz="UTC", name="ts")  # row 0 a Monday
    rows = []
    for i, c in enumerate(closes):
        if c is None:
            continue
        o = closes[i - 1] if i and closes[i - 1] is not None else c
        rows.append((idx[i], o, max(o, c), min(o, c), c, qv / c, qv))
    return pd.DataFrame(rows, columns=["ts", *M.FIELDS]).set_index("ts")


n = 112
frames = {"BTCUSDT": coin([100.0] * n)}
for i in range(3):
    c = [10.0 * (1.01 + 0.001 * i) ** t for t in range(99)]
    c += [c[-1], c[-1] * 0.01, c[-1] * 0.001, c[-1] * 0.0005]
    frames[f"P{i}USDT"] = coin(c + [None] * (n - len(c)), qv=2e6)
panel = M.make_wide_panel(frames, snapshot_id="ruin")
params = {"lookback": 14, "k": 3, "filter": "none"}  # a setting of the search box
cc = M.coin_costs(capital_usd=50.0)  # the smallest customer wallet
print("selected at Monday row 98:", M.plan(panel, params)["selected"][98])
print("expected: finite returns and coin share on every row (or a clean refusal at the ruin row, no NaN)")
with warnings.catch_warnings(record=True) as w:
    warnings.simplefilter("always")
    try:
        M.momentum(params, panel, cc)
        print("actual: no refusal")
    except ValueError as e:
        print("actual: refusal at the next Monday fill:", e)
    print("actual RuntimeWarnings inside lab/:", sorted({f"{x.filename.split('osprey/')[-1]}:{x.lineno} {x.message}" for x in w}))
# the same ruin after the last Monday: the engine returns NaN rows without any refusal
with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    res = M.momentum(params, panel.iloc[:105], cc)  # last row 104 (a Sunday): no fill after the ruin
print("rows 102-104 when no Monday fill follows (ret, position):")
print(res[["ret", "position", "n_held"]].iloc[102:].to_string())
print("NaN in the returned result:", bool(np.isnan(res[["ret", "position"]].to_numpy()).any()))
