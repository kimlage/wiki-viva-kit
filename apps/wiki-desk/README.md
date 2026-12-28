# Wiki desk

The page of `wiki desk`: the list of the
day, one item at a time, and what the agents are doing. How to use it is in the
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
| `native.js` | The versioned window adapter, served only to the Mac app |
| `answers.js` | What changes when the wiki [takes answers](../../docs/references/guides/desk.md#recording-answers), with its texts |
| `work.js`, `work.css` | The page of [what the agents are doing](../../docs/references/guides/desk.md#what-the-agents-are-doing), with its texts |
| `desk.js` | The state, the views, the copying and the keyboard |
| `refresh.js`, `refresh.css` | The [Update button](../../docs/references/guides/desk.md#the-state-of-the-sources) and the round that it asks for, with its texts. Loaded after `desk.js` |

`index.html` does not name `answers.js`, the two files of the Work page or the two of the button: the
service adds them, only when `today.answers` or `work.agents` is on, or when a source has `refresh_by`.
`refresh.js` comes after `desk.js` and changes `center`, `card`, `answer`, `answers`, `fresh`, `refresh` and the Sources view itself. The one function of each script, `withAnswers()` and
`withWork()`, takes the place of some functions of `desk.js` by their names, right before the page
starts. Whoever renames one of them changes these files too.

It shows one `wiki_today.v1` payload, from `/today.json` or from inside the
exported file. The Work page also shows one `work.v1`, from `/work.json`.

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

- It copies, and never says that a tapped answer was recorded or done. An item is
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
- Together the files stay under 101 KB, with `answers.js` under 21 KB more, the Work page
  under 70 KB more and `refresh.js` under 14 KB more. A wiki that does not use one of them does not load it.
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
browser tests use the Playwright of the cockpit and run at 1440, 1024 and 390
pixels, and the queue also at 1280 and 1100:

```bash
cd apps/wiki-cockpit && npx playwright test --config=playwright.desk.config.ts
```

The tests of the answers start a real service for each one, with an invented wiki and
its remote in a temporary folder: see `answering.py`, beside them.
