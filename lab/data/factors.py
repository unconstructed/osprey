"""Kenneth French's daily factor portfolios for the stock factor-blend study (research/factor-blend-stocks/PLAN.md
section 3 and amendments M1 and R1; free, on :data:`lab.data.stocks.HOSTS`).

Build (``uv run python -m lab.data.factors``):

1. **Download** the eight zips of :data:`FILES` with :func:`lab.data.stocks.fetch` (the allow-list, GET only, no
   redirects, retries). Raw files go to ``data/raw/factors/`` with their SHA-256.
2. **Parse.** The market files with :func:`parse_market` (``mkt`` = Mkt-RF + RF, ``rf``); each
   6-portfolio file's first block, whose title must say "Value Weighted" and whose header must be :data:`COLUMNS`
   (R1 (a)). Percent becomes fractions; -99.99 and -999 are missing (NaN, counted, never filled); a row that does
   not read is dropped and counted.
3. **Store** one table per market (:data:`MARKETS`) with the columns :data:`TABLE_COLUMNS`, the files joined on
   their dates (a date one file lacks is NaN there), from the first window's start (1976-01-01) through the validate
   window's last day only: the test window is never written. ``data/catalog_factors/<market>.parquet`` (index: the
   16:00 New York close in UTC, :func:`lab.data.stocks.close_times`) and ``SNAPSHOT.json`` (raw hashes, rows, dates,
   counts, the stored files' hashes and the snapshot id). An existing catalog is never overwritten.

Load with :func:`load_factors` (refuses an ``end`` after the cut before anything is read, and any stored row after
it) and :func:`factor_snapshot` (checks every stored file's hash).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import zipfile
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path

import httpx
import numpy as np
import pandas as pd

from lab.config import REPO_ROOT
from lab.data import sources, stocks

URL = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/{}_CSV.zip"
MARKETS = ("us", "dev")
FILES = {  # (market, kind) -> the library's file stem
    ("us", "market"): "F-F_Research_Data_Factors_daily",
    ("us", "bm"): "6_Portfolios_2x3_daily",
    ("us", "prior"): "6_Portfolios_ME_Prior_12_2_Daily",
    ("us", "op"): "6_Portfolios_ME_OP_2x3_daily",
    ("dev", "market"): "Developed_ex_US_3_Factors_Daily",
    ("dev", "bm"): "Developed_ex_US_6_Portfolios_ME_BE-ME_daily",
    ("dev", "prior"): "Developed_ex_US_6_Portfolios_ME_Prior_250_20_daily",
    ("dev", "op"): "Developed_ex_US_6_Portfolios_ME_OP_Daily",
}
_BM = ("SMALL LoBM", "ME1 BM2", "SMALL HiBM", "BIG LoBM", "ME2 BM2", "BIG HiBM")
_PRIOR = ("SMALL LoPRIOR", "ME1 PRIOR2", "SMALL HiPRIOR", "BIG LoPRIOR", "ME2 PRIOR2", "BIG HiPRIOR")
COLUMNS = {  # (market, kind) -> the pinned header of the file's first block (amendment M1)
    ("us", "bm"): _BM,
    ("us", "prior"): _PRIOR,
    ("us", "op"): ("SMALL LoOP", "ME1 OP2", "SMALL HiOP", "BIG LoOP", "ME2 OP2", "BIG HiOP"),
    ("dev", "bm"): _BM,
    ("dev", "prior"): _PRIOR,
    ("dev", "op"): ("SMALL LoBO", "ME1 BO2", "SMALL HiBO", "BIG LoBO", "ME2 BO2", "BIG HiBO"),
}
SLEEVES = {  # table column -> (file kind, the header's position): the big high and big low thirds
    "val": ("bm", 5), "mom": ("prior", 5), "pro": ("op", 5),
    "val_lo": ("bm", 3), "mom_lo": ("prior", 3), "pro_lo": ("op", 3),
}
TABLE_COLUMNS = ("mkt", "rf", *SLEEVES)
MISSING = (-99.99, -999.0)
DEFAULT_RAW = REPO_ROOT / "data" / "raw" / "factors"
DEFAULT_CATALOG = REPO_ROOT / "data" / "catalog_factors"


class FactorDataError(ValueError):
    """A factor file or catalog that is not as pinned."""


def _text(raw: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            names = zf.namelist()
            if len(names) != 1:
                raise FactorDataError(f"French zip must hold one file, holds {names}")
            return zf.read(names[0]).decode("latin-1")
    except zipfile.BadZipFile as exc:
        raise FactorDataError(f"French file is not a zip: {exc}") from exc


def _dated(field: str) -> bool:
    return len(field) == 8 and field.isdigit()


def parse_portfolios(raw: bytes, columns: tuple[str, ...]) -> tuple[pd.DataFrame, dict]:
    """A 6-portfolio zip -> (its first block as fractions, NaN where missing; dates as index), counts.

    The first line holding "Weighted Returns" must say "Value Weighted"; the first header line after it (a line
    starting with ",") must be ``columns``. The block ends at the first line after its rows that is not a dated row.
    """
    lines = _text(raw).splitlines()
    title = next((i for i, line in enumerate(lines) if "Weighted Returns" in line), None)
    if title is None or "Value Weighted" not in lines[title]:
        raise FactorDataError("the file's first block is not 'Value Weighted Returns'")
    header = next((i for i in range(title + 1, len(lines)) if lines[i].lstrip().startswith(",")), None)
    if header is None:
        raise FactorDataError("no column header after the block title")
    cols = tuple(c.strip() for c in lines[header].split(",")[1:])
    if cols != tuple(columns):
        raise FactorDataError(f"header is {cols}, pinned {tuple(columns)}")
    rows, bad, missing, dated = [], 0, 0, False
    for line in lines[header + 1 :]:
        parts = [p.strip() for p in line.split(",")]
        if not _dated(parts[0]):
            if dated:  # the block ends at the first line after its dated rows (read or not) that is not dated
                break
            continue
        dated = True
        try:
            if len(parts) != len(cols) + 1:
                raise ValueError(f"{len(parts)} fields")
            day = pd.Timestamp(datetime.strptime(parts[0], "%Y%m%d"))
            values = [float(v) for v in parts[1:]]
            if not all(np.isfinite(values)) or any(v <= -100.0 and v not in MISSING for v in values):
                raise ValueError("not a return")
        except ValueError:
            bad += 1
            continue
        missing += sum(v in MISSING for v in values)
        rows.append([day] + [np.nan if v in MISSING else v / 100.0 for v in values])
    if not rows:
        raise FactorDataError("the block holds no daily rows")
    frame = pd.DataFrame(rows, columns=["date", *cols]).set_index("date")
    return frame, {"dropped_bad": bad, "missing_values": missing}


def parse_market(raw: bytes) -> tuple[pd.DataFrame, dict]:
    """:func:`lab.data.stocks.parse_french`, with French's missing codes in Mkt-RF or RF made missing (NaN, counted)."""
    frame, counts = stocks.parse_french(raw)
    codes = [m / 100.0 for m in MISSING]  # the same arithmetic as the parser's, so the comparison is exact
    gone = frame["mkt_rf"].isin(codes) | frame["rf"].isin(codes)
    frame.loc[gone, ["mkt", "rf", "mkt_rf"]] = np.nan
    return frame, counts | {"missing_values": int(gone.sum())}


def market_table(parsed: Mapping[str, tuple[pd.DataFrame, dict]], market: str) -> pd.DataFrame:
    """One market's table (:data:`TABLE_COLUMNS`) from its parsed files (kind -> (frame, counts)), joined on dates
    (a date one file lacks is NaN there). Each file's dates must be strictly increasing."""
    for kind, (frame, _) in parsed.items():
        if not frame.index.is_monotonic_increasing or frame.index.has_duplicates:
            raise FactorDataError(f"{market} {kind}: dates are not strictly increasing")
    parts = [parsed["market"][0][["mkt", "rf"]]]
    for col, (kind, pos) in SLEEVES.items():
        parts.append(parsed[kind][0].iloc[:, pos].rename(col))
    return pd.concat(parts, axis=1, join="outer", sort=True)[list(TABLE_COLUMNS)]


def build(
    raw_dir: Path = DEFAULT_RAW,
    catalog_dir: Path = DEFAULT_CATALOG,
    *,
    client: httpx.Client | None = None,
    config_dir: Path | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict:
    """Download, parse and store (module docstring). Returns the SNAPSHOT.json content."""
    raw_dir, catalog_dir = Path(raw_dir), Path(catalog_dir)
    if catalog_dir.exists():
        raise FileExistsError(f"{catalog_dir} exists: a catalog is never overwritten")
    cut = stocks.stock_cut(config_dir)
    last_day = (cut - pd.Timedelta(days=1)).tz_localize(None)
    first_day = min(w[0] for w in stocks.splits_stocks(config_dir).values()).tz_localize(None)
    own = client is None
    client = client or httpx.Client(headers={"User-Agent": sources.USER_AGENT}, timeout=sources.TIMEOUT)
    try:
        raw = {key: stocks.fetch(client, URL.format(stem)) for key, stem in FILES.items()}
    finally:
        if own:
            client.close()
    files, parsed = {}, {m: {} for m in MARKETS}
    for (market, kind), data in raw.items():
        name = f"{FILES[(market, kind)]}_CSV.zip"
        sources.write_atomic(raw_dir / name, data)
        files[name] = {"sha256": sources.sha256_bytes(data), "bytes": len(data)}
        if kind == "market":
            frame, counts = parse_market(data)
        else:
            frame, counts = parse_portfolios(data, COLUMNS[(market, kind)])
        parsed[market][kind] = (frame, counts)
        files[name]["counts"] = counts

    stored, checks = {}, {}
    for market in MARKETS:
        table = market_table(parsed[market], market)
        kept = table.loc[(table.index >= first_day) & (table.index <= last_day)]
        if len(kept) < 2:
            raise FactorDataError(f"{market}: fewer than 2 rows before the test window")
        full = kept.dropna()
        checks[market] = {
            "rows": len(kept), "first": str(kept.index[0].date()), "last": str(kept.index[-1].date()),
            "first_full_row": str(full.index[0].date()) if len(full) else None,
            "missing": {c: int(kept[c].isna().sum()) for c in TABLE_COLUMNS},
            "rows_after_cut_not_stored": int((table.index > last_day).sum()),
            "rows_before_start_not_stored": int((table.index < first_day).sum()),
            "source_last": str(table.index[-1].date()),
        }
        out = kept.copy()
        out.index = stocks.close_times(pd.DatetimeIndex(kept.index))
        path = catalog_dir / f"{market}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        out.to_parquet(path)
        stored[f"{market}.parquet"] = {"sha256": sources.sha256_file(path), "rows": len(out)}

    content = hashlib.sha256("".join(f"{k}:{v['sha256']}\n" for k, v in sorted(stored.items())).encode()).hexdigest()
    snapshot = {
        "snapshot_id": content[:16],
        "rule": "snapshot_id = first 16 hex of SHA-256 over sorted 'path:sha256' lines of the stored files",
        "built_at": now().isoformat(),
        "cut": str(cut),
        "sources": {f"{m}_{k}": URL.format(stem) for (m, k), stem in FILES.items()},
        "raw": files,
        "stored": stored,
        "checks": checks,
    }
    (catalog_dir / "SNAPSHOT.json").write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n")
    return snapshot


def load_factors(market: str, end, catalog_dir: Path = DEFAULT_CATALOG, config_dir: Path | None = None):
    """``market``'s stored table (:data:`TABLE_COLUMNS`) closing at or before ``end`` (required, before the cut).
    A table without exactly those columns raises :class:`FactorDataError`."""
    if market not in MARKETS:
        raise ValueError(f"market must be one of {MARKETS}, got {market!r}")
    end = stocks._guard_end(end, config_dir)
    frame = stocks._read(Path(catalog_dir) / f"{market}.parquet", end, config_dir)
    if tuple(frame.columns) != TABLE_COLUMNS:
        raise FactorDataError(f"{market}: columns {tuple(frame.columns)}, pinned {TABLE_COLUMNS}")
    return frame


def factor_snapshot(catalog_dir: Path = DEFAULT_CATALOG) -> dict:
    """SNAPSHOT.json, after checking every stored file's SHA-256 against it (else :class:`FactorDataError`)."""
    catalog_dir = Path(catalog_dir)
    snap = json.loads((catalog_dir / "SNAPSHOT.json").read_text())
    for rel, entry in snap["stored"].items():
        if sources.sha256_file(catalog_dir / rel) != entry["sha256"]:
            raise FactorDataError(f"{rel} changed since the snapshot")
    return snap


def render_report(snap: Mapping) -> str:
    """A short Markdown record of a snapshot: files, hashes, rows, dates and missing values."""
    lines = [f"# Factor portfolios snapshot {snap['snapshot_id']}", "", f"Built {snap['built_at']}; cut {snap['cut']}.",
             "", "| Raw file | SHA-256 | Bytes | Dropped | Missing |", "|---|---|---|---|---|"]
    for name, f in sorted(snap["raw"].items()):
        c = f["counts"]
        lines.append(f"| {name} | `{f['sha256']}` | {f['bytes']} | {c['dropped_bad']} | {c.get('missing_values', 0)} |")
    lines += ["", "| Market | Rows | First | Last | First full row | Missing per column |", "|---|---|---|---|---|---|"]
    for market, c in sorted(snap["checks"].items()):
        miss = ", ".join(f"{k} {v}" for k, v in c["missing"].items() if v) or "none"
        lines.append(f"| {market} | {c['rows']} | {c['first']} | {c['last']} | {c['first_full_row']} | {miss} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--raw-dir", default=str(DEFAULT_RAW))
    ap.add_argument("--catalog-dir", default=str(DEFAULT_CATALOG))
    ap.add_argument("--report-dir", default=str(REPO_ROOT / "reports" / "data"))
    args = ap.parse_args(argv)
    snap = build(Path(args.raw_dir), Path(args.catalog_dir))
    if args.report_dir:
        path = Path(args.report_dir) / f"{snap['built_at'][:10]}-factors-{snap['snapshot_id']}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_report(snap))
        print(f"report: {path}")
    print(f"snapshot {snap['snapshot_id']}")
    return 0


if __name__ == "__main__":  # pragma: no cover - the command line entry point; main() is tested
    sys.exit(main())
