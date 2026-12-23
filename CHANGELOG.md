# Changelog

## 9.2.4 — release preparation

- Add `wiki_today.py`, a read-only list of what waits for the owner, for the
  question asked almost every day: what do I have for today? It reads the
  active actions and the one-line requests of the pages in `today.lists`, in
  English, Spanish and Portuguese, puts what is due first and never drops a
  line it could not read. `--ref origin/main` reads the approved pages when the
  folder is on another branch, and `--json` prints the `wiki_today.v1` payload.
- Read in the request lists what the owner answered and how an agent handled it, in
  the three languages. An answered item leaves the front and returns on its day,
  `--answers` lists what waits for an agent, `--check` reports an answer that was
  lost or not handled in two days, and `--only-answers A..B` tells whether a range
  has nothing but answers. The desk shows them, and the audit asks for no links in
  the words of the owner. See
  [What was answered](docs/references/guides/today.md#what-was-answered).
- Let the service of the desk put an answer of the owner in the approved branch in
  less than a minute, and take it back, for an owner who decides on the page and
  should not have to paste each answer in a conversation. It is off until
  `today.answers` is on. The answer is kept on the computer first, goes as one line
  in a commit made in a copy that only the service uses, and counts as recorded only
  when the branch is downloaded with it. Only a browser opened with
  `wiki_desk.py --open` may answer. The page says where each answer is, why one did
  not go in, and undoes it with one tap. An ordinary sentence with a code or a
  number in it is taken as an answer; an access secret or a card number is refused.
  When the copy of the service cannot be read or downloaded, the page says that the
  list may be old, and tries that copy again at every reading. With answers off it
  still only copies, and only some of its words changed, such as the ones for the
  search, the links, the time of a copy, the approved changes that are missing and a
  service that stopped. See
  [Recording answers](docs/references/guides/desk.md#recording-answers).
- Let `due_at` of an action carry an hour with its offset in the page contract,
  the cockpit snapshot and the page reader, and add the optional fields
  `snoozed_until`, `waiting_on` and `resolve_ref`.
- Prevent historical body text or editorial status from marking a canonical
  terminal action as needing attention in the operational pass. Canonical
  action status in the JSON report no longer falls back to body text. Preserve body
  signals and next steps for active actions and legacy compatibility.

- Add opt-in `context_discovery.exclude` folder prefixes to keep explicitly
  selected documentary trees from becoming automatic context owners. Default
  discovery is unchanged. Root exclusion, malformed configuration and conflicts
  with explicit context access fail closed; path safety and read denials remain
  enforced. Files retain the nearest remaining context owner.
- Document the existing parent read ceilings and exact bilateral connections:
  a broad child requires broad enough ancestors, and `read: ["."]` alone does
  not authorize foreign document bodies. No permission semantics are widened.
- Read ordinary page headers with the C reader of PyYAML, when it is installed.
  It gives the same values several times sooner, and a header with a rarer
  or broken sign still goes to the Python reader.
- Add `wiki_desk.py` and `apps/wiki-desk`, a local, read-only page for the list
  of the day, for an owner who decides one item at a time and answers in the
  conversation. It reads the files or a Git revision without touching the
  branch, listens on `127.0.0.1` only and can write one HTML file. The page has
  no build step and no library. See the [Desk guide](docs/references/guides/desk.md).

### Upgrading

No configuration migration is required for existing behavior. To exclude a
documentary tree, review its ownership change and add the explicit option to
the approved `wiki.config.yaml`; see the [context reader guide](docs/references/guides/context-reader.md#documentary-trees-and-context-discovery).
Rebuild affected packets against the approved policy and an authorized content
revision. Exclusions do not reauthorize historical evidence.

To use the list of the day, add the `today` section to your `wiki.config.yaml`
and the new action fields to your `wiki.page-types.yaml` and action template,
which the sync does not change; see [Today](docs/references/guides/today.md#adopting-it).
Every wiki that syncs lists `wiki_today.py` and `wiki_desk.py` in its page of
commands, because the audit fails on a command that is not there.

The [release notes](docs/references/releases/wiki-viva-v9.2.4.md) also summarize
the already integrated changes since v9.2.3 and their adoption requirements.
Release preparation follows the existing [release policy](README.md#release-policy):
independent review, normal CI, release notes with an Upgrading section and a
tag. Adoption uses the reviewed B0/C1/C2/C3 flow; this entry does not publish a
release. The candidate version and README identify 9.2.4; use its tag only after
publication.
