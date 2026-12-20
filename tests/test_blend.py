"""blend-steady: the rule (lab/runner/blend.py) and the study script (research/blend-steady/run.py).

PLAN.md section 11. Synthetic and hand-built data only; no catalog is read.
"""

from __future__ import annotations

import importlib.util
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from lab.data.synthetic import synthetic_market
from lab.runner import blend as B
from lab.runner import nautilus_portfolio as NP
from lab.runner import portfolio as pf
from lab.runner.reference import Costs

REPO = Path(__file__).resolve().parents[1]
LIMITS = {"min_cash": 0.2, "max_coin": 0.6}


def load_run():
    path = REPO / "research" / "blend-steady" / "run.py"
    spec = importlib.util.spec_from_file_location("blend_run", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["blend_run"] = mod
    spec.loader.exec_module(mod)
    return mod


def panel(n=800, seed=3, start="2017-01-02"):
    return pf.make_panel(synthetic_market(n, seed=seed, start=start), snapshot_id="t")


def flat_panel(btc, eth, start="2017-01-02"):
    """Bars with open = previous close and small wicks, from close paths."""
    idx = pd.date_range(start, periods=len(btc), freq="D", tz="UTC", name="ts")
    frames = {}
    for name, c in (("BTC", np.asarray(btc, float)), ("ETH", np.asarray(eth, float))):
        o = np.concatenate([[c[0]], c[:-1]])
        frames[name] = pd.DataFrame(
            {"open": o, "high": np.maximum(o, c) * 1.001, "low": np.minimum(o, c) * 0.999, "close": c,
             "volume": np.ones(len(c))},
            index=idx,
        )
    return pf.make_panel(frames, snapshot_id="hand")


# ------------------------------------------------------------------------------------------------ the scores


def test_trend_score_by_hand_and_strict():
    c = np.full(400, 100.0)
    t = 380
    assert B.trend_score(c, t) == 0.0  # equal is not above
    c[t] = 100.0 + 1e-9
    assert B.trend_score(c, t) == 1.0
    c[t - 28] = 200.0  # one lookback higher than now
    assert B.trend_score(c, t) == 0.75
    assert B.trend_score(c, 100) == 0.0 or B.trend_score(c, 100) <= 0.5  # 182 and 364 before row 0 count as no
    c2 = np.arange(1.0, 101.0)
    assert B.trend_score(c2, 99) == 0.5  # 28 and 91 exist, 182 and 364 do not


def test_tilts_by_hand():
    cb = np.full(200, 100.0)
    ce = np.full(200, 50.0)
    assert B.tilts(cb, ce, 150) == (1.0, 1.0)  # tie
    cb[150] = 110.0
    assert B.tilts(cb, ce, 150) == (1.25, 0.75)
    ce[150] = 60.0
    assert B.tilts(cb, ce, 150) == (0.75, 1.25)
    assert B.tilts(cb, ce, 90) == (1.0, 1.0)  # too little history


def test_basket_sigma_by_hand():
    rng = np.random.default_rng(0)
    cb = 100 * np.cumprod(1 + rng.normal(0, 0.03, 200))
    ce = 50 * np.cumprod(1 + rng.normal(0, 0.04, 200))
    t = 150
    rb = cb[t - 59 : t + 1] / cb[t - 60 : t] - 1
    re = ce[t - 59 : t + 1] / ce[t - 60 : t] - 1
    want = np.std(np.log1p(0.5 * rb + 0.5 * re), ddof=1) * math.sqrt(365)
    assert B.basket_sigma(cb, ce, t) == pytest.approx(want, rel=1e-12)
    assert math.isnan(B.basket_sigma(cb, ce, 59))
    assert B.basket_sigma(np.ones(100), np.ones(100), 80) == 0.0
    assert B.vol_scale(0.0, 0.5) == 1.0 and B.vol_scale(math.nan, 0.5) == 1.0
    assert B.vol_scale(1.0, 0.5) == 0.5 and B.vol_scale(0.25, 0.5) == 1.0


def test_targets_by_hand_on_a_rising_path():
    n = 420
    cb = 100 * 1.001 ** np.arange(n)  # BTC rises faster: leader
    ce = 50 * 1.0005 ** np.arange(n)
    p = flat_panel(cb, ce)
    orders = B.monday_targets(p, tau=10.0)  # tau above every sigma: v = 1
    mondays = [r for r in orders if r >= B.ACTIVE_ROW]
    assert mondays
    for r in mondays:
        assert orders[r].trend == (1.0, 1.0)
        assert orders[r].targets == (B.BASE * 1.25, B.BASE * 0.75)
    for r in [r for r in orders if r < B.ACTIVE_ROW]:
        assert orders[r].targets == (0.0, 0.0)
    assert all(p.index[r].day_of_week == 0 for r in orders)


@given(seed=st.integers(0, 10_000), tau=st.sampled_from(B.TAUS), variant=st.sampled_from(B.VARIANTS))
@settings(max_examples=10, deadline=None)
def test_targets_stay_inside_the_steady_limits(seed, tau, variant):
    p = panel(500, seed)
    for o in B.monday_targets(p, tau, variant).values():
        pf.check_targets(*o.targets, min_cash=0.2, max_coin=0.6, headroom=B.HEADROOM)
        assert sum(o.targets) <= 0.78 + 1e-12 and max(o.targets) <= 0.4875 + 1e-12


def test_variants_and_crowd_by_hand():
    p = panel(500, 1)
    full = B.monday_targets(p, 0.5)
    r = max(full)
    crowd = np.zeros((len(p), 2), bool)
    crowd[r, 0] = True
    half = B.monday_targets(p, 0.5, crowd=crowd)
    assert half[r].targets == (full[r].targets[0] * 0.5, full[r].targets[1])
    assert B.monday_targets(p, 0.5, "vol")[r].trend == (1.0, 1.0)
    with pytest.raises(ValueError):
        B.monday_targets(p, 0.5, "other")
    with pytest.raises(ValueError):
        B.monday_targets(p, -1.0)
    with pytest.raises(ValueError):
        B.monday_targets(p, 0.5, crowd=np.zeros((3, 2), bool))
    with pytest.raises(ValueError):
        B.blend_backtest({"tau": 0.5, "x": 1}, p, limits=LIMITS)


# ------------------------------------------------------------------------------------------------ no look-ahead


@given(seed=st.integers(0, 10_000), cut=st.integers(370, 690))
@settings(max_examples=10, deadline=None)
def test_no_look_ahead(seed, cut):
    p = panel(700, seed)
    q = p.copy()
    for asset in ("BTC", "ETH"):
        for f in ("open", "high", "low", "close"):
            q.loc[q.index[cut:], (asset, f)] *= 1.7
    a, b = B.monday_targets(p, 0.5), B.monday_targets(q, 0.5)
    assert {r: o for r, o in a.items() if r < cut} == {r: o for r, o in b.items() if r < cut}
    ra = B.blend_backtest({"tau": 0.5}, p, Costs.from_yaml(), limits=LIMITS)
    rb = B.blend_backtest({"tau": 0.5}, q, Costs.from_yaml(), limits=LIMITS)
    pd.testing.assert_frame_equal(ra.iloc[:cut], rb.iloc[:cut])


def test_touch_the_present_moves_the_monday_decision():
    p = panel(600, 5)
    orders = B.monday_targets(p, 10.0)
    r = max(orders)
    q = p.copy()
    q.loc[q.index[r], ("BTC", "close")] *= 3.0
    q.loc[q.index[r], ("BTC", "high")] *= 3.0
    assert B.monday_targets(q, 10.0)[r] != orders[r]


# ------------------------------------------------------------------------------------------------ band and limits


def test_band_orders_only_past_5_points_or_on_a_trend_change():
    p = panel(80, 2)
    rows = [r for r in range(len(p)) if p.index[r].day_of_week == 0]
    first, second, third = rows[0], rows[1], rows[2]
    o1 = B.Order((0.30, 0.20), (1.0, 1.0))
    orders = {first: o1, second: B.Order((0.30 + 0.0, 0.20), (1.0, 1.0)), third: B.Order((0.30, 0.20), (0.75, 1.0))}
    res = B.run_targets(p, orders, LIMITS, Costs.zero())
    sent = res.attrs["orders"].tolist()
    assert first in sent and third in sent  # the trend change orders even inside the band
    w = res[["w_BTC", "w_ETH"]].iloc[second].to_numpy()
    if abs(w[0] - 0.30) <= 0.05 and abs(w[1] - 0.20) <= 0.05:
        assert second not in sent


def test_a_limit_broken_by_drift_alone_is_fixed_at_the_next_close():
    n = 30
    cb = np.full(n, 100.0)
    ce = np.full(n, 100.0)
    cb[5:] = 140.0  # both coins rise 40% on row 5: crypto 0.78 -> about 0.83, each coin only +0.025
    ce[5:] = 140.0
    p = flat_panel(cb, ce)
    orders = {0: B.Order((0.39, 0.39), (1.0, 1.0))}
    res = B.run_targets(p, orders, LIMITS, Costs.zero())
    w = res[["w_BTC", "w_ETH"]]
    assert w.iloc[5].sum() > 0.80
    assert 5 in res.attrs["orders"].tolist()  # decided at close 5, filled at the open of 6
    assert w.iloc[6].sum() == pytest.approx(0.78, abs=1e-12)


def test_nautilus_runs_the_same_decisions():
    p = panel(600, 11)
    c = Costs.from_yaml()
    for variant in B.VARIANTS:
        ref = B.blend_backtest({"tau": 0.4, "variant": variant}, p, c, limits=LIMITS)
        nau = NP.run(B.blend_backtest, {"tau": 0.4, "variant": variant}, p, c, limits=LIMITS)
        assert np.max(np.abs(ref["ret"].to_numpy() - nau["ret"].to_numpy())) <= 1e-9
        assert ref.attrs["orders"].tolist() == nau.attrs["orders"].tolist()


def test_rotate_by_hand():
    orders = {r: B.Order((r / 100, 0.0), (0.0, 0.0)) for r in (0, 7, 14, 21, 28)}
    out = B.rotate(orders, 7, 28, 1)
    assert [out[r].targets[0] for r in (0, 7, 14, 21, 28)] == [0.0, 0.21, 0.07, 0.14, 0.28]
    assert B.rotate(orders, 7, 28, 3) == orders


def test_crowd_flags_by_hand():
    idx = pd.date_range("2020-01-01", periods=400, freq="D", tz="UTC")
    vals = np.linspace(0, 1, 400)
    flags = B.crowd_flags(vals, np.ones(400, bool), idx)
    assert not flags[:364].any()  # no full year before
    assert flags[380]  # a rising series is above its past 90th percentile
    vals2 = vals.copy()
    vals2[380] = 0.0
    assert not B.crowd_flags(vals2, np.ones(400, bool), idx)[380]
    unknown = np.ones(400, bool)
    unknown[380] = False
    assert not B.crowd_flags(vals, unknown, idx)[380]  # a close with no known funding is never crowded


# ------------------------------------------------------------------------------------------------ the script


def test_gates_and_verdict_at_the_boundaries():
    run = load_run()
    n = {"sharpe_s": 1.0, "sharpe_2x": 0.51, "dsr_strict": 0.95, "pbo_mean": 0.25, "plateau": [0.7, 0.7],
         "mc_dd_p5": -0.35, "budget": 0.35, "sharpe_b1": 0.9, "sharpe_b2": 0.9, "g8_pass": True,
         "sharpe_p1": 0.9, "sharpe_p2": 0.9, "sharpe_p3": 0.9, "sharpe_x": 0.9,
         "e1": {"holds": True}, "e2": {"holds": True}, "e4": {2018: (1.0, 0.9)}}
    assert run.gates_and_verdict(n)["verdict"] == "CANDIDATE FOR AUDIT"
    for key, bad in (("sharpe_2x", 0.5), ("dsr_strict", 0.9499), ("pbo_mean", 0.2501), ("sharpe_b1", 1.0),
                     ("plateau", [0.6999, 0.7]), ("mc_dd_p5", -0.3501), ("sharpe_x", 1.0)):
        assert run.gates_and_verdict({**n, key: bad})["verdict"] == "NOT A CANDIDATE", key
    assert run.gates_and_verdict({**n, "e1": {"holds": False}})["verdict"] == "NO EDGE"
    assert run.gates_and_verdict({**n, "e2": {"holds": False}})["verdict"] == "NO EDGE"
    assert run.gates_and_verdict({**n, "dsr_strict": math.nan})["gates"]["G3"] is not True


def test_dry_runs_never_write_into_the_repo(capsys):
    run = load_run()
    assert run.main(["--synthetic", "7", "--out-dir", str(REPO / "results" / "x")]) == 2
    assert not (REPO / "results" / "x").exists()


def test_a_synthetic_dry_run_end_to_end(tmp_path):
    run = load_run()
    assert run.main(["--synthetic", "7", "--out-dir", str(tmp_path)]) == 0
    s = json.loads((tmp_path / "run0" / "summary.json").read_text())
    oos = pd.read_parquet(tmp_path / "run0" / "oos.parquet")
    assert len(oos) == run.KEPT_ROWS
    num = s["numbers"]
    assert num["sharpe_s"] == pytest.approx(run.sharpe(oos["S"]), abs=1e-12)
    assert num["sharpe_x"] == pytest.approx(run.sharpe(oos["X"]), abs=1e-12)
    assert num["e1"]["n_shifts"] == num["e1"]["W"] - run.GUARD - 1
    assert s["trials"]["strict"] == s["trials"]["own_strict"] + run.PRIOR_TRIALS
    assert s["taus"][0] == B.FOLD0_TAU
    assert s["parity_max_abs"] <= 1e-9
    assert s["verdict"] == run.gates_and_verdict(num)["verdict"]
    assert run.main(["--synthetic", "7", "--out-dir", str(tmp_path)]) == 2  # run 0 runs once
