"""Real-data check of dollar orders on Nautilus: buy-the-dip-steady's runs on ``lab/runner/nautilus_dollars.py`` against
the reference engine (``lab/runner/dollars.py`` through ``lab/runner/dipsteady.py``) on catalog bars.

Train window only (closes up to 2023-01-01, AGENTS.md "Splits"; nothing from validate or test is read). Kraken and
Binance, BTC + ETH panels (``lab.data.panel.load_panel``), at the config costs and at 2x, wallets of 5,000 and 500 USD
with the app's 10 USD minimum. A sample of the study's runs (``research/buy-the-dip-steady/PLAN.md``'s grid, never its
decisions): at every ceiling 0.10-0.25 and both readings, from every start, the default ladder (0.10, 0.10, 0.10,
1.00) and the deepest (0.10, 0.20, 0.10, 1.00), the dca and lump twins of the default (its ordered total, as the
study takes it) and the hold run, on a few 24-month windows (daily) or one (hourly, a smaller sample). A benchmark
check, not a strategy result: nothing is searched and no number decides anything.

For every run it compares the orders (closes, kinds, reasons), the ladders' events, every column, each order's USD
(as a share of the wallet), the buys table, the crypto share right after each buy, and F (the run's max drawdown);
it runs ``dipsteady.check_run``, ``dollars.check_dollars`` and ``dollars.check_book`` (at ``TOL``) on the Nautilus
run. Every disagreement is printed; the largest differences are reported. ``--interval 1h`` needs a catalog with
hourly bars: snapshot ``6914f1d7a5c206c8`` holds daily bars only, and ``load_panel`` refuses it.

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


def compare(ref: pd.DataFrame, nt: pd.DataFrame) -> tuple[dict, list[str]]:
    """The largest differences and the disagreements of one run."""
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
    diff = {
        "cols": float(np.abs(nt[COLS].to_numpy() - ref[COLS].to_numpy()).max()),
        "F": abs(max_drawdown(nt["ret"].to_numpy()) - max_drawdown(ref["ret"].to_numpy())),
        "usd": 0.0,
        "after_buy": 0.0,
    }
    if not problems:
        v = ref.attrs["book_values"][ref.attrs["orders"]]
        a, b = nt.attrs["order_usd"], ref.attrs["order_usd"]
        if len(v):
            diff["usd"] = float(np.nanmax(np.abs(a - b) / v[:, None], initial=0.0))
        x, y = nt.attrs["after_buy"], ref.attrs["after_buy"]
        if x[:, 0].tolist() != y[:, 0].tolist():
            problems.append("the buys' fill rows differ")
        elif len(x):
            diff["after_buy"] = float(np.abs(x[:, 1] - y[:, 1]).max())
    for key, tol in (("cols", ND.TOL), ("usd", ND.TOL), ("after_buy", ND.TOL), ("F", F_TOL)):
        if diff[key] > tol:
            problems.append(f"{key} differs by {diff[key]:.3e} > {tol}")
    return diff, problems


def pair(timing: dict, fn, *args) -> tuple[pd.DataFrame, pd.DataFrame]:
    """``fn(*args)`` on the reference engine and on Nautilus, timed."""
    t0 = time.perf_counter()
    ref = fn(*args)
    t1 = time.perf_counter()
    nt = ND.run(fn, *args)
    timing["reference"].append(t1 - t0)
    timing["Nautilus"].append(time.perf_counter() - t1)
    return ref, nt


def checks(nt: pd.DataFrame, piece: pd.DataFrame, costs: Costs) -> list[str]:
    try:
        DS.check_run(nt)
        DL.check_dollars(nt, piece, costs)
        DL.check_book(nt, piece, costs, tol=ND.TOL)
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
    largest = {"cols": 0.0, "F": 0.0, "usd": 0.0, "after_buy": 0.0}
    timing = {"reference": [], "Nautilus": []}
    runs = orders = 0
    print(f"snapshot {snapshot_id()}, interval {args.interval}, train closes up to {LAST_TRAIN_CLOSE}")
    for source in args.sources.split(","):
        panel = load_panel(source, args.interval, last_close=LAST_TRAIN_CLOSE)
        if panel.index[-1] > cut:
            raise SystemExit("read past the train window")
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
                        diff, found = compare(ref, nt)
                        found += checks(nt, piece, costs)
                        for key in largest:
                            largest[key] = max(largest[key], diff[key])
                        tag = f"{source} {name} {wallet:.0f} USD {stress:.0f}x c={c} {reading} start={start} {kind}"
                        problems += [f"{tag}: {p}" for p in found]
            print(f"  {name}: {len(piece)} closes, {len(problems) - found_before} disagreement(s)")
    print(f"\n{runs} runs ({orders} orders) on each engine")
    print(
        f"largest differences: columns {largest['cols']:.2e}, order USD {largest['usd']:.2e} of the wallet, "
        f"share after a buy {largest['after_buy']:.2e}, F {largest['F']:.2e}"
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
