"""Cross-provider revision keeps the complete draft and reprojects the destination's view."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from recallweave import orchestrator, providers
from recallweave.store import Store


class DraftHandoffTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.store = Store(Path(temp) / "memory.db")
        self.addCleanup(self.store.close)
        self.enterContext(patch.dict(os.environ, {"RECALLWEAVE_OPENAI_PROFILE": "llm-openai",
                                                 providers.AGY_ACCOUNT: "personal-" + "a" * 24}, clear=True))
        self.project = self.store.project("Harbor")
        self.chat = self.store.create_chat(self.project)
        self.source, self.target = providers.routes()[2:]

    def test_full_text_is_reprojected_with_fresh_alias_and_source_restriction(self):
        address = "staff@example.org"
        db, p, chat = self.store, self.project, self.chat
        old = db.alias_for(p, chat, self.source, "email", address)
        initial = "Write a staff notice for staff@example.org."
        t = db.begin(p, initial, "Ollama", "Assisted", "{}", [], chat_id=chat)
        original = "Harbor. " * 500 + old + " Coralie FINAL-PARAGRAPH"
        request = dict(project=p, chat=chat, turn=t, question=initial, mode="Assisted",
                       attachments=[{"name": "note.txt", "text": "Never share Coralie."}],
                       selected=self.source, model="Auto", effort="Auto", allowed=[], protect_contextual=[])
        with patch.object(orchestrator.ollama, "verify_local_model"), patch.object(orchestrator.ollama, "connection"), \
             patch.object(orchestrator.ollama, "complete", return_value='{"route":"manual","entities":[],"memories":[]}'), \
             patch.object(providers, "run", return_value=original) as source:
            stored = orchestrator._run(db, request, Mock())
        self.assertNotIn("Coralie", source.call_args.args[2])
        self.assertIn("Never share [private]", source.call_args.args[2])
        db.finish(t, stored["answer"], stored["public_answer"])
        question = "Revise the full notice, including the final paragraph."
        current = db.begin(p, question, "Ollama", "Assisted", "{}", [], chat_id=chat)
        request = dict(project=p, chat=chat, turn=current, question=question, mode="Assisted", attachments=[],
                       selected=self.target, model="Auto", effort="Auto", allowed=[], protect_contextual=[])
        def plan(_, messages, purpose, *, structured):
            if purpose == "plan":
                self.assertIn(t, structured["properties"]["revision_turn"]["enum"])
                return json.dumps({"route": "manual", "entities": [], "memories": [], "revision_turn": t})
            return '{"entities":[]}'
        with patch.object(orchestrator.ollama, "verify_local_model"), patch.object(orchestrator.ollama, "connection"), \
             patch.object(orchestrator.ollama, "complete", side_effect=plan), patch.object(providers, "run", return_value="done") as dest:
            orchestrator._run(db, request, Mock())
        briefing = json.loads(dest.call_args.args[2])
        row, = briefing["history"]
        self.assertEqual((row["kind"], row["turn"]), ("draft_for_revision", t))
        self.assertTrue(row["answer"].startswith("Harbor. " * 500))
        self.assertTrue(row["answer"].endswith("[private] FINAL-PARAGRAPH"))
        self.assertNotIn("Coralie", str(briefing))
        self.assertNotIn(old, str(briefing))
        self.assertNotIn(address, str(briefing))
        new_alias, = db.issued_aliases(p, chat, self.target, current)
        self.assertIn(new_alias, row["answer"])

    def test_acknowledging_a_correction_does_not_forward_the_affected_draft(self):
        db, p, chat = self.store, self.project, self.chat
        mid = db.remember(p, "Deadline", "Tuesday", "Meeting", "Deadline: Tuesday")
        previous = db.begin(p, "Draft a notice.", self.source, "Assisted", "{}", [mid], chat_id=chat)
        db.finish(previous, "Private working notice", "Private working notice")
        q = "Correction: Deadline is Friday. Only update the decision. Leave the notice alone."
        current = db.begin(p, q, "Ollama", "Assisted", "{}", [], chat_id=chat)
        request = dict(project=p, chat=chat, turn=current, question=q, mode="Assisted", attachments=[],
                       selected=self.target, model="Auto", effort="Auto", allowed=[], protect_contextual=[])
        plan = dict(route="manual", entities=[], revision_turn=0, memories=[dict(subject="Deadline", value="Friday",
                    evidence="Deadline is Friday.", kind="correction", previous=mid)])
        with patch.object(orchestrator.ollama, "verify_local_model"), patch.object(orchestrator.ollama, "connection"), \
             patch.object(orchestrator.ollama, "complete", return_value=json.dumps(plan)), \
             patch.object(providers, "run", return_value="Updated") as dest:
            orchestrator._run(db, request, Mock())
        body = json.loads(dest.call_args.args[2])
        self.assertIn(previous, body["drafts_needing_revision"])
        self.assertNotIn("Private working notice", str(body))
        self.assertNotIn("history", body)

    def test_unrelated_chat_and_offline_turns_cannot_be_selected(self):
        db, p, chat = self.store, self.project, self.chat
        for c, mode in ((chat, "Offline"), (db.create_chat(p), "Assisted")):
            t = db.begin(p, "Draft a letter.", providers.LOCAL, mode, "{}", [], chat_id=c)
            db.finish(t, "Do not transfer.", None)
        from recallweave import revisions
        self.assertFalse(revisions.candidates(db.turns(p, chat), "Revise the letter."))

    def test_oversize_handoff_does_not_send_a_fragment(self):
        row = {"turn": 2, "revision": True, "question": "Draft for revision", "answer": "a" * providers.LIMIT}
        with self.assertRaisesRegex(ValueError, "64 KiB"):
            providers.prepare("Assisted", self.target, "Revise", [], history=[row])
