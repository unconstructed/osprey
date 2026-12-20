"""lab/data/factors.py: French's factor portfolios (research/factor-blend-stocks/PLAN.md section 3, M1 and R1 (a)).
Hand-made zips and a fake server only; no network."""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import UTC, datetime

import httpx
import numpy as np
import pandas as pd
import pytest

from lab.data import factors as F
from lab.data import sources, stocks

CLIENT = httpx.Client  # the real class, before any test patches httpx.Client
NOW = lambda: datetime(2026, 12, 20, tzinfo=UTC)  # noqa: E731


def zipped(text: str, name: str = "x.csv", extra: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(name, text)
        if extra:
            zf.writestr("other.csv", "x")
    return buf.getvalue()


def portfolio_text(cols, rows, title="  Average Value Weighted Returns -- Daily", size_line=False) -> str:
    """A 6-portfolio file: notes, the value-weighted block, then an equal-weighted block the reader must not read."""
    head = ["This file was created using the 202610 CRSP database.", "Missing data are indicated by -99.99 or -999.",
            "", title]
    if size_line:
        head.append("                    Small                 Big")
    header = "," + ",".join(cols)
    tail = ["", "  Average Equal Weighted Returns -- Daily", header, "19900702,9,9,9,9,9,9"]
    return "\n".join(head + [header] + rows + tail)


def market_text(rows) -> str:
    return "\n".join(["This file was created using the 202610 database.", ",Mkt-RF,SMB,HML,RF", *rows, "",
                      "Copyright"])


def test_parse_portfolios_by_hand():
    cols = F.COLUMNS[("us", "bm")]
    rows = [
        "19900702,   1.00,   2.00, -99.99,   0.50,   -999,   3.25",
        "19900703,   1.00,   2.00",  # too few fields
        "19900704,   abc,   2.00,   1.00,   0.50,   1.00,   3.25",  # does not read
        "19900705,    nan,   2.00,   1.00,   0.50,   1.00,   3.25",  # not finite
        "19900706,   1.00,   2.00,   1.00,   0.50,   1.00,   -150",  # below -100% and not a missing code
        "19900709,  -0.25,   0.00,   0.10,  -1.00,   2.00,  -2.50",
    ]
    frame, counts = F.parse_portfolios(zipped(portfolio_text(cols, rows)), cols)
    assert counts == {"dropped_bad": 4, "missing_values": 2}
    assert list(frame.columns) == list(cols)
    assert list(frame.index) == [pd.Timestamp("1990-07-02"), pd.Timestamp("1990-07-09")]
    assert frame.iloc[0, 0] == 1.00 / 100.0 and frame.iloc[0, 5] == 3.25 / 100.0
    assert np.isnan(frame.iloc[0, 2]) and np.isnan(frame.iloc[0, 4])
    assert frame.iloc[1].tolist() == [v / 100.0 for v in (-0.25, 0.0, 0.10, -1.0, 2.0, -2.5)]  # not the EW block


def test_a_blank_line_before_the_rows_and_a_block_that_ends_the_file():
    cols = F.COLUMNS[("dev", "bm")]
    text = "\n".join(["  Average Value Weighted Returns -- Daily", "," + ",".join(cols), "", "19900702,1,2,3,4,5,6",
                      "19900703,1,2,3,4,5,7"])
    frame, counts = F.parse_portfolios(zipped(text), cols)
    assert len(frame) == 2 and frame.iloc[1, 5] == 0.07 and counts == {"dropped_bad": 0, "missing_values": 0}


def test_the_size_line_abroad_and_the_us_profitability_title():
    """R1 (a): abroad a 'Small Big' line sits between the title and the header; the US profitability file titles
    its daily value-weighted block 'Monthly'."""
    cols = F.COLUMNS[("dev", "op")]
    frame, _ = F.parse_portfolios(zipped(portfolio_text(cols, ["19901101,1,2,3,4,5,6"], size_line=True)), cols)
    assert frame.iloc[0, 5] == 0.06 and frame.columns[5] == "BIG HiBO" and frame.columns[3] == "BIG LoBO"
    us = F.COLUMNS[("us", "op")]
    text = portfolio_text(us, ["19630701,1,2,3,4,5,6"], title="  Average Value Weighted Returns -- Monthly")
    assert F.parse_portfolios(zipped(text), us)[0].iloc[0, 3] == 0.04


def test_parse_portfolios_refusals():
    cols = F.COLUMNS[("us", "prior")]
    ok = portfolio_text(cols, ["19900702,1,2,3,4,5,6"])
    with pytest.raises(F.FactorDataError, match="not a zip"):
        F.parse_portfolios(b"not a zip", cols)
    with pytest.raises(F.FactorDataError, match="one file"):
        F.parse_portfolios(zipped(ok, extra=True), cols)
    with pytest.raises(F.FactorDataError, match="not 'Value Weighted"):
        F.parse_portfolios(zipped(ok.replace("Weighted Returns", "Weighted Rtns")), cols)
    with pytest.raises(F.FactorDataError, match="not 'Value Weighted"):  # the equal-weighted block first
        F.parse_portfolios(zipped(portfolio_text(cols, [], title="  Average Equal Weighted Returns -- Daily")), cols)
    with pytest.raises(F.FactorDataError, match="no column header"):
        F.parse_portfolios(zipped("notes\n  Average Value Weighted Returns -- Daily\n19900702,1"), cols)
    with pytest.raises(F.FactorDataError, match="pinned"):
        F.parse_portfolios(zipped(ok), F.COLUMNS[("us", "op")])
    with pytest.raises(F.FactorDataError, match="no daily rows"):
        F.parse_portfolios(zipped(portfolio_text(cols, ["19900702,1,2"])), cols)


def test_parse_market_makes_the_missing_codes_missing():
    text = market_text(["19900702, 1.00, 0, 0, 0.02", "19900703, -99.99, 0, 0, 0.02", "19900704, 0.50, 0, 0, -999",
                        "19900705, -0.40, 0, 0, 0.01"])
    frame, counts = F.parse_market(zipped(text))
    assert counts == {"dropped_bad": 0, "missing_values": 2}
    assert frame["mkt"].iloc[0] == 1.00 / 100.0 + 0.02 / 100.0 and frame["rf"].iloc[3] == 0.01 / 100.0
    assert frame.iloc[1:3].isna().all().all()
    assert frame["mkt"].iloc[3] == -0.40 / 100.0 + 0.01 / 100.0


def parsed_market(dates_by_kind: dict, base: float = 1.0) -> dict:
    """kind -> (frame, counts) with the pinned columns; values encode (file, column) so picks can be read back."""
    out = {}
    for kind, dates in dates_by_kind.items():
        idx = pd.DatetimeIndex(dates)
        if kind == "market":
            out[kind] = (pd.DataFrame({"mkt": base, "rf": 0.0001, "mkt_rf": base}, index=idx), {})
        else:
            cols = F.COLUMNS[("us", kind)]
            k = {"bm": 10, "prior": 20, "op": 30}[kind]
            out[kind] = (pd.DataFrame({c: float(k + j) for j, c in enumerate(cols)}, index=idx), {})
    return out


def test_market_table_picks_the_big_thirds_and_leaves_gaps_missing():
    d = ["1990-07-02", "1990-07-03", "1990-07-04"]
    table = F.market_table(parsed_market({"market": d, "bm": d, "prior": d[1:], "op": d}), "us")
    assert tuple(table.columns) == F.TABLE_COLUMNS
    assert table["val"].tolist() == [15.0] * 3 and table["val_lo"].tolist() == [13.0] * 3  # BIG HiBM, BIG LoBM
    assert table["pro"].iloc[0] == 35.0 and table["pro_lo"].iloc[0] == 33.0
    assert np.isnan(table["mom"].iloc[0]) and table["mom"].iloc[1] == 25.0 and table["mom_lo"].iloc[2] == 23.0
    dup = parsed_market({"market": d, "bm": [d[0], d[0], d[1]], "prior": d, "op": d})
    with pytest.raises(F.FactorDataError, match="us bm: dates are not strictly increasing"):
        F.market_table(dup, "us")


@pytest.fixture
def cfg(tmp_path):
    d = tmp_path / "config"
    d.mkdir()
    (d / "splits_stocks.yaml").write_text(
        "deep: {start: 1976-01-01, end: 1992-12-31}\ntrain: {start: 1993-01-01, end: 2014-12-31}\n"
        "validate: {start: 2015-01-01, end: 2019-12-31}\ntest: {start: 2020-01-01, end: latest}\n"
    )
    return d


DAYS = ["19751231", "19760102", "19760105", "20191231", "20200102"]


def server(missing_dev_pro: bool = True):
    """A fake library: every file holds DAYS (two outside the stored range). Abroad, BIG HiBO is always missing."""
    calls = []

    def body(stem: str) -> bytes:
        key = next(k for k, v in F.FILES.items() if v == stem)
        if key[1] == "market":
            return zipped(market_text([f"{d}, 1.00, 0, 0, 0.01" for d in DAYS]))
        cols = F.COLUMNS[key]
        last = "-99.99" if (key == ("dev", "op") and missing_dev_pro) else "6"
        rows = [f"{d},1,2,3,4,5,{last}" for d in DAYS]
        return zipped(portfolio_text(cols, rows, size_line=key == ("dev", "op")))

    def handler(request):
        calls.append(str(request.url))
        stem = request.url.path.rsplit("/", 1)[1].removesuffix("_CSV.zip")
        return httpx.Response(200, content=body(stem))

    return CLIENT(transport=httpx.MockTransport(handler)), calls


def test_build_stores_1976_to_the_cut_and_loads_with_the_guards(tmp_path, cfg):
    client, calls = server()
    snap = F.build(tmp_path / "raw", tmp_path / "cat", client=client, now=NOW, config_dir=cfg)
    assert sorted(calls) == sorted(F.URL.format(s) for s in F.FILES.values())
    for name, entry in snap["raw"].items():
        assert sources.sha256_file(tmp_path / "raw" / name) == entry["sha256"]
    us, dev = snap["checks"]["us"], snap["checks"]["dev"]
    assert (us["rows"], us["first"], us["last"], us["first_full_row"]) == (3, "1976-01-02", "2019-12-31", "1976-01-02")
    assert us["rows_before_start_not_stored"] == 1 and us["rows_after_cut_not_stored"] == 1
    assert us["source_last"] == "2020-01-02" and not any(us["missing"].values())
    assert dev["first_full_row"] is None and dev["missing"]["pro"] == 3
    assert snap["raw"]["Developed_ex_US_6_Portfolios_ME_OP_Daily_CSV.zip"]["counts"]["missing_values"] == 5
    content = "".join(f"{k}:{v['sha256']}\n" for k, v in sorted(snap["stored"].items()))
    assert snap["snapshot_id"] == hashlib.sha256(content.encode()).hexdigest()[:16]
    assert json.loads((tmp_path / "cat" / "SNAPSHOT.json").read_text()) == snap
    assert F.factor_snapshot(tmp_path / "cat") == snap

    table = F.load_factors("us", "2014-12-31 23:00", tmp_path / "cat", cfg)
    assert list(table.index) == list(stocks.close_times(pd.DatetimeIndex(["1976-01-02", "1976-01-05"])))
    assert table["mkt"].iloc[0] == 1.00 / 100.0 + 0.01 / 100.0 and table["val"].iloc[0] == 0.06 and table["mom_lo"].iloc[0] == 0.04
    assert len(F.load_factors("dev", "2019-12-31 23:00", tmp_path / "cat", cfg)) == 3
    with pytest.raises(stocks.TestWindowError):
        F.load_factors("us", "2020-01-02", tmp_path / "cat", cfg)
    with pytest.raises(ValueError, match="market must be one of"):
        F.load_factors("eu", "2014-12-31", tmp_path / "cat", cfg)
    with pytest.raises(FileExistsError):
        F.build(tmp_path / "raw2", tmp_path / "cat", client=server()[0], now=NOW, config_dir=cfg)

    path = tmp_path / "cat" / "us.parquet"
    pd.read_parquet(path).rename(columns={"val": "value"}).to_parquet(path)
    with pytest.raises(F.FactorDataError, match="changed since the snapshot"):
        F.factor_snapshot(tmp_path / "cat")
    with pytest.raises(F.FactorDataError, match="pinned"):
        F.load_factors("us", "2014-12-31", tmp_path / "cat", cfg)
    late = pd.read_parquet(tmp_path / "cat" / "dev.parquet")
    late.index = late.index + pd.Timedelta(days=1)  # 2019-12-31 -> 2020-01-01, inside the test window
    late.to_parquet(tmp_path / "cat" / "dev.parquet")
    with pytest.raises(stocks.TestWindowError, match="inside the stock test window"):
        F.load_factors("dev", "2014-12-31", tmp_path / "cat", cfg)


def test_build_refuses_too_little_data_and_closes_its_own_client(tmp_path, monkeypatch, cfg):
    closed = []

    def handler(request):
        stem = request.url.path.rsplit("/", 1)[1].removesuffix("_CSV.zip")
        key = next(k for k, v in F.FILES.items() if v == stem)
        rows = ["19760102", "20200102"]
        if key[1] == "market":
            return httpx.Response(200, content=zipped(market_text([f"{d}, 1, 0, 0, 0" for d in rows])))
        return httpx.Response(200, content=zipped(portfolio_text(F.COLUMNS[key], [f"{d},1,2,3,4,5,6" for d in rows])))

    class Own(CLIENT):
        def close(self):
            closed.append(True)
            super().close()

    monkeypatch.setattr(F.httpx, "Client", lambda **kw: Own(transport=httpx.MockTransport(handler)))
    with pytest.raises(F.FactorDataError, match="fewer than 2 rows"):
        F.build(tmp_path / "raw", tmp_path / "cat", now=NOW, config_dir=cfg)
    assert closed == [True]


def test_report_and_main(tmp_path, monkeypatch):
    monkeypatch.setattr(F.httpx, "Client", lambda **kw: server()[0])
    assert F.main(["--raw-dir", str(tmp_path / "raw"), "--catalog-dir", str(tmp_path / "cat"),
                   "--report-dir", str(tmp_path / "rep")]) == 0
    snap = json.loads((tmp_path / "cat" / "SNAPSHOT.json").read_text())
    report = next((tmp_path / "rep").glob("*-factors-*.md")).read_text()
    assert snap["snapshot_id"] in report
    assert "| us | 3 | 1976-01-02 | 2019-12-31 | 1976-01-02 | none |" in report  # the real config: 1976 on
    assert "| dev | 3 | 1976-01-02 | 2019-12-31 | None | pro 3 |" in report
    for name, f in snap["raw"].items():
        assert f"| {name} | `{f['sha256']}` |" in report
    assert F.main(["--raw-dir", str(tmp_path / "r2"), "--catalog-dir", str(tmp_path / "c2"), "--report-dir", ""]) == 0
    assert not list(tmp_path.glob("*.md")) and (tmp_path / "c2" / "SNAPSHOT.json").exists()
