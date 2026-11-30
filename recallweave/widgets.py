"""Small GTK helpers shared by the project and decision dialogs."""
from pathlib import Path
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk


def label(value):
    return Gtk.Label(label=value, xalign=0)


def button(title, clicked):
    widget = Gtk.Button.new_with_mnemonic(title)
    def activate(*_):
        # Return from the accessibility action before opening a modal dialog.
        def dispatch():
            clicked()
            return False
        GLib.idle_add(dispatch)
    widget.connect("clicked", activate)
    return widget


def field(box, title, widget):
    caption = Gtk.Label.new_with_mnemonic(title)
    caption.set_xalign(0)
    caption.set_mnemonic_widget(widget)
    widget.get_accessible().set_name(title.replace("_", ""))
    box.pack_start(caption, False, False, 0)
    box.pack_start(widget, False, False, 0)


def column(spacing=8):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)


def row(*children):
    box = Gtk.Box(spacing=6)
    for child in children:
        box.pack_start(child, False, False, 0)
    return box


def textview(name, editable=False):
    view = Gtk.TextView(editable=editable, cursor_visible=editable,
                        wrap_mode=Gtk.WrapMode.WORD_CHAR,
                        left_margin=10, right_margin=10, top_margin=8, bottom_margin=8)
    view.get_accessible().set_name(name)
    view.set_can_focus(True)
    return view


def content(view):
    buffer = view.get_buffer()
    return buffer.get_text(*buffer.get_bounds(), True)


def scroll(widget, height=90):
    pane = Gtk.ScrolledWindow()
    pane.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
    pane.set_min_content_height(height)
    pane.set_shadow_type(Gtk.ShadowType.IN)
    pane.add(widget)
    return pane


def dialog(window, title, save=None):
    popup = Gtk.Dialog(title=title, transient_for=window, modal=True,
                       destroy_with_parent=True)
    popup.add_button("_Close" if save is None else "_Cancel", Gtk.ResponseType.CANCEL)
    if save:
        popup.add_button(save, Gtk.ResponseType.OK)
    body = popup.get_content_area()
    body.set_border_width(16)
    body.set_spacing(6)
    return popup, body


def show_text(window, title, value):
    popup, body = dialog(window, title)
    view = textview(title)
    view.get_buffer().set_text(value)
    body.pack_start(scroll(view, 240), True, True, 0)
    popup.set_default_size(620, 350)
    popup.show_all()
    popup.run()
    popup.destroy()


def import_source(window):
    popup = Gtk.FileChooserDialog(title="Import a UTF-8 text document",
                                  transient_for=window, action=Gtk.FileChooserAction.OPEN)
    popup.add_buttons("_Cancel", Gtk.ResponseType.CANCEL, "_Open", Gtk.ResponseType.OK)
    try:
        if popup.run() != Gtk.ResponseType.OK:
            return None
        path = Path(popup.get_filename())
        if not path.is_file():
            raise ValueError("Choose a regular text file.")
        with path.open("rb") as source:
            data = source.read(1024 * 1024 + 1)
        if len(data) > 1024 * 1024:
            raise ValueError("Choose a document of at most 1 MiB.")
        return path.name, data.decode("utf-8-sig")
    finally:
        popup.destroy()
