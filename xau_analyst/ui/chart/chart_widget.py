"""Qt widget hosting the Lightweight Charts page, plus the Python<->JS bridge."""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pandas as pd
from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView

log = logging.getLogger(__name__)
WEB_DIR = Path(__file__).parent / "web"


class ChartBridge(QObject):
    """Receives events from chart.js (all payloads are strings)."""

    pageReady = Signal()
    drawingSaved = Signal(dict)
    drawingDeleted = Signal(str)
    historyRequested = Signal(int)  # oldest display time currently loaded
    toolChangedSig = Signal(str)
    selectionChangedSig = Signal(str)

    @Slot(str)
    def ready(self, _: str) -> None:
        self.pageReady.emit()

    @Slot(str)
    def saveDrawing(self, payload: str) -> None:
        try:
            self.drawingSaved.emit(json.loads(payload))
        except (ValueError, TypeError) as e:
            log.warning("Bad drawing payload from chart: %s", e)

    @Slot(str)
    def deleteDrawing(self, drawing_id: str) -> None:
        self.drawingDeleted.emit(drawing_id)

    @Slot(str)
    def requestHistory(self, oldest: str) -> None:
        try:
            self.historyRequested.emit(int(float(oldest)))
        except ValueError:
            pass

    @Slot(str)
    def toolChanged(self, tool: str) -> None:  # noqa: N802 - name used by JS
        self.toolChangedSig.emit(tool)

    @Slot(str)
    def selectionChanged(self, drawing_id: str) -> None:  # noqa: N802
        self.selectionChangedSig.emit(drawing_id)

    @Slot(str)
    def jsError(self, msg: str) -> None:  # noqa: N802
        log.error("Chart JS error: %s", msg)


class _Page(QWebEnginePage):
    def javaScriptConsoleMessage(self, level, message, line, source):  # noqa: N802
        log.debug("JS console [%s] %s:%s %s", level, source, line, message)


class ChartWidget(QWebEngineView):
    """One chart. `display_offset_s` shifts UTC to display time (Thailand = +25200)."""

    def __init__(self, display_offset_s: int = 7 * 3600, parent=None):
        super().__init__(parent)
        self.display_offset_s = display_offset_s
        self.is_ready = False
        self._pending: list[str] = []
        self.setPage(_Page(self))
        self.bridge = ChartBridge()
        self.channel = QWebChannel(self.page())
        self.channel.registerObject("bridge", self.bridge)
        self.page().setWebChannel(self.channel)
        self.bridge.pageReady.connect(self._on_ready)
        self.setContextMenuPolicy(self.contextMenuPolicy().NoContextMenu)
        self.load(QUrl.fromLocalFile(str(WEB_DIR / "chart.html")))

    # -- plumbing -----------------------------------------------------------
    def _on_ready(self) -> None:
        self.is_ready = True
        for js in self._pending:
            self.page().runJavaScript(js)
        self._pending.clear()

    def call(self, fn: str, *args) -> None:
        js = f"window.App && App.{fn}({', '.join(json.dumps(a) for a in args)});"
        if self.is_ready:
            self.page().runJavaScript(js)
        else:
            self._pending.append(js)

    # -- conversions --------------------------------------------------------
    def bars_payload(self, df: pd.DataFrame) -> list[dict]:
        off = self.display_offset_s
        return [
            {"time": int(t) + off, "open": float(o), "high": float(h), "low": float(lo), "close": float(c), "tick_volume": int(v)}
            for t, o, h, lo, c, v in df[["time", "open", "high", "low", "close", "tick_volume"]].itertuples(index=False, name=None)
        ]

    def to_utc(self, display_ts: int) -> int:
        return int(display_ts) - self.display_offset_s

    def drawing_to_display(self, d: dict) -> dict:
        return {**d, "points": [{"time": p["time"] + self.display_offset_s, "price": p["price"]} for p in d["points"]]}

    def drawing_to_utc(self, d: dict) -> dict:
        return {**d, "points": [{"time": self.to_utc(p["time"]), "price": p["price"]} for p in d.get("points", [])]}

    # -- API ------------------------------------------------------------------
    def set_data(self, symbol: str, tf_name: str, tf_seconds: int, digits: int, df: pd.DataFrame, empty_message: str = "") -> None:
        self.call("setData", {"symbol": symbol, "tf": tf_name, "tfSeconds": tf_seconds, "digits": digits, "bars": self.bars_payload(df), "emptyMessage": empty_message})

    def prepend_history(self, df: pd.DataFrame) -> None:
        self.call("prependHistory", {"bars": self.bars_payload(df)})

    def update_bar(self, row: dict) -> None:
        self.call("updateBar", {**row, "time": int(row["time"]) + self.display_offset_s})

    def set_quote(self, bid: float | None, ask: float | None) -> None:
        self.call("setQuote", {"bid": bid, "ask": ask})

    def set_drawings(self, drawings: list[dict]) -> None:
        self.call("setDrawings", [self.drawing_to_display(d) for d in drawings])

    def set_tool(self, tool: str) -> None:
        self.call("setTool", tool)

    def set_chart_type(self, t: str) -> None:
        self.call("setChartType", t)

    def set_banner(self, kind: str, text: str) -> None:
        self.call("setBanner", kind, text)

