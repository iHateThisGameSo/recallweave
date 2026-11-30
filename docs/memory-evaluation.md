# Project memory pilot, 2026-11-30

Each decision has an immutable version ID, a project, a subject, a value and a local source title and excerpt. The app records UTC ingestion time. A correction points to the selected version and may revise any field. People with identical names can have separate decisions. Retrying the same insertion or correction returns its original ID. Two different corrections of one version cannot silently overwrite each other. For an intentional reversal, correct the latest version.

A turn records the question, destination, mode, exact briefing and ordered version IDs in one SQLite transaction before dispatch. Starting a turn rejects evidence that changed since preview. A later correction marks a turn stale if it used that version, even if the correction arrived while a worker was running. Opening the turn's original version recovers the evidence behind the old answer. Repeating a matching terminal event is safe. Supplying a stable request ID to the store also makes retrying turn creation safe.

Retrieval uses SQLite FTS5 and BM25 over subjects, values, source titles and excerpts. Project ID scopes every evidence lookup. A briefing search returns up to eight current versions for up to sixteen distinct content terms from the first 2,048 query characters. The explicit history API can reopen superseded material. The local database is plaintext and a new database file has owner-only permissions. The privacy flag is carried with every version so a destination policy can filter it.

## Frozen handoff comparison

The test uses six hand-written synthetic handoff entries dated May 4 across the fictional Mica and Mica Annex projects. Each entry includes a source and excerpt. Both systems start with that complete record. Only the live store receives three corrections and one new decision dated May 9. The frozen manual handoff also receives project scoping and the same search algorithm. This holds search constant while measuring the effect of saving changes. Each case requires the exact expected value and source in the first result, or an empty result when no scoped evidence exists.

| Case | Frozen handoff result | Current memory result |
| --- | --- | --- |
| Mica stage opening | June 6 | June 12 |
| Mica Annex stage opening | June 8 | June 8 |
| Kai Morgan, mixing desk | Sound operator | Sound understudy |
| Kai Morgan, lighting crew | Lighting supervisor | Lighting supervisor |
| Audience capacity | 240 people | 240 people |
| Annex tent material | Canvas | Linen |
| Annex rain venue | No match | Birch Hall |
| Tent material in Mica | No match | No match |

On 2026-11-30, Python 3.12.3 and SQLite 3.45.1 returned the expected value and source in **8/8** cases for the updated project and **4/8** for the frozen manual handoff. Both systems passed all four cases with unchanged answers. Reproduce the individual values and citations with `PYTHONPATH=. python3 tests/test_recall_evaluation.py`. Run the store regression tests with `python3 -m unittest discover -s tests -v`.

This comparison measures current evidence retrieval from a small, authored English corpus. An equally maintained manual handoff could incorporate the same edits. Human editing time, provider answer quality, paraphrase recall, and retrieval quality at production scale remain unmeasured. The synthetic cases use explicit version selection for corrections and shared vocabulary for search.
