"""Headless self-test: play N random deals with the fair solver.

Uses SimGame (a replica of the game rules) -- the solver still only
sees the fair view, so this measures genuine fair-play performance
without touching the live window.  Games whose move counter passes
--move-budget (default 200, the point where the live policy restarts
with a fresh deal) are counted as "budget" losses.

    python3 solver/selftest.py --games 200 [--seed 1234] [--threshold 15]
                                [--move-budget 200]
"""

import argparse
import statistics
import time
from collections import Counter

from fair_solver import DEAL_THRESHOLD, MOVE_BUDGET, play_sim_game


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--games", type=int, default=200)
    ap.add_argument("--seed", type=int, default=1234,
                    help="base seed; game i uses seed+i")
    ap.add_argument("--max-steps", type=int, default=3000,
                    help="safety cap on actions per game")
    ap.add_argument("--threshold", type=int, default=DEAL_THRESHOLD)
    ap.add_argument("--move-budget", type=int, default=MOVE_BUDGET,
                    help="moves beyond which a game is unoptimal (restart)")
    ap.add_argument("--search", action="store_true",
                    help="use the beam-search solver (greedy fallback)")
    ap.add_argument("--beam", type=int, default=250)
    ap.add_argument("--horizon", type=int, default=50)
    ap.add_argument("--verbose", action="store_true",
                    help="print one line per game")
    args = ap.parse_args()

    outcomes = Counter()
    sets_total = 0
    steps_total = 0
    won_moves = []             # game move counters of won games
    t0 = time.time()
    for i in range(args.games):
        outcome, game, steps = play_sim_game(seed=args.seed + i,
                                             max_steps=args.max_steps,
                                             threshold=args.threshold,
                                             move_budget=args.move_budget,
                                             search=args.search,
                                             beam=args.beam,
                                             horizon=args.horizon)
        outcomes[outcome] += 1
        sets_total += game.completed
        steps_total += steps
        if outcome == "won":
            won_moves.append(game.moves)
        if args.verbose or outcome in ("error", "capped"):
            print(f"game {i + 1:>4}: {outcome:<7} sets {game.completed}/8 "
                  f"score {game.score:>4} moves {game.moves} steps {steps}")

    won = outcomes["won"]
    solver_name = "search" if args.search else "greedy"
    print(f"\n{args.games} games ({solver_name}, "
          f"threshold {args.threshold}, "
          f"move budget {args.move_budget}, "
          f"max {args.max_steps} steps, {time.time() - t0:.1f}s):")
    for name in ("won", "budget", "stuck", "capped", "error"):
        if outcomes[name]:
            print(f"  {name:<7} {outcomes[name]:>4}")
    print(f"  win rate {100.0 * won / args.games:.1f}%   "
          f"avg sets {sets_total / args.games:.2f}/8   "
          f"avg steps {steps_total / args.games:.0f}")
    if won_moves:
        avg = statistics.mean(won_moves)
        print(f"  won games: moves avg {avg:.1f}  "
              f"median {statistics.median(won_moves):.0f}  "
              f"min {min(won_moves)}  max {max(won_moves)}   "
              f"(target: avg < 125)")
    return 0 if outcomes["error"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
