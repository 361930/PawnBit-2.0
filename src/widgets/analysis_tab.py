import io
from typing import Callable, Dict, List, Optional, Tuple

import chess
import chess.pgn
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPixmap
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from chess_apis import OnlineGamesWorker
from config_manager import DEFAULT_ARROW_COLORS, ConfigManager
from database import PawnBitDatabase
from pgn_analyzer import (
    CLASSIFICATION_META,
    MaxAnalysisWorker,
    PGNAnalysisWorker,
    ThreatAnalysisWorker,
    parse_pgn_game,
)
from themes import get_brand_asset
from widgets.chessboard import ChessBoardWidget
from widgets.eval_bar import EvalBarWidget
from widgets.eval_graph import EvalGraphWidget


class PastePGNDialog(QDialog):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Paste PGN")
        self.resize(540, 360)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addWidget(QLabel("Paste your PGN text or move list (e.g. 1. e4 e5 2. Nf3 Nc6):"))
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText('[Event "Live Chess"]\n1. e4 e5 2. Nf3 Nc6 ...')
        layout.addWidget(self.editor, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def pgn_text(self) -> str:
        return self.editor.toPlainText().strip()


class OnlineArchiveDialog(QDialog):
    """Fetch recent games directly from Chess.com or Lichess by username (free public API)."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Import Online Game (Chess.com / Lichess)")
        self.resize(680, 440)
        self._games: List[Dict] = []
        self._worker: Optional[OnlineGamesWorker] = None
        self.selected_pgn: str = ""

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.cmb_platform = QComboBox()
        self.cmb_platform.addItem("Chess.com", "chesscom")
        self.cmb_platform.addItem("Lichess.org", "lichess")
        self.txt_username = QLineEdit()
        self.txt_username.setPlaceholderText("Enter Chess.com or Lichess username...")
        self.txt_username.returnPressed.connect(self._on_fetch)
        self.btn_fetch = QPushButton("Fetch Games")
        self.btn_fetch.setObjectName("PrimaryButton")
        self.btn_fetch.clicked.connect(self._on_fetch)
        top.addWidget(self.cmb_platform)
        top.addWidget(self.txt_username, 1)
        top.addWidget(self.btn_fetch)
        layout.addLayout(top)

        self.lbl_status = QLabel("Enter a username and click Fetch Games (uses free public APIs).")
        self.lbl_status.setObjectName("MutedLabel")
        layout.addWidget(self.lbl_status)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Date", "White", "Black", "Result", "Time"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 118)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(3, 90)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(4, 72)
        self.table.cellDoubleClicked.connect(self._on_choose)
        layout.addWidget(self.table, 1)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_choose)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _on_fetch(self) -> None:
        user = self.txt_username.text().strip()
        if not user:
            return
        self.btn_fetch.setEnabled(False)
        self.lbl_status.setText(f"Fetching recent games for '{user}'...")
        self._worker = OnlineGamesWorker(self.cmb_platform.currentData(), user, limit=25, parent=self)
        self._worker.loaded.connect(self._on_loaded)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_loaded(self, games: List[Dict]) -> None:
        self.btn_fetch.setEnabled(True)
        self._games = games
        self.table.setRowCount(len(games))
        for r, g in enumerate(games):
            self.table.setItem(r, 0, QTableWidgetItem(g.get("date", "")))
            self.table.setItem(r, 1, QTableWidgetItem(g.get("white", "")))
            self.table.setItem(r, 2, QTableWidgetItem(g.get("black", "")))
            self.table.setItem(r, 3, QTableWidgetItem(g.get("result", "")))
            self.table.setItem(r, 4, QTableWidgetItem(g.get("time_control", "")))
        self.lbl_status.setText(f"Loaded {len(games)} recent games. Double-click or select a game and click OK.")

    def _on_error(self, msg: str) -> None:
        self.btn_fetch.setEnabled(True)
        self.lbl_status.setText(f"Failed to fetch games: {msg}")

    def _on_choose(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._games):
            self.selected_pgn = self._games[row].get("pgn", "")
            self.accept()


class AnalysisSequenceRow(QFrame):
    """Selectable top-engine sequence card inside Analysis mode with step-through preview."""

    preview_requested = pyqtSignal(dict)

    def __init__(self, line_info: Dict, accent_hex: str, badge_text: Optional[str] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.line_info = line_info
        self.setObjectName("Card")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(5)

        top = QHBoxLayout()
        top.setSpacing(8)

        label_txt = badge_text or f"#{int(line_info.get('rank', 0)) + 1}"
        badge = QLabel(label_txt)
        badge.setMinimumWidth(30)
        badge.setFixedHeight(22)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(
            f"background-color: {accent_hex}; color: #FFFFFF; border-radius: 5px; padding: 0 6px; font-weight: 800; font-size: 8.5pt;"
        )
        top.addWidget(badge)

        mv_lbl = QLabel(line_info.get("move", ""))
        mv_lbl.setStyleSheet("font-weight: 800; font-size: 10.5pt;")
        top.addWidget(mv_lbl)

        ev_lbl = QLabel(line_info.get("eval_str", "0.00"))
        ev_lbl.setStyleSheet(
            "padding: 2px 7px; border-radius: 5px; background: rgba(128,128,128,0.22); font-weight: 700; font-size: 9pt;"
        )
        top.addWidget(ev_lbl)
        top.addStretch(1)

        btn_preview = QPushButton("Step Line")
        btn_preview.setFixedHeight(26)
        btn_preview.setToolTip("Load this sequence on the board and step through its moves with < >")
        btn_preview.clicked.connect(lambda: self.preview_requested.emit(self.line_info))
        top.addWidget(btn_preview)
        layout.addLayout(top)

        seq_lbl = QLabel(line_info.get("sequence", ""))
        seq_lbl.setObjectName("MutedLabel")
        seq_lbl.setWordWrap(True)
        seq_lbl.setStyleSheet("font-family: 'Consolas', 'Cascadia Mono', monospace; font-size: 9pt;")
        layout.addWidget(seq_lbl)


class AnalysisTab(QWidget):
    """
    Clean Chess.com-style PGN Game Review Studio:
    - Open PGN / Paste PGN / Load Last Live Game / Import Online (Chess.com & Lichess)
    - Multi-Engine UCI selector (Stockfish, Maia, Komodo, etc.)
    - Chess.com-style Evaluation Graph, Played vs Best Move comparison, Phase Accuracy & Est. Rating
    - On-Demand Max Analysis ("Blue Line"), Show Opponent Threat, Board Control Heatmap
    - Interactive Retry Mistakes, Next Key Moment navigation, Top Engine Lines & Self-Analysis Annotations
    """

    analysis_saved = pyqtSignal()

    def __init__(
        self,
        config: ConfigManager,
        db: PawnBitDatabase,
        get_last_live_pgn: Callable[[], str],
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.config = config
        self.db = db
        self._get_last_live_pgn = get_last_live_pgn
        self._current_pgn: str = ""
        self._analysis_result: Optional[Dict] = None
        self._worker: Optional[PGNAnalysisWorker] = None
        self._max_worker: Optional[MaxAnalysisWorker] = None
        self._threat_worker: Optional[ThreatAnalysisWorker] = None

        # Modes & annotation state
        self._previewing_sequence: bool = False
        self._saved_game_ply: int = 0
        self._retry_mode: bool = False
        self._retry_target_rec: Optional[Dict] = None
        self._blue_line_data: Optional[Dict] = None
        self._threat_data: Optional[Dict] = None
        self._move_comments: Dict[int, str] = {}
        self._move_annotations: Dict[int, Tuple[Dict[int, str], List[Tuple[str, str]]]] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # --- Top Toolbar ---
        toolbar = QFrame()
        toolbar.setObjectName("Card")
        tb_layout = QHBoxLayout(toolbar)
        tb_layout.setContentsMargins(10, 8, 10, 8)
        tb_layout.setSpacing(8)

        pawn_path = get_brand_asset("chesscom_logo_pawn.png")
        if pawn_path:
            logo_lbl = QLabel()
            pix = QPixmap(pawn_path).scaled(
                22, 22, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            logo_lbl.setPixmap(pix)
            tb_layout.addWidget(logo_lbl)

        btn_open = QPushButton("Open .PGN")
        btn_open.clicked.connect(self._on_open_pgn_file)
        tb_layout.addWidget(btn_open)

        btn_paste = QPushButton("Paste")
        btn_paste.clicked.connect(self._on_paste_pgn)
        tb_layout.addWidget(btn_paste)

        btn_online = QPushButton("Import Online")
        btn_online.setToolTip("Fetch recent games from Chess.com or Lichess by username")
        btn_online.clicked.connect(self._on_import_online)
        tb_layout.addWidget(btn_online)

        btn_live = QPushButton("Last Live")
        btn_live.clicked.connect(self._on_load_last_live)
        tb_layout.addWidget(btn_live)

        btn_save_pgn = QPushButton("Save Annotated PGN")
        btn_save_pgn.setToolTip("Export PGN with your comments and drawn arrows/highlights")
        btn_save_pgn.clicked.connect(self._on_export_annotated_pgn)
        tb_layout.addWidget(btn_save_pgn)

        tb_layout.addStretch(1)

        self.cmb_engine = QComboBox()
        self.cmb_engine.setMinimumWidth(125)
        self.cmb_engine.setToolTip("Select UCI engine for Game Review & Max Analysis")
        tb_layout.addWidget(self.cmb_engine)

        tb_layout.addWidget(QLabel("Depth:"))
        self.spn_depth = QSpinBox()
        self.spn_depth.setRange(8, 22)
        self.spn_depth.setValue(int(self.config.get("analysis.depth", 14)))
        tb_layout.addWidget(self.spn_depth)

        self.btn_analyze = QPushButton("Analyze Game")
        self.btn_analyze.setObjectName("PrimaryButton")
        self.btn_analyze.clicked.connect(self._on_analyze_clicked)
        tb_layout.addWidget(self.btn_analyze)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("DangerButton")
        self.btn_cancel.hide()
        self.btn_cancel.clicked.connect(self._on_cancel_analysis)
        tb_layout.addWidget(self.btn_cancel)

        root.addWidget(toolbar)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(18)
        self.progress_bar.hide()
        root.addWidget(self.progress_bar)

        # --- Main Splitter ---
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(6)

        # ============ LEFT: BOARD + ACTION STRIP + EVAL GRAPH ============
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 6, 0)
        left_layout.setSpacing(8)

        # Sequence preview / Retry banner
        self.seq_preview_bar = QFrame()
        self.seq_preview_bar.setObjectName("Card")
        sp_layout = QHBoxLayout(self.seq_preview_bar)
        sp_layout.setContentsMargins(10, 6, 10, 6)
        sp_layout.setSpacing(8)
        self.lbl_seq_preview = QLabel("Stepping through Engine Line")
        self.lbl_seq_preview.setStyleSheet("font-weight: 700;")
        sp_layout.addWidget(self.lbl_seq_preview, 1)
        self.btn_retry_hint = QPushButton("Hint")
        self.btn_retry_hint.hide()
        self.btn_retry_hint.clicked.connect(self._on_retry_hint)
        sp_layout.addWidget(self.btn_retry_hint)
        self.btn_return_game = QPushButton("Back to Game Move")
        self.btn_return_game.setObjectName("PrimaryButton")
        self.btn_return_game.clicked.connect(self._exit_special_mode)
        sp_layout.addWidget(self.btn_return_game)
        self.seq_preview_bar.hide()
        left_layout.addWidget(self.seq_preview_bar)

        board_row = QHBoxLayout()
        board_row.setSpacing(10)

        self.eval_bar = EvalBarWidget()
        self.eval_bar.apply_settings(self.config.get("eval_bar", {}))
        board_row.addWidget(self.eval_bar)

        self.board = ChessBoardWidget()
        self.board.apply_settings(self.config.get("board", {}))
        self.board.ply_changed.connect(self._on_board_ply_changed)
        self.board.orientation_changed.connect(lambda white_bottom: self.eval_bar.set_flipped(not white_bottom))
        self.board.move_attempted.connect(self._on_retry_move_attempted)
        self.board.annotations_changed.connect(self._save_current_ply_annotations)
        board_row.addWidget(self.board, 1)
        left_layout.addLayout(board_row, 1)

        # Power Analysis Tool Strip (Max Analysis Blue Line, Key Moment, Retry Mistake, Threat, Heatmap)
        tool_strip = QHBoxLayout()
        tool_strip.setSpacing(6)

        self.btn_max_analysis = QPushButton("Max Analysis (Blue Line)")
        self.btn_max_analysis.setObjectName("TogglePill")
        self.btn_max_analysis.setCheckable(True)
        self.btn_max_analysis.setToolTip("Run deep position analysis up to depth 30 on this critical position (auto-stops when stepping)")
        self.btn_max_analysis.toggled.connect(self._on_max_analysis_toggled)
        tool_strip.addWidget(self.btn_max_analysis)

        self.btn_next_key = QPushButton("Next Key Moment")
        self.btn_next_key.setObjectName("TogglePill")
        self.btn_next_key.clicked.connect(self._on_next_key_moment)
        tool_strip.addWidget(self.btn_next_key)

        self.btn_retry = QPushButton("Retry Mistake")
        self.btn_retry.setObjectName("TogglePill")
        self.btn_retry.setToolTip("Replay the position before this mistake interactively on the board")
        self.btn_retry.clicked.connect(self._on_retry_mistake_clicked)
        tool_strip.addWidget(self.btn_retry)

        self.btn_threat = QPushButton("Show Threat")
        self.btn_threat.setObjectName("TogglePill")
        self.btn_threat.setCheckable(True)
        self.btn_threat.setToolTip("Show what the opponent threatens if it were their turn")
        self.btn_threat.toggled.connect(self._on_threat_toggled)
        tool_strip.addWidget(self.btn_threat)

        self.btn_heatmap = QPushButton("Heatmap")
        self.btn_heatmap.setObjectName("TogglePill")
        self.btn_heatmap.setCheckable(True)
        self.btn_heatmap.setToolTip("Overlay square control heatmap (Green=White, Red=Black, Amber=Contested)")
        self.btn_heatmap.toggled.connect(self.board.set_heatmap)
        tool_strip.addWidget(self.btn_heatmap)

        tool_strip.addStretch(1)
        left_layout.addLayout(tool_strip)

        self.eval_graph = EvalGraphWidget()
        self.eval_graph.ply_clicked.connect(self._on_graph_ply_clicked)
        left_layout.addWidget(self.eval_graph)

        splitter.addWidget(left_panel)

        # ============ RIGHT: ACCURACY + REVIEW CARD + COACH + SUBTABS + MOVES ============
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(6, 0, 0, 0)
        right_layout.setSpacing(8)

        # Game header + Accuracy + Est Elo + Phase Breakdown
        acc_card = QFrame()
        acc_card.setObjectName("Card")
        acc_layout = QVBoxLayout(acc_card)
        acc_layout.setContentsMargins(10, 8, 10, 8)
        acc_layout.setSpacing(6)

        self.lbl_game_title = QLabel("Load, paste, or import a game to begin Game Review")
        self.lbl_game_title.setObjectName("SectionHeader")
        acc_layout.addWidget(self.lbl_game_title)

        self.lbl_opening_phase = QLabel("Opening: —   |   Phases: —")
        self.lbl_opening_phase.setObjectName("MutedLabel")
        self.lbl_opening_phase.setWordWrap(True)
        acc_layout.addWidget(self.lbl_opening_phase)

        acc_row = QHBoxLayout()
        acc_row.setSpacing(8)
        self.lbl_white_acc = QLabel("White: —")
        self.lbl_white_acc.setStyleSheet(
            "font-weight: 700; padding: 5px 9px; border-radius: 6px; background: rgba(240,237,230,0.14);"
        )
        self.lbl_black_acc = QLabel("Black: —")
        self.lbl_black_acc.setStyleSheet(
            "font-weight: 700; padding: 5px 9px; border-radius: 6px; background: rgba(80,84,92,0.35);"
        )
        acc_row.addWidget(self.lbl_white_acc, 1)
        acc_row.addWidget(self.lbl_black_acc, 1)
        acc_layout.addLayout(acc_row)
        right_layout.addWidget(acc_card)

        # Played vs Best Move Review Card
        review_card = QFrame()
        review_card.setObjectName("Card")
        rev_layout = QVBoxLayout(review_card)
        rev_layout.setContentsMargins(12, 10, 12, 10)
        rev_layout.setSpacing(8)

        head_row = QHBoxLayout()
        head_row.setSpacing(10)
        self.lbl_move_badge = QLabel("—")
        self.lbl_move_badge.setFixedSize(36, 36)
        self.lbl_move_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_move_badge.setStyleSheet(
            "font-size: 12pt; font-weight: 800; border-radius: 18px; background: #3A3D45; color: #FFFFFF;"
        )
        head_row.addWidget(self.lbl_move_badge)

        head_text = QVBoxLayout()
        head_text.setSpacing(2)
        self.lbl_move_headline = QLabel("Select a move to inspect")
        self.lbl_move_headline.setStyleSheet("font-weight: 800; font-size: 10.5pt;")
        self.lbl_move_sub = QLabel("Played vs. Engine Best move details appear here.")
        self.lbl_move_sub.setObjectName("MutedLabel")
        self.lbl_move_sub.setWordWrap(True)
        head_text.addWidget(self.lbl_move_headline)
        head_text.addWidget(self.lbl_move_sub)
        head_row.addLayout(head_text, 1)
        rev_layout.addLayout(head_row)

        compare_row = QHBoxLayout()
        compare_row.setSpacing(8)
        self.played_box = QFrame()
        self.played_box.setStyleSheet(
            "background: rgba(255,255,255,0.05); border: 1px solid rgba(150,150,150,0.3); border-radius: 8px;"
        )
        pb_l = QVBoxLayout(self.played_box)
        pb_l.setContentsMargins(8, 6, 8, 6)
        pb_l.setSpacing(1)
        lbl_p_hdr = QLabel("PLAYED MOVE")
        lbl_p_hdr.setStyleSheet("font-size: 7.5pt; font-weight: 700; color: #9CA3AF;")
        self.lbl_played_val = QLabel("—")
        self.lbl_played_val.setStyleSheet("font-size: 10.5pt; font-weight: 800;")
        pb_l.addWidget(lbl_p_hdr)
        pb_l.addWidget(self.lbl_played_val)

        self.best_box = QFrame()
        self.best_box.setStyleSheet(
            "background: rgba(129,182,76,0.12); border: 1px solid #81B64C; border-radius: 8px;"
        )
        bb_l = QVBoxLayout(self.best_box)
        bb_l.setContentsMargins(8, 6, 8, 6)
        bb_l.setSpacing(1)
        lbl_b_hdr = QLabel("ENGINE BEST MOVE")
        lbl_b_hdr.setStyleSheet("font-size: 7.5pt; font-weight: 700; color: #81B64C;")
        self.lbl_best_val = QLabel("—")
        self.lbl_best_val.setStyleSheet("font-size: 10.5pt; font-weight: 800; color: #81B64C;")
        bb_l.addWidget(lbl_b_hdr)
        bb_l.addWidget(self.lbl_best_val)

        compare_row.addWidget(self.played_box, 1)
        compare_row.addWidget(self.best_box, 1)
        rev_layout.addLayout(compare_row)

        # Self-Analysis Move Comment box
        comment_row = QHBoxLayout()
        comment_row.setSpacing(6)
        self.txt_move_comment = QLineEdit()
        self.txt_move_comment.setPlaceholderText("Add your own note for this move (right-click board to draw arrows/highlights)...")
        self.txt_move_comment.editingFinished.connect(self._on_comment_edited)
        comment_row.addWidget(self.txt_move_comment, 1)
        rev_layout.addLayout(comment_row)
        right_layout.addWidget(review_card)

        # Clean spacious two-tab lower workspace: Moves (default) | Top Engine Lines
        self.info_tabs = QTabWidget()
        self.info_tabs.setDocumentMode(True)

        # Subtab 1: Classification Summary + Spacious Move List Table
        moves_panel = QWidget()
        mp_layout = QVBoxLayout(moves_panel)
        mp_layout.setContentsMargins(0, 8, 0, 0)
        mp_layout.setSpacing(8)

        summary_card = QFrame()
        summary_card.setObjectName("Card")
        self.summary_grid = QGridLayout(summary_card)
        self.summary_grid.setContentsMargins(10, 6, 10, 6)
        self.summary_grid.setHorizontalSpacing(10)
        self.summary_grid.setVerticalSpacing(3)
        self._summary_labels: Dict[str, tuple] = {}
        keys = ["Brilliant", "Great", "Best", "Inaccuracy", "Mistake", "Blunder"]
        for idx, key in enumerate(keys):
            meta = CLASSIFICATION_META[key]
            r = idx // 3
            c = (idx % 3) * 3
            w_lbl = QLabel("0")
            w_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            w_lbl.setStyleSheet("font-weight: 700;")
            name_lbl = QLabel(f"{meta['symbol']} {key}")
            name_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            name_lbl.setStyleSheet(f"color: {meta['color']}; font-weight: 700; font-size: 8.5pt;")
            b_lbl = QLabel("0")
            b_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            b_lbl.setStyleSheet("font-weight: 700;")
            self.summary_grid.addWidget(w_lbl, r, c)
            self.summary_grid.addWidget(name_lbl, r, c + 1)
            self.summary_grid.addWidget(b_lbl, r, c + 2)
            self._summary_labels[key] = (w_lbl, b_lbl)
        mp_layout.addWidget(summary_card)

        self.move_table = QTableWidget(0, 4)
        self.move_table.setHorizontalHeaderLabels(["#", "White", "Black", "Eval"])
        self.move_table.verticalHeader().setVisible(False)
        self.move_table.verticalHeader().setDefaultSectionSize(29)
        self.move_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.move_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.move_table.setAlternatingRowColors(True)
        self.move_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.move_table.setColumnWidth(0, 38)
        self.move_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.move_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.move_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.move_table.setColumnWidth(3, 66)
        self.move_table.cellClicked.connect(self._on_table_cell_clicked)
        mp_layout.addWidget(self.move_table, 1)
        self.info_tabs.addTab(moves_panel, "Move List")

        # Subtab 2: Top Engine Lines + Max Analysis Blue Line
        seq_page = QWidget()
        seq_p_l = QVBoxLayout(seq_page)
        seq_p_l.setContentsMargins(0, 8, 0, 0)
        self.seq_scroll = QScrollArea()
        self.seq_scroll.setWidgetResizable(True)
        self.seq_container = QWidget()
        self.seq_vbox = QVBoxLayout(self.seq_container)
        self.seq_vbox.setContentsMargins(0, 0, 0, 0)
        self.seq_vbox.setSpacing(6)
        self.seq_vbox.addWidget(QLabel("Analyze a game and select any move to step through top lines."))
        self.seq_vbox.addStretch(1)
        self.seq_scroll.setWidget(self.seq_container)
        seq_p_l.addWidget(self.seq_scroll)
        self.info_tabs.addTab(seq_page, "Top Engine Lines")

        right_layout.addWidget(self.info_tabs, 1)

        splitter.addWidget(right_panel)
        splitter.setSizes([580, 480])
        root.addWidget(splitter, 1)

        self._refresh_engine_combo()

    def _refresh_engine_combo(self) -> None:
        prev = self.cmb_engine.currentData()
        self.cmb_engine.clear()
        sf_path = self.config.get("stockfish_path", "").strip()
        self.cmb_engine.addItem("Stockfish (Primary)", sf_path)
        for eng in self.config.get("additional_engines", []):
            name = eng.get("name", "Custom UCI")
            path = eng.get("path", "")
            if path:
                self.cmb_engine.addItem(name, path)
        if prev:
            idx = self.cmb_engine.findData(prev)
            if idx >= 0:
                self.cmb_engine.setCurrentIndex(idx)

    def _selected_engine_path(self) -> str:
        return (self.cmb_engine.currentData() or self.config.get("stockfish_path", "")).strip()

    def apply_settings(self, cfg: Dict) -> None:
        self.eval_bar.apply_settings(cfg.get("eval_bar", {}))
        self.board.apply_settings(cfg.get("board", {}))
        self.spn_depth.setValue(int(cfg.get("analysis", {}).get("depth", 14)))
        self._refresh_engine_combo()

    def load_pgn_text(self, pgn_text: str, auto_analyze: bool = False) -> None:
        if not pgn_text.strip():
            QMessageBox.information(self, "No PGN", "No moves available to load yet.")
            return
        try:
            game, moves = parse_pgn_game(pgn_text)
        except Exception as exc:
            QMessageBox.warning(self, "Invalid PGN", str(exc))
            return

        self._stop_max_analysis()
        self._current_pgn = pgn_text
        self._analysis_result = None
        self._previewing_sequence = False
        self._retry_mode = False
        self._move_comments.clear()
        self._move_annotations.clear()
        self.board.set_interactive(False)
        self.board.set_move_badge(None)
        self.board.clear_user_annotations()
        self.seq_preview_bar.hide()

        white = game.headers.get("White", "White")
        black = game.headers.get("Black", "Black")
        res = game.headers.get("Result", "*")
        self.lbl_game_title.setText(f"{white} vs {black} ({res})")
        self.lbl_opening_phase.setText("Opening: —   |   Click Analyze Game for accuracy & phase review")
        self.board.set_game_moves(moves, base_fen=game.board().fen(), jump_to_end=False)
        self.board.go_to_ply(0)
        self._populate_raw_moves(game.board(), moves)
        self.eval_graph.set_data([])
        self.eval_bar.set_evaluation(None)
        self._render_position_sequences([])

        if auto_analyze:
            self._on_analyze_clicked()

    def _populate_raw_moves(self, base_board, moves) -> None:
        self.move_table.setRowCount(0)
        board = base_board.copy()
        sans: List[str] = []
        for mv in moves:
            sans.append(board.san(mv))
            board.push(mv)
        rows = (len(sans) + 1) // 2
        self.move_table.setRowCount(rows)
        for r in range(rows):
            num_item = QTableWidgetItem(str(r + 1))
            num_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.move_table.setItem(r, 0, num_item)
            w_idx = r * 2
            b_idx = r * 2 + 1
            self.move_table.setItem(r, 1, QTableWidgetItem(sans[w_idx]))
            self.move_table.setItem(r, 2, QTableWidgetItem(sans[b_idx] if b_idx < len(sans) else ""))
            self.move_table.setItem(r, 3, QTableWidgetItem("—"))

    def _on_open_pgn_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open PGN File", "", "PGN Files (*.pgn);;All Files (*.*)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                self.load_pgn_text(f.read(), auto_analyze=False)
        except Exception as exc:
            QMessageBox.warning(self, "Error", f"Could not read file: {exc}")

    def _on_paste_pgn(self) -> None:
        dlg = PastePGNDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.load_pgn_text(dlg.pgn_text(), auto_analyze=False)

    def _on_import_online(self) -> None:
        dlg = OnlineArchiveDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_pgn:
            self.load_pgn_text(dlg.selected_pgn, auto_analyze=False)

    def _on_load_last_live(self) -> None:
        pgn = self._get_last_live_pgn()
        if not pgn:
            QMessageBox.information(self, "No Live Game", "Play or monitor a game in the Live tab first.")
            return
        self.load_pgn_text(pgn, auto_analyze=False)

    def _on_export_annotated_pgn(self) -> None:
        if not self._current_pgn:
            QMessageBox.information(self, "No Game", "Load a game first to export an annotated PGN.")
            return
        try:
            game, moves = parse_pgn_game(self._current_pgn)
            out_game = chess.pgn.Game()
            for k, v in game.headers.items():
                out_game.headers[k] = v
            node = out_game
            for idx, mv in enumerate(moves):
                ply = idx + 1
                node = node.add_variation(mv)
                parts: List[str] = []
                if ply in self._move_comments and self._move_comments[ply].strip():
                    parts.append(self._move_comments[ply].strip())
                if ply in self._move_annotations:
                    hls, arrs = self._move_annotations[ply]
                    if hls:
                        csl = ",".join(f"Y{chess.square_name(sq)}" for sq in hls)
                        parts.append(f"[%csl {csl}]")
                    if arrs:
                        cal = ",".join(f"G{uci[:4]}" for uci, _ in arrs)
                        parts.append(f"[%cal {cal}]")
                if parts:
                    node.comment = " ".join(parts)

            path, _ = QFileDialog.getSaveFileName(self, "Save Annotated PGN", "annotated_game.pgn", "PGN Files (*.pgn)")
            if path:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(str(out_game) + "\n")
                QMessageBox.information(self, "Saved", f"Annotated PGN exported to:\n{path}")
        except Exception as exc:
            QMessageBox.warning(self, "Export Error", str(exc))

    def _on_analyze_clicked(self) -> None:
        if not self._current_pgn:
            QMessageBox.information(self, "Load PGN First", "Open, paste, or import a PGN game before running analysis.")
            return
        eng_path = self._selected_engine_path()
        if not eng_path:
            QMessageBox.warning(self, "Engine Not Set", "Configure your Stockfish path in Settings first.")
            return

        self._stop_max_analysis()
        self.btn_analyze.setEnabled(False)
        self.btn_cancel.show()
        self.progress_bar.setValue(0)
        self.progress_bar.show()

        self._worker = PGNAnalysisWorker(
            pgn_text=self._current_pgn,
            stockfish_path=eng_path,
            depth=self.spn_depth.value(),
            threads=int(self.config.get("cpu_threads", 2)),
            memory=min(512, int(self.config.get("memory", 256))),
            parent=self,
        )
        self._worker.progress.connect(self._on_analysis_progress)
        self._worker.finished_analysis.connect(self._on_analysis_finished)
        self._worker.error.connect(self._on_analysis_error)
        self._worker.start()

    def _on_cancel_analysis(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
        self.btn_analyze.setEnabled(True)
        self.btn_cancel.hide()
        self.progress_bar.hide()

    def _on_analysis_progress(self, current: int, total: int) -> None:
        self.progress_bar.setMaximum(max(1, total))
        self.progress_bar.setValue(current)
        self.progress_bar.setFormat(f"Analyzing move {current} / {total} (%p%)")

    def _on_analysis_error(self, msg: str) -> None:
        self.btn_analyze.setEnabled(True)
        self.btn_cancel.hide()
        self.progress_bar.hide()
        QMessageBox.critical(self, "Analysis Error", msg)

    def _on_analysis_finished(self, result: Dict) -> None:
        self._analysis_result = result
        self.btn_analyze.setEnabled(True)
        self.btn_cancel.hide()
        self.progress_bar.hide()

        # Save to local SQLite DB (feeds Analytics Dashboard & Blunder Puzzle Trainer!)
        try:
            self.db.save_analyzed_game(result, self._current_pgn)
            self.analysis_saved.emit()
        except Exception:
            pass

        w_acc = result["white_accuracy"]
        b_acc = result["black_accuracy"]
        w_elo = result.get("white_est_elo", 0)
        b_elo = result.get("black_est_elo", 0)
        self.lbl_white_acc.setText(f"White: {w_acc:.1f}%  (Est. {w_elo})")
        self.lbl_black_acc.setText(f"Black: {b_acc:.1f}%  (Est. {b_elo})")

        eco = result.get("eco", "")
        op = result.get("opening_name", "Unknown")
        ph = result.get("phase_accuracy", {})
        w_ph = ph.get("white", {})
        b_ph = ph.get("black", {})

        def _fmt_ph(d: Dict) -> str:
            parts = []
            for k, lbl in (("opening", "Op"), ("middlegame", "Mid"), ("endgame", "End")):
                if d.get(k) is not None:
                    parts.append(f"{lbl} {d[k]:.0f}%")
            return " · ".join(parts) or "—"

        eco_prefix = f"[{eco}] " if eco else ""
        self.lbl_opening_phase.setText(
            f"{eco_prefix}{op}\nWhite Phases: {_fmt_ph(w_ph)}   |   Black Phases: {_fmt_ph(b_ph)}"
        )

        for key, (w_lbl, b_lbl) in self._summary_labels.items():
            w_lbl.setText(str(result["white_counts"].get(key, 0)))
            b_lbl.setText(str(result["black_counts"].get(key, 0)))

        self.eval_graph.set_data(result["graph_points"])

        records = result["records"]
        rows = (len(records) + 1) // 2
        self.move_table.setRowCount(rows)
        for r in range(rows):
            num_item = QTableWidgetItem(str(r + 1))
            num_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.move_table.setItem(r, 0, num_item)

            w_rec = records[r * 2]
            b_rec = records[r * 2 + 1] if (r * 2 + 1) < len(records) else None

            for col_idx, rec in ((1, w_rec), (2, b_rec)):
                if rec is None:
                    self.move_table.setItem(r, col_idx, QTableWidgetItem(""))
                    continue
                meta = CLASSIFICATION_META[rec["classification"]]
                item = QTableWidgetItem(f"{rec['played_san']} {meta['symbol']}")
                item.setForeground(QColor(meta["color"]))
                font = QFont()
                font.setBold(rec["classification"] in ("Brilliant", "Great", "Blunder", "Mistake", "Miss"))
                item.setFont(font)
                self.move_table.setItem(r, col_idx, item)

            last_rec = b_rec or w_rec
            ev_item = QTableWidgetItem(last_rec["eval_str"])
            ev_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.move_table.setItem(r, 3, ev_item)

        self.board.set_game_moves(result["moves"], base_fen=result["base_fen"], jump_to_end=False)
        self.board.go_to_ply(1 if records else 0)

    # ------------------------------------------------------------------
    # Board Ply Sync, Max Analysis, Threat, Retry, Explorer, Tablebase
    # ------------------------------------------------------------------
    def _on_graph_ply_clicked(self, ply: int) -> None:
        self._exit_special_mode()
        self.board.go_to_ply(ply)

    def _on_table_cell_clicked(self, row: int, col: int) -> None:
        if col not in (1, 2):
            return
        self._exit_special_mode()
        ply = row * 2 + col
        if ply <= self.board.total_plies():
            self.board.go_to_ply(ply)

    def _on_board_ply_changed(self, ply: int) -> None:
        # Chess.com behavior: Max Analysis ("Blue Line") stops automatically when stepping moves!
        if self.btn_max_analysis.isChecked():
            self._stop_max_analysis()

        self._threat_data = None
        if self.btn_threat.isChecked():
            self._run_threat_check()

        if self._previewing_sequence or self._retry_mode:
            return

        # Restore any saved user annotations & comment for this ply
        hls, arrs = self._move_annotations.get(ply, ({}, []))
        self.board.set_user_annotations(hls, arrs)
        self.txt_move_comment.blockSignals(True)
        self.txt_move_comment.setText(self._move_comments.get(ply, ""))
        self.txt_move_comment.blockSignals(False)

        self.eval_graph.set_current_ply(ply)

        if not self._analysis_result:
            return

        records = self._analysis_result["records"]
        if ply <= 0 or ply > len(records):
            self.board.clear_arrows()
            self.board.set_move_badge(None)
            self.eval_bar.set_evaluation({"type": "cp", "value": 20})
            self.lbl_move_badge.setText("—")
            self.lbl_move_headline.setText("Starting Position")
            self.lbl_move_sub.setText("Step forward with > or click a move in the table to review.")
            self.lbl_played_val.setText("—")
            self.lbl_best_val.setText("—")
            self._render_position_sequences([])
            return

        rec = records[ply - 1]
        meta = CLASSIFICATION_META[rec["classification"]]
        self.eval_bar.set_evaluation(rec["eval_after"])

        # Highlight row in move table
        row_idx = (ply - 1) // 2
        col_idx = 1 if rec["is_white"] else 2
        self.move_table.setCurrentCell(row_idx, col_idx)

        # Update Review Card
        self.lbl_move_badge.setText(meta["symbol"])
        self.lbl_move_badge.setStyleSheet(
            f"font-size: 12pt; font-weight: 800; border-radius: 18px; background: {meta['color']}; color: #FFFFFF;"
        )
        side = "White" if rec["is_white"] else "Black"
        self.lbl_move_headline.setText(f"{rec['move_number']}. {rec['played_san']} — {rec['classification']} ({side})")
        cp_loss = int(rec.get("cp_loss", 0))
        if rec["best_uci"] and rec["best_uci"] != rec["played_uci"] and cp_loss > 0:
            self.lbl_move_sub.setText(
                f"Eval: {rec['eval_str']}   •   Centipawn loss: {cp_loss}   •   Best was {rec['best_san']} ({rec['best_eval_str']})"
            )
        else:
            self.lbl_move_sub.setText(f"Eval: {rec['eval_str']}   •   Matches engine's top choice")

        self.lbl_played_val.setText(f"{rec['played_san']}   ({rec['eval_str']})")
        self.lbl_played_val.setStyleSheet(f"font-size: 10.5pt; font-weight: 800; color: {meta['color']};")
        self.lbl_best_val.setText(f"{rec['best_san']}   ({rec['best_eval_str']})")

        # Arrows & On-Board Move Badge
        arrows: List[Tuple[str, str]] = []
        if rec["best_uci"] and rec["best_uci"] != rec["played_uci"]:
            arrows.append((rec["played_uci"], meta["color"]))
            arrows.append((rec["best_uci"], "#81B64C"))
        elif rec["played_uci"]:
            arrows.append((rec["played_uci"], "#81B64C"))
        self.board.set_arrows_from_uci(arrows)

        try:
            to_sq = chess.Move.from_uci(rec["played_uci"]).to_square
            self.board.set_move_badge((to_sq, meta["symbol"], meta["color"]))
        except Exception:
            self.board.set_move_badge(None)

        self._render_position_sequences(rec.get("top_lines", []))

    def _render_position_sequences(self, lines: List[Dict]) -> None:
        while self.seq_vbox.count():
            item = self.seq_vbox.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        # Show live Max Analysis ("Blue Line") card at top when active
        if self._blue_line_data:
            bl = self._blue_line_data
            card = AnalysisSequenceRow(
                bl,
                "#38BDF8",
                badge_text=f"MAX d{bl.get('depth', '?')}",
                parent=self.seq_container,
            )
            card.preview_requested.connect(self._enter_sequence_preview)
            self.seq_vbox.addWidget(card)

        if not lines and not self._blue_line_data:
            lbl = QLabel("Select an analyzed move to explore its top engine sequences.")
            lbl.setObjectName("MutedLabel")
            lbl.setWordWrap(True)
            self.seq_vbox.addWidget(lbl)
            self.seq_vbox.addStretch(1)
            return

        colors = self.config.get("overlay.arrow_colors", DEFAULT_ARROW_COLORS)
        for idx, line in enumerate(lines):
            col = colors[idx] if idx < len(colors) else "#81B64C"
            card = AnalysisSequenceRow(line, col, parent=self.seq_container)
            card.preview_requested.connect(self._enter_sequence_preview)
            self.seq_vbox.addWidget(card)
        self.seq_vbox.addStretch(1)

    def _enter_sequence_preview(self, line_info: Dict) -> None:
        if not self._previewing_sequence:
            self._saved_game_ply = self.board.current_ply()
        self._previewing_sequence = True
        self._retry_mode = False
        self.board.set_interactive(False)
        self.btn_retry_hint.hide()

        fen = line_info.get("fen", chess.STARTING_FEN)
        pv_uci = line_info.get("pv_uci", [])
        moves = []
        temp = chess.Board(fen)
        for uci in pv_uci:
            try:
                mv = chess.Move.from_uci(uci)
                if mv in temp.legal_moves:
                    moves.append(mv)
                    temp.push(mv)
                else:
                    break
            except Exception:
                break

        self.lbl_seq_preview.setText(
            f"Stepping Line ({line_info.get('eval_str', '')}): {line_info.get('move', '')} — use < > to step"
        )
        self.seq_preview_bar.show()
        self.board.set_move_badge(None)
        self.board.set_game_moves(moves, base_fen=fen, jump_to_end=False)
        self.board.set_arrows_from_uci([(pv_uci[0], "#38BDF8")] if pv_uci else [])
        self.board.go_to_ply(1 if moves else 0, emit=False)

    def _exit_special_mode(self) -> None:
        if not self._previewing_sequence and not self._retry_mode:
            return
        self._previewing_sequence = False
        self._retry_mode = False
        self._retry_target_rec = None
        self.board.set_interactive(False)
        self.btn_retry_hint.hide()
        self.seq_preview_bar.hide()
        if self._analysis_result:
            self.board.set_game_moves(
                self._analysis_result["moves"],
                base_fen=self._analysis_result["base_fen"],
                jump_to_end=False,
            )
            self.board.go_to_ply(self._saved_game_ply, emit=True)

    # --- Max Analysis ("Blue Line") ---
    def _on_max_analysis_toggled(self, checked: bool) -> None:
        if not checked:
            self._stop_max_analysis()
            return
        eng_path = self._selected_engine_path()
        if not eng_path:
            self.btn_max_analysis.setChecked(False)
            QMessageBox.warning(self, "Engine Not Set", "Configure your Stockfish path in Settings first.")
            return
        fen = self.board.current_board().fen()
        self._blue_line_data = None
        self._max_worker = MaxAnalysisWorker(
            fen=fen,
            engine_path=eng_path,
            max_depth=30,
            threads=int(self.config.get("cpu_threads", 2)),
            memory=min(512, int(self.config.get("memory", 256))),
            parent=self,
        )
        self._max_worker.depth_update.connect(self._on_max_depth_update)
        self._max_worker.start()

    def _stop_max_analysis(self) -> None:
        if self._max_worker is not None:
            self._max_worker.cancel()
            self._max_worker = None
        self._blue_line_data = None
        if self.btn_max_analysis.isChecked():
            self.btn_max_analysis.blockSignals(True)
            self.btn_max_analysis.setChecked(False)
            self.btn_max_analysis.blockSignals(False)

    def _on_max_depth_update(self, data: Dict) -> None:
        if not self.btn_max_analysis.isChecked():
            return
        self._blue_line_data = data
        self.eval_bar.set_evaluation(data.get("eval_dict"))
        uci = data.get("uci", "")
        if uci:
            self.board.set_arrows_from_uci([(uci, "#38BDF8")])
        # Refresh sequences list to show live climbing Blue Line
        cur_lines = []
        if self._analysis_result:
            ply = self.board.current_ply()
            recs = self._analysis_result["records"]
            if 0 < ply <= len(recs):
                cur_lines = recs[ply - 1].get("top_lines", [])
        self._render_position_sequences(cur_lines)

    # --- Next Key Moment ---
    def _on_next_key_moment(self) -> None:
        if not self._analysis_result:
            return
        self._exit_special_mode()
        keys = self._analysis_result.get("key_moment_plies", [])
        if not keys:
            QMessageBox.information(self, "Key Moments", "No major mistakes or brilliant moves found in this game!")
            return
        cur = self.board.current_ply()
        next_ply = next((p for p in keys if p > cur), keys[0])
        self.board.go_to_ply(next_ply)

    # --- Interactive Retry Mistake ---
    def _on_retry_mistake_clicked(self) -> None:
        if not self._analysis_result:
            return
        ply = self.board.current_ply()
        records = self._analysis_result["records"]
        rec = None
        if 0 < ply <= len(records) and records[ply - 1]["classification"] in ("Blunder", "Mistake", "Miss", "Inaccuracy"):
            rec = records[ply - 1]
        else:
            # Find next mistake/blunder automatically
            for r in records:
                if r["ply"] >= ply and r["classification"] in ("Blunder", "Mistake", "Miss"):
                    rec = r
                    break
            if rec is None:
                for r in records:
                    if r["classification"] in ("Blunder", "Mistake", "Miss", "Inaccuracy"):
                        rec = r
                        break
        if rec is None:
            QMessageBox.information(self, "Retry Mistake", "No mistakes or blunders to retry in this game!")
            return

        self._saved_game_ply = rec["ply"]
        self._retry_mode = True
        self._previewing_sequence = False
        self._retry_target_rec = rec

        self.lbl_seq_preview.setText(
            f"Retry Move {rec['move_number']}: You played {rec['played_san']} ({rec['classification']}). Find the best move!"
        )
        self.btn_retry_hint.show()
        self.seq_preview_bar.show()

        self.board.set_move_badge(None)
        self.board.clear_arrows()
        self.board.set_game_moves([], base_fen=rec["fen_before"], jump_to_end=False)
        self.board.set_interactive(True)

    def _on_retry_move_attempted(self, mv: chess.Move) -> None:
        if not self._retry_mode or not self._retry_target_rec:
            return
        rec = self._retry_target_rec
        if mv.uci() == rec["best_uci"]:
            self.board.set_game_moves([mv], base_fen=rec["fen_before"], jump_to_end=True)
            self.board.set_arrows_from_uci([(rec["best_uci"], "#81B64C")])
            self.board.set_move_badge((mv.to_square, "★", "#81B64C"))
            self.board.set_interactive(False)
            self.lbl_seq_preview.setText(f"Great find! {rec['best_san']} was the engine's top choice.")
        else:
            self.lbl_seq_preview.setText(f"Try again! {mv.uci()} wasn't the best move — click Hint if needed.")

    def _on_retry_hint(self) -> None:
        if not self._retry_target_rec:
            return
        mv = chess.Move.from_uci(self._retry_target_rec["best_uci"])
        self.board.set_user_annotations({mv.from_square: "#81B64C"}, [])

    # --- Opponent Threat Overlay ---
    def _on_threat_toggled(self, checked: bool) -> None:
        if checked:
            self._run_threat_check()
        else:
            self._threat_data = None
            self._on_board_ply_changed(self.board.current_ply())

    def _run_threat_check(self) -> None:
        eng_path = self._selected_engine_path()
        if not eng_path:
            return
        fen = self.board.current_board().fen()
        self._threat_worker = ThreatAnalysisWorker(fen=fen, engine_path=eng_path, depth=12, parent=self)
        self._threat_worker.threat_found.connect(self._on_threat_found)
        self._threat_worker.start()

    def _on_threat_found(self, line: Dict) -> None:
        if not self.btn_threat.isChecked():
            return
        self._threat_data = line
        uci = line.get("uci", "")
        if uci:
            self.board.set_arrows_from_uci([(uci, "#A855F7")])
            self.lbl_move_sub.setText(
                f"Opponent Threat: If it were their turn, they threaten {line.get('move', '')} ({line.get('sequence', '')})."
            )

    # --- Self-Analysis Comments & Annotations ---
    def _on_comment_edited(self) -> None:
        ply = self.board.current_ply()
        self._move_comments[ply] = self.txt_move_comment.text().strip()

    def _save_current_ply_annotations(self) -> None:
        if self._previewing_sequence or self._retry_mode:
            return
        ply = self.board.current_ply()
        self._move_annotations[ply] = self.board.get_user_annotations()
