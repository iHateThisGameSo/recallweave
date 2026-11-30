# RecallWeave

RecallWeave is a Linux desktop app for continuing a project with another AI provider. Save a decision alongside its source, use it in a draft, and correct it later. The conversation retains the exact briefing for each turn and marks earlier drafts that used a superseded decision.

## Install and open

On Ubuntu 24.04 with a graphical session, download the Debian package and SHA256SUMS from the release. Open a terminal in the download directory and run:

```sh
sha256sum -c SHA256SUMS
sudo apt install ./recallweave_0.2.0_all.deb
recallweave
```

You can also open **RecallWeave** from the applications menu. The package contains the Python application and desktop entry. GTK 3, PyGObject, Python 3.11 or later, SQLite FTS5 and libseccomp are provided by the distribution. Choose **Accounts** to identify an existing provider account. See the provider setup guide for keyring and Google Cloud CLI prerequisites.

To try the same package without administrator access on a machine with those dependencies:

```sh
trial=$(mktemp -d)
dpkg-deb -x ./recallweave_0.2.0_all.deb "$trial"
XDG_DATA_HOME="$trial/data" "$trial/usr/bin/recallweave"
```

To build the package from a checkout, run `./scripts/build-deb`. The resulting file is in `dist/`. The package has no maintainer scripts. See [provider setup](docs/providers.md) before enabling external calls.

## Chat workspace

Start typing in the composer. **Enter** sends and **Shift+Enter** starts a new line. Use the paperclip or drop a document on the message field. Add UTF-8 text, Markdown, CSV, source code, DOCX body text or a PDF with a text layer. PDF extraction uses the optional distribution package poppler-utils. Scanned images need an OCR text export. Each message accepts up to eight files and 48 KB of extracted text. Remove a file using its chip. Files are read locally and the prepared text appears in the remote preview. Local recall can show source excerpts offline. The model menu beside the paperclip selects automatic routing, a provider account, model, reasoning effort and privacy mode. The available options reflect the selected destination. Without an approved external route, Auto uses local recall.

Use **New chat** to start another conversation in the same project. The sidebar shows each conversation by its first message. In a narrow window the top-left sidebar button opens the list. The current chat, sent messages and replies survive restart. When upgrading from 0.1, existing messages become one conversation per project. Drafts in the composer survive switching chats during the current session.

## Try a correction across providers

1. Create a project with the plus beside the project selector. Choose **Memory → Add decision**. Enter *Harbor launch deadline* as the subject and *14 August* as the decision. Add a source title and the sentence that supports the date. Save and close Memory.
2. In the composer, ask *Draft a sentence with the Harbor launch deadline and cite the source.* Select provider A in the model menu. Send, inspect the destination and prepared text, and confirm. For an offline walkthrough, select Offline and Auto.
3. In **Memory**, select the deadline and choose **Correct decision**. Change the date to *28 August*, name the new source *Amendment.txt*, update the excerpt and save. The earlier draft shows **Needs revision**.
4. Close and reopen the app. Select provider B in the same conversation. Ask *What is the current Harbor launch deadline? Cite the source and identify the draft that needs revision.* Use **Context & sources** below either reply to inspect the exact briefing and open its cited source.
5. Follow-ups can include the four most recent completed, current exchanges from the open chat, with bounded excerpts. A remote destination receives prior conversation text only for the same route and privacy mode. Changing providers can still retrieve the project's current sourced decisions. Every external send has a review step.

## Privacy and recovery

**Offline** uses local search and an extractive responder. **Assisted** applies local PII rules to a connected briefing. **Authorized** sends the reviewed text, with local-only decisions withheld. Select an external provider explicitly or grant automatic routing access through **Auto routes** in that project. A missing optional classifier is reported in the preview. Check the actual wording there, especially names, indirect identifiers and ambiguous numbers.

RecallWeave stores conversation history, source copies and prepared briefings under `$XDG_DATA_HOME/recallweave` (normally `~/.local/share/recallweave`). These are private-permission plaintext files. Use an encrypted user volume for encryption at rest. Close the app before copying the entire profile for backup. A restored profile contains the originals and the permissions that existed when it was copied. Imported files are snapshots. Corrections create a new immutable version.

The desktop commits each pending turn before starting its local inference worker. The worker receives the reviewed context through a private pipe. **Stop reply** cancels local work. If the worker or window dies, the journal keeps the interrupted turn and reports uncertain delivery. A remote service may already have received the request. The app never automatically repeats that call.

## Verification

```sh
python3 -m unittest discover -s tests
./scripts/build-deb
```

On a running Linux desktop with the AT-SPI introspection package, `scripts/desktop-demo.py` drives an installed launcher through the accessibility interface. Pass the exact two route names shown by the app and the desired sharing mode. The script uses a temporary profile and intentionally kills its own local worker. Connected demonstrations send synthetic messages to the selected accounts.

See [memory evaluation](docs/memory-evaluation.md) for the fixed-summary comparison and [project milestones](docs/progress.md) for measured coverage and remaining work.

## License and scope

New project code is licensed under Apache-2.0. The repository includes original code, synthetic fixtures and the Apache license text. System libraries and optional provider software are obtained separately. Voice, MCP and skills, a Git workspace UI, browser control, remote executors, sync and additional operating systems are later milestones.
