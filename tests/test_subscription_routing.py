import os
import unittest
from unittest.mock import patch

from recallweave import model_roles, orchestrator, providers


class SubscriptionRoutingTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {
            "RECALLWEAVE_OPENAI_PROFILE": "llm-openai",
            providers.CODEX_ACCOUNT: "tester@example.org#0123456789abcdef",
        }, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.api, self.codex = providers.routes()[2:]

    def test_only_approved_subscription_replaces_api(self):
        self.assertEqual(providers.eligible_routes([self.api, self.codex]), [self.codex])
        self.assertEqual(providers.eligible_routes([self.api]), [self.api])
        self.assertEqual(providers.eligible_routes([]), [])
        choices = orchestrator.destinations("Assisted", "Auto", "Auto", [self.api, self.codex])
        targets = {target for target, _ in choices.values()}
        self.assertEqual(targets, {providers.LOCAL, self.codex})
        self.assertEqual(model_roles.defaults(self.codex)["champion"], "gpt-6.2-sol")

    def test_login_change_does_not_unlock_paid_or_different_account(self):
        os.environ[providers.CODEX_ACCOUNT] = "tester@example.org#abcdef0123456789"
        self.assertEqual(providers.eligible_routes([self.api, self.codex]), [])
        del os.environ[providers.CODEX_ACCOUNT]
        self.assertEqual(providers.eligible_routes([self.api, self.codex]), [])

    def test_codex_refusal_cannot_call_the_metered_api(self):
        with patch('recallweave.codex_session.run', side_effect=ValueError("Unavailable")) as session, \
             patch.object(providers, "_openai", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "Unavailable"):
                providers.run("Assisted", self.codex, "public test", model="gpt-6.2-sol")
            session.assert_called_once_with("public test", "gpt-6.2-sol", "Auto", account="tester@example.org#0123456789abcdef")
            with self.assertRaises(ValueError):
                providers.run("Offline", self.codex, "never dispatch", model="gpt-6.2-sol")
            self.assertEqual(session.call_count, 1)

    def test_manual_automatic_model_uses_project_champion(self):
        for champion in ("gpt-6.1-sol", "gpt-6.2-sol"):
            roles = {self.codex: {"champion": champion, "contenders": []}}
            choices = orchestrator.destinations("Assisted", self.codex, "Auto", [], roles)
            self.assertEqual(choices["manual"], (self.codex, champion))

    def test_preference_rejects_a_credential(self):
        roles = {self.codex: {"champion": "gpt-6.2-sol", "contenders": [],
                             "use_for": "fake password: example-canary"}}
        with self.assertRaisesRegex(ValueError, "credential"):
            model_roles.resolve(self.codex, roles)
