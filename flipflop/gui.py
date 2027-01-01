"""Windowed front end for the desktop image: FLIPFLOP as a *virtual device*.

Instead of a bare pixel window on the desktop, this draws a handheld body —
a dark case, a framed screen and six labelled keys you can click — around the
same 256x144 canvas the real hardware uses. Press the keys with the mouse or the
keyboard; F11 makes it fill the screen (kiosk), so a laptop simply *becomes*
FLIPFLOP. Pure stdlib (tkinter), so nothing extra ships.
"""
from __future__ import annotations

import os

from .canvas import HEIGHT, WIDTH
from .device import KEYS, Device

SCALE = 3                                  # 256x144 -> 768x432 screen by default
BODY = "#15181c"                           # smoke-charcoal case (matches the 3D case)
PANEL = "#0c0e10"
MINT = "#35e0c2"
BTN = "#232a31"
BTN_EDGE = "#0d1013"
TXT = "#8fa39d"

KEYSYMS = {
    "Up": "up", "Down": "down", "Left": "left", "Right": "right",
    "Return": "ok", "KP_Enter": "ok", "space": "ok",
    "BackSpace": "back", "Escape": "back",
}
# on-screen keys: name -> (glyph, relative slot). Laid out as a D-pad + BACK.
_GLYPH = {"up": "\u25b2", "down": "\u25bc", "left": "\u25c0", "right": "\u25b6",
          "ok": "OK", "back": "BACK"}


def frame_data(pixels: bytes, palette) -> str:
    """Build a tkinter PhotoImage `put` string (one {row} per scanline)."""
    lut = tuple(palette)
    rows = []
    for y in range(HEIGHT):
        row = pixels[y * WIDTH:(y + 1) * WIDTH]
        rows.append("{" + " ".join([lut[p] for p in row]) + "}")
    return " ".join(rows)


def _round(cv, x0, y0, x1, y1, r, **kw):
    """A rounded rectangle on a tkinter canvas (smoothed polygon)."""
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
           x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return cv.create_polygon(pts, smooth=True, **kw)


def run(device: Device, fullscreen: bool = False) -> None:
    import tkinter as tk

    device.soft_keyboard = True            # a real keyboard is attached; hide the drawn keypad
    root = tk.Tk()
    root.title("FLIPFLOP")
    root.configure(bg=BODY)
    root.minsize(560, 520)
    root.geometry("820x680")

    cv = tk.Canvas(root, bg=BODY, highlightthickness=0, bd=0)
    cv.pack(fill="both", expand=True)
    base = tk.PhotoImage(width=WIDTH, height=HEIGHT)
    state = {"last": None, "shown": None, "k": SCALE, "scr": None, "hit": {}, "full": False}

    def layout(_=None):
        cv.delete("all")
        state["hit"] = {}
        w, h = cv.winfo_width(), cv.winfo_height()
        if w < 10 or h < 10:
            return
        pad, top_h, deck_h = 20, 40, 168
        avail_w, avail_h = w - 2 * pad, h - top_h - deck_h - 2 * pad
        k = max(1, min(avail_w // WIDTH, avail_h // HEIGHT))
        state["k"] = k
        sw, sh = WIDTH * k, HEIGHT * k
        sx, sy = (w - sw) // 2, top_h
        # case body + screen bezel
        _round(cv, pad // 2, 6, w - pad // 2, h - 6, 24, fill=BODY, outline=PANEL, width=2)
        cv.create_text(pad + 6, 24, text="FLIPFLOP", anchor="w",
                       fill=MINT, font=("TkDefaultFont", 15, "bold"))
        cv.create_oval(w - pad - 14, 18, w - pad - 4, 28, fill=MINT, outline="")
        _round(cv, sx - 10, sy - 10, sx + sw + 10, sy + sh + 10, 10,
               fill=PANEL, outline="#05201c", width=2)
        state["scr"] = cv.create_image(sx, sy, anchor="nw", image=state.get("shown") or base)
        # control deck
        deck_y = sy + sh + 18
        cy = deck_y + deck_h // 2 - 10
        r = max(20, min(30, k * 9))
        d = int(r * 2.05)
        dcx = int(w * 0.32)
        slots = {"up": (dcx, cy - d), "down": (dcx, cy + d),
                 "left": (dcx - d, cy), "right": (dcx + d, cy), "ok": (dcx, cy)}
        for name, (bx, by) in slots.items():
            rr = r + 3 if name == "ok" else r
            fill = MINT if name == "ok" else BTN
            fg = PANEL if name == "ok" else TXT
            cid = cv.create_oval(bx - rr, by - rr, bx + rr, by + rr,
                                 fill=fill, outline=BTN_EDGE, width=2)
            tid = cv.create_text(bx, by, text=_GLYPH[name], fill=fg,
                                 font=("TkDefaultFont", 11, "bold"))
            state["hit"][cid] = name
            state["hit"][tid] = name
        # BACK pill on the right
        bx0, bx1 = int(w * 0.60), int(w * 0.60) + int(r * 3.4)
        byc = cy
        bid = _round(cv, bx0, byc - r, bx1, byc + r, r, fill=BTN, outline=BTN_EDGE, width=2)
        tid = cv.create_text((bx0 + bx1) // 2, byc, text="BACK", fill=TXT,
                             font=("TkDefaultFont", 10, "bold"))
        state["hit"][bid] = "back"
        state["hit"][tid] = "back"
        cv.create_text(w // 2, h - 16, text="방향키·Enter·Esc 또는 버튼 클릭  ·  F11 전체화면",
                       fill="#49564f", font=("TkDefaultFont", 9))
        state["last"] = None
        render_once()

    def current_image():
        canvas = device.frame()
        key = (bytes(canvas.pixels), tuple(canvas.palette))
        if key != state["last"]:
            state["last"] = key
            base.put(frame_data(canvas.pixels, canvas.palette))
            state["shown"] = base.zoom(state["k"])
        return state["shown"]

    def render_once():
        img = current_image()
        if state["scr"] is not None and img is not None:
            cv.itemconfigure(state["scr"], image=img)

    def render():
        render_once()
        root.after(60 if device.busy else 150, render)

    def do_press(name):
        if name in KEYS:
            device.press(name)
            state["last"] = None
            render_once()

    def on_click(event):
        item = cv.find_withtag("current")
        if item and item[0] in state["hit"]:
            do_press(state["hit"][item[0]])

    def on_key(event):
        if device.accepts_text() and event.keysym not in ("Up", "Down", "Left", "Right", "Escape"):
            ch = {"Return": "\n", "KP_Enter": "\n", "Tab": "\t", "BackSpace": "\b"}.get(event.keysym)
            if ch is None and event.char and event.char.isprintable():
                ch = event.char
            if ch is not None:
                device.type_text(ch)
                state["last"] = None
                render_once()
                return "break"
        name = KEYSYMS.get(event.keysym)
        if name in KEYS:
            do_press(name)
        return "break"

    def toggle_full(_=None):
        state["full"] = not state["full"]
        root.attributes("-fullscreen", state["full"])
        return "break"

    cv.bind("<Configure>", layout)
    cv.bind("<Button-1>", on_click)
    root.bind("<Key>", on_key)
    root.bind("<F11>", toggle_full)
    if fullscreen or os.environ.get("FLIPFLOP_FULLSCREEN"):
        state["full"] = True
        root.attributes("-fullscreen", True)
    render()
    root.mainloop()
