import io
import math
from typing import Dict, List, Optional, Tuple

import chess
import chess.pgn
from PyQt6.QtCore import QThread, pyqtSignal
from stockfish import Stockfish


CLASSIFICATION_META: Dict[str, Dict[str, str]] = {
    "Brilliant": {"symbol": "!!", "color": "#1BADA6", "desc": "A great tactical sacrifice or hidden resource"},
    "Great": {"symbol": "!", "color": "#5C8BB0", "desc": "Found the only strong move in a critical position"},
    "Best": {"symbol": "★", "color": "#81B64C", "desc": "Matches the top engine move"},
    "Excellent": {"symbol": "✓", "color": "#96BC4B", "desc": "Very close to the engine's best choice"},
    "Good": {"symbol": "○", "color": "#95AF8A", "desc": "Solid move maintaining your position"},
    "Book": {"symbol": "📖", "color": "#A88865", "desc": "Standard opening move"},
    "Inaccuracy": {"symbol": "?!", "color": "#F7C631", "desc": "Slightly weakens the position"},
    "Mistake": {"symbol": "?", "color": "#FFA459", "desc": "Significant loss of advantage"},
    "Miss": {"symbol": "✕", "color": "#FF7769", "desc": "Missed a strong tactical opportunity"},
    "Blunder": {"symbol": "??", "color": "#FA412D", "desc": "Severe mistake losing decisive material or advantage"},
}


def cp_to_win_prob(cp: int) -> float:
    capped = max(-2000, min(2000, cp))
    return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(-0.00368208 * capped)) - 1.0)


def eval_dict_to_cp(ev: Optional[Dict]) -> int:
    if not ev:
        return 0
    if ev.get("type") == "mate":
        val = ev.get("value", 0)
        return 2000 if val > 0 else -2000
    return int(ev.get("value", 0))


def format_eval(ev: Optional[Dict]) -> str:
    if not ev:
        return "0.00"
    if ev.get("type") == "mate":
        val = ev.get("value", 0)
        return f"M{val}" if val > 0 else f"-M{abs(val)}"
    cp = ev.get("value", 0)
    return f"{cp / 100.0:+.2f}"


def move_accuracy_from_wp_drop(wp_drop: float) -> float:
    if wp_drop <= 0:
        return 100.0
    acc = 103.1668 * math.exp(-0.04354 * wp_drop) - 3.1669
    return max(0.0, min(100.0, acc))


def estimate_game_rating(accuracy: float, avg_cpl: float) -> int:
    """Estimate Chess.com-style performance Elo from game accuracy and average centipawn loss."""
    acc_score = 450.0 + (accuracy / 100.0) ** 2.15 * 2250.0
    cpl_penalty = min(650.0, avg_cpl * 2.2)
    est = int(round((acc_score * 0.72 + max(400.0, 2600.0 - cpl_penalty) * 0.28) / 50.0) * 50)
    return max(400, min(2950, est))


def _detect_game_phase(board: chess.Board, ply: int) -> str:
    if ply <= 16:
        return "opening"
    non_king_material = 0
    vals = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
    for p in board.piece_map().values():
        non_king_material += vals.get(p.piece_type, 0)
    if non_king_material <= 24:
        return "endgame"
    return "middlegame"


_COMMON_OPENINGS: List[Tuple[Tuple[str, ...], str, str]] = [
    (("e2e4", "c7c5", "g1f3", "d7d6", "d2d4", "c5d4", "f3d4", "g8f6", "b1c3", "a7a6"), "B90", "Sicilian Defense: Najdorf Variation"),
    (("e2e4", "c7c5", "g1f3", "b8c6"), "B30", "Sicilian Defense"),
    (("e2e4", "c7c5"), "B20", "Sicilian Defense"),
    (("e2e4", "e7e5", "g1f3", "b8c6", "f1b5"), "C60", "Ruy Lopez"),
    (("e2e4", "e7e5", "g1f3", "b8c6", "f1c4"), "C50", "Italian Game"),
    (("e2e4", "e7e5", "g1f3", "b8c6", "d2d4"), "C44", "Scotch Game"),
    (("e2e4", "e7e5", "f2f4"), "C30", "King's Gambit"),
    (("e2e4", "e7e6"), "C00", "French Defense"),
    (("e2e4", "c7c6"), "B10", "Caro-Kann Defense"),
    (("e2e4", "d7d5"), "B01", "Scandinavian Defense"),
    (("d2d4", "d7d5", "c2c4", "e7e6"), "D30", "Queen's Gambit Declined"),
    (("d2d4", "d7d5", "c2c4", "c7c6"), "D10", "Slav Defense"),
    (("d2d4", "d7d5", "c2c4"), "D06", "Queen's Gambit"),
    (("d2d4", "d7d5", "c1f4"), "D00", "London System"),
    (("d2d4", "g8f6", "c2c4", "g7g6"), "E60", "King's Indian Defense"),
    (("d2d4", "g8f6", "c2c4", "e7e6", "b1c3", "f8b4"), "E20", "Nimzo-Indian Defense"),
    (("c2c4",), "A10", "English Opening"),
    (("g1f3",), "A04", "Reti Opening"),
]


def detect_opening_fallback(moves: List[chess.Move], headers: Dict[str, str]) -> Tuple[str, str]:
    eco = headers.get("ECO", "").strip()
    name = headers.get("Opening", "").strip()
    if name:
        return eco, name
    uci_seq = tuple(m.uci() for m in moves[:12])
    for prefix, p_eco, p_name in _COMMON_OPENINGS:
        if uci_seq[: len(prefix)] == prefix:
            return eco or p_eco, p_name
    return eco, "Standard Opening"


def parse_pgn_game(pgn_text: str) -> Tuple[chess.pgn.Game, List[chess.Move]]:
    cleaned = pgn_text.strip()
    game = chess.pgn.read_game(io.StringIO(cleaned))
    if game is None:
        raise ValueError("Could not parse PGN input.")
    moves = list(game.mainline_moves())
    if not moves:
        raise ValueError("No valid chess moves found in PGN.")
    return game, moves


def _query_multipv_sequences(engine: Stockfish, board: chess.Board, depth: int, num_lines: int = 3, pv_len: int = 8) -> List[Dict]:
    """Single-pass UCI MultiPV query returning top lines with full SAN & UCI continuations."""
    lines_by_idx: Dict[int, Dict] = {}
    try:
        engine._put(f"setoption name MultiPV value {num_lines}")
        engine._put(f"position fen {board.fen()}")
        engine._put(f"go depth {depth}")

        while True:
            raw = engine._read_line()
            if raw.startswith("bestmove"):
                break
            if " multipv " in raw and " pv " in raw:
                tokens = raw.split()
                try:
                    mpv_idx = int(tokens[tokens.index("multipv") + 1])
                except (ValueError, IndexError):
                    continue

                cp_val: Optional[int] = None
                mate_val: Optional[int] = None
                if "score" in tokens:
                    s_idx = tokens.index("score")
                    if s_idx + 2 < len(tokens):
                        s_type = tokens[s_idx + 1]
                        try:
                            s_num = int(tokens[s_idx + 2])
                            if s_type == "cp":
                                cp_val = s_num
                            elif s_type == "mate":
                                mate_val = s_num
                        except ValueError:
                            pass

                pv_idx = tokens.index("pv")
                pv_uci = tokens[pv_idx + 1 : pv_idx + 1 + pv_len]
                if not pv_uci:
                    continue

                lines_by_idx[mpv_idx] = {
                    "Move": pv_uci[0],
                    "Centipawn": cp_val,
                    "Mate": mate_val,
                    "pv_uci": pv_uci,
                }
        engine._put("setoption name MultiPV value 1")
    except Exception:
        try:
            engine._put("setoption name MultiPV value 1")
        except Exception:
            pass
        fallback = engine.get_top_moves(num_lines) or []
        for idx, entry in enumerate(fallback, start=1):
            entry["pv_uci"] = [entry["Move"]]
            lines_by_idx[idx] = entry

    formatted: List[Dict] = []
    for rank_idx, mpv_key in enumerate(sorted(lines_by_idx.keys())[:num_lines]):
        entry = lines_by_idx[mpv_key]
        pv_uci = entry.get("pv_uci", [])
        temp = board.copy()
        pv_san: List[str] = []
        valid_uci: List[str] = []
        seq_tokens: List[str] = []

        for k, uci in enumerate(pv_uci):
            try:
                mv = chess.Move.from_uci(uci)
                if mv not in temp.legal_moves:
                    break
                san = temp.san(mv)
                mnum = temp.fullmove_number
                if temp.turn == chess.WHITE:
                    seq_tokens.append(f"{mnum}. {san}")
                else:
                    seq_tokens.append(f"{mnum}... {san}" if k == 0 else san)
                pv_san.append(san)
                valid_uci.append(uci)
                temp.push(mv)
            except Exception:
                break

        if not valid_uci:
            continue

        # Normalize eval to White's perspective
        mate_raw = entry.get("Mate")
        cp_raw = entry.get("Centipawn")
        if mate_raw is not None:
            mate_w = -mate_raw if board.turn == chess.BLACK else mate_raw
            eval_dict = {"type": "mate", "value": mate_w}
            eval_str = f"M{mate_w}" if mate_w > 0 else f"-M{abs(mate_w)}"
            cp_w = 2000 if mate_w > 0 else -2000
        elif cp_raw is not None:
            cp_w = -cp_raw if board.turn == chess.BLACK else cp_raw
            eval_dict = {"type": "cp", "value": cp_w}
            eval_str = f"{cp_w / 100.0:+.2f}"
        else:
            cp_w = 0
            eval_dict = {"type": "cp", "value": 0}
            eval_str = "0.00"

        formatted.append(
            {
                "rank": rank_idx,
                "move": pv_san[0],
                "uci": valid_uci[0],
                "eval_dict": eval_dict,
                "eval_str": eval_str,
                "cp": cp_w,
                "pv_san": pv_san,
                "pv_uci": valid_uci,
                "sequence": " ".join(seq_tokens),
                "fen": board.fen(),
            }
        )
    return formatted


class PGNAnalysisWorker(QThread):
    """
    Runs a full Stockfish game review in a background thread, computing
    per-move evaluations, top 3 continuation sequences per position,
    best-move alternatives, classifications, and accuracy.
    """

    progress = pyqtSignal(int, int)
    finished_analysis = pyqtSignal(dict)
    error = pyqtSignal(str)

    def __init__(
        self,
        pgn_text: str,
        stockfish_path: str,
        depth: int = 14,
        threads: int = 2,
        memory: int = 256,
        parent=None,
    ):
        super().__init__(parent)
        self.pgn_text = pgn_text
        self.stockfish_path = stockfish_path
        self.depth = max(6, min(24, int(depth)))
        self.threads = max(1, int(threads))
        self.memory = max(32, int(memory))
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        if not self.stockfish_path:
            self.error.emit("Stockfish path is not configured. Set it in the Settings tab first.")
            return

        try:
            game, moves = parse_pgn_game(self.pgn_text)
        except Exception as exc:
            self.error.emit(f"Invalid PGN: {exc}")
            return

        try:
            engine = Stockfish(
                path=self.stockfish_path,
                depth=self.depth,
                parameters={"Threads": self.threads, "Hash": self.memory},
            )
        except Exception as exc:
            self.error.emit(f"Could not start Stockfish: {exc}")
            return

        board = game.board()
        base_fen = board.fen()
        total = len(moves)
        self.progress.emit(0, total)

        # Evaluate starting position with MultiPV=3
        top_before = _query_multipv_sequences(engine, board, self.depth, num_lines=3, pv_len=8)
        prev_eval = top_before[0]["eval_dict"] if top_before else {"type": "cp", "value": 0}
        prev_cp = eval_dict_to_cp(prev_eval)

        move_records: List[Dict] = []
        graph_points: List[Dict] = [
            {"ply": 0, "cp": prev_cp, "eval_str": format_eval(prev_eval), "label": "Start", "classification": ""}
        ]

        white_accs: List[float] = []
        black_accs: List[float] = []
        white_cpls: List[int] = []
        black_cpls: List[int] = []
        phase_accs: Dict[str, Dict[str, List[float]]] = {
            "white": {"opening": [], "middlegame": [], "endgame": []},
            "black": {"opening": [], "middlegame": [], "endgame": []},
        }
        white_counts: Dict[str, int] = {k: 0 for k in CLASSIFICATION_META}
        black_counts: Dict[str, int] = {k: 0 for k in CLASSIFICATION_META}
        key_moment_plies: List[int] = []

        for idx, mv in enumerate(moves):
            if self._cancel:
                return

            ply = idx + 1
            fen_before = board.fen()
            mover_is_white = board.turn == chess.WHITE
            move_num = board.fullmove_number
            played_san = board.san(mv)
            played_uci = mv.uci()

            best_line = top_before[0] if top_before else None
            best_uci = best_line["uci"] if best_line else played_uci
            best_san = best_line["move"] if best_line else played_san
            best_eval_str = best_line["eval_str"] if best_line else format_eval(prev_eval)

            second_cp_diff = 0
            if len(top_before) >= 2:
                second_cp_diff = abs(top_before[0]["cp"] - top_before[1]["cp"])

            # Push played move and compute next position's MultiPV (reused for next ply!)
            board.push(mv)
            if board.is_game_over():
                if board.is_checkmate():
                    after_eval = {"type": "mate", "value": 0}
                    after_cp = 2000 if mover_is_white else -2000
                else:
                    after_eval = {"type": "cp", "value": 0}
                    after_cp = 0
                next_top_lines: List[Dict] = []
            else:
                next_top_lines = _query_multipv_sequences(engine, board, self.depth, num_lines=3, pv_len=8)
                after_eval = next_top_lines[0]["eval_dict"] if next_top_lines else {"type": "cp", "value": 0}
                after_cp = eval_dict_to_cp(after_eval)

            wp_before_w = cp_to_win_prob(prev_cp)
            wp_after_w = cp_to_win_prob(after_cp)
            wp_before = wp_before_w if mover_is_white else (100.0 - wp_before_w)
            wp_after = wp_after_w if mover_is_white else (100.0 - wp_after_w)
            wp_drop = max(0.0, wp_before - wp_after)
            cp_loss = max(0, (prev_cp - after_cp) if mover_is_white else (after_cp - prev_cp))

            if ply <= 6 and wp_drop <= 2.0 and cp_loss <= 35:
                classification = "Book"
            elif played_uci == best_uci:
                classification = "Great" if (second_cp_diff >= 180 and ply > 6) else "Best"
            elif wp_drop <= 2.0:
                classification = "Excellent"
            elif wp_drop <= 5.0:
                classification = "Good"
            elif wp_drop <= 10.0:
                classification = "Inaccuracy"
            elif wp_drop <= 20.0:
                classification = "Miss" if (wp_before >= 75.0 and wp_after >= 50.0) else "Mistake"
            else:
                classification = "Blunder"

            acc = move_accuracy_from_wp_drop(wp_drop)
            phase = _detect_game_phase(board, ply)
            side_key = "white" if mover_is_white else "black"
            phase_accs[side_key][phase].append(acc)
            if classification in ("Brilliant", "Great", "Mistake", "Miss", "Blunder"):
                key_moment_plies.append(ply)

            if mover_is_white:
                white_accs.append(acc)
                white_cpls.append(cp_loss)
                white_counts[classification] += 1
            else:
                black_accs.append(acc)
                black_cpls.append(cp_loss)
                black_counts[classification] += 1

            eval_after_str = format_eval(after_eval)
            move_label = f"{move_num}. {played_san}" if mover_is_white else f"{move_num}... {played_san}"

            move_records.append(
                {
                    "ply": ply,
                    "move_number": move_num,
                    "is_white": mover_is_white,
                    "fen_before": fen_before,
                    "fen_after": board.fen(),
                    "played_san": played_san,
                    "played_uci": played_uci,
                    "best_san": best_san,
                    "best_uci": best_uci,
                    "best_eval_str": best_eval_str,
                    "eval_before": prev_eval,
                    "eval_after": after_eval,
                    "eval_str": eval_after_str,
                    "eval_after_str": eval_after_str,
                    "cp_after": after_cp,
                    "cp_loss": cp_loss,
                    "wp_drop": round(wp_drop, 1),
                    "accuracy": round(acc, 1),
                    "phase": phase,
                    "classification": classification,
                    "top_lines": top_before,
                }
            )

            graph_points.append(
                {
                    "ply": ply,
                    "cp": after_cp,
                    "eval_str": eval_after_str,
                    "label": move_label,
                    "classification": classification,
                }
            )

            top_before = next_top_lines
            prev_eval = after_eval
            prev_cp = after_cp
            self.progress.emit(ply, total)

        w_acc = round(sum(white_accs) / len(white_accs), 1) if white_accs else 0.0
        b_acc = round(sum(black_accs) / len(black_accs), 1) if black_accs else 0.0
        w_cpl = (sum(white_cpls) / len(white_cpls)) if white_cpls else 0.0
        b_cpl = (sum(black_cpls) / len(black_cpls)) if black_cpls else 0.0
        headers_dict = dict(game.headers)
        eco, opening_name = detect_opening_fallback(moves, headers_dict)

        phase_summary = {
            side: {
                ph: (round(sum(vals) / len(vals), 1) if vals else None)
                for ph, vals in phases.items()
            }
            for side, phases in phase_accs.items()
        }

        result = {
            "headers": headers_dict,
            "eco": eco,
            "opening_name": opening_name,
            "base_fen": base_fen,
            "moves": moves,
            "records": move_records,
            "graph_points": graph_points,
            "key_moment_plies": key_moment_plies,
            "white_accuracy": w_acc,
            "black_accuracy": b_acc,
            "white_est_elo": estimate_game_rating(w_acc, w_cpl),
            "black_est_elo": estimate_game_rating(b_acc, b_cpl),
            "phase_accuracy": phase_summary,
            "white_counts": white_counts,
            "black_counts": black_counts,
        }
        self.finished_analysis.emit(result)


class MaxAnalysisWorker(QThread):
    """
    Chess.com-style 'Blue Line' Max Position Analysis: runs continuous deep UCI search
    (up to depth 30) on the currently viewed FEN, emitting live updates as depth climbs,
    and terminating cleanly when cancelled or when the user steps to another move.
    """

    depth_update = pyqtSignal(dict)
    error = pyqtSignal(str)

    def __init__(self, fen: str, engine_path: str, max_depth: int = 30, threads: int = 2, memory: int = 256, parent=None):
        super().__init__(parent)
        self.fen = fen
        self.engine_path = engine_path
        self.max_depth = max(18, min(32, int(max_depth)))
        self.threads = max(1, int(threads))
        self.memory = max(64, int(memory))
        self._cancel = False
        self._engine: Optional[Stockfish] = None

    def cancel(self) -> None:
        self._cancel = True
        try:
            if self._engine is not None:
                self._engine._put("stop")
        except Exception:
            pass

    def run(self) -> None:
        if not self.engine_path:
            self.error.emit("No UCI engine configured.")
            return
        try:
            engine = Stockfish(
                path=self.engine_path,
                depth=self.max_depth,
                parameters={"Threads": self.threads, "Hash": self.memory},
            )
            self._engine = engine
            board = chess.Board(self.fen)
            engine._put("setoption name MultiPV value 1")
            engine._put(f"position fen {self.fen}")
            engine._put(f"go depth {self.max_depth}")

            last_emitted_depth = 0
            while not self._cancel:
                raw = engine._read_line()
                if not raw or raw.startswith("bestmove"):
                    break
                if " depth " in raw and " pv " in raw and " score " in raw:
                    tokens = raw.split()
                    try:
                        d_val = int(tokens[tokens.index("depth") + 1])
                    except (ValueError, IndexError):
                        continue
                    if d_val <= last_emitted_depth or d_val < 12:
                        continue
                    last_emitted_depth = d_val

                    s_idx = tokens.index("score")
                    s_type = tokens[s_idx + 1] if s_idx + 1 < len(tokens) else "cp"
                    try:
                        s_num = int(tokens[s_idx + 2])
                    except (ValueError, IndexError):
                        s_num = 0

                    pv_idx = tokens.index("pv")
                    pv_uci = tokens[pv_idx + 1 : pv_idx + 11]
                    temp = board.copy()
                    seq_tokens: List[str] = []
                    valid_uci: List[str] = []
                    pv_san: List[str] = []
                    for k, uci in enumerate(pv_uci):
                        try:
                            mv = chess.Move.from_uci(uci)
                            if mv not in temp.legal_moves:
                                break
                            san = temp.san(mv)
                            mnum = temp.fullmove_number
                            if temp.turn == chess.WHITE:
                                seq_tokens.append(f"{mnum}. {san}")
                            else:
                                seq_tokens.append(f"{mnum}... {san}" if k == 0 else san)
                            pv_san.append(san)
                            valid_uci.append(uci)
                            temp.push(mv)
                        except Exception:
                            break
                    if not valid_uci:
                        continue

                    if s_type == "mate":
                        mate_w = -s_num if board.turn == chess.BLACK else s_num
                        eval_dict = {"type": "mate", "value": mate_w}
                        eval_str = f"M{mate_w}" if mate_w > 0 else f"-M{abs(mate_w)}"
                    else:
                        cp_w = -s_num if board.turn == chess.BLACK else s_num
                        eval_dict = {"type": "cp", "value": cp_w}
                        eval_str = f"{cp_w / 100.0:+.2f}"

                    self.depth_update.emit(
                        {
                            "depth": d_val,
                            "move": pv_san[0],
                            "uci": valid_uci[0],
                            "eval_dict": eval_dict,
                            "eval_str": eval_str,
                            "pv_uci": valid_uci,
                            "pv_san": pv_san,
                            "sequence": " ".join(seq_tokens),
                            "fen": self.fen,
                        }
                    )
        except Exception as exc:
            if not self._cancel:
                self.error.emit(str(exc))


class ThreatAnalysisWorker(QThread):
    """Null-move threat detector: finds what the opponent threatens if it were their turn."""

    threat_found = pyqtSignal(dict)

    def __init__(self, fen: str, engine_path: str, depth: int = 12, parent=None):
        super().__init__(parent)
        self.fen = fen
        self.engine_path = engine_path
        self.depth = max(8, min(18, int(depth)))

    def run(self) -> None:
        if not self.engine_path:
            return
        try:
            board = chess.Board(self.fen)
            if board.is_check() or board.is_game_over():
                return
            board.push(chess.Move.null())
            engine = Stockfish(path=self.engine_path, depth=self.depth, parameters={"Threads": 1, "Hash": 64})
            lines = _query_multipv_sequences(engine, board, self.depth, num_lines=1, pv_len=5)
            if lines:
                self.threat_found.emit(lines[0])
        except Exception:
            pass
