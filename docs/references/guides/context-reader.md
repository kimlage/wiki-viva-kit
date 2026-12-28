# Local Git reads

The [repository reader](../../../wiki_core/repository_reader.py) reads regular
UTF-8 Git blobs from one commit, independently of a cockpit snapshot. Use it
for an explicitly scoped local lookup. The caller must already have access.

| Route | Content selection | Authority and limits |
| --- | --- | --- |
| `wiki read` | Required revision, mode and exact allowed paths; section, field or explicit whole document | The local caller supplies scope. The raw reader does not enforce context policy. |
| `wiki repo-read` | Explicit local repository root, configured identity, commit and path | Reads the selected Git revision under the caller's actual permissions; identity and receipt do not grant access. |
| `wiki coordination` with a profile | No task bodies | Constant migration response; profile identity supplies no context authority. |

## Local reads and stable sections

From an authorized checkout:

```sh
wiki read --revision HEAD --mode read \
  --allow-path AGENTS.md --ref AGENTS.md --whole-body
wiki read --revision HEAD --mode catalog \
  --allow-path memories/index.md
```

Repeat `--allow-path` for additional exact paths. A `page_id` is resolved only
inside those allowed paths. Catalog output contains metadata without body
snippets; filtering precedes delivery. Each invocation resolves its revision
to a commit SHA. Worktree edits do not change the selected Git content.

Use `--section criteria` for a heading-bound marker or `--field title` for an
exact frontmatter field. A marker immediately precedes a top-level Markdown
heading, including its subordinate headings and exceptions:

```md
<!-- wiki:section id=criteria version=1 -->
## Criteria
Apply this condition.
### Exception
Retain this qualifier when selecting criteria.
```

The [CommonMark selector](../../../wiki_core/content_sections.py) ignores fake
markers inside code fences, rejects duplicate IDs and reports missing selectors
without returning the whole document. In this phase, markers inside list or
blockquote containers and documents combining selectors with raw HTML wrapper
blocks fail explicitly. Renaming the heading preserves its ID; editing its
selected content changes the digest. Paths cannot traverse outside the repository,
resolve Git symlinks or select excluded credential paths. These path checks do
not turn a raw reader into an operating-system sandbox.
