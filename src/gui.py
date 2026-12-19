import os
import sys
import threading
import time
from typing import Dict, List, Optional

import chess
import keyboard
import multiprocess
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QKeySequence, QPixmap, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from selenium import webdriver
from selenium.common import WebDriverException
from selenium.webdriver.chrome.service import Service as ChromeService
from webdriver_manager.chrome import ChromeDriverManager

# Ensure src/ is on sys.path regardless of working directory
SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from config_manager import (
    DEFAULT_ARROW_COLORS,
    ConfigManager,
    clean_chrome_profile_locks,
    get_dedicated_profile_dir,
    prepare_synced_chrome_profile,
)
from database import PawnBitDatabase
from overlay import run as run_overlay
from stockfish_bot import StockfishBot
from themes import build_stylesheet, get_brand_asset
from widgets.analytics_tab import AnalyticsTab
from widgets.analysis_tab import AnalysisTab
from widgets.chessboard import ChessBoardWidget
from widgets.eval_bar import EvalBarWidget
from widgets.settings_tab import SettingsTab


class SequenceCard(QFrame):
    """Clean, readable engine line card matching its overlay arrow color (Live Match view)."""

    def __init__(self, move_info: Dict, arrow_hex: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("Card")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(5)

        top = QHBoxLayout()
        top.setSpacing(8)

        rank = int(move_info.get("rank", 0)) + 1
        col = QColor(arrow_hex)
        lum = 0.299 * col.red() + 0.587 * col.green() + 0.114 * col.blue()
        fg = "#111111" if lum > 145 else "#FFFFFF"

        badge = QLabel(f"#{rank}")
        badge.setFixedSize(28, 22)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(
            f"background-color: {arrow_hex}; color: {fg}; border-radius: 5px; font-weight: 800; font-size: 9pt;"
        )
        top.addWidget(badge)

        mv_lbl = QLabel(f"{move_info.get('move', '')}")
        mv_lbl.setStyleSheet("font-weight: 800; font-size: 10.5pt;")
        top.addWidget(mv_lbl)

        ev_lbl = QLabel(str(move_info.get("eval", "0.00")))
        ev_lbl.setStyleSheet(
            "padding: 2px 7px; border-radius: 5px; background: rgba(128,128,128,0.22); font-weight: 700; font-size: 9pt;"
        )
        top.addWidget(ev_lbl)
        top.addStretch(1)
        layout.addLayout(top)

        seq_lbl = QLabel(move_info.get("sequence", ""))
        seq_lbl.setObjectName("MutedLabel")
        seq_lbl.setWordWrap(True)
        seq_lbl.setStyleSheet("font-family: 'Consolas', 'Cascadia Mono', monospace; font-size: 9pt;")
        layout.addWidget(seq_lbl)


class MainWindow(QMainWindow):
    sig_bot_message = pyqtSignal(object)
    sig_bot_stopped = pyqtSignal(bool)
    sig_browser_closed = pyqtSignal()
    sig_hotkey_start = pyqtSignal()
    sig_hotkey_stop = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.config = ConfigManager()
        self.db = PawnBitDatabase()
        self.exit_flag = False

        # Browser & Bot state
        self.chrome = None
        self.chrome_url = None
        self.chrome_session_id = None
        self.opening_browser = False
        self.opened_browser = False
        self.running = False
        self.restart_after_stopping = False

        self.stockfish_bot_pipe = None
        self.overlay_queue = None
        self.stockfish_bot_process = None
        self.overlay_screen_process = None

        # Match state
        self.player_is_white: Optional[bool] = None
        self.match_moves_san: List[str] = []
        self.match_moves_obj: List[chess.Move] = []
        self.last_top_moves_data: List[Dict] = []

        self._expanded_window_width: int = 1240
        self.setWindowTitle("PawnBit Studio")
        self.resize(1240, 810)
        # Allow shrinking compactly when optional Live panels are hidden
        self.setMinimumSize(370, 500)

        icon_path = get_brand_asset("chesscom_logo_pawn.png") or get_brand_asset("pawn_32x32.png")
        if icon_path:
            self.setWindowIcon(QIcon(icon_path))

        self.sig_bot_message.connect(self._handle_bot_message)
        self.sig_bot_stopped.connect(self._handle_bot_stopped)
        self.sig_browser_closed.connect(self._handle_browser_closed)
        self.sig_hotkey_start.connect(self._on_hotkey_start)
        self.sig_hotkey_stop.connect(self.on_stop_clicked)

        self._build_ui()
        self._setup_shortcuts()
        self.apply_all_settings(self.config.data)
        self._apply_live_panel_visibility()
        self._start_background_threads()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # --- Enterprise Top Bar ---
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_bar.setFixedHeight(58)
        tb = QHBoxLayout(top_bar)
        tb.setContentsMargins(12, 8, 12, 8)
        tb.setSpacing(10)

        self.lbl_brand_logo = QLabel()
        self.lbl_brand_logo.setFixedHeight(30)
        tb.addWidget(self.lbl_brand_logo)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        self.app_title = QLabel("PawnBit Studio")
        self.app_title.setObjectName("TitleLabel")
        self.app_sub = QLabel("Chess Engine Monitor & PGN Game Review")
        self.app_sub.setObjectName("MutedLabel")
        title_col.addWidget(self.app_title)
        title_col.addWidget(self.app_sub)
        tb.addLayout(title_col)

        tb.addStretch(1)

        self.lbl_status_pill = QLabel("  Inactive  ")
        self.lbl_status_pill.setStyleSheet(
            "background-color: #EF4444; color: #FFFFFF; border-radius: 12px; padding: 5px 14px; font-weight: 700;"
        )
        tb.addWidget(self.lbl_status_pill)

        self.btn_quick_theme = QPushButton("Light Mode")
        self.btn_quick_theme.setToolTip("Toggle Dark / Light Mode")
        self.btn_quick_theme.clicked.connect(self._on_quick_theme_toggle)
        tb.addWidget(self.btn_quick_theme)

        self.btn_pin_top = QPushButton("Pinned")
        self.btn_pin_top.setCheckable(True)
        self.btn_pin_top.setToolTip("Toggle Window Always on Top")
        self.btn_pin_top.clicked.connect(self._on_pin_top_toggled)
        tb.addWidget(self.btn_pin_top)

        main_layout.addWidget(top_bar)

        # --- Main Tabs ---
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)

        self.live_tab = self._build_live_tab()
        self.analysis_tab = AnalysisTab(self.config, self.db, self.build_live_pgn_text, self)
        self.analytics_tab = AnalyticsTab(self.config, self.db, self)
        self.settings_tab = SettingsTab(self.config, self)

        self.settings_tab.settings_changed.connect(self.apply_all_settings)
        self.analysis_tab.analysis_saved.connect(self.analytics_tab.refresh_all)
        self.analytics_tab.open_pgn_requested.connect(self._open_pgn_in_analysis)

        self.tabs.addTab(self.live_tab, "Live Match")
        self.tabs.addTab(self.analysis_tab, "PGN Game Analysis")
        self.tabs.addTab(self.analytics_tab, "Analytics")
        self.tabs.addTab(self.settings_tab, "Settings")

        main_layout.addWidget(self.tabs, 1)

    def _build_live_tab(self) -> QWidget:
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(14, 12, 14, 14)
        outer.setSpacing(12)

        # --- Compact View Layout Toggle Bar (Hide/Show optional panels) ---
        view_bar = QFrame()
        view_bar.setObjectName("Card")
        view_bar.setToolTip("Toggle panels on or off to make PawnBit compact alongside your browser")
        vb_layout = QHBoxLayout(view_bar)
        vb_layout.setContentsMargins(10, 6, 10, 6)
        vb_layout.setSpacing(8)

        vb_lbl = QLabel("Panels:")
        vb_lbl.setObjectName("MutedLabel")
        vb_layout.addWidget(vb_lbl)

        layout_cfg = self.config.get("live_layout", {})

        self.btn_toggle_board = QPushButton("Board")
        self.btn_toggle_board.setObjectName("TogglePill")
        self.btn_toggle_board.setCheckable(True)
        self.btn_toggle_board.setChecked(bool(layout_cfg.get("show_board", True)))
        self.btn_toggle_board.toggled.connect(self._on_live_layout_toggled)
        vb_layout.addWidget(self.btn_toggle_board)

        self.btn_toggle_sequences = QPushButton("Sequences")
        self.btn_toggle_sequences.setObjectName("TogglePill")
        self.btn_toggle_sequences.setCheckable(True)
        self.btn_toggle_sequences.setChecked(bool(layout_cfg.get("show_sequences", True)))
        self.btn_toggle_sequences.toggled.connect(self._on_live_layout_toggled)
        vb_layout.addWidget(self.btn_toggle_sequences)

        self.btn_toggle_moves = QPushButton("Moves")
        self.btn_toggle_moves.setObjectName("TogglePill")
        self.btn_toggle_moves.setCheckable(True)
        self.btn_toggle_moves.setChecked(bool(layout_cfg.get("show_match_moves", True)))
        self.btn_toggle_moves.toggled.connect(self._on_live_layout_toggled)
        vb_layout.addWidget(self.btn_toggle_moves)

        self.btn_live_heatmap = QPushButton("Heatmap")
        self.btn_live_heatmap.setObjectName("TogglePill")
        self.btn_live_heatmap.setCheckable(True)
        self.btn_live_heatmap.setToolTip("Toggle board control heatmap on the Live board")
        self.btn_live_heatmap.toggled.connect(lambda c: self.live_board.set_heatmap(c))
        vb_layout.addWidget(self.btn_live_heatmap)

        vb_layout.addStretch(1)
        outer.addWidget(view_bar)

        # --- Main Horizontal Splitter ---
        self.live_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.live_splitter.setHandleWidth(6)

        # ============ LEFT CONTROL RAIL ============
        self.left_scroll = QScrollArea()
        self.left_scroll.setWidgetResizable(True)
        self.left_scroll.setMinimumWidth(250)
        self.left_scroll.setMaximumWidth(330)
        left_container = QWidget()
        left_layout = QVBoxLayout(left_container)
        left_layout.setContentsMargins(2, 2, 8, 2)
        left_layout.setSpacing(12)

        # Platform & Browser Card
        plat_box = QGroupBox("Platform && Session")
        plat_layout = QVBoxLayout(plat_box)
        plat_layout.setSpacing(10)

        site_row = QHBoxLayout()
        site_row.setSpacing(12)
        self.rad_chesscom = QRadioButton("Chess.com")
        self.rad_lichess = QRadioButton("Lichess.org")
        pawn_icon = get_brand_asset("chesscom_logo_pawn.png")
        if pawn_icon:
            self.rad_chesscom.setIcon(QIcon(pawn_icon))
        if self.config.get("website", "chesscom") == "chesscom":
            self.rad_chesscom.setChecked(True)
        else:
            self.rad_lichess.setChecked(True)
        self.rad_chesscom.toggled.connect(self._on_website_changed)
        site_row.addWidget(self.rad_chesscom)
        site_row.addWidget(self.rad_lichess)
        plat_layout.addLayout(site_row)

        self.lbl_profile_summary = QLabel("")
        self.lbl_profile_summary.setObjectName("MutedLabel")
        self.lbl_profile_summary.setWordWrap(True)
        plat_layout.addWidget(self.lbl_profile_summary)

        self.btn_open_browser = QPushButton("Open Browser")
        self.btn_open_browser.clicked.connect(self.on_open_browser_clicked)
        plat_layout.addWidget(self.btn_open_browser)

        self.btn_start_stop = QPushButton("Start")
        self.btn_start_stop.setObjectName("PrimaryButton")
        self.btn_start_stop.setEnabled(False)
        self.btn_start_stop.clicked.connect(self.on_start_stop_clicked)
        plat_layout.addWidget(self.btn_start_stop)

        left_layout.addWidget(plat_box)

        # Eval-Only Highlight Card
        eval_card = QGroupBox("Live Eval-Only Mode")
        eval_layout = QVBoxLayout(eval_card)
        eval_layout.setSpacing(8)

        self.chk_eval_only = QCheckBox("Eval Bar Only (No Move Suggestions)")
        self.chk_eval_only.setChecked(bool(self.config.get("eval_only_mode", False)))
        self.chk_eval_only.setToolTip(
            "Tracks the live game and updates only the evaluation bar. Hides all arrows and move suggestions."
        )
        self.chk_eval_only.toggled.connect(self._on_eval_only_toggled)
        eval_layout.addWidget(self.chk_eval_only)

        eval_desc = QLabel("Shows real-time position advantage with zero arrows or suggested moves.")
        eval_desc.setObjectName("MutedLabel")
        eval_desc.setWordWrap(True)
        eval_layout.addWidget(eval_desc)
        left_layout.addWidget(eval_card)

        # Bot Modes Card
        modes_box = QGroupBox("Play && Assist Modes")
        modes_layout = QVBoxLayout(modes_box)
        modes_layout.setSpacing(8)

        self.chk_manual = QCheckBox("Manual Mode (Overlay Arrows + Press 3)")
        self.chk_manual.setChecked(bool(self.config.get("manual_mode", True)))
        self.chk_manual.toggled.connect(self._on_mode_checkbox_changed)
        modes_layout.addWidget(self.chk_manual)

        self.chk_mouseless = QCheckBox("Mouseless Mode (Lichess)")
        self.chk_mouseless.setChecked(bool(self.config.get("mouseless_mode", False)))
        self.chk_mouseless.toggled.connect(self._on_mode_checkbox_changed)
        modes_layout.addWidget(self.chk_mouseless)

        self.chk_nonstop_puzzles = QCheckBox("Non-stop Puzzles")
        self.chk_nonstop_puzzles.setChecked(bool(self.config.get("non_stop_puzzles", False)))
        self.chk_nonstop_puzzles.toggled.connect(self._on_mode_checkbox_changed)
        modes_layout.addWidget(self.chk_nonstop_puzzles)

        self.chk_nonstop_matches = QCheckBox("Non-stop Online Matches")
        self.chk_nonstop_matches.setChecked(bool(self.config.get("non_stop_matches", False)))
        self.chk_nonstop_matches.toggled.connect(self._on_mode_checkbox_changed)
        modes_layout.addWidget(self.chk_nonstop_matches)

        self.chk_bongcloud = QCheckBox("Bongcloud Opening")
        self.chk_bongcloud.setChecked(bool(self.config.get("bongcloud", False)))
        self.chk_bongcloud.toggled.connect(self._on_mode_checkbox_changed)
        modes_layout.addWidget(self.chk_bongcloud)

        lat_row = QHBoxLayout()
        lat_row.setSpacing(8)
        lat_row.addWidget(QLabel("Mouse Latency (s):"))
        self.spn_latency = QDoubleSpinBox()
        self.spn_latency.setRange(0.0, 5.0)
        self.spn_latency.setSingleStep(0.2)
        self.spn_latency.setValue(float(self.config.get("mouse_latency", 0.0)))
        self.spn_latency.valueChanged.connect(self._on_mode_checkbox_changed)
        lat_row.addWidget(self.spn_latency)
        modes_layout.addLayout(lat_row)

        left_layout.addWidget(modes_box)

        # Engine Quick Info Card
        eng_box = QGroupBox("Stockfish Engine")
        eng_layout = QVBoxLayout(eng_box)
        eng_layout.setSpacing(8)
        self.lbl_engine_summary = QLabel("")
        self.lbl_engine_summary.setObjectName("MutedLabel")
        self.lbl_engine_summary.setWordWrap(True)
        eng_layout.addWidget(self.lbl_engine_summary)

        btn_open_settings = QPushButton("Configure Engine & Settings")
        btn_open_settings.clicked.connect(lambda: self.tabs.setCurrentWidget(self.settings_tab))
        eng_layout.addWidget(btn_open_settings)
        left_layout.addWidget(eng_box)

        left_layout.addStretch(1)
        self.left_scroll.setWidget(left_container)
        self.live_splitter.addWidget(self.left_scroll)

        # ============ CENTER: EVAL BAR + OPTIONAL LIVE BOARD ============
        self.center_panel = QWidget()
        self.center_layout = QHBoxLayout(self.center_panel)
        self.center_layout.setContentsMargins(4, 0, 4, 0)
        self.center_layout.setSpacing(10)

        self.live_eval_bar = EvalBarWidget()
        self.center_layout.addWidget(self.live_eval_bar)

        self.live_board = ChessBoardWidget(show_controls=False)
        self.live_board.orientation_changed.connect(
            lambda white_bottom: self.live_eval_bar.set_flipped(not white_bottom)
        )
        self.center_layout.addWidget(self.live_board, 1)

        self.live_splitter.addWidget(self.center_panel)

        # ============ RIGHT ANALYSIS RAIL (OPTIONAL SEQUENCES + MATCH MOVES) ============
        self.right_splitter = QSplitter(Qt.Orientation.Vertical)
        self.right_splitter.setHandleWidth(6)

        self.top_moves_group = QGroupBox("Top Moves && Sequences")
        tm_layout = QVBoxLayout(self.top_moves_group)
        tm_layout.setContentsMargins(10, 14, 10, 10)
        tm_layout.setSpacing(8)

        self.top_moves_scroll = QScrollArea()
        self.top_moves_scroll.setWidgetResizable(True)
        self.top_moves_container = QWidget()
        self.top_moves_vbox = QVBoxLayout(self.top_moves_container)
        self.top_moves_vbox.setContentsMargins(0, 0, 0, 0)
        self.top_moves_vbox.setSpacing(8)
        self.lbl_no_moves = QLabel("Start in Manual Mode to view top moves and sequences.")
        self.lbl_no_moves.setObjectName("MutedLabel")
        self.lbl_no_moves.setWordWrap(True)
        self.top_moves_vbox.addWidget(self.lbl_no_moves)
        self.top_moves_vbox.addStretch(1)
        self.top_moves_scroll.setWidget(self.top_moves_container)
        tm_layout.addWidget(self.top_moves_scroll)

        self.right_splitter.addWidget(self.top_moves_group)

        self.moves_group = QGroupBox("Match Moves")
        mv_layout = QVBoxLayout(self.moves_group)
        mv_layout.setContentsMargins(10, 14, 10, 10)
        mv_layout.setSpacing(8)

        self.move_table = QTableWidget(0, 3)
        self.move_table.setHorizontalHeaderLabels(["#", "White", "Black"])
        self.move_table.verticalHeader().setVisible(False)
        self.move_table.verticalHeader().setDefaultSectionSize(28)
        self.move_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.move_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.move_table.setAlternatingRowColors(True)
        self.move_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.move_table.setColumnWidth(0, 42)
        self.move_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.move_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        mv_layout.addWidget(self.move_table, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_export = QPushButton("Export PGN")
        btn_export.clicked.connect(self.on_export_pgn_clicked)
        btn_send_analysis = QPushButton("Analyze Game")
        btn_send_analysis.setObjectName("PrimaryButton")
        btn_send_analysis.clicked.connect(self._on_send_to_analysis)
        btn_row.addWidget(btn_export)
        btn_row.addWidget(btn_send_analysis)
        mv_layout.addLayout(btn_row)

        self.right_splitter.addWidget(self.moves_group)
        self.right_splitter.setSizes([320, 340])

        self.live_splitter.addWidget(self.right_splitter)
        self.live_splitter.setSizes([285, 540, 370])
        outer.addWidget(self.live_splitter, 1)
        return tab

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        w = self.width()
        is_narrow = w < 560
        if hasattr(self, "lbl_brand_logo"):
            self.lbl_brand_logo.setVisible(not is_narrow)
        if hasattr(self, "app_sub"):
            self.app_sub.setVisible(not is_narrow)
        if w >= 720 and not self.isMaximized():
            self._expanded_window_width = w

    def _on_live_layout_toggled(self) -> None:
        self.config.set(
            "live_layout",
            {
                "show_board": self.btn_toggle_board.isChecked(),
                "show_sequences": self.btn_toggle_sequences.isChecked(),
                "show_match_moves": self.btn_toggle_moves.isChecked(),
            },
            autosave=True,
        )
        self._apply_live_panel_visibility(auto_resize=True)

    def _apply_live_panel_visibility(self, auto_resize: bool = False) -> None:
        show_board = self.btn_toggle_board.isChecked()
        show_seq = self.btn_toggle_sequences.isChecked() and not self.chk_eval_only.isChecked()
        show_moves = self.btn_toggle_moves.isChecked()
        show_right = show_seq or show_moves
        ultra_compact = (not show_board) and (not show_right)

        self.live_board.setVisible(show_board)
        self.top_moves_group.setVisible(show_seq)
        self.moves_group.setVisible(show_moves)
        self.right_splitter.setVisible(show_right)

        eval_w = max(28, int(self.live_eval_bar.width()))
        if show_board:
            self.center_panel.setMinimumWidth(340)
            self.center_panel.setMaximumWidth(16777215)
            self.left_scroll.setMaximumWidth(330)
            self.live_splitter.setSizes([285, 540, 360 if show_right else 0])
        else:
            # Lock center panel tightly to eval bar width so it hugs the left rail cleanly
            self.center_panel.setMinimumWidth(eval_w + 12)
            self.center_panel.setMaximumWidth(eval_w + 12)
            if ultra_compact:
                # Let left control rail expand smoothly with the window; no dead empty void
                self.left_scroll.setMaximumWidth(16777215)
                self.live_splitter.setSizes([max(280, self.width() - eval_w - 40), eval_w + 12, 0])
            else:
                self.left_scroll.setMaximumWidth(330)
                self.live_splitter.setSizes([285, eval_w + 12, max(320, self.width() - 340)])

        if auto_resize and not self.isMaximized() and self.tabs.currentWidget() == self.live_tab:
            if ultra_compact:
                if self.width() >= 720:
                    self._expanded_window_width = self.width()
                self.resize(max(405, 315 + eval_w + 48), self.height())
            elif show_board and self.width() < 860:
                self.resize(max(1060, self._expanded_window_width), self.height())
            elif show_right and not show_board and self.width() < 680:
                self.resize(740, self.height())

    def _setup_shortcuts(self) -> None:
        # Keyboard navigation acts on Analysis tab board
        QShortcut(QKeySequence(Qt.Key.Key_Left), self, activated=self._shortcut_prev)
        QShortcut(QKeySequence(Qt.Key.Key_Right), self, activated=self._shortcut_next)
        QShortcut(QKeySequence(Qt.Key.Key_Home), self, activated=self._shortcut_first)
        QShortcut(QKeySequence(Qt.Key.Key_End), self, activated=self._shortcut_last)
        QShortcut(QKeySequence("F"), self, activated=self._shortcut_flip)

    def _shortcut_prev(self) -> None:
        if self.tabs.currentWidget() == self.analysis_tab:
            self.analysis_tab.board.go_prev()

    def _shortcut_next(self) -> None:
        if self.tabs.currentWidget() == self.analysis_tab:
            self.analysis_tab.board.go_next()

    def _shortcut_first(self) -> None:
        if self.tabs.currentWidget() == self.analysis_tab:
            self.analysis_tab.board.go_first()

    def _shortcut_last(self) -> None:
        if self.tabs.currentWidget() == self.analysis_tab:
            self.analysis_tab.board.go_last()

    def _shortcut_flip(self) -> None:
        if self.tabs.currentWidget() == self.analysis_tab:
            self.analysis_tab.board.toggle_flip()
        elif self.tabs.currentWidget() == self.live_tab and self.live_board.isVisible():
            self.live_board.toggle_flip()

    # ------------------------------------------------------------------
    # Settings & Theming
    # ------------------------------------------------------------------
    def apply_all_settings(self, cfg: Dict) -> None:
        mode = cfg.get("theme_mode", "dark")
        preset = cfg.get("theme_preset", "obsidian_green")
        accent = cfg.get("accent_color", "#81B64C")
        font_scale = int(cfg.get("font_scale", 100))

        QApplication.instance().setStyleSheet(build_stylesheet(preset, mode, accent, font_scale))

        logo_file = "chesscom_logo_wordmark.png" if mode == "dark" else "chesscom_logo_wordmark_negative.png"
        logo_path = get_brand_asset(logo_file)
        if logo_path:
            pix = QPixmap(logo_path).scaledToHeight(28, Qt.TransformationMode.SmoothTransformation)
            self.lbl_brand_logo.setPixmap(pix)
        self.btn_quick_theme.setText("Light Mode" if mode == "dark" else "Dark Mode")

        always_top = bool(cfg.get("always_on_top", True))
        self.btn_pin_top.setChecked(always_top)
        self.btn_pin_top.setText("Pinned" if always_top else "Unpinned")
        self._apply_window_topmost(always_top)

        self.live_eval_bar.apply_settings(cfg.get("eval_bar", {}))
        self.live_board.apply_settings(cfg.get("board", {}))
        self.analysis_tab.apply_settings(cfg)
        self.analytics_tab.apply_settings(cfg)
        self._apply_live_panel_visibility(auto_resize=False)

        sf_path = cfg.get("stockfish_path", "")
        sf_name = os.path.basename(sf_path) if sf_path and os.path.isfile(sf_path) else "Not configured"
        self.lbl_engine_summary.setText(
            f"Binary: {sf_name}\n"
            f"Depth: {cfg.get('stockfish_depth', 15)}  |  Skill: {cfg.get('skill_level', 20)}  |  "
            f"Top Moves: {cfg.get('top_moves_count', 3)}"
        )

        ch = cfg.get("chrome", {})
        pmode = ch.get("profile_mode", "dedicated")
        if pmode == "dedicated":
            self.lbl_profile_summary.setText("Chrome Profile: Dedicated PawnBit (Persistent)")
        elif pmode == "system":
            self.lbl_profile_summary.setText(f"Chrome Profile: Synced ({ch.get('profile_directory', 'Default')})")
        else:
            self.lbl_profile_summary.setText("Chrome Profile: Temporary Clean")

        if self.overlay_queue is not None:
            try:
                self.overlay_queue.put({"type": "CONFIG", "data": cfg.get("overlay", {})})
            except Exception:
                pass
        if self.stockfish_bot_pipe is not None:
            try:
                self.stockfish_bot_pipe.send(
                    {
                        "type": "UPDATE_SETTINGS",
                        "data": {
                            "eval_only_mode": self.chk_eval_only.isChecked(),
                            "top_moves_count": int(cfg.get("top_moves_count", 3)),
                            "pv_length": int(cfg.get("pv_length", 6)),
                            "manual_hotkey": cfg.get("hotkeys", {}).get("manual_move", "3"),
                        },
                    }
                )
            except Exception:
                pass

        if self.last_top_moves_data:
            self._render_top_moves(self.last_top_moves_data)

    def _apply_window_topmost(self, topmost: bool) -> None:
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, topmost)
        if was_visible:
            self.show()

    def _on_quick_theme_toggle(self) -> None:
        cur = self.config.get("theme_mode", "dark")
        self.config.set("theme_mode", "light" if cur == "dark" else "dark", autosave=True)
        self.settings_tab.load_from_config()
        self.apply_all_settings(self.config.data)

    def _on_pin_top_toggled(self, checked: bool) -> None:
        self.config.set("always_on_top", checked, autosave=True)
        self.settings_tab.load_from_config()
        self.apply_all_settings(self.config.data)

    def _on_website_changed(self) -> None:
        site = "chesscom" if self.rad_chesscom.isChecked() else "lichess"
        self.config.set("website", site, autosave=True)

    def _on_eval_only_toggled(self, checked: bool) -> None:
        self.config.set("eval_only_mode", checked, autosave=True)
        self._apply_live_panel_visibility()
        if checked:
            self._render_top_moves([])
            self.live_board.clear_arrows()
            if self.overlay_queue is not None:
                try:
                    self.overlay_queue.put([])
                except Exception:
                    pass
        if self.running:
            self._set_status("Eval Only" if checked else "Running", "#3B82F6" if checked else "#22C55E")
        if self.stockfish_bot_pipe is not None:
            try:
                self.stockfish_bot_pipe.send(
                    {"type": "UPDATE_SETTINGS", "data": {"eval_only_mode": checked}}
                )
            except Exception:
                pass

    def _on_mode_checkbox_changed(self) -> None:
        self.config.set("manual_mode", self.chk_manual.isChecked())
        self.config.set("mouseless_mode", self.chk_mouseless.isChecked())
        self.config.set("non_stop_puzzles", self.chk_nonstop_puzzles.isChecked())
        self.config.set("non_stop_matches", self.chk_nonstop_matches.isChecked())
        self.config.set("bongcloud", self.chk_bongcloud.isChecked())
        self.config.set("mouse_latency", round(self.spn_latency.value(), 2), autosave=True)

    def _set_status(self, text: str, bg_hex: str) -> None:
        self.lbl_status_pill.setText(f"  {text}  ")
        self.lbl_status_pill.setStyleSheet(
            f"background-color: {bg_hex}; color: #FFFFFF; border-radius: 12px; padding: 5px 14px; font-weight: 700;"
        )

    # ------------------------------------------------------------------
    # Browser & Bot Lifecycle
    # ------------------------------------------------------------------
    def _build_chrome_options(self, pmode: str) -> tuple[webdriver.ChromeOptions, bool]:
        options = webdriver.ChromeOptions()
        options.add_experimental_option("excludeSwitches", ["enable-logging", "enable-automation"])
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_experimental_option("useAutomationExtension", False)
        options.add_argument("--no-first-run")
        options.add_argument("--no-default-browser-check")
        options.add_argument("--disable-background-mode")
        # Do NOT pass --remote-debugging-port=0: it conflicts with ChromeDriver's
        # native DevTools pipe/port handshake when paired with a persistent --user-data-dir.

        profile_in_use = False
        chrome_cfg = self.config.get("chrome", {})
        if pmode == "dedicated":
            dedicated_dir = get_dedicated_profile_dir()
            profile_in_use = clean_chrome_profile_locks(dedicated_dir)
            options.add_argument(f"--user-data-dir={dedicated_dir}")
        elif pmode == "system":
            user_data = chrome_cfg.get("user_data_dir", "").strip()
            prof_dir = chrome_cfg.get("profile_directory", "Default").strip() or "Default"
            # Chrome 136+ blocks remote debugging on the default Chrome User Data folder.
            # Launch an automation-safe synced copy under chrome_profile_synced/ instead.
            synced_root, synced_prof = prepare_synced_chrome_profile(user_data, prof_dir)
            profile_in_use = clean_chrome_profile_locks(synced_root)
            options.add_argument(f"--user-data-dir={synced_root}")
            options.add_argument(f"--profile-directory={synced_prof}")
        return options, profile_in_use

    def on_open_browser_clicked(self) -> None:
        if self.opening_browser or self.opened_browser:
            return
        self.opening_browser = True
        self.btn_open_browser.setText("Opening Browser...")
        self.btn_open_browser.setEnabled(False)
        QApplication.processEvents()

        chrome_cfg = self.config.get("chrome", {})
        pmode = chrome_cfg.get("profile_mode", "dedicated")

        try:
            chrome_install = ChromeDriverManager().install()
            folder = os.path.dirname(chrome_install)
            driver_exe = "chromedriver.exe" if os.name == "nt" else "chromedriver"
            options, profile_in_use = self._build_chrome_options(pmode)
            if profile_in_use and pmode in ("dedicated", "system"):
                self.opening_browser = False
                self.btn_open_browser.setText("Open Browser")
                self.btn_open_browser.setEnabled(True)
                QMessageBox.warning(
                    self,
                    "Chrome Profile Already Open",
                    "Another Chrome window is currently using this PawnBit profile.\n\n"
                    "Please close that Chrome window first so Selenium can connect cleanly, "
                    "then click 'Open Browser' again.",
                )
                return
            service = ChromeService(os.path.join(folder, driver_exe))
            self.chrome = webdriver.Chrome(service=service, options=options)
        except WebDriverException as exc:
            short_err = str(exc).split("Stacktrace:")[0].strip()
            if pmode == "system":
                reply = QMessageBox.question(
                    self,
                    "Chrome Profile Launch Issue",
                    f"Could not connect to the synced Chrome profile:\n{short_err}\n\n"
                    "Would you like to launch using the Dedicated PawnBit Profile instead?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if reply == QMessageBox.StandardButton.Yes:
                    try:
                        service = ChromeService(os.path.join(folder, driver_exe))
                        ded_opts, _ = self._build_chrome_options("dedicated")
                        self.chrome = webdriver.Chrome(service=service, options=ded_opts)
                    except Exception as fallback_exc:
                        self.opening_browser = False
                        self.btn_open_browser.setText("Open Browser")
                        self.btn_open_browser.setEnabled(True)
                        QMessageBox.critical(self, "Browser Error", f"Fallback launch failed:\n{fallback_exc}")
                        return
                else:
                    self.opening_browser = False
                    self.btn_open_browser.setText("Open Browser")
                    self.btn_open_browser.setEnabled(True)
                    return
            else:
                self.opening_browser = False
                self.btn_open_browser.setText("Open Browser")
                self.btn_open_browser.setEnabled(True)
                QMessageBox.critical(
                    self,
                    "Browser Error",
                    f"Could not connect to Chrome:\n{short_err}\n\n"
                    "Tip: Make sure no other Chrome window is still open with this profile, "
                    "or try Temporary Profile in Settings.",
                )
                return
        except Exception as exc:
            self.opening_browser = False
            self.btn_open_browser.setText("Open Browser")
            self.btn_open_browser.setEnabled(True)
            QMessageBox.critical(self, "Browser Error", f"An error occurred while opening Chrome:\n{exc}")
            return

        target_url = "https://www.chess.com" if self.rad_chesscom.isChecked() else "https://www.lichess.org"
        self.chrome.get(target_url)
        self.chrome_url = self.chrome.service.service_url
        self.chrome_session_id = self.chrome.session_id
        self.opening_browser = False
        self.opened_browser = True
        self.btn_open_browser.setText("Browser Connected")
        self.btn_open_browser.setEnabled(False)
        self.btn_start_stop.setEnabled(True)
        self._set_status("Browser Ready", "#F59E0B")

    def on_start_stop_clicked(self) -> None:
        if self.running:
            self.on_stop_clicked()
        else:
            self.on_start_clicked()

    def _on_hotkey_start(self) -> None:
        if self.opened_browser and not self.running:
            self.on_start_clicked()

    def on_start_clicked(self) -> None:
        cfg = self.config.data
        sf_path = cfg.get("stockfish_path", "").strip()
        if not sf_path or not os.path.isfile(sf_path):
            QMessageBox.warning(
                self,
                "Stockfish Not Configured",
                "Please select your Stockfish executable in the Settings tab first.",
            )
            self.tabs.setCurrentWidget(self.settings_tab)
            self.settings_tab.nav_list.setCurrentRow(3)
            return

        slow_mover = int(cfg.get("slow_mover", 100))
        if slow_mover < 10 or slow_mover > 1000:
            QMessageBox.warning(self, "Invalid Parameter", "Slow Mover must be between 10 and 1000.")
            return

        website = "chesscom" if self.rad_chesscom.isChecked() else "lichess"
        if self.chk_mouseless.isChecked() and website == "chesscom":
            QMessageBox.warning(self, "Unsupported Option", "Mouseless mode is only supported on Lichess.org.")
            return

        parent_conn, child_conn = multiprocess.Pipe()
        self.stockfish_bot_pipe = parent_conn
        self.overlay_queue = multiprocess.Queue()

        self.stockfish_bot_process = StockfishBot(
            self.chrome_url,
            self.chrome_session_id,
            website,
            child_conn,
            self.overlay_queue,
            sf_path,
            self.chk_manual.isChecked(),
            self.chk_mouseless.isChecked(),
            self.chk_nonstop_puzzles.isChecked(),
            self.chk_nonstop_matches.isChecked(),
            float(self.spn_latency.value()),
            self.chk_bongcloud.isChecked(),
            slow_mover,
            int(cfg.get("skill_level", 20)),
            int(cfg.get("stockfish_depth", 15)),
            int(cfg.get("memory", 512)),
            int(cfg.get("cpu_threads", 2)),
            eval_only_mode=self.chk_eval_only.isChecked(),
            top_moves_count=int(cfg.get("top_moves_count", 3)),
            pv_length=int(cfg.get("pv_length", 6)),
            manual_hotkey=cfg.get("hotkeys", {}).get("manual_move", "3"),
        )
        self.stockfish_bot_process.start()

        self.overlay_screen_process = multiprocess.Process(
            target=run_overlay,
            args=(self.overlay_queue, cfg.get("overlay", {})),
        )
        self.overlay_screen_process.start()

        self.running = True
        self.btn_start_stop.setText("Starting...")
        self.btn_start_stop.setEnabled(False)
        self._set_status("Starting...", "#F59E0B")

    def on_stop_clicked(self) -> None:
        if self.stockfish_bot_process is not None and self.stockfish_bot_process.is_alive():
            self.stockfish_bot_process.kill()
        self.stockfish_bot_process = None

        if self.stockfish_bot_pipe is not None:
            try:
                self.stockfish_bot_pipe.close()
            except Exception:
                pass
            self.stockfish_bot_pipe = None

        if self.overlay_screen_process is not None and self.overlay_screen_process.is_alive():
            self.overlay_screen_process.kill()
        self.overlay_screen_process = None
        self.overlay_queue = None

        self.running = False
        self.player_is_white = None
        self._render_top_moves([])
        self.live_eval_bar.set_evaluation(None)
        self.live_board.clear_arrows()

        self.btn_start_stop.setText("Start")
        self.btn_start_stop.setObjectName("PrimaryButton")
        self.btn_start_stop.style().unpolish(self.btn_start_stop)
        self.btn_start_stop.style().polish(self.btn_start_stop)
        self.btn_start_stop.setEnabled(self.opened_browser)
        self._set_status(
            "Browser Ready" if self.opened_browser else "Inactive",
            "#F59E0B" if self.opened_browser else "#EF4444",
        )

    # ------------------------------------------------------------------
    # Background Threads -> Qt Signals
    # ------------------------------------------------------------------
    def _start_background_threads(self) -> None:
        threading.Thread(target=self._process_checker_loop, daemon=True).start()
        threading.Thread(target=self._browser_checker_loop, daemon=True).start()
        threading.Thread(target=self._pipe_reader_loop, daemon=True).start()
        threading.Thread(target=self._hotkey_loop, daemon=True).start()

    def _process_checker_loop(self) -> None:
        while not self.exit_flag:
            if (
                self.running
                and self.stockfish_bot_process is not None
                and not self.stockfish_bot_process.is_alive()
            ):
                restart = self.restart_after_stopping
                self.restart_after_stopping = False
                self.sig_bot_stopped.emit(restart)
            time.sleep(0.15)

    def _browser_checker_loop(self) -> None:
        while not self.exit_flag:
            try:
                if (
                    self.opened_browser
                    and self.chrome is not None
                    and "target window already closed"
                    in self.chrome.get_log("driver")[-1]["message"]
                ):
                    self.sig_browser_closed.emit()
            except Exception:
                pass
            time.sleep(0.25)

    def _pipe_reader_loop(self) -> None:
        while not self.exit_flag:
            try:
                if self.stockfish_bot_pipe is not None and self.stockfish_bot_pipe.poll():
                    data = self.stockfish_bot_pipe.recv()
                    self.sig_bot_message.emit(data)
            except (BrokenPipeError, OSError, EOFError):
                self.stockfish_bot_pipe = None
            time.sleep(0.05)

    def _hotkey_loop(self) -> None:
        while not self.exit_flag:
            time.sleep(0.1)
            if not self.opened_browser:
                continue
            hk_start = self.config.get("hotkeys.start", "1")
            hk_stop = self.config.get("hotkeys.stop", "2")
            try:
                if hk_start and keyboard.is_pressed(hk_start):
                    self.sig_hotkey_start.emit()
                    time.sleep(0.35)
                elif hk_stop and keyboard.is_pressed(hk_stop):
                    self.sig_hotkey_stop.emit()
                    time.sleep(0.35)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Signal Handlers (Main UI Thread)
    # ------------------------------------------------------------------
    def _handle_bot_stopped(self, restart_after: bool) -> None:
        self.on_stop_clicked()
        if restart_after and self.opened_browser:
            self.on_start_clicked()

    def _handle_browser_closed(self) -> None:
        self.opened_browser = False
        self.chrome = None
        self.btn_open_browser.setText("Open Browser")
        self.btn_open_browser.setEnabled(True)
        self.on_stop_clicked()

    def _handle_bot_message(self, data) -> None:
        if isinstance(data, dict):
            mtype = data.get("type")
            if mtype == "TOP_MOVES":
                if not self.chk_eval_only.isChecked():
                    self._render_top_moves(data.get("data", []))
            elif mtype == "EVAL":
                self.live_eval_bar.set_evaluation(data.get("data"))
            elif mtype == "PLAYER_COLOR":
                self.player_is_white = data.get("data")
                self.live_eval_bar.set_player_is_white(self.player_is_white)
                self.live_board.set_flipped(self.player_is_white is False)
            elif mtype == "MOVE":
                move_data = data.get("data") or {}
                move_san = move_data.get("move")
                if move_san:
                    self._append_live_move(move_san)
        elif isinstance(data, str):
            if data == "START":
                self._clear_live_moves()
                self._render_top_moves([])
                is_eval_only = self.chk_eval_only.isChecked()
                self._set_status("Eval Only" if is_eval_only else "Running", "#3B82F6" if is_eval_only else "#22C55E")
                self.btn_start_stop.setText("Stop")
                self.btn_start_stop.setObjectName("DangerButton")
                self.btn_start_stop.style().unpolish(self.btn_start_stop)
                self.btn_start_stop.style().polish(self.btn_start_stop)
                self.btn_start_stop.setEnabled(True)
            elif data.startswith("RESTART"):
                self.restart_after_stopping = True
                if self.stockfish_bot_pipe is not None:
                    self.stockfish_bot_pipe.send("DELETE")
            elif data.startswith("M_MOVE"):
                moves = [m for m in data[6:].split(",") if m]
                self._set_live_moves(moves)
            elif data == "ERR_EXE":
                QMessageBox.critical(self, "Engine Error", "Stockfish path provided is not valid.")
            elif data == "ERR_PERM":
                QMessageBox.critical(self, "Engine Error", "Stockfish path provided is not executable.")
            elif data == "ERR_BOARD":
                QMessageBox.warning(self, "Board Not Found", "Could not detect an active chessboard in Chrome.")
            elif data == "ERR_COLOR":
                QMessageBox.warning(self, "Color Error", "Could not detect your player color.")
            elif data == "ERR_MOVES":
                QMessageBox.warning(self, "Moves Error", "Could not read the move list from the page.")
            elif data == "ERR_GAMEOVER":
                QMessageBox.information(self, "Game Over", "This game has already finished.")

    # ------------------------------------------------------------------
    # Live Moves & Top Sequences
    # ------------------------------------------------------------------
    def _clear_live_moves(self) -> None:
        self.match_moves_san = []
        self.match_moves_obj = []
        self.move_table.setRowCount(0)
        self.live_board.set_game_moves([], jump_to_end=True)

    def _set_live_moves(self, san_list: List[str]) -> None:
        self._clear_live_moves()
        board = chess.Board()
        for san in san_list:
            try:
                mv = board.parse_san(san)
                board.push(mv)
                self.match_moves_san.append(san)
                self.match_moves_obj.append(mv)
            except Exception:
                continue
        self._refresh_move_table()
        self.live_board.set_game_moves(self.match_moves_obj, jump_to_end=True)

    def _append_live_move(self, move_san: str) -> None:
        board = chess.Board()
        for mv in self.match_moves_obj:
            board.push(mv)
        try:
            mv = board.parse_san(move_san)
            self.match_moves_san.append(move_san)
            self.match_moves_obj.append(mv)
        except Exception:
            self.match_moves_san.append(move_san)
        self._refresh_move_table()
        self.live_board.set_game_moves(self.match_moves_obj, jump_to_end=True)
        self.live_board.clear_arrows()

    def _refresh_move_table(self) -> None:
        rows = (len(self.match_moves_san) + 1) // 2
        self.move_table.setRowCount(rows)
        for r in range(rows):
            num_item = QTableWidgetItem(str(r + 1))
            num_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.move_table.setItem(r, 0, num_item)
            w_idx = r * 2
            b_idx = r * 2 + 1
            self.move_table.setItem(r, 1, QTableWidgetItem(self.match_moves_san[w_idx]))
            self.move_table.setItem(
                r, 2, QTableWidgetItem(self.match_moves_san[b_idx] if b_idx < len(self.match_moves_san) else "")
            )
        if rows > 0:
            self.move_table.scrollToBottom()

    def _render_top_moves(self, moves_data: List[Dict]) -> None:
        self.last_top_moves_data = moves_data or []

        while self.top_moves_vbox.count():
            item = self.top_moves_vbox.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        if not self.last_top_moves_data:
            placeholder = QLabel(
                "Eval-Only mode is active."
                if self.chk_eval_only.isChecked()
                else "No active candidate moves yet."
            )
            placeholder.setObjectName("MutedLabel")
            placeholder.setWordWrap(True)
            self.top_moves_vbox.addWidget(placeholder)
            self.top_moves_vbox.addStretch(1)
            return

        colors = self.config.get("overlay.arrow_colors", DEFAULT_ARROW_COLORS)
        board_arrows = []

        for idx, info in enumerate(self.last_top_moves_data):
            hex_col = colors[idx] if idx < len(colors) else DEFAULT_ARROW_COLORS[idx % len(DEFAULT_ARROW_COLORS)]
            card = SequenceCard(info, hex_col, self.top_moves_container)
            self.top_moves_vbox.addWidget(card)
            if info.get("uci"):
                board_arrows.append((info["uci"], hex_col))

        self.top_moves_vbox.addStretch(1)
        self.live_board.set_arrows_from_uci(board_arrows)

    # ------------------------------------------------------------------
    # PGN Export & Send to Analysis
    # ------------------------------------------------------------------
    def build_live_pgn_text(self) -> str:
        if not self.match_moves_san:
            return ""
        parts: List[str] = []
        for i in range(0, len(self.match_moves_san), 2):
            move_num = i // 2 + 1
            w = self.match_moves_san[i]
            b = self.match_moves_san[i + 1] if i + 1 < len(self.match_moves_san) else ""
            parts.append(f"{move_num}. {w} {b}".strip())
        return " ".join(parts)

    def on_export_pgn_clicked(self) -> None:
        pgn_text = self.build_live_pgn_text()
        if not pgn_text:
            QMessageBox.information(self, "No Moves", "There are no match moves to export yet.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export PGN", "match.pgn", "Portable Game Notation (*.pgn);;All Files (*.*)"
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(pgn_text)
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", f"Failed to write PGN: {exc}")

    def _on_send_to_analysis(self) -> None:
        pgn_text = self.build_live_pgn_text()
        if not pgn_text:
            QMessageBox.information(self, "No Moves", "Play or monitor a match first to analyze it.")
            return
        self._open_pgn_in_analysis(pgn_text)

    def _open_pgn_in_analysis(self, pgn_text: str) -> None:
        self.tabs.setCurrentWidget(self.analysis_tab)
        self.analysis_tab.load_pgn_text(pgn_text, auto_analyze=False)

    # ------------------------------------------------------------------
    # Clean Shutdown
    # ------------------------------------------------------------------
    def closeEvent(self, event) -> None:
        self.exit_flag = True
        self.on_stop_clicked()
        if self.chrome is not None:
            try:
                self.chrome.quit()
            except Exception:
                pass
            self.chrome = None
        self.config.save()
        event.accept()


if __name__ == "__main__":
    multiprocess.freeze_support()
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
