# AGENTS.md — sp_test (Spider Solitaire)

One-suit Spider Solitaire (pygame) with SVG card art, a resizable
window, and an MCP API. Game logic (model, hit-testing, animations,
move rules) is deliberately unchanged from the original 468-line file.

## Run

```sh
./run_spider.sh                 # window + MCP server ($HOME/spider-venv)
./run_spider.sh --no-mcp        # window only
./run_spider.sh --mcp-port N
```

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
daemon thread), started by `main(mcp_port=8765)`; registered in
`opencode.jsonc` as remote server "spider". Tools: `get_game`,
`move_cards(src_column, dst_column, count=0)` (0 = whole pickable run),
`deal_stock`, `undo`, `new_game`.

- Threading: game state is touched ONLY on the pygame main thread —
  tool handlers enqueue a `_Command`, `bridge.process_commands()` runs
  it next frame (5 s timeout). Illegal moves raise `ToolError`
  (`mcp.server.mcpserver.exceptions`); other exceptions get a generic
  message.
- SDK: `mcp` 2.3.0 (v2 API: `MCPServer`, not FastMCP; result attrs are
  snake_case).

## Solver (`solver/`)

Fair-play MCP solver — see `solver/README.md`. Only visible info is
used (face-up ranks, hidden-card counts, deals left, completed sets);
never reads hidden ranks or stock contents, never uses `undo`.
`solve_fair_live.py` drives the running window, `fair_solver.py` is the
planner (also plays headless batch games), `spider_mcp.py` is a raw
JSON-RPC/HTTP client that redacts hidden ranks.

## Tests

Outside the repo: `/tmp/opencode/test_drag.py` (9 tests: drag, double
click, deal+undo, completed set, resize invariants, MCP bridge
call/error/timeout, MCP-over-HTTP round trip) and
`/tmp/opencode/mcp_live_check.py`.

```sh
SDL_VIDEODRIVER=dummy PYTHONPATH=/home/kari/projects/sp_test \
  spider-venv/bin/python /tmp/opencode/test_drag.py   # -> ALL TESTS PASSED
```

## Gotchas

- Tests import module globals — keep `WIDTH, HEIGHT, COL_X, COL_TOP,
  CARD_W, CARD_H, SET_*`, `anims`, `_make_fonts`, and the
  `draw(screen, game, drag)` signature unchanged.
- Do not "fix" existing layout quirks: set-slot spacing, overlap
  tolerance in `find_card_at`, y-shift in `_finish_set`, `COL_BOTTOM`
  gating only hit-testing.
- cairosvg renders via a temp PNG (`tempfile.mkstemp`, delete after).
