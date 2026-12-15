"""The stock final exam's data (research/guard-mix-exam/PLAN.md section 3; owner, 2026-12-15).

The stock catalog (:mod:`lab.data.stocks`) stores rows through the validate window only and its loaders refuse the
test window; that stays so for every other user. The final exam alone reads later rows, through
:func:`exam_bars`, from the **snapshot's own raw French file** (``data/raw/stocks/french.zip``, its SHA-256 as
recorded in ``SNAPSHOT.json``), so no new download is made and the rows through 2019 are the catalog's:

- the raw file's SHA-256 must equal the snapshot's (else :class:`stocks.StockDataError`);
- the bars are built as the catalog built them (:func:`stocks.parse_french`, :func:`stocks.index_bars` from the first
  window's start), through ``end_day`` only (a New York date, inclusive): no row after it is returned;
- every returned row the catalog also holds must equal the stored bars bit for bit (else a
  :class:`stocks.StockDataError`), so the exam's history is the history S1-S3 read.

Who may call it, and when (once per look, look 2 only after look 1 held), is the exam script's guard, recorded in its
RUNLOG before the call.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from lab.data import sources, stocks


def exam_bars(
    end_day: str,
    raw_dir: Path = stocks.DEFAULT_RAW,
    catalog_dir: Path = stocks.DEFAULT_CATALOG,
    config_dir: Path | None = None,
) -> dict[str, pd.DataFrame]:
    """``{"MKT": bars, "TBILL": bars}`` from the first window's start through ``end_day`` (module docstring)."""
    snap = stocks.stock_snapshot(catalog_dir)
    raw_path = Path(raw_dir) / "french.zip"
    raw = raw_path.read_bytes()
    if sources.sha256_bytes(raw) != snap["raw"]["french.zip"]["sha256"]:
        raise stocks.StockDataError(f"{raw_path} is not the snapshot's raw French file")
    french, _ = stocks.parse_french(raw)
    first_day = min(w[0] for w in stocks.splits_stocks(config_dir).values()).tz_localize(None)
    end = pd.Timestamp(end_day)
    if end.tz is not None:
        raise ValueError("end_day is a New York date, without a time zone")
    kept = french.loc[(french.index >= first_day) & (french.index <= end)]
    if len(kept) < 2:
        raise stocks.StockDataError(f"fewer than 2 rows through {end_day}")
    out = {}
    for asset, col in zip(stocks.BARS, ("mkt", "rf"), strict=True):
        bars = stocks.index_bars(kept[col])
        stored = pd.read_parquet(Path(catalog_dir) / "bars" / f"{asset}.parquet")
        n = min(len(bars), len(stored))
        head, old = bars.iloc[:n], stored.iloc[:n]
        if not (head.index.equals(old.index) and (head.to_numpy() == old.to_numpy()).all()):
            raise stocks.StockDataError(f"{asset}: the rows through the catalog's last day differ from the catalog")
        out[asset] = bars
    return out
