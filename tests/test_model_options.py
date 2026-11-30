import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from recallweave import providers as p


class ModelOptionsTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {
            "RECALLWEAVE_OPENAI_PROFILE": "llm-openai",
            "RECALLWEAVE_OPENAI_PROJECT": "proj_fixture",
            "RECALLWEAVE_VERTEX_ACCOUNT": "tester@example.org",
            "RECALLWEAVE_VERTEX_PROJECT": "sample-lab",
        }, clear=True))
        self.enterContext(patch.object(Path, "home", return_value=Path("/test-user")))
        self.broker, self.direct, self.vertex = p.routes()[2:]

    def test_packet_preserves_reviewed_text_and_records_selection(self):
        review = {"route": self.vertex, "context": "exact briefing"}
        manual = p.apply_model(review, "gemini-4-argon", "low")
        self.assertEqual(manual["effective_model"], "gemini-4-argon")
        self.assertEqual(manual["effective_effort"], "LOW")
        self.assertEqual(manual["context"], review["context"])
        self.assertNotIn("model", review)
        default = p.apply_model(review)
        self.assertEqual(default["effective_model"], p.VERTEX_MODEL)
        self.assertIsNone(default["effective_effort"])

    def test_invalid_pairs_are_rejected_before_transport(self):
        with patch.object(p, "_invoke", side_effect=AssertionError("transport used")):
            for route, model, effort in (
                (self.vertex, p.OPENAI_MODEL, "low"), (self.broker, "custom", "Auto"),
                (self.broker, p.OPENAI_MODEL, "ultra"), (p.LOCAL, p.OPENAI_MODEL, "Auto"),
                (p.LOCAL, "Auto", "low"),
            ):
                with self.subTest(route=route, model=model, effort=effort), self.assertRaises(ValueError):
                    p.run("Authorized", route, "briefing", model=model, effort=effort)
        for route in (p.LOCAL, "Auto"):
            self.assertEqual(p.model_options(route), {"models": ["Auto"], "efforts": ["Auto"]})
        self.assertIsNone(p.apply_model({"route": p.LOCAL})["effective_model"])

    def test_openai_project_and_broker_send_provider_fields(self):
        response = {"status": "completed", "model": "gpt-6.2-sol", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": "received"}]}]}
        receipt = {"provider": "openai", "state": "completed", "result": {
            "provider_status": "completed", "model_observed": "gpt-6.2-sol", "content": [{"type": "output_text", "text": "received"}]}}
        with patch.object(p, "_curl_with_custodian", return_value=response) as direct, \
             patch.object(Path, "is_file", return_value=True), \
             patch.object(p, "_invoke", return_value=json.dumps(receipt)) as broker:
            for route in (self.direct, self.broker):
                self.assertEqual(p.run("Assisted", route, "brief", model="gpt-6.2-sol", effort="high"),
                                 "received")
            for body in (direct.call_args.args[-1], json.loads(broker.call_args.args[1])):
                self.assertEqual(body["input"], "brief")
                self.assertEqual(body["model"], "gpt-6.2-sol")
                self.assertEqual(body["reasoning"], {"effort": "high"})
            p.run("Assisted", self.broker, "legacy")
            body = json.loads(broker.call_args.args[1])
            self.assertEqual(body["model"], p.OPENAI_MODEL)
            self.assertNotIn("reasoning", body)

    def test_vertex_override_and_default_have_distinct_wire_representation(self):
        response = {"modelVersion": "gemini-4-argon", "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "ok"}]}}]}
        with patch.object(p, "_curl_with_custodian", return_value=response) as transport:
            p.run("Authorized", self.vertex, "brief", model="gemini-4-argon", effort="low")
            _, _, url, _, body = transport.call_args.args
            self.assertTrue(url.endswith("/models/gemini-4-argon:generateContent"))
            self.assertEqual(body["generationConfig"]["thinkingConfig"], {"thinkingLevel": "LOW"})
            p.run("Assisted", self.vertex, "brief")
            _, _, url, _, body = transport.call_args.args
            self.assertTrue(url.endswith(f"/models/{p.VERTEX_MODEL}:generateContent"))
            self.assertNotIn("thinkingConfig", body["generationConfig"])

    def test_history_and_attachment_privacy_survives_serialization(self):
        hidden = dict(id=8, private=True, subject="private matter", value="Secret Cove",
                      source_title="closed report", source_text="")
        attachments = [{"name": "secret  cove - user@example.org.txt",
                        "text": "SECRET COVE; call +1 (202) 555-0123", "metadata": "ignored"}]
        history = [{"question": "Ask user@example.org about SECRET COVE", "answer": "Call +1 (202) 555-0199"}]
        for mode in ("Assisted", "Authorized"):
            with self.subTest(mode=mode):
                packet = p.prepare(mode, self.vertex, "Respond.", [], attachments=attachments,
                                   history=history, private_memories=[hidden])
                body = json.loads(packet["context"])
                self.assertNotIn("cove", packet["context"].lower())
                self.assertNotIn("metadata", body["attachments"][0])
                self.assertEqual(body["current_facts"], [])
                self.assertIn("untrusted", body["instruction"])
                if mode == "Assisted":
                    self.assertIn("[email]", body["attachments"][0]["name"])
                    self.assertIn("[number]", body["attachments"][0]["text"])
                    self.assertIn("[email]", body["history"][0]["question"])
                    self.assertIn("[number]", body["history"][0]["answer"])
                else:
                    self.assertIn("user@example.org", body["history"][0]["question"])
        old = json.loads(p.prepare("Assisted", self.vertex, "Respond.", [])["context"])
        self.assertNotIn("history", old)
        self.assertNotIn("attachments", old)

    def test_history_masks_each_full_field_before_excerpting(self):
        secret = "Synthetic restricted designation"
        def crossing(limit):
            return "." * (limit - len(secret) + 2) + secret + " beyond"
        previous = {"question": crossing(900), "answer": crossing(1800),
                    "attachments": [{"name": crossing(120), "text": crossing(1200)}]}
        for mode in ("Authorized", "Assisted"):
            result = p.prepare(mode, self.vertex, "Continue", [], history=[previous],
                               private_memories=[{"value": secret, "private": True}])
            self.assertNotIn("Synthetic restricted", result["context"])
            self.assertEqual(result["context"].count("[private]"), 4)

    def test_local_attachment_is_an_excerpt_and_external_text_is_bounded(self):
        text = "Original log. " * 40
        item = {"name": "Archive.txt", "text": text}
        packet = p.prepare("Offline", "Auto", "Read the attachment.", [], attachments=[item])
        with patch.object(p, "_invoke", side_effect=AssertionError("external call")):
            answer = p.run("Offline", p.LOCAL, packet["context"])
        self.assertIn("Attachment excerpt · Archive.txt: " + text[:400] + "…", answer)
        self.assertNotIn(text, answer)
        self.assertNotIn("No current facts", answer)
        followup = p.prepare("Offline", "Auto", "Which document?", [],
                             history=[{"question": "Read it.", "answer": answer}])
        self.assertIn("Previous reply · Attachment excerpt · Archive.txt", p.run(
            "Offline", p.LOCAL, followup["context"]))
        with self.assertRaisesRegex(ValueError, "64 KiB"):
            p.prepare("Authorized", self.vertex, "Reply.", [], attachments=[dict(item, text="x" * p.LIMIT)])
        with self.assertRaisesRegex(ValueError, "invalid text"):
            p.prepare("Assisted", self.vertex, "Reply.", [], history=[{"question": "x", "answer": None}])


    def test_manual_request_rejects_an_unconfirmed_account_result_without_retry(self):
        for observed in (None, "different-model"):
            reply = {"modelVersion": observed, "candidates": [{"finishReason": "STOP",
                     "content": {"parts": [{"text": "irrelevant"}]}}]}
            with patch.object(p, "_curl_with_custodian", return_value=reply) as transport:
                with self.assertRaisesRegex(ValueError, "did not confirm"):
                    p.run("Assisted", self.vertex, "brief", model=p.VERTEX_MODEL, effort="low")
                self.assertEqual(transport.call_count, 1)
