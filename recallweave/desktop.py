"""Native Linux interface for sourced project conversations."""
import json
import os

import gi

gi.require_version("Pango", "1.0")
from gi.repository import GLib, Pango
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
        self.project_id = None
        self.set_default_size(860, 680)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.connect("delete-event", self.close_desktop)
        header = Gtk.HeaderBar(title="RecallWeave", show_close_button=True)
        self.set_titlebar(header)
        header.pack_end(button("_Accounts…", self.configure_accounts))
        self.projects = Gtk.ComboBoxText()
        self.compact_combo(self.projects, 20)
        self.projects.get_accessible().set_name("Project")
        header.pack_start(self.projects)
        header.pack_start(button("_New project", self.new_project))
        self.projects.connect("changed", self.switch_project)
        shell = column()
        shell.set_border_width(14)
        self.add(shell)
        tabs = Gtk.Notebook()
        shell.pack_start(tabs, True, True, 0)
        self.chat = column()
        self.chat.set_border_width(12)
        self.library = column()
        self.library.set_border_width(12)
        tabs.append_page(self.chat, label("Conversation"))
        tabs.append_page(self.library, label("Decisions"))
        self.status = label("")
        self.status.set_line_wrap(True)
        shell.pack_end(self.status, False, False, 0)
        self.build_chat()
        self.build_library()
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

    @staticmethod
    def compact_combo(combo, characters):
        for cell in combo.get_cells():
            cell.set_property("ellipsize", Pango.EllipsizeMode.END)
            cell.set_property("max-width-chars", characters)
        combo.set_popup_fixed_width(False)

    def build_chat(self):
        self.history = Gtk.ComboBoxText()
        self.compact_combo(self.history, 65)
        self.history.get_accessible().set_name("Conversation turns")
        self.history.connect("changed", lambda *_: self.show_turn())
        self.chat.pack_start(self.history, False, False, 0)
        self.transcript = textview("Selected turn")
        self.chat.pack_start(scroll(self.transcript, 110), True, True, 0)
        self.details = button("View _context and sources", self.turn_details)
        self.include = Gtk.CheckButton.new_with_mnemonic("Include selected turn in next _request")
        self.chat.pack_start(row(self.details, self.include), False, False, 0)
        self.composer = textview("Message", True)
        self.chat.pack_start(label("Message"), False, False, 0)
        self.chat.pack_start(scroll(self.composer, 66), False, False, 0)
        self.mode = Gtk.ComboBoxText()
        for name in ("Assisted", "Offline", "Authorized"):
            self.mode.append(name, name)
        self.mode.set_active(0)
        self.route = Gtk.ComboBoxText()
        for name in providers.routes():
            self.route.append(name, name)
        self.route.set_active_id("Auto")
        self.mode.get_accessible().set_name("Privacy mode")
        self.compact_combo(self.route, 32)
        self.route.get_accessible().set_name("Provider and account")
        self.chat.pack_start(row(label("Privacy"), self.mode, button("Auto _routes…", self.configure_routes)),
                             False, False, 0)
        self.chat.pack_start(row(label("Provider"), self.route), False, False, 0)
        self.send = button("_Review message", self.review)
        self.cancel = button("_Stop reply", self.cancel_reply)
        self.spinner = Gtk.Spinner()
        self.chat.pack_start(row(self.send, self.cancel, self.spinner), False, False, 0)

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
            self.route.remove_all()
            for name in providers.routes():
                self.route.append(name, name)
            self.route.set_active_id("Auto")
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
                self.status.set_text(str(error))
        popup.destroy()

    def switch_project(self, *_):
        key = self.projects.get_active_id()
        if not key:
            return
        self.project_id = int(key)
        (self.folder / "recent-project").write_text(key)
        self.include.set_active(False)
        self.composer.get_buffer().set_text("")
        self.mode.set_active_id("Assisted")
        self.route.set_active_id("Auto")
        self.refresh()

    def refresh(self, note=None):
        items = self.store.memories(self.project_id)
        self.decisions.remove_all()
        for item in items:
            self.decisions.append(str(item["id"]), f'{item["subject"]} · #{item["id"]}')
        self.decisions.set_active(0 if items else -1)
        self.correct.set_sensitive(bool(items))
        turns = self.store.turns(self.project_id)
        self.turns = {str(t["id"]): t for t in turns}
        self.history.remove_all()
        for turn in turns:
            title = "Needs revision" if turn["stale"] and turn["status"] == "completed" else turn["status"].capitalize()
            self.history.append(str(turn["id"]), f'#{turn["id"]}   {turn["route"]}   ·   {title}')
        self.history.set_active(len(turns) - 1)
        self.show_turn()
        self.details.set_sensitive(bool(turns))
        self.include.set_active(False)
        self.include.set_sensitive(bool(turns))
        running = bool(self.dispatch.active)
        self.send.set_sensitive(not running)
        self.cancel.set_sensitive(running)
        if running:
            self.spinner.start()
        else:
            self.spinner.stop()
        self.status.set_text(note or ("Preparing reply…" if running else ""))

    def selected_turn(self):
        return getattr(self, "turns", {}).get(self.history.get_active_id())

    def show_turn(self):
        turn = self.selected_turn()
        if not turn:
            message = "Start a conversation or add a sourced decision."
        else:
            state = "Needs revision · a cited decision has changed.\n\n" if turn["stale"] and turn["status"] == "completed" else ""
            reply = turn["answer"] or turn.get("reason") or turn["status"]
            message = f'{state}You\n{turn["question"]}\n\n{turn["route"]}\n{reply}'
        self.transcript.get_buffer().set_text(message)

    def turn_details(self):
        turn = self.selected_turn()
        if not turn:
            return
        popup, body = dialog(self, f'Turn #{turn["id"]} · {turn["mode"]}')
        body.pack_start(label(turn["route"]), False, False, 0)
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
        if not question:
            raise ValueError("Enter a message.")
        mode = self.mode.get_active_id()
        choice = self.route.get_active_id()
        route = providers.resolve_route(mode, choice, question, self.allowed_routes())
        external = route != providers.LOCAL
        facts = self.store.recall(self.project_id, question, public_only=external)
        parts = [question]
        previous = self.selected_turn()
        if previous and question.lower().strip(" .!?") in {
                "continue", "resume", "continue the draft", "retome", "continuar", "retomar"}:
            previous_facts = [self.store.current_version(self.project_id, mid)
                              for mid in previous["memory_ids"]]
            facts = list({m["id"]: m for m in [*previous_facts, *facts]
                          if not external or not m["private"]}.values())
        if self.include.get_active() and previous:
            if previous["stale"] or previous["status"] != "completed":
                raise ValueError("Choose a completed, current turn to include.")
            parts.append(f'User-selected earlier turn:\n{previous["question"]}\n{previous["answer"]}')
        stale = sorted({turn for fact in facts if not external or not fact["private"]
                        for turn in self.store.stale_turn_ids(self.project_id, fact["id"])})
        packet = providers.prepare(mode, route, "\n\n".join(parts), facts,
                                   stale_drafts=stale,
                                   private_memories=self.store.private_memories(self.project_id))
        if self.include.get_active() and previous:
            if packet["route"] != providers.LOCAL and any(
                    self.store.memory(self.project_id, mid)["private"] for mid in previous["memory_ids"]):
                raise ValueError("This turn used a local-only decision. Start from current decisions instead.")
            packet["memory_ids"] = list(dict.fromkeys([*packet["memory_ids"], *previous["memory_ids"]]))
        return question, mode, packet

    def review(self):
        try:
            question, mode, packet = self.prepare()
        except (ValueError, RuntimeError, OSError) as error:
            self.status.set_text(str(error))
            return
        popup, body = dialog(self, "Review message", "_Send")
        body.pack_start(label(f'{mode}   ·   {packet["route"]}'), False, False, 0)
        coverage = label(packet["coverage"])
        coverage.set_line_wrap(True)
        body.pack_start(coverage, False, False, 0)
        view = textview("Prepared context")
        view.get_buffer().set_text(packet["context"])
        body.pack_start(scroll(view, 200), True, True, 0)
        popup.set_default_size(640, 350)
        popup.show_all()
        accepted = popup.run() == Gtk.ResponseType.OK
        popup.destroy()
        if accepted:
            try:
                self.dispatch.start(self.project_id, question, mode, packet, self.refresh)
                self.composer.get_buffer().set_text("")
                self.refresh()
            except (ValueError, OSError) as error:
                self.status.set_text(str(error))

    def cancel_reply(self):
        self.dispatch.cancel()
        self.refresh("Reply stopped.")

    def close_desktop(self, *_):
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
