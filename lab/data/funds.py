"""Real fund prices for the stock mixes (owner, 2026-12-16: "rerun the mixes on real fund prices").

Daily dividend- and split-adjusted closes (``adjClose``) of SPY, VEU, VXUS, BND and BIL from Tiingo's end-of-day
API (``api.tiingo.com``; the key is held by the session's network proxy, never in code), downloaded once into
``data/raw/funds/<TICKER>.csv`` on 2026-12-16 and pinned here by SHA-256. :func:`fund_bars` reads only those files.

The app's funds map to the panel's assets as the stock-mixes study's (``research/stock-mixes/run.py`` APP_FUNDS):
MKT = SPY, INTL = VXUS, BOND = BND, TBILL = BIL. VXUS starts on 2011-01-28, so INTL is VEU's daily return until
VXUS's first return day (its second row) and VXUS's from then on (owner, 2026-12-16: "2007 with VEU stand-in").
The panel runs on the dates every fund has, from BIL's first day (2007-05-30).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from lab.config import REPO_ROOT
from lab.data import sources, stocks

RAW = REPO_ROOT / "data" / "raw" / "funds"
SHA256 = {
    "SPY": "bbd241237043d1748d073513c7cf007059692405a06715f34fce1238a033b249",
    "VEU": "13dc53bde429f8427eae089a8b9f9e006bf0d14d27906e68cc2a10fdd9cb9229",
    "VXUS": "1b40e3c5fe990def4cc7f63e71f41fcd9b5a48ef3ac2edead486da5172b14bdc",
    "BND": "d01fa2039f304eee32d022c59bf800acd2d050138e2baeaccf2cb94d8aee1034",
    "BIL": "d3c352c7aeaf8cf2095a531a66dd185daff8bf4f1efe355db13c0780bbbf5d65",
}
HEADER = "date,close,high,low,open,volume,adjClose,adjHigh,adjLow,adjOpen,adjVolume,divCash,splitFactor"


def load_fund(ticker: str, raw_dir: Path = RAW, pins: dict | None = None) -> pd.Series:
    """The adjusted closes of ``ticker`` (New York dates as index), after checking the file's SHA-256."""
    pins = SHA256 if pins is None else pins
    path = Path(raw_dir) / f"{ticker}.csv"
    raw = path.read_bytes()
    if sources.sha256_bytes(raw) != pins[ticker]:
        raise stocks.StockDataError(f"{path} is not the pinned {ticker} file")
    if raw.decode().splitlines()[0] != HEADER:
        raise stocks.StockDataError(f"{ticker}: header is not Tiingo's")
    frame = pd.read_csv(path, parse_dates=["date"])
    s = frame.set_index("date")["adjClose"].astype(float)
    if not s.index.is_monotonic_increasing or s.index.has_duplicates or not (s > 0).all() or s.isna().any():
        raise stocks.StockDataError(f"{ticker}: dates not strictly increasing or a price not positive")
    return s


def fund_bars(end_day: str, raw_dir: Path = RAW, pins: dict | None = None) -> dict[str, pd.DataFrame]:
    """``{"MKT", "INTL", "BOND", "TBILL"}`` close-only bars on the dates every fund has, through ``end_day``."""
    f = {t: load_fund(t, raw_dir, pins) for t in SHA256}
    end = pd.Timestamp(end_day)
    dates = f["SPY"].index  # the intersection starts at the latest first day of the four
    for t in ("VEU", "BND", "BIL"):
        dates = dates.intersection(f[t].index)
    dates = dates[dates <= end]
    vx = f["VXUS"]
    if len(dates.intersection(vx.index)) != len(dates[dates >= vx.index[0]]):
        raise stocks.StockDataError("VXUS: a date missing after its start")
    rets = {t: f[t].loc[dates].pct_change().fillna(0.0) for t in ("SPY", "VEU", "BND", "BIL")}
    vxr = vx.loc[dates[dates >= vx.index[0]]].pct_change()
    intl = rets["VEU"].copy()
    switch = vxr.index[1:]  # VXUS's return from its second row on
    intl.loc[switch] = vxr.loc[switch]
    return {"MKT": stocks.index_bars(rets["SPY"]), "INTL": stocks.index_bars(intl),
            "BOND": stocks.index_bars(rets["BND"]), "TBILL": stocks.index_bars(rets["BIL"])}
