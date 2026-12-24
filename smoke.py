"""GUI integration check with a private tmux server and a busy PTY."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import tty


def writer(path):
    tty.setraw(0)
    Path(path).touch()
    for i in range(80):
        bottom = Path(path + ".bottom").exists()
        print(f"\033[H\033[2Kframe {i}" + ("\033[999;990H" if bottom else ""),
              end="", flush=True)
        time.sleep(.02)
    Path(path).write_bytes(os.read(0, 100))


if __name__ == "__main__" and len(sys.argv) > 1:
    writer(sys.argv[1])
    sys.exit()

from etchtty import CHILD_ENV, Gdk, Gtk, GLib, Terminal
import cairo


def check_pixels(window, selected):
    w, h = window.term.get_allocated_width(), window.term.get_allocated_height()
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    window.preedit.draw(cairo.Context(surface))
    glyphs, _, _ = window.composition()
    _, x, y, width, _ = glyphs[0]
    pixels = surface.get_data()
    stride = surface.get_stride()
    last = y + window.term.get_char_height() - 1
    row = pixels[last * stride + x * 4:last * stride + (x + width) * 4]
    # Both the underline and the inverted background span the entire cell.
    assert bytes(row) == bytes.fromhex("aaaaaaff") * width
    if selected:
        assert pixels[y * stride + x * 4] == 170


def check(window, path):
    def send(key, ctrl=False):
        event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        event.keyval = key
        event.state = Gdk.ModifierType.CONTROL_MASK if ctrl else Gdk.ModifierType(0)
        assert window.term.emit("key-press-event", event), key

    while not path.exists():
        yield True
    send(ord("]"), True)
    assert window.ime.mode == "あ"
    def convert():
        for k in b"nihon":
            send(k)
        yield True
        glyphs, caret, (x, y, _) = window.composition()
        cw = window.term.get_char_width()
        assert caret == (x + 6 * cw, y)
        assert all(g[3] == 2 * cw and not g[4] for g in glyphs)
        assert window.preedit.get_mapped()
        check_pixels(window, False)
        for _ in range(2):
            send(ord(" "))
            yield True
            glyphs, _, after = window.composition()
            assert any(g[4] for g in glyphs)
            check_pixels(window, True)
            assert after[:2] == (x, y), ((x, y), after)

    yield from convert()
    label = window.popup.get_text()
    assert "日本" in label and window.ime.count
    for i in range(6):
        if i == 1:
            Path(str(path) + ".bottom").touch()
        if i == 3:
            send(ord("]"), True)
            send(ord("]"), True)
            yield from convert()
            assert window.anchor[1] >= window.term.get_allocated_height() - 4 * window.term.get_char_height()
        yield True
        assert window.popup.get_mapped() and window.popup.get_text() == label
        assert window.popup.get_allocated_width() > 20
        c = window.popup.get_allocation()
        _, _, (px, py, bottom) = window.composition()
        cx, cy = window.popup.translate_coordinates(window.term, 0, 0)
        assert cx >= 0 and cx + c.width <= window.term.get_allocated_width()
        if i < 3:
            assert (px, py) == window.anchor
            assert cy >= bottom, (window.anchor, bottom, cy)
        else:
            assert px == 0
            assert cy + c.height <= py, (window.anchor, cy, c.height, py)
    send(ord("j"), True)
    assert not window.ime.mode and not window.popup.get_visible() and not window.preedit.get_visible()
    Path(str(path) + ".bottom").unlink()
    yield True
    yield True
    send(ord("]"), True)
    for k in b"ai":
        send(k)
    x, y = window.anchor
    send(Gdk.KEY_Return)
    # Start another composition before the PTY gets a chance to echo.
    send(ord("a"))
    assert window.anchor == (x + 4 * window.term.get_char_width(), y), window.anchor
    yield True
    assert window.composition()[2][:2] == (x + 4 * window.term.get_char_width(), y)
    window.blur()
    assert not window.ime.mode
    yield False


def test():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "result"
        tmux = ["tmux", "-S", tmp + "/socket", "-f", "/dev/null"]
        env = CHILD_ENV.copy()
        env.pop("TMUX", None)
        window = Terminal(tmux + ["new", sys.executable, str(Path(__file__).resolve()), str(path)], env)
        steps = check(window, path)
        GLib.timeout_add(80, lambda: next(steps))
        GLib.timeout_add_seconds(6, lambda: window.destroy())
        try:
            Gtk.main()
            assert path.read_bytes() == "\nあい".encode(), path.read_bytes()
        finally:
            subprocess.run(tmux + ["kill-server"], stderr=subprocess.DEVNULL)
    print("PASS: redraw, candidates, Ctrl+j cancellation, commit, focus reset")


if __name__ == "__main__":
    test()
