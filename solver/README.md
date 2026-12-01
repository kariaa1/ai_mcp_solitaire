# Spider Solitaire MCP solver

Fair-play solver for the one-suit Spider game exposed by the MCP API
(`http://127.0.0.1:8765/mcp`).  It only uses information a human player
can see: face-up ranks, the count of face-down cards per column, the
number of deals left and completed sets.  Hidden ranks are never read,
the stock is never peeked at and `undo` is never used.

## Files

- `solve_fair_live.py` — drives the **running game window** over MCP:
  starts a new game, plans one safe phase at a time (stopping at the
  first reveal or deal), executes the plan and re-plans.  Prints
  `FAIR WIN` / `FAIR LOSS`.
- `fair_solver.py` — the planner itself (visible-state search over
  non-revealing moves + heuristic scoring).  Run standalone it plays
  `n` headless games against the `spider_solitaire` model:
  `python fair_solver.py [games] [node_limit]`.
- `spider_mcp.py` — minimal raw JSON-RPC/HTTP MCP client; `get_game()`
  redacts every face-down card's rank/label so callers cannot peek.

## Run (game window must be running)

```sh
cd <project dir>            # so spider_solitaire / model imports resolve
./run_spider.sh &           # starts the game + MCP server
spider-venv/bin/python -u solver/solve_fair_live.py
```

`MOVE_DELAY` at the top of `solve_fair_live.py` paces the moves so the
play is watchable in the window (0.0 = as fast as possible).
