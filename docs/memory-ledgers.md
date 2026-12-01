# What the chat remembers

A project is the long-term memory boundary. Conversations in that project can reuse its sourced facts. Recent conversational wording is scoped to the open chat. A different external destination gets a newly prepared packet under its current policy.

| Local SQLite records | Contents | Use |
| --- | --- | --- |
| projects, chats, turns | User question, selected responder, mode, actual dispatched text, response and delivery state, including separate external and locally rendered replies | Restore the conversation after a restart, inspect a turn and avoid replaying a potentially delivered message |
| versions | Immutable decision, source label and excerpt, creation time, privacy flag and previous version | Retain the correction chain and resolve the current decision |
| current_text | SQLite FTS5 index of current versions | Retrieve candidate evidence in this project |
| turn_versions | Which version each turn used | Cite sources and flag drafts affected by a correction |
| proposals | Evidence extracted from the user's message, disposition and link to a promoted version | Keep ambiguous suggestions out of recall and tie saved facts to a specific user turn |
| restricted_literals | Explicitly named project-local values; quoting a multiword value removes ambiguity. An ambiguous directive blocks external dispatch. |
| aliases, turn_aliases | Original protected literal, alias and owning project, conversation and destination | Preserve references across turns; restore only aliases emitted in the current outbound packet |

The local model suggests facts during the routing pass. Code requires a literal user quotation and checks the relationship between subject and value. Connected providers receive the question and the selected current facts in separate fields. Source excerpts can be inspected from the information button below a reply. Open Settings → Memory to inspect or correct decisions manually. Assistant-generated suggestions are never the source of an automatically promoted fact. The validator favors short explicit assertions in Portuguese or English; ambiguous phrasing can remain a suggestion or produce no entry.

Assisted mode preserves ordinary context, aliases recognized protected identifiers and withholds locally restricted material. Settings → Privacy can also mask contextual entities for each destination. Authorized mode can share protected identifiers with the selected destination. Explicitly local-only data remains withheld. If the model marks an ordinary phrase local-only without evidence of a user restriction, a reversible alias can stand in for it even in Authorized mode. The original stays local. Credentials are consumed by approved local tools through custody profiles. Recognizable passwords and keys are refused before a new turn is saved. Name detection and credential recognition have incomplete coverage. Pasting real secrets is unnecessary for connection setup.

The SQLite file and its derivatives are plaintext under the user's private Linux profile. Back up the entire profile with the application closed. Neither filesystem permissions nor masking outbound text encrypt the database. Upgrading preserves older conversations; it does not retroactively inspect or sanitize their contents.

## First dogfood session

1. Create a disposable project. Choose a connected destination or the local model. Send “The Harbor launch deadline is 14 August. Draft one sentence.”
2. In the same chat send “Correction: the Harbor launch deadline is now 28 August.” Then close the window.
3. Reopen the app and choose another destination. Ask “What is the current Harbor launch deadline? Cite its source and identify which draft needs revision.” Look for 28 August, the correction source and the first draft flagged as out of date.
4. In Assisted mode ask the provider to repeat a fictional email address. Compare the rendered answer with the packet under the reply's information button. The original address belongs in the rendered answer and an alias belongs in the outbound packet. Try the question in a new project to check the boundary.
5. For each surprising result, record the question, responder, source cited and expected fact using fictional data. Quality on real sessions and recall rates over time remain to be measured.

### Self-introductions in drafting requests

For a sentence that directly introduces its author in English or Portuguese, the local planner separately confirms whether the name belongs to the author. It considers the current user message, including the surrounding request, in the same planning pass. A confirmed literal clause can enter project memory even when the model returns an empty general memory list. The memory records the source turn. In a new chat within the project the local responder can retrieve that fact with an empty history. Earlier turns are not re-indexed by this change.

A direct instruction against remembering or saving information skips automatic memory proposals for the whole turn. The ordinary chat message remains in the conversation.

Personal name questions in Portuguese and English retrieve the current name supported by the author’s own declaration in this project. Another person’s introduction in a file or transcript is not evidence of the author’s identity. If eligible declarations disagree, the identity lookup returns no name. Turn details show the planner rule revision and any System One arbitration separately from the dispatched text.
