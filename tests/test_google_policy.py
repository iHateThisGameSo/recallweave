"""Saved Google API routes must never reach a transport after upgrading."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from recallweave import accounts, model_roles, orchestrator, providers


class GooglePolicyTests(unittest.TestCase):
    vertex = "Google · reader@example.org · test-lab · aiplatform.googleapis.com · gemini-3.7-flash"
    key = "Gemini · express-gemini-api-key · generativelanguage.googleapis.com · gemini-4-argon"

    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "RECALLWEAVE_VERTEX_ACCOUNT": "reader@example.org",
            "RECALLWEAVE_VERTEX_PROJECT": "test-lab",
            "RECALLWEAVE_GEMINI_PROFILE": "express-gemini-api-key",
        }, clear=True))

    def test_upgraded_profile_preserves_other_services_and_ignores_old_selectors(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "accounts.json").write_text(json.dumps({
                "google_account": "reader@example.org", "google_project": "test-lab",
                "gemini": "express-gemini-api-key", "jev": "llm-jev-proxy"}))
            accounts.load(folder)
        self.assertEqual(os.getenv(accounts.SELECTORS["jev"]), accounts.REFERENCES["jev"])
        self.assertEqual(providers.routes(), ["Auto", providers.LOCAL])

    def test_stale_manual_routes_are_rejected_before_any_dispatch(self):
        with patch("subprocess.Popen", side_effect=AssertionError("provider launched")):
            for route in (self.vertex, self.key):
                for mode in providers.MODES:
                    with self.subTest(route=route, mode=mode), self.assertRaises(ValueError):
                        providers.run(mode, route, "fictional briefing")

    def test_saved_auto_champions_and_contenders_cannot_reactivate_disabled_routes(self):
        old = [self.vertex, self.key]
        roles = {route: {"champion": "gemini-4-argon", "contenders": ["gemini-3.7-flash"]} for route in old}
        self.assertEqual(providers.eligible_routes(old), [])
        self.assertEqual(orchestrator.destinations("Assisted", "Auto", "Auto", old, roles),
                         {"local": (providers.LOCAL, "Auto")})
        for route in old:
            with self.assertRaises(ValueError):
                model_roles.resolve(route, roles)

    def test_personal_session_offers_only_the_low_cost_model(self):
        with patch.dict(os.environ, {providers.AGY_ACCOUNT: "personal-" + "a" * 24}):
            agy, = providers.routes()[2:]
            self.assertTrue(agy.startswith(providers.AGY_PREFIX))
            self.assertEqual(providers.model_options(agy), {"models": ["Auto", "gemini-4-hydrogen-low"],
                                                           "efforts": ["Auto", "low"]})
            for model, effort in (("gemini-4-argon", "Auto"), ("Auto", "high"), ("gemini-4-carbon", "Auto")):
                with self.assertRaises(ValueError):
                    providers.run("Assisted", agy, "synthetic", model=model, effort=effort)

    def test_stale_draft_excerpts_stay_on_device(self):
        snippets = [{"turn": 3, "excerpt": "Local draft"}]
        with patch.dict(os.environ, {"RECALLWEAVE_OPENAI_PROFILE": "llm-openai"}):
            remote = providers.routes()[2]
            cloud = providers.prepare("Authorized", remote, "Which draft?", [], superseded_drafts=snippets)
            self.assertNotIn("Local draft", cloud["context"])
        local = providers.prepare("Offline", providers.LOCAL, "Which draft?", [], superseded_drafts=snippets)
        self.assertEqual(json.loads(local["context"])["superseded_drafts"], snippets)
