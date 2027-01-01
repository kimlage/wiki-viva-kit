import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { expect as every, test as base, type Page, type Route } from "@playwright/test";
import { faintText } from "./faint-text";

// The answers of the desk, against a real service with an invented wiki and its remote. See answering.py.
const SERVICE = fileURLToPath(new URL("./answering.py", import.meta.url));
const HERE = process.platform === "darwin" ? "this Mac" : "this computer";
const SAVED = "Recording in the wiki…";
const IN_WIKI = /^Recorded in the wiki at \d\d?:\d\d\.$/, WAITING = /^Recorded in the wiki at \d\d?:\d\d\. For the next round of the agents\.$/;
const READ_ONLY = "Read only. Open it with the shortcut of the Desk.";
// Each step waits for a service, Git and a remote, and a busy computer may take long
const expect = every.configure({ timeout: 20_000 });

type Wiki = { url: string; tell: (name: string, ...args: unknown[]) => Promise<any>; open: (code?: string) => Promise<void>; show: (code: string, title: string) => Promise<void> };

const test = base.extend<{ language: string; conversations: boolean; wiki: Wiki }>({
  language: ["en", { option: true }],
  conversations: [false, { option: true }],
  wiki: async ({ page, language, conversations }, use) => {
    const folder = mkdtempSync(join(tmpdir(), "desk-answers-"));
    const args = [SERVICE, folder, language, ...(conversations ? ["--conversations"] : [])];
    const service = spawn(process.env.PYTHON ?? "python3", args, { stdio: ["pipe", "pipe", "inherit"] });
    const lines = createInterface({ input: service.stdout })[Symbol.asyncIterator]();
    const said = async () => {
      const { value, done } = await lines.next();
      if (done) throw new Error("the service ended");
      return JSON.parse(value);
    };
    const problems: string[] = [];
    page.on("pageerror", (error) => problems.push(error.message));
    // A refused answer is an answer of the service too, and the browser writes it down
    page.on("console", (message) => message.type() === "error" && !message.text().startsWith("Failed to load resource") && problems.push(message.text()));
    try {
      const url: string = await said();
      page.on("request", (request) => request.url().startsWith(url) || problems.push(request.url()));
      const tell = async (...args: unknown[]) => { service.stdin.write(`${JSON.stringify(args)}\n`); return said(); };
      const open = async (code?: string) => {
        await page.goto(code === undefined ? `${url}#${await tell("code")}` : `${url}${code && `#${code}`}`);
        await expect(page.locator("#card")).toBeVisible();
      };
      const show = async (code: string, title: string) => {
        await page.goto(`${url}#/item/${code}`);
        await expect(page.locator("#card-title")).toHaveText(title);
      };
      await use({ url, tell: tell as Wiki["tell"], open, show });
    } finally {
      // The page may be asking for something at this moment, and a request that ends with the service is not a failure
      await page.unrouteAll({ behavior: "ignoreErrors" });
      const ended = new Promise((done) => service.once("close", done));
      service.stdin.end();
      if (service.exitCode === null) await ended;
      rmSync(folder, { recursive: true, force: true });
    }
    expect(problems).toEqual([]);
  }
});

test.describe.configure({ timeout: 120_000 });

test("the answer form opens without writing to a stylesheet", async ({ page, wiki }) => {
  await page.addInitScript(() => {
    CSSStyleSheet.prototype.insertRule = () => { throw new Error("stylesheet is not writable"); };
  });
  await wiki.open("");
  await expect(page.locator("#free")).toBeVisible();
  await expect(page.locator("#date .lock")).toHaveCSS("white-space", "normal");
});

const notice = (page: Page) => page.locator("#notice"), news = (page: Page) => page.locator("#news .notice"), state = (page: Page) => page.locator("#date .lock");
const note = (page: Page) => notice(page).locator("p span"), first = (page: Page) => page.locator('[data-do="answer:0"]');
const stop = (page: Page, code: string) => page.locator(`.stop[data-do="go:${code}"]`);
const given = (page: Page) => page.locator("#done"), when = (page: Page) => given(page).locator(".muted");
// The card takes one answer at a time. Another one may still come from somewhere else
const answerAgain = (page: Page, ...words: string[]) => page.evaluate(`answer(${words.map((word) => JSON.stringify(word)).join(",")})`);
const undo = (page: Page, where = "#notice") => page.locator(`${where} [data-do^="undo:"]`);
const copied = (page: Page) => page.evaluate(() => navigator.clipboard.readText());
// Enter only makes a new line: what is recorded is asked for with the button, or with Control
const give = (page: Page) => page.locator("#free").press("Control+Enter");
const write = async (page: Page, text: string) => { await page.locator("#free").fill(text); await give(page); };
// The service has what an agent changed
const arrived = (page: Page, wiki: Wiki, text: string) => expect.poll(async () => (await page.request.get(`${wiki.url}today.json`)).text()).toContain(text);
// The person comes back to the page
const comeBack = (page: Page, seen: () => Promise<void>) => expect(async () => {
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange", { bubbles: true })));
  await seen();
}).toPass();
const again = (page: Page) => page.locator('#top [data-do="refresh"]');
// The page may read the list by itself before this tap, or be reading it
const tryAgain = (page: Page) => expect(async () => {
  await again(page).evaluateAll(([button]) => (button as HTMLElement | undefined)?.click());
  await expect(again(page)).toHaveCount(0, { timeout: 1000 });
}).toPass();
// The reading that the test stopped has to fail first: free any sooner, it would work
const readAgain = async (page: Page) => {
  await expect(again(page)).toHaveCount(1);
  await page.unroute("**/today.json");
  await tryAgain(page);
};
const times = (text: string, part: string) => text.split(part).length - 1;

test("an answer is saved at once, and undone before it goes", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  const before = await wiki.tell("page");
  await wiki.open();
  // The code of the shortcut leaves the address
  expect(page.url()).toBe(wiki.url);
  await expect(state(page)).toHaveText("");
  await expect(page.locator("#card .label.asks")).toHaveText("Answers · a tap records it in the wiki, with what you write");
  // What the agent does, and not something to do for the person
  await expect(page.locator('[data-do="general:did"] span')).toHaveText("In their next round, the agents look for the proof and close it");
  await expect(page.locator('[data-do="general:drop"] span')).toHaveText("In their next round, the agents close it, with your reason");
  await first(page).click();
  await expect(notice(page).locator("b")).toHaveText("Paid plan: Cancel.");
  await expect(note(page)).toHaveText(SAVED);
  await expect(page.locator("#live")).toHaveText(`Paid plan: Cancel. ${SAVED}`);
  await expect(page.locator("#card-title")).toHaveText("Kitchen colour");
  await expect(stop(page, "paid-plan")).toHaveCount(0);
  await expect(state(page)).toHaveText("1 answer is not in the wiki yet");
  await undo(page).click();
  await expect(note(page)).toHaveText("Undone. The item is back.");
  await expect(page.locator("#card-title")).toHaveText("Keep the paid plan or go back to the free one?");
  await expect(stop(page, "paid-plan")).toHaveAttribute("aria-current", "step");
  await expect(state(page)).toHaveText("");
  expect(await wiki.tell("kept")).not.toContain("**Answered:**");
  expect(await wiki.tell("page")).toBe(before);
});

test("an answer reaches the wiki, says when, and is undone there", async ({ page, wiki }) => {
  const before = await wiki.tell("page");
  await wiki.open();
  await first(page).click();
  await expect(note(page)).toHaveText(WAITING);
  await expect(state(page)).toHaveText("");
  expect(await wiki.tell("page")).toContain("  - **Answered:** **Cancel.** (");
  // The item says the same, and it survives a new reading of the page
  await wiki.show("paid-plan", "Keep the paid plan or go back to the free one?");
  await page.reload();
  await expect(given(page)).toContainText("You answeredCancel.");
  await expect(when(page)).toHaveText(WAITING);
  await expect(page.locator("#card .answer")).toHaveCount(0);
  await undo(page, "#card").click();
  await expect(note(page)).toHaveText("Undone. The item is back.");
  await expect(given(page)).toHaveCount(0);
  await expect(page.locator("#card .say")).toHaveCount(0);
  expect(await wiki.tell("page")).toBe(before);
});

test("what is left until a day comes back on that day", async ({ page, wiki }) => {
  await wiki.open();
  await wiki.show("garden-tools", "Garden tools");
  await page.locator('[data-do="general:later"]').click();
  await page.locator(".days button").first().click();
  await expect(notice(page).locator("b")).toHaveText(/^Garden tools: Leave until \w+day, /);
  await expect(note(page)).toHaveText(IN_WIKI);
  await expect(stop(page, "garden-tools")).toHaveCount(0);
  await expect(page.locator('.tray[data-tab="answered"]')).toContainText("Garden toolsComes back tomorrow");
  await expect(page.locator('.tray[data-tab="answered"]')).toContainText("For the next round of the agents: 0");
  await expect(page.locator('[data-do="request"]')).toHaveCount(0);
  await wiki.tell("later", 1);
  await page.clock.setFixedTime(new Date(Date.now() + 864e5));
  await comeBack(page, () => expect(stop(page, "garden-tools")).toHaveCount(1, { timeout: 1000 }));
  await stop(page, "garden-tools").click();
  // Its day came, so it asks again
  await expect(page.locator("#card .say").first()).toContainText("Answered: Leave until ");
  await expect(first(page).or(page.locator('[data-do="general:did"]')).first()).toBeVisible();
});

test("an answer whose day is today is shown as given, and takes no second one", async ({ page, wiki }) => {
  await wiki.open();
  await page.locator("#card .answer").filter({ hasText: "Another day" }).click();
  await page.locator("#asked").fill((await page.evaluate("today")) as string);
  await page.locator(".panel form button").click();
  await expect(note(page)).toHaveText(WAITING);
  await wiki.show("paid-plan", "Keep the paid plan or go back to the free one?");
  await expect(given(page)).toContainText("You answeredAnother day, ");
  await expect(page.locator("#card")).toContainText("Comes back tomorrow");
  await expect(page.locator("#card .answer")).toHaveCount(0);
});

test("without a network the text is kept, copied and sent again", async ({ page, wiki }) => {
  await wiki.open();
  await wiki.show("kitchen-colour", "Kitchen colour");
  await wiki.tell("network", false);
  await write(page, "the lighter one");
  await expect(news(page).locator("b")).toHaveText("The wiki did not answer. I will try again by myself.");
  await expect(notice(page)).toContainText("Kitchen colour: «the lighter one»");
  await expect(note(page)).toHaveText(`Saved on ${HERE}. It is not in the wiki yet.`);
  await expect(state(page)).toHaveText("1 answer is not in the wiki yet");
  await expect(page.locator("#live")).toContainText("The wiki did not answer.");
  await news(page).locator('[data-do="copyKept"]').click();
  expect(await copied(page)).toBe("kitchen-colour: «the lighter one»");
  // The notice says now what was copied, and the reason names the answer
  await expect(news(page)).toContainText("Kitchen colour: «the lighter one»");
  await wiki.tell("network", true);
  await news(page).locator('[data-do="retry"]').click();
  await expect(news(page)).toHaveCount(0);
  await expect(state(page)).toHaveText("");
  await wiki.show("kitchen-colour", "Kitchen colour");
  await expect(when(page)).toHaveText(WAITING);
  expect(times(await wiki.tell("page"), "«the lighter one»")).toBe(1);
});

test("a list that may be old says so until the copy of the desk can be read", async ({ page, wiki }) => {
  await wiki.open();
  await wiki.show("old-lamp", "Old lamp");
  await write(page, "sell it");
  await expect(note(page)).toHaveText(WAITING);
  await expect(state(page)).toHaveText("");
  await wiki.tell("network", false);
  await wiki.tell("unreadable", true);
  await comeBack(page, () => expect(state(page)).toHaveText("The list may be old.", { timeout: 1000 }));
  await expect(state(page).locator(".old")).toBeInViewport();
  await expect(stop(page, "old-lamp")).toHaveCount(1);
  // The network is still away, and the page corrects itself
  await wiki.tell("unreadable", false);
  await expect(state(page)).toHaveText("");
  await expect(stop(page, "old-lamp")).toHaveCount(0);
  await wiki.tell("network", true);
});

test("the first list says that the newest one is on its way, and only a try that failed says that it may be old", async ({ page, wiki }) => {
  await wiki.tell("first");
  await wiki.open();
  await expect(state(page)).toHaveText("Getting the newest list.");
  await expect(state(page).locator("span")).toBeInViewport();
  await expect(state(page).locator(".old")).toHaveCount(0);
  await wiki.tell("network", false);
  await wiki.tell("arrive");
  await expect(state(page)).toHaveText("The list may be old.");
  await wiki.tell("network", true);
  await wiki.tell("ask");
  await expect(state(page)).toHaveText("");
});

test("a protected branch stops the answers and says why", async ({ page, wiki }) => {
  await wiki.open();
  await wiki.tell("protect", true);
  await first(page).click();
  await expect(news(page).locator("b")).toHaveText("The wiki does not take answers directly in its main branch.");
  await wiki.tell("protect", false);
  await news(page).locator('[data-do="retry"]').click();
  await expect(note(page)).toHaveText(WAITING);
  await expect(news(page)).toHaveCount(0);
});

for (const [when, quiet] of [["before the answer", 0], ["on its way", 60]] as const) {
  test(`an item that changed ${when} asks for one tap more`, async ({ page, wiki }) => {
    await wiki.tell("quiet", quiet);
    await wiki.open();
    await wiki.show("old-lamp", "Old lamp");
    const change = () => wiki.tell("replace", "Sell it or give it away?", "A museum asks for it. Sell it or give it away?");
    if (!quiet) {
      await change();
      await arrived(page, wiki, "A museum");
    }
    await write(page, "give it to the school");
    if (quiet) {
      await expect(note(page)).toHaveText(SAVED);
      await change();
      await wiki.tell("quiet", 0);
    }
    await expect(news(page).locator("b")).toHaveText("The item changed. Your answer did not go in.");
    await expect(news(page).locator("p span")).toHaveText("Old lamp: «give it to the school»");
    await expect(notice(page)).toHaveCount(0);
    if (quiet) await news(page).locator('[data-do^="open:"]').click();
    // The confirmation comes with the item as it is now
    await expect(page.locator("#card")).toContainText("A museum asks for it.");
    expect(await wiki.tell("page")).not.toContain("give it to the school");
    await news(page).locator('[data-do^="confirm:"]').click();
    await expect(note(page)).toHaveText(WAITING);
    await expect(news(page)).toHaveCount(0);
    expect(times(await wiki.tell("page"), "«give it to the school»")).toBe(1);
  });
}

test("an item that left the list gives the text back", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  await wiki.show("winter-tyres", "Winter tyres");
  await write(page, "sell them");
  await expect(note(page)).toHaveText(SAVED);
  const line = (await wiki.tell("page")).split("\n").find((each: string) => each.includes("`winter-tyres`"));
  await wiki.tell("replace", `${line}\n`, "");
  await wiki.tell("quiet", 0);
  await expect(news(page)).toContainText("The item left the list. Your answer did not go in.");
  await news(page).locator('[data-do^="copyOne:"]').click();
  expect(await copied(page)).toBe("winter-tyres: «sell them»");
  await news(page).locator('[data-do^="discard:"]').click();
  await expect(news(page)).toHaveCount(0);
  await expect(state(page)).toHaveText("");
});

// An agent takes the item of this line out of the list, and the page reads it
const takeOut = async (page: Page, wiki: Wiki, code: string) => {
  const line = (await wiki.tell("page")).split("\n").find((each: string) => each.includes(`\`${code}\``));
  await wiki.tell("replace", `${line}\n`, "");
  await expect.poll(async () => (await (await page.request.get(`${wiki.url}today.json`)).json()).items.map((item: { code: string }) => item.code)).not.toContain(code);
  await comeBack(page, () => expect.poll(() => page.evaluate(`S.by.has('${code}')`), { timeout: 1000 }).toBe(false));
};

test("to undo the answer of an item that left the list stays where the person is", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  await wiki.show("old-lamp", "Old lamp");
  await write(page, "sell it");
  await expect(note(page)).toHaveText(SAVED);
  await expect(page.locator("#card-title")).toHaveText("Winter tyres");
  await takeOut(page, wiki, "old-lamp");
  await undo(page).click();
  await expect(note(page)).toHaveText("Undone.");
  await expect(page.locator("#card-title")).toHaveText("Winter tyres");
  await expect(page.locator("#receipt")).toHaveCount(0);
  expect(await wiki.tell("kept")).not.toContain("sell it");
});

test("a sentence about an item that leaves the list goes on in its field, and the list is not read in a loop", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  await wiki.show("old-lamp", "Old lamp");
  await page.locator("#free").focus();
  await page.keyboard.type("I already ");
  const line = (await wiki.tell("page")).split("\n").find((each: string) => each.includes("`old-lamp`"));
  await wiki.tell("replace", `${line}\n`, "");
  const now = async () => (await page.request.get(`${wiki.url}today.json`)).json();
  await expect.poll(async () => (await now()).items.map((item: { code: string }) => item.code)).not.toContain("old-lamp");
  // The page knows that its list is an old one, and keeps it until the person ends
  const { content } = await now();
  await comeBack(page, () => expect.poll(() => page.evaluate("S.data.content.commit"), { timeout: 1000 }).toBe(content.commit));
  let reads = 0;
  page.on("request", (request) => { if (request.url() === `${wiki.url}today.json`) reads++; });
  await page.waitForTimeout(8_000);
  expect(reads).toBeLessThan(2);
  await page.keyboard.type("paid it");
  await expect(page.locator("#card-title")).toHaveText("Old lamp");
  await give(page);
  await expect(news(page)).toContainText("The item left the list. Your answer did not go in.");
  await news(page).locator('[data-do^="copyOne:"]').click();
  expect(await copied(page)).toBe("old-lamp: «I already paid it»");
});

test("an open question is about the item as it was read, also when the page reads a newer one", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  await wiki.show("old-lamp", "Old lamp");
  await page.locator('[data-do="general:drop"]').click();
  await page.locator("textarea#asked").fill("nobody wants it");
  await wiki.tell("replace", "Sell it or give it away?", "A museum asks for it.");
  await arrived(page, wiki, "A museum asks for it.");
  await comeBack(page, () => expect(page.locator("#card")).toContainText("A museum asks for it.", { timeout: 1000 }));
  // The words stay, and nothing records them until the person reads the new one
  await expect(page.locator("#card")).toContainText("The question changed after you read it.");
  await expect(page.locator("#free")).toHaveValue("nobody wants it");
  await give(page);
  await expect(page.locator("#free")).toBeFocused();
  expect(await wiki.tell("kept")).not.toContain("nobody wants it");
  await page.getByRole("button", { name: "I read it" }).click();
  await give(page);
  await expect(note(page)).toHaveText(SAVED);
  expect(times(await wiki.tell("kept"), "«nobody wants it»")).toBe(1);
  await expect(news(page)).toHaveCount(0);
});

test("an answer that was not saved, of an item that left the list, goes nowhere else", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  await wiki.show("old-lamp", "Old lamp");
  await wiki.tell("down");
  await write(page, "sell it");
  await expect(news(page).locator("b")).toHaveText("Your answer was not saved.");
  await wiki.show("bike-brakes", "Bike brakes");
  await wiki.tell("start");
  await takeOut(page, wiki, "old-lamp");
  await news(page).locator('[data-do^="resend:"]').click();
  await expect(news(page).locator("b")).toHaveText("The item left the list. Your answer did not go in.");
  await expect(page.locator("#card-title")).toHaveText("Bike brakes");
  await expect(page.locator("#receipt")).toHaveCount(0);
  await expect(stop(page, "bike-brakes")).toHaveCount(1);
  expect(await wiki.tell("kept")).not.toContain("sell it");
});

test("an undo that takes long does not take the person away from another item", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  await first(page).click();
  await expect(note(page)).toHaveText(SAVED);
  let go = () => {};
  const held = new Promise<void>((done) => { go = done; });
  await page.route("**/answers/undo", async (route) => { await held; await route.continue(); });
  await undo(page).click();
  await stop(page, "garden-tools").click();
  await page.locator("#free").fill("in spr");
  go();
  await expect(note(page)).toHaveText("Undone. The item is back.");
  await expect(page.locator("#card-title")).toHaveText("Garden tools");
  await expect(page.locator("#free")).toHaveValue("in spr");
  await expect(stop(page, "paid-plan")).toHaveCount(1);
});

test("a password is not kept, and stays only in the field", async ({ page, wiki }) => {
  await wiki.open();
  await wiki.show("old-lamp", "Old lamp");
  const text = ["the pass", "word: orchid-4417"].join("");
  await write(page, text);
  const why = page.locator("#why .notice");
  await expect(why).toHaveText("It looks like a password or a code. I did not save it.");
  await expect(why).toBeInViewport();
  await expect(page.locator("#live")).toHaveText("It looks like a password or a code. I did not save it.");
  await expect(page.locator("#free")).toHaveValue(text);
  await expect(page.locator("#free")).toBeFocused();
  await expect(page.locator("#card-title")).toHaveText("Old lamp");
  expect(await wiki.tell("kept")).not.toContain("orchid");
  expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain("orchid");
  await page.locator("#free").press("Backspace");
  await expect(why).toHaveCount(0);
  // The same in an open question, which stays open with what was written
  await page.locator('[data-do="general:drop"]').click();
  await page.locator("#asked").fill(text);
  await page.locator(".panel form button").click();
  await expect(why).toBeInViewport();
  await expect(page.locator("#asked")).toHaveValue(text);
  expect(await wiki.tell("kept")).not.toContain("orchid");
  await page.locator('[data-do="close:"], [data-do="close"]').click();
  await write(page, "give it away");
  await expect(note(page)).toHaveText(WAITING);
});

test("without the shortcut the page only reads and copies", async ({ page, wiki }) => {
  const before = await wiki.tell("page");
  await wiki.open("");
  await expect(state(page)).toHaveText(READ_ONLY);
  await expect(state(page)).toBeInViewport();
  await expect(page.locator("#card .label.asks")).toContainText("tap to copy, then paste in the conversation");
  await first(page).click();
  expect(await copied(page)).toBe("paid-plan: Cancel");
  await expect(note(page)).toHaveText("Copied. Now paste it in the conversation.");
  // A code opens one session, once. The session stays in this browser
  const code = await wiki.tell("code");
  await page.goto("about:blank");
  await wiki.open(code);
  await page.goto("about:blank");
  await wiki.open("");
  await expect(state(page)).toHaveText("");
  await page.evaluate(() => localStorage.clear());
  await page.goto("about:blank");
  await wiki.open(code);
  await expect(state(page)).toHaveText(READ_ONLY);
  expect(page.url()).toBe(wiki.url);
  expect(await wiki.tell("page")).toBe(before);
});

test("a session that ended keeps the text until the shortcut is used again", async ({ page, context, wiki }) => {
  await wiki.open();
  await wiki.show("bike-brakes", "Bike brakes");
  await wiki.tell("forget");
  await write(page, "the front ones");
  await expect(news(page).locator("b")).toHaveText(READ_ONLY);
  await expect(news(page).locator("p span")).toHaveText("Bike brakes: «the front ones»");
  await expect(page.locator("#news")).toBeFocused();
  await expect(news(page).getByRole("button")).toHaveText(["Copy", "Discard"]);
  const other = await context.newPage();
  await other.goto(`${wiki.url}#${await wiki.tell("code")}`);
  await expect(other.locator("#card")).toBeVisible();
  // The other tab opened the session for both
  await expect(state(page)).toHaveText("1 answer is not in the wiki yet");
  await news(page).locator('[data-do^="resend:"]').click();
  await expect(note(page)).toHaveText(WAITING);
  await expect(news(page)).toHaveCount(0);
  expect(times(await wiki.tell("page"), "«the front ones»")).toBe(1);
});

// An undo waits like an answer does, and an agent may touch the item meanwhile
for (const [what, why, title] of [
  ["handled", "It could not be undone. An agent already handled it. Answer again.", "Paid plan: Cancel."],
  ["gone", "It could not be undone. The item left the list.", "Paid plan: Cancel."]
] as const) {
  test(`an undo that did not go in says why, ${what}`, async ({ page, wiki }) => {
    await wiki.open();
    await first(page).click();
    await expect(note(page)).toHaveText(WAITING);
    const text: string = await wiki.tell("page"), item = text.slice(text.indexOf("- **", text.indexOf("# Requests")), text.search(/- \*\*[^*]* · Kitchen colour/));
    const line = item.split("\n").find((each) => each.includes("**Answered:**"))!;
    await wiki.tell("quiet", 60);
    await undo(page).click();
    await expect(note(page)).toHaveText("Undone here. It leaves the wiki in a moment.");
    await (what === "handled" ? wiki.tell("replace", line, `${line}\n  - **Handled:** It ended.`) : wiki.tell("replace", item, ""));
    await wiki.tell("quiet", 0);
    await expect(news(page).locator("b")).toHaveText(why);
    await expect(news(page).locator("p span")).toHaveText(title);
    await expect(notice(page)).toHaveCount(0);
    await expect(page.locator("#live")).toContainText(why);
    // It stays until the person puts it away
    await page.reload();
    await expect(news(page).locator("b")).toHaveText(why);
    await expect(state(page)).toHaveText("");
    await news(page).getByRole("button", { name: "Got it" }).click();
    await expect(news(page)).toHaveCount(0);
    await page.reload();
    await expect(page.locator("#card")).toBeVisible();
    await expect(news(page)).toHaveCount(0);
  });
}

test("an undo that waits for a lost try says so, and ends when the wiki goes on", async ({ page, wiki }) => {
  await wiki.open();
  await wiki.tell("lose", true);
  await first(page).click();
  await expect(news(page).locator("b")).toHaveText("The wiki did not answer. I will try again by myself.");
  await wiki.tell("lose", false);
  await undo(page).click();
  await expect(news(page).locator("b")).toHaveText("The last try may still arrive. I will look again by myself.");
  await expect(note(page)).toHaveText("Undone here. The wiki may still have it.");
  await wiki.tell("replace", "Sell it or give it away?", "A museum asks for it.");
  await news(page).locator('[data-do="retry"]').click();
  await expect(news(page)).toHaveCount(0);
  await expect(note(page)).toHaveText("Undone. The item is back.");
  expect(await wiki.tell("kept")).not.toContain("**Answered:**");
});

test("an answer is undone also when an agent gave its item another code", async ({ page, wiki }) => {
  const before: string = await wiki.tell("page");
  await wiki.open();
  await first(page).click();
  await expect(note(page)).toHaveText(WAITING);
  await wiki.tell("replace", "`paid-plan`", "`plan-of-the-year`");
  await arrived(page, wiki, "plan-of-the-year");
  await comeBack(page, () => expect(page.locator('.tray[data-tab="answered"] [data-do="open:plan-of-the-year"]')).toHaveCount(1, { timeout: 1000 }));
  await undo(page).click();
  await expect(note(page)).toHaveText("Undone. The item is back.");
  await expect(stop(page, "plan-of-the-year")).toHaveAttribute("aria-current", "step");
  expect(await wiki.tell("page")).toBe(before.replace("`paid-plan`", "`plan-of-the-year`"));
});

test("each answer that was not saved stays, and each one is sent again", async ({ page, wiki }) => {
  await wiki.open();
  await wiki.tell("down");
  await first(page).click();
  await expect(news(page)).toHaveCount(1);
  await wiki.show("old-lamp", "Old lamp");
  await write(page, "give it to the school");
  await expect(news(page).locator("p span")).toHaveText(["Paid plan: Cancel.", "Old lamp: «give it to the school»"]);
  await expect(state(page)).toHaveText("2 answers are not in the wiki yet");
  // Another answer to the same item takes the place of the one before
  await write(page, "give it to the library");
  await expect(news(page).locator("p span")).toHaveText(["Paid plan: Cancel.", "Old lamp: «give it to the library»"]);
  await wiki.tell("start");
  // One that is refused with its text in the field does not
  await write(page, ["the pass", "word: orchid-4417"].join(""));
  await expect(page.locator("#why .notice")).toBeVisible();
  await expect(news(page)).toHaveCount(2);
  await news(page).first().locator('[data-do^="resend:"]').click();
  await expect(news(page).locator("p span")).toHaveText(["Old lamp: «give it to the library»"]);
  await news(page).locator('[data-do^="resend:"]').click();
  await expect(news(page)).toHaveCount(0);
  await expect(note(page)).toHaveText(WAITING);
  await expect(state(page)).toHaveText("");
  const after = await wiki.tell("page");
  expect([times(after, "**Answered:** **Cancel.**"), times(after, "**Answered:** «give it to the library»"), times(after, "**Answered:**")]).toEqual([1, 1, 2]);
});

for (const what of ["undone", "answered again", "handled"]) {
  test(`the notice of an answer goes away when it is ${what} somewhere else`, async ({ page, context, wiki }) => {
    if (what !== "handled") await wiki.tell("quiet", 60);
    await wiki.open();
    await first(page).click();
    await expect(note(page)).toHaveText(what === "handled" ? WAITING : SAVED);
    if (what === "handled") {
      const line = (await wiki.tell("page")).split("\n").find((each: string) => each.includes("**Answered:**"));
      await wiki.tell("replace", line, `${line}\n  - **Handled:** It ended.`);
      await arrived(page, wiki, "It ended.");
      // The item is open again
      await comeBack(page, () => expect(stop(page, "paid-plan")).toHaveCount(1, { timeout: 1000 }));
    } else {
      const other = await context.newPage();
      await other.goto(`${wiki.url}#/item/paid-plan`);
      await undo(other, "#card").click();
      if (what !== "undone") await other.locator('[data-do="answer:1"]').click();
      await expect(notice(other)).toContainText(what === "undone" ? "Undone. The item is back." : "Paid plan: Keep.");
    }
    await expect(notice(page)).toHaveCount(0);
    await expect(undo(page)).toHaveCount(0);
  });
}

test("of two answers of the same minute that only differ in the hour, each one has its own undo", async ({ page, wiki }) => {
  await wiki.tell("still");
  await wiki.tell("replace", "    - **Keep.** Closes the item.", "    - **Call them.** Say when. (asks: time)");
  await arrived(page, wiki, "Call them");
  await wiki.open();
  const undos = page.locator('#card [data-do^="undo:"]');
  for (const [hour, before] of [["10:00", 0], ["11:00", 1]] as const) {
    await page.goto(`${wiki.url}#/item/paid-plan`);
    await expect(undos).toHaveCount(before);
    if (before) await answerAgain(page, "Call them", "time", hour);
    else {
      await page.locator('[data-do="answer:1"]').click();
      await page.locator("#asked").fill(hour);
      await page.locator(".panel form button").click();
    }
    await expect(notice(page)).toContainText(`Paid plan: Call them, ${hour}`);
    await expect(note(page)).toHaveText(WAITING);
  }
  await page.goto(`${wiki.url}#/item/paid-plan`);
  await expect(undos).toHaveCount(2);
  await undos.last().click();
  await expect(notice(page)).toContainText("Undone.");
  await expect(page.locator("#card")).toContainText("Call them, 10:00");
  await expect(page.locator("#card")).not.toContainText("Call them, 11:00");
  await expect.poll(async () => times(await wiki.tell("page"), "**Answered:**")).toBe(1);
  expect(await wiki.tell("page")).toMatch(/\*\*Answered:\*\* \*\*Call them\.\*\*.*10:00/);
});

test("an item of the second lot leaves the queue when it is answered", async ({ page, wiki }) => {
  await wiki.tell("replace", "- **Winter tyres.**", "- **Yellow chair.** Fix it? `yellow-chair`\n- **Zinc roof.** Paint it? `zinc-roof`\n- **Winter tyres.**");
  await arrived(page, wiki, "yellow-chair");
  await wiki.tell("quiet", 60);
  await wiki.open();
  for (const each of await page.locator(".stop").evaluateAll((all) => all.map((one) => (one as HTMLElement).dataset.do!))) {
    await expect(page.locator(`.stop[data-do="${each}"]`)).toHaveAttribute("aria-current", "step");
    await page.locator('[data-do="general:forMe"]').click();
  }
  await page.locator('[data-do="more"]').click();
  await stop(page, "yellow-chair").click();
  await write(page, "in spring");
  await expect(note(page)).toHaveText(SAVED);
  await expect(stop(page, "yellow-chair")).toHaveCount(0);
  await expect(stop(page, "zinc-roof")).toHaveAttribute("aria-current", "step");
  // It comes back to its lot when it is undone
  await undo(page).click();
  await expect(stop(page, "yellow-chair")).toHaveAttribute("aria-current", "step");
  await expect(stop(page, "zinc-roof")).toHaveCount(1);
});

test("a window that only reads offers nothing that it cannot do", async ({ page, wiki }) => {
  await wiki.open();
  await wiki.show("old-lamp", "Old lamp");
  await wiki.tell("quiet", 60);
  await write(page, "give it to the school");
  await expect(note(page)).toHaveText(SAVED);
  await wiki.tell("replace", "Sell it or give it away?", "A museum asks for it.");
  await wiki.tell("quiet", 0);
  await expect(news(page)).toContainText("The item changed.");
  await wiki.tell("network", false);
  await wiki.show("garden-tools", "Garden tools");
  await write(page, "lend them");
  await expect(news(page)).toHaveCount(2);
  // The session ended and the page does not know yet
  await wiki.tell("forget");
  await news(page).locator('[data-do="retry"]').click();
  await expect(notice(page).locator("b")).toHaveText(READ_ONLY);
  await expect(state(page)).toHaveText(READ_ONLY);
  await expect(news(page).getByRole("button")).toHaveText(["Copy", "Copy"]);
  await news(page).last().getByRole("button").click();
  expect(await copied(page)).toBe("old-lamp: «give it to the school»");
  await wiki.tell("network", true);
});

test("a service that cannot record says why", async ({ page, wiki }) => {
  await wiki.tell("down");
  await wiki.tell("start", "no_remote");
  await wiki.open("");
  await expect(state(page)).toHaveText("Read only. Git has no remote called origin.");
  await first(page).click();
  expect(await copied(page)).toBe("paid-plan: Cancel");
});

test("an answer that the service took without saying so is found, and counts once", async ({ page, wiki }) => {
  await wiki.open();
  await wiki.tell("down");
  await first(page).click();
  await expect(news(page)).toContainText("Your answer was not saved.");
  await expect(news(page)).toContainText("Paid plan: Cancel.");
  await expect(page.locator("#card-title")).toHaveText("Keep the paid plan or go back to the free one?");
  await wiki.tell("start");
  // This time the service takes it, and the page does not hear so
  await page.route("**/answers", async (route) => { await route.fetch(); await route.abort(); }, { times: 1 });
  await news(page).locator('[data-do^="resend:"]').click();
  // The page asks again after ten seconds, and a busy computer may take longer to answer
  await expect(when(page)).toHaveText(WAITING, { timeout: 60_000 });
  await expect(news(page)).toHaveCount(0);
  await expect(state(page)).toHaveText("");
  expect(times(await wiki.tell("page"), "- **Answered:**")).toBe(1);
});

for (const [why, title] of [["the service was stopped", "Your answer was not saved."], ["the session ended", READ_ONLY]] as const) {
  test(`an answer that did not go because ${why} is only for the item that the person read`, async ({ page, context, wiki }) => {
    const stopped = title !== READ_ONLY;
    await wiki.open();
    await wiki.tell(stopped ? "down" : "forget");
    await first(page).click();
    await expect(news(page).locator("b")).toHaveText(title);
    await wiki.show("old-lamp", "Old lamp");
    // Meanwhile an agent changes what the same answer does, and the page reads it
    await wiki.tell("replace", "The files are exported first.", "It deletes the account and the files, for a fee of $90.");
    if (stopped) await wiki.tell("start");
    else await (await context.newPage()).goto(`${wiki.url}#${await wiki.tell("code")}`);
    await arrived(page, wiki, "a fee of $90");
    await comeBack(page, () => expect.poll(() => page.evaluate("S.by.get('paid-plan').answers[0].effect"), { timeout: 1000 }).toContain("$90"));
    await news(page).locator('[data-do^="resend:"]').click();
    await expect(news(page).locator("b")).toHaveText("The item changed. Your answer did not go in.");
    await expect(news(page).locator("p span")).toHaveText("Paid plan: Cancel.");
    await expect(first(page)).toContainText("a fee of $90");
    await expect(notice(page)).toHaveCount(0);
    // Neither on the disk nor in the wiki, until the person looks at the item and confirms
    expect(await wiki.tell("kept")).not.toContain("**Answered:**");
    await news(page).locator('[data-do^="confirm:"]').click();
    await expect(note(page)).toHaveText(WAITING);
    await expect(news(page)).toHaveCount(0);
    expect(times(await wiki.tell("page"), "- **Answered:** **Cancel.**")).toBe(1);
  });
}

test("an item that still has an answer does not come back when the last one is undone", async ({ page, wiki }) => {
  await wiki.open();
  await wiki.show("old-lamp", "Old lamp");
  await write(page, "sell it");
  await expect(note(page)).toHaveText(WAITING);
  await wiki.tell("quiet", 60);
  await wiki.show("old-lamp", "Old lamp");
  await answerAgain(page, "", "text", "keep it");
  await expect(note(page)).toHaveText(SAVED);
  // No other reading helps the page: it knows at once
  await page.route("**/today.json", (route) => route.abort());
  await undo(page).click();
  await expect(note(page)).toHaveText("Undone.");
  await expect(stop(page, "old-lamp")).toHaveCount(0);
  await expect(page.locator('.tray[data-tab="answered"]')).toContainText("For the next round of the agents: 1");
  await readAgain(page);
  await expect(note(page)).toHaveText("Undone.");
  await expect(given(page)).toContainText("You answered«sell it»");
});

test("the page knows at once how many answers wait for an agent", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  await page.route("**/today.json", (route) => route.abort());
  await first(page).click();
  const tray = page.locator('.tray[data-tab="answered"]');
  await expect(tray).toContainText("For the next round of the agents: 1");
  await expect(tray.locator("li")).toHaveText(/^Paid planFor the next round of the agents · /);
  // To leave an item until a day asks nothing of anyone
  await page.locator('[data-do="general:later"]').click();
  await page.locator(".days button").first().click();
  await expect(tray.locator("li")).toHaveCount(2);
  await expect(tray).toContainText("For the next round of the agents: 1");
});

test("the page of the work says how many answers are still on their way", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  const there = page.locator("#w-read .lock");
  await page.goto(`${wiki.url}#/work`);
  await expect(page.locator(".w-isle").first()).toBeVisible();
  await expect(there).toHaveText("");
  // The person answers in the list, and goes to see the work
  await page.goBack();
  await first(page).click();
  await expect(state(page)).toHaveText("1 answer is not in the wiki yet");
  await page.goto(`${wiki.url}#/work`);
  await expect(there).toHaveText("1 answer is not in the wiki yet");
  await expect(there).toBeVisible();
  // Nothing there answers for the person. The undo is with the item
  await expect(page.locator('#work [data-do^="answer:"]')).toHaveCount(0);
  await wiki.show("paid-plan", "Keep the paid plan or go back to the free one?");
  await undo(page, "#card").click();
  await expect(note(page)).toHaveText("Undone. The item is back.");
  await page.goto(`${wiki.url}#/work`);
  await expect(there).toHaveText("");
});

test("a service that stopped sends nothing in a moment", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  await first(page).click();
  await expect(note(page)).toHaveText(SAVED);
  await wiki.tell("down");
  await expect(note(page)).toHaveText(`Saved on ${HERE}. It is not in the wiki yet.`);
  await expect(again(page)).toHaveCount(1);
  await wiki.tell("start");
  await tryAgain(page);
  await expect(note(page)).toHaveText(SAVED);
});

test("to confirm before the page reads the item again does not make two of the same answer", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  await wiki.show("old-lamp", "Old lamp");
  await write(page, "give it to the school");
  await expect(note(page)).toHaveText(SAVED);
  await page.route("**/today.json", (route) => route.abort());
  await wiki.tell("replace", "Sell it or give it away?", "A museum asks for it.");
  await wiki.tell("quiet", 0);
  await expect(news(page)).toContainText("The item changed.");
  await news(page).locator('[data-do^="open:"]').click();
  const refused = page.waitForResponse((reply) => reply.url().endsWith("/answers") && reply.status() === 409);
  await news(page).locator('[data-do^="confirm:"]').click();
  await refused;
  await expect(page.locator("#news")).toBeFocused();
  await expect(news(page).locator("p span")).toHaveText(["Old lamp: «give it to the school»"]);
  await expect(state(page)).toHaveText("1 answer is not in the wiki yet");
  // Other words for the same item are another answer
  await write(page, "give it to the library");
  await expect(news(page).locator("p span")).toHaveText(["Old lamp: «give it to the school»", "Old lamp: «give it to the library»"]);
  await readAgain(page);
  await expect(page.locator("#card")).toContainText("A museum asks for it.");
  await news(page).last().locator('[data-do^="confirm:"]').click();
  await expect(note(page)).toHaveText(WAITING);
  await expect(news(page)).toHaveCount(0);
  expect(await wiki.tell("page")).not.toContain("school");
});

test("an open question also says that it only records", async ({ page, wiki }) => {
  const says = page.locator("#card").getByText("Answer records it in the wiki. You can undo it. It does not pay or send anything.");
  await wiki.open();
  for (const [what, size] of [["answer:2", ".days"], ["answer:3", "textarea"], ["general:drop", "textarea"]]) {
    await page.locator(`[data-do="${what}"]`).click();
    await expect(page.locator(`.panel ${size}`)).toBeVisible();
    await expect(says).toBeVisible();
    await page.keyboard.press("Escape");
    if (size === "textarea") await page.keyboard.press("Escape");
    await expect(page.locator(".panel")).toHaveCount(0);
  }
  await page.evaluate(() => localStorage.clear());
  await page.reload();
  await expect(state(page)).toHaveText(READ_ONLY);
  await page.locator('[data-do="general:drop"]').click();
  await expect(page.locator(".panel")).toBeVisible();
  await expect(says).toHaveCount(0);
});

test("the browser asks before the page leaves with an answer that nobody saved", async ({ page, wiki }) => {
  const asked: string[] = [];
  page.on("dialog", (dialog) => { asked.push(dialog.type()); return dialog.dismiss(); });
  await wiki.tell("quiet", 60);
  await wiki.open();
  await first(page).click();
  await expect(note(page)).toHaveText(SAVED);
  // The service has this one
  await page.reload();
  await expect(page.locator("#card")).toBeVisible();
  await wiki.tell("down");
  await wiki.show("old-lamp", "Old lamp");
  await write(page, "give it to the school");
  await expect(news(page)).toContainText("Your answer was not saved.");
  expect(asked).toEqual([]);
  await page.evaluate(() => location.reload());
  await expect.poll(() => asked).toEqual(["beforeunload"]);
  await expect(news(page)).toContainText("Old lamp: «give it to the school»");
  await wiki.tell("start");
  await news(page).locator('[data-do^="resend:"]').click();
  await expect(note(page)).toHaveText(SAVED);
  await page.reload();
  await expect(page.locator("#card")).toBeVisible();
  expect(asked).toEqual(["beforeunload"]);
});

test("whoever only hears the page hears what is new, and of which item each button is", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  await wiki.tell("down");
  for (const code of ["old-lamp", "garden-tools", "bike-brakes"]) {
    await page.goto(`${wiki.url}#/item/${code}`);
    await write(page, "next week");
    await expect(news(page).last()).toContainText("next week");
  }
  await expect(news(page)).toHaveCount(3);
  await wiki.tell("start");
  await page.getByRole("group", { name: "Old lamp: «next week»" }).getByRole("button", { name: "Try again" }).click();
  await expect(note(page)).toHaveText(SAVED);
  await expect(page.locator("#live")).toHaveText(`Old lamp: «next week» ${SAVED}`);
});

// The card leaves slowly, and the person comes back to the page meanwhile: the list is read
const slowly = (page: Page, duration: number) => page.evaluate((duration) => {
  const animate = Element.prototype.animate;
  Element.prototype.animate = function (frames, options) {
    if (this.id !== "card") return animate.call(this, frames, options);
    (window as any).cardLeft = true;
    document.dispatchEvent(new Event("visibilitychange", { bubbles: true }));
    return animate.call(this, frames, { ...(options as KeyframeAnimationOptions), duration });
  };
}, duration);

test("each answer is heard whole, also when the list is read while the card leaves", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  await slowly(page, 1000);
  await first(page).click();
  await expect(page.locator("#live")).toHaveText(`Paid plan: Cancel. ${SAVED}`);
  await page.locator('[data-do="general:did"]').click();
  await expect(notice(page)).toContainText("Kitchen colour: I already did it");
  await expect(page.locator("#live")).toHaveText(`Kitchen colour: I already did it. ${SAVED}`);
});

test("a second tap does not change the answer when the list is read while the card leaves", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  await slowly(page, 8000);
  await first(page).click();
  await expect(page.locator("#done")).toBeVisible();
  // The reading painted the item again, and it is still leaving. Whatever is under the finger takes nothing
  const leaving = await page.evaluate(`refresh.again().then(() => {
    const still = held();
    for (const what of ["answer:0", "general:did"]) document.querySelector('[data-do="' + what + '"]')?.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    for (const key of ["1", "4", "z"]) document.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
    return still;
  })`);
  expect(leaving).toBe(true);
  await expect(notice(page)).toContainText("Paid plan: Cancel.");
  await expect(page.locator("#card-title")).toHaveText("Kitchen colour");
  const kept = await wiki.tell("kept");
  expect(kept).toContain("**Answered:** **Cancel.** (");
  expect(times(kept, "**Answered:**")).toBe(1);
  expect(kept).not.toContain("I already did it");
});

test("the next question does not jump under the finger when the list is read before the answer is saved", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  await slowly(page, 3000);
  await page.route("**/answers", async (route) => {
    const response = await route.fetch();
    await page.evaluate("refresh.again()");
    await route.fulfill({ response });
  });
  await first(page).click();
  await expect(page.locator("#card-title")).toHaveText("Kitchen colour");
  expect(await page.evaluate("cardLeft")).toBe(true);
});

// Each answer that the page sends waits on its way, until the test lets it go on or loses it
const waiting = async (page: Page) => {
  const sent: Route[] = [];
  await page.route("**/answers", (route) => { sent.push(route); });
  return { sent, codes: () => sent.map((route) => route.request().postDataJSON().code) };
};

for (const [what, text, how] of [["is refused", ["the pass", "word: orchid-4417"].join(""), "continue"], ["is lost on the way", "sell it", "abort"]] as const) {
  test(`an answer that ${what} while the person is in the list says so, and its item can be answered`, async ({ page, wiki }) => {
    await wiki.tell("quiet", 60);
    await wiki.open();
    await wiki.show("old-lamp", "Old lamp");
    const { sent, codes } = await waiting(page), find = page.locator("#find");
    await write(page, text);
    await expect.poll(codes).toEqual(["old-lamp"]);
    await page.goto(`${wiki.url}#/all`);
    await find.focus();
    await page.keyboard.type("la");
    await sent[0][how]();
    await page.unroute("**/answers");
    if (how === "abort") {
      await expect(news(page).locator("b")).toHaveText("Your answer was not saved.");
      await expect(news(page).locator("p span")).toHaveText("Old lamp: «sell it»");
    } else await expect(page.locator("#live")).toHaveText("It looks like a password or a code. I did not save it.");
    // Whoever writes in the search goes on, and the message waits in the item
    await page.keyboard.type("mp");
    await expect(find).toHaveValue("lamp");
    await page.locator('#rows [data-do="open:old-lamp"]').click();
    await expect(page.locator("#card-title")).toHaveText("Old lamp");
    await expect(page.locator(how === "abort" ? "#news .notice" : "#why .notice")).toBeVisible();
    await expect(page.locator("#free")).toHaveValue(text);
    // What is written goes with the answer that is tapped, so a password has to be taken out
    if (how === "continue") await page.locator("#free").fill("");
    await page.locator('[data-do="general:did"]').click();
    await expect(notice(page)).toContainText("Old lamp: I already did it");
    await expect(note(page)).toHaveText(SAVED);
    await expect(page.locator("#news .notice, #why .notice")).toHaveCount(0);
  });
}

test("an answer on its way is not given again when another one is given, or is lost", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  const { sent, codes } = await waiting(page), both = ["paid-plan", "old-lamp"];
  await first(page).click();
  await wiki.show("old-lamp", "Old lamp");
  await write(page, "sell it");
  await expect.poll(codes).toEqual(both);
  // Neither a tap nor a key answers the first one again
  await wiki.show("paid-plan", "Keep the paid plan or go back to the free one?");
  await page.locator('[data-do="answer:1"]').click();
  await page.keyboard.press("2");
  await wiki.show("old-lamp", "Old lamp");
  await sent[0].abort();
  await expect(news(page).locator("p span")).toHaveText("Paid plan: Cancel.");
  expect(codes()).toEqual(both);
  // The first one is lost, and the other one is still on its way
  await page.locator('[data-do="general:did"]').click();
  await sent[1].continue();
  await expect(notice(page)).toContainText("Old lamp: «sell it»");
  await expect(note(page)).toHaveText(SAVED);
  expect(codes()).toEqual(both);
});

test("doing it for me, and an item that is only an action, are copied for the conversation", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  const before = await wiki.tell("kept");
  await wiki.show("kitchen-colour", "Kitchen colour");
  await page.locator('[data-do="general:forMe"]').click();
  expect(await copied(page)).toBe("kitchen-colour: Do it for me");
  // What is written goes with it, as with any other answer
  await wiki.show("bike-brakes", "Bike brakes");
  await page.locator("#free").fill("Only the front ones");
  await page.locator('[data-do="general:forMe"]').click();
  await expect.poll(() => copied(page)).toBe("bike-brakes: Do it for me: Only the front ones");
  await expect.poll(() => page.evaluate('drafts.text("bike-brakes")')).toBe("");
  await wiki.show("action-permit", "Ask for the permit");
  await expect(page.locator("#card .label.asks")).toContainText("tap to copy, then paste in the conversation");
  await page.locator('[data-do="general:did"]').click();
  expect(await copied(page)).toBe("action-permit: I already did it");
  await expect(state(page)).toHaveText("");
  expect(await wiki.tell("kept")).toBe(before);
});

test("the answered ones say how many wait for an agent, and copy the request", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  await first(page).click();
  await expect(notice(page)).toContainText("Paid plan: Cancel.");
  await page.locator('[data-do="general:drop"]').click();
  await page.locator("#asked").fill("painted already");
  await page.locator(".panel form button").click();
  await expect(notice(page)).toContainText("Kitchen colour: No longer needed. «painted already»");
  await expect(page.locator("#live")).toHaveText(`Kitchen colour: No longer needed. «painted already» ${SAVED}`);
  await page.locator('[data-do="general:later"]').click();
  await page.locator(".days button").first().click();
  await expect(notice(page)).toContainText("Bike brakes: Leave until ");
  const tray = page.locator('.tray[data-tab="answered"]');
  await expect(tray).toContainText("For the next round of the agents: 2");
  await expect(tray.locator("li")).toHaveCount(3);
  await tray.locator('[data-do="request"]').click();
  await expect(tray.locator('[data-do="request"]')).toHaveText("Copied");
  const text = await copied(page);
  expect(text).toContain("python3 scripts/wiki_today.py --answers --ref origin/main");
  expect(text).toContain("They do not authorize paying, sending, deleting or publishing.");
  expect(text.split("\n").slice(1)).toEqual(["kitchen-colour: No longer needed. «painted already»", "paid-plan: Cancel."]);
  // What was answered on its own day is not called snoozed
  await expect(page.locator(".left-out")).toHaveText("Answered, but due now: 1");
  await expect(page.locator(".left-out")).not.toHaveClass(/hot/);
});

test("a request that was copied stays copied when the next list has the same answers in another order", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  const request = page.locator('.tray[data-tab="answered"] [data-do="request"]');
  await first(page).click();
  // The list read after the first answer has its item last
  await expect.poll(() => page.evaluate("S.data.items.at(-1).code")).toBe("paid-plan");
  let go = () => {};
  const held = new Promise<void>((done) => { go = done; });
  await page.route("**/today.json", async (route) => { await held; await route.continue(); });
  await page.locator('[data-do="general:drop"]').click();
  await page.locator("#asked").fill("painted already");
  await page.locator(".panel form button").click();
  await expect(notice(page)).toContainText("Kitchen colour: No longer needed.");
  await request.click();
  await expect(request).toHaveText("Copied");
  const text = await copied(page);
  expect(text).toContain("paid-plan: Cancel.");
  const read = page.waitForResponse("**/today.json");
  go();
  await read;
  await expect.poll(() => page.evaluate("S.items.findIndex((i) => i.code === 'paid-plan') < S.items.findIndex((i) => i.code === 'kitchen-colour')")).toBe(true);
  await expect(request).toHaveText("Copied");
  await request.click();
  expect(await copied(page)).toBe(text);
});

// The command in the request that the page copies
const command = async (page: Page) => {
  await page.locator('.tray[data-tab="answered"] [data-do="request"]').click();
  return /See them with: (.*?)\. They record/.exec(await copied(page))?.[1];
};

// What the service says of this command: the installed one says another, and an older one says nothing
const says = (page: Page, how_to_read?: string) => page.route(/\/answers(\.json)?$/, async (route) => {
  const response = await route.fetch();
  await route.fulfill(response.ok() ? { response, json: { ...(await response.json()), how_to_read } } : { response });
});

test("a service that does not say the command yet still gives a request that runs", async ({ page, wiki }) => {
  await says(page);
  await wiki.open();
  await first(page).click();
  await expect(note(page)).toHaveText(WAITING);
  expect(await command(page)).toBe("git fetch && python3 scripts/wiki_today.py --answers --ref origin/main");
});

test("answers that are turned off while the page is open leave the request that waits", async ({ page, wiki }) => {
  await says(page, "wiki today --answers --ref origin/main");
  await wiki.open();
  await first(page).click();
  await expect(note(page)).toHaveText(WAITING);
  await wiki.tell("off");
  await comeBack(page, async () => {
    await again(page).evaluateAll(([button]) => (button as HTMLElement | undefined)?.click());
    await expect(state(page)).toHaveText("Read only", { timeout: 1000 });
  });
  // The command is the one that the service said last: the files of the other form may not be in this wiki
  expect(await command(page)).toBe("git fetch && wiki today --answers --ref origin/main");
  // The page still goes on
  await wiki.show("garden-tools", "Garden tools");
  await expect(state(page)).toHaveText("Read only");
});

test("answers with the keyboard, and nothing takes the field away while it writes", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  await page.keyboard.press("1"); await page.keyboard.press("Enter");
  await expect(note(page)).toHaveText(SAVED);
  await expect(page.locator("#card-title")).toHaveText("Kitchen colour");
  await page.keyboard.press("z");
  await expect(note(page)).toHaveText("Undone. The item is back.");
  await page.keyboard.press("1"); await page.keyboard.press("Enter");
  await expect(note(page)).toHaveText(SAVED);
  const field = page.locator("#free");
  await field.focus();
  await page.keyboard.type("the lihter one");
  for (let left = 0; left < 8; left++) await page.keyboard.press("ArrowLeft");
  await field.evaluate((element) => { element.dataset.same = "yes"; });
  await wiki.tell("quiet", 0);
  await expect(note(page)).toHaveText(WAITING);
  await wiki.tell("network", false);
  await page.keyboard.type("g");
  await expect(field).toBeFocused();
  await expect(field).toHaveValue("the lighter one");
  await expect(field).toHaveAttribute("data-same", "yes");
  await give(page);
  await expect(page.locator("#card-title")).toHaveText("Bike brakes"); // while a card leaves, nothing takes a key
  await expect(news(page)).toContainText("The wiki did not answer.");
  await wiki.tell("network", true);
  // Tab reaches the way out of the problem, and Enter uses it
  await page.locator("#center h1").focus();
  for (let left = 0; left < 8 && !await page.locator('[data-do="retry"]').evaluate((element) => element === document.activeElement); left++) await page.keyboard.press("Shift+Tab");
  await expect(page.locator('[data-do="retry"]')).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(news(page)).toHaveCount(0);
  await expect(note(page)).toHaveText(WAITING);
});

test("a double tap answers one item", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await wiki.open();
  await first(page).dblclick();
  await expect(note(page)).toHaveText(SAVED);
  await expect(page.locator("#card-title")).toHaveText("Kitchen colour");
  await expect(state(page)).toHaveText("1 answer is not in the wiki yet");
});

for (const [language, locale, texts] of [
  ["es", "es-CO", { hint: "un toque lo registra en la wiki, con lo que escribas", saved: "Registrando en la wiki…",
    state: "1 respuesta todavía no está en la wiki", wiki: /^Registrado en la wiki a las? \d\d?:\d\d\. Para la próxima ronda de los agentes\.$/, undo: "Deshacer", did: "En la próxima ronda, los agentes buscan la prueba y lo cierran", drop: "En la próxima ronda, los agentes lo cierran, con tu motivo", undone: "Deshecho. El asunto volvió.",
    secret: "Parece una contraseña o un código. No lo guardé.", changed: "El asunto cambió. Tu respuesta no entró.", closed: "Solo lectura. Ábrela con el atajo de la Mesa." }],
  ["pt", "pt-BR", { hint: "um toque já registra na wiki, com o que você escrever", saved: "Registrando na wiki…",
    state: "1 resposta ainda não está na wiki", wiki: /^Registrado na wiki (?:às|à) \d\d?h(?:\d\d)?\. Para a próxima rodada dos agentes\.$/, undo: "Desfazer", did: "Na próxima rodada, os agentes conferem e fecham", drop: "Na próxima rodada, os agentes fecham, com o seu motivo", undone: "Desfeito. O item voltou.",
    secret: "Parece senha ou código. Não guardei.", changed: "O item mudou. Sua resposta não entrou.", closed: "Só leitura. Abra pelo atalho da Central." }]
] as const) {
  test.describe(language, () => {
    test.use({ language, locale });
    test("says the same in this language", async ({ page, wiki }) => {
      await wiki.open("");
      await expect(state(page)).toHaveText(texts.closed);
      await page.goto("about:blank");
      await wiki.tell("quiet", 60);
      await wiki.open();
      await expect(page.locator("#card .label.asks")).toContainText(texts.hint);
      await expect(page.locator('[data-do="general:did"] span')).toHaveText(texts.did);
      await expect(page.locator('[data-do="general:drop"] span')).toHaveText(texts.drop);
      await first(page).click();
      await expect(note(page)).toHaveText(texts.saved);
      await expect(state(page)).toHaveText(texts.state);
      await expect(undo(page)).toHaveText(texts.undo);
      await wiki.tell("quiet", 0);
      await expect(note(page)).toHaveText(texts.wiki);
      await undo(page).click();
      await expect(note(page)).toHaveText(texts.undone);
      await wiki.show("old-lamp", "Old lamp");
      await write(page, ["la clave", " = orquidea-4417"].join(""));
      await expect(page.locator("#why")).toHaveText(texts.secret);
      await wiki.tell("replace", "Sell it or give it away?", "A museum asks for it.");
      await arrived(page, wiki, "A museum");
      await write(page, "3");
      await expect(news(page).locator("b")).toHaveText(texts.changed);
    });
  });
}

for (const colorScheme of ["light", "dark"] as const) {
  test(`every state can be read and touched, ${colorScheme}`, async ({ page, wiki }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    const look = async (name: string) => {
      expect(await page.evaluate(faintText), name).toEqual([]);
      expect(await page.evaluate(() => Math.max(innerWidth, document.documentElement.scrollWidth)), name).toBe(page.viewportSize()!.width);
      const parts = await page.locator("#news *, #notice, #notice *, #why *, #request *, .lock").evaluateAll((all) => all.filter((element) => element.checkVisibility() && element.textContent!.trim()).map((element) => {
        const { width, height } = element.getBoundingClientRect(), button = element.matches("button");
        return { text: element.textContent, size: parseFloat(getComputedStyle(element).fontSize), small: button && Math.min(width, height) < 38, cut: element.scrollWidth > element.clientWidth + 1 && element.clientWidth > 0 };
      }));
      expect(parts.filter((part) => part.size < 13 || part.small || part.cut), name).toEqual([]);
    };
    await wiki.open("");
    await look("no session");
    await page.goto("about:blank");
    await wiki.tell("quiet", 60);
    await wiki.open();
    await first(page).click();
    await expect(note(page)).toHaveText(SAVED);
    await look("saved");
    await wiki.show("old-lamp", "Old lamp");
    await write(page, ["the pass", "word: orchid-4417"].join(""));
    await expect(page.locator("#why .notice")).toBeVisible();
    await look("password");
    await write(page, "give it to the school on the corner, with the shade and the two bulbs that never worked");
    await expect(note(page)).toHaveText(SAVED);
    await wiki.tell("replace", "Sell it or give it away?", "A museum asks for it.");
    await wiki.tell("quiet", 0);
    await expect(news(page)).toContainText("The item changed.");
    // The answer of the paid plan went in before the network goes away
    await expect(state(page)).toHaveText("1 answer is not in the wiki yet");
    await wiki.tell("network", false);
    await wiki.show("garden-tools", "Garden tools");
    await write(page, "lend them");
    await expect(news(page)).toHaveCount(2);
    await look("two reasons");
    await wiki.show("paid-plan", "Keep the paid plan or go back to the free one?");
    await expect(when(page)).toHaveText(WAITING);
    await look("answered item");
  });
}

test("a different wiki on this port cannot take the draft or an answer", async ({ page, wiki }) => {
  await wiki.open();
  const field = page.locator("#free");
  await field.fill("half written");
  const address = page.url(), posts: string[] = [];
  let sessions = 0;
  page.on("request", r => {
    if (r.method() === "POST") posts.push(r.method());
    if (r.headers()["x-desk-session"]) sessions++;
  });
  for (const path of ["today.json", "answers.json"]) {
    await page.route("**/" + path, async route => {
      const response = await route.fetch();
      await route.fulfill({ response, json: { ...await response.json(), repo_id: "another" } });
    });
    await page.evaluate("refresh.again()");
    await expect(page.locator("#top")).toContainText("Another wiki is responding.");
    if (path === "today.json") expect(sessions).toBe(0);
    await give(page);
    await expect(field).toHaveValue("half written");
    expect(page.url()).toBe(address);
    await page.unroute("**/" + path);
  }
  await tryAgain(page);
  expect(posts).toEqual([]);
  await expect(field).toHaveValue("half written");
  await give(page);
  await expect(notice(page)).toContainText("half written");
  expect(posts).toEqual(["POST"]);
});

test("a service that fails to name its wiki is not taken for another one, and the text stays", async ({ page, wiki }) => {
  await wiki.open();
  const field = page.locator("#free"), posts: string[] = [], shown: string[] = [];
  await field.fill("half written");
  page.on("request", r => { if (r.method() === "POST") posts.push(r.url()); });
  await page.exposeFunction("seen", (text: string) => { shown.push(text); });
  await page.evaluate(() => new MutationObserver(() => (window as any).seen(document.body.innerText)).observe(document.body, { childList: true, subtree: true, characterData: true }));
  await page.route("**/answers.json?identity", route => route.fulfill({ status: 503, json: { error: { message: "busy" } } }));
  await give(page);
  await expect(news(page)).toContainText("Your answer was not saved.");
  await expect(page.locator("#top")).toContainText("The local service is not answering.");
  await expect(news(page)).toContainText("half written");
  expect(posts).toEqual([]);
  expect(shown.filter(text => text.includes("Another wiki"))).toEqual([]);
  await page.unroute("**/answers.json?identity");
  await news(page).getByRole("button", { name: "Try again" }).click();
  await expect(notice(page)).toContainText("half written");
  expect(posts).toHaveLength(1);
});

test("with project areas an answer is recorded with a tap, stays in its card with what was written, and can be undone", async ({ page, wiki }) => {
  await wiki.tell("quiet", 60);
  await page.route("**/today.json", async route => {
    const reply = await route.fetch(), day = await reply.json();
    day.areas = [{id: "family", name:"Family"}];
    day.project_catalog = [{id:"home", name:"Home", area:"family", figure:"house"}];
    day.items.forEach((i: any) => { i.project_id = "home"; });
    await route.fulfill({json: day});
  });
  await page.goto(wiki.url + "#" + await wiki.tell("code"));
  const paid = page.locator(".p-now [data-do='pItem:paid-plan']"), done = page.locator("#done");
  await paid.click();
  // A digit only goes to the answer, and Enter in the field only makes a line
  await page.keyboard.press("1");
  await expect(first(page)).toBeFocused();
  await page.locator("#free").fill("but keep a copy");
  await page.locator("#free").press("Enter");
  await expect(done).toHaveCount(0);
  await page.locator("#free").press("Backspace");
  await first(page).click();
  await expect(done).toContainText("You answered");
  await expect(done).toContainText("Cancel. «but keep a copy»");
  await expect(done).toContainText("Recording in the wiki…");
  await expect(done).toBeFocused();
  await expect(page.locator("#card .answer")).toHaveCount(0);
  // The list behind the card is painted when the card closes
  await page.locator('[data-do="dismiss"]').click();
  await expect(paid).toHaveCount(0);
  // Seven list items and one action. Only the request we answered disappears.
  await expect(page.locator(".p-now h2").first()).toContainText("7 total");
  await page.evaluate(() => { location.hash = "#/item/paid-plan"; });
  await expect(done).toContainText("Cancel. «but keep a copy»");
  await page.keyboard.press("z");
  await expect(done).toHaveCount(0);
  await expect(page.locator("#free")).toHaveValue("but keep a copy");
  await expect(page.locator("#card-title")).toHaveText("Keep the paid plan or go back to the free one?");
  await page.keyboard.press("Escape"); await page.keyboard.press("Escape");
  await expect(paid).toBeVisible();
  await expect(page.locator(".p-now h2").first()).toContainText("8 total");
});

// The person replies to the conversation that asked, without recording a list answer.
const replyTest = test.extend({ conversations:true });
const replyId = "a".repeat(64);
async function agentRequest(page: Page, wiki: Wiki, signedIn = true, extra = 0) {
  const request = {
    code: null, project_id: "garden", project: "orchard", question: "Which trees should we plant?",
    link: "t3code://threads/local/orchard", blocks: "Garden", since: "2026-01-01T08:00:00Z",
    reply_to: "Orchard <north>", reply_id: replyId as string | undefined, delivery: undefined as string | undefined,
  };
  const feed = async (route: Route) => {
    const response = await route.fetch(), day = await response.json();
    day.areas = [{id: "nature", name: "Nature"}];
    day.project_catalog = [{id: "garden", name: "Garden", area: "nature", figure: "plant"}];
    day.needs_you = [request, {...request, link: "t3code://threads/local/pond", question: "Which flowers?", reply_to: "Pond", reply_id: "b".repeat(64)}];
    for (let i = 0; i < extra; i++) day.needs_you.push({...request, project: `bed-${i}`,
      link: `t3code://threads/local/bed-${i}`, question: `Which bed ${i}?`, reply_to: `Bed ${i}`, reply_id: String(i).repeat(64)});
    await route.fulfill({json: day});
  };
  await page.route("**/today.json", feed);
  await page.route("**/work.json", feed);
  await page.goto(wiki.url + (signedIn ? "#" + await wiki.tell("code") : ""));
  await page.locator('#nav [data-do="board:dates"]').click();
  const requests = page.locator(".p-deadlines [data-do^='pItem:@']");
  await requests.filter({hasText: request.question}).click();
  await expect(page.locator("#card-title")).toHaveText(request.question);
  return {request, requests, text: page.locator("#p-text"), review: page.locator('[data-do="replyReview"]'),
    send: page.locator("#p-send"), status: page.locator('.p-draft [role="status"]').first()};
}

replyTest("review a reply, edit it, then send it to its own conversation exactly once", async ({ page, wiki }) => {
  const {request, requests, text, review, send, status} = await agentRequest(page, wiki);
  const draft = "Plant <pear> trees.\nOne per row.";
  await expect(review).toBeDisabled();
  await text.fill("é".repeat(2001));
  await expect(review).toBeDisabled();
  await expect(page.locator("#p-limit")).toContainText("4,000");
  await text.fill("é".repeat(2000));
  await expect(review).toBeEnabled();
  await text.fill("First draft");
  await text.press("Enter");
  await review.dblclick();
  await expect(page.locator("#p-recipient")).toContainText(request.reply_to);
  expect(await page.locator("#p-dialog").evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  await expect(text).toHaveJSProperty("readOnly", true);
  await send.press("Enter");
  await page.getByRole("button", {name: "Edit", exact:true}).click();
  await expect(text).toHaveValue("First draft\n");
  await text.fill(draft);
  await text.press("Escape");
  await requests.filter({hasText: "Which flowers?"}).click();
  await expect(text).toHaveValue("");
  await page.keyboard.press("Escape");
  await requests.filter({hasText: request.question}).click();
  await expect(text).toHaveValue(draft);
  await review.click();
  await expect(page.locator("#p-destination a")).toHaveAttribute("href", request.link);
  expect(await wiki.tell("received")).toEqual([]);
  await send.dblclick();
  await expect(status).toContainText("T3 queued");
  await expect(send).toHaveCount(0);
  await expect(review).toHaveCount(0);
  await expect(text).toHaveValue(draft);
  expect(await wiki.tell("received")).toEqual([{reply_id: replyId, text: draft}]);
  expect(await wiki.tell("kept")).not.toContain("One per row");
  expect(await page.evaluate(() => JSON.stringify([location.href, localStorage, sessionStorage]))).not.toContain("One per row");
  await expect(page.locator("#p-destination a")).toHaveAttribute("href", request.link);
  request.reply_id = undefined;
  request.delivery = "queued";
  await page.reload();
  await expect(status).toContainText("T3 queued");
  await expect(review).toHaveCount(0);
  await expect(page.locator(".p-draft summary")).toBeHidden();
});

replyTest("a lost receipt keeps the draft and blocks resending, even when revisiting the request", async ({ page, wiki }) => {
  const {request, text, review, send, status} = await agentRequest(page, wiki);
  await page.route("**/reply", async route => { await route.fetch(); await route.abort(); });
  await text.fill("Two apple trees");
  await review.click();
  await send.click();
  await expect(status).toContainText("Delivery unconfirmed");
  await expect(text).toHaveValue("Two apple trees");
  await expect(review).toHaveCount(0);
  await expect(send).toHaveCount(0);
  request.reply_id = undefined;
  request.delivery = "uncertain";
  await page.reload();
  await expect(status).toContainText("Delivery unconfirmed");
  await expect(review).toHaveCount(0);
  await expect(send).toHaveCount(0);
  await expect(page.locator("#p-destination a")).toHaveAttribute("href", request.link);
  await expect(page.locator(".p-draft summary")).toBeHidden();
  await expect(page.locator("#p-text")).toHaveCount(0);
  expect(await wiki.tell("received")).toHaveLength(1);
});

replyTest("a refreshed day cannot redirect a reviewed reply or discard the draft", async ({ page, wiki }) => {
  const {request, text, review, send, status} = await agentRequest(page, wiki);
  await text.fill("Two apple trees");
  await review.click();
  await expect(send).toBeVisible();
  request.reply_id = "c".repeat(64);
  await page.evaluate("refresh.again()");
  await expect(status).toContainText("The request changed");
  await expect(text).toHaveValue("Two apple trees");
  await expect(review).toHaveCount(0);
  await expect(send).toHaveCount(0);
  expect(await wiki.tell("received")).toEqual([]);
});

replyTest("signed out, an agent request still offers just a draft, a link and a copy", async ({ page, wiki }) => {
  const {request, text, review, send} = await agentRequest(page, wiki, false);
  await text.fill("Try apples");
  await expect(review).toHaveCount(0);
  await expect(send).toHaveCount(0);
  await expect(page.locator("#p-destination a")).toHaveAttribute("href", request.link);
  await page.locator(".p-draft summary").click();
  await expect(page.locator('[data-do="copyDraft"]')).toBeVisible();
  expect(await wiki.tell("received")).toEqual([]);
});

replyTest("a refused private reply remains editable, with an explicit new review after corrections", async ({ page, wiki }) => {
  const {text, review, send, status} = await agentRequest(page, wiki);
  const refuse = (code: string) => page.route("**/reply", route => route.fulfill({status: 400, json: {error:{code}}}), {times:1});
  await refuse("secret");
  await text.fill("First idea");
  await review.click();
  await send.click();
  await expect(status).toContainText("Remove any passwords");
  await expect(page.locator(".p-draft summary")).toBeHidden();
  await expect(review).toBeDisabled();
  await expect(text).toHaveValue("First idea");
  await text.fill("Second idea");
  await expect(page.locator(".p-draft summary")).toBeVisible();
  await refuse("unavailable");
  await review.click();
  await send.click();
  await expect(status).toContainText("T3 is unavailable");
  await expect(text).toHaveValue("Second idea");
  await text.fill("Pears");
  await expect(page.locator(".p-draft")).not.toContainText("unavailable");
  await review.click();
  expect(await wiki.tell("received")).toEqual([]);
  await send.click();
  await expect(status).toContainText("T3 queued");
  expect(await wiki.tell("received")).toEqual([{reply_id: replyId, text: "Pears"}]);
});

replyTest("an in-flight reply never switches conversations or reports against another request", async ({ page, wiki }) => {
  const {request, requests, text, review, send, status} = await agentRequest(page, wiki);
  let finish!: () => void;
  const held = new Promise<void>(done => { finish = done; });
  await page.route("**/reply", async route => { await held; await route.continue(); });
  await text.fill("Plant two pear trees");
  await review.click();
  await send.click();
  await expect(status).toContainText("Sending to T3");
  await page.keyboard.press("Escape");
  await requests.filter({hasText: "Which flowers?"}).click();
  await text.fill("Lilies");
  finish();
  await expect.poll(() => wiki.tell("received")).toHaveLength(1);
  await expect(text).toHaveValue("Lilies");
  await expect(review).toBeEnabled();
  await page.keyboard.press("Escape");
  await expect(requests.filter({hasText: request.question})).toHaveCount(0);
  await page.locator('#nav [data-do="board:projects"]').click();
  await page.locator(".p-inbox button").filter({hasText: request.question}).click();
  await expect(status).toContainText("T3 queued");
  await expect(text).toHaveValue("Plant two pear trees");
  await expect(review).toHaveCount(0);
});

replyTest("the project home opens a reply and shows delivery without a second send", async ({page, wiki}) => {
  const {request, text, review, send} = await agentRequest(page, wiki);
  await page.keyboard.press("Escape");
  await page.locator('#nav [data-do="board:projects"]').click();
  const row = page.locator(".p-inbox button").filter({hasText:request.question});
  await expect(row).toContainText(request.reply_to);
  await expect(row).toContainText("Reply");
  await row.focus();
  await page.keyboard.press("Enter");
  await text.fill("Use the west bed.");
  await review.click();
  await send.click();
  await expect(page.locator("#p-result")).toContainText("T3 queued");
  await page.keyboard.press("Escape");
  await expect(row).toContainText("Sent");
  await expect(page.locator(".p-inbox .p-request").first()).toContainText("Which flowers?");
  await row.click();
  await expect(review).toHaveCount(0);
  expect(await wiki.tell("received")).toEqual([{reply_id: replyId, text:"Use the west bed."}]);
  await page.keyboard.press("Escape");
  const work = page.locator('#nav [data-do="view:work"]');
  await work.click();
  await expect(work).toHaveAttribute("aria-current", "page");
  await page.locator('#nav [data-do="board:projects"]').click();
  await expect(row).toContainText("Sent");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

replyTest("when a delivered reply moves under See all its summary keeps the keyboard focus", async ({page, wiki}) => {
  const {request, text, review, send} = await agentRequest(page, wiki, true, 3);
  await page.keyboard.press("Escape");
  await page.locator('#nav [data-do="board:projects"]').click();
  const row = page.locator(".p-inbox button").filter({hasText: request.question});
  await row.focus();
  await page.keyboard.press("Enter");
  await text.fill("Use the west bed.");
  await review.click();
  await send.click();
  await expect(page.locator("#p-result")).toContainText("T3 queued");
  await page.keyboard.press("Escape");
  const summary = page.locator(".p-inbox summary");
  await expect(summary).toBeFocused();
  await expect(summary).toBeInViewport();
  await page.keyboard.press("Enter");
  await expect(row).toBeVisible();
  await expect(row).toContainText("Sent");
  expect(await wiki.tell("received")).toHaveLength(1);
});

replyTest("a late receipt moves focus to See all if the owner has already closed the dialog", async ({page, wiki}) => {
  const {request, text, review, send, status} = await agentRequest(page, wiki, true, 3);
  await page.keyboard.press("Escape");
  await page.locator('#nav [data-do="board:projects"]').click();
  const row = page.locator(".p-inbox button").filter({hasText: request.question});
  let finish!: () => void;
  const held = new Promise<void>(done => { finish = done; });
  await page.route("**/reply", async route => { await held; await route.continue(); });
  await row.focus();
  await page.keyboard.press("Enter");
  await text.fill("Use the east bed.");
  await review.click();
  await send.click();
  await expect(status).toContainText("Sending to T3");
  await page.keyboard.press("Escape");
  await expect(row).toBeFocused();
  finish();
  await expect(row).toContainText("Sent");
  const summary = page.locator(".p-inbox summary");
  await expect(summary).toBeFocused();
  await expect(summary).toBeInViewport();
  await page.keyboard.press("Enter");
  await expect(row).toBeVisible();
  expect(await wiki.tell("received")).toHaveLength(1);
});

test("a changed item keeps the dismissal reason and asks to be read again", async ({page,wiki}) => {
  let changed = false;
  await page.route("**/today.json", async route => {
    const reply = await route.fetch(), day = await reply.json();
    day.areas = [{id:"family",name:"Family"}];
    day.project_catalog = [{id:"home",name:"Home",area:"family",figure:"house"}];
    day.items.forEach((i: any) => {i.project_id = "home"; if (changed) i.mark = "changed";});
    await route.fulfill({json: day});
  });
  await page.goto(wiki.url + "#" + await wiki.tell("code"));
  await page.locator(".p-now [data-do='pItem:paid-plan']").click();
  await page.locator('[data-do="general:drop"]').click();
  const field = page.locator("#asked");
  await field.fill("Already replaced");
  await page.route("**/answers.json", async route => {
    const reply = await route.fetch();
    await route.fulfill({json:{...await reply.json(), session:false}});
  });
  await page.evaluate("refresh.again()");
  await expect(field).toHaveCount(0);
  await page.unroute("**/answers.json");
  await page.evaluate("refresh.again()");
  await expect(field).toHaveValue("Already replaced");
changed=true;
  await page.evaluate("refresh.again()");
  await expect(field).toHaveCount(0);
  await expect(page.locator("#card")).toContainText("The question changed after you read it.");
  await page.getByRole("button", { name: "I read it" }).click();
  await expect(page.locator("#free")).toHaveValue("Already replaced");
  await page.locator('[data-do="general:drop"]').click();
  await expect(field).toHaveValue("Already replaced");
  expect(await wiki.tell("kept")).not.toContain("**Answered:**");
});
