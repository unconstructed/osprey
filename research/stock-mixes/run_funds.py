"""stock-mixes on real fund prices (PLAN.md section 8): the five chosen mixes, as they are, on SPY/VXUS/BND/BIL.

    uv run python research/stock-mixes/run_funds.py                         # the real run (clean tree, once)
    uv run python research/stock-mixes/run_funds.py --fast --out-dir <dir>  # synthetic dry run, outside the repo
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import run as R  # noqa: E402

from lab.costs.stocks import StockCosts  # noqa: E402
from lab.data import funds  # noqa: E402
from lab.runner import portfolio as PF  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = REPO / "results" / "stock-mixes" / "funds"
END_DAY = "2026-12-15"
DROPS = {k: R.DROPS[k] for k in ("2008-09", "2020", "2022")}
SPY_ONLY = {"MKT": 1.0, "INTL": 0.0, "BOND": 0.0, "TBILL": 0.0}


def chosen(summary_path: Path) -> dict:
    """The five mixes of section 7, as recorded in ``summary_intl.json``."""
    s = json.loads(summary_path.read_text())
    return {lvl: {"targets": s["levels"][lvl]["mix"], "budget": s["levels"][lvl]["budget"]} for lvl in R.LEVELS}


def flags(row: dict, budget: float) -> tuple[bool, list[str]]:
    """(the Monte Carlo fall past the budget, the listed drops past it); exactly at the budget is within it."""
    return bool(-row["mc_p95"] > budget), [k for k, v in row["drops"].items() if -v > budget]


def run(panel, mixes: dict, cfg: R.Settings, costs: StockCosts) -> dict:
    old = R.DROPS
    R.DROPS = DROPS
    try:
        out = {}
        for lvl, m in mixes.items():
            row = R.measure((m["targets"]["targets"], R.LAUNCH_BAND, panel, cfg, costs))
            mc_past, past = flags(row, m["budget"])
            out[lvl] = {**row, "budget": m["budget"], "mc_past_budget": mc_past, "drops_past_budget": past,
                        "study": m["targets"]}
        out["spy_only"] = R.measure((SPY_ONLY, R.LAUNCH_BAND, panel, cfg, costs))
        return out
    finally:
        R.DROPS = old


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--out-dir", type=Path)
    a = ap.parse_args(argv)
    commit, dirty = R.git_state()
    runlog = HERE / "RUNLOG.jsonl"
    if a.fast:
        if a.out_dir is None or a.out_dir.resolve().is_relative_to(REPO):
            print("a dry run needs --out-dir outside the repo", file=sys.stderr)
            return 2
        out, runlog, cfg = a.out_dir, a.out_dir / "RUNLOG.jsonl", R.FAST
    else:
        if a.out_dir is not None or dirty:
            print("a real run uses the pinned folders on a clean tree", file=sys.stderr)
            return 2
        if runlog.exists() and any(e["event"] == "start" and e.get("mode") == "funds"
                                   for e in map(json.loads, runlog.read_text().splitlines())):
            print("the real funds run is recorded already", file=sys.stderr)
            return 2
        out, cfg = OUT, R.Settings()
    out.mkdir(parents=True, exist_ok=True)
    mixes = chosen(HERE / "summary_intl.json")
    R.log(runlog, {"event": "start", "mode": "funds", "commit": commit, "dirty": dirty, "fast": a.fast,
                   "end_day": END_DAY, "pins": funds.SHA256})
    t0 = time.time()
    panel = R.synthetic_panel(True) if a.fast else PF.make_mix_panel(funds.fund_bars(END_DAY), snapshot_id="tiingo")
    res = run(panel, mixes, cfg, StockCosts.from_yaml())
    summary = {"commit": commit, "span": [str(panel.index[0]), str(panel.index[-1])], "rows": len(panel),
               "settings": R.asdict(cfg), "levels": res, "seconds": round(time.time() - t0, 1)}
    (out / "summary.json").write_text(json.dumps(summary, indent=1, sort_keys=True, default=float) + "\n")
    if not a.fast:
        (HERE / "summary_funds.json").write_text((out / "summary.json").read_text())
    R.log(runlog, {"event": "done", "mode": "funds", "seconds": summary["seconds"]})
    print(yaml.safe_dump({k: [round(-v["mc_p95"], 3), round(v["1x"]["cagr"], 4)] for k, v in res.items()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
