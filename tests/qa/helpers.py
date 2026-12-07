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

__all__ = ["HEADROOM", "WALLETS", "costs_at", "limit_params", "steady_limits", *sorted(_REEXPORTS)]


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
