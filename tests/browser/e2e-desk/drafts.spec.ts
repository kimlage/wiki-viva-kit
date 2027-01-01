import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

// The words of the person never vanish, never answer another question, and are never left out in silence.
const asset = (n: string) => readFileSync(new URL("../../../apps/wiki-desk/" + n, import.meta.url), "utf8");
const day = JSON.parse(asset("example/today.json")), work = JSON.parse(asset("example/work.json"));
const repo_id = day.repo_id, code = day.items[0].code;
const agent = { project: "clay", project_id: "studio", since: "2026-03-18T08:00:00Z", question: 'Choose "glaze" & clay?', link: "t3code://threads/env/clay" };
const places = [{ id: "new:x/studio", kind: "new", name: "Studio app" }, { id: "in:kiln", kind: "conversation", name: "Kiln" }, { id: "new:", kind: "new", name: "" }];
type W = any;
function world({ language = "en", session = true, change = (_: any) => {} } = {}): W {
  const list = structuredClone(day);
  Object.assign(list, { language, areas: [{ id: "arts", name: "Arts" }], project_catalog: [{ id: "studio", name: "Studio", area: "arts" }], needs_you: [agent] });
  Object.assign(list.items[0], { project_id: "studio", mark: "one", history: [], kind: "question", answers: [{ label: "Yes", effect: "Go" }, { label: "No", effect: "Stop" }] });
  change(list);
  return { list, session, answers: [], posts: [], calls: [], slow: 0, slowAnswer: 0, slowPlaces: 0, refuse: "" };
}
async function mount(page: Page, w: W, at = `/#/item/${code}`) {
  page.on("pageerror", e => { throw e; });
  await page.addInitScript(() => {
    const click = HTMLAnchorElement.prototype.click, x = window as any; x.leaves = true;
    HTMLAnchorElement.prototype.click = function () { if (!this.href.startsWith("t3code:")) return click.call(this); if (x.leaves) dispatchEvent(new Event("blur")); };
    document.hasFocus = () => !x.leaves || true;
  });
  const feed = { ...structuredClone(work), projects: [], delegated: [] };
  const wait = (ms: number) => new Promise(r => setTimeout(r, ms));
  await page.route("**/*", async route => {
    const url = new URL(route.request().url()), p = url.pathname;
    if (p === "/today.json") return route.fulfill({ json: w.list });
    if (p === "/work.json") return route.fulfill({ json: { ...feed, needs_you: w.list.needs_you, repo_id } });
    const status = () => ({ repo_id, answers: w.answers, session: w.session });
    if (p === "/answers.json") return route.fulfill({ json: status() });
    if (p === "/answers") {
      const b = route.request().postDataJSON(); w.posts.push(b); const at = new Date().toISOString();
      if (w.slowAnswer) await wait(w.slowAnswer);
      if (w.refuse) { const c = w.refuse; w.refuse = ""; return route.fulfill({ status: 409, json: { error: { code: c } } }); }
      const i = w.list.items.find((x: any) => x.code === b.code);
      const a = { key: b.key, code: b.code, title: i.title, label: b.label, day: b.day, time: b.time, text: b.text, at: w.list.now, state: "in_wiki", in_wiki_at: w.list.now, undo: true };
      w.answers.push(a); i.history.push({ kind: "answered", at: a.at, label: a.label, day: a.day, time: a.time, text: a.text });
      return route.fulfill({ json: status() });
    }
    if (p === "/answers/undo") {
      const { key } = route.request().postDataJSON(), a = w.answers.find((x: any) => x.key === key);
      w.answers = w.answers.filter((x: any) => x !== a); const i = w.list.items.find((x: any) => x.code === a.code); i.history.pop();
      return route.fulfill({ json: status() });
    }
    if (p === "/delegate") {
      const c = route.request().postDataJSON(); w.calls.push(c);
      await wait(c.op === "places" ? w.slowPlaces : w.slow);
      return route.fulfill({ json: c.op === "places" ? { repo_id, places, talks: [] } : { repo_id, url: "t3code://new?prompt=x", message: "whole " + c.text, place: "Studio app", kind: "new" } });
    }
    for (const n of ["answers.js", "delegate.js", "work.js"]) if (p === "/" + n) return route.fulfill({ body: asset(n), contentType: "text/javascript" });
    for (const n of ["answers.css", "delegate.css"]) if (p === "/" + n) return route.fulfill({ body: asset(n), contentType: "text/css" });
    if (p === "/") {
      const r = await route.fetch();
      const body = (await r.text()).replace(/<script src="(?:work|answers)\.js" defer><\/script>\s*/g, "").replace('<script src="desk.js"', '<link rel="stylesheet" href="answers.css"><link rel="stylesheet" href="delegate.css"><script src="answers.js" defer></script><script src="work.js" defer></script><script src="delegate.js" defer></script><script src="desk.js"');
      return route.fulfill({ response: r, body });
    }
    return route.continue();
  });
  await page.goto(at); await expect(page.locator("#p-dialog[open], #map h1, #card").first()).toBeVisible();
}
const draftOf = (p: Page) => p.evaluate("drafts.all") as Promise<any>;
const note = (p: Page) => p.locator("#draft-note"), free = (p: Page) => p.locator("#free"), done = (p: Page) => p.locator("#done"), told = (p: Page) => p.locator("#dg-told");
const dg = (p: Page) => p.locator("#card .free .dg:not(.dg-place)").first();
const tile = (p: Page) => p.locator('#card [data-do="answer:0"], #card [data-do="general:did"]').first();
const again = (p: Page) => p.evaluate("syncNow()"), undo = async (p: Page) => { await p.locator('#done [data-do^="undo:"]').click(); await expect(done(p)).toHaveCount(0); };

test("what is written while the draft is prepared was not in it, and goes with the answer", async ({ page }) => {
  const w = world(); w.slow = 800; await mount(page, w);
  await free(page).fill("first words"); await dg(page).click();
  await free(page).fill("first words and a second part");
  await expect(told(page)).toContainText("Nothing starts");
  expect(w.calls.at(-1).text).toBe("first words");
  await expect(note(page)).toHaveText("Draft kept in this browser. It is not in the wiki.");
  await tile(page).click(); await expect(done(page)).toBeVisible();
  expect(w.posts[0].text).toBe("first words and a second part");
  await expect(free(page)).toHaveValue("");
});

test("what went to T3 is not a part of the answer, and stays after it and after undo", async ({ page }) => {
  const w = world(); await mount(page, w);
  await free(page).fill("How much is it?"); await dg(page).click(); await expect(note(page)).toHaveText("It went to the draft in T3. It is not in the wiki.");
  await tile(page).click(); await expect(done(page)).toBeVisible();
  expect(w.posts[0].text).toBeUndefined();
  await expect(free(page)).toHaveValue("How much is it?");
  await undo(page); await expect(free(page)).toHaveValue("How much is it?");
  await expect(note(page)).toHaveText("It went to the draft in T3. It is not in the wiki.");
});

test("when T3 does not open, the text is still a draft of this page", async ({ page }) => {
  const w = world(); await mount(page, w); await page.evaluate(() => { (window as any).leaves = false; });
  await free(page).fill("only mine"); await dg(page).click();
  await expect(told(page)).toContainText("If T3 did not open");
  await expect(note(page)).toHaveText("Draft kept in this browser. It is not in the wiki.");
  await tile(page).click(); await expect(done(page)).toBeVisible();
  expect(w.posts[0].text).toBe("only mine");
});

test("what is written while an answer is saved stays", async ({ page }) => {
  const w = world(); w.slowAnswer = 800; await mount(page, w);
  await tile(page).click(); await expect.poll(() => w.posts.length).toBe(1);
  await free(page).fill("words typed in the meantime");
  await expect(done(page)).toBeVisible();
  await expect(free(page)).toHaveValue("words typed in the meantime");
  expect(w.posts[0].text).toBeUndefined();
});

test("undo does not carry the words to a question that changed", async ({ page }) => {
  const w = world(); await mount(page, w);
  await free(page).fill("yes, the small one"); await tile(page).click(); await expect(done(page)).toBeVisible();
  Object.assign(w.list.items[0], { mark: "two", question: "Buy the BIG kiln instead?" }); await again(page);
  await expect(page.locator("#card")).toContainText("The question changed after you read it");
  await undo(page); await again(page);
  await expect(page.locator("#card")).toContainText("The question changed after you read it");
  await expect(free(page)).toHaveValue("yes, the small one"); await expect(tile(page)).toHaveCount(0);
  await page.locator('[data-do="reread"]').click(); await tile(page).click(); await expect.poll(() => w.posts.length).toBe(2);
  expect(w.posts[1]).toMatchObject({ mark: "two", text: "yes, the small one" });
});

test("the places never take the keyboard from who is writing", async ({ page }) => {
  const w = world(); w.slowPlaces = 700; await mount(page, w);
  await page.locator("#card .dg-more").click(); await free(page).click();
  await page.keyboard.type("Please check the price of clay ", { delay: 40 });
  await expect(page.locator(".dg-place")).toHaveCount(3);
  await page.keyboard.type("today");
  await expect(free(page)).toHaveValue("Please check the price of clay today");
  expect(w.calls.map((c: any) => c.op)).toEqual(["places"]);
  // The chosen place closes the list, and opening it again reads it again
  await page.locator(".dg-place").nth(1).click(); await expect(told(page)).toContainText("Nothing starts");
  await expect(page.locator(".dg-places")).toHaveCount(0);
  await page.locator("#card .dg-more").click(); await expect(page.locator(".dg-place")).toHaveCount(3);
});

test("the line with the message stays above a card that opens later", async ({ page }) => {
  const w = world(); await mount(page, w, "/#/projects/studio");
  await page.locator("#map .p-project .dg").first().click(); await expect(told(page)).toContainText("Nothing starts");
  await page.locator(`#map [data-do="pItem:${code}"]`).first().click(); await expect(page.locator("#p-dialog[open]")).toBeVisible();
  await told(page).locator("[data-told=close]").click(); await expect(told(page)).toHaveCount(0);
});

test("without a session an action still has a way to take the text", async ({ page }) => {
  const w = world({ session: false, change: l => { l.items[0].kind = "action"; } }); await mount(page, w);
  await expect(free(page)).toHaveCount(0);
  await expect(page.locator("#p-text")).toBeVisible(); await expect(page.locator('[data-do="copyDraft"]')).toHaveCount(1);
});

for (const hidden of [false, true]) test(`writing in another window keeps the card of an item that left the list${hidden ? ", also a private one" : ""}`, async ({ page, context }) => {
  const w = world({ change: l => { l.items[0].private = hidden; } }); await mount(page, w);
  const b = await context.newPage(); await mount(b, w, `/#/item/${day.items[1].code}`);
  await free(page).fill("long words of mine");
  w.list.items = w.list.items.slice(1); w.list.front = w.list.front.filter((c: string) => c !== code); await again(page);
  await expect(page.locator("#top")).toContainText("no longer on the list");
  await b.locator("#free").fill("x"); await b.locator("#free").fill("xy");
  await expect.poll(async () => (await draftOf(page))[day.items[1].code]?.text).toBe("xy");
  await expect(page.locator("#p-dialog[open]")).toBeVisible(); await expect(free(page)).toHaveValue("long words of mine");
});

for (const areas of [true, false]) test(`a card that is only being read does not become another item when its own leaves the list${areas ? "" : ", in the day view"}`, async ({ page }) => {
  const w = world({ change: l => { if (!areas) { delete l.areas; delete l.project_catalog; } } }); await mount(page, w);
  const title = page.locator("#card-title"), read = await title.innerText();
  w.list.items = w.list.items.slice(1); w.list.front = w.list.front.filter((c: string) => c !== code); await again(page);
  await expect(page.locator("#top")).toContainText("no longer on the list"); await expect(title).toHaveText(read);
  // A tap that was aimed at this question answers no other one
  await page.locator('#card [data-do^="answer:"]').first().click(); await again(page);
  expect(w.posts).toEqual([]); await expect(title).toHaveText(read);
});

test("the next button goes past an item that left the list, and the count leaves it out", async ({ page }) => {
  const w = world(); await mount(page, w, "/#/dates/all"); const shown = () => page.evaluate("S.key");
  const buttons = page.locator('#map [data-do^="pItem:"]:visible'), keys = await buttons.evaluateAll(l => l.map(b => (b as HTMLElement).dataset.do!.slice(6)));
  const of = (n: number, total: number) => expect(page.locator(".p-bar")).toContainText(`${n} of ${total}`);
  await buttons.first().click();
  await of(1, keys.length);
  w.list.items = w.list.items.filter((i: any) => i.code !== keys[1]); await again(page);
  await of(1, keys.length - 1); await page.locator('.p-bar [data-do="step:1"]').click();
  expect(await shown()).toBe(keys[2]); await of(2, keys.length - 1);
  // The one that is open keeps its place when it leaves too, and is left behind by going on
  w.list.items = w.list.items.filter((i: any) => i.code !== keys[2]); await again(page);
  await of(2, keys.length - 1); await page.locator('.p-bar [data-do="step:1"]').click();
  expect(await shown()).toBe(keys[3]); await again(page); await of(2, keys.length - 2);
});

test("a password refused in one window does not take the words of another", async ({ page, context }) => {
  const w = world(); await mount(page, w); const b = await context.newPage(); await mount(b, w);
  w.refuse = "secret"; await free(page).fill("password: hunter2hunter2"); await free(page).press("Control+Enter");
  await expect(page.locator("#why")).toContainText("password");
  expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain("hunter2");
  await b.bringToFront(); await free(b).click(); await b.keyboard.type("words of the second window", { delay: 15 });
  await page.waitForTimeout(300);
  await expect(free(page)).toHaveValue("password: hunter2hunter2");
  expect((await draftOf(b))[code].text).toBe("words of the second window");
  await tile(b).click(); await expect(done(b)).toBeVisible();
  expect(w.posts.at(-1).text).toBe("words of the second window");
});

test("correcting a refused password does not take the words of the other window", async ({ page, context }) => {
  const w = world(); await mount(page, w); const b = await context.newPage(); await mount(b, w);
  w.refuse = "secret"; await free(page).fill("password: hunter2hunter2"); await free(page).press("Control+Enter");
  await expect(page.locator("#why")).toContainText("password");
  await free(b).fill("words of the second window"); const kept = async () => (await page.evaluate("drafts.saved()") as any)[code]?.text;
  await free(page).fill("password: hunter"); await free(page).fill(""); await again(page);
  await expect(free(page)).toHaveValue("");
  await free(page).fill("ok"); await tile(page).click(); await expect(done(page)).toBeVisible();
  expect(w.posts.at(-1).text).toBe("ok");
  await undo(page); await expect(free(page)).toHaveValue("ok");
  await expect(free(b)).toHaveValue("words of the second window"); expect(await kept()).toBe("words of the second window");
});

test("an item that becomes private keeps what is being written, and only in the window", async ({ page, context }) => {
  const w = world(); await mount(page, w); const b = await context.newPage(); await mount(b, w, `/#/item/${day.items[1].code}`);
  await free(page).fill("long words of mine"); await expect.poll(async () => (await draftOf(b))[code]?.text).toBe("long words of mine");
  w.list.items[0].private = true; await again(b);
  await expect.poll(async () => (await draftOf(page))[code]?.here).toBe("hidden");
  await expect(free(page)).toHaveValue("long words of mine"); await expect(note(page)).toContainText("only in this window");
  expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain("long words");
});

test("the window that first sees that an item became private keeps its words too", async ({ page, context }) => {
  const w = world(); await mount(page, w); await free(page).fill("long words of mine");
  w.list.items[0].private = true; await again(page);
  await expect(note(page)).toContainText("only in this window");
  const b = await context.newPage(); await mount(b, w); await free(b).fill("x"); await free(b).fill("");
  await page.waitForTimeout(200); await expect(free(page)).toHaveValue("long words of mine"); await b.close();
  const disk = () => page.evaluate(() => JSON.stringify(localStorage));
  expect(await disk()).not.toContain("long words");
  // Public again: the next letter is kept in the browser, as any other draft
  w.list.items[0].private = false; await again(page); await expect(free(page)).toHaveValue("long words of mine");
  await free(page).fill("long words of mine, and more"); expect(await disk()).toContain("long words of mine, and more");
  await expect(note(page)).toHaveText("Draft kept in this browser. It is not in the wiki.");
});

test("a window that did not read the list again does not write a private text", async ({ page, context }) => {
  const w = world(); await mount(page, w); const b = await context.newPage(); await mount(b, w, `/#/item/${day.items[1].code}`);
  await free(page).fill("first"); w.list.items[0].private = true; await again(b);
  await expect.poll(async () => (await draftOf(page))[code]?.here).toBe("hidden"); await b.close();
  await free(page).fill("first and second"); expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain("second");
});

test("a text that the browser did not keep stays in its window", async ({ page, context }) => {
  const w = world(); await mount(page, w); const b = await context.newPage(); await mount(b, w, `/#/item/${day.items[1].code}`);
  await page.evaluate(() => {
    const set = Storage.prototype.setItem, x = window as any; x.full = true;
    Storage.prototype.setItem = function (k, v) { if (x.full && k.endsWith(":drafts")) throw new DOMException("full", "QuotaExceededError"); return set.call(this, k, v); };
  });
  await free(page).fill("long words of mine"); await expect(note(page)).toContainText("only in this window");
  await free(b).fill("x"); await expect.poll(async () => (await draftOf(page))[day.items[1].code]?.text).toBe("x");
  await expect(free(page)).toHaveValue("long words of mine");
  await page.evaluate(() => { (window as any).full = false; }); await free(page).fill("long words of mine, kept");
  await expect(note(page)).toHaveText("Draft kept in this browser. It is not in the wiki.");
  await expect.poll(async () => (await draftOf(b))[code]?.text).toBe("long words of mine, kept");
});

test("two windows with the cursor in the same field show, record and clear the same text", async ({ page, context }) => {
  const w = world(); await mount(page, w); const b = await context.newPage(); await mount(b, w);
  await free(b).click(); await free(page).click();
  await page.keyboard.type("Ask Ana for the invoice", { delay: 15 });
  await expect(free(b)).toHaveValue("Ask Ana for the invoice");
  await b.bringToFront(); await free(b).press("End"); await b.keyboard.type(" of March", { delay: 15 });
  await expect(free(page)).toHaveValue("Ask Ana for the invoice of March");
  await tile(page).click(); await expect(done(page)).toBeVisible();
  expect(w.posts.at(-1).text).toBe("Ask Ana for the invoice of March");
  await expect(free(b)).toHaveValue(""); expect((await draftOf(b))[code]).toBeUndefined();
});

for (const empty of [true, false]) test(`an open reason shows the words of the other window ${empty ? "from empty" : "over its own"}`, async ({ page, context }) => {
  const w = world(); await mount(page, w); const b = await context.newPage(); await mount(b, w);
  await page.locator('[data-do="general:drop"]').click(); const asked = page.locator("#asked"); await asked.click();
  if (!empty) { await page.keyboard.type("Too late"); await expect(free(b)).toHaveValue("Too late"); }
  await free(b).fill("Ana has the whole story of this invoice");
  await expect(asked).toHaveValue("Ana has the whole story of this invoice");
  await page.bringToFront(); await asked.press("End"); await page.keyboard.type(".");
  await expect(free(b)).toHaveValue("Ana has the whole story of this invoice.");
  await page.locator(".panel form button").click(); await expect(done(page)).toBeVisible();
  expect(w.posts.at(-1).text).toBe("Ana has the whole story of this invoice.");
});

test("an open day is not touched by the words of the other window", async ({ page, context }) => {
  const w = world(); await mount(page, w); const b = await context.newPage(); await mount(b, w);
  await page.locator('[data-do="general:later"]').click(); await page.locator("#asked").fill("2026-04-02");
  await free(b).fill("Ask Ana"); await expect.poll(() => page.evaluate("drafts.text(S.key)")).toBe("Ask Ana");
  await expect(page.locator("#asked")).toHaveValue("2026-04-02");
  await page.evaluate("DO.close()"); await expect(free(page)).toHaveValue("Ask Ana");
});

for (const [from, to, label, asks] of [["en", "pt", "Leave until", "agentes"], ["pt", "en", "Deixar para", "agents"]]) test(`an item left until a day asks nothing of the agents in another language: ${from} to ${to}`, async ({ page }) => {
  const w = world({ language: from }); await mount(page, w);
  await page.locator('[data-do="general:later"]').click(); await page.locator(".days button").first().click();
  await expect(done(page)).toContainText(`${label} `);
  await page.locator("#desk-language").evaluate((el, to) => { (el as HTMLSelectElement).value = to; el.dispatchEvent(new Event("change", { bubbles: true })); }, to);
  await expect(page.locator("html")).toHaveAttribute("lang", new RegExp(`^${to}`));
  await expect(done(page)).toContainText(`${label} `); await expect(done(page)).not.toContainText(asks);
});

for (const key of ["Control+Enter", "Meta+Enter"]) test(`${key} records the words of an open question, as the ones of the free field`, async ({ page }) => {
  const w = world({ change: l => { l.items[0].answers.push({ label: "Another one", asks: "text" }); } }); await mount(page, w);
  const asked = page.locator("#asked");
  // An answer that asks for words does not go without them, and Enter alone only makes a line
  await page.locator('[data-do="answer:2"]').click(); await asked.press(key);
  await asked.fill("The small one"); await asked.press("Enter"); await asked.press("Backspace"); await again(page);
  expect(w.posts).toEqual([]);
  await asked.press(key); await expect(done(page)).toBeVisible();
  expect(w.posts[0]).toMatchObject({ label: "Another one", text: "The small one" });
  await undo(page); await free(page).fill("");
  // A reason may be left out
  await page.locator('[data-do="general:drop"]').click(); await asked.press(key); await expect(done(page)).toBeVisible();
  expect(w.posts.length).toBe(2); expect(w.posts[1]).toMatchObject({ label: "No longer needed" });
});

test("confirming an old answer does not delete the new words", async ({ page }) => {
  const w = world(); await mount(page, w); w.refuse = "changed"; Object.assign(w.list.items[0], { mark: "two", question: "Other question?" });
  await free(page).fill("old words"); await free(page).press("Control+Enter");
  await expect(page.locator("#news")).toContainText("Confirm the answer");
  await page.locator('[data-do="reread"]').click(); await free(page).fill("new words");
  await page.locator('[data-do^="confirm:"]').click(); await expect(done(page)).toBeVisible();
  expect(w.posts.at(-1).text).toBe("old words"); await expect(free(page)).toHaveValue("new words");
});

test("undo gives back the words of the answer together with what was delegated", async ({ page }) => {
  const w = world(); await mount(page, w);
  await free(page).fill("answer words"); await tile(page).click(); await expect(done(page)).toBeVisible();
  await free(page).fill("delegated question"); await dg(page).click(); await expect(told(page)).toContainText("Nothing starts");
  await undo(page); await expect(free(page)).toHaveValue("answer words\ndelegated question");
});

test("words for a question that the agent changed are shown, and go only after they are read", async ({ page }) => {
  const w = world(); await mount(page, w, "/#/projects/studio");
  await page.locator('#map [data-do^="pItem:@"]').first().click(); await page.locator("#p-text").fill("The blue one");
  await page.locator('[data-do="dismiss"]').click();
  w.list.needs_you = [{ ...agent, question: "Which glaze for the big pot?" }]; await again(page);
  await page.locator('#map .dg-row:has([data-do^="pItem:@"]) .dg').first().click();
  await expect(told(page)).toContainText("The task changed."); expect(w.calls).toEqual([]);
  await expect(page.locator(".p-agent")).toContainText("«The blue one»"); await expect(page.locator("#p-text")).toHaveValue("");
  await page.locator('[data-do="pOld"]').click(); await expect(page.locator("#p-text")).toHaveValue("The blue one");
  await page.locator(".p-agent .dg:not(.dg-more)").last().click();
  await expect.poll(() => w.calls.length).toBe(1);
  expect(w.calls[0]).toMatchObject({ ref: { question: "Which glaze for the big pot?" }, text: "The blue one" });
});

test("words that already went to the agent do not come back at its next question", async ({ page }) => {
  const w = world(); await mount(page, w, "/#/projects/studio");
  await page.locator('#map [data-do^="pItem:@"]').first().click(); await page.locator("#p-text").fill("The blue one");
  await page.getByRole("button", { name: "Reply in T3" }).click(); await expect(told(page)).toContainText("Nothing starts");
  await page.locator('[data-do="dismiss"]').click();
  w.list.needs_you = [{ ...agent, question: "Which size for the pot?" }]; await again(page);
  await page.locator('#map [data-do^="pItem:@"]').first().click();
  await expect(page.locator(".p-agent")).toContainText("Which size"); await expect(page.locator(".p-agent")).not.toContainText("The blue one");
  await page.locator(".p-agent .dg:not(.dg-more)").last().click();
  await expect.poll(() => w.calls.length).toBe(2); expect(w.calls[1]).toMatchObject({ ref: { question: "Which size for the pot?" }, text: "" });
});
