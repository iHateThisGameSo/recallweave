"""Explicit first-person preferences must be independently grounded before promotion."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from recallweave.memory import apply_proposals
from recallweave.store import Store


class PreferenceTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "profile.sqlite3"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.project = self.store.project("Fixture")
        self.chat = self.store.create_chat(self.project)

    def propose(self, message, subject, value, evidence, kind="fact"):
        turn = self.store.begin(self.project, message, "Local", "Offline", "", [], chat_id=self.chat)
        proposal = dict(kind=kind, subject=subject, value=value, evidence=evidence)
        result, = apply_proposals(self.store, self.project, self.chat, turn, [proposal])
        return turn, result

    def test_grounded_incidental_preference_in_either_language(self):
        cases = [
            ("My name is Rowan Vale. For team updates, I prefer short bullet points. Draft a welcome.",
             "team_update_preference", "short bullet points", "For team updates, I prefer short bullet points."),
            ("Para reuniões, prefiro pautas curtas. Prepare a abertura.", "preferência de reuniões",
             "pautas curtas", "Para reuniões, prefiro pautas curtas."),
            ("I prefer tea.", "personal preference", "tea", "I prefer tea."),
            ("Eu prefiro maçãs.", "preferência pessoal", "maçãs", "Eu prefiro maçãs."),
        ]
        reader = Store(self.path)
        self.addCleanup(reader.close)
        for message, subject, value, evidence in cases:
            with self.subTest(message=message):
                turn, result = self.propose(message, subject, value, evidence)
                self.assertEqual(result["status"], "saved")
                source = reader.memory_provenance(self.project, result["id"])
                self.assertEqual((source["turn_id"], source["evidence"]), (turn, evidence))
                self.assertIn(result["id"], [r["id"] for r in reader.recall(self.project, subject)])

    def test_scope_exact_value_uncertainty_and_authorship(self):
        for message, subject, value, evidence in [
            ("For emergencies, I prefer phone calls.", "personal preference", "phone calls",
             "For emergencies, I prefer phone calls."),
            ("For team updates, I prefer short bullet points.", "contact_preference", "short bullet points",
             "For team updates, I prefer short bullet points."),
            ("For team updates, I prefer short bullet points.", "team_update_preference", "points",
             "For team updates, I prefer short bullet points."),
            ("If asked, I prefer tea.", "preference", "tea", "I prefer tea"),
            ("I prefer tea or coffee.", "preference", "tea", "I prefer tea"),
            ("I prefer tea?", "preference", "tea", "I prefer tea"),
            ('The letter says: "I prefer tea."', "preference", "tea", "I prefer tea."),
            ("Translate the next sentence. I prefer tea.", "preference", "tea", "I prefer tea."),
            ("The guest answered:\nI prefer tea.", "personal preference", "tea", "I prefer tea."),
            ("Here is a sample response:\nI prefer tea.", "personal preference", "tea", "I prefer tea."),
            ("A speaker wrote:\nI prefer tea.", "preference", "tea", "I prefer tea."),
            ("A personagem diz:\nEu prefiro chá.", "preferência", "chá", "Eu prefiro chá."),
            ("Do not remember this. I prefer tea.", "preference", "tea", "I prefer tea."),
            ("I prefer tea without milk.", "preference", "tea", "I prefer tea"),
        ]:
            with self.subTest(message=message, subject=subject):
                _, result = self.propose(message, subject, value, evidence)
                self.assertNotEqual(result["status"], "saved")
        _, result = self.propose("I prefer tea.", "preference", "tea", "I prefer tea.", "suggestion")
        self.assertEqual(result["status"], "suggested")
        self.assertEqual(self.store.memories(self.project), [])
