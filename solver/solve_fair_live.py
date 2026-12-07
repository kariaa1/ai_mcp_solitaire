"""Play the live Spider Solitaire window through its MCP API -- fairly.

The solver drives the running pygame game over Streamable-HTTP MCP
(http://127.0.0.1:PORT/mcp), so the game plays out locally on screen
with all its animations.  Fair play:

* only visible information is used -- ``FairBoard.from_snapshot`` drops
  the ranks the server sends for face-down cards;
* undo is never called (``spider_mcp.SpiderMCP`` does not even wrap it).

Usage:
    python3 solver/solve_fair_live.py [--port 8765] [--new-game]
                                      [--delay 0.35] [--board]
                                      [--max-steps 2000] [--threshold N]
"""

import argparse
import time

from fair_solver import (DEAL_THRESHOLD, FairBoard, SpiderSolver, Deal,
                         board_to_text)
from spider_mcp import SpiderMCP, MCPError


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8765,
                    help="MCP port of the running game (default 8765)")
    ap.add_argument("--new-game", action="store_true",
                    help="deal a fresh game before playing")
    ap.add_argument("--delay", type=float, default=0.35,
                    help="seconds between actions, so moves stay watchable")
    ap.add_argument("--board", action="store_true",
                    help="print the fair-view board after every step")
    ap.add_argument("--max-steps", type=int, default=2000,
                    help="safety cap on actions per game")
    ap.add_argument("--threshold", type=int, default=None,
                    help="override the deal-vs-move score threshold")
    args = ap.parse_args()

    client = SpiderMCP(url=f"http://127.0.0.1:{args.port}/mcp")
    try:
        client.connect()
    except Exception as exc:
        print(f"cannot reach the game's MCP server on port {args.port}: {exc}")
        return 1

    solver = SpiderSolver(threshold=(DEAL_THRESHOLD if args.threshold
                                     is None else args.threshold))

    if args.new_game:
        client.new_game()
        print("fresh game dealt -- playing the live window")
    else:
        print("playing the board currently in the window")

    snap = client.get_game()
    board = FairBoard.from_snapshot(snap)
    solver.note(board)
    if args.board:
        print(board_to_text(board))

    step = 0
    try:
        while not snap.get("won"):
            action = solver.choose(board)
            if action is None:
                print("stuck -- no new fair move leads anywhere; "
                      "stopping (undo is not fair play)")
                break

            if isinstance(action, Deal):
                print(f"{step + 1:>4}. deal from stock "
                      f"({board.deals_left} deal(s) left)")
                try:
                    client.deal_stock()
                except MCPError as exc:
                    print(f"     !! deal refused: {exc}")
                    break
            else:
                print(f"{step + 1:>4}. {action}")
                try:
                    client.move_cards(action.src, action.dst, action.count)
                except MCPError as exc:
                    print(f"     !! move refused: {exc} -- re-planning")
                    solver.ban(board, action)
                    snap = client.get_game()
                    board = FairBoard.from_snapshot(snap)
                    continue

            step += 1
            snap = client.get_game()          # fresh truth, incl. revealed cards
            board = FairBoard.from_snapshot(snap)
            solver.note(board)
            if args.board:
                print(board_to_text(board))
            print(f"       [sets {snap['completed']}/8  stock {snap['stock']}  "
                  f"score {snap['score']}  moves {snap['moves']}  "
                  f"time {snap['seconds']}s]")

            if snap.get("won"):
                print(f"WON!  score {snap['score']}  moves {snap['moves']}  "
                      f"time {snap['seconds']}s")
                break
            if step >= args.max_steps:
                print(f"move cap ({args.max_steps}) reached -- stopping")
                break
            if args.delay > 0:
                time.sleep(args.delay)
    except KeyboardInterrupt:
        print("\ninterrupted -- leaving the board as it is")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())