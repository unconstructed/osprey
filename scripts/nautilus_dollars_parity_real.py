"""Real-data check of dollar orders on Nautilus: buy-the-dip-steady's runs on ``lab/runner/nautilus_dollars.py`` against
the reference engine (``lab/runner/dollars.py`` through ``lab/runner/dipsteady.py``) on catalog bars.

Train window only (closes up to 2023-01-01, AGENTS.md "Splits"; nothing from validate or test is read). Kraken and
Binance, BTC + ETH panels (``lab.data.panel.load_panel``), at the config costs and at 2x, wallets of 5,000 and 500 USD
with the app's 10 USD minimum. A sample of the study's runs (``research/buy-the-dip-steady/PLAN.md``'s grid, never its
decisions): at every ceiling 0.10-0.25 and both readings, from every start, the default ladder (0.10, 0.10, 0.10,
1.00) and the deepest (0.10, 0.20, 0.10, 1.00), the dca and lump twins of the default (its ordered total, as the
study takes it) and the hold run, on a few 24-month windows (daily) or one (hourly, a smaller sample). A benchmark
check, not a strategy result: nothing is searched and no number decides anything.

It reads snapshot ``6914f1d7a5c206c8`` only (buy-the-dip-steady's, PLAN.md section 3) and refuses any other.

For every run it compares the orders (closes, kinds, reasons), the ladders' events, the fill bars, every column, each
order's USD (as a share of the wallet), the buys table (its rows, reasons and closes exactly; which parts were sent,
held, kept, capped, blocked or not filled exactly; every amount as a share of the wallet), the crypto share right
after each buy, and F (the run's max drawdown); it runs ``dipsteady.check_run``, ``dollars.check_dollars`` and
``dollars.check_book`` on the Nautilus run. Columns, amounts and shares agree to ``TOL`` plus
``nautilus_dollars.unit_step_bound`` (documented difference (1): units held to 1e-12; TESTING.md #105), F to 1e-6.
Every disagreement is printed; the largest differences and the largest bound added at each wallet are reported.
``--interval 1h`` needs a catalog with hourly bars: the snapshot holds daily bars only, and ``load_panel`` refuses it.

A sample, not the study's run: four windows a source here, while the study's own NautilusTrader rerun (PLAN.md
amendment N1) runs all 6,114 of its pairs and compares each with a fresh reference run.

    uv run python scripts/nautilus_dollars_parity_real.py [--interval 1d] [--sources KRAKEN,BINANCE]
"""

from __future__ import annotations

import argparse
import itertools
import time

import numpy as np
import pandas as pd

from lab.data.catalog import snapshot_id
from lab.data.panel import load_panel
from lab.runner import dipbuy as DB
from lab.runner import dipsteady as DS
from lab.runner import dollars as DL
from lab.runner import holdmix as H
from lab.runner import nautilus_dollars as ND
from lab.runner import portfolio as pf
from lab.runner import protect as P
from lab.runner.reference import Costs
from lab.validation.montecarlo import max_drawdown

LAST_TRAIN_CLOSE = "2023-01-01"
COLS = ["ret", "position", "turnover", "cost", *pf.WEIGHT_COLUMNS]
SETTINGS = {"default": (0.10, 0.10, 0.10, 1.00), "deepest": (0.10, 0.20, 0.10, 1.00)}
DAILY_WINDOWS = (12, 24, 36, 48)  # 2018-2019, 2019-2020, 2020-2021, 2021-2022: both crashes, both sources
F_TOL = 1e-6
SNAPSHOT = "6914f1d7a5c206c8"  # buy-the-dip-steady's (PLAN.md section 3); any other is refused


def windows(source: str, interval: str, panel: pd.DataFrame) -> list[tuple[str, pd.DataFrame]]:
    """Daily: the study's own windows (``protect.rolling_windows``, sliced as the study slices them). Hourly: window 48's
    span (2021-01-02 .. 2023-01-01) on the hourly closes."""
    spans = {k: (a, z) for k, a, z in P.rolling_windows(source)}
    if interval == "1d":
        return [
            (f"w{k}", H.window_slice(panel, *spans[k], missing=H.MISSING_CLOSES[source]))
            for k in DAILY_WINDOWS
        ]
    first, last = spans[48]
    return [("w48", panel.loc[first:last])]


def compare(
    ref: pd.DataFrame, nt: pd.DataFrame, piece: pd.DataFrame, wallet: float
) -> tuple[dict, list[str]]:
    """The largest differences and the disagreements of one run: columns, amounts and shares within ``TOL`` plus the
    unit-step bound row by row (``nautilus_dollars.unit_step_bound``), F within :data:`F_TOL`."""
    problems = []
    if ref.attrs["orders"].tolist() != nt.attrs["orders"].tolist():
        problems.append("the order closes differ")
    elif [str(r) for r in ref.attrs["reasons"]] != [str(r) for r in nt.attrs["reasons"]]:
        problems.append("the reasons differ")
    if list(ref.attrs["order_kinds"]) != list(nt.attrs["order_kinds"]):
        problems.append("the order kinds differ")
    if ref.attrs["kind"] == "dip" and DB.events_hash(ref) != DB.events_hash(nt):
        problems.append("the ladder's events differ")
    if list(ref.attrs["fills"]["bar"]) != list(nt.attrs["fills"]["bar"]):
        problems.append("the fill bars differ")
    allowed = ND.TOL + ND.unit_step_bound(nt, piece, wallet)
    gap = np.abs(nt[COLS].to_numpy() - ref[COLS].to_numpy()).max(axis=1)
    diff = {
        "cols": float(gap.max()),
        "F": abs(max_drawdown(nt["ret"].to_numpy()) - max_drawdown(ref["ret"].to_numpy())),
        "usd": 0.0,
        "after_buy": 0.0,
        "buys": 0.0,
        "bound": float(allowed.max() - ND.TOL),
    }
    over = {"cols": float((gap - allowed).max())}
    if not problems:
        at = ref.attrs["orders"]
        a, b = nt.attrs["order_usd"], ref.attrs["order_usd"]
        if not (np.isnan(a) == np.isnan(b)).all():
            problems.append("the order kinds' USD differ")
        elif len(at):
            g = np.nan_to_num(np.abs(a - b)).max(axis=1) / ref.attrs["book_values"][at]
            diff["usd"], over["usd"] = float(g.max()), float((g - allowed[at]).max())
        x, y = nt.attrs["after_buy"], ref.attrs["after_buy"]
        if x[:, 0].tolist() != y[:, 0].tolist():
            problems.append("the buys' fill rows differ")
        elif len(x):
            g = np.abs(x[:, 1] - y[:, 1])
            diff["after_buy"] = float(g.max())
            over["after_buy"] = float((g - allowed[x[:, 0].astype(np.int64)]).max())
        problems += buys_differ(ref, nt, allowed, diff, over)
    for key, value in over.items():
        if value > 0.0:
            problems.append(
                f"{key} differs by {diff[key]:.3e}, {value:.3e} more than TOL and the unit-step bound"
            )
    if diff["F"] > F_TOL:
        problems.append(f"F differs by {diff['F']:.3e} > {F_TOL}")
    return diff, problems


def buys_differ(
    ref: pd.DataFrame, nt: pd.DataFrame, allowed: np.ndarray, diff: dict, over: dict
) -> list[str]:
    """The buys table as the tests compare it (``assert_run_parity``): the same columns; its rows, closes, ladders,
    lines and reasons exactly; which parts were sent, held, kept, capped, blocked or not filled (each amount above 0)
    exactly; every amount, as a share of the wallet at its close, within ``allowed``."""
    a, b = nt.attrs["buys"], ref.attrs["buys"]
    if list(a.columns) != list(b.columns) or len(a) != len(b):
        return ["the buys tables differ in their columns or rows"]
    exact = [
        c for c in b.columns if not pd.api.types.is_float_dtype(b[c]) or c in ("close", "ladder", "lines")
    ]
    amounts = [c for c in b.columns if c not in exact]
    if a[exact].to_dict("records") != b[exact].to_dict("records"):
        return ["the buys tables differ in their closes, ladders, lines or reasons"]
    if not len(b):
        return []
    if not np.array_equal(a[amounts].to_numpy(float) > 0.0, b[amounts].to_numpy(float) > 0.0):
        return ["the buys tables differ in which parts were sent, held, kept, capped, blocked or not filled"]
    rows = b["close"].to_numpy(dtype=np.int64)
    g = np.abs(a[amounts].to_numpy(float) - b[amounts].to_numpy(float)).max(axis=1)
    g = g / ref.attrs["book_values"][rows]
    diff["buys"], over["buys"] = float(g.max()), float((g - allowed[rows]).max())
    return []


def pair(timing: dict, fn, *args) -> tuple[pd.DataFrame, pd.DataFrame]:
    """``fn(*args)`` on the reference engine and on Nautilus, timed."""
    t0 = time.perf_counter()
    ref = fn(*args)
    t1 = time.perf_counter()
    nt = ND.run(fn, *args)
    timing["reference"].append(t1 - t0)
    timing["Nautilus"].append(time.perf_counter() - t1)
    return ref, nt


def checks(nt: pd.DataFrame, piece: pd.DataFrame, costs: Costs, bound: float) -> list[str]:
    try:
        DS.check_run(nt)
        DL.check_dollars(nt, piece, costs)
        DL.check_book(nt, piece, costs, tol=ND.TOL + bound)
    except Exception as exc:  # a check of the Nautilus run that fails is a disagreement, reported
        return [f"check: {type(exc).__name__}: {exc}"]
    return []


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--interval", default="1d", choices=["1d", "1h"])
    parser.add_argument("--sources", default="KRAKEN,BINANCE")
    args = parser.parse_args()
    hourly = args.interval == "1h"
    cut = pd.Timestamp(LAST_TRAIN_CLOSE, tz="UTC")
    limits = pf.risk_limits("steady")  # the limits as read from config/risk_levels.yaml, never typed
    ceilings = (0.10, 0.25) if hourly else DS.CEILINGS
    wallets = (DS.DEPOSIT,) if hourly else (DS.DEPOSIT, DS.SMALL_DEPOSIT)
    problems: list[str] = []
    largest = {"cols": 0.0, "F": 0.0, "usd": 0.0, "after_buy": 0.0, "buys": 0.0}
    bounds = dict.fromkeys(wallets, 0.0)
    timing = {"reference": [], "Nautilus": []}
    runs = orders = 0
    if snapshot_id() != SNAPSHOT:
        raise SystemExit(f"the catalog is snapshot {snapshot_id()}, not {SNAPSHOT}: refused")
    print(f"snapshot {snapshot_id()}, interval {args.interval}, train closes up to {LAST_TRAIN_CLOSE}")
    for source in args.sources.split(","):
        panel = load_panel(source, args.interval, last_close=LAST_TRAIN_CLOSE)
        if panel.index[-1] > cut:
            raise SystemExit("read past the train window")
        if panel.attrs["snapshot_id"] != SNAPSHOT:
            raise SystemExit(
                f"the {source} panel is snapshot {panel.attrs['snapshot_id']}, not {SNAPSHOT}: refused"
            )
        print(
            f"\n{source} {args.interval}: {len(panel)} closes {panel.index[0]:%Y-%m-%d %H:%M} .. "
            f"{panel.index[-1]:%Y-%m-%d %H:%M}, panel snapshot {panel.attrs['snapshot_id']}"
        )
        signals = {f: DS.dip_signal(panel, f) for f in DS.SPLITS}
        for name, piece in windows(source, args.interval, panel):
            found_before = len(problems)
            for wallet, stress, c, reading in itertools.product(wallets, (1.0, 2.0), ceilings, DS.READINGS):
                costs = Costs.from_yaml(capital_usd=wallet)
                costs = costs if stress == 1.0 else costs.stressed(stress)  # as the study builds them
                for start in DS.starts(c)[-1:] if hourly else DS.starts(c):
                    sig = DS.window_signal(signals[start[1]], piece.index)
                    common = (start, c, reading, piece, costs)
                    done = [
                        (k, *pair(timing, DS.run_dip, v, *common, sig, limits)) for k, v in SETTINGS.items()
                    ]
                    done.append(("hold", *pair(timing, DS.run_hold, *common, limits)))
                    total = DS.run_measures(done[0][1], costs, sig)["ordered_usd"]  # the default ladder's
                    done += [
                        (k, *pair(timing, DS.run_twin, k, total, *common, limits)) for k in ("dca", "lump")
                    ]
                    for kind, ref, nt in done:
                        runs += 1
                        orders += len(nt.attrs["orders"])
                        diff, found = compare(ref, nt, piece, wallet)
                        found += checks(nt, piece, costs, diff["bound"])
                        for key in largest:
                            largest[key] = max(largest[key], diff[key])
                        bounds[wallet] = max(bounds[wallet], diff["bound"])
                        tag = f"{source} {name} {wallet:.0f} USD {stress:.0f}x c={c} {reading} start={start} {kind}"
                        problems += [f"{tag}: {p}" for p in found]
            print(f"  {name}: {len(piece)} closes, {len(problems) - found_before} disagreement(s)")
    print(f"\n{runs} runs ({orders} orders) on each engine")
    print(
        f"largest differences: columns {largest['cols']:.2e}, order USD {largest['usd']:.2e} of the wallet, "
        f"share after a buy {largest['after_buy']:.2e}, buys table {largest['buys']:.2e} of the wallet, "
        f"F {largest['F']:.2e}"
    )
    print(
        "largest unit-step bound added to TOL: "
        + ", ".join(f"{bound:.2e} at {wallet:,.0f} USD" for wallet, bound in bounds.items())
    )
    for engine, seconds in timing.items():
        mean = float(np.mean(seconds))
        print(
            f"{engine:10} {mean:.4f} s per run ({args.interval}), about {3600 / mean:,.0f} runs per hour per core"
        )
    if problems:
        print(f"\nDISAGREEMENTS ({len(problems)}):")
        for p in problems[:50]:
            print(" ", p)
        raise SystemExit(1)
    print("\nno disagreement")


if __name__ == "__main__":
    main()
