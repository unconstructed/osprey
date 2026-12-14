"""Runners under the backtest contract (TESTING.md 5.6).

Every test in ``tests/contract/`` takes the parametrised ``runner`` fixture, so each guarantee runs against
every entry of ``RUNNERS``. **Adding a runner is one new entry**, e.g. for milestone 2:

    Runner("nautilus_dip_buy", nautilus.dip_buy, {"drop": 0.05, "lookback": 5}, tol=1e-8,
           bad_params=({"drop": 0.0, "lookback": 5},))

Choose ``params`` that trade often on ordinary random paths (``test_runner_trades_on_the_synthetic_market``
guards against a vacuous entry). ``tol`` is the absolute tolerance of the per-bar identities: round-off only
for the reference (1e-12). An engine that keeps cash and coin quantities in fixed precision gets a looser,
written-down value.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import pytest

from lab.runner import nautilus, reference
from lab.runner import nautilus_portfolio as npf
from lab.runner import portfolio as pf
from lab.runner.interface import BAR_COLUMNS, RESULT_COLUMNS, validate_bars
from lab.runner.reference import Costs


def dip_buy_with_forecast(params: dict, bars: pd.DataFrame, costs: Costs | None = None) -> pd.DataFrame:
    """``dip_buy`` sized from a model column (``vol_col``). The stand-in forecast is a point-in-time function of
    the bars: 1.2 x the annualised 5-bar realised volatility, NaN for the first 5 bars (so the fallback to
    realised volatility runs too). Tampering bars from ``cut`` on therefore can't move it before ``cut``."""
    validate_bars(bars)
    forecast = 1.2 * reference.realised_vol(bars["close"].to_numpy(dtype=float), 5)
    return reference.dip_buy({**params, "vol_col": "pred_vol"}, bars.assign(pred_vol=forecast), costs)


def scheduled_ladder(params: dict, bars: pd.DataFrame, costs: Costs | None = None) -> pd.DataFrame:
    """``scheduled`` on a point-in-time ladder column ``target``: at close t, the share of the last 3 bars that
    closed down (0, 1/3, 2/3 or 1; 0 before 3 returns exist). Partial steps up and down exercise drifted weights
    inside one round trip. The column at t reads closes t-3..t only, so tampering bars from ``cut`` on can't move
    it before ``cut``. ``params`` pass through unchanged (``{"col": "target"}``)."""
    validate_bars(bars)
    close = bars["close"].to_numpy(dtype=float)
    down = np.zeros(len(close))
    down[1:] = close[1:] < close[:-1]
    ladder = np.zeros(len(close))
    for t in range(3, len(close)):
        ladder[t] = down[t - 2 : t + 1].sum() / 3.0
    return reference.scheduled(params, bars.assign(target=ladder), costs)


def _on_one_asset(rule, rule_params, bars, costs, on_nautilus: bool) -> pd.DataFrame:
    """A multi-asset rule (``lab/runner/portfolio.py``, milestone 3 part C) on a one-asset mix panel built from
    ``bars``, as the contract sees a runner: the four result columns on ``bars.index``, ``n_trades`` (fill bars) and
    ``trade_returns`` per ROUND TRIP. The engine logs one return per fill (V_open of a fill to V_open of the next);
    a round trip starts with a fill out of a flat book, and the book is cash (constant) between an exit and the next
    entry, so the product of its fills' returns is the contract's value[exit] / value[entry - 1]."""
    validate_bars(bars)
    panel = pf.make_mix_panel({"A": bars[list(BAR_COLUMNS)]}, snapshot_id="contract")
    result = npf.run(rule, rule_params, panel, costs) if on_nautilus else rule(rule_params, panel, costs)
    out = result[list(RESULT_COLUMNS)].copy()
    out.index = bars.index
    pos, turnover = out["position"].to_numpy(), out["turnover"].to_numpy()
    trips: list[float] = []
    for i, t in enumerate(np.flatnonzero(turnover > 0)):
        if i == 0 or pos[t - 1] == 0.0:
            trips.append(1.0)
        trips[-1] *= 1.0 + result.attrs["trade_returns"][i]
    out.attrs = {"trade_returns": np.asarray(trips, dtype=float) - 1.0, "n_trades": result.attrs["n_trades"]}
    # The engine's fill log in the contract's shape (one asset: one leg per fill). The leg's cost is in USD; as a
    # share of the book it is cost / V_open, with V_open = usd / |weight change| read back from the same leg.
    fills = result.attrs["fills"]
    change = (fills["weight_after"] - fills["weight_before"]).abs().to_numpy()
    out.attrs["trades"] = pd.DataFrame(
        {
            "ts": bars.index[fills["bar"].to_numpy()],
            "side": np.asarray(fills["side"].tolist(), dtype=str),  # the engine's sides, typed as reference.py's
            "price": fills["price"].to_numpy(),
            "turnover": change,
            "cost": fills["cost"].to_numpy() * change / fills["usd"].to_numpy(),
            "weight_before": fills["weight_before"].to_numpy(),
            "weight_after": fills["weight_after"].to_numpy(),
        }
    )
    return out


def mix_rebalance(params: dict, bars: pd.DataFrame, costs: Costs | None = None, on_nautilus=False) -> pd.DataFrame:
    """``portfolio.rebalance_mix`` holding asset ``A`` at ``params["targets"]``."""
    return _on_one_asset(pf.rebalance_mix, params, bars, costs, on_nautilus)


def mix_ladder(params: dict, bars: pd.DataFrame, costs: Costs | None = None, on_nautilus=False) -> pd.DataFrame:
    """``portfolio.scheduled_mix`` on the point-in-time ladder of ``scheduled_ladder`` (0, 1/3, 2/3 or 1 of ``A``,
    the share of the last 3 bars that closed down), ordered at each close where it changes. Params other than
    ``window`` (which must be 3) go to the rule, which refuses them."""
    if params.get("window") != 3:
        raise ValueError(f"mix_ladder: window must be 3, got {params.get('window')!r}")
    validate_bars(bars)
    close = bars["close"].to_numpy(dtype=float)
    down = np.zeros(len(close))
    down[1:] = close[1:] < close[:-1]
    ladder = np.zeros(len(close))
    for t in range(3, len(close)):
        ladder[t] = down[t - 2 : t + 1].sum() / 3.0
    schedule = {t: {"A": ladder[t]} for t in range(len(close)) if t == 0 or ladder[t] != ladder[t - 1]}
    rest = {k: v for k, v in params.items() if k != "window"}
    return _on_one_asset(pf.scheduled_mix, {**rest, "schedule": schedule}, bars, costs, on_nautilus)


@dataclass(frozen=True)
class Runner:
    """One runner with one parameter set, as the contract tests see it.

    - ``fn(params, bars)`` or, if ``supports_costs``, ``fn(params, bars, costs=Costs)``.
    - ``params``: passed as is (not copied), so a runner that mutates its params is caught.
    - ``tol``: absolute tolerance for the per-bar identities (scaled by the bar count for products).
    - ``bad_params``: parameter sets the runner must reject with ``ValueError``.
    """

    name: str
    fn: Callable[..., pd.DataFrame]
    params: dict
    supports_costs: bool = True
    tol: float = 1e-12
    bad_params: tuple[dict, ...] = field(default=())

    def run(self, bars: pd.DataFrame, costs: Costs | None = None) -> pd.DataFrame:
        """Run on ``bars``. ``costs=None`` uses the runner's own default (config/costs.yaml)."""
        if costs is None:
            return self.fn(self.params, bars)
        if not self.supports_costs:
            pytest.skip(f"{self.name} does not take a cost model")
        return self.fn(self.params, bars, costs=costs)


RUNNERS: tuple[Runner, ...] = (
    Runner(
        "ref_dip_buy",
        reference.dip_buy,
        {"drop": 0.05, "lookback": 5},
        bad_params=(
            {},
            {"drop": 0.0, "lookback": 5},
            {"drop": 0.05, "lookback": 0},
            {"drop": 0.05, "lookback": 5, "stop_loss": 0.1},
        ),
    ),
    Runner(
        "ref_dip_buy_stop_hold_vol",
        reference.dip_buy,
        {
            "drop": 0.04,
            "lookback": 5,
            "stop": 0.03,
            "hold": 4,
            "weight": 0.8,
            "vol_target": 0.5,
            "vol_lookback": 5,
        },
        bad_params=(
            {"drop": 0.04, "lookback": 5, "stop": 1.0},
            {"drop": 0.04, "lookback": 5, "hold": 0},
            {"drop": 0.04, "lookback": 5, "vol_target": -0.5},
            {"drop": 0.04, "lookback": 5, "vol_target": 0.5, "vol_lookback": 1},
        ),
    ),
    Runner(
        "ref_dip_buy_model_vol",
        dip_buy_with_forecast,
        {"drop": 0.05, "lookback": 5, "hold": 6, "vol_target": 0.5},
        bad_params=({"drop": 0.05, "lookback": 5}, {"drop": 0.05, "lookback": 5, "vol_target": 0.0}),
    ),
    Runner("ref_buy_and_hold", reference.buy_and_hold, {}, bad_params=({"weight": 0.0}, {"weight": 1.5})),
    Runner("ref_buy_and_hold_half", reference.buy_and_hold, {"weight": 0.5}, bad_params=({"size": 0.5},)),
    Runner(
        "ref_constant_mix",
        reference.constant_mix,
        {"weight": 0.5},
        bad_params=({"weight": 1.2}, {"every": 0}, {"band": -0.1}),
    ),
    Runner(
        "ref_constant_mix_every_band",
        reference.constant_mix,
        {"weight": 0.6, "every": 3, "band": 0.01},
        bad_params=({"band": 1.0}, {"every": 2.5}),
    ),
    Runner(
        "ref_scheduled_ladder",
        scheduled_ladder,
        {"col": "target"},
        bad_params=({}, {"col": "nope"}, {"col": "close"}, {"col": "volume"}, {"col": "target", "hold": 3}),
    ),
    Runner(
        "ref_random_entry",
        reference.random_entry,
        {"n_trades": 3, "hold": 3, "seed": 7},
        bad_params=({"n_trades": 3}, {"n_trades": -1, "hold": 3}, {"n_trades": 50, "hold": 30}),
    ),
)


REFERENCE_RUNNERS = RUNNERS

# Milestone 2: every reference entry again, on NautilusTrader (lab/runner/nautilus.py). Same rule code, same
# params and bad params; the book, the orders, the fills and the fees are Nautilus's. Its tolerance is the
# runner's written-down fixed-point round-off (nautilus.TOL).
NAUTILUS_RUNNERS = tuple(
    Runner(
        r.name.replace("ref_", "nautilus_", 1),
        nautilus.wrap(r.fn),
        r.params,
        supports_costs=r.supports_costs,
        tol=nautilus.TOL,
        bad_params=r.bad_params,
    )
    for r in REFERENCE_RUNNERS
)

# Milestone 3 part C: the multi-asset engine for any assets (lab/runner/portfolio.py and nautilus_portfolio.py) on a
# one-asset panel (docs/stocks/runner-plan.md, test 6), on both engines.
_MIX_BAD = (
    {"targets": {"A": 1.5}, "band": 0.0, "every": 1},
    {"targets": {"B": 0.5}, "band": 0.0, "every": 1},
    {"targets": {"A": 0.6}, "band": 0.0, "every": 0},
)
MIX_RUNNERS = tuple(
    Runner(f"{engine}_{name}", functools.partial(fn, on_nautilus=engine == "nautilus"), params, tol=tol, bad_params=bad)
    for engine, tol in (("ref", 1e-12), ("nautilus", nautilus.TOL))
    for name, fn, params, bad in (
        ("mix_rebalance", mix_rebalance, {"targets": {"A": 0.6}, "band": 0.01, "every": 2}, _MIX_BAD),
        ("mix_ladder", mix_ladder, {"window": 3}, ({}, {"window": 3, "band": 0.0})),
    )
)

RUNNERS = REFERENCE_RUNNERS + NAUTILUS_RUNNERS + MIX_RUNNERS


@pytest.fixture(scope="session", params=RUNNERS, ids=[r.name for r in RUNNERS])
def runner(request) -> Runner:
    return request.param
