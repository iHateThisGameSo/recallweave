import tempfile
import unittest
from pathlib import Path

from recallweave import memory
from recallweave.store import Store


QUESTIONS = (
    "Como me chamo?", "Como eu me chamo?", "Qual é o meu nome completo?",
    "Você lembra do meu nome?", "What's my name?", "What is my full name?",
    "Do you remember my name?", "What am I called?",
    "Qual é o meu nome? Cite a origem da informação.", "What is my full name? Cite its source.",
)


class IdentityRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "project.sqlite"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)

    def save(self, project, subject, value, statement, **options):
        chat = self.store.create_chat(project)
        turn = self.store.begin(project, statement, "Local", "Offline", "{}", [], chat_id=chat)
        proposal = dict(subject=subject, value=value, evidence=statement, kind="fact", **options)
        result, = memory.apply_proposals(self.store, project, chat, turn, [proposal])
        self.assertEqual(result["status"], "saved")
        self.store.finish(turn, "Acknowledged.")
        return result["id"]

    def distractions(self, project):
        self.save(project, "colleague's name", "Cora Vale", "The colleague's name is Cora Vale.")
        self.store.remember(project, "nome", "Nora Vale", "Guest letter", "Meu nome é Nora Vale.")
        self.store.remember(project, "Harbor venue", "Hall C", "Schedule", "The Harbor venue is Hall C.")

    def test_bilingual_questions_return_only_the_authors_sourced_name(self):
        for subject, statement in (("nome", "Meu nome completo é Mara de Sá."),
                                   ("name", "My full name is Mara de Sá.")):
            project = self.store.project(statement)
            identity = self.save(project, subject, "Mara de Sá", statement)
            self.distractions(project)
            reader = Store(self.path)
            try:
                self.assertFalse(reader.turns(project, reader.create_chat(project)))
                for question in QUESTIONS:
                    with self.subTest(statement=statement, question=question):
                        rows = reader.recall(project, question)
                        self.assertEqual([r["id"] for r in rows], [identity])
                        self.assertEqual(rows[0]["source_text"], statement)
            finally:
                reader.close()

    def test_current_version_project_privacy_and_conflicting_identities(self):
        project = self.store.project("Pilot")
        original = self.save(project, "name", "Cora Vale", "My name is Cora Vale.")
        statement = "My name is Mara Vale. This is a correction to the earlier record."
        chat = self.store.create_chat(project)
        turn = self.store.begin(project, statement, "Local", "Offline", "{}", [], chat_id=chat)
        corrected, = memory.apply_proposals(self.store, project, chat, turn, [dict(
            kind="correction", previous=original, subject="name", value="Mara Vale", evidence=statement, private=True)])
        self.assertEqual(corrected["status"], "saved")
        self.distractions(project)
        self.assertEqual([r["id"] for r in self.store.recall(project, "Como me chamo?")], [corrected["id"]])
        self.assertEqual(self.store.recall(project, "What is my full name?", public_only=True), [])
        neighbor = self.store.project("Pilot North")
        self.distractions(neighbor)
        self.save(neighbor, "name", "Vega Reed", "Her name is Vega Reed.")
        self.assertEqual(self.store.recall(neighbor, "What is my full name?"), [])
        self.save(project, "user name", "Luna Cruz", "My full name is Luna Cruz.")
        self.assertEqual(self.store.recall(project, "Como me chamo?"), [])

    def test_turn_wide_opt_out_excludes_facts_and_suggestions(self):
        for directive in ("Do not remember this.", "Não guarde isso.", "Do not remember my city.",
                          "Don't save this to memory.", "Não guarde esta informação."):
            project = self.store.project(directive)
            chat = self.store.create_chat(project)
            source = "I live in Bristol."
            turn = self.store.begin(project, directive + " " + source, "Local", "Offline", "{}", [], chat_id=chat)
            results = memory.apply_proposals(self.store, project, chat, turn, [
                dict(kind=k, subject="city", value="Bristol", evidence=source) for k in ("fact", "suggestion")])
            self.assertTrue(all(r["status"] == "rejected" for r in results))
            self.assertFalse(self.store.memories(project))
            self.assertEqual(self.store._db.execute("SELECT count(*) FROM proposals WHERE turn_id=?", (turn,)).fetchone()[0], 0)

    def test_ordinary_questions_remain_lexical(self):
        project = self.store.project("Pilot")
        self.distractions(project)
        for question in ("What is the colleague's name?", "Does the Harbor venue have a name?",
                         "What is my full name for the Harbor venue booking?"):
            with self.subTest(question=question):
                self.assertTrue(self.store.recall(project, question))
