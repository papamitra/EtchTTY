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
        print(f"\033[H\033[2Kframe {i}", end="", flush=True)
        time.sleep(.02)
    Path(path).write_bytes(os.read(0, 100))


if __name__ == "__main__" and len(sys.argv) > 1:
    writer(sys.argv[1])
    sys.exit()

from etchtty import CHILD_ENV, Gdk, Gtk, GLib, Terminal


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
    for k in b"nihon  ":
        send(k)
    label = window.popup.get_text()
    assert "日本" in label and window.ime.count
    for _ in range(6):
        yield True
        assert window.popup.get_mapped() and window.popup.get_text() == label
        assert window.popup.get_allocated_width() > 20
    send(ord("j"), True)
    assert not window.ime.mode and not window.popup.get_visible()
    send(ord("]"), True)
    for k in b"ai":
        send(k)
    send(Gdk.KEY_Return)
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
