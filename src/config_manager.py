import copy
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Tuple


PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = PROJECT_ROOT / "config.json"
DEDICATED_PROFILE_DIR = PROJECT_ROOT / "chrome_profile"

DEFAULT_ARROW_COLORS: List[str] = [
    "#81B64C",  # 1: Best (Chess.com Green)
    "#3B82F6",  # 2: Blue
    "#F59E0B",  # 3: Amber
    "#EF4444",  # 4: Red
    "#A855F7",  # 5: Purple
    "#06B6D4",  # 6: Cyan
    "#EC4899",  # 7: Pink
    "#14B8A6",  # 8: Teal
    "#F97316",  # 9: Orange
    "#6366F1",  # 10: Indigo
]


def get_default_chrome_user_data_dir() -> str:
    """Return the default Windows/macOS/Linux Chrome User Data directory."""
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA", "")
        if local_app_data:
            return str(Path(local_app_data) / "Google" / "Chrome" / "User Data")
    elif os.sys.platform == "darwin":
        return str(Path.home() / "Library" / "Application Support" / "Google" / "Chrome")
    else:
        return str(Path.home() / ".config" / "google-chrome")
    return ""


DEFAULT_CONFIG: Dict[str, Any] = {
    "stockfish_path": "",
    "website": "chesscom",
    "theme_mode": "dark",
    "theme_preset": "obsidian_green",
    "accent_color": "#81B64C",
    "font_scale": 100,
    "always_on_top": True,
    "eval_only_mode": False,
    "manual_mode": True,
    "mouseless_mode": False,
    "non_stop_puzzles": False,
    "non_stop_matches": False,
    "bongcloud": False,
    "mouse_latency": 0.0,
    "slow_mover": 100,
    "skill_level": 20,
    "stockfish_depth": 15,
    "memory": 512,
    "cpu_threads": 2,
    "top_moves_count": 3,
    "pv_length": 6,
    "live_layout": {
        "show_board": True,
        "show_sequences": True,
        "show_match_moves": True,
    },
    "chrome": {
        "profile_mode": "dedicated",  # "dedicated", "system", "temporary"
        "user_data_dir": get_default_chrome_user_data_dir(),
        "profile_directory": "Default",
    },
    "eval_bar": {
        "white_color": "#F0EDE6",
        "black_color": "#2B2927",
        "width": 36,
        "show_numeric": True,
        "smooth_animation": True,
        "auto_flip": True,
    },
    "overlay": {
        "opacity": 175,
        "arrow_scale": 1.0,
        "show_rank_badges": True,
        "show_eval_labels": True,
        "arrow_colors": list(DEFAULT_ARROW_COLORS),
    },
    "board": {
        "theme": "9rdwe",       # Chess.com Green PNG
        "piece_theme": "classic",
        "show_coordinates": True,
        "enable_animations": True,
    },
    "hotkeys": {
        "start": "1",
        "stop": "2",
        "manual_move": "3",
    },
    "analysis": {
        "depth": 14,
    },
    "additional_engines": [],
}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


class ConfigManager:
    """Loads, validates, and persists PawnBit user settings to config.json."""

    def __init__(self, config_path: Path = CONFIG_FILE):
        self.config_path = Path(config_path)
        self.data: Dict[str, Any] = copy.deepcopy(DEFAULT_CONFIG)
        self.load()

    def load(self) -> Dict[str, Any]:
        if self.config_path.exists():
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    self.data = _deep_merge(DEFAULT_CONFIG, loaded)
            except Exception as exc:
                print(f"[ConfigManager] Failed to load {self.config_path}: {exc}")
                self.data = copy.deepcopy(DEFAULT_CONFIG)
        else:
            self.data = copy.deepcopy(DEFAULT_CONFIG)

        colors = self.data.get("overlay", {}).get("arrow_colors", [])
        if not isinstance(colors, list) or len(colors) < 10:
            merged_colors = list(DEFAULT_ARROW_COLORS)
            if isinstance(colors, list):
                for idx, col in enumerate(colors[:10]):
                    if isinstance(col, str) and col.startswith("#"):
                        merged_colors[idx] = col
            self.data["overlay"]["arrow_colors"] = merged_colors

        return self.data

    def save(self) -> None:
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
        except Exception as exc:
            print(f"[ConfigManager] Failed to save {self.config_path}: {exc}")

    def reset_defaults(self) -> Dict[str, Any]:
        self.data = copy.deepcopy(DEFAULT_CONFIG)
        self.save()
        return self.data

    def get(self, key: str, default: Any = None) -> Any:
        parts = key.split(".")
        cur: Any = self.data
        for part in parts:
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                return default
        return cur

    def set(self, key: str, value: Any, autosave: bool = False) -> None:
        parts = key.split(".")
        cur = self.data
        for part in parts[:-1]:
            if part not in cur or not isinstance(cur[part], dict):
                cur[part] = {}
            cur = cur[part]
        cur[parts[-1]] = value
        if autosave:
            self.save()


SYNCED_PROFILE_ROOT = PROJECT_ROOT / "chrome_profile_synced"


def get_dedicated_profile_dir() -> str:
    DEDICATED_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    return str(DEDICATED_PROFILE_DIR)


def clean_chrome_profile_locks(profile_root: str | Path) -> bool:
    """
    Remove stale Chrome DevTools/Singleton lock files from a persistent
    user-data-dir so ChromeDriver can attach cleanly.
    Returns True if 'lockfile' is actively held by a running Chrome process.
    """
    root = Path(profile_root)
    if not root.exists():
        return False
    in_use = False
    for name in ("DevToolsActivePort", "SingletonLock", "SingletonCookie", "SingletonSocket", "lockfile"):
        fpath = root / name
        if not fpath.exists():
            continue
        try:
            fpath.unlink()
        except PermissionError:
            if name == "lockfile":
                in_use = True
        except OSError:
            pass
    return in_use


def prepare_synced_chrome_profile(
    user_data_dir: str, profile_directory: str, force_resync: bool = False
) -> Tuple[str, str]:
    """
    Create/reuse an automation-safe copy of a system Chrome profile under
    chrome_profile_synced/<ProfileName> so Selenium works on Chrome 136+
    (which blocks remote debugging on the default Chrome User Data folder)
    and while regular Chrome windows remain open.
    Returns (synced_user_data_dir, profile_directory).
    """
    import shutil

    src_root = Path(user_data_dir) if user_data_dir else Path(get_default_chrome_user_data_dir())
    prof = profile_directory.strip() or "Default"

    # Handle users selecting a specific profile subfolder directly (e.g. .../User Data/Profile 1)
    if (src_root / "Preferences").exists() and not (src_root / prof).exists():
        prof = src_root.name
        src_root = src_root.parent

    safe_key = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in prof)
    dst_root = SYNCED_PROFILE_ROOT / safe_key
    dst_prof = dst_root / prof

    if force_resync and dst_root.exists():
        shutil.rmtree(dst_root, ignore_errors=True)

    dst_root.mkdir(parents=True, exist_ok=True)

    # Only perform initial copy if target profile folder does not exist yet
    if not dst_prof.exists():
        dst_prof.mkdir(parents=True, exist_ok=True)
        src_local_state = src_root / "Local State"
        if src_local_state.exists():
            try:
                shutil.copy2(src_local_state, dst_root / "Local State")
            except OSError:
                pass

        src_prof = src_root / prof
        skip_dirs = {
            "Cache",
            "Code Cache",
            "GPUCache",
            "GrShaderCache",
            "GraphiteDawnCache",
            "DawnGraphiteCache",
            "DawnWebGPUCache",
            "ShaderCache",
            "Service Worker",
            "Crashpad",
            "OptimizationGuidePredictionModels",
        }
        skip_files = {
            "LOCK",
            "SingletonLock",
            "SingletonCookie",
            "SingletonSocket",
            "lockfile",
        }

        if src_prof.exists():
            for item in src_prof.iterdir():
                if item.name in skip_dirs or item.name in skip_files or item.name.endswith(".tmp"):
                    continue
                target = dst_prof / item.name
                try:
                    if item.is_dir():
                        shutil.copytree(
                            item,
                            target,
                            dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("LOCK", "*.tmp", "Cache", "Code Cache", "GPUCache"),
                        )
                    else:
                        shutil.copy2(item, target)
                except OSError:
                    # Locked files (e.g., active Cookies DB while Chrome is open) are skipped gracefully
                    pass

    return str(dst_root), prof


def discover_chrome_profiles(user_data_dir: str = "") -> List[Tuple[str, str]]:
    """
    Discover Chrome profiles from Chrome's 'Local State' file.
    Returns a list of (directory_name, display_label) tuples.
    """
    base_dir = Path(user_data_dir) if user_data_dir else Path(get_default_chrome_user_data_dir())
    # If user picked a specific profile subfolder (e.g. .../User Data/Profile 1), step up to User Data
    try:
        if (base_dir / "Preferences").exists() and not (base_dir / "Local State").exists():
            base_dir = base_dir.parent
    except OSError:
        pass
    profiles: List[Tuple[str, str]] = []
    try:
        if not base_dir.exists():
            return [("Default", "Default")]
    except OSError:
        return [("Default", "Default")]

    local_state = base_dir / "Local State"
    try:
        if local_state.exists():
            with open(local_state, "r", encoding="utf-8") as f:
                state_data = json.load(f)
            info_cache = state_data.get("profile", {}).get("info_cache", {})
            for dir_name, meta in info_cache.items():
                if not isinstance(meta, dict):
                    continue
                name = meta.get("name") or dir_name
                gaia = meta.get("user_name") or meta.get("gaia_name") or ""
                label = f"{name} ({dir_name})" if name != dir_name else dir_name
                if gaia and gaia not in label:
                    label = f"{label} — {gaia}"
                profiles.append((dir_name, label))
    except Exception as exc:
        print(f"[ConfigManager] Could not parse Chrome Local State: {exc}")

    if not profiles:
        try:
            for entry in sorted(base_dir.iterdir()):
                if entry.is_dir() and (entry.name == "Default" or entry.name.startswith("Profile ")):
                    profiles.append((entry.name, entry.name))
        except OSError:
            pass

    if not profiles:
        profiles.append(("Default", "Default"))

    profiles.sort(key=lambda item: (0 if item[0] == "Default" else 1, item[0]))
    return profiles
