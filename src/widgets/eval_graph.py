import math
from typing import Dict, List, Optional

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QSizePolicy, QToolTip, QWidget


CLASSIFICATION_DOT_COLORS = {
    "Blunder": "#FA412D",
    "Mistake": "#FFA459",
    "Miss": "#FF7769",
    "Inaccuracy": "#F7C631",
    "Brilliant": "#1BADA6",
    "Great": "#5C8BB0",
}


class EvalGraphWidget(QWidget):
    """
    Chess.com Game Review style evaluation advantage graph:
    - Two-tone silhouette: warm off-white fill for White's advantage below the curve
      and rich charcoal fill for Black's advantage above the curve
    - Subtle 0.0 equality midline + +5 / -5 reference ticks
    - Classification marker dots on key moments (Brilliant, Great, Inaccuracy, Mistake, Blunder)
    - Click and drag-to-scrub navigation + live floating eval readout pill
    """

    ply_clicked = pyqtSignal(int)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._points: List[Dict] = []
        self._current_ply: int = 0
        self._hover_idx: int = -1
        self._scrubbing: bool = False
        self._pad_left = 34.0
        self._pad_right = 10.0
        self._pad_top = 10.0
        self._pad_bottom = 10.0

        self.setMinimumHeight(120)
        self.setMaximumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)

    def set_data(self, points: List[Dict], current_ply: int = 0) -> None:
        self._points = points or []
        self._current_ply = current_ply
        self._hover_idx = -1
        self.update()

    def set_current_ply(self, ply: int) -> None:
        self._current_ply = ply
        self.update()

    def _plot_rect(self) -> QRectF:
        return QRectF(
            self._pad_left,
            self._pad_top,
            max(10.0, self.width() - self._pad_left - self._pad_right),
            max(10.0, self.height() - self._pad_top - self._pad_bottom),
        )

    def _cp_to_y(self, cp: int, plot: QRectF) -> float:
        capped = max(-1000, min(1000, cp))
        # Smooth Chess.com-style logistic/tanh compression (-1..+1)
        norm = math.tanh(capped / 380.0)
        mid = plot.y() + plot.height() / 2.0
        return mid - norm * (plot.height() * 0.46)

    def _x_to_index(self, x: float) -> int:
        if len(self._points) <= 1:
            return 0
        plot = self._plot_rect()
        ratio = max(0.0, min(1.0, (x - plot.left()) / plot.width()))
        return int(round(ratio * (len(self._points) - 1)))

    def mousePressEvent(self, event) -> None:
        if not self._points:
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._scrubbing = True
            idx = self._x_to_index(event.position().x())
            ply = self._points[idx].get("ply", idx)
            self.ply_clicked.emit(ply)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._scrubbing = False

    def mouseMoveEvent(self, event) -> None:
        if not self._points:
            return
        idx = self._x_to_index(event.position().x())
        if self._scrubbing and (event.buttons() & Qt.MouseButton.LeftButton):
            ply = self._points[idx].get("ply", idx)
            if ply != self._current_ply:
                self.ply_clicked.emit(ply)
        if idx != self._hover_idx:
            self._hover_idx = idx
            pt = self._points[idx]
            label = pt.get("label", f"Ply {pt.get('ply', idx)}")
            ev_str = pt.get("eval_str", f"{pt.get('cp', 0) / 100.0:+.2f}")
            cls = pt.get("classification", "")
            tip = f"{label}  ({ev_str})" + (f"  —  {cls}" if cls else "")
            QToolTip.showText(event.globalPosition().toPoint(), tip, self)
            self.update()

    def leaveEvent(self, event) -> None:
        self._hover_idx = -1
        self._scrubbing = False
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        full = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        plot = self._plot_rect()

        # Outer card background
        painter.setPen(QPen(QColor(80, 86, 98, 170), 1))
        painter.setBrush(QBrush(QColor("#1B1D22")))
        painter.drawRoundedRect(full, 8, 8)

        # Y-axis scale labels
        painter.setFont(QFont("Segoe UI", 8))
        for cp_mark, lbl in ((500, "+5"), (0, "0.0"), (-500, "-5")):
            y = self._cp_to_y(cp_mark, plot)
            painter.setPen(QColor("#8E95A3"))
            painter.drawText(
                QRectF(2, y - 8, self._pad_left - 6, 16),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                lbl,
            )

        if len(self._points) < 2:
            painter.setPen(QColor("#8E95A3"))
            painter.setFont(QFont("Segoe UI", 9))
            painter.drawText(plot, Qt.AlignmentFlag.AlignCenter, "Analyze a PGN to view the evaluation graph")
            painter.end()
            return

        # Clip inside plot box
        clip = QPainterPath()
        clip.addRoundedRect(plot, 5, 5)
        painter.setClipPath(clip)

        # Base rich charcoal (Black advantage area above the curve)
        black_grad = QLinearGradient(plot.topLeft(), plot.bottomLeft())
        black_grad.setColorAt(0.0, QColor("#211F1D"))
        black_grad.setColorAt(1.0, QColor("#302E2B"))
        painter.fillRect(plot, black_grad)

        n = len(self._points)
        coords: List[QPointF] = []
        for i, pt in enumerate(self._points):
            x = plot.left() + (i / (n - 1)) * plot.width()
            y = self._cp_to_y(int(pt.get("cp", 0)), plot)
            coords.append(QPointF(x, y))

        # Off-white fill from bottom of plot up to the eval curve (Chess.com style)
        white_area = QPainterPath()
        white_area.moveTo(plot.left(), plot.bottom())
        for c in coords:
            white_area.lineTo(c)
        white_area.lineTo(plot.right(), plot.bottom())
        white_area.closeSubpath()

        white_grad = QLinearGradient(plot.topLeft(), plot.bottomLeft())
        white_grad.setColorAt(0.0, QColor("#F7F5F0"))
        white_grad.setColorAt(1.0, QColor("#E2DFD7"))
        painter.fillPath(white_area, QBrush(white_grad))

        # Subtle horizontal guide lines (+5, 0, -5)
        mid_y = self._cp_to_y(0, plot)
        painter.setPen(QPen(QColor(130, 134, 142, 165), 1, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(plot.left(), mid_y), QPointF(plot.right(), mid_y))
        painter.setPen(QPen(QColor(130, 134, 142, 55), 1, Qt.PenStyle.DotLine))
        for cp_mark in (500, -500):
            gy = self._cp_to_y(cp_mark, plot)
            painter.drawLine(QPointF(plot.left(), gy), QPointF(plot.right(), gy))

        # Subtle crisp curve edge separating White & Black regions
        curve = QPainterPath()
        curve.moveTo(coords[0])
        for c in coords[1:]:
            curve.lineTo(c)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(120, 126, 138, 190), 1.3))
        painter.drawPath(curve)

        # Classification marker dots on key moments
        for i, pt in enumerate(self._points):
            cls = pt.get("classification", "")
            dot_hex = CLASSIFICATION_DOT_COLORS.get(cls)
            if dot_hex:
                painter.setPen(QPen(QColor("#15171B"), 1.2))
                painter.setBrush(QBrush(QColor(dot_hex)))
                painter.drawEllipse(coords[i], 3.7, 3.7)

        # Hover vertical guide line
        if 0 <= self._hover_idx < n:
            hx = coords[self._hover_idx].x()
            painter.setPen(QPen(QColor(129, 182, 76, 150), 1.2))
            painter.drawLine(QPointF(hx, plot.top()), QPointF(hx, plot.bottom()))

        # Active ply cursor line + marker dot
        cur_idx = max(0, min(n - 1, self._current_ply))
        active_pt = coords[cur_idx]
        painter.setPen(QPen(QColor("#81B64C"), 2.0))
        painter.drawLine(QPointF(active_pt.x(), plot.top()), QPointF(active_pt.x(), plot.bottom()))
        painter.setPen(QPen(QColor("#FFFFFF"), 1.8))
        painter.setBrush(QBrush(QColor("#81B64C")))
        painter.drawEllipse(active_pt, 4.6, 4.6)

        # Floating move + eval readout pill in top-right corner
        focus_idx = self._hover_idx if 0 <= self._hover_idx < n else cur_idx
        fpt = self._points[focus_idx]
        pill_text = f"{fpt.get('label', 'Start')}   {fpt.get('eval_str', '0.00')}"
        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        fm = painter.fontMetrics()
        pill_w = fm.horizontalAdvance(pill_text) + 14
        pill_h = 18
        pill_rect = QRectF(plot.right() - pill_w - 6, plot.top() + 5, pill_w, pill_h)
        painter.setPen(QPen(QColor(255, 255, 255, 45), 1))
        painter.setBrush(QBrush(QColor(20, 22, 28, 205)))
        painter.drawRoundedRect(pill_rect, 4, 4)
        painter.setPen(QColor("#F3F4F6"))
        painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, pill_text)

        # Crisp outer plot border (IMPORTANT: NoBrush so we never fill over the graph!)
        painter.setClipping(False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(95, 100, 112, 160), 1))
        painter.drawRoundedRect(plot, 5, 5)
        painter.end()
