import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from recallweave.store import Store


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "journal.db"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.project = self.store.project("Cloudberry")

    def note(self, subject="Release date", value="Monday", title="Planning",
             evidence="Monday was approved.", **kwargs):
        return self.store.remember(self.project, subject, value, title, evidence, **kwargs)

    def begin(self, *versions):
        return self.store.begin(self.project, "When?", "local", "offline", "Brief", versions)

    def test_project_scope_homonyms_and_historical_source(self):
        north = self.note("Jordan", "Audio lead", "Audio roster", "The sound booth is Jordan's.")
        south = self.note("Jordan", "Lighting lead", "Lighting roster", "Jordan operates the dimmer.")
        neighbor = self.store.project("Cloudberry II")
        foreign = self.store.remember(neighbor, "Jordan", "Curator", "Gallery roster", "Jordan curates.")
        new = self.note("Jordan", "Audio deputy", "Revised roster", "Jordan covers sound.", previous=north)
        self.assertCountEqual([new, south], [r["id"] for r in self.store.recall(self.project, "Jordan")])
        self.assertEqual(self.store.recall(self.project, "dimmer")[0]["id"], south)
        self.assertEqual(self.store.memory(self.project, north)["source_title"], "Audio roster")
        with self.assertRaises(ValueError):
            self.store.memory(self.project, foreign)
        with self.assertRaises(ValueError):
            self.note(previous=foreign)
        self.assertEqual(self.store.recall(self.project, "curates"), [])

    def test_stale_turns_follow_selected_dependencies(self):
        old = self.note()
        sibling = self.note("Release time", "Noon")
        first = self.begin(old)
        second = self.begin(sibling)
        third = self.begin(old, sibling, old)
        self.store.finish(first, "Monday")
        self.store.interrupt(second, "Worker closed")
        new = self.note(value="Wednesday", evidence="Owner moved the date.", previous=old)
        self.store.finish(third, "Monday noon.")
        with self.assertRaises(ValueError):
            self.begin(old)
        with self.assertRaises(ValueError):
            self.begin(new, 999999)
        reopened = Store(self.path)
        self.addCleanup(reopened.close)
        turns = reopened.turns(self.project)
        self.assertEqual([t["status"] for t in turns], ["completed", "interrupted", "completed"])
        self.assertEqual([t["stale"] for t in turns], [True, False, True])
        self.assertEqual(turns[-1]["memory_ids"], [old, sibling])
        self.assertEqual([r["id"] for r in reopened.memories(self.project)], [new, sibling])
        self.assertEqual(reopened.memory(self.project, old)["source_text"], "Monday was approved.")
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)

    def test_repeat_and_conflicting_corrections(self):
        v1 = self.note()
        self.assertEqual(self.note(), v1)
        v2 = self.note(value="Friday", previous=v1)
        self.assertEqual(self.note(value="Friday", previous=v1), v2)
        with self.assertRaises(ValueError):
            self.note(value="Sunday", previous=v1)
        v3 = self.note(previous=v2)
        self.assertNotEqual(v1, v3)
        self.assertEqual(self.note(), v1)
        self.assertEqual([row["id"] for row in self.store.memories(self.project)], [v3])

    def test_concurrent_writers_cannot_branch_a_decision(self):
        old = self.note()
        barrier = Barrier(2)
        def revise(day):
            store = Store(self.path)
            try:
                barrier.wait(timeout=5)
                return store.remember(self.project, "Release date", day, "Minutes", day, previous=old)
            except ValueError:
                return None
            finally:
                store.close()
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(revise, ["Tuesday", "Saturday"]))
        winners = [value for value in results if value is not None]
        self.assertEqual(len(winners), 1)
        self.assertEqual([r["id"] for r in self.store.memories(self.project)], winners)

    def test_turn_retry_and_terminal_transitions(self):
        v = self.note(private=True)
        args = (self.project, "When?", "local", "offline", {"brief": "Monday"}, [v])
        t = self.store.begin(*args, request_id="attempt-1")
        self.assertEqual(self.store.begin(*args, request_id="attempt-1"), t)
        self.assertNotEqual(self.store.begin(*args), t)
        with self.assertRaises(ValueError):
            self.store.begin(self.project, "Who?", *args[2:], request_id="attempt-1")
        self.store.finish(t, "Monday.")
        self.store.finish(t, "Monday.")
        with self.assertRaises(ValueError):
            self.store.interrupt(t, "Late event")
        self.assertIs(self.store.memory(self.project, v)["private"], True)
        self.assertEqual(self.store.turns(self.project)[0]["context"], {"brief": "Monday"})

    def test_private_history_and_transitive_draft_links(self):
        first = self.note(private=True)
        turn = self.begin(first)
        second = self.note(value="Friday", previous=first, private=True)
        second_turn = self.begin(second)
        self.store.finish(turn, "Initial draft")
        self.store.finish(second_turn, "Second draft")
        third = self.note(value="Later", previous=second)
        self.begin(third)
        other = self.store.project("Cloudberry alternate")
        self.store.remember(other, "Release date", "Never", "Archive", "Canceled.", private=True)
        self.assertEqual([r["id"] for r in self.store.private_memories(self.project)], [second, first])
        self.assertEqual(self.store.stale_turn_ids(self.project, third), [turn, second_turn])
        with self.assertRaises(ValueError):
            self.store.stale_turn_ids(other, third)
        self.assertTrue(self.store.memory(self.project, third)["created_at"])

    def test_search_noise_and_result_limit(self):
        for i in range(24):
            self.note(f"Venue {i}", "Café", "Roster", f"Listed at campus {i}.")
        self.assertEqual(len(self.store.recall(self.project, 'Where is the cafe?')), 8)
        self.assertEqual(self.store.recall(self.project, 'WHERE is the?'), [])
        self.assertEqual(self.store.recall(self.project, '(()) "*"'), [])
        self.assertEqual(self.store.project(" Cloudberry "), self.project)
