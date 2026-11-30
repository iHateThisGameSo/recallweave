import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from recallweave import boundary, memory
from recallweave.store import Store


class ScopedTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "journal.db"
        self.store = self.open()
        self.p = self.store.project("Field Study")
        self.chat = self.store.create_chat(self.p)

    def open(self):
        store = Store(self.path)
        self.addCleanup(store.close)
        return store

    def turn(self, question, project=None, chat=None):
        return self.store.begin(project or self.p, question, "Local", "Offline", "", [],
                                chat_id=chat or self.chat)

    def project(self, text, **options):
        return boundary.project(self.store, self.p, self.chat, "Provider A", text, **options)

    def submit(self, question, subject, value, kind="fact", **options):
        tid = self.turn(question)
        proposal = dict(subject=subject, value=value, evidence=question, kind=kind, **options)
        return tid, memory.apply_proposals(self.store, self.p, self.chat, tid, [proposal])[0]

    def test_plain_unicode_is_preserved_even_next_to_a_replacement(self):
        free = "Compare ① e 1, ﬂ e fl. Cafe\u0301!"
        self.assertEqual(self.project(free), (free, {}))
        projected, aliases = self.project(free + " Write to Jo@example.org.")
        self.assertTrue(projected.startswith(free))
        self.assertEqual(boundary.rehydrate(projected, aliases), free + " Write to Jo@example.org.")
        original = "Compare ① with 1; code Ａ＋Ｂ."
        self.assertEqual(self.project(original, local_only=["A+B"])[0], "Compare ① with 1; code [private].")

    def test_tiers_visible_context_policy_and_destination_authorization(self):
        subject = "A equipe Sol e Ana Reis usam teste@example.org. CPF 123.456.789-00. Ref BRAVO."
        annotations = [{"text": "Sol", "level": "free", "kind": "team"},
                       {"text": "Ana Reis", "level": "contextual", "kind": "person"},
                       {"text": "BRAVO", "level": "protected", "kind": "code"}]
        self.store.remember(self.p, "Internal", "Sol e Ana", "Notes", "No sharing", private=True)
        value, aliases = self.project(subject, entities=annotations)
        self.assertNotIn("Sol e Ana", value)
        for literal in ("teste@example.org", "123.456.789-00", "BRAVO"):
            self.assertNotIn(literal, value)
            self.assertIn(literal, aliases.values())
        value, _ = self.project(subject, entities=annotations, authorized=True)
        self.assertIn("teste@example.org", value)
        self.assertIn("BRAVO", value)
        self.assertNotIn("Sol e Ana", value)
        name = "Meu nome é Ana Reis."
        self.assertEqual(self.project(name)[0], name)
        masked, emitted = self.project(name, protect_contextual=True)
        self.assertNotIn("Ana Reis", masked)
        self.assertEqual(boundary.rehydrate(masked, emitted), name)
        masked, _ = self.project("Rede 10.3.4.5, host 2001:db8::7 e inválido 999.999.1.2.")
        self.assertNotIn("10.3.4.5", masked)
        self.assertNotIn("2001:db8::7", masked)
        self.assertIn("999.999.1.2", masked)
        self.assertNotIn("10.3.4.5", self.project("Host 10.3.4.5.")[0])
        item = dict(text="Cinder", level="protected", kind="Cinder")
        self.assertNotIn("CINDER", self.project("Cinder", entities=[item])[0])

    def test_scope_restart_and_only_emitted_aliases_rehydrate(self):
        literal = "pilot@example.org"
        alias, issued = self.project(literal)
        again, _ = boundary.project(self.open(), self.p, self.chat, "Provider A", literal)
        other_chat = self.store.create_chat(self.p)
        neighbor = self.store.project("Field Study II")
        other_project_chat = self.store.create_chat(neighbor)
        self.assertEqual(alias, again)
        alternatives = [boundary.project(self.store, p, c, d, literal)[0] for p, c, d in
                        [(self.p, self.chat, "Provider B"), (self.p, other_chat, "Provider A"),
                         (neighbor, other_project_chat, "Provider A")]]
        self.assertEqual(len(set([alias, *alternatives])), 4)
        with self.assertRaises(ValueError):
            boundary.project(self.store, neighbor, self.chat, "Provider A", literal)
        forged, none = self.project(f"Copied {alias}")
        self.assertEqual(none, {})
        self.assertEqual(boundary.rehydrate(forged, none), forged)
        self.assertEqual(boundary.rehydrate(alias+" "+alternatives[0], issued), literal+" "+alternatives[0])

    def test_credentials_not_indexed_persisted_or_added_as_suggestions(self):
        # Invented canary with no authentication capability.
        canary = "fixture-only-canary-572"
        for value in ("Minha senha é " + canary, "My VPN password is " + canary,
                      "OPENAI_API_KEY=" + canary, {"nested": [{"password": canary}]},
                      {"subject": "Senha do sistema", "value": canary}):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "cannot be saved"):
                boundary.ensure_persistable(value)
        boundary.ensure_persistable("Contact pilot@example.org about the password policy.")
        for authorized in (True, False):
            self.assertEqual(self.project("Senha: "+canary, authorized=authorized), ("[private]", {}))
            item = {"name": "password", "value": canary}
            self.assertEqual(self.project(item, authorized=authorized)[0]["value"], "[private]")
            self.assertEqual(self.project(json.dumps(item), authorized=authorized), ("[private]", {}))
            with self.assertRaisesRegex(ValueError, "cannot be saved"):
                boundary.ensure_persistable(json.dumps(item))
        with self.assertRaises(ValueError):
            self.store.remember(self.p, "Senha do sistema", canary, "Ticket", "Rotated.")
        with self.assertRaises(ValueError):
            self.turn("Password: " + canary)
        tid = self.turn("The access procedure is documented.")
        with self.assertRaises(ValueError):
            self.store.finish(tid, "Password: " + canary)
        result = memory.apply_proposals(self.store, self.p, self.chat, tid, [
            dict(kind="suggestion", subject="password", value=canary, evidence="other")])
        self.assertEqual(result[0]["status"], "rejected")
        self.assertFalse(self.store.memories(self.p))
        self.assertFalse(self.store.recall(self.p, "canary"))
        for file in self.path.parent.glob("journal.db*"):
            self.assertNotIn(canary.encode(), file.read_bytes())

    def test_grounding_provenance_retries_and_unconfirmed_suggestions(self):
        tid, result = self.submit("Meu nome é Ana Reis.", "nome", "Ana Reis")
        self.assertEqual(result["status"], "saved")
        proof = self.open().memory_provenance(self.p, result["id"])
        self.assertEqual((proof["chat_id"], proof["turn_id"], proof["evidence"]), (self.chat, tid, "Meu nome é Ana Reis."))
        proposal = dict(kind="fact", subject="nome", value="Ana Reis", evidence="Meu nome é Ana Reis.")
        self.assertEqual(memory.apply_proposals(self.store, self.p, self.chat, tid, [proposal])[0]["status"], "duplicate")
        for q, evidence, val, expected in [
            ("If the office is Porto, what should I book?", "the office is Porto", "Porto", "suggested"),
            ("The office is Recife.", "The office is Recife.", "Lisbon", "rejected"),
            ("The office is Paris or Lisbon.", "The office is Paris", "Paris", "suggested"),
            ("The office is Recife, the park is Alder.", "The office is Recife, the park is Alder.", "Alder", "suggested"),
        ]:
            turn = self.turn(q)
            out = memory.apply_proposals(self.store, self.p, self.chat, turn,
                [dict(kind="fact", subject="office", value=val, evidence=evidence)])
            self.assertEqual(out[0]["status"], expected, q)
        self.assertEqual(len(self.store.suggestions(self.p)), 3)
        self.assertEqual(len(self.store.memories(self.p)), 1)

    def test_correction_without_id_resolves_only_one_unequivocal_current_subject(self):
        for kind in ("fact", "correction"):
            subject = f"Harbor {kind} deadline"
            _, original = self.submit(f"The {subject} is 14 August.", subject, "14 August")
            question = f"Correction: the {subject} is now 28 August."
            _, revised = self.submit(question, subject, "28 August", kind)
            self.assertEqual(revised["status"], "saved")
            item = self.open().memory(self.p, revised["id"])
            self.assertEqual((item["previous"], item["value"]), (original["id"], "28 August"))
        self.store.remember(self.p, "Jordan role", "Audio", "A", "A roster")
        self.store.remember(self.p, "Jordan role", "Design", "B", "B roster")
        _, ambiguous = self.submit("Correction: Jordan role is now lights.", "Jordan role", "lights", "correction")
        self.assertEqual(ambiguous["status"], "suggested")
        _, wrong = self.submit(question.replace("28", "30"), subject, "30 August", "correction", previous=99999)
        self.assertEqual(wrong["status"], "rejected")

    def test_private_correction_keeps_versions_local_after_restart(self):
        first = self.store.remember(self.p, "Harbor gate", "North", "Internal plan", "Restricted gate.", private=True)
        _, updated = self.submit("Correction: Harbor gate is now South.", "Harbor gate", "South", "correction")
        reader = self.open()
        self.assertEqual(reader.current_version(self.p, first)["id"], updated["id"])
        self.assertTrue(reader.memory(self.p, updated["id"])["private"])
        value, aliases = boundary.project(reader, self.p, self.chat, "Provider B",
                                          "North and South", authorized=True)
        self.assertEqual((value, aliases), ("[private] and [private]", {}))

    def test_turn_binding_is_atomic_and_cancellation_prevents_binding(self):
        tid = self.turn("Draft a schedule")
        v = self.store.remember(self.p, "Venue", "Room A", "Minutes", "Room A")
        packet = dict(route="Provider A", model="Sample", effort="low", context='{"task":"safe"}', memory_ids=[v])
        other = self.store.create_chat(self.p)
        with self.assertRaises(ValueError):
            self.store.bind_plan(tid, self.p, other, packet)
        with self.assertRaises(ValueError):
            self.store.bind_plan(tid, self.p, self.chat, dict(packet, memory_ids=[v, 111111]))
        self.assertFalse(self.store.turns(self.p)[0]["memory_ids"])
        self.store.bind_plan(tid, self.p, self.chat, packet)
        self.store.bind_plan(tid, self.p, self.chat, packet)
        with self.assertRaises(ValueError):
            self.store.bind_plan(tid, self.p, self.chat, dict(packet, model="Different"))
        saved = self.open().turns(self.p)[0]
        self.assertEqual((saved["context"], saved["memory_ids"], saved["route"]), (packet["context"], [v], "Provider A"))
        self.store.interrupt(tid, "Canceled.")
        with self.assertRaises(ValueError):
            self.store.bind_plan(tid, self.p, self.chat, packet)
