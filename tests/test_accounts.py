import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from recallweave import accounts


class AccountTests(unittest.TestCase):
    def test_persist_selectors_and_validate_before_changing_profile(self):
        values = {k: "" for k in accounts.SELECTORS}
        values.update(google_account="writer@example.org", google_project="harbor-study")
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, clear=True):
            folder = Path(temp)
            accounts.save(folder, values)
            os.environ.pop(accounts.SELECTORS["google_project"])
            accounts.load(folder)
            self.assertEqual(os.getenv(accounts.SELECTORS["google_project"]), "harbor-study")
            with self.assertRaises(ValueError):
                accounts.save(folder, dict(values, google_account=""))
            self.assertEqual(json.loads((folder / "accounts.json").read_text()), values)
