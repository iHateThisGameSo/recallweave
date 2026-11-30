from pathlib import Path
import tempfile
import unittest

from recallweave.store import Store


class HandoffTests(unittest.TestCase):
    def test_resolve_saved_citation_after_two_corrections(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "test.sqlite")
            try:
                a, b = store.project("Oak"), store.project("Alder")
                first = store.remember(a, "Deadline", "May", "Offer", "May launch")
                second = store.remember(a, "Deadline", "June", "Change 1", "June launch", previous=first)
                last = store.remember(a, "Deadline", "July", "Change 2", "July launch", previous=second)
                self.assertEqual(store.current_version(a, first)["id"], last)
                with self.assertRaises(ValueError):
                    store.current_version(b, first)
            finally:
                store.close()

    def test_visibility_applied_before_recall_limit_and_unfinished_drafts_omitted(self):
        store = Store(":memory:")
        try:
            project = store.project("Oak")
            public = store.remember(project, "Opening", "June", "Notice", "Opening in June")
            for i in range(9):
                store.remember(project, "Opening", str(i), "Notice", "Opening", private=True)
            self.assertEqual([m["id"] for m in store.recall(project, "Opening", public_only=True)], [public])
            abandoned = store.begin(project, "Date?", "local", "Offline", "June", [public])
            store.interrupt(abandoned, "Stopped")
            done = store.begin(project, "When?", "local", "Offline", "June", [public])
            store.finish(done, "June")
            successor = store.remember(project, "Opening", "July", "Amendment", "July", previous=public)
            self.assertEqual(store.stale_turn_ids(project, successor), [done])
        finally:
            store.close()
