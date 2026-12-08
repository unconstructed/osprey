"""Shared helpers for the qa-tester's journeys (`.claude/agents/qa-tester.md`).

Thin re-exports of the independent checkers the existing tests already have, so a journey checks the engine
against an independent book without copying code, plus the customer's wallet sizes, the cost model at a wallet
size and the Steady limits as read from ``config/``.

The re-exports load lazily (the test modules they come from import optuna and the search code), so
``from tests.qa.helpers import costs_at`` stays cheap. Works under pytest and with ``uv run python`` from the repo
root (the ``tests/`` folder is put on ``sys.path`` when it is missing, as pytest's rootdir import does, because
``tests/test_trend.py`` imports ``test_portfolio`` by its top-level name).
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import numpy as np

from lab.runner import portfolio as pf
from lab.runner.reference import Costs

WALLETS: tuple[int, ...] = (50, 500, 5_000, 50_000, 1_000_000)  # the customer wallets of the role file, USD
HEADROOM = 0.02  # the lab's 2-point margin inside every limit (holdmix.HEADROOM, steady.HEADROOM, ...)

_TESTS_DIR = str(Path(__file__).resolve().parents[1])

# name -> (top-level test module, attribute)
_REEXPORTS = {
    "unit_book": ("test_portfolio", "unit_book"),
    "random_panel": ("test_portfolio", "random_panel"),
    "random_bars": ("test_portfolio", "random_bars"),
    "run_checked": ("test_portfolio", "run_checked"),
    "tamper_from": ("test_portfolio", "tamper_from"),
    "target_of": ("test_portfolio", "target_of"),
    "fill_bars_of": ("test_portfolio", "fill_bars_of"),
    "REFUSAL": ("test_portfolio", "REFUSAL"),
    "ALL_COLUMNS": ("test_portfolio", "ALL_COLUMNS"),
    "vector_book": ("test_trend", "vector_book"),
    "build_bars": ("conftest", "build_bars"),
}

__all__ = ["HEADROOM", "WALLETS", "costs_at", "dollar_book", "limit_params", "steady_limits", *sorted(_REEXPORTS)]


def __getattr__(name: str):
    """PEP 562: load a re-exported checker on first use (``from tests.qa.helpers import unit_book`` works)."""
    if name not in _REEXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    if _TESTS_DIR not in sys.path:
        sys.path.append(_TESTS_DIR)
    module, attr = _REEXPORTS[name]
    value = getattr(importlib.import_module(module), attr)
    globals()[name] = value
    return value


def costs_at(capital: float, stress: float = 1.0) -> Costs:
    """``config/costs.yaml``'s cost model (``Costs.from_yaml``) for a wallet starting at ``capital`` USD; with
    ``stress`` != 1, every cost (gas included) times ``stress`` (``Costs.stressed``; 2.0 = the doubled-cost
    rerun). ``stress=1.0`` returns ``from_yaml``'s object unchanged (not ``stressed(1.0)``)."""
    costs = Costs.from_yaml(capital_usd=capital)
    return costs if stress == 1.0 else costs.stressed(stress)


def steady_limits() -> dict:
    """``portfolio.risk_limits("steady")`` as read from ``config/risk_levels.yaml``: keys ``level``, ``path``,
    ``sha256``, ``coins``, ``min_cash`` (0.20 today), ``max_coin`` (0.60), ``max_drawdown_budget`` (0.35),
    ``max_drawdown_budget_pct``. Fractions, never typed."""
    return pf.risk_limits("steady")


def limit_params(level: str = "steady") -> dict:
    """``{"min_cash": ..., "max_coin": ...}`` of a level, ready to pass to ``portfolio.rebalance`` (only the keys
    the level sets; ``None`` values dropped)."""
    lim = pf.risk_limits(level)
    return {k: lim[k] for k in ("min_cash", "max_coin") if lim[k] is not None}


def dollar_book(panel, result, costs):
    """An independent book of coin units and USDC cash for a run that holds dollar orders (buy-the-dip after amendment
    R3, owner 2026-12-07, Q6), in ``vector_book``'s return format: at a fill bar t the order decided at close t - 1 is
    either a target vector (``attrs["order_targets"]``: the wallet is re-cut to it after its legs' costs, as
    ``vector_book``) or a dollar order (``attrs["order_kinds"]`` "dollar"): each leg's USD (``attrs["order_usd"]``, the
    USD the order asked for) leaves the cash and its coin gains ``(usd - usd * rate(usd) - gas) / open`` units; nothing
    is sold. The legs that trade are the engine's fill log's, as in ``vector_book``."""
    n = len(panel)
    assets = pf.ASSETS
    o = {a: panel[(a, "open")].to_numpy(dtype=float) for a in assets}
    c = {a: panel[(a, "close")].to_numpy(dtype=float) for a in assets}
    log = result.attrs["fills"]
    traded = {(int(b), a) for b, a in zip(log["bar"], log["asset"], strict=True)}
    orders = [int(t) for t in result.attrs["orders"]]
    kinds = [str(k) for k in result.attrs["order_kinds"]]
    asked = [tuple(u) for u in result.attrs["order_usd"].tolist()]
    vectors = [tuple(v) for v in result.attrs["order_targets"].tolist()]
    by_fill = {t + 1: (k, u, v) for t, k, u, v in zip(orders, kinds, asked, vectors, strict=True)}
    units = dict.fromkeys(assets, 0.0)
    cash = costs.capital_usd
    value = [0.0] * n
    value[0] = cash
    out = {col: [0.0] * n for col in ("ret", "position", "turnover", "cost", "w_BTC", "w_ETH")}
    legs, v_open = [], []
    for t in range(1, n):
        if any((t, a) in traded for a in assets):
            kind, usd_asked, vec = by_fill[t]
            vo = cash + sum(units[a] * o[a][t] for a in assets)
            spent = paid = 0.0
            if kind == "dollar":
                for i, a in enumerate(assets):
                    if (t, a) in traded:
                        usd = usd_asked[i]
                        leg_cost = usd * costs.rate(usd) + costs.gas_usd_per_trade
                        spent += usd
                        paid += leg_cost
                        cash -= usd
                        units[a] += (usd - leg_cost) / o[a][t]
                        legs.append({"bar": t, "asset": a, "usd": usd, "cost": leg_cost, "side": "buy"})
            else:
                target = dict(zip(assets, vec, strict=True))
                usd = {a: abs(target[a] * vo - units[a] * o[a][t]) for a in assets}
                for a in assets:
                    if (t, a) in traded:
                        leg_cost = usd[a] * costs.rate(usd[a]) + costs.gas_usd_per_trade
                        spent += usd[a]
                        paid += leg_cost
                        side = "buy" if target[a] * vo > units[a] * o[a][t] else "sell"
                        legs.append({"bar": t, "asset": a, "usd": usd[a], "cost": leg_cost, "side": side})
                after = vo - paid
                units = {a: target[a] * after / o[a][t] for a in assets}
                cash = (1.0 - sum(target.values())) * after
            out["turnover"][t] = spent / vo
            out["cost"][t] = paid / vo
            v_open.append(vo)
        value[t] = cash + sum(units[a] * c[a][t] for a in assets)
        out["ret"][t] = value[t] / value[t - 1] - 1.0
        for a in assets:
            out[f"w_{a}"][t] = units[a] * c[a][t] / value[t]
        out["position"][t] = out["w_BTC"][t] + out["w_ETH"][t]
    return {k: np.asarray(v) for k, v in out.items()}, legs, v_open, np.asarray(value)
