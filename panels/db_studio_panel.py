"""Intelligent Database Studio panel (Module 7): Explorer, ER Visualizer, AI SQL, Multi-DB."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from database.adapters import SQLAlchemyAdapter, SQLiteAdapter, nl_to_sql_offline
from database.database_explorer import DatabaseExplorer


class _ERDiagramWidget(QWidget):
    """Lightweight painted Entity-Relationship diagram showing tables, PKs, and FK lines."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.schema: Dict[str, List[Dict[str, Any]]] = {}
        self.fks: List[Tuple[str, str, str, str]] = []
        self.setMinimumHeight(200)

    def set_data(self, schema: Dict[str, List[Dict[str, Any]]], fks: List[Tuple[str, str, str, str]]) -> None:
        self.schema = schema
        self.fks = fks
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#0b0f19"))
        if not self.schema:
            p.setPen(QColor("#64748b"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Connect a database to visualize tables & relationships.")
            return

        positions: Dict[str, QRectF] = {}
        x, y, box_w, row_h = 14, 14, 165, 16
        for tbl, cols in list(self.schema.items())[:8]:
            box_h = 24 + max(1, min(len(cols), 6)) * row_h
            if x + box_w > max(200, self.width() - 10):
                x = 14
                y += 140
            rect = QRectF(x, y, box_w, box_h)
            positions[tbl] = rect
            x += box_w + 20

        # Draw FK connectors first
        p.setPen(QPen(QColor("#38bdf8"), 1.5, Qt.PenStyle.DashLine))
        for src, _sc, dst, _dc in self.fks:
            if src in positions and dst in positions:
                p.drawLine(positions[src].center(), positions[dst].center())

        # Draw table cards
        for tbl, rect in positions.items():
            p.setPen(QPen(QColor("#334155"), 1.2))
            p.setBrush(QColor("#111827"))
            p.drawRoundedRect(rect, 6, 6)
            p.fillRect(QRectF(rect.x(), rect.y(), rect.width(), 22), QColor("#1e293b"))
            p.setPen(QColor("#38bdf8"))
            p.drawText(QRectF(rect.x() + 6, rect.y() + 2, rect.width() - 12, 18), Qt.AlignmentFlag.AlignVCenter, tbl)
            cy = rect.y() + 24
            for col in self.schema.get(tbl, [])[:6]:
                prefix = "🔑 " if col.get("pk") else "• "
                p.setPen(QColor("#e2e8f0"))
                p.drawText(QRectF(rect.x() + 6, cy, rect.width() - 12, row_h), Qt.AlignmentFlag.AlignVCenter, f"{prefix}{col['name']}")
                cy += row_h


class DatabaseStudioWidget(QWidget):
    """Unified Database Studio: existing SQLite Explorer + ER Visualizer + AI SQL + Multi-DB."""

    def __init__(self, db_manager, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.db_manager = db_manager
        self.db_explorer = DatabaseExplorer(db_manager, self)
        self.sqla = SQLAlchemyAdapter()
        self._init_ui()

    def _init_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)

        tabs = QTabWidget()
        tabs.addTab(self.db_explorer, "Explorer")
        tabs.addTab(self._build_er_tab(), "ER Schema")
        tabs.addTab(self._build_ai_sql_tab(), "AI SQL")
        tabs.addTab(self._build_multidb_tab(), "MySQL/PG")
        lay.addWidget(tabs)

    def _build_er_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 4, 4, 4)
        btn = QPushButton("↻ Visualize Active SQLite Schema")
        btn.clicked.connect(self._refresh_er)
        self.er_widget = _ERDiagramWidget(self)
        lay.addWidget(btn)
        lay.addWidget(self.er_widget, 1)
        return w

    def _refresh_er(self) -> None:
        if not self.db_manager.is_connected() or not self.db_manager.db_path:
            self.er_widget.set_data({}, [])
            return
        ad = SQLiteAdapter()
        ok, _ = ad.connect(str(self.db_manager.db_path))
        if ok:
            self.er_widget.set_data(ad.get_schema(), ad.get_foreign_keys())
            ad.disconnect()

    def _build_ai_sql_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 4, 4, 4)
        self.txt_nl = QLineEdit()
        self.txt_nl.setPlaceholderText("Ask in English: e.g. count rows in users")
        btn = QPushButton("Generate SQL")
        btn.clicked.connect(self._generate_sql)
        self.txt_sql_out = QTextEdit()
        self.txt_sql_out.setReadOnly(True)
        self.txt_sql_out.setStyleSheet("background-color: #0f141e; color: #38bdf8; font-family: 'Consolas', monospace;")
        lay.addWidget(self.txt_nl)
        lay.addWidget(btn)
        lay.addWidget(self.txt_sql_out, 1)
        return w

    def _generate_sql(self) -> None:
        schema: Dict[str, List[Dict[str, Any]]] = {}
        if self.db_manager.is_connected() and self.db_manager.db_path:
            ad = SQLiteAdapter()
            if ad.connect(str(self.db_manager.db_path))[0]:
                schema = ad.get_schema()
                ad.disconnect()
        self.txt_sql_out.setPlainText(nl_to_sql_offline(self.txt_nl.text(), schema))

    def _build_multidb_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 4, 4, 4)
        self.cmb_dialect = QComboBox()
        for name, uri in SQLAlchemyAdapter.SUPPORTED_DIALECTS.items():
            self.cmb_dialect.addItem(name.title(), uri)
        self.cmb_dialect.currentIndexChanged.connect(lambda: self.txt_uri.setText(self.cmb_dialect.currentData()))
        self.txt_uri = QLineEdit(SQLAlchemyAdapter.SUPPORTED_DIALECTS["postgresql"])
        btn_conn = QPushButton("Test SQLAlchemy Connection")
        btn_conn.clicked.connect(self._test_sqla)
        self.lbl_sqla = QLabel("Supports MySQL, PostgreSQL, and Supabase Postgres via SQLAlchemy.")
        self.lbl_sqla.setWordWrap(True)
        self.lbl_sqla.setStyleSheet("color: #94a3b8; font-size: 11px;")
        lay.addWidget(self.cmb_dialect)
        lay.addWidget(self.txt_uri)
        lay.addWidget(btn_conn)
        lay.addWidget(self.lbl_sqla)
        lay.addStretch()
        return w

    def _test_sqla(self) -> None:
        ok, msg = self.sqla.connect(self.txt_uri.text().strip())
        self.lbl_sqla.setStyleSheet(f"color: {'#34d399' if ok else '#fbbf24'}; font-size: 11px;")
        self.lbl_sqla.setText(msg)
