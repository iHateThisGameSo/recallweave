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
        values.update(openai_project="proj_harbor")
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, clear=True):
            folder = Path(temp)
            accounts.save(folder, values)
            os.environ.pop(accounts.SELECTORS["openai_project"])
            accounts.load(folder)
            self.assertEqual(os.getenv(accounts.SELECTORS["openai_project"]), "proj_harbor")
            with self.assertRaises(ValueError):
                accounts.save(folder, dict(values, openai_project="!invalid!"))
            self.assertEqual(json.loads((folder / "accounts.json").read_text()), values)
