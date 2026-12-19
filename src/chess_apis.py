import json
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any, Dict, List

from PyQt6.QtCore import QThread, pyqtSignal


USER_AGENT = "PawnBitStudio/2.0 (Open-Source Chess Analysis Client)"


def _http_get_json(url: str, accept: str = "application/json", timeout: int = 12) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": accept,
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    if accept == "application/x-ndjson":
        items = []
        for line in raw.splitlines():
            line = line.strip()
            if line:
                try:
                    items.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return items
    return json.loads(raw)


def fetch_chesscom_games(username: str, limit: int = 25) -> List[Dict[str, Any]]:
    user = urllib.parse.quote(username.strip().lower())
    archives_url = f"https://api.chess.com/pub/player/{user}/games/archives"
    archives_data = _http_get_json(archives_url)
    archives = archives_data.get("archives", [])
    if not archives:
        return []

    collected: List[Dict[str, Any]] = []
    for month_url in reversed(archives[-3:]):
        month_data = _http_get_json(month_url)
        for g in reversed(month_data.get("games", [])):
            pgn = g.get("pgn", "")
            if not pgn:
                continue
            end_ts = g.get("end_time", 0)
            dt_str = datetime.fromtimestamp(end_ts).strftime("%Y-%m-%d %H:%M") if end_ts else ""
            w = g.get("white", {})
            b = g.get("black", {})
            collected.append(
                {
                    "platform": "Chess.com",
                    "date": dt_str,
                    "white": f"{w.get('username', 'White')} ({w.get('rating', '?')})",
                    "black": f"{b.get('username', 'Black')} ({b.get('rating', '?')})",
                    "result": f"{w.get('result', '')} / {b.get('result', '')}",
                    "time_control": g.get("time_class", "").title(),
                    "pgn": pgn,
                }
            )
            if len(collected) >= limit:
                return collected
    return collected


def fetch_lichess_games(username: str, limit: int = 25) -> List[Dict[str, Any]]:
    user = urllib.parse.quote(username.strip())
    url = f"https://lichess.org/api/games/user/{user}?max={limit}&pgnInJson=true&opening=true"
    items = _http_get_json(url, accept="application/x-ndjson")
    collected: List[Dict[str, Any]] = []
    for g in items:
        pgn = g.get("pgn", "")
        if not pgn:
            continue
        ts_ms = g.get("createdAt", 0)
        dt_str = datetime.fromtimestamp(ts_ms / 1000.0).strftime("%Y-%m-%d %H:%M") if ts_ms else ""
        players = g.get("players", {})
        w = players.get("white", {})
        b = players.get("black", {})
        w_name = w.get("user", {}).get("name", "White")
        b_name = b.get("user", {}).get("name", "Black")
        winner = g.get("winner", "draw")
        res = "1-0" if winner == "white" else ("0-1" if winner == "black" else "1/2-1/2")
        collected.append(
            {
                "platform": "Lichess",
                "date": dt_str,
                "white": f"{w_name} ({w.get('rating', '?')})",
                "black": f"{b_name} ({b.get('rating', '?')})",
                "result": res,
                "time_control": g.get("speed", "").title(),
                "pgn": pgn,
            }
        )
    return collected


class OnlineGamesWorker(QThread):
    loaded = pyqtSignal(list)
    error = pyqtSignal(str)

    def __init__(self, platform: str, username: str, limit: int = 25, parent=None):
        super().__init__(parent)
        self.platform = platform
        self.username = username
        self.limit = limit

    def run(self) -> None:
        try:
            if self.platform == "chesscom":
                games = fetch_chesscom_games(self.username, self.limit)
            else:
                games = fetch_lichess_games(self.username, self.limit)
            self.loaded.emit(games)
        except Exception as exc:
            self.error.emit(str(exc))
