from pathlib import Path
from typing import Dict


ASSETS_DIR = Path(__file__).resolve().parent / "assets"
BRAND_DIR = ASSETS_DIR / "brand"


BOARD_THEMES: Dict[str, Dict[str, str]] = {
    "chesscom_green": {
        "name": "Chess.com Green (Vector)",
        "light": "#EBECD0",
        "dark": "#779556",
        "last_light": "#F5F682",
        "last_dark": "#B9CA43",
    },
    "walnut_flat": {
        "name": "Tournament Walnut (Vector)",
        "light": "#F0D9B5",
        "dark": "#B58863",
        "last_light": "#CDD26A",
        "last_dark": "#AAA23A",
    },
    "slate_blue": {
        "name": "Ocean Slate (Vector)",
        "light": "#DEE3E6",
        "dark": "#8CA2AD",
        "last_light": "#B7D5E5",
        "last_dark": "#6E9BB3",
    },
    "midnight": {
        "name": "Midnight Carbon (Vector)",
        "light": "#9FA8B8",
        "dark": "#4A5568",
        "last_light": "#6B8E5B",
        "last_dark": "#486B3A",
    },
}


THEME_PRESETS: Dict[str, Dict[str, Dict[str, str]]] = {
    "obsidian_green": {
        "label": "Obsidian Green",
        "dark": {
            "bg": "#121316",
            "surface": "#1B1D22",
            "surface_alt": "#24272E",
            "surface_hover": "#2D313A",
            "border": "#303540",
            "text": "#F3F4F6",
            "text_muted": "#9CA3AF",
            "accent": "#81B64C",
            "accent_hover": "#95C95F",
            "danger": "#EF4444",
            "warning": "#F59E0B",
            "info": "#3B82F6",
        },
        "light": {
            "bg": "#F3F4F6",
            "surface": "#FFFFFF",
            "surface_alt": "#F9FAFB",
            "surface_hover": "#EEF2F6",
            "border": "#D1D5DB",
            "text": "#111827",
            "text_muted": "#4B5563",
            "accent": "#699A3B",
            "accent_hover": "#5A8731",
            "danger": "#DC2626",
            "warning": "#D97706",
            "info": "#2563EB",
        },
    },
    "chesscom_classic": {
        "label": "Chess.com Classic",
        "dark": {
            "bg": "#262421",
            "surface": "#302E2B",
            "surface_alt": "#3A3835",
            "surface_hover": "#45423E",
            "border": "#4A4743",
            "text": "#FFFFFF",
            "text_muted": "#BABABA",
            "accent": "#81B64C",
            "accent_hover": "#96C961",
            "danger": "#E04F5F",
            "warning": "#E5A00D",
            "info": "#5C9CE6",
        },
        "light": {
            "bg": "#F1F1EE",
            "surface": "#FFFFFF",
            "surface_alt": "#F7F7F4",
            "surface_hover": "#EAEAE5",
            "border": "#D5D4CE",
            "text": "#262421",
            "text_muted": "#666460",
            "accent": "#769656",
            "accent_hover": "#648247",
            "danger": "#D13B3B",
            "warning": "#CC8B00",
            "info": "#2F74C0",
        },
    },
    "midnight_slate": {
        "label": "Midnight Slate",
        "dark": {
            "bg": "#0F172A",
            "surface": "#1E293B",
            "surface_alt": "#263348",
            "surface_hover": "#334155",
            "border": "#334155",
            "text": "#F8FAFC",
            "text_muted": "#94A3B8",
            "accent": "#38BDF8",
            "accent_hover": "#7DD3FC",
            "danger": "#F87171",
            "warning": "#FBBF24",
            "info": "#60A5FA",
        },
        "light": {
            "bg": "#F1F5F9",
            "surface": "#FFFFFF",
            "surface_alt": "#F8FAFC",
            "surface_hover": "#E2E8F0",
            "border": "#CBD5E1",
            "text": "#0F172A",
            "text_muted": "#475569",
            "accent": "#0284C7",
            "accent_hover": "#0369A1",
            "danger": "#DC2626",
            "warning": "#D97706",
            "info": "#2563EB",
        },
    },
    "emerald_noir": {
        "label": "Emerald Noir",
        "dark": {
            "bg": "#0D1110",
            "surface": "#151C19",
            "surface_alt": "#1D2723",
            "surface_hover": "#25332E",
            "border": "#2A3B34",
            "text": "#ECFDF5",
            "text_muted": "#8FA99D",
            "accent": "#32CD32",
            "accent_hover": "#4CE04C",
            "danger": "#EF4444",
            "warning": "#F59E0B",
            "info": "#38BDF8",
        },
        "light": {
            "bg": "#ECFDF5",
            "surface": "#FFFFFF",
            "surface_alt": "#F0FDF4",
            "surface_hover": "#DCFCE7",
            "border": "#BBF7D0",
            "text": "#064E3B",
            "text_muted": "#3F6B5D",
            "accent": "#16A34A",
            "accent_hover": "#15803D",
            "danger": "#DC2626",
            "warning": "#D97706",
            "info": "#0284C7",
        },
    },
    "high_contrast": {
        "label": "High Contrast (Accessible)",
        "dark": {
            "bg": "#000000",
            "surface": "#0E0E0E",
            "surface_alt": "#1A1A1A",
            "surface_hover": "#292929",
            "border": "#FFFFFF",
            "text": "#FFFFFF",
            "text_muted": "#E5E7EB",
            "accent": "#00FF66",
            "accent_hover": "#66FF99",
            "danger": "#FF4D4D",
            "warning": "#FFD60A",
            "info": "#33BBFF",
        },
        "light": {
            "bg": "#FFFFFF",
            "surface": "#FFFFFF",
            "surface_alt": "#F5F5F5",
            "surface_hover": "#E5E5E5",
            "border": "#000000",
            "text": "#000000",
            "text_muted": "#222222",
            "accent": "#005FCC",
            "accent_hover": "#004499",
            "danger": "#B91C1C",
            "warning": "#B45309",
            "info": "#1D4ED8",
        },
    },
}


def get_brand_asset(filename: str) -> str:
    candidate = BRAND_DIR / filename
    if candidate.exists():
        return str(candidate)
    fallback = ASSETS_DIR / filename
    if fallback.exists():
        return str(fallback)
    return ""


def get_palette(preset: str, mode: str, custom_accent: str = "") -> Dict[str, str]:
    preset_data = THEME_PRESETS.get(preset, THEME_PRESETS["obsidian_green"])
    palette = dict(preset_data.get(mode, preset_data["dark"]))
    if custom_accent and custom_accent.startswith("#") and len(custom_accent) in (4, 7):
        palette["accent"] = custom_accent
    return palette


def build_stylesheet(preset: str, mode: str, custom_accent: str = "", font_scale: int = 100) -> str:
    p = get_palette(preset, mode, custom_accent)
    scale = max(80, min(140, int(font_scale))) / 100.0
    base_pt = round(10 * scale, 1)
    small_pt = round(9 * scale, 1)
    title_pt = round(13 * scale, 1)
    header_pt = round(11 * scale, 1)
    btn_text = "#0B0D0E" if mode == "dark" and p["accent"].upper() in ("#81B64C", "#32CD32", "#00FF66", "#38BDF8") else "#FFFFFF"

    return f"""
    QMainWindow, QWidget {{
        background-color: {p['bg']};
        color: {p['text']};
        font-family: "Segoe UI", "Inter", "Roboto", sans-serif;
        font-size: {base_pt}pt;
    }}

    QFrame#Card, QGroupBox {{
        background-color: {p['surface']};
        border: 1px solid {p['border']};
        border-radius: 10px;
    }}

    QGroupBox {{
        margin-top: 16px;
        padding: 16px 14px 14px 14px;
        font-weight: 600;
    }}

    QGroupBox::title {{
        subcontrol-origin: margin;
        subcontrol-position: top left;
        left: 14px;
        padding: 0 8px;
        color: {p['text_muted']};
        font-size: {small_pt}pt;
        font-weight: 700;
    }}

    QFrame#TopBar {{
        background-color: {p['surface']};
        border-bottom: 1px solid {p['border']};
    }}

    QLabel {{
        background-color: transparent;
        color: {p['text']};
    }}

    QLabel#MutedLabel {{
        color: {p['text_muted']};
        font-size: {small_pt}pt;
    }}

    QLabel#TitleLabel {{
        font-size: {title_pt}pt;
        font-weight: 700;
    }}

    QLabel#SectionHeader {{
        font-size: {header_pt}pt;
        font-weight: 700;
        color: {p['text']};
    }}

    QTabWidget::pane {{
        border: none;
        background-color: {p['bg']};
    }}

    QTabBar::tab {{
        background-color: {p['surface']};
        color: {p['text_muted']};
        padding: 10px 20px;
        margin-right: 6px;
        border-top-left-radius: 8px;
        border-top-right-radius: 8px;
        border: 1px solid {p['border']};
        border-bottom: none;
        font-weight: 600;
    }}

    QTabBar::tab:selected {{
        background-color: {p['surface_alt']};
        color: {p['text']};
        border-bottom: 3px solid {p['accent']};
    }}

    QTabBar::tab:hover:!selected {{
        background-color: {p['surface_hover']};
        color: {p['text']};
    }}

    QListWidget#SettingsNav {{
        background-color: {p['surface']};
        border: 1px solid {p['border']};
        border-radius: 10px;
        padding: 8px;
        outline: none;
    }}

    QListWidget#SettingsNav::item {{
        padding: 11px 14px;
        margin: 3px 0px;
        border-radius: 8px;
        color: {p['text_muted']};
        font-weight: 600;
    }}

    QListWidget#SettingsNav::item:hover {{
        background-color: {p['surface_hover']};
        color: {p['text']};
    }}

    QListWidget#SettingsNav::item:selected {{
        background-color: {p['surface_alt']};
        color: {p['text']};
        border-left: 4px solid {p['accent']};
        font-weight: 700;
    }}

    QPushButton {{
        background-color: {p['surface_alt']};
        color: {p['text']};
        border: 1px solid {p['border']};
        border-radius: 7px;
        padding: 8px 14px;
        font-weight: 600;
    }}

    QPushButton:hover {{
        background-color: {p['surface_hover']};
        border-color: {p['accent']};
    }}

    QPushButton:pressed {{
        background-color: {p['surface']};
    }}

    QPushButton:disabled {{
        color: {p['text_muted']};
        background-color: {p['surface']};
        border-color: {p['border']};
    }}

    QPushButton#PrimaryButton {{
        background-color: {p['accent']};
        color: {btn_text};
        border: none;
        font-weight: 700;
    }}

    QPushButton#PrimaryButton:hover {{
        background-color: {p['accent_hover']};
    }}

    QPushButton#DangerButton {{
        background-color: {p['danger']};
        color: #FFFFFF;
        border: none;
        font-weight: 700;
    }}

    QPushButton#NavButton {{
        padding: 6px 11px;
        min-width: 36px;
        font-weight: 700;
    }}

    QPushButton#TogglePill {{
        padding: 5px 12px;
        border-radius: 14px;
        font-size: {small_pt}pt;
    }}

    QPushButton#TogglePill:checked {{
        background-color: {p['accent']};
        color: {btn_text};
        border-color: {p['accent']};
    }}

    QLineEdit, QComboBox, QTextEdit, QPlainTextEdit {{
        background-color: {p['surface_alt']};
        color: {p['text']};
        border: 1px solid {p['border']};
        border-radius: 6px;
        padding: 6px 10px;
        selection-background-color: {p['accent']};
        selection-color: {btn_text};
    }}

    QSpinBox, QDoubleSpinBox {{
        background-color: {p['surface_alt']};
        color: {p['text']};
        border: 1px solid {p['border']};
        border-radius: 6px;
        padding: 5px 28px 5px 10px;
        min-height: 22px;
        selection-background-color: {p['accent']};
        selection-color: {btn_text};
    }}

    QSpinBox::up-button, QDoubleSpinBox::up-button {{
        subcontrol-origin: border;
        subcontrol-position: top right;
        width: 22px;
        background-color: {p['surface']};
        border-left: 1px solid {p['border']};
        border-bottom: 1px solid {p['border']};
        border-top-right-radius: 5px;
    }}

    QSpinBox::down-button, QDoubleSpinBox::down-button {{
        subcontrol-origin: border;
        subcontrol-position: bottom right;
        width: 22px;
        background-color: {p['surface']};
        border-left: 1px solid {p['border']};
        border-bottom-right-radius: 5px;
    }}

    QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
    QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
        background-color: {p['surface_hover']};
    }}

    QSpinBox::up-button:pressed, QDoubleSpinBox::up-button:pressed,
    QSpinBox::down-button:pressed, QDoubleSpinBox::down-button:pressed {{
        background-color: {p['accent']};
    }}

    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
        width: 0px;
        height: 0px;
        border-left: 4px solid transparent;
        border-right: 4px solid transparent;
        border-bottom: 5px solid {p['text']};
    }}

    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
        width: 0px;
        height: 0px;
        border-left: 4px solid transparent;
        border-right: 4px solid transparent;
        border-top: 5px solid {p['text']};
    }}

    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QTextEdit:focus {{
        border: 1px solid {p['accent']};
    }}

    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}

    QComboBox QAbstractItemView {{
        background-color: {p['surface']};
        color: {p['text']};
        border: 1px solid {p['border']};
        selection-background-color: {p['accent']};
        selection-color: {btn_text};
        padding: 4px;
    }}

    QCheckBox, QRadioButton {{
        spacing: 9px;
        background-color: transparent;
        color: {p['text']};
        padding: 2px 0px;
    }}

    QCheckBox::indicator, QRadioButton::indicator {{
        width: 17px;
        height: 17px;
        border: 1px solid {p['border']};
        background-color: {p['surface_alt']};
    }}

    QCheckBox::indicator {{
        border-radius: 4px;
    }}

    QRadioButton::indicator {{
        border-radius: 9px;
    }}

    QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
        background-color: {p['accent']};
        border-color: {p['accent']};
    }}

    QSlider::groove:horizontal {{
        height: 6px;
        background: {p['surface_alt']};
        border: 1px solid {p['border']};
        border-radius: 3px;
    }}

    QSlider::sub-page:horizontal {{
        background: {p['accent']};
        border-radius: 3px;
    }}

    QSlider::handle:horizontal {{
        background: {p['text']};
        border: 2px solid {p['accent']};
        width: 14px;
        height: 14px;
        margin: -5px 0;
        border-radius: 8px;
    }}

    QTableWidget, QTreeWidget, QListWidget {{
        background-color: {p['surface']};
        alternate-background-color: {p['surface_alt']};
        color: {p['text']};
        border: 1px solid {p['border']};
        border-radius: 8px;
        gridline-color: {p['border']};
        selection-background-color: rgba(129, 182, 76, 0.28);
        selection-color: {p['text']};
    }}

    QTableWidget::item:selected {{
        background-color: rgba(129, 182, 76, 0.30);
        color: {p['text']};
        font-weight: 700;
    }}

    QHeaderView::section {{
        background-color: {p['surface_alt']};
        color: {p['text_muted']};
        padding: 7px 6px;
        border: none;
        border-bottom: 1px solid {p['border']};
        font-weight: 700;
    }}

    QScrollArea {{
        border: none;
        background-color: transparent;
    }}

    QScrollBar:vertical {{
        background: {p['bg']};
        width: 8px;
        margin: 2px 0px 2px 0px;
        border-radius: 4px;
    }}

    QScrollBar::handle:vertical {{
        background: {p['text_muted']};
        min-height: 32px;
        border-radius: 4px;
    }}

    QScrollBar::handle:vertical:hover {{
        background: {p['accent']};
    }}

    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
        width: 0px;
        border: none;
        background: none;
    }}

    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: none;
    }}

    QScrollBar:horizontal {{
        background: {p['bg']};
        height: 8px;
        margin: 0px 2px 0px 2px;
        border-radius: 4px;
    }}

    QScrollBar::handle:horizontal {{
        background: {p['text_muted']};
        min-width: 32px;
        border-radius: 4px;
    }}

    QScrollBar::handle:horizontal:hover {{
        background: {p['accent']};
    }}

    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        height: 0px;
        width: 0px;
        border: none;
        background: none;
    }}

    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
        background: none;
    }}

    QProgressBar {{
        background-color: {p['surface_alt']};
        border: 1px solid {p['border']};
        border-radius: 6px;
        text-align: center;
        color: {p['text']};
        font-weight: 600;
    }}

    QProgressBar::chunk {{
        background-color: {p['accent']};
        border-radius: 5px;
    }}

    QSplitter::handle {{
        background-color: {p['border']};
        width: 4px;
        height: 4px;
        border-radius: 2px;
    }}

    QToolTip {{
        background-color: {p['surface_alt']};
        color: {p['text']};
        border: 1px solid {p['accent']};
        padding: 6px;
        border-radius: 5px;
    }}
    """
