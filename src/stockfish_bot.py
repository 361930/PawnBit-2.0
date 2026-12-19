import os
import re
import sys
import time
from typing import Dict, List, Optional

import chess
import keyboard
import multiprocess
import pyautogui
from stockfish import Stockfish

from grabbers.chesscom_grabber import ChesscomGrabber
from grabbers.lichess_grabber import LichessGrabber
from utilities import attach_to_session, char_to_num


class StockfishBot(multiprocess.Process):
    def __init__(
        self,
        chrome_url,
        chrome_session_id,
        website,
        pipe,
        overlay_queue,
        stockfish_path,
        enable_manual_mode,
        enable_mouseless_mode,
        enable_non_stop_puzzles,
        enable_non_stop_matches,
        mouse_latency,
        bongcloud,
        slow_mover,
        skill_level,
        stockfish_depth,
        memory,
        cpu_threads,
        eval_only_mode=False,
        top_moves_count=3,
        pv_length=6,
        manual_hotkey="3",
    ):
        multiprocess.Process.__init__(self)

        self.chrome_url = chrome_url
        self.chrome_session_id = chrome_session_id
        self.website = website
        self.pipe = pipe
        self.overlay_queue = overlay_queue
        self.stockfish_path = stockfish_path
        self.enable_manual_mode = enable_manual_mode
        self.enable_mouseless_mode = enable_mouseless_mode
        self.enable_non_stop_puzzles = enable_non_stop_puzzles
        self.enable_non_stop_matches = enable_non_stop_matches
        self.mouse_latency = mouse_latency
        self.bongcloud = bongcloud
        self.slow_mover = slow_mover
        self.skill_level = skill_level
        self.stockfish_depth = stockfish_depth
        self.memory = memory
        self.cpu_threads = cpu_threads
        self.eval_only_mode = eval_only_mode
        self.top_moves_count = max(1, min(10, int(top_moves_count)))
        self.pv_length = max(2, min(12, int(pv_length)))
        self.manual_hotkey = manual_hotkey or "3"

        self.grabber = None
        self.is_white = None
        self.driver = None

    def move_to_screen_pos(self, move):
        board_elem = self.grabber.get_board()
        canvas_x_offset = self.driver.execute_script(
            "return window.screenX + (window.outerWidth - window.innerWidth) / 2"
        )
        canvas_y_offset = self.driver.execute_script(
            "return window.screenY + window.outerHeight - window.innerHeight"
        )
        board_x = canvas_x_offset + board_elem.location["x"]
        board_y = canvas_y_offset + board_elem.location["y"]
        square_size = board_elem.size["width"] / 8

        if self.is_white:
            x = board_x + square_size * (char_to_num(move[0]) - 1) + square_size / 2
            y = board_y + square_size * (8 - int(move[1])) + square_size / 2
        else:
            x = board_x + square_size * (8 - char_to_num(move[0])) + square_size / 2
            y = board_y + square_size * (int(move[1]) - 1) + square_size / 2

        return x, y

    def get_move_pos(self, move):
        start_pos_x, start_pos_y = self.move_to_screen_pos(move[0:2])
        end_pos_x, end_pos_y = self.move_to_screen_pos(move[2:4])
        return (start_pos_x, start_pos_y), (end_pos_x, end_pos_y)

    def make_move(self, move):
        start_pos, end_pos = self.get_move_pos(move)
        pyautogui.moveTo(start_pos[0], start_pos[1])
        time.sleep(self.mouse_latency)
        pyautogui.dragTo(end_pos[0], end_pos[1])

        if len(move) == 5:
            time.sleep(0.1)
            end_pos_x = None
            end_pos_y = None
            if move[4] == "n":
                end_pos_x, end_pos_y = self.move_to_screen_pos(move[2] + str(int(move[3]) - 1))
            elif move[4] == "r":
                end_pos_x, end_pos_y = self.move_to_screen_pos(move[2] + str(int(move[3]) - 2))
            elif move[4] == "b":
                end_pos_x, end_pos_y = self.move_to_screen_pos(move[2] + str(int(move[3]) - 3))
            if end_pos_x is not None and end_pos_y is not None:
                pyautogui.moveTo(x=end_pos_x, y=end_pos_y)
                pyautogui.click(button="left")

    def wait_for_gui_to_delete(self):
        while self.pipe.recv() != "DELETE":
            pass

    def go_to_next_puzzle(self):
        self.grabber.click_puzzle_next()
        self.pipe.send("RESTART")
        self.wait_for_gui_to_delete()

    def find_new_online_match(self):
        time.sleep(2)
        self.grabber.click_game_next()
        self.pipe.send("RESTART")
        self.wait_for_gui_to_delete()

    def send_evaluation(self, stockfish):
        try:
            evaluation = stockfish.get_evaluation()
            self.pipe.send({"type": "EVAL", "data": evaluation})
        except Exception as exc:
            print(f"Error sending evaluation: {exc}")

    def _get_multipv_lines(self, stockfish: Stockfish, board: chess.Board, num_lines: int) -> List[Dict]:
        """
        Query Stockfish once with MultiPV=num_lines and parse full PV lines
        directly from UCI output so 1..10 candidate sequences compute rapidly.
        Falls back to stockfish.get_top_moves if direct UCI read fails.
        """
        lines_by_idx: Dict[int, Dict] = {}
        try:
            stockfish._put(f"setoption name MultiPV value {num_lines}")
            stockfish._put(f"position fen {board.fen()}")
            stockfish._put(f"go depth {self.stockfish_depth}")

            while True:
                raw_line = stockfish._read_line()
                if raw_line.startswith("bestmove"):
                    break
                if " multipv " in raw_line and " pv " in raw_line:
                    tokens = raw_line.split()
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
                    pv_uci = tokens[pv_idx + 1 : pv_idx + 1 + self.pv_length]
                    if not pv_uci:
                        continue

                    lines_by_idx[mpv_idx] = {
                        "Move": pv_uci[0],
                        "Centipawn": cp_val,
                        "Mate": mate_val,
                        "pv_uci": pv_uci,
                    }

            stockfish._put("setoption name MultiPV value 1")
            if lines_by_idx:
                return [lines_by_idx[k] for k in sorted(lines_by_idx.keys())[:num_lines]]
        except Exception as exc:
            print(f"[StockfishBot] Fast MultiPV fallback: {exc}")
            try:
                stockfish._put("setoption name MultiPV value 1")
            except Exception:
                pass

        # Fallback to stockfish wrapper (returns White-POV scores)
        fallback = stockfish.get_top_moves(num_lines) or []
        for entry in fallback:
            entry["pv_uci"] = [entry["Move"]]
            entry["white_pov"] = True
        return fallback

    def _format_pv_sequence(self, board: chess.Board, pv_uci: List[str]) -> Dict:
        """Convert a list of UCI moves into clean horizontal SAN notation and move lists."""
        temp = board.copy()
        pv_san: List[str] = []
        valid_uci: List[str] = []
        tokens: List[str] = []

        for idx, uci_str in enumerate(pv_uci):
            try:
                mv = chess.Move.from_uci(uci_str)
                if mv not in temp.legal_moves:
                    break
                san = temp.san(mv)
                move_num = temp.fullmove_number
                if temp.turn == chess.WHITE:
                    tokens.append(f"{move_num}. {san}")
                else:
                    if idx == 0:
                        tokens.append(f"{move_num}... {san}")
                    else:
                        tokens.append(san)
                pv_san.append(san)
                valid_uci.append(uci_str)
                temp.push(mv)
            except Exception:
                break

        return {
            "pv_san": pv_san,
            "pv_uci": valid_uci,
            "sequence": " ".join(tokens),
        }

    def _check_live_commands(self):
        """Process non-blocking runtime config updates from the GUI pipe."""
        while self.pipe.poll():
            msg = self.pipe.recv()
            if isinstance(msg, dict) and msg.get("type") == "UPDATE_SETTINGS":
                cfg = msg.get("data", {})
                if "eval_only_mode" in cfg:
                    self.eval_only_mode = bool(cfg["eval_only_mode"])
                    if self.eval_only_mode:
                        self.overlay_queue.put([])
                        self.pipe.send({"type": "TOP_MOVES", "data": []})
                if "top_moves_count" in cfg:
                    self.top_moves_count = max(1, min(10, int(cfg["top_moves_count"])))
                if "pv_length" in cfg:
                    self.pv_length = max(2, min(12, int(cfg["pv_length"])))
                if "manual_hotkey" in cfg:
                    self.manual_hotkey = str(cfg["manual_hotkey"] or "3")

    def run(self):
        if self.website == "chesscom":
            self.grabber = ChesscomGrabber(self.chrome_url, self.chrome_session_id)
        else:
            self.grabber = LichessGrabber(self.chrome_url, self.chrome_session_id)

        self.driver = attach_to_session(self.chrome_url, self.chrome_session_id)

        parameters = {
            "Threads": self.cpu_threads,
            "Hash": self.memory,
            "Ponder": "true",
            "Slow Mover": self.slow_mover,
            "Skill Level": self.skill_level,
        }
        try:
            stockfish = Stockfish(
                path=self.stockfish_path,
                depth=self.stockfish_depth,
                parameters=parameters,
            )
        except PermissionError:
            self.pipe.send("ERR_PERM")
            return
        except OSError:
            self.pipe.send("ERR_EXE")
            return

        try:
            self.grabber.update_board_elem()
            if self.grabber.get_board() is None:
                self.pipe.send("ERR_BOARD")
                return

            square_size = self.grabber.get_board().size["width"] / 8

            self.is_white = self.grabber.is_white()
            if self.is_white is None:
                self.pipe.send("ERR_COLOR")
                return

            self.pipe.send({"type": "PLAYER_COLOR", "data": self.is_white})

            move_list = self.grabber.get_move_list()
            if move_list is None:
                self.pipe.send("ERR_MOVES")
                return

            score_pattern = r"([0-9]+)\-([0-9]+)"
            if len(move_list) > 0 and re.match(score_pattern, move_list[-1]):
                self.pipe.send("ERR_GAMEOVER")
                return

            board = chess.Board()
            for mv_san in move_list:
                board.push_san(mv_san)
            move_list_uci = [mv.uci() for mv in board.move_stack]

            stockfish.set_position(move_list_uci)
            self.pipe.send("START")

            if len(move_list) > 0:
                self.pipe.send("M_MOVE" + ",".join(move_list))

            self.send_evaluation(stockfish)

            # Main game loop
            while True:
                self._check_live_commands()

                # --- EVAL-ONLY MODE: passively track moves & stream live eval ---
                if self.eval_only_mode:
                    self.overlay_queue.put([])
                    previous_move_list = move_list.copy()
                    while True:
                        self._check_live_commands()
                        if not self.eval_only_mode:
                            break
                        if self.grabber.is_game_over():
                            return
                        current_moves = self.grabber.get_move_list()
                        if current_moves is None:
                            return
                        if len(current_moves) > len(previous_move_list):
                            new_moves = current_moves[len(previous_move_list) :]
                            move_list = current_moves
                            for nm in new_moves:
                                board.push_san(nm)
                                stockfish.make_moves_from_current_position([str(board.peek())])
                                self.pipe.send({"type": "MOVE", "data": {"move": nm}})
                            self.send_evaluation(stockfish)
                            if board.is_checkmate():
                                return
                            break
                        time.sleep(0.08)
                    continue

                # --- PLAYER TURN ---
                if (self.is_white and board.turn == chess.WHITE) or (
                    not self.is_white and board.turn == chess.BLACK
                ):
                    move = None
                    top_moves: List[Dict] = []
                    move_count = len(board.move_stack)

                    if self.bongcloud and move_count <= 3:
                        bong_map = {0: "e2e3", 1: "e7e6", 2: "e1e2", 3: "e8e7"}
                        move = bong_map[move_count]
                        if not board.is_legal(chess.Move.from_uci(move)):
                            move = stockfish.get_best_move()
                    else:
                        if self.enable_manual_mode:
                            top_moves = self._get_multipv_lines(stockfish, board, self.top_moves_count)
                            if top_moves:
                                move = top_moves[0]["Move"]
                            else:
                                move = stockfish.get_best_move()
                        else:
                            move = stockfish.get_best_move()

                    self_moved = False
                    if self.enable_manual_mode:
                        if top_moves:
                            overlay_moves = []
                            gui_moves_data = []
                            base_fen = board.fen()

                            for i, move_info in enumerate(top_moves):
                                move_uci = move_info["Move"]
                                start_pos, end_pos = self.get_move_pos(move_uci)

                                try:
                                    san_move = board.san(chess.Move.from_uci(move_uci))
                                except Exception:
                                    san_move = move_uci

                                # Keep score in the active player's perspective (+ = advantage for player)
                                mate_raw = move_info.get("Mate")
                                cp_raw = move_info.get("Centipawn")
                                from_white_pov = bool(move_info.get("white_pov", False))
                                flip_to_player = from_white_pov and (board.turn == chess.BLACK)
                                if mate_raw is not None:
                                    mate_val = -mate_raw if flip_to_player else mate_raw
                                    evaluation = f"M{mate_val}" if mate_val > 0 else f"-M{abs(mate_val)}"
                                    cp_norm = 10000 if mate_val > 0 else -10000
                                elif cp_raw is not None:
                                    cp_norm = -cp_raw if flip_to_player else cp_raw
                                    evaluation = "0.00" if cp_norm == 0 else f"{cp_norm / 100.0:+.2f}"
                                else:
                                    cp_norm = 0
                                    evaluation = "0.00"

                                overlay_moves.append(
                                    {
                                        "coords": (
                                            (int(start_pos[0]), int(start_pos[1])),
                                            (int(end_pos[0]), int(end_pos[1])),
                                        ),
                                        "rank": i,
                                        "eval": evaluation,
                                        "square_size": square_size,
                                    }
                                )

                                pv_info = self._format_pv_sequence(board, move_info.get("pv_uci", [move_uci]))
                                gui_moves_data.append(
                                    {
                                        "rank": i,
                                        "move": san_move,
                                        "uci": move_uci,
                                        "eval": evaluation,
                                        "cp": cp_norm,
                                        "mate": mate_raw,
                                        "pv_san": pv_info["pv_san"],
                                        "pv_uci": pv_info["pv_uci"],
                                        "sequence": pv_info["sequence"],
                                        "fen": base_fen,
                                    }
                                )

                            self.overlay_queue.put(overlay_moves)
                            self.pipe.send({"type": "TOP_MOVES", "data": gui_moves_data})
                        elif move:
                            start_pos, end_pos = self.get_move_pos(move)
                            self.overlay_queue.put(
                                [
                                    {
                                        "coords": (
                                            (int(start_pos[0]), int(start_pos[1])),
                                            (int(end_pos[0]), int(end_pos[1])),
                                        ),
                                        "rank": 0,
                                        "square_size": square_size,
                                    }
                                ]
                            )

                        if not move:
                            return

                        while True:
                            self._check_live_commands()
                            if self.eval_only_mode:
                                self.overlay_queue.put([])
                                break
                            try:
                                if keyboard.is_pressed(self.manual_hotkey):
                                    break
                            except Exception:
                                pass

                            current_move_list = self.grabber.get_move_list()
                            if current_move_list is None:
                                return
                            if len(move_list) != len(current_move_list):
                                self_moved = True
                                move_list = current_move_list
                                move_san = move_list[-1]
                                move = board.parse_san(move_san).uci()
                                break
                            time.sleep(0.02)

                        if self.eval_only_mode:
                            continue

                    move_san = board.san(chess.Move.from_uci(move))
                    board.push_uci(move)
                    stockfish.make_moves_from_current_position([move])

                    if not self_moved:
                        if self.enable_mouseless_mode and not self.grabber.is_game_puzzles():
                            self.grabber.make_mouseless_move(move, move_count + 1)
                        else:
                            self.make_move(move)

                    self.overlay_queue.put([])
                    self.pipe.send({"type": "MOVE", "data": {"move": move_san}})
                    self.send_evaluation(stockfish)

                    if board.is_checkmate():
                        if self.enable_non_stop_puzzles and self.grabber.is_game_puzzles():
                            self.go_to_next_puzzle()
                        elif self.enable_non_stop_matches and not self.enable_non_stop_puzzles:
                            self.find_new_online_match()
                        return

                    time.sleep(0.1)

                # --- OPPONENT TURN ---
                previous_move_list = move_list.copy()
                while True:
                    self._check_live_commands()
                    if self.grabber.is_game_over():
                        if self.enable_non_stop_puzzles and self.grabber.is_game_puzzles():
                            self.go_to_next_puzzle()
                        elif self.enable_non_stop_matches and not self.enable_non_stop_puzzles:
                            self.find_new_online_match()
                        return
                    move_list = self.grabber.get_move_list()
                    if move_list is None:
                        return
                    if len(move_list) > len(previous_move_list):
                        break
                    time.sleep(0.05)

                opp_move = move_list[-1]
                board.push_san(opp_move)
                stockfish.make_moves_from_current_position([str(board.peek())])
                self.pipe.send({"type": "MOVE", "data": {"move": opp_move}})
                self.send_evaluation(stockfish)

                if board.is_checkmate():
                    if self.enable_non_stop_puzzles and self.grabber.is_game_puzzles():
                        self.go_to_next_puzzle()
                    elif self.enable_non_stop_matches and not self.enable_non_stop_puzzles:
                        self.find_new_online_match()
                    return
        except Exception as exc:
            print(f"An error occurred in stockfish_bot: {exc}")
            exc_type, _, exc_tb = sys.exc_info()
            fname = os.path.split(exc_tb.tb_frame.f_code.co_filename)[1]
            print(exc_type, fname, exc_tb.tb_lineno)
