"""Durable turn dispatch for a single desktop profile."""
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from threading import Thread, Timer


def open_profile():
    os.umask(0o077)
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    folder = data / "recallweave"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = (folder / "desktop.lock").open("a")
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fd.close()
        raise ValueError("This profile is already open.") from None
    return folder, fd


class Dispatcher:
    def __init__(self, store, schedule):
        self.store = store
        self.schedule = schedule
        self.active = None
        for project in store.projects():
            for turn in store.turns(project["id"]):
                if turn["status"] == "pending":
                    store.interrupt(turn["id"], "Desktop stopped. Delivery unknown. No automatic retry.")

    def start(self, project, question, mode, packet, done, *, chat_id=None):
        if self.active:
            raise ValueError("A reply is already in progress.")
        if chat_id is not None and packet.get("chat_id", chat_id) != chat_id:
            raise ValueError("This briefing belongs to a different chat.")
        chat_id = packet.get("chat_id", chat_id)
        options = {key: packet[key] for key in ("model", "effort") if packet.get(key) is not None}
        turn = self.store.begin(project, question, packet["route"], mode, packet["context"],
                                packet["memory_ids"], chat_id=chat_id, **options)
        try:
            process = subprocess.Popen(
                [sys.executable, "-m", "recallweave.worker", str(os.getpid())],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, start_new_session=True)
        except OSError:
            self.store.interrupt(turn, "Could not start the local worker.")
            raise
        self.active = (turn, process)
        request = {key: packet[key] for key in ("route", "context")}
        request.update(mode=mode, **options)

        def wait():
            try:
                output, _ = process.communicate(json.dumps(request), timeout=180)
                if process.returncode != 0:
                    self.kill(process)
                result = json.loads(output)
            except subprocess.TimeoutExpired:
                self.kill(process)
                process.communicate()
                result = {"error": "Provider timed out. Delivery unknown."}
            except (OSError, ValueError):
                self.kill(process)
                result = {"error": "Worker stopped. Delivery unknown."}
            self.schedule(self._complete, turn, result, done)

        Thread(target=wait, daemon=True).start()
        return turn

    def chat(self, request, done, progress):
        """Persist the outgoing turn before launching its cancellable local planner."""
        from . import boundary, ollama
        if self.active:
            raise ValueError("A reply is already in progress.")
        boundary.ensure_persistable(request["question"], request["attachments"])
        turn = self.store.begin(request["project"], request["question"], "Ollama", request["mode"],
                                "{}", [], chat_id=request["chat"], model=ollama.model_name())
        try:
            process = subprocess.Popen([sys.executable, "-m", "recallweave.worker", str(os.getpid())],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, start_new_session=True)
        except OSError:
            self.store.interrupt(turn, "Could not start the local planner.")
            raise
        self.active = (turn, process)
        def read():
            result = {"error": "Worker stopped. Delivery unknown."}
            timer = Timer(200, self.kill, args=(process,))
            timer.daemon = True
            timer.start()
            try:
                with process.stdin as pipe:
                    json.dump(dict(request, turn=turn, operation="chat"), pipe)
                with process.stdout as pipe:
                    for line in pipe:
                        event = json.loads(line)
                        if "ready" in event or "text" in event:
                            self.schedule(self._progress, turn, progress, event)
                        else:
                            result = event
                if process.wait() != 0:
                    self.kill(process)
            except (OSError, ValueError):
                self.kill(process)
            finally:
                timer.cancel()
                process.wait()
            self.schedule(self._complete, turn, result, done)
        Thread(target=read, daemon=True).start()
        return turn

    def _progress(self, turn, callback, event):
        if self.active and self.active[0] == turn:
            callback(turn, event)
        return False

    @staticmethod
    def kill(process):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def _complete(self, turn, result, done):
        if self.active and self.active[0] == turn:
            self.active = None
            if isinstance(result, dict) and isinstance(result.get("answer"), str):
                self.store.finish(turn, result["answer"], result.get("public_answer"))
            else:
                error = result.get("error") if isinstance(result, dict) else None
                self.store.interrupt(turn, error if isinstance(error, str) else "Unknown worker result.")
            done()
        return False

    def cancel(self):
        if self.active:
            turn, process = self.active
            self.kill(process)
            self.active = None
            self.store.interrupt(turn, "Interrupted locally. External delivery may have occurred.")
