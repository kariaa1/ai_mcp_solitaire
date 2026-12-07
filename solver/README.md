# Spider Solitaire — fair solver

Plays the local Spider Solitaire window (`spider_solitaire.py`, served
over Streamable-HTTP MCP at `http://127.0.0.1:8765/mcp`) using **only
visible information**, and **never uses undo**.  The game plays out
locally on screen with all its animations while the solver drives it
through the MCP API.

## Fair play

* The MCP `get_game` snapshot sends a rank for *every* card — including
  face-down ones.  `FairBoard.from_snapshot()` deliberately **discards
  face-down ranks**: the engine only ever knows face-up ranks, how many
  cards are face down per column, how many deals are left, and how many
  sets are completed.  (Stock contents are likewise never read — only
  the deal count.)
* `spider_mcp.SpiderMCP` wraps `get_game`, `move_cards`, `deal_stock`
  and `new_game` — `undo` is **not wrapped at all**, so the solver
  cannot reach the back button even by accident.
* A card that flips face up during simulation is treated as *unknown
  rank* until the next `get_game` reveals it.
* When no new (non-repeating) move is reachable and no deal is
  possible, the solver reports **stuck** and stops instead of
  rewinding.

## Files

| file | purpose |
| --- | --- |
| `spider_mcp.py` | minimal stdlib-only MCP client (JSON-RPC over Streamable HTTP); no `undo` wrapper |
| `fair_solver.py` | the planner: fair-view board model, move generation, heuristic scoring, plus `SimGame` (headless replica of the game rules) |
| `search_solver.py` | beam-search hybrid: greedy plays all productive moves, a beam search finds the shortest line completing the *next* set when greedy would only shuffle (see below) |
| `solve_fair_live.py` | drives the running pygame window over MCP, logging every step; campaign mode restarts any game past the move budget and shows the solver's planned move as gold outlines |
| `selftest.py` | offline win-rate test: plays N random deals headlessly |
| `replay_record.py` | replays/validates recorded human games (from `--record`) on `SimGame` |

## Usage

The game must be running with its MCP server (`./run_spider.sh`):

```sh
# watch the solver play a fresh game in the window
python3 solver/solve_fair_live.py --new-game

# continue the board currently in the window, faster, with board dumps
python3 solver/solve_fair_live.py --delay 0.1 --board

# offline: how well does the heuristic play? (no window needed)
python3 solver/selftest.py --games 200
```

`solve_fair_live.py` options: `--port`, `--new-game`, `--delay`
(seconds between actions, default 0.35 so moves stay watchable),
`--board` (print the fair-view ASCII board after every step),
`--max-steps` (safety cap, default 2000), `--threshold`,
`--search` (beam-search hybrid, see *Search solver*),
`--move-budget N` (restart policy: deal past N counted moves is
re-dealt; default 200), `--campaign N` (play N games under the restart
policy), `--hint-delay` (seconds the gold hint outline stays up).

Only stdlib is used, so any `python3` works (the game's venv is not
required for the solver itself).

## Heuristic (one-suit Spider)

Every legal move (whole pickable runs and run splits) is simulated on
the fair view and scored:

* **+1000** completing a K..A run (always taken);
* **+55** exposing a face-down card (progress + information);
* **+9·(sequence length at destination) + 4·(cards moved)** for stacking
  onto a descending run — deeper sequences score higher because they
  are closer to a full set;
* **−50 −30** moving onto an empty column while stock deals remain (it
  wastes a column and `deal_stock` is illegal while any column is
  empty); **no penalty** once the stock is empty (empty columns are
  valuable space then);
* **−20** splitting a pickable run (only pays when it achieves
  something);
* **−30** emptying the source column while deals remain.

Policy per turn:

1. play the best move scoring ≥ `DEAL_THRESHOLD` (5);
2. otherwise **deal from the stock** (if a column is empty, first fill
   the hole so dealing becomes legal);
3. otherwise play any move that does not recreate an earlier board
   (visited-state guard; a separate per-run cap on how often one exact
   run may be re-shuffled was measured and *removed*: it dropped the
   win rate 55% → 13% — the shuffles ARE the exploration);
4. otherwise report stuck.

With `--search` (or `search_solver.SearchSolver`) step 3 changes: a
beam search looks for a real set-completion line before falling back to
a shuffle (see *Search solver* below).

Rationale: blindly dealing early floods the table with unbuildable
cards and clogs it (self-test win rate collapses from ~50% to ~5% when
deals are taken too eagerly); consolidating cards and exposing hidden
ones first is what wins one-suit Spider.

## Search solver (`search_solver.py`)

Hybrid of the greedy policy above and a beam search:

1. follow the cached plan while the real board still matches it
   (wildcard comparison: ranks the simulation does not know yet —
   flipped or dealt cards — match anything);
2. otherwise take the greedy move when it is **productive** (reveals a
   card, completes a set) or a **deal** (deals are free in the move
   counter and greedy knows when they pay off);
3. only when greedy would play a non-productive shuffle, run a beam
   search (default beam 250, horizon 50 plies) for the **shortest line
   completing the next K..A set**; follow it, else take the greedy
   move.

Design choices that were measured, not guessed:

* **Next set, not whole game.** Planning the full win line fires on
  almost no position (6/1219 plans) and the whole-line hybrid won 1/20
  games. The shortest-line-to-next-set target BFS-finds quickly and
  wins in 108–159 moves when it wins.
* **Deals are not expanded in search.** The hidden stock means
  simulated deals add unknown-rank cards nothing can build onto; the
  tree collapses within ~8 plies. Dealing stays with greedy.
* **No failed-search cooldown.** Skipping a re-search on an unchanged
  information state sounds cheap but backfires: reorganising inside one
  information state is how a later search finds the line the first
  missed (one seed turned a 152-move win into a 2995-move wander).
  Wandering is bounded instead by the 200-move restart budget.

Measured (seeds 5200–5215, 200-move restart budget, beam 100 /
horizon 60): **win rate 56%, won games avg 137 moves** (min 108, max
159, 3/9 under 125) — versus greedy under the same budget: 19% win,
avg 172. The <125 average target is not met on every deal, but the
search wins *fast* on the deals it wins.

## Record mode (`../recorder.py`, `replay_record.py`)

`./run_spider.sh --record [PATH]` appends every game — opening deal,
moves, deals, undos, win/abandon — to a JSON Lines file (default
`record.jsonl`). Moves from mouse, keyboard, buttons **and** the MCP
API are all captured (they funnel through the same `Game` methods).
A game restarted before it is won is recorded as `"failed"`; sessions
append, episode ids continue across sessions, and an episode left open
by a crashed session is closed as failed on the next start.

`replay_record.py` groups the lines back into episodes and replays
each one on `SimGame`, checking deal shape, every move/deal for
legality and `won` results for real — the validation step before any
recorded play is fed to imitation learning or solver search:

```sh
python3 solver/replay_record.py record.jsonl        # validate all games
python3 solver/replay_record.py record.jsonl --ep 3 # one episode
```

## Self-test results

`python3 solver/selftest.py --games 200` (headless, fair view only,
fresh seeds, 3000-step cap):

* **win rate ≈ 52%**, average ≈ 5.4/8 sets completed, no rule errors;
* winning games: median 421 steps, p90 ≈ 1310 (the live driver's
  default `--max-steps 2000` therefore covers nearly all real wins);
* tuning history: a threshold sweep showed the deal-vs-move cliff
  (threshold ≥ 12 → premature dealing → win rate collapses to ~5%);
  weights were tuned around threshold 5 (sequence weight 9, card
  weight 4, no empty-column penalty once the stock is empty).

The 200-move **restart budget** (a deal that passes it is re-dealt, as
in the live campaign) changes the picture a lot — seeds 5200–5215:
greedy wins 19% (avg 172 moves on wins), the search hybrid wins 56%
(avg 137). Bench: `python3 solver/selftest.py --search --games N` or
the ad-hoc `/tmp/opencode/bench.py` used for these runs.