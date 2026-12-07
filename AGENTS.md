# AGENTS.md — Spider Solitaire

One-suit Spider Solitaire (pygame) with SVG card art, a resizable
window, and an MCP API. Game logic, model, hit-testing, animations,
move rules.

## Run

```sh
./run_spider.sh                 # window + MCP server ($HOME/spider-venv)
./run_spider.sh --no-mcp        # window only
./run_spider.sh --mcp-port N
./run_spider.sh --record [PATH] # also append play to a record file
```

## Game rules and scoring (`Game` class)

- 104 cards = 8 copies of A..K (spades only). Deal: columns 0-3 get 6
  cards, columns 4-9 get 5 (54 total), last card of each column face
  up; stock = 50 cards = 5 deals of 10.
- Pick: only a face-up tail forming a descending consecutive run
  (`can_pick`). Drop: onto a card exactly one rank higher, or an
  empty column (`can_drop`). The newly exposed card flips face up.
- `check_sets()` runs after every move AND every deal: removes K..A
  runs sitting at a column bottom (while-loop, can complete several
  at once), flips the exposed card, +100 each. `completed == 8` sets
  `end_ms` and the win message.
- Score: starts 500, -1 per successful `move()`, +100 per set. Deals
  and undos cost nothing. Timer = real ms from `new_game()`; it keeps
  running across undos and freezes at win (`elapsed_ms()` uses
  `end_ms`). Undo after a win clears `end_ms` (unless still won).

## Input, buttons, mouse

- Click priority in `MOUSEBUTTONDOWN`: stock (`STOCK_RECT`) →
  `NEW_BTN` → `UNDO_BTN` → double-click auto-move → `start_drag`.
- Buttons are fixed 130x30 px rects at the top right, NOT scaled with
  the window; `_button()` shrinks the label font until the text fits
  (also when maximized).
- Deal: click stock or press D; refused while any column is empty
  (message shown). Keys: N new game, U undo, D deal, ESC quit;
  right-click cancels an in-progress drag.
- Double click = two left clicks <350 ms apart and within 8 px;
  `auto_dest()` picks the first valid column in 0..9 order,
  preferring non-empty columns (moving onto an empty column only
  happens when nothing else is valid).
- Drag: releasing over an invalid or same column silently cancels —
  no move, no score change. While dragging, valid target columns get
  a gold outline (`column_at` + `can_drop`).
- Focus handling: SDL synthesizes a MOUSEBUTTONUP when the window
  loses focus; `focus_lost` (from `ACTIVEEVENT`) suppresses it, and
  on refocus the drag drops at the last real position — releases use
  `drag["pos"]`, never the possibly-stale `event.pos`.

## Animations (`anims`, module-global)

- Purely cosmetic: state mutates immediately, `anims` only draws
  cards "in flight" on top; model and animation can disagree for a
  few hundred ms (tests must not rely on `anims` mirroring state).
- `add_anim()` replaces any existing anim of the same Card object;
  entries expire at `t0 + dur` (pruned each frame in `draw()`);
  `t < 0` = delay phase, card hidden from the column meanwhile
  (`flying` set).
- Deal: card flies stock -> column, staggered `delay=c*70`, dur 450.
  Completed set: 13 cards fly to the ready-slot, staggered
  `delay=(12-i)*40`, dur 500, `shrink=True` interpolates the surface
  from CARD_WxH to SET_WxH with `smoothscale` every frame.
- `undo()` clears `anims` wholesale. Anim coords are absolute pixels
  captured at creation — a resize mid-animation lands cards at stale
  positions (harmless, self-correcting).

## Layout / rendering

- `SCALE = min(WIDTH/1800, HEIGHT/1000)`, min window 720×420; all
  constants derived in `compute_layout()` (import + `on_resize()` via
  `pygame.VIDEORESIZE`). At 1800×1000 they must equal the original
  fixed pixel values — `test_resize` asserts this.
- Pixel offsets in `draw()` go through `_px(n) = max(1, round(n*SCALE))`.
- Cards rendered from `cards/*.svg` by `_render_svg()` (cairosvg →
  temp PNG → pygame image, cached by `(path, w, h)`); `load_cards()`
  re-renders only when `(CARD_W, CARD_H, SET_W, SET_H)` changed —
  `draw()` calls it every frame, keep it cheap.
- Art: "SVG-cards 4.0.0" by htdebeer, LGPL-2.1 — see `cards/LICENSE`.

## MCP API (`mcp_api.py`)

Streamable HTTP at `http://127.0.0.1:8765/mcp` (stateless, uvicorn
daemon thread), started by `main(mcp_port=8765)`. Not registered in
`opencode.jsonc` — the solver talks to it through
`solver/spider_mcp.py` directly. Tools: `get_game`,
`move_cards(src_column, dst_column, count=0)` (0 = whole pickable run),
`deal_stock`, `undo`, `new_game`, plus cosmetic `show_hint` /
`show_deal_hint` / `clear_hint` (gold outlines showing a planned move;
state is not touched — the live solver uses them so a human can watch
its thinking).

- Threading: game state is touched ONLY on the pygame main thread —
  tool handlers enqueue a `_Command`, `bridge.process_commands()` runs
  it next frame (5 s timeout). Illegal moves raise `ToolError`
  (`mcp.server.mcpserver.exceptions`); other exceptions get a generic
  message.
- SDK: `mcp` 2.3.0 (v2 API: `MCPServer`, not FastMCP; result attrs are
  snake_case).

## Record mode (`recorder.py`)

`--record [PATH]` appends every game to a JSON Lines file (default
`record.jsonl`): `meta` header once, then per episode a `game_start`
(full initial deal), `move`/`deal`/`undo` events, and a `game_end`
with `result: "won"|"failed"` — a game restarted before it is won is
`failed`. Captures mouse, keyboard, buttons AND MCP moves alike (they
all funnel through `Game.move/deal_stock/undo/new_game`). Sessions
append; episode ids continue across sessions; an episode left open by
a crash is closed as failed on the next start. `solver/replay_record.py`
replays recorded episodes on `SimGame` and validates legality before
records are used for imitation learning.

## Solver (`solver/`)

Fair-play MCP solver — see `solver/README.md`. Only visible info is
used (face-up ranks, hidden-card counts, deals left, completed sets);
never reads hidden ranks or stock contents, never uses `undo`.

- `fair_solver.py` — pure-logic engine: `FairBoard` (the fair view;
  `from_snapshot()` drops the face-down ranks the wire format leaks),
  heuristic move scoring, `SpiderSolver` (threshold policy +
  visited-state loop guard), `SimGame` (headless rules replica) and
  `play_sim_game()`.
- `search_solver.py` — beam-search hybrid (`SearchSolver`): the greedy
  solver makes every productive move and deal; only when it would just
  shuffle does a beam search (over fair-board states, deals free) find
  the shortest line completing the next set, executed step by step.
- `solve_fair_live.py` — drives the running window over MCP
  (`--new-game`, `--delay`, `--board`, `--max-steps`, `--threshold`,
  `--search`, `--beam`, `--horizon`, `--hint-delay`); campaign mode
  (`--campaign N`) plays N deals back to back and restarts any game
  past `--move-budget` moves as unoptimal.
- `spider_mcp.py` — stdlib-only MCP client; wraps get_game /
  move_cards / deal_stock / new_game / the hint tools, but not `undo`,
  so it is unreachable from the solver.
- `selftest.py` — offline win-rate test: `python3 selftest.py
  --games 200` → ~51 % greedy at the tuned weights; `--search` for
  the beam hybrid (~56 %, far fewer moves per win), `--move-budget`
  for the restart policy.

## Tests

The drag/MCP-bridge test files that used to live in `/tmp/opencode/`
are gone (that directory is volatile). The in-repo offline test is the
solver self-test:

```sh
cd solver && python3 selftest.py --games 200   # -> win rate ~51%
```

Recorded human games are validated with `cd solver && python3
replay_record.py ../record.jsonl` (replays each episode on `SimGame`,
exit 1 on any illegal move).

End-to-end: start `./run_spider.sh`, then
`python3 solver/solve_fair_live.py --new-game` plays the window to a
`WON!` / `stuck` result.

## Choices the Spider rules leave open

These are deliberate implementations, not spec — match them when
touching rules or tests:

- Scoring model (500 start, -1/move, +100/set) and the running
  clock are our own; official Spider has no score/timer. Deals don't
  count as moves.
- Unlimited undo of full snapshots (`deepcopy` of table/stock +
  counters); the clock is never rewound.
- Auto-move (double click) tie-break: lowest column index,
  non-empty preferred; empty-column drops only as last resort.
- Invalid drops cancel silently (cards snap back) instead of
  shaking/rejecting visually.
- `find_card_at` hit zones are the strip up to the NEXT card's top,
  +4 px slack (`top <= y < bottom + 4`); the last card's zone is a
  full CARD_H. Face-down cards end the scan (only the face-up tail
  is clickable).
- `column_at` accepts x within ±6 px of a column and y only in
  `COL_TOP-10 .. COL_BOTTOM`; `COL_BOTTOM` gates hit-testing ONLY —
  long stacks may render below it and stay visible but unclickable.
- Set slots: `SET_GAP = max(SET_W+3, 107*SCALE)` — nearly touching
  mini-cards, not evenly spread across the bottom edge.
- Stock pile draws `min(len(stock)//10, 8)` backs fanned +5/+2 px;
  deals left is implied by `len(stock)//10`, never printed as "deals".

## Gotchas

- Tests import module globals — keep `WIDTH, HEIGHT, COL_X, COL_TOP,
  CARD_W, CARD_H, SET_*`, `anims`, `_make_fonts`, and the
  `draw(screen, game, drag)` signature unchanged.
- Do not "fix" existing layout quirks: set-slot spacing, the +4 px
  overlap tolerance in `find_card_at`, the set-fly start positions
  taken from `card_ys()` BEFORE the 13 cards are deleted in
  `check_sets`, and `COL_BOTTOM` gating only hit-testing.
- cairosvg renders via a temp PNG (`tempfile.mkstemp`, delete after).
