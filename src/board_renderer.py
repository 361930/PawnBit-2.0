import json
import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import chess
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)

ASSETS_CHESS_THEMES_DIR = Path(__file__).resolve().parent / "assets" / "chess_themes"
BOARDS_DIR = ASSETS_CHESS_THEMES_DIR / "boards"
PIECES_DIR = ASSETS_CHESS_THEMES_DIR / "pieces"
MANIFEST_FILE = ASSETS_CHESS_THEMES_DIR / "manifest.json"

PIECE_FILE_MAP = {
    "r": "br.png",
    "n": "bn.png",
    "b": "bb.png",
    "q": "bq.png",
    "k": "bk.png",
    "p": "bp.png",
    "R": "wr.png",
    "N": "wn.png",
    "B": "wb.png",
    "Q": "wq.png",
    "K": "wk.png",
    "P": "wp.png",
}

FALLBACK_BOARD_COLORS: Dict[str, Tuple[str, str]] = {
    "chesscom_green": ("#EBECD0", "#779556"),
    "walnut_flat": ("#F0D9B5", "#B58863"),
    "slate_blue": ("#DEE3E6", "#8CA2AD"),
    "midnight": ("#9FA8B8", "#4A5568"),
}


class ChessThemeCatalog:
    """Loads and caches the integrated Chess.com board and piece themes."""

    _manifest_cache: Optional[Dict[str, Dict[str, str]]] = None
    _board_pixmaps: Dict[str, QPixmap] = {}
    _piece_pixmaps: Dict[Tuple[str, str], QPixmap] = {}

    @classmethod
    def get_manifest(cls) -> Dict[str, Dict[str, str]]:
        if cls._manifest_cache is not None:
            return cls._manifest_cache

        boards: Dict[str, str] = {}
        pieces: Dict[str, str] = {}

        if MANIFEST_FILE.exists():
            try:
                data = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
                boards = dict(data.get("boards", {}))
                pieces = dict(data.get("pieces", {}))
            except Exception as exc:
                print(f"[ChessThemeCatalog] Failed reading manifest: {exc}")

        # Auto-discover any extra PNGs/folders if manifest is missing
        if not boards and BOARDS_DIR.exists():
            for p in sorted(BOARDS_DIR.glob("*.png")):
                boards[p.stem] = p.stem.replace("_", " ").title()
        if not pieces and PIECES_DIR.exists():
            for d in sorted(PIECES_DIR.iterdir()):
                if d.is_dir():
                    pieces[d.name] = d.name.replace("_", " ").title()

        # Always provide vector SVG fallback option
        pieces_with_svg = {"svg_vector": "Vector SVG (Built-in)"}
        pieces_with_svg.update(pieces)

        cls._manifest_cache = {"boards": boards, "pieces": pieces_with_svg}
        return cls._manifest_cache

    @classmethod
    def get_boards(cls) -> Dict[str, str]:
        return cls.get_manifest()["boards"]

    @classmethod
    def get_pieces(cls) -> Dict[str, str]:
        return cls.get_manifest()["pieces"]

    @classmethod
    def get_board_pixmap(cls, board_key: str) -> Optional[QPixmap]:
        if board_key in cls._board_pixmaps:
            pix = cls._board_pixmaps[board_key]
            return pix if not pix.isNull() else None

        path = BOARDS_DIR / f"{board_key}.png"
        if path.exists():
            pix = QPixmap(str(path))
            cls._board_pixmaps[board_key] = pix
            return pix if not pix.isNull() else None
        return None

    @classmethod
    def get_piece_pixmap(cls, piece_theme: str, fen_char: str) -> Optional[QPixmap]:
        cache_key = (piece_theme, fen_char)
        if cache_key in cls._piece_pixmaps:
            pix = cls._piece_pixmaps[cache_key]
            return pix if not pix.isNull() else None

        filename = PIECE_FILE_MAP.get(fen_char)
        if not filename:
            return None
        path = PIECES_DIR / piece_theme / filename
        if path.exists():
            pix = QPixmap(str(path))
            cls._piece_pixmaps[cache_key] = pix
            return pix if not pix.isNull() else None
        return None


def _square_to_grid(square: chess.Square, flipped: bool) -> Tuple[int, int]:
    """Return (col 0..7, row 0..7) from top-left for a chess.Square."""
    file_idx = chess.square_file(square)
    rank_idx = chess.square_rank(square)
    if flipped:
        return 7 - file_idx, rank_idx
    return file_idx, 7 - rank_idx


def _draw_arrow(
    painter: QPainter,
    start_pt: QPointF,
    end_pt: QPointF,
    sq_size: float,
    color_hex: str,
    alpha: int = 205,
) -> None:
    dx = end_pt.x() - start_pt.x()
    dy = end_pt.y() - start_pt.y()
    length = math.hypot(dx, dy)
    head_len = sq_size * 0.40
    head_w = sq_size * 0.42
    shaft_w = sq_size * 0.16

    if length < head_len * 0.7:
        return

    udx, udy = dx / length, dy / length
    pdx, pdy = -udy, udx
    neck = QPointF(end_pt.x() - head_len * udx, end_pt.y() - head_len * udy)

    poly = QPolygonF(
        [
            end_pt,
            QPointF(neck.x() + head_w / 2 * pdx, neck.y() + head_w / 2 * pdy),
            QPointF(neck.x() + shaft_w / 2 * pdx, neck.y() + shaft_w / 2 * pdy),
            QPointF(start_pt.x() + shaft_w / 2 * pdx, start_pt.y() + shaft_w / 2 * pdy),
            QPointF(start_pt.x() - shaft_w / 2 * pdx, start_pt.y() - shaft_w / 2 * pdy),
            QPointF(neck.x() - shaft_w / 2 * pdx, neck.y() - shaft_w / 2 * pdy),
            QPointF(neck.x() - head_w / 2 * pdx, neck.y() - head_w / 2 * pdy),
        ]
    )

    col = QColor(color_hex)
    if not col.isValid():
        col = QColor("#81B64C")
    col.setAlpha(alpha)
    painter.setPen(QPen(QColor(0, 0, 0, 120), 1.2))
    painter.setBrush(QBrush(col))
    painter.drawPolygon(poly)


def render_board_on_painter(
    painter: QPainter,
    rect: QRectF,
    board: chess.Board,
    board_theme: str = "9rdwe",
    piece_theme: str = "classic",
    flipped: bool = False,
    show_coordinates: bool = True,
    arrows: Optional[List[Tuple[str, str]]] = None,
    heatmap: bool = False,
    move_badge: Optional[Tuple[int, str, str]] = None,
    square_highlights: Optional[Dict[int, str]] = None,
    selected_square: Optional[int] = None,
    legal_targets: Optional[List[int]] = None,
    anim_piece: Optional[Tuple[int, QPointF, str]] = None,
) -> None:
    """
    Paint a complete chess position using integrated Chess.com board and piece PNGs,
    including last-move highlight, check glow, optional control heatmap, custom
    highlights, interactive selection/legal dots, smooth animated piece, arrows,
    and on-board Chess.com-style move classification badges.
    """
    side = min(rect.width(), rect.height())
    x0 = rect.x() + (rect.width() - side) / 2.0
    y0 = rect.y() + (rect.height() - side) / 2.0
    sq = side / 8.0
    board_rect = QRectF(x0, y0, side, side)

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    # 1. Board texture or fallback squares
    board_pix = ChessThemeCatalog.get_board_pixmap(board_theme)
    if board_pix is not None:
        if flipped:
            painter.save()
            painter.translate(x0 + side / 2.0, y0 + side / 2.0)
            painter.rotate(180)
            painter.drawPixmap(QRectF(-side / 2.0, -side / 2.0, side, side), board_pix, QRectF(board_pix.rect()))
            painter.restore()
        else:
            painter.drawPixmap(board_rect, board_pix, QRectF(board_pix.rect()))
    else:
        light_hex, dark_hex = FALLBACK_BOARD_COLORS.get(board_theme, ("#EBECD0", "#779556"))
        c_light, c_dark = QColor(light_hex), QColor(dark_hex)
        for r in range(8):
            for c in range(8):
                painter.fillRect(QRectF(x0 + c * sq, y0 + r * sq, sq, sq), c_light if (r + c) % 2 == 0 else c_dark)

    # 1b. Optional Board Control Heatmap
    if heatmap:
        for sq_idx in chess.SQUARES:
            w_att = len(board.attackers(chess.WHITE, sq_idx))
            b_att = len(board.attackers(chess.BLACK, sq_idx))
            if w_att == 0 and b_att == 0:
                continue
            col, row = _square_to_grid(sq_idx, flipped)
            if w_att > b_att:
                alpha = min(145, 45 + (w_att - b_att) * 32)
                tint = QColor(34, 197, 94, alpha)
            elif b_att > w_att:
                alpha = min(145, 45 + (b_att - w_att) * 32)
                tint = QColor(239, 68, 68, alpha)
            else:
                tint = QColor(245, 158, 11, 75)
            painter.fillRect(QRectF(x0 + col * sq, y0 + row * sq, sq, sq), tint)

    # 2. Last-move highlight
    if board.move_stack:
        last_mv = board.peek()
        hl = QColor(246, 246, 105, 115)
        for sq_idx in (last_mv.from_square, last_mv.to_square):
            col, row = _square_to_grid(sq_idx, flipped)
            painter.fillRect(QRectF(x0 + col * sq, y0 + row * sq, sq, sq), hl)

    # 2b. Custom right-click square highlights
    if square_highlights:
        for sq_idx, hex_col in square_highlights.items():
            col, row = _square_to_grid(sq_idx, flipped)
            c = QColor(hex_col)
            c.setAlpha(135)
            painter.fillRect(QRectF(x0 + col * sq, y0 + row * sq, sq, sq), c)

    # 2c. Interactive selected square highlight
    if selected_square is not None:
        col, row = _square_to_grid(selected_square, flipped)
        painter.fillRect(QRectF(x0 + col * sq, y0 + row * sq, sq, sq), QColor(56, 189, 248, 130))

    # 3. King in check radial glow
    if board.is_check():
        king_sq = board.king(board.turn)
        if king_sq is not None:
            col, row = _square_to_grid(king_sq, flipped)
            cx = x0 + (col + 0.5) * sq
            cy = y0 + (row + 0.5) * sq
            grad = QRadialGradient(cx, cy, sq * 0.65)
            grad.setColorAt(0.0, QColor(255, 40, 40, 220))
            grad.setColorAt(0.7, QColor(220, 20, 20, 110))
            grad.setColorAt(1.0, QColor(220, 20, 20, 0))
            painter.fillRect(QRectF(x0 + col * sq, y0 + row * sq, sq, sq), QBrush(grad))

    # 4. Coordinates
    if show_coordinates and sq >= 22:
        font_sz = max(7, int(sq * 0.19))
        painter.setFont(QFont("Segoe UI", font_sz, QFont.Weight.Bold))
        files = "hgfedcba" if flipped else "abcdefgh"
        ranks = "12345678" if flipped else "87654321"
        for i in range(8):
            painter.setPen(QColor(255, 255, 255, 210) if i % 2 == 1 else QColor(30, 30, 30, 200))
            painter.drawText(
                QRectF(x0 + 3, y0 + i * sq + 2, sq * 0.4, sq * 0.4),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                ranks[i],
            )
            painter.setPen(QColor(255, 255, 255, 210) if i % 2 == 0 else QColor(30, 30, 30, 200))
            painter.drawText(
                QRectF(x0 + i * sq, y0 + 7 * sq, sq - 3, sq - 2),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                files[i],
            )

    # 5. Pieces
    skip_sq = anim_piece[0] if anim_piece is not None else None
    for square, piece in board.piece_map().items():
        if square == skip_sq:
            continue
        col, row = _square_to_grid(square, flipped)
        pix = ChessThemeCatalog.get_piece_pixmap(piece_theme, piece.symbol())
        if pix is not None:
            pad = sq * 0.04
            target = QRectF(x0 + col * sq + pad, y0 + row * sq + pad, sq - 2 * pad, sq - 2 * pad)
            painter.drawPixmap(target, pix, QRectF(pix.rect()))

    # 5b. Sliding animated piece (if active)
    if anim_piece is not None:
        _, norm_pt, sym = anim_piece
        pix = ChessThemeCatalog.get_piece_pixmap(piece_theme, sym)
        if pix is not None:
            pad = sq * 0.04
            px = x0 + norm_pt.x() * sq + pad
            py = y0 + norm_pt.y() * sq + pad
            painter.drawPixmap(QRectF(px, py, sq - 2 * pad, sq - 2 * pad), pix, QRectF(pix.rect()))

    # 5c. Interactive legal move target indicators
    if legal_targets:
        for t_sq in legal_targets:
            col, row = _square_to_grid(t_sq, flipped)
            cx = x0 + (col + 0.5) * sq
            cy = y0 + (row + 0.5) * sq
            if board.piece_at(t_sq) is not None:
                painter.setPen(QPen(QColor(15, 23, 42, 130), max(3.0, sq * 0.08)))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(cx, cy), sq * 0.42, sq * 0.42)
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(15, 23, 42, 115)))
                painter.drawEllipse(QPointF(cx, cy), sq * 0.16, sq * 0.16)

    # 6. Arrows (drawn on top of pieces)
    if arrows:
        for uci, color_hex in arrows:
            try:
                mv = chess.Move.from_uci(uci)
                c1, r1 = _square_to_grid(mv.from_square, flipped)
                c2, r2 = _square_to_grid(mv.to_square, flipped)
                p1 = QPointF(x0 + (c1 + 0.5) * sq, y0 + (r1 + 0.5) * sq)
                p2 = QPointF(x0 + (c2 + 0.5) * sq, y0 + (r2 + 0.5) * sq)
                _draw_arrow(painter, p1, p2, sq, color_hex)
            except Exception:
                continue

    # 7. Chess.com-style On-Board Move Classification Badge
    if move_badge is not None and sq >= 26:
        b_sq, sym, color_hex = move_badge
        col, row = _square_to_grid(b_sq, flipped)
        radius = max(9.0, sq * 0.21)
        cx = x0 + (col + 1.0) * sq - radius * 0.72
        cy = y0 + row * sq + radius * 0.72
        badge_col = QColor(color_hex)
        painter.setPen(QPen(QColor("#FFFFFF"), 1.6))
        painter.setBrush(QBrush(badge_col))
        painter.drawEllipse(QPointF(cx, cy), radius, radius)

        painter.setPen(QColor("#FFFFFF"))
        painter.setFont(QFont("Segoe UI", max(7, int(radius * 0.85)), QFont.Weight.ExtraBold))
        painter.drawText(
            QRectF(cx - radius, cy - radius, radius * 2, radius * 2),
            Qt.AlignmentFlag.AlignCenter,
            sym,
        )

    painter.restore()
