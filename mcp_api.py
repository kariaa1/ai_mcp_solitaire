"""MCP API for the Spider Solitaire game.

Exposes a Model Context Protocol server (Streamable HTTP, localhost only)
so an MCP client can read the board, move cards, deal from the stock,
undo and start a new game.

Game state is only touched on the pygame main thread: tool handlers
enqueue a command and block on an Event; the main loop runs queued
commands via GameBridge.process_commands() once per frame.  This keeps
the game logic free of locks and races with the draw loop.

Start-up: mcp_api.start_server(bridge, port) launches uvicorn in a
daemon thread and returns the uvicorn Server (set .should_exit = True to
shut it down cleanly).
"""

import queue
import threading

RANK_NAMES = {1: "A", 11: "J", 12: "Q", 13: "K"}


def rank_label(rank):
    return RANK_NAMES.get(rank, str(rank))


def snapshot(game):
    """Full board state as plain JSON-able data (run on the main thread)."""
    return {
        "columns": [[{"rank": c.rank, "label": rank_label(c.rank),
                      "face_up": c.face_up} for c in col]
                    for col in game.table],
        "stock": len(game.stock),
        "deals_left": len(game.stock) // 10,
        "completed": game.completed,
        "score": game.score,
        "moves": game.moves,
        "seconds": game.elapsed_ms() // 1000,
        "won": game.completed == 8,
    }


def summary(game):
    """Compact result fields to return after an action."""
    return {"score": game.score, "moves": game.moves,
            "completed": game.completed, "stock": len(game.stock),
            "won": game.completed == 8}


class GameCommandError(RuntimeError):
    """A game action failed, or the game did not answer in time."""


class _Command:
    __slots__ = ("fn", "event", "result", "error")

    def __init__(self, fn):
        self.fn = fn
        self.event = threading.Event()
        self.result = None
        self.error = None

    def run(self):
        try:
            self.result = self.fn()
        except Exception as exc:            # surfaced to the MCP client
            self.error = str(exc) or type(exc).__name__
        self.event.set()


class GameBridge:
    """Serialises MCP tool calls onto the game's main thread."""

    def __init__(self, game, timeout=5.0):
        self.game = game
        self.timeout = timeout
        self._queue = queue.Queue()

    def call(self, fn):
        """Run fn() on the game main thread and return its result.

        Raises GameCommandError if the action failed or the game never
        processed the command.
        """
        cmd = _Command(fn)
        self._queue.put(cmd)
        if not cmd.event.wait(self.timeout):
            raise GameCommandError(
                "game is not responding (is its window open?)")
        if cmd.error:
            raise GameCommandError(cmd.error)
        return cmd.result

    def process_commands(self):
        """Run all queued commands; call from the game main loop."""
        n = 0
        while True:
            try:
                cmd = self._queue.get_nowait()
            except queue.Empty:
                break
            cmd.run()
            n += 1
        return n


INSTRUCTIONS = (
    "Spider Solitaire (one suit). Columns are 0-9, left to right; each "
    "column's cards are listed top (deepest) to bottom (topmost). Ranks "
    "1..13 = A..K. Move a descending run onto a card exactly one rank "
    "higher or onto an empty column: move_cards(src_column, dst_column) "
    "moves the whole pickable run at the bottom of src (pass count to "
    "move fewer). Complete K..A runs to win; deal_stock() deals one card "
    "to every column (illegal while a column is empty); undo() reverts "
    "the last move or deal."
)


def start_server(bridge, port=8765):
    """Start the MCP Streamable-HTTP server on 127.0.0.1:port.

    Returns the uvicorn Server instance; set .should_exit = True to stop.
    """
    import logging

    import uvicorn
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError

    for name in ("mcp", "httpx2", "httpcore2"):   # keep the game console clean
        logging.getLogger(name).setLevel(logging.WARNING)

    def run(fn):
        """bridge.call, with failures reported as MCP tool errors."""
        try:
            return bridge.call(fn)
        except GameCommandError as exc:
            raise ToolError(str(exc)) from None

    server = MCPServer("spider-solitaire", instructions=INSTRUCTIONS)

    @server.tool()
    def get_game() -> dict:
        """Read the whole board: every column (top to bottom), stock,
        completed sets, score, moves and elapsed seconds."""
        return run(lambda: snapshot(bridge.game))

    @server.tool()
    def move_cards(src_column: int, dst_column: int, count: int = 0) -> dict:
        """Move the bottom `count` cards of src_column onto dst_column
        (count 0 = the whole pickable run at the bottom).  Errors if the
        move is illegal."""
        return run(lambda: _move(bridge.game, src_column,
                                 dst_column, count))

    @server.tool()
    def deal_stock() -> dict:
        """Deal one card to every column from the stock (5 deals total).
        Not allowed while any column is empty."""
        return run(lambda: _deal(bridge.game))

    @server.tool()
    def undo() -> dict:
        """Move back the latest move or deal."""
        return run(lambda: {"ok": bridge.game.undo(),
                            **summary(bridge.game)})

    @server.tool()
    def new_game() -> dict:
        """Start a fresh shuffled game."""
        def action():
            bridge.game.new_game()
            return snapshot(bridge.game)
        return run(action)

    @server.tool()
    def show_hint(src_column: int, dst_column: int, count: int = 0) -> dict:
        """Highlight a planned move on the board with gold outlines (the
        source run and the destination column) so a human can watch the
        solver's thinking.  count 0 = the whole pickable run.  Cosmetic
        only -- it does not change the game state."""
        def action():
            game = bridge.game
            for c in (src_column, dst_column):
                if not 0 <= c < 10:
                    raise ValueError(f"column {c} out of range 0..9")
            cards = game.table[src_column]
            n = count or (_run_len(cards) if cards else 0)
            if not cards or not 1 <= n <= len(cards):
                raise ValueError(f"count {n} out of range 1..{len(cards)}")
            game.hint = {"src": src_column, "dst": dst_column, "count": n}
            return {"ok": True, **game.hint}
        return run(action)

    @server.tool()
    def show_deal_hint() -> dict:
        """Highlight the stock pile as the solver's next planned action
        (deal).  Cosmetic only."""
        def action():
            bridge.game.hint = {"deal": True}
            return {"ok": True}
        return run(action)

    @server.tool()
    def clear_hint() -> dict:
        """Remove any highlighted solver hint from the board."""
        def action():
            bridge.game.hint = None
            return {"ok": True}
        return run(action)

    app = server.streamable_http_app(json_response=True, stateless_http=True)
    uv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port,
                                       log_level="warning"))
    threading.Thread(target=uv.run, daemon=True, name="spider-mcp").start()
    return uv


def _move(game, src, dst, count):
    for c in (src, dst):
        if not 0 <= c < 10:
            raise ValueError(f"column {c} out of range 0..9")
    if src == dst:
        raise ValueError("src and dst column are the same")
    cards = game.table[src]
    if not cards:
        raise ValueError(f"column {src} is empty")
    n = count or _run_len(cards)
    if not 1 <= n <= len(cards):
        raise ValueError(f"count {n} out of range 1..{len(cards)}")
    idx = len(cards) - n
    if not game.can_pick(src, idx):
        raise ValueError(
            f"cards from position {idx} down in column {src} are not a "
            "pickable face-up descending run")
    if not game.can_drop(dst, cards[idx].rank):
        top = game.table[dst][-1].rank if game.table[dst] else None
        raise ValueError(
            f"cannot drop rank {cards[idx].rank} onto column {dst} "
            f"(top rank {top}); need rank {cards[idx].rank + 1} or empty")
    ok = game.move(src, idx, dst)
    return {"ok": ok, "moved": n, "from": src, "to": dst,
            **summary(game)}


def _run_len(cards):
    """Length of the pickable run at the bottom of a column."""
    n = 1
    while (len(cards) > n and cards[-n - 1].face_up
           and cards[-n - 1].rank == cards[-n].rank + 1):
        n += 1
    return n


def _deal(game):
    if not game.stock:
        raise ValueError("no deals left")
    if any(not col for col in game.table):
        raise ValueError("cannot deal while a column is empty")
    game.deal_stock()
    return {"ok": True, **summary(game)}
