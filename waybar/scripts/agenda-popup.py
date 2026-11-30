#!/usr/bin/python3
"""Agenda popup for waybar's date module: a day's timeline with ◀ ▶ buttons.

Content comes from agenda.py (`agenda.py render OFFSET`); this file is only the
window. Uses the system Python because it needs GTK 3 + gtk-layer-shell bindings.

Mouse: ◀ / ▶ change day, click the date title to jump back to today.
Keys:  ← / → change day, Home or t for today, Esc closes.
"""
import json
import subprocess
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Gdk, GLib, GtkLayerShell, Pango  # noqa: E402

AGENDA = Path(__file__).with_name("agenda.py")

# Catppuccin Mocha, matched to waybar and mako.
CSS = b"""
* {
    font-family: "JetBrains Mono";
    font-size: 10pt;
    font-weight: 600;
    color: #cdd6f4;
    text-shadow: none;
    -gtk-icon-shadow: none;
}
window {
    background-color: #181825;
    border: 2px solid #b4befe;
}
button {
    background: none;
    border: none;
    border-radius: 0;
    box-shadow: none;
    min-height: 0;
    padding: 2px 10px;
}
button:hover  { background-color: #313244; }
button:active { background-color: #45475a; }
button.arrow label { color: #b4befe; }
#title label { color: #b4befe; font-weight: 800; }
"""


class AgendaPopup(Gtk.Window):
    def __init__(self):
        super().__init__(title="agenda")
        self.offset = 0

        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, "waybar-agenda")
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.TOP, True)  # top, centered
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, 6)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.ON_DEMAND)

        prev_btn = self.button("◀", lambda *_: self.go(self.offset - 1), "arrow")
        next_btn = self.button("▶", lambda *_: self.go(self.offset + 1), "arrow")
        self.title = self.button("", lambda *_: self.go(0))
        self.title.set_name("title")

        header = Gtk.Box(spacing=6)
        header.pack_start(prev_btn, False, False, 0)
        header.pack_start(self.title, True, True, 0)
        header.pack_end(next_btn, False, False, 0)

        self.title.get_child().set_ellipsize(Pango.EllipsizeMode.END)

        # Fixed width (set in go() from agenda.py's WIDTH) so the buttons never move.
        # agenda.py already wraps text to fit; ellipsizing is only a safety net.
        self.body = Gtk.Label(xalign=0, yalign=0, ellipsize=Pango.EllipsizeMode.END)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_border_width(10)
        box.pack_start(header, False, False, 0)
        box.pack_start(self.body, False, False, 0)
        self.add(box)

        self.connect("key-press-event", self.on_key)
        self.connect("destroy", Gtk.main_quit)
        self.go(0)

    @staticmethod
    def button(text, on_click, css_class=None):
        b = Gtk.Button(label=text, relief=Gtk.ReliefStyle.NONE, can_focus=False)
        if css_class:
            b.get_style_context().add_class(css_class)
        b.connect("clicked", on_click)
        return b

    def go(self, offset):
        self.offset = offset
        out = subprocess.run([str(AGENDA), "render", str(offset)], capture_output=True, text=True)
        try:
            data = json.loads(out.stdout)
        except json.JSONDecodeError:
            data = {"header": "agenda error", "body": GLib.markup_escape_text(out.stderr.strip()[-300:])}
        width = data.get("width", 56)
        self.body.set_width_chars(width)
        self.body.set_max_width_chars(width)
        self.title.set_label(data["header"])
        self.body.set_markup(data["body"])
        self.resize(1, 1)  # shrink to fit when a day has fewer rows

    def on_key(self, _widget, event):
        key = event.keyval
        if key == Gdk.KEY_Escape:
            self.destroy()
        elif key == Gdk.KEY_Left:
            self.go(self.offset - 1)
        elif key == Gdk.KEY_Right:
            self.go(self.offset + 1)
        elif key in (Gdk.KEY_Home, Gdk.KEY_t):
            self.go(0)


def main():
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    AgendaPopup().show_all()
    Gtk.main()
    # Closed by Esc: once this process is gone, let waybar re-enable the hover tooltip.
    subprocess.Popen(["sh", "-c", "sleep 0.2; pkill -RTMIN+9 waybar"], start_new_session=True)


if __name__ == "__main__":
    main()
