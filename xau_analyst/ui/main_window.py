"""Main application window."""
from __future__ import annotations

import logging
import time
from datetime import timezone

from PySide6.QtCore import QThread, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QComboBox,
    QDockWidget,
    QLabel,
    QMainWindow,
    QMessageBox,
    QSizePolicy,
    QToolBar,
    QToolButton,
    QWidget,
)

from xau_analyst.config import APP_NAME, APP_VERSION, Settings
from xau_analyst.core.models import ConnectionState, SourceKind, SourceStatus, Timeframe
from xau_analyst.core.timezones import BANGKOK, fmt_time
from xau_analyst.storage.db import Database
from xau_analyst.ui.chart.chart_widget import ChartWidget
from xau_analyst.ui.data_worker import DataWorker
from xau_analyst.ui.panels.market_panel import MarketPanel
from xau_analyst.ui.settings_dialog import SettingsDialog

log = logging.getLogger(__name__)

DRAW_TOOLS = [
    ("cursor", "Cursor", "Select, move and edit drawings (Esc)"),
    ("hline", "H-Line", "Horizontal line"),
    ("trendline", "Trend", "Trendline (2 clicks)"),
    ("rect", "Rect", "Rectangle zone (2 clicks)"),
    ("fib", "Fib", "Fibonacci retracement 0 / .236 / .382 / .5 / .618 / .705 / .786 / 1 (2 clicks)"),
    ("text", "Text", "Text annotation (double-click to edit)"),
    ("marker", "Price", "Price level marker"),
]


class MainWindow(QMainWindow):
    requestStart = Signal(object)
    requestLoad = Signal(str, str, int)
    requestHistory = Signal(str, str, int, int)
    requestStop = Signal()

    def __init__(self, db: Database):
        super().__init__()
        self.db = db
        self.settings = Settings.from_dict(db.get_setting("app", {}) or {})
        self.tf = Timeframe(self.settings.timeframe)
        self.status = SourceStatus(SourceKind.OFFLINE_FILE, ConnectionState.DISCONNECTED)
        self.digits = 2
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.resize(1500, 900)

        self.chart = ChartWidget()
        self.setCentralWidget(self.chart)
        self.panel = MarketPanel()
        dock = QDockWidget("Analyst", self)
        dock.setObjectName("analyst_dock")
        dock.setWidget(self.panel)
        dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetMovable | QDockWidget.DockWidgetFeature.DockWidgetClosable)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self.analyst_dock = dock

        self._build_toolbars()
        self._wire_chart()
        self._start_worker()

        self._clock = QTimer(self)
        self._clock.timeout.connect(self._tick_clock)
        self._clock.start(1000)
        self._tick_clock()

    # ------------------------------------------------------------------ UI
    def _build_toolbars(self) -> None:
        tb = QToolBar("Main")
        tb.setObjectName("main_toolbar")
        tb.setMovable(False)
        self.addToolBar(tb)

        logo = QLabel("  XAU ANALYST PRO  ")
        logo.setStyleSheet("font-weight:700; color:#f0b90b; letter-spacing:1px")
        tb.addWidget(logo)

        self.symbol_box = QComboBox()
        self.symbol_box.setEditable(True)
        self.symbol_box.addItem(self.settings.symbol)
        self.symbol_box.setToolTip("Symbol (your broker's name for gold)")
        self.symbol_box.setMinimumWidth(110)
        self.symbol_box.activated.connect(lambda _: self._symbol_changed())
        tb.addWidget(self.symbol_box)
        tb.addSeparator()

        self.tf_group = QActionGroup(self)
        self.tf_group.setExclusive(True)
        for i, tf in enumerate(Timeframe.ordered()):
            act = QAction(tf.value, self, checkable=True)
            act.setData(tf.value)
            act.setShortcut(QKeySequence(f"Alt+{i + 1}"))
            act.setToolTip(f"{tf.value} (Alt+{i + 1})")
            if tf == self.tf:
                act.setChecked(True)
            self.tf_group.addAction(act)
            tb.addAction(act)
        self.tf_group.triggered.connect(lambda a: self.set_timeframe(Timeframe(a.data())))
        tb.addSeparator()

        self.type_box = QComboBox()
        for label, val in (("Candles", "candles"), ("Bars", "bars"), ("Line", "line"), ("Area", "area")):
            self.type_box.addItem(label, val)
        self.type_box.setCurrentIndex(max(0, self.type_box.findData(self.settings.chart_type)))
        self.type_box.currentIndexChanged.connect(self._chart_type_changed)
        self.type_box.setToolTip("Chart type")
        tb.addWidget(self.type_box)

        ind = QToolButton()
        ind.setText("Indicators")
        ind.setEnabled(False)
        ind.setToolTip("Indicator manager: Phase 2")
        tb.addWidget(ind)

        self.layout_box = QComboBox()
        self.layout_box.addItem("1 chart")
        self.layout_box.setToolTip("Multi-chart layouts: Phase 2")
        tb.addWidget(self.layout_box)
        tb.addSeparator()

        latest = QAction("⇥ Latest", self)
        latest.setToolTip("Scroll to the latest candle (End)")
        latest.setShortcut(QKeySequence("End"))
        latest.triggered.connect(lambda: self.chart.call("scrollToLatest"))
        tb.addAction(latest)
        reset = QAction("Reset zoom", self)
        reset.triggered.connect(lambda: self.chart.call("resetZoom"))
        tb.addAction(reset)
        settings = QAction("⚙ Settings", self)
        settings.triggered.connect(self.open_settings)
        tb.addAction(settings)
        about = QAction("About", self)
        about.triggered.connect(self.show_about)
        tb.addAction(about)

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)
        self.conn_label = QLabel()
        tb.addWidget(self.conn_label)
        self.clock_label = QLabel()
        self.clock_label.setStyleSheet("color:#b2b5be; padding:0 8px")
        tb.addWidget(self.clock_label)

        # drawing toolbar on the left, like TradingView
        dt = QToolBar("Drawing")
        dt.setObjectName("draw_toolbar")
        dt.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, dt)
        self.tool_group = QActionGroup(self)
        self.tool_actions: dict[str, QAction] = {}
        for key, label, tip in DRAW_TOOLS:
            a = QAction(label, self, checkable=True)
            a.setToolTip(tip)
            a.setData(key)
            self.tool_group.addAction(a)
            dt.addAction(a)
            self.tool_actions[key] = a
        self.tool_actions["cursor"].setChecked(True)
        self.tool_group.triggered.connect(lambda a: self.chart.set_tool(a.data()))
        dt.addSeparator()
        self.delete_action = QAction("Delete", self)
        self.delete_action.setToolTip("Delete selected drawing (Del)")
        self.delete_action.setEnabled(False)
        self.delete_action.triggered.connect(lambda: self.chart.call("deleteSelected"))
        dt.addAction(self.delete_action)
        clear = QAction("Clear all", self)
        clear.setToolTip("Delete all drawings on this symbol")
        clear.triggered.connect(self._clear_drawings)
        dt.addAction(clear)

    def _wire_chart(self) -> None:
        b = self.chart.bridge
        b.pageReady.connect(self._on_chart_ready)
        b.drawingSaved.connect(self._save_drawing)
        b.drawingDeleted.connect(self.db.delete_drawing)
        b.historyRequested.connect(self._on_history_requested)
        b.toolChangedSig.connect(lambda t: self.tool_actions.get(t) and self.tool_actions[t].setChecked(True))
        b.selectionChangedSig.connect(lambda i: self.delete_action.setEnabled(bool(i)))

    def _on_chart_ready(self) -> None:
        self.chart.set_chart_type(self.settings.chart_type)
        self._reload()

    # ---------------------------------------------------------------- worker
    def _start_worker(self) -> None:
        self.thread = QThread(self)
        self.worker = DataWorker(self.db)
        self.worker.moveToThread(self.thread)
        self.requestStart.connect(self.worker.start)
        self.requestLoad.connect(self.worker.load)
        self.requestHistory.connect(self.worker.load_history)
        self.requestStop.connect(self.worker.stop)
        self.worker.statusChanged.connect(self._on_status)
        self.worker.barsLoaded.connect(self._on_bars)
        self.worker.historyLoaded.connect(self._on_history)
        self.worker.barUpdated.connect(self._on_bar_update)
        self.worker.tickUpdated.connect(self._on_tick)
        self.worker.error.connect(lambda m: self.statusBar().showMessage(m, 10000))
        self.thread.start()
        self.requestStart.emit(self.settings)

    def _reload(self) -> None:
        self.requestLoad.emit(self.current_symbol(), self.tf.value, self.settings.initial_bars)
        self.chart.set_drawings(self.db.drawings(self.current_symbol()))

    def current_symbol(self) -> str:
        return self.symbol_box.currentText().strip() or self.settings.symbol

    # --------------------------------------------------------------- events
    def _on_status(self, st: SourceStatus) -> None:
        prev = self.status
        self.status = st
        self.panel.set_status(st)
        colors = {ConnectionState.CONNECTED: "#26a69a", ConnectionState.CONNECTING: "#ffa726"}
        if st.kind == SourceKind.LIVE_MT5:
            text = "● MT5 LIVE" if st.state == ConnectionState.CONNECTED else f"● MT5 {st.state.value}"
            color = colors.get(st.state, "#ef5350")
        elif st.kind == SourceKind.SYNTHETIC:
            text, color = "● SYNTHETIC TEST DATA", "#ef5350"
        else:
            text = "● OFFLINE" if st.state == ConnectionState.CONNECTED else "● NO DATA SOURCE"
            color = "#ffa726" if st.state == ConnectionState.CONNECTED else "#ef5350"
        self.conn_label.setText(f"<b style='color:{color}'>{text}</b>")
        self.conn_label.setToolTip(st.message)
        if st.kind == SourceKind.SYNTHETIC:
            self.chart.set_banner("synthetic", "SYNTHETIC TEST DATA: generated, not real market prices")
        elif st.kind == SourceKind.OFFLINE_FILE and st.state == ConnectionState.CONNECTED:
            self.chart.set_banner("offline", "OFFLINE: historical file data, not live")
        elif st.kind == SourceKind.LIVE_MT5 and st.state != ConnectionState.CONNECTED:
            self.chart.set_banner("synthetic", "MT5 NOT CONNECTED: chart is not updating")
        else:
            self.chart.set_banner("", "")
        if st.message:
            self.statusBar().showMessage(st.message, 15000)
        if st.state == ConnectionState.CONNECTED and prev.state != ConnectionState.CONNECTED and self.chart.is_ready:
            self._reload()
        elif st.state != ConnectionState.CONNECTED and self.chart.is_ready and prev.state == ConnectionState.DISCONNECTED:
            self.chart.set_data(self.current_symbol(), self.tf.value, self.tf.seconds, self.digits, _empty(), st.message)

    def _on_bars(self, symbol: str, tf: str, df, report) -> None:
        if symbol != self.current_symbol() or tf != self.tf.value:
            return  # stale response after a fast switch
        msg = "" if df is not None and len(df) else (self.status.message or f"No {symbol} {tf} data")
        self.chart.set_data(symbol, tf, Timeframe(tf).seconds, self.digits, df if df is not None and len(df) else _empty(), msg)
        if self.status.kind != SourceKind.LIVE_MT5:
            self.panel.set_quality(report)
        if df is not None and len(df):
            self.statusBar().showMessage(f"Loaded {len(df)} {symbol} {tf} bars", 5000)

    def _on_history_requested(self, oldest_display: int) -> None:
        self.requestHistory.emit(self.current_symbol(), self.tf.value, self.chart.to_utc(oldest_display), self.settings.history_page_bars)

    def _on_history(self, symbol: str, tf: str, df) -> None:
        if symbol == self.current_symbol() and tf == self.tf.value:
            self.chart.prepend_history(df if df is not None and len(df) else _empty())

    def _on_bar_update(self, symbol: str, tf: str, row: dict) -> None:
        if symbol == self.current_symbol() and tf == self.tf.value:
            self.chart.update_bar(row)

    def _on_tick(self, tick, spec, rep) -> None:
        if spec and spec.digits != self.digits:
            self.digits = spec.digits
        self.panel.set_tick(tick, spec, rep)
        self.chart.set_quote(tick.bid if tick else None, tick.ask if tick else None)

    # -------------------------------------------------------------- actions
    def set_timeframe(self, tf: Timeframe) -> None:
        if tf == self.tf:
            return
        self.tf = tf
        for a in self.tf_group.actions():
            a.setChecked(a.data() == tf.value)
        self._persist(timeframe=tf.value)
        self._reload()

    def _symbol_changed(self) -> None:
        self._persist(symbol=self.current_symbol())
        self.requestStart.emit(self.settings)

    def _chart_type_changed(self) -> None:
        t = self.type_box.currentData()
        self.chart.set_chart_type(t)
        self._persist(chart_type=t)

    def _save_drawing(self, d: dict) -> None:
        try:
            self.db.save_drawing(self.current_symbol(), self.chart.drawing_to_utc(d))
        except ValueError as e:
            log.warning("Drawing rejected: %s", e)

    def _clear_drawings(self) -> None:
        if QMessageBox.question(self, "Clear drawings", f"Delete all drawings on {self.current_symbol()}?") == QMessageBox.StandardButton.Yes:
            self.chart.call("clearDrawings")

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self)
        if dlg.exec():
            self.settings = dlg.result_settings()
            self.db.set_setting("app", self.settings.to_dict())
            self.symbol_box.setItemText(0, self.settings.symbol)
            self.symbol_box.setCurrentIndex(0)
            self.status = SourceStatus(self.status.kind, ConnectionState.DISCONNECTED)
            self.requestStart.emit(self.settings)

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            f"About {APP_NAME}",
            f"<b>{APP_NAME}</b> {APP_VERSION}<br>XAUUSD analysis and alerting. Manual trading only: "
            "this application never places, modifies or closes orders.<br><br>"
            "Charts by <a href='https://www.tradingview.com/'>TradingView</a> Lightweight Charts™, "
            "Copyright (c) 2025 TradingView, Inc., licensed under Apache 2.0.",
        )

    def _persist(self, **kw) -> None:
        d = self.settings.to_dict()
        d.update(kw)
        self.settings = Settings.from_dict(d)
        self.db.set_setting("app", d)

    def _tick_clock(self) -> None:
        now = time.time()
        th = fmt_time(now, BANGKOK, "%H:%M:%S")
        off = self.status.server_utc_offset_hours if self.status.kind == SourceKind.LIVE_MT5 else None
        if off is not None:
            server = fmt_time(now + off * 3600, timezone.utc, "%H:%M:%S")
            self.clock_label.setText(f"Server {server} (GMT{off:+g})   Thailand {th}")
        else:
            self.clock_label.setText(f"Server —   Thailand {th} (GMT+7)")

    def closeEvent(self, ev):  # noqa: N802
        self.requestStop.emit()
        self.thread.quit()
        self.thread.wait(3000)
        super().closeEvent(ev)


def _empty():
    from xau_analyst.core.models import empty_candles

    return empty_candles()
