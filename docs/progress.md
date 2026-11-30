# Linux pilot
Owner: Persio Pucci. Technical lead: this project's implementation chat.
- [ ] Source and correct a decision in the GTK window. Reopen its local evidence, restart, and recover the current version.
- [ ] Prepare an inspectable, destination-specific handoff. Exercise offline, assisted and authorized modes, and compare corrected recall with a frozen manual summary.
- [ ] Exercise the installed program with two providers, kill its worker, recover the conversation and identify the stale draft.
- [ ] Independently review the final commit, run official CI on Glenn, integrate and verify the release artifact.

Use original code under Apache-2.0. No source, history, weights or fixtures imported from private projects. GTK and SQLite are distribution dependencies. Native GTK reduces Linux installation dependencies and provides accessible controls. A per-turn subprocess handles provider execution; SQLite owns durable conversation state. External providers receive the prepared briefing. Desktop, graph and journal share no remote database.

## Product boundaries

The host checkout used as a behavioral reference declares its packages UNLICENSED. This repository incorporates no files from it, the enterprise projects, historical chat records, or paid model distributions. Apache-2.0 covers new application code. The separately installed Linux libraries and command-line clients retain their respective licenses. The generic host pre-push guard handles protected branches; the application adds a unit suite, package build and desktop acceptance run.

The runtime is one local inference process per turn. Plaintext SQLite and local copies of imported UTF-8 documents are part of the user's profile. The pilot has no secure deletion, encrypted sync, automatic updates or archival compliance claim. The 90% grounded recall, 30% time saving and week-two retention targets remain proposed. Multilingual evaluations with independent participants, deletion and verified restoration across devices remain future work.

Official CI requires project enrollment on the owner's Glenn infrastructure. The current controller enforces private repository visibility. Public-source admission requires a separately reviewed change to the controller or a decision by its owner. No CI workflow is activated that can select another runner.
