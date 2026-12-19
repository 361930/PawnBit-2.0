import math
import sys
import threading
from typing import Dict, List, Optional

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QPainter,
    QPen,
    QPolygonF,
)
from PyQt6.QtWidgets import QApplication, QWidget

from config_manager import DEFAULT_ARROW_COLORS


class OverlayScreen(QWidget):
    """
    Transparent click-through screen overlay that renders up to 10
    color-customizable, anti-aliased move arrows with optional rank badges (#1..#10)
    and evaluation score pills (+1.4, M3, etc.).
    """

    arrows_received = pyqtSignal(object)
    config_received = pyqtSignal(dict)

    def __init__(self, stockfish_queue, overlay_config: Optional[Dict] = None):
        super().__init__()
        self.stockfish_queue = stockfish_queue

        primary = QGuiApplication.primaryScreen()
        geo = primary.virtualGeometry() if primary else QGuiApplication.screens()[0].geometry()
        self.setGeometry(geo)
        self._origin_x = geo.x()
        self._origin_y = geo.y()

        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )

        self.moves_to_draw: List[Dict] = []
        self._raw_moves: List[Dict] = []
        self.opacity: int = 175
        self.arrow_scale: float = 1.0
        self.show_rank_badges: bool = True
        self.show_eval_labels: bool = True
        self.hex_colors: List[str] = list(DEFAULT_ARROW_COLORS)

        if overlay_config:
            self._apply_config(overlay_config)

        self.arrows_received.connect(self.set_arrows)
        self.config_received.connect(self._on_config_update)

        self._queue_thread = threading.Thread(target=self._message_queue_loop, daemon=True)
        self._queue_thread.start()

    def _apply_config(self, cfg: Dict) -> None:
        self.opacity = max(30, min(255, int(cfg.get("opacity", self.opacity))))
        self.arrow_scale = max(0.5, min(1.8, float(cfg.get("arrow_scale", self.arrow_scale))))
        self.show_rank_badges = bool(cfg.get("show_rank_badges", self.show_rank_badges))
        self.show_eval_labels = bool(cfg.get("show_eval_labels", self.show_eval_labels))
        colors = cfg.get("arrow_colors")
        if isinstance(colors, list) and colors:
            self.hex_colors = [str(c) for c in colors]

    def _on_config_update(self, cfg: Dict) -> None:
        self._apply_config(cfg)
        self.set_arrows(self._raw_moves)

    def _color_for_rank(self, rank: int) -> QColor:
        idx = max(0, min(rank, len(self.hex_colors) - 1))
        col = QColor(self.hex_colors[idx])
        if not col.isValid():
            col = QColor("#81B64C")
        col.setAlpha(self.opacity)
        return col

    def _message_queue_loop(self) -> None:
        while True:
            try:
                message = self.stockfish_queue.get()
            except (EOFError, OSError):
                break
            if isinstance(message, dict):
                mtype = message.get("type")
                if mtype == "CONFIG":
                    self.config_received.emit(message.get("data", {}))
                elif mtype == "ARROWS":
                    self.arrows_received.emit(message.get("data", []))
                elif mtype == "STOP":
                    break
            elif isinstance(message, list):
                self.arrows_received.emit(message)

    def set_arrows(self, moves_data) -> None:
        self._raw_moves = moves_data if isinstance(moves_data, list) else []
        self.moves_to_draw = []
        # Draw lower-ranked arrows first so #1 best move sits cleanly on top
        ordered = sorted(self._raw_moves, key=lambda m: m.get("rank", 0), reverse=True)
        for move_info in ordered:
            coords = move_info.get("coords", [[0, 0], [0, 0]])
            start_coords = coords[0]
            end_coords = coords[1]
            square_size = float(move_info.get("square_size", 50))
            start_pt = QPointF(start_coords[0] - self._origin_x, start_coords[1] - self._origin_y)
            end_pt = QPointF(end_coords[0] - self._origin_x, end_coords[1] - self._origin_y)
            poly = self.get_arrow_polygon(start_pt, end_pt, square_size)
            rank = int(move_info.get("rank", 0))
            color = self._color_for_rank(rank)
            self.moves_to_draw.append(
                {
                    "polygon": poly,
                    "color": color,
                    "rank": rank,
                    "eval": str(move_info.get("eval", "")),
                    "start": start_pt,
                    "end": end_pt,
                    "square_size": square_size,
                }
            )
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self.moves_to_draw:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Pass 1: Draw all arrow polygons first
        for move in self.moves_to_draw:
            poly = move["polygon"]
            if poly.isEmpty():
                continue
            color: QColor = move["color"]
            outline = QColor(0, 0, 0, min(220, color.alpha() + 30))
            painter.setPen(QPen(outline, 1.5))
            painter.setBrush(QBrush(color, Qt.BrushStyle.SolidPattern))
            painter.drawPolygon(poly)

        # Pass 2: Draw rank badges and evaluation score pills cleanly on top
        for move in self.moves_to_draw:
            if move["polygon"].isEmpty():
                continue
            color = move["color"]
            solid = QColor(color)
            solid.setAlpha(240)
            sq = move["square_size"]
            sx, sy = move["start"].x(), move["start"].y()
            ex, ey = move["end"].x(), move["end"].y()
            dx, dy = ex - sx, ey - sy
            dist = math.hypot(dx, dy) or 1.0
            udx, udy = dx / dist, dy / dist

            if self.show_rank_badges:
                badge_r = max(9.0, min(14.0, sq * 0.16 * self.arrow_scale))
                bx = sx + udx * (sq * 0.18)
                by = sy + udy * (sq * 0.18)

                painter.setPen(QPen(QColor("#111111"), 1.6))
                painter.setBrush(QBrush(solid))
                painter.drawEllipse(QPointF(bx, by), badge_r, badge_r)

                lum = 0.299 * solid.red() + 0.587 * solid.green() + 0.114 * solid.blue()
                text_col = QColor("#111111") if lum > 150 else QColor("#FFFFFF")
                painter.setPen(text_col)
                font = QFont("Segoe UI", max(7, int(badge_r * 0.82)), QFont.Weight.Bold)
                painter.setFont(font)
                painter.drawText(
                    QRectF(bx - badge_r, by - badge_r, badge_r * 2, badge_r * 2),
                    Qt.AlignmentFlag.AlignCenter,
                    str(move["rank"] + 1),
                )

            eval_str = move.get("eval", "").strip()
            if self.show_eval_labels and eval_str:
                # Place compact dark-pill score label near the arrowhead / upper shaft
                # offset slightly perpendicular on longer arrows to minimize collisions
                px = ex - udx * min(dist * 0.32, sq * 0.42)
                py = ey - udy * min(dist * 0.32, sq * 0.42)

                font = QFont("Segoe UI", max(8, int(sq * 0.145 * self.arrow_scale)), QFont.Weight.Bold)
                painter.setFont(font)
                fm = QFontMetricsF(font)
                tw = fm.horizontalAdvance(eval_str)
                th = fm.height()
                pill_w = tw + 12.0
                pill_h = th + 4.0
                pill_rect = QRectF(px - pill_w / 2.0, py - pill_h / 2.0, pill_w, pill_h)

                painter.setPen(QPen(solid, 1.8))
                painter.setBrush(QBrush(QColor(18, 20, 24, 228)))
                painter.drawRoundedRect(pill_rect, pill_h / 2.0, pill_h / 2.0)

                painter.setPen(QColor("#FFFFFF"))
                painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, eval_str)

        painter.end()

    def get_arrow_polygon(self, start_point: QPointF, end_point: QPointF, square_size: float = 50.0) -> QPolygonF:
        try:
            scale = self.arrow_scale
            head_width = square_size * 0.42 * scale
            head_length = square_size * 0.42 * scale
            shaft_width = head_width / 2.5

            dx = end_point.x() - start_point.x()
            dy = end_point.y() - start_point.y()
            length = math.hypot(dx, dy)

            if length < head_length * 0.8:
                return QPolygonF()

            udx, udy = dx / length, dy / length
            pdx, pdy = -udy, udx

            neck = QPointF(
                end_point.x() - head_length * udx,
                end_point.y() - head_length * udy,
            )

            p1 = end_point
            p2 = QPointF(neck.x() + head_width / 2 * pdx, neck.y() + head_width / 2 * pdy)
            p3 = QPointF(neck.x() - head_width / 2 * pdx, neck.y() - head_width / 2 * pdy)
            p4 = QPointF(neck.x() + shaft_width / 2 * pdx, neck.y() + shaft_width / 2 * pdy)
            p5 = QPointF(neck.x() - shaft_width / 2 * pdx, neck.y() - shaft_width / 2 * pdy)
            p6 = QPointF(start_point.x() + shaft_width / 2 * pdx, start_point.y() + shaft_width / 2 * pdy)
            p7 = QPointF(start_point.x() - shaft_width / 2 * pdx, start_point.y() - shaft_width / 2 * pdy)

            return QPolygonF([p1, p2, p4, p6, p7, p5, p3])
        except Exception as exc:
            print(f"Error calculating arrow polygon: {exc}")
            return QPolygonF()


def run(stockfish_queue, overlay_config: Optional[Dict] = None):
    app = QApplication(sys.argv)
    overlay = OverlayScreen(stockfish_queue, overlay_config=overlay_config)
    overlay.show()
    app.exec()
