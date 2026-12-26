"""Crisp, distinct vector QIcons rendered via QPainter for SmartIDE (no external assets)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF


def _canvas(size: int = 24) -> tuple[QPixmap, QPainter]:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    return pm, p


def _pen(color: str, width: float = 1.8) -> QPen:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def get_icon(name: str, color: str | None = None, size: int = 24) -> QIcon:
    """Return a sharp custom icon by feature name."""
    pm, p = _canvas(size)
    s = size / 24.0

    if name == "explorer":
        c = color or "#4fc1ff"
        p.setPen(_pen(c, 1.8 * s))
        p.setBrush(QColor(c).darker(280))
        path = QPainterPath()
        path.moveTo(3 * s, 7 * s)
        path.lineTo(9 * s, 7 * s)
        path.lineTo(11 * s, 9 * s)
        path.lineTo(21 * s, 9 * s)
        path.lineTo(21 * s, 19 * s)
        path.lineTo(3 * s, 19 * s)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "search":
        c = color or "#4ec9b0"
        p.setPen(_pen(c, 2.0 * s))
        p.drawEllipse(QRectF(4.5 * s, 4.5 * s, 11 * s, 11 * s))
        p.drawLine(QPointF(14.2 * s, 14.2 * s), QPointF(19.5 * s, 19.5 * s))

    elif name == "git":
        c = color or "#f0883e"
        p.setPen(_pen(c, 1.9 * s))
        p.drawLine(QPointF(7 * s, 6 * s), QPointF(7 * s, 18 * s))
        path = QPainterPath()
        path.moveTo(17 * s, 7 * s)
        path.cubicTo(17 * s, 13 * s, 7 * s, 11 * s, 7 * s, 16 * s)
        p.drawPath(path)
        p.setBrush(QColor(c))
        for cx, cy in [(7, 6), (17, 6.5), (7, 18)]:
            p.drawEllipse(QPointF(cx * s, cy * s), 2.3 * s, 2.3 * s)

    elif name == "debug":
        c = color or "#89d185"
        p.setPen(_pen(c, 1.8 * s))
        p.setBrush(QColor(c).darker(260))
        tri = QPolygonF([QPointF(6 * s, 4.5 * s), QPointF(17.5 * s, 12 * s), QPointF(6 * s, 19.5 * s)])
        p.drawPolygon(tri)
        p.setBrush(QColor("#f14c4c"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(18 * s, 17.5 * s), 3.2 * s, 3.2 * s)

    elif name == "testing":
        c = color or "#c586c0"
        p.setPen(_pen(c, 1.8 * s))
        p.setBrush(QColor(c).darker(280))
        path = QPainterPath()
        path.moveTo(9.5 * s, 4 * s)
        path.lineTo(14.5 * s, 4 * s)
        path.lineTo(14.5 * s, 9.5 * s)
        path.lineTo(19.5 * s, 18.5 * s)
        path.lineTo(4.5 * s, 18.5 * s)
        path.lineTo(9.5 * s, 9.5 * s)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(7.5 * s, 14.5 * s), QPointF(16.5 * s, 14.5 * s))

    elif name == "remote":
        c = color or "#3dc9b0"
        p.setPen(_pen(c, 1.7 * s))
        p.drawEllipse(QRectF(4 * s, 4 * s, 16 * s, 16 * s))
        p.drawEllipse(QRectF(8.5 * s, 4 * s, 7 * s, 16 * s))
        p.drawLine(QPointF(4.2 * s, 12 * s), QPointF(19.8 * s, 12 * s))
        p.drawLine(QPointF(6 * s, 8 * s), QPointF(18 * s, 8 * s))
        p.drawLine(QPointF(6 * s, 16 * s), QPointF(18 * s, 16 * s))

    elif name == "extensions":
        c = color or "#dcdcaa"
        p.setPen(_pen(c, 1.6 * s))
        p.setBrush(QColor(c).darker(280))
        p.drawRoundedRect(QRectF(4 * s, 10 * s, 7 * s, 7 * s), 1.5 * s, 1.5 * s)
        p.drawRoundedRect(QRectF(13 * s, 13 * s, 7 * s, 7 * s), 1.5 * s, 1.5 * s)
        p.setBrush(QColor(c))
        p.drawRoundedRect(QRectF(12.5 * s, 4 * s, 7 * s, 7 * s), 1.5 * s, 1.5 * s)
        p.setBrush(QColor(c).darker(280))
        p.drawRoundedRect(QRectF(4 * s, 4 * s, 7 * s, 4.5 * s), 1.5 * s, 1.5 * s)

    elif name == "database":
        c = color or "#e5c07b"
        p.setPen(_pen(c, 1.7 * s))
        p.setBrush(QColor(c).darker(290))
        p.drawRect(QRectF(5 * s, 6.5 * s, 14 * s, 11 * s))
        p.drawEllipse(QRectF(5 * s, 14.5 * s, 14 * s, 5 * s))
        p.setBrush(QColor(c).darker(220))
        p.drawEllipse(QRectF(5 * s, 4 * s, 14 * s, 5 * s))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(5 * s, 9.5 * s, 14 * s, 5 * s), 180 * 16, 180 * 16)

    elif name == "ai":
        c = color or "#b388ff"
        p.setPen(_pen(c, 1.4 * s))
        p.setBrush(QColor(c))
        star = QPainterPath()
        star.moveTo(12 * s, 3 * s)
        star.quadTo(12.8 * s, 11.2 * s, 21 * s, 12 * s)
        star.quadTo(12.8 * s, 12.8 * s, 12 * s, 21 * s)
        star.quadTo(11.2 * s, 12.8 * s, 3 * s, 12 * s)
        star.quadTo(11.2 * s, 11.2 * s, 12 * s, 3 * s)
        p.drawPath(star)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#4ec9b0"))
        p.drawEllipse(QPointF(18.5 * s, 5.5 * s), 1.8 * s, 1.8 * s)

    elif name == "integrations":
        c = color or "#38bdf8"
        p.setPen(_pen(c, 1.8 * s))
        p.drawLine(QPointF(6.5 * s, 7 * s), QPointF(12 * s, 12 * s))
        p.drawLine(QPointF(17.5 * s, 7 * s), QPointF(12 * s, 12 * s))
        p.drawLine(QPointF(12 * s, 12 * s), QPointF(12 * s, 18.5 * s))
        p.setBrush(QColor("#38bdf8"))
        p.drawEllipse(QPointF(6.5 * s, 7 * s), 2.5 * s, 2.5 * s)
        p.setBrush(QColor("#a78bfa"))
        p.drawEllipse(QPointF(17.5 * s, 7 * s), 2.5 * s, 2.5 * s)
        p.setBrush(QColor("#34d399"))
        p.drawEllipse(QPointF(12 * s, 18.5 * s), 2.5 * s, 2.5 * s)
        p.setBrush(QColor("#f8fafc"))
        p.drawEllipse(QPointF(12 * s, 12 * s), 2.6 * s, 2.6 * s)

    elif name == "swarm":
        c = color or "#34d399"
        p.setPen(_pen(c, 1.5 * s))
        pts = [(12, 4.5), (18.5, 8.5), (18.5, 15.5), (12, 19.5), (5.5, 15.5), (5.5, 8.5)]
        for i in range(len(pts)):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % len(pts)]
            p.drawLine(QPointF(x1 * s, y1 * s), QPointF(x2 * s, y2 * s))
            p.drawLine(QPointF(x1 * s, y1 * s), QPointF(12 * s, 12 * s))
        for i, (cx, cy) in enumerate(pts):
            p.setBrush(QColor("#38bdf8" if i % 2 == 0 else "#a78bfa"))
            p.drawEllipse(QPointF(cx * s, cy * s), 2.0 * s, 2.0 * s)
        p.setBrush(QColor("#34d399"))
        p.drawEllipse(QPointF(12 * s, 12 * s), 2.6 * s, 2.6 * s)

    elif name == "shield":
        c = color or "#34d399"
        p.setPen(_pen(c, 1.8 * s))
        p.setBrush(QColor(c).darker(280))
        path = QPainterPath()
        path.moveTo(12 * s, 3.5 * s)
        path.lineTo(19.5 * s, 6.5 * s)
        path.lineTo(19.5 * s, 12 * s)
        path.cubicTo(19.5 * s, 16.5 * s, 16 * s, 19.2 * s, 12 * s, 21 * s)
        path.cubicTo(8 * s, 19.2 * s, 4.5 * s, 16.5 * s, 4.5 * s, 12 * s)
        path.lineTo(4.5 * s, 6.5 * s)
        path.closeSubpath()
        p.drawPath(path)
        p.setPen(_pen("#f8fafc", 1.8 * s))
        p.drawLine(QPointF(8.8 * s, 12.2 * s), QPointF(11.2 * s, 14.6 * s))
        p.drawLine(QPointF(11.2 * s, 14.6 * s), QPointF(15.6 * s, 9.8 * s))

    elif name == "deploy":
        c = color or "#38bdf8"
        p.setPen(_pen(c, 1.8 * s))
        p.setBrush(QColor(c).darker(280))
        rocket = QPainterPath()
        rocket.moveTo(12 * s, 3 * s)
        rocket.cubicTo(16.5 * s, 7 * s, 16.5 * s, 13 * s, 14 * s, 16.5 * s)
        rocket.lineTo(10 * s, 16.5 * s)
        rocket.cubicTo(7.5 * s, 13 * s, 7.5 * s, 7 * s, 12 * s, 3 * s)
        p.drawPath(rocket)
        p.setBrush(QColor("#fbbf24"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(12 * s, 19 * s), 2.1 * s, 2.5 * s)

    elif name == "learn":
        c = color or "#a78bfa"
        p.setPen(_pen(c, 1.8 * s))
        p.setBrush(QColor(c).darker(280))
        cap = QPolygonF([QPointF(3 * s, 10 * s), QPointF(12 * s, 5.5 * s), QPointF(21 * s, 10 * s), QPointF(12 * s, 14.5 * s)])
        p.drawPolygon(cap)
        p.drawLine(QPointF(7 * s, 12.5 * s), QPointF(7 * s, 17.5 * s))
        p.drawLine(QPointF(17 * s, 12.5 * s), QPointF(17 * s, 17.5 * s))
        p.drawLine(QPointF(7 * s, 17.5 * s), QPointF(17 * s, 17.5 * s))

    elif name == "terminal":
        c = color or "#569cd6"
        p.setPen(_pen(c, 1.7 * s))
        p.setBrush(QColor("#111622"))
        p.drawRoundedRect(QRectF(3 * s, 4.5 * s, 18 * s, 15 * s), 3 * s, 3 * s)
        p.setPen(_pen("#4ec9b0", 1.9 * s))
        p.drawLine(QPointF(6.5 * s, 9.5 * s), QPointF(10 * s, 12 * s))
        p.drawLine(QPointF(10 * s, 12 * s), QPointF(6.5 * s, 14.5 * s))
        p.setPen(_pen("#dcdcaa", 1.9 * s))
        p.drawLine(QPointF(12 * s, 15 * s), QPointF(16.5 * s, 15 * s))

    p.end()
    return QIcon(pm)
