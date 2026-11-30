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
            self.assertEqual([row["id"] for row in rows], ["openai", "gemini", "jev", "ollama"])
            self.assertTrue(all(row["state"] == "Not configured" for row in rows))
            self.assertEqual(providers.routes(), ["Auto", providers.LOCAL])

    def test_profile_upgrade_retains_an_explicit_opt_out(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, clear=True):
            path = Path(directory)
            config = path / "accounts.json"
            config.write_text(json.dumps(dict(broker="llm-openai", jev="")))
            connections.configure_existing_profile(path)
            saved = json.loads(config.read_text())
            self.assertEqual(saved["jev"], "")
            self.assertEqual(saved["broker"], "llm-openai")
            self.assertEqual(saved["gemini"], "express-gemini-api-key")
            self.assertEqual(saved["ollama"], "local-gemma")
            with self.assertRaises(ValueError):
                accounts.save(path, dict(saved, token="not-a-selector"))
            self.assertNotIn("token", json.loads(config.read_text()))

    def test_gemini_reference_without_a_consumer_is_not_a_chat_route(self):
        with patch.dict(os.environ, {"RECALLWEAVE_GEMINI_PROFILE": "express-gemini-api-key"}, clear=True):
            with patch.object(connections, "_command", return_value="express-gemini-api-key\n"):
                with self.assertRaisesRegex(ValueError, "no authorized"):
                    connections.probe("gemini")
            self.assertEqual(providers.routes(), ["Auto", providers.LOCAL])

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
        output = "NAME ID SIZE\ngemma4-e4b-16k:latest test 6GB\nrandom-cloud:latest test 3GB\n"
        with patch.dict(os.environ, {"RECALLWEAVE_OLLAMA_PROFILE": "local-gemma"}, clear=True):
            with patch.object(connections, "_command", return_value=output) as call:
                self.assertIn("gemma4-e4b-16k:latest", connections.probe("ollama"))
                self.assertEqual(call.call_args.args[0][-1], "modelos")

    def test_unconfigured_probe_makes_no_external_call(self):
        with patch.dict(os.environ, clear=True), patch.object(connections, "_command", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "Configure"):
                connections.probe("openai")


    def test_vertex_oauth_status_and_probe_are_distinct_from_the_express_key(self):
        selectors = {"RECALLWEAVE_VERTEX_ACCOUNT": "tester@example.org",
                     "RECALLWEAVE_VERTEX_PROJECT": "sample-lab"}
        with patch.dict(os.environ, selectors, clear=True):
            states = {row["id"]: row for row in connections.status()}
            self.assertEqual(states["gemini"]["state"], "Not configured")
            self.assertIn("OAuth", states["vertex"]["detail"])
            with patch.object(providers, "run", return_value="HARBOR") as run:
                self.assertIn("OAuth", connections.probe("vertex"))
                self.assertIn("sample-lab", run.call_args.args[1])

    def test_gemini_key_route_uses_only_the_registered_executable(self):
        env = {"RECALLWEAVE_GEMINI_PROFILE": "express-gemini-api-key"}
        with patch.dict(os.environ, env, clear=True), patch("os.access", return_value=True):
            route, = [r for r in providers.routes() if "generativelanguage.googleapis.com" in r]
            packet = providers.prepare("Assisted", route, "Check user@example.org", [])
            self.assertNotIn("@", packet["context"])
            with patch.object(providers, "_invoke", return_value=json.dumps({
                    "model": providers.GEMINI_MODEL, "text": "Ready"})) as invoke:
                self.assertEqual(providers.run("Assisted", route, packet["context"]), "Ready")
                argv, text = invoke.call_args.args
                self.assertEqual(argv[1:], ["run", "llm-gemini", "--", "/usr/libexec/recallweave/gemini"])
                self.assertEqual(text, packet["context"])
                with self.assertRaises(ValueError):
                    providers.run("Offline", route, packet["context"])
                self.assertEqual(invoke.call_count, 1)

    def test_gemini_executable_builds_a_fixed_request_and_rejects_redirects(self):
        import io
        import runpy
        import sys
        from types import SimpleNamespace

        helper = runpy.run_path(str(Path(__file__).resolve().parents[1] / "packaging/recallweave-gemini"))
        response = {"modelVersion": "gemini-4-argon", "candidates": [
            {"finishReason": "STOP", "content": {"parts": [{"text": "HARBOR"}]}}]}
        for status, expected in ((b"200", 0), (b"307", 3)):
            result = SimpleNamespace(returncode=0, stdout=json.dumps(response).encode() + b"\n" + status)
            with patch.dict(os.environ, {"RECALLWEAVE_GEMINI_KEY": "synthetic", "HTTPS_PROXY": "ignored"},
                            clear=True), patch.object(sys, "argv", ["helper"]), \
                 patch.object(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(b"Only this content"))), \
                 patch.object(sys, "stdout", new_callable=io.StringIO) as out, \
                 patch("subprocess.run", return_value=result) as transfer:
                self.assertEqual(helper["main"](), expected)
                command, = transfer.call_args.args
                self.assertEqual(command[-1], "https://generativelanguage.googleapis.com/v1beta/models/"
                                              "gemini-4-argon:generateContent")
                self.assertNotIn("synthetic", str(command))
                self.assertEqual(set(transfer.call_args.kwargs["env"]), {"LANG", "RECALLWEAVE_GEMINI_KEY"})
                body = json.loads(transfer.call_args.kwargs["input"])
                self.assertEqual(body["contents"], [{"role": "user", "parts": [{"text": "Only this content"}]}])
                self.assertNotIn("tools", body)
                self.assertNotIn("synthetic", out.getvalue())
                self.assertEqual(transfer.call_count, 1)
                self.assertEqual(bool(out.getvalue()), status == b"200")
