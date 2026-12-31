import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

// The public example has no session. Mount the optional assets in its response, and exercise the real buttons.
const asset = (name: string) => readFileSync(new URL("../../../apps/wiki-desk/" + name, import.meta.url), "utf8");
const day = JSON.parse(asset("example/today.json")), work = JSON.parse(asset("example/work.json"));
const repo_id = day.repo_id, code = day.items[0].code, page_id = day.work[0].page_id;
const bad = '<img src=x onerror="alert(1)">';
const agent = { project: "clay", project_id: "studio", since: "2026-03-18T08:00:00Z", question: 'Choose "glaze" & clay?', link: "t3code://threads/env/clay" };
const item = { kind: "item", id: code, mark: "one" };
const places = [
  { id: "new:example/studio", kind: "new", name: "Studio app" }, { id: "in:kiln", kind: "conversation", name: "Kiln " + bad }, { id: "new:", kind: "new", name: "" }
];
const told = (page: Page) => page.locator("#dg-told"), card = (page: Page) => page.locator("#p-dialog[open]");

async function desk(page: Page, { language = "en", at = `/#/item/${code}`, session = true, change = (_: any) => {} } = {}) {
  const list = structuredClone(day), feed = structuredClone(work);
  Object.assign(list, { language, areas: [{ id: "arts", name: "Arts" }], project_catalog: [{ id: "studio", name: "Studio", area: "arts" }], needs_you: [agent] });
  Object.assign(list.items[0], { project_id: "studio", mark: "one", history: [] });
  list.work[0].project_id = "studio";
  Object.assign(feed, { projects: [], needs_you: [], delegated: [
    { project_id: "studio", kind: "item", id: code, title: "Kiln " + bad, link: "t3code://threads/env/kiln", at: "2026-03-18T09:00:00-03:00", state: "closed" },
    { project_id: "studio", kind: "action", id: page_id, title: "Shelf", link: "t3code://threads/env/shelf", at: "2026-03-18T09:00:00-03:00", state: "working" },
    { project_id: "studio", kind: "item", id: code, title: "Elsewhere", link: "https://example.org/", at: null, state: "closed" }] });
  change(list);
  const calls: any[] = [], problems: string[] = [], result = { error: "", place: "Studio app" };
  page.on("pageerror", error => problems.push(error.message));
  page.on("dialog", d => { problems.push(d.type()); return d.dismiss(); });
  // The other program is not on this computer: only write down what would have opened it, and that the focus left
  await page.addInitScript(() => {
    const click = HTMLAnchorElement.prototype.click, w = window as any;
    w.opened = []; w.leaves = true;
    HTMLAnchorElement.prototype.click = function () {
      if (!this.href.startsWith("t3code:")) return click.call(this);
      w.opened.push(this.href); if (w.leaves) dispatchEvent(new Event("blur"));
    };
    document.hasFocus = () => true;
  });
  await page.route("**/*", async route => {
    const url = new URL(route.request().url()), js = { contentType: "text/javascript" };
    if (url.hostname !== "127.0.0.1") { problems.push(url.hostname); return route.abort(); }
    if (url.pathname === "/today.json") return route.fulfill({ json: list });
    if (url.pathname === "/work.json") return route.fulfill({ json: { ...feed, needs_you: list.needs_you, repo_id } });
    if (url.pathname === "/answers.json") return route.fulfill({ json: { repo_id, answers: [], session } });
    if (url.pathname === "/delegate") {
      const call = route.request().postDataJSON(); calls.push(call);
      if (result.error) return route.fulfill({ status: 409, json: { error: { code: result.error } } });
      return route.fulfill({ json: call.op === "places" ? { repo_id, places, talks: feed.delegated.filter((d: any) => d.kind === call.ref?.kind && d.id === call.ref?.id) } : { repo_id, url: "t3code://new?prompt=" + encodeURIComponent(call.text), message: "whole message", place: result.place, kind: "new" } });
    }
    for (const name of ["answers.js", "delegate.js", "work.js"]) if (url.pathname === "/" + name) return route.fulfill({ body: asset(name), ...js });
    for (const name of ["answers.css", "delegate.css"]) if (url.pathname === "/" + name) return route.fulfill({ body: asset(name), contentType: "text/css" });
    if (url.pathname === "/") {
      const response = await route.fetch();
      const body = (await response.text()).replace(/<script src="(?:work|answers)\.js" defer><\/script>\s*/g, "").replace('<script src="desk.js"',
        '<link rel="stylesheet" href="answers.css"><link rel="stylesheet" href="delegate.css"><script src="answers.js" defer></script><script src="work.js" defer></script><script src="delegate.js" defer></script><script src="desk.js"');
      return route.fulfill({ response, body });
    }
    return route.continue();
  });
  await page.goto(at);
  return { calls, problems, result, list, opened: () => page.evaluate(() => (window as any).opened as string[]) };
}

test("delegate opens a draft with what was written, and says that nothing started", async ({ page }) => {
  const { calls, problems, opened } = await desk(page);
  await expect(card(page)).toBeVisible();
  await page.locator("#free").fill("And the shelf?");
  await expect(page.locator("#draft-note")).toHaveText("Draft kept in this browser. It is not in the wiki.");
  await card(page).locator(".dg-both .dg").click();
  await expect(told(page)).toContainText("The draft is open in T3, in Studio app. Nothing starts until you send it there.");
  expect(calls).toEqual([{ op: "draft", project_id: "studio", ref: item, to: "", text: "And the shelf?" }]);
  expect(await opened()).toEqual(["t3code://new?prompt=And%20the%20shelf%3F"]);
  await expect(page.locator("#free")).toHaveValue("And the shelf?");
  await told(page).getByRole("button", { name: "Copy the message" }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe("whole message");
  // The line outlives the card
  await page.locator('[data-do="dismiss"]').click();
  await expect(told(page)).toBeVisible();
  await told(page).locator('[data-told="close"]').click();
  await expect(told(page)).toHaveCount(0);
  expect(problems).toEqual([]);
});

test("every task has the button: items, actions, requests of an agent and the project", async ({ page }) => {
  const { calls } = await desk(page, { at: "/#/projects/studio" });
  const map = page.locator("#map"), next = async (at: ReturnType<Page["locator"]>) => {
    const n = calls.length; await at.click(); await expect.poll(() => calls.length).toBe(n + 1);
    await expect(told(page)).toContainText("Nothing starts"); return calls[n];
  };
  expect(await next(map.locator(".p-project .dg"))).toMatchObject({ project_id: "studio", ref: null, to: "", text: "" });
  expect((await next(map.locator(`.dg-row:has([data-do="pItem:${code}"]) .dg`))).ref).toEqual(item);
  const action = map.locator(".dg-row", { hasText: day.work[0].title });
  await expect(action).toContainText("1 conversation");
  expect((await next(action.locator(".dg"))).ref).toEqual({ kind: "action", id: page_id });
  const { project, since, question } = agent;
  expect((await next(map.locator('.dg-row:has([data-do^="pItem:@"]) .dg'))).ref).toEqual({ kind: "agent", id: project, since, question });
});

test("the arrow shows the other places, and the conversations of the task stay listed", async ({ page }) => {
  const { calls, problems } = await desk(page);
  await card(page).locator(".dg-more").click();
  await expect(page.locator(".dg-place")).toHaveText(["New conversation in Studio app", `Continue in “Kiln ${bad}”`, "New conversation without a project"]);
  await expect(page.locator(".dg-place").first()).toBeFocused();
  await page.locator(".dg-place").nth(1).click();
  await expect.poll(() => calls.at(-1)).toEqual({ op: "draft", project_id: "studio", ref: item, to: "in:kiln", text: "" });
  await expect(page.locator(".dg-talks li")).toHaveCount(1);
  await expect(page.locator(".dg-talks li")).toContainText("Closed");
  await expect(page.locator(".dg-talks a")).toHaveAttribute("href", "t3code://threads/env/kiln");
  expect(problems).toEqual([]);
});

test("an agent that asked can have the answer in its own conversation", async ({ page }) => {
  const { calls } = await desk(page, { at: "/#/projects/studio" });
  await page.locator('#map [data-do^="pItem:@"]').first().click();
  await expect(page.locator("#p-text")).toBeVisible();
  await expect(page.getByText("Still to send")).toHaveCount(0);
  await page.locator("#p-text").fill("The blue one");
  await page.getByRole("button", { name: "Reply in T3" }).click();
  await expect.poll(() => calls.at(-1)?.to).toBe("in:clay");
  expect(calls.at(-1)).toMatchObject({ op: "draft", text: "The blue one", ref: { kind: "agent", id: "clay" } });
});

for (const [error, words] of [["changed", "The task changed."], ["secret", "Take out the password"], ["nowhere", "allows none of the projects"], ["strange", "could not be prepared"]] as const)
  test(`a refused draft says why and keeps the text: ${error}`, async ({ page }) => {
    const { result, opened } = await desk(page);
    result.error = error;
    await page.locator("#free").fill("half written");
    await card(page).locator(".dg-both .dg").click();
    await expect(told(page)).toContainText(words);
    await expect(page.locator("#free")).toHaveValue("half written");
    expect(await opened()).toEqual([]);
    const kept = await page.evaluate(id => localStorage.getItem(`wiki-desk:${id}:drafts`), repo_id);
    expect(!!kept?.includes("half written")).toBe(error !== "secret");
  });

test("when the program does not open, the message can still be copied", async ({ page }) => {
  await desk(page);
  await page.evaluate(() => { (window as any).leaves = false; });
  await card(page).locator(".dg-both .dg").click();
  await expect(told(page)).toContainText("If T3 did not open, copy the message and paste it in a conversation.");
  await expect(told(page).getByRole("button", { name: "Copy the message" })).toBeVisible();
});

test("a draft survives closing and reopening, and never answers another question", async ({ page }) => {
  const { list, calls } = await desk(page);
  await page.locator("#free").fill("yes, but later");
  await page.locator('[data-do="dismiss"]').click();
  await page.reload();
  await page.locator(`#map [data-do="pItem:${code}"]`).first().click();
  await expect(page.locator("#free")).toHaveValue("yes, but later");
  Object.assign(list.items[0], { mark: "two", question: "Buy a new kiln?" });
  await page.evaluate("refresh.again()");
  await expect(card(page)).toContainText("The question changed after you read it.");
  await expect(page.locator("#card .answer, #card .free .dg")).toHaveCount(0);
  await expect(page.locator("#free")).toHaveValue("yes, but later");
  await page.locator("#free").press("Control+Enter");
  // Neither the shortcut nor the row of the list takes these words to the new question
  await page.evaluate(ref => document.body.insertAdjacentHTML("beforeend", `<button id="row" data-delegate='${ref}'></button>`), JSON.stringify({ project_id: "studio", ref: { ...item, mark: "two" }, to: "" }));
  await page.evaluate(() => document.querySelector<HTMLElement>("#row")!.click());
  await expect(told(page)).toContainText("The task changed.");
  expect(calls).toEqual([]);
  await page.getByRole("button", { name: "I read it" }).click();
  await expect(page.locator("#free")).toHaveValue("yes, but later");
  await card(page).locator(".dg-both .dg").click();
  await expect.poll(() => calls.at(-1)).toMatchObject({ text: "yes, but later", ref: { mark: "two" } });
});

test("where a password may be asked for, the text never reaches the disk", async ({ page }) => {
  await desk(page, { change: list => { list.items[0].private = true; } });
  await page.locator("#free").fill("something of mine");
  await expect(page.locator("#draft-note")).toHaveText("Draft only in this window. Never write a password here.");
  expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain("something of mine");
});

test("without a session there is no button to delegate", async ({ page }) => {
  await desk(page, { session: false, at: "/#/projects/studio" });
  await expect(page.locator("#map h1")).toBeVisible();
  await expect(page.locator(".dg")).toHaveCount(0);
});

for (const language of ["en", "es", "pt-BR"])
  test(`the two ways are told apart, and nothing is cut: ${language}`, async ({ page }) => {
    await desk(page, { language, at: `/#/item/${day.items[1].code}` });
    const buttons = card(page).locator(".free-acts button:not(.dg-more)");
    await expect(buttons).toHaveText({ en: ["Answer", "Delegate"], es: ["Responder", "Delegar"], "pt-BR": ["Responder", "Delegar"] }[language]!);
    for (const button of await buttons.all()) {
      const size = await button.evaluate(b => [b.scrollWidth <= b.clientWidth + 1, b.getBoundingClientRect().height, parseFloat(getComputedStyle(b).fontSize)]);
      expect(size[0]).toBe(true); expect(size[1]).toBeGreaterThanOrEqual(40); expect(size[2]).toBeGreaterThanOrEqual(13);
    }
    await card(page).locator(".dg-both .dg").click();
    await expect(told(page)).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    const box = (await told(page).boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0); expect(box.x + box.width).toBeLessThanOrEqual(page.viewportSize()!.width + 1);
  });

test("what went to a draft is not a part of the next answer, unless it is written again", async ({ page }) => {
  const posts: any[] = [];
  await desk(page, { at: `/#/item/${day.items[1].code}` });
  await page.route("**/answers", route => { posts.push(route.request().postDataJSON()); return route.abort(); });
  await page.locator("#free").fill("How much would that cost?");
  await page.locator('[data-do="general:later"]').click();
  await expect(card(page)).toContainText("It goes along with the answer: «How much would that cost?»");
  await page.locator('[data-do="close"]').click();
  await card(page).locator(".dg-both .dg").click();
  await expect(told(page)).toContainText("Nothing starts");
  await expect(page.locator("#draft-note")).toHaveText("It went to the draft in T3. It is not in the wiki.");
  await expect(page.locator("#free")).toHaveValue("How much would that cost?");
  await page.locator('[data-do="general:later"]').click();
  await expect(card(page)).not.toContainText("It goes along");
  await page.locator(".days button").first().click();
  await expect.poll(() => posts.length).toBe(1);
  expect(posts[0].text).toBeUndefined();
});

test("a request of an agent says that its text is only in this window, and asks for words before a reply", async ({ page }) => {
  const { calls } = await desk(page, { at: "/#/projects/studio" });
  await page.locator('#map [data-do^="pItem:@"]').first().click();
  await expect(page.locator("#p-note")).toHaveText("Delegate opens a conversation in T3 with all of this, for you to send.");
  await page.getByRole("button", { name: "Reply in T3" }).click();
  await expect(told(page)).toContainText("Write the reply first.");
  await expect(page.locator("#p-text")).toBeFocused();
  expect(calls).toEqual([]);
  await page.locator("#p-text").fill("The blue one");
  await expect(page.locator("#p-note")).toHaveText("Draft only in this window. Never write a password here.");
  // The row of the request takes the same words
  await page.locator('[data-do="dismiss"]').click();
  await page.locator('#map .dg-row:has([data-do^="pItem:@"]) .dg').click();
  await expect.poll(() => calls.at(-1)).toMatchObject({ op: "draft", to: "", text: "The blue one" });
});

test("a request that the agent no longer makes keeps the words and cannot be sent", async ({ page }) => {
  const { list } = await desk(page, { at: "/#/projects/studio" });
  await page.locator('#map [data-do^="pItem:@"]').first().click();
  await page.locator("#p-text").fill("The blue one");
  list.needs_you = [{ ...agent, question: "Which kiln?" }];
  await page.evaluate("syncNow()");
  await expect(card(page)).toContainText("The agent no longer waits for this, or asked something else.");
  await expect(page.locator("#p-text")).toHaveValue("The blue one");
  await expect(card(page).locator(".dg")).toHaveCount(0);
});

test("an action shows its other places and its conversations", async ({ page }) => {
  const { calls } = await desk(page, { at: "/#/projects/studio" });
  const row = page.locator("#map .dg-row", { hasText: day.work[0].title });
  await row.locator(".dg-more").click();
  await expect(row.locator(".dg-place")).toHaveCount(3);
  await expect(row.locator(".dg-talks li")).toContainText("At work");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await row.locator(".dg-place").nth(1).click();
  await expect.poll(() => calls.at(-1)).toMatchObject({ op: "draft", to: "in:kiln", ref: { kind: "action", id: page_id } });
  // Closing the places gives the focus back to the arrow
  await row.locator(".dg-more").click(); await expect(row.locator(".dg-places")).toHaveCount(0);
  await expect(row.locator(".dg-more")).toBeFocused();
});

test("a failed reading leaves the field where it is, and an old draft leaves the disk", async ({ page }) => {
  await page.addInitScript(id => {
    if (!sessionStorage.getItem("once")) localStorage.setItem(`wiki-desk:${id}:drafts`, JSON.stringify({ old: { text: "forgotten", mark: "x", at: Date.now() - 31 * 864e5 } }));
    sessionStorage.setItem("once", "1");
  }, repo_id);
  await desk(page);
  await expect.poll(() => page.evaluate(() => JSON.stringify(localStorage))).not.toContain("forgotten");
  await page.locator("#free").fill("half ");
  await page.route("**/today.json", route => route.abort());
  await page.evaluate("refresh.again()");
  await expect(page.locator("#p-dialog #top .notice")).toBeVisible();
  await expect(page.locator("#free")).toHaveValue("half ");
});

test("another window does not take away what is only in this one", async ({ page }) => {
  await desk(page, { change: list => { list.items[0].private = true; } });
  await page.locator("#free").fill("something of mine");
  await page.evaluate(id => dispatchEvent(new StorageEvent("storage", { key: `wiki-desk:${id}:drafts` })), repo_id);
  await page.locator('[data-do="dismiss"]').click();
  await page.locator(`#map [data-do="pItem:${code}"]`).first().click();
  await expect(page.locator("#free")).toHaveValue("something of mine");
});
