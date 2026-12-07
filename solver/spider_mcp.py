"""Minimal MCP client for the Spider Solitaire game (stdlib only).

Talks Streamable-HTTP JSON-RPC to http://127.0.0.1:PORT/mcp (the server
runs stateless with json_response=True, so plain POSTs work).

Fair play by construction: this client wraps get_game, move_cards,
deal_stock and new_game only.  The game's MCP API also offers undo(),
but a fair solver must never use it, so it is deliberately NOT wrapped
here -- there is no way for the solver to reach the back button.
"""

import json
import urllib.request


class MCPError(RuntimeError):
    """The server returned a JSON-RPC error or a failed tool call."""


class SpiderMCP:
    def __init__(self, url="http://127.0.0.1:8765/mcp", timeout=30):
        self.url = url
        self.timeout = timeout
        self._id = 0
        self._initialized = False

    # ------------------------------------------------------------ transport
    def _post(self, payload):
        req = urllib.request.Request(
            self.url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Accept": "application/json, text/event-stream"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            body = resp.read().decode("utf-8")
        if not body.strip():
            return None                      # notifications -> 202, no body
        if body.lstrip().startswith("{"):
            return json.loads(body)
        # SSE framing ("event: ...\ndata: {...}") -- take the last data line
        data = [ln[5:].strip() for ln in body.splitlines()
                if ln.startswith("data:")]
        return json.loads(data[-1]) if data else None

    def _request(self, method, params=None):
        self._id += 1
        msg = {"jsonrpc": "2.0", "id": self._id, "method": method}
        if params is not None:
            msg["params"] = params
        reply = self._post(msg)
        if reply is None:
            raise MCPError(f"no response to {method}")
        if "error" in reply:
            raise MCPError(f"{method}: {reply['error']}")
        return reply["result"]

    def connect(self):
        """MCP handshake (initialize + initialized notification)."""
        self._request("initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "spider-solver", "version": "1.0"}})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self._initialized = True

    def call(self, tool, **args):
        """Call a tool and return its decoded JSON result dict."""
        if not self._initialized:
            self.connect()
        result = self._request("tools/call",
                               {"name": tool, "arguments": args})
        if result.get("isError"):
            text = "".join(c.get("text", "") for c in result.get("content", []))
            raise MCPError(f"{tool} failed: {text}")
        for content in result.get("content", []):
            if content.get("type") == "text":
                try:
                    return json.loads(content["text"])
                except json.JSONDecodeError:
                    return {"text": content["text"]}
        return {}

    # ------------------------------------------------------- game tools
    def get_game(self):
        """Full board snapshot (columns, stock, completed, score, won)."""
        return self.call("get_game")

    def move_cards(self, src, dst, count=0):
        """Move the bottom `count` cards of src onto dst (0 = whole run)."""
        return self.call("move_cards", src_column=src, dst_column=dst,
                         count=count)

    def deal_stock(self):
        """Deal one card to every column (illegal while a column is empty)."""
        return self.call("deal_stock")

    def new_game(self):
        """Start a fresh shuffled game."""
        return self.call("new_game")

    # ------------------------------------------------- cosmetic hints
    # (safe for fair play: they only draw outlines, never touch state)
    def show_hint(self, src, dst, count=0):
        """Highlight a planned move on the board (gold outlines)."""
        return self.call("show_hint", src_column=src, dst_column=dst,
                         count=count)

    def show_deal_hint(self):
        """Highlight the stock as the next planned action."""
        return self.call("show_deal_hint")

    def clear_hint(self):
        """Remove the highlighted hint."""
        return self.call("clear_hint")