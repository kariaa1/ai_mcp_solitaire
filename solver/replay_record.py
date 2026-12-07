"""Replay and validate recorded games (see ../recorder.py).

Reads a record file (JSON Lines, written by ``spider_solitaire.py
--record``), groups the events back into whole games (episodes) and
replays each one on :class:`fair_solver.SimGame` -- the same rules
engine the solver uses.  A recorded game is only useful for imitation
learning / solver search if it is *legal*, so this checks:

* the opening deal has the right shape (54 cards, 6/6/6/6/5x6 column
  sizes, only the column tops face up),
* every ``move`` is a legal pick/drop at the moment it was played,
* every ``deal`` was legal (stock not empty, no empty column),
* episodes recorded as ``"won"`` really reach 8 completed sets,
* ``undo`` events are honoured: the undone action (move or deal) is
  dropped from the replayed line, so the replay stays a clean
  never-undone sequence.

Usage::

    python3 replay_record.py ../record.jsonl          # validate all
    python3 replay_record.py ../record.jsonl --ep 3   # one episode

Exit status is 0 when every episode replays cleanly, 1 otherwise.
"""

import argparse
import json
import sys

from fair_solver import SimGame


# ----------------------------------------------------------------- loading
def read_records(path):
    """Group a record file's lines into episodes.

    Returns a list of dicts ``{"start", "events", "end"}`` in file
    order.  ``events`` are the move/deal/undo lines between the two
    boundary lines; ``end`` is None when the episode was left open
    (crashed / still-running session).
    """
    episodes = []
    current = None
    with open(path, "r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except ValueError as exc:
                raise SystemExit(f"{path}:{lineno}: bad JSON ({exc})")
            typ = ev.get("type")
            if typ == "game_start":
                current = {"start": ev, "events": [], "end": None}
                episodes.append(current)
            elif typ == "game_end":
                if current is not None and current["end"] is None:
                    current["end"] = ev
                    current = None
            elif typ in ("move", "deal", "undo"):
                if current is not None:
                    current["events"].append(ev)
    return episodes


def strip_undos(events):
    """Drop undone actions, keeping a clean never-undone action line.

    An ``undo`` rewinds the most recent action (a move or a deal), so
    with a small stack: push every action, pop on ``undo``.  Returns
    ``(actions, undos)`` where ``actions`` are the replayable events.
    """
    stack = []
    undos = 0
    for ev in events:
        if ev["type"] == "undo":
            undos += 1
            if stack:
                stack.pop()
        else:
            stack.append(ev)
    return stack, undos


# ----------------------------------------------------------------- replay
def load_initial(start):
    """Build a SimGame preloaded with a recorded opening deal."""
    g = SimGame()                       # constructor state is discarded
    g.table = [[[int(r), bool(u)] for r, u in col]
               for col in start["table"]]
    g.stock = [int(r) for r in start["stock"]]
    g.completed = 0
    g.score = 500
    g.moves = 0
    return g


def check_deal_shape(start):
    """Opening deal must match the standard Spider layout."""
    table = start["table"]
    if len(table) != 10:
        return f"expected 10 columns, got {len(table)}"
    for c, col in enumerate(table):
        want = 6 if c < 4 else 5
        if len(col) != want:
            return f"column {c} has {len(col)} cards, expected {want}"
        for i, (_, up) in enumerate(col):
            if up != (i == len(col) - 1):
                return (f"column {c}: face-up flag wrong at index {i} "
                        f"(only the column top may be face up)")
    total = sum(len(col) for col in table) + len(start["stock"])
    if total != 104:
        return f"deal holds {total} cards, expected 104"
    return None


def replay_episode(ep):
    """Replay one episode; returns ``(ok, notes)``."""
    notes = []
    start = ep["start"]
    shape = check_deal_shape(start)
    if shape:
        return False, [f"bad opening deal: {shape}"]
    g = load_initial(start)
    actions, undos = strip_undos(ep["events"])
    if undos:
        notes.append(f"{undos} undo(s) stripped")
    for i, ev in enumerate(actions):
        if ev["type"] == "deal":
            if not g.deal():
                return False, notes + [f"action {i}: illegal deal "
                                       f"(empty column or stock empty)"]
        else:                                    # move
            src, idx, dst = ev["src"], ev["idx"], ev["dst"]
            if not (0 <= src < 10 and 0 <= dst < 10 and src != dst):
                return False, notes + [f"action {i}: columns out of range"]
            col = g.table[src]
            if not (0 <= idx < len(col)):
                return False, notes + [f"action {i}: idx {idx} out of range "
                                       f"(column has {len(col)})"]
            count = len(col) - idx
            if not g.move_run(src, count, dst):
                return False, notes + [f"action {i}: illegal move "
                                       f"src={src} idx={idx} dst={dst}"]
    end = ep["end"]
    if end is None:
        notes.append("episode left open (no game_end) -- unfinished game")
    elif end.get("result") == "won":
        if g.completed != 8:
            return False, notes + [f"recorded as won but replay reaches "
                                   f"only {g.completed}/8 sets"]
        notes.append("won 8/8")
    else:
        notes.append(f"failed after {g.completed}/8 sets, "
                     f"{g.moves} moves")
    return True, notes


# -------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("path", help="record file (JSON Lines)")
    ap.add_argument("--ep", type=int, default=None,
                    help="validate only this episode id")
    args = ap.parse_args()

    episodes = read_records(args.path)
    if args.ep is not None:
        episodes = [e for e in episodes if e["start"]["episode"] == args.ep]
        if not episodes:
            raise SystemExit(f"no episode {args.ep} in {args.path}")

    bad = 0
    for ep in episodes:
        ok, notes = replay_episode(ep)
        ep_id = ep["start"]["episode"]
        result = (ep["end"] or {}).get("result", "open")
        status = "OK " if ok else "BAD"
        if not ok:
            bad += 1
        print(f"episode {ep_id:>3} [{result:<6}] {status}  "
              f"{len(ep['events'])} events  {'; '.join(notes)}",
              flush=True)
    print(f"\n{len(episodes) - bad}/{len(episodes)} episodes replay cleanly")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()