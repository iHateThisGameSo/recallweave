"""Native Linux interface for sourced project conversations."""
import json
import os
from threading import Thread

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, Gio, GLib, Pango
from .chat_widgets import action, mark, reading_label, style
from .attachments import read_attachment, TEXT_LIMIT
from .widgets import Gtk, button, column, content, dialog, field, import_source, label, row, scroll, show_text, textview
from . import accounts, providers
from .runtime import Dispatcher, open_profile
from .store import Store


class Desktop(Gtk.Window):
    def __init__(self, folder):
        super().__init__(title="RecallWeave")
        self.folder = folder
        accounts.load(folder)
        self.store = Store(folder / "projects.sqlite3")
        self.dispatch = Dispatcher(self.store, GLib.idle_add)
        self.project_id = self.chat_id = None
        self.attachments = []
        self.loading_chat = None
        self.attachment_errors = {}
        self.drafts = {}
        self.narrow = False
        self.set_default_size(1040, 720)
        self.connect("delete-event", self.close_desktop)
        style()
        shell = Gtk.Box()
        shell.set_name("desk")
        self.add(shell)
        self.rail = column(12)
        self.rail.set_name("rail")
        self.rail.set_size_request(228, -1)
        shell.pack_start(self.rail, False, False, 0)
        nav = column(14)
        nav.set_border_width(14)
        self.rail.pack_start(nav, True, True, 0)
        brand = label("RecallWeave")
        brand.set_name("brand")
        nav.pack_start(row(mark(28), brand), False, False, 2)
        new_chat = action("document-new-symbolic", "New chat", self.new_chat, "New chat")
        new_chat.get_style_context().remove_class("flat")
        new_chat.set_name("new-chat")
        nav.pack_start(new_chat, False, False, 0)
        self.projects = Gtk.ComboBoxText()
        self.compact_combo(self.projects, 15)
        self.projects.get_accessible().set_name("Project")
        project_row = Gtk.Box(spacing=4)
        project_row.pack_start(self.projects, True, True, 0)
        project_row.pack_end(action("list-add-symbolic", "New project", self.new_project), False, False, 0)
        nav.pack_start(project_row, False, False, 0)
        hint = label("Conversations")
        hint.set_name("eyebrow")
        nav.pack_start(hint, False, False, 0)
        self.chat_list = Gtk.ListBox()
        self.chat_list.get_accessible().set_name("Conversations")
        self.chat_list.connect("row-selected", self.choose_chat)
        self.rebuilding = False
        rail_scroll = Gtk.ScrolledWindow()
        rail_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        rail_scroll.add(self.chat_list)
        nav.pack_start(rail_scroll, True, True, 0)
        nav.pack_end(action("preferences-system-symbolic", "Accounts", self.configure_accounts, "Accounts"), False, False, 0)
        self.main_panel = column(0)
        shell.pack_start(self.main_panel, True, True, 0)
        self.build_chat()
        self.library = column()
        self.build_library()
        self.projects.connect("changed", self.switch_project)
        projects = self.store.projects()
        if not projects:
            self.store.project("My project")
            projects = self.store.projects()
        recent = folder / "recent-project"
        selected = recent.read_text().strip() if recent.is_file() else ""
        for project in projects:
            self.projects.append(str(project["id"]), project["name"])
        if not self.projects.set_active_id(selected):
            self.projects.set_active(0)
        self.connect("size-allocate", self.resize_workspace)
        self.composer.grab_focus()

    @staticmethod
    def compact_combo(combo, characters):
        for cell in combo.get_cells():
            cell.set_property("ellipsize", Pango.EllipsizeMode.END)
            cell.set_property("max-width-chars", characters)
        combo.set_popup_fixed_width(False)

    def build_chat(self):
        bar = Gtk.Box(spacing=6)
        bar.set_name("toolbar")
        bar.set_border_width(6)
        self.main_panel.pack_start(bar, False, False, 0)
        bar.pack_start(action("sidebar-show-symbolic", "Toggle conversations", self.toggle_sidebar), False, False, 0)
        self.chat_title = label("")
        self.chat_title.set_name("chat-title")
        self.chat_title.set_ellipsize(Pango.EllipsizeMode.END)
        bar.pack_start(self.chat_title, True, True, 0)
        bar.pack_end(action("accessories-dictionary-symbolic", "Project memory", self.open_library, "Memory"), False, False, 0)
        self.stage = Gtk.Stack()
        self.main_panel.pack_start(self.stage, True, True, 0)
        empty = column(10)
        empty.set_valign(Gtk.Align.CENTER)
        empty.set_halign(Gtk.Align.CENTER)
        empty.add(mark(54))
        welcome = label("What are we working on?")
        welcome.set_name("empty-title")
        empty.add(welcome)
        self.connect_account = action("network-server-symbolic", "Connect an account", self.configure_accounts, "Connect an account")
        self.connect_account.set_halign(Gtk.Align.CENTER)
        empty.add(self.connect_account)
        self.stage.add_named(empty, "empty")
        self.stream = Gtk.ScrolledWindow()
        self.stream.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.timeline = column(20)
        self.timeline.set_margin_top(24)
        self.timeline.set_margin_bottom(20)
        self.timeline.get_accessible().set_name("Conversation history")
        self.stream.add(self.timeline)
        self.stage.add_named(self.stream, "history")
        self.stage.show_all()
        self.card = column(2)
        self.card.set_name("composer-card")
        self.card.set_border_width(0)
        self.card.set_margin_bottom(14)
        self.main_panel.pack_end(self.card, False, False, 0)
        inner = column(3)
        inner.set_border_width(9)
        self.card.add(inner)
        self.chips = Gtk.FlowBox()
        self.chips.set_selection_mode(Gtk.SelectionMode.NONE)
        inner.pack_start(self.chips, False, False, 0)
        self.composer = textview("Message", True)
        self.composer.set_pixels_above_lines(2)
        self.composer.connect("key-press-event", self.composer_key)
        writer = scroll(self.composer, 52)
        writer.set_shadow_type(Gtk.ShadowType.NONE)
        writer.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        writer.set_max_content_height(120)
        writer.set_propagate_natural_height(True)
        editor = Gtk.Overlay()
        editor.add(writer)
        placeholder = label("Message RecallWeave…")
        placeholder.set_margin_start(10)
        placeholder.set_margin_top(9)
        placeholder.set_valign(Gtk.Align.START)
        placeholder.get_style_context().add_class("dim-label")
        placeholder.set_name("placeholder")
        placeholder.set_no_show_all(True)
        editor.add_overlay(placeholder)
        editor.set_overlay_pass_through(placeholder, True)
        placeholder.show()
        self.composer.get_buffer().connect("changed", lambda buf: placeholder.set_visible(buf.get_char_count() == 0))
        inner.add(editor)
        tools = Gtk.Box(spacing=4)
        inner.pack_start(tools, False, False, 0)
        tools.add(action("mail-attachment-symbolic", "Attach files", self.attach_files))
        self.model_btn = Gtk.MenuButton()
        self.model_btn.get_style_context().add_class("flat")
        self.model_btn.get_accessible().set_name("Model settings")
        tools.add(self.model_btn)
        settings = Gtk.Popover.new(self.model_btn)
        options = column(8)
        options.set_border_width(14)
        self.mode = Gtk.ComboBoxText()
        for name in ("Assisted", "Offline", "Authorized"):
            self.mode.append(name, name)
        self.mode.set_active(0)
        self.route, self.model, self.effort = (Gtk.ComboBoxText() for _ in range(3))
        for key, combo in (("Provider and account", self.route), ("Model", self.model),
                           ("Reasoning effort", self.effort), ("Privacy mode", self.mode)):
            field(options, key, combo)
            self.compact_combo(combo, 34)
        options.add(button("Auto _routes…", self.configure_routes))
        options.add(button("Provider _accounts…", self.configure_accounts))
        settings.add(options)
        options.show_all()
        self.model_btn.set_popover(settings)
        self.route.connect("changed", self.route_changed)
        self.model.connect("changed", self.model_changed)
        self.effort.connect("changed", self.model_caption)
        self.fill_routes()
        self.spinner = Gtk.Spinner()
        self.cancel = action("media-playback-stop-symbolic", "Stop reply", self.cancel_reply)
        self.send = action("go-up-symbolic", "Send message", self.send_message)
        self.send.get_style_context().remove_class("flat")
        self.send.set_name("send")
        tools.pack_end(self.send, False, False, 0)
        tools.pack_end(self.cancel, False, False, 0)
        tools.pack_end(self.spinner, False, False, 0)
        self.status = label("")
        self.status.set_name("status")
        self.status.set_line_wrap(True)
        self.main_panel.pack_end(self.status, False, False, 3)
        self.mode.connect("changed", self.model_caption)
        self.composer.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        self.composer.drag_dest_add_uri_targets()
        self.composer.connect("drag-data-received", self.file_drop)

    def resize_workspace(self, _, allocation):
        if not getattr(self, "_resize_pending", False):
            self._resize_pending = True
            GLib.idle_add(self.apply_size)

    def apply_size(self):
        self._resize_pending = False
        narrow = self.get_size()[0] < 780
        if narrow != self.narrow:
            self.narrow = narrow
            self.rail.set_visible(not narrow)
        width = self.main_panel.get_allocated_width()
        margin = max(12, (width - 780)//2, min(42, width//18))
        for widget in (self.card, self.timeline, self.status):
            if widget.get_margin_start() != margin:
                widget.set_margin_start(margin)
                widget.set_margin_end(margin)
        return False

    def toggle_sidebar(self):
        self.rail.set_visible(not self.rail.get_visible())

    def fill_routes(self):
        connected = len(providers.routes()) > 2
        self.connect_account.set_no_show_all(connected)
        self.connect_account.set_visible(not connected)
        self.route.remove_all()
        for name in providers.routes():
            self.route.append(name, name)
        self.route.set_active_id("Auto")

    def route_changed(self, *_):
        route = self.route.get_active_id()
        if not route:
            return
        options = providers.model_options(route)
        self.model.remove_all()
        for name in options["models"]:
            self.model.append(name, name)
        self.model.set_active(0)
        self.model.set_sensitive(len(options["models"]) > 1)

    def model_changed(self, *_):
        route, model = self.route.get_active_id(), self.model.get_active_id()
        if not route or not model:
            return
        options = providers.model_options(route, model)["efforts"]
        self.effort.remove_all()
        for name in options:
            self.effort.append(name, name)
        self.effort.set_active(0)
        self.effort.set_sensitive(len(options) > 1)

    def model_caption(self, *_):
        route, model = self.route.get_active_id(), self.model.get_active_id()
        if route and model:
            name = model if model != "Auto" else ("Auto model" if route == "Auto" else route.split(" · ")[0])
            privacy = self.mode.get_active_id()
            effort = self.effort.get_active_id()
            selection = [name]
            if effort and effort != "Auto":
                selection.append(effort.title())
            if route == "Auto" and (privacy == "Offline" or self.project_id and not
                    set(self.allowed_routes()).intersection(providers.routes())):
                selection.append("On device")
            else:
                selection.append(privacy)
            self.model_btn.set_label("  ·  ".join(selection) + "  ▾")
            self.model_btn.get_accessible().set_name("Model settings")

    def composer_key(self, _, event):
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not event.state & Gdk.ModifierType.SHIFT_MASK:
            if not self.dispatch.active:
                self.send_message()
            return True
        return False

    def attach_files(self):
        chooser = Gtk.FileChooserDialog(title="Attach documents", transient_for=self,
                                        action=Gtk.FileChooserAction.OPEN)
        chooser.add_buttons("_Cancel", Gtk.ResponseType.CANCEL, "_Attach", Gtk.ResponseType.OK)
        chooser.set_select_multiple(True)
        if chooser.run() == Gtk.ResponseType.OK:
            self.add_files(chooser.get_filenames())
        chooser.destroy()

    def file_drop(self, _, context, x, y, data, info, when):
        files = [Gio.File.new_for_uri(uri).get_path() for uri in data.get_uris()]
        accepted = self.add_files(files) if all(files) else False
        Gtk.drag_finish(context, accepted, False, when)

    def add_files(self, paths):
        if self.loading_chat is not None:
            self.notice("Another attachment is being read.")
            return False
        if not paths or len(paths) + len(self.attachments) > 8:
            self.notice("Choose up to eight documents per message.")
            return False
        self.loading_chat = chat = self.chat_id
        self.refresh("Reading attachments…")

        def read():
            try:
                added = [read_attachment(p) for p in paths]
            except (ValueError, OSError) as error:
                GLib.idle_add(self.finish_files, chat, [], str(error))
            else:
                GLib.idle_add(self.finish_files, chat, added, "")

        Thread(target=read, daemon=True).start()
        return True

    def finish_files(self, chat, added, error):
        self.loading_chat = None
        current = self.attachments if chat == self.chat_id else self.drafts[chat][1]
        if sum(len(item["text"].encode()) for item in current + added) > TEXT_LIMIT:
            error = "Use at most 48 KB of extracted text per message."
        if error:
            self.attachment_errors[chat] = error
        else:
            current.extend(added)
        self.refresh()
        return False

    def draw_chips(self):
        for child in self.chips.get_children():
            self.chips.remove(child)
        for item in self.attachments:
            name = item["name"]
            def remove(attachment=item):
                self.attachments.remove(attachment)
                self.draw_chips()
            chip = action("window-close-symbolic", "Remove " + name, remove, name[:26])
            chip.set_name("chip")
            self.chips.add(chip)
        self.chips.set_no_show_all(not self.attachments)
        if self.attachments:
            self.chips.show_all()
        else:
            self.chips.hide()

    def notice(self, message):
        self.status.set_text(message)
        self.status.set_no_show_all(not message)
        self.status.set_visible(bool(message))

    def configure_accounts(self):
        popup, body = dialog(self, "Provider accounts", "_Save")
        fields = {}
        for key, title in (("openai_project", "OpenAI _project (Linux keyring)"),
                           ("google_account", "Google _account (gcloud)"),
                           ("google_project", "_Vertex project")):
            entry = Gtk.Entry()
            entry.set_text(os.getenv(accounts.SELECTORS[key], ""))
            field(body, title, entry)
            fields[key] = entry
        broker = Gtk.CheckButton(label="Use installed OpenAI broker (llm-openai)")
        broker.set_active(os.getenv(accounts.SELECTORS["broker"]) == "llm-openai")
        body.pack_start(broker, False, False, 0)
        warning = label("Enter account and project names. Credentials stay in your keyring or provider CLI.")
        warning.set_line_wrap(True)
        body.pack_start(warning, False, False, 0)
        popup.show_all()
        while popup.run() == Gtk.ResponseType.OK:
            values = {k: entry.get_text().strip() for k, entry in fields.items()}
            values["broker"] = "llm-openai" if broker.get_active() else ""
            try:
                accounts.save(self.folder, values)
            except (ValueError, OSError) as error:
                warning.set_text(str(error))
                continue
            self.fill_routes()
            break
        popup.destroy()

    def route_settings(self):
        return self.folder / f"routes-{self.project_id}.json"

    def allowed_routes(self):
        try:
            value = json.loads(self.route_settings().read_text())
        except (FileNotFoundError, ValueError):
            return []
        return value if isinstance(value, list) and all(isinstance(v, str) for v in value) else []

    def configure_routes(self):
        popup, body = dialog(self, "External accounts allowed for Auto", "_Apply")
        current = self.allowed_routes()
        options = []
        for name in providers.routes():
            if name not in ("Auto", providers.LOCAL):
                option = Gtk.CheckButton(label=name)
                option.set_active(name in current)
                body.pack_start(option, False, False, 0)
                options.append(option)
        if not options:
            body.pack_start(label("No external accounts configured."), False, False, 0)
        popup.show_all()
        if popup.run() == Gtk.ResponseType.OK:
            path = self.route_settings()
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps([o.get_label() for o in options if o.get_active()]))
            temp.replace(path)
            self.model_caption()
        popup.destroy()

    def build_library(self):
        self.decisions = Gtk.ComboBoxText()
        self.compact_combo(self.decisions, 55)
        self.decisions.get_accessible().set_name("Current decisions")
        self.decisions.connect("changed", lambda *_: self.show_memory())
        self.library.pack_start(self.decisions, False, False, 0)
        self.evidence = textview("Decision and source")
        self.library.pack_start(scroll(self.evidence, 160), True, True, 0)
        self.correct = button("_Correct decision", lambda: self.edit(True))
        self.library.pack_start(row(button("_Add decision", lambda: self.edit(False)), self.correct),
                                False, False, 0)

    def new_project(self):
        popup, body = dialog(self, "New project", "_Create")
        name = Gtk.Entry(activates_default=True)
        field(body, "Project _name", name)
        popup.set_default_response(Gtk.ResponseType.OK)
        popup.show_all()
        name.grab_focus()
        if popup.run() == Gtk.ResponseType.OK and name.get_text().strip():
            title = name.get_text().strip()
            try:
                pid = str(self.store.project(title))
                if not self.projects.set_active_id(pid):
                    self.projects.append(pid, title)
                    self.projects.set_active_id(pid)
            except ValueError as error:
                self.notice(str(error))
        popup.destroy()

    def open_library(self):
        popup, body = dialog(self, "Project memory")
        body.pack_start(self.library, True, True, 0)
        popup.set_default_size(560, 440)
        popup.show_all()
        popup.run()
        body.remove(self.library)
        popup.destroy()

    def switch_project(self, *_):
        key = self.projects.get_active_id()
        if not key:
            return
        self.save_draft()
        self.project_id = int(key)
        (self.folder / "recent-project").write_text(key)
        self.chat_id = None
        chats = self.store.chats(self.project_id)
        recent = self.folder / f"recent-chat-{key}"
        saved = recent.read_text().strip() if recent.is_file() else ""
        selected = next((c["id"] for c in chats if str(c["id"]) == saved), None)
        self.open_chat(selected or (chats[0]["id"] if chats else self.store.create_chat(self.project_id)))

    def save_draft(self):
        if self.chat_id is not None:
            selection = [combo.get_active_id() for combo in (self.mode, self.route, self.model, self.effort)]
            self.drafts[self.chat_id] = (content(self.composer), self.attachments, *selection)
            path = self.folder / f"chat-{self.chat_id}-selection.json"
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps(selection))
            temp.replace(path)

    def open_chat(self, key):
        self.save_draft()
        self.chat_id = key
        (self.folder / f"recent-chat-{self.project_id}").write_text(str(key))
        selection = ["Assisted", "Auto", "Auto", "Auto"]
        try:
            saved = json.loads((self.folder / f"chat-{key}-selection.json").read_text())
            if isinstance(saved, list) and len(saved) == 4 and all(isinstance(v, str) for v in saved):
                selection = saved
        except (FileNotFoundError, ValueError):
            pass
        text, self.attachments, mode, route, model, effort = self.drafts.get(key, ("", [], *selection))
        self.composer.get_buffer().set_text(text)
        if not self.mode.set_active_id(mode):
            self.mode.set_active_id("Assisted")
        if not self.route.set_active_id(route):
            self.route.set_active_id("Auto")
        if not self.model.set_active_id(model):
            self.model.set_active_id("Auto")
        if not self.effort.set_active_id(effort):
            self.effort.set_active_id("Auto")
        self.refresh()
        if self.narrow:
            self.rail.hide()
        self.composer.grab_focus()

    def new_chat(self):
        self.open_chat(self.store.create_chat(self.project_id))

    def choose_chat(self, _, selected):
        if selected and not self.rebuilding and selected.chat_id != self.chat_id:
            self.open_chat(selected.chat_id)

    def refresh(self, note=None):
        items = self.store.memories(self.project_id)
        self.decisions.remove_all()
        for item in items:
            self.decisions.append(str(item["id"]), f'{item["subject"]} · #{item["id"]}')
        self.decisions.set_active(0 if items else -1)
        self.correct.set_sensitive(bool(items))
        self.rebuilding = True
        for child in self.chat_list.get_children():
            self.chat_list.remove(child)
        for chat in self.store.chats(self.project_id):
            item = Gtk.ListBoxRow()
            item.chat_id = chat["id"]
            caption = label(chat["title"])
            caption.set_ellipsize(Pango.EllipsizeMode.END)
            caption.set_max_width_chars(21)
            item.set_tooltip_text(chat["title"])
            item.add(caption)
            self.chat_list.add(item)
            if item.chat_id == self.chat_id:
                self.chat_title.set_text(chat["title"])
                self.chat_list.select_row(item)
        self.chat_list.show_all()
        self.rebuilding = False
        self.turns = self.store.turns(self.project_id, self.chat_id)
        self.draw_timeline()
        self.draw_chips()
        self.model_caption()
        running = bool(self.dispatch.active)
        self.send.set_sensitive(not running and self.loading_chat != self.chat_id)
        running_here = running and any(turn["id"] == self.dispatch.active[0] for turn in self.turns)
        for widget in (self.cancel, self.spinner):
            widget.set_no_show_all(not running_here)
            widget.set_visible(running_here)
        if running:
            self.spinner.start()
        else:
            self.spinner.stop()
        if self.loading_chat == self.chat_id:
            note = "Reading attachments…"
        if not note and running:
            note = "Preparing reply…" if running_here else "A reply is running in another chat."
        self.notice(note or self.attachment_errors.pop(self.chat_id, ""))

    def draw_timeline(self):
        for child in self.timeline.get_children():
            self.timeline.remove(child)
        for turn in self.turns:
            question = reading_label(turn["question"], "draft-text")
            question.set_halign(Gtk.Align.END)
            self.timeline.pack_start(question, False, False, 0)
            try:
                attached = json.loads(turn["context"]).get("attachments", [])
            except (ValueError, AttributeError):
                attached = []
            if attached:
                names = label(" · ".join(a["name"] for a in attached))
                names.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
                names.set_halign(Gtk.Align.END)
                self.timeline.pack_start(names, False, False, 0)
            reply = column(6)
            speaker = turn["route"].split(" · ")[0]
            if turn.get("model") and turn["model"] != "Auto":
                speaker += " · " + turn["model"]
            if turn.get("effort") and turn["effort"] != "Auto":
                speaker += " · " + turn["effort"]
            title = label(speaker)
            title.set_name("speaker")
            reply.add(title)
            if turn["stale"] and turn["status"] == "completed":
                reply.add(label("Needs revision · a cited decision changed"))
            answer = reading_label(turn["answer"] or turn.get("reason") or "Preparing reply…", "response")
            answer.get_accessible().set_name("Assistant reply")
            reply.add(answer)
            detail = action("dialog-information-symbolic", "View context and sources",
                            lambda t=turn: self.turn_details(t), "Context & sources")
            detail.set_halign(Gtk.Align.START)
            actions = row(detail)
            if turn["answer"]:
                def copy(text=turn["answer"]):
                    Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
                actions.add(action("edit-copy-symbolic", "Copy reply", copy))
            reply.add(actions)
            self.timeline.add(reply)
        self.timeline.show_all()
        self.stage.set_visible_child_name("history" if self.turns else "empty")
        def bottom():
            adj = self.stream.get_vadjustment()
            adj.set_value(max(0, adj.get_upper() - adj.get_page_size()))
            return False
        GLib.idle_add(bottom)

    def turn_details(self, turn):
        popup, body = dialog(self, f'Turn #{turn["id"]} · {turn["mode"]}')
        destination = turn["route"]
        if turn.get("model") and turn["model"] != "Auto":
            destination = destination.rsplit(" · ", 1)[0] + " · " + turn["model"]
        if turn.get("effort") and turn["effort"] != "Auto":
            destination += " · " + turn["effort"]
        body.pack_start(reading_label(destination, "speaker"), False, False, 0)
        view = textview("Prepared context")
        view.get_buffer().set_text(turn["context"])
        body.pack_start(scroll(view, 185), True, True, 0)
        sources = Gtk.ComboBoxText()
        sources.get_accessible().set_name("Cited versions")
        for mid in turn["memory_ids"]:
            fact = self.store.memory(self.project_id, mid)
            sources.append(str(mid), f'#{mid}   {fact["subject"]} · {fact["source_title"]}')
        sources.set_active(0)
        def open_selected():
            key = sources.get_active_id()
            if key:
                fact = self.store.memory(self.project_id, int(key))
                show_text(popup, fact["source_title"], fact["source_text"])
        if turn["memory_ids"]:
            body.pack_start(row(sources, button("Open _source", open_selected)), False, False, 0)
        popup.set_default_size(650, 380)
        popup.show_all()
        popup.run()
        popup.destroy()

    def show_memory(self):
        key = self.decisions.get_active_id()
        if not key:
            self.evidence.get_buffer().set_text("Add a decision and the document that supports it.")
            return
        m = self.store.memory(self.project_id, int(key))
        boundary = "Local only" if m["private"] else "Available to the selected mode"
        self.evidence.get_buffer().set_text(
            f'{m["subject"]}\n{m["value"]}\n\n{boundary}\n\n{m["source_title"]}\n{m["source_text"]}')

    def edit(self, correction):
        old = self.store.memory(self.project_id, int(self.decisions.get_active_id())) if correction else {}
        popup, body = dialog(self, "Correct decision" if correction else "Add decision", "_Save")
        subject, value, title = Gtk.Entry(), Gtk.Entry(), Gtk.Entry()
        for entry, key, caption in ((subject, "subject", "_Subject"), (value, "value", "_Decision"),
                                    (title, "source_title", "Source _title")):
            entry.set_text(old.get(key, ""))
            field(body, caption, entry)
        excerpt = textview("Source document", True)
        excerpt.get_buffer().set_text(old.get("source_text", ""))
        body.pack_start(label("Source document"), False, False, 0)
        body.pack_start(scroll(excerpt, 110), True, True, 0)
        warning = label("")
        def load():
            try:
                source = import_source(popup)
                if source:
                    title.set_text(source[0])
                    excerpt.get_buffer().set_text(source[1])
            except (OSError, ValueError) as error:
                warning.set_text(str(error))
        private = Gtk.CheckButton.new_with_mnemonic("Keep this decision _local only")
        private.set_active(old.get("private", False))
        body.pack_start(row(button("_Import text file", load), private), False, False, 0)
        body.pack_start(warning, False, False, 0)
        popup.set_default_size(540, 390)
        popup.show_all()
        subject.grab_focus()
        while popup.run() == Gtk.ResponseType.OK:
            try:
                mid = self.store.remember(self.project_id, subject.get_text(), value.get_text(),
                                          title.get_text(), content(excerpt), private.get_active(),
                                          previous=old.get("id"))
            except ValueError as error:
                warning.set_text(str(error))
                continue
            self.refresh("Decision saved.")
            self.decisions.set_active_id(str(mid))
            break
        popup.destroy()

    def prepare(self):
        question = content(self.composer).strip()
        if not question and self.attachments:
            question = "Read the attached documents."
        if not question:
            raise ValueError("Enter a message or attach a file.")
        mode = self.mode.get_active_id()
        route = providers.resolve_route(mode, self.route.get_active_id(), question, self.allowed_routes())
        external = route != providers.LOCAL
        facts = self.store.recall(self.project_id, question, public_only=external)
        previous = self.turns[-1] if self.turns else None
        if previous and question.lower().strip(" .!?") in {
                "continue", "resume", "continue the draft", "retome", "continuar", "retomar"}:
            prior_facts = [self.store.current_version(self.project_id, mid) for mid in previous["memory_ids"]]
            facts = list({m["id"]: m for m in [*prior_facts, *facts] if not external or not m["private"]}.values())
        history = []
        used = []
        for turn in self.turns[-4:]:
            if turn["stale"] or turn["status"] != "completed":
                continue
            if external and (turn["mode"] != mode or turn["route"] != route or any(
                    self.store.memory(self.project_id, mid)["private"] for mid in turn["memory_ids"])):
                continue
            prior_question = turn["question"][:900]
            try:
                docs = json.loads(turn["context"]).get("attachments", [])
            except (ValueError, AttributeError):
                docs = []
            if docs:
                snippets = [{"name": doc["name"][:120], "excerpt": doc["text"][:1200]} for doc in docs[:3]]
                prior_question += "\nEarlier attachment excerpts: " + json.dumps(snippets, ensure_ascii=False)
            history.append({"question": prior_question, "answer": turn["answer"][:1800]})
            used.extend(turn["memory_ids"])
        stale = sorted({tid for fact in facts for tid in self.store.stale_turn_ids(self.project_id, fact["id"])})
        packet = providers.prepare(mode, route, question, facts, stale_drafts=stale, history=history,
                                   attachments=self.attachments, private_memories=self.store.private_memories(self.project_id))
        packet["memory_ids"] = list(dict.fromkeys([*packet["memory_ids"], *used]))
        packet = providers.apply_model(packet, self.model.get_active_id(), self.effort.get_active_id())
        return question, mode, packet

    def send_message(self):
        if self.loading_chat == self.chat_id or self.dispatch.active:
            return
        try:
            question, mode, packet = self.prepare()
            if packet["route"] != providers.LOCAL and not self.confirm_remote(mode, packet):
                return
            self.dispatch.start(self.project_id, question, mode, packet, self.refresh, chat_id=self.chat_id)
            self.composer.get_buffer().set_text("")
            self.attachments = []
            self.refresh()
        except (ValueError, RuntimeError, OSError) as error:
            self.notice(str(error))

    def confirm_remote(self, mode, packet):
        popup, body = dialog(self, "Review message", "_Send")
        destination = packet["route"].rsplit(" · ", 1)[0]
        for value in (f'{mode} · {destination}', packet.get("effective_model"), packet.get("effective_effort"),
                      packet["coverage"]):
            if value:
                item = label(value)
                item.set_line_wrap(True)
                body.pack_start(item, False, False, 0)
        view = textview("Prepared context")
        view.get_buffer().set_text(packet["context"])
        body.pack_start(scroll(view, 200), True, True, 0)
        popup.set_default_size(640, 350)
        popup.show_all()
        accepted = popup.run() == Gtk.ResponseType.OK
        popup.destroy()
        return accepted

    def cancel_reply(self):
        self.dispatch.cancel()
        self.refresh("Reply stopped.")

    def close_desktop(self, *_):
        self.save_draft()
        self.dispatch.cancel()
        self.store.close()
        Gtk.main_quit()
        return False


def main():
    try:
        folder, lock = open_profile()
    except ValueError as error:
        popup = Gtk.MessageDialog(text=str(error), buttons=Gtk.ButtonsType.CLOSE)
        popup.run()
        popup.destroy()
        return
    window = Desktop(folder)
    window.show_all()
    try:
        Gtk.main()
    finally:
        lock.close()
