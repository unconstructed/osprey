"""The stock-mixes study's data (research/stock-mixes/PLAN.md section 1; owner, 2026-12-15).

US stocks (``MKT``) and T-bills (``TBILL``) come from :func:`lab.data.stock_exam.exam_bars` (the snapshot's raw French
file, rows through 2019 equal the catalog). Bonds (``BOND``) are a 10-year Treasury fund rebuilt from FRED's daily
DGS10 yield in the snapshot's raw ``fred_DGS10.csv`` (its SHA-256 checked): see :func:`bond_returns`.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from lab.data import sources, stock_exam, stocks

MATURITY_YEARS = 10
COUPONS_PER_YEAR = 2


def par_price(y: float | np.ndarray, coupon: float | np.ndarray) -> np.ndarray:
    """Price (par 1) of a 10-year bond paying ``coupon`` a year in 2 coupons, at yield ``y`` (both fractions)."""
    y = np.asarray(y, dtype=float)
    coupon = np.asarray(coupon, dtype=float)
    k = COUPONS_PER_YEAR
    n = MATURITY_YEARS * k
    disc = (1.0 + y / k) ** (-n)
    with np.errstate(divide="ignore", invalid="ignore"):
        annuity = np.where(y == 0.0, n / k, (1.0 - disc) / y)
    return coupon * annuity + disc


def bond_returns(yield_pct: pd.Series, dates: pd.DatetimeIndex) -> pd.Series:
    """The daily return on ``dates`` (New York dates) of a fund that each day buys a par 10-year bond at the last
    yield known on the previous date y0 and reprices it at the last yield known on the date y1, plus y0 x days / 365
    of interest. ``yield_pct`` (dates as index, percent) must hold a value on or before the first date."""
    dates = pd.DatetimeIndex(dates)
    y = yield_pct.sort_index().reindex(yield_pct.index.union(dates)).ffill().loc[dates].to_numpy(float) / 100.0
    if not np.isfinite(y).all():
        raise stocks.StockDataError("BOND: no yield on or before the first date")
    days = np.diff(dates.to_numpy()).astype("timedelta64[D]").astype(float)
    r = np.zeros(len(dates))
    r[1:] = par_price(y[1:], y[:-1]) - 1.0 + y[:-1] * days / 365.0
    return pd.Series(r, index=dates, name="bond")


def mix_bars(
    end_day: str,
    raw_dir: Path = stocks.DEFAULT_RAW,
    catalog_dir: Path = stocks.DEFAULT_CATALOG,
    config_dir: Path | None = None,
) -> dict[str, pd.DataFrame]:
    """``{"MKT", "BOND", "TBILL"}`` close-only bars from the first window's start through ``end_day``."""
    base = stock_exam.exam_bars(end_day, raw_dir, catalog_dir, config_dir)
    snap = stocks.stock_snapshot(catalog_dir)
    raw_path = Path(raw_dir) / "fred_DGS10.csv"
    raw = raw_path.read_bytes()
    if sources.sha256_bytes(raw) != snap["raw"]["fred_DGS10.csv"]["sha256"]:
        raise stocks.StockDataError(f"{raw_path} is not the snapshot's raw FRED file")
    fred, _ = stocks.parse_fred(raw, "DGS10")
    dates = base["MKT"].index.tz_convert(stocks.CLOSE_TZ).tz_localize(None).normalize()
    r = bond_returns(fred["yield_pct"], dates)
    # the same New York dates give the same close times (stocks.close_times), so BOND lines up with MKT
    return {"MKT": base["MKT"], "BOND": stocks.index_bars(r), "TBILL": base["TBILL"]}


# ---------- international stocks (owner, 2026-12-15: "Test non-US now"; PLAN.md section 7) ----------

INTL_FILE = "developed_ex_us.zip"
INTL_URL = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/Developed_ex_US_3_Factors_Daily_CSV.zip"
INTL_SHA256 = "96f4ea8fa22333718ece91f139e1ba38b372e3d3bd5f3277da30a289d91f8bd3"  # downloaded 2026-12-15
INTL_RAW = stocks.DEFAULT_RAW.parent / "stocks_intl"


def to_us_days(returns: pd.Series, us_dates: pd.DatetimeIndex) -> pd.Series:
    """Daily returns compounded onto ``us_dates``: each US date takes every row after the previous US date through
    itself (a day the US market was shut folds into the next US day); the first US date takes its own row only.
    A US date with no row in its stretch, or rows after the last US date, raise ``StockDataError``."""
    us_dates = pd.DatetimeIndex(us_dates)
    r = returns.loc[returns.index >= us_dates[0]]
    if len(r) and r.index[-1] > us_dates[-1]:
        raise stocks.StockDataError("INTL: rows after the last US date")
    slot = us_dates.searchsorted(r.index, side="left")
    growth = pd.Series(1.0 + r.to_numpy(float)).groupby(slot).prod()
    if len(growth) != len(us_dates) or not (growth.index.to_numpy() == np.arange(len(us_dates))).all():
        raise stocks.StockDataError("INTL: a US date has no international row")
    return pd.Series(growth.to_numpy() - 1.0, index=us_dates, name="intl")


def intl_mix_bars(
    end_day: str,
    raw_dir: Path = stocks.DEFAULT_RAW,
    intl_dir: Path = INTL_RAW,
    catalog_dir: Path = stocks.DEFAULT_CATALOG,
    config_dir: Path | None = None,
) -> dict[str, pd.DataFrame]:
    """``{"MKT", "INTL", "BOND", "TBILL"}`` from the international file's first day through ``end_day``: MKT, BOND and
    TBILL as :func:`mix_bars` (cut to the same span), INTL from French's developed ex-US market (Mkt-RF + RF, in
    US dollars), its file's SHA-256 pinned (:data:`INTL_SHA256`)."""
    us = mix_bars(end_day, raw_dir, catalog_dir, config_dir)
    raw = (Path(intl_dir) / INTL_FILE).read_bytes()
    if sources.sha256_bytes(raw) != INTL_SHA256:
        raise stocks.StockDataError(f"{INTL_FILE} is not the pinned international file")
    intl, _ = stocks.parse_french(raw)
    end = pd.Timestamp(end_day)
    intl = intl.loc[intl.index <= end, "mkt"]
    dates = us["MKT"].index.tz_convert(stocks.CLOSE_TZ).tz_localize(None).normalize()
    keep = dates >= intl.index[0]
    first = int(np.argmax(keep))
    r = to_us_days(intl, dates[first:])
    out = {"MKT": us["MKT"].iloc[first:]}
    out["INTL"] = stocks.index_bars(r)
    out["BOND"], out["TBILL"] = us["BOND"].iloc[first:], us["TBILL"].iloc[first:]
    return out
