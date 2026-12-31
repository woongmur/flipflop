"""Windowed front end for the desktop image: FLIPFLOP as an app window.

The PC image boots a normal desktop (like Kali), and this is the FLIPFLOP
console running in a resizable window next to everything else. It reuses the
same Device/Canvas as the handheld framebuffer; only the output is an X window
instead of the whole screen. Pure stdlib (tkinter), so nothing extra ships.
"""
from __future__ import annotations

from .canvas import HEIGHT, WIDTH
from .device import KEYS, Device

SCALE = 4  # 256x144 -> 1024x576 window
KEYSYMS = {
    "Up": "up", "Down": "down", "Left": "left", "Right": "right",
    "Return": "ok", "KP_Enter": "ok", "space": "ok",
    "BackSpace": "back", "Escape": "back",
}


def frame_data(pixels: bytes, palette) -> str:
    """Build a tkinter PhotoImage `put` string (one {row} per scanline)."""
    lut = tuple(palette)
    rows = []
    for y in range(HEIGHT):
        row = pixels[y * WIDTH:(y + 1) * WIDTH]
        rows.append("{" + " ".join([lut[p] for p in row]) + "}")
    return " ".join(rows)


def run(device: Device) -> None:
    import tkinter as tk

    device.soft_keyboard = True        # a real keyboard is attached; hide the drawn keypad
    root = tk.Tk()
    root.title("FLIPFLOP")
    root.configure(bg="#0b0d0c")
    root.minsize(WIDTH, HEIGHT)
    base = tk.PhotoImage(width=WIDTH, height=HEIGHT)
    label = tk.Label(root, image=base, borderwidth=0, bg="#0b0d0c")
    label.pack(fill="both", expand=True)
    state = {"last": None, "shown": None, "scale": SCALE, "palette": None}

    def render():
        canvas = device.frame()
        key = (bytes(canvas.pixels), tuple(canvas.palette))
        if key != state["last"]:
            state["last"] = key
            base.put(frame_data(canvas.pixels, canvas.palette))
        # Scale to the window, keeping the 16:9 aspect and whole pixels.
        k = max(1, min(label.winfo_width() // WIDTH, label.winfo_height() // HEIGHT) or SCALE)
        if state["shown"] is None or k != state["scale"] or key != state["palette"]:
            state["scale"], state["palette"] = k, key
            state["shown"] = base.zoom(k)
            label.configure(image=state["shown"])
        root.after(60 if device.busy else 150, render)

    def press(event):
        # A page taking typed text gets the physical keyboard; arrows and Escape
        # still drive the six keys, so the on-screen keyboard keeps working too.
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
            device.press(name)
            state["last"] = None  # force a redraw now, do not wait for the tick
            render_once()
        return "break"

    def render_once():
        canvas = device.frame()
        base.put(frame_data(canvas.pixels, canvas.palette))
        state["last"] = (bytes(canvas.pixels), tuple(canvas.palette))
        state["shown"] = base.zoom(state["scale"])
        label.configure(image=state["shown"])

    root.bind("<Key>", press)
    render()
    root.mainloop()
