"""Entry point: python -m xau_analyst"""
from __future__ import annotations

import logging
import sys

from xau_analyst.config import APP_NAME, app_data_dir, setup_logging


def apply_dark_palette(app) -> None:
    from PySide6.QtGui import QColor, QPalette

    p = QPalette()
    bg, base, text = QColor("#131722"), QColor("#1e222d"), QColor("#d1d4dc")
    p.setColor(QPalette.ColorRole.Window, bg)
    p.setColor(QPalette.ColorRole.WindowText, text)
    p.setColor(QPalette.ColorRole.Base, base)
    p.setColor(QPalette.ColorRole.AlternateBase, bg)
    p.setColor(QPalette.ColorRole.Text, text)
    p.setColor(QPalette.ColorRole.Button, base)
    p.setColor(QPalette.ColorRole.ButtonText, text)
    p.setColor(QPalette.ColorRole.Highlight, QColor("#2962ff"))
    p.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    p.setColor(QPalette.ColorRole.ToolTipBase, base)
    p.setColor(QPalette.ColorRole.ToolTipText, text)
    app.setPalette(p)
    app.setStyleSheet(
        """
        QToolBar { background:#1e222d; border:0; spacing:2px; padding:2px; }
        QToolBar QToolButton { color:#d1d4dc; padding:4px 7px; border-radius:3px; }
        QToolBar QToolButton:hover { background:#2a2e39; }
        QToolBar QToolButton:checked { background:#2962ff; color:white; }
        QToolBar QToolButton:disabled { color:#50535e; }
        QDockWidget { color:#d1d4dc; }
        QDockWidget::title { background:#1e222d; padding:5px; }
        QGroupBox { border:1px solid #2a2e39; border-radius:4px; margin-top:12px; padding-top:6px; color:#d1d4dc; }
        QGroupBox::title { subcontrol-origin: margin; left:8px; padding:0 4px; color:#b2b5be; }
        QStatusBar { background:#1e222d; color:#b2b5be; }
        QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox { background:#2a2e39; border:1px solid #363a45; padding:3px 6px; color:#d1d4dc; }
        """
    )


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from xau_analyst.storage.db import Database
    from xau_analyst.ui.main_window import MainWindow

    home = app_data_dir()
    setup_logging(home / "logs")
    log = logging.getLogger("xau_analyst")
    log.info("Starting %s (data dir %s)", APP_NAME, home)

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    apply_dark_palette(app)
    db = Database(home / "xau_analyst.db")
    win = MainWindow(db)
    win.show()
    code = app.exec()
    db.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
