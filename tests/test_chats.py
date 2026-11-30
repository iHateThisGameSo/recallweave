"""Conversation migration, project isolation and destination metadata."""
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from recallweave.runtime import Dispatcher
from recallweave.store import Store


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "memory.db"

    def open(self):
        store = Store(self.path)
        self.addCleanup(store.close)
        return store

    def test_migration_preserves_turns_sources_order_status_and_project_scope(self):
        db = sqlite3.connect(self.path)
        db.executescript("""
            CREATE TABLE projects(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
            CREATE TABLE turns(id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id),
                request_id TEXT, question TEXT NOT NULL, route TEXT NOT NULL, mode TEXT NOT NULL,
                context TEXT NOT NULL, answer TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(project_id, request_id));
            CREATE TABLE versions(id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id),
                previous INTEGER UNIQUE REFERENCES versions(id), subject TEXT NOT NULL, value TEXT NOT NULL,
                source_title TEXT NOT NULL, source_text TEXT NOT NULL, private INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE turn_versions(turn_id INTEGER, version_id INTEGER, position INTEGER);
            INSERT INTO projects VALUES (1,'Finch'), (2,'Finch Annex'), (3,'Empty');
            INSERT INTO turns(id,project_id,request_id,question,route,mode,context,answer,status,created_at)
                VALUES (7,1,'retry-7','First draft','Local','Offline','"original"','Monday','completed','2026-05-01'),
                       (8,2,NULL,'Annex seats','Local','Offline','"seats"','','pending','2026-05-02'),
                       (9,1,NULL,'Second draft','Local','Offline','"next"','','interrupted','2026-05-03');
            INSERT INTO versions(id,project_id,subject,value,source_title,source_text,private)
                VALUES (42,1,'Schedule','Monday','Record','The date is Monday.',1);
            INSERT INTO turn_versions VALUES (7, 42, 0);
        """)
        db.close()
        store = self.open()
        first, = store.chats(1)
        self.assertEqual((first["title"], first["created_at"]), ("First draft", "2026-05-01"))
        self.assertEqual(store.chats(2)[0]["title"], "Annex seats")
        self.assertEqual(store.chats(3), [])
        turns = store.turns(1, first["id"])
        self.assertEqual([t["id"] for t in turns], [7, 9])
        self.assertEqual(turns[0]["memory_ids"], [42])
        self.assertEqual(store.memory(1, 42)["source_title"], "Record")
        self.assertTrue(store.private_memories(1)[0]["private"])
        self.assertEqual((turns[0]["answer"], turns[0]["context"], turns[0]["model"]), ("Monday", "original", None))
        self.assertEqual(turns[1]["status"], "interrupted")
        self.assertEqual(store.begin(1, "First draft", "Local", "Offline", "original", [42], "retry-7"), 7)
        self.assertEqual(self.open().chats(1), [first])
        self.assertEqual(store.turns(2)[0]["status"], "pending")

    def test_separate_chats_share_project_evidence_but_never_other_project_turns(self):
        store = self.open()
        p, neighbor = store.project("A"), store.project("B")
        source = store.remember(p, "Topic", "Quiet", "Minutes", "Quiet room.")
        first = store.create_chat(p)
        second = store.create_chat(p, "Named chat")
        other = store.create_chat(neighbor)
        first_turn = store.begin(p, "First\nquestion", "Local", "Offline", "brief", [source], chat_id=first)
        second_turn = store.begin(p, "Different", "Local", "Offline", "brief", [source], chat_id=second)
        store.begin(p, "Legacy call", "Local", "Offline", "", [])
        titles = {r["id"]: r["title"] for r in store.chats(p)}
        self.assertEqual(titles, {first: "First question", second: "Named chat"})
        self.assertEqual(store.turns(p, first)[0]["id"], first_turn)
        self.assertEqual(len(store.turns(p, first)), 2)
        self.assertEqual([t["id"] for t in store.turns(p, second)], [second_turn])
        self.assertEqual(len(store.turns(p)), 3)
        self.assertEqual(store.turns(neighbor, first), [])
        with self.assertRaises(ValueError):
            store.begin(p, "Foreign", "Local", "Offline", "", [], chat_id=other)
        self.assertEqual(store.turns(neighbor), [])

    def test_retry_binds_the_chat_model_and_effort(self):
        store = self.open()
        p = store.project("Bunting")
        a, b = store.create_chat(p), store.create_chat(p)
        args = (p, "When?", "Provider", "Reviewed", "safe brief", [], "attempt")
        options = dict(chat_id=a, model="sample-model", effort="high")
        turn = store.begin(*args, **options)
        self.assertEqual(store.begin(*args, **options), turn)
        for mismatch in (dict(chat_id=b), dict(model="another"), dict(effort="low")):
            with self.subTest(mismatch=mismatch), self.assertRaises(ValueError):
                store.begin(*args, **(options | mismatch))
        item = self.open().turns(p, a)[0]
        self.assertEqual((item["chat_id"], item["model"], item["effort"]), (a, "sample-model", "high"))

    def test_dispatch_whitelists_provider_options_and_keeps_local_metadata_local(self):
        store = self.open()
        p = store.project("Dunlin")
        chat = store.create_chat(p, "Sensitive local title")
        dispatcher = Dispatcher(store, lambda callback, *args: callback(*args))
        packet = dict(route="Provider", context="reviewed", memory_ids=[], chat_id=chat,
                      model="sample-model", effort="high", raw_history="private")
        process = Mock(returncode=0)
        process.communicate.return_value = ('{"answer":"ok"}', None)
        with patch("recallweave.runtime.subprocess.Popen", return_value=process), \
                patch("recallweave.runtime.Thread") as thread:
            thread.side_effect = lambda target, daemon: Mock(start=target)
            dispatcher.start(p, "Private original", "Reviewed", packet, lambda: None)
        sent = json.loads(process.communicate.call_args.args[0])
        self.assertEqual(sent, dict(route="Provider", context="reviewed", mode="Reviewed",
                                    model="sample-model", effort="high"))
        saved = store.turns(p, chat)[0]
        self.assertEqual((saved["question"], saved["answer"], saved["effort"]), ("Private original", "ok", "high"))
