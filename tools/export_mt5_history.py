"""Export real XAUUSD history from your MT5 terminal to CSV (Windows only).

Files are written in the app's canonical format (UTC epoch seconds) and can be
used with the app's Offline source, for replay or for tests.

Usage (MT5 terminal running and logged in):
    python tools/export_mt5_history.py C:\\xau_data --symbol XAUUSD --bars 50000
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from xau_analyst.core.models import ConnectionState, Timeframe  # noqa: E402
from xau_analyst.data.mt5_source import MT5Source  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--symbol", default="XAUUSD")
    ap.add_argument("--bars", type=int, default=50000)
    ap.add_argument("--terminal", default="")
    a = ap.parse_args()
    src = MT5Source(a.terminal, "auto")
    st = src.connect()
    if st.state != ConnectionState.CONNECTED:
        sys.exit(f"MT5 not connected: {st.message}")
    src.ensure_symbol(a.symbol)
    src.tick(a.symbol)  # lets the source detect the server time zone from a fresh tick
    print("Server time model:", src.server_time_model.describe())
    a.out.mkdir(parents=True, exist_ok=True)
    for tf in Timeframe.ordered():
        df = src.bars(a.symbol, tf, a.bars)
        path = a.out / f"{a.symbol}_{tf.value}.csv"
        df.to_csv(path, index=False)
        print(f"{tf.value}: {len(df)} bars -> {path}")
    src.disconnect()


if __name__ == "__main__":
    main()
