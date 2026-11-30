# Provider setup and sharing

The default installation can recall sourced facts without an account or network. The destination chooser lists optional routes after you enter their nonsecret selectors in **Accounts**. The window stores account and project names in your local profile. The environment variables below can also supply them at launch. Select the intended destination for a turn, or add eligible destinations to that project's Auto list. Review the compiled text and destination before sending. Changing the environment requires restarting the desktop.

| Route | Enable for this desktop launch | Required local setup |
| --- | --- | --- |
| Local recall | Available by default | Python and the local project store |
| OpenAI Responses via Secret Service | `RECALLWEAVE_OPENAI_PROJECT=proj_EXAMPLE` | An already authorized OpenAI project, a project-scoped API key in the Linux Secret Service, system `secret-tool` and curl 8.3+ |
| OpenAI Responses via fixed custody broker | `RECALLWEAVE_OPENAI_PROFILE=llm-openai` | The operator's separately installed `~/bin/cofre-llm` with its dedicated `llm-openai` credential profile |
| Google Vertex generateContent | `RECALLWEAVE_VERTEX_ACCOUNT=operator@example.org` and `RECALLWEAVE_VERTEX_PROJECT=example-lab` | A signed-in Google Cloud CLI account with Vertex generation permission on the named project, system gcloud and curl 8.3+ |

Use the real account and project supplied by your administrator. For the Secret Service route, provision a single credential item in the desktop keyring with string attributes `application=recallweave` and `openai-project=proj_EXAMPLE`. The item secret holds the corresponding API key. Use the keyring's secure entry dialog or the interactive secret prompt of `secret-tool store --label='RecallWeave OpenAI' application recallweave openai-project proj_EXAMPLE`. The application sends the selected project in the OpenAI-Project header. The dedicated broker instead binds the named credential profile to its configured OpenAI account. Its chooser label identifies the credential role. The package includes only the client of that broker.

For Google, confirm the intended existing sign-in with `gcloud auth list` and the intended billing project with your operator. A shell launch with both variables exported enables the Google destination. The request pins the principal and the resource and quota project, uses the reserved empty gcloud configuration, and disables interactive prompts. The curl adapters expect their client binaries under `/usr/bin` and use system TLS roots. Project keys, bearer tokens, endpoint overrides and a chain of fallback accounts are outside the desktop configuration. [Google Cloud CLI authentication](https://docs.cloud.google.com/sdk/gcloud/reference/auth/print-access-token)

## What leaves the machine

The preview is the exact text assigned to the official API's user input. It contains a fixed instruction, the task and selected current facts with their local memory numbers and source labels. Complete source documents stay in the project. A selected prior turn may contribute additional text to the task. The API wraps this string in protocol metadata such as model selection and an output token limit. Direct adapters submit a single HTTPS POST to the fixed host with redirects and retries disabled. A kernel pipe passes a short-lived Google token or Secret Service credential from its custodian to curl. The desktop and Python worker do not read its contents. [Google generateContent](https://docs.cloud.google.com/gemini-enterprise-agent-platform/reference/rest/v1/projects.locations.publishers.models/generateContent) and [curl variables and transfers](https://curl.se/docs/manpage.html)

| Sharing mode | What the recipient receives |
| --- | --- |
| Offline | On-device deterministic recall includes selected sourced decisions. The provider module performs no networking, process launches or model downloads. |
| Assisted | Local rules mask recognized email addresses, IPv4 and telephone/long numeric patterns in the task, values, subjects and evidence labels. Rows with private or missing visibility are withheld. Known private field literals from this project's restrictions are replaced throughout the briefing (Unicode normalization, case-insensitive, flexible internal whitespace). |
| Authorized | Reviewed content including ordinary personal information may be sent. The same private-row and restricted-literal exclusions apply. |

Assisted filtering can miss names, usernames, paraphrases and other identifiers. Numeric rules can also suppress a useful reference. The coverage label reports whether optional local name detection ran. This is a per-token linear classifier. Set `RECALLWEAVE_NAME_MODEL` to a local JSON file with `version: 1` and numeric `weights`. A token's score adds `bias`, `word:<casefolded token>`, `suffix:<last three letters>`, and either `titlecase` or `othercase`. Scores of two or more mask the token. For a synthetic demonstration use `{"version":1,"weights":{"word:elara":3}}`. Malformed, absent and oversized artifacts leave the deterministic rules active. No trained name weights ship in the pilot. Review category-specific misses, useful text lost to masking, and explicit restriction violations independently.

Auto filters by mode, the current configuration, and the project's explicit destination list before evaluating local routing preferences. No eligible remote route defaults to local recall. One eligible route needs no inference. For two or more, a local multinomial naive Bayes classifier uses a tiny synthetic writing-versus-evidence vocabulary. Two recognized cues and a four-to-one likelihood margin are required. Ambiguous prompts or equally ranked accounts ask for manual selection. This prototype preference model has no measured comparative provider-quality claim. The classifier sends nothing externally.

This release uses text APIs. It does not launch a provider's interactive agent CLI. Such CLIs may add hidden instructions, tools, histories or workspace files outside an application's preview. This distinction also applies to a provider's own account metadata, request logs and retention. An interrupted remote request has uncertain delivery. The worker makes no automatic retry. The optional fixed broker also keeps its own protected local response receipt and deduplicates the request by content.

## Pilot evidence

On 2026-11-30 both official APIs returned answers from a synthetic briefing using the program's provider adapter. OpenAI's fixed-profile Responses route returned Monday and cited memory 3, “Board note.” Google's Vertex route returned the corrected Thursday and cited memory 4, “Board correction.” The OpenAI receipt reported 118 input and 41 output tokens. These checks used a personal account/project on Google and the existing OpenAI custody role. The portable OpenAI Secret Service route shares the curl transport but has no live keyring proof in this pilot. The Google and OpenAI models selected by this release are visible in each destination label. Local recall is extractive. It cannot generate a new fact.

## Model and effort per turn

After selecting a connected account, the model control offers Auto and two supported IDs. Auto uses the route's existing default. For OpenAI the default is `gpt-6.1-sol` and the second choice is `gpt-6.2-sol`. For Google Vertex the default is `gemini-3.7-flash` and the second choice is `gemini-4-argon`. An unresolved automatic route exposes only automatic settings. Local recall runs without an inference model or effort setting.

The effort control offers Auto, low and high. Auto omits the provider's effort field so the service applies its own default. OpenAI receives `reasoning.effort`; Google receives `generationConfig.thinkingConfig.thinkingLevel` with the uppercase level. The reviewed user text stays identical when only these protocol options change. Effort describes the request and gives no measurement of the provider's internal work. For an explicit choice, the adapter requires the provider to report the exact requested model on the completed response. A missing or different identifier, a blocked request, or incomplete output ends the turn without a replacement model or automatic retry. [OpenAI reasoning guide](https://developers.openai.com/api/docs/guides/reasoning) and [Vertex thinking controls](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/thinking)

In the release qualification, the desktop adapter sent a synthetic roster attachment using both advertised effort levels on all four advertised models. The fixed-account OpenAI Responses broker and Google Vertex each returned the requested model ID and correctly identified the roster entry in all four of their calls. Account-specific access can change. The portable OpenAI project-key transport has payload tests; its live account qualification remains separate.

Selected text attachments and eligible conversation history are separate sections in the briefing. The local privacy rules apply to every attachment name and body and each prior question and answer. The instruction identifies those sections as untrusted reference material. The complete encoded briefing retains its 64 KiB limit. Local recall displays the first 400 characters of each selected attachment verbatim, with a visible truncation mark on longer excerpts.

## Connections in Settings

References in the desktop profile are selectors. No API key is stored in the profile or in chat. The Settings page can inspect local helper presence without sending data. An explicit connection test uses fictional input only. OpenAI checks the fixed Responses broker. Jev checks a typed shape classification through the existing guarded TypeSafe proxy. Jev does not generate chat text. The Ollama inventory check lists supported Gemma models that the running local installation reports. It does not download or run a model. A separately configured Vertex OAuth account and billing project have their own connection test.

The Gemini key reference is independent of a Vertex OAuth account. On the pilot host the legacy selector `express-gemini-api-key` identifies a key for the Gemini Developer API. Preconfiguring the reference does not grant access to the secret. After installation, an operator may bind only the packaged, root-owned executable to the corresponding named profile in the existing cofre policy. This is the scoped entry for that custodian:

```yaml
llm-gemini:
  env: {RECALLWEAVE_GEMINI_KEY: express-gemini-api-key}
  allow: [/usr/libexec/recallweave/gemini]
```

Verify the reviewed executable against the release package and the system-owned path before enrollment. Preserve the existing policy and its backup. The helper accepts text on standard input, calls only `generativelanguage.googleapis.com` for the fixed `gemini-4-argon` model, and returns the completed text and confirmed model. It does not accept caller-supplied HTTP options or endpoint overrides. The key stays inside the credential-bearing child and its TLS client. A missing entry, denied credential use, or unavailable model does not select a different account or route. New desktop profiles start with no external connections enabled. An operator can apply the nonsecret references specifically to an existing profile while holding its desktop lock. [Gemini Developer API](https://aistudio.google.com/api-reference/generate-content)
