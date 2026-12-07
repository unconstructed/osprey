"""The qa-tester's market library: named, seeded synthetic markets (`.claude/agents/qa-tester.md`).

Each scenario builds one bars frame per asset (BTC and ETH) on one shared index:

- ``panel(name, seed=0, n=None)``: a two-asset panel for :mod:`lab.runner.portfolio` (``portfolio.make_panel``:
  passes ``validate_panel``; index UTC, microseconds, named ``ts``, bar close times).
- ``bars(name, seed=0, n=None)``: BTC's single-asset bars for :mod:`lab.runner.reference` (passes
  ``interface.validate_bars``; the same index, microsecond unit, empty ``attrs`` as ``synthetic_market``'s).
- ``frames(name, seed=0, n=None)``: both frames as ``{"BTC": ..., "ETH": ...}``.

Every call builds afresh (no shared objects to mutate) and is deterministic per ``(name, seed, n)``; different
seeds give different prices. ``n`` is the number of rows (each scenario has a default and a minimum, and
``two_bar`` is always 2 rows). Prices follow a seeded log-trend through fixed knots plus noise pinned to zero at
the knots (a Brownian bridge), so the named shape (a fall of 80%, a flash crash, a recovery) holds exactly for
every seed. Bars: open = previous close x a tiny gap (unless the scenario says otherwise), high / low a wick
outside the body, volume > 0. Synthetic only: never a study result (AGENTS.md hard rule 3).

Scenarios (daily unless named; ``DAILY_SCENARIOS`` is every name but ``hourly_long``):

======================  =========================================================================================
calm                    drift +0.04%/day (BTC), +0.05% (ETH), daily vol 1.2% / 1.6%, correlated 0.8
crash80                 2018-style: up 90% to row 60 (2017-12-17), then -83% (BTC) / -90% (ETH) over 365 days
flash_crash             March-2020 style: BTC -42%, ETH -48% in one bar on 2020-03-12 (row n // 2), back to the
                        pre-crash close exactly 20 bars later
flat200                 moving, then open = high = low = close for 200 rows (both coins), then moving again
discrete                2-decimal prices (multiples of 0.01) from a fixed ladder of levels: exact repeats of
                        earlier prices, opens equal to the previous close, flat bars
gaps                    opens up to +-30% from the previous close (row 10: BTC +30%, ETH -30%; row 20 the reverse)
missing_close           daily from 2017-12-01 with the 2018-01-13 close missing (one 2-day return), as Kraken
diverge                 BTC x2.5 and ETH x0.3 over the panel
scaled_up / scaled_down calm (same seed) with every price x1000 / /1000 (volume unchanged)
whipsaw                 +-12% oscillation around a level (sine, period 8-20 bars, ETH its own period)
two_bar                 the shortest valid panel: 2 rows
ruin                    BTC from 30,000 to 120 (-99.6%), ETH from 2,000 to 6 (-99.7%): gas outgrows a small wallet
hourly_long             six years of hourly bars (2017-01-01 01:00 .. 2023-01-01 00:00, 52,584 rows)
======================  =========================================================================================
"""

from __future__ import annotations

import zlib
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd
from hypothesis import strategies as st

from lab.runner import portfolio as pf

__all__ = [
    "DAILY_SCENARIOS",
    "SCENARIOS",
    "Scenario",
    "bars",
    "frames",
    "panel",
    "scenario_cases",
    "scenario_names",
]

ASSETS = pf.ASSETS  # ("BTC", "ETH")
Frames = dict[str, pd.DataFrame]
Knots = dict[str, list[tuple[int, float]]]

_BASE = {"BTC": 10_000.0, "ETH": 300.0}
_VOLUME = {"BTC": 1_000.0, "ETH": 20_000.0}
_LN = np.log


def _index(start: str, n: int, freq: str = "D") -> pd.DatetimeIndex:
    return pd.date_range(start, periods=n, freq=freq, tz="UTC", name="ts").as_unit("us")


def _bridge(
    rng: np.random.Generator, n: int, rows: dict[str, list[int]], vols: dict[str, float], corr: float
):
    """Correlated random walks per asset, pinned to exactly 0 at each asset's knot rows."""
    z = rng.standard_normal((n, len(ASSETS)))
    eps = {"BTC": z[:, 0], "ETH": corr * z[:, 0] + np.sqrt(1.0 - corr * corr) * z[:, 1]}
    out = {}
    for asset in ASSETS:
        steps = eps[asset] * vols[asset]
        steps[0] = 0.0
        walk = np.cumsum(steps)
        knot_rows = np.asarray(rows[asset])
        walk = walk - np.interp(np.arange(n), knot_rows, walk[knot_rows])
        walk[knot_rows] = 0.0
        out[asset] = walk
    return out


def _closes(
    rng, n, knots: Knots, vols: dict[str, float], corr: float = 0.8, base=None
) -> dict[str, np.ndarray]:
    """Closes: base x exp(trend through the knots + bridged noise). The knots are exact (noise 0 there)."""
    base = base or _BASE
    rows = {a: [r for r, _ in knots[a]] for a in ASSETS}
    noise = _bridge(rng, n, rows, vols, corr)
    out = {}
    for asset in ASSETS:
        r = np.asarray(rows[asset], dtype=float)
        v = np.asarray([lv for _, lv in knots[asset]], dtype=float)
        out[asset] = base[asset] * np.exp(np.interp(np.arange(n), r, v) + noise[asset])
    return out


def _bars(rng, index, close, open_=None, wick=0.006, volume=1_000.0, gap=0.0005) -> pd.DataFrame:
    n = len(close)
    if open_ is None:
        prev = np.concatenate([[close[0]], close[:-1]])
        open_ = prev * np.exp(rng.normal(0.0, gap, n))
    top, bottom = np.maximum(open_, close), np.minimum(open_, close)
    high = top * np.exp(np.abs(rng.normal(0.0, wick, n)))
    low = bottom * np.exp(-np.abs(rng.normal(0.0, wick, n)))
    vol = volume * np.exp(rng.normal(0.0, 0.3, n))
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": vol},
        index=index.copy(),
    )


def _frames(rng, index, closes, opens=None, wick=0.006) -> Frames:
    opens = opens or {}
    return {a: _bars(rng, index, closes[a], opens.get(a), wick, _VOLUME[a]) for a in ASSETS}


# ------------------------------------------------------------------------------------------- builders


def _calm(rng, n) -> Frames:
    knots = {"BTC": [(0, 0.0), (n - 1, 0.0004 * (n - 1))], "ETH": [(0, 0.0), (n - 1, 0.0005 * (n - 1))]}
    closes = _closes(rng, n, knots, {"BTC": 0.012, "ETH": 0.016})
    return _frames(rng, _index("2019-01-01", n), closes)


def _crash80(rng, n) -> Frames:
    peak, trough = 60, 425
    knots = {
        "BTC": [(0, 0.0), (peak, _LN(1.9)), (trough, _LN(1.9 * 0.17)), (n - 1, _LN(1.9 * 0.17 * 1.2))],
        "ETH": [(0, 0.0), (peak, _LN(2.5)), (trough, _LN(2.5 * 0.10)), (n - 1, _LN(2.5 * 0.10 * 1.2))],
    }
    closes = _closes(rng, n, knots, {"BTC": 0.03, "ETH": 0.04})
    return _frames(rng, _index("2017-10-18", n), closes, wick=0.015)


def _flash_crash(rng, n) -> Frames:
    c = n // 2
    a = 0.05
    knots = {
        asset: [(0, 0.0), (c - 1, a), (c, a + _LN(drop)), (c + 20, a), (n - 1, a + 0.03)]
        for asset, drop in (("BTC", 0.58), ("ETH", 0.52))
    }
    closes = _closes(rng, n, knots, {"BTC": 0.015, "ETH": 0.02})
    start = (pd.Timestamp("2020-03-12") - pd.Timedelta(days=c)).strftime("%Y-%m-%d")
    out = _frames(rng, _index(start, n), closes, wick=0.01)
    for asset in ASSETS:  # the crash happens inside the bar: it opens at the previous close
        df = out[asset]
        o = df["open"].to_numpy(copy=True)
        o[c] = closes[asset][c - 1]
        df["open"] = o
        df["high"] = np.maximum(df["high"].to_numpy(), o)
    return out


def _flat200(rng, n) -> Frames:
    f0 = 100 if n >= 400 else (n - 200) // 2
    f1 = f0 + 200  # rows f0 .. f1 - 1 are flat
    knots = {a: [(0, 0.0), (n - 1, 0.0)] for a in ASSETS}
    closes = _closes(rng, n, knots, {"BTC": 0.02, "ETH": 0.025})
    for asset in ASSETS:
        c = closes[asset]
        level = c[f0 - 1]
        if f1 < n:  # continue after the block from the flat level
            c[f1:] = level * (c[f1:] / c[f1 - 1])
        c[f0:f1] = level
    out = _frames(rng, _index("2019-01-01", n), closes)
    for asset in ASSETS:
        df = out[asset]
        for col in ("open", "high", "low"):
            v = df[col].to_numpy(copy=True)
            v[f0:f1] = closes[asset][f0 - 1]
            df[col] = v
    return out


def _discrete(rng, n) -> Frames:
    """A walk over a fixed ladder of 2-decimal price levels: every price is an integer number of cents / 100, so
    a level reached again is the same float (exact repeats, as real quotes have; TESTING.md #83)."""
    index = _index("2019-01-01", n)
    out = {}
    for asset, base_cents in (("BTC", 729_940), ("ETH", 200_000)):
        k = 61
        offsets = np.sort(np.concatenate([[0.0], rng.uniform(-0.15, 0.15, k - 1)]))
        cents = np.unique(np.round(base_cents * (1.0 + offsets)).astype(np.int64))
        k = len(cents)
        mid = int(np.searchsorted(cents, base_cents))
        steps = rng.choice([-3, -2, -1, 0, 0, 1, 2, 3], size=n)
        steps[0] = 0
        j = np.empty(n, dtype=np.int64)
        j[0] = min(mid, k - 1)
        for t in range(1, n):
            j[t] = min(max(j[t - 1] + steps[t], 0), k - 1)
        jo = np.concatenate([[j[0]], j[:-1]])  # open = previous close ...
        nudge = rng.choice([-1, 0, 0, 0, 0, 0, 0, 0, 1], size=n)  # ... or one level away
        jo = np.clip(jo + nudge, 0, k - 1)
        jh = np.clip(np.maximum(jo, j) + rng.integers(0, 3, n), 0, k - 1)
        jl = np.clip(np.minimum(jo, j) - rng.integers(0, 3, n), 0, k - 1)
        out[asset] = pd.DataFrame(
            {
                "open": cents[jo] / 100.0,
                "high": cents[jh] / 100.0,
                "low": cents[jl] / 100.0,
                "close": cents[j] / 100.0,
                "volume": np.round(_VOLUME[asset] * np.exp(rng.normal(0.0, 0.3, n)), 4),
            },
            index=index.copy(),
        )
    return out


def _gaps(rng, n) -> Frames:
    knots = {a: [(0, 0.0), (n - 1, 0.0)] for a in ASSETS}
    closes = _closes(rng, n, knots, {"BTC": 0.025, "ETH": 0.03})
    opens = {}
    for asset, forced in (("BTC", (1.3, 0.7)), ("ETH", (0.7, 1.3))):
        c = closes[asset]
        factor = np.where(rng.random(n) < 0.3, rng.uniform(0.7, 1.3, n), np.exp(rng.normal(0.0, 0.001, n)))
        factor[10], factor[20] = forced
        factor[0] = 1.0
        opens[asset] = np.concatenate([[c[0]], c[:-1]]) * factor
    return _frames(rng, _index("2019-01-01", n), closes, opens)


def _missing_close(rng, n) -> Frames:
    full = n + 1
    knots = {"BTC": [(0, 0.0), (full - 1, 0.0004 * full)], "ETH": [(0, 0.0), (full - 1, 0.0005 * full)]}
    closes = _closes(rng, full, knots, {"BTC": 0.02, "ETH": 0.025})
    frames_ = _frames(rng, _index("2017-12-01", full), closes)
    gone = pd.Timestamp("2018-01-13", tz="UTC")
    return {a: df.drop(index=gone) for a, df in frames_.items()}


def _diverge(rng, n) -> Frames:
    knots = {"BTC": [(0, 0.0), (n - 1, _LN(2.5))], "ETH": [(0, 0.0), (n - 1, _LN(0.3))]}
    closes = _closes(rng, n, knots, {"BTC": 0.015, "ETH": 0.02}, corr=0.3)
    return _frames(rng, _index("2019-01-01", n), closes)


def _scaled(factor: float) -> Callable[[np.random.Generator, int], Frames]:
    def build(rng, n) -> Frames:
        out = _calm(rng, n)
        for df in out.values():
            for col in ("open", "high", "low", "close"):
                df[col] = df[col] * factor
        return out

    return build


def _whipsaw(rng, n) -> Frames:
    t = np.arange(n)
    closes = {}
    for asset in ASSETS:
        period = int(rng.integers(8, 21))
        phase = rng.uniform(0.0, 2.0 * np.pi)
        wave = 1.0 + 0.12 * np.sin(2.0 * np.pi * t / period + phase)
        closes[asset] = _BASE[asset] * wave * np.exp(np.clip(rng.normal(0.0, 0.002, n), -0.006, 0.006))
    return _frames(rng, _index("2019-01-01", n), closes)


def _two_bar(rng, n) -> Frames:
    knots = {a: [(0, 0.0), (1, 0.0)] for a in ASSETS}
    closes = _closes(rng, 2, knots, {"BTC": 0.02, "ETH": 0.02})
    closes = {a: closes[a] * np.exp(rng.normal(0.0, 0.02, 2)) for a in ASSETS}
    return _frames(rng, _index("2019-01-01", 2), closes)


def _ruin(rng, n) -> Frames:
    knots = {"BTC": [(0, 0.0), (n - 1, _LN(0.004))], "ETH": [(0, 0.0), (n - 1, _LN(0.003))]}
    closes = _closes(rng, n, knots, {"BTC": 0.03, "ETH": 0.04}, base={"BTC": 30_000.0, "ETH": 2_000.0})
    return _frames(rng, _index("2019-01-01", n), closes, wick=0.01)


def _hourly_long(rng, n) -> Frames:
    knots = {"BTC": [(0, 0.0), (n - 1, _LN(3.0))], "ETH": [(0, 0.0), (n - 1, _LN(4.0))]}
    closes = _closes(rng, n, knots, {"BTC": 0.006, "ETH": 0.008})
    return _frames(rng, _index("2017-01-01 01:00", n, "h"), closes, wick=0.002)


# ------------------------------------------------------------------------------------------- the library


@dataclass(frozen=True)
class Scenario:
    """A named market. Call it as ``scenario(seed=0, n=None)`` for ``{"BTC": bars, "ETH": bars}``."""

    name: str
    build: Callable[[np.random.Generator, int], Frames]
    default_n: int
    min_n: int
    max_n: int | None = None
    freq: str = "D"
    rng_name: str | None = None  # scaled_up / scaled_down draw calm's numbers

    def n_rows(self, n: int | None) -> int:
        rows = self.default_n if n is None else n
        if isinstance(rows, bool) or not isinstance(rows, int | np.integer):
            raise ValueError(f"scenario {self.name}: n must be an int, got {n!r}")
        if rows < self.min_n or (self.max_n is not None and rows > self.max_n):
            raise ValueError(
                f"scenario {self.name}: n must be in [{self.min_n}, {self.max_n or 'inf'}], got {rows}"
            )
        return int(rows)

    def __call__(self, seed: int = 0, n: int | None = None) -> Frames:
        if isinstance(seed, bool) or not isinstance(seed, int | np.integer) or seed < 0:
            raise ValueError(f"seed must be an int >= 0, got {seed!r}")
        rows = self.n_rows(n)
        code = zlib.crc32((self.rng_name or self.name).encode())
        out = self.build(np.random.default_rng([int(seed), code]), rows)
        for df in out.values():
            df.attrs = {}
        return out


SCENARIOS: dict[str, Scenario] = {
    s.name: s
    for s in (
        Scenario("calm", _calm, 400, 2),
        Scenario("crash80", _crash80, 500, 430),
        Scenario("flash_crash", _flash_crash, 200, 64),
        Scenario("flat200", _flat200, 400, 202),
        Scenario("discrete", _discrete, 400, 2),
        Scenario("gaps", _gaps, 300, 22),
        Scenario("missing_close", _missing_close, 400, 45),
        Scenario("diverge", _diverge, 400, 2),
        Scenario("scaled_up", _scaled(1000.0), 400, 2, rng_name="calm"),
        Scenario("scaled_down", _scaled(1.0 / 1000.0), 400, 2, rng_name="calm"),
        Scenario("whipsaw", _whipsaw, 400, 40),
        Scenario("two_bar", _two_bar, 2, 2, 2),
        Scenario("ruin", _ruin, 300, 10),
        Scenario("hourly_long", _hourly_long, 52_584, 2, freq="h"),
    )
}
DAILY_SCENARIOS: tuple[str, ...] = tuple(name for name, s in SCENARIOS.items() if s.freq == "D")


def _get(name: str) -> Scenario:
    try:
        return SCENARIOS[name]
    except KeyError:
        raise ValueError(f"unknown scenario {name!r}; known: {sorted(SCENARIOS)}") from None


def frames(name: str, seed: int = 0, n: int | None = None) -> Frames:
    """``{"BTC": bars, "ETH": bars}`` of scenario ``name`` (one shared index, microsecond unit)."""
    return _get(name)(seed, n)


def panel(name: str, seed: int = 0, n: int | None = None) -> pd.DataFrame:
    """The two-asset panel for ``lab.runner.portfolio`` (``snapshot_id`` = ``qa-<name>-s<seed>``)."""
    return pf.make_panel(frames(name, seed, n), snapshot_id=f"qa-{name}-s{seed}", bar_type=f"qa-{name}")


def bars(name: str, seed: int = 0, n: int | None = None) -> pd.DataFrame:
    """BTC's single-asset bars for ``lab.runner.reference`` (and ``nautilus``)."""
    return frames(name, seed, n)["BTC"]


def scenario_names(include_hourly: bool = False) -> st.SearchStrategy[str]:
    """Hypothesis strategy over the scenario names (daily ones unless ``include_hourly``)."""
    return st.sampled_from(tuple(SCENARIOS) if include_hourly else DAILY_SCENARIOS)


def scenario_cases(
    max_seed: int = 10_000, include_hourly: bool = False
) -> st.SearchStrategy[tuple[str, int]]:
    """Hypothesis strategy over ``(name, seed)`` pairs, seeds in [0, max_seed]."""
    return st.tuples(scenario_names(include_hourly), st.integers(0, max_seed))
