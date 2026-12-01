import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from recallweave import accounts, connections, providers


class ConnectionTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(Path, "home", return_value=Path(folder)))

    def test_status_does_not_call_a_service(self):
        with patch.dict(os.environ, clear=True), patch("subprocess.run", side_effect=AssertionError):
            rows = connections.status()
            self.assertEqual([row["id"] for row in rows], ["openai", "jev", "ollama", "agy"])
            self.assertTrue(all(row["state"] == "Not configured" for row in rows if row["id"] in ("openai", "jev")))
            self.assertEqual(rows[2]["state"], "Ready to test")
            self.assertEqual(providers.routes(), ["Auto", providers.LOCAL])

    def test_profile_upgrade_retains_an_explicit_opt_out(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, clear=True):
            path = Path(directory)
            config = path / "accounts.json"
            config.write_text(json.dumps(dict(broker="llm-openai", jev="", gemini="express-gemini-api-key")))
            connections.configure_existing_profile(path)
            saved = json.loads(config.read_text())
            self.assertEqual(saved["jev"], "")
            self.assertEqual(saved["broker"], "llm-openai")
            self.assertNotIn("gemini", saved)
            self.assertEqual(saved["ollama"], "local-gemma")
            with self.assertRaises(ValueError):
                accounts.save(path, dict(saved, token="not-a-selector"))
            self.assertNotIn("token", json.loads(config.read_text()))

    def test_jev_answer_must_be_typed_and_match_the_fictional_case(self):
        receipt = {"state": "completed", "operation": "jev", "result": {
            "answers": [{"name": "shape", "type": "choice", "choice": "ROUND", "confidence": 0.99}]}}
        with patch.dict(os.environ, {"RECALLWEAVE_JEV_PROFILE": "llm-jev-proxy"}, clear=True):
            with patch.object(connections, "_command", return_value=json.dumps(receipt)) as call:
                self.assertIn("ROUND", connections.probe("jev"))
                self.assertIn("--id", call.call_args.args[0])
            receipt["result"]["answers"][0]["choice"] = "ANGULAR"
            with patch.object(connections, "_command", return_value=json.dumps(receipt)):
                with self.assertRaisesRegex(ValueError, "classification"):
                    connections.probe("jev")
            self.assertEqual(providers.routes(), ["Auto", providers.LOCAL])

    def test_ollama_discovery_uses_only_the_installed_allowlisted_models(self):
        with patch.dict(os.environ, clear=True), patch.object(connections.ollama, "verify_local_model") as check:
            self.assertIn(connections.ollama.DEFAULT_MODEL, connections.probe("ollama"))
            check.assert_called_once_with()

    def test_unconfigured_probe_makes_no_external_call(self):
        with patch.dict(os.environ, clear=True), patch.object(connections, "_command", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "Configure"):
                connections.probe("openai")


    def test_legacy_google_probes_cannot_dispatch(self):
        for name in ("gemini", "vertex"):
            with self.subTest(connection=name), patch.object(connections, "_command", side_effect=AssertionError):
                with self.assertRaisesRegex(ValueError, "Unknown connection"):
                    connections.probe(name)
