"""Real-data check of the keep order on NautilusTrader: ``lab/runner/nautilus_keep.py`` against the reference keep
engine (``lab/runner/keep.py``) on catalog bars (research/hold-mix-fees/PLAN.md section 15.1).

Train window only (closes up to 2023-01-01, AGENTS.md "Splits"; nothing from validate or test is read). Kraken and
Binance daily BTC + ETH panels (``lab.data.panel.load_panel``; the snapshot holds no hourly bars), the config costs at
1x and 2x, the settings the app offers (PLAN.md 12.1: bands 0.30 and 0.50, caps 1, 2, 4, 8 and none, the 27 mixes,
wallets of 500, 5,000, 15,000 and 50,000 USD) on a sample of the study's 12-month windows (``holdmix.rolling_windows``,
sliced as the study slices them). Snapshot ``6914f1d7a5c206c8`` only (the study's, PLAN.md section 3); any other is
refused.

**The decisions are a stand-in, not the study's rule.** ``holdmin`` (``quant-researcher``) is not built yet, so each
run decides with :func:`stand_in`: the hold-mix tool with the 10 USD minimum as PLAN.md 4.2 words it, without the
yearly reset and the descriptions (the first buy sends each coin whose swap is at least 10 USD; a breach sends the
full vector whole; a band break needs the out-of-band coin's own swap at 10 USD or more and waits W days; a smaller
swap's coin is kept unless the kept order fails ``check_targets``, then it is sent too). It exercises the engines' keep
orders on real prices; it decides nothing, and no number here is a study result. Both engines run one copy of it each
(option B: one piece of code, the engine's own ``w`` and ``value``).

For every pair it compares the orders and their kept coins exactly; the fill bars and coins exactly; every column, the
order and fill targets, what the step saw (``seen_value``, ``seen_weights``), every leg's USD and cost (as a share of
the wallet) and every kept coin's re-cut against the reference's pro-rata share within ``TOL`` plus
``unit_step_bound`` (documented difference (3)); F (the run's max drawdown) within 1e-6; and it runs ``keep.check_keep``
and ``keep.check_book`` on the Nautilus run. A pair whose decisions differ is a disagreement: the script prints its
first differing close with each engine's nominal swaps there, for triage (PLAN.md 12.2 (a)-(c) is the rerun's).

    uv run python scripts/nautilus_keep_parity_real.py [--sources KRAKEN,BINANCE] [--workers 4]
"""

from __future__ import annotations

import argparse
import itertools
import multiprocessing
import time
from collections import Counter

import numpy as np
import pandas as pd

from lab.data.catalog import snapshot_id
from lab.data.panel import load_panel
from lab.runner import dipsteady as DS
from lab.runner import holdmix as H
from lab.runner import keep as K
from lab.runner import nautilus_keep as NK
from lab.runner import portfolio as pf
from lab.runner.reference import Costs
from lab.validation.montecarlo import max_drawdown

LAST_TRAIN_CLOSE = "2023-01-01"
SNAPSHOT = "6914f1d7a5c206c8"  # hold-mix-fees' (PLAN.md section 3); any other is refused
WINDOWS = {
    "KRAKEN": (0, 12),
    "BINANCE": (38, 59),
}  # 2017, 2018; 2020-21, 2022: booms, crashes and both sources
BANDS = (0.30, 0.50)
CAPS = (1, 2, 4, 8, None)
WALLETS = (500.0, 5000.0, 15000.0, 50000.0)
STRESS = (1.0, 2.0)
HEADROOM = H.HEADROOM
COLS = ["ret", "position", "turnover", "cost", *pf.WEIGHT_COLUMNS]
F_TOL = 1e-6
KEYS = ("cols", "targets", "seen", "legs", "recuts", "F", "bound")


def stand_in(targets, band, wait, limits, times, minimum=DS.MIN_SWAP_USD):
    """The stand-in decide (module docstring): one object per run, its clock from its own decisions only."""
    coins = [(a, x, band * x) for a, x in enumerate(targets) if x > 0.0]
    breached = pf._breach_test(limits["min_cash"], limits["max_coin"])
    clock = {"wait": None}
    wait_us = wait * H.DAY_US

    def decide(t, w, value):
        u = [abs(targets[a] - w[a]) * value for a in range(2)]
        if t > 0 and breached(w):
            clock["wait"] = times[t]
            return targets
        if t > 0:
            if not any(abs(w[a] - x) > lim and u[a] >= minimum for a, x, lim in coins):
                return None
            if clock["wait"] is not None and times[t] - clock["wait"] < wait_us:
                return None
        kept = tuple(targets[a] > 0.0 and 0.0 < u[a] < minimum for a in range(2))
        nominal = tuple(w[a] if kept[a] else targets[a] for a in range(2))
        if t == 0 and not any(targets[a] > 0.0 and not kept[a] for a in range(2)):
            return None
        if t > 0 and any(kept):
            try:
                pf.check_targets(
                    *nominal, min_cash=limits["min_cash"], max_coin=limits["max_coin"], headroom=HEADROOM
                )
            except ValueError:  # keeping would break a Steady limit: every kept coin is sent too (forced)
                kept, nominal = (False, False), targets
        if t > 0:
            clock["wait"] = times[t]
        return K.Keep(nominal, kept)

    return decide


def kept_recuts(res: pd.DataFrame) -> dict:
    rc = res.attrs["recuts"]
    sign = np.where(rc["side"] == "sell", 1.0, -1.0)
    rows = zip(rc["bar"].tolist(), rc["asset"].tolist(), (rc["usd"] * sign).tolist(), rc["kept"], strict=True)
    return {(b, a): u for b, a, u, k in rows if k}


def first_split(ref: pd.DataFrame, nt: pd.DataFrame, targets) -> str:
    """The first close where the two engines decided differently, with each engine's nominal swaps there."""
    a = dict(zip(ref.attrs["orders"].tolist(), ref.attrs["order_keep"].tolist(), strict=True))
    b = dict(zip(nt.attrs["orders"].tolist(), nt.attrs["order_keep"].tolist(), strict=True))
    t = min(c for c in set(a) | set(b) if a.get(c) != b.get(c))
    u = [
        [abs(targets[x] - r.attrs["seen_weights"][t, x]) * r.attrs["seen_value"][t] for x in range(2)]
        for r in (ref, nt)
    ]
    return f"decisions differ first at close {t}: reference {a.get(t)} swaps {u[0]}, Nautilus {b.get(t)} swaps {u[1]}"


def compare(
    ref: pd.DataFrame, nt: pd.DataFrame, piece: pd.DataFrame, costs: Costs, targets
) -> tuple[dict, list]:
    wallet = costs.capital_usd
    if ref.attrs["orders"].tolist() != nt.attrs["orders"].tolist() or (
        ref.attrs["order_keep"].tolist() != nt.attrs["order_keep"].tolist()
    ):
        return dict.fromkeys(KEYS, 0.0), [first_split(ref, nt, targets)]
    problems = []
    a, b = nt.attrs["fills"], ref.attrs["fills"]
    if a[["bar", "asset"]].to_numpy().tolist() != b[["bar", "asset"]].to_numpy().tolist():
        problems.append("the fill bars or coins differ")
    slack = NK.unit_step_bound(nt, piece, wallet)
    allowed = NK.TOL + slack
    v = wallet * np.cumprod(np.concatenate(([1.0], 1.0 + ref["ret"].to_numpy()[1:])))
    at = ref.attrs["orders"]
    order_gap = np.abs(nt.attrs["order_targets"] - ref.attrs["order_targets"]).max(axis=1, initial=0.0)
    fill_gap = np.abs(nt.attrs["fill_targets"] - ref.attrs["fill_targets"]).max(axis=1, initial=0.0)
    raw = {
        "cols": np.abs(nt[COLS].to_numpy() - ref[COLS].to_numpy()).max(axis=1),
        "seen": np.maximum(
            np.abs(nt.attrs["seen_value"] / ref.attrs["seen_value"] - 1.0),
            np.abs(nt.attrs["seen_weights"] - ref.attrs["seen_weights"]).max(axis=1),
        ),
        "targets": np.concatenate([order_gap, fill_gap]),
    }
    room = {"cols": allowed, "seen": allowed, "targets": np.concatenate([allowed[at], allowed[at + 1]])}
    rows = b["bar"].to_numpy(dtype=np.int64)
    if not problems and len(rows):
        raw["legs"] = (
            np.abs(a[["usd", "cost"]].to_numpy() - b[["usd", "cost"]].to_numpy()).max(axis=1) / v[rows - 1]
        )
        room["legs"] = allowed[rows]
    mine, theirs = kept_recuts(nt), kept_recuts(ref)
    keys = sorted(set(mine) | set(theirs))
    if keys:
        raw["recuts"] = np.asarray([abs(mine.get(k, 0.0) - theirs.get(k, 0.0)) / v[k[0] - 1] for k in keys])
        room["recuts"] = np.asarray([allowed[k[0]] for k in keys])
    diff = dict.fromkeys(KEYS, 0.0)
    gaps = {}
    for key, g in raw.items():
        diff[key] = float(g.max(initial=0.0))
        gaps[key] = g - room[key]
    diff["F"] = abs(max_drawdown(nt["ret"].to_numpy()) - max_drawdown(ref["ret"].to_numpy()))
    diff["bound"] = float(slack.max())
    for key, g in gaps.items():
        if (g > 0.0).any():
            problems.append(f"{key} beyond TOL and the unit-step bound by {float(g.max()):.3e}")
    if diff["F"] > F_TOL:
        problems.append(f"F differs by {diff['F']:.3e} > {F_TOL}")
    try:
        K.check_keep(nt)
        K.check_book(nt, piece, costs, tol=NK.TOL + diff["bound"])
    except Exception as exc:  # a check of the Nautilus run that fails is a disagreement, reported
        problems.append(f"check: {type(exc).__name__}: {exc}")
    return diff, problems


_PANELS: dict[str, pd.DataFrame] = {}


def _panel(source: str) -> pd.DataFrame:
    if source not in _PANELS:
        panel = load_panel(source, "1d", last_close=LAST_TRAIN_CLOSE)
        if panel.index[-1] > pd.Timestamp(LAST_TRAIN_CLOSE, tz="UTC"):
            raise SystemExit("read past the train window")
        if panel.attrs["snapshot_id"] != SNAPSHOT:
            raise SystemExit(
                f"the {source} panel is snapshot {panel.attrs['snapshot_id']}, not {SNAPSHOT}: refused"
            )
        _PANELS[source] = panel
    return _PANELS[source]


def task(job: tuple) -> dict:
    """Every mix, wallet and cost level of one (source, window, band, cap): pairs, counts, largest gaps, problems."""
    source, k, band, cap = job
    spans = {w: (first, last) for w, first, last in H.rolling_windows(source)}
    piece = H.window_slice(_panel(source), *spans[k], missing=H.MISSING_CLOSES[source])
    limits = pf.risk_limits("steady")  # the limits as read from config/risk_levels.yaml, never typed
    times = piece.index.asi8.tolist()
    out = {"pairs": 0, "orders": 0, "counts": Counter(), "largest": dict.fromkeys(KEYS, 0.0), "problems": []}
    out["seconds"] = {"reference": 0.0, "Nautilus": 0.0}
    out["closes"] = len(piece)
    for (s, f), wallet, stress in itertools.product(H.MIXES, WALLETS, STRESS):
        targets = H.mix_targets(s, f)
        costs = Costs.from_yaml(capital_usd=wallet)
        costs = costs if stress == 1.0 else costs.stressed(stress)  # as the study builds them
        args = (targets, band, H.wait_days(cap), limits, times)
        t0 = time.perf_counter()
        ref = K.simulate(piece, costs, stand_in(*args))
        t1 = time.perf_counter()
        nt = NK.simulate(piece, costs, stand_in(*args))
        out["seconds"]["reference"] += t1 - t0
        out["seconds"]["Nautilus"] += time.perf_counter() - t1
        diff, found = compare(ref, nt, piece, costs, targets)
        out["pairs"] += 1
        out["orders"] += len(nt.attrs["orders"])
        kept = nt.attrs["order_keep"]
        rc = nt.attrs["recuts"]
        out["counts"].update(
            {
                "keep orders": int(kept.any(axis=1).sum()),
                "kept coins": int(kept.sum()),
                "kept re-cuts": int(rc["kept"].sum()),
                "round-off re-cuts": int((~rc["kept"]).sum()),
                "legs": len(nt.attrs["fills"]),
                "legs under 10 USD": int((nt.attrs["fills"]["usd"] < DS.MIN_SWAP_USD).sum()),
            }
        )
        for key in KEYS:
            out["largest"][key] = max(out["largest"][key], diff[key])
        tag = f"{source} w{k} b={band} cap={H.cap_label(cap)} mix=({s}, {f}) {wallet:.0f} USD {stress:.0f}x"
        out["problems"] += [f"{tag}: {p}" for p in found]
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sources", default="KRAKEN,BINANCE")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if snapshot_id() != SNAPSHOT:
        raise SystemExit(f"the catalog is snapshot {snapshot_id()}, not {SNAPSHOT}: refused")
    sources = args.sources.split(",")
    jobs = [(src, k, b, cap) for src in sources for k in WINDOWS[src] for b in BANDS for cap in CAPS]
    print(f"snapshot {snapshot_id()}, daily, train closes up to {LAST_TRAIN_CLOSE}; {len(jobs)} tasks")
    for src in sources:
        panel = _panel(src)
        print(
            f"{src}: {len(panel)} closes {panel.index[0]:%Y-%m-%d} .. {panel.index[-1]:%Y-%m-%d}, windows "
            f"{WINDOWS[src]}"
        )
    start = time.perf_counter()
    with multiprocessing.get_context("spawn").Pool(
        args.workers
    ) as pool:  # spawn: never fork a Nautilus process
        results = pool.map(task, jobs)
    pairs = sum(r["pairs"] for r in results)
    counts = sum((r["counts"] for r in results), Counter())
    largest = {key: max(r["largest"][key] for r in results) for key in KEYS}
    problems = [p for r in results for p in r["problems"]]
    seconds = {e: sum(r["seconds"][e] for r in results) for e in ("reference", "Nautilus")}
    closes = {(j[0], j[1]): r["closes"] for j, r in zip(jobs, results, strict=True)}
    print(
        f"\n{pairs} pairs ({sum(r['orders'] for r in results)} orders on each engine) in "
        f"{time.perf_counter() - start:.0f} s wall; window closes {closes}"
    )
    print("Nautilus run: " + ", ".join(f"{key} {value}" for key, value in counts.items()))
    print(
        f"largest differences: columns {largest['cols']:.2e}, targets {largest['targets']:.2e}, what the step saw "
        f"{largest['seen']:.2e}, legs {largest['legs']:.2e} of the wallet, kept re-cuts {largest['recuts']:.2e} of the "
        f"wallet, F {largest['F']:.2e}; largest unit-step bound added to TOL {largest['bound']:.2e}"
    )
    for engine, total in seconds.items():
        print(
            f"{engine:10} {total / pairs:.4f} s per run, about {3600 * pairs / total:,.0f} runs per hour per core"
        )
    if problems:
        print(f"\nDISAGREEMENTS ({len(problems)}):")
        for p in problems[:50]:
            print(" ", p)
        raise SystemExit(1)
    print("\nno disagreement")


if __name__ == "__main__":
    main()
