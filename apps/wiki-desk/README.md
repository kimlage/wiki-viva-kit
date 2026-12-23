# Wiki desk

The page of [scripts/wiki_desk.py](../../scripts/wiki_desk.py): the list of the
day, one item at a time. How to use it is in the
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
| `answers.js` | What changes when the wiki [takes answers](../../docs/references/guides/desk.md#recording-answers), with its texts |
| `desk.js` | The state, the views, the copying and the keyboard |

`index.html` does not name `answers.js`: the service adds it, only when
`today.answers` is on. Its one function, `withAnswers()`, takes the place of some
functions of `desk.js` by their names, right before the page starts. Whoever renames
one of them changes both files.

It shows one `wiki_today.v1` payload, from `/today.json` or from inside the
exported file.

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
- Together the files stay under 100 KB, and `answers.js` under 20 KB more.

## Working on it

The kit has an invented day in `example/`, which the sync does not bring to other
wikis. Edit a file and reload:

```bash
python3 scripts/wiki_desk.py --data apps/wiki-desk/example/today.json
```

`tests/test_desk.py` covers the service, the exported file and the texts. The
browser tests use the Playwright of the cockpit and run at 1440, 1024 and 390
pixels, and the queue also at 1280 and 1100:

```bash
cd apps/wiki-cockpit && npx playwright test --config=playwright.desk.config.ts
```

The tests of the answers start a real service for each one, with an invented wiki and
its remote in a temporary folder: see `answering.py`, beside them.
