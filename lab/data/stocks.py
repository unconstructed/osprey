"""US market data for the stock studies (docs/stocks/phase-0.md section 6; sources approved by the owner 2026-12-12).

Build (``uv run python -m lab.data.stocks``):

1. **Download** (allow-list :data:`HOSTS`, GET only, no redirects, retries): Kenneth French's daily research factors
   (:data:`FRENCH_URL`, a zip holding one CSV) and FRED's daily Treasury series :data:`FRED_SERIES` (CSV). Raw files go
   to ``data/raw/stocks/`` with their SHA-256.
2. **Parse.** French: ``Mkt-RF`` and ``RF`` in percent with two decimals; the market's total return (dividends
   included) is ``Mkt-RF + RF``, the 1-month T-bill's is ``RF`` (French's simple daily rate). FRED: yields in percent;
   ``.`` or empty (holidays) is dropped and counted.
3. **Check** (:func:`quality`): dates strictly increasing, no Sundays, Saturdays only before 1953 (counted), gaps listed, returns outside
   :data:`RET_FLAG` flagged (not dropped), negative T-bill returns counted.
4. **Store** from the first window's start through the validate window's last day only (``config/splits_stocks.yaml``;
   the test window is never written; since 2026-12-14 the first window starts 1976-01-01, owner): ``data/catalog_stocks/`` with ``french_daily.parquet`` (``mkt``, ``rf``, ``mkt_rf`` as fractions),
   ``fred_<SERIES>.parquet`` (``yield_pct``), the close-only bars ``bars/MKT.parquet`` and ``bars/TBILL.parquet``
   (open = high = low = close: a total-return index from 100, volume 0) and ``SNAPSHOT.json`` (raw hashes, rows,
   dates, drops, the content hash of every stored file and the snapshot id). An existing catalog is never overwritten.

Index: a trading day D's bar closes at 16:00 America/New_York on D, in UTC, so ``lab.config.in_window`` selects it
by its date. Close-only bars fill at the next close in the engines (milestone 3 part C).

Load with :func:`load_stock_bars`, :func:`load_table` and :func:`stock_snapshot`: each refuses the test window (an
``end`` after the cut before anything is read, and any stored row after it).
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

from lab.config import REPO_ROOT, load_yaml
from lab.data import sources

HOSTS = frozenset({"mba.tuck.dartmouth.edu", "fred.stlouisfed.org"})
FRENCH_URL = (
    "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_Factors_daily_CSV.zip"
)
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
FRED_SERIES = ("DTB3", "DGS5", "DGS10")
RET_FLAG = (-0.15, 0.15)
SATURDAYS_UNTIL = pd.Timestamp("1953-01-01")  # the NYSE traded on Saturdays until 1952
GAP_DAYS = 4  # a weekday-to-weekday gap longer than a long weekend is listed
CLOSE_TZ = "America/New_York"
CLOSE_HOUR = 16
MAX_BYTES = 32 << 20
DEFAULT_RAW = REPO_ROOT / "data" / "raw" / "stocks"
DEFAULT_CATALOG = REPO_ROOT / "data" / "catalog_stocks"
BARS = ("MKT", "TBILL")


class StockDataError(ValueError):
    """A downloaded file that does not parse or check as expected."""


class TestWindowError(ValueError):
    """A request or a stored row inside the stock test window."""

    __test__ = False  # not a pytest class


def check_url(url: str) -> httpx.URL:
    """``url`` parsed, or :class:`sources.DisallowedHostError` unless https on :data:`HOSTS`, port 443, no user."""
    parsed = httpx.URL(url)
    if parsed.scheme != "https":
        raise sources.DisallowedHostError(f"only https is allowed: {url}")
    if parsed.userinfo:
        raise sources.DisallowedHostError(f"credentials in a URL are not allowed: {parsed.host}")
    if parsed.host not in HOSTS or parsed.port not in (None, 443):
        raise sources.DisallowedHostError(f"host not on the stock data allow-list: {parsed.host}")
    return parsed


def fetch(client: httpx.Client, url: str, params: dict | None = None, retry: sources.Retry | None = None) -> bytes:
    """GET ``url`` (checked first) and return the body; 429/5xx and transport errors are retried."""
    parsed = check_url(url)
    retry = retry or sources.Retry()
    last = ""
    for attempt in range(retry.max_retries + 1):
        try:
            r = client.get(parsed, params=params, follow_redirects=False)
        except httpx.TransportError as exc:
            last = f"{type(exc).__name__}: {exc}"
        else:
            if r.status_code == 200:
                if len(r.content) > MAX_BYTES:
                    raise sources.DownloadError(f"{url}: body over {MAX_BYTES} bytes")
                return r.content
            if r.status_code not in sources.RETRY_STATUSES:
                raise sources.DownloadError(f"{url}: HTTP {r.status_code}")
            last = f"HTTP {r.status_code}"
        if attempt < retry.max_retries:
            retry.wait(attempt, None)
    raise sources.DownloadError(f"{url}: retries exhausted ({last})")


def stock_cut(config_dir: Path | None = None) -> pd.Timestamp:
    """The last validate day + 1 day, UTC midnight: every stored or loaded row closes before it."""
    return splits_stocks(config_dir)["validate"][1] + pd.Timedelta(days=1)


def splits_stocks(config_dir: Path | None = None) -> dict:
    """``config/splits_stocks.yaml`` read as :func:`lab.config.splits` reads ``splits.yaml`` (UTC dates; ``latest``
    gives None)."""
    out = {}
    for name, window in load_yaml("splits_stocks", config_dir).items():
        end = window["end"]
        out[name] = (
            pd.Timestamp(window["start"], tz="UTC"),
            None if str(end).lower() == "latest" else pd.Timestamp(end, tz="UTC"),
        )
    return out


def close_times(dates: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """16:00 New York on each date, in UTC (microseconds), named ``ts``."""
    local = pd.DatetimeIndex(dates).normalize() + pd.Timedelta(hours=CLOSE_HOUR)
    out = local.tz_localize(CLOSE_TZ).tz_convert("UTC").as_unit("us")
    out.name = "ts"
    return out


def parse_french(raw: bytes) -> tuple[pd.DataFrame, dict]:
    """French's zip -> (frame of ``mkt``, ``rf``, ``mkt_rf`` as fractions, dates as index), drop counts."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            names = zf.namelist()
            if len(names) != 1:
                raise StockDataError(f"French zip must hold one file, holds {names}")
            text = zf.read(names[0]).decode("latin-1")
    except zipfile.BadZipFile as exc:
        raise StockDataError(f"French file is not a zip: {exc}") from exc
    lines = text.splitlines()
    header = next((i for i, line in enumerate(lines) if line.replace(" ", "").startswith(",Mkt-RF,")), None)
    if header is None:
        raise StockDataError("French file has no ',Mkt-RF,...' header")
    cols = [c.strip() for c in lines[header].split(",")]
    if cols[1] != "Mkt-RF" or "RF" not in cols:
        raise StockDataError(f"French header is not as expected: {cols}")
    rf_at = cols.index("RF")
    rows, bad = [], 0
    for line in lines[header + 1 :]:
        parts = [p.strip() for p in line.split(",")]
        if not (len(parts[0]) == 8 and parts[0].isdigit()):
            if rows:  # the daily block ends at the first line after it that is not a dated row
                break
            continue
        try:
            if len(parts) != len(cols):
                raise ValueError(f"{len(parts)} fields")
            day = pd.Timestamp(datetime.strptime(parts[0], "%Y%m%d"))
            mkt_rf, rf = float(parts[1]) / 100.0, float(parts[rf_at]) / 100.0
            if not (np.isfinite(mkt_rf) and np.isfinite(rf)):
                raise ValueError("not finite")
        except ValueError:
            bad += 1
            continue
        rows.append((day, mkt_rf, rf))
    if not rows:
        raise StockDataError("French file holds no daily rows")
    frame = pd.DataFrame(rows, columns=["date", "mkt_rf", "rf"]).set_index("date")
    frame["mkt"] = frame["mkt_rf"] + frame["rf"]
    return frame[["mkt", "rf", "mkt_rf"]], {"dropped_bad": bad}


def parse_fred(raw: bytes, series: str) -> tuple[pd.DataFrame, dict]:
    """FRED CSV -> (frame of ``yield_pct``, dates as index), drop counts (``.``/empty are holidays)."""
    text = raw.decode("utf-8")
    lines = text.strip().splitlines()
    if not lines or [c.strip() for c in lines[0].split(",")] != ["observation_date", series]:
        raise StockDataError(f"FRED {series}: header is not 'observation_date,{series}'")
    rows, missing, bad = [], 0, 0
    for line in lines[1:]:
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != 2:
            bad += 1
            continue
        if parts[1] in ("", "."):
            missing += 1
            continue
        try:
            rows.append((pd.Timestamp(datetime.strptime(parts[0], "%Y-%m-%d")), float(parts[1])))
        except ValueError:
            bad += 1
    if not rows:
        raise StockDataError(f"FRED {series}: no rows")
    frame = pd.DataFrame(rows, columns=["date", "yield_pct"]).set_index("date")
    return frame, {"dropped_missing": missing, "dropped_bad": bad}


def quality(frame: pd.DataFrame, ret_cols: tuple[str, ...] = ()) -> dict:
    """Checks on a dated frame: strictly increasing weekdays (else :class:`StockDataError`), gaps longer than
    :data:`GAP_DAYS` calendar days listed, returns outside :data:`RET_FLAG` flagged, negative values counted."""
    idx = pd.DatetimeIndex(frame.index)
    if not idx.is_monotonic_increasing or idx.has_duplicates:
        raise StockDataError("dates are not strictly increasing")
    dow = idx.day_of_week
    bad_days = idx[(dow == 6) | ((dow == 5) & (idx >= SATURDAYS_UNTIL))]
    if len(bad_days):
        raise StockDataError(f"{len(bad_days)} Sundays or Saturdays after 1952, first {bad_days[0].date()}")
    steps = np.diff(np.asarray((idx - idx[0]).days, dtype=np.int64))
    gaps = [
        {"after": str(idx[i].date()), "next": str(idx[i + 1].date()), "days": int(d)}
        for i, d in enumerate(steps)
        if d > GAP_DAYS
    ]
    out: dict = {"rows": len(idx), "saturdays": int((dow == 5).sum()), "first": str(idx[0].date()), "last": str(idx[-1].date()), "gaps": gaps}
    for col in ret_cols:
        values = frame[col].to_numpy(dtype=float)
        flagged = (values < RET_FLAG[0]) | (values > RET_FLAG[1])
        out[f"{col}_flagged"] = [
            {"date": str(idx[i].date()), "ret": float(values[i])} for i in np.flatnonzero(flagged)
        ]
        out[f"{col}_negative"] = int((values < 0).sum())
    return out


def index_bars(returns: pd.Series) -> pd.DataFrame:
    """Close-only bars (open = high = low = close, volume 0) of a total-return index from 100; the first day's
    close is 100 x (1 + its return). Index: :func:`close_times`."""
    level = 100.0 * np.cumprod(1.0 + returns.to_numpy(dtype=float))
    if not (np.isfinite(level).all() and (level > 0).all()):
        raise StockDataError("the index level is not finite and positive")
    idx = close_times(pd.DatetimeIndex(returns.index))
    return pd.DataFrame(
        {"open": level, "high": level, "low": level, "close": level, "volume": 0.0}, index=idx
    )


def _store(frame: pd.DataFrame, path: Path) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(path)
    return {"sha256": sources.sha256_file(path), "rows": len(frame), "first": str(frame.index[0]),
            "last": str(frame.index[-1])}


def build(
    raw_dir: Path = DEFAULT_RAW,
    catalog_dir: Path = DEFAULT_CATALOG,
    *,
    client: httpx.Client | None = None,
    config_dir: Path | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict:
    """Download, parse, check and store (module docstring). Returns the SNAPSHOT.json content."""
    raw_dir, catalog_dir = Path(raw_dir), Path(catalog_dir)
    if catalog_dir.exists():
        raise FileExistsError(f"{catalog_dir} exists: a catalog is never overwritten")
    cut = stock_cut(config_dir)
    last_day = (cut - pd.Timedelta(days=1)).tz_localize(None)
    first_day = min(w[0] for w in splits_stocks(config_dir).values()).tz_localize(None)
    own = client is None
    client = client or httpx.Client(headers={"User-Agent": sources.USER_AGENT}, timeout=sources.TIMEOUT)
    try:
        raw = {"french.zip": fetch(client, FRENCH_URL)}
        for s in FRED_SERIES:
            raw[f"fred_{s}.csv"] = fetch(client, FRED_URL, params={"id": s})
    finally:
        if own:
            client.close()
    files = {}
    for name, data in raw.items():
        sources.write_atomic(raw_dir / name, data)
        files[name] = {"sha256": sources.sha256_bytes(data), "bytes": len(data)}

    french, french_drops = parse_french(raw["french.zip"])
    tables = {"french_daily": (french, french_drops, ("mkt", "rf"))}
    for s in FRED_SERIES:
        frame, drops = parse_fred(raw[f"fred_{s}.csv"], s)
        tables[f"fred_{s}"] = (frame, drops, ())

    stored, checks = {}, {}
    for name, (frame, drops, ret_cols) in tables.items():
        full_last = str(frame.index[-1].date())
        kept = frame.loc[(frame.index >= first_day) & (frame.index <= last_day)]
        if len(kept) < 2:
            raise StockDataError(f"{name}: fewer than 2 rows before the test window")
        checks[name] = quality(kept, ret_cols) | drops | {
            "rows_after_cut_not_stored": int((frame.index > last_day).sum()), "source_last": full_last,
            "rows_before_start_not_stored": int((frame.index < first_day).sum()),
        }
        out = kept.copy()
        out.index = close_times(pd.DatetimeIndex(kept.index))
        stored[f"{name}.parquet"] = _store(out, catalog_dir / f"{name}.parquet")
    for asset, col in zip(BARS, ("mkt", "rf"), strict=True):
        bars = index_bars(french.loc[(french.index >= first_day) & (french.index <= last_day), col])
        stored[f"bars/{asset}.parquet"] = _store(bars, catalog_dir / "bars" / f"{asset}.parquet")

    content = hashlib.sha256(
        "".join(f"{k}:{v['sha256']}\n" for k, v in sorted(stored.items())).encode()
    ).hexdigest()
    snapshot = {
        "snapshot_id": content[:16],
        "rule": "snapshot_id = first 16 hex of SHA-256 over sorted 'path:sha256' lines of the stored files",
        "built_at": now().isoformat(),
        "cut": str(cut),
        "sources": {"french": FRENCH_URL, "fred": {s: f"{FRED_URL}?id={s}" for s in FRED_SERIES}},
        "raw": files,
        "stored": stored,
        "checks": checks,
    }
    (catalog_dir / "SNAPSHOT.json").write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n")
    return snapshot


def _guard_end(end, config_dir: Path | None) -> pd.Timestamp:
    cut = stock_cut(config_dir)
    if end is None:
        raise TestWindowError("an end is required: the stock test window opens at " + str(cut))
    end = pd.Timestamp(end)
    end = end.tz_localize("UTC") if end.tz is None else end.tz_convert("UTC")
    if end > cut:
        raise TestWindowError(f"end {end} is inside the stock test window (cut {cut})")
    return end


def _read(path: Path, end: pd.Timestamp, config_dir: Path | None) -> pd.DataFrame:
    frame = pd.read_parquet(path)
    if len(frame) and frame.index[-1] >= stock_cut(config_dir):
        raise TestWindowError(f"{path} holds rows inside the stock test window")
    return frame.loc[frame.index <= end]


def load_stock_bars(asset: str, end, catalog_dir: Path = DEFAULT_CATALOG, config_dir: Path | None = None):
    """Close-only bars of ``asset`` (:data:`BARS`) closing at or before ``end`` (required, before the cut)."""
    if asset not in BARS:
        raise ValueError(f"asset must be one of {BARS}, got {asset!r}")
    end = _guard_end(end, config_dir)
    return _read(Path(catalog_dir) / "bars" / f"{asset}.parquet", end, config_dir)


def load_table(name: str, end, catalog_dir: Path = DEFAULT_CATALOG, config_dir: Path | None = None):
    """A stored table (``french_daily`` or ``fred_<SERIES>``) closing at or before ``end`` (before the cut)."""
    if name not in ("french_daily", *(f"fred_{s}" for s in FRED_SERIES)):
        raise ValueError(f"unknown table {name!r}")
    end = _guard_end(end, config_dir)
    return _read(Path(catalog_dir) / f"{name}.parquet", end, config_dir)


def stock_snapshot(catalog_dir: Path = DEFAULT_CATALOG) -> dict:
    """SNAPSHOT.json, after checking every stored file's SHA-256 against it (else :class:`StockDataError`)."""
    catalog_dir = Path(catalog_dir)
    snap = json.loads((catalog_dir / "SNAPSHOT.json").read_text())
    for rel, entry in snap["stored"].items():
        if sources.sha256_file(catalog_dir / rel) != entry["sha256"]:
            raise StockDataError(f"{rel} changed since the snapshot")
    return snap


def render_report(snap: Mapping) -> str:
    """The data report (markdown): sources, hashes, rows, dates, drops, gaps and flagged days. No strategy number."""
    out = [
        f"# Stock data: French and FRED (snapshot `{snap['snapshot_id']}`)",
        "",
        f"Built {snap['built_at']} by `uv run python -m lab.data.stocks`. Stored through the validate window only "
        f"(rows close before {snap['cut']}); test-window rows are in the raw files and never stored or read.",
        "",
        "| Raw file | SHA-256 | Bytes |",
        "|---|---|---|",
    ]
    out += [f"| {k} | `{v['sha256']}` | {v['bytes']} |" for k, v in sorted(snap["raw"].items())]
    out += ["", "| Table | Rows | First | Last | Dropped | Gaps > 4 days | Flagged returns |", "|---|---|---|---|---|---|---|"]
    for name, c in sorted(snap["checks"].items()):
        dropped = sum(v for k, v in c.items() if k.startswith("dropped_"))
        flagged = sum(len(v) for k, v in c.items() if k.endswith("_flagged"))
        out.append(f"| {name} | {c['rows']} | {c['first']} | {c['last']} | {dropped} | {len(c['gaps'])} | {flagged} |")
    for name, c in sorted(snap["checks"].items()):
        lines = [f"- {g['after']} -> {g['next']} ({g['days']} days)" for g in c["gaps"]]
        for k, v in sorted(c.items()):
            if k.endswith("_flagged"):
                lines += [f"- {k[:-8]} {f['date']}: {f['ret']:+.4f}" for f in v]
        if lines:
            out += ["", f"## {name}: gaps and flagged days", "", *lines]
    out += ["", "## Stored files", "", "| File | SHA-256 | Rows |", "|---|---|---|"]
    out += [f"| {k} | `{v['sha256']}` | {v['rows']} |" for k, v in sorted(snap["stored"].items())]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--raw-dir", default=str(DEFAULT_RAW))
    ap.add_argument("--catalog-dir", default=str(DEFAULT_CATALOG))
    ap.add_argument("--report-dir", default=str(REPO_ROOT / "reports" / "data"))
    args = ap.parse_args(argv)
    snap = build(Path(args.raw_dir), Path(args.catalog_dir))
    if args.report_dir:
        path = Path(args.report_dir) / f"{snap['built_at'][:10]}-stocks-{snap['snapshot_id']}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_report(snap))
        print(f"report: {path}")
    print(f"snapshot {snap['snapshot_id']}")
    return 0


if __name__ == "__main__":  # pragma: no cover - the command line entry point; main() is tested
    sys.exit(main())
