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
| `fair_solver.py` | the planner: fair-view board model, move generation, heuristic scoring, loop guard, plus `SimGame` (headless replica of the game rules) |
| `solve_fair_live.py` | drives the running pygame window over MCP, logging every step |
| `selftest.py` | offline win-rate test: plays N random deals headlessly |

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
`--max-steps` (safety cap, default 2000), `--threshold`.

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
   (visited-state guard against shuffling loops);
4. otherwise report stuck.

Rationale: blindly dealing early floods the table with unbuildable
cards and clogs it (self-test win rate collapses from ~50% to ~5% when
deals are taken too eagerly); consolidating cards and exposing hidden
ones first is what wins one-suit Spider.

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