#!/usr/bin/python3
import argparse
import os
import pwd
import sys

# Keep GTK's own IM out of VTE, without changing the shell's input method.
CHILD_ENV = os.environ.copy()
os.environ["GTK_IM_MODULE"] = "gtk-im-context-simple"

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Vte", "2.91")
from gi.repository import Gdk, GLib, Gtk, Pango, Vte
from mozc import Mozc

SPECIAL = {Gdk.keyval_from_name(name): i for i, name in enumerate(
    "Escape Tab BackSpace Delete Insert Return Left Up Right Down Page_Up Page_Down Home End".split(), 256)}
SPECIAL[Gdk.KEY_KP_Enter] = SPECIAL[Gdk.KEY_Return]
PALETTE = """2e3436 cc0000 4e9a06 c4a000 3465a4 75507b 06989a d3d7cf
             555753 ef2929 8ae234 fce94f 729fcf ad7fa8 34e2e2 eeeeec"""


def color(hexcode, alpha=1.0):
    rgba = Gdk.RGBA()
    rgba.parse("#" + hexcode)
    rgba.alpha = alpha
    return rgba


def highlight(text, selected):
    text = GLib.markup_escape_text(text)
    if selected:
        return f'<span background="#8fe3ce" foreground="#102821">{text}</span>'
    return text


class Terminal(Gtk.Window):
    def __init__(self, argv, environment):
        super().__init__(title="EtchTTY")
        self.set_icon_name("utilities-terminal")
        self.set_default_size(960, 600)
        screen = self.get_screen()
        if screen.is_composited() and screen.get_rgba_visual():
            self.set_visual(screen.get_rgba_visual())
        css = Gtk.CssProvider()
        css.load_from_data(b"""
            window { background-color: transparent; }
            #input { background: #202627; color: white; font: 11pt monospace;
                     padding: 3px 6px; border: 1px solid #67978c; }
            #bar { background: #202425; color: #c6cdcc; font: 10pt monospace; }
            #mode { padding: 3px 10px; background: #384244; }
            #mode.active { background: #8fe3ce; color: #102821; }
            #size { padding-right: 10px; }
        """)
        Gtk.StyleContext.add_provider_for_screen(screen, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(box)
        overlay = Gtk.Overlay()
        box.pack_start(overlay, True, True, 0)
        t = self.term = Vte.Terminal()
        overlay.add(t)
        t.set_font(Pango.FontDescription("Monospace 11"))
        t.set_colors(color("aaaaaa"), color("000000", .80 if screen.is_composited() else 1),
                     [color(s) for s in PALETTE.split()])
        t.set_scrollback_lines(20000)
        t.set_cjk_ambiguous_width(1)
        t.set_cursor_blink_mode(Vte.CursorBlinkMode.OFF)
        self.anchor = None
        self.popup = Gtk.Label(name="input", xalign=0)
        self.popup.set_no_show_all(True)
        self.popup.set_line_wrap(True)
        self.popup.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.popup.set_max_width_chars(80)
        overlay.add_overlay(self.popup)
        overlay.set_overlay_pass_through(self.popup, True)
        overlay.connect("get-child-position", self.position)
        bar = Gtk.Box(name="bar", spacing=10)
        box.pack_end(bar, False, False, 0)
        self.mode = Gtk.Label(name="mode")
        bar.pack_start(self.mode, False, False, 0)
        bar.pack_start(Gtk.Label(label="uim-mozc"), False, False, 0)
        size = Gtk.Label(name="size")
        bar.pack_end(size, False, False, 0)
        t.connect("size-allocate", lambda *_: size.set_text(
            f"{t.get_column_count()} × {t.get_row_count()}"))
        self.ime = Mozc(t.feed_child)
        self.refresh()
        t.connect("key-press-event", self.key)
        t.connect("child-exited", self.exited)
        t.connect("window-title-changed", lambda *_: self.set_title(
            (t.get_window_title() or "EtchTTY")[:160]))
        self.connect("focus-out-event", self.blur)
        self.connect("destroy", self.finish)
        self.status = 0
        self.show_all()
        t.grab_focus()
        environment.update(TERM="xterm-256color", COLORTERM="truecolor")
        t.spawn_async(Vte.PtyFlags.DEFAULT, os.getcwd(), argv,
                      [f"{k}={v}" for k, v in environment.items()],
                      GLib.SpawnFlags.SEARCH_PATH, None, None, -1, None, self.spawned)

    def spawned(self, terminal, pid, error, *args):
        if error:
            print(error, file=sys.stderr)
            self.status = 1
            self.destroy()

    def exited(self, terminal, status):
        self.status = os.waitstatus_to_exitcode(status)
        self.destroy()

    def finish(self, *_):
        self.ime.close()
        Gtk.main_quit()

    def position(self, overlay, widget, rect):
        if self.anchor is None:
            return False
        x, y = self.anchor
        _, natural = widget.get_preferred_size()
        w, h = overlay.get_allocated_width(), overlay.get_allocated_height()
        rect.width = min(natural.width, w)
        rect.height = min(widget.get_preferred_height_for_width(rect.width)[1], h)
        rect.x = max(0, min(x, w - rect.width))
        rect.y = max(0, min(y, h - rect.height))
        return True

    def refresh(self):
        im, t = self.ime, self.term
        self.mode.set_text(f"{im.mode}  日本語" if im.mode else "A  英数")
        style = self.mode.get_style_context()
        (style.add_class if im.mode else style.remove_class)("active")
        if not any(s for _, s in im.parts):
            self.anchor = None
            self.popup.hide()
            return
        # Pin the composition until commit, even if a TUI moves the cursor.
        if self.anchor is None:
            col, row = t.get_cursor_position()
            self.anchor = (col * t.get_char_width(),
                           int(row - t.get_vadjustment().get_value()) * t.get_char_height())
        line = "".join(("│" if attr & 4 else "") + highlight(s, attr & 2)
                       for attr, s in im.parts)
        choices = "   ".join(highlight(s, active) for active, s in im.choices())
        self.popup.set_markup(line + ("\n" + choices if choices else ""))
        self.popup.show()

    def blur(self, *_):
        if self.ime.mode:
            self.ime.direct()
            self.refresh()
        return False

    def key(self, t, event):
        key = event.keyval
        flags = event.state & Gtk.accelerator_get_default_mod_mask()
        ctrl, shift = Gdk.ModifierType.CONTROL_MASK, Gdk.ModifierType.SHIFT_MASK
        if flags == ctrl and key == Gdk.KEY_bracketright:
            self.ime.toggle()
        elif flags == ctrl and key in (Gdk.KEY_j, Gdk.KEY_J):
            self.blur()
            t.feed_child(b"\n")
        elif flags == ctrl | shift and Gdk.keyval_to_lower(key) == Gdk.KEY_c:
            t.copy_clipboard_format(Vte.Format.TEXT)
        elif flags == ctrl | shift and Gdk.keyval_to_lower(key) == Gdk.KEY_v:
            t.paste_clipboard()
        elif self.ime.mode and not flags & ~(ctrl | shift):
            code = SPECIAL.get(key, key if 32 <= key <= 126 else None)
            if code is None:
                return False
            consumed = self.ime.key(code, int(bool(flags & shift)) | (2 if flags & ctrl else 0))
            self.refresh()
            return consumed
        else:
            return False
        self.refresh()
        return True


def main():
    parser = argparse.ArgumentParser(prog="etchtty")
    parser.add_argument("-e", dest="command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    shell = os.environ.get("SHELL") or pwd.getpwuid(os.getuid()).pw_shell
    GLib.set_prgname("etchtty")
    GLib.set_application_name("EtchTTY")
    window = Terminal(args.command or [shell], CHILD_ENV.copy())
    Gtk.main()
    return window.status


if __name__ == "__main__":
    sys.exit(main())
