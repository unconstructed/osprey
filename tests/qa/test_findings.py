"""Open QA findings, one strict xfail each (`.claude/agents/qa-tester.md`, `reports/qa/FINDINGS.md`).

Each test states what the docs or the code promise and fails on today's code. A fix turns its test into an
XPASS, which strict mode reports as a failure: the fixer then removes the mark, keeps the test as a plain
regression test, logs the bug in TESTING.md section 4 and closes the finding in FINDINGS.md.

Round 1: 2026-12-07, base commit 31ac579, seed 20261207. Ids, severities and owners are in FINDINGS.md.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import textwrap
import time
import warnings
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import optuna
import pandas as pd
import pytest
import yaml
from mlflow.tracking import MlflowClient

from lab.config import CONFIG_DIR
from lab.costs.fees import fee_usd
from lab.runner import dipbuy as DB
from lab.runner import downvol as DV
from lab.runner import holdmix as HM
from lab.runner import momentum as MOM
from lab.runner import nautilus, reference
from lab.runner import nautilus_portfolio as NPF
from lab.runner import portfolio as PF
from lab.runner import protect as PR
from lab.runner import volsteady as VS
from lab.runner.reference import Costs, dip_buy
from lab.search.space import Param
from lab.search.study import SearchConfig, _storage, load_trials, run_study
from lab.tracking import mlflow_log as ML
from tests.qa import helpers as H
from tests.qa import scenarios as S

ROOT = Path(__file__).resolve().parents[2]  # tests/qa/<file> -> the repo root
DIP_SPECS = [
    Param("drop", "float", 0.03, 0.25),
    Param("lookback", "int", 2, 20),
    Param("hold", "int", 3, 40),
    Param("stop", "float", 0.03, 0.25),
]


def _day_bars(closes, opens, start="2025-01-01") -> pd.DataFrame:
    c, o = np.asarray(closes, float), np.asarray(opens, float)
    index = pd.date_range(start, periods=len(c), freq="D", tz="UTC", name="ts").as_unit("us")
    return pd.DataFrame(
        {"open": o, "high": np.maximum(o, c), "low": np.minimum(o, c), "close": c, "volume": 1.0}, index=index
    )


# --- major -------------------------------------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True, reason="Q1: technical.md refuses on save the hold-mix caps above 2 that the app offers"
)
def test_q1_technical_md_save_rule_allows_every_cap_the_app_offers():
    steady = yaml.safe_load((ROOT / "config" / "risk_levels.yaml").read_text())["steady"]
    top = steady["hold_mix_max_rebalances_per_30d"]
    above = [c for c in steady["hold_mix_rebalances_per_30d_choices"] if c == "none" or c > top]
    assert above == [4, 8, "none"]  # the customer may pick these (owner, 2026-11-26)
    tech = (ROOT / "docs" / "app" / "technical.md").read_text()
    assert "On save, the customer's cap must be at most that number" not in tech


@pytest.mark.xfail(
    strict=True,
    reason="Q2: band 0 at a close equal to the last fill price: Nautilus trades where the reference does not",
)
def test_q2_band_0_rules_decide_on_nautilus_as_on_the_reference_at_exact_prices():
    problems = []
    # single-asset runner: BTC at 100,000 USD, the studies' 10,000 USD book, a flat bar then a gap
    bars = _day_bars(
        [100_000.0, 100_000.0, 100_000.0, 101_000.0, 101_000.0],
        [100_000.0, 100_000.0, 100_000.0, 100_500.0, 101_000.0],
    )
    params = {"weight": 0.5, "every": 1, "band": 0.0}
    costs = Costs.from_yaml(capital_usd=10_000.0)
    ref = reference.constant_mix(params, bars, costs)
    nt = nautilus.run(reference.constant_mix, params, bars, costs)
    if list(nt.attrs["trades"]["ts"]) != list(ref.attrs["trades"]["ts"]):  # reference: bars 1 and 4 only
        problems.append(
            ("nautilus.py fills", list(nt.attrs["trades"]["ts"]), list(ref.attrs["trades"]["ts"]))
        )
    # multi-asset runner: two-decimal prices that return exactly to an earlier fill price
    panel = S.panel("discrete", seed=1)
    params = {"w_btc": 0.58, "w_eth": 0.0, "band": 0.0, "every": 1, **H.limit_params(), "headroom": 0.02}
    costs = H.costs_at(5_000)
    ref = PF.rebalance(params, panel, costs)
    nt = NPF.run(PF.rebalance, params, panel, costs)
    f = ref.attrs["fills"]
    # only the bars before portfolio.py's first leg that Nautilus never sends (documented, #83, #87, #88)
    small = ((f["weight_after"] - f["weight_before"]).abs() <= NPF.MIN_LEG) | (f["units"] < 1e-12)
    end = int(f.loc[small, "bar"].min()) if small.any() else len(ref)
    ref_fills = {b for b in f["bar"].tolist() if b < end}
    nt_fills = {b for b in nt.attrs["fills"]["bar"].tolist() if b < end}
    if nt_fills != ref_fills:  # today Nautilus also fills bars 30 and 31
        problems.append(("nautilus_portfolio.py fills", sorted(nt_fills - ref_fills)))
    assert not problems, problems


@pytest.mark.xfail(
    strict=True, reason="Q3: logging a study to MLflow sends telemetry to config.mlflow-telemetry.io"
)
def test_q3_logging_a_study_to_mlflow_makes_no_network_request(tmp_path):
    """AGENTS.md: the lab sends no network traffic except to the data sources in lab/data/. A fresh process, as a
    researcher runs `python -m lab.tracking.mlflow_log` from a terminal (no CI or pytest variables, which MLflow
    reads as 'do not track'); every `requests` call is recorded and refused before it connects."""
    code = textwrap.dedent(f"""
        import json, time, requests
        seen = []
        def refuse(self, method, url, *a, **k):
            seen.append(url)
            raise requests.ConnectionError("refused by the test")
        requests.sessions.Session.request = refuse
        from lab.runner.reference import dip_buy
        from lab.search.space import Param
        from lab.search.study import SearchConfig, run_study
        from lab.tracking import mlflow_log as ml
        from tests.qa import scenarios as S
        specs = [Param("drop", "float", 0.03, 0.25), Param("lookback", "int", 2, 20),
                 Param("hold", "int", 3, 40), Param("stop", "float", 0.03, 0.25)]
        run_study("t", dip_buy, specs, S.bars("calm", seed=3, n=400), {str(tmp_path)!r},
                  SearchConfig(n_trials=2, n_workers=1, seed=1))
        ml.log_study("t", {str(tmp_path)!r}, {f"sqlite:///{tmp_path / 'mlflow.db'}"!r})
        for _ in range(50):
            if seen:
                break
            time.sleep(0.1)
        print("SEEN" + json.dumps(seen))
    """)
    ci = {
        "PYTEST_CURRENT_TEST",
        "PYTEST_XDIST_WORKER",
        "CI",
        "GITHUB_ACTIONS",
        "MLFLOW_DISABLE_TELEMETRY",
        "DO_NOT_TRACK",
    }
    env = {k: v for k, v in os.environ.items() if k not in ci}
    proc = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300
    )
    line = next(x for x in proc.stdout.splitlines() if x.startswith("SEEN"))
    assert json.loads(line[4:]) == [], f"requests made: {line[4:]}"


# --- minor -------------------------------------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True, reason="Q4: docs say slippage grows with trade size; the measured table falls"
)
def test_q4_measured_slippage_grows_with_trade_size_as_the_docs_say():
    c = Costs.from_yaml()
    xs = np.geomspace(1.0, 5e6, 2001)
    s = np.array([c.slippage(x) for x in xs])
    assert (np.diff(s) >= 0.0).all(), "slippage falls with size: " + str(c.slippage_bps)
    minor = MOM.coin_costs().minor  # and so a bigger small-coin swap never costs fewer dollars
    assert fee_usd(minor, 50_000.0) >= fee_usd(minor, 48_000.0)


@pytest.mark.xfail(
    strict=True, reason="Q5: the docs and holdmix disagree on whether a limit fix is a counted rebalance"
)
def test_q5_one_meaning_of_a_counted_rebalance():
    features = (ROOT / "docs" / "app" / "features.md").read_text()
    config = (ROOT / "config" / "risk_levels.yaml").read_text()
    assert "they are not among" in config  # config: limit fixes are not among the cap's trades
    assert "Counted; it restarts the wait" not in HM.__doc__  # holdmix: a limit order is "Counted"
    # features.md: "At most 2 rebalances in any 30 days" (the rule) and "up to 7 rebalances in 30 days" (limit hits)
    assert not (
        "At most 2 rebalances in any 30 days" in features and "up to 7 rebalances in 30 days" in features
    )


@pytest.mark.xfail(
    strict=True,
    reason="Q6: a buy-the-dip ladder buy is a target-weight order: it can sell a coin and overspend its piece",
)
def test_q6_a_ladder_buy_only_buys_and_uses_its_piece_of_cash():
    idx = pd.date_range("2020-01-01", periods=5, freq="D", tz="UTC", name="ts")

    def bars(closes, opens):
        c, o = np.asarray(closes, float), np.asarray(opens, float)
        return pd.DataFrame(
            {
                "open": o,
                "high": np.maximum(o, c) * 1.005,
                "low": np.minimum(o, c) * 0.995,
                "close": c,
                "volume": np.full(5, 1000.0),
            },
            index=idx,
        )

    for btc3, eth3 in ((110.5, 59.5), (59.5, 59.5)):
        panel = PF.make_panel(
            {
                "BTC": bars([100, 100, 85, btc3, btc3], [100, 100, 100, btc3, btc3]),
                "ETH": bars([100, 100, 85, eth3, eth3], [100, 100, 100, eth3, eth3]),
            },
            snapshot_id="q",
        )
        p = {
            "kind": "dip",
            "Y": 0.10,
            "Z": 0.10,
            "X": 0.10,
            "M": 1.0,
            "s0": 0.3,
            "f": 0.5,
            "min_cash": 0.20,
            "max_coin": 0.60,
        }
        res = DB.dip_buy(p, panel, replace(Costs.zero(), capital_usd=5000.0), DB.dip_signal(panel, 0.5))
        row = res.attrs["buys"].iloc[0]
        legs = res.attrs["fills"][res.attrs["fills"]["bar"] == int(row["close"]) + 1]
        assert set(legs["side"]) == {"buy"}, "the ladder never sells (PLAN.md sections 5 and 15)"
        assert legs["usd"].sum() == pytest.approx(row["sent"], rel=1e-9), "buy X% of my cash: the piece"


def _ruin_coin(closes, qv=1e6):
    idx = pd.date_range("2020-01-06", periods=len(closes), freq="D", tz="UTC", name="ts")
    rows = []
    for i, c in enumerate(closes):
        if c is None:
            continue
        o = closes[i - 1] if i and closes[i - 1] is not None else c
        rows.append((idx[i], o, max(o, c), min(o, c), c, qv / c, qv))
    return pd.DataFrame(rows, columns=["ts", *MOM.FIELDS]).set_index("ts")


@pytest.mark.xfail(
    strict=True, reason="Q7: a Bold book force-sold to exactly 0 USD divides by zero (NaN, RuntimeWarning)"
)
def test_q7_a_book_ruined_by_forced_sales_stays_finite_or_refuses_cleanly():
    n = 112
    frames = {"BTCUSDT": _ruin_coin([100.0] * n)}
    for i in range(3):  # three coins rise to Monday row 98, lose 99.95% by row 102 and delist after it
        c = [10.0 * (1.01 + 0.001 * i) ** t for t in range(99)]
        c += [c[-1], c[-1] * 0.01, c[-1] * 0.001, c[-1] * 0.0005]
        frames[f"P{i}USDT"] = _ruin_coin(c + [None] * (n - len(c)), qv=2e6)
    panel = MOM.make_wide_panel(frames, snapshot_id="ruin")
    params = {"lookback": 14, "k": 3, "filter": "none"}
    assert MOM.plan(panel, params)["selected"][98] == ("P2USDT", "P1USDT", "P0USDT")
    for bars in (panel, panel.iloc[:105]):  # with and without a Monday fill after the ruin
        with warnings.catch_warnings():
            warnings.simplefilter("error", RuntimeWarning)
            try:
                res = MOM.momentum(params, bars, MOM.coin_costs(capital_usd=50.0))
            except ValueError as e:
                assert "nan" not in str(e)
                continue
        assert np.isfinite(res[["ret", "position", "turnover", "cost"]].to_numpy()).all()


@pytest.mark.xfail(
    strict=True, reason="Q8: WARMUP = 200 leaves btc_sma200 off at the Monday that sets a block's first rows"
)
def test_q8_a_block_s_first_kept_rows_hold_what_the_continuous_rule_holds():
    def coin(c, qv):
        idx = pd.date_range("2020-01-01", periods=len(c), freq="D", tz="UTC", name="ts")
        prev = np.concatenate([[c[0]], c[:-1]])
        return pd.DataFrame(
            {
                "open": prev,
                "high": np.maximum(prev, c) * 1.001,
                "low": np.minimum(prev, c) * 0.999,
                "close": c,
                "volume": qv / c,
                "quote_volume": np.full(len(c), qv),
            },
            index=idx,
        )

    t = np.arange(400)
    panel = MOM.make_wide_panel(
        {
            "BTCUSDT": coin(100 * 1.002**t, 1e9),
            "ETHUSDT": coin(50 * 1.001**t, 5e8),
            "XUSDT": coin(10 * 1.003**t, 1e8),
        },
        snapshot_id="w",
    )  # BTC always above its SMA200
    params = {"lookback": 28, "k": 3, "filter": "btc_sma200"}
    zero = MOM.CoinCosts(Costs.zero(), Costs.zero())
    full = MOM.momentum(params, panel, zero)

    def fn(p, bars):
        return MOM.momentum(p, bars, zero)

    for test0 in range(300, 307):  # a block starting on each weekday
        fold = SimpleNamespace(test=np.arange(test0, test0 + 20))
        kept = MOM.stitch_frame(fn, [params], panel, [fold])
        cont = full.iloc[test0 + 1 : test0 + 20]
        assert kept.index.equals(cont.index)
        assert kept["n_held"].tolist() == cont["n_held"].tolist(), panel.index[test0].day_name()
        np.testing.assert_allclose(kept["ret"], cont["ret"], rtol=0, atol=1e-12)


@pytest.mark.xfail(
    strict=True, reason="Q9: a trial left RUNNING by a killed search worker never reaches MLflow"
)
def test_q9_a_trial_killed_mid_run_is_logged_to_mlflow_once_the_study_has_finished(tmp_path, monkeypatch):
    """AGENTS.md hard rule 8 and 'Running many simulations' rule 4: every trial, abandoned ones included, is logged,
    and MLflow holds one run per trial. walk_forward_optimize counts every journal trial in the DSR's raw count, the
    killed one too; log_study skips it as 'still running' on every call, for good."""
    monkeypatch.setenv("MLFLOW_DISABLE_TELEMETRY", "true")  # this test itself sends nothing (Q3)
    bars = S.bars("calm", seed=3, n=900)
    cfg = SearchConfig(n_trials=4, n_workers=1, seed=7)
    run_study("z", dip_buy, DIP_SPECS, bars, tmp_path, cfg)
    # what a SIGTERM'd worker leaves in the journal: a trial asked and never told (no heartbeat is configured)
    optuna.load_study(study_name="z", storage=_storage(tmp_path / "z" / "study.journal")).ask()
    run_study(
        "z", dip_buy, DIP_SPECS, bars, tmp_path, cfg
    )  # resumed and finished: no worker is alive any more
    store = f"sqlite:///{tmp_path / 'mlflow.db'}"
    ML.log_study("z", tmp_path, store)
    ML.log_study("z", tmp_path, store)  # logging again changes nothing: the trial is never 'finished'
    client = MlflowClient(store)
    runs = client.search_runs([client.get_experiment_by_name("z").experiment_id], max_results=1000)
    logged = {int(r.data.tags["osprey.trial"]) for r in runs if r.data.tags["osprey.kind"] == "trial"}
    journal = set(load_trials("z", tmp_path)["number"])  # 9 trials: what the walk-forward counts
    assert logged == journal, f"never in MLflow: {sorted(journal - logged)}"


# --- note --------------------------------------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True, reason="Q10: above 50,000 USD slippage is held at the table's minimum ('pessimistic')"
)
def test_q10_slippage_beyond_the_measured_sizes_is_no_lower_than_at_any_smaller_size():
    c = Costs.from_yaml()
    largest = c.slippage_bps[-1][0]
    for x in (2 * largest, 600_000.0, 1e6, 5e6):
        assert c.slippage(x) >= max(c.slippage(y) for y in np.geomspace(1.0, largest, 401))


@pytest.mark.xfail(
    strict=True, reason="Q11: AGENTS.md's quoted config/costs.yaml block lacks small_coin_cost_multiplier"
)
def test_q11_agents_md_quotes_every_key_of_config_costs_yaml():
    m = re.search(r"```yaml\n(# config/costs\.yaml[^\n]*\n.*?)```", (ROOT / "AGENTS.md").read_text(), re.S)
    quoted = yaml.safe_load(m.group(1))
    actual = yaml.safe_load((Path(CONFIG_DIR) / "costs.yaml").read_text())
    assert set(quoted) == set(actual)
    assert all(quoted[k] == actual[k] for k in actual)


@pytest.mark.xfail(
    strict=True, reason="Q12: nautilus TOL (1e-9) does not hold at a 50 USD wallet with BTC near 100,000 USD"
)
def test_q12_both_nautilus_runners_agree_to_tol_at_the_smallest_wallet():
    problems = []
    # single-asset: buy_and_hold half in BTC at about 100,000 USD
    n = 30
    c = 100_003.17 * np.cumprod(np.r_[1.0, np.full(n - 1, 1.004)])
    bars = _day_bars(c, np.r_[c[0], c[:-1]])
    costs = Costs.from_yaml(capital_usd=50.0)
    cols = ["ret", "position", "turnover", "cost"]
    ref = reference.buy_and_hold({"weight": 0.5}, bars, costs)
    nt = nautilus.run(reference.buy_and_hold, {"weight": 0.5}, bars, costs)
    worst = float(np.abs(nt[cols].to_numpy() - ref[cols].to_numpy()).max())
    if worst > nautilus.TOL:
        problems.append(("nautilus.run buy_and_hold", worst))
    # multi-asset: hold this mix with BTC between 50,000 and 125,000 USD
    panel = S.panel("diverge", seed=0)
    for col in ("open", "high", "low", "close"):
        panel[("BTC", col)] = panel[("BTC", col)] * 5.0
    p = dict(
        w_btc=0.39, w_eth=0.39, band=0.3, wait_days=15, headroom=0.02, reset_days=None, **H.limit_params()
    )
    costs = H.costs_at(50)
    ref, nt = HM.hold_mix(p, panel, costs), NPF.run(HM.hold_mix, p, panel, costs)
    for key in ("orders", "reasons", "in_wait", "held"):  # the decisions agree
        assert list(nt.attrs[key]) == list(ref.attrs[key])
    cols = ["ret", "position", "turnover", "cost", "w_BTC", "w_ETH"]
    worst = float(np.abs(nt[cols].to_numpy() - ref[cols].to_numpy()).max())
    if worst > NPF.TOL:
        problems.append(("nautilus_portfolio.run hold_mix", worst))
    assert not problems, problems


@pytest.mark.xfail(
    strict=True,
    reason="Q13: behind a brake the dip rule's buy-back restores the start's mix (nothing for all USDC)",
)
def test_q13_behind_a_brake_an_all_usdc_customer_s_buy_back_buys_crypto_back():
    panel = S.panel("crash80", 0)
    p = {"kind": "dip", "Y": 0.10, "Z": 0.05, "X": 0.25, "M": 1.0, "s0": 0.0, "f": 0.5, **H.limit_params()}
    res = DB.dip_buy(
        p,
        panel,
        H.costs_at(5000),
        DB.dip_signal(panel, 0.5),
        brake=PR.parse_brake("A", 0.10, "wait30", "counts"),
        brake_signal=PR.index_signal(panel, 0.5),
    )
    backs = [
        v for why, v in zip(res.attrs["reasons"], res.attrs["order_targets"], strict=True) if why == "buyback"
    ]
    assert backs, "the brake sold and bought back"
    assert all(v.sum() > 0 for v in backs), "'after a sale it buys back automatically' (docs/app/features.md)"


@pytest.mark.xfail(
    strict=True,
    reason="Q14: a capped dip-ladder buy of a few cents is still sent and pays more gas than it buys",
)
def test_q14_no_ladder_order_pays_more_gas_than_it_buys():
    panel = S.panel("whipsaw", 0)
    costs = H.costs_at(5000)
    p = {"kind": "dip", "Y": 0.10, "Z": 0.001, "X": 0.25, "M": 1.0, "s0": 0.0, "f": 0.5, **H.limit_params()}
    b = DB.dip_buy(p, panel, costs, DB.dip_signal(panel, 0.5)).attrs["buys"]
    sent = b.loc[b["sent"] > 0, "sent"]
    assert (sent >= 2 * costs.gas_usd_per_trade).all()


@pytest.mark.xfail(
    strict=True, reason="Q15: docs/app/features.md says the buy-the-dip study is 'not yet run'"
)
def test_q15_the_app_docs_say_the_buy_the_dip_study_has_run():
    assert (ROOT / "research" / "buy-the-dip" / "RESULTS.md").exists()
    row = next(
        line
        for line in (ROOT / "docs" / "app" / "features.md").read_text().splitlines()
        if line.startswith("| Buy-the-dip rule")
    )
    assert "not yet run" not in row


@pytest.mark.xfail(
    strict=True, reason="Q16: nautilus_portfolio.run/wrap refuse vol_backtest and downvol_backtest"
)
def test_q16_the_volatility_rules_run_on_nautilus_through_wrap():
    lim, costs, panel = H.steady_limits(), H.costs_at(5_000), S.panel("crash80", seed=0)
    prm = {"lookback": 20, "target_vol": 0.6, "crypto_share": 0.6}
    for rule in (VS.vol_backtest, DV.downvol_backtest):
        ref = rule(prm, panel, limits=lim, costs=costs)
        nt = NPF.wrap(rule)(prm, panel, limits=lim, costs=costs)  # today: ValueError "not a portfolio rule"
        cols = ["ret", "position", "turnover", "cost", "w_BTC", "w_ETH"]
        np.testing.assert_allclose(nt[cols].to_numpy(), ref[cols].to_numpy(), rtol=0, atol=NPF.TOL)


@pytest.mark.xfail(
    strict=True, reason="Q17: protect my gains' time per bar grows with the history (one re-run per stop)"
)
def test_q17_protect_time_per_bar_does_not_grow_with_the_history():
    """Line A 10% with a wait30 buy-back on the 78% crypto mix: 6 years of hourly bars against 1 year. Measured
    2026-12-07: 30 us/bar at 8,760 bars (7 stops), 100 us/bar at 52,584 (40 stops): 3.4x."""
    panel = S.panel("hourly_long")
    tool = PR.tool_params((0.58, 0.20), H.steady_limits(), band=0.3, wait=1)
    brake = {"line": "A", "level": 0.10, "mode": "wait30", "reading": "counts"}
    per_bar = []
    for n in (8_760, 52_584):
        piece = panel.iloc[:n]
        sig = PR.index_signal(piece, 0.58 / 0.78)
        t = time.process_time()
        PR.protect({**tool, **brake}, piece, H.costs_at(5_000), sig)
        per_bar.append((time.process_time() - t) / n)
    assert per_bar[1] <= 1.5 * per_bar[0], (
        f"{1e6 * per_bar[0]:.1f} us/bar at 1 year, {1e6 * per_bar[1]:.1f} at 6"
    )
