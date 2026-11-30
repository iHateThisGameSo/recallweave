import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from recallweave import orchestrator, providers
from recallweave.store import Store


class OrchestrationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "project.sqlite"
        self.store = Store(self.db)
        self.addCleanup(self.store.close)
        self.project = self.store.project("Harbor")
        self.chat = self.store.create_chat(self.project)
        config = patch.dict(os.environ, {"RECALLWEAVE_OPENAI_PROFILE":"llm-openai"}, clear=True)
        config.start()
        self.addCleanup(config.stop)
        self.route = next(r for r in providers.routes() if r.startswith("OpenAI"))

    def test_local_planner_cannot_change_manual_model_or_release_unissued_alias(self):
        question = "Preserve the symbol ① and the contact reader@example.org."
        turn = self.store.begin(self.project,question,"Ollama","Assisted","{}",[],chat_id=self.chat)
        request = dict(project=self.project,chat=self.chat,turn=turn,question=question,attachments=[],
                       mode="Assisted",selected=self.route,model="gpt-6.2-sol",effort="high",allowed=[],
                       protect_contextual=[])
        proposed = json.dumps({"route":"unknown","entities":[],"memories":[]})
        def reply(mode, route, context, *, model, effort, on_text):
            self.assertEqual((mode, route, model, effort),("Assisted",self.route,"gpt-6.2-sol","high"))
            task = json.loads(context)["task"]
            self.assertNotIn("reader@example.org",task)
            return task
        with patch.object(orchestrator.ollama,"verify_local_model"), patch.object(orchestrator.ollama,"connection"), patch.object(orchestrator.ollama,"complete",return_value=proposed), patch.object(providers,"run",side_effect=reply):
            answer = orchestrator._run(self.store,request,Mock())
        self.assertEqual(answer,question)

    def test_auto_cannot_choose_unapproved_route_and_offline_rejects_manual_remote(self):
        self.assertEqual(orchestrator.destinations("Assisted","Auto","Auto",[]),{"local":(providers.LOCAL,"Auto")})
        with self.assertRaises(ValueError):
            orchestrator.destinations("Offline",self.route,"Auto",[self.route])
        candidates=orchestrator.destinations("Assisted","Auto","Auto",[self.route])
        self.assertIn((self.route,"gpt-6.2-sol"),candidates.values())
        self.assertNotIn(("System One","Auto"),candidates.values())

    def test_incremental_rendering_never_emits_partial_issued_aliases(self):
        events = []
        alias = "[RW_EMAIL_" + "a" * 24 + "]"
        stream = orchestrator.ReplyStream({alias: "reader@example.org"}, events.append)
        for c in "To " + alias + ", use [unrelated]":
            stream.append(c)
        stream.finish()
        rendered = "".join(e["text"] for e in events)
        self.assertEqual(rendered, "To reader@example.org, use [unrelated]")
        self.assertFalse(any("RW_" in e["text"] for e in events))

    def test_failed_planner_never_calls_a_responder(self):
        req=dict(project=self.project,chat=self.chat,turn=1,question="Hello",attachments=[],
                 mode="Assisted",selected=self.route,model="Auto",allowed=[])
        with patch.object(orchestrator.ollama,"connection",side_effect=ValueError("Ollama unavailable")), patch.object(providers,"run") as run:
            with self.assertRaisesRegex(ValueError,"Ollama"):
                orchestrator._run(self.store,req,Mock())
            run.assert_not_called()
