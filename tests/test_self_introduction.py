from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from recallweave import memory, orchestrator, providers
from recallweave.store import Store


class SelfIntroductionTests(unittest.TestCase):
    def test_compound_request_survives_restart_without_history(self):
        question = ("Write an introduction for the network team. My full name is Mara Vale, "
                    "and my email is mara@example.org. Sign the letter.")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "profile.sqlite3"
            with closing(Store(path)) as store:
                project = store.project("Harbor")
                chat = store.create_chat(project)
                turn = store.begin(project, question, "Local", "Assisted", "{}", [], chat_id=chat)
                request = dict(project=project, chat=chat, turn=turn, question=question, attachments=[],
                               mode="Assisted", selected=providers.LOCAL, model="Auto", effort="Auto",
                               allowed=[], protect_contextual=[])
                def complete(_conn, messages, task, **kwargs):
                    if task == "plan":
                        self.assertIn("remember_self_name", kwargs["structured"]["required"])
                        self.assertEqual(json.loads(messages[-1]["content"])["possible_self_name"], "Mara Vale")
                        return json.dumps(dict(route="manual", entities=[], memories=[], remember_self_name=True))
                    return "Signed."
                with patch.object(orchestrator.ollama, "verify_local_model"), \
                     patch.object(orchestrator.ollama, "connection", return_value=Mock()), \
                     patch.object(orchestrator.ollama, "complete", side_effect=complete):
                    result = orchestrator._run(store, request, lambda e: None)
                store.finish(turn, result["answer"])
            with closing(Store(path)) as store:
                self.assertFalse(store.turns(project, store.create_chat(project)))
                fact, = store.recall(project, "What is my full name?")
                self.assertEqual(fact["value"], "Mara Vale")
                self.assertEqual(store.memory_provenance(project, fact["id"])["turn_id"], turn)
                self.assertFalse(store.recall(store.project("Another project"), "name"))

    def test_literal_candidate_uses_only_unambiguous_first_person_words(self):
        for text in ('Is my name Mara Vale?', 'Translate: "My name is Mara Vale."',
                     'My name is Mara Vale or Nia Wolfe.', 'My name is Mara Vale. My name is Nia Wolfe.',
                     'My name is Mara Vale if I get the role.', 'Mara Vale is my colleague.'):
            self.assertIsNone(memory.self_introduction(text), text)
        item = memory.self_introduction("Meu nome completo é Ana de Sá, meu e-mail é ana@example.org.")
        self.assertEqual((item["subject"], item["value"]), ("nome", "Ana de Sá"))
        self.assertNotIn("@", item["evidence"])
        self.assertTrue(memory.self_introduction("My name is Mara Vale. Keep this private: Mara.")["private"])
