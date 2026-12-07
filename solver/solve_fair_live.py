"""Play the live Spider Solitaire window through its MCP API -- fairly.

The solver drives the running pygame game over Streamable-HTTP MCP
(http://127.0.0.1:PORT/mcp), so the game plays out locally on screen
with all its animations.  Fair play:

* only visible information is used -- ``FairBoard.from_snapshot`` drops
  the ranks the server sends for face-down cards;
* undo is never called (``spider_mcp.SpiderMCP`` does not even wrap it);
* the hint tools (show_hint / show_deal_hint / clear_hint) are purely
  cosmetic -- they only draw gold outlines on the board.

Each planned action is highlighted on the window for ``--hint-delay``
seconds before it is played, so you can watch the solver's thinking.

Campaign mode (``--campaign N``) plays N deals back to back: a game
whose move counter passes ``--move-budget`` (default 200) counts as
unoptimal and is restarted with a fresh deal; stuck games end the
current deal the same way.  Prints win rate and avg moves per win.

Usage:
    python3 solver/solve_fair_live.py [--port 8765] [--new-game]
                                      [--delay 0.35] [--hint-delay 0.6]
                                      [--board] [--max-steps 2000]
                                      [--threshold N] [--search]
                                      [--campaign N] [--move-budget 200]
"""

import argparse
import statistics
import time

from fair_solver import (DEAL_THRESHOLD, MOVE_BUDGET, FairBoard, Deal,
                         SpiderSolver, board_to_text)
from search_solver import SearchSolver
from spider_mcp import SpiderMCP, MCPError


def make_solver(args):
    threshold = DEAL_THRESHOLD if args.threshold is None else args.threshold
    if args.search:
        return SearchSolver(beam=args.beam, horizon=args.horizon,
                            greedy=SpiderSolver(threshold=threshold))
    return SpiderSolver(threshold=threshold)


def play_one_game(client, solver, args):
    """Play a single deal on the live window.

    Returns ``(outcome, snap)`` -- outcome ``won`` / ``stuck`` /
    ``budget`` / ``capped`` / ``error``.  Hints are shown on the board
    before every action.
    """
    snap = client.get_game()
    board = FairBoard.from_snapshot(snap)
    if getattr(solver, "greedy", None) is not None:
        solver.greedy.reset()
    if args.board:
        print(board_to_text(board))

    step = 0
    while not snap.get("won"):
        # the restart policy: past the move budget the deal is unoptimal
        if snap["moves"] > args.move_budget:
            return "budget", snap

        action = solver.choose(board)
        if action is None:
            return "stuck", snap

        if isinstance(action, Deal):
            label = f"deal from stock ({board.deals_left} deal(s) left)"
            try:
                client.show_deal_hint()
                if args.hint_delay > 0:
                    time.sleep(args.hint_delay)
                client.deal_stock()
            except MCPError as exc:
                print(f"     !! deal refused: {exc}")
                return "error", snap
        else:
            label = str(action)
            try:
                client.show_hint(action.src, action.dst, action.count)
                if args.hint_delay > 0:
                    time.sleep(args.hint_delay)
                client.move_cards(action.src, action.dst, action.count)
            except MCPError as exc:
                client.clear_hint()
                print(f"     !! move refused: {exc} -- re-planning")
                if hasattr(solver, "ban"):
                    solver.ban(board, action)
                snap = client.get_game()
                board = FairBoard.from_snapshot(snap)
                continue

        try:
            client.clear_hint()
        except MCPError:
            pass

        step += 1
        snap = client.get_game()          # fresh truth, incl. revealed cards
        board = FairBoard.from_snapshot(snap)
        if hasattr(solver, "note"):
            solver.note(board)
        if args.board:
            print(board_to_text(board))
        print(f"{step + 1:>4}. {label}")
        print(f"       [sets {snap['completed']}/8  stock {snap['stock']}  "
              f"score {snap['score']}  moves {snap['moves']}  "
              f"time {snap['seconds']}s]")

        if snap.get("won"):
            return "won", snap
        if step >= args.max_steps:
            return "capped", snap
        if args.delay > 0:
            time.sleep(args.delay)
    return "won", snap


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8765,
                    help="MCP port of the running game (default 8765)")
    ap.add_argument("--new-game", action="store_true",
                    help="deal a fresh game before playing")
    ap.add_argument("--delay", type=float, default=0.35,
                    help="seconds between actions, so moves stay watchable")
    ap.add_argument("--hint-delay", type=float, default=0.6,
                    help="seconds the hint outline stays up before the "
                         "action is played (0 = no pause)")
    ap.add_argument("--board", action="store_true",
                    help="print the fair-view board after every step")
    ap.add_argument("--max-steps", type=int, default=2000,
                    help="safety cap on actions per game")
    ap.add_argument("--threshold", type=int, default=None,
                    help="override the deal-vs-move score threshold")
    ap.add_argument("--search", action="store_true",
                    help="use the beam-search solver (fair_solver greedy "
                         "as fallback) instead of plain greedy")
    ap.add_argument("--beam", type=int, default=250,
                    help="beam width for --search")
    ap.add_argument("--horizon", type=int, default=50,
                    help="search horizon (plies) for --search")
    ap.add_argument("--campaign", type=int, default=0, metavar="N",
                    help="play N deals back to back and report stats")
    ap.add_argument("--move-budget", type=int, default=MOVE_BUDGET,
                    help="moves beyond which a deal is restarted (default "
                         f"{MOVE_BUDGET})")
    args = ap.parse_args()

    client = SpiderMCP(url=f"http://127.0.0.1:{args.port}/mcp")
    try:
        client.connect()
    except Exception as exc:
        print(f"cannot reach the game's MCP server on port {args.port}: {exc}")
        return 1

    solver = make_solver(args)

    if args.campaign <= 0:
        # ---- single-game mode ------------------------------------------------
        if args.new_game:
            client.new_game()
            print("fresh game dealt -- playing the live window")
        else:
            print("playing the board currently in the window")
        try:
            outcome, snap = play_one_game(client, solver, args)
        except KeyboardInterrupt:
            print("\ninterrupted -- leaving the board as it is")
            return 0
        print(f"game over: {outcome}  (moves {snap['moves']}, "
              f"sets {snap['completed']}/8)")
        return 0

    # ---- campaign mode -------------------------------------------------------
    results = []
    won_moves = []
    try:
        for g in range(1, args.campaign + 1):
            client.new_game()
            print(f"\n=== game {g}/{args.campaign}: fresh deal ===")
            outcome, snap = play_one_game(client, solver, args)
            results.append(outcome)
            if outcome == "won":
                won_moves.append(snap["moves"])
                print(f"=== WON in {snap['moves']} moves, "
                      f"{snap['seconds']}s ===")
            else:
                print(f"=== {outcome} after {snap['moves']} moves, "
                      f"{snap['completed']}/8 sets -- next deal ===")
            if args.delay > 0:
                time.sleep(args.delay)
    except KeyboardInterrupt:
        print("\ninterrupted -- reporting stats so far")

    if results:
        won = results.count("won")
        print(f"\n{len(results)} games: "
              + "  ".join(f"{k} {results.count(k)}"
                          for k in ("won", "budget", "stuck", "capped",
                                    "error") if results.count(k)))
        print(f"  win rate {100.0 * won / len(results):.1f}%")
        if won_moves:
            print(f"  won games: moves avg {statistics.mean(won_moves):.1f}"
                  f"  (target: avg < 125)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
