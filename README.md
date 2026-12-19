# PawnBit Studio

**PawnBit Studio** is an open-source, modern **PyQt6** desktop suite for **Chess.com** and **Lichess.org** built around **Stockfish** (and custom UCI engines) + **Selenium**. It combines a customizable live game monitor & screen overlay with a clean **PGN Game Review** studio and **Analytics Dashboard**.

> **Fair-Play & Policy Notice:** Using real-time engine move assistance during live rated or unrated games against human opponents violates both Chess.com and Lichess.org Terms of Service and **will result in an account ban**. Use live move features strictly for **private analysis, bot matches, offline study, or educational testing**, and use **Eval-Only Mode** or **PGN Game Review** for post-game study.

---

## Key Features

### 1. Live Match Monitor & Transparent Overlay
- **Live Eval-Only Mode:** One-click toggle in the Live Match tab that hides all arrows and move suggestions while streaming only the real-time evaluation bar.
- **Multi-PV Engine Lines (1–10 Moves):** Compute and display up to 10 top candidate moves simultaneously, with customizable arrow colors for every rank.
- **On-Screen Overlay Arrows:** Transparent, click-through overlay drawn directly over the browser chessboard with:
  - Color-coded rank badges (`1`–`10`)
  - Evaluation score pills displayed from **your active side's perspective** (`+` means advantage for you, whether playing White or Black; `M#` / `-M#` for forced mates)
  - Adjustable opacity, arrow scale, and toggleable badges/eval labels
- **Compact & Hideable Layout:** Toggle visibility of **Chessboard**, **Top Sequences**, **Match Moves**, and **Heatmap** panels independently—hiding panels automatically shrinks PawnBit Studio into a slim sidecar next to your browser.
- **Customizable Eval Bar:** Configure White/Black fill colors, bar width, numeric score readout, smooth animation, and auto-flip for Black.
- **Manual, Mouseless & Utility Modes:** Manual Mode (overlay arrows + customizable hotkey, default `3`), Lichess Mouseless Mode, Non-Stop Puzzles, Non-Stop Online Matches, Bongcloud Opening, and configurable mouse latency.

### 2. PGN Game Review & Deep Analysis
- **Chess.com-Style Evaluation Graph:** Two-tone White-vs-Black advantage graph with `0.0` midline, key-moment classification dots, floating move/eval readout, and click-or-drag scrubbing.
- **Move Classifications & Accuracy:** Categorizes every move as *Brilliant (`!!`)*, *Great (`!`)*, *Best (`★`)*, *Book*, *Good*, *Inaccuracy (`?!`)*, *Mistake (`?`)*, *Blunder (`??`)*, or *Miss* with on-board classification badges, overall accuracy %, phase-by-phase accuracy (**Opening / Middlegame / Endgame**), and estimated game rating.
- **Played vs. Engine Best Comparison:** Dedicated side-by-side review card showing the played move, centipawn loss, and engine's best move with color-coded board arrows.
- **Top Engine Lines Explorer:** Switch to the **Top Engine Lines** tab and click **Step Line** to walk through any candidate continuation move-by-move on the board.
- **Max Analysis ("Blue Line"):** Trigger on-demand deep search (up to depth 30) on any critical position; automatically stops when you step to another move.
- **Interactive Retry Mistake & Next Key Moment:** Jump directly to your next inaccuracy/mistake/blunder and click-to-move on the board to find the best move yourself (with an optional **Hint** button).
- **Show Opponent Threat & Board Control Heatmap:** Visualize your opponent's strongest threat (null-move search) or square control intensity directly on the board.
- **Online Game Importer & Annotated PGN Export:** Pull recent games by username from **Chess.com** or **Lichess.org** (free public APIs), right-click the board to draw highlights/arrows, attach notes to moves, and export an annotated PGN.

### 3. Analytics Dashboard
- **Local Game History (`pawnbit_data.db`):** Every reviewed game is saved locally in SQLite.
- **Performance Overview:** Track total games reviewed, average White/Black accuracy, accuracy trends over time, top openings played, lifetime move classifications, and double-click any recent game to reopen it in Game Review.

### 4. Themes, Multi-Engine Support & Persistent Settings
- **Modern PyQt6 UI:** Dark & Light mode toggle, 5 color presets, custom accent color picker, adjustable UI font scaling, and Always-on-Top toggle.
- **37 Chess.com Board Themes & 40 Piece Sets:** Full catalog integrated locally with live preview and smooth piece slide animations.
- **Multi-Engine UCI Support:** Configure your primary Stockfish binary plus additional UCI engines (e.g., Maia, Komodo, Leela Chess Zero) and switch engines directly in Analysis.
- **Instant-Save Chrome Profiles & `config.json`:** Chrome profile mode and profile selection save immediately when changed in Settings so **Open Browser** always launches your selected profile.

---

## How PawnBit Studio Works

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                           PawnBit Studio (PyQt6)                        │
│  ┌──────────────┐  ┌──────────────────┐  ┌───────────────────────────┐  │
│  │  Live Match  │  │ PGN Game Review  │  │ Analytics & Settings Tabs │  │
│  └──────┬───────┘  └────────┬─────────┘  └─────────────┬─────────────┘  │
│         │                   │                          │                │
│         ▼                   ▼                          ▼                │
│  ┌──────────────┐  ┌──────────────────┐  ┌───────────────────────────┐  │
│  │ StockfishBot │  │ PGNAnalyzer +    │  │ SQLite (pawnbit_data.db)  │  │
│  │ (Subprocess) │  │ Online Importer  │  │ + config.json             │  │
│  └──────┬───────┘  └──────────────────┘  └───────────────────────────┘  │
│         │                                                               │
│    ┌────┴──────────────────────┐                                        │
│    ▼                           ▼                                        │
│  Selenium Grabber          PyQt6 Transparent Overlay                    │
│  (Chess.com / Lichess)     (Arrows, Rank Badges & Player-POV Eval)      │
└─────────────────────────────────────────────────────────────────────────┘
```

1. **Browser Session:** Clicking **Open Browser** launches Google Chrome via Selenium WebDriver (`webdriver-manager` downloads the matching ChromeDriver automatically) and opens Chess.com or Lichess.org.
2. **Board & Move Tracking:** When you click **Start** (or press `1`), `StockfishBot` attaches to the active Chrome session, detects your board coordinates and side (White/Black), and reads live moves from the page DOM via `ChesscomGrabber` or `LichessGrabber`.
3. **Engine Evaluation:** `StockfishBot` runs Stockfish with your configured depth, threads, hash memory, skill level, and `MultiPV` count (1–10).
   - **Eval Bar** receives live White-perspective evaluations (auto-flipped when playing Black).
   - **Overlay Arrows & Top Sequences** receive player-perspective evaluations (`+` when you are ahead) and render through a separate click-through PyQt6 overlay window aligned to your browser board.
4. **Offline Review & Storage:** Reviewed games and analytics are stored locally in `pawnbit_data.db`, while all preferences persist in `config.json`.

---

## Prerequisites & Installation

### Requirements
- **OS:** Windows 10 / 11 (recommended for screen overlay and hotkeys)
- **Python:** 3.10 or newer
- **Google Chrome:** Latest stable version installed
- **Stockfish Engine:** Official Stockfish binary downloaded from the Stockfish website

### Setup Steps
1. **Clone or download the repository** and open a terminal in the project folder.
2. **Create and activate a virtual environment:**
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```
3. **Install dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```
4. **Launch PawnBit Studio:**
   - Double-click **`run.bat`**, or run:
     ```powershell
     .\venv\Scripts\python.exe src\gui.py
     ```

---

## Quick Start

1. Open **Settings -> Engine**:
   - Browse to your **Stockfish executable** (`.exe`), adjust Depth / Threads / RAM, and click **Save & Apply Settings**.
2. Open **Settings -> Browser & Chrome**:
   - Select **Dedicated PawnBit Profile** (recommended) or **Existing Chrome Profile** — your selection saves immediately.
3. Switch to **Live Match**:
   - Select **Chess.com** or **Lichess.org**, click **Open Browser**, and navigate to a game or analysis board.
   - Click **Start** (or press `1`) to begin live monitoring. Press `2` to stop, or `3` in Manual Mode to execute the top move.
4. Switch to **PGN Game Analysis**:
   - Paste a PGN, open a `.pgn` file, click **Import Online** to fetch games by username, or click **Last Live** to review your latest live match.

---

## Things to Take Care Of

### 1. Account Safety & Fair Play
- **Never use live engine move suggestions in rated or human online games.** Chess.com and Lichess employ sophisticated anti-cheat detection (timing patterns, centipawn loss correlation, mouse trajectories, and tab/focus heuristics).
- Use **Eval-Only Mode** or **PGN Game Review** for legitimate self-improvement, or restrict live testing to bot/computer matches and local study boards.

### 2. Chrome Profiles & Connection Reliability
- **Dedicated PawnBit Profile (Recommended):** Stores an isolated persistent profile in `chrome_profile/`. Sign into Chess.com/Lichess **once** and your login stays saved permanently across restarts without conflicting with your regular Chrome windows.
- **Existing Chrome Profile (Chrome 136+):** Modern Chrome blocks remote debugging on the default `User Data` folder, and Windows Chrome 127+ encrypts cookies per folder (App-Bound Encryption). PawnBit creates a persistent synced copy under `chrome_profile_synced/`—sign in once on first launch and your login remains saved in that synced profile going forward.
- **Close Previous PawnBit Chrome Windows:** Chrome only allows one process per profile folder at a time. PawnBit cleans stale lock files and closes its managed browser on exit, but if an orphaned Chrome window is still using `chrome_profile/`, close it before clicking **Open Browser**.
- **Temporary Profile:** Launches a fresh, clean browser session every time (nothing saved between runs).

### 3. Stockfish Performance Tuning
- **Depth vs. Speed:** Higher depth (18+) with high Multi-PV (8–10 lines) increases computation time per move significantly. For responsive live arrows, keep Depth around **12–16** and Multi-PV at **3–5**.
- **CPU Threads & Hash Memory:** Leave at least 2 CPU cores free for Chrome and the PyQt6 UI (e.g., set Threads to half your logical cores and Hash to `256`–`1024 MB`).

### 4. Browser Zoom & Overlay Alignment
- Keep your browser page zoom at **100%** and avoid moving/resizing the browser window mid-turn so overlay arrows stay aligned with board squares.
- If the overlay drifts after resizing Chrome, stop (`2`) and restart (`1`) to re-capture board geometry.

### 5. Local Data & Privacy
- `config.json`, `pawnbit_data.db`, `chrome_profile/`, and `chrome_profile_synced/` are listed in `.gitignore` so personal settings, game history, and browser sessions are never committed to Git.

---

## Project Structure

```text
PawnBit/
├── run.bat                          # Windows quick-launch script
├── requirements.txt                 # Python dependencies
├── config.json                      # Persisted user settings (gitignored)
├── pawnbit_data.db                  # Local SQLite DB for reviewed games (gitignored)
└── src/
    ├── gui.py                       # Main PyQt6 application window & Live Match tab
    ├── stockfish_bot.py             # Multiprocess Stockfish worker & Multi-PV runner
    ├── overlay.py                   # Transparent click-through PyQt6 arrow overlay
    ├── config_manager.py            # Persistent config & Chrome profile management
    ├── themes.py                    # Dark/Light themes, presets & QSS builder
    ├── board_renderer.py            # 37 Chess.com board themes & 40 piece sets
    ├── pgn_analyzer.py              # Full PGN review, Max Analysis & Threat workers
    ├── chess_apis.py                # Chess.com & Lichess online game importer
    ├── database.py                  # SQLite storage for reviewed games & analytics
    ├── utilities.py                 # Selenium session attachment & coordinate helpers
    ├── grabbers/                    # Chess.com & Lichess DOM grabbers
    ├── widgets/                     # Chessboard, Eval Bar, Eval Graph, Analysis, Analytics & Settings tabs
    └── assets/                      # Brand icons & Chess.com board/piece theme assets
```

---

## License

This project is open-source for educational and personal chess analysis purposes. Chess.com brand assets are used for visual identification in accordance with Chess.com brand resource guidelines.
