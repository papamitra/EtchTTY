#!/usr/bin/python3
import argparse
import os
import pwd
import sys

# Keep GTK's own IM out of VTE, without changing the shell's input method.
CHILD_ENV = os.environ.copy()
os.environ["GTK_IM_MODULE"] = "gtk-im-context-simple"

import cairo
import gi

gi.require_version("Atk", "1.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Vte", "2.91")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Atk, Gdk, GLib, Gtk, Pango, PangoCairo, Vte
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


def cells(char):
    if GLib.unichar_iszerowidth(char):
        return 0
    return 2 if GLib.unichar_iswide(char) else 1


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
        self.fg = color("aaaaaa")
        self.bg = color("000000", .80 if screen.is_composited() else 1)
        t.set_colors(self.fg, self.bg,
                     [color(s) for s in PALETTE.split()])
        t.set_scrollback_lines(20000)
        t.set_cjk_ambiguous_width(1)
        t.set_cursor_blink_mode(Vte.CursorBlinkMode.OFF)
        self.anchor = None
        self.preedit = Gtk.DrawingArea()
        self.preedit.set_has_window(False)
        self.preedit.connect("draw", self.draw_preedit)
        self.popup = Gtk.Label(name="input", xalign=0)
        self.popup.set_line_wrap(True)
        self.popup.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.popup.set_max_width_chars(80)
        for widget in (self.preedit, self.popup):
            widget.set_no_show_all(True)
            overlay.add_overlay(widget)
            overlay.set_overlay_pass_through(widget, True)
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
        self.pending_echo = None
        self.ime = Mozc(self.commit_text)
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

    def composition(self):
        """Return cell-aligned glyphs, caret and candidate anchor in VTE pixels."""
        t = self.term
        cw, ch = t.get_char_width(), t.get_char_height()
        width = t.get_column_count() * cw
        x, y = self.anchor
        if x + 2 * cw > width:
            x, y = 0, y + ch
        start = x, y
        glyphs, caret = [], None
        for attr, text in self.ime.parts:
            if attr & 4 and not attr & 2:
                caret = x, y
            for char in text:
                size = cw * cells(char)
                if not size and glyphs:
                    glyphs[-1][0] += char
                    continue
                if not size:
                    continue
                if x + size > width:
                    x, y = 0, y + ch
                glyphs.append([char, x, y, size, bool(attr & 2)])
                x += size
        shift = max(0, y + ch - t.get_row_count() * ch)
        for glyph in glyphs:
            glyph[2] -= shift
        if caret:
            caret = min(caret[0], width - 2), caret[1] - shift
        return glyphs, caret, (start[0], start[1] - shift, y + ch - shift)

    def draw_preedit(self, widget, cr):
        if self.anchor is None:
            return False
        glyphs, caret, _ = self.composition()
        height = self.term.get_char_height()
        layout = self.term.create_pango_layout("M")
        layout.set_font_description(self.term.get_font())
        baseline = layout.get_baseline() // Pango.SCALE
        for char, x, y, width, selected in glyphs:
            # Replace the underlying cursor/text, not the desktop transparency.
            cr.set_operator(cairo.OPERATOR_SOURCE)
            Gdk.cairo_set_source_rgba(cr, self.fg if selected else self.bg)
            cr.rectangle(x, y, width, height)
            cr.fill()
            cr.set_operator(cairo.OPERATOR_OVER)
            Gdk.cairo_set_source_rgba(cr, color("000000") if selected else self.fg)
            layout.set_text(char, -1)
            cr.move_to(x + (width - layout.get_pixel_size()[0]) // 2,
                       y + baseline - layout.get_baseline() // Pango.SCALE)
            PangoCairo.show_layout(cr, layout)
            if not selected:
                cr.rectangle(x, y + height - 1, width, 1)
                cr.fill()
        if caret:
            Gdk.cairo_set_source_rgba(cr, self.fg)
            cr.rectangle(*caret, 2, height)
            cr.fill()
        return False

    def position(self, overlay, widget, rect):
        if self.anchor is None:
            return False
        w, h = overlay.get_allocated_width(), overlay.get_allocated_height()
        rect.x, rect.y, rect.width, rect.height = 0, 0, w, h
        if widget is self.popup:
            _, _, (x, top, bottom) = self.composition()
            above, below = top - 2, bottom + 2
            rect.width = min(widget.get_preferred_width()[1], w)
            rect.height = min(widget.get_preferred_height_for_width(rect.width)[1], h)
            rect.x = min(x, w - rect.width)
            if below + rect.height <= h or h - below >= above:
                rect.y = below
                rect.height = max(1, min(rect.height, h - below))
            else:
                rect.height = max(1, min(rect.height, above))
                rect.y = above - rect.height
        return True

    def cursor_anchor(self):
        t = self.term
        col, row = t.get_cursor_position()
        # VTE's absolute row can include discarded lines even when the
        # alternate screen's adjustment is zero. ATK uses visible rows.
        text = t.get_accessible()
        if isinstance(text, Atk.Text):
            index = text.get_caret_offset()
            if index >= 0:
                caret = text.get_character_extents(index, Atk.CoordType.WINDOW)
                first = text.get_character_extents(0, Atk.CoordType.WINDOW)
                y = caret.y - first.y
                if caret.height > 0 and 0 <= y < t.get_allocated_height():
                    return col * t.get_char_width(), y
        return (col * t.get_char_width(),
                int(row - t.get_vadjustment().get_value()) * t.get_char_height())

    def input_anchor(self):
        actual = self.cursor_anchor()
        if self.pending_echo:
            previous, predicted, deadline = self.pending_echo
            if actual == previous and GLib.get_monotonic_time() < deadline:
                return predicted
            self.pending_echo = None
        return actual

    def commit_text(self, data):
        # Mozc can commit and start another preedit in the same key event.
        # Until the PTY echoes the commit, VTE still reports the old cursor.
        t = self.term
        previous = self.cursor_anchor()
        x, y = self.anchor or self.input_anchor()
        self.anchor = None
        self.pending_echo = None
        if data and all(b >= 32 for b in data):
            cw, ch = t.get_char_width(), t.get_char_height()
            width = t.get_column_count() * cw
            for char in data.decode():
                size = cells(char) * cw
                if x + size > width:
                    x, y = 0, y + ch
                x += size
            if x >= width:
                x, y = 0, y + ch
            y = min(y, (t.get_row_count() - 1) * ch)
            self.pending_echo = previous, (x, y), GLib.get_monotonic_time() + 500_000
        t.feed_child(data)

    def refresh(self):
        im, t = self.ime, self.term
        self.mode.set_text(f"{im.mode}  日本語" if im.mode else "A  英数")
        style = self.mode.get_style_context()
        (style.add_class if im.mode else style.remove_class)("active")
        if not any(s for _, s in im.parts):
            self.anchor = None
            self.preedit.hide()
            self.popup.hide()
            return
        # Pin the composition until commit, even if a TUI moves the cursor.
        if self.anchor is None:
            self.anchor = self.input_anchor()
        choices = "   ".join(highlight(s, active) for active, s in im.choices())
        self.preedit.queue_draw()
        self.preedit.show()
        self.popup.set_markup(choices)
        self.popup.set_visible(bool(choices))

    def blur(self, *_):
        self.pending_echo = None
        if self.ime.mode:
            self.ime.direct()
            self.refresh()
        return False

    def key(self, t, event):
        key = event.keyval
        flags = event.state & Gtk.accelerator_get_default_mod_mask()
        ctrl, shift = Gdk.ModifierType.CONTROL_MASK, Gdk.ModifierType.SHIFT_MASK
        if flags == ctrl and key == Gdk.KEY_bracketright:
            self.pending_echo = None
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
                self.pending_echo = None
                return False
            consumed = self.ime.key(code, int(bool(flags & shift)) | (2 if flags & ctrl else 0))
            if not consumed:
                self.pending_echo = None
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
