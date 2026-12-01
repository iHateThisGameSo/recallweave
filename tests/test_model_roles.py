import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from recallweave import accounts, model_roles, orchestrator, planner_policy, providers
from recallweave.store import Store


class ModelRoleTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {
            "RECALLWEAVE_OPENAI_PROFILE": "llm-openai",
            providers.AGY_ACCOUNT: "personal-" + "a" * 24,
        }, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.openai, self.other = providers.routes()[2:]
        self.old = "gpt-6.1-sol"
        self.new = "gpt-6.2-sol"
        self.reversed = {self.openai: {"champion": self.old, "contenders": [self.new]}}

    def test_defaults_match_catalog_and_route_remains_stable_after_override(self):
        expected = {"champion": self.new, "contenders": [self.old], "use_for": model_roles.OPENAI_USE}
        self.assertEqual(model_roles.resolve(self.openai, {}), expected)
        self.assertEqual(model_roles.defaults(self.other), {"champion": providers.AGY_MODEL, "contenders": [],
                                                           "use_for": model_roles.GOOGLE_USE})
        overridden = model_roles.resolve(self.openai, self.reversed)
        self.assertEqual(overridden, {**self.reversed[self.openai], "use_for": model_roles.OPENAI_USE})
        overridden["contenders"].clear()
        self.assertEqual(self.reversed[self.openai]["contenders"], [self.new])
        self.assertEqual(providers.routes()[2:], [self.openai, self.other])
        self.assertEqual(model_roles.resolve(self.other, self.reversed), model_roles.defaults(self.other))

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
                           allowed=[self.openai, self.other] if allowed is None else allowed,
                           model_roles=self.reversed if overrides is None else overrides)
            def plan(connection, messages, kind, *, structured):
                self.assertEqual(kind, "plan")
                data = json.loads(messages[-1]["content"])
                self.assertEqual(list(data["routes"]), structured["properties"]["route"]["enum"])
                self.planner_input = data
                choice = plan_choice(data["routes"])
                self.assertEqual(messages[0]["content"], planner_policy.load()[0])
                reply = {"route": choice, "entities": [], "memories": []}
                if choice == "system_one":
                    reply.update(task_class="draft_memo", capabilities={
                        "champion_0": "technical_writing", "champion_1": "source_analysis"})
                return json.dumps(reply)

            with patch.object(orchestrator.ollama, "verify_local_model"), patch.object(orchestrator.ollama, "connection"), \
                    patch.object(orchestrator.ollama, "complete", side_effect=plan) as planner, \
                    patch.object(providers, "run", return_value="Done") as responder:
                self.planner, self.responder = planner, responder
                orchestrator._run(store, request, Mock())
                self.trace = store.turns(project, chat)[0]["planner_trace"]
                return responder.call_args

    def test_system_one_uses_allowed_destination_champion(self):
        with patch.dict(os.environ, {accounts.SELECTORS["jev"]: accounts.REFERENCES["jev"]}), \
                patch.object(orchestrator.system_one, "select", return_value="c1") as system_one:
            call = self._run("Draft a memo", plan_choice=lambda choices: "system_one")
        self.assertEqual(call.args[1], self.openai)
        self.assertEqual(call.kwargs["model"], self.old)
        system_one.assert_called_once_with("draft_memo", {"c1": "technical_writing", "c2": "source_analysis"})
        self.assertIn("System One (Jev)", self.trace)
        self.assertNotIn(self.trace, call.args[2])
        info = json.loads(call.args[2])["recallweave"]
        self.assertEqual(info["responder"], self.old)
        self.assertEqual(info["system_one"], "Jev selected the champion")
        self.assertEqual(info["connection"], "OpenAI")
        self.assertNotIn("llm-openai", json.dumps(info))
        external = [row for row in self.planner_input["routes"].values() if row["destination"] == self.openai.rsplit(" · ", 1)[0]]
        self.assertEqual([(row["role"], row["model"]) for row in external],
                         [("champion", self.old), ("contender", self.new)])
        self.assertTrue(all(self.old not in row["destination"] for row in external))

    def test_missing_policy_stops_before_model_or_dispatch(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(planner_policy, "POLICY_FILE", Path(folder) / "missing"):
                with self.assertRaisesRegex(ValueError, "installed Gemma policy"):
                    self._run("Write a plan", plan_choice=lambda choices: "local")
        self.planner.assert_not_called()
        self.responder.assert_not_called()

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
