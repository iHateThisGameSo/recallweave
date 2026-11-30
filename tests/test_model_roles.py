import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from recallweave import model_roles, orchestrator, providers
from recallweave.store import Store


class ModelRoleTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {
            "RECALLWEAVE_OPENAI_PROFILE": "llm-openai",
            "RECALLWEAVE_VERTEX_PROJECT": "test-harbor",
            "RECALLWEAVE_VERTEX_ACCOUNT": "reader@example.org",
        }, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.openai, self.vertex = providers.routes()[2:]
        self.old = "gpt-6.1-sol"
        self.new = "gpt-6.2-sol"
        self.reversed = {self.openai: {"champion": self.old, "contenders": [self.new]}}

    def test_defaults_match_catalog_and_route_remains_stable_after_override(self):
        expected = {"champion": self.new, "contenders": [self.old], "use_for": model_roles.OPENAI_USE}
        self.assertEqual(model_roles.resolve(self.openai, {}), expected)
        self.assertEqual(model_roles.defaults(self.vertex),
                         {"champion": "gemini-4-argon", "contenders": ["gemini-3.7-flash"],
                          "use_for": model_roles.GOOGLE_USE})
        overridden = model_roles.resolve(self.openai, self.reversed)
        self.assertEqual(overridden, {**self.reversed[self.openai], "use_for": model_roles.OPENAI_USE})
        overridden["contenders"].clear()
        self.assertEqual(self.reversed[self.openai]["contenders"], [self.new])
        self.assertEqual(providers.routes()[2:], [self.openai, self.vertex])
        self.assertEqual(model_roles.resolve(self.vertex, self.reversed), model_roles.defaults(self.vertex))

    def test_malformed_and_unsupported_roles_fail_closed(self):
        for entry in (None, {}, {"champion": self.new, "contenders": self.old},
                      {"champion": "Auto", "contenders": []},
                      {"champion": self.new, "contenders": [self.new]},
                      {"champion": self.new, "contenders": [self.old, self.old]},
                      {"champion": self.new, "contenders": ["gemini-4-argon"]}):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                model_roles.resolve(self.openai, {self.openai: entry})
        for route in ("Auto", providers.LOCAL, "unknown"):
            with self.subTest(route=route), self.assertRaises(ValueError):
                model_roles.defaults(route)

    def _run(self, question, *, plan_choice, allowed=None, overrides=None, attachments=()):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "test.sqlite")
            self.addCleanup(store.close)
            project = store.project("Harbor")
            chat = store.create_chat(project)
            turn = store.begin(project, question, "Auto", "Assisted", "{}", [], chat_id=chat)
            request = dict(project=project, chat=chat, turn=turn, question=question, attachments=list(attachments),
                           mode="Assisted", selected="Auto", model="Auto", effort="Auto", protect_contextual=[],
                           allowed=[self.openai, self.vertex] if allowed is None else allowed,
                           model_roles=self.reversed if overrides is None else overrides)
            def plan(connection, messages, kind, *, structured):
                self.assertEqual(kind, "plan")
                data = json.loads(messages[-1]["content"])
                self.assertEqual(list(data["routes"]), structured["properties"]["route"]["enum"])
                self.planner_input = data
                choice = plan_choice(data["routes"])
                return json.dumps({"route": choice, "entities": [], "memories": []})

            with patch.object(orchestrator.ollama, "verify_local_model"), patch.object(orchestrator.ollama, "connection"), \
                    patch.object(orchestrator.ollama, "complete", side_effect=plan) as planner, \
                    patch.object(providers, "run", return_value="Done") as responder:
                self.planner, self.responder = planner, responder
                orchestrator._run(store, request, Mock())
                return responder.call_args

    def test_system_one_uses_allowed_destination_champion(self):
        with patch.object(providers, "system_one", return_value=self.openai) as system_one:
            call = self._run("Draft a memo", plan_choice=lambda choices: "system_one")
        self.assertEqual(call.args[1], self.openai)
        self.assertEqual(call.kwargs["model"], self.old)
        system_one.assert_called_once_with("Draft a memo", [self.openai, self.vertex])
        external = [row for row in self.planner_input["routes"].values() if row["model"] in (self.new, self.old)]
        self.assertEqual([(row["role"], row["model"]) for row in external],
                         [("champion", self.old), ("contender", self.new)])
        self.assertTrue(all(self.old not in row["destination"] for row in external))

    def test_custom_task_preference_reaches_planner_and_can_select_contender(self):
        preference = "Use for explanations of port schedules."
        roles = {self.openai: {"champion": self.new, "contenders": [self.old], "use_for": preference}}
        def choose(rows):
            return next(key for key, row in rows.items()
                        if row.get("use_for") == preference and row["role"] == "contender")
        call = self._run("Explain the updated port schedule to reader@example.org.", plan_choice=choose,
                         overrides=roles)
        self.planner.assert_called_once()
        self.assertEqual((call.args[1], call.kwargs["model"]), (self.openai, self.old))
        self.assertNotIn("reader@example.org", json.loads(call.args[2])["task"])
        self.assertNotIn(preference, call.args[2])

    def test_disabled_models_and_destinations_omitted_from_planner(self):
        roles = {self.openai: {"champion": self.new, "contenders": []}}
        call = self._run("Write the technical plan.", allowed=[self.openai], overrides=roles,
                         plan_choice=lambda choices: next(key for key in choices if key.startswith("champion_")))
        rows = list(self.planner_input["routes"].values())
        self.assertEqual([row["model"] for row in rows], ["Auto", self.new])
        self.assertNotIn("system_one", self.planner_input["routes"])
        self.assertEqual((call.args[1], call.kwargs["model"]), (self.openai, self.new))
        self.assertEqual(orchestrator.destinations("Offline", "Auto", "Auto", [self.openai], roles),
                         {"local": (providers.LOCAL, "Auto")})
        self.assertEqual(orchestrator.destinations("Assisted", self.openai, self.old, [], roles),
                         {"manual": (self.openai, self.old)})

    def test_preference_validated_and_optional(self):
        for text in ("", "z" * 300):
            entry = {"champion": self.new, "contenders": [], "use_for": text}
            self.assertEqual(model_roles.resolve(self.openai, {self.openai: entry}), entry)
        for bad in (None, 17, "z" * 301):
            entry = {"champion": self.new, "contenders": [], "use_for": bad}
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "300 characters"):
                model_roles.resolve(self.openai, {self.openai: entry})
