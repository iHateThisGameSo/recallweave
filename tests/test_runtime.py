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
