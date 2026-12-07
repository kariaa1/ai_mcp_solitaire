"""Spider Solitaire (one suit) - simple pygame version, mouse playable.

How to play
  Drag            Press a face-up card that is the TOP of a descending run
                  (e.g. Q-J-10 down to the column's bottom) and drag it to a
                  destination column.  A card may be placed on a card exactly
                  one rank higher, or on an empty column.  Release to drop;
                  releasing over an invalid column puts the cards back.
  Double click    Auto-move the card to a valid column.
  Right click     Cancel an in-progress drag.
  Stock / D       Deal one card to every column (5 deals total).
                  Not allowed while any column is empty.
  U / button      Move back the latest move (repeatable; the timer keeps
                  running).
  N / button      New game.   ESC  Quit.

Score: starts at 500, -1 per move, +100 per completed King..Ace sequence.
Complete all 8 sequences to win.

MCP API: while the game runs it also serves a Model Context Protocol
server (Streamable HTTP, http://127.0.0.1:8765/mcp) so an MCP client can
read the board, move cards, deal from the stock, undo and start a new
game.  --no-mcp disables it, --mcp-port N changes the port.  See
mcp_api.py.

Recording:  --record [PATH] appends every game (start, moves, deals,
undos, win/abandon) to a JSON Lines file (default record.jsonl) so the
play can later be used to teach / evaluate an AI solver.  A game that is
restarted before it is won is recorded as "failed".  See recorder.py.

Card art: SVG-cards 4.0.0 by htdebeer (https://github.com/htdebeer/SVG-cards),
LGPL-2.1 -- see cards/LICENSE.
"""

import copy
import os
import random
import sys
import tempfile

import cairosvg
import pygame

import mcp_api
from recorder import Recorder

# ------------------------------------------------------------ layout
WIDTH, HEIGHT = 1800, 1000
MIN_W, MIN_H = 720, 420              # smallest allowed window
BASE_W, BASE_H = 1800, 1000          # size the layout was designed for

BG = (28, 84, 58)                    # felt green
GOLD = (255, 205, 70)
WHITE = (245, 245, 245)


def compute_layout():
    """Derive every layout constant from the current WIDTH/HEIGHT.

    At 1800x1000 (SCALE == 1) this reproduces the original fixed values
    exactly.
    """
    global SCALE, MARGIN, COL_TOP, CARD_W, CARD_H, COL_STEP, COL_X
    global DOWN_STEP, UP_STEP, COL_BOTTOM, STOCK_RECT
    global SET_X0, SET_Y, SET_W, SET_H, SET_GAP, SLOT_H, NEW_BTN, UNDO_BTN
    SCALE = min(WIDTH / BASE_W, HEIGHT / BASE_H)
    MARGIN = max(8, round(24 * SCALE))
    COL_TOP = max(60, round(80 * SCALE))
    CARD_W = max(60, round(168 * SCALE))
    CARD_H = max(83, round(232 * SCALE))
    COL_STEP = max(CARD_W + 2, round(176 * SCALE))
    fit = (WIDTH - 2 * MARGIN - CARD_W) // 9      # keep 10 columns on screen
    COL_STEP = max(CARD_W + 2, min(COL_STEP, fit))
    COL_X = [MARGIN + i * COL_STEP for i in range(10)]
    DOWN_STEP = max(8, round(24 * SCALE))
    UP_STEP = max(16, round(48 * SCALE))          # vertical overlap of stacks
    COL_BOTTOM = HEIGHT - max(150, round(252 * SCALE))
    STOCK_RECT = pygame.Rect(WIDTH - MARGIN - CARD_W,
                             HEIGHT - 12 - CARD_H, CARD_W, CARD_H)
    SET_W = max(44, round(104 * SCALE))
    SET_H = max(60, round(144 * SCALE))
    SET_GAP = max(SET_W + 3, round(107 * SCALE))
    SET_X0 = MARGIN
    SET_Y = HEIGHT - max(8, round(12 * SCALE)) - SET_H
    SLOT_H = max(60, round(160 * SCALE))
    NEW_BTN = pygame.Rect(WIDTH - 150, 14, 130, 30)
    UNDO_BTN = pygame.Rect(WIDTH - 290, 14, 130, 30)


compute_layout()


def _px(n):
    """Scale a small pixel offset from the 1800x1000 design."""
    return max(1, round(n * SCALE))

CARDS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cards")
CARD_FILE = {
    1: "spade_1.svg", 2: "spade_2.svg", 3: "spade_3.svg", 4: "spade_4.svg",
    5: "spade_5.svg", 6: "spade_6.svg", 7: "spade_7.svg", 8: "spade_8.svg",
    9: "spade_9.svg", 10: "spade_10.svg", 11: "spade_jack.svg",
    12: "spade_queen.svg", 13: "spade_king.svg",
}
BACK_FILE = "back.svg"

card_faces = {}                      # rank -> card surface
card_back = None
set_king = None
_rendered_size = None
_svg_cache = {}                      # (path, w, h) -> surface


def _render_svg(path, w, h):
    """Render an SVG file to a (w, h) surface (cached per path and size)."""
    key = (path, w, h)
    surf = _svg_cache.get(key)
    if surf is not None:
        return surf
    fd, tmp = tempfile.mkstemp(prefix="spider_svg_", suffix=".png")
    os.close(fd)
    try:
        cairosvg.svg2png(url=path, write_to=tmp, output_width=w)
        img = pygame.image.load(tmp)
        surf = pygame.transform.smoothscale(img.convert_alpha(), (w, h))
    finally:
        os.remove(tmp)
    _svg_cache[key] = surf
    return surf


def load_cards():
    """Render the card art for the current size (cheap when unchanged)."""
    global card_back, set_king, _rendered_size
    size = (CARD_W, CARD_H, SET_W, SET_H)
    if _rendered_size == size:
        return
    card_faces.clear()
    for rank, name in CARD_FILE.items():
        card_faces[rank] = _render_svg(os.path.join(CARDS_DIR, name),
                                       CARD_W, CARD_H)
    card_back = _render_svg(os.path.join(CARDS_DIR, BACK_FILE),
                            CARD_W, CARD_H)
    set_king = _render_svg(os.path.join(CARDS_DIR, CARD_FILE[13]),
                           SET_W, SET_H)
    _rendered_size = size


# ------------------------------------------------------------ model
class Card:
    __slots__ = ("rank", "face_up")

    def __init__(self, rank):
        self.rank = rank             # 1 (Ace) .. 13 (King)
        self.face_up = False


class Game:
    """All game state and rules."""

    def __init__(self):
        self.table = []              # 10 columns, each a list of Card
        self.stock = []              # ranks not yet dealt
        self.completed = 0           # finished K..A sequences
        self.score = 500
        self.moves = 0
        self.message = ""
        self.msg_until = 0
        self.start_ms = pygame.time.get_ticks()
        self.end_ms = None
        self.undo_stack = []
        self.hint = None          # solver-planned move to highlight
        self.recorder = None      # recorder.Recorder or None (see --record)

    # ------------------------------------------------ undo
    def push_undo(self):
        self.undo_stack.append({
            "table": copy.deepcopy(self.table),
            "stock": list(self.stock),
            "completed": self.completed,
            "score": self.score,
            "moves": self.moves,
        })

    def undo(self):
        """Restore the state before the latest move/deal; timer untouched."""
        if not self.undo_stack:
            self.set_msg("Nothing to move back.")
            return False
        s = self.undo_stack.pop()
        self.table = s["table"]
        self.stock = s["stock"]
        self.completed = s["completed"]
        self.score = s["score"]
        self.moves = s["moves"]
        if self.completed < 8:
            self.end_ms = None
        anims.clear()
        if self.recorder is not None:
            self.recorder.on_undo()
        return True

    # ------------------------------------------------ setup
    def _record_snapshot(self):
        """Initial deal as plain data for the recorder (see recorder.py)."""
        return {
            "table": [[[c.rank, c.face_up] for c in col]
                      for col in self.table],
            "stock": list(self.stock),
        }

    def new_game(self):
        deck = [r for r in range(1, 14) for _ in range(8)]   # 104 cards
        random.shuffle(deck)
        self.table = [[] for _ in range(10)]
        idx = 0
        for c in range(10):
            for _ in range(6 if c < 4 else 5):
                self.table[c].append(Card(deck[idx]))
                idx += 1
            self.table[c][-1].face_up = True
        self.stock = deck[idx:]
        self.completed = 0
        self.score = 500
        self.moves = 0
        self.message = ""
        self.start_ms = pygame.time.get_ticks()
        self.end_ms = None
        self.undo_stack = []
        # solver hint: None, {"src", "dst", "count"} (move) or
        # {"deal": True} -- drawn as gold outlines, purely cosmetic
        self.hint = None
        anims.clear()
        if self.recorder is not None:
            # a game already in progress (not won) is closed as "failed"
            self.recorder.on_new_game(self._record_snapshot(),
                                      deals_left=len(self.stock) // 10)

    # ------------------------------------------------ rules
    def can_pick(self, col, idx):
        """True if cards[idx:] form a descending run of consecutive ranks."""
        cards = self.table[col]
        if idx >= len(cards) or not cards[idx].face_up:
            return False
        return all(cards[i].rank == cards[i + 1].rank + 1
                   for i in range(idx, len(cards) - 1))

    def can_drop(self, dst, top_rank):
        col = self.table[dst]
        return (not col) or col[-1].rank == top_rank + 1

    def move(self, src, idx, dst):
        cards = self.table[src]
        if not self.can_pick(src, idx) or not self.can_drop(dst, cards[idx].rank):
            return False
        self.push_undo()
        moving = cards[idx:]
        del cards[idx:]
        self.table[dst].extend(moving)
        if cards and not cards[-1].face_up:
            cards[-1].face_up = True          # flip the newly exposed card
        self.moves += 1
        self.score -= 1
        if self.recorder is not None:
            self.recorder.on_move(src, idx, dst)
        self.check_sets()
        return True

    def check_sets(self):
        for c in range(10):
            while (len(self.table[c]) >= 13 and
                   all(self.table[c][-13 + i].rank == 13 - i
                       for i in range(13))):
                done = self.table[c][-13:]
                ys = card_ys(self.table[c])
                slot_x = SET_X0 + self.completed * SET_GAP
                for i, card in enumerate(done):
                    add_anim(card, COL_X[c], ys[-13 + i], slot_x, SET_Y,
                             delay=(12 - i) * 40, dur=500, shrink=True)
                del self.table[c][-13:]
                if self.table[c] and not self.table[c][-1].face_up:
                    self.table[c][-1].face_up = True
                self.completed += 1
                self.score += 100
        if self.completed == 8:
            self.end_ms = pygame.time.get_ticks()
            self.set_msg("You win! Press N for a new game.", 10 ** 9)
            if self.recorder is not None:
                # guarded inside the recorder: recorded exactly once
                self.recorder.on_win(self.moves, self.elapsed_ms() // 1000)

    def elapsed_ms(self):
        return (self.end_ms or pygame.time.get_ticks()) - self.start_ms

    def deal_stock(self):
        if not self.stock:
            self.set_msg("No deals left.")
            return
        if any(not col for col in self.table):
            self.set_msg("Cannot deal while a column is empty.")
            return
        self.push_undo()
        for c in range(10):
            card = Card(self.stock.pop())
            card.face_up = True
            self.table[c].append(card)
            add_anim(card, STOCK_RECT.x, STOCK_RECT.y, COL_X[c],
                     card_ys(self.table[c])[-1], delay=c * 70, dur=450)
        if self.recorder is not None:
            self.recorder.on_deal(len(self.stock) // 10)
        self.check_sets()

    def auto_dest(self, src, rank):
        """Destination for a double-click: prefer non-empty columns."""
        valid = [c for c in range(10) if c != src and self.can_drop(c, rank)]
        non_empty = [c for c in valid if self.table[c]]
        if not non_empty and not valid:
            return None
        return (non_empty or valid)[0]

    def set_msg(self, text, ms=1600):
        self.message = text
        self.msg_until = pygame.time.get_ticks() + ms


# ------------------------------------------------------------ geometry
def card_ys(cards):
    ys, y = [], COL_TOP
    for card in cards:
        ys.append(y)
        y += DOWN_STEP if not card.face_up else UP_STEP
    return ys


# ------------------------------------------------------------ animation
anims = []                          # cards in flight (purely visual)


def add_anim(card, x0, y0, x1, y1, delay=0, dur=450, shrink=False):
    """Animate card from (x0, y0) to (x1, y1); replaces any anim of it."""
    for a in anims[:]:
        if a["card"] is card:
            anims.remove(a)
    anims.append({"card": card, "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                  "t0": pygame.time.get_ticks() + delay, "dur": dur,
                  "shrink": shrink})


def column_at(pos):
    x, y = pos
    if not (COL_TOP - 10 <= y < COL_BOTTOM):
        return None
    for c in range(10):
        if COL_X[c] - 6 <= x < COL_X[c] + CARD_W + 6:
            return c
    return None


def find_card_at(game, pos):
    """Topmost face-up card under the pointer -> (col, index) or None."""
    x, y = pos
    for c in range(10):
        if not (COL_X[c] <= x < COL_X[c] + CARD_W):
            continue
        cards = game.table[c]
        ys = card_ys(cards)
        for i in range(len(cards) - 1, -1, -1):
            if not cards[i].face_up:
                break
            top = ys[i]
            bottom = ys[i + 1] if i + 1 < len(cards) else top + CARD_H
            if top <= y < bottom + 4:
                return (c, i)
    return None


# ------------------------------------------------------------ input
def start_drag(game, pos):
    """Begin dragging the run under the pointer; returns a drag dict or None."""
    hit = find_card_at(game, pos)
    if not hit:
        return None
    if not game.can_pick(hit[0], hit[1]):
        game.set_msg("Only the top of a descending run can be moved.")
        return None
    c, i = hit
    ys = card_ys(game.table[c])
    return {"col": c, "idx": i,
            "off": (pos[0] - COL_X[c], pos[1] - ys[i]),
            "pos": pos}


def drop_drag(game, drag, pos):
    """Finish a drag: move the cards if the release column is valid."""
    c, i = drag["col"], drag["idx"]
    target = column_at(pos)
    if target is not None and target != c:
        game.move(c, i, target)


def handle_double_click(game, pos):
    hit = find_card_at(game, pos)
    if not hit or not game.can_pick(hit[0], hit[1]):
        return
    src, idx = hit
    dst = game.auto_dest(src, game.table[src][idx].rank)
    if dst is None:
        game.set_msg("No valid destination.")
        return
    game.move(src, idx, dst)


# ------------------------------------------------------------ rendering
font_small = font_big = font_huge = None


def _make_fonts():
    global font_small, font_big, font_huge
    font_small = pygame.font.Font(None, max(12, round(22 * SCALE)))
    font_big = pygame.font.Font(None, max(16, round(34 * SCALE)))
    font_huge = pygame.font.Font(None, max(34, round(76 * SCALE)))


def draw_card(surf, card, x, y):
    if card.face_up:
        surf.blit(card_faces[card.rank], (x, y))
    else:
        surf.blit(card_back, (x, y))


def _slot(surf, rect, fill_a, line_a):
    r = _px(7)
    s = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    pygame.draw.rect(s, (255, 255, 255, fill_a), s.get_rect(), border_radius=r)
    pygame.draw.rect(s, (255, 255, 255, line_a), s.get_rect(), width=2,
                     border_radius=r)
    surf.blit(s, rect)


def _button(surf, rect, label_str):
    rb = _px(6)
    pygame.draw.rect(surf, (14, 54, 38), rect, border_radius=rb)
    pygame.draw.rect(surf, WHITE, rect, width=1, border_radius=rb)
    # grow the label with the window but shrink it back so it always fits
    # inside the fixed-size button (also when maximized)
    size = max(12, round(22 * SCALE))
    size = min(size, rect.h - 8)
    max_w = rect.w - 10
    font = pygame.font.Font(None, size)
    while size > 9 and font.size(label_str)[0] > max_w:
        size -= 1
        font = pygame.font.Font(None, size)
    label = font.render(label_str, True, WHITE)
    surf.blit(label, (rect.centerx - label.get_width() // 2,
                      rect.centery - label.get_height() // 2))


def format_time(ms):
    s = ms // 1000
    return f"{s // 60}:{s % 60:02d}"


def draw(screen, game, drag):
    load_cards()
    now = pygame.time.get_ticks()
    anims[:] = [a for a in anims if now < a["t0"] + a["dur"]]
    screen.fill(BG)

    # top bar
    screen.blit(font_big.render("Spider Solitaire  (one suit)", True, WHITE),
                (MARGIN, _px(16)))
    info = font_small.render(
        f"Score {game.score}     Moves {game.moves}     "
        f"Sets {game.completed}/8     Time {format_time(game.elapsed_ms())}",
        True, WHITE)
    screen.blit(info, (WIDTH // 2 - info.get_width() // 2, _px(26)))
    _button(screen, NEW_BTN, "New game (N)")
    _button(screen, UNDO_BTN, "Move back (U)")

    # empty column slots
    for c in range(10):
        _slot(screen, pygame.Rect(COL_X[c], COL_TOP, CARD_W, SLOT_H), 28, 200)

    # cards (the run being dragged is hidden from its column; cards in
    # flight are drawn by the animation pass below)
    flying = {id(a["card"]) for a in anims}
    for c in range(10):
        cards = game.table[c]
        if drag is not None and c == drag["col"]:
            cards = cards[:drag["idx"]]
        ys = card_ys(cards)
        for i, card in enumerate(cards):
            if id(card) in flying:
                continue
            draw_card(screen, card, COL_X[c], ys[i])

    # solver hint (purely cosmetic gold outlines): the planned move's
    # source run + destination column, or the stock for a planned deal
    hint = getattr(game, "hint", None)
    if hint is not None:
        if hint.get("deal"):
            pygame.draw.rect(screen, GOLD,
                             STOCK_RECT.inflate(_px(10), _px(10)),
                             width=3, border_radius=9)
        else:
            src, dst = hint["src"], hint["dst"]
            cards = game.table[src] if 0 <= src < 10 else []
            n = hint.get("count", 0)
            if cards and 1 <= n <= len(cards):
                ys = card_ys(cards)
                top = ys[len(cards) - n]
                bottom = ys[-1] + CARD_H
                pygame.draw.rect(screen, GOLD,
                                 pygame.Rect(COL_X[src] - _px(5),
                                             top - _px(4),
                                             CARD_W + _px(10),
                                             bottom - top + _px(8)),
                                 width=3, border_radius=9)
                if 0 <= dst < 10 and game.can_drop(dst, cards[-n].rank):
                    tcol = game.table[dst]
                    tbottom = (COL_TOP + CARD_H if not tcol
                               else card_ys(tcol)[-1] + CARD_H)
                    pygame.draw.rect(screen, GOLD,
                                     pygame.Rect(COL_X[dst] - _px(5),
                                                 COL_TOP - _px(8),
                                                 CARD_W + _px(10),
                                                 tbottom - COL_TOP
                                                 + _px(16)),
                                     width=3, border_radius=9)

    # completed sets
    label = font_small.render(f"Completed: {game.completed}/8", True, WHITE)
    screen.blit(label, (SET_X0, SET_Y - _px(22)))
    for k in range(8):
        rect = pygame.Rect(SET_X0 + k * SET_GAP, SET_Y, SET_W, SET_H)
        if k < game.completed:
            screen.blit(set_king, rect.topleft)
        else:
            _slot(screen, rect, 0, 70)

    # stock
    if game.stock:
        for k in range(min(len(game.stock) // 10, 8)):
            screen.blit(card_back,
                        (STOCK_RECT.x + _px(5) * k,
                         STOCK_RECT.y + _px(2) * k))
        label = font_small.render(
            f"{len(game.stock)} cards - click it or press D", True, WHITE)
        screen.blit(label, (STOCK_RECT.centerx - label.get_width() // 2,
                            STOCK_RECT.y - _px(22)))

    # dragged run (drawn on top, with a hint on valid target columns)
    if drag is not None:
        c, i = drag["col"], drag["idx"]
        top_rank = game.table[c][i].rank
        target = column_at(drag["pos"])
        if (target is not None and target != c
                and game.can_drop(target, top_rank)):
            tcol = game.table[target]
            bottom = COL_TOP + CARD_H if not tcol else card_ys(tcol)[-1] + CARD_H
            pygame.draw.rect(screen, GOLD,
                             pygame.Rect(COL_X[target] - _px(5),
                                         COL_TOP - _px(8),
                                         CARD_W + _px(10),
                                         bottom - COL_TOP + _px(16)),
                             width=3, border_radius=9)
        x = drag["pos"][0] - drag["off"][0]
        y = drag["pos"][1] - drag["off"][1]
        for k, card in enumerate(game.table[c][i:]):
            draw_card(screen, card, x, y + k * UP_STEP)

    # animated cards (stock deals, sets flying to the ready slots)
    for a in anims:
        t = (now - a["t0"]) / a["dur"]
        if t < 0:
            continue
        t = min(t, 1.0)
        x = a["x0"] + (a["x1"] - a["x0"]) * t
        y = a["y0"] + (a["y1"] - a["y0"]) * t
        if a["shrink"]:
            w = int(CARD_W + (SET_W - CARD_W) * t)
            h = int(CARD_H + (SET_H - CARD_H) * t)
            surf = pygame.transform.smoothscale(card_faces[a["card"].rank],
                                                (w, h))
        else:
            surf = card_faces[a["card"].rank]
        screen.blit(surf, (int(x), int(y)))

    # transient message
    if game.message and pygame.time.get_ticks() < game.msg_until:
        m = font_small.render(game.message, True, (255, 230, 120))
        screen.blit(m, (WIDTH // 2 - m.get_width() // 2, _px(54)))

    # win overlay
    if game.completed == 8:
        ov = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        ov.fill((0, 0, 0, 150))
        screen.blit(ov, (0, 0))
        t1 = font_huge.render("You win!", True, WHITE)
        t2 = font_small.render(
            f"Score {game.score}    Moves {game.moves}    "
            f"Time {format_time(game.elapsed_ms())}    -    "
            "press N for a new game", True, WHITE)
        screen.blit(t1, (WIDTH // 2 - t1.get_width() // 2,
                         HEIGHT // 2 - _px(150) - t1.get_height() // 2))
        screen.blit(t2, (WIDTH // 2 - t2.get_width() // 2,
                         HEIGHT // 2 + _px(40) - t2.get_height() // 2))


# ------------------------------------------------------------ window resizing
def on_resize(w, h):
    """Clamp to the minimum size and rescale the whole table."""
    global WIDTH, HEIGHT
    WIDTH = max(MIN_W, w)
    HEIGHT = max(MIN_H, h)
    compute_layout()
    if pygame.font.get_init():
        _make_fonts()


# ------------------------------------------------------------ main loop
def main(mcp_port=8765, record_path=None):
    pygame.init()
    _make_fonts()
    screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.RESIZABLE)
    load_cards()
    pygame.display.set_caption("Spider Solitaire (one suit)")
    clock = pygame.time.Clock()

    game = Game()
    if record_path:
        try:
            game.recorder = Recorder(record_path)
            print(f"recording play to {record_path}", flush=True)
        except OSError as exc:
            print(f"cannot open record file {record_path!r}: {exc} "
                  f"-- playing without recording", flush=True)
            game.recorder = None
    game.new_game()
    last_click = [0, 0, 0]             # x, y, tick  (double-click detection)
    drag = None
    focus_lost = False

    # MCP API: tools run on this thread via the bridge, between events
    # and drawing, so game state is never touched from another thread.
    bridge = mcp_api.GameBridge(game)
    mcp_server = None
    if mcp_port:
        try:
            mcp_server = mcp_api.start_server(bridge, mcp_port)
            print(f"MCP (Streamable HTTP): http://127.0.0.1:{mcp_port}/mcp",
                  flush=True)
        except Exception as exc:
            print(f"MCP server failed to start: {exc}", flush=True)

    def quit_game():
        if game.recorder is not None:
            game.recorder.close()      # unfinished game -> "failed"
        if mcp_server is not None:
            mcp_server.should_exit = True
        pygame.quit()

    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                quit_game()
                return
            elif event.type == pygame.VIDEORESIZE:
                # SDL has already resized the window and (with pygame's
                # default auto_resize) the display surface; calling
                # set_mode here would fight the window manager and
                # cancel in-progress drag-resizes.  Just rescale layout.
                on_resize(event.w, event.h)
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    quit_game()
                    return
                if event.key == pygame.K_n:
                    game.new_game()
                    drag = None
                elif event.key == pygame.K_u:
                    game.undo()
                    drag = None
                elif event.key == pygame.K_d:
                    game.deal_stock()
            elif event.type == pygame.ACTIVEEVENT:
                # SDL synthesizes a MOUSEBUTTONUP when the window loses
                # input focus (alt+tab, focus-stealing dialogs...).  Track
                # focus so that fake release can be ignored mid-drag.
                if event.state & pygame.APPINPUTFOCUS:
                    if event.gain:
                        focus_lost = False
                        if drag is not None and not pygame.mouse.get_pressed()[0]:
                            # button really went up while unfocused
                            drop_drag(game, drag, drag["pos"])
                            drag = None
                    else:
                        focus_lost = True
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                pos = event.pos
                now = pygame.time.get_ticks()
                double = (now - last_click[2] < 350
                          and abs(pos[0] - last_click[0]) < 8
                          and abs(pos[1] - last_click[1]) < 8)
                last_click = [pos[0], pos[1], now]
                if STOCK_RECT.collidepoint(pos):
                    game.deal_stock()
                    drag = None
                elif NEW_BTN.collidepoint(pos):
                    game.new_game()
                    drag = None
                elif UNDO_BTN.collidepoint(pos):
                    game.undo()
                    drag = None
                elif double:
                    handle_double_click(game, pos)
                    drag = None
                else:
                    drag = start_drag(game, pos)
            elif event.type == pygame.MOUSEMOTION:
                if drag is not None and not focus_lost:
                    drag["pos"] = event.pos
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                if drag is not None:
                    if focus_lost:
                        pass        # synthesized release from focus loss
                    else:
                        # drop at the last real drag position, not event.pos
                        # (which can be stale/clamped on spurious releases)
                        drop_drag(game, drag, drag["pos"])
                        drag = None
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:
                drag = None

        bridge.process_commands()
        draw(screen, game, drag)
        pygame.display.flip()
        clock.tick(60)


if __name__ == "__main__":
    port = 8765
    record_path = None
    args = sys.argv[1:]
    if "--no-mcp" in args:
        port = 0
    if "--mcp-port" in args:
        port = int(args[args.index("--mcp-port") + 1])
    if "--record" in args:
        i = args.index("--record")
        # --record takes an optional path; default record.jsonl
        if i + 1 < len(args) and not args[i + 1].startswith("--"):
            record_path = args[i + 1]
        else:
            record_path = "record.jsonl"
    main(port, record_path)
