"""QA journeys: "hold this mix", the customer tool (qa-tester round 1, 2026-12-07, base 31ac579, seed 20261207).

A customer picks a mix the Steady limits allow (up to 78% crypto, all-BTC or all-ETH splits included), one of the
two drift bands the app offers (30% or 50% of each coin's target), a cap from Steady's
``hold_mix_rebalances_per_30d_choices`` (1, 2, 4, 8 or none), optionally the yearly reset, a wallet of 50 to
1,000,000 USD and normal or doubled costs, in every market of ``tests/qa/scenarios.py`` plus one market built here
(``swing``: large swings that break the band inside the wait, so the wait and the in-wait limit fixes are exercised;
the library's markets rarely break a 30% band twice within 30 days).

Each journey checks the promises of docs/app/features.md ("Hold this mix", "Steady's trade limit for this tool"),
docs/app/technical.md ("Strategy settings") and the steady entry of config/risk_levels.yaml:

- the rule, stated again here from the docs and the module docstring and run on the weights the rule sees
  (``oracle``): the first buy at close 0 neither counts nor starts the wait; a limit hit is fixed at that day's
  check even inside the wait and restarts the wait; band and reset trades wait ceil(30 / N) calendar days after the
  last band, reset or limit trade; the last close's decision is never sent;
- at most N band and reset trades in any 30 days (half-open, "the 1st and the 31st");
- every fill leaves the wallet exactly on the targets, which keep the 2-point margin inside the Steady limits;
- money adds up against the independent book of coin units and USDC cash (``tests/test_portfolio.unit_book``);
- the decisions do not depend on the wallet size or the costs (``holdmix.path_hash``);
- no look-ahead (tamper the future);
- ``nautilus_portfolio.run`` reproduces the tool on the stress markets to its TOL at the app's wallets.

Findings of this round are not tested here; each has a strict xfail in the round report.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from lab.runner import holdmix as hm
from lab.runner import nautilus_portfolio as npf
from lab.runner import portfolio as pf
from lab.runner.reference import Costs
from tests.qa import helpers as H
from tests.qa import scenarios as S

ROOT = Path(__file__).resolve().parents[2]
STEADY = yaml.safe_load((ROOT / "config" / "risk_levels.yaml").read_text())["steady"]
CHOICES = tuple(STEADY["hold_mix_rebalances_per_30d_choices"])
DOC_WAITS = {1: 30, 2: 15, 4: 8, 8: 4}  # technical.md: "ceil(30 / value) days (30, 15, 8 and 4)"
DAY_US = 86_400_000_000
LIMITS = H.limit_params()  # {"min_cash": 0.2, "max_coin": 0.6}, read from config/
BANDS = (0.30, 0.50)  # the two bands the app offers (features.md)
RESETS = (None, 365)  # optional reset; the study's comparison reset once a year
# Load the lazy re-exports now: their module (tests/test_portfolio.py) applies @given at import, which hypothesis
# refuses inside a running @given test.
unit_book, run_checked, tamper_from, target_of = H.unit_book, H.run_checked, H.tamper_from, H.target_of
REFUSAL, ALL_COLUMNS = H.REFUSAL, H.ALL_COLUMNS


def app_cap(choice):
    """The cap a choice of the config stands for: ``none`` (read by YAML as the string "none") is no cap."""
    return None if choice == "none" else choice


def _mixes() -> tuple[tuple[float, float], ...]:
    """Target pairs a customer can save: (s, f) on a grid of crypto shares and BTC splits, as ``mix_targets`` gives
    them, kept when ``check_targets`` accepts them with Steady's limits and the 2-point margin; plus the edges."""
    out = []
    for s in (0.05, 0.20, 0.30, 0.40, 0.50, 0.58, 0.60, 0.70, 0.78):
        for f in (0.0, 0.25, 0.5, 0.75, 1.0):
            w = hm.mix_targets(s, f)
            try:
                pf.check_targets(*w, headroom=H.HEADROOM, **LIMITS)
            except ValueError:
                continue
            out.append(w)
    # one coin at its 58% edge, cash at its 22% edge
    out += [(0.58, 0.2), (0.2, 0.58), (0.58, 0.0), (0.0, 0.58)]
    return tuple(dict.fromkeys(out))


MIXES = _mixes()


def swing_panel(seed: int = 0, n: int = 400) -> pd.DataFrame:
    """BTC and ETH swinging +-60% around 10,000 and 300 with periods of 9-31 days (seeded): the 30% and 50% bands
    break again inside every wait, and the 78% mix hits a Steady limit inside the wait."""
    rng = np.random.default_rng(seed)
    t = np.arange(n)
    index = pd.DatetimeIndex(
        [pd.Timestamp("2021-01-01", tz="UTC") + pd.Timedelta(days=d) for d in range(n)], name="ts"
    ).as_unit("us")
    frames = {}
    for asset, level in (("BTC", 10_000.0), ("ETH", 300.0)):
        period, phase = rng.uniform(9, 31), rng.uniform(0, 2 * np.pi)
        close = level * (1 + 0.6 * np.sin(2 * np.pi * t / period + phase)) * np.exp(rng.normal(0, 0.01, n))
        opn = np.concatenate([[close[0]], close[:-1]]) * np.exp(rng.normal(0, 0.005, n))
        frames[asset] = pd.DataFrame(
            {
                "open": opn,
                "high": np.maximum(opn, close) * 1.01,
                "low": np.minimum(opn, close) * 0.99,
                "close": close,
                "volume": np.full(n, 1_000.0),
            },
            index=index,
        )
    return pf.make_panel(frames, snapshot_id=f"qa-swing-s{seed}")


MARKETS = (*S.DAILY_SCENARIOS, "swing")


def market(name: str, seed: int) -> pd.DataFrame:
    return swing_panel(seed) if name == "swing" else S.panel(name, seed=seed)


def params(w, band, cap, reset=None) -> dict:
    return {
        "w_btc": w[0],
        "w_eth": w[1],
        "band": band,
        "wait_days": hm.wait_days(cap),
        "headroom": H.HEADROOM,
        "reset_days": reset,
        **LIMITS,
    }


def oracle(weights: np.ndarray, times: np.ndarray, targets, band, wait, reset=None):
    """The rule from the docs, on the weights the rule sees at each close: (orders, reasons, in_wait, held)."""
    orders, reasons, in_wait, held = [], [], [], []
    last_wait = last_any = None
    for t in range(len(weights) - 1):  # the last close's decision is never sent
        w = weights[t]
        if t == 0:
            reason = "first"
        elif w[0] + w[1] > 1 - LIMITS["min_cash"] + 1e-9 or max(w) > LIMITS["max_coin"] + 1e-9:
            reason = "limit"
        elif any(targets[a] > 0 and abs(w[a] - targets[a]) > band * targets[a] for a in (0, 1)):
            reason = "band"
        elif reset is not None and times[t] - last_any >= reset * DAY_US:
            reason = "reset"
        else:
            continue
        waiting = last_wait is not None and times[t] - last_wait < wait * DAY_US
        if waiting and reason != "limit":
            held.append(t)
            continue
        orders.append(t)
        reasons.append(reason)
        in_wait.append(waiting)
        last_any = times[t]
        if reason != "first":  # the first buy does not start the wait
            last_wait = times[t]
    return orders, reasons, in_wait, held


def most_in_30_days(times) -> int:
    """The most of ``times`` in any [t, t + 30 days): the cap's "any 30 days"."""
    times = np.sort(np.asarray(times, dtype=np.int64))
    if not len(times):
        return 0
    ends = np.searchsorted(times, times + 30 * DAY_US, side="left")
    return int((ends - np.arange(len(times))).max())


def run_journey(panel, p, costs):
    """``(result, refused)``: the tool's run; when the wallet cannot pay a fill (documented refusal), the refusal is
    checked against the independent book (``run_checked``) and the zero-cost run, whose decisions are the same,
    stands in for the rule checks."""
    try:
        return hm.hold_mix(p, panel, costs), False
    except ValueError as exc:
        assert REFUSAL.fullmatch(str(exc)), exc
    run_checked(hm.hold_mix, p, panel, costs)
    return hm.hold_mix(p, panel, Costs.zero()), True


def check_rule(result, panel, p, cap):
    times = panel.index.asi8
    w = result[list(pf.WEIGHT_COLUMNS)].to_numpy()
    targets = (p["w_btc"], p["w_eth"])
    got = (
        result.attrs["orders"].tolist(),
        list(result.attrs["reasons"]),
        result.attrs["in_wait"].tolist(),
        result.attrs["held"].tolist(),
    )
    assert got == oracle(w, times, targets, p["band"], p["wait_days"], p["reset_days"])
    counted = [times[t] for t, r in zip(got[0], got[1], strict=True) if r in ("band", "reset")]
    if cap is not None:
        assert most_in_30_days(counted) <= cap
    hm.check_path(result, wait=p["wait_days"])  # the module's own stop-rule check agrees
    fills = result.attrs["fills"]
    expected = np.where(fills["asset"].to_numpy() == "BTC", targets[0], targets[1])
    np.testing.assert_allclose(fills["weight_after"].to_numpy(), expected, rtol=0, atol=1e-12)
    assert set(fills["bar"].tolist()) <= {t + 1 for t in got[0]}  # fills only at the open after an order


def check_money(result, panel, p, costs):
    out, _, _, _, dust = unit_book(panel, target_of(p), result, costs)
    assert (dust <= 1e-12).all()
    for col in ALL_COLUMNS:
        np.testing.assert_allclose(result[col].to_numpy(), out[col], rtol=0, atol=1e-12, err_msg=col)
    w = result[list(pf.WEIGHT_COLUMNS)].to_numpy()
    assert (w >= 0).all() and (w.sum(axis=1) <= 1 + 1e-12).all()  # spot only: no short, no borrowed cash


# ---------------------------------------------------------------------------------------------- the settings


def test_the_config_s_cap_choices_are_the_documented_waits():
    """technical.md: "From the cap in force they derive the shortest wait, ceil(30 / value) days (30, 15, 8 and 4;
    a daily check with no cap)"; the highest cap the app sets on its own (2) is among the choices."""
    assert CHOICES == (1, 2, 4, 8, "none")
    for choice in CHOICES:
        cap = app_cap(choice)
        expected = 1 if cap is None else DOC_WAITS[cap]
        assert hm.wait_days(cap) == expected == (1 if cap is None else math.ceil(30 / cap))
    assert STEADY["hold_mix_max_rebalances_per_30d"] in CHOICES
    assert hm.wait_days(STEADY["hold_mix_max_rebalances_per_30d"]) == 15  # "at least 15 days apart"


def test_every_mix_the_steady_limits_allow_is_accepted_and_one_past_them_is_refused():
    """features.md: "up to 78% crypto with the margin"; all-BTC and all-ETH splits at 58%. One point past is refused."""
    panel = S.panel("calm", n=10)
    for w in MIXES:
        assert hm.hold_mix(params(w, 0.3, 2), panel, H.costs_at(5_000)).attrs["orders"][0] == 0
    assert (0.39, 0.39) in MIXES and (0.58, 0.0) in MIXES and (0.0, 0.58) in MIXES
    for w in ((0.40, 0.39), (0.59, 0.0), (0.0, 0.59), (0.58, 0.21)):
        with pytest.raises(ValueError, match="break the limits"):
            hm.hold_mix(params(w, 0.3, 2), panel, H.costs_at(5_000))


@pytest.mark.parametrize("wallet", H.WALLETS)
def test_the_default_for_the_wallet_size_keeps_its_promise(wallet):
    """features.md: the default is a 50% band with a cap of 1 for every wallet size (owner, 2026-12-14; it replaced
    30% with a cap of 2 up to 5,000 USD, so this test follows the docs); it fixes a limit hit that day, even inside the
    wait."""
    band, cap = 0.50, 1
    for w in ((0.39, 0.39), (0.1, 0.1)):
        panel = swing_panel(3)
        p = params(w, band, cap)
        result, refused = run_journey(panel, p, H.costs_at(wallet))
        assert not refused
        check_rule(result, panel, p, cap)
        reasons = list(result.attrs["reasons"])
        assert "band" in reasons and len(result.attrs["held"])  # the wait held band breaks
        if w == (0.39, 0.39):
            assert result.attrs["in_wait"].any()  # a limit hit fixed inside the wait


# ------------------------------------------------------------------------------------------------- journeys

JOURNEY = settings(deadline=None, suppress_health_check=[HealthCheck.too_slow])  # examples: the profile
journey_args = {
    "name": st.sampled_from(MARKETS),
    "seed": st.integers(0, 10_000),
    "w": st.sampled_from(MIXES),
    "band": st.sampled_from(BANDS),
    "choice": st.sampled_from(CHOICES),
    "reset": st.sampled_from(RESETS),
    "wallet": st.sampled_from(H.WALLETS),
    "stress": st.sampled_from((1.0, 2.0)),
}


@JOURNEY
@given(**journey_args)
@example(name="swing", seed=0, w=(0.39, 0.39), band=0.3, choice=2, reset=None, wallet=5_000, stress=1.0)
@example(name="swing", seed=1, w=(0.58, 0.0), band=0.5, choice="none", reset=365, wallet=50, stress=2.0)
@example(name="crash80", seed=0, w=(0.58, 0.2), band=0.3, choice=1, reset=None, wallet=1_000_000, stress=2.0)
@example(name="ruin", seed=0, w=(0.58, 0.2), band=0.3, choice=1, reset=None, wallet=50, stress=2.0)  # refused
@example(name="missing_close", seed=0, w=(0.39, 0.39), band=0.5, choice=8, reset=365, wallet=500, stress=1.0)
@example(name="flat200", seed=0, w=(0.2, 0.58), band=0.3, choice=4, reset=365, wallet=50_000, stress=1.0)
@example(name="discrete", seed=0, w=(0.0, 0.58), band=0.3, choice="none", reset=None, wallet=50, stress=1.0)
@example(name="two_bar", seed=0, w=(0.39, 0.39), band=0.3, choice=2, reset=None, wallet=50, stress=2.0)
def test_a_customer_journey_follows_the_documented_rule(name, seed, w, band, choice, reset, wallet, stress):
    panel = market(name, seed)
    cap = app_cap(choice)
    p = params(w, band, cap, reset)
    costs = H.costs_at(wallet, stress)
    result, refused = run_journey(panel, p, costs)
    check_rule(result, panel, p, cap)
    if not refused:
        check_money(result, panel, p, costs)


@JOURNEY
@given(**{k: v for k, v in journey_args.items() if k not in ("wallet", "stress")})
@example(name="swing", seed=2, w=(0.39, 0.39), band=0.3, choice="none", reset=365)
@example(name="gaps", seed=0, w=(0.58, 0.2), band=0.3, choice=8, reset=None)
@example(name="scaled_up", seed=0, w=(0.2, 0.58), band=0.5, choice=1, reset=None)
@example(name="scaled_down", seed=0, w=(0.05, 0.0), band=0.3, choice=4, reset=365)
def test_decisions_do_not_depend_on_the_wallet_or_the_costs(name, seed, w, band, choice, reset):
    """technical.md: "Each daily decision runs on the band and cap saved in the tool's record, not on the wallet's
    size"; the module: the decisions read only the weights, which costs never change."""
    panel = market(name, seed)
    p = params(w, band, app_cap(choice), reset)
    hashes = {}
    for wallet in H.WALLETS:
        for stress in (1.0, 2.0):
            try:
                hashes[wallet, stress] = hm.path_hash(hm.hold_mix(p, panel, H.costs_at(wallet, stress)))
            except ValueError as exc:
                # a wallet that cannot pay gas (documented); its decisions are checked in the journeys
                assert REFUSAL.fullmatch(str(exc)) and wallet <= 500, exc
    hashes["zero"] = hm.path_hash(hm.hold_mix(p, panel, Costs.zero()))
    assert (5_000, 1.0) in hashes
    assert len(set(hashes.values())) == 1, hashes


@JOURNEY
@given(**{k: v for k, v in journey_args.items() if k != "stress"}, frac=st.floats(0.05, 0.95))
@example(name="swing", seed=0, w=(0.39, 0.39), band=0.3, choice=2, reset=None, wallet=5_000, frac=0.5)
@example(name="flash_crash", seed=0, w=(0.58, 0.2), band=0.3, choice=1, reset=None, wallet=500, frac=0.5)
def test_no_look_ahead(name, seed, w, band, choice, reset, wallet, frac):
    """Changing every bar from ``cut`` on (the open at ``cut`` kept) changes nothing decided before ``cut``."""
    panel = market(name, seed)
    if len(panel) < 4:
        return
    cut = max(1, min(len(panel) - 1, int(frac * len(panel))))
    p = params(w, band, app_cap(choice), reset)
    costs = H.costs_at(wallet)
    try:
        base = hm.hold_mix(p, panel, costs)
        tampered = hm.hold_mix(p, tamper_from(panel, cut, seed), costs)
    except ValueError as exc:
        assert REFUSAL.fullmatch(str(exc)), exc
        return
    for key in ("orders", "held"):
        a, b = base.attrs[key], tampered.attrs[key]
        assert a[a < cut].tolist() == b[b < cut].tolist(), key
    k = int((base.attrs["orders"] < cut).sum())
    assert list(base.attrs["reasons"][:k]) == list(tampered.attrs["reasons"][:k])
    assert base.attrs["in_wait"][:k].tolist() == tampered.attrs["in_wait"][:k].tolist()
    for col in ALL_COLUMNS:
        np.testing.assert_array_equal(base[col].to_numpy()[:cut], tampered[col].to_numpy()[:cut], err_msg=col)


def test_a_limit_fix_inside_the_wait_restarts_it_and_is_not_among_the_cap():
    """features.md: limit fixes "go through at the next daily check, even inside the wait. They are not among the
    2, but they restart the wait". On the swing market at the 78% mix and the 30-day wait."""
    panel = swing_panel(0)
    p = params((0.39, 0.39), 0.5, 1)
    result = hm.hold_mix(p, panel, H.costs_at(5_000))
    times = panel.index.asi8
    orders, reasons = result.attrs["orders"].tolist(), list(result.attrs["reasons"])
    in_wait = result.attrs["in_wait"].tolist()
    assert any(in_wait), "the journey must reach a limit fix inside the wait"
    for i, (t, r) in enumerate(zip(orders, reasons, strict=True)):
        if r == "limit" and in_wait[i]:
            for t2, r2 in zip(orders[i + 1 :], reasons[i + 1 :], strict=True):
                if r2 in ("band", "reset"):
                    assert times[t2] - times[t] >= 30 * DAY_US  # the limit fix restarted the wait
                    break
    counted = [times[t] for t, r in zip(orders, reasons, strict=True) if r in ("band", "reset")]
    every = [times[t] for t, r in zip(orders, reasons, strict=True) if r != "first"]
    assert most_in_30_days(counted) <= 1 < most_in_30_days(every)  # limit fixes add trades past the cap


def test_the_first_buy_neither_counts_nor_starts_the_wait():
    """A band break the day after the first buy is traded at once, even with the 30-day wait."""
    index = pd.DatetimeIndex(
        [pd.Timestamp("2022-01-01", tz="UTC") + pd.Timedelta(days=d) for d in range(40)], name="ts"
    ).as_unit("us")
    btc = np.full(40, 20_000.0)
    btc[1:] = 40_000.0  # BTC doubles on day 1: its weight leaves the 30% band at close 1
    frames = {
        a: pd.DataFrame(
            {"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1_000.0}, index=index
        )
        for a, c in (("BTC", btc), ("ETH", np.full(40, 1_000.0)))
    }
    frames["BTC"].iloc[1, 0] = 20_000.0  # the move happens through day 1 (open at the previous close)
    frames["BTC"].iloc[1, 2] = 19_800.0
    panel = pf.make_panel(frames, snapshot_id="qa-first-buy")
    result = hm.hold_mix(params((0.2, 0.2), 0.3, 1), panel, H.costs_at(5_000))
    assert result.attrs["orders"].tolist()[:2] == [0, 1]
    assert list(result.attrs["reasons"][:2]) == ["first", "band"]
    assert result.attrs["in_wait"].tolist()[:2] == [False, False]


# ------------------------------------------------------------------------------------------------- Nautilus

NAUTILUS_CASES = (
    ("flash_crash", (0.39, 0.39), 0.3, 2),
    ("gaps", (0.58, 0.0), 0.5, 1),
    ("discrete", (0.0, 0.58), 0.3, "none"),
    ("whipsaw", (0.15, 0.45), 0.5, 8),
    ("missing_close", (0.39, 0.39), 0.3, 2),
    ("crash80", (0.58, 0.2), 0.3, "none"),
    ("ruin", (0.39, 0.39), 0.3, 4),
    ("two_bar", (0.39, 0.39), 0.3, 2),
    ("scaled_down", (0.2, 0.58), 0.3, "none"),
    ("diverge", (0.2, 0.58), 0.3, "none"),
    ("swing", (0.39, 0.39), 0.5, 1),
)


@pytest.mark.parametrize(("name", "w", "band", "choice"), NAUTILUS_CASES)
@pytest.mark.parametrize("stress", [1.0, 2.0])
def test_nautilus_reproduces_the_tool_on_the_stress_markets(name, w, band, choice, stress):
    """The same orders, reasons, in-wait flags and held closes, every fill at the same bar and price, and every
    column within ``nautilus_portfolio.TOL`` at the 5,000 USD wallet (the 30%/cap-2 default's largest wallet)."""
    panel = market(name, 0)
    p = params(w, band, app_cap(choice))
    costs = H.costs_at(5_000, stress)
    ref, nt = hm.hold_mix(p, panel, costs), npf.run(hm.hold_mix, p, panel, costs)
    for key in ("orders", "reasons", "in_wait", "held"):
        assert list(nt.attrs[key]) == list(ref.attrs[key]), key
    assert nt.attrs["n_trades"] == ref.attrs["n_trades"]
    a, b = nt.attrs["fills"], ref.attrs["fills"]
    assert list(a["bar"]) == list(b["bar"]) and list(a["asset"]) == list(b["asset"])
    np.testing.assert_array_equal(a["price"].to_numpy(), b["price"].to_numpy())
    np.testing.assert_allclose(nt[ALL_COLUMNS].to_numpy(), ref[ALL_COLUMNS].to_numpy(), rtol=0, atol=npf.TOL)


def test_nautilus_refuses_a_wallet_that_cannot_pay_as_the_reference_does():
    panel = S.panel("ruin")
    p = params((0.58, 0.2), 0.3, 2)
    costs = H.costs_at(50, 2.0)
    with pytest.raises(ValueError) as ref_err:
        hm.hold_mix(p, panel, costs)
    assert REFUSAL.fullmatch(str(ref_err.value))
    with pytest.raises(ValueError) as nt_err:
        npf.run(hm.hold_mix, p, panel, costs)
    assert str(nt_err.value) == str(ref_err.value)


def test_the_app_docs_let_the_customer_save_every_cap_the_config_offers():
    """QA finding Q1 (round 1, fixed 2026-12-07): technical.md's save rule refused every cap above Steady's limit of 2,
    while the customer may pick 1, 2, 4, 8 or no cap (owner, 2026-11-26). The save rule now names exactly the choices
    in config/risk_levels.yaml, and every app doc that still says "any cap up to 2" dates it before 2026-11-26."""
    steady = yaml.safe_load((ROOT / "config" / "risk_levels.yaml").read_text())["steady"]
    choices = [str(c) for c in steady["hold_mix_rebalances_per_30d_choices"]]
    assert choices == ["1", "2", "4", "8", "none"]
    tech = (ROOT / "docs" / "app" / "technical.md").read_text()
    assert "On save, the customer's cap must be at most that number" not in tech
    (rule,) = [line for line in tech.splitlines() if "On save, the customer's cap must" in line]
    assert ", ".join(choices[:-2]) + " or " + choices[-2] + " rebalances in any 30 days, or " + choices[-1] in rule
    assert "never sets a cap above " + str(steady["hold_mix_max_rebalances_per_30d"]) + " on its own" in rule
    for doc in sorted((ROOT / "docs" / "app").glob("*.md")):
        for line in doc.read_text().splitlines():
            if "any cap up to 2" in line or "any cap up to Steady's limit of 2" in line:
                assert "since 2026-11-26 also 4, 8 or no cap" in line, (doc.name, line[:120])


def test_the_docs_give_one_meaning_to_a_rebalance_and_one_to_a_trade_back_to_the_mix():
    """QA finding Q5 (round 1, fixed 2026-12-07): "counted" meant two things. features.md now defines a rebalance (band
    and reset trades: the cap's word) and a trade back to the mix (every order after the first buy, limit fixes
    included: the code's "counted orders"), and never calls limit fixes rebalances. The code's two counts are pinned
    as the docs describe them, on QA's crash80 market at 78% crypto, a 50% band and a cap of 1."""
    features = (ROOT / "docs" / "app" / "features.md").read_text()
    flat = " ".join(features.split())
    assert "#### Words used for the tool's trades" in features
    assert "**A rebalance** (the cap's word): a trade back to the mix because a coin left its band, or a reset." in flat
    assert "**A trade back to the mix** (every order after the first buy): rebalances plus limit fixes." in flat
    assert "up to 7 rebalances in 30 days" not in flat
    assert "they are not among" in (ROOT / "config" / "risk_levels.yaml").read_text()
    assert "Counted; it restarts the wait" in hm.__doc__  # the code's word, as the docs quote it
    panel = S.panel("crash80", seed=0)
    p = dict(w_btc=0.39, w_eth=0.39, band=0.5, wait_days=hm.wait_days(1), headroom=0.02, reset_days=None,
             **H.limit_params())
    r = hm.hold_mix(p, panel, H.costs_at(50_000))
    hm.check_path(r, wait=p["wait_days"])  # the cap of 1 holds for rebalances
    m = hm.path_metrics(r, targets=(0.39, 0.39), band=0.5, wait=p["wait_days"], **H.limit_params())
    reasons = list(r.attrs["reasons"])
    assert m["rebalances"] == sum(x != "first" for x in reasons)  # every trade back to the mix
    assert m["rebalances_limit"] == reasons.count("limit") > 0
    assert m["max_in_30d"] > 1  # more than the cap in 30 days, all from limit fixes

