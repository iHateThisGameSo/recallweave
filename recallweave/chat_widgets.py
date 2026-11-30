"""Presentation and file handling for the GTK conversation workspace."""
import math
from .widgets import Gtk, label
from gi.repository import Gdk, Pango

STYLE = b"""
#desk { background: #fbfaf7; color: #292e2c; }
#rail { background: #efeee9; border-right: 1px solid #dcded6; }
#rail list, #rail row { background: transparent; color: #343c37; }
#rail row { border-radius: 8px; padding: 10px 8px; }
#rail row:selected { background: #dce5db; color: #163e31; }
#rail row:hover { background: #e3e7df; }
#brand { font-size: 17px; font-weight: bold; color: #263d33; }
#new-chat { border-radius: 9px; background: #fbfaf7; color: #243d31; border: 1px solid #c7cec3; padding: 7px; box-shadow: none; }
#desk .flat, #rail .flat { background: transparent; color: #3b5045; border: 0; box-shadow: none; border-radius: 8px; }
#desk .flat:hover, #rail .flat:hover { background: #e4e9e1; }
#desk button:focus, #rail button:focus { outline-color: #247254; }
#desk label, #rail label { text-shadow: none; }
#toolbar { border-bottom: 1px solid #e4e5df; }
#composer-card #placeholder { color: #647066; opacity: 1; }
#rail combobox button { background: #e7e8e0; color: #273c30; border: 1px solid #d2d7cb; box-shadow: none; }
#chat-title { font-weight: bold; font-size: 14px; color: #33423a; }
#eyebrow, #speaker { color: #515f55; font-weight: bold; font-size: 12px; }
#empty-title { color: #263a30; font-family: Georgia, serif; font-size: 29px; }
#composer-card { background: #ffffff; border: 1px solid #cbd3c9; border-radius: 15px; }
#composer-card textview, #composer-card textview text { background: #ffffff; color: #202c24; caret-color: #1b694c; }
#send { background: #285f48; border: 0; color: white; border-radius: 16px; box-shadow: none; min-width: 30px; min-height: 30px; }
#draft-text { background: #e8eee5; border-radius: 13px; padding: 10px 14px; color: #24392a; }
#response, #draft-text { font-size: 15px; }
#response { color: #29352f; }
#status { color: #67472d; }
#chip { background: #eef2eb; color: #294835; border: 1px solid #cbd4c8; border-radius: 9px; box-shadow: none; }
"""


def style():
    provider = Gtk.CssProvider()
    provider.load_from_data(STYLE)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                             Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def mark(size):
    canvas = Gtk.DrawingArea()
    canvas.set_size_request(size, size)
    canvas.get_accessible().set_name("RecallWeave")
    def draw(widget, ctx):
        ctx.translate(widget.get_allocated_width()/2, widget.get_allocated_height()/2)
        ctx.scale(size/44, size/44)
        ctx.set_source_rgb(.17, .38, .28)
        ctx.set_line_width(2.4)
        for index in range(3):
            ctx.save()
            ctx.rotate(index * math.pi / 3)
            ctx.move_to(-16, 0)
            ctx.curve_to(-9, -12, 9, -12, 16, 0)
            ctx.curve_to(9, 12, -9, 12, -16, 0)
            ctx.stroke()
            ctx.restore()
    canvas.connect("draw", draw)
    return canvas


def action(icon, name, callback, caption=None):
    widget = Gtk.Button()
    widget.get_style_context().add_class("flat")
    box = Gtk.Box(spacing=7)
    box.set_halign(Gtk.Align.CENTER)
    box.add(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU))
    if caption:
        box.add(label(caption))
    widget.add(box)
    widget.set_tooltip_text(name)
    widget.get_accessible().set_name(name)
    from gi.repository import GLib
    def trigger(*_):
        def invoke():
            callback()
            return False
        GLib.idle_add(invoke)
    widget.connect("clicked", trigger)
    return widget


def reading_label(text, name):
    widget = label(text)
    widget.set_name(name)
    widget.set_selectable(True)
    widget.set_line_wrap(True)
    widget.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    widget.set_max_width_chars(74)
    return widget
