"""QA journeys: Bold momentum, the multi-coin engine (qa-tester round 1, 2026-12-07, base 31ac579, seed 20261207).

``lab/runner/momentum.py`` (scouting only; research/momentum-bold/PLAN.md sections 3-8): each Monday close the rule
holds the top K of a volume-ranked universe of up to 20 coins by trailing return, 1/K each, the rest in USDC; the
order fills at the next open; a held coin with no bar is force-sold at its last close x 0.7 minus its leg cost
(capped at the proceeds); coins other than BTC and ETH pay the pool fee and slippage x ``small_coin_cost_multiplier``
from ``config/costs.yaml``.

The shared scenarios are two-asset, so this file builds wide panels of 5 to 30 coins (``market``): every coin's
prices come from a scenario of ``tests/qa/scenarios.py`` (BTC or ETH of a random seed), scaled by an exact power of
two (huge and tiny prices), with coins that list late, delist mid-run, miss days, fall to near zero, tie another
coin's returns exactly, or carry an excluded symbol (stablecoin, leveraged, wrapped, fiat) with the largest volume.

Checks, each against code written apart from the engine:
- the universe, the ranking, the filters and the targets at every Monday (``my_plan``, a brute-force statement of
  PLAN.md sections 4-5);
- money adds up: every row's return, turnover, cost, coin share and coin count, and every leg (size, price, cost)
  against an independent book of coin units and USDC cash (``my_book``), with the costs computed from
  ``config/costs.yaml`` here (the small-coin multiplier read from the file); a refusal at the same row;
- the holdings: never a coin outside the decision's selection (so outside the universe), never more than K, never a
  coin on a row it has no bar, no negative cash or units (spot only);
- doubled costs never raise the end value, and the orders do not move with the costs or the wallet;
- delisting by hand at the customer wallets (the 50 USD wallet loses the whole proceeds to the cap);
- no look-ahead (every field tampered after the cut, a coin's data ending at the cut, coins added after the cut,
  one with a symbol that sorts first and the largest volume); determinism; exact power-of-two price scaling;
- every coin falling with the ``abs_mom`` filter holds only USDC; a universe smaller than K holds the universe;
- clean refusals of bad settings and panels; every setting of the search box runs at every wallet.

Momentum has no Nautilus counterpart (AGENTS.md "Built since the starter code"), so no engine-parity check here.
Findings of this round are not tested here; each has a strict xfail in the round report.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
import yaml
from hypothesis import HealthCheck, assume, example, given, settings
from hypothesis import strategies as st

from lab.config import CONFIG_DIR
from lab.runner import momentum as M
from lab.runner.interface import validate_result
from lab.runner.reference import Costs
from tests.qa import helpers as H
from tests.qa import scenarios as S

START = "2020-01-06"  # a Monday: row 0 is a Monday close
N_ROWS = 260
SCEN = ("calm", "flash_crash", "flat200", "discrete", "gaps", "missing_close", "diverge", "whipsaw", "scaled_up",
        "scaled_down", "ruin")
FALLING_SCEN = ("calm", "discrete", "diverge", "whipsaw", "scaled_up", "scaled_down")
EXCLUDED = ("USDCUSDT", "BTCUPUSDT", "ETHBULLUSDT", "WBTCUSDT", "EURUSDT", "FDUSDUSDT")
ODD_KEPT = ("JUPUSDT",)  # ends in UP, not a leveraged token
MAJORS = ("BTCUSDT", "ETHUSDT")
GRID = [{"lookback": lb, "k": k, "filter": f} for lb in M.LOOKBACKS for k in M.KS for f in M.FILTERS]
RAW = yaml.safe_load((CONFIG_DIR / "costs.yaml").read_text())
MULT = float(RAW["small_coin_cost_multiplier"])
SETTINGS = st.one_of(
    st.sampled_from(GRID),  # the search box (PLAN.md section 5)
    st.fixed_dictionaries({"lookback": st.sampled_from([1, 7, 200]), "k": st.sampled_from([1, 2, 20]),
                           "filter": st.sampled_from(M.FILTERS)}),  # the edges parse_params accepts
)


# ------------------------------------------------------------------------------------------------ markets


def grid(n: int) -> pd.DatetimeIndex:
    return pd.date_range(START, periods=n, freq="D", tz="UTC", name="ts").as_unit("us")


def to_frame(ohlc: np.ndarray, qv: np.ndarray, rows: np.ndarray, n: int) -> pd.DataFrame:
    """A coin's daily frame on the first ``n`` closes of ``grid`` keeping ``rows`` (the others are missing days)."""
    f = pd.DataFrame(ohlc, columns=["open", "high", "low", "close"], index=grid(n))
    f["volume"] = qv / f["close"]
    f["quote_volume"] = qv
    return f.iloc[rows]


def market(seed: int, m: int, n: int = N_ROWS, falling: bool = False) -> tuple[dict, dict]:
    """``m`` coins on ``n`` daily closes: frames {symbol: frame} and the kind of each coin."""
    rng = np.random.default_rng(seed)
    extra = list(rng.permutation(EXCLUDED + ODD_KEPT))[: int(rng.integers(0, 4))]
    syms = [*MAJORS, *extra]
    syms += [f"C{i:02d}USDT" for i in range(m - len(syms))]
    frames, kinds, prev = {}, {}, None
    for i, sym in enumerate(syms):
        name = str(rng.choice(FALLING_SCEN if falling else SCEN))
        f = S.frames(name, seed=int(rng.integers(0, 10**6)), n=n)["BTC" if i % 2 == 0 else "ETH"]
        ohlc = f[["open", "high", "low", "close"]].to_numpy().copy()
        if falling:
            ohlc *= (0.97 ** np.arange(n))[:, None]  # row-wise positive factors keep every bar valid
        qv = 10 ** rng.uniform(3.0, 7.0) * np.exp(rng.normal(0.0, 0.3, n))
        rows = np.arange(n)
        kind = "plain"
        if sym in EXCLUDED:
            qv *= 1e4  # would top the universe if it were not excluded
        if sym not in MAJORS:
            ohlc *= 2.0 ** int(rng.integers(-30, 21))  # huge and tiny prices, exactly
            kind = str(rng.choice(["plain", "late", "delist", "holes", "zero", "tie", "late_delist"]))
            if kind == "tie" and prev is not None:
                ohlc, qv = prev[0] * 2.0, prev[1].copy()  # the same returns and volume as the previous coin
            if kind == "zero":
                z = int(rng.integers(60, n - 20))
                ohlc *= np.maximum(0.8 ** np.clip(np.arange(n) - z, 0, None), 1e-4)[:, None]
                if rng.random() < 0.5:
                    rows = rows[: int(rng.integers(z + 5, n))]  # and it delists near zero
            if kind in ("late", "late_delist"):
                rows = rows[int(rng.integers(10, n - 60)) :]
            if kind in ("delist", "late_delist"):
                rows = rows[: max(1, int(rng.integers(len(rows) // 3, len(rows))))]
            if kind == "holes":
                rows = np.sort(rng.choice(rows, size=n - int(rng.integers(1, 12)), replace=False))
        elif sym == "ETHUSDT" and rng.random() < 0.3:
            kind = "holes"
            rows = np.sort(rng.choice(rows, size=n - 3, replace=False))
        prev = (ohlc, qv)
        frames[sym] = to_frame(ohlc, qv, rows, n)
        kinds[sym] = kind
    return frames, kinds


def wide(frames: dict) -> pd.DataFrame:
    return M.make_wide_panel(frames, snapshot_id="qa-momentum")


def costs_for(wallet: float, stress: float) -> M.CoinCosts:
    cc = M.coin_costs(capital_usd=wallet)
    return cc if stress == 1.0 else cc.stressed(stress)


# ------------------------------------------------------------------------------------------------ independent rule


def my_plan(panel: pd.DataFrame, lookback: int, k: int, filt: str) -> dict:
    """PLAN.md sections 4-5 written out by brute force: {Monday row: (universe, ranked, selected)}."""
    syms = sorted(set(panel.columns.get_level_values(0)))
    c = {s: panel[(s, "close")].to_numpy() for s in syms}
    qv = {s: panel[(s, "quote_volume")].to_numpy() for s in syms}
    here = {s: np.isfinite(c[s]) for s in syms}
    first = {s: (int(np.flatnonzero(here[s])[0]) if here[s].any() else len(panel)) for s in syms}
    out = {}
    for t in np.flatnonzero(panel.index.day_of_week == 0).tolist():
        elig = []
        for s in syms:
            if s in EXCLUDED or not here[s][t] or first[s] > t - 91:
                continue
            vol = sum(float(x) if np.isfinite(x) else 0.0 for x in qv[s][max(0, t - 29) : t + 1])
            if vol > 0.0:
                elig.append((-vol, s))
        uni = [s for _, s in sorted(elig)][:20]
        ranked = []
        if t - lookback >= 0:
            for s in uni:
                before = np.flatnonzero(here[s][: t - lookback + 1])
                if len(before):
                    ranked.append((s, c[s][t] / c[s][before[-1]] - 1.0))
        ranked.sort(key=lambda x: (-x[1], x[0]))
        sel = [s for s, _ in ranked[:k]]
        if filt == "abs_mom":
            sel = [s for s, r in ranked[:k] if r > 0.0]
        elif filt == "btc_sma200":
            b = c["BTCUSDT"]
            on = t >= 199 and here["BTCUSDT"][t - 199 : t + 1].all() and b[t] > math.fsum(b[t - 199 : t + 1]) / 200
            sel = sel if on else []
        out[t] = (tuple(uni), tuple(ranked), tuple(sel))
    return out


# ------------------------------------------------------------------------------------------------ independent book


class Refused(Exception):
    pass


def leg_fee(wallet: float, stress: float):
    """A leg's cost from config/costs.yaml, computed here: BTC and ETH at the file's rates; every other coin with the
    pool fee and slippage x the file's small_coin_cost_multiplier; everything x stress, gas included."""
    major = H.costs_at(wallet, stress)

    def fee(sym: str, usd: float) -> float:
        m = 1.0 if sym in MAJORS else MULT
        rate = (m * major.pool_fee_bps + major.aggregator_fee_bps + m * major.slippage(usd)) / 1e4
        return usd * rate + major.gas_usd_per_trade

    return fee


def my_book(panel: pd.DataFrame, schedule: dict, wallet: float, stress: float, engine_legs: dict) -> dict:
    """Coin units and USDC cash, row by row (PLAN.md sections 5-7). A leg whose weight change is round-off
    (<= 1e-12) follows the engine's fill log, as tests/test_portfolio.unit_book does (TESTING.md #36)."""
    fee = leg_fee(wallet, stress)
    syms = sorted(set(panel.columns.get_level_values(0)))
    o = {s: panel[(s, "open")].to_numpy() for s in syms}
    c = {s: panel[(s, "close")].to_numpy() for s in syms}
    n = len(panel)
    cash, units, last = float(wallet), {}, {}
    prev = cash
    rows = {k: np.zeros(n) for k in ("ret", "turnover", "cost", "position", "n_held")}
    held, legs, cash_path, refs = [set()], [], [cash], []
    for t in range(1, n):
        for s in syms:
            if np.isfinite(c[s][t - 1]):
                last[s] = c[s][t - 1]
        here = {s for s in syms if np.isfinite(c[s][t])}
        v_ref = cash + sum(u * (o[s][t] if s in here else last[s]) for s, u in units.items())
        paid = traded = 0.0
        for s in sorted(set(units) - here):  # delisting or a missing day: sold at the last close x 0.7
            usd = units.pop(s) * last[s]
            gross = usd * 0.7
            f = min(fee(s, gross), gross)
            cash += gross - f
            paid += usd - gross + f
            traded += usd
            legs.append((t, s, "sell", usd, last[s], usd - gross + f, True))
        if t - 1 in schedule:
            v_open = cash + sum(u * o[s][t] for s, u in units.items())
            want = {s: w for s, w in schedule[t - 1].items() if w > 0.0 and s in here}
            fees = 0.0
            for s in sorted(set(units) | set(want)):
                drift = units.get(s, 0.0) * o[s][t] / v_open
                dw = want.get(s, 0.0) - drift
                if abs(dw) <= 1e-12:
                    if (t, s) not in engine_legs:
                        continue
                    usd = engine_legs[(t, s)]
                    assert usd <= 1e-11 * v_open
                else:
                    usd = abs(dw) * v_open
                f = fee(s, usd)
                fees += f
                traded += usd
                legs.append((t, s, "buy" if dw > 0 else "sell", usd, o[s][t], f, False))
            if fees >= v_open:
                raise Refused(t)
            paid += fees
            units = {s: w * (v_open - fees) / o[s][t] for s, w in want.items()}
            cash = max(0.0, 1.0 - sum(want.values())) * (v_open - fees)
        coins = sum(u * c[s][t] for s, u in units.items())
        value = cash + coins
        rows["ret"][t] = value / prev - 1.0
        rows["position"][t] = coins / value
        rows["n_held"][t] = len(units)
        if traded:
            rows["turnover"][t], rows["cost"][t] = traded / v_ref, paid / v_ref
            refs.append(v_ref)
        assert cash >= 0.0 and all(u > 0.0 for u in units.values())  # spot only: no debt, no short
        held.append(set(units))
        cash_path.append(cash)
        prev = value
    return {"rows": rows, "held": held, "legs": legs, "end": prev, "cash": cash_path, "refs": refs}


def engine_legs_of(res: pd.DataFrame) -> dict:
    f = res.attrs["fills"]
    f = f[~f["forced"]]
    return {(int(b), s): float(u) for b, s, u in zip(f["bar"], f["symbol"], f["usd"], strict=True)}


def run(fn, params, panel, cc):
    """The engine's result, or the refusal row ("cannot pay": the row whose date the message names)."""
    try:
        return fn(params, panel, cc), None
    except ValueError as e:
        msg = str(e)
        assert "cannot pay them" in msg, msg
        return None, msg


def check_against_book(panel, res, schedule, wallet, stress, k):
    book = my_book(panel, schedule, wallet, stress, engine_legs_of(res))
    for col in ("ret", "turnover", "cost", "position"):
        np.testing.assert_allclose(res[col].to_numpy(), book["rows"][col], rtol=0, atol=1e-12, err_msg=col)
    assert np.array_equal(res["n_held"].to_numpy(), book["rows"]["n_held"])
    # every leg: bar, coin, forced, price exactly; size and cost to 1e-12 of the wallet at that bar
    value = wallet * np.cumprod(1.0 + res["ret"].to_numpy())
    f = res.attrs["fills"]
    mine = sorted(book["legs"], key=lambda x: (x[0], x[6], x[1]))
    theirs = sorted(f.itertuples(index=False), key=lambda x: (x.bar, x.forced, x.symbol))
    assert len(mine) == len(theirs)
    for a, b in zip(mine, theirs, strict=True):
        assert (a[0], a[1], a[6], a[4]) == (b.bar, b.symbol, b.forced, b.price)
        scale = max(value[a[0] - 1], 1e-300)
        assert abs(a[3] - b.usd) <= 1e-12 * scale and abs(a[5] - b.cost) <= 1e-12 * scale
        if a[3] > 1e-9 * scale:
            assert a[2] == b.side
    assert book["end"] == pytest.approx(value[-1], rel=1e-10)
    validate_result(res, pd.DataFrame(index=panel.index))
    assert res.attrs["n_trades"] == len(res.attrs["trade_returns"]) == int((res["turnover"] > 0).sum())
    assert res.attrs["forced"] == int(f["forced"].sum())
    # one trade return per trading row: its V_ref to the next trading row's V_ref, the last to the end value
    ends = [*book["refs"][1:], book["end"]] if book["refs"] else []
    np.testing.assert_allclose(res.attrs["trade_returns"], [e / s - 1.0 for s, e in zip(book["refs"], ends, strict=True)],
                               rtol=0, atol=1e-11)
    assert (res["n_held"] <= k).all()
    return book


def check_holdings(panel, book, selected: dict, universe: dict, k: int):
    """After each fill only the decision's selection (inside its universe); never a coin on a row it has no bar."""
    here = {s: np.isfinite(panel[(s, "close")].to_numpy()) for s in set(panel.columns.get_level_values(0))}
    for d, sel in selected.items():
        assert set(sel) <= set(universe[d]) and len(sel) <= k
        if d + 1 < len(panel):
            assert book["held"][d + 1] <= set(sel), (d, book["held"][d + 1], sel)
    for t, h in enumerate(book["held"]):
        assert all(here[s][t] for s in h), (t, h)
        assert len(h) <= k


# ------------------------------------------------------------------------------------------------ journeys


@settings(suppress_health_check=[HealthCheck.too_slow], deadline=None)
@given(
    seed=st.integers(0, 10**6),
    m=st.integers(5, 30),
    params=SETTINGS,
    wallet=st.sampled_from(H.WALLETS),
    stress=st.sampled_from([1.0, 2.0]),
)
@example(seed=20261207, m=30, params={"lookback": 14, "k": 10, "filter": "none"}, wallet=1_000_000, stress=1.0)
@example(seed=7, m=5, params={"lookback": 91, "k": 10, "filter": "abs_mom"}, wallet=50, stress=2.0)
@example(seed=11, m=12, params={"lookback": 28, "k": 3, "filter": "btc_sma200"}, wallet=500, stress=1.0)
def test_a_customer_s_run_adds_up_and_follows_the_rule(seed, m, params, wallet, stress):
    """The rule's decisions by brute force; every row and leg against the independent book; the holdings."""
    panel = wide(market(seed, m)[0])
    k = params["k"]
    plan = M.plan(panel, params)
    mine = my_plan(panel, params["lookback"], k, params["filter"])
    assert set(plan["universe"]) == set(mine)
    for t, (uni, ranked, sel) in mine.items():
        assert plan["universe"][t] == uni
        assert plan["ranked"][t] == ranked
        assert plan["selected"][t] == sel
        assert plan["schedule"][t] == {s: 1.0 / k for s in sel}
        assert not set(uni) & set(EXCLUDED)
    res, refused = run(M.momentum, params, panel, costs_for(wallet, stress))
    if refused is not None:  # documented: a fill the wallet cannot pay is refused; the book stops on that day
        with pytest.raises(Refused) as e:
            my_book(panel, plan["schedule"], wallet, stress, {})
        assert str(panel.index[e.value.args[0]]) in refused
        return
    assert res.attrs["selected"] == plan["selected"]
    assert res.attrs["orders"].tolist() == [t for t in sorted(plan["schedule"]) if t < len(panel) - 1]
    book = check_against_book(panel, res, plan["schedule"], wallet, stress, k)
    check_holdings(panel, book, plan["selected"], plan["universe"], k)
    # doubled costs: the same orders, never a higher end value
    if stress == 1.0:
        res2, refused2 = run(M.momentum, params, panel, costs_for(wallet, 2.0))
        if res2 is not None:
            assert res2.attrs["orders"].tolist() == res.attrs["orders"].tolist()
            assert math.prod(1.0 + res2["ret"]) <= math.prod(1.0 + res["ret"]) * (1.0 + 1e-12)


@settings(suppress_health_check=[HealthCheck.too_slow], deadline=None)
@given(seed=st.integers(0, 10**6), m=st.integers(5, 20), params=st.sampled_from(GRID),
       wallet=st.sampled_from(H.WALLETS), draw=st.integers(0, 2**32 - 1))
@example(seed=3, m=20, params={"lookback": 14, "k": 5, "filter": "none"}, wallet=5_000, draw=0)
def test_the_random_null_adds_up_and_holds_only_the_ranked_coins(seed, m, params, wallet, draw):
    """The luck control (section 8) through the same book: its picks come from the ranked universe, as many as the
    rule's, and the run adds up."""
    panel = wide(market(seed, m)[0])
    k = params["k"]
    rule = M.plan(panel, params)
    null = M.plan(panel, params, np.random.default_rng(draw))
    for t, sel in null["selected"].items():
        assert len(sel) == len(rule["selected"][t]) == len(set(sel))
        assert set(sel) <= {s for s, _ in rule["ranked"][t]}
    res, refused = run(M.random_select, {**params, "seed": draw}, panel, costs_for(wallet, 1.0))
    assume(refused is None)
    assert res.attrs["selected"] == null["selected"]
    book = check_against_book(panel, res, null["schedule"], wallet, 1.0, k)
    check_holdings(panel, book, null["selected"], rule["universe"], k)


def tamper(frames: dict, cut, rng) -> dict:
    """Every field of every coin changed from close ``cut`` on (row-wise positive factors keep the bars valid), one
    coin's data ending at the cut, and two coins added after it (one sorting first, with the largest volume)."""
    out = {}
    ending = sorted(s for s in frames if s not in MAJORS)[0]
    for s, f in frames.items():
        f = f.copy()
        later = f.index >= cut
        if s == ending:
            f = f[~later]
        else:
            k = np.exp(rng.normal(0.0, 0.5, later.sum()))
            f.loc[later, ["open", "high", "low", "close"]] = f.loc[later, ["open", "high", "low", "close"]].mul(k, axis=0)
            f.loc[later, ["volume", "quote_volume"]] *= np.exp(rng.normal(0.0, 1.0, (later.sum(), 1)))
        if len(f):
            out[s] = f
    for sym in ("AAAUSDT", "ZZZUSDT"):
        new = frames["BTCUSDT"].loc[cut:].copy()
        out[sym] = new.assign(quote_volume=1e15, volume=1e15 / new["close"])
    return out


@settings(suppress_health_check=[HealthCheck.too_slow], deadline=None)
@given(seed=st.integers(0, 10**6), m=st.integers(5, 14), cut=st.integers(92, N_ROWS - 2), params=SETTINGS,
       null=st.booleans())
@example(seed=20261207, m=12, cut=98, params={"lookback": 14, "k": 3, "filter": "abs_mom"}, null=False)
def test_no_look_ahead_across_coins(seed, m, cut, params, null):
    """Everything decided at or before close cut - 1, and every result row and leg before row cut, is the same when
    every bar from close cut on changes, a coin's data ends at cut and new coins list at cut."""
    frames = market(seed, m)[0]
    cut_ts = grid(N_ROWS)[cut]
    a, b = wide(frames), wide(tamper(frames, cut_ts, np.random.default_rng(seed)))
    rng = (lambda: np.random.default_rng(seed)) if null else (lambda: None)
    pa, pb = M.plan(a, params, rng()), M.plan(b, params, rng())
    for key in ("universe", "ranked", "selected", "schedule"):
        assert {t: v for t, v in pa[key].items() if t < cut} == {t: v for t, v in pb[key].items() if t < cut}
    fn, p = (M.random_select, {**params, "seed": seed}) if null else (M.momentum, params)
    cc = costs_for(5_000, 1.0)
    ra, refused_a = run(fn, p, a, cc)
    rb, refused_b = run(fn, p, b, cc)
    assume(refused_a is None and refused_b is None)
    pd.testing.assert_frame_equal(ra.iloc[:cut], rb.iloc[:cut])
    fa, fb = ra.attrs["fills"], rb.attrs["fills"]
    pd.testing.assert_frame_equal(fa[fa["bar"] < cut].reset_index(drop=True), fb[fb["bar"] < cut].reset_index(drop=True))


@settings(suppress_health_check=[HealthCheck.too_slow], deadline=None)
@given(seed=st.integers(0, 10**6), m=st.integers(5, 14), params=st.sampled_from(GRID),
       power=st.sampled_from([-40, -20, 20, 30]), every=st.booleans())
def test_huge_and_tiny_prices_change_nothing(seed, m, params, power, every):
    """Prices x 2^power (one coin, or every coin) leave every decision and every result bit for bit the same: the
    rule reads only price ratios, and the book only USD values."""
    frames = market(seed, m)[0]
    target = sorted(frames) if every else [sorted(s for s in frames if s not in MAJORS)[0]]
    scaled = dict(frames)
    for s in target:
        f = frames[s].copy()
        f[["open", "high", "low", "close"]] *= 2.0**power
        f["volume"] /= 2.0**power
        scaled[s] = f
    cc = costs_for(5_000, 1.0)
    ra, _ = run(M.momentum, params, wide(frames), cc)
    rb, _ = run(M.momentum, params, wide(scaled), cc)
    assume(ra is not None and rb is not None)
    pd.testing.assert_frame_equal(ra, rb)
    assert ra.attrs["selected"] == rb.attrs["selected"]
    fa, fb = ra.attrs["fills"].copy(), rb.attrs["fills"].copy()
    fb.loc[fb["symbol"].isin(target), "price"] /= 2.0**power
    pd.testing.assert_frame_equal(fa, fb)


@settings(suppress_health_check=[HealthCheck.too_slow], deadline=None)
@given(seed=st.integers(0, 10**6), m=st.integers(5, 16), wallet=st.sampled_from(H.WALLETS),
       every=st.sampled_from([None, 1, 7, 30]))
def test_the_benchmarks_add_up(seed, m, wallet, every):
    """B3 (each Monday the whole universe at 1 / its size) and B1/B2 (BTC bought at row 0, restored every N rows)
    through the same book; the universe from ``my_plan``."""
    panel = wide(market(seed, m)[0])
    cc = costs_for(wallet, 1.0)
    uni = {t: u for t, (u, _, _) in my_plan(panel, 14, 3, "none").items()}
    sched = {t: {s: 1.0 / len(u) for s in u} for t, u in uni.items()}
    res, refused = run(M.basket, {}, panel, cc)
    if res is not None:
        check_against_book(panel, res, sched, wallet, 1.0, 20)
    w = {"BTCUSDT": 0.5 if every else 1.0}
    res, refused = run(M.hold_fixed, {"weights": w, "every": every}, panel, cc)
    assume(res is not None)
    rows = [0] if every is None else range(0, len(panel), every)
    check_against_book(panel, res, {t: w for t in rows}, wallet, 1.0, 1)


def test_same_inputs_same_answer():
    panel = wide(market(20261207, 25)[0])
    cc = costs_for(50_000, 1.0)
    for fn, p in ((M.momentum, {"lookback": 28, "k": 5, "filter": "none"}),
                  (M.random_select, {"lookback": 28, "k": 5, "filter": "none", "seed": 42})):
        a, b = fn(p, panel, cc), fn(p, panel.copy(), cc)
        pd.testing.assert_frame_equal(a, b)
        pd.testing.assert_frame_equal(a.attrs["fills"], b.attrs["fills"])
        assert a.attrs["selected"] == b.attrs["selected"]
        assert np.array_equal(a.attrs["trade_returns"], b.attrs["trade_returns"])
    other = M.random_select({"lookback": 28, "k": 5, "filter": "none", "seed": 43}, panel, cc)
    assert other.attrs["selected"] != a.attrs["selected"]  # another seed draws other coins


# ------------------------------------------------------------------------------------------------ by hand


def path(closes, n: int, qv: float = 1e6) -> pd.DataFrame:
    """Daily bars from a close path (None = no bar); open = the previous close (or the close)."""
    ohlc = []
    for i, c in enumerate(closes):
        prev = closes[i - 1] if i and closes[i - 1] is not None else c
        ohlc.append((prev, max(prev, c), min(prev, c), c) if c is not None else (1.0, 1.0, 1.0, 1.0))
    keep = np.array([i for i, c in enumerate(closes) if c is not None])
    return to_frame(np.array(ohlc, dtype=float), np.full(n, qv), keep, n)


@pytest.mark.parametrize("wallet", H.WALLETS)
@pytest.mark.parametrize("stress", [1.0, 2.0])
def test_delisting_proceeds_are_the_last_close_x_0_7_minus_the_capped_leg_cost(wallet, stress):
    """X (a small coin) bought at row 1's open; its data ends at row 5 (close 20); sold at row 6 at 20 x 0.7, paying
    its leg cost on the proceeds at the small-coin rate, capped at the proceeds."""
    n = 10
    panel = wide({"BTCUSDT": path([100.0] * n, n), "XUSDT": path([10.0, 10, 12, 12, 15, 20] + [None] * 4, n)})
    fee = leg_fee(wallet, stress)
    res = M.simulate(panel, costs_for(wallet, stress), {0: {"XUSDT": 0.5}})
    f = res.attrs["fills"]
    buy, sale = f.iloc[0], f.iloc[1]
    assert (buy.symbol, buy.side, buy.forced, buy.price) == ("XUSDT", "buy", False, 10.0)
    assert buy.cost == pytest.approx(fee("XUSDT", 0.5 * wallet), rel=1e-12)
    units = 0.5 * (wallet - buy.cost) / 10.0
    cash = 0.5 * (wallet - buy.cost)
    usd = units * 20.0
    gross = usd * 0.7
    proceeds = gross - min(fee("XUSDT", gross), gross)
    assert (sale.symbol, sale.side, sale.forced, sale.price, sale.bar) == ("XUSDT", "sell", True, 20.0, 6)
    assert sale.usd == pytest.approx(usd, rel=1e-12)
    assert sale.cost == pytest.approx(usd - proceeds, rel=1e-12)
    v5 = cash + usd
    assert res["ret"].iloc[6] == pytest.approx((cash + proceeds) / v5 - 1.0, rel=1e-12, abs=1e-15)
    assert res["n_held"].iloc[6:].tolist() == [0] * 4 and (res["ret"].iloc[7:] == 0.0).all()
    if wallet == 50:  # 50 USD: half the wallet in X is worth ~70 USD at 20; the proceeds pay their own leg cost
        assert proceeds > 0.0
    validate_result(res, pd.DataFrame(index=panel.index))


def test_a_delisting_worth_less_than_its_gas_loses_the_whole_proceeds():
    """At 50 USD a holding that fell 99.9% before delisting is worth less than its gas: the cost is capped at the
    proceeds (never paid from cash), so only the holding is lost."""
    n = 10
    panel = wide({"BTCUSDT": path([100.0] * n, n), "XUSDT": path([10.0, 10, 1, 0.1, 0.01] + [None] * 5, n)})
    res = M.simulate(panel, costs_for(50, 1.0), {0: {"XUSDT": 1 / 3}})
    sale = res.attrs["fills"].iloc[1]
    assert sale.forced and sale.bar == 5 and sale.cost == sale.usd
    cash_before = res["ret"].add(1.0).iloc[:5].prod() * 50 * (1.0 - res["position"].iloc[4])
    assert res["ret"].add(1.0).iloc[:6].prod() * 50 == pytest.approx(cash_before, rel=1e-12)
    assert res["position"].iloc[5] == 0.0


def test_a_major_coin_s_forced_sale_pays_the_major_rate():
    n = 10
    panel = wide({"BTCUSDT": path([100.0] * n, n), "ETHUSDT": path([10.0, 10, 12, 12, 15, 20] + [None] * 4, n)})
    fee = leg_fee(50_000, 1.0)
    res = M.simulate(panel, costs_for(50_000, 1.0), {0: {"ETHUSDT": 0.5}})
    sale = res.attrs["fills"].iloc[1]
    gross = sale.usd * 0.7
    assert sale.cost == pytest.approx(sale.usd - gross + fee("ETHUSDT", gross), rel=1e-12)


def test_the_small_coin_multiplier_is_read_from_config():
    """costs.yaml's multiplier (2.0, owner 2026-11-25) on the pool fee and slippage of every coin but BTC and ETH,
    the aggregator fee and gas unchanged; the 2x stress on top of it, gas included."""
    assert MULT == 2.0
    for wallet in H.WALLETS:
        for stress in (1.0, 2.0):
            cc = costs_for(wallet, stress)
            fee = leg_fee(wallet, stress)
            for usd in (1.0, 100.0, 700.0, 5_000.0, 60_000.0, 400_000.0):
                for sym in ("BTCUSDT", "ETHUSDT", "SOLUSDT", "JUPUSDT"):
                    assert cc.leg_cost(sym, usd) == pytest.approx(fee(sym, usd), rel=1e-14)
            assert cc.minor.gas_usd_per_trade == cc.major.gas_usd_per_trade == RAW["gas_usd_per_trade"] * stress
            assert cc.minor.aggregator_fee_bps == RAW["aggregator_fee_bps"] * stress
            assert cc.capital_usd == wallet
    # a minor leg costs more than a major leg of the same size whenever slippage or the pool fee is above 0
    cc = costs_for(5_000, 1.0)
    assert cc.leg_cost("SOLUSDT", 1_000.0) > cc.leg_cost("BTCUSDT", 1_000.0)


def falling_market(seed: int, m: int):
    return wide(market(seed, m, falling=True)[0])


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_every_coin_falling_with_abs_mom_holds_only_usdc(seed):
    panel = falling_market(seed, 10)
    for lb in M.LOOKBACKS:
        for k in M.KS:
            p = {"lookback": lb, "k": k, "filter": "abs_mom"}
            plan = M.plan(panel, p)
            assert all(r < 0 for t in plan["ranked"] for _, r in plan["ranked"][t])
            res = M.momentum(p, panel, costs_for(5_000, 1.0))
            assert (res["ret"] == 0.0).all() and (res["n_held"] == 0).all() and res.attrs["n_trades"] == 0
            # without the filter the rule holds K falling coins (the docs promise no cash filter there)
            none = M.plan(panel, {**p, "filter": "none"})
            assert max(len(s) for s in none["selected"].values()) == min(k, max(len(u) for u in plan["universe"].values()))


def test_a_universe_smaller_than_k_holds_the_universe_at_1_over_k():
    """Four eligible coins and K = 10: each held at 1/10, the rest (60%) in USDC."""
    n = 120
    rng = np.random.default_rng(5)
    frames = {s: path(list(100 * np.exp(np.cumsum(rng.normal(0.002, 0.02, n)))), n)
              for s in ("BTCUSDT", "ETHUSDT", "AUSDT", "BUSDT")}
    panel = wide(frames)
    res = M.simulate(panel, M.CoinCosts(Costs.zero(), Costs.zero()), M.plan(panel, {"lookback": 14, "k": 10,
                                                                                     "filter": "none"})["schedule"])
    plan = M.plan(panel, {"lookback": 14, "k": 10, "filter": "none"})
    first_fill = min(t for t, sel in plan["schedule"].items() if sel) + 1
    assert res["n_held"].iloc[first_fill] == 4
    held_share = res["position"].iloc[first_fill]
    assert 0.3 < held_share < 0.5  # 40% bought at the open, then one day's move
    plan = M.plan(panel, {"lookback": 14, "k": 10, "filter": "none"})
    assert all(len(s) <= 4 and all(w == 0.1 for w in plan["schedule"][t].values())
               for t, s in plan["selected"].items())


def test_a_late_listing_waits_91_days_whatever_its_return_and_volume():
    n = 200
    btc = path([100.0] * n, n)
    late = [None] * 40 + [10.0 * 1.05**i for i in range(n - 40)]
    panel = wide({"BTCUSDT": btc, "NEWUSDT": path(late, n, qv=1e12)})
    plan = M.plan(panel, {"lookback": 14, "k": 3, "filter": "none"})
    for t, uni in plan["universe"].items():
        assert ("NEWUSDT" in uni) == (t >= 40 + 91)
    assert all("NEWUSDT" not in s for t, s in plan["selected"].items() if t < 131)
    assert any("NEWUSDT" in s for s in plan["selected"].values())


def test_exact_ties_go_to_the_symbol_first():
    """B and C have the same returns and the same volume (C is B x 2): with one slot left B is held, never C."""
    n = 130
    rng = np.random.default_rng(9)
    walk = 100 * np.exp(np.cumsum(rng.normal(0.003, 0.02, n)))
    frames = {"BTCUSDT": path(list(walk * 3.0 + np.arange(n)), n, qv=5e6),  # rises most
              "BUSDT": path(list(walk), n), "CUSDT": path(list(walk * 2.0), n),
              "DUSDT": path([50.0] * n, n)}
    panel = wide(frames)
    plan = M.plan(panel, {"lookback": 14, "k": 2, "filter": "none"})
    for t, ranked in plan["ranked"].items():
        r = dict(ranked)
        if "BUSDT" in r:
            assert r["BUSDT"] == r["CUSDT"]
            names = [s for s, _ in ranked]
            assert names.index("BUSDT") + 1 == names.index("CUSDT")
            assert "CUSDT" not in plan["selected"][t] or "BUSDT" in plan["selected"][t]


def test_an_excluded_coin_is_never_held_whatever_its_volume():
    frames, _ = market(4, 12)
    for i, sym in enumerate(EXCLUDED):
        f = frames["BTCUSDT"].copy()
        frames[sym] = f.assign(close=f["close"] * (1.0 + 0.01 * i), high=f["high"] * (1.0 + 0.01 * i),
                               quote_volume=1e15)
    panel = wide(frames)
    for params in GRID[::5]:
        res = M.momentum(params, panel, costs_for(5_000, 1.0))
        held = set(res.attrs["fills"]["symbol"])
        assert not held & set(EXCLUDED)


@pytest.mark.parametrize("wallet", H.WALLETS)
def test_every_setting_of_the_box_runs_at_every_wallet(wallet):
    """All 36 settings of the search box on one 15-coin market: a result that passes the contract, or the
    documented refusal of a fill the wallet cannot pay (the run stops; nothing is paid from negative cash)."""
    panel = wide(market(20261207, 15)[0])
    refusals = 0
    for params in GRID:
        res, refused = run(M.momentum, params, panel, costs_for(wallet, 1.0))
        if res is None:
            refusals += 1
            continue
        validate_result(res, pd.DataFrame(index=panel.index))
        assert np.isfinite(res.to_numpy()).all()
    if wallet >= 5_000:
        assert refusals == 0


@pytest.mark.parametrize(
    ("params", "match"),
    [
        ({"lookback": 14, "k": 0, "filter": "none"}, "k must be >= 1"),
        ({"lookback": 14, "k": 21, "filter": "none"}, "k must be <= 20"),
        ({"lookback": 14, "k": True, "filter": "none"}, "k must be an integer"),
        ({"lookback": 0, "k": 3, "filter": "none"}, "lookback must be >= 1"),
        ({"lookback": 2.5, "k": 3, "filter": "none"}, "lookback must be an integer"),
        ({"lookback": 14, "k": 3, "filter": "sma"}, "filter must be one of"),
        ({"lookback": 14, "k": 3}, "filter must be one of"),
        ({"lookback": 14, "k": 3, "filter": "none", "band": 0.1}, "unknown params"),
        ([("lookback", 14)], "params must be a dict"),
    ],
)
def test_bad_settings_are_refused_cleanly(params, match):
    panel = wide(market(1, 6)[0])
    with pytest.raises(ValueError, match=match):
        M.momentum(params, panel, costs_for(5_000, 1.0))


def test_bad_panels_and_costs_are_refused_cleanly():
    frames = market(1, 6)[0]
    panel = wide(frames)
    p = {"lookback": 14, "k": 3, "filter": "none"}
    with pytest.raises(ValueError, match="costs must be a CoinCosts"):
        M.momentum(p, panel, Costs.from_yaml())
    with pytest.raises(ValueError, match="seed must be >= 0"):
        M.random_select({**p, "seed": -1}, panel, costs_for(5_000, 1.0))
    no_btc = {s: f for s, f in frames.items() if s != "BTCUSDT"}
    with pytest.raises(ValueError, match="must hold BTCUSDT"):
        wide(no_btc)
    hourly = {s: f.set_axis(f.index + pd.Timedelta(hours=1), axis=0) for s, f in frames.items()}
    with pytest.raises(ValueError, match="00:00 UTC"):
        wide(hourly)
    with pytest.raises(ValueError, match="all NaN"):
        bad = panel.copy()
        bad.loc[bad.index[50], ("BTCUSDT", "close")] = np.nan
        M.momentum(p, bad, costs_for(5_000, 1.0))
    with pytest.raises(ValueError, match="not a Binance USDT symbol"):
        wide({**frames, "SOLBTC": frames["BTCUSDT"]})
