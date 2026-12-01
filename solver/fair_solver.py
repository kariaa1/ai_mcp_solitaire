"""Fair one-suit Spider Solitaire solver.

Only information a player can see is used:
  * ranks of face-up cards
  * number of face-down cards in each column
  * number of deals left
  * completed sets

Face-down ranks and the stock contents are never consulted.

Because a reveal or a deal produces unknown cards, the planner stops at
the first reveal/deal: it searches sequences of "safe" (non-revealing)
moves and picks the one whose terminal move (reveal or deal) leaves the
best visible board.  The caller then executes the plan, observes the new
cards, and asks for a new plan.
"""

import random
import sys
import time

DEAL = ("deal",)
UNKNOWN = 0


# ---------------------------------------------------------------- view
def visible_from_game(game):
    cols = []
    for col in game.table:
        hidden = 0
        i = 0
        while i < len(col) and not col[i].face_up:
            hidden += 1
            i += 1
        ups = tuple(c.rank for c in col[i:])
        cols.append((hidden, ups))
    return (tuple(cols), game.completed, len(game.stock) // 10)


def visible_from_snapshot(snap):
    cols = []
    for col in snap["columns"]:
        hidden = 0
        i = 0
        while i < len(col) and not col[i]["face_up"]:
            hidden += 1
            i += 1
        ups = []
        for c in col[i:]:
            assert c["face_up"]          # never read a hidden rank
            ups.append(c["rank"])
        cols.append((hidden, tuple(ups)))
    return (tuple(cols), snap["completed"], snap["deals_left"])


# ---------------------------------------------------------------- rules
def run_len(ups):
    n = 1
    while n < len(ups):
        a, b = ups[-n - 1], ups[-n]
        if a and b and a == b + 1:
            n += 1
        else:
            break
    return n


def legal_moves(state):
    """Full-run moves; partial splits only when they are actually needed.

    * normal play: whole pickable runs only (keeps the search small)
    * nothing left to reveal and deals remain: also allow splitting a run
      into an empty column (the only way to make a deal legal)
    * no full-run move at all: allow every partial split as a rescue
    """
    cols, completed, deals = state
    hidden = sum(h for h, ups in cols)
    full, splits = [], []
    for src, (hsrc, ups) in enumerate(cols):
        if not ups:
            continue
        r = run_len(ups)
        for n in range(1, r + 1):
            bottom = ups[-n]
            for dst, (hdst, dups) in enumerate(cols):
                if dst == src:
                    continue
                if not dups:
                    if n == len(ups) and hsrc == 0:
                        continue          # pure relabel of an empty column
                    (full if n == r else splits).append(
                        ("move", src, dst, n))
                elif dups[-1] and dups[-1] == bottom + 1:
                    (full if n == r else splits).append(
                        ("move", src, dst, n))
    if full:
        moves = full
        if hidden == 0 and deals > 0:
            moves = full + splits       # fill empty columns to enable deal
    else:
        moves = splits                  # rescue from a dead end
    if deals > 0 and all(ups for h, ups in cols):
        moves = moves + [DEAL]
    return moves


def apply(state, mv):
    """Return (new_state, terminal).  terminal = a reveal or a deal."""
    cols, completed, deals = state
    if mv == DEAL:
        new = tuple((h, ups + (UNKNOWN,)) for h, ups in cols)
        return (new, completed, deals - 1), True

    _, src, dst, n = mv
    cols = list(cols)
    hsrc, usrc = cols[src]
    hdst, udst = cols[dst]
    moving = usrc[-n:]
    rest = usrc[:-n]
    terminal = False
    if rest:
        cols[src] = (hsrc, rest)
    elif hsrc > 0:
        cols[src] = (hsrc - 1, (UNKNOWN,))
        terminal = True
    else:
        cols[src] = (0, ())

    nd = udst + moving
    if len(nd) >= 13 and nd[-13:] == tuple(range(13, 0, -1)):
        nd = nd[:-13]
        completed += 1
        if completed >= 8:
            terminal = True          # game over: end the plan here
        if not nd and hdst > 0:
            nd = (UNKNOWN,)
            hdst -= 1
            terminal = True
    cols[dst] = (hdst, nd)
    return (tuple(cols), completed, deals), terminal


# ---------------------------------------------------------------- eval
def evaluate(state):
    cols, completed, deals = state
    hidden = sum(h for h, ups in cols)
    empties = sum(1 for h, ups in cols if not ups)
    seq = 0
    runs = 0
    for h, ups in cols:
        n = len(ups)
        if not n:
            continue
        r = 1
        while r < n:
            a, b = ups[-r - 1], ups[-r]
            if a and b and a == b + 1:
                r += 1
            else:
                break
        runs += r
        for i in range(n - 1):
            if ups[i] and ups[i + 1] and ups[i] == ups[i + 1] + 1:
                seq += 1
    score = (completed * 100000
             - hidden * 1000
             + empties * 120
             + seq * 30
             + runs * 10)
    board_cards = hidden + sum(len(ups) for h, ups in cols)
    if deals > 0 and board_cards < 10:
        # fewer cards than columns: a deal can never be made legal again
        score -= (10 - board_cards) * 100000
    if deals > 0 and hidden == 0:
        # nothing left to reveal: fill the empty columns so a deal is legal
        score += (10 - empties) * 300
    return score


REVEAL_BONUS = 2500
DEAL_PENALTY = -3000


# ---------------------------------------------------------------- planner
class FairPlanner:
    def __init__(self, node_limit=60000, max_depth=80, beam=4, verbose=False):
        self.node_limit = node_limit
        self.max_depth = max_depth
        self.beam = beam
        self.verbose = verbose
        self.nodes = 0
        self.best = None
        self.best_score = -10 ** 18

    def plan(self, state):
        self.nodes = 0
        self.best = None
        self.best_score = -10 ** 18
        self.visited = {state}
        self._dfs(state, [])
        if self.best is None:
            # no terminal move found inside the budget: take the best
            # immediate legal move instead
            cand = []
            for mv in legal_moves(state):
                ns, terminal = apply(state, mv)
                sc = evaluate(ns)
                if terminal:
                    sc += DEAL_PENALTY if mv == DEAL else REVEAL_BONUS
                cand.append((sc, mv))
            if not cand:
                return None
            self.best = [max(cand)[1]]
        return self.best

    def _dfs(self, state, path):
        if self.nodes >= self.node_limit or len(path) >= self.max_depth:
            return
        self.nodes += 1
        scored = []
        for mv in legal_moves(state):
            ns, terminal = apply(state, mv)
            if terminal:
                sc = evaluate(ns)
                sc += DEAL_PENALTY if mv == DEAL else REVEAL_BONUS
                if sc > self.best_score:
                    self.best_score = sc
                    self.best = path + [mv]
            elif ns[1] > state[1]:
                # a completed set is progress worth ending the phase on
                sc = evaluate(ns)
                if sc > self.best_score:
                    self.best_score = sc
                    self.best = path + [mv]
                scored.append((sc, mv, ns))
            else:
                scored.append((evaluate(ns), mv, ns))
        scored.sort(key=lambda t: -t[0])
        for sc, mv, ns in scored[:self.beam]:
            if ns in self.visited:
                continue
            self.visited.add(ns)
            self._dfs(ns, path + [mv])


# ---------------------------------------------------------------- test
def play_fair(game, node_limit=60000, verbose=False):
    planner = FairPlanner(node_limit=node_limit, verbose=verbose)
    phases = 0
    while game.completed < 8:
        phases += 1
        if phases > 400:
            return False, phases
        vis = visible_from_game(game)
        plan = planner.plan(vis)
        if not plan:
            return False, phases
        if verbose:
            print(f"phase {phases}: {len(plan)} moves, "
                  f"hidden {sum(h for h, u in vis[0])}, "
                  f"completed {game.completed}, nodes {planner.nodes}")
        sim = vis
        for mv in plan:
            sim, terminal = apply(sim, mv)
            if mv == DEAL:
                game.deal_stock()
            else:
                _, src, dst, n = mv
                if n > len(game.table[src]):
                    break       # board changed unexpectedly: re-plan
                ok = game.move(src, len(game.table[src]) - n, dst)
                if not ok:
                    raise RuntimeError(f"illegal planned move {mv}")
            if game.completed >= 8:
                return True, phases
            # a set can include a face-down card under the visible stack,
            # which the fair model cannot predict: re-plan when it happens
            if not terminal and visible_from_game(game) != sim:
                break
        if game.completed >= 8:
            return True, phases
    return True, phases


def main():
    sys.path.insert(0, "/home/kari/projects/sp_test")
    import pygame
    pygame.init()
    import spider_solitaire as ss

    n = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    node_limit = int(sys.argv[2]) if len(sys.argv) > 2 else 60000
    wins = 0
    t0 = time.time()
    for i in range(n):
        g = ss.Game()
        g.new_game()
        t1 = time.time()
        ok, phases = play_fair(g, node_limit=node_limit)
        wins += ok
        print(f"game {i}: {'WIN ' if ok else 'FAIL'} "
              f"completed={g.completed} moves={g.moves} "
              f"phases={phases} {time.time() - t1:.1f}s")
    print(f"wins {wins}/{n} in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
