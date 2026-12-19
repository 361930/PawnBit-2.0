import math
from typing import Dict, Optional

from PyQt6.QtCore import QEasingCurve, QRectF, Qt, QVariantAnimation
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget


class EvalBarWidget(QWidget):
    """
    Smooth, customizable vertical evaluation bar inspired by Chess.com.
    Supports custom white/black colors, width, smooth animations, auto-flip,
    and centipawn / mate formatting.
    """

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._white_color = QColor("#F0EDE6")
        self._black_color = QColor("#2B2927")
        self._bar_width = 36
        self._show_numeric = True
        self._smooth_animation = True
        self._auto_flip = True
        self._player_is_white: Optional[bool] = True
        self._manual_flipped = False

        self._white_ratio = 0.5  # 0.0 (black winning) .. 1.0 (white winning)
        self._target_ratio = 0.5
        self._eval_text = "0.0"
        self._eval_data: Optional[Dict] = None

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(260)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim_value)

        self.setFixedWidth(self._bar_width)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(180)
        self.setToolTip("Live Stockfish Evaluation Bar")

    def apply_settings(self, eval_cfg: Dict) -> None:
        self._white_color = QColor(eval_cfg.get("white_color", "#F0EDE6"))
        self._black_color = QColor(eval_cfg.get("black_color", "#2B2927"))
        self._bar_width = max(24, min(64, int(eval_cfg.get("width", 36))))
        self._show_numeric = bool(eval_cfg.get("show_numeric", True))
        self._smooth_animation = bool(eval_cfg.get("smooth_animation", True))
        self._auto_flip = bool(eval_cfg.get("auto_flip", True))
        self.setFixedWidth(self._bar_width)
        self.update()

    def set_player_is_white(self, is_white: Optional[bool]) -> None:
        self._player_is_white = is_white
        self.update()

    def set_flipped(self, flipped: bool) -> None:
        self._manual_flipped = flipped
        self.update()

    def _effective_white_on_bottom(self) -> bool:
        if self._manual_flipped:
            return False
        if self._auto_flip and self._player_is_white is False:
            return False
        return True

    def set_evaluation(self, eval_data: Optional[Dict]) -> None:
        """
        Update bar with eval_data: {'type': 'cp'|'mate', 'value': int}
        Values are always from White's perspective (standard Stockfish UCI).
        """
        self._eval_data = eval_data
        ratio = 0.5
        text = "0.0"

        if eval_data:
            vtype = eval_data.get("type")
            val = eval_data.get("value", 0)
            if vtype == "mate":
                if val > 0:
                    ratio = 1.0
                    text = f"M{abs(val)}"
                elif val < 0:
                    ratio = 0.0
                    text = f"-M{abs(val)}"
                else:
                    ratio = 0.5
                    text = "M0"
            elif vtype == "cp":
                pawns = val / 100.0
                if abs(pawns) >= 10:
                    text = f"{pawns:+.0f}"
                else:
                    text = f"{pawns:+.1f}"
                capped = max(min(val, 1200), -1200)
                ratio = (math.tanh(capped / 420.0) + 1.0) / 2.0

        self._eval_text = text
        self._target_ratio = ratio
        self.setToolTip(f"Evaluation: {text}")

        if self._smooth_animation and self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(self._white_ratio)
            self._anim.setEndValue(self._target_ratio)
            self._anim.start()
        else:
            self._white_ratio = self._target_ratio
            self.update()

    def _on_anim_value(self, value: float) -> None:
        self._white_ratio = float(value)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        h = self.height()
        if w <= 2 or h <= 2:
            return

        radius = 6.0
        clip_path = QPainterPath()
        clip_path.addRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), radius, radius)
        painter.setClipPath(clip_path)

        white_bottom = self._effective_white_on_bottom()
        white_h = h * self._white_ratio
        black_h = h - white_h

        if white_bottom:
            painter.fillRect(QRectF(0, 0, w, black_h), self._black_color)
            painter.fillRect(QRectF(0, black_h, w, white_h), self._white_color)
        else:
            painter.fillRect(QRectF(0, 0, w, white_h), self._white_color)
            painter.fillRect(QRectF(0, white_h, w, black_h), self._black_color)

        # Subtle center line (0.00 marker)
        painter.setPen(QPen(QColor(128, 128, 128, 110), 1))
        painter.drawLine(0, int(h / 2), w, int(h / 2))

        if self._show_numeric:
            white_winning = self._white_ratio >= 0.5
            font = QFont("Segoe UI", 8, QFont.Weight.Bold)
            painter.setFont(font)

            if white_bottom:
                # White is on bottom; put text at bottom if white winning else top
                text_rect = QRectF(0, h - 22, w, 18) if white_winning else QRectF(0, 4, w, 18)
                text_color = self._black_color if white_winning else self._white_color
            else:
                # White is on top
                text_rect = QRectF(0, 4, w, 18) if white_winning else QRectF(0, h - 22, w, 18)
                text_color = self._black_color if white_winning else self._white_color

            painter.setPen(text_color)
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, self._eval_text)

        # Crisp border
        painter.setClipping(False)
        painter.setPen(QPen(QColor(120, 120, 120, 110), 1))
        painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), radius, radius)
        painter.end()
