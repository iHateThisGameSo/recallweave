#!/usr/bin/python3
"""Drive the installed GTK application through AT-SPI in a fresh Linux profile."""
import argparse
import os
import re
from pathlib import Path
import signal
import subprocess
import tempfile
from threading import Event, Thread
import time
import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi


def until(check, description, timeout=12):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = check()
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


class Session:
    def __init__(self, launcher, profile):
        self.launcher = launcher
        self.profile = profile

    def start(self):
        self.process = subprocess.Popen([self.launcher], env={
            **os.environ, "XDG_DATA_HOME": self.profile, "GTK_MODULES": "gail:atk-bridge"})
        def application():
            if self.process.poll() is not None:
                raise RuntimeError("Desktop exited during startup")
            return next((app for app in children(Atspi.get_desktop(0))
                         if app and app.get_process_id() == self.process.pid and app.get_child_count()), None)
        self.app = until(application, "RecallWeave window")

    def find(self, role, name, under=None):
        return until(lambda: next((n for n in descend(under or self.app)
                                   if n.get_role_name() == role and n.get_name() == name), None),
                     f"{role} {name}")

    def click(self, name, under=None):
        widget = self.find("push button", name, under)
        if not widget.do_action(0):
            raise RuntimeError(f"Button unavailable: {name}")

    def input(self, name, value, under=None):
        widget = self.find("text", name, under)
        if not widget.set_text_contents(value):
            raise RuntimeError(f"Field unavailable: {name}")

    def text(self, name, under=None):
        return Atspi.Text.get_text(self.find("text", name, under), 0, -1)

    def tab(self, index):
        self.find("page tab list", "").select_child(index)

    def select(self, name, option):
        menu = self.find("combo box", name)
        options = [node for node in descend(menu) if node.get_role_name() == "menu item"]
        index = next(i for i, item in enumerate(options) if item.get_name() == option)
        if not menu.select_child(index):
            raise RuntimeError(f"Could not select {option}")

    def decision(self, new):
        self.tab(1)
        action = "Add decision" if new else "Correct decision"
        self.click(action)
        dlg = self.find("dialog", action)
        self.input("Subject", "Harbor launch deadline", dlg)
        self.input("Decision", "14 August" if new else "28 August", dlg)
        self.input("Source title", "Proposal.txt" if new else "Amendment.txt", dlg)
        self.input("Source document", "Approved launch: 14 August." if new else
                   "Both reviewers approved moving the Harbor launch to 28 August.", dlg)
        self.click("Save", dlg)
        until(lambda: "August" in self.text("Decision and source"), "saved decision")

    def send(self, question, before_send=None):
        self.input("Message", question)
        self.click("Review message")
        dlg = self.find("dialog", "Review message")
        preview = self.text("Prepared context", dlg)
        if before_send:
            before_send()
        self.click("Send", dlg)
        return preview

    def close(self):
        self.click("Close", self.find("frame", "RecallWeave"))
        self.process.wait(timeout=8)


def exercise(ui, route_a, route_b, mode):
    ui.start()
    ui.click("New project")
    dlg = ui.find("dialog", "New project")
    ui.input("Project name", "Harbor field study", dlg)
    ui.click("Create", dlg)
    ui.decision(True)
    ui.tab(0)
    ui.select("Privacy mode", mode)
    ui.select("Provider and account", route_a)
    preview = ui.send("Draft one sentence with the Harbor launch deadline and cite its source.")
    assert "14 August" in preview
    def reply_with_date(day):
        text = ui.text("Selected turn")
        if "Delivery unknown" in text or "failed." in text.lower() or "unavailable" in text.lower():
            raise RuntimeError(text)
        return text if re.search(rf"(?i)\b({day}(?:th)?\s+(?:of\s+)?aug(?:ust)?|aug(?:ust)?\s+{day})(?:th)?\b", text) else None
    first_reply = until(lambda: reply_with_date(14), "draft from provider A", 180)
    assert "proposal" in first_reply.casefold(), first_reply
    ui.decision(False)
    ui.tab(0)
    assert "Needs revision" in ui.text("Selected turn")
    ui.close()
    ui.start()
    ui.tab(0)
    assert "Needs revision" in ui.text("Selected turn")
    ui.select("Privacy mode", mode)
    ui.select("Provider and account", route_b)
    preview = ui.send("What is the current Harbor launch deadline? Cite the source and identify the draft that needs revision.")
    assert "28 August" in preview and "14 August" not in preview
    answer = until(lambda: reply_with_date(28), "corrected answer from provider B", 180)
    assert "amendment" in answer.casefold(), answer
    assert re.search(r"(?is)draft.{0,55}?(?<!\d)1(?!\d)", answer.split("\n\n", 1)[-1]), answer
    ui.click("View context and sources")
    detail = ui.find("dialog", f"Turn #2 · {mode}")
    assert ui.text("Prepared context", detail) == preview
    ui.click("Open source", detail)
    source = ui.find("dialog", "Amendment.txt")
    assert "Both reviewers" in ui.text("Amendment.txt", source)
    ui.click("Close", source)
    ui.click("Close", detail)
    print("Provider A draft cited the original value. After reopening, B returned the corrected date.")
    print("The saved briefing matched the preview. The cited revision opened its local source.")
    print(answer, flush=True)

    if mode != "Offline":
        ui.select("Provider and account", route_b)
        for share, visible in (("Assisted", False), ("Authorized", True)):
            ui.select("Privacy mode", share)
            ui.input("Message", "Send the Harbor deadline to reader@example.org.")
            ui.click("Review message")
            dlg = ui.find("dialog", "Review message")
            briefing = ui.text("Prepared context", dlg)
            assert ("reader@example.org" in briefing) == visible
            assert ("[email]" in briefing) != visible
            ui.click("Cancel", dlg)
        ui.select("Privacy mode", "Offline")
        ui.click("Review message")
        ui.find("label", "Offline tasks can only use local recall.")
        print("Assisted masked the synthetic email; Authorized preserved it. Offline refused the external route.")
    ui.select("Privacy mode", "Offline")
    ui.select("Provider and account", "Auto")
    killed = Event()
    path = Path(f"/proc/{ui.process.pid}/task/{ui.process.pid}/children")
    def interrupt_worker():
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            for pid in path.read_text().split():
                try:
                    args = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
                    if b"recallweave.worker" in args:
                        os.kill(int(pid), signal.SIGKILL)
                        killed.set()
                        return
                except FileNotFoundError:
                    pass
            time.sleep(0.001)
    ui.send("Recall the Harbor launch deadline.", lambda: Thread(target=interrupt_worker, daemon=True).start())
    assert killed.wait(6)
    until(lambda: "Delivery unknown" in ui.text("Selected turn"), "interrupted worker")
    ui.close()
    ui.start()
    assert "Delivery unknown" in ui.text("Selected turn")
    print("Worker SIGKILL left an interrupted turn after reopening, with no replay.")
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
