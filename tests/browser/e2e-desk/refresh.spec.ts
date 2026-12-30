import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test as base, type Page, type Route } from "@playwright/test";

// The button that asks for a reading of the sources, with the invented round of the kit or a changed copy of it.
const EXAMPLES = fileURLToPath(new URL("../../../apps/wiki-desk/example/", import.meta.url));
const read = (name: string) => JSON.parse(readFileSync(EXAMPLES + name, "utf8"));
const DAY = read("today.json"), ROUND = read("refresh.json");
const NOW = "2026-03-18T07:20:30-03:00";
const ROUND_OPEN = "Reading since 07:12: 3 of 6. Clinic portal waits for your login in the conversation.";

type Round = typeof ROUND;
type Change = (round: Round) => void;
type Service = {
  open: (change?: Change, address?: string, day?: (day: typeof DAY) => void) => Promise<Page>;
  now: (change: Change | ((route: Route) => Promise<void>), raw?: boolean) => void;
  reads: () => number;
};

const change = (how: Change) => { const round = structuredClone(ROUND); how(round); return round; };
const quiet: Change = (round) => { round.round = null; round.proposal = null; };
const silent: Change = (round) => Object.assign(round.round, { state: "silent", label: "No sign since 07:15. It began at 07:12 and got to 3 of 6." });
const finished = (label: string, proposal = true): Change => (round) => {
  Object.assign(round.round, { state: "finished", finished_at: "2026-03-18T07:40:00-03:00", label });
  if (!proposal) Object.assign(round, { proposal: null, commit: "5e6f7a8" }); // it is in the wiki
};
const opened = (page: Page) => page.evaluate(() => (window as unknown as { opened: string[] }).opened);
const copied = (page: Page) => page.evaluate(() => navigator.clipboard.readText());
const isPhone = (page: Page) => page.viewportSize()!.width <= 640;
const shade = (page: Page, name: string) => page.evaluate((key) => {
  const probe = document.body.appendChild(document.createElement("i"));
  probe.style.color = `var(${key})`;
  const color = getComputedStyle(probe).color;
  probe.remove();
  return color;
}, name);
const hide = (page: Page, hidden: boolean) => page.evaluate((value) => {
  Object.defineProperty(document, "hidden", { configurable: true, get: () => value });
  document.dispatchEvent(new Event("visibilitychange"));
}, hidden);
// The hours, on the clock of the page, at which it asked for the round. Its clock is invented, and the network is not:
// it goes on in small steps, so that a reading arrives before the next one is due.
const askedAt = (page: Page) => page.evaluate(() => (window as unknown as { asked: number[] }).asked);
const until = async (page: Page, done: () => Promise<boolean>) => {
  for (let step = 0; step < 60 && !await done(); step++) await page.clock.runFor(1_000);
};
const strip = (page: Page) => page.locator("#rf");
const button = (page: Page) => page.locator('#rf [data-do="rfall"]');

const test = base.extend<{ service: Service }>({
  service: async ({ page, baseURL }, use) => {
    const url = baseURL!.replace(/:(\d+)/, (_, port) => `:${Number(port) + 2}`), problems: string[] = [];
    let answer: Round | ((route: Route) => Promise<void>) = ROUND, reads = 0, clock = false;
    page.on("pageerror", (error) => problems.push(error.message));
    page.on("console", (message) => message.type() === "error" && !message.text().startsWith("Failed to load resource") && problems.push(message.text()));
    page.on("request", (request) => request.url().startsWith(url) || request.url().startsWith("data:") || problems.push(request.url()));
    page.on("dialog", (dialog) => { problems.push(`dialog: ${dialog.message()}`); return dialog.dismiss(); });
    // The page never opens T3 Code here: the link is kept, and the window loses its focus when the test says so.
    await page.addInitScript(() => {
      const kept = (window as unknown as { opened: string[]; asked: number[]; leaves: boolean }), ask = window.fetch;
      Object.assign(kept, { opened: [], asked: [] });
      window.fetch = (...words) => { if (String(words[0]).endsWith("refresh.json")) kept.asked.push(Date.now()); return ask(...words); };
      HTMLAnchorElement.prototype.click = function (this: HTMLAnchorElement) {
        kept.opened.push(this.href);
        if (kept.leaves) window.dispatchEvent(new Event("blur"));
      };
    });
    await page.route("**/refresh.json", (route) => { reads++; return typeof answer === "function" ? answer(route) : route.fulfill({ json: answer }); });
    await use({
      open: async (how = () => {}, address = "", day) => {
        answer = change(how);
        if (day) { const list = structuredClone(DAY); day(list); await page.route("**/today.json", (route) => route.fulfill({ json: list })); }
        if (!clock) await page.clock.install({ time: new Date(NOW) });
        clock = true;
        await page.goto(url + address);
        await expect(page.locator(address === "#/projects" ? "#map h1" : "#card, #receipt, #view").first()).toBeVisible();
        return page;
      },
      now: (how, raw = false) => { answer = raw ? how as (route: Route) => Promise<void> : change(how as Change); },
      reads: () => reads
    });
    expect(problems).toEqual([]);
  }
});

test("a wiki without a source that says who reads it has no button, and its page is the same", async ({ page }) => {
  const asked: string[] = [];
  page.on("request", (request) => asked.push(new URL(request.url()).pathname));
  await page.goto("/");
  await expect(page.locator("#card-title")).toBeVisible();
  await expect(page.locator("#rf")).toHaveCount(0);
  expect(asked.filter((path) => /refresh/.test(path))).toEqual([]);
  await page.goto("/#/sources");
  await expect(page.locator("#view h1")).toHaveText("Sources");
  await expect(page.locator(".rf-line")).toHaveCount(0);
});

test("before the first round there is only the button, on the day and on the sources", async ({ service }) => {
  const page = await service.open(quiet);
  await expect(button(page)).toHaveText(isPhone(page) ? "Copy the request" : "Check sources");
  await expect(page.locator("#rf .rf-prop")).toHaveCount(0);
  await page.locator('#nav [data-do="view:sources"]').click();
  await expect(button(page)).toBeVisible();
});

test("the button opens T3 Code with the request written, and sends nothing", async ({ service }) => {
  const page = await service.open(quiet);
  test.skip(isPhone(page), "a phone copies the request");
  await page.evaluate(() => { (window as unknown as { leaves: boolean }).leaves = true; });
  await button(page).click();
  await page.clock.runFor(2_000);
  expect(await opened(page)).toEqual([ROUND.request.all.link]);
  await expect(strip(page).locator("p")).toHaveText("Send the request in T3 Code.");
});

test("a round that answers at once is not hidden by what to do with the request", async ({ service }) => {
  const page = await service.open(quiet);
  test.skip(isPhone(page), "a phone copies the request");
  await page.evaluate(() => { (window as unknown as { leaves: boolean }).leaves = true; });
  await page.clock.runFor(3_000);
  await button(page).click();
  const told = "Checked 6 of 6 at 07:21. Nothing changed in your list.";
  service.now(finished(told, false));
  await page.evaluate(() => { window.dispatchEvent(new Event("focus")); });
  await page.clock.runFor(500);
  await expect(strip(page).locator("p[role=status]")).toHaveText(told);
  await page.clock.runFor(2_000);
  await expect(strip(page).locator("p[role=status]")).toHaveText(told);
});

test("a slow clipboard cannot cover the result of a faster round", async ({ service }) => {
  const page = await service.open(quiet);
  await page.evaluate(() => {
    navigator.clipboard.writeText = () => new Promise<void>((resolve) => Object.assign(window, { finishCopy: resolve }));
  });
  await button(page).click();
  await page.clock.runFor(2_000);
  await expect.poll(() => page.evaluate(() => "finishCopy" in window)).toBe(true);
  const told = "Checked 6 of 6 at 07:21. Nothing changed in your list.";
  service.now(finished(told, false));
  await page.clock.runFor(10_000);
  await expect(strip(page).locator("p[role=status]")).toHaveText(told);
  await page.evaluate("window.finishCopy()");
  await expect(strip(page).locator("p[role=status]")).toHaveText(told);
});

test("where the link does not open, the request is copied and the page says so", async ({ service }) => {
  const page = await service.open(quiet);
  await button(page).click();
  await page.clock.runFor(2_000);
  expect(await copied(page)).toBe(ROUND.request.all.text);
  await expect(strip(page).locator("p")).toHaveText(isPhone(page)
    ? "The request is copied: paste it in a new conversation of T3 Code."
    : "If T3 Code did not open, the request is copied: paste it in a new conversation.");
});

test("a link of another kind is never opened", async ({ service }) => {
  const page = await service.open((round) => { quiet(round); round.request.all.link = "javascript:alert(1)"; });
  await expect(button(page)).toHaveText("Copy the request");
  await button(page).click();
  expect(await opened(page)).toEqual([]);
  expect(await copied(page)).toBe(ROUND.request.all.text);
});

test("an open round says how far it got, in its own words, and asks again every 10 seconds", async ({ service }) => {
  const page = await service.open();
  await expect(strip(page).locator("p[role=status]")).toHaveText(ROUND_OPEN);
  await expect(button(page)).toHaveCount(0);
  service.now((round) => Object.assign(round.round, { done: 4, label: "Reading since 07:12: 4 of 6. Clinic portal waits for your login in the conversation." }));
  await page.clock.runFor(10_500);
  await expect(strip(page).locator("p[role=status]")).toContainText("4 of 6");
  await until(page, async () => (await askedAt(page)).length > 3);
  const hours = await askedAt(page);
  expect(hours.length).toBeGreaterThan(3);
  for (const [n, at] of hours.slice(1).entries()) expect(at - hours[n]).toBeGreaterThanOrEqual(10_000);
  // Once it ends, status checks continue for independently started rounds
  service.now(finished("Checked 6 of 6 at 07:40. Nothing changed in your list.", false));
  await until(page, async () => (await strip(page).locator("p[role=status]").textContent())!.startsWith("Checked"));
  await expect(strip(page).locator("p[role=status]")).toHaveText("Checked 6 of 6 at 07:40. Nothing changed in your list.");
  const ended = service.reads();
  await page.clock.runFor(120_000);
  expect(service.reads()).toBeGreaterThan(ended);
});

test("when the round ends the list is read again, and until it comes a changed item takes no answer", async ({ service }) => {
  const page = await service.open(undefined, "#/item/glaze-delivery"), asked: string[] = [];
  page.on("request", (request) => new URL(request.url()).pathname === "/today.json" && asked.push(request.url()));
  await expect(page.locator("#card .rf-later")).toBeVisible();
  // It ended, and the service did not download the wiki yet: it is the same commit, without a proposal
  const told = "Checked 5 of 6 at 07:40. 1 closed, 1 changed and 1 is new. Not read: Clinic portal, without your login.";
  service.now((round) => { finished(told)(round); round.proposal = null; });
  await page.clock.runFor(10_500);
  await expect(strip(page).locator("p[role=status]")).toHaveText(told);
  await expect(page.locator("#rf .rf-prop")).toHaveCount(0);
  await expect(page.locator("#card .rf-later")).toBeVisible();
  await expect.poll(() => asked.length).toBeGreaterThan(0);
  // The new list comes with another commit
  const day = structuredClone(DAY);
  day.items.find((item: { code: string }) => item.code === "glaze-delivery").question = "Did the glaze arrive on Friday?";
  await page.route("**/today.json", (route) => route.fulfill({ json: day }));
  service.now(finished(told, false));
  await page.clock.runFor(10_500);
  await expect(page.locator("#card")).toContainText("Did the glaze arrive on Friday?");
  await expect(page.locator("#card .rf-later")).toHaveCount(0);
  await expect(page.locator("#card .answers")).toBeVisible();
  const ended = service.reads();
  await page.clock.runFor(120_000);
  expect(service.reads()).toBeGreaterThan(ended);
});

test("a proposal that was discarded at the end of a round is forgotten soon", async ({ service }) => {
  const page = await service.open(undefined, "#/item/glaze-delivery");
  await expect(page.locator("#card .rf-later")).toBeVisible();
  service.now((round) => { finished("Checked 6 of 6 at 07:40. Nothing changed in your list.")(round); round.proposal = null; });
  await page.clock.runFor(10_500);
  await expect(strip(page).locator("p[role=status]")).toHaveText("Checked 6 of 6 at 07:40. Nothing changed in your list.");
  await expect(page.locator("#card .rf-later")).toBeVisible();
  await page.clock.fastForward(100_500);
  await expect(page.locator("#card .rf-later")).toHaveCount(0);
  const ended = service.reads();
  await page.clock.runFor(120_000);
  expect(service.reads()).toBeGreaterThan(ended);
});

test("a round that began and ended behind another window brings the new list too", async ({ service }) => {
  const page = await service.open(quiet, "#/item/glaze-delivery");
  await hide(page, true);
  await page.clock.runFor(600_000);
  // The service has the end of the round, and did not download the wiki yet
  const told = "Checked 5 of 6 at 07:28. 1 changed. Not read: Clinic portal, without your login.";
  service.now((round) => { finished(told)(round); round.proposal = null; round.round.counts = { new: 0, changed: 1, closed: 0 }; });
  await hide(page, false);
  await expect(strip(page).locator("p[role=status]")).toHaveText(told);
  const day = structuredClone(DAY);
  day.items.find((item: { code: string }) => item.code === "glaze-delivery").question = "Did the glaze arrive on Friday?";
  await page.route("**/today.json", (route) => route.fulfill({ json: day }));
  await until(page, async () => (await page.locator("#card").textContent())!.includes("on Friday?"));
  await expect(page.locator("#card")).toContainText("Did the glaze arrive on Friday?");
});

test("what somebody was writing stays when a round changes or closes the item", async ({ service }) => {
  const page = await service.open(quiet, "#/item/glaze-delivery");
  // An open question stays with its text, and once it closes the changed item takes no other
  await page.locator('#card [data-do="general:drop"]').click();
  await page.locator("textarea#asked").fill("I bought it ");
  service.now(() => {});
  await page.clock.runFor(3_000);
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await expect(page.locator("#card .say").first()).toContainText("This changed in the proposal");
  await page.keyboard.type("in another shop");
  await expect(page.locator("#card .rf-later")).toHaveText("You can answer it once it is in the wiki.");
  await page.locator("#card form[data-form=text] button").click();
  await expect(page.locator("#notice")).toHaveCount(0);
  await expect(page.locator("textarea#asked")).toHaveValue("I bought it in another shop");
  await page.locator('#card [data-do="close"]').click();
  await expect(page.locator("#card .rf-later")).toBeVisible();
  await expect(page.locator("#asked, #card .answers")).toHaveCount(0);
  service.now(finished("Checked 6 of 6 at 07:40. 1 changed.", false));
  await until(page, async () => await page.locator("#card .rf-later").count() === 0);
  await expect(page.locator("#card .answers")).toBeVisible();
  // The item leaves the list in the middle of a sentence: the card waits, and what comes after it is not for another item
  await page.locator("#free").fill("I already ");
  const day = structuredClone(DAY);
  day.items = day.items.filter((item: { code: string }) => item.code !== "glaze-delivery");
  await page.route("**/today.json", (route) => route.fulfill({ json: day }));
  service.now((round) => { finished("Checked 6 of 6 at 07:50. 1 closed.", false)(round); round.commit = "9c8d7e6"; round.round.finished_at = "2026-03-18T07:50:00-03:00"; });
  await page.clock.runFor(3_000);
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await expect(strip(page).locator("p[role=status]")).toHaveText("Checked 6 of 6 at 07:50. 1 closed.");
  await page.keyboard.type("paid it");
  await expect(page.locator("#free")).toHaveValue("I already paid it");
  await expect(page).toHaveURL(/#\/item\/glaze-delivery$/);
});

test("a proposal that waits after its round ended has the list read again, also when another reading was on its way", async ({ service }) => {
  const page = await service.open(finished("Checked 6 of 6 at 07:40. 1 changed."), "#/item/glaze-delivery");
  await expect(page.locator("#card .rf-later")).toBeVisible();
  let reads = 0, free = () => {};
  const day = structuredClone(DAY), item = day.items.find((each: { code: string }) => each.code === "glaze-delivery");
  await page.route("**/today.json", async (route) => {
    const list = JSON.stringify(day);
    if (++reads === 1) return route.fulfill({ status: 503 });
    if (reads === 2) await new Promise<void>((done) => { free = done; });
    await route.fulfill({ body: list, contentType: "application/json" });
  });
  // To read the list is what asks the service for the download
  await page.clock.runFor(33_000);
  // The retry appears only after the failed reading has finished.
  const retry = page.locator('[data-do="refresh"]');
  await expect(retry).toBeVisible();
  expect(reads).toBe(1);
  // It comes in while a reading of before is on its way: that one brings the old list, and another one the new
  await retry.click();
  await expect.poll(() => reads).toBe(2);
  item.question = "Did the glaze arrive on Friday?";
  const before = service.reads();
  service.now(finished("Checked 6 of 6 at 07:40. 1 changed.", false));
  await page.clock.runFor(3_000);
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await expect.poll(() => service.reads()).toBeGreaterThan(before);
  free();
  await until(page, async () => (await page.locator("#card").textContent())!.includes("on Friday?"));
  await expect(page.locator("#card")).toContainText("Did the glaze arrive on Friday?");
  await expect(page.locator("#card .rf-later")).toHaveCount(0);
});

test("a retry during a plain list reading runs once after it", async ({ page }) => {
  await page.clock.install({ time: new Date(NOW) });
  await page.goto("/");
  await expect(page.locator("#card-title")).toBeVisible();
  await retryDuringRead(page, false);
});

test("a retry during a stalled list reading runs once after timeout", async ({ service }) => {
  const page = await service.open(quiet);
  await expect(button(page)).toBeVisible();
  // Native AbortSignal timers do not follow the page's fake clock.
  await page.evaluate(() => {
    AbortSignal.timeout = ms => {
      const controller = new AbortController();
      setTimeout(() => controller.abort(), ms);
      return controller.signal;
    };
  });
  await retryDuringRead(page, true);
});

async function retryDuringRead(page: Page, stalled: boolean) {
  let reads = 0, release = () => {};
  await page.route("**/today.json", async (route) => {
    const n = ++reads;
    if (n === 2 && stalled) return; // never replied to
    if (n === 2) await new Promise<void>((done) => { release = done; });
    return n <= 2 ? route.fulfill({ status: 503 }) : route.fulfill({ json: DAY });
  });
  const retry = page.locator('[data-do="refresh"]');
  const comeBack = async () => { await hide(page, true); await page.clock.runFor(61_000); await hide(page, false); };
  await comeBack();
  await expect(retry).toBeVisible();
  await comeBack();
  await expect.poll(() => reads).toBe(2);
  for (let n = 0; n < 4; n++) await retry.click();
  expect(reads).toBe(2);
  if (!stalled) release();
  else {
    const failed: string[] = [];
    page.on("requestfailed", request => failed.push(new URL(request.url()).pathname));
    await page.clock.runFor(30_000);
    await expect.poll(() => failed).toContain("/today.json");
  }
  await expect(retry).toHaveCount(0);
  expect(reads).toBe(3);
}

test("a source that was read today counts as read, also when it has nothing new", async ({ service }) => {
  const old = (day: typeof DAY) => day.sources.forEach((source: { last_read: string }) => { source.last_read = "2026-03-10"; });
  const page = await service.open(undefined, "", old);
  const count = page.locator('#side [data-do="view:sources"]');
  // The mail with two that are read with it, and the calendar. The page of the clinic waits for a login
  await expect(count).toHaveText("4 of 11 sources read today");
});

test("a quick look away does not stop an open round", async ({ service }) => {
  const page = await service.open();
  await expect(strip(page).locator("p").first()).toHaveText(ROUND_OPEN);
  await hide(page, true);
  await page.clock.runFor(500);
  await hide(page, false);
  const before = service.reads();
  await page.clock.runFor(10_500);
  await expect.poll(service.reads).toBeGreaterThan(before);
});

test("without a round the clock checks for external starts and resumes on return", async ({ service }) => {
  const page = await service.open(quiet);
  await expect(button(page)).toBeVisible();
  const before = service.reads();
  await page.clock.runFor(120_000);
  expect(service.reads()).toBeGreaterThan(before);
  await hide(page, true);
  await page.clock.runFor(3_000);
  const after = service.reads();
  await hide(page, false);
  await expect.poll(() => service.reads()).toBe(after + 1);
});

test("a round without a sign offers to continue", async ({ service }) => {
  const page = await service.open(silent);
  await expect(strip(page).locator("p[role=status]")).toHaveText("No sign since 07:15. It began at 07:12 and got to 3 of 6.");
  await expect(button(page)).toHaveText("Continue");
});

test("a round that read all the time behind another window shows its end, and not the request", async ({ service }) => {
  const page = await service.open(finished("Checked 6 of 6 yesterday at 07:40. Nothing changed in your list.", false));
  await page.evaluate(() => { (window as unknown as { leaves: boolean }).leaves = true; });
  await button(page).click();
  await page.clock.runFor(2_000);
  await expect(strip(page).locator("p[role=status]")).toHaveText(isPhone(page)
    ? "The request is copied: paste it in a new conversation of T3 Code." : "Send the request in T3 Code.");
  // Before it is sent, the old end is no sign that it went well
  await expect(page.locator("#rf .rf-head > .i")).toHaveCSS("color", await shade(page, "--t2"));
  await hide(page, true);
  await page.clock.runFor(600_000);
  const told = "Checked 5 of 6 at 07:55. 1 closed. Not read: Clinic portal, without your login.";
  service.now((round) => { finished(told, false)(round); round.round.started_at = "2026-03-18T07:21:00-03:00"; round.round.finished_at = "2026-03-18T07:55:00-03:00"; });
  await hide(page, false);
  await expect(strip(page).locator("p[role=status]")).toHaveText(told);
  await expect(page.locator("#rf .rf-head > .i")).toHaveCSS("color", await shade(page, "--ok"));
});

test("a request that was never sent is forgotten after half an hour", async ({ service }) => {
  const page = await service.open(quiet);
  await button(page).click();
  await page.clock.runFor(2_000);
  await expect(strip(page).locator("p[role=status]")).toContainText("copied");
  await page.clock.fastForward(1_815_000);
  await expect(strip(page).locator("p[role=status]")).toHaveText("The button reads 8 of 11 sources, in 6 readings.");
});

test("a silent round and a waiting proposal are watched until the change arrives", async ({ service }) => {
  const page = await service.open(silent);
  await expect(button(page)).toHaveText("Continue");
  service.now(finished("Checked 6 of 6 at 07:40. 1 closed."));
  await page.clock.runFor(121_000);
  await expect(strip(page).locator("p[role=status]")).toHaveText("Checked 6 of 6 at 07:40. 1 closed.");
  await expect(page.locator("#rf .rf-prop")).toBeVisible();
  service.now(finished("Checked 6 of 6 at 07:40. 1 closed.", false));
  await page.clock.runFor(121_000);
  await expect(page.locator("#rf .rf-prop")).toHaveCount(0);
  const ended = service.reads();
  await page.clock.runFor(300_000);
  expect(service.reads()).toBeGreaterThan(ended);
});

test("one source tells beside it what to do, and has no button while a round reads", async ({ service }) => {
  const page = await service.open(quiet, "#/sources");
  const line = page.locator(".rf-line").nth(5);
  await line.locator('[data-do^="rfone:"]').click();
  await page.clock.runFor(2_000);
  await expect(line).toContainText("the request is copied", { ignoreCase: true });
  await expect(strip(page).locator("p[role=status]")).toHaveText("The button reads 8 of 11 sources, in 6 readings.");
  await expect(page.locator("#count")).toHaveText("");
  service.now(() => {});
  await page.clock.runFor(10_500);
  await expect(strip(page).locator("p[role=status]")).toHaveText(ROUND_OPEN);
  await expect(page.locator('.rf-line [data-do^="rfone:"]')).toHaveCount(0);
});

test("the end of a round with news, and without", async ({ service }) => {
  const told = "Checked 5 of 6 at 07:40. 1 closed, 1 changed and 1 is new. Not read: Clinic portal, without your login.";
  let page = await service.open(finished(told));
  await expect(strip(page).locator("p[role=status]")).toHaveText(told);
  await expect(button(page)).toBeVisible();
  page = await service.open(finished("Checked 6 of 6 at 07:40. Nothing changed in your list.", false));
  await expect(strip(page).locator("p[role=status]")).toHaveText("Checked 6 of 6 at 07:40. Nothing changed in your list.");
  await expect(page.locator("#rf .rf-prop")).toHaveCount(0);
});

test("what is new, changed and closed waits for the wiki, and a changed item takes no answer", async ({ service }) => {
  const page = await service.open();
  const rows = page.locator("#rf .rf-prop li");
  await expect(page.locator("#rf .rf-prop > p")).toHaveText(ROUND.proposal.label);
  await expect(rows).toHaveText([
    /^New\s*Fix the garden bench before the open day\s*Fix the bench yourself, or ask the carpenter\?$/,
    /^Changed\s*Chase the glaze delivery\s*The supplier wrote that the glaze leaves on Friday, not today\.$/,
    /^Closed\s*Take the winter coats to the cleaner\s*The cleaner sent the receipt at 07:05\.$/
  ]);
  await expect(rows.nth(0).locator("button")).toHaveCount(0);
  await rows.nth(1).locator("button").click();
  await expect(page.locator("#card .say").first()).toHaveText("This changed in the proposal, and it is not in the wiki yet. The supplier wrote that the glaze leaves on Friday, not today.");
  await expect(page.locator("#card .rf-later")).toHaveText("You can answer it once it is in the wiki.");
  await expect(page.locator("#card .answers, #card #free")).toHaveCount(0);
  // An answer that did not go in cannot be confirmed or sent again now either, also from the page of another item
  await page.evaluate("S.codeOf = (key) => ({ x: 'glaze-delivery', y: 'paid-plan' })[key]");
  const refused = () => page.evaluate(() => {
    document.querySelector("#news")?.remove();
    document.querySelector("#top")!.insertAdjacentHTML("beforebegin", `<div id="news"><button data-do="confirm:x">Confirm</button>
      <button data-do="resend:x">Try again</button><button data-do="discard:x">Discard</button><button data-do="resend:y">Send the other one</button></div>`);
  });
  const waits = async () => {
    await refused();
    await page.clock.runFor(10_500);
    await expect(page.locator('#news [data-do="discard:x"]')).toBeVisible();
    await expect(page.locator('#news [data-do="resend:y"]')).toBeVisible();
    await expect(page.locator('#news [data-do="confirm:x"]')).toBeHidden();
    await expect(page.locator('#news [data-do="resend:x"]')).toBeHidden();
  };
  await waits();
  await page.evaluate("DO.go('winter-coats')");
  await expect(page.locator("#card .answers")).toBeVisible();
  await waits();
  await page.evaluate("DO.go('glaze-delivery')");
  // Once the approved wiki has it, the proposal does not, and the card takes answers again
  service.now((round) => { round.proposal = null; });
  await page.clock.runFor(3_000);
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await expect(page.locator("#card .answers")).toBeVisible();
  await expect(page.locator("#card .rf-later")).toHaveCount(0);
  await refused();
  await page.clock.runFor(3_000);
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await expect(page.locator('#news [data-do="confirm:x"]')).toBeVisible();
});

test("each source says its last reading and has its own button; the others come at the end with the reason", async ({ service }) => {
  const page = await service.open(finished("Checked 5 of 6 at 07:40. 1 closed, 1 changed and 1 is new."), "#/sources");
  await expect(page.locator("#count")).toHaveText("The button reads 8 of 11 sources, in 6 readings");
  await expect(page.locator("#part h2.label")).toHaveText(["An agent reads", "Your login is needed", "This button does not read"]);
  const email = page.locator(".rf-line").first();
  await expect(email).toContainText("Read at 07:15. With Phone messages and Team chat.");
  await expect(page.locator(".rf-line").filter({ hasText: "Clinic portal" })).toContainText("Needs your login. Last good reading: on Sunday, March 15.");
  await expect(page.locator(".rf-line").filter({ hasText: "Voice notes" })).toContainText("The page does not say who reads it");
  await expect(page.locator(".rf-line").filter({ hasText: "Work calendar" })).toContainText("Only read when there is something new · a new invitation");
  await expect(page.locator('.rf-line [data-do^="rfone:"]')).toHaveCount(6);
  await email.locator('[data-do="rfone:source-email"]').click();
  await page.clock.runFor(2_000);
  expect(await copied(page)).toBe(ROUND.request.one.text.replaceAll("{source}", "source-email"));
  if (!isPhone(page)) expect(await opened(page)).toEqual([ROUND.request.one.link.replaceAll("{source}", "source-email")]);
  await page.locator("#sq").fill("clinic");
  await expect(page.locator(".rf-line")).toHaveCount(1);
});

test("a phone puts each source action or date below its text", async ({ service, page: tab }) => {
  test.skip(!isPhone(tab), "phone layout");
  const page = await service.open((round) => {
    finished("Checked 5 of 6 at 07:40.", false)(round);
    round.outside[0].label = "Last successful reading on Thursday, February 5 at 18:20.";
  }, "#/sources");
  const rows = page.locator(".rf-line");
  await expect(rows).toHaveCount(9);
  for (const row of await rows.all()) {
    // Both are measured at once: the page still settles between two questions to the browser
    const [text, below] = await row.evaluate((el) => [".grow", ".aside, .mini"].map((name) => {
      const { top, right, bottom, width } = el.querySelector(name)!.getBoundingClientRect();
      return { top, right, bottom, width };
    }));
    expect(text.width).toBeGreaterThan(240);
    expect(below.top).toBeGreaterThanOrEqual(text.bottom);
    expect(below.right).toBeLessThanOrEqual(page.viewportSize()!.width);
  }
});

test("a long group of sources opens on demand and its names remain searchable", async ({ service }) => {
  const page = await service.open((round) => {
    round.lines[0].with = Array.from({ length: 13 }, (_, i) => ({ title: "Mailbox " + (i + 1), id: "mail-" + i }));
  }, "#/sources");
  const group = page.locator(".rf-line details");
  await expect(group.locator("summary")).toHaveText("With 13 more");
  await expect(group).not.toHaveAttribute("open");
  await group.locator("summary").press("Enter");
  await expect(group).toHaveAttribute("open");
  await expect(group.locator("summary")).toBeFocused();
  expect(await group.evaluate(el => {
    const summary = el.querySelector("summary")!, style = getComputedStyle(summary), names = document.createRange();
    names.selectNodeContents(summary.nextSibling!);
    return names.getBoundingClientRect().top - summary.getBoundingClientRect().bottom
      - parseFloat(style.outlineWidth) - parseFloat(style.outlineOffset);
  })).toBeGreaterThan(0);
  await expect(group).toContainText("Mailbox 1, Mailbox 2");
  await expect(group).toContainText("Mailbox 13");
  await group.locator("summary").click();
  await expect(group).not.toHaveAttribute("open");
  await page.locator("#sq").fill("mailbox 13");
  await expect(page.locator(".rf-line")).toHaveCount(1);
  await expect(group).toBeVisible();
});

test("one reason that many sources failed for is one line at the top", async ({ service }) => {
  const page = await service.open((round) => {
    round.lines = Array.from({ length: 12 }, (_, n) => ({
      ...round.lines[0], id: `source-${n}`, title: `Mailbox ${n + 1}`, with: [], state: "failed", reason: "access",
      label: "Failed at 07:14: the access expired. Last good reading: yesterday."
    }));
    round.failures = [{ reason: "access", ids: round.lines.map((line: { id: string }) => line.id), label: "The access expired: 12 sources were not read." }];
    Object.assign(round.round, { state: "finished", reached: 0, label: "Checked 0 of 12 at 07:15. The access expired: 12 sources were not read." });
    round.proposal = null;
  }, "#/sources");
  // The line of the round already says it, and nothing was read: a sign of warning, and the sentence once
  await expect(page.locator("#rf .rf-head > .i")).toHaveCSS("color", await shade(page, "--warn"));
  await expect(page.locator("#rf p[role=status]")).toContainText("The access expired: 12 sources were not read.");
  await expect(page.locator("#part .notice")).toHaveCount(0);
  await expect(page.locator(".rf-line.off")).toHaveCount(12);
  // Without it in the line, it is one line at the top
  service.now((round) => {
    round.lines = Array.from({ length: 12 }, (_, n) => ({ ...ROUND.lines[0], id: `source-${n}`, title: `Mailbox ${n + 1}`, with: [], state: "failed", reason: "access", label: "Failed." }));
    round.failures = [{ reason: "access", ids: [], label: "The access expired: 12 sources were not read." }];
    round.proposal = null;
  });
  await page.clock.runFor(3_000);
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await expect(page.locator("#part .notice")).toHaveText("The access expired: 12 sources were not read.");
});

test("a state that the page does not know is a round without a state, and never HTML", async ({ service }) => {
  const page = await service.open((round) => { round.round.state = 'x"><img src=x onerror="document.title=1">'; });
  await expect(strip(page).locator("p[role=status]")).toHaveText(ROUND_OPEN);
  await expect(page.locator("#rf img")).toHaveCount(0);
});

test("a new item without a question of its own shows its title once", async ({ service }) => {
  const page = await service.open((round) => { round.proposal.new[0].question = round.proposal.new[0].title; });
  await expect(page.locator("#rf .rf-prop li").first()).toHaveText(/^New\s*Fix the garden bench before the open day\s*not in the wiki yet$/);
});

test("a long title and one with HTML in it are only text", async ({ service }) => {
  const evil = '<img src=x onerror="document.title=1">Fix <b>it</b>';
  const long = "Answer the letter about the renewal of the lease of the studio, which has three questions about the heating ".repeat(3).trim();
  const page = await service.open((round) => {
    round.proposal.new[0].title = evil;
    round.proposal.changed[0].title = long;
    round.lines[0].title = evil;
    round.round.label = `${long} <script>document.title=2</script>`;
  });
  await expect(page.locator("#rf .rf-prop li").first()).toContainText('<img src=x onerror="document.title=1">Fix <b>it</b>');
  await expect(page.locator("#rf img, #rf script, #rf b b")).toHaveCount(0);
  await expect(strip(page).locator("p[role=status]")).toContainText("<script>");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  await page.locator('#nav [data-do="view:sources"]').click();
  await expect(page.locator(".rf-line").first()).toContainText("Fix <b>it</b>");
  expect(await page.title()).not.toMatch(/^[12]$/);
});

test("when the service is down, the last reading stays with its hour", async ({ service }) => {
  const page = await service.open();
  await expect(strip(page).locator("p[role=status]")).toHaveText(ROUND_OPEN);
  service.now((route) => route.fulfill({ status: 503, json: { error: { message: "down" } } }), true);
  await page.clock.runFor(10_500);
  await expect(page.locator("#rf .rf-stale")).toHaveText("The desk did not answer at 07:20. Below is what it said at 07:20.");
  await expect(strip(page).locator("p[role=status]")).toHaveText(ROUND_OPEN);
});

test("a service that never answered says so, and the day is there", async ({ service }) => {
  const page = await service.open();
  await page.route("**/refresh.json", (route) => route.abort());
  await page.reload();
  await expect(page.locator("#rf .rf-stale")).toHaveText("The desk did not say how the sources are, at 07:20.");
  await expect(page.locator("#card-title")).toBeVisible();
});

test("in Portuguese, with the words of the round as they come", async ({ service }) => {
  const page = await service.open((round) => {
    quiet(round);
    round.language = "pt";
  }, "", (day) => { day.language = "pt"; });
  await expect(button(page)).toHaveText(isPhone(page) ? "Copiar o pedido" : "Consultar fontes");
});

test("the keyboard reaches the button, and the moving dot rests when asked for less movement", async ({ service, page: tab }) => {
  await tab.emulateMedia({ reducedMotion: "reduce" });
  const page = await service.open();
  await expect(page.locator(".rf-on")).toHaveCSS("animation-name", "none");
  await service.open(quiet);
  await button(page).focus();
  await expect(button(page)).toBeFocused();
  await page.keyboard.press("Enter");
  await page.clock.runFor(2_000);
  expect(await copied(page)).toBe(ROUND.request.all.text);
});

for (const projects of [true,false]) test(`an unread table prevents an all-clear (project view: ${projects})`, async ({service}) => {
  const page = await service.open(quiet, projects ? "#/projects" : "", day => {
    Object.assign(day, {items:[], front:[], work:[], needs_you:[], warnings:[{
      path:"garden/requests.md", line:7, code:"unread_table", severity:"warning", rows:1, message:"1 table row not read."
    }]});
    if (projects) day.project_catalog = [{id:"studio", name:"Studio"}];
  });
  const view = page.locator(projects ? "#map" : "#receipt");
  await expect(view).toContainText("garden/requests.md:7");
  await expect(view).toContainText("1 table row not read.");
  await expect(view).not.toContainText(/Nothing is waiting|No requests in this list/);
  if (projects) {
    await page.locator('#nav [data-do="board:dates"]').click();
    await expect(view).toContainText("1 table row not read.");
    await expect(view).not.toContainText("No requests in this list");
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
});

test("project catalogues without agents show refresh only on home and sources and keep Work wide", async ({ service }) => {
  const page = await service.open(quiet, "#/projects", (day) => {
    day.language = "pt";
    day.areas = [{id:"art",name:"Arte"}];
    day.project_catalog = [{id:"studio", name:"Ateliê", figure:"camera", area:"art"}];
    day.items.forEach((i: any) => { i.project_id = "studio"; });
  });
  await expect(page.locator("#map h1")).toHaveText("Central");
  await expect(button(page)).toBeInViewport({ ratio: 1 });
  const width = await page.locator("#p-refresh .rf-head p").evaluate(el => el.getBoundingClientRect().width);
  expect(width).toBeGreaterThan(110);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  await expect(page.locator("#p-refresh #rf")).toHaveCount(1);
  await expect(page.locator("#p-refresh .rf-head button")).toHaveClass(/\bsec\b/);
  await page.locator('#nav [data-do="view:sources"]').click();
  await expect(page.locator("#center .rf-head button")).toHaveClass(/\bcta\b/);
  await expect(button(page)).toBeVisible();
  await page.locator('#nav [data-do="board:dates"]').click();
  await expect(page.locator("#map h1")).toHaveText("Prazos");
  await expect(page.locator("#rf")).toHaveCount(0);
  await page.locator('#map [data-do^="pItem:"]').first().click();
  await expect(page.locator("#p-dialog")).toBeVisible();
  await expect(page.locator("#rf")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await page.locator('#nav [data-do="board:projects"]').click();
  await expect(page.locator("#p-refresh #rf")).toHaveCount(1);
  await page.locator('#nav [data-do="view:work"]').click();
  await expect(page.locator('#center a[href$="work.md#where-it-looks"]')).toBeVisible();
  expect(await page.locator("#center").evaluate(el => el.clientWidth / innerWidth)).toBeGreaterThan(0.7);
  await expect(page.locator("#rf")).toHaveCount(0);
  await page.keyboard.press("/");
  await expect(page.locator("#p-find")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.locator("#map h1")).toHaveText("Central");
  expect(await opened(page)).toEqual([]);
});
