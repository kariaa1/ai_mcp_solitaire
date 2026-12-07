"""Headless self-test: play N random deals with the fair solver.

Uses SimGame (a replica of the game rules) -- the solver still only
sees the fair view, so this measures genuine fair-play performance
without touching the live window.

    python3 solver/selftest.py --games 200 [--seed 1234] [--threshold 15]
"""

import argparse
import time
from collections import Counter

from fair_solver import DEAL_THRESHOLD, play_sim_game


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--games", type=int, default=200)
    ap.add_argument("--seed", type=int, default=1234,
                    help="base seed; game i uses seed+i")
    ap.add_argument("--max-steps", type=int, default=3000,
                    help="safety cap on actions per game (3000 = how the "
                         "tuning win rates were measured)")
    ap.add_argument("--threshold", type=int, default=DEAL_THRESHOLD)
    ap.add_argument("--verbose", action="store_true",
                    help="print one line per game")
    args = ap.parse_args()

    outcomes = Counter()
    sets_total = 0
    steps_total = 0
    t0 = time.time()
    for i in range(args.games):
        outcome, game, steps = play_sim_game(seed=args.seed + i,
                                             max_steps=args.max_steps,
                                             threshold=args.threshold)
        outcomes[outcome] += 1
        sets_total += game.completed
        steps_total += steps
        if args.verbose or outcome in ("error", "capped"):
            print(f"game {i + 1:>4}: {outcome:<6} sets {game.completed}/8 "
                  f"score {game.score:>4} steps {steps}")

    won = outcomes["won"]
    print(f"\n{args.games} games (threshold {args.threshold}, "
          f"max {args.max_steps} steps, {time.time() - t0:.1f}s):")
    for name in ("won", "stuck", "capped", "error"):
        if outcomes[name]:
            print(f"  {name:<6} {outcomes[name]:>4}")
    print(f"  win rate {100.0 * won / args.games:.1f}%   "
          f"avg sets {sets_total / args.games:.2f}/8   "
          f"avg steps {steps_total / args.games:.0f}")
    return 0 if outcomes["error"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())