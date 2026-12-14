"""lab/data/stocks.py: French and FRED stock data (fake server only, no network)."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import UTC, datetime

import httpx
import numpy as np
import pandas as pd
import pytest

from lab.data import sources, stocks
from lab.runner.interface import validate_bars

CLIENT = httpx.Client  # the real class, before any test patches httpx.Client


def french_zip(lines: list[str], extra_member: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("F-F_Research_Data_Factors_daily.csv", "\n".join(lines))
        if extra_member:
            zf.writestr("other.csv", "x")
    return buf.getvalue()


FRENCH_LINES = [
    "This file was created by using the CRSP database.",
    "",
    ",Mkt-RF,SMB,HML,RF",
    "19260701,    0.09,   -0.23,   -0.28,    0.01",
    "19260702,    0.45,   -0.34,   -0.03,    0.01",
    "19260703,    1.00,    0.00,    0.00,    0.01",  # a Saturday (1926)
    "19260706,    abc,    0.29,   -0.38,    0.01",  # bad value
    "19260707,    0.17,    0.29",  # too few fields
    "19260708,    nan,    0.29,   -0.38,    0.01",  # not finite
    "19260709,   -0.50,    0.10,    0.10,    0.02",
    "19991231,    1.00,    0.00,    0.00,    0.02",
    "20191231,    0.30,    0.00,    0.00,    0.01",
    "20200102,    9.00,    0.00,    0.00,    0.01",  # test window: never stored
    "",
    "Copyright Fama and French",
    "19200101, 1, 1, 1, 1",  # after the block: never read
]


def fred_csv(series: str, rows: list[str]) -> bytes:
    return ("\n".join([f"observation_date,{series}", *rows]) + "\n").encode()


FRED_ROWS = ["1962-01-02,4.06", "1962-01-03,.", "1962-01-04,", "1962-01-05,4.10,9", "1962-01-08,x",
             "2019-12-30,1.90", "2019-12-31,1.92", "2020-01-02,1.88"]


def server(fail: dict | None = None):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if fail and request.url.host in fail:
            return httpx.Response(fail[request.url.host])
        if request.url.host == "mba.tuck.dartmouth.edu":
            return httpx.Response(200, content=french_zip(FRENCH_LINES))
        series = request.url.params["id"]
        return httpx.Response(200, content=fred_csv(series, FRED_ROWS))

    return CLIENT(transport=httpx.MockTransport(handler)), calls


NOW = lambda: datetime(2026, 12, 14, tzinfo=UTC)  # noqa: E731


@pytest.fixture
def cfg(tmp_path):
    """A config with the 1926 start the fake files need (the real one starts 1976 since 2026-12-14)."""
    d = tmp_path / "config"
    d.mkdir()
    (d / "splits_stocks.yaml").write_text(
        "deep: {start: 1926-07-01, end: 1992-12-31}\ntrain: {start: 1993-01-01, end: 2014-12-31}\n"
        "validate: {start: 2015-01-01, end: 2019-12-31}\ntest: {start: 2020-01-01, end: latest}\n"
    )
    return d


def test_parse_french_by_hand():
    frame, drops = stocks.parse_french(french_zip(FRENCH_LINES))
    assert drops == {"dropped_bad": 3}
    assert list(frame.columns) == ["mkt", "rf", "mkt_rf"]
    assert len(frame) == 7
    assert frame.loc["1926-07-01", "mkt_rf"] == 0.0009
    assert frame.loc["1926-07-01", "rf"] == 0.0001
    assert frame.loc["1926-07-01", "mkt"] == 0.0009 + 0.0001
    assert frame.loc["1926-07-09", "mkt"] == -0.005 + 0.0002
    assert pd.Timestamp("1920-01-01") not in frame.index


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (b"not a zip", "not a zip"),
        (french_zip(FRENCH_LINES, extra_member=True), "one file"),
        (french_zip(["no header", "19260701, 1, 1, 1, 1"]), "no ',Mkt-RF"),
        (french_zip([",Mkt-RF,SMB,HML", "19260701, 1, 1, 1"]), "header is not as expected"),
        (french_zip([",Mkt-RF,SMB,HML,RF", "", "text"]), "no daily rows"),
    ],
)
def test_parse_french_refuses(raw, message):
    with pytest.raises(stocks.StockDataError, match=message):
        stocks.parse_french(raw)


def test_parse_fred_by_hand_and_refusals():
    frame, drops = stocks.parse_fred(fred_csv("DGS10", FRED_ROWS), "DGS10")
    assert drops == {"dropped_missing": 2, "dropped_bad": 2}
    assert frame["yield_pct"].tolist() == [4.06, 1.90, 1.92, 1.88]
    with pytest.raises(stocks.StockDataError, match="header"):
        stocks.parse_fred(fred_csv("DGS5", FRED_ROWS), "DGS10")
    with pytest.raises(stocks.StockDataError, match="header"):
        stocks.parse_fred(b"", "DGS10")
    with pytest.raises(stocks.StockDataError, match="no rows"):
        stocks.parse_fred(fred_csv("DGS10", ["1962-01-03,."]), "DGS10")


def frame_on(dates, values=None):
    idx = pd.DatetimeIndex(pd.to_datetime(dates))
    return pd.DataFrame({"r": values if values is not None else [0.0] * len(idx)}, index=idx)


def test_quality_by_hand():
    q = stocks.quality(
        frame_on(["1950-01-06", "1950-01-07", "1950-01-09", "1950-01-16", "1950-01-17"],
                 [0.01, -0.16, 0.151, -0.15, 0.15]),
        ("r",),
    )
    assert q["rows"] == 5 and q["saturdays"] == 1
    assert q["first"] == "1950-01-06" and q["last"] == "1950-01-17"
    assert q["gaps"] == [{"after": "1950-01-09", "next": "1950-01-16", "days": 7}]  # 4 days is not listed
    assert q["r_flagged"] == [{"date": "1950-01-07", "ret": -0.16}, {"date": "1950-01-09", "ret": 0.151}]
    assert q["r_negative"] == 2  # exactly -0.15 is negative but not flagged
    assert stocks.quality(frame_on(["2019-12-27", "2019-12-31"]))["gaps"] == []  # 4 days, a long weekend


@pytest.mark.parametrize(
    ("dates", "message"),
    [
        (["1950-01-06", "1950-01-06"], "strictly increasing"),
        (["1950-01-09", "1950-01-06"], "strictly increasing"),
        (["1950-01-06", "1950-01-08"], "Sundays"),
        (["1953-01-02", "1953-01-03"], "Saturdays after 1952"),
    ],
)
def test_quality_refuses(dates, message):
    with pytest.raises(stocks.StockDataError, match=message):
        stocks.quality(frame_on(dates))


def test_close_times_are_4pm_new_york_in_utc():
    idx = stocks.close_times(pd.DatetimeIndex(["2019-01-02", "2019-07-01", "1926-07-01"]))
    assert list(idx) == [pd.Timestamp("2019-01-02 21:00", tz="UTC"), pd.Timestamp("2019-07-01 20:00", tz="UTC"),
                         pd.Timestamp("1926-07-01 20:00", tz="UTC")]  # New York kept summer time in 1926
    assert idx.name == "ts" and str(idx.dtype) == "datetime64[us, UTC]"


def test_index_bars_by_hand():
    r = pd.Series([0.1, -0.5, 0.2], index=pd.DatetimeIndex(["2019-01-02", "2019-01-03", "2019-01-04"]))
    bars = stocks.index_bars(r)
    validate_bars(bars)
    np.testing.assert_allclose(bars["close"], [110.0, 55.0, 66.0], rtol=1e-15)
    assert (bars["open"] == bars["close"]).all() and (bars["high"] == bars["low"]).all()
    assert (bars["volume"] == 0).all()
    with pytest.raises(stocks.StockDataError, match="finite and positive"):
        stocks.index_bars(pd.Series([-1.0], index=pd.DatetimeIndex(["2019-01-02"])))


def test_check_url_and_fetch():
    for bad, message in [
        ("http://fred.stlouisfed.org/x", "https"),
        ("https://u:p@fred.stlouisfed.org/x", "credentials"),
        ("https://example.com/x", "allow-list"),
        ("https://fred.stlouisfed.org:8443/x", "allow-list"),
    ]:
        with pytest.raises(sources.DisallowedHostError, match=message):
            stocks.check_url(bad)
    no_wait = sources.Retry(max_retries=2, sleep=lambda s: None)
    seq = iter([httpx.ConnectError("x"), httpx.Response(503), httpx.Response(200, content=b"ok")])

    def handler(request):
        item = next(seq)
        if isinstance(item, Exception):
            raise item
        return item

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert stocks.fetch(client, stocks.FRED_URL, retry=no_wait) == b"ok"
    always = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    with pytest.raises(sources.DownloadError, match="retries exhausted"):
        stocks.fetch(always, stocks.FRED_URL, retry=no_wait)
    missing = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    with pytest.raises(sources.DownloadError, match="HTTP 404"):
        stocks.fetch(missing, stocks.FRED_URL, retry=no_wait)
    big = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"x" * 11)))
    old = stocks.MAX_BYTES
    try:
        stocks.MAX_BYTES = 10
        with pytest.raises(sources.DownloadError, match="over 10 bytes"):
            stocks.fetch(big, stocks.FRED_URL, retry=no_wait)
    finally:
        stocks.MAX_BYTES = old


def test_build_stores_nothing_from_the_test_window(tmp_path, cfg):
    client, calls = server()
    snap = stocks.build(tmp_path / "raw", tmp_path / "cat", client=client, now=NOW, config_dir=cfg)
    assert calls[0] == stocks.FRENCH_URL and len(calls) == 1 + len(stocks.FRED_SERIES)
    cut = pd.Timestamp("2020-01-01", tz="UTC")
    assert snap["cut"] == str(cut)
    for rel in snap["stored"]:
        frame = pd.read_parquet(tmp_path / "cat" / rel)
        assert frame.index[-1] < cut
    french = snap["checks"]["french_daily"]
    assert french["rows"] == 6 and french["rows_after_cut_not_stored"] == 1 and french["source_last"] == "2020-01-02"
    assert snap["checks"]["fred_DTB3"]["rows"] == 3
    # raw files and their hashes
    for name, entry in snap["raw"].items():
        assert sources.sha256_file(tmp_path / "raw" / name) == entry["sha256"]
    # the snapshot id is the rule's
    lines = "".join(f"{k}:{v['sha256']}\n" for k, v in sorted(snap["stored"].items()))
    import hashlib

    assert snap["snapshot_id"] == hashlib.sha256(lines.encode()).hexdigest()[:16]
    assert stocks.stock_snapshot(tmp_path / "cat") == snap
    # the bars compound the market's total return
    bars = stocks.load_stock_bars("MKT", "2020-01-01", tmp_path / "cat")
    validate_bars(bars)
    expected = 100.0 * np.cumprod(1 + np.array([0.0010, 0.0046, 0.0101, -0.0048, 0.0102, 0.0031]))
    np.testing.assert_allclose(bars["close"], expected, rtol=1e-12)
    tbill = stocks.load_stock_bars("TBILL", "2020-01-01", tmp_path / "cat")
    np.testing.assert_allclose(tbill["close"].iloc[-1], 100 * 1.0001**4 * 1.0002**2, rtol=1e-12)
    with pytest.raises(FileExistsError):
        stocks.build(tmp_path / "raw", tmp_path / "cat", client=server()[0], now=NOW, config_dir=cfg)


def test_build_refuses_too_little_data_and_closes_its_own_client(tmp_path, monkeypatch, cfg):
    lines = [",Mkt-RF,SMB,HML,RF", "20191231, 1, 0, 0, 0", "20200102, 1, 0, 0, 0"]
    monkeypatch.setattr(stocks, "FRENCH_URL", stocks.FRENCH_URL)

    def handler(request):
        if request.url.host == "mba.tuck.dartmouth.edu":
            return httpx.Response(200, content=french_zip(lines))
        return httpx.Response(200, content=fred_csv(request.url.params["id"], FRED_ROWS))

    closed = []

    class Own(CLIENT):
        def close(self):
            closed.append(True)
            super().close()

    monkeypatch.setattr(stocks.httpx, "Client", lambda **kw: Own(transport=httpx.MockTransport(handler)))
    with pytest.raises(stocks.StockDataError, match="fewer than 2 rows"):
        stocks.build(tmp_path / "raw", tmp_path / "cat", now=NOW, config_dir=cfg)
    assert closed == [True]


def built(tmp_path, cfg):
    stocks.build(tmp_path / "raw", tmp_path / "cat", client=server()[0], now=NOW, config_dir=cfg)
    return tmp_path / "cat"


def test_loaders_refuse_the_test_window(tmp_path, cfg):
    cat = built(tmp_path, cfg)
    for bad in (None, "2020-01-02", pd.Timestamp("2020-01-01 00:00:01", tz="UTC"),
                pd.Timestamp("2019-12-31 20:00", tz="America/New_York")):
        with pytest.raises(stocks.TestWindowError):
            stocks.load_stock_bars("MKT", bad, cat)
        with pytest.raises(stocks.TestWindowError):
            stocks.load_table("french_daily", bad, cat)
    assert len(stocks.load_table("french_daily", "2020-01-01", cat)) == 6
    assert len(stocks.load_table("fred_DGS10", "1999-12-31", cat)) == 1
    assert len(stocks.load_stock_bars("TBILL", pd.Timestamp("1926-07-02 21:00", tz="UTC"), cat)) == 2
    with pytest.raises(ValueError, match="asset must be"):
        stocks.load_stock_bars("SPY", "2019-12-31", cat)
    with pytest.raises(ValueError, match="unknown table"):
        stocks.load_table("fred_X", "2019-12-31", cat)
    # a stored row inside the test window is refused whatever the end
    frame = pd.read_parquet(cat / "bars" / "MKT.parquet")
    frame.index = frame.index + pd.Timedelta(days=365 * 94)
    frame.to_parquet(cat / "bars" / "MKT.parquet")
    with pytest.raises(stocks.TestWindowError, match="holds rows"):
        stocks.load_stock_bars("MKT", "1999-12-31", cat)
    with pytest.raises(stocks.StockDataError, match="changed since"):
        stocks.stock_snapshot(cat)


def test_the_cut_follows_config_dir(tmp_path):
    (tmp_path / "splits_stocks.yaml").write_text(
        "train: {start: 1993-01-01, end: 1999-12-31}\nvalidate: {start: 2000-01-01, end: 2000-06-30}\n"
        "test: {start: 2000-07-01, end: latest}\n"
    )
    assert stocks.stock_cut(tmp_path) == pd.Timestamp("2000-07-01", tz="UTC")
    assert stocks.splits_stocks(tmp_path)["test"][1] is None
    real = stocks.splits_stocks()
    assert real["deep"][0] == pd.Timestamp("1976-01-01", tz="UTC")  # owner, 2026-12-14: the last 50 years
    assert real["train"] == (pd.Timestamp("1993-01-01", tz="UTC"), pd.Timestamp("2014-12-31", tz="UTC"))
    assert stocks.stock_cut() == pd.Timestamp("2020-01-01", tz="UTC")


def test_report_and_main(tmp_path, monkeypatch):
    monkeypatch.setattr(stocks.httpx, "Client", lambda **kw: server()[0])
    assert stocks.main(["--raw-dir", str(tmp_path / "raw"), "--catalog-dir", str(tmp_path / "cat"),
                        "--report-dir", str(tmp_path / "rep")]) == 0
    snap = json.loads((tmp_path / "cat" / "SNAPSHOT.json").read_text())
    report = next((tmp_path / "rep").glob("*-stocks-*.md")).read_text()
    assert snap["snapshot_id"] in report and "test-window rows are in the raw files" in report
    assert "- mkt 1926-07-03: " not in report
    assert "| french_daily | 2 |" in report and "| fred_DGS10 | 2 |" in report  # the real config: 1976 on
    for rel in snap["stored"]:
        assert rel in report
    assert stocks.main(["--raw-dir", str(tmp_path / "r2"), "--catalog-dir", str(tmp_path / "c2"),
                        "--report-dir", ""]) == 0
    assert not list(tmp_path.glob("*.md"))


def test_report_lists_gaps_and_flagged_days():
    snap = {"snapshot_id": "abc", "built_at": "x", "cut": "y", "raw": {}, "stored": {},
            "checks": {"t": {"rows": 2, "first": "a", "last": "b", "dropped_bad": 1,
                             "gaps": [{"after": "1933-03-03", "next": "1933-03-15", "days": 12}],
                             "mkt_flagged": [{"date": "1987-10-19", "ret": -0.1741}], "mkt_negative": 1},
                       "u": {"rows": 2, "first": "a", "last": "b", "gaps": []}}}
    text = stocks.render_report(snap)
    assert "- 1933-03-03 -> 1933-03-15 (12 days)" in text
    assert "- mkt 1987-10-19: -0.1741" in text
    assert "| t | 2 | a | b | 1 | 1 | 1 |" in text and "| u | 2 | a | b | 0 | 0 | 0 |" in text
    assert "## u:" not in text


def test_the_real_config_stores_nothing_before_1976(tmp_path):
    """Owner, 2026-12-14: the stock studies use 1976 on; the fake files' 1926 rows are counted, never stored."""
    snap = stocks.build(tmp_path / "raw", tmp_path / "cat", client=server()[0], now=NOW)
    french = snap["checks"]["french_daily"]
    assert french["first"] == "1999-12-31" and french["rows_before_start_not_stored"] == 4
    assert french["rows"] == 2
    bars = stocks.load_stock_bars("MKT", "2020-01-01", tmp_path / "cat")
    np.testing.assert_allclose(bars["close"], [100 * 1.0102, 100 * 1.0102 * 1.0031], rtol=1e-12)
