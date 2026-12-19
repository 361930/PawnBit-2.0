import os
from typing import Dict, List, Optional

import chess
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from board_renderer import ChessThemeCatalog
from config_manager import (
    DEFAULT_ARROW_COLORS,
    ConfigManager,
    discover_chrome_profiles,
    get_dedicated_profile_dir,
    prepare_synced_chrome_profile,
)
from themes import BOARD_THEMES, THEME_PRESETS
from widgets.chessboard import ChessBoardWidget
from widgets.eval_bar import EvalBarWidget


class ColorPickerButton(QPushButton):
    """Clickable color swatch button that opens QColorDialog."""

    color_changed = pyqtSignal(str)

    def __init__(self, hex_color: str = "#81B64C", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._hex = hex_color
        self.setFixedHeight(30)
        self.setMinimumWidth(104)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self._pick_color)
        self._refresh_style()

    def hex_color(self) -> str:
        return self._hex

    def set_hex_color(self, hex_color: str) -> None:
        self._hex = hex_color
        self._refresh_style()

    def _refresh_style(self) -> None:
        col = QColor(self._hex)
        lum = 0.299 * col.red() + 0.587 * col.green() + 0.114 * col.blue()
        fg = "#111111" if lum > 145 else "#FFFFFF"
        self.setText(self._hex.upper())
        self.setStyleSheet(
            f"QPushButton {{ background-color: {self._hex}; color: {fg}; "
            f"border: 1px solid rgba(150,150,150,0.6); border-radius: 6px; font-weight: 700; }}"
        )

    def _pick_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._hex), self, "Select Color")
        if chosen.isValid():
            self._hex = chosen.name().upper()
            self._refresh_style()
            self.color_changed.emit(self._hex)


class SettingsTab(QWidget):
    """
    Categorized enterprise Settings tab with polished navigation sidebar,
    live board/piece & eval-bar previews, and persistent config.json storage.
    """

    settings_changed = pyqtSignal(dict)

    def __init__(self, config: ConfigManager, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.config = config
        self._loading_config: bool = False
        self._arrow_pickers: List[ColorPickerButton] = []
        self._chrome_profiles: List = []
        self._extra_engines: List[Dict] = []

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(16)

        # Left category sidebar (clean rounded navigation panel)
        self.nav_list = QListWidget()
        self.nav_list.setObjectName("SettingsNav")
        self.nav_list.setFixedWidth(235)
        self.nav_list.setSpacing(2)
        self.nav_list.addItems(
            [
                "Appearance & Themes",
                "Evaluation Bar",
                "Overlay Arrows (1–10)",
                "Engine (Stockfish)",
                "Browser & Chrome Profile",
                "Hotkeys & Accessibility",
            ]
        )
        self.nav_list.setCurrentRow(0)
        root.addWidget(self.nav_list)

        # Right side: stacked pages + bottom Save/Reset bar
        right_col = QVBoxLayout()
        right_col.setSpacing(12)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._wrap_scroll(self._build_appearance_page()))
        self.stack.addWidget(self._wrap_scroll(self._build_eval_bar_page()))
        self.stack.addWidget(self._wrap_scroll(self._build_arrows_page()))
        self.stack.addWidget(self._wrap_scroll(self._build_engine_page()))
        self.stack.addWidget(self._wrap_scroll(self._build_browser_page()))
        self.stack.addWidget(self._wrap_scroll(self._build_hotkeys_page()))

        self.nav_list.currentRowChanged.connect(self.stack.setCurrentIndex)
        right_col.addWidget(self.stack, 1)

        # Bottom action bar
        action_bar = QFrame()
        action_bar.setObjectName("Card")
        bar_layout = QHBoxLayout(action_bar)
        bar_layout.setContentsMargins(14, 10, 14, 10)
        bar_layout.setSpacing(10)

        self.status_hint = QLabel("All settings persist automatically to config.json")
        self.status_hint.setObjectName("MutedLabel")
        bar_layout.addWidget(self.status_hint, 1)

        self.btn_reset = QPushButton("Reset Defaults")
        self.btn_reset.clicked.connect(self._on_reset_defaults)
        bar_layout.addWidget(self.btn_reset)

        self.btn_save = QPushButton("Save & Apply Settings")
        self.btn_save.setObjectName("PrimaryButton")
        self.btn_save.clicked.connect(self.apply_and_save)
        bar_layout.addWidget(self.btn_save)

        right_col.addWidget(action_bar)
        root.addLayout(right_col, 1)

        self.load_from_config()

    def _wrap_scroll(self, widget: QWidget) -> QScrollArea:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(widget)
        return area

    # --- Page 1: Appearance, Boards & Piece Sets ---
    def _build_appearance_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 4, 8, 4)
        layout.setSpacing(16)

        theme_box = QGroupBox("App Theme && Color Palette")
        form = QFormLayout(theme_box)
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.chk_dark_mode = QCheckBox("Enable Dark Mode")
        form.addRow("Color Mode:", self.chk_dark_mode)

        self.cmb_theme_preset = QComboBox()
        for key, data in THEME_PRESETS.items():
            self.cmb_theme_preset.addItem(data["label"], key)
        form.addRow("Theme Preset:", self.cmb_theme_preset)

        accent_row = QHBoxLayout()
        accent_row.setSpacing(10)
        self.btn_accent_color = ColorPickerButton("#81B64C")
        btn_reset_accent = QPushButton("Use Preset Accent")
        btn_reset_accent.clicked.connect(self._reset_accent_to_preset)
        accent_row.addWidget(self.btn_accent_color)
        accent_row.addWidget(btn_reset_accent)
        accent_row.addStretch(1)
        form.addRow("Custom Accent Color:", accent_row)

        self.chk_always_on_top = QCheckBox("Keep PawnBit window always on top")
        form.addRow("Window Behavior:", self.chk_always_on_top)
        layout.addWidget(theme_box)

        # Board & Piece Sets with Live Preview
        board_box = QGroupBox("Chessboard && Piece Sets (Integrated Chess.com Themes)")
        b_outer = QHBoxLayout(board_box)
        b_outer.setSpacing(18)

        bform = QFormLayout()
        bform.setSpacing(12)

        self.cmb_board_theme = QComboBox()
        for key, label in ChessThemeCatalog.get_boards().items():
            self.cmb_board_theme.addItem(label, key)
        for key, data in BOARD_THEMES.items():
            self.cmb_board_theme.addItem(data["name"], key)
        self.cmb_board_theme.currentIndexChanged.connect(self._update_board_preview)
        bform.addRow("Board Theme:", self.cmb_board_theme)

        self.cmb_piece_theme = QComboBox()
        for key, label in ChessThemeCatalog.get_pieces().items():
            self.cmb_piece_theme.addItem(label, key)
        self.cmb_piece_theme.currentIndexChanged.connect(self._update_board_preview)
        bform.addRow("Piece Set:", self.cmb_piece_theme)

        self.chk_board_coords = QCheckBox("Show algebraic coordinates (a–h, 1–8)")
        self.chk_board_coords.toggled.connect(self._update_board_preview)
        bform.addRow("Coordinates:", self.chk_board_coords)

        self.chk_enable_animations = QCheckBox("Enable smooth piece slide animations")
        bform.addRow("Animations:", self.chk_enable_animations)

        b_outer.addLayout(bform, 1)

        # Live mini chessboard preview
        self.board_preview = ChessBoardWidget(show_controls=False)
        self.board_preview.setFixedSize(210, 210)
        sample_moves = [chess.Move.from_uci(u) for u in ("e2e4", "e7e5", "g1f3", "b8c6", "f1b5")]
        self.board_preview.set_game_moves(sample_moves, jump_to_end=True)
        b_outer.addWidget(self.board_preview, 0, Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(board_box)
        layout.addStretch(1)
        return page

    # --- Page 2: Eval Bar ---
    def _build_eval_bar_page(self) -> QWidget:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(4, 4, 8, 4)
        layout.setSpacing(16)

        left = QVBoxLayout()
        box = QGroupBox("Evaluation Bar Customization")
        form = QFormLayout(box)
        form.setSpacing(12)

        self.btn_eval_white = ColorPickerButton("#F0EDE6")
        self.btn_eval_white.color_changed.connect(self._update_eval_preview)
        form.addRow("White Advantage Color:", self.btn_eval_white)

        self.btn_eval_black = ColorPickerButton("#2B2927")
        self.btn_eval_black.color_changed.connect(self._update_eval_preview)
        form.addRow("Black Advantage Color:", self.btn_eval_black)

        self.spn_eval_width = QSpinBox()
        self.spn_eval_width.setRange(24, 60)
        self.spn_eval_width.setSuffix(" px")
        self.spn_eval_width.valueChanged.connect(self._update_eval_preview)
        form.addRow("Bar Width:", self.spn_eval_width)

        self.chk_eval_numeric = QCheckBox("Show numeric score (+1.4, M3)")
        self.chk_eval_numeric.toggled.connect(self._update_eval_preview)
        form.addRow("Score Label:", self.chk_eval_numeric)

        self.chk_eval_smooth = QCheckBox("Smooth animated transitions")
        form.addRow("Animation:", self.chk_eval_smooth)

        self.chk_eval_auto_flip = QCheckBox("Auto-flip bar when playing as Black")
        form.addRow("Orientation:", self.chk_eval_auto_flip)

        left.addWidget(box)
        left.addStretch(1)
        layout.addLayout(left, 1)

        preview_box = QGroupBox("Live Preview")
        preview_box.setFixedWidth(165)
        p_layout = QVBoxLayout(preview_box)
        p_layout.setSpacing(10)
        p_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.eval_preview = EvalBarWidget()
        self.eval_preview.setMinimumHeight(230)
        self.eval_preview.set_evaluation({"type": "cp", "value": 165})
        p_layout.addWidget(self.eval_preview, 1, Qt.AlignmentFlag.AlignCenter)

        self.sld_preview_eval = QSlider(Qt.Orientation.Horizontal)
        self.sld_preview_eval.setRange(-800, 800)
        self.sld_preview_eval.setValue(165)
        self.sld_preview_eval.valueChanged.connect(
            lambda val: self.eval_preview.set_evaluation({"type": "cp", "value": val})
        )
        p_layout.addWidget(QLabel("Test Eval:"))
        p_layout.addWidget(self.sld_preview_eval)

        layout.addWidget(preview_box)
        return page

    # --- Page 3: Overlay Arrows ---
    def _build_arrows_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 4, 8, 4)
        layout.setSpacing(16)

        general_box = QGroupBox("Multi-PV && Overlay Arrow Settings")
        form = QFormLayout(general_box)
        form.setSpacing(12)

        self.spn_top_moves = QSpinBox()
        self.spn_top_moves.setRange(1, 10)
        form.addRow("Top Moves to Show (1–10):", self.spn_top_moves)

        self.spn_pv_length = QSpinBox()
        self.spn_pv_length.setRange(2, 12)
        self.spn_pv_length.setSuffix(" half-moves")
        form.addRow("Sequence Preview Length:", self.spn_pv_length)

        op_row = QHBoxLayout()
        op_row.setSpacing(10)
        self.sld_arrow_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sld_arrow_opacity.setRange(40, 255)
        self.lbl_arrow_opacity = QLabel("69%")
        self.sld_arrow_opacity.valueChanged.connect(lambda v: self.lbl_arrow_opacity.setText(f"{int(v/255*100)}%"))
        op_row.addWidget(self.sld_arrow_opacity, 1)
        op_row.addWidget(self.lbl_arrow_opacity)
        form.addRow("Arrow Opacity:", op_row)

        self.spn_arrow_scale = QDoubleSpinBox()
        self.spn_arrow_scale.setRange(0.6, 1.6)
        self.spn_arrow_scale.setSingleStep(0.1)
        form.addRow("Arrow Thickness Scale:", self.spn_arrow_scale)

        self.chk_rank_badges = QCheckBox("Show numbered rank badges (#1, #2, ...) at arrow base")
        form.addRow("Rank Numbers:", self.chk_rank_badges)

        self.chk_eval_labels = QCheckBox("Show evaluation score pills (+1.45, M3) on each arrow")
        form.addRow("Arrow Score Points:", self.chk_eval_labels)
        layout.addWidget(general_box)

        colors_box = QGroupBox("Individual Arrow Colors (Move #1 to #10)")
        grid = QGridLayout(colors_box)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        self._arrow_pickers = []
        for i in range(10):
            row = i // 2
            col = (i % 2) * 2
            lbl = QLabel(f"Move #{i + 1}:")
            picker = ColorPickerButton(DEFAULT_ARROW_COLORS[i])
            self._arrow_pickers.append(picker)
            grid.addWidget(lbl, row, col)
            grid.addWidget(picker, row, col + 1)

        btn_reset_colors = QPushButton("Reset Arrow Colors to Defaults")
        btn_reset_colors.clicked.connect(self._reset_arrow_colors)
        grid.addWidget(btn_reset_colors, 5, 0, 1, 4)

        layout.addWidget(colors_box)
        layout.addStretch(1)
        return page

    # --- Page 4: Engine (Stockfish) ---
    def _build_engine_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 4, 8, 4)
        layout.setSpacing(16)

        path_box = QGroupBox("Stockfish Executable (Saved Automatically)")
        p_layout = QVBoxLayout(path_box)
        p_layout.setSpacing(10)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.txt_stockfish_path = QLineEdit()
        self.txt_stockfish_path.setPlaceholderText("Select path to stockfish.exe ...")
        self.txt_stockfish_path.textChanged.connect(self._update_stockfish_status)
        btn_browse = QPushButton("Browse...")
        btn_browse.clicked.connect(self._browse_stockfish)
        row.addWidget(self.txt_stockfish_path, 1)
        row.addWidget(btn_browse)
        p_layout.addLayout(row)

        self.lbl_stockfish_status = QLabel("")
        self.lbl_stockfish_status.setObjectName("MutedLabel")
        p_layout.addWidget(self.lbl_stockfish_status)
        layout.addWidget(path_box)

        params_box = QGroupBox("Stockfish Parameters")
        form = QFormLayout(params_box)
        form.setSpacing(12)

        self.spn_depth = QSpinBox()
        self.spn_depth.setRange(1, 25)
        form.addRow("Live Search Depth:", self.spn_depth)

        self.spn_skill = QSpinBox()
        self.spn_skill.setRange(0, 20)
        form.addRow("Skill Level (0–20):", self.spn_skill)

        self.spn_threads = QSpinBox()
        self.spn_threads.setRange(1, max(4, os.cpu_count() or 8))
        form.addRow("CPU Threads:", self.spn_threads)

        self.spn_memory = QSpinBox()
        self.spn_memory.setRange(16, 8192)
        self.spn_memory.setSingleStep(64)
        self.spn_memory.setSuffix(" MB")
        form.addRow("Hash Memory:", self.spn_memory)

        self.spn_slow_mover = QSpinBox()
        self.spn_slow_mover.setRange(10, 1000)
        form.addRow("Slow Mover (10–1000):", self.spn_slow_mover)

        self.spn_analysis_depth = QSpinBox()
        self.spn_analysis_depth.setRange(8, 22)
        form.addRow("PGN Analysis Depth:", self.spn_analysis_depth)

        layout.addWidget(params_box)

        # Multi-Engine Support (Maia / Komodo / Leela / Custom UCI)
        multi_box = QGroupBox("Additional UCI Engines (Maia / Komodo / Leela)")
        ml = QVBoxLayout(multi_box)
        ml.setSpacing(8)
        self.lst_extra_engines = QListWidget()
        self.lst_extra_engines.setMaximumHeight(105)
        ml.addWidget(self.lst_extra_engines)
        m_btns = QHBoxLayout()
        btn_add_eng = QPushButton("Add UCI Engine...")
        btn_add_eng.clicked.connect(self._on_add_extra_engine)
        btn_rem_eng = QPushButton("Remove Selected")
        btn_rem_eng.clicked.connect(self._on_remove_extra_engine)
        m_btns.addWidget(btn_add_eng)
        m_btns.addWidget(btn_rem_eng)
        m_btns.addStretch(1)
        ml.addLayout(m_btns)
        layout.addWidget(multi_box)

        layout.addStretch(1)
        return page

    # --- Page 5: Browser & Chrome Profile ---
    def _build_browser_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 4, 8, 4)
        layout.setSpacing(16)

        browser_box = QGroupBox("Chrome Profile Configuration")
        form = QFormLayout(browser_box)
        form.setSpacing(12)

        self.cmb_profile_mode = QComboBox()
        self.cmb_profile_mode.addItem("Dedicated PawnBit Profile (Recommended — stays signed in)", "dedicated")
        self.cmb_profile_mode.addItem("Existing Chrome Profile (Synced copy for Chrome 136+)", "system")
        self.cmb_profile_mode.addItem("Temporary Clean Profile (Fresh every launch)", "temporary")
        self.cmb_profile_mode.currentIndexChanged.connect(self._on_chrome_profile_changed)
        form.addRow("Profile Mode:", self.cmb_profile_mode)

        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)
        self.txt_chrome_user_data = QLineEdit()
        self.txt_chrome_user_data.editingFinished.connect(self._on_chrome_profile_changed)
        btn_dir = QPushButton("Browse...")
        btn_dir.clicked.connect(self._browse_chrome_user_data)
        dir_row.addWidget(self.txt_chrome_user_data, 1)
        dir_row.addWidget(btn_dir)
        form.addRow("Chrome User Data Folder:", dir_row)

        prof_row = QHBoxLayout()
        prof_row.setSpacing(8)
        self.cmb_chrome_profile = QComboBox()
        self.cmb_chrome_profile.currentIndexChanged.connect(self._on_chrome_profile_changed)
        btn_refresh = QPushButton("Refresh")
        btn_refresh.clicked.connect(self._refresh_chrome_profiles)
        self.btn_resync_profile = QPushButton("Re-sync")
        self.btn_resync_profile.setToolTip("Re-copy settings and bookmarks from your selected Chrome profile")
        self.btn_resync_profile.clicked.connect(self._on_resync_chrome_profile)
        prof_row.addWidget(self.cmb_chrome_profile, 1)
        prof_row.addWidget(btn_refresh)
        prof_row.addWidget(self.btn_resync_profile)
        form.addRow("Chrome Profile:", prof_row)

        self.lbl_profile_note = QLabel("")
        self.lbl_profile_note.setObjectName("MutedLabel")
        self.lbl_profile_note.setWordWrap(True)
        form.addRow("", self.lbl_profile_note)

        layout.addWidget(browser_box)
        layout.addStretch(1)
        return page

    # --- Page 6: Hotkeys & Accessibility ---
    def _build_hotkeys_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 4, 8, 4)
        layout.setSpacing(16)

        acc_box = QGroupBox("Accessibility")
        aform = QFormLayout(acc_box)
        aform.setSpacing(12)

        scale_row = QHBoxLayout()
        scale_row.setSpacing(10)
        self.sld_font_scale = QSlider(Qt.Orientation.Horizontal)
        self.sld_font_scale.setRange(85, 130)
        self.sld_font_scale.setSingleStep(5)
        self.lbl_font_scale = QLabel("100%")
        self.sld_font_scale.valueChanged.connect(lambda v: self.lbl_font_scale.setText(f"{v}%"))
        scale_row.addWidget(self.sld_font_scale, 1)
        scale_row.addWidget(self.lbl_font_scale)
        aform.addRow("UI Font Scale:", scale_row)
        layout.addWidget(acc_box)

        hk_box = QGroupBox("Global Hotkeys")
        hform = QFormLayout(hk_box)
        hform.setSpacing(12)

        self.txt_hk_start = QLineEdit()
        self.txt_hk_start.setMaxLength(16)
        hform.addRow("Start Bot / Monitor:", self.txt_hk_start)

        self.txt_hk_stop = QLineEdit()
        self.txt_hk_stop.setMaxLength(16)
        hform.addRow("Stop Bot / Monitor:", self.txt_hk_stop)

        self.txt_hk_manual = QLineEdit()
        self.txt_hk_manual.setMaxLength(16)
        hform.addRow("Play Best Move (Manual Mode):", self.txt_hk_manual)

        layout.addWidget(hk_box)
        layout.addStretch(1)
        return page

    # --- Helpers ---
    def _browse_stockfish(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Stockfish Executable",
            os.path.dirname(self.txt_stockfish_path.text()) if self.txt_stockfish_path.text() else "",
            "Executables (*.exe);;All Files (*.*)",
        )
        if file_path:
            self.txt_stockfish_path.setText(file_path)

    def _on_add_extra_engine(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Additional UCI Chess Engine (Maia / Komodo / LC0 / Stockfish)",
            "",
            "Executables (*.exe);;All Files (*.*)",
        )
        if not file_path:
            return
        name = os.path.splitext(os.path.basename(file_path))[0]
        self._extra_engines.append({"name": name, "path": file_path})
        self._refresh_extra_engines_list()

    def _on_remove_extra_engine(self) -> None:
        row = self.lst_extra_engines.currentRow()
        if 0 <= row < len(self._extra_engines):
            self._extra_engines.pop(row)
            self._refresh_extra_engines_list()

    def _refresh_extra_engines_list(self) -> None:
        self.lst_extra_engines.clear()
        for eng in self._extra_engines:
            self.lst_extra_engines.addItem(f"{eng.get('name', 'UCI')} — {eng.get('path', '')}")

    def _update_stockfish_status(self) -> None:
        path = self.txt_stockfish_path.text().strip()
        if not path:
            self.lbl_stockfish_status.setText("Status: Not configured")
        elif os.path.isfile(path):
            self.lbl_stockfish_status.setText(f"Status: Ready ({os.path.basename(path)})")
        else:
            self.lbl_stockfish_status.setText("Status: File not found — please select a valid executable")

    def _browse_chrome_user_data(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Select Chrome User Data Directory", self.txt_chrome_user_data.text()
        )
        if folder:
            if os.path.isfile(os.path.join(folder, "Preferences")) and not os.path.isfile(os.path.join(folder, "Local State")):
                prof_name = os.path.basename(folder)
                parent_dir = os.path.dirname(folder)
                self.txt_chrome_user_data.setText(parent_dir)
                self._refresh_chrome_profiles(preferred_profile=prof_name)
            else:
                self.txt_chrome_user_data.setText(folder)
                self._refresh_chrome_profiles()
            self._on_chrome_profile_changed()

    def _refresh_chrome_profiles(self, preferred_profile: Optional[str] = None) -> None:
        current_dir = preferred_profile or self.cmb_chrome_profile.currentData() or self.config.get("chrome.profile_directory", "Default")
        self.cmb_chrome_profile.blockSignals(True)
        self.cmb_chrome_profile.clear()
        self._chrome_profiles = discover_chrome_profiles(self.txt_chrome_user_data.text().strip())
        selected_idx = 0
        for idx, (dir_name, label) in enumerate(self._chrome_profiles):
            self.cmb_chrome_profile.addItem(label, dir_name)
            if dir_name == current_dir:
                selected_idx = idx
        self.cmb_chrome_profile.setCurrentIndex(selected_idx)
        self.cmb_chrome_profile.blockSignals(False)

    def _on_chrome_profile_changed(self) -> None:
        self._update_profile_controls_enabled()
        if self._loading_config:
            return
        self.config.data["chrome"] = {
            "profile_mode": self.cmb_profile_mode.currentData() or "dedicated",
            "user_data_dir": self.txt_chrome_user_data.text().strip(),
            "profile_directory": self.cmb_chrome_profile.currentData() or "Default",
        }
        self.config.save()
        self.status_hint.setText("Chrome profile selection saved.")
        self.settings_changed.emit(self.config.data)

    def _on_resync_chrome_profile(self) -> None:
        user_data = self.txt_chrome_user_data.text().strip()
        prof_dir = self.cmb_chrome_profile.currentData() or "Default"
        prepare_synced_chrome_profile(user_data, prof_dir, force_resync=True)
        self.status_hint.setText(f"Re-synced Chrome profile '{prof_dir}' successfully.")

    def _update_profile_controls_enabled(self) -> None:
        mode = self.cmb_profile_mode.currentData()
        is_system = mode == "system"
        self.txt_chrome_user_data.setEnabled(is_system)
        self.cmb_chrome_profile.setEnabled(is_system)
        self.btn_resync_profile.setEnabled(is_system)
        if mode == "dedicated":
            self.lbl_profile_note.setText(
                f"Uses a persistent PawnBit Chrome profile at {get_dedicated_profile_dir()}. "
                "Sign into Chess.com/Lichess once and your login stays saved permanently without conflicting with regular Chrome."
            )
        elif mode == "system":
            self.lbl_profile_note.setText(
                "Creates a persistent synced copy under chrome_profile_synced/ so Selenium works on Chrome 136+. "
                "Note: Windows Chrome 127+ encrypts cookies per folder, so sign in once on first launch—your login will stay saved after that."
            )
        else:
            self.lbl_profile_note.setText("Launches a fresh temporary Chrome session each time (nothing saved).")

    def _reset_accent_to_preset(self) -> None:
        preset = self.cmb_theme_preset.currentData()
        mode = "dark" if self.chk_dark_mode.isChecked() else "light"
        accent = THEME_PRESETS.get(preset, THEME_PRESETS["obsidian_green"])[mode]["accent"]
        self.btn_accent_color.set_hex_color(accent)

    def _reset_arrow_colors(self) -> None:
        for idx, picker in enumerate(self._arrow_pickers):
            picker.set_hex_color(DEFAULT_ARROW_COLORS[idx])

    def _update_board_preview(self) -> None:
        self.board_preview.apply_settings(
            {
                "theme": self.cmb_board_theme.currentData() or "9rdwe",
                "piece_theme": self.cmb_piece_theme.currentData() or "classic",
                "show_coordinates": self.chk_board_coords.isChecked(),
            }
        )

    def _update_eval_preview(self) -> None:
        self.eval_preview.apply_settings(
            {
                "white_color": self.btn_eval_white.hex_color(),
                "black_color": self.btn_eval_black.hex_color(),
                "width": self.spn_eval_width.value(),
                "show_numeric": self.chk_eval_numeric.isChecked(),
                "smooth_animation": self.chk_eval_smooth.isChecked(),
                "auto_flip": self.chk_eval_auto_flip.isChecked(),
            }
        )

    # --- Load / Save ---
    def load_from_config(self) -> None:
        self._loading_config = True
        cfg = self.config.data

        self.chk_dark_mode.setChecked(cfg.get("theme_mode", "dark") == "dark")
        preset_idx = self.cmb_theme_preset.findData(cfg.get("theme_preset", "obsidian_green"))
        self.cmb_theme_preset.setCurrentIndex(max(0, preset_idx))
        self.btn_accent_color.set_hex_color(cfg.get("accent_color", "#81B64C"))
        self.chk_always_on_top.setChecked(bool(cfg.get("always_on_top", True)))

        b_cfg = cfg.get("board", {})
        b_idx = self.cmb_board_theme.findData(b_cfg.get("theme", "9rdwe"))
        self.cmb_board_theme.setCurrentIndex(max(0, b_idx))
        p_idx = self.cmb_piece_theme.findData(b_cfg.get("piece_theme", "classic"))
        self.cmb_piece_theme.setCurrentIndex(max(0, p_idx))
        self.chk_board_coords.setChecked(bool(b_cfg.get("show_coordinates", True)))
        self.chk_enable_animations.setChecked(bool(b_cfg.get("enable_animations", True)))
        self._update_board_preview()

        eb = cfg.get("eval_bar", {})
        self.btn_eval_white.set_hex_color(eb.get("white_color", "#F0EDE6"))
        self.btn_eval_black.set_hex_color(eb.get("black_color", "#2B2927"))
        self.spn_eval_width.setValue(int(eb.get("width", 36)))
        self.chk_eval_numeric.setChecked(bool(eb.get("show_numeric", True)))
        self.chk_eval_smooth.setChecked(bool(eb.get("smooth_animation", True)))
        self.chk_eval_auto_flip.setChecked(bool(eb.get("auto_flip", True)))
        self._update_eval_preview()

        ov = cfg.get("overlay", {})
        self.spn_top_moves.setValue(int(cfg.get("top_moves_count", 3)))
        self.spn_pv_length.setValue(int(cfg.get("pv_length", 6)))
        self.sld_arrow_opacity.setValue(int(ov.get("opacity", 175)))
        self.lbl_arrow_opacity.setText(f"{int(self.sld_arrow_opacity.value() / 255 * 100)}%")
        self.spn_arrow_scale.setValue(float(ov.get("arrow_scale", 1.0)))
        self.chk_rank_badges.setChecked(bool(ov.get("show_rank_badges", True)))
        self.chk_eval_labels.setChecked(bool(ov.get("show_eval_labels", True)))
        colors = ov.get("arrow_colors", DEFAULT_ARROW_COLORS)
        for idx, picker in enumerate(self._arrow_pickers):
            picker.set_hex_color(colors[idx] if idx < len(colors) else DEFAULT_ARROW_COLORS[idx])

        self.txt_stockfish_path.setText(cfg.get("stockfish_path", ""))
        self._update_stockfish_status()
        self.spn_depth.setValue(int(cfg.get("stockfish_depth", 15)))
        self.spn_skill.setValue(int(cfg.get("skill_level", 20)))
        self.spn_threads.setValue(int(cfg.get("cpu_threads", 2)))
        self.spn_memory.setValue(int(cfg.get("memory", 512)))
        self.spn_slow_mover.setValue(int(cfg.get("slow_mover", 100)))
        self.spn_analysis_depth.setValue(int(cfg.get("analysis", {}).get("depth", 14)))
        self._extra_engines = [dict(e) for e in cfg.get("additional_engines", []) if isinstance(e, dict)]
        self._refresh_extra_engines_list()

        ch = cfg.get("chrome", {})
        m_idx = self.cmb_profile_mode.findData(ch.get("profile_mode", "dedicated"))
        self.cmb_profile_mode.setCurrentIndex(max(0, m_idx))
        user_data_dir = ch.get("user_data_dir", "")
        prof_dir = ch.get("profile_directory", "Default")
        if user_data_dir and os.path.isfile(os.path.join(user_data_dir, "Preferences")) and not os.path.isfile(os.path.join(user_data_dir, "Local State")):
            prof_dir = os.path.basename(user_data_dir)
            user_data_dir = os.path.dirname(user_data_dir)
        self.txt_chrome_user_data.setText(user_data_dir)
        self._refresh_chrome_profiles(preferred_profile=prof_dir)
        self._update_profile_controls_enabled()

        self.sld_font_scale.setValue(int(cfg.get("font_scale", 100)))
        self.lbl_font_scale.setText(f"{self.sld_font_scale.value()}%")
        hk = cfg.get("hotkeys", {})
        self.txt_hk_start.setText(hk.get("start", "1"))
        self.txt_hk_stop.setText(hk.get("stop", "2"))
        self.txt_hk_manual.setText(hk.get("manual_move", "3"))
        self._loading_config = False

    def apply_and_save(self) -> None:
        cfg = self.config.data
        cfg["theme_mode"] = "dark" if self.chk_dark_mode.isChecked() else "light"
        cfg["theme_preset"] = self.cmb_theme_preset.currentData()
        cfg["accent_color"] = self.btn_accent_color.hex_color()
        cfg["always_on_top"] = self.chk_always_on_top.isChecked()
        cfg["font_scale"] = self.sld_font_scale.value()

        cfg["board"] = {
            "theme": self.cmb_board_theme.currentData(),
            "piece_theme": self.cmb_piece_theme.currentData(),
            "show_coordinates": self.chk_board_coords.isChecked(),
            "enable_animations": self.chk_enable_animations.isChecked(),
        }
        cfg["eval_bar"] = {
            "white_color": self.btn_eval_white.hex_color(),
            "black_color": self.btn_eval_black.hex_color(),
            "width": self.spn_eval_width.value(),
            "show_numeric": self.chk_eval_numeric.isChecked(),
            "smooth_animation": self.chk_eval_smooth.isChecked(),
            "auto_flip": self.chk_eval_auto_flip.isChecked(),
        }
        cfg["top_moves_count"] = self.spn_top_moves.value()
        cfg["pv_length"] = self.spn_pv_length.value()
        cfg["overlay"] = {
            "opacity": self.sld_arrow_opacity.value(),
            "arrow_scale": round(self.spn_arrow_scale.value(), 2),
            "show_rank_badges": self.chk_rank_badges.isChecked(),
            "show_eval_labels": self.chk_eval_labels.isChecked(),
            "arrow_colors": [p.hex_color() for p in self._arrow_pickers],
        }
        cfg["stockfish_path"] = self.txt_stockfish_path.text().strip()
        cfg["stockfish_depth"] = self.spn_depth.value()
        cfg["skill_level"] = self.spn_skill.value()
        cfg["cpu_threads"] = self.spn_threads.value()
        cfg["memory"] = self.spn_memory.value()
        cfg["slow_mover"] = self.spn_slow_mover.value()
        cfg["analysis"] = {"depth": self.spn_analysis_depth.value()}
        cfg["additional_engines"] = list(self._extra_engines)
        cfg["chrome"] = {
            "profile_mode": self.cmb_profile_mode.currentData(),
            "user_data_dir": self.txt_chrome_user_data.text().strip(),
            "profile_directory": self.cmb_chrome_profile.currentData() or "Default",
        }
        cfg["hotkeys"] = {
            "start": self.txt_hk_start.text().strip() or "1",
            "stop": self.txt_hk_stop.text().strip() or "2",
            "manual_move": self.txt_hk_manual.text().strip() or "3",
        }

        self.config.save()
        self.status_hint.setText("Settings saved and applied!")
        self.settings_changed.emit(cfg)

    def _on_reset_defaults(self) -> None:
        self.config.reset_defaults()
        self.load_from_config()
        self.status_hint.setText("Restored default settings.")
        self.settings_changed.emit(self.config.data)
