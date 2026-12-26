"""Custom Code Minimap widget for SmartIDE CodeEditor (Module 2)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QTextCursor
from PySide6.QtWidgets import QWidget


class CodeMinimap(QWidget):
    """Lightweight scaled code overview rendered on the right edge of CodeEditor."""

    def __init__(self, editor, parent: QWidget | None = None):
        super().__init__(parent or editor)
        self.editor = editor
        self.setFixedWidth(74)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#141923"))
        painter.setPen(QColor("#1e293b"))
        painter.drawLine(0, 0, 0, self.height())

        total_lines = max(1, self.editor.blockCount())
        line_h = max(1.0, min(3.0, self.height() / total_lines))

        # Draw subtle line bars
        block = self.editor.document().begin()
        y = 0.0
        idx = 0
        while block.isValid() and y < self.height():
            text = block.text()
            stripped = text.lstrip()
            if stripped:
                indent = len(text) - len(stripped)
                x = 4 + min(indent, 24)
                w = max(4, min(self.width() - x - 4, int(len(stripped) * 0.7)))
                if stripped.startswith("#"):
                    color = QColor("#475569")
                elif stripped.startswith(("def ", "class ", "async def ")):
                    color = QColor("#38bdf8")
                elif stripped.startswith(("import ", "from ")):
                    color = QColor("#a78bfa")
                else:
                    color = QColor("#64748b")
                painter.fillRect(int(x), int(y), int(w), max(1, int(line_h - 0.5)), color)
            y += line_h
            idx += 1
            block = block.next()

        # Draw visible viewport highlight
        first_vis = self.editor.firstVisibleBlock().blockNumber()
        vis_y = int(first_vis * line_h)
        vis_h = max(14, int((self.editor.viewport().height() / max(1, self.editor.fontMetrics().height())) * line_h))
        painter.fillRect(0, vis_y, self.width(), min(vis_h, self.height() - vis_y), QColor(56, 189, 248, 35))

    def mousePressEvent(self, event) -> None:
        total_lines = max(1, self.editor.blockCount())
        ratio = max(0.0, min(1.0, event.position().y() / max(1, self.height())))
        target_line = int(ratio * total_lines)
        block = self.editor.document().findBlockByNumber(target_line)
        if block.isValid():
            cur = QTextCursor(block)
            self.editor.setTextCursor(cur)
            self.editor.centerCursor()
