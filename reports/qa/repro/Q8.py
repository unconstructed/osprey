# QA finding Q8 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q8.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Finding: momentum.WARMUP = 200 rows is too short for the btc_sma200 filter at a walk-forward block's start.

stitch_frame / walk_forward_optimize run each fold on rows test[0] - 200 .. test[-1] and keep the rows from
test[0] + 1. The book on the first kept rows is set by the last Monday decision before them, at slice row 193..199.
_risk_on needs 200 closes (slice row >= 199), so at slice rows 193..198 the filter holds nothing in the slice, while the
same Monday in a continuous run is risk-on. PLAN.md section 10: "200 warmup rows (momentum.WARMUP, so every window of
the rule is full at the block's first row)". run.py's folds start on 2019-01-03 (Thu), 2020-01-03 (Fri), 2021-01-02
(Sat) and 2022-01-02 (Sun): 4, 3, 2 and 1 kept rows. Run 0 is not affected (no fold chose btc_sma200).
Run from the repo root: uv run python <this file>
"""
import numpy as np
import pandas as pd

from lab.runner import momentum as M
from lab.runner.reference import Costs


def coin(c, qv):
    idx = pd.date_range("2020-01-01", periods=len(c), freq="D", tz="UTC", name="ts")
    prev = np.concatenate([[c[0]], c[:-1]])
    return pd.DataFrame({"open": prev, "high": np.maximum(prev, c) * 1.001, "low": np.minimum(prev, c) * 0.999,
                         "close": c, "volume": qv / c, "quote_volume": np.full(len(c), qv)}, index=idx)


t = np.arange(400)
panel = M.make_wide_panel({"BTCUSDT": coin(100 * 1.002 ** t, 1e9), "ETHUSDT": coin(50 * 1.001 ** t, 5e8),
                           "XUSDT": coin(10 * 1.003 ** t, 1e8)}, snapshot_id="w")  # BTC always above its SMA200
params = {"lookback": 28, "k": 3, "filter": "btc_sma200"}

cc = M.CoinCosts(Costs.zero(), Costs.zero())  # zero costs: only the holdings can move a return (the wallet size cannot)
full = M.momentum(params, panel, cc)
for test0 in range(300, 307):
    part = M.momentum(params, panel.iloc[test0 - M.WARMUP : test0 + 15], cc)
    a = part[["ret", "n_held"]].iloc[M.WARMUP + 1 :].to_numpy()   # the rows stitch_frame keeps
    b = full[["ret", "n_held"]].iloc[test0 + 1 : test0 + 15].to_numpy()
    bad = np.flatnonzero(np.abs(a[:, 0] - b[:, 0]) > 1e-12)
    print(f"block starting {panel.index[test0].day_name():9s}: expected kept rows held as in the continuous run "
          f"(n_held {b[:6, 1].astype(int).tolist()}); actual n_held {a[:6, 1].astype(int).tolist()}, "
          f"{len(bad)} kept rows with another return")
