import json
import os
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from recallweave import providers as p


class HandoffTests(unittest.TestCase):
    def setUp(self):
        # A CI worker may use an ephemeral UID with no passwd entry or broker.
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(Path, "home", return_value=Path(home)))
        installed = Path(home) / "bin" / "cofre-llm"
        installed.parent.mkdir()
        installed.touch()
        environment = patch.dict(os.environ, {
            "RECALLWEAVE_OPENAI_PROFILE": "llm-openai",
            "RECALLWEAVE_VERTEX_ACCOUNT": "tester@example.org",
            "RECALLWEAVE_VERTEX_PROJECT": "sample-lab",
        }, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.a, self.b = p.routes()[2:]
        self.mem = dict(id=5, subject="Launch day", value="Tuesday",
                        source_title="Memo", source_text="Never attach full source.", private=False)
        self.hidden = dict(id=9, subject="Secret color", value="Violet Blue",
                           source_title="Restricted evidence", source_text="Private field", private=True)

    def test_private_value_in_task_and_public_source_is_removed(self):
        for mode in ("Authorized", "Assisted"):
            preview = p.prepare(mode, self.a, "Was it VIOLET  BLUE?", [
                dict(self.mem, source_title="violet blue")], private_memories=[self.hidden])
            self.assertNotIn("violet", preview["context"].lower())
            self.assertNotIn("Never attach", preview["context"])
            self.assertEqual(preview["memory_ids"], [5])
            self.assertNotIn("example.org", preview["context"])

    def test_explicit_private_rows_stay_local(self):
        preview = p.prepare("Assisted", self.b, "What changed?", [self.mem, self.hidden])
        self.assertEqual(preview["memory_ids"], [5])
        self.assertNotIn("Restricted evidence", preview["context"])
        self.assertEqual(p.prepare("Offline", "Auto", "Color?", [self.hidden])["memory_ids"], [9])

    def test_modes_and_auto(self):
        with self.assertRaises(ValueError):
            p.prepare("Offline", self.b, "Write", [])
        with self.assertRaises(ValueError):
            p.run("Offline", self.a, "task")
        self.assertEqual(p.prepare("Authorized", "Auto", "Draft a memo", [])["route"], p.LOCAL)
        self.assertEqual(p.prepare("Assisted", "Auto", "Draft", [], allowed_routes=[self.a])["route"], self.a)
        with self.assertRaises(ValueError):
            p.prepare("Assisted", "Auto", "xyqqqq", [], allowed_routes=[self.a, self.b])
        with self.assertRaises(ValueError):
            p.prepare("Authorized", "https://unspecified.example", "query", [])

    def test_reviewed_text_exact_and_contact_rules(self):
        data = p.prepare("Assisted", self.a, "Call +1 (202) 555-0123 or x@example.org", [self.mem])
        self.assertNotIn("555", data["context"])
        self.assertNotIn("@", data["context"])
        with patch.object(p, "_openai", return_value="answer") as transport:
            self.assertEqual(p.run("Assisted", self.a, data["context"]), "answer")
            self.assertEqual(transport.call_args.args[-1], data["context"])

    def test_absent_authorization_and_unknown_privacy_fail_closed(self):
        unknown = dict(self.mem)
        del unknown["private"]
        self.assertEqual(p.prepare("Assisted", self.a, "Question", [unknown])["memory_ids"], [])
        reviewed = p.prepare("Authorized", self.b, "Question", [])["context"]
        with patch.dict(os.environ, {"RECALLWEAVE_VERTEX_PROJECT": "other-project"}):
            with self.assertRaises(ValueError):
                p.run("Authorized", self.b, reviewed)

    def test_offline_executes_without_processes(self):
        with patch("subprocess.Popen", side_effect=AssertionError("spawned a process")):
            draft = p.prepare("Offline", "Auto", "When?", [self.mem])
            result = p.run("Offline", draft["route"], draft["context"])
        self.assertIn("Tuesday", result)
        self.assertIn("Memo", result)

    def test_broker_refusals_fail_closed(self):
        with patch.object(p, "_invoke", return_value=json.dumps({"state":"unknown"})):
            with self.assertRaises(ValueError):
                p.run("Assisted", self.a, "{}")


    def test_local_ranking_and_same_provider_account_tie(self):
        pool = [self.a, self.b]
        chosen = p.prepare("Assisted", "Auto", "Please draft a memo", [], allowed_routes=pool)
        self.assertEqual(chosen["route"], self.a)
        chosen = p.prepare("Assisted", "Auto", "Compare the sources", [], allowed_routes=pool)
        self.assertEqual(chosen["route"], self.b)
        with patch.dict(os.environ, {"RECALLWEAVE_OPENAI_PROJECT": "proj_demo"}):
            with self.assertRaisesRegex(ValueError, "abstained"):
                p.prepare("Assisted", "Auto", "Please draft a memo", [], allowed_routes=p.routes()[2:])

    def test_optional_model_and_declared_detection_limits(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.json"
            with patch.dict(os.environ, {"RECALLWEAVE_NAME_MODEL": str(path)}):
                missing = p.prepare("Assisted", self.a, "Tell Elara.", [])
                self.assertIn("unavailable", missing["coverage"])
                self.assertIn("Elara", missing["context"])
                path.write_text(json.dumps({"version": 1, "weights": {"word:elara": 3}}))
                supplied = p.prepare("Assisted", self.a, "Tell Elara.", [])
                self.assertIn("enabled", supplied["coverage"])
                self.assertIn("[person]", supplied["context"])
                self.assertNotIn("Elara", supplied["context"])

    def test_cloud_transport_receives_only_reviewed_text_at_fixed_host(self):
        response = {"candidates": [{"finishReason":"STOP", "content":{"parts":[{"text":"ready"}]}}]}
        with patch.object(p, "_curl_with_custodian", return_value=response) as transport:
            preview = p.prepare("Assisted", self.b, "Confirm day.", [self.mem])
            self.assertEqual(p.run("Assisted", self.b, preview["context"]), "ready")
            cmd, env, url, headers, body = transport.call_args.args
            self.assertEqual(cmd[1:4], ["auth", "print-access-token", "tester@example.org"])
            self.assertEqual(env["CLOUDSDK_ACTIVE_CONFIG_NAME"], "NONE")
            self.assertEqual(url, "https://aiplatform.googleapis.com/v1/projects/sample-lab/"
                                  "locations/global/publishers/google/models/gemini-3.7-flash:generateContent")
            self.assertEqual(body["contents"][0]["parts"], [{"text": preview["context"]}])
            self.assertNotIn("tools", body)

    def test_malformed_config_cannot_redirect(self):
        with patch.dict(os.environ, {"RECALLWEAVE_VERTEX_PROJECT": "a.example/?q=x",
                                     "RECALLWEAVE_OPENAI_PROJECT": "https://other.example"}):
            self.assertEqual(p.routes(), ["Auto", p.LOCAL, self.a])

    def test_curl_declines_redirect_without_resubmission(self):
        with patch.object(p, "_invoke", return_value="{}\n307") as curl:
            with self.assertRaisesRegex(ValueError, "did not accept"):
                p._curl_with_custodian(["/usr/bin/true"], p._env(),
                                       "https://aiplatform.googleapis.com", [], {})
            self.assertEqual(curl.call_count, 1)
            args = curl.call_args.args[0]
            self.assertEqual(args[1], "--disable")
            self.assertNotIn("--location", args)
            self.assertEqual(args[args.index("--max-redirs") + 1], "0")
            self.assertEqual(len(curl.call_args.kwargs["pass_fds"]), 1)
