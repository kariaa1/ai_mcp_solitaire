"""Beam-search fair-play solver -- minimises the GAME MOVE COUNTER.

The scoring engine in ``fair_solver.py`` is greedy: it wins about 56 %
of deals but takes ~400 moves per win, because 97 % of its moves are
exploratory shuffles.  This module searches for COMPLETE winning
lines instead of guessing: a beam search over fair-board states
returns the first K..A-completing sequence it can build, and that
line is executed step by step.

Hybrid policy (``choose``): the greedy :class:`fair_solver.SpiderSolver`
makes every PROGRESSING move (reveals, set completions) and every
deal; only when its next move would be a non-productive SHUFFLE does
the beam search get spent looking for a real winning line -- that is
exactly where shuffling wastes the move counter.  Deals are handled by
the greedy side (see below).

The decisive observation: the game's move counter (``Game.moves``,
what the <125-moves target and the 200-move restart budget measure)
only counts ``move()`` calls -- dealing from the stock is FREE.  The
search therefore treats every Move as costing 1 and looks for short
winning lines.

Deals are NOT searched: the stock's contents are hidden, so a
simulated deal can only add unknown-rank cards that can never be
built onto in simulation -- the tree collapses under its own
pessimism.  Instead, dealing happens at the MPC level: the greedy
fallback decides when to deal, the real board re-reveals the dealt
cards, and the search re-plans from the richer position.

Fair play is inherited from ``fair_solver``: the search only ever
sees a :class:`FairBoard` (no hidden ranks), and flipped-in-simulation
cards stay unknown (``None``), so every planned move is legal on the
real board -- the real board only has MORE information.  A plan is
compared against the real board with :meth:`SearchSolver._matches`,
which treats unknown simulated ranks as wildcards.

Usage::

    solver = SearchSolver(beam=250, horizon=50)
    action = solver.choose(board)     # Move / Deal / None
"""

from fair_solver import Deal, Move, apply_move, run_suffix

HUGE = 10 ** 9

# ----------------------------------------------------------------- tuning
BEAM_WIDTH = 250        # states kept per ply
HORIZON = 50            # plies searched per plan() call
# The evaluation must INCREASE with progress, or the rolling-horizon
# search picks 1-ply plans (measured: MOVE_COST=8 made eval fall with
# depth -> replan every step, 1995 moves for 1 set).  Move count is
# only a tiny tie-breaker; the real move minimisation comes from the
# search RETURNING WHOLE WINNING LINES (first win found = shortest
# line the beam reached).
SET_WEIGHT = 100000     # eval: per completed set (dominant)
FACEUP_WEIGHT = 10      # eval: per face-up card (digging is progress)
HIDDEN_WEIGHT = 4       # eval: per face-down card
RUN_SQ_WEIGHT = 2       # eval: per run-suffix length squared (builds)
KRUN_WEIGHT = 6         # eval: EXTRA per squared length for a tail run
                        # rooted at a King -- those are real set
                        # candidates, junk runs are not
EMPTY_COL_PENALTY = 20  # eval: per empty column while deals remain
                        # (softened from 40: empty columns are the space
                        # better sets get built in -- user policy prefers
                        # them; RUN_SQ_WEIGHT already rewards the wise
                        # fills that land there)
MOVE_TIEBREAK = 1       # eval: per counted move (tie-break only)


class SearchSolver:
    """Plans with beam search, falls back to a greedy :class:`SpiderSolver`
    (passed in, or built from ``fair_solver.SpiderSolver``) when the
    search finds no winning line within the horizon."""

    def __init__(self, beam=BEAM_WIDTH, horizon=HORIZON, greedy=None):
        self.beam = beam
        self.horizon = horizon
        self.greedy = greedy
        self._path = []         # planned (action, simulated board) pairs
        self._sim = None        # simulated board the plan expects next

    @staticmethod
    def _info_key(board):
        """Information state of a fair board, invariant to shuffling.

        The multiset of every KNOWN face-up rank, plus the completed-set
        count and deals left.  Moving cards around (a shuffle) leaves it
        unchanged; only revealing a card (a flip), completing a set, or
        dealing changes it.  Used to avoid re-running a beam search that
        just failed on the same information.
        """
        ranks = []
        for col in board.columns:
            for rank, up in col:
                if up and rank is not None:
                    ranks.append(rank)
        return (tuple(sorted(ranks)), board.completed, board.deals_left)

    # ------------------------------------------------------------- expand
    def _expand(self, board):
        """Yield ``(action, new_board, move_cost)`` for every legal MOVE.

        Deals are deliberately NOT expanded: the stock's contents are
        hidden, so a simulated deal can only add unknown-rank cards
        (``None``), and an unknown card can never be built onto in
        simulation -- the searched tree would collapse under its own
        pessimism (measured: dead after 8 plies).  The real game
        re-reveals dealt cards immediately, so dealing is handled at
        the MPC level instead: :meth:`choose` falls back to the greedy
        policy (which may deal), re-observes, and re-plans.

        Legality is pre-filtered with the cheap rank test so that
        ``apply_move`` (which copies the board) only runs for moves
        that can actually happen.
        """
        cols = board.columns
        for src in range(10):
            col = cols[src]
            if not col:
                continue
            for j in range(len(col) - run_suffix(col), len(col)):
                count = len(col) - j
                rank = col[j][0]
                # legal destinations: empty columns, or a card exactly
                # one rank higher on top; unknown-rank runs (just
                # flipped) can only go to empty columns
                if rank is None:
                    targets = [d for d in range(10)
                               if d != src and not cols[d]]
                else:
                    targets = [d for d in range(10)
                               if d != src
                               and (not cols[d]
                                    or cols[d][-1][0] == rank + 1)]
                for dst in targets:
                    nb = apply_move(board, src, j, dst)
                    if nb is None:
                        continue
                    run_id = tuple(r for r, _ in col[j:])
                    mv = Move(src, dst, count, 0, nb.key(),
                              not cols[dst], False, run_id)
                    yield mv, nb, 1

    # ------------------------------------------------------------- evaluate
    def _evaluate(self, nb, moves):
        """Heuristic value of a searched state (higher = closer to a win).

        Completed sets dominate; among unfinished states the terms
        reward digging (face-up cards), building (long tail runs) and
        penalise counted moves and dead empty columns.
        """
        if nb.completed >= 8:
            return HUGE
        s = nb.completed * SET_WEIGHT
        s -= moves * MOVE_TIEBREAK
        hidden = 0
        total = 0
        for col in nb.columns:
            total += len(col)
            n_up = sum(1 for _, up in col if up)
            hidden += len(col) - n_up
            if col:
                r = run_suffix(col)
                s += RUN_SQ_WEIGHT * r * r
        s += FACEUP_WEIGHT * (total - hidden)
        s -= HIDDEN_WEIGHT * hidden
        if nb.deals_left > 0:
            empties = sum(1 for c in nb.columns if not c)
            s -= EMPTY_COL_PENALTY * empties
        return s

    # ------------------------------------------------------------- search
    @staticmethod
    def _matches(sim, real):
        """True if the real board is consistent with the simulated plan.

        Same column lengths, same face-up pattern, and every rank the
        simulation KNOWS must match.  Ranks the simulation does not know
        (cards flipped face-up in simulation, freshly dealt cards) are
        wildcards: the real board may have revealed real ranks there,
        which only adds information.
        """
        for scol, rcol in zip(sim.columns, real.columns):
            if len(scol) != len(rcol):
                return False
            for (srk, sup), (rrk, rup) in zip(scol, rcol):
                if sup != rup:
                    return False
                if srk is not None and srk != rrk:
                    return False
        return sim.deals_left == real.deals_left \
            and sim.completed == real.completed

    def plan(self, board):
        """Beam search for the shortest line that completes the NEXT set.

        Returns the ``(action, simulated_board_after)`` pairs of the
        first breadth-first line that raises ``completed`` above its
        starting value, or ``None`` when no such line is reachable
        within ``horizon`` plies.

        Why "next set" and not "whole game": a full 8-set line is
        almost never reachable from a fair view inside the horizon
        (measured: 6 of 1219 plans), so a whole-game target makes the
        search fire only in the endgame and contribute nothing.  A
        next-set target fires constantly, and because the search is
        breadth-first the FIRST goal reached is the line with the fewest
        counted moves -- exactly what the move budget rewards.  Dealing
        is not searched (hidden stock), so a set that needs a stock card
        is left to the greedy MPC fallback; this only plans sets that
        can be built from already-visible ranks.  Every planned move is
        legal on the real board (the fair view only ever has LESS
        information), so the line is executed step by step --
        :meth:`_matches` tolerates ranks the simulation could not know.
        """
        if board.completed >= 8:
            return []
        target = board.completed + 1     # complete the next K..A run
        # states: list of (board, moves_so_far, path)
        states = [(board, 0, ())]
        seen = {board.key(): 0}
        for _ply in range(self.horizon):
            next_states = []
            for st_board, moves, path in states:
                for action, nb, cost in self._expand(st_board):
                    nmoves = moves + cost
                    npath = path + ((action, nb),)
                    if nb.completed >= target:
                        # first goal reached breadth-first = fewest moves
                        return list(npath)
                    key = nb.key()
                    prev = seen.get(key)
                    if prev is not None and prev <= nmoves:
                        continue      # dominated: seen cheaper or equal
                    seen[key] = nmoves
                    next_states.append(
                        (self._evaluate(nb, nmoves), nb, nmoves, npath))
            if not next_states:
                break
            next_states.sort(key=lambda t: -t[0])
            states = [(nb, nm, p) for _, nb, nm, p in next_states[:self.beam]]
        return None               # horizon exhausted without a set

    # ------------------------------------------------------------- choose
    def choose(self, board):
        """Hybrid policy:

        1. follow the cached set-completion line while the real board
           still matches it;
        2. otherwise ask the greedy solver -- if it makes PROGRESS
           (reveals a card, completes a set) or deals, play that
           (deals are free in the move counter and greedy knows when
           they pay off);
        3. only when the greedy move would be a non-productive SHUFFLE
           spend a beam search looking for a real set-completion line;
           if the search finds one, follow it, else take the greedy
           move.

        (An earlier version skipped the search when the board's
        information state had not changed since the last FAILED search,
        to save time.  Measured: that backfires -- reorganising within
        one information state is exactly how a later search finds a
        line the first missed (seed 5201 turned a 152-move win into a
        2995-move wander), so it was removed.  Wandering is bounded by
        the move budget instead, which restarts any game past 200.)
        """
        if self._path and self._matches(self._sim, board):
            action, sim_after = self._path.pop(0)
            self._sim = sim_after
            return action
        self._path = []
        if self.greedy is None:
            from fair_solver import SpiderSolver
            self.greedy = SpiderSolver()
        action = self.greedy.choose(board)
        if isinstance(action, Deal) \
                or getattr(action, "productive", False):
            return action
        # greedy is stuck, or would only shuffle: spend a beam search
        path = self.plan(board)
        if path:
            first, sim_after = path[0]
            self._sim = sim_after
            self._path = path[1:]
            return first
        return action

    # ------------------------------------------------- SpiderSolver interface
    # (duck-typing: drivers and play_sim_game call note()/ban() on
    # whichever solver they built; forward to the greedy loop guard)
    def note(self, board):
        """Record a reached board in the greedy visited-state guard."""
        if self.greedy is not None:
            self.greedy.note(board)

    def ban(self, board, move):
        """Forbid a server-refused move on this board (greedy guard)."""
        if self.greedy is not None:
            self.greedy.ban(board, move)
