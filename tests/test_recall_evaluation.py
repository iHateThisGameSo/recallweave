"""Reproducible comparison with two frozen hand-written project handoffs.

Run from the repository root: python3 -m unittest discover -s tests -v
To print both systems' top results: PYTHONPATH=. python3 tests/test_recall_evaluation.py
"""

from contextlib import ExitStack, closing
from typing import NamedTuple
import unittest

from recallweave.store import Store


class Fact(NamedTuple):
    project: str
    subject: str
    value: str
    title: str
    excerpt: str


# Synthetic handover prepared on May 4. Each entry is a separate paragraph with a source.
HANDOFF = {
    "stage": Fact("Mica", "Stage opening", "June 6", "May 4 schedule",
                  "The open-air stage opens June 6."),
    "sound": Fact("Mica", "Kai Morgan", "Sound operator", "May 4 audio roster",
                  "Kai Morgan operates the mixing desk."),
    "light": Fact("Mica", "Kai Morgan", "Lighting supervisor", "May 4 lighting roster",
                  "Kai Morgan directs the lighting crew."),
    "capacity": Fact("Mica", "Audience capacity", "240 people", "May 4 site approval",
                     "The hall holds an audience of 240 people."),
    "annex": Fact("Mica Annex", "Stage opening", "June 8", "May 4 annex schedule",
                  "The annex stage opens June 8."),
    "design": Fact("Mica Annex", "Tent material", "Canvas", "May 4 design record",
                   "The field tent uses canvas."),
}
# Later source documents available to the live project. The baseline remains frozen.
CHANGES = {
    "stage": Fact("Mica", "Stage opening", "June 12", "May 9 revised schedule",
                  "After a site inspection the stage opening moved to June 12."),
    "sound": Fact("Mica", "Kai Morgan", "Sound understudy", "May 9 audio roster",
                  "Kai Morgan covers the mixing desk only if the primary operator is absent."),
    "design": Fact("Mica Annex", "Tent material", "Linen", "May 9 design decision",
                   "The field tent will use linen."),
}
ADDITION = Fact("Mica Annex", "Rain venue", "Birch Hall", "May 9 venue agreement",
                "Birch Hall is reserved for rainy weather.")
# Expected values and sources are explicit acceptance labels independent of retrieval.
CASES = [
    ("Rescheduled event", "Mica", "When is the stage opening?", "June 12", "May 9 revised schedule"),
    ("Similar project", "Mica Annex", "When is the stage opening?", "June 8", "May 4 annex schedule"),
    ("Reassigned homonym", "Mica", "Who covers the mixing desk?", "Sound understudy", "May 9 audio roster"),
    ("Unchanged homonym", "Mica", "Who directs the lighting crew?", "Lighting supervisor", "May 4 lighting roster"),
    ("Unchanged constraint", "Mica", "Audience capacity?", "240 people", "May 4 site approval"),
    ("Changed specification", "Mica Annex", "Tent material?", "Linen", "May 9 design decision"),
    ("New decision", "Mica Annex", "Rain venue?", "Birch Hall", "May 9 venue agreement"),
    ("No evidence in scope", "Mica", "Tent material?", None, None),
]


def evaluate():
    with ExitStack() as resources:
        stores = [resources.enter_context(closing(Store(":memory:"))) for _ in range(2)]
        baseline, live = stores
        ids = {}
        for store in stores:
            for key, (project, *fields) in HANDOFF.items():
                ids[key] = store.remember(store.project(project), *fields)
        for key, (project, *fields) in CHANGES.items():
            live.remember(live.project(project), *fields, previous=ids[key])
        project, *fields = ADDITION
        live.remember(live.project(project), *fields)

        results = []
        for label, project, query, value, title in CASES:
            outputs = []
            for store in (baseline, live):
                rows = store.recall(store.project(project), query)
                outputs.append((rows[0]["value"], rows[0]["source_title"]) if rows else (None, None))
            results.append((label, (value, title), *outputs))
        return results


class RecallEvaluationTest(unittest.TestCase):
    def test_top_result_matches_corrected_value_and_source(self):
        results = evaluate()
        for label, expected, frozen, live in results:
            with self.subTest(label=label):
                self.assertEqual(live, expected)
        self.assertEqual(sum(expected == frozen for _, expected, frozen, _ in results), 4)


if __name__ == "__main__":
    results = evaluate()
    for label, expected, frozen, live in results:
        print(f"{label} | expected {expected} | frozen {frozen} | live {live}")
    for index, system in ((2, "Frozen"), (3, "Live")):
        print(f"{system}: {sum(row[1] == row[index] for row in results)}/{len(results)}")
