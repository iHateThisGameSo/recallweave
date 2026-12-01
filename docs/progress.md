# Linux pilot
Owner: Persio Pucci. Technical lead: this project's implementation chat.
| Milestone | State and evidence | Next step |
| --- | --- | --- |
| Source and correct a project decision | Verified in the installed GTK app, Ubuntu 24.04.5 / GNOME Wayland. The earlier source stayed accessible and the original draft changed to Needs revision. | Try the flow on another distribution. |
| Prepare a destination-specific handoff | The real desktop preview masked a synthetic email in Assisted, preserved it in Authorized and rejected an external account in Offline. Socket creation failed for the offline worker and its child in the regression suite. The frozen handoff retrieved 4/8 expected answers with sources and current memory retrieved 8/8. | Measure human maintenance time and retrieval with held-out paraphrases. |
| Resume across providers after restart | In the installed package, OpenAI Responses drafted from 14 August and cited Proposal.txt. After the correction and a fresh process, Vertex Gemini returned 28 August, cited Amendment.txt and named Draft 1. The stored briefing equaled the reviewed text and the local original opened from the turn. | Validate generalization beyond the synthetic project. |
| Recover from worker failure | AT-SPI acceptance terminated the local worker with SIGKILL. The interrupted turn and earlier history survived another restart without resubmission. A regression verifies termination of a surviving helper process. | Qualify additional desktop environments. |
| Package and integrate | The Debian package builds locally, APT resolves dependencies on Ubuntu, and its extracted launcher runs from a clean profile. Independent review found issues in worker cleanup, destination filtering, stale draft selection, acceptance assertions, window width and packaged guides. Fixes and regression tests are in the candidate branch. Glenn ran the 26 tests and reproduced the package twice. The exported bytes were downloaded and verified after publication. | [0.1.0 release and CI receipt](https://github.com/iHateThisGameSo/recallweave/releases/tag/v0.1.0). |

Use original code under Apache-2.0. No source, history, weights or fixtures imported from private projects. GTK and SQLite are distribution dependencies. Native GTK reduces Linux installation dependencies and provides accessible controls. A per-turn subprocess handles provider execution; SQLite owns durable conversation state. External providers receive the prepared briefing. Desktop, graph and journal share no remote database.

## Product boundaries

The host checkout used as a behavioral reference declares its packages UNLICENSED. This repository incorporates no files from it, the enterprise projects, historical chat records, or paid model distributions. Apache-2.0 covers new application code. The separately installed Linux libraries and command-line clients retain their respective licenses. The generic host pre-push guard handles protected branches; the application adds a unit suite, package build and desktop acceptance run.

The runtime is one local inference process per turn. Plaintext SQLite and local copies of imported UTF-8 documents are part of the user's profile. The pilot has no secure deletion, encrypted sync, automatic updates or archival compliance claim. The 90% grounded recall, 30% time saving and week-two retention targets remain proposed. Multilingual evaluations with independent participants, deletion and verified restoration across devices remain future work.

The owner authorized a source-bound public CI path exclusively on Glenn. The native product gate builds and verifies the package from a read-only tree. Controller admission, deployment, an actual Glenn receipt and release integration have separate evidence. GitHub Actions stays disabled. See [native CI](native-ci.md).

## Reproducing the graphical acceptance

Run the launcher using the install instructions in the README, or build the package and extract it to a temporary directory. From the checkout on a Linux graphical session, run the following for the offline contract. The AT-SPI test needs the distribution's Atspi 2.0 introspection typelib. For the connected test, export the nonsecret selectors in the provider guide and replace both route strings with the displayed OpenAI and Vertex routes, then add `--mode Assisted`.

```sh
trial=$(mktemp -d)
./scripts/build-deb "$trial"
dpkg-deb -x "$trial/recallweave_0.2.0_all.deb" "$trial/layout"
/usr/bin/python3 scripts/desktop-demo.py "$trial/layout/usr/bin/recallweave" 'Local recall · this device' 'Local recall · this device'
```

The review uncovered a case where Gemini returned the correct deadline but could not identify the obsolete draft when that information was appended to the question in plain prose. The candidate gives the model a separate structured list of stale draft IDs. The acceptance script checks the actual date, source title and obsolete draft in the answer. It also opens the source and compares saved context with the preview. One successful connected scenario establishes feasibility; reliability across many projects and model versions remains unmeasured.

## Chat workspace, 0.2

The Linux workspace now opens on the conversation. The sidebar holds separate chats inside a project. The message timeline, document attachments, model and reasoning selector, keyboard composer and per-reply sources are the acceptance surface. A narrower window folds the sidebar and keeps its toggle available. External sends show the destination and prepared context. The upgrade migrates existing turns into a project chat. Explicit model and effort choices are sent through the selected adapter.

The desktop acceptance driver exercised adding, removing and sending a document, two independent chats, reopening the original transcript, correcting a decision, inspecting the cited source, privacy-mode changes and worker interruption. The connected run exercised OpenAI followed by Vertex after restart. Additional live transport checks exercised both effort settings on all four advertised models. The ten-item Jev evaluation and the official build receipt accompany the release. User research and OCR for scanned documents remain open.

## Local planner and direct chat, 0.2.1

The dark GTK workspace sends directly from the composer. Settings groups appearance, local and hosted connections, project Auto permissions, privacy overrides and memory inspection. A normal turn uses the local model for one joint routing, privacy and memory pass. Affirmed, sourced user corrections supersede a version and invalidate prior drafts. The request-specific alias map rehydrates eligible responses. Local Gemma and Vertex OAuth support incremental display; the custody-based OpenAI and Gemini Developer transports return a completed answer.

An Ubuntu GTK acceptance run saved the initial 14 August decision in chat, corrected it to 28 August, then reopened the profile and recovered the new date with its source using OpenAI. The initial run exposed an omitted predecessor ID and a stale conversation dependency; both were corrected. The Debian release includes the dogfood walkthrough and ledger description. The release receipt and Jev criterion results record the measured coverage. General recall accuracy, long-term use and real-world PII detection quality remain for dogfooding.

## Privacy classification, 0.2.2

In an installed 0.2.1 session, an ordinary word in a repeat request was returned as [private]. The planner schema now permits the free level. An ungrounded local-only annotation keeps the original off the wire using a request-scoped alias, even in Authorized mode, so replies can quote the word. Explicit project restrictions and recognized credentials keep their existing handling.

### Project model roles (0.2.3)

Settings → Models exposes a champion, eligible contenders and a task preference for each connected destination. Preferences are scoped to a project. The preselected OpenAI champion is GPT-6.2 Sol and the Vertex champion is Gemini 4 Argon. Existing per-project Auto permissions are preserved. The local planner reads model roles and task preferences before selecting a responder. The reply header records its selection.

A second end-to-end GTK check enabled the ChatGPT subscription, the OpenAI API and Vertex together. Gemma selected the Codex subscription with GPT-6.2 Sol and the memo returned through that route. The isolated official client verified the ChatGPT identity. Paid OpenAI routes are excluded from Auto while a subscription destination is authorized.

### Offline name recall (0.2.4)

A self-introduction in a drafting request could leave the general memory list empty. The local planner now considers the literal self-introduction separately. The captured fact retains its source and can be retrieved from a new chat in the same project.

## 0.2.5 · Gemma policy, System One and local transcription

The normal worker loads a versioned planner policy on every turn. The desktop exposes that policy in Settings → Routing and records its fingerprint in turn details. System One uses Jev with anonymous task and capability classes. A signed-in Codex subscription answered an implicit mixed analysis and memo request after Gemma selected arbitration. A new Offline chat with a reopened database answered “Como me chamo?” from the original declaration alone. User-selected audio uses local Whisper. The installed policy covers how to handle the transcript, speaker attribution, privacy and memory. General reliability and transcription quality across real speakers remain for dogfooding.

## 0.2.6 · Previous chat navigation

The sidebar retains each conversation row while its title, selection and reply change. Previously, selecting a saved chat rebuilt the list inside GTK’s selection callback and removed the row still handling the click. Wide layouts retain sidebar focus during navigation so the arrow keys can continue moving between chats.

## 0.2.7 · Google route policy and local chat

Removed the Gemini Developer API and Google Cloud Vertex chat routes, including their Settings probes and the packaged key helper. Older project routing preferences cannot re-enable them. The prior 0.2.3 default selected Argon as the project champion even when the connection label showed Flash.

A native AGY personal Google AI Pro session on Linux acknowledged Gemini 4 Hydrogen at low effort and answered a synthetic text request. The authentication proxy closed before submitting the prompt.

A visible GTK test on Linux recovered a fictional author's name and update preference in a fresh chat after a process restart. Both facts had literal evidence from the original turn and the new briefing had empty chat history. A local-only audio attachment displayed Whisper's full transcript. The app now supplies the identity of the answering model to the responder and groups streaming updates after the first visible fragment.

The integrated AGY handoff reproduced a four-step workflow in the visible desktop. Sol drafted an announcement, Hydrogen received the full synthetic draft during a correction, Gemma identified the stale announcement by heading and turn, and Sol cited the corrected date in a new chat. Longer regression fixtures verify filtering and reissuing aliases at the destination.
