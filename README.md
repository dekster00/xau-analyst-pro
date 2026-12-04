# XAU Analyst Pro

Personal XAUUSD analysis and alerting workstation. **Analysis only: it never places trades.**

Status: **Phase 1 (core application)**. See `docs/ARCHITECTURE.md` for the roadmap.

## What Phase 1 does
- Dark, TradingView-style desktop app (PySide6 + Lightweight Charts, bundled offline).
- Live XAUUSD from your MetaTrader 5 terminal: candles, bid/ask, spread, broker contract specs.
- 8 timeframes (M1, M5, M15, M30, H1, H4, D1, W1), switch with toolbar or Alt+1 to Alt+8.
- Zoom, scroll, crosshair with OHLC legend, auto-loads older history when you scroll left, End = latest candle.
- Chart types: candles, bars, line, area.
- Drawing tools: horizontal line, trendline, rectangle, Fibonacci (0 / .236 / .382 / .5 / .618 / .705 / .786 / 1),
  text, price marker. Click to select, drag to move or drag a handle to edit, Del to delete, double-click
  text to edit. Drawings are saved locally per symbol.
- Connection status, broker server clock and Thailand clock (GMT+7), data quality checks.
- Offline mode reads CSV files (e.g. exported from MT5) and is clearly labelled OFFLINE.

## Run on Windows with MT5
1. Install Python 3.14 (python.org, tick "Add to PATH"). Python 3.15 is not supported yet by the MetaTrader5 package.
2. Open MetaTrader 5 and log in to your broker. In Tools > Options > Charts set "Max bars in chart" high
   (e.g. 100000) so enough history is available.
3. In this folder:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   python -m xau_analyst
   ```
4. In Settings, set "Broker gold symbol" to your broker's exact name (XAUUSD, XAUUSD.m, GOLD, …).

Data, settings and logs live in `%APPDATA%\XAUAnalystPro\`.

## Offline / development mode (any OS)
- Export real history from MT5: `python tools/export_mt5_history.py C:\xau_data --symbol XAUUSD`
- Or generate SYNTHETIC test candles (not market data): `python tools/make_synthetic_data.py sample_data/synthetic`
- Settings > Data source > Offline CSV folder.

## Tests
```
pip install -r requirements-dev.txt
python -m pytest
```
