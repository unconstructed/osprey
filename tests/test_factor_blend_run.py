"""factor-blend-stocks: the study script (research/factor-blend-stocks/run.py; PLAN.md sections 3-10, M1 and R1).
Synthetic and hand-built data only; no catalog of real returns is read."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from lab.costs.stocks import StockCosts
from lab.data import factors, sources, stocks
from lab.runner import plainmix as P
from lab.runner import portfolio as PF
from lab.validation import montecarlo as mc
from lab.validation import stats

REPO = Path(__file__).resolve().parents[1]


def load_run():
    spec = importlib.util.spec_from_file_location("factor_blend_run", REPO / "research" / "factor-blend-stocks" / "run.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["factor_blend_run"] = mod
    spec.loader.exec_module(mod)
    return mod


R = load_run()


# ------------------------------------------------------------------------------- independent statements (the test's)


def my_cagr(r: pd.Series) -> float:
    days = (r.index[-1] - r.index[0]).days
    return float(np.prod(1.0 + r.to_numpy(float)) ** (365.25 / days) - 1.0)


def my_worst(r) -> float:
    equity = np.concatenate(([1.0], np.cumprod(1.0 + np.asarray(r, float))))
    return float(np.min(equity / np.maximum.accumulate(equity) - 1.0))


def my_boot(d, n=10_000, block=63) -> float:
    rng = np.random.default_rng(0)
    d = np.asarray(d, float)
    low = 0
    for _ in range(n):
        low += int(d[mc.stationary_bootstrap_indices(len(d), block, rng)].mean() <= 0.0)
    return (1 + low) / (n + 1)


def my_net(table: pd.DataFrame, market: str, k: float = 1.0) -> pd.DataFrame:
    fees = {"us": (0.0005, 0.0025, 0.0055, 0.0025), "dev": (0.0005, 0.0045, 0.0090, 0.0045)}[market]
    fee = dict(zip(("mkt", "val", "mom", "pro"), fees, strict=True))
    out = {}
    prev = None
    rows = []
    for day in table.index:
        rows.append(1.0 if prev is None else float((day - prev).days))
        prev = day
    d = np.array(rows)
    for col in ("mkt", "val", "mom", "pro", "val_lo", "mom_lo", "pro_lo"):
        c = fee[col.split("_")[0]] * k
        out[col] = (1.0 + table[col].to_numpy(float)) * (1.0 - c) ** (d / 365.25) - 1.0
    out["rf"] = table["rf"].to_numpy(float)
    return pd.DataFrame(out, index=table.index)


def years_ny(index) -> np.ndarray:
    return pd.DatetimeIndex(index).tz_convert("America/New_York").year.to_numpy()


# ------------------------------------------------------------------------------- pieces by hand


def test_net_returns_by_hand():
    idx = pd.DatetimeIndex(["2001-01-05", "2001-01-08", "2001-01-09"])  # Friday, Monday, Tuesday
    table = pd.DataFrame({c: [0.01, -0.02, 0.0] for c in factors.TABLE_COLUMNS}, index=idx)
    table["rf"] = [0.0001, 0.0002, 0.0003]
    net = R.net_returns(table, "us")
    assert net["val"].iloc[0] == 1.01 * (1 - 0.0025) ** (1 / 365.25) - 1
    assert net["mom"].iloc[1] == 0.98 * (1 - 0.0055) ** (3 / 365.25) - 1  # three calendar days of fee
    assert net["mom_lo"].iloc[1] == net["mom"].iloc[1]  # an anti sleeve pays its mirror's cost
    assert net["mkt"].iloc[2] == (1 - 0.0005) ** (1 / 365.25) - 1
    assert net["rf"].tolist() == [0.0001, 0.0002, 0.0003]  # T-bills pay no fee
    net2 = R.net_returns(table, "dev", 2.0)
    # numpy's vector power can differ from Python's scalar ** in the last bit, so the 2x row is written out on arrays,
    # with the calendar days (1, 3, 1) typed by hand
    days = np.array([1.0, 3.0, 1.0]) / 365.25
    assert net2["mom"].tolist() == ((1.0 + np.array([0.01, -0.02, 0.0])) * (1.0 - 0.0090 * 2.0) ** days - 1.0).tolist()
    assert net2["val"].tolist() == ((1.0 + np.array([0.01, -0.02, 0.0])) * (1.0 - 0.0045 * 2.0) ** days - 1.0).tolist()
    pd.testing.assert_frame_equal(net, my_net(table, "us"), check_exact=True)


def test_spans_dev_start_and_the_missing_value_stop():
    idx = pd.bdate_range("1990-10-29", "1990-11-09")
    table = pd.DataFrame({c: 0.001 for c in factors.TABLE_COLUMNS}, index=idx)
    table.loc[: "1990-10-31", ["mom", "mom_lo"]] = np.nan
    assert R.dev_start(table) == pd.Timestamp("1990-11-01")
    part = R.span_of(table, pd.Timestamp("1990-11-01"), pd.Timestamp("1990-11-06"))
    assert list(part.index) == list(pd.bdate_range("1990-11-01", "1990-11-06"))
    with pytest.raises(R.Stop, match="no return on 1990-10-29"):
        R.span_of(table, pd.Timestamp("1990-10-29"), pd.Timestamp("1990-11-09"))
    with pytest.raises(R.Stop, match="fewer than 2 rows"):
        R.span_of(table, pd.Timestamp("1990-11-09"), pd.Timestamp("1990-11-09"))
    with pytest.raises(R.Stop, match="no developed day"):
        R.dev_start(table.assign(pro=np.nan))


def test_check_table_stop_rules_3_and_4():
    t = pd.DataFrame({c: [0.0, 0.0] for c in factors.TABLE_COLUMNS},
                     index=pd.DatetimeIndex(["1976-01-02", "2014-12-31"]))
    assert R.check_table(t, "us") is t
    with pytest.raises(R.Stop, match="stop rule 3: a us row after 2014-12-31"):
        R.check_table(t.rename(index={pd.Timestamp("2014-12-31"): pd.Timestamp("2015-01-02")}), "us")
    with pytest.raises(R.Stop, match="stop rule 3: a US row before 1976-01-01"):
        R.check_table(t.rename(index={pd.Timestamp("1976-01-02"): pd.Timestamp("1975-12-31")}), "us")
    assert len(R.check_table(t.rename(index={pd.Timestamp("1976-01-02"): pd.Timestamp("1975-12-31")}), "dev")) == 2
    with pytest.raises(R.Stop, match="stop rule 4"):
        R.check_table(t.rename(columns={"val": "value"}), "us")


def test_measures_by_hand():
    idx = stocks.close_times(pd.DatetimeIndex(["2000-12-29", "2001-01-02", "2001-06-29", "2001-12-31", "2002-01-02"]))
    f = pd.Series([0.0, 0.10, -0.05, 0.02, 0.01], index=idx)
    m = pd.Series([0.0, 0.05, -0.10, 0.00, 0.02], index=idx)
    assert R.cagr(f) == pytest.approx(my_cagr(f), rel=1e-15)
    assert R.worst(f) == my_worst(f) == pytest.approx(-0.05, rel=1e-12)
    assert R.rel(f, m).iloc[2] == 0.95 / 0.90 - 1
    yr = R.year_returns(f)
    assert yr.loc[2001] == pytest.approx(1.10 * 0.95 * 1.02 - 1, rel=1e-14) and yr.loc[2002] == pytest.approx(0.01)
    assert R.top_lead_years(f, m) == [2000, 2001]  # leads: 2000 0, 2001 0.121, 2002 -0.01
    zero = pd.Series(0.0, index=idx)
    assert R.top_lead_years(zero, zero) == [2000, 2001]  # ties go to the earlier years
    assert list(R.without_years(f, [2001]).index) == [idx[0], idx[4]]
    lead = ((1.0 + f) - (1.0 + m)).to_numpy()  # one row in each of the five months
    assert R.month_t(f, m) == lead.mean() / (lead.std(ddof=1) / np.sqrt(5))
    d = R.describe(f, m)
    years = (idx[-1] - idx[0]).days / 365.25
    assert d["behind_m"] == my_worst(R.rel(f, m)) and d["sharpe"] == stats.annualized_sharpe(f.to_numpy(), 4 / years)


def test_boot_p_and_the_monte_carlo_by_hand(monkeypatch):
    monkeypatch.setattr(R, "N_BOOT", 300)
    up = np.full(50, 0.001)
    assert R.boot_p(up) == 1 / 301 and R.boot_p(-up) == 1.0
    rng = np.random.default_rng(5)
    d = rng.normal(0.0002, 0.01, 400)
    assert R.boot_p(d) == my_boot(d, n=300)
    r = rng.normal(0.0003, 0.01, 400)
    assert R.mc_p95(r) == np.percentile(mc.block_bootstrap_drawdowns(r, 63, 300, 0), 5)


def numbers(**edits) -> dict:
    """Numbers where every item holds; ``edits`` replace (path with '__') -> value."""
    n = {
        "G1": {"G1": True, "G2": True}, "G4": {"f": -0.5, "m": -0.6}, "G6a": {"p": 0.01}, "G6b": {"dsr": 0.99},
        "G7": {"G1": True, "G2": True}, "G8": {"G1": True, "G2": True}, "R": {"G1": True, "G2": True, "p": 0.01},
        "E1": {"f": -0.1, "V": -0.2, "Mo": -0.3, "P": -0.25}, "E2": {"p": 0.01},
    }
    for key, value in edits.items():
        a, b = key.split("__")
        n[a][b] = value
    return n


def test_items_and_the_verdict_at_their_boundaries():
    assert R.items_and_verdict(numbers())["verdict"] == "CANDIDATE"
    assert R.items_and_verdict(numbers(G4__f=-0.6))["items"]["G4"] is True  # equal falls hold
    assert R.items_and_verdict(numbers(G4__f=np.nextafter(-0.6, -1)))["items"]["G4"] is False
    assert R.items_and_verdict(numbers(G6a__p=500 / 10_001))["verdict"] == "CANDIDATE"  # 0.049995
    out = R.items_and_verdict(numbers(G6a__p=501 / 10_001))
    assert out["verdict"] == "NO EDGE" and out["failed"] == ["G6a"]
    assert R.items_and_verdict(numbers(G6b__dsr=0.95))["items"]["G6b"] is True
    assert R.items_and_verdict(numbers(G6b__dsr=np.nextafter(0.95, 0)))["verdict"] == "NOT A CANDIDATE"
    assert R.items_and_verdict(numbers(R__p=0.0501))["verdict"] == "NO EDGE"  # R's bootstrap
    out = R.items_and_verdict(numbers(R__G2=False))
    assert out["verdict"] == "NOT A CANDIDATE" and out["failed"] == ["R"]
    assert R.items_and_verdict(numbers(E1__f=-0.2))["items"]["E1"] is False  # shallower is strict
    assert R.items_and_verdict(numbers(E1__f=np.nextafter(-0.2, 0)))["items"]["E1"] is True
    assert R.items_and_verdict(numbers(E2__p=0.05))["items"]["E2"] is True
    for key in ("G4__f", "G6a__p", "G6b__dsr", "E2__p", "R__p", "E1__f"):  # a missing number fails
        out = R.items_and_verdict(numbers(**{key: float("nan")}))
        assert out["verdict"] != "CANDIDATE"
    for key in ("G1__G1", "G1__G2", "G7__G1", "G8__G2"):
        assert R.items_and_verdict(numbers(**{key: False}))["verdict"] == "NOT A CANDIDATE"


def test_g12_at_equality():
    idx = stocks.close_times(pd.bdate_range("2001-01-01", periods=4))
    r = pd.Series([0.0, 0.01, -0.02, 0.01], index=idx)
    assert R.g12(r, r.copy())["G1"] and R.g12(r, r.copy())["G2"]
    lower = r.copy()
    lower.iloc[3] = 0.0099  # less growth, and the fall before it is still the worst
    out = R.g12(lower, r)
    assert not out["G1"] and out["G2"]


def test_no_look_ahead_in_the_costs_and_the_runs():
    tables = R.synthetic_tables(11)
    cut = pd.Timestamp("2004-06-15")
    tampered = tables["us"].copy()
    tampered.loc[tampered.index >= cut, ["val", "mom", "pro", "mkt"]] *= -3.0
    net, net_t = R.net_returns(tables["us"], "us"), R.net_returns(tampered, "us")
    assert net.loc[net.index < cut].equals(net_t.loc[net_t.index < cut])
    costs = StockCosts.from_yaml()
    a = R.span_of(net, pd.Timestamp("2003-01-01"), pd.Timestamp("2005-12-31"))
    b = R.span_of(net_t, pd.Timestamp("2003-01-01"), pd.Timestamp("2005-12-31"))
    ra, rb = R.run_mix(a, R.MIXES["F"], costs, "t"), R.run_mix(b, R.MIXES["F"], costs, "t")
    before = ra.index < stocks.close_times(pd.DatetimeIndex([cut]))[0]
    assert ra.loc[before].equals(rb.loc[before])
    assert not ra["ret"].equals(rb["ret"])
    assert ra.attrs["order_rows"][ra.attrs["order_rows"] < before.sum()].tolist() == \
        rb.attrs["order_rows"][rb.attrs["order_rows"] < before.sum()].tolist()


def test_stop_rule_5_fires_when_the_engines_differ(monkeypatch):
    net = R.net_returns(R.synthetic_tables(2)["us"], "us")
    part = R.span_of(net, pd.Timestamp("2010-01-01"), pd.Timestamp("2010-12-31"))

    def off(rule, params, panel, costs):
        res = rule(params, panel, costs)
        res["ret"] = res["ret"] + 2e-9
        return res

    monkeypatch.setattr(R, "NP", SimpleNamespace(run=off))
    with pytest.raises(R.Stop, match="stop rule 5"):
        R.run_mix(part, R.MIXES["F"], StockCosts.from_yaml(), "t")
    monkeypatch.setattr(R, "NP", SimpleNamespace(run=lambda rule, *a: rule(*a)))
    assert R.run_mix(part, R.MIXES["F"], StockCosts.from_yaml(), "t")["ret"].iloc[1] < 0  # equal engines pass


# ------------------------------------------------------------------------------- a dry run, every number recomputed


@pytest.fixture(scope="module")
def dry(tmp_path_factory):
    out = tmp_path_factory.mktemp("fb")
    assert R.main(["--synthetic", "7", "--out-dir", str(out)]) == 0
    run_dir = out / "run0"
    summary = json.loads((run_dir / "summary.json").read_text())
    series = {s: pd.read_parquet(run_dir / f"series_{s}.parquet") for s in ("us", "deep", "dev")}
    return summary, series, R.synthetic_tables(7), run_dir


def test_the_stored_series_are_the_reference_engine_on_net_returns_by_hand(dry):
    summary, series, tables, _ = dry
    costs = StockCosts.from_yaml()
    names = {"VAL": "val", "MOM": "mom", "PRO": "pro", "MKT": "mkt", "VAL-LO": "val_lo", "MOM-LO": "mom_lo",
             "PRO-LO": "pro_lo"}
    spans = {s: (pd.Timestamp(a), pd.Timestamp(b)) for s, (a, b) in summary["spans"].items()}
    assert spans["us"] == (pd.Timestamp("1993-01-01"), pd.Timestamp("2014-12-31"))
    assert spans["deep"] == (pd.Timestamp("1976-01-01"), pd.Timestamp("1992-12-31"))
    assert spans["dev"][0] == pd.Timestamp("1990-11-01")  # the synthetic momentum starts there, as the file does
    for span, (a, b) in spans.items():
        market = "dev" if span == "dev" else "us"
        for k, mult in ((1.0, costs), (2.0, costs.stressed(2.0))):
            net = my_net(tables[market], market, k)
            part = net.loc[(net.index >= a) & (net.index <= b)]
            assert not part.isna().any().any() and summary["rows"][span] == len(part)
            for name, targets in R.MIXES.items():
                if k == 2.0 and name != "F":
                    continue
                frames = {asset: stocks.index_bars(part[names[asset]]) for asset in targets}
                ref = P.plain_mix({"targets": targets, "band": 0.05}, PF.make_mix_panel(frames, snapshot_id="x"), mult)
                col = name if k == 1.0 else "F2x"
                assert np.max(np.abs(series[span][col].to_numpy() - ref["ret"].to_numpy())) <= 1e-9, (span, col)


def test_every_gated_number_and_the_verdict_are_recomputed(dry):
    summary, series, _, _ = dry
    n = summary["numbers"]
    us, dv = series["us"], series["dev"]
    f, m = us["F"], us["M"]
    assert n["G1"]["cagr_f"] == pytest.approx(my_cagr(f), rel=1e-12) and n["G1"]["worst_m"] == my_worst(m)
    assert n["G1"]["G1"] == (my_cagr(f) >= my_cagr(m)) and n["G1"]["G2"] == (my_worst(f) >= my_worst(m))
    assert n["G4"]["f"] == np.percentile(mc.block_bootstrap_drawdowns(f.to_numpy(), 63, 10_000, 0), 5)
    assert n["G4"]["m"] == np.percentile(mc.block_bootstrap_drawdowns(m.to_numpy(), 63, 10_000, 0), 5)
    assert n["G6a"]["p"] == my_boot((f - m).to_numpy())
    trial = [stats.sharpe(us[k].to_numpy()) for k in ("F", "V", "Mo", "P", "A")]
    assert n["G6b"]["dsr"] == stats.deflated_sharpe_ratio(f.to_numpy(), trial, n_trials=12)["dsr"]
    assert n["G6b"]["n_trials"] == 12
    lead = {y: np.prod(1 + f[years_ny(f.index) == y]) - np.prod(1 + m[years_ny(m.index) == y])
            for y in sorted(set(years_ny(f.index)))}
    top = sorted(sorted(lead, key=lambda y: -lead[y])[:2])
    assert n["G7"]["years_removed"] == top
    keep = ~np.isin(years_ny(f.index), top)
    assert n["G7"]["cagr_f"] == pytest.approx(my_cagr(f[keep]), rel=1e-12)
    assert n["G7"]["worst_m"] == my_worst(m[keep])
    assert n["G8"]["cagr_f"] == pytest.approx(my_cagr(us["F2x"]), rel=1e-12) and n["G8"]["cagr_m"] == n["G1"]["cagr_m"]
    assert n["R"]["p"] == my_boot((dv["F"] - dv["M"]).to_numpy()) and n["R"]["start"] == "1990-11-01"
    assert n["R"]["worst_f"] == my_worst(dv["F"])
    for k in ("V", "Mo", "P"):
        assert n["E1"][k] == my_worst((1 + us[k]) / (1 + m) - 1)
    assert n["E1"]["f"] == my_worst((1 + f) / (1 + m) - 1)
    assert n["E2"]["p"] == my_boot((f - us["A"]).to_numpy())
    items = {
        "G1": n["G1"]["G1"], "G2": n["G1"]["G2"], "G4": n["G4"]["f"] >= n["G4"]["m"], "G6a": n["G6a"]["p"] <= 0.05,
        "G6b": n["G6b"]["dsr"] >= 0.95, "G7": n["G7"]["G1"] and n["G7"]["G2"], "G8": n["G8"]["G1"] and n["G8"]["G2"],
        "R": n["R"]["G1"] and n["R"]["G2"] and n["R"]["p"] <= 0.05,
        "E1": n["E1"]["f"] > max(n["E1"]["V"], n["E1"]["Mo"], n["E1"]["P"]), "E2": n["E2"]["p"] <= 0.05,
    }
    assert summary["items"] == items
    if not items["G6a"] or n["R"]["p"] > 0.05:
        assert summary["verdict"] == "NO EDGE"
    else:
        assert summary["verdict"] == ("CANDIDATE" if all(items.values()) else "NOT A CANDIDATE")


def test_every_reported_number_is_recomputed(dry):
    summary, series, tables, _ = dry
    rep = summary["reported"]
    for span, s in series.items():
        r, mm = rep[span], s["M"]
        for k in s:
            years = (s.index[-1] - s.index[0]).days / 365.25
            assert r["runs"][k]["cagr"] == pytest.approx(my_cagr(s[k]), rel=1e-12)
            assert r["runs"][k]["worst"] == my_worst(s[k])
            assert r["runs"][k]["sharpe"] == pytest.approx(stats.annualized_sharpe(s[k].to_numpy(), (len(s) - 1) / years))
            assert r["runs"][k]["behind_m"] == my_worst((1 + s[k]) / (1 + mm) - 1)
        corr = np.corrcoef([(s[k] - mm).to_numpy() for k in ("V", "Mo", "P")])
        assert r["lead_corr"]["V"]["Mo"] == pytest.approx(corr[0, 1], abs=1e-6)
        assert r["lead_corr"]["Mo"]["P"] == pytest.approx(corr[1, 2], abs=1e-6)
        yr = {int(y): float(np.prod(1 + s["F"][years_ny(s.index) == y]) - np.prod(1 + mm[years_ny(s.index) == y]))
              for y in sorted(set(years_ny(s.index)))}
        got = {int(k): v for k, v in r["lead_by_year"].items()}
        assert set(got) == set(yr) and all(got[y] == pytest.approx(yr[y], abs=1e-6) for y in yr)
        assert r["break_even_cost"] == pytest.approx(1 - (1 + my_cagr(mm)) / (1 + my_cagr(s["F"])), rel=1e-12)
        assert r["F_2x"]["cagr_f"] == pytest.approx(my_cagr(s["F2x"]), rel=1e-12)
        assert r["trades_F"]["orders"] >= 1 and r["trades_F"]["fills"] == 3 * r["trades_F"]["orders"]
    assert rep["deep"]["p_F_minus_M"] == my_boot((series["deep"]["F"] - series["deep"]["M"]).to_numpy())
    us = series["us"]
    trial = [stats.sharpe(us[k].to_numpy()) for k in ("F", "V", "Mo", "P", "A")]
    assert rep["strict_dsr"] == stats.deflated_sharpe_ratio(us["F"].to_numpy(), trial, n_trials=12 + 19_722)["dsr"]
    net = my_net(tables["us"], "us")
    part = net.loc[(net.index >= pd.Timestamp("1993-01-01")) & (net.index <= pd.Timestamp("2014-12-31"))]
    names = {"VAL": "val", "MOM": "mom", "PRO": "pro", "MKT": "mkt", "TBILL": "rf"}
    six = {}
    for k, targets in (("F", {"VAL": 0.2, "MOM": 0.2, "PRO": 0.2, "TBILL": 0.4}), ("M", {"MKT": 0.6, "TBILL": 0.4})):
        frames = {a: stocks.index_bars(part[names[a]]) for a in targets}
        six[k] = P.plain_mix({"targets": targets, "band": 0.05}, PF.make_mix_panel(frames, snapshot_id="x"),
                             StockCosts.from_yaml())["ret"]
    for k in ("F", "M"):
        assert rep["mix_60_40"][k]["cagr"] == pytest.approx(my_cagr(six[k]), rel=1e-9)
        assert rep["mix_60_40"][k]["worst"] == pytest.approx(my_worst(six[k]), rel=1e-9)


def test_a_dry_run_writes_its_start_record_and_no_runlog(dry):
    summary, _, _, run_dir = dry
    start = json.loads((run_dir / "start.json").read_text())
    assert start["real"] is False and start["synthetic_seed"] == 7 and set(start["hashes"]) == set(R.FROZEN)
    assert summary["snapshot_id"] == "synthetic" and summary["raw_sha256"] is None
    assert set(summary["items"]) == {"G1", "G2", "G4", "G6a", "G6b", "G7", "G8", "R", "E1", "E2"}


# ------------------------------------------------------------------------------- guards and the real path


def test_dry_runs_never_write_into_the_repo_and_run_0_runs_once(tmp_path, capsys):
    assert R.main(["--synthetic", "1", "--out-dir", str(REPO / "results" / "x")]) == 2
    assert R.main(["--synthetic", "1"]) == 2  # the default folder is in the repo
    assert "never writes into the repo" in capsys.readouterr().err
    assert not (REPO / "results" / "x").exists()
    (tmp_path / "run0").mkdir()
    assert R.main(["--synthetic", "1", "--out-dir", str(tmp_path)]) == 2
    assert "runs once" in capsys.readouterr().err


@pytest.fixture
def stand_in(tmp_path, monkeypatch):
    """A real run's folders and records, all under tmp_path; a clean tree; P1 and A1 written."""
    plan = tmp_path / "PLAN.md"
    plan.write_text("## Amendments\n\n- **P1 (date).** prior trials\n- **A1 (date).** timing\n")
    monkeypatch.setattr(R, "PLAN", plan)
    monkeypatch.setattr(R, "RUNLOG", tmp_path / "RUNLOG.jsonl")
    monkeypatch.setattr(R, "DEFAULT_OUT", tmp_path / "results")
    monkeypatch.setattr(R, "PRIOR_TRIALS", 1000)
    monkeypatch.setattr(R, "A1_CPU_MIN", 1.0)
    monkeypatch.setattr(R, "git_state", lambda: {"commit": "abc", "dirty": False})
    monkeypatch.setattr(R, "N_BOOT", 200)
    snap = {"snapshot_id": "s1", "raw": {"f.zip": {"sha256": "h"}}}
    monkeypatch.setattr(R, "real_tables", lambda: (R.synthetic_tables(3), snap))
    return tmp_path


def test_the_real_guards(stand_in, monkeypatch):
    assert R.real_guards(None) is None
    assert "writes only to" in R.real_guards(stand_in / "elsewhere")
    monkeypatch.setattr(R, "git_state", lambda: {"commit": "abc", "dirty": True})
    assert "dirty" in R.real_guards(None)
    monkeypatch.setattr(R, "git_state", lambda: {"commit": "abc", "dirty": False})
    monkeypatch.setattr(R, "PRIOR_TRIALS", None)
    assert "P1 and A1" in R.real_guards(None)
    monkeypatch.setattr(R, "PRIOR_TRIALS", 1000)
    R.PLAN.write_text("- **P1 (date).** only\n")
    assert "P1 and A1" in R.real_guards(None)
    R.PLAN.write_text("- **P1 (date).** x\n- **A1 (date).** y\n")
    monkeypatch.setattr(R, "A1_CPU_MIN", 60.5)
    assert "stop rule 7" in R.real_guards(None)
    monkeypatch.setattr(R, "A1_CPU_MIN", 60.0)  # exactly the limit starts
    assert R.real_guards(None) is None
    R.RUNLOG.write_text(json.dumps({"event": "start", "run": 0}) + "\n")
    assert "already recorded" in R.real_guards(None)


def test_p1_and_a1_are_the_plan_s():
    plan = R.PLAN.read_text()
    assert R.PRIOR_TRIALS == 19_722 and "Prior trials: **19,722**" in plan and "12 + 19,722 = **19,734**" in plan
    assert R.A1_CPU_MIN == 0.25 and "**0.25 CPU-minutes**" in plan and R.A1_CPU_MIN <= R.CPU_LIMIT_MIN
    assert plan.count("- **P1 ") == 1 and plan.count("- **A1 ") == 1


def test_a_real_run_end_to_end_with_stand_ins(stand_in, capsys):
    assert R.main([]) == 0
    events = [json.loads(line) for line in R.RUNLOG.read_text().splitlines()]
    assert [e["event"] for e in events] == ["start", "end"] and events[0]["commit"] == "abc"
    summary = json.loads((stand_in / "results" / "run0" / "summary.json").read_text())
    assert summary["snapshot_id"] == "s1" and summary["raw_sha256"] == {"f.zip": "h"}
    assert events[1]["verdict"] == summary["verdict"]
    f = pd.read_parquet(stand_in / "results" / "run0" / "series_us.parquet")["F"].to_numpy()
    trial = [stats.sharpe(pd.read_parquet(stand_in / "results" / "run0" / "series_us.parquet")[k].to_numpy())
             for k in ("F", "V", "Mo", "P", "A")]
    assert summary["reported"]["strict_dsr"] == stats.deflated_sharpe_ratio(f, trial, n_trials=1012)["dsr"]
    assert R.main([]) == 2 and "already recorded" in capsys.readouterr().err


def test_a_stop_and_a_crash_are_recorded(stand_in, monkeypatch, capsys):
    bad = R.synthetic_tables(3)
    bad["us"].loc[pd.Timestamp("2001-06-01"), "pro"] = np.nan
    monkeypatch.setattr(R, "real_tables", lambda: (bad, {"snapshot_id": "s1", "raw": {}}))
    assert R.main([]) == 3
    assert "no return on 2001-06-01" in capsys.readouterr().err
    summary = json.loads((stand_in / "results" / "run0" / "summary.json").read_text())
    assert "stopped" in summary and "verdict" not in summary
    assert [json.loads(x)["event"] for x in R.RUNLOG.read_text().splitlines()] == ["start", "stop"]
    R.RUNLOG.unlink()
    import shutil

    shutil.rmtree(stand_in / "results")

    def boom():
        raise RuntimeError("disk gone")

    monkeypatch.setattr(R, "real_tables", boom)
    with pytest.raises(RuntimeError, match="disk gone"):
        R.main([])
    assert "crashed" in json.loads((stand_in / "results" / "run0" / "summary.json").read_text())
    assert [json.loads(x)["event"] for x in R.RUNLOG.read_text().splitlines()] == ["start", "crash"]


def test_a_hashed_file_changing_during_the_run_stops_it(stand_in, monkeypatch):
    calls = []

    def hashes():
        calls.append(1)
        return {"x": str(len(calls))}

    monkeypatch.setattr(R, "frozen_hashes", hashes)
    monkeypatch.setattr(R, "run", lambda tables, out, sid: {"verdict": "x", "failed": []})
    assert R.main([]) == 3
    assert "changed during the run" in (stand_in / "results" / "run0" / "summary.json").read_text()


def write_catalog(cat: Path) -> None:
    stored = {}
    days = pd.DatetimeIndex(["1976-01-02", "1976-01-05", "2014-12-31", "2015-01-02"])
    for market in factors.MARKETS:
        frame = pd.DataFrame({c: 0.001 for c in factors.TABLE_COLUMNS}, index=stocks.close_times(days))
        cat.mkdir(parents=True, exist_ok=True)
        frame.to_parquet(cat / f"{market}.parquet")
        stored[f"{market}.parquet"] = {"sha256": sources.sha256_file(cat / f"{market}.parquet")}
    (cat / "SNAPSHOT.json").write_text(json.dumps({"snapshot_id": "c1", "stored": stored, "raw": {}}))


def test_real_tables_read_through_2014_by_trading_date_and_stop_on_a_changed_file(tmp_path):
    write_catalog(tmp_path / "cat")
    tables, snap = R.real_tables(tmp_path / "cat")
    assert snap["snapshot_id"] == "c1"
    for t in tables.values():
        assert list(t.index) == list(pd.DatetimeIndex(["1976-01-02", "1976-01-05", "2014-12-31"]))
    frame = pd.read_parquet(tmp_path / "cat" / "us.parquet")
    frame.iloc[0, 0] = 0.5
    frame.to_parquet(tmp_path / "cat" / "us.parquet")
    with pytest.raises(R.Stop, match="stop rule 4: us.parquet changed"):
        R.real_tables(tmp_path / "cat")


def test_the_a1_projection(monkeypatch, capsys):
    monkeypatch.setattr(R, "N_BOOT", 50)
    p = R.projection()
    total = (p["runs"] * p["seconds_per_run"] + p["bootstraps"] * p["seconds_per_bootstrap"]
             + p["monte_carlos"] * p["seconds_per_monte_carlo"]) / 60
    assert (p["runs"], p["bootstraps"], p["monte_carlos"]) == (23, 5, 2) and p["cpu_minutes"] == total
    assert R.main(["--time"]) == 0 and "cpu_minutes" in capsys.readouterr().out
