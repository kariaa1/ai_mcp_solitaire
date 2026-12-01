"""Minimal MCP client for the Spider Solitaire game (fair-play wrapper).

Hidden cards are stripped of their rank before anything can see them:
`get_game` returns rank=None for face-down cards, so neither this module
nor any solver built on it can peek at the shuffled deck.
"""
import json
import urllib.request

URL = "http://127.0.0.1:8765/mcp"
_ID = [0]


def _rpc(method, params=None):
    _ID[0] += 1
    body = json.dumps({"jsonrpc": "2.0", "id": _ID[0],
                       "method": method, "params": params or {}}).encode()
    req = urllib.request.Request(
        URL, data=body,
        headers={"Content-Type": "application/json",
                 "Accept": "application/json, text/event-stream"})
    with urllib.request.urlopen(req, timeout=15) as r:
        raw = r.read().decode()
    data = json.loads(raw)
    if "error" in data:
        raise RuntimeError(data["error"])
    return data["result"]


def call_tool(name, **args):
    res = _rpc("tools/call", {"name": name, "arguments": args})
    text = "".join(part.get("text", "") for part in res.get("content", []))
    if res.get("isError"):
        raise RuntimeError(text or "tool error")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def get_game():
    """Full snapshot with every face-down rank redacted."""
    g = call_tool("get_game")
    for col in g["columns"]:
        for card in col:
            if not card["face_up"]:
                card["rank"] = None
                card["label"] = None
    return g


def move(src, dst, count=0):
    return call_tool("move_cards", src_column=src, dst_column=dst, count=count)


def deal():
    return call_tool("deal_stock")


def undo():
    return call_tool("undo")


def new_game():
    return call_tool("new_game")


def pretty(g):
    """Compact board view; hidden cards shown as '??'."""
    lines = []
    for i, col in enumerate(g["columns"]):
        cards = " ".join(c["label"] if c["face_up"] else "??" for c in col)
        lines.append(f"{i}: {cards}")
    lines.append(f"stock={g['stock']} deals_left={g['deals_left']} "
                 f"completed={g['completed']} score={g['score']} "
                 f"moves={g['moves']} won={g['won']}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(pretty(get_game()))
