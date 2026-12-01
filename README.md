# RecallWeave

RecallWeave is a Linux chat app with a local Ollama planner, project memory and optional remote responders. Use the conversation sidebar, attach documents or audio and press Enter to send. Shift+Enter inserts a newline. The application opens in dark mode. Settings contains appearance, connections, automatic routing, privacy and project memory.

## Install and open

Download the Debian package and SHA256SUMS from the same release. Open a terminal in the directory containing both files and run:

```sh
sha256sum -c SHA256SUMS
sudo apt install ./recallweave_0.2.7_all.deb
recallweave
```

Alternatively, open RecallWeave from the applications menu. The package includes the GTK 3 application and desktop entry. Python 3.11+, SQLite FTS5, PyGObject and libseccomp come from the distribution. An Ollama service and a locally installed model are required for chat. The default is gemma4-e4b-8k at 127.0.0.1:11434. Settings → Connections lets you select the local model and test configured providers. Model weights and provider credentials are separate from the package. The Gemini destination uses the personal Antigravity OAuth login and Gemini 4 Hydrogen at low effort.

For a disposable trial on a machine with these dependencies:

```sh
trial=$(mktemp -d)
dpkg-deb -x ./recallweave_0.2.7_all.deb "$trial"
XDG_DATA_HOME="$trial/data" "$trial/usr/bin/recallweave"
```

## Send a message

Choose a project and chat, then type or attach a file. The paperclip accepts up to eight files and 48 KB of extracted text per message. The paperclip also accepts recordings of up to five minutes and 24 MiB each (WAV, MP3, FLAC, Ogg/Opus, M4A, AAC and WebM). Selecting audio starts local Whisper transcription. Click the audio filename to read the full transcript before sending. With Auto, send the recording by itself for the full original text, or type a question to analyze it. The audio file stays local.

Supported document inputs include UTF-8 text, Markdown, CSV, source, DOCX body text and text-layer PDFs. PDF extraction uses poppler-utils. The smaller local model has a lower briefing limit than remote models.

The menu beside the paperclip selects Auto or a specific provider, its model and effort, and the sharing mode. In Settings → Routing, choose which connected accounts Auto may use for this project. An empty allowlist keeps Auto on the device. Manual selection pins the destination and the model you chose. The local planner prepares the message and the selected responder answers. Its model appears beside the reply. Use Stop reply to cancel. A worker or desktop interruption keeps the saved turn and reports uncertain delivery without replay.

**Offline** uses local inference with preconnected loopback sockets. **Assisted** projects the question, current decisions, attachments and eligible history into a destination-specific briefing with scoped aliases. **Authorized** permits original protected identifiers under the selected profile. Locally restricted fields are withheld. The information button below each reply opens the sent briefing and cited sources.

Start a new chat for a separate transcript within the project. Start a new project for a separate memory. The recent project, chat, model choices and completed replies survive restart. Existing conversations are retained on upgrade.

## Memory and dogfooding

State the decision in the chat, then correct it in a later message. The local planner proposes a fact and the application checks its source before adding a current version. A correction preserves earlier versions and flags affected drafts. [Memory structure and reproducible dogfood walkthrough](docs/memory-ledgers.md)

The private-permission profile lives under XDG_DATA_HOME/recallweave, normally ~/.local/share/recallweave. Use an encrypted volume if encryption at rest is required. Close the app before backing up the entire profile. [Provider setup](docs/providers.md)

## Development

Run python3 -m unittest discover -s tests and ./scripts/build-deb. The Debian package is written under dist. On a Linux desktop with AT-SPI, scripts/desktop-demo.py exercises an extracted or installed launcher using a disposable project, synthetic conversation and a real worker interruption. The official release check runs on Glenn. [CI contract](docs/native-ci.md) · [Evaluation](docs/memory-evaluation.md) · [Milestones](docs/progress.md)

The code is Apache-2.0. Live microphone capture, unrestricted tool execution, remote machines, sync and additional operating systems are outside this Linux release.

In **Settings → Models**, set each destination’s champion, available contenders and task preferences. **Settings → Routing** controls which destinations Auto may use for the project. When a signed-in Codex destination is enabled, Sol uses the ChatGPT subscription in Auto.
