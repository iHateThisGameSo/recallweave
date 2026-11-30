import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from recallweave.runtime import Dispatcher
from recallweave.store import Store


class RuntimeTests(unittest.TestCase):
    def test_offline_worker_and_children_cannot_open_sockets(self):
        code = """
import errno
import socket
import subprocess
import sys
from recallweave.isolation import offline_worker
offline_worker()
probe = '''
import errno, socket
for family in (socket.AF_INET, socket.AF_INET6, socket.AF_UNIX):
    try:
        socket.socket(family, socket.SOCK_STREAM)
    except OSError as error:
        assert error.errno == errno.EPERM, error
    else:
        raise AssertionError("unexpected socket")
'''
exec(probe)
subprocess.run([sys.executable, '-c', probe], check=True)
"""
        subprocess.run([sys.executable, "-c", code], check=True, timeout=8)

    def test_abrupt_exit_reopens_pending_turn_without_replay(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "profile.db"
            code = """
import os, sys
from recallweave.store import Store
s = Store(sys.argv[1])
p = s.project('Linden')
s.begin(p, 'When?', 'local', 'Offline', 'source', [])
os._exit(7)
"""
            child = subprocess.run([sys.executable, "-c", code, str(path)])
            self.assertEqual(child.returncode, 7)
            s = Store(path)
            try:
                dispatcher = Dispatcher(s, None)
                turn, = s.turns(s.projects()[0]["id"])
                self.assertIsNone(dispatcher.active)
                self.assertEqual(turn["status"], "interrupted")
                self.assertIn("unknown", turn["reason"])
            finally:
                s.close()

    def test_worker_death_stops_helper_before_settling_turn(self):
        from queue import Queue
        from unittest.mock import patch
        import signal
        import time

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            marker = folder / "helper"
            script = """import os,signal,subprocess,sys
from pathlib import Path
child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
Path(sys.argv[1]).write_text(str(child.pid))
signal.pause()
"""
            original = subprocess.Popen
            def launch(_argv, **kwargs):
                return original([sys.executable, "-c", script, str(marker)], **kwargs)
            store = Store(folder / "projects.db")
            events = Queue()
            dispatcher = Dispatcher(store, lambda *args: events.put(args))
            project = store.project("Night ferry")
            try:
                with patch("recallweave.runtime.subprocess.Popen", side_effect=launch):
                    dispatcher.start(project, "Draft", "Offline",
                                     dict(route="local", context="brief", memory_ids=[]), lambda: None)
                    proc = dispatcher.active[1]
                    deadline = time.monotonic() + 5
                    while not marker.exists() and time.monotonic() < deadline:
                        time.sleep(0.01)
                    helper = int(marker.read_text())
                    os.kill(proc.pid, signal.SIGKILL)
                    callback, *args = events.get(timeout=5)
                    callback(*args)
                    stat = Path(f"/proc/{helper}/stat")
                    while stat.exists() and stat.read_text().split()[2] != "Z" and time.monotonic() < deadline:
                        time.sleep(0.01)
                    self.assertTrue(not stat.exists() or stat.read_text().split()[2] == "Z")
                    self.assertEqual(store.turns(project)[0]["status"], "interrupted")
            finally:
                if dispatcher.active:
                    dispatcher.cancel()
                store.close()
