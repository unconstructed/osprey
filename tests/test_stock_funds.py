"""Real fund prices for the stock mixes (lab/data/funds.py, research/stock-mixes/run_funds.py; PLAN.md section 8).
Hand-built Tiingo-style files and synthetic panels in tmp_path only; no network."""

from __future__ import annotations

import importlib.util
import json
import sys

import numpy as np
import pytest

from lab.config import REPO_ROOT
from lab.costs.stocks import StockCosts
from lab.data import funds, sources, stocks
from lab.runner import nautilus_portfolio as NP
from lab.runner import plainmix as P
from lab.runner import trendswitch as T
from lab.validation import montecarlo as mc

HERE = REPO_ROOT / "research" / "stock-mixes"


def load():
    sys.path.insert(0, str(HERE))
    spec = importlib.util.spec_from_file_location("sm_funds", HERE / "run_funds.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sm_funds"] = mod
    spec.loader.exec_module(mod)
    return mod


F = load()


def write(tmp_path, ticker, rows):
    lines = [funds.HEADER] + [f"{d},{p},{p},{p},{p},100,{p},{p},{p},{p},100,0.0,1.0" for d, p in rows]
    (tmp_path / f"{ticker}.csv").write_text("\n".join(lines) + "\n")
    return sources.sha256_bytes((tmp_path / f"{ticker}.csv").read_bytes())


def build(tmp_path):
    days = ["2010-01-04", "2010-01-05", "2010-01-06", "2010-01-07", "2010-01-08"]
    pins = {}
    pins["SPY"] = write(tmp_path, "SPY", [("2010-01-01", 99)] + list(zip(days, [100, 110, 99, 99, 108.9], strict=True)))
    pins["VEU"] = write(tmp_path, "VEU", list(zip(days, [50, 55, 60, 30, 30], strict=True)))
    pins["VXUS"] = write(tmp_path, "VXUS", list(zip(days[2:], [10, 12, 6], strict=True)))
    pins["BND"] = write(tmp_path, "BND", list(zip(days, [80, 80, 88, 88, 88], strict=True)))
    pins["BIL"] = write(tmp_path, "BIL", list(zip(days[1:], [40, 40, 40.4, 40.4], strict=True)))
    return pins


def rets(frame):
    c = frame["close"].to_numpy()
    return np.concatenate([[c[0] / 100 - 1], c[1:] / c[:-1] - 1])


def test_fund_bars_by_hand(tmp_path):
    pins = build(tmp_path)
    b = funds.fund_bars("2010-01-08", tmp_path, pins)
    # starts on BIL's first day (the latest start of SPY, VEU, BND and BIL); every fund on the same dates
    assert [str(i.date()) for i in b["MKT"].index] == ["2010-01-05", "2010-01-06", "2010-01-07", "2010-01-08"]
    assert all(v.index.equals(b["MKT"].index) for v in b.values())
    assert rets(b["MKT"]) == pytest.approx([0, -0.1, 0, 0.1])
    # VEU's return on 01-06 (VXUS's first row), VXUS's from its second row on
    assert rets(b["INTL"]) == pytest.approx([0, 60 / 55 - 1, 0.2, -0.5])
    assert rets(b["BOND"]) == pytest.approx([0, 0.1, 0, 0])
    assert rets(b["TBILL"]) == pytest.approx([0, 0, 0.01, 0])
    assert len(funds.fund_bars("2010-01-07", tmp_path, pins)["MKT"]) == 3  # nothing after end_day


def test_load_fund_refusals(tmp_path):
    pins = build(tmp_path)
    with pytest.raises(stocks.StockDataError, match="not the pinned SPY"):
        funds.load_fund("SPY", tmp_path, {**pins, "SPY": "0" * 64})
    (tmp_path / "BND.csv").write_text("date,close\n2010-01-04,1\n")
    with pytest.raises(stocks.StockDataError, match="header"):
        funds.load_fund("BND", tmp_path, {**pins, "BND": sources.sha256_bytes((tmp_path / "BND.csv").read_bytes())})
    for rows in ([("2010-01-05", 1), ("2010-01-04", 1)], [("2010-01-04", 1), ("2010-01-04", 1)],
                 [("2010-01-04", 0)]):
        sha = write(tmp_path, "BIL", rows)
        with pytest.raises(stocks.StockDataError, match="strictly increasing"):
            funds.load_fund("BIL", tmp_path, {**pins, "BIL": sha})


def test_a_vxus_gap_is_refused(tmp_path):
    pins = build(tmp_path)
    pins["VXUS"] = write(tmp_path, "VXUS", [("2010-01-06", 10), ("2010-01-08", 6)])
    with pytest.raises(stocks.StockDataError, match="VXUS"):
        funds.fund_bars("2010-01-08", tmp_path, pins)


def test_the_real_files_are_pinned():
    assert set(funds.SHA256) == {"SPY", "VEU", "VXUS", "BND", "BIL"}
    assert F.END_DAY == "2026-12-15" and set(F.DROPS) == {"2008-09", "2020", "2022"}
    mixes = F.chosen(HERE / "summary_intl.json")
    assert mixes["balanced"]["targets"]["targets"] == {"MKT": 0.28, "INTL": 0.12, "BOND": 0.6, "TBILL": 0.0}
    assert [m["budget"] for m in mixes.values()] == [0.1, 0.2, 0.3, 0.4, 0.5]


def test_a_dry_run_is_recomputed(tmp_path):
    assert F.main(["--fast", "--out-dir", str(tmp_path)]) == 0
    s = json.loads((tmp_path / "summary.json").read_text())
    bars = F.R.synthetic_panel(True)
    costs = StockCosts.from_yaml()
    mixes = F.chosen(HERE / "summary_intl.json")
    for lvl in [*F.R.LEVELS, "spy_only"]:
        t = F.SPY_ONLY if lvl == "spy_only" else mixes[lvl]["targets"]["targets"]
        m = s["levels"][lvl]
        assert m["targets"] == t
        res = NP.run(P.plain_mix, {"targets": t, "band": 0.05}, bars, costs)
        ret = res["ret"]
        years = (ret.index[-1] - ret.index[0]).days / 365.25
        assert m["1x"]["cagr"] == pytest.approx(np.prod(1 + ret) ** (1 / years) - 1, rel=1e-12)
        r2 = NP.run(P.plain_mix, {"targets": t, "band": 0.05}, bars, costs.stressed(2.0))["ret"]
        assert m["2x"]["cagr"] == pytest.approx(np.prod(1 + r2) ** (1 / years) - 1, rel=1e-12)
        assert set(m["drops"]) == {"2008-09", "2020", "2022"}
        for k, (a, b) in F.DROPS.items():
            assert m["drops"][k] == pytest.approx(T.window_drawdown(ret, a, b))
        dd = mc.block_bootstrap_drawdowns(ret.to_numpy(), mean_block=60, n_sims=200, seed=0)
        assert m["mc_p95"] == pytest.approx(np.percentile(dd, 5))
        if lvl != "spy_only":
            assert m["mc_past_budget"] == (-m["mc_p95"] > m["budget"])
            assert m["drops_past_budget"] == [k for k, v in m["drops"].items() if -v > m["budget"]]
    assert F.R.DROPS is not F.DROPS and len(F.R.DROPS) == 5  # the study's windows put back


def test_guards(tmp_path, monkeypatch):
    assert F.main(["--fast"]) == 2
    assert F.main(["--fast", "--out-dir", str(REPO_ROOT / "results" / "x")]) == 2
    monkeypatch.setattr(F.R, "git_state", lambda: ("abc", True))
    assert F.main([]) == 2
    monkeypatch.setattr(F.R, "git_state", lambda: ("abc", False))
    assert F.main(["--out-dir", str(tmp_path)]) == 2
    here = tmp_path / "here"
    here.mkdir()
    (here / "RUNLOG.jsonl").write_text(json.dumps({"event": "start", "mode": "funds"}) + "\n")
    monkeypatch.setattr(F, "HERE", here)
    assert F.main([]) == 2


def test_flags_by_hand():
    row = {"mc_p95": -0.3, "drops": {"2008-09": -0.3, "2020": -0.30000000000000004, "2022": -0.1}}
    assert F.flags(row, 0.3) == (False, ["2020"])
    assert F.flags({**row, "mc_p95": -0.30000000000000004}, 0.3) == (True, ["2020"])
    assert F.flags(row, 0.2) == (True, ["2008-09", "2020"])
