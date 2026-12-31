# Wiki desk

The page of `wiki desk`: projects, deadlines, the list of the day and what the agents are doing. How to use it is in the
[Desk guide](../../docs/references/guides/desk.md).

Plain HTML, CSS and JavaScript, without a build step, a package or a request to
another address. The scripts share one scope and load in this order:

| File | What it holds |
|---|---|
| `index.html` | The empty page |
| `desk.css` | The style, dark and light, for wide, narrow and phone windows |
| `strings.js` | Every text of the interface, in English, Spanish and Portuguese |
| `text.js` | Escaping, links, Markdown, days and hours |
| `figures.js` | Icons, block figures and the ground, drawn by code |
| `projects.js`, `projects.css` | The project catalogue, deadlines, search and answer review |
| `native.js` | The versioned window adapter and startup recovery, served only to the Mac app |
| **live.js**, **live.css** | Service-only status, synchronization, activity reconciliation and interface language |
| `answers.js`, `answers.css` | What changes when the wiki [takes answers](../../docs/references/guides/desk.md#recording-answers), with its texts and styles |
| `replies.js` | Optional review and delivery to the conversation behind an agent request |
| `work.js`, `work.css` | The page of [what the agents are doing](../../docs/references/guides/desk.md#what-the-agents-are-doing), with its texts |
| `delegate.js`, `delegate.css` | The button that [opens a task as a draft](../../docs/references/guides/desk.md#delegate) in the program of the agents, with its texts |
| `desk.js` | The state, the views, the copying and the keyboard |
| `refresh.js`, `refresh.css` | The [Check sources button](../../docs/references/guides/desk.md#the-state-of-the-sources) and the round that it asks for, with its texts. Loaded after `desk.js` |

`index.html` does not name the answer files, the two files of the Work page or the two of the button. The
service adds them, only when `today.answers` or `work.agents` is on, or when a source has `refresh_by`.
`refresh.js` comes after `desk.js` and changes `center`, `card`, `answer`, `answers`, `fresh` and the Sources view itself. The startup sequence installs the optional answer handlers, then `withProjects()`,
then the optional Work handlers. They share the state and controls in `desk.js`. Whoever renames one of them changes these files too.

The service adds the live module only to served pages. The delegate module requires an answer session and an opted-in executor. Neither module is embedded in exports.

It shows one `wiki_today.v1` payload, from `/today.json` or from inside the
exported file. The Work page also shows one `work.v1`, from `/work.json`.

## One request list

Wikis with `work.areas` open on Projects. Without areas a wiki that supplies a
`project_catalog` can open the same view from the day or at `#/projects`. An old
export without a catalogue still opens on the first card. The day supplies the
requests and their links. Work adds conversations, tasks, proposals and changes,
using `project_id` for ownership and the conversation id to drill down. Missing
assignments stay visible. A partial reading carries its warning.

Projects and Deadlines use the same requests. A possible reply is evidence to
check, never a reason for the page to close a request. The person can set it
aside for review on this page and restore it. Recording a list answer takes one tap and
an active session, and can be undone. The same session is required for optional
[direct agent replies](../../docs/references/guides/desk.md#reply-to-a-conversation).
What is written and not sent is a draft of this browser, tied to the question that was read.
A link opens an existing conversation without sending the text.

## Keeping installed Mac windows compatible

The service adds `native.js` before `desk.js` for a `WikiVivaDesk/` user agent. The app
may be older than the page. Keep the two calls to `wikiVivaDesk.update()` at render and
`wikiVivaDesk.update("reading")` on a load error. When the page changes, update the adapter
here, including the click handler for local links. The app never reads the DOM or the
page's internal state.

Contract 1 exposes `window.wikiVivaDesk.version`, `.kit` and `.wake()`. Messages to the
`desk` WebKit handler carry the version, kit, title, `canAnswer`, `badge` and a short
`error` code or null. Link requests carry only the version, kit and address. Keep errors
free of page content. A missing or unknown contract leaves the loaded page in place
without a badge. When the window provides the optional `deskSignIn` reply handler, a page
that needs a new session can call `.signIn()`. The adapter exchanges the one-use code
through the answers module without navigating or submitting an answer. Keep forced read-only
mode distinct from a missing session. The service and window tests are in `tests/test_desk.py` and
`tests/test_desk_mac.py`.

## Rules of the page

- The original read-only day copies a choice. It never says that a copy was recorded as an answer. An item is
  answered or handled only when the wiki has that line. With answers on, it says
  what the service said of each one: saved, in the wiki, refused or not undone. What
  the service did not take stays in sight until the person sends it again or drops it.
- What changes while the person writes has a place of its own, so that the field is
  never painted again under the hands.
- Nothing is shown that is not in the payload: no empty box, no invented number
  and no recommendation that nobody wrote.
- Whatever comes from the wiki is escaped in `text.js`. A link opens only with a
  scheme that every browser knows, and another address is copied. The policy of
  the page refuses any script it does not know.
- A figure is chosen by the words of the item. Without a match it is abstract.
- The day stays under 101 KB plus 42 KB for the project catalogue. The optional
  answer script stays under 21 KB, Work under 71 KB and `refresh.js` under 14 KB.
  The service only adds the optional features used by this wiki.
  Only `refresh.js` also loads while the service is still reading the sources for the first time, and shows nothing without a line.
- The Work page paints again only what changed, because it does it every half a minute in front of
  somebody. Its figures are paused animations that the script moves eight times in a second: left to
  the browser, they would draw the whole page sixty times.
- Without a reading, nothing is called calm, ready or stopped.

## Working on it

The kit has an invented day in `example/`, which the sync does not bring to other
wikis. Edit a file and reload:

```bash
wiki desk --data apps/wiki-desk/example/today.json --work apps/wiki-desk/example/work.json
wiki desk --data apps/wiki-desk/example/today.json --refresh apps/wiki-desk/example/refresh.json
```

`tests/test_desk.py` covers the service, the exported file and the texts. The
browser tests use the standalone Playwright package and run at 1440, 1024 and 390
pixels, and the queue also at 1280 and 1100:

```bash
npm --prefix tests/browser ci
(cd tests/browser && npx playwright install chromium firefox webkit)
npm --prefix tests/browser test
```

The tests of the answers start a real service for each one, with an invented wiki and
its remote in a temporary folder: see `answering.py`, beside them.
