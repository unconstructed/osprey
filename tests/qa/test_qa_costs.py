"""QA journeys: the costs a customer pays (qa-tester round 1, `.claude/agents/qa-tester.md`).

Feature: ``reference.Costs`` (``from_yaml``, the slippage table, gas, ``stressed``, ``capital_usd``, ``zero``), the
NautilusTrader fee model ``lab/costs/fees.py`` (``DexFeeModel``, ``fee_usd``), ``config/costs.yaml`` and the small-coin
multiplier of ``lab/runner/momentum.py`` (``small_coin``, ``coin_costs``).

A customer trades every size from 1 USD to 5,000,000 USD (the table points 100, 1,000, 10,000 and 50,000 exactly,
between them, below 100 and above 50,000), at 1x and 2x costs, at every wallet size. The checks:

- the slippage as read equals an independent statement of the interpolation the code documents (linear in
  log10 size between points, flat below the smallest, flat above the largest because the last segment falls), is
  continuous at every point, and stays inside the measured values outside the table (never negative);
- ``stressed(2.0)`` doubles every component, gas included, and keeps the wallet size;
- ``config/costs.yaml`` as read equals AGENTS.md's quoted block, every key (finding Q11, fixed 2026-12-07), and the
  docs describe the measured slippage shape (finding Q4, fixed 2026-12-07);
- one fill on the reference engine, one fill on Nautilus (``nautilus.run``) and the fee model called directly
  charge the same USD to 1e-9 of the leg, at every size;
- the cost column a customer sees is the sum of that bar's legs' fees and gas (``portfolio`` and the multi-asset
  Nautilus runner, leg by leg), bars without a fill pay nothing, and 2x never ends above 1x;
- small coins pay pool fee and slippage x ``small_coin_cost_multiplier``, aggregator fee and gas unchanged, then
  the stress on everything, as ``config/costs.yaml`` says.

Synthetic data only; nothing here is a study result. Findings Q1-Q3 of this round are strict xfails in the round's
report, not here.
"""

from __future__ import annotations

import math
import re
import types
from pathlib import Path

import numpy as np
import pytest
import yaml
from hypothesis import example, given
from hypothesis import strategies as st

from lab.config import CONFIG_DIR
from lab.costs.fees import RECUT_TAG, DexFeeModel, fee_usd, intended_tag
from lab.runner import momentum as M
from lab.runner import nautilus as NT
from lab.runner import nautilus_portfolio as NP
from lab.runner import portfolio as pf
from lab.runner import reference as ref
from lab.runner.reference import Costs
from tests.qa import helpers as H
from tests.qa import scenarios as S

ROOT = Path(__file__).resolve().parents[2]
RAW = yaml.safe_load((Path(CONFIG_DIR) / "costs.yaml").read_text())
TABLE = sorted((float(k), float(v)) for k, v in RAW["slippage_bps"].items())  # read independently of Costs
POINTS = [size for size, _ in TABLE]
STRESSES = (1.0, 2.0)
RUN_CHECKED = H.run_checked  # resolved at import: the lazy re-export imports test modules (not inside @given)
# the customer's trade sizes: every table point, between, below the smallest and above the largest
SIZES = (1.0, 7.5, 50.0, 99.99, 100.0, 100.01, 316.227766, 999.0, 1000.0, 1001.0, 4321.0, 9999.99, 10000.0,
         10000.01, 22360.68, 49999.0, 50000.0, 50001.0, 123456.0, 1e6, 5e6)


def rows(name: str, cap: int) -> int:
    """A short panel for a scenario: at most ``cap`` rows, never outside the scenario's own bounds."""
    sc = S.SCENARIOS[name]
    return max(sc.min_n, min(sc.default_n, cap, sc.max_n or cap))


def my_slippage(x: float) -> float:
    """The documented interpolation, written out in the test: linear in ln(size) between points, flat below the
    smallest, above the largest the last segment's slope if it rises, else flat."""
    if x <= TABLE[0][0]:
        return TABLE[0][1]
    for (a, sa), (b, sb) in zip(TABLE, TABLE[1:], strict=False):
        if x <= b:
            return sa + (sb - sa) * (math.log(x) - math.log(a)) / (math.log(b) - math.log(a))
    (a, sa), (b, sb) = TABLE[-2], TABLE[-1]
    slope = max((sb - sa) / (math.log(b) - math.log(a)), 0.0)
    return sb + slope * (math.log(x) - math.log(b))


def my_fee(x: float, k: float = 1.0) -> float:
    """One swap's USD cost at stress k, from the raw YAML: k (pool + aggregator + slippage) x size + k gas."""
    bps = RAW["pool_fee_bps"] + RAW["aggregator_fee_bps"] + my_slippage(x)
    return k * (bps / 1e4 * x + RAW["gas_usd_per_trade"])


# ------------------------------------------------------------------------------------- the slippage table


@given(x=st.floats(0.0, 5e6, allow_nan=False))
@example(x=0.0)
@example(x=1.0)
@example(x=5e6)
def test_slippage_is_the_documented_interpolation_and_stays_inside_the_measured_values(x):
    c = Costs.from_yaml()
    s = c.slippage(x)
    assert s == pytest.approx(my_slippage(x), rel=0, abs=1e-9)
    lo, hi = min(b for _, b in TABLE), max(b for _, b in TABLE)
    assert lo <= s <= hi + 1e-12 and math.isfinite(s)  # never negative, never past the measured range
    assert c.rate(x) == pytest.approx((RAW["pool_fee_bps"] + RAW["aggregator_fee_bps"] + s) / 1e4, rel=1e-14)


@pytest.mark.parametrize("x", SIZES)
def test_slippage_at_every_customer_size(x):
    c = Costs.from_yaml()
    assert c.slippage(x) == pytest.approx(my_slippage(x), rel=0, abs=1e-9)
    if x <= POINTS[0]:
        assert c.slippage(x) == TABLE[0][1]  # flat below the smallest point
    if x >= POINTS[-1]:
        assert c.slippage(x) == TABLE[-1][1]  # the last segment falls, so held flat above (documented)


@pytest.mark.parametrize(("size", "bps"), TABLE)
def test_slippage_is_exact_and_continuous_at_every_measured_point(size, bps):
    c = Costs.from_yaml()
    assert c.slippage(size) == bps
    for eps in (1e-12, 1e-9, -1e-9, -1e-12):
        assert c.slippage(size * (1.0 + eps)) == pytest.approx(bps, abs=1e-6)


def test_the_customer_fee_in_usd_never_falls_with_size_for_btc_and_eth():
    """BTC and ETH: a bigger swap never costs fewer dollars (1x and 2x) on the measured table. (Small coins: Q1.)"""
    xs = np.geomspace(1.0, 5e6, 20_001)
    for k in STRESSES:
        c = Costs.from_yaml().stressed(k) if k != 1.0 else Costs.from_yaml()
        f = np.array([fee_usd(c, x) for x in xs])
        assert (np.diff(f) >= 0.0).all()


# ---------------------------------------------------------------------------------------- stress, config


@pytest.mark.parametrize("wallet", H.WALLETS)
def test_stressed_doubles_every_component_including_gas(wallet):
    base = H.costs_at(wallet)
    for doubled in (base.stressed(2.0), base.stressed(), H.costs_at(wallet, 2.0)):
        assert doubled.pool_fee_bps == 2.0 * base.pool_fee_bps
        assert doubled.aggregator_fee_bps == 2.0 * base.aggregator_fee_bps
        assert doubled.slippage_bps == tuple((s, 2.0 * b) for s, b in base.slippage_bps)
        assert doubled.gas_usd_per_trade == 2.0 * base.gas_usd_per_trade
        assert doubled.capital_usd == base.capital_usd == float(wallet)
        assert doubled.stress_multiplier == base.stress_multiplier == RAW["stress_multiplier"]
        for x in SIZES:
            assert doubled.rate(x) == pytest.approx(2.0 * base.rate(x), rel=1e-14)
            assert fee_usd(doubled, x) == pytest.approx(2.0 * fee_usd(base, x), rel=1e-14)
            assert fee_usd(doubled, x) == pytest.approx(my_fee(x, 2.0), rel=1e-12)
        assert doubled.gas_fraction(wallet) == pytest.approx(2.0 * base.gas_fraction(wallet), rel=1e-15)


def test_zero_costs_charge_nothing_at_every_size():
    z = Costs.zero()
    for x in SIZES:
        assert z.rate(x) == 0.0 and fee_usd(z, x) == 0.0


def agents_md_costs_block() -> dict:
    text = (ROOT / "AGENTS.md").read_text()
    m = re.search(r"```yaml\n(# config/costs\.yaml[^\n]*\n.*?)```", text, re.S)
    assert m, "AGENTS.md has no quoted config/costs.yaml block"
    return yaml.safe_load(m.group(1))


def test_the_config_as_read_equals_agents_md_s_quoted_values():
    doc = agents_md_costs_block()
    for key in ("venue", "pool_fee_bps", "aggregator_fee_bps", "gas_usd_per_trade", "stress_multiplier"):
        assert RAW[key] == doc[key], key
    assert {float(k): v for k, v in doc["slippage_bps"].items()} == dict(TABLE)
    c = Costs.from_yaml()
    assert c.slippage_bps == tuple(TABLE)
    assert (c.pool_fee_bps, c.aggregator_fee_bps, c.gas_usd_per_trade) == (
        doc["pool_fee_bps"], doc["aggregator_fee_bps"], doc["gas_usd_per_trade"])


def test_agents_md_quotes_every_key_of_config_costs_yaml_and_names_the_small_coin_multiplier():
    """QA finding Q11 (round 1, fixed 2026-12-07): AGENTS.md's quoted block left out ``small_coin_cost_multiplier`` and
    never said that small coins pay pool fee and slippage times it. Every key of the file is quoted with its value."""
    doc = agents_md_costs_block()
    assert set(doc) == set(RAW)
    assert all(doc[k] == RAW[k] for k in RAW)
    text = (ROOT / "AGENTS.md").read_text()
    assert "**Small coins pay more.**" in text
    assert f"`small_coin_cost_multiplier` ({RAW['small_coin_cost_multiplier']}" in text


def test_the_docs_describe_the_measured_slippage_shape():
    """QA finding Q4 (round 1, fixed 2026-12-07): AGENTS.md, HOWTO.md and the ``fees.py`` docstring said slippage grows
    with trade size; the measured table does not. They now say so, and the dollar figures AGENTS.md quotes are the
    small-coin and BTC/ETH costs of the file as read (a docs check: it fails when the file and the docs part)."""
    import lab.costs.fees as fees_module

    sizes = [s for s, _ in TABLE]
    bps = [b for _, b in TABLE]
    grows = all(b2 >= b1 for b1, b2 in zip(bps, bps[1:], strict=False))
    for doc, text in (
        ("AGENTS.md", (ROOT / "AGENTS.md").read_text()),
        ("HOWTO.md", (ROOT / "HOWTO.md").read_text()),
        ("fees.py", fees_module.__doc__),
        *((f"docs/app/{d.name}", d.read_text()) for d in sorted((ROOT / "docs" / "app").glob("*.md"))),
    ):
        flat = " ".join(text.split())
        if not grows:
            assert not re.search(r"grows with (the )?(trade'?s? )?size", flat), doc
    if grows:
        return
    agents = " ".join((ROOT / "AGENTS.md").read_text().split())
    assert "**The measured slippage does not grow with trade size.**" in agents
    peak = sizes[bps.index(max(bps))]
    assert f"highest near {peak:,.0f} USD ({max(bps):g} bps)" in agents
    minor, major = M.coin_costs().minor, Costs.from_yaml()
    big, small = 50_000.0, 48_000.0
    assert fee_usd(minor, big) < fee_usd(minor, small)  # the property the docs state, on the file as read
    assert f"({fee_usd(minor, big):,.2f} USD at {big:,.0f} against {fee_usd(minor, small):,.2f} USD at {small:,.0f}" in agents
    assert fee_usd(major, big) >= fee_usd(major, small)  # "A BTC or ETH swap never does at these sizes"


# ------------------------------------------------------------------ one fill: reference, Nautilus, fee model


@pytest.mark.parametrize("stress", STRESSES)
@pytest.mark.parametrize("size", SIZES)
def test_one_fill_costs_the_same_on_both_engines_and_the_fee_model(size, stress):
    """A wallet of ``size`` USD buys all BTC at the open of bar 1: the leg is the whole wallet."""
    bars = S.bars("calm", seed=7, n=4)
    c = H.costs_at(size, stress)
    r = ref.buy_and_hold({"weight": 1.0}, bars, c)
    n = NT.run(ref.buy_and_hold, {"weight": 1.0}, bars, c)
    expected = my_fee(size, stress)
    assert r.attrs["n_trades"] == n.attrs["n_trades"] == 1
    paid_ref = r["cost"].iloc[1] * size  # cost is a share of the wallet at the open (no move before bar 1)
    paid_nt = float(n.attrs["fills_usd"]["commission_usd"].iloc[0])
    assert abs(paid_ref - expected) <= 1e-9 * size
    assert abs(paid_nt - expected) <= 1e-9 * size
    assert abs(n["cost"].iloc[1] * size - expected) <= 1e-9 * size
    assert (r["cost"].iloc[2:] == 0.0).all() and (n["cost"].iloc[2:] == 0.0).all()  # no fill, no cost


@given(
    wallet=st.sampled_from(H.WALLETS),
    weight=st.floats(0.05, 1.0),
    stress=st.sampled_from(STRESSES),
    case=S.scenario_cases(max_seed=500),
)
@example(wallet=50, weight=1.0, stress=2.0, case=("flash_crash", 0))
@example(wallet=1_000_000, weight=0.6, stress=1.0, case=("scaled_up", 1))
@example(wallet=500, weight=0.37, stress=1.0, case=("discrete", 2))
def test_a_first_buy_at_any_wallet_size_costs_the_same_on_both_engines(wallet, weight, stress, case):
    name, seed = case
    bars = S.bars(name, seed=seed, n=rows(name, 4))
    c = H.costs_at(wallet, stress)
    r = ref.buy_and_hold({"weight": weight}, bars, c)
    n = NT.run(ref.buy_and_hold, {"weight": weight}, bars, c)
    leg = weight * wallet
    expected = my_fee(leg, stress)
    assert abs(r["cost"].iloc[1] * wallet - expected) <= 1e-9 * leg
    assert abs(float(n.attrs["fills_usd"]["commission_usd"].iloc[0]) - expected) <= 1e-9 * leg


@pytest.mark.parametrize("stress", STRESSES)
@pytest.mark.parametrize("wallet", (50, 5_000, 1_000_000, 5_000_000))
@pytest.mark.parametrize("name", ("gaps", "discrete", "whipsaw"))
def test_every_buy_and_sell_costs_the_same_on_both_engines(name, wallet, stress):
    """A 50/50 mix rebalanced past a 2-point band: every fill (buys and sells) charged alike, to 1e-9 of the leg."""
    bars = S.bars(name, seed=4, n=60)
    c = H.costs_at(wallet, stress)
    p = {"weight": 0.5, "band": 0.02}
    r, n = ref.constant_mix(p, bars, c), NT.run(ref.constant_mix, p, bars, c)
    tr, fu = r.attrs["trades"], n.attrs["fills_usd"]
    assert len(tr) == len(fu) > 1 and set(tr["side"]) == {"buy", "sell"}
    value = wallet * np.cumprod(1.0 + r["ret"].to_numpy())
    for (_, fill), commission in zip(tr.iterrows(), fu["commission_usd"], strict=True):
        t = bars.index.get_loc(fill["ts"])
        g = bars["open"].iloc[t] / bars["close"].iloc[t - 1] - 1.0
        v_open = value[t - 1] * (1.0 + r["position"].iloc[t - 1] * g)
        leg = fill["turnover"] * v_open
        assert abs(r["cost"].iloc[t] * v_open - my_fee(leg, stress)) <= 1e-9 * leg
        assert abs(commission - my_fee(leg, stress)) <= 1e-9 * leg


@pytest.mark.parametrize("stress", STRESSES)
def test_the_fee_model_called_directly(stress):
    c = H.costs_at(10_000, stress)
    model = DexFeeModel(c, NT.USDX)
    from nautilus_trader.model import Price, Quantity

    for x in SIZES:
        for px in (7299.4, 0.3, 1e7):
            qty, price = Quantity(x / px, NT.PRECISION), Price(px, NT.PRECISION)
            tagged = model.get_commission(types.SimpleNamespace(tags=[intended_tag(x)]), qty, price, None)
            plain = model.get_commission(types.SimpleNamespace(tags=None), qty, price, None)
            recut = model.get_commission(types.SimpleNamespace(tags=[RECUT_TAG]), qty, price, None)
            assert abs(float(tagged) - my_fee(x, stress)) <= 1e-9 * x  # the intended notional sets the rate
            own = float(qty) * float(price)  # an untagged order pays the rates on its own fill notional
            assert abs(float(plain) - my_fee(own, stress)) <= 1e-9 * x
            assert float(recut) == 0.0


# ---------------------------------------------------------------------- the cost column a customer sees


def legs_check(res, costs):
    """Every leg pays usd x rate(usd) + gas; each bar's cost x V_open is the sum of its legs; no leg, no cost."""
    f = res.attrs["fills"]
    filled = set(f["bar"].tolist())
    assert (res["cost"].to_numpy()[[t for t in range(len(res)) if t not in filled]] == 0.0).all()
    for bar, g in f.groupby("bar"):
        usd = g["usd"].to_numpy()
        expected = np.array([costs.rate(u) * u + costs.gas_usd_per_trade for u in usd])
        np.testing.assert_allclose(g["cost"].to_numpy(), expected, rtol=1e-12, atol=0)
        v_open = float(usd[0] / abs(g["weight_after"].iloc[0] - g["weight_before"].iloc[0]))
        assert abs(res["cost"].iloc[bar] * v_open - expected.sum()) <= 1e-12 * v_open


@given(
    case=S.scenario_cases(max_seed=500),
    wallet=st.sampled_from(H.WALLETS),
    share=st.sampled_from((0.3, 0.5, 0.7)),
    split=st.sampled_from((0.0, 0.25, 0.5, 0.75, 1.0)),
    band=st.sampled_from((0.0, 0.05, 0.3)),
)
@example(case=("whipsaw", 3), wallet=50_000, share=0.7, split=0.5, band=0.0)
@example(case=("gaps", 1), wallet=1_000_000, share=0.7, split=0.75, band=0.05)
@example(case=("missing_close", 0), wallet=500, share=0.3, split=1.0, band=0.05)
def test_the_cost_column_is_each_bar_s_legs_fees_and_gas(case, wallet, share, split, band):
    name, seed = case
    panel = S.panel(name, seed=seed, n=rows(name, 120))
    lim = H.limit_params()
    w_btc = min(share * split, lim["max_coin"] - H.HEADROOM)
    w_eth = min(share * (1.0 - split), lim["max_coin"] - H.HEADROOM)
    p = {"w_btc": w_btc, "w_eth": w_eth, "band": band, "every": 1, **lim}
    ends = {}
    for stress in STRESSES:
        c = H.costs_at(wallet, stress)
        # a fill the wallet cannot pay is refused (documented); run_checked checks the refusal against the
        # independent book and returns the run on the bars before it
        cut, res = RUN_CHECKED(pf.rebalance, p, panel, c)
        legs_check(res, c)
        ends[stress] = (len(cut), float(np.prod(1.0 + res["ret"].to_numpy())), res.attrs["orders"].tolist())
    same_span = ends[1.0][0] == ends[2.0][0]
    if same_span and ends[1.0][2] == ends[2.0][2]:  # the same orders: doubled costs never end above 1x
        assert ends[2.0][1] <= ends[1.0][1]


@pytest.mark.parametrize(("name", "wallet", "stress"), [
    ("calm", 500, 1.0), ("gaps", 50_000, 2.0), ("discrete", 5_000, 1.0), ("scaled_down", 1_000_000, 2.0),
])
def test_multi_asset_nautilus_charges_every_leg_as_the_reference(name, wallet, stress):
    panel = S.panel(name, seed=11, n=40)
    c = H.costs_at(wallet, stress)
    p = {"w_btc": 0.35, "w_eth": 0.35, "band": 0.02, "every": 1, **H.limit_params()}
    r, n = pf.rebalance(p, panel, c), NP.run(pf.rebalance, p, panel, c)
    legs_check(r, c)
    fr, fn = r.attrs["fills"].set_index(["bar", "asset"]), n.attrs["fills"].set_index(["bar", "asset"])
    assert fr.index.equals(fn.index)  # moving prices, legs far above MIN_LEG: the same legs
    assert ((fr["cost"] - fn["cost"]).abs() <= 1e-9 * fr["usd"]).all()
    np.testing.assert_allclose(n["cost"].to_numpy(), r["cost"].to_numpy(), rtol=0, atol=NT.TOL)


# ---------------------------------------------------------------------------------------------- small coins


def bold_panel():
    a, b = S.frames("calm", seed=5, n=30), S.frames("diverge", seed=6, n=30)
    frames = {}
    for sym, df in (("BTCUSDT", a["BTC"]), ("DOGEUSDT", b["ETH"]), ("ETHUSDT", a["ETH"]), ("SOLUSDT", b["BTC"])):
        d = df.copy()
        d["quote_volume"] = d["volume"] * d["close"]
        frames[sym] = d
    return M.make_wide_panel(frames, snapshot_id="qa-costs")


@pytest.mark.parametrize("wallet", H.WALLETS)
def test_small_coins_pay_pool_and_slippage_times_the_multiplier_then_the_stress(wallet):
    mult = RAW["small_coin_cost_multiplier"]
    assert mult == 2.0
    cc = M.coin_costs(capital_usd=wallet)
    assert cc.minor.aggregator_fee_bps == cc.major.aggregator_fee_bps  # unchanged
    assert cc.minor.gas_usd_per_trade == cc.major.gas_usd_per_trade  # gas unchanged
    assert cc.minor.capital_usd == cc.major.capital_usd == float(wallet)
    panel = bold_panel()
    weights = {"BTCUSDT": 0.2, "DOGEUSDT": 0.2, "ETHUSDT": 0.2, "SOLUSDT": 0.2}
    for k in STRESSES:
        res = M.hold_fixed({"weights": weights, "every": 7}, panel, cc if k == 1.0 else cc.stressed(k))
        f = res.attrs["fills"]
        assert set(f["symbol"]) == set(weights)
        for _, leg in f.iterrows():
            m = 1.0 if leg["symbol"] in ("BTCUSDT", "ETHUSDT") else mult
            usd = leg["usd"]
            bps = m * RAW["pool_fee_bps"] + RAW["aggregator_fee_bps"] + m * my_slippage(usd)
            expected = k * (bps / 1e4 * usd + RAW["gas_usd_per_trade"])
            assert abs(leg["cost"] - expected) <= 1e-12 * usd
        for bar, g in f.groupby("bar"):  # the cost column: the bar's legs over the book at the open
            assert not g["forced"].any()
            v_ref = g["usd"].sum() / res["turnover"].iloc[bar]
            assert abs(res["cost"].iloc[bar] * v_ref - g["cost"].sum()) <= 1e-12 * v_ref
