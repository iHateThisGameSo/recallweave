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
