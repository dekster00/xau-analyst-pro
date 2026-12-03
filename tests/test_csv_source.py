from datetime import datetime, timezone

import pandas as pd
import pytest

from xau_analyst.core.models import SourceKind, Timeframe
from xau_analyst.core.timezones import ServerTimeModel
from xau_analyst.data.base import DataSourceError
from xau_analyst.data.csv_source import CsvFileSource, read_candle_csv, resample


def utc(*a):
    return int(datetime(*a, tzinfo=timezone.utc).timestamp())


MT5_EXPORT = (
    "<DATE>\t<TIME>\t<OPEN>\t<HIGH>\t<LOW>\t<CLOSE>\t<TICKVOL>\t<VOL>\t<SPREAD>\n"
    "2026.07.01\t00:00:00\t2300.10\t2301.00\t2299.50\t2300.80\t120\t0\t15\n"
    "2026.07.01\t00:01:00\t2300.80\t2302.00\t2300.70\t2301.90\t98\t0\t16\n"
)


def test_reads_mt5_export_and_converts_server_time(tmp_path):
    p = tmp_path / "XAUUSD_M1.csv"
    p.write_text(MT5_EXPORT)
    df, synthetic = read_candle_csv(p, ServerTimeModel("ny_close"))
    assert not synthetic
    assert list(df["time"]) == [utc(2026, 6, 30, 21, 0), utc(2026, 6, 30, 21, 1)]
    assert df["close"].iloc[-1] == 2301.90
    assert df["tick_volume"].iloc[0] == 120


def test_rejects_inconsistent_ohlc(tmp_path):
    p = tmp_path / "XAUUSD_M1.csv"
    p.write_text("time,open,high,low,close\n1,10,9,8,9.5\n")
    with pytest.raises(DataSourceError):
        read_candle_csv(p, ServerTimeModel())


def _m1(start, n, price=100.0):
    t = [start + 60 * i for i in range(n)]
    return pd.DataFrame({"time": t, "open": price, "high": price + 1, "low": price - 1, "close": price, "tick_volume": 1, "spread": 10})


def test_resample_h4_aligns_to_server_midnight():
    m = ServerTimeModel("ny_close")
    start = utc(2026, 6, 30, 21)  # server 00:00 on 1 July
    df = _m1(start, 8 * 60)
    h4 = resample(df, Timeframe.H4, m)
    assert list(h4["time"]) == [start, start + 4 * 3600]
    assert h4["tick_volume"].tolist() == [240, 240]


def test_resample_weekly_starts_sunday_server_time():
    m = ServerTimeModel("fixed", 0)
    mon = utc(2026, 7, 6, 0)  # Monday
    h1 = pd.concat([_m1(mon, 3), _m1(mon + 7 * 86400, 3)], ignore_index=True)
    w = resample(h1, Timeframe.W1, m)
    assert list(w["time"]) == [utc(2026, 7, 5), utc(2026, 7, 12)]  # Sundays


def test_source_marks_synthetic_and_resamples(tmp_path):
    p = tmp_path / "XAUUSD_M1.csv"
    df = _m1(utc(2026, 7, 6, 0), 600)
    with p.open("w") as f:
        f.write("# SYNTHETIC test\n")
        df.to_csv(f, index=False)
    src = CsvFileSource(tmp_path, ServerTimeModel("fixed", 0))
    st = src.connect()
    assert src.kind == SourceKind.SYNTHETIC and st.kind == SourceKind.SYNTHETIC
    assert src.tick("XAUUSD") is None  # never pretends to have live prices
    assert src.symbol_spec("XAUUSD") is None  # specs only from the broker
    h1 = src.bars("XAUUSD", Timeframe.H1, 100)
    assert len(h1) == 10
    older = src.bars("XAUUSD", Timeframe.H1, 3, end_utc=int(h1["time"].iloc[5]))
    assert list(older["time"]) == list(h1["time"].iloc[2:5])


def test_missing_folder_is_reported(tmp_path):
    st = CsvFileSource(tmp_path / "nope").connect()
    assert st.state.value == "ERROR"
