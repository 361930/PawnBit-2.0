from contextlib import closing
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_ROOT / "pawnbit_data.db"


class PawnBitDatabase:
    """Local SQLite storage for reviewed games, analytics trends, and blunder puzzles."""

    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = Path(db_path)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn, conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS games (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    white TEXT NOT NULL,
                    black TEXT NOT NULL,
                    result TEXT NOT NULL,
                    eco TEXT DEFAULT '',
                    opening_name TEXT DEFAULT '',
                    white_accuracy REAL DEFAULT 0.0,
                    black_accuracy REAL DEFAULT 0.0,
                    white_est_elo INTEGER DEFAULT 0,
                    black_est_elo INTEGER DEFAULT 0,
                    phase_json TEXT DEFAULT '{}',
                    counts_json TEXT DEFAULT '{}',
                    pgn_text TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS blunder_puzzles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    game_id INTEGER,
                    created_at TEXT NOT NULL,
                    fen TEXT NOT NULL,
                    side_to_move TEXT NOT NULL,
                    played_uci TEXT NOT NULL,
                    played_san TEXT NOT NULL,
                    best_uci TEXT NOT NULL,
                    best_san TEXT NOT NULL,
                    classification TEXT NOT NULL,
                    eval_swing INTEGER DEFAULT 0,
                    opening_name TEXT DEFAULT '',
                    solved_count INTEGER DEFAULT 0,
                    failed_count INTEGER DEFAULT 0,
                    UNIQUE(fen, best_uci)
                );
                """
            )

    def save_analyzed_game(self, analysis: Dict[str, Any], pgn_text: str) -> int:
        now = datetime.now().isoformat(timespec="seconds")
        headers = analysis.get("headers", {})
        white = headers.get("White", "White")
        black = headers.get("Black", "Black")
        result = headers.get("Result", "*")
        eco = analysis.get("eco", headers.get("ECO", ""))
        opening = analysis.get("opening_name", headers.get("Opening", "Unknown Opening"))
        w_acc = float(analysis.get("white_accuracy", 0.0))
        b_acc = float(analysis.get("black_accuracy", 0.0))
        w_elo = int(analysis.get("white_est_elo", 0))
        b_elo = int(analysis.get("black_est_elo", 0))
        phase_json = json.dumps(analysis.get("phase_accuracy", {}))
        counts_json = json.dumps(
            {
                "white": analysis.get("white_counts", {}),
                "black": analysis.get("black_counts", {}),
            }
        )

        with closing(self._connect()) as conn, conn:
            cur = conn.execute(
                """
                INSERT INTO games (
                    created_at, white, black, result, eco, opening_name,
                    white_accuracy, black_accuracy, white_est_elo, black_est_elo,
                    phase_json, counts_json, pgn_text
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now,
                    white,
                    black,
                    result,
                    eco,
                    opening,
                    w_acc,
                    b_acc,
                    w_elo,
                    b_elo,
                    phase_json,
                    counts_json,
                    pgn_text,
                ),
            )
            game_id = int(cur.lastrowid)

            # Auto-extract Blunder, Mistake, and Miss positions as personal puzzles
            for rec in analysis.get("records", []):
                cls = rec.get("classification", "")
                if cls in ("Blunder", "Mistake", "Miss"):
                    fen_before = rec.get("fen_before", "")
                    best_uci = rec.get("best_uci", "")
                    played_uci = rec.get("played_uci", "")
                    if fen_before and best_uci and best_uci != played_uci:
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO blunder_puzzles (
                                game_id, created_at, fen, side_to_move,
                                played_uci, played_san, best_uci, best_san,
                                classification, eval_swing, opening_name
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                game_id,
                                now,
                                fen_before,
                                "White" if rec.get("is_white") else "Black",
                                played_uci,
                                rec.get("played_san", ""),
                                best_uci,
                                rec.get("best_san", ""),
                                cls,
                                int(rec.get("cp_loss", 0)),
                                opening,
                            ),
                        )
        return game_id

    def get_blunder_puzzles(self, only_unsolved: bool = False, limit: int = 100) -> List[Dict[str, Any]]:
        query = "SELECT * FROM blunder_puzzles"
        if only_unsolved:
            query += " WHERE solved_count = 0"
        query += " ORDER BY eval_swing DESC, id DESC LIMIT ?"
        with closing(self._connect()) as conn, conn:
            rows = conn.execute(query, (limit,)).fetchall()
        return [dict(r) for r in rows]

    def record_puzzle_attempt(self, puzzle_id: int, solved: bool) -> None:
        col = "solved_count" if solved else "failed_count"
        with closing(self._connect()) as conn, conn:
            conn.execute(f"UPDATE blunder_puzzles SET {col} = {col} + 1 WHERE id = ?", (puzzle_id,))

    def get_analytics_summary(self) -> Dict[str, Any]:
        with closing(self._connect()) as conn, conn:
            games = [dict(r) for r in conn.execute("SELECT * FROM games ORDER BY id DESC LIMIT 100").fetchall()]
            puzzle_stats = conn.execute(
                "SELECT COUNT(*) AS total, SUM(CASE WHEN solved_count > 0 THEN 1 ELSE 0 END) AS solved FROM blunder_puzzles"
            ).fetchone()

        total_games = len(games)
        avg_w = sum(g["white_accuracy"] for g in games) / total_games if total_games else 0.0
        avg_b = sum(g["black_accuracy"] for g in games) / total_games if total_games else 0.0

        # Accuracy trend oldest -> newest (last 20 games)
        trend = []
        for g in reversed(games[:20]):
            trend.append(
                {
                    "id": g["id"],
                    "label": f"{g['white'][:10]} vs {g['black'][:10]}",
                    "white_acc": g["white_accuracy"],
                    "black_acc": g["black_accuracy"],
                }
            )

        # Opening stats
        opening_map: Dict[str, Dict[str, Any]] = {}
        totals_cls: Dict[str, int] = {
            "Brilliant": 0,
            "Great": 0,
            "Best": 0,
            "Inaccuracy": 0,
            "Mistake": 0,
            "Miss": 0,
            "Blunder": 0,
        }
        for g in games:
            op = g.get("opening_name") or "Unknown Opening"
            entry = opening_map.setdefault(op, {"opening": op, "games": 0, "acc_sum": 0.0})
            entry["games"] += 1
            entry["acc_sum"] += (g["white_accuracy"] + g["black_accuracy"]) / 2.0

            try:
                counts = json.loads(g.get("counts_json") or "{}")
                for side in ("white", "black"):
                    for k, v in counts.get(side, {}).items():
                        if k in totals_cls:
                            totals_cls[k] += int(v)
            except Exception:
                pass

        openings = sorted(
            [
                {
                    "opening": v["opening"],
                    "games": v["games"],
                    "avg_acc": round(v["acc_sum"] / max(1, v["games"]), 1),
                }
                for v in opening_map.values()
            ],
            key=lambda x: (-x["games"], -x["avg_acc"]),
        )[:12]

        return {
            "total_games": total_games,
            "avg_white_acc": round(avg_w, 1),
            "avg_black_acc": round(avg_b, 1),
            "puzzles_total": int(puzzle_stats["total"] or 0) if puzzle_stats else 0,
            "puzzles_solved": int(puzzle_stats["solved"] or 0) if puzzle_stats else 0,
            "trend": trend,
            "openings": openings,
            "classifications": totals_cls,
            "recent_games": games[:30],
        }
