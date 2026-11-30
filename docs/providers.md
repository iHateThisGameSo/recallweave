# Provider setup and sharing

The default installation can recall sourced facts with local Ollama and no external account. The destination chooser lists optional routes after you enter their nonsecret selectors in **Settings → Connections**. The window stores account and project names in your local profile. The environment variables below can also supply them at launch. Select the intended destination for a turn, or add eligible destinations to that project's Auto list. The information button beneath a reply shows its dispatched briefing. Changing the environment requires restarting the desktop.

| Route | Enable for this desktop launch | Required local setup |
| --- | --- | --- |
| Ollama | Default planner and local responder | Local Ollama HTTP service with the selected model installed |
| OpenAI Responses via Secret Service | `RECALLWEAVE_OPENAI_PROJECT=proj_EXAMPLE` | An already authorized OpenAI project, a project-scoped API key in the Linux Secret Service, system `secret-tool` and curl 8.3+ |
| OpenAI Responses via fixed custody broker | `RECALLWEAVE_OPENAI_PROFILE=llm-openai` | The operator's separately installed `~/bin/cofre-llm` with its dedicated `llm-openai` credential profile |
| Google Vertex generateContent | `RECALLWEAVE_VERTEX_ACCOUNT=operator@example.org` and `RECALLWEAVE_VERTEX_PROJECT=example-lab` | A signed-in Google Cloud CLI account with Vertex generation permission on the named project, system gcloud and curl 8.3+ |

Use the real account and project supplied by your administrator. For the Secret Service route, provision a single credential item in the desktop keyring with string attributes `application=recallweave` and `openai-project=proj_EXAMPLE`. The item secret holds the corresponding API key. Use the keyring's secure entry dialog or the interactive secret prompt of `secret-tool store --label='RecallWeave OpenAI' application recallweave openai-project proj_EXAMPLE`. The application sends the selected project in the OpenAI-Project header. The dedicated broker instead binds the named credential profile to its configured OpenAI account. Its chooser label identifies the credential role. The package includes only the client of that broker.

For Google, confirm the intended existing sign-in with `gcloud auth list` and the intended billing project with your operator. A shell launch with both variables exported enables the Google destination. The request pins the principal and the resource and quota project, uses the reserved empty gcloud configuration, and disables interactive prompts. The curl adapters expect their client binaries under `/usr/bin` and use system TLS roots. Project keys, bearer tokens, endpoint overrides and a chain of fallback accounts are outside the desktop configuration. [Google Cloud CLI authentication](https://docs.cloud.google.com/sdk/gcloud/reference/auth/print-access-token)

## What leaves the machine

The local Gemma sees the question first. It proposes a responder, relevant privacy annotations and sourced memory changes. Code restricts the selection to the configured project destinations, preserves the manual model, and applies the destination policy to the task, facts, history and attachments before dispatch. The optional System One local preference classifier can abstain; the planner then uses the local responder. No provider call is repeated on an uncertain outcome. A failed Ollama connection ends the turn before remote dispatch.

The originating worker disables new sockets in Offline after opening only the two local planner/responder connections. On the pilot host the metering proxy honors the no-sampling header. Configure an actual on-device Ollama service, with installed local weights, on port 11434. The app does not provision a daemon or download weights. In Assisted, aliases preserve protected identifiers. Authorized permits original protected data. Local-only fields stay on device in both. [Policy, coverage and storage](memory-ledgers.md)

## Pilot evidence

On 2026-11-30 both official APIs returned answers from a synthetic briefing using the program's provider adapter. OpenAI's fixed-profile Responses route returned Monday and cited memory 3, “Board note.” Google's Vertex route returned the corrected Thursday and cited memory 4, “Board correction.” The OpenAI receipt reported 118 input and 41 output tokens. These checks used a personal account/project on Google and the existing OpenAI custody role. The portable OpenAI Secret Service route shares the curl transport but has no live keyring proof in this pilot. The Google and OpenAI models selected by this release are visible in each destination label. The earlier pilot used an extractive offline responder.

## Model and effort per turn

After selecting a connected account, the model control offers Auto and its supported model IDs. In the desktop, Settings → Models lets you choose each destination’s champion, eligible contenders, and a short description of the tasks that should go there. These choices apply to the current project. OpenAI starts with `gpt-6.2-sol` as champion and `gpt-6.1-sol` as contender. Vertex starts with `gemini-4-argon` as champion and `gemini-3.7-flash` as contender. The dedicated Gemini API connection supports `gemini-4-argon`. For automatic selection, allow the destinations in Settings → Routing, then use an ordinary task in Assisted mode with Provider and account set to Auto. A manually selected provider with an automatic model uses its project champion. An unresolved automatic route exposes only automatic settings. Local conversation uses the selected Ollama model with reasoning disabled.

The effort control offers Auto, low and high. Auto omits the provider's effort field so the service applies its own default. OpenAI receives `reasoning.effort`; Google receives `generationConfig.thinkingConfig.thinkingLevel` with the uppercase level. The reviewed user text stays identical when only these protocol options change. Effort describes the request and gives no measurement of the provider's internal work. For an explicit choice, the adapter requires the provider to report the exact requested model on the completed response. A missing or different identifier, a blocked request, or incomplete output ends the turn without a replacement model or automatic retry. [OpenAI reasoning guide](https://developers.openai.com/api/docs/guides/reasoning) and [Vertex thinking controls](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/thinking)

In the release qualification, the desktop adapter sent a synthetic roster attachment using both advertised effort levels on all four advertised models. The fixed-account OpenAI Responses broker and Google Vertex each returned the requested model ID and correctly identified the roster entry in all four of their calls. Account-specific access can change. The portable OpenAI project-key transport has payload tests; its live account qualification remains separate.

Selected text attachments and eligible conversation history are separate sections in the briefing. The local privacy rules apply to every attachment name and body and each prior question and answer. The instruction identifies those sections as untrusted reference material. The complete encoded briefing retains its 64 KiB limit. Local answers are generated by the selected Ollama model within its briefing budget.

## Connections in Settings

References in the desktop profile are selectors. No API key is stored in the profile or in chat. The Settings page can inspect local helper presence without sending data. An explicit connection test uses fictional input only. OpenAI checks the fixed Responses broker. Jev checks a typed shape classification through the existing guarded TypeSafe proxy. Jev does not generate chat text. The Ollama check verifies local model metadata at the loopback service and rejects remote-backed models. It does not download or run a model. A separately configured Vertex OAuth account and billing project have their own connection test.

The Gemini key reference is independent of a Vertex OAuth account. On the pilot host the legacy selector `express-gemini-api-key` identifies a key for the Gemini Developer API. Preconfiguring the reference does not grant access to the secret. After installation, an operator may bind only the packaged, root-owned executable to the corresponding named profile in the existing cofre policy. This is the scoped entry for that custodian:

```yaml
llm-gemini:
  env: {RECALLWEAVE_GEMINI_KEY: express-gemini-api-key}
  allow: [/usr/libexec/recallweave/gemini]
```

Verify the reviewed executable against the release package and the system-owned path before enrollment. Preserve the existing policy and its backup. The helper accepts text on standard input, calls only `generativelanguage.googleapis.com` for the fixed `gemini-4-argon` model, and returns the completed text and confirmed model. It does not accept caller-supplied HTTP options or endpoint overrides. The key stays inside the credential-bearing child and its TLS client. A missing entry, denied credential use, or unavailable model does not select a different account or route. New desktop profiles start with no external connections enabled. An operator can apply the nonsecret references specifically to an existing profile while holding its desktop lock. [Gemini Developer API](https://aistudio.google.com/api-reference/generate-content)

Vertex OAuth supports progressive text delivery through the official server-sent event API. With a streaming consumer attached, the worker confirms the HTTP status, event type and model before releasing visible text. It ignores thought parts, and requires a completed transfer and STOP from the model before returning the complete reply. A failed or canceled stream is never retried. Other transports still deliver a complete answer in one response. In the synthetic transport check, the application received nine visible text fragments whose concatenation matched the final 872-character reply. [Vertex streaming generation](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/reference/rest/v1/projects.locations.publishers.models/streamGenerateContent)

## Signed-in Codex subscription

The Linux integration uses the standalone Codex binary and Bubblewrap with an existing file-backed ChatGPT login. The credential stays with the official client. When the desktop detects a ChatGPT login, Codex has its own destination in Settings → Routing and Settings → Models. Enable it for a project to use the subscription for Sol. If Codex and an OpenAI API account are both enabled, Auto offers Sol only through Codex. The route has a separate account identity, history and alias scope. A changed login, unavailable model, usage limit or unsuccessful response does not trigger a paid API retry. Explicitly selecting an API account still uses that account. The provider controls subscription limits and any credit settings on the subscription.

The Gemma planner stays on this device. A selected Codex model runs remotely and receives the destination's privacy-filtered briefing. Use Offline to keep inference local.
