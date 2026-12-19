from typing import Any, Dict, List, Optional

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from config_manager import ConfigManager
from database import PawnBitDatabase


class AccuracyTrendChart(QWidget):
    """Smooth dark/light-compatible accuracy trend chart for White & Black across reviewed games."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._points: List[Dict[str, Any]] = []
        self.setMinimumHeight(190)

    def set_trend(self, points: List[Dict[str, Any]]) -> None:
        self._points = list(points)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        pad_l, pad_r, pad_t, pad_b = 38, 16, 22, 24
        cw = max(10, w - pad_l - pad_r)
        ch = max(10, h - pad_t - pad_b)

        painter.fillRect(self.rect(), QColor(24, 28, 36, 140))

        painter.setFont(QFont("Segoe UI", 8))
        for pct in (25, 50, 75, 100):
            y = pad_t + ch * (1.0 - pct / 100.0)
            painter.setPen(QPen(QColor(150, 160, 175, 45), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(pad_l, y), QPointF(pad_l + cw, y))
            painter.setPen(QColor(156, 163, 175))
            painter.drawText(
                QRectF(2, y - 8, pad_l - 6, 16),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{pct}%",
            )

        if not self._points:
            painter.setPen(QColor(156, 163, 175))
            painter.setFont(QFont("Segoe UI", 10))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Analyze games in PGN Game Analysis to build your accuracy trend.",
            )
            painter.end()
            return

        n = len(self._points)
        step = cw / max(1, n - 1) if n > 1 else 0

        for key, color_hex in (("white_acc", "#81B64C"), ("black_acc", "#38BDF8")):
            path = QPainterPath()
            coords: List[QPointF] = []
            for idx, pt in enumerate(self._points):
                val = max(0.0, min(100.0, float(pt.get(key, 0.0))))
                x = pad_l + (cw / 2.0 if n == 1 else idx * step)
                y = pad_t + ch * (1.0 - val / 100.0)
                coords.append(QPointF(x, y))
                if idx == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)

            painter.setPen(QPen(QColor(color_hex), 2.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)

            painter.setBrush(QBrush(QColor(color_hex)))
            for pt_c in coords:
                painter.drawEllipse(pt_c, 3.6, 3.6)

        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        painter.setPen(QColor("#81B64C"))
        painter.drawText(QRectF(pad_l, 3, 130, 16), Qt.AlignmentFlag.AlignLeft, "● White Accuracy")
        painter.setPen(QColor("#38BDF8"))
        painter.drawText(QRectF(pad_l + 135, 3, 130, 16), Qt.AlignmentFlag.AlignLeft, "● Black Accuracy")
        painter.end()


class AnalyticsTab(QWidget):
    """
    Standalone Analytics Dashboard powered by local SQLite (pawnbit_data.db):
    accuracy trends, opening performance, classification breakdown, and recent games.
    """

    open_pgn_requested = pyqtSignal(str)

    def __init__(self, config: ConfigManager, db: PawnBitDatabase, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.config = config
        self.db = db
        self._recent_games: List[Dict[str, Any]] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(12)

        # Top KPI row
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        self.kpi_games = self._make_kpi_card("Games Reviewed", "0")
        self.kpi_white_acc = self._make_kpi_card("Avg White Accuracy", "—")
        self.kpi_black_acc = self._make_kpi_card("Avg Black Accuracy", "—")
        self.kpi_best_moves = self._make_kpi_card("Best & Brilliant Moves", "0")
        for card in (self.kpi_games, self.kpi_white_acc, self.kpi_black_acc, self.kpi_best_moves):
            kpi_row.addWidget(card, 1)
        layout.addLayout(kpi_row)

        # Accuracy Trend Chart
        trend_box = QGroupBox("Accuracy Trend (Recent Reviewed Games)")
        tb_l = QVBoxLayout(trend_box)
        tb_l.setContentsMargins(10, 14, 10, 10)
        self.trend_chart = AccuracyTrendChart()
        tb_l.addWidget(self.trend_chart)
        layout.addWidget(trend_box)

        # Bottom splitter: Opening Stats + Recent Games
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setHandleWidth(6)

        op_box = QGroupBox("Top Openings && Accuracy")
        op_l = QVBoxLayout(op_box)
        op_l.setContentsMargins(10, 14, 10, 10)
        self.tbl_openings = QTableWidget(0, 3)
        self.tbl_openings.setHorizontalHeaderLabels(["Opening", "Games", "Avg Acc"])
        self.tbl_openings.verticalHeader().setVisible(False)
        self.tbl_openings.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_openings.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tbl_openings.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.tbl_openings.setColumnWidth(1, 60)
        self.tbl_openings.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.tbl_openings.setColumnWidth(2, 75)
        op_l.addWidget(self.tbl_openings)
        split.addWidget(op_box)

        rec_box = QGroupBox("Recent Reviewed Games (Double-click to Open)")
        rec_l = QVBoxLayout(rec_box)
        rec_l.setContentsMargins(10, 14, 10, 10)
        self.tbl_recent = QTableWidget(0, 5)
        self.tbl_recent.setHorizontalHeaderLabels(["Date", "Players", "Opening", "W Acc", "B Acc"])
        self.tbl_recent.verticalHeader().setVisible(False)
        self.tbl_recent.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_recent.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_recent.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.tbl_recent.setColumnWidth(0, 92)
        self.tbl_recent.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl_recent.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.tbl_recent.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.tbl_recent.setColumnWidth(3, 62)
        self.tbl_recent.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.tbl_recent.setColumnWidth(4, 62)
        self.tbl_recent.cellDoubleClicked.connect(self._on_recent_game_activated)
        rec_l.addWidget(self.tbl_recent)
        split.addWidget(rec_box)

        split.setSizes([380, 560])
        layout.addWidget(split, 1)

        self.lbl_cls_footer = QLabel("")
        self.lbl_cls_footer.setObjectName("MutedLabel")
        layout.addWidget(self.lbl_cls_footer)

        self.refresh_all()

    def _make_kpi_card(self, title: str, value: str) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 10, 12, 10)
        cl.setSpacing(4)
        t_lbl = QLabel(title)
        t_lbl.setObjectName("MutedLabel")
        v_lbl = QLabel(value)
        v_lbl.setStyleSheet("font-size: 14pt; font-weight: 800;")
        cl.addWidget(t_lbl)
        cl.addWidget(v_lbl)
        card.value_label = v_lbl
        return card

    def apply_settings(self, _cfg: Dict) -> None:
        pass

    def refresh_all(self) -> None:
        self.refresh_analytics()

    def refresh_analytics(self) -> None:
        data = self.db.get_analytics_summary()
        self.kpi_games.value_label.setText(str(data["total_games"]))
        self.kpi_white_acc.value_label.setText(f"{data['avg_white_acc']:.1f}%" if data["total_games"] else "—")
        self.kpi_black_acc.value_label.setText(f"{data['avg_black_acc']:.1f}%" if data["total_games"] else "—")
        cls = data["classifications"]
        best_total = int(cls.get("Brilliant", 0)) + int(cls.get("Great", 0)) + int(cls.get("Best", 0))
        self.kpi_best_moves.value_label.setText(str(best_total))

        self.trend_chart.set_trend(data["trend"])

        openings = data["openings"]
        self.tbl_openings.setRowCount(len(openings))
        for r, op in enumerate(openings):
            self.tbl_openings.setItem(r, 0, QTableWidgetItem(op["opening"]))
            g_item = QTableWidgetItem(str(op["games"]))
            g_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tbl_openings.setItem(r, 1, g_item)
            a_item = QTableWidgetItem(f"{op['avg_acc']:.1f}%")
            a_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tbl_openings.setItem(r, 2, a_item)

        self._recent_games = data["recent_games"]
        self.tbl_recent.setRowCount(len(self._recent_games))
        for r, g in enumerate(self._recent_games):
            self.tbl_recent.setItem(r, 0, QTableWidgetItem(g["created_at"][:10]))
            self.tbl_recent.setItem(r, 1, QTableWidgetItem(f"{g['white']} vs {g['black']}"))
            self.tbl_recent.setItem(r, 2, QTableWidgetItem(g.get("opening_name", "")))
            w_item = QTableWidgetItem(f"{g['white_accuracy']:.1f}%")
            w_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            b_item = QTableWidgetItem(f"{g['black_accuracy']:.1f}%")
            b_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tbl_recent.setItem(r, 3, w_item)
            self.tbl_recent.setItem(r, 4, b_item)

        self.lbl_cls_footer.setText(
            f"Lifetime Moves Classified:   Brilliant {cls['Brilliant']}   |   Great {cls['Great']}   |   "
            f"Best {cls['Best']}   |   Inaccuracy {cls['Inaccuracy']}   |   Mistake {cls['Mistake']}   |   Blunder {cls['Blunder']}"
        )

    def _on_recent_game_activated(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._recent_games):
            pgn = self._recent_games[row].get("pgn", "")
            if pgn:
                self.open_pgn_requested.emit(pgn)
