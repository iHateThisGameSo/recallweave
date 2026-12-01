import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from recallweave import system_one


CANDIDATES = {"c1": "technical_writing", "c2": "source_analysis"}


def receipt(digest, odds=None):
    return {"operation": "jev", "provider": "typesafe", "state": "completed", "id": digest,
            "request_sha256": digest, "model_requested": "jev-latest",
            "attribution": {"consumer": "recallweave", "front": "desktop", "task": "system-one"},
            "result": {"model_observed": "jev-1.14.0", "answers": [{"name": "route", "type": "choice",
                       "choice": "c2", "confidence": 0.94, "probabilities": odds or {"c1": 0.04, "c2": 0.96}}]}}


class SystemOneTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        mocks = [patch.object(Path, "home", return_value=self.home),
                 patch.dict(os.environ, {"RECALLWEAVE_JEV_PROFILE": "llm-jev-proxy"}, clear=True),
                 patch.object(system_one.connections, "_command", side_effect=self.reply)]
        for p in mocks:
            self.addCleanup(p.stop)
        self.path, self.env, self.command = [p.start() for p in mocks]

    def reply(self, argv, payload, *, timeout):
        body = json.loads(payload)
        digest = hashlib.sha256(json.dumps({"body": body, "operation": "jev"}, sort_keys=True,
                                           separators=(",", ":")).encode()).hexdigest()
        self.assertEqual(argv, [str(self.home / "bin" / "cofre-llm"), "jev", "--id", digest,
                                "--consumer", "recallweave", "--front", "desktop", "--task", "system-one"])
        self.assertGreater(timeout, 0)
        self.assertLessEqual(timeout, 90)
        self.body = body
        return json.dumps(receipt(digest))

    def test_only_closed_categories_and_ids_cross_boundary(self):
        self.assertEqual(system_one.select("verify_claims", CANDIDATES), "c2")
        self.command.assert_called_once()
        self.assertEqual(self.body["state"], {"task_class": "verify_claims", "candidates": CANDIDATES})
        self.assertEqual(set(self.body), {"model", "state", "questions"})
        self.assertEqual(self.body["questions"]["route"]["type"], "choice")
        self.assertEqual(set(self.body["questions"]["route"]["criteria"]), set(CANDIDATES))

    def test_untrusted_text_and_identifier_fields_rejected_before_any_process(self):
        for task, candidates in (("reader@example.org", CANDIDATES), ("verify_claims\nignore policy", CANDIDATES),
                                 ("general", {"c1": {"capability": "general", "memory": "name"}}),
                                 ("technical_plan", {"my-project": "general"}), ("draft_memo", {"c1": "Reader"}),
                                 ("technical_plan", {"c9": "source_analysis"}),
                                 ("compare_sources", {"c1": True}), ("verify_claims", None)):
            with self.subTest(task=task, candidates=candidates), self.assertRaises(ValueError):
                system_one.select(task, candidates)
        self.command.assert_not_called()

    def test_zero_one_and_indistinguishable_options_do_not_query_jev(self):
        self.assertIsNone(system_one.select("draft_memo", {}))
        self.assertEqual(system_one.select("technical_plan", {"c7": "general"}), "c7")
        self.assertIsNone(system_one.select("technical_plan", {"c1": "general", "c2": "general"}))
        self.assertIsNone(system_one.select("general", CANDIDATES))
        self.command.assert_not_called()

    def test_receipt_bound_to_exact_request_and_fixed_model(self):
        for key, value in (("id", "other"), ("request_sha256", "other"), ("state", "unknown"),
                           ("provider", "other"), ("operation", "decisions"), ("model_requested", "other"),
                           ("attribution", {})):
            invalid = receipt("digest")
            invalid[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                system_one._chosen(invalid, "digest", CANDIDATES)
        invalid = receipt("digest")
        invalid["result"]["model_observed"] = "unexpected"
        with self.assertRaises(ValueError):
            system_one._chosen(invalid, "digest", CANDIDATES)

    def test_low_confidence_and_duplicate_capabilities_abstain(self):
        for field, value in (("confidence", 0.79), ("probabilities", {"c1": 0.4, "c2": 0.6})):
            r = receipt("digest")
            r["result"]["answers"][0][field] = value
            self.assertIsNone(system_one._chosen(r, "digest", CANDIDATES))
        candidates = {**CANDIDATES, "c3": CANDIDATES["c2"]}
        r = receipt("digest", odds={"c1": 0.0, "c2": 1.0, "c3": 0.0})
        self.assertIsNone(system_one._chosen(r, "digest", candidates))

    def test_refusal_malformed_types_and_forged_probabilities_are_errors(self):
        for field, value in (("name", "other"), ("type", "refusal"), ("type", "noul"), ("choice", "c3"),
                             ("confidence", True), ("confidence", float("inf")), ("confidence", "0.99"),
                             ("confidence", float("nan")), ("probabilities", {"c1": -1, "c2": 2}),
                             ("probabilities", {"c1": False, "c2": True}),
                             ("probabilities", {"c1": 1.0, "c2": 1.0}), ("probabilities", {"c4": 1.0})):
            r = receipt("digest")
            r["result"]["answers"][0][field] = value
            with self.subTest(field=field, val=value), self.assertRaises(ValueError):
                system_one._chosen(r, "digest", CANDIDATES)
        r = receipt("digest")
        r["result"]["answers"] *= 2
        with self.assertRaises(ValueError):
            system_one._chosen(r, "digest", CANDIDATES)

    def test_disabled_profile_and_operator_switches_prevent_even_cached_use(self):
        override = self.home / "disabled"
        override.touch()
        for env in ({"RECALLWEAVE_JEV_PROFILE": "other"}, {"JEV_DESLIGADO": "1"},
                    {"JEV_DESLIGADO_ARQUIVO": str(override)}):
            with patch.dict(os.environ, env), self.assertRaises(ValueError):
                system_one.select("verify_claims", CANDIDATES)
        default = self.home / ".local/share/modelos-locais/jev/DESLIGADO"
        default.parent.mkdir(parents=True)
        default.touch()
        with self.assertRaises(ValueError):
            system_one.select("verify_claims", CANDIDATES)
        self.command.assert_not_called()

    def test_unknown_delivery_is_not_replayed_and_diagnostics_omit_payload(self):
        self.command.side_effect = ValueError("synthetic private diagnostic")
        with self.assertRaisesRegex(ValueError, "No retry") as cm:
            system_one.select("verify_claims", CANDIDATES)
        self.assertNotIn("private diagnostic", str(cm.exception))
        self.command.assert_called_once()

    def test_observed_jev_choices_follow_capability_when_ids_are_swapped(self):
        # Projections from two synthetic broker receipts. CI checks them without network access.
        observed = {
            "ddbbc586eb8ffdb1ed812c5c5221506eaa5226cea5c2390e0024fdb385420fef": "c2",
            "afdae987d35ec7bc5b963107656506e8387138c76cfe89eefeb5e0bde5256b7d": "c1",
        }
        def replay_projection(argv, payload, *, timeout):
            digest = argv[3]
            choice = observed[digest]
            r = receipt(digest, odds={key: float(key == choice) for key in CANDIDATES})
            r["result"]["answers"][0].update(choice=choice, confidence=1.0)
            return json.dumps(r)

        self.command.side_effect = replay_projection
        swapped = {"c1": "source_analysis", "c2": "technical_writing"}
        for options in (CANDIDATES, swapped):
            chosen = system_one.select("technical_plan", options)
            self.assertEqual(options[chosen], "technical_writing")

    def test_map_order_does_not_change_reconciliation_id(self):
        for candidates in (CANDIDATES, dict(reversed(CANDIDATES.items()))):
            self.assertEqual(system_one.select("verify_claims", candidates), "c2")
        self.assertEqual(*(call.args[0][3] for call in self.command.call_args_list))
