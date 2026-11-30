#!/usr/bin/python3
"""Exercise an installed RecallWeave workspace via Linux accessibility in a disposable profile."""
import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile
from threading import Event, Thread
import time

import gi
gi.require_version("Atspi", "2.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Atspi, Gdk, GLib


LOCAL = "Local recall · this device"
FIRST = "Draft the Harbor launch deadline and cite its source."
SECOND = "What is the current Harbor launch deadline? Cite the source and identify the draft needing revision."
OTHER = "What do we know about the Moonstone observatory?"
ATTACHED = "The survey team packed an amber field badge."


def until(check, description, timeout=12):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = check()
        except GLib.Error:
            result = None  # A refreshed GTK subtree can invalidate the previous accessible.
        if result:
            return result
        time.sleep(0.06)
    raise RuntimeError(f"Timed out waiting for {description}")


def children(node):
    return [node.get_child_at_index(i) for i in range(node.get_child_count())]


def descend(node):
    yield node
    for child in children(node):
        if child:
            yield from descend(child)


def matches(node, role, name):
    return node.get_role_name() == role and node.get_name() == name


def chord(modifier, key):
    keymap = Gdk.Keymap.get_for_display(Gdk.Display.get_default())
    for symbol, kind in ((modifier, Atspi.KeySynthType.PRESS), (key, Atspi.KeySynthType.PRESSRELEASE),
                         (modifier, Atspi.KeySynthType.RELEASE)):
        found, entries = keymap.get_entries_for_keyval(symbol)
        if not found or not Atspi.generate_keyboard_event(entries[0].keycode, None, kind):
            raise RuntimeError("Keyboard shortcut unavailable")


class Session:
    def __init__(self, launcher, profile):
        self.launcher, self.profile = launcher, profile

    def start(self):
        self.process = subprocess.Popen([self.launcher], env={
            **os.environ, "XDG_DATA_HOME": self.profile, "GTK_MODULES": "gail:atk-bridge", "LC_MESSAGES": "C"})
        def application():
            if self.process.poll() is not None:
                raise RuntimeError("Desktop exited during startup")
            return next((app for app in children(Atspi.get_desktop(0))
                         if app and app.get_process_id() == self.process.pid and app.get_child_count()), None)
        self.app = until(application, "RecallWeave window")
        self.find("text", "Message")

    def all(self, role, name, under=None):
        return [n for n in descend(under or self.app) if matches(n, role, name)]

    def find(self, role, name, under=None):
        return until(lambda: self.all(role, name, under), f"{role} {name}")[0]

    def click(self, name, under=None, last=False):
        controls = until(lambda: self.all("push button", name, under), name)
        if not controls[-1 if last else 0].do_action(0):
            raise RuntimeError(f"Button unavailable: {name}")

    def input(self, name, value, under=None):
        if not self.find("text", name, under).set_text_contents(value):
            raise RuntimeError(f"Field unavailable: {name}")

    def text(self, name, under=None):
        return Atspi.Text.get_text(self.find("text", name, under), 0, -1)

    def select(self, combo, value):
        options = [node.get_name() for node in descend(combo) if node.get_role_name() == "menu item"]
        if value not in options or not combo.select_child(options.index(value)):
            raise RuntimeError(f"Cannot select {value} from {options}")

    def settings(self, mode, route, model=None, effort=None, *, check=False):
        toggle = self.find("toggle button", "Model settings")
        if not toggle.do_action(0):
            raise RuntimeError("Model settings unavailable")
        fields = {key: self.find("combo box", key) for key in ("Provider and account", "Model",
                                                                "Reasoning effort", "Privacy mode")}
        expected = {"Privacy mode": mode, "Provider and account": route, "Model": model or "Auto",
                    "Reasoning effort": effort or "Auto"}
        for key, value in expected.items():
            combo = fields[key]
            if not check and (key in ("Privacy mode", "Provider and account") or value != "Auto"):
                self.select(combo, value)
            chosen = combo.get_selected_child(0)
            if not chosen or chosen.get_name() != value:
                raise RuntimeError(f"Unexpected selection for {key}; expected {value}")
        toggle.do_action(0)

    def decision(self, first):
        self.click("Project memory")
        library = self.find("dialog", "Project memory")
        action = "Add decision" if first else "Correct decision"
        self.click(action, library)
        dlg = self.find("dialog", action)
        self.input("Subject", "Harbor launch deadline", dlg)
        self.input("Decision", "14 August" if first else "28 August", dlg)
        self.input("Source title", "Proposal.txt" if first else "Amendment.txt", dlg)
        self.input("Source document", "Approved launch: 14 August." if first else
                   "Both reviewers approved moving the Harbor launch to 28 August.", dlg)
        self.click("Save", dlg)
        until(lambda: ("Proposal.txt" if first else "Amendment.txt") in self.text("Decision and source", library),
              "saved decision")
        self.click("Close", library)
        until(lambda: not self.all("dialog", "Project memory"), "return to conversation")

    def attach(self, path):
        self.click("Attach files")
        chooser = until(lambda: next((w for w in children(self.app) if w.get_role_name() == "file chooser"), None),
                        "attachment chooser")
        chord(Gdk.KEY_Control_L, Gdk.KEY_l)
        entry = until(lambda: next((n for n in descend(chooser) if n.get_role_name() == "text"
                                    and n.get_state_set().contains(Atspi.StateType.SHOWING)), None),
                      "file chooser location")
        if not entry.set_text_contents(str(path)):
            raise RuntimeError("Could not enter the attachment path")
        self.click("Attach", chooser)
        self.find("push button", "Remove " + path.name)

    def send(self, question, remote=False, before_send=None):
        self.input("Message", question)
        if not remote and before_send:
            before_send()
        self.click("Send message")
        if remote:
            dlg = self.find("dialog", "Review message")
            preview = self.text("Prepared context", dlg)
            if before_send:
                before_send()
            self.click("Send", dlg)
            until(lambda: not self.all("dialog", "Review message"), "accepted remote briefing")
            return preview
        return None

    def replies(self):
        return [Atspi.Text.get_text(n, 0, -1) for n in self.all("label", "Assistant reply")]

    def reply(self, count, day=None):
        def ready():
            if self.all("dialog", "Review message"):
                raise RuntimeError("Local dispatch unexpectedly opened a remote confirmation")
            values = self.replies()
            if len(values) != count or not values[-1] or values[-1] == "Preparing reply…":
                return None
            text = values[-1]
            if day and not re.search(rf"(?i)\b({day}(?:th)?\s+(?:of\s+)?aug(?:ust)?|aug(?:ust)?\s+{day})(?:th)?\b", text):
                raise RuntimeError(f"Reply omitted expected date: {text}")
            return text
        return until(ready, f"completed reply {count}", 180)

    def context(self, tid, mode):
        self.click("View context and sources", last=True)
        dlg = self.find("dialog", f"Turn #{tid} · {mode}")
        return dlg, self.text("Prepared context", dlg)

    def chat(self, title):
        sidebar = self.find("list box", "Conversations")
        node = self.find("label", title, sidebar)
        while node.get_role_name() != "list item":
            node = node.get_parent()
        if not sidebar.select_child(node.get_index_in_parent()):
            raise RuntimeError(f"Could not open chat {title}")

    def close(self):
        frame = self.find("frame", "RecallWeave")
        close = self.all("push button", "Close", frame)
        if close:
            close[0].do_action(0)
        elif Gdk.Display.get_default().__gtype__.name == "GdkX11Display":
            # A nested X server may have no window manager. Send its standard close request
            # directly to this app's top-level window, checking both name and process ID.
            from Xlib import X, display, protocol
            connection = display.Display()
            try:
                atom = connection.intern_atom("_NET_WM_PID")
                def owned(window):
                    pid = window.get_full_property(atom, X.AnyPropertyType)
                    return pid and int(pid.value[0]) == self.process.pid and window.get_wm_name() == "RecallWeave"
                window = next(w for w in connection.screen().root.query_tree().children if owned(w))
                event = protocol.event.ClientMessage(window=window, client_type=connection.intern_atom("WM_PROTOCOLS"),
                    data=(32, [connection.intern_atom("WM_DELETE_WINDOW"), X.CurrentTime, 0, 0, 0]))
                window.send_event(event)
                connection.sync()
            finally:
                connection.close()
        else:
            chord(Gdk.KEY_Alt_L, Gdk.KEY_F4)
        self.process.wait(timeout=8)


def exercise(ui, route_a, route_b, mode):
    ui.start()
    ui.click("New project")
    dlg = ui.find("dialog", "New project")
    ui.input("Project name", "Harbor field study", dlg)
    ui.click("Create", dlg)
    ui.decision(True)
    ui.settings(mode, route_a, route_a.rsplit(" · ", 1)[-1] if route_a != LOCAL else None,
                "low" if route_a != LOCAL else None)
    attachment = Path(ui.profile) / "field-note.txt"
    attachment.write_text(ATTACHED, encoding="utf-8")
    ui.attach(attachment)
    ui.click("Remove " + attachment.name)
    until(lambda: not ui.all("push button", "Remove " + attachment.name), "removed attachment")
    ui.attach(attachment)
    preview = ui.send(FIRST, route_a != LOCAL)
    first = ui.reply(1, 14)
    assert "proposal" in first.casefold(), first
    detail, stored = ui.context(1, mode)
    assert ATTACHED in stored and attachment.name in stored and "14 August" in stored
    assert preview is None or stored == preview
    ui.click("Close", detail)
    print("Attachment selected, removed, reattached and delivered with the first sourced reply.", flush=True)

    ui.decision(False)
    stale = "Needs revision · a cited decision changed"
    ui.find("label", stale)
    ui.close()
    ui.start()
    ui.find("label", stale)
    ui.settings(mode, route_a, route_a.rsplit(" · ", 1)[-1] if route_a != LOCAL else None,
                "low" if route_a != LOCAL else None, check=True)
    ui.settings(mode, route_b, route_b.rsplit(" · ", 1)[-1] if route_b != LOCAL else None,
                "low" if route_b != LOCAL else None)
    preview = ui.send(SECOND, route_b != LOCAL)
    answer = ui.reply(2, 28)
    assert "amendment" in answer.casefold() and re.search(r"(?is)draft.{0,55}?(?<!\d)1(?!\d)", answer), answer
    assert ui.replies()[0] == first
    detail, stored = ui.context(2, mode)
    assert "28 August" in stored and "14 August" not in stored
    assert preview is None or stored == preview
    ui.click("Open source", detail)
    source = ui.find("dialog", "Amendment.txt")
    assert "Both reviewers" in ui.text("Amendment.txt", source)
    ui.click("Close", source)
    ui.click("Close", detail)
    print("Restart retained the stale draft. Two replies share the timeline; the latest cites the revised source.",
          flush=True)

    ui.click("New chat")
    until(lambda: not ui.replies(), "empty new chat")
    ui.settings("Offline", LOCAL)
    ui.send(OTHER)
    assert ui.reply(1) == "No current facts were selected."
    assert not ui.all("label", FIRST, ui.find("filler", "Conversation history"))
    detail, stored = ui.context(3, "Offline")
    briefing = json.loads(stored)
    assert not briefing.get("history") and not briefing.get("attachments")
    assert FIRST not in stored and SECOND not in stored
    ui.click("Close", detail)
    ui.chat(FIRST)
    until(lambda: len(ui.replies()) == 2, "reopened original conversation")
    ui.chat(OTHER)
    until(lambda: len(ui.replies()) == 1, "second conversation")
    print("New chat is isolated. Both sidebar titles restore their own timeline.", flush=True)

    if route_b != LOCAL:
        for share, visible in (("Assisted", False), ("Authorized", True)):
            ui.settings(share, route_b)
            ui.input("Message", "Send the Harbor deadline to reader@example.org.")
            ui.click("Send message")
            dlg = ui.find("dialog", "Review message")
            briefing = ui.text("Prepared context", dlg)
            assert ("reader@example.org" in briefing) == visible
            assert ("[email]" in briefing) != visible
            ui.click("Cancel", dlg)
        ui.settings("Offline", route_b)
        ui.click("Send message")
        ui.find("label", "Offline tasks can only use local recall.")
        print("Remote preview masks email in Assisted, preserves it in Authorized and refuses Offline delivery.",
              flush=True)

    ui.settings("Offline", "Auto")
    killed = Event()
    path = Path(f"/proc/{ui.process.pid}/task/{ui.process.pid}/children")
    def interrupt_worker():
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            for pid in path.read_text().split():
                try:
                    if b"recallweave.worker" in Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0"):
                        os.kill(int(pid), signal.SIGKILL)
                        killed.set()
                        return
                except FileNotFoundError:
                    pass
            time.sleep(0.001)
    ui.send("Recall the Harbor launch deadline.", before_send=lambda: Thread(target=interrupt_worker, daemon=True).start())
    assert killed.wait(6)
    assert "Delivery unknown" in ui.reply(2)
    ui.close()
    ui.start()
    assert "Delivery unknown" in ui.reply(2)
    ui.chat(FIRST)
    until(lambda: ui.replies() == [first, answer], "intact original conversation")
    print("Worker SIGKILL survived reopening with no replay. The other conversation stayed intact.", flush=True)
    ui.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("route_a")
    parser.add_argument("route_b")
    parser.add_argument("--mode", default="Offline", choices=("Offline", "Assisted", "Authorized"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="recallweave-demo-") as profile:
        ui = Session(args.launcher.resolve(), profile)
        try:
            exercise(ui, args.route_a, args.route_b, args.mode)
        finally:
            if hasattr(ui, "process") and ui.process.poll() is None:
                ui.process.terminate()
                ui.process.wait(timeout=5)


if __name__ == "__main__":
    main()
