"""Play the live Spider Solitaire game in fair mode.

Only face-up cards, hidden-card counts and the number of deals are read
from the MCP snapshot.  The stock is never peeked at and undo is never
used.  Every phase plans a safe sequence of moves and stops at the first
reveal or deal, then observes the new cards and re-plans.
"""

import asyncio
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fair_solver as F

URL = "http://127.0.0.1:8765/mcp"
MOVE_DELAY = 0.0          # no delay


async def call(session, name, args=None):
    res = await session.call_tool(name, args or {})
    if res.is_error:
        raise RuntimeError(f"{name}: {res.content[0].text}")
    return json.loads(res.content[0].text)


async def run():
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async with streamable_http_client(URL) as streams:
        async with ClientSession(streams[0], streams[1]) as s:
            await s.initialize()
            snap = await call(s, "new_game")
            print("fair game started "
                  f"(score {snap['score']}, stock {snap['stock']})")

            planner = F.FairPlanner(node_limit=30000)
            seen = set()
            phases = 0
            while not snap["won"]:
                phases += 1
                if phases > 500:
                    print("phase limit reached")
                    return False

                vis = F.visible_from_snapshot(snap)
                hidden = sum(h for h, ups in vis[0])
                board_cards = hidden + sum(len(ups) for h, ups in vis[0])
                if snap["deals_left"] > 0 and board_cards < 10:
                    print(f"phase {phases:3d}: dead position — only "
                          f"{board_cards} cards on the board, cannot deal")
                    return False
                print(f"phase {phases:3d}: completed={snap['completed']} "
                      f"hidden={hidden:2d} deals={snap['deals_left']}",
                      end="", flush=True)

                if vis in seen:
                    moves = F.legal_moves(vis)
                    if not moves:
                        print("  stuck")
                        return False
                    mv = random.choice(moves)
                    plan = [mv]
                    print(f"  repeat -> random {mv}")
                else:
                    seen.add(vis)
                    plan = planner.plan(vis)
                    print(f"  nodes={planner.nodes} "
                          f"plan={len(plan) if plan else 0}")
                if not plan:
                    print("  no plan")
                    return False

                failed = False
                for mv in plan:
                    await asyncio.sleep(MOVE_DELAY)
                    try:
                        if mv == F.DEAL:
                            print("    deal")
                            out = await call(s, "deal_stock")
                        else:
                            _, src, dst, n = mv
                            print(f"    move {src} -> {dst} x{n}")
                            out = await call(s, "move_cards",
                                             {"src_column": src,
                                              "dst_column": dst, "count": n})
                    except RuntimeError as exc:
                        print(f"    move failed: {exc}")
                        failed = True
                        break
                    if out.get("won"):
                        break
                snap = await call(s, "get_game")
                if failed and not snap["won"]:
                    continue        # board changed unexpectedly; re-plan

            print("FINAL:", {k: snap[k] for k in
                             ("completed", "score", "moves", "won")})
            return snap["won"]


def main():
    ok = asyncio.run(run())
    print("FAIR WIN" if ok else "FAIR LOSS")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
