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
        self.assertEqual(answer["answer"],question)

    def test_auto_cannot_choose_unapproved_route_and_offline_rejects_manual_remote(self):
        self.assertEqual(orchestrator.destinations("Assisted","Auto","Auto",[]),{"local":(providers.LOCAL,"Auto")})
        with self.assertRaises(ValueError):
            orchestrator.destinations("Offline",self.route,"Auto",[self.route])
        candidates=orchestrator.destinations("Assisted","Auto","Auto",[self.route])
        self.assertIn((self.route,"gpt-6.2-sol"),candidates.values())
        self.assertNotIn(("System One","Auto"),candidates.values())

    def test_audio_only_auto_returns_exact_local_transcript_without_external_dispatch(self):
        from recallweave import audio
        question = audio.TRANSCRIPT_TASK
        text = "My name is Riley. " + "Complete transcript. " * 230
        turn = self.store.begin(self.project, question, "Auto", "Assisted", "{}", [], chat_id=self.chat)
        request = dict(project=self.project, chat=self.chat, turn=turn, question=question,
                       attachments=[{"name": "meeting.wav", "text": text}],
                       mode="Assisted", selected="Auto", model="Auto", allowed=[self.route],
                       effort="Auto", protect_contextual=[])
        plan = json.dumps(dict(route="transcript", entities=[], memories=[]))
        with patch.object(orchestrator.ollama, "verify_local_model"), patch.object(orchestrator.ollama, "connection"), \
                patch.object(orchestrator.ollama, "complete", return_value=plan) as planner, \
                patch.object(providers, "run") as remote:
            answer = orchestrator._run(self.store, request, Mock())
        planner.assert_called_once()
        self.assertEqual(planner.call_args.kwargs["structured"]["properties"]["route"]["enum"], ["transcript"])
        remote.assert_not_called()
        self.assertEqual(answer, {"answer": text, "public_answer": None})
        self.assertEqual(self.store.turns(self.project, self.chat)[0]["model"], "Whisper (local)")
        self.assertFalse(self.store.memories(self.project))

    def test_identity_question_does_not_inherit_guest_citation_or_chat_history(self):
        guest = self.store.remember(self.project, "name", "Nora Vale", "Guest letter", "My name is Nora Vale.")
        prior = self.store.begin(self.project, "Who is the guest?", self.route, "Assisted",
                                 '{"task":"Who is the guest?"}', [guest], chat_id=self.chat)
        self.store.finish(prior, "Nora Vale", "Nora Vale")
        question = "What is my name?"
        turn = self.store.begin(self.project, question, self.route, "Assisted", "{}", [], chat_id=self.chat)
        req = dict(project=self.project, chat=self.chat, turn=turn, question=question, attachments=[],
                   mode="Assisted", selected=self.route, model="Auto", allowed=[], effort="Auto", protect_contextual=[])
        with patch.object(orchestrator.ollama, "verify_local_model"), patch.object(orchestrator.ollama, "connection"), \
                patch.object(orchestrator.ollama, "complete", return_value='{"route":"manual","entities":[],"memories":[]}') as planner, \
                patch.object(providers, "run", return_value="Unknown") as remote:
            orchestrator._run(self.store, req, Mock())
        self.assertNotIn("Nora Vale", planner.call_args.args[1][-1]["content"])
        context = json.loads(remote.call_args.args[2])
        self.assertFalse(context["current_facts"])
        self.assertFalse(context.get("history"))

    def test_external_history_uses_only_previously_dispatched_views(self):
        question = "First: CONFIDENTIAL"
        tid = self.store.begin(self.project, question, self.route, "Assisted", '{"task":"First: [private]"}', [], chat_id=self.chat)
        self.store.finish(tid, "Local rendered value", "Public reply")
        history = orchestrator._history(self.store.turns(self.project,self.chat),"Assisted",self.route)
        self.assertEqual([(h["question"],h["answer"]) for h in history],[("First: [private]","Public reply")])

    def test_incomplete_manual_plan_blocks_remote_dispatch(self):
        tid = self.store.begin(self.project,"Hello",self.route,"Assisted","{}",[],chat_id=self.chat)
        req=dict(project=self.project,chat=self.chat,turn=tid,question="Hello",attachments=[],
                 mode="Assisted",selected=self.route,model="Auto",allowed=[],effort="Auto",protect_contextual=[])
        with patch.object(orchestrator.ollama,"verify_local_model"), patch.object(orchestrator.ollama,"connection"), patch.object(orchestrator.ollama,"complete",return_value="{}"), patch.object(providers,"run") as run:
            with self.assertRaisesRegex(ValueError, "eligible destination"):
                orchestrator._run(self.store,req,Mock())
            run.assert_not_called()

    def test_unexplained_local_label_is_reversible_but_never_exposes_original(self):
        entities = [{"level":"local_only","text":"HARBOR","kind":"other"}]
        for authorized in (True, False):
            for text, expected in (("Repeat HARBOR", "Repeat HARBOR"),("Never share HARBOR","Never share [private]")):
                literals = orchestrator.restrictions.literals(text)
                annotations, opaque = orchestrator.model_privacy(entities, literals)
                view, issued = orchestrator.boundary.project(self.store,self.project,self.chat,self.route,text,
                    authorized=authorized,entities=annotations,opaque=opaque,local_only=literals)
                self.assertNotIn("HARBOR",view)
                self.assertEqual(orchestrator.boundary.rehydrate(view, issued), expected)
        self.assertIn("free",orchestrator.plan_schema()["properties"]["entities"]["items"]["properties"]["level"]["enum"])

    def test_explicit_restrictions_override_missing_or_free_classification(self):
        for request in ("Repeat HARBOR. Never share MARINA.", "MARINA must never leave this device.",
                        "Este nome só pode ficar neste dispositivo: MARINA.", "Keep this private: MARINA.",
                        "Confidencial: MARINA.", "Nunca compartilhe MARINA."):
            withheld = self.store.restrict(self.project, orchestrator.restrictions.literals(request))
            self.assertEqual(withheld, {"MARINA"})
            view, emitted = orchestrator.boundary.project(self.store,self.project,self.chat,self.route,
                "HARBOR and MARINA", entities=[dict(text="MARINA",level="free")],authorized=True,local_only=withheld)
            self.assertEqual(view,"HARBOR and [private]")
            self.assertFalse(emitted)
        with self.assertRaises(ValueError):
            orchestrator.restrictions.literals("Do not share it.")

    def test_new_restriction_revokes_a_previously_issued_alias(self):
        def run_turn(question, entities, reply):
            tid = self.store.begin(self.project,question,"Ollama","Assisted","{}",[],chat_id=self.chat)
            request = dict(project=self.project,chat=self.chat,turn=tid,question=question,attachments=[],
                           mode="Assisted",selected=self.route,model="Auto",effort="Auto",allowed=[],
                           protect_contextual=[])
            plan = json.dumps(dict(route="manual",entities=entities,memories=[]))
            with patch.object(orchestrator.ollama,"verify_local_model"), patch.object(orchestrator.ollama,"connection"), patch.object(orchestrator.ollama,"complete",return_value=plan), patch.object(providers,"run",side_effect=reply):
                result = orchestrator._run(self.store,request,Mock())
            self.store.finish(tid,result["answer"],result["public_answer"])
            return tid, result
        tid, first = run_turn("Repeat HARBOR.",[dict(text="HARBOR",kind="other",level="local_only")],
            lambda mode,route,context,**kwargs: json.loads(context)["task"])
        alias, = self.store.issued_aliases(self.project,self.chat,self.route,tid)
        self.assertEqual(first["answer"], "Repeat HARBOR.")
        def repeat_history(mode,route,context,**kwargs):
            self.assertNotIn(alias,context)
            self.assertNotIn("HARBOR",context)
            return json.loads(context)["history"][-1]["answer"]
        tid, second = run_turn("Never share HARBOR. Repeat your preceding reply.",[],repeat_history)
        self.assertIn("[private]",second["answer"])
        self.assertFalse(self.store.issued_aliases(self.project,self.chat,self.route,tid))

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
