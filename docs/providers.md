# Provider setup and sharing

The default installation can recall sourced facts with local Ollama and no external account. The destination chooser lists optional routes after you enter their nonsecret selectors in **Settings → Connections**. The window stores account and project names in your local profile. The environment variables below can also supply them at launch. Select the intended destination for a turn, or add eligible destinations to that project's Auto list. The information button beneath a reply shows its dispatched briefing. Changing the environment requires restarting the desktop.

| Route | Enable for this desktop launch | Required local setup |
| --- | --- | --- |
| Ollama | Default planner and local responder | Local Ollama HTTP service with the selected model installed |
| OpenAI Responses via Secret Service | `RECALLWEAVE_OPENAI_PROJECT=proj_EXAMPLE` | An already authorized OpenAI project, a project-scoped API key in the Linux Secret Service, system `secret-tool` and curl 8.3+ |
| OpenAI Responses via fixed custody broker | `RECALLWEAVE_OPENAI_PROFILE=llm-openai` | The operator's separately installed `~/bin/cofre-llm` with its dedicated `llm-openai` credential profile |
| Codex subscription | Signed-in account detected by the desktop | Standalone Codex client, Bubblewrap and ChatGPT sign-in |

Use the real account and project supplied by your administrator. For the Secret Service route, provision a single credential item in the desktop keyring with string attributes `application=recallweave` and `openai-project=proj_EXAMPLE`. The item secret holds the corresponding API key. Use the keyring's secure entry dialog or the interactive secret prompt of `secret-tool store --label='RecallWeave OpenAI' application recallweave openai-project proj_EXAMPLE`. The application sends the selected project in the OpenAI-Project header. The dedicated broker instead binds the named credential profile to its configured OpenAI account. Its chooser label identifies the credential role. The package includes only the client of that broker.

## Gemini connection policy

RecallWeave permits only economical Gemini models through a verified personal Antigravity (AGY) OAuth session. RecallWeave checks the native client for personal OAuth. Settings → Connections shows availability. The allowed model is Gemini 4 Hydrogen with low effort, a baseline model in the Antigravity subscription. The native AGY client must confirm the personal plan, the exact Hydrogen model and low effort. The desktop pins the login in the local keyring and uses a temporary isolated workspace for each request. A changed login, missing model or request for a tool ends the call. The service controls subscription quotas. [Antigravity model availability](https://antigravity.google/docs/models) Legacy Google Cloud projects, Gemini key profiles and their saved champion or contender settings cannot authorize a turn. Previous chats retain their recorded provider and model.

## What leaves the machine

The local Gemma sees the question first. It proposes a responder, relevant privacy annotations and sourced memory changes. Code restricts the selection to the configured project destinations, preserves the manual model, and applies the destination policy to the task, facts, history and attachments before dispatch. When multiple approved destinations fit, Gemma can ask System One for arbitration through the configured Jev connection. Jev receives a task class and anonymous candidate capabilities. A confident choice selects that destination’s champion. Abstention keeps the response local. The installed Gemma instructions are visible in Settings → Routing. Turn details identify the planner policy and any arbitration. No provider call is repeated on an uncertain outcome. A failed Ollama connection ends the turn before remote dispatch.

The originating worker disables new sockets in Offline after opening only the two local planner/responder connections. On the pilot host the metering proxy honors the no-sampling header. Configure an actual on-device Ollama service, with installed local weights, on port 11434. The app does not provision a daemon or download weights. In Assisted, aliases preserve protected identifiers. Authorized permits original protected data. Local-only fields stay on device in both. [Policy, coverage and storage](memory-ledgers.md)

## Models and effort

Settings → Models holds each connected destination’s champion, eligible contenders and task preference for the current project. An automatically selected model uses the project champion unless the planner explicitly selects an enabled contender. OpenAI defaults to `gpt-6.2-sol` as champion. Settings → Routing controls which destinations may participate in Auto. Local chat uses the selected Ollama model with reasoning disabled.

The effort control offers the values supported by the selected model. OpenAI receives an explicit effort through its supported transport. Turn details identify the model used. A failed request stops that turn.

Selected text attachments and eligible conversation history are separate sections in the briefing. The local privacy rules apply to every attachment name and body and each prior question and answer. The instruction identifies those sections as untrusted reference material. The complete encoded briefing retains its 64 KiB limit. Local answers are generated by the selected Ollama model within its briefing budget.

## Connections in Settings

References in the desktop profile are selectors. No API key is stored in the profile or in chat. The Settings page can inspect local helper presence without sending data. An explicit connection test uses fictional input only. OpenAI checks the fixed Responses broker. Jev checks a typed shape classification through the existing guarded TypeSafe proxy. Jev does not generate chat text. The Ollama check verifies local model metadata at the loopback service and rejects remote-backed models. It does not download or run a model. The planner proposes facts and the runtime checks their evidence before storing them. Local Gemma streams visible answer text. The status line identifies local planning and the selected responder.

## Revising a draft with another provider

When a revision needs an earlier draft in the same conversation, the local planner can identify its turn. A correction to a sourced decision can also identify a unique affected draft. The runtime sends the complete selected text under the new destination’s privacy rules. Prior aliases are resolved locally and projected again. It leaves other chats, Offline drafts and private memory dependencies outside this path. If the projected briefing is too large, the turn stops before dispatch. The prepared briefing identifies the source turn.

## Signed-in Codex subscription

The Linux integration uses the standalone Codex binary and Bubblewrap with an existing file-backed ChatGPT login. The credential stays with the official client. When the desktop detects a ChatGPT login, Codex has its own destination in Settings → Routing and Settings → Models. Enable it for a project to use the subscription for Sol. If Codex and an OpenAI API account are both enabled, Auto offers Sol only through Codex. The route has a separate account identity, history and alias scope. A changed login, unavailable model, usage limit or unsuccessful response does not trigger a paid API retry. Explicitly selecting an API account still uses that account. The provider controls subscription limits and any credit settings on the subscription.

The Gemma planner stays on this device. A selected Codex model runs remotely and receives the destination's privacy-filtered briefing. Use Offline to keep inference local.

## Local speech input

The attachment reader runs faster-whisper on CPU using installed weights, in a separate process with networking disabled. The portable installation layout is `~/.local/share/recallweave/whisper/venv/bin/python` and a CTranslate2 Whisper model under `~/.local/share/recallweave/whisper/model`. The app can also use the existing recording environment and cached faster-whisper-small snapshot on this host. It never downloads models on attachment. If the model is unavailable, the app reports the error and accepts a UTF-8 transcript through the ordinary file picker. Audio is transcribed when attached. The planner decides how to use the resulting text when the message is sent. The local preview and transcript-only route preserve the full recognized words. The analysis route uses the same bounded excerpts as document attachments. Identification of individual speakers and live microphone recording are outside this release.
