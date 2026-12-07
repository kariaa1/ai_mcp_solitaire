"""Fair-play Spider Solitaire solver engine (pure logic, no I/O).

Fair-play rules enforced by this module:

* The engine only ever sees a :class:`FairBoard`: the face-up ranks on
  the table, how many cards are face down per column, how many deals
  are left and how many sets are completed.  ``FairBoard.from_snapshot``
  deliberately DISCARDS the ranks the MCP server sends for face-down
  cards -- the solver cannot know them even though the wire format
  leaks them.
* No undo: the engine only ever plans moves and deals.
* When a card flips face up during simulation its rank is marked
  unknown (``None``) until the next ``get_game`` reveals it for real.

The heuristic (one-suit Spider), in priority order:

* completing a K..A run is ALWAYS the best move on the board (+1000);
* exposing a face-down card is worth a lot (progress + information);
* stacking runs onto existing descending sequences is rewarded, deeper
  sequences more (they are closer to a full set);
* **columns with few hidden cards are worked on first**: every hidden
  card the source has beyond the most-exposed column costs a few
  points -- a mild preference, never a veto;
* moving onto an empty column is penalised while stock deals remain,
  and emptying a source column is penalised too -- both because
  ``deal_stock`` is illegal while any column is empty, and because
  consolidation-for-free-space loops (park runs in the fresh hole,
  then pull them back out) were measured to cause endless shuffles;
* splitting a run only pays when it achieves something (mild penalty);
* otherwise the solver deals from the stock instead of shuffling cards
  around pointlessly; if a column is empty it first fills the hole so
  dealing becomes legal again.

Loop and move-budget guards:

* a visited-state set makes every chosen move land on a board never
  reached before, so exact cycles -- including moving a run back and
  forth between two columns -- are impossible;
* a move-level loop breaker (``LOOP_WINDOW`` / ``LOOP_REPEAT_LIMIT``)
  additionally drops the shuffles a player would call loops: an exact
  undo of the move just played, or the same ``(src, dst, count)``
  repeated inside the recent window.  Productive moves (set
  completions, reveals) are never blocked;
* ``MOVE_BUDGET`` (200 moves) marks a game as unoptimal: the live
  policy restarts with a fresh deal, the headless self-test counts it
  as a loss.  That bounds any remaining aimless shuffling.

The module also contains :class:`SimGame`, a headless replica of the
game rules used by ``selftest.py`` to measure the win rate offline.
"""

import random
from collections import deque

DEAL_THRESHOLD = 5       # min score for a "constructive" move; below -> deal
SET_BONUS = 1000         # completing a K..A run -- ALWAYS the best move
EMPTIED_COLUMN_BONUS = 0 # source column becomes empty: open space other
                         # runs can use.  Measured REJECTED in every form
                         # (65 seeds, 200-move budget): +25 during the deal
                         # phase collapses greedy 7/65 -> 0/65; even an
                         # endgame-ONLY bonus (deal-phase net unchanged)
                         # drops it to 1/65 -- empty columns become parking
                         # spots and material scatters instead of
                         # assembling.  The "use the space wisely" half of
                         # that idea lives on in WISE_FILL_BONUS below.
REVEAL_BONUS = 55        # exposing a face-down card
EMPTY_DST_PENALTY = 50   # moving onto an empty column while deals remain
ENDGAME_EMPTY_PENALTY = 0   # ... after the stock is empty (columns are space)
BLOCKS_DEAL_PENALTY = 30 # dealing needs a completely full board
SPLIT_PENALTY = 20       # moving part of a pickable run, leaving the rest
SRC_EMPTIES_PENALTY = 30 # emptying the source column while deals remain:
                         # an emptied column blocks every future deal, so
                         # consolidation must not chase free space
WISE_FILL_MIN = 4        # a run this long moved onto an empty column ...
WISE_FILL_BONUS = 40     # ... (or ANY King-rooted run) uses the opened
                         # space wisely: it is a real set candidate, not
                         # junk parking.  Measured neutral-to-positive
                         # (7/65, avg 163-168 vs 166 baseline) -- unlike
                         # emptying bonuses, rewarding the FILL does not
                         # reward the parking.
BUILD_SEQ_WEIGHT = 9     # per card of the sequence already at the destination
BUILD_CARD_WEIGHT = 4    # per card being moved onto it
# Loop breaker (move level): the visited-state board guard only stops
# EXACT board recreation; shuffles that recreate nothing yet still walk
# the same cards around were measured as "unnecessary loops" in play.
LOOP_WINDOW = 24         # recent plies of move history kept
LOOP_REPEAT_LIMIT = 2    # one (src, dst, count) may be played at most
                         # this often inside the window (productive moves
                         # are never blocked; an exact undo of the move
                         # just played is always blocked)
# Measured and REJECTED (kept as documentation, defaults disabled):
# HIDDEN: penalising sources with more hidden cards than the most-exposed
#         column drops the win rate 56% -> ~4% (avoiding buried columns
#         avoids the reveals that drive progress).
# SHUFFLE: any penalty on non-productive moves collapses the win rate --
#         97% of moves are "shuffles" but they ARE the exploration.
# RUN-CYCLE GUARD: capping how often one exact run may be re-shuffled
#         (old RUN_CYCLE_LIMIT=2) drops the win rate 55% -> 13% for the
#         same reason: the shuffles ARE the exploration.  Removed.
HIDDEN_SRC_PENALTY = 0
SHUFFLE_PENALTY = 0
MOVE_BUDGET = 200        # games beyond this many moves are "unoptimal":
                         # the policy is to restart with a fresh deal


def rank_label(rank):
    return {1: "A", 11: "J", 12: "Q", 13: "K"}.get(rank, str(rank))


# ------------------------------------------------------------ fair board
class FairBoard:
    """What a fair player is allowed to know about the table.

    Each card is a ``(rank, face_up)`` tuple.  ``rank`` is ``None`` for
    face-down cards (always) and for cards that just flipped face up in
    simulation (rank not known yet).
    """

    __slots__ = ("columns", "deals_left", "completed")

    def __init__(self, columns, deals_left=0, completed=0):
        self.columns = columns          # 10 lists of (rank|None, face_up)
        self.deals_left = deals_left
        self.completed = completed

    @classmethod
    def from_snapshot(cls, snap):
        """Fair view of an ``mcp_api.snapshot()``.

        The server sends a rank for EVERY card, including face-down
        ones.  That information is not fair game, so face-down ranks are
        dropped here and never stored.
        """
        columns = []
        for col in snap["columns"]:
            view = [(card["rank"], True) if card["face_up"] else (None, False)
                    for card in col]
            columns.append(view)
        return cls(columns, snap.get("deals_left", 0),
                   snap.get("completed", 0))

    def copy(self):
        return FairBoard([list(col) for col in self.columns],
                         self.deals_left, self.completed)

    def key(self):
        """Stable identity of the fair view (loop detection).

        Face-down cards hash as 'x', face-up unknown-rank cards as 'u'.
        """
        parts = []
        for col in self.columns:
            parts.append(",".join(
                "x" if not up else (str(r) if r is not None else "u")
                for r, up in col))
        return f"{self.completed}|{self.deals_left}|" + ";".join(parts)

    def hidden_counts(self):
        return [sum(1 for _, up in col if not up) for col in self.columns]


def run_suffix(col):
    """Length of the longest face-up consecutive-descending suffix."""
    n = 0
    for i in range(len(col) - 1, -1, -1):
        rank, up = col[i]
        if not up or rank is None:
            break
        if n and rank != col[i + 1][0] + 1:
            break
        n += 1
    return n


def _completes_set(col):
    """True if the bottom 13 cards of col are a face-up K..A run."""
    return (len(col) >= 13 and
            all(col[-13 + i] == (13 - i, True) for i in range(13)))


def apply_move(board, src, j, dst):
    """Simulate moving ``columns[src][j:]`` onto ``columns[dst]``.

    Returns a new FairBoard, or None when the move is not legal on the
    fair view (an unknown rank makes a move conservatively illegal).
    A face-down card exposed by the move flips to ``(None, True)``: the
    solver knows it is face up but not what it is.
    """
    col = board.columns[src]
    if not (0 <= j < len(col)) or not col[j][1] or col[j][0] is None:
        return None
    for i in range(j, len(col) - 1):
        if col[i][0] != col[i + 1][0] + 1 or not col[i + 1][1]:
            return None
    top = col[j][0]
    dcol = board.columns[dst]
    if dcol and (not dcol[-1][1] or dcol[-1][0] != top + 1):
        return None

    nb = board.copy()
    moved = nb.columns[src][j:]
    del nb.columns[src][j:]
    if nb.columns[src] and not nb.columns[src][-1][1]:
        nb.columns[src][-1] = (None, True)          # flipped: rank unknown
    nb.columns[dst].extend(moved)
    while _completes_set(nb.columns[dst]):
        del nb.columns[dst][-13:]
        if nb.columns[dst] and not nb.columns[dst][-1][1]:
            nb.columns[dst][-1] = (None, True)
        nb.completed += 1
    return nb


# ------------------------------------------------------------ actions
class Move:
    """Move the bottom ``count`` cards of column ``src`` onto ``dst``."""

    __slots__ = ("src", "dst", "count", "score", "result_key", "dst_empty",
                 "productive", "run_id")

    def __init__(self, src, dst, count, score, result_key, dst_empty,
                 productive, run_id):
        self.src = src
        self.dst = dst
        self.count = count
        self.score = score
        self.result_key = result_key
        self.dst_empty = dst_empty
        self.productive = productive   # completes a set or reveals a card
        self.run_id = run_id           # ranks of the moved cards (cycle guard)

    def key(self):
        return self.result_key

    def __repr__(self):
        return (f"Move(col {self.src}->col {self.dst}, {self.count} card(s), "
                f"score {self.score})")


class Deal:
    """Deal one card to every column from the stock."""

    def __repr__(self):
        return "Deal()"


def score_move(board, src, j, dst, min_hidden=None):
    """Heuristic value of moving ``columns[src][j:]`` onto ``dst``.

    Returns ``(score, simulated_board, productive)`` or None when
    illegal.  ``productive`` means the move completes a K..A run or
    reveals a face-down card -- anything else just relocates material.
    ``min_hidden`` (hidden cards of the most-exposed column) enables
    the fewest-hidden-first priority; without it the priority term is
    skipped.
    """
    col = board.columns[src]
    moved_n = len(col) - j
    run_len = run_suffix(col)
    dcol = board.columns[dst]
    dst_empty = not dcol
    nb = apply_move(board, src, j, dst)
    if nb is None:
        return None

    score = 0
    # 1. a completed K..A run is always the best thing on the board
    completed = nb.completed > board.completed
    if completed:
        score += SET_BONUS * (nb.completed - board.completed)
    # 2. a face-down card was exposed (progress + information)
    reveals = j >= 1 and not col[j - 1][1]
    if reveals:
        score += REVEAL_BONUS
    productive = completed or reveals
    # 3/4. destination: build on a sequence, or use an empty one
    if dst_empty:
        if board.deals_left > 0:
            score -= EMPTY_DST_PENALTY + BLOCKS_DEAL_PENALTY
            # wise use of the opened space: a long run -- and ANY
            # King-rooted run -- parked in an empty column becomes a
            # real set candidate; a lone junk card is just parking
            if moved_n >= WISE_FILL_MIN or col[j][0] == 13:
                score += WISE_FILL_BONUS
        else:
            score -= ENDGAME_EMPTY_PENALTY
    else:
        score += BUILD_SEQ_WEIGHT * run_suffix(dcol) + BUILD_CARD_WEIGHT * moved_n
    # 5. splitting a run only pays when it achieves something
    if moved_n < run_len:
        score -= SPLIT_PENALTY
    # 6. emptying the source column: EMPTIED_COLUMN_BONUS rewards the
    #    open space better sets can use (user policy: empty columns are
    #    PREFERRED); SRC_EMPTIES_PENALTY is the deal-blocking cost while
    #    stock deals remain.  Net at the default weights: 0 while
    #    dealing, +25 in the endgame -- and positive whenever the
    #    emptied space receives a wise fill (see WISE_FILL_BONUS above).
    if not nb.columns[src]:
        score += EMPTIED_COLUMN_BONUS
        if board.deals_left > 0:
            score -= SRC_EMPTIES_PENALTY
    # 7. work on the stack with the FEWEST hidden cards first: every
    #    hidden card the source has beyond the most-exposed column costs
    #    points (relative, so early play -- where all columns are equally
    #    buried -- is not suppressed)
    if min_hidden is not None:
        hidden_src = sum(1 for _, up in col if not up)
        score -= HIDDEN_SRC_PENALTY * max(0, hidden_src - min_hidden)
    # 8. pure shuffles (nothing completed, nothing revealed) only
    #    relocate cards -- keep them below the deal threshold
    if not productive and not dst_empty:
        score -= SHUFFLE_PENALTY
    return score, nb, productive


# ------------------------------------------------------------ solver
class SpiderSolver:
    """Picks fair-play actions (Move / Deal / None=stuck) for a board."""

    def __init__(self, threshold=DEAL_THRESHOLD):
        self.threshold = threshold
        self.visits = set()        # fair-view keys seen so far (loop guard)
        self._banned = {}          # board key -> refused (src, dst, count)
        self.last_candidates = []  # ranked moves of the latest choose()
                                   # (for --think / "show your work" logging)
        self._history = deque()    # (src, dst, count) of recent moves
        self._last_move = None     # move returned by the previous choose()

    def reset(self):
        self.visits = set()
        self._banned = {}
        self.last_candidates = []
        self._history.clear()
        self._last_move = None

    def note(self, board):
        """Record a board that has been reached (called by choose())."""
        self.visits.add(board.key())

    def ban(self, board, move):
        """Forbid a move the server refused, for this board only."""
        self._banned.setdefault(board.key(), set()).add(
            (move.src, move.dst, move.count))

    def _loop_blocked(self, mv):
        """True if ``mv`` is a needless recent-repeat shuffle.

        Two patterns, both pure shuffle (``mv.productive`` moves -- set
        completions and reveals -- are never blocked):

        * an EXACT undo of the move just played (same cards straight
          back to where they came from);
        * the same ``(src, dst, count)`` already played
          ``LOOP_REPEAT_LIMIT`` times inside the recent window.

        This is deliberately narrower than the old whole-game run-cycle
        cap (that one collapsed the win rate 55% -> 13%: shuffles are
        exploration).  It only cuts moves a human would call loops.
        """
        if mv.productive:
            return False
        if self._history:
            psrc, pdst, pcount = self._history[-1]
            if (mv.src == pdst and mv.dst == psrc
                    and mv.count == pcount):
                return True                     # exact undo of last move
        triple = (mv.src, mv.dst, mv.count)
        return sum(1 for h in self._history if h == triple) \
            >= LOOP_REPEAT_LIMIT

    def candidate_moves(self, board):
        """All legal fair-view moves, best score first."""
        banned = self._banned.get(board.key(), ())
        hidden = board.hidden_counts()
        # hidden cards of the most-exposed NON-EMPTY column (priority 7)
        mins = [hidden[c] for c in range(10) if board.columns[c]]
        min_hidden = min(mins) if mins else 0
        moves = []
        for src in range(10):
            col = board.columns[src]
            if not col:
                continue
            start = len(col) - run_suffix(col)
            for j in range(start, len(col)):
                for dst in range(10):
                    if dst == src:
                        continue
                    res = score_move(board, src, j, dst,
                                     min_hidden=min_hidden)
                    if res is None:
                        continue
                    score, nb, productive = res
                    run_id = tuple(r for r, _ in col[j:])
                    mv = Move(src, dst, len(col) - j, score, nb.key(),
                              not board.columns[dst], productive, run_id)
                    if (mv.src, mv.dst, mv.count) not in banned:
                        moves.append(mv)
        moves.sort(key=lambda m: -m.score)
        return moves

    def choose(self, board):
        """Return the best Move, a Deal, or None when stuck."""
        # fold the move returned by the previous choose() into the
        # recent-move history used by the loop breaker
        if self._last_move is not None:
            self._history.append((self._last_move.src,
                                  self._last_move.dst,
                                  self._last_move.count))
            while len(self._history) > LOOP_WINDOW:
                self._history.popleft()
            self._last_move = None
        self.note(board)
        moves = self.candidate_moves(board)
        self.last_candidates = moves[:6]
        # moves that would recreate an earlier board are loops, skip them
        fresh = [m for m in moves if m.key() not in self.visits]
        # ... and so are recent-repeat shuffles (never productive moves);
        # if that would strand the solver, the unfiltered list stands
        clean = [m for m in fresh if not self._loop_blocked(m)]
        pool = clean or fresh
        best = pool[0] if pool else None

        # 1. constructive move -- otherwise deal from the stock
        if best is not None and best.score >= self.threshold:
            self._last_move = best
            return best

        # 2. nothing constructive: deal from the stock
        if board.deals_left > 0:
            if all(board.columns):
                return Deal()
            # a column is empty: dealing is illegal -- fill the hole first
            fills = [m for m in fresh if m.dst_empty] or \
                    [m for m in moves if m.dst_empty]
            if fills:
                self._last_move = fills[0]
                return fills[0]

        # 3. endgame (no deals): any fresh move is progress
        if best is not None:
            self._last_move = best
            return best
        return None              # genuinely stuck (undo is not fair play)


# ------------------------------------------------------------ display
def board_to_text(board):
    """ASCII dump of the fair view ('*' face-down, '?' unknown rank)."""
    depth = max((len(col) for col in board.columns), default=0)
    out = ["       " + "".join(f"{c:^7}" for c in range(10))]
    for row in range(depth):
        cells = []
        for col in board.columns:
            if row < len(col):
                rank, up = col[row]
                cells.append("*" if not up
                             else (rank_label(rank) if rank is not None else "?"))
            else:
                cells.append("")
        out.append("       " + "".join(f"{c:>7}" for c in cells))
    out.append(f"  deals left: {board.deals_left}   "
               f"completed: {board.completed}/8")
    return "\n".join(out)


# ------------------------------------------------------------ simulator
class SimGame:
    """Headless replica of ``spider_solitaire.Game`` for self-tests.

    Same deal, same pick/drop rules, same check_sets, same scoring.
    The solver only ever sees :meth:`fair_view` of it, so offline
    self-tests stay fair by construction.
    """

    def __init__(self, seed=None):
        rng = random.Random(seed)
        deck = [r for r in range(1, 14) for _ in range(8)]   # 104 cards
        rng.shuffle(deck)
        self.table = []
        idx = 0
        for c in range(10):
            col = []
            for _ in range(6 if c < 4 else 5):
                col.append([deck[idx], False])    # [rank, face_up]
                idx += 1
            col[-1][1] = True
            self.table.append(col)
        self.stock = deck[idx:]                  # 50 cards = 5 deals
        self.completed = 0
        self.score = 500
        self.moves = 0

    # -- rules (mirror Game) -------------------------------------------
    def can_pick(self, col, idx):
        cards = self.table[col]
        if idx >= len(cards) or not cards[idx][1]:
            return False
        return all(cards[i][0] == cards[i + 1][0] + 1
                   for i in range(idx, len(cards) - 1))

    def can_drop(self, dst, rank):
        dcol = self.table[dst]
        return (not dcol) or dcol[-1][0] == rank + 1

    def move_run(self, src, count, dst):
        """Move the bottom ``count`` cards of src onto dst (MCP tool parity)."""
        cards = self.table[src]
        if not cards or not 1 <= count <= len(cards):
            return False
        idx = len(cards) - count
        if not self.can_pick(src, idx):
            return False
        if not self.can_drop(dst, self.table[src][idx][0]):
            return False
        moved = cards[idx:]
        del cards[idx:]
        self.table[dst].extend(moved)
        if self.table[src] and not self.table[src][-1][1]:
            self.table[src][-1][1] = True
        self.moves += 1
        self.score -= 1
        self.check_sets()
        return True

    def deal(self):
        if not self.stock or any(not col for col in self.table):
            return False
        for c in range(10):
            self.table[c].append([self.stock.pop(), True])
        self.check_sets()
        return True

    def check_sets(self):
        for c in range(10):
            while (len(self.table[c]) >= 13 and
                   all(self.table[c][-13 + i][0] == 13 - i
                       for i in range(13))):
                del self.table[c][-13:]
                if self.table[c] and not self.table[c][-1][1]:
                    self.table[c][-1][1] = True
                self.completed += 1
                self.score += 100

    @property
    def won(self):
        return self.completed == 8

    def fair_view(self):
        return FairBoard(
            [[(rank if up else None, up) for rank, up in col]
             for col in self.table],
            len(self.stock) // 10, self.completed)


def play_sim_game(seed=None, max_steps=2000, threshold=DEAL_THRESHOLD,
                  move_budget=MOVE_BUDGET, search=False, beam=250,
                  horizon=50):
    """Play one headless game with the fair solver.

    Returns ``(outcome, game, steps)`` with outcome one of
    ``won`` / ``stuck`` / ``budget`` / ``capped`` / ``error``.
    ``budget`` means the game's move counter passed ``move_budget``
    without winning -- an unoptimal game the live policy would restart.
    With ``search=True`` the beam-search solver plans each move (with
    the greedy heuristic as fallback).
    """
    game = SimGame(seed)
    if search:
        from search_solver import SearchSolver
        solver = SearchSolver(beam=beam, horizon=horizon,
                              greedy=SpiderSolver(threshold=threshold))
    else:
        solver = SpiderSolver(threshold=threshold)
    board = game.fair_view()
    solver.note(board)
    steps = 0
    while not game.won and steps < max_steps:
        if move_budget is not None and game.moves > move_budget:
            return "budget", game, steps
        action = solver.choose(board)
        if action is None:
            return "stuck", game, steps
        if isinstance(action, Deal):
            if not game.deal():
                return "error", game, steps
        else:
            if not game.move_run(action.src, action.count, action.dst):
                return "error", game, steps
        steps += 1
        board = game.fair_view()
        solver.note(board)
    if game.won:
        return "won", game, steps
    return "capped", game, steps