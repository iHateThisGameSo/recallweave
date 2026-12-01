# Antigravity client integrity

RecallWeave's Linux x86-64 subscription adapter accepts the Google Antigravity CLI 1.5.21 ELF. The [official install script](https://antigravity.google/cli/install.sh) identifies the [Google updater manifest for Linux amd64](https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests/linux_amd64.json).

On 2026-12-01 that manifest identified the [versioned Linux x64 archive](https://storage.googleapis.com/antigravity-public/antigravity-cli/1.5.21-6662629461196800/linux-x64/cli_linux_x64.tar.gz). Its SHA-512 was verified before reading the single archive member.

| Content | Verified digest |
| --- | --- |
| Release archive, SHA-512 | `bc704c0539f15dcf6f9b0661a68a2a5c18d63ef5e87061b677200e0c2f44cb93ab8920fd3db609cd54b061559620734955112fdc64900ddaa7c48ad621dc06ae` |
| Extracted `antigravity`, 283603680 bytes, SHA-256 | `e8f95b916fc56ee3f79a00c246532cd38657735b1b7ae71a84a9933fbbc09813` |

At runtime the adapter verifies the installed ELF against this digest, seals its temporary memory-backed copy, and supplies that same copy to Bubblewrap in both phases. A CLI update requires verifying the new official archive, reviewing its account and tool behavior, and updating the pin. A mismatch makes the subscription route unavailable.

The agent's restricted metadata probe and the login collection's independent search must identify the same single object. The application attributes used for this lookup are `service=gemini`, `username=antigravity`, and `xdg:schema=org.freedesktop.Secret.Generic`. Only the selected object can supply a secret to the isolated client during authentication. The proxy closes before the conversation is sent.
