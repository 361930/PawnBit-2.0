from typing import Dict, List, Optional, Tuple

import chess
import chess.svg
from PyQt6.QtCore import QByteArray, QEasingCurve, QPointF, QRectF, Qt, QTimer, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QMouseEvent, QPainter
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from board_renderer import ChessThemeCatalog, _square_to_grid, render_board_on_painter
from themes import BOARD_THEMES


class _BoardCanvas(QWidget):
    """
    Renders a chess position using integrated Chess.com PNG boards & pieces
    (or vector SVG fallback), with support for:
    - Interactive click-to-move (for Retry Mistakes & Blunder Puzzles)
    - Right-click square highlights & right-click-drag custom annotation arrows
    - Board control heatmap, on-board move classification badges, & smooth animations
    """

    move_attempted = pyqtSignal(object)  # chess.Move
    annotations_changed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._svg_renderer = QSvgRenderer()
        self._use_svg = False
        self._board = chess.Board()
        self._board_theme = "9rdwe"
        self._piece_theme = "classic"
        self._flipped = False
        self._show_coords = True
        self._arrows: List[Tuple[str, str]] = []
        self._heatmap = False
        self._move_badge: Optional[Tuple[int, str, str]] = None

        # Interactive & annotation state
        self._interactive = False
        self._selected_sq: Optional[int] = None
        self._legal_targets: List[int] = []
        self._user_highlights: Dict[int, str] = {}
        self._user_arrows: List[Tuple[str, str]] = []
        self._right_drag_start: Optional[int] = None

        # Smooth slide animation
        self._anim_piece: Optional[Tuple[int, QPointF, str]] = None
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(135)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim_step)
        self._anim.finished.connect(self._on_anim_done)
        self._anim_meta: Optional[Tuple[int, QPointF, QPointF, str]] = None

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(220, 220)

    def _board_geometry(self) -> Tuple[float, float, float]:
        side = min(self.width(), self.height())
        x0 = (self.width() - side) / 2.0
        y0 = (self.height() - side) / 2.0
        return x0, y0, side / 8.0

    def _pos_to_square(self, pos: QPointF) -> Optional[int]:
        x0, y0, sq = self._board_geometry()
        if sq <= 0:
            return None
        col = int((pos.x() - x0) // sq)
        row = int((pos.y() - y0) // sq)
        if not (0 <= col < 8 and 0 <= row < 8):
            return None
        file_idx = (7 - col) if self._flipped else col
        rank_idx = row if self._flipped else (7 - row)
        return chess.square(file_idx, rank_idx)

    def _annotation_color_for_modifiers(self, mods) -> str:
        if mods & Qt.KeyboardModifier.ShiftModifier:
            return "#22C55E"  # Green
        if mods & Qt.KeyboardModifier.ControlModifier:
            return "#EF4444"  # Red
        if mods & Qt.KeyboardModifier.AltModifier:
            return "#3B82F6"  # Blue
        return "#F59E0B"  # Default Chess.com Orange

    def set_interactive(self, enabled: bool) -> None:
        self._interactive = bool(enabled)
        self._selected_sq = None
        self._legal_targets = []
        self.setCursor(Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ArrowCursor)
        self.update()

    def set_heatmap(self, enabled: bool) -> None:
        self._heatmap = bool(enabled)
        self.update()

    def set_move_badge(self, badge: Optional[Tuple[int, str, str]]) -> None:
        self._move_badge = badge
        self.update()

    def get_user_annotations(self) -> Tuple[Dict[int, str], List[Tuple[str, str]]]:
        return dict(self._user_highlights), list(self._user_arrows)

    def set_user_annotations(self, highlights: Dict[int, str], arrows: List[Tuple[str, str]]) -> None:
        self._user_highlights = dict(highlights)
        self._user_arrows = list(arrows)
        self.update()

    def clear_user_annotations(self) -> None:
        if self._user_highlights or self._user_arrows:
            self._user_highlights.clear()
            self._user_arrows.clear()
            self.annotations_changed.emit()
            self.update()

    def start_slide_animation(self, from_sq: int, to_sq: int, piece_sym: str) -> None:
        if self._use_svg:
            return
        c1, r1 = _square_to_grid(from_sq, self._flipped)
        c2, r2 = _square_to_grid(to_sq, self._flipped)
        self._anim.stop()
        self._anim_meta = (to_sq, QPointF(float(c1), float(r1)), QPointF(float(c2), float(r2)), piece_sym)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()

    def _on_anim_step(self, val) -> None:
        if self._anim_meta is None:
            return
        to_sq, p1, p2, sym = self._anim_meta
        t = float(val)
        cur = QPointF(p1.x() + (p2.x() - p1.x()) * t, p1.y() + (p2.y() - p1.y()) * t)
        self._anim_piece = (to_sq, cur, sym)
        self.update()

    def _on_anim_done(self) -> None:
        self._anim_piece = None
        self._anim_meta = None
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        sq = self._pos_to_square(event.position())
        if sq is None:
            return

        if event.button() == Qt.MouseButton.RightButton:
            self._right_drag_start = sq
            return

        if event.button() == Qt.MouseButton.LeftButton:
            if not self._interactive:
                # Left-click clears custom annotations (Chess.com behavior)
                self.clear_user_annotations()
                return

            # Interactive click-to-move
            if self._selected_sq is not None and sq in self._legal_targets:
                mv = chess.Move(self._selected_sq, sq)
                # Auto-promote to Queen if promotion move
                if mv not in self._board.legal_moves:
                    promo = chess.Move(self._selected_sq, sq, promotion=chess.QUEEN)
                    if promo in self._board.legal_moves:
                        mv = promo
                self._selected_sq = None
                self._legal_targets = []
                self.update()
                if mv in self._board.legal_moves:
                    self.move_attempted.emit(mv)
                return

            piece = self._board.piece_at(sq)
            if piece is not None and piece.color == self._board.turn:
                self._selected_sq = sq
                self._legal_targets = [m.to_square for m in self._board.legal_moves if m.from_square == sq]
            else:
                self._selected_sq = None
                self._legal_targets = []
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton and self._right_drag_start is not None:
            end_sq = self._pos_to_square(event.position())
            start_sq = self._right_drag_start
            self._right_drag_start = None
            if end_sq is None:
                return
            col = self._annotation_color_for_modifiers(event.modifiers())
            if end_sq == start_sq:
                if start_sq in self._user_highlights and self._user_highlights[start_sq] == col:
                    del self._user_highlights[start_sq]
                else:
                    self._user_highlights[start_sq] = col
            else:
                uci = chess.square_name(start_sq) + chess.square_name(end_sq)
                pair = (uci, col)
                existing = [a for a in self._user_arrows if a[0] == uci]
                if existing:
                    self._user_arrows = [a for a in self._user_arrows if a[0] != uci]
                    if existing[0][1] != col:
                        self._user_arrows.append(pair)
                else:
                    self._user_arrows.append(pair)
            self.annotations_changed.emit()
            self.update()

    def set_state(
        self,
        board: chess.Board,
        board_theme: str,
        piece_theme: str,
        flipped: bool,
        show_coords: bool,
        arrows: List[Tuple[str, str]],
    ) -> None:
        self._board = board.copy()
        self._board_theme = board_theme
        self._piece_theme = piece_theme
        self._flipped = flipped
        self._show_coords = show_coords
        self._arrows = list(arrows)
        self._selected_sq = None
        self._legal_targets = []

        if piece_theme == "svg_vector" or ChessThemeCatalog.get_piece_pixmap(piece_theme, "P") is None:
            self._use_svg = True
            last_move = board.peek() if board.move_stack else None
            check_sq = board.king(board.turn) if board.is_check() else None
            t = BOARD_THEMES.get(board_theme, BOARD_THEMES["chesscom_green"])
            svg_arrows = []
            for uci, col in (self._arrows + self._user_arrows):
                try:
                    mv = chess.Move.from_uci(uci)
                    svg_arrows.append(chess.svg.Arrow(mv.from_square, mv.to_square, color=col))
                except Exception:
                    continue
            svg = chess.svg.board(
                board=board,
                orientation=chess.BLACK if flipped else chess.WHITE,
                lastmove=last_move,
                check=check_sq,
                arrows=svg_arrows,
                coordinates=show_coords,
                colors={
                    "square light": t["light"],
                    "square dark": t["dark"],
                    "square light lastmove": t["last_light"],
                    "square dark lastmove": t["last_dark"],
                },
                size=512,
            )
            self._svg_renderer.load(QByteArray(svg.encode("utf-8")))
        else:
            self._use_svg = False

        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        if self._use_svg:
            if self._svg_renderer.isValid():
                side = min(self.width(), self.height())
                x = (self.width() - side) / 2.0
                y = (self.height() - side) / 2.0
                self._svg_renderer.render(painter, QRectF(x, y, side, side))
        else:
            render_board_on_painter(
                painter=painter,
                rect=QRectF(0, 0, self.width(), self.height()),
                board=self._board,
                board_theme=self._board_theme,
                piece_theme=self._piece_theme,
                flipped=self._flipped,
                show_coordinates=self._show_coords,
                arrows=self._arrows + self._user_arrows,
                heatmap=self._heatmap,
                move_badge=self._move_badge,
                square_highlights=self._user_highlights,
                selected_square=self._selected_sq,
                legal_targets=self._legal_targets,
                anim_piece=self._anim_piece,
            )
        painter.end()


class ChessBoardWidget(QWidget):
    """
    Interactive visual chessboard supporting 37 Chess.com boards, 40 piece sets,
    playback controls, click-to-move, right-click annotations, heatmap, move badges,
    smooth piece animations, and audio cues.
    """

    ply_changed = pyqtSignal(int)
    orientation_changed = pyqtSignal(bool)  # True = White on bottom
    move_attempted = pyqtSignal(object)  # chess.Move
    annotations_changed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None, show_controls: bool = True):
        super().__init__(parent)
        self._base_fen: str = chess.STARTING_FEN
        self._moves: List[chess.Move] = []
        self._current_ply: int = 0
        self._flipped: bool = False
        self._board_theme_key: str = "9rdwe"
        self._piece_theme_key: str = "classic"
        self._show_coordinates: bool = True
        self._enable_animations: bool = True
        self._arrows: List[Tuple[str, str]] = []

        self._play_timer = QTimer(self)
        self._play_timer.setInterval(750)
        self._play_timer.timeout.connect(self._on_auto_step)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.canvas = _BoardCanvas(self)
        self.canvas.move_attempted.connect(self.move_attempted.emit)
        self.canvas.annotations_changed.connect(self.annotations_changed.emit)
        layout.addWidget(self.canvas, 1)

        self.controls_widget = QWidget(self)
        ctrl_layout = QHBoxLayout(self.controls_widget)
        ctrl_layout.setContentsMargins(0, 2, 0, 0)
        ctrl_layout.setSpacing(6)

        self.btn_first = QPushButton("|<")
        self.btn_first.setObjectName("NavButton")
        self.btn_first.setToolTip("First position (Home)")
        self.btn_first.clicked.connect(self.go_first)

        self.btn_prev = QPushButton("<")
        self.btn_prev.setObjectName("NavButton")
        self.btn_prev.setToolTip("Previous move (Left Arrow)")
        self.btn_prev.clicked.connect(self.go_prev)

        self.btn_play = QPushButton("Play")
        self.btn_play.setObjectName("NavButton")
        self.btn_play.setToolTip("Auto-play sequence")
        self.btn_play.clicked.connect(self.toggle_play)

        self.btn_next = QPushButton(">")
        self.btn_next.setObjectName("NavButton")
        self.btn_next.setToolTip("Next move (Right Arrow)")
        self.btn_next.clicked.connect(self.go_next)

        self.btn_last = QPushButton(">|")
        self.btn_last.setObjectName("NavButton")
        self.btn_last.setToolTip("Latest position (End)")
        self.btn_last.clicked.connect(self.go_last)

        self.btn_flip = QPushButton("Flip")
        self.btn_flip.setObjectName("NavButton")
        self.btn_flip.setToolTip("Flip board orientation (F)")
        self.btn_flip.clicked.connect(self.toggle_flip)

        self.btn_copy_fen = QPushButton("FEN")
        self.btn_copy_fen.setObjectName("NavButton")
        self.btn_copy_fen.setToolTip("Copy current FEN to clipboard")
        self.btn_copy_fen.clicked.connect(self.copy_current_fen)

        self.ply_label = QLabel("0 / 0")
        self.ply_label.setObjectName("MutedLabel")
        self.ply_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        for btn in (
            self.btn_first,
            self.btn_prev,
            self.btn_play,
            self.btn_next,
            self.btn_last,
            self.btn_flip,
            self.btn_copy_fen,
        ):
            ctrl_layout.addWidget(btn)
        ctrl_layout.addStretch(1)
        ctrl_layout.addWidget(self.ply_label)

        layout.addWidget(self.controls_widget)
        self.controls_widget.setVisible(show_controls)

        self._render()

    def apply_settings(self, board_cfg: dict) -> None:
        self._board_theme_key = board_cfg.get("theme", "9rdwe")
        self._piece_theme_key = board_cfg.get("piece_theme", "classic")
        self._show_coordinates = bool(board_cfg.get("show_coordinates", True))
        self._enable_animations = bool(board_cfg.get("enable_animations", True))
        self._render()

    def set_interactive(self, enabled: bool) -> None:
        self.canvas.set_interactive(enabled)

    def set_heatmap(self, enabled: bool) -> None:
        self.canvas.set_heatmap(enabled)

    def set_move_badge(self, badge: Optional[Tuple[int, str, str]]) -> None:
        self.canvas.set_move_badge(badge)

    def get_user_annotations(self) -> Tuple[Dict[int, str], List[Tuple[str, str]]]:
        return self.canvas.get_user_annotations()

    def set_user_annotations(self, highlights: Dict[int, str], arrows: List[Tuple[str, str]]) -> None:
        self.canvas.set_user_annotations(highlights, arrows)

    def clear_user_annotations(self) -> None:
        self.canvas.clear_user_annotations()

    def set_flipped(self, flipped: bool) -> None:
        if self._flipped != flipped:
            self._flipped = flipped
            self.orientation_changed.emit(not self._flipped)
            self._render()

    def toggle_flip(self) -> None:
        self.set_flipped(not self._flipped)

    def set_game_moves(
        self,
        moves: List[chess.Move],
        base_fen: str = chess.STARTING_FEN,
        jump_to_end: bool = True,
        arrows: Optional[List[Tuple[str, str]]] = None,
    ) -> None:
        self.stop_play()
        self._base_fen = base_fen
        self._moves = list(moves)
        if jump_to_end:
            self._current_ply = len(self._moves)
        else:
            self._current_ply = min(self._current_ply, len(self._moves))
        if arrows is not None:
            self._arrows = list(arrows)
        self._render()

    def set_arrows_from_uci(self, uci_color_pairs: List[Tuple[str, str]]) -> None:
        self._arrows = list(uci_color_pairs)
        self._render()

    def clear_arrows(self) -> None:
        self._arrows = []
        self._render()

    def current_ply(self) -> int:
        return self._current_ply

    def total_plies(self) -> int:
        return len(self._moves)

    def current_board(self) -> chess.Board:
        board = chess.Board(self._base_fen)
        for mv in self._moves[: self._current_ply]:
            if mv in board.legal_moves:
                board.push(mv)
            else:
                break
        return board

    def go_to_ply(self, ply: int, emit: bool = True, play_fx: bool = False) -> None:
        clamped = max(0, min(len(self._moves), ply))
        prev_ply = self._current_ply
        self._current_ply = clamped
        board_after = self.current_board()

        # Optional smooth piece slide on single-ply forward step
        if play_fx and clamped == prev_ply + 1 and clamped > 0:
            mv = self._moves[clamped - 1]
            moved_piece = board_after.piece_at(mv.to_square)
            if self._enable_animations and moved_piece is not None:
                self.canvas.start_slide_animation(mv.from_square, mv.to_square, moved_piece.symbol())

        self._render()
        if emit:
            self.ply_changed.emit(self._current_ply)

    def go_first(self) -> None:
        self.stop_play()
        self.go_to_ply(0)

    def go_prev(self) -> None:
        self.stop_play()
        self.go_to_ply(self._current_ply - 1)

    def go_next(self) -> None:
        self.stop_play()
        self.go_to_ply(self._current_ply + 1, play_fx=True)

    def go_last(self) -> None:
        self.stop_play()
        self.go_to_ply(len(self._moves))

    def toggle_play(self) -> None:
        if self._play_timer.isActive():
            self.stop_play()
        else:
            if self._current_ply >= len(self._moves):
                self.go_to_ply(0)
            self._play_timer.start()
            self.btn_play.setText("Pause")

    def stop_play(self) -> None:
        if self._play_timer.isActive():
            self._play_timer.stop()
        self.btn_play.setText("Play")

    def _on_auto_step(self) -> None:
        if self._current_ply < len(self._moves):
            self.go_to_ply(self._current_ply + 1, play_fx=True)
        else:
            self.stop_play()

    def copy_current_fen(self) -> None:
        QApplication.clipboard().setText(self.current_board().fen())

    def _render(self) -> None:
        board = self.current_board()
        self.canvas.set_state(
            board=board,
            board_theme=self._board_theme_key,
            piece_theme=self._piece_theme_key,
            flipped=self._flipped,
            show_coords=self._show_coordinates,
            arrows=self._arrows,
        )
        move_num = (self._current_ply + 1) // 2
        total_moves = (len(self._moves) + 1) // 2
        self.ply_label.setText(f"Move {move_num}/{total_moves}")
