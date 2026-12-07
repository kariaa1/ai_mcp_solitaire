"""Record human play for later AI imitation / solver search.

A :class:`Recorder` appends one JSON object per line (JSON Lines) to a
record file.  Every game is an *episode*: it opens with a ``game_start``
event carrying the full initial deal, is followed by ``move`` / ``deal``
/ ``undo`` events as the player acts, and closes with a ``game_end``
event whose ``result`` is ``"won"`` (all 8 sets completed) or
``"failed"`` (the game was restarted or quit before it was won -- the
"started again in the middle" case, which is described as failed).

Because the file is append-only and each line carries an ``episode`` id,
many games can be recorded across many sessions and still be grouped
back into whole games later.  A consumer reconstructs one game by:

1. reading its ``game_start`` (the initial ``table`` + ``stock``),
2. replaying the ``move`` / ``deal`` events in order (``undo`` events
   mark a rewind -- truncate the episode at the last ``undo`` for a
   clean, never-undone line),
3. reading the ``game_end`` ``result``.

Line format (all lines also carry ``"ts"``: unix time of the event)::

    {"type": "meta", "version": 1, "game": "spider-solitaire-1suit"}
    {"type": "game_start", "episode": 1, "table": [[[rank, face_up], ...] x10],
     "stock": [rank, ...], "deals_left": 5}
    {"type": "move", "episode": 1, "n": 3, "src": 2, "idx": 5, "dst": 1}
    {"type": "deal", "episode": 1, "n": 4, "deals_left": 4}
    {"type": "undo", "episode": 1, "n": 5}
    {"type": "game_end", "episode": 1, "result": "won", "moves": 120,
     "seconds": 45}

``table`` is the 10 columns, each a list of ``[rank, face_up]`` pairs
(top of the column first, exactly as the game stores it).  ``stock`` is
the remaining deck in list order; a deal pops from the END of it.
``rank`` is 1..13 (A..K); one suit, so the rank is the whole identity.

The recorder is driven by the game (``spider_solitaire.Game`` calls
:meth:`on_new_game` / :meth:`on_move` / :meth:`on_deal` /
:meth:`on_undo` / :meth:`on_win`), so it captures moves from mouse,
keyboard, buttons AND the MCP API alike.
"""

import json
import os
import time


class Recorder:
    """Appends game events to a JSON Lines file.

    Parameters
    ----------
    path:
        File to append to.  Created if missing; a ``meta`` header line
        is written once, only when the file is new/empty.
    game_name:
        Label stored in the ``meta`` header.
    """

    def __init__(self, path, game_name="spider-solitaire-1suit"):
        self.path = path
        self.game_name = game_name
        self.episode = 0        # id of the episode currently open
        self._open = False      # is an episode open (not yet ended)?
        self._won = False       # has the open episode been won?
        self.move_n = 0         # move counter inside the open episode
        self.error = None       # set if a write failed (recording stops)
        new = not os.path.exists(path) or os.path.getsize(path) == 0
        self.fh = open(path, "a", encoding="utf-8")
        if new:
            self._write({"type": "meta", "version": 1, "game": game_name})
        else:
            self._resume()

    def _resume(self):
        """Continue a record file written by earlier sessions.

        Scans the existing lines so episode ids keep counting up instead
        of colliding with the previous session's, and closes any episode
        left open by a crashed/killed session as "failed" (append-only:
        we cannot edit those lines, we can only append the ending).
        """
        max_ep = 0
        open_eps = []
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        ev = json.loads(line)
                    except ValueError:
                        continue        # torn last line: ignore it
                    ep = ev.get("episode")
                    if not isinstance(ep, int):
                        continue
                    max_ep = max(max_ep, ep)
                    if ev["type"] == "game_start":
                        open_eps.append(ep)
                    elif ev["type"] == "game_end" and ep in open_eps:
                        open_eps.remove(ep)
        except OSError:
            return
        self.episode = max_ep
        for ep in open_eps:
            self._write({"type": "game_end", "episode": ep,
                         "result": "failed"})

    # ------------------------------------------------------------- low level
    def _write(self, obj):
        if self.error is not None:
            return                       # already broken; stay quiet
        obj["ts"] = round(time.time(), 3)
        try:
            self.fh.write(json.dumps(obj, separators=(",", ":")) + "\n")
            self.fh.flush()
        except OSError as exc:
            self.error = str(exc)        # surface it, then stop recording
            print(f"recorder: write failed ({exc}); recording stopped",
                  flush=True)

    # ------------------------------------------------------------- game hooks
    def on_new_game(self, initial, deals_left=5):
        """Open a new episode; any previous unfinished one is 'failed'."""
        if self._open and not self._won:
            self._end("failed")
        self.episode += 1
        self._open = True
        self._won = False
        self.move_n = 0
        self._write({"type": "game_start", "episode": self.episode,
                     "table": initial["table"], "stock": initial["stock"],
                     "deals_left": deals_left})

    def on_move(self, src, idx, dst):
        if not self._open:
            return
        self.move_n += 1
        self._write({"type": "move", "episode": self.episode,
                     "n": self.move_n, "src": src, "idx": idx, "dst": dst})

    def on_deal(self, deals_left):
        if not self._open:
            return
        self._write({"type": "deal", "episode": self.episode,
                     "n": self.move_n, "deals_left": deals_left})

    def on_undo(self):
        if not self._open:
            return
        self._write({"type": "undo", "episode": self.episode,
                     "n": self.move_n})

    def on_win(self, moves, seconds):
        """Close the open episode as won (called once, when sets hit 8)."""
        if self._open and not self._won:
            self._won = True
            self._end("won", moves=moves, seconds=seconds)

    # ------------------------------------------------------------- internals
    def _end(self, result, moves=None, seconds=None):
        ev = {"type": "game_end", "episode": self.episode, "result": result}
        if moves is not None:
            ev["moves"] = moves
        if seconds is not None:
            ev["seconds"] = seconds
        self._write(ev)
        self._open = False

    def close(self):
        """End the session: an episode still open is 'failed' (unfinished)."""
        if self._open and not self._won:
            self._end("failed", moves=self.move_n)
        try:
            self.fh.close()
        except OSError:
            pass