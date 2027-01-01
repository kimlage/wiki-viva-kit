import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { expect, test as base, type Page } from "@playwright/test";
import { faintText } from "./faint-text";

const DESK = fileURLToPath(new URL("../../../apps/wiki-desk/", import.meta.url));
const COMMAND = fileURLToPath(new URL("../../../scripts/wiki_desk.py", import.meta.url));
const EXAMPLE = JSON.parse(readFileSync(join(DESK, "example/today.json"), "utf8"));
const NOW = "2026-03-18T07:12:00-03:00";

type Day = typeof EXAMPLE;
type Open = (address?: string, change?: (day: Day) => void, now?: string) => Promise<Page>;

const item = (code: string) => EXAMPLE.items.find((each: { code: string }) => each.code === code);
// The hours in the example are still ahead at the hour of the example, and until then the title leads.
const headline = (code: string): string => item(code).due.time ? item(code).title : item(code).question;
const copied = (page: Page) => page.evaluate(() => navigator.clipboard.readText());
const show = async (page: Page, code: string) => {
  await page.goto(`/#/item/${code}`);
  await expect(page.locator("#card-title")).toHaveText(headline(code));
};
const isPhone = (page: Page) => page.viewportSize()!.width <= 640;
const isWide = (page: Page) => page.viewportSize()!.width >= 1100;
// The queue of a wide window is narrower under 1340 pixels.
const widths = (page: Page) => isWide(page) ? [1440, 1280, 1100] : [page.viewportSize()!.width];
const find = (day: Day, code: string) => day.items.find((each: { code: string }) => each.code === code);
// The page is left open until another moment, when its person comes back to it. The service may have another reading by then.
const comeBack = async (page: Page, now: string, change?: (day: Day) => void) => {
  if (change) {
    const day = structuredClone(EXAMPLE);
    change(day);
    await page.route("**/today.json", (route) => route.fulfill({ json: day }));
  }
  await page.clock.setFixedTime(new Date(now));
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange", { bubbles: true })));
};
const nextMorning = (day: Day) => Object.assign(day, { now: "2026-03-19T07:00:00-03:00", today: "2026-03-19", today_label: "Thursday, March 19" });

// Opens the desk at the hour of the example, with the example or a changed copy of it. A test fails
// if the page breaks, if its own policy refuses something or if it asks for anything elsewhere.
const test = base.extend<{ desk: Open }>({
  desk: async ({ page, baseURL }, use) => {
    const problems: string[] = [];
    page.on("pageerror", (error) => problems.push(error.message));
    page.on("console", (message) => message.type() === "error" && problems.push(message.text()));
    page.on("request", (request) => {
      if (!request.url().startsWith(baseURL!) && !/^(?:data|file):/.test(request.url())) problems.push(request.url());
    });
    await use(async (address = "/", change, now = NOW) => {
      await page.clock.setFixedTime(new Date(now));
      if (change) {
        const day = structuredClone(EXAMPLE);
        change(day);
        await page.route("**/today.json", (route) => route.fulfill({ json: day }));
      }
      await page.goto(address);
      await expect(page.locator("#card, #receipt, #view").first()).toBeVisible();
      return page;
    });
    expect(problems).toEqual([]);
  }
});

test("opens on the first item, says that it only reads and dates the content", async ({ desk }) => {
  const page = await desk();
  await expect(page).toHaveTitle("Desk · Wednesday, March 18");
  await expect(page.locator("#card-title")).toHaveText(item("kiln-inspection").question);
  await expect(page.locator("#date .lock")).toHaveText("Read only");
  await expect(page.locator("#date .lock")).toBeInViewport();
  await expect(page.locator("#content-date")).toHaveText("Request list from today");
  await expect(page.locator("#content-date")).toBeInViewport();
  await expect(page.locator("#content-date")).not.toHaveClass(/old/);
  await expect(page.locator(".stop")).toHaveCount(7);
  await expect(page.locator('.stop[aria-current="step"]')).toHaveAttribute("aria-label", "Book the kiln inspection. Was due on Monday, March 16");
  await expect(page.locator("#card")).toContainText(item("kiln-inspection").why);
  await expect(page.locator("#card")).toContainText(item("kiln-inspection").recommendation);
  await expect(page.locator("#card [data-do^='answer:']")).toHaveCount(3);
  await expect(page.locator("#card [data-main]").first()).toHaveAttribute("href", "https://example.org/inspections");
  if (isPhone(page)) await page.locator("#card .checked summary").click();
  await expect(page.locator(".checked li")).toHaveCount(3);
  await expect(page.locator(".checked li").first()).toBeVisible();
});

test("nothing is wider than the window", async ({ desk }) => {
  const page = await desk("/", (day) => {
    find(day, "storage-key").title = "Renew the storage key, tell the neighbours of the studio and then ask for the two copies that never came back";
  });
  for (const width of widths(page)) for (const address of ["", "all", "work", "sources", "item/photo-rights", "item/winter-coats", "item/garden-permit", "item/archive-shelves", "item/lease-renewal", "item/van-insurance"]) {
    await page.setViewportSize({ ...page.viewportSize()!, width });
    await page.goto(`/#/${address}`);
    for (const summary of await page.locator("#card summary").all()) await summary.click();
    // A phone zooms out to fit a page that is too wide, so its own inner width is no measure.
    const outside = await page.evaluate((width) => [...document.querySelectorAll("body *")]
      .filter((element) => element.checkVisibility() && !element.closest(".chips, .sr, .skip, canvas, svg"))
      .filter((element) => { const box = element.getBoundingClientRect(); return box.right > width + 1 || box.left < -11; })
      .map((element) => `${element.tagName}.${element.className}`), width);
    expect(outside, address).toEqual([]);
    expect(await page.evaluate(() => Math.max(innerWidth, document.documentElement.scrollWidth)), address).toBe(width);
  }
});

test("a tapped answer is copied and marked on this device, and the mark can be removed", async ({ desk }) => {
  const page = await desk();
  const stop = page.locator('.stop[data-do="go:kiln-inspection"]');
  await page.locator('[data-do="answer:0"]').click();
  expect(await copied(page)).toBe("kiln-inspection: Book tomorrow");
  await expect(page.locator("#notice")).toContainText("kiln-inspection: Book tomorrow");
  await expect(page.locator("#notice")).toContainText("Copied. Now paste it in the conversation.");
  await expect(page.locator("#card-title")).toHaveText(headline("storage-key"));
  await expect(stop).toHaveAttribute("aria-label", "Book the kiln inspection. Was due on Monday, March 16 · copied 07:12");
  // The mark never takes the place of the deadline.
  if (!isPhone(page)) await expect(stop.locator(".when").first()).toHaveText(isWide(page) ? "Was due on Monday, March 16" : "Was due Mar 16");
  if (isWide(page)) await expect(stop.locator(".copied")).toHaveText("copied 07:12");
  await page.reload();
  await expect(stop).toHaveClass(/marked/);
  await stop.click();
  await expect(page.locator("#card .say").first()).toContainText("«Book tomorrow», copied 07:12. It counts once you paste it in the conversation.");
  await page.locator('[data-do="unmark:kiln-inspection"]').click();
  await expect(stop).not.toHaveClass(/marked/);
  expect(await page.evaluate(() => Object.values(localStorage))).toEqual(["{}"]);
});

test("an item that comes back with another deadline is open again, and is not taken for a copied one", async ({ desk }) => {
  const later = "2026-03-19T07:02:00-03:00", page = await desk("/#/item/storage-key"), stop = page.locator('.stop[data-do="go:storage-key"]');
  await page.locator('[data-do="general:later"]').click();
  await page.locator(".days button").first().click();
  expect(await copied(page)).toBe("storage-key: Leave until Thursday, 2026-03-19");
  await page.locator('.stop[data-do="go:garden-permit"]').click();
  await page.locator('[data-do="answer:0"]').click();
  await expect(page.locator(".stop.marked")).toHaveCount(2);
  // Overnight the wiki took the first answer, and the second is still only on this device.
  await comeBack(page, later, (day) => {
    nextMorning(day);
    day.front = ["storage-key", ...day.front.filter((code: string) => code !== "storage-key" && code !== "kiln-inspection")];
    Object.assign(find(day, "storage-key").due, { date: "2026-03-19", time: "18:03", label: "today, 18:03", bucket: "today" });
    Object.assign(find(day, "garden-permit").due, { label: "was due yesterday", bucket: "overdue" });
  });
  await expect(page.locator(".stop.marked")).toHaveCount(1);
  await expect(stop).toHaveAttribute("aria-label", "Renew the storage key. Today, 18:03");
  await expect(page.locator('.stop[data-do="go:garden-permit"]')).toHaveAttribute("aria-label", /^Send the greenhouse permit form\. Was due yesterday · copied Mar 18, 07:12$/);
  if (!isPhone(page)) for (const code of ["storage-key", "garden-permit"]) {
    await expect(page.locator(`.stop[data-do="go:${code}"] .when`).first()).toHaveClass(/hot/);
    await expect(page.locator(`.stop[data-do="go:${code}"] .when`).first()).toHaveText(code === "storage-key" ? /Today, 18:03/i : /Was due/);
  }
  await page.goto("/");
  await expect(page.locator("#card-title")).toHaveText("Renew the storage key");
  await expect(page.locator("#card .say")).toHaveCount(0);
});

test("a copied item that only the wiki put aside until today is open again", async ({ desk }) => {
  const page = await desk("/#/item/photo-rights"), stop = page.locator('.stop[data-do="go:photo-rights"]');
  await page.locator('[data-do="general:later"]').click();
  await page.locator(".days button").first().click();
  await expect(stop).toHaveClass(/marked/);
  await comeBack(page, "2026-03-19T07:02:00-03:00", (day) => { nextMorning(day); find(day, "photo-rights").snoozed_until = "2026-03-19"; });
  await expect(stop).not.toHaveClass(/marked/);
});

test("a copied answer that is already in the wiki leaves no mark when the item comes back", async ({ desk }) => {
  const page = await desk("/#/item/storage-key"), stop = page.locator('.stop[data-do="go:storage-key"]');
  await page.locator('[data-do="general:forMe"]').click();
  await expect(stop).toHaveClass(/marked/);
  await comeBack(page, "2026-03-19T07:02:00-03:00", (day) => {
    nextMorning(day);
    find(day, "storage-key").history = [
      { kind: "answered", label: "Do it for me", day: null, time: null, text: "", at: "2026-03-18T07:12", links: [], pending: false },
      { kind: "handled", label: "", day: null, time: null, text: "The form is filled in; the payment is yours", at: "2026-03-18", links: [], pending: false },
    ];
  });
  await expect(stop).not.toHaveClass(/marked/);
  await page.goto("/#/item/storage-key");
  await expect(page.locator("#card")).toContainText("the payment is yours");
});

test("the day turns with a question open, and what is being written stays", async ({ desk }) => {
  const page = await desk("/", () => undefined), asked = page.locator("#asked"), tomorrow = page.locator(".days button").first(), night = "2026-03-18T22:10:00-03:00";
  let readings = 0;
  page.on("request", (request) => { readings += Number(request.url().endsWith("/today.json")); });
  await comeBack(page, night);
  await page.locator('[data-do="general:later"]').click();
  await expect(tomorrow).toHaveText(/^Tomorrow/);
  await expect(tomorrow).toHaveAttribute("data-do", "day:2026-03-19");
  readings = 0;
  await comeBack(page, "2026-03-19T07:13:00-03:00");
  await expect(page.locator("#date b")).toHaveText("Thursday, March 19");
  await expect(page.locator(".queue-head p")).toHaveText(/^4 overdue2 today/);
  await expect(page.locator(".panel h3")).toHaveText("Leave until: which day?");
  await expect(tomorrow).toHaveText(/^Tomorrow/);
  await expect(asked).toHaveAttribute("min", "2026-03-19");
  expect(readings).toBe(1);
  // Half a date is kept too.
  await asked.focus();
  await page.keyboard.type("0402");
  const half = () => asked.evaluate((element: HTMLInputElement) => element.validity.badInput);
  expect(await half()).toBe(true);
  await comeBack(page, "2026-03-20T07:13:00-03:00");
  await expect(tomorrow).toHaveAttribute("data-do", "day:2026-03-21");
  expect(await half()).toBe(true);
  await expect(asked).toBeFocused();
  await tomorrow.click();
  expect(await copied(page)).toBe("kiln-inspection: Leave until Saturday, 2026-03-21");

  // Words half written, with the cursor in the middle, and an agent that rewrote the card meanwhile.
  await show(page, "garden-permit");
  await page.locator('[data-do="answer:3"]').click();
  await asked.fill("Only the night");
  await asked.evaluate((element: HTMLTextAreaElement) => element.setSelectionRange(9, 9));
  await comeBack(page, "2026-03-21T07:13:00-03:00", (day) => {
    Object.assign(day, { now: "2026-03-21T07:13:00-03:00", today: "2026-03-21", today_label: "Saturday, March 21" });
    Object.assign(find(day, "garden-permit"), { why: "The office opens at nine.", answers: [] });
  });
  await expect(page.locator("#date b")).toHaveText("Saturday, March 21");
  await expect(page.locator("#card .why")).toContainText("The office opens at nine.");
  await expect(page.locator(".panel h3")).toHaveText("Change the text: what do you want to say?");
  await expect(asked).toBeFocused();
  await page.keyboard.type("first ");
  await expect(asked).toHaveValue("Only the first night");
  // The item itself leaves the list: the question stays until the person is done with it.
  await comeBack(page, "2026-03-21T07:15:00-03:00", (day) => {
    Object.assign(day, { now: "2026-03-21T07:15:00-03:00", today: "2026-03-21", today_label: "Saturday, March 21" });
    for (const list of ["items", "front"]) day[list] = day[list].filter((each: { code: string } | string) => each !== "garden-permit" && (each as { code: string }).code !== "garden-permit");
  });
  await expect(asked).toHaveValue("Only the first night");
  await page.locator(".panel .cta").click();
  await expect(page.locator(".panel, .fly")).toHaveCount(0);
  expect(await copied(page)).toBe("garden-permit: Change the text: Only the first night");
  await comeBack(page, "2026-03-21T07:15:30-03:00");
  await expect(page.locator('.stop[data-do="go:garden-permit"]')).toHaveCount(0);
});

test("no date of the queue covers the title above it", async ({ desk }) => {
  const page = await desk("/", (day) => day.front.forEach((code: string, n: number) => {
    const each = find(day, code);
    each.title = `${each.title}, then tell the group about the change of plans`;
    if (n < 6) Object.assign(each.due, { date: "2026-03-11", time: "17:30", label: "was due on Wednesday, March 11, 17:30", bucket: "overdue" });
  }));
  test.skip(isPhone(page), "the phone shows the queue as dots");
  await page.locator('.stop[data-do="go:garden-permit"]').click();
  await page.locator('[data-do="answer:0"]').click();
  for (const width of widths(page)) {
    await page.setViewportSize({ width, height: 900 });
    const covered = await page.locator(".stop").evaluateAll((stops) => stops.slice(1).map((stop, n) =>
      Math.round(stops[n].querySelector(".words")!.getBoundingClientRect().bottom - stop.getBoundingClientRect().top)).filter((over) => over > 0));
    expect(covered, String(width)).toEqual([]);
  }
});

test("an answer that needs a day, an hour or words asks for them before copying", async ({ desk }) => {
  const page = await desk();
  await page.locator('[data-do="answer:2"]').click();
  await expect(page.locator(".panel h3")).toHaveText("Another day: which day?");
  await page.locator(".days button").first().click();
  expect(await copied(page)).toBe("kiln-inspection: Another day, Thursday, 2026-03-19");

  await show(page, "dentist-slot");
  await page.locator('[data-do="answer:1"]').click();
  await page.locator("#asked").fill("09:15");
  await page.locator(".panel .cta").click();
  expect(await copied(page)).toBe("dentist-slot: Another time, 09:15");

  await show(page, "garden-permit");
  await page.locator('[data-do="answer:3"]').click();
  await page.locator("#asked").fill("Only the\n  first night");
  await page.locator(".panel .cta").click();
  expect(await copied(page)).toBe("garden-permit: Change the text: Only the first night");
});

test("moving on while an answer is still being copied breaks nothing", async ({ desk, page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await desk();
  await page.evaluate(() => {
    document.querySelector<HTMLElement>('[data-do="answer:0"]')!.click();
    location.hash = "#/item/garden-permit";
  });
  await expect(page.locator('.stop[data-do="go:kiln-inspection"]')).toHaveClass(/marked/);
  await page.waitForTimeout(400);
  await expect(page.locator("#card-title")).toHaveText(item("garden-permit").question);
  await expect(page.locator(".fly")).toHaveCount(0);
  await show(page, "dentist-slot");
  await page.locator('[data-do="answer:0"]').click();
  await expect(page.locator(".stop.marked")).toHaveCount(2);
});

test("a double click or a held key answers one item, not the next one too", async ({ desk, page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await desk();
  const first = page.locator('[data-do="answer:0"]'), marked = page.locator(".stop.marked");
  await first.dblclick();
  await expect(page.locator("#card-title")).toHaveText(headline("storage-key"));
  // A slower second click falls on the item that has just arrived.
  await first.dispatchEvent("click", { detail: 2 });
  await page.waitForTimeout(400);
  await expect(marked).toHaveCount(1);
  for (let n = 0; n < 15; n++) { await page.keyboard.down("1"); await page.waitForTimeout(40); }
  await page.keyboard.up("1");
  await expect(page.locator("#card-title")).toHaveText(item("garden-permit").question);
  await expect(marked).toHaveCount(2);
});

test("four general answers and free words serve any item", async ({ desk }) => {
  const page = await desk("/#/item/storage-key");
  await page.locator('[data-do="general:later"]').click();
  await page.locator("#asked").fill("2026-04-02");
  await page.locator(".panel .cta").click();
  expect(await copied(page)).toBe("storage-key: Leave until Thursday, 2026-04-02");

  await show(page, "photo-rights");
  await page.locator('[data-do="general:drop"]').click();
  await page.locator(".panel .cta").click();
  expect(await copied(page)).toBe("photo-rights: No longer needed");

  await show(page, "glaze-delivery");
  await page.locator("#free").fill("Ask for the tracking number");
  await page.locator("#free").press("Enter");
  expect(await copied(page)).toBe("glaze-delivery: Ask for the tracking number");

  await show(page, "van-insurance");
  // It is copied to paste for the agent, and so it is said to the agent
  await expect(page.locator('[data-do="general:did"] span')).toHaveText("Look for the proof and close it");
  await expect(page.locator('[data-do="general:drop"] span')).toHaveText("Close it, with the reason");
  await page.locator('[data-do="general:did"]').click();
  expect(await copied(page)).toBe("van-insurance: I already did it");
});

test("the end of the queue sums up what was copied and what is still open", async ({ desk }) => {
  const page = await desk("/", (day) => {
    day.front = ["kiln-inspection", "storage-key"];
    day.left_out_due = ["garden-permit", "glaze-delivery"];
  });
  await page.locator('[data-do="answer:0"]').click();
  await expect(page.locator("#card-title")).toHaveText(headline("storage-key"));
  await page.locator('[data-do="answer:1"]').click();
  await expect(page.locator("#receipt h1")).toHaveText("You copied 2 answers");
  await expect(page.locator("#receipt")).toContainText("Until then the 20 open items stay as they are");
  await page.locator('#receipt [data-do="together"]').click();
  expect(await copied(page)).toBe("kiln-inspection: Book tomorrow\nstorage-key: Let it expire");
  await page.locator('[data-do="more"]').click();
  await expect(page.locator("#card")).toBeVisible();
});

test("an item without a card shows its whole text and what is missing, with nothing made up", async ({ desk }) => {
  const page = await desk("/#/item/van-insurance");
  await expect(page.locator(".meta")).toContainText("Not ready yet");
  await expect(page.locator("#card .say")).toHaveText("Still missing: the question, why now, what I would do and the answers.");
  await expect(page.locator("#card .md p").first()).toContainText("The insurer asks for the current mileage");
  await expect(page.locator("#card .md p").last()).toContainText("The mileage was 41,200 at the last service.");
  await expect(page.locator("#card")).not.toContainText("I would:");
  await expect(page.locator("#card .answer")).toHaveCount(4);
  await show(page, "archive-shelves");
  await expect(page.locator("#card .say")).toHaveText("Still missing: what I would do and the answers.");
  await expect(page.locator("#card .label").first()).toHaveText("Why now · written Sunday, March 8");
});

test("until its hour an appointment says what it is, and only then asks how it went", async ({ desk }) => {
  const page = await desk("/#/item/dentist-slot"), { title, question } = item("dentist-slot");
  const heading = page.locator("#card-title"), below = page.locator("#card .ask"), row = page.locator('#rows [data-do="open:dentist-slot"]');
  const at = async (hour: string) => {
    await page.clock.setFixedTime(new Date(`2026-03-19T${hour}:00-03:00`));
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange", { bubbles: true })));
  };
  await expect(heading).toHaveText(title);
  await expect(below).toHaveText(question);
  await at("09:19");
  await expect(page.locator("#date b")).toHaveText("Thursday, March 19");
  await expect(heading).toHaveText(title);
  await page.locator("#free").fill("Two small fillings");
  await at("09:20");
  await expect(heading).toHaveText(question);
  await expect(below).toHaveCount(0);
  await expect(page.locator("#free")).toHaveValue("Two small fillings");
  await expect(page.locator("#free")).toBeFocused();

  await page.goto("/#/all");
  await expect(row.locator("b")).toHaveText(question);
  await page.clock.setFixedTime(new Date(NOW));
  await page.reload();
  await expect(row.locator("b")).toHaveText(title);
  await expect(row).toContainText(question);
  // A day without an hour changes nothing.
  await show(page, "garden-permit");
  await expect(below).toHaveCount(0);
});

test("the buttons go round the queue", async ({ desk }) => {
  const page = await desk(), title = page.locator("#card-title");
  const step = (by: number) => page.locator(`[data-do="step:${by}"]`).filter({ visible: true }).click();
  await step(1);
  await expect(title).toHaveText(headline("storage-key"));
  await step(-1);
  await step(-1);
  await expect(title).toHaveText(headline("photo-rights"));
});

test("the address of an item that left the list says so", async ({ desk }) => {
  const page = await desk("/#/item/closed-long-ago");
  await expect(page.locator("#notice")).toContainText("This item is no longer on the list");
  await expect(page.locator("#card-title")).toHaveText(headline("kiln-inspection"));
});

test("a mark made in one tab shows in the other, which keeps what was being written", async ({ desk, context }) => {
  const page = await desk(), other = await context.newPage();
  await other.clock.setFixedTime(new Date(NOW));
  await other.goto("/#/item/garden-permit");
  await other.locator("#free").fill("Ask about the tents");
  await page.locator('[data-do="answer:0"]').click();
  await expect(other.locator('.stop[data-do="go:kiln-inspection"]')).toHaveClass(/marked/);
  await expect(other.locator("#free")).toHaveValue("Ask about the tents");
});

test("a window that changes size keeps the item and what was being written", async ({ desk }) => {
  const page = await desk("/#/item/garden-permit");
  await page.locator("#free").fill("Ask about the tents");
  for (const width of [390, 800, 1440]) {
    await page.setViewportSize({ width, height: 800 });
    await expect(page.locator("#card-title")).toHaveText(headline("garden-permit"));
    await expect(page.locator("#free")).toHaveValue("Ask about the tents");
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
  }
});

test("everything open can be searched and filtered by date and by area", async ({ desk }) => {
  const page = await desk();
  const rows = page.locator("#rows .row"), titles = page.locator("#rows .row b");
  await page.locator(".see-all").click();
  await expect(rows).toHaveCount(EXAMPLE.items.length);
  await expect(page.locator("#count")).toHaveText(`${EXAMPLE.items.length} of ${EXAMPLE.items.length}`);
  await page.locator("#find").fill("CLÍNIC");
  const clinic = EXAMPLE.items.filter((each: Record<string, string>) =>
    [each.title, each.question, each.why, each.text, each.code, each.context_label, each.waiting_on].join(" ").toLowerCase().includes("clinic"));
  expect(clinic.length).toBeGreaterThan(1);
  await expect(rows).toHaveCount(clinic.length);
  await expect(page.locator("#find")).toBeFocused();
  await page.locator("#find").fill("nothing like this");
  await expect(page.locator("#rows")).toContainText("Nothing with this filter.");
  await page.locator('#rows [data-do="all:all"]').click();
  await page.locator('[data-do="band:withOthers"]').click();
  await expect(rows).toHaveCount(4);
  await page.locator('[data-do="band:all"]').click();
  await page.locator('[data-do="area:health"]').click();
  await expect(titles).toHaveText([headline("dentist-slot"), item("lab-results").question]);
  await titles.first().click();
  await expect(page.locator("#card-title")).toHaveText(headline("dentist-slot"));
  await page.locator(".bar .back").click();
  await expect(rows).toHaveCount(2);
  await page.goBack();
  await expect(page.locator("#card-title")).toHaveText(headline("dentist-slot"));
});

test("many areas do not push the list down", async ({ desk }) => {
  const page = await desk("/#/all", (day) => day.items.forEach((each: Record<string, string>, n: number) => {
    each.context = `area-${n % 13}`; each.context_label = `Area ${n % 13}`;
  }));
  const areas = page.locator('[data-do^="area:"]');
  await expect(areas).toHaveCount(8);
  await page.getByRole("button", { name: "5 more" }).click();
  await expect(areas).toHaveCount(13);
  await expect(page.getByRole("button", { name: "Show fewer" })).toBeFocused();
});

test("what is with others, snoozed or resolved has its place", async ({ desk }) => {
  const page = await desk();
  for (const [name, title] of [["withOthers", "Pedal & Co"], ["snoozed", item("podcast-cut").title], ["resolved", EXAMPLE.resolved[0].title]]) {
    if (isWide(page)) await page.locator(`.tray:visible [data-do="tab:${name}"]`).click();
    await expect(page.locator(`.tray[data-tab="${name}"]`)).toContainText(title);
    await expect(page.locator(`.tray[data-tab="${name}"]`)).toBeVisible();
  }
  await expect(page.locator('.tray[data-tab="resolved"]')).toContainText("Yesterday. Bought. Receipt");
  // A day of the week keeps its capital in English, also in the middle of a line.
  await expect(page.locator('.tray[data-tab="withOthers"]')).toContainText("Bike brake parts, Thursday, March 26");
  await show(page, "podcast-cut");
  await expect(page.locator("#card .say").first()).toContainText("Comes back");
});

test("an answer that the wiki has is in its item, which returns on its day", async ({ desk }) => {
  const page = await desk("/#/item/photo-rights"), said = page.locator("#card .say");
  // An item that was handled is back, with what was said and what was done, and nothing new to press.
  await expect(said).toHaveCount(2);
  await expect(said.first()).toHaveText("Answered: «ask the photographer first» Monday, March 16, 18:05");
  await expect(said.last()).toContainText("Handled: She agrees, and proposed the line in the question. reply");
  await expect(said.last()).toContainText("yesterday, 15:20");
  await expect(said.last().getByRole("link")).toHaveAttribute("href", "https://example.org/mail/photographer");
  await expect(said.getByRole("button")).toHaveCount(0);
  await expect(page.locator('.stop[data-do="go:photo-rights"]')).toBeVisible();

  await show(page, "museum-visit");
  await expect(said.first()).toHaveText("Answered: Morning. «only if the guide is free» yesterday, 21:40 · for the next round of the agents");
  await expect(said.last()).toHaveText("Comes back Friday, March 27");
  await show(page, "winter-coats");
  await expect(said.first()).toHaveText("Answered: Leave until. Monday, April 6 yesterday, 21:42");
  await expect(said.last()).toHaveText("Comes back Monday, April 6 · after the deadline");
  await expect(page.locator('.stop[data-do="go:winter-coats"], .dots [data-do="go:winter-coats"]')).toHaveCount(0);
});

test("what was answered has its place, with how many wait for an agent", async ({ desk }) => {
  const page = await desk("/", (day) => {
    // Answered, and back in front because its day came before any agent.
    const back = day.items.find((each: { code: string }) => each.code === "garden-permit");
    back.history = [{ kind: "answered", label: "Close at six", day: null, time: null, text: "", at: "2026-03-16T09:00", links: [], pending: true }];
    day.to_handle.unshift("garden-permit");
  });
  const tray = page.locator('.tray[data-tab="answered"]');
  if (isWide(page)) await page.locator('.tray:visible [data-do="tab:answered"]').click();
  await expect(tray).toBeVisible();
  await expect(tray).toContainText("For the next round of the agents: 2");
  await expect(tray.locator("li")).toHaveText([
    `${item("garden-permit").title}For the next round of the agents · today`, "Book the museum visitFor the next round of the agents · comes back Friday, March 27",
    "Take the winter coats to the cleanerComes back Monday, April 6 · Monday, March 30"
  ]);
  await expect(page.locator('.stop[data-do="go:garden-permit"]')).toBeVisible();
  await page.goto("/#/all");
  await page.locator('[data-do="band:answered"]').click();
  await expect(page.locator("#rows .row")).toHaveCount(3);
  await page.locator("#rows .row").last().click();
  await expect(page.locator("#card-title")).toHaveText(headline("winter-coats"));
});

test("the words of an answer stay as they were written", async ({ desk }) => {
  const page = await desk("/#/item/museum-visit", (day) => {
    const words = '<b>not bold</b> **nor this** [plan](javascript:alert(1))\n& "second" line';
    Object.assign(day.items.find((each: { code: string }) => each.code === "museum-visit").history[0], { text: words });
  });
  const said = page.locator("#card .say").first();
  await expect(said).toContainText('«<b>not bold</b> **nor this** [plan](javascript:alert(1))');
  await expect(said).toContainText('& "second" line»');
  await expect(said.locator("a, b")).toHaveText(["Answered:"]);
});

test("an answered item that is already due is announced", async ({ desk }) => {
  const page = await desk("/", (day) => {
    Object.assign(day.items.find((each: { code: string }) => each.code === "winter-coats").due, { date: "2026-03-18", bucket: "today", label: "today" });
  });
  const alarm = page.locator("#queue .left-out", { hasText: "but due now" });
  await expect(alarm).toHaveText("Answered, but due now: 1");
  await expect(alarm).toHaveClass(/hot/);
  await alarm.click();
  await expect(page.locator("#rows .row .hot")).toHaveText("Comes back Monday, April 6 · today");
});

test("what only waits for an agent is announced without the color of an alarm", async ({ desk }) => {
  const color = (page: Page) => page.locator("#queue .left-out", { hasText: "Answered" }).evaluate((element) => {
    const { color, borderColor } = getComputedStyle(element);
    document.body.insertAdjacentHTML("beforeend", '<i class="hot" id="alarm"></i>');
    const alarm = getComputedStyle(document.querySelector("#alarm")!).color;
    document.querySelector("#alarm")!.remove();
    return [color === alarm, borderColor === alarm];
  });
  const due = { date: "2026-03-18", bucket: "today", label: "today" };
  const page = await desk("/", (day) => { Object.assign(day.items.find((each: { code: string }) => each.code === "museum-visit").due, due); });
  const box = page.locator("#queue .left-out", { hasText: "Answered" });
  await expect(box).toHaveText("Answered, but due now: 1");
  await expect(box).toBeVisible();
  expect(await color(page)).toEqual([false, false]);
  // The one that comes back after its deadline waits for the person
  const other = await desk("/", (day) => {
    for (const code of ["museum-visit", "winter-coats"]) Object.assign(day.items.find((each: { code: string }) => each.code === code).due, due);
  });
  await expect(box).toHaveText("Answered, but due now: 2");
  expect(await color(other)).toEqual([true, true]);
});

test("an item that was put aside and is already due is announced", async ({ desk }) => {
  const page = await desk("/", (day) => {
    const aside = day.items.find((each: { code: string }) => each.code === "old-laptop");
    Object.assign(aside.due, { date: "2026-03-18", bucket: "today", label: "today" });
  });
  const alarm = page.locator("#queue .left-out", { hasText: "Snoozed" }), tray = page.locator('.tray[data-tab="snoozed"] li');
  await expect(alarm).toHaveText("Snoozed, but due now: 1");
  await expect(alarm).toBeVisible();
  await expect(alarm).toHaveClass(/hot/);
  if (isWide(page)) await page.locator('.tray:visible [data-do="tab:snoozed"]').click();
  await expect(tray.filter({ hasText: "Old laptop" }).locator(".hot")).toHaveText("Comes back Wednesday, April 1 · today");
  await expect(tray.filter({ hasText: item("podcast-cut").title }).locator("span")).toHaveText("Comes back Wednesday, March 25");
  await alarm.click();
  await expect(page.locator("#rows .row")).toHaveCount(2);
  await expect(page.locator("#rows .row .hot")).toHaveText("Comes back Wednesday, April 1 · today");
  await page.goto("/#/item/old-laptop");
  await expect(page.locator("#card .meta .hot")).toHaveText("Today");
});

test("a closed item whose title is the start of its proof is told once, with its links", async ({ desk }) => {
  const page = await desk("/", (day) => {
    day.resolved = [
      { code: "tent", title: "The tent was ordered at 9.30 from the shop", closed_at: "2026-03-18", evidence: "The tent was **ordered** at 9.30 from [the shop](https://example.org/shop). It arrives on Friday, [order 7](https://example.org/order)." },
      { code: "lamp", title: "Lamp for the porch", closed_at: "2026-03-17", evidence: "Lamp for the porch." }
    ];
  });
  if (isWide(page)) await page.locator('.tray:visible [data-do="tab:resolved"]').click();
  const rows = page.locator('.tray[data-tab="resolved"] li');
  await expect(rows.first().locator("b").first()).toHaveText(/^The tent was ordered at 9\.30 from the shop/);
  await expect(rows.first().locator(".grow > span")).toHaveText(/^Today\. It arrives on Friday, order 7/);
  await expect(rows.first().getByRole("link")).toHaveCount(2);
  await expect(rows.last().locator(".grow > span")).toHaveText("Yesterday");
});

test("an item with more dates shows the ones that are still ahead", async ({ desk }) => {
  const page = await desk("/", (day) => {
    const first = day.items.find((each: { code: string }) => each.code === "dentist-slot");
    first.due.dates = ["2026-03-12", first.due.date + "T" + first.due.time, first.due.date + "T17:45", "2026-04-01", "2026-04-02"];
  });
  await show(page, "dentist-slot");
  await expect(page.locator("#card .meta span").filter({ hasText: /\d/ })).toHaveText([/09:20/, "Tomorrow, 17:45", "Wednesday, April 1"]);
});

test("an answer of the item is not offered again among the general ones", async ({ desk }) => {
  const page = await desk("/", (day) => { day.items.find((each: { code: string }) => each.code === "kiln-inspection").answers[2].label = "I already did it"; });
  const general = page.locator("#card [data-do^='general:']");
  await expect(general).toHaveCount(3);
  await expect(page.locator("#card").getByRole("button", { name: /^I already did it/ })).toHaveCount(1);
  await expect(general.first()).toHaveAttribute("data-n", "4");
});

test("a line of the wiki that could not be read is announced next to the queue", async ({ desk }) => {
  const page = await desk(), alarm = page.locator("#queue .left-out.hot"), notes = page.locator(".reads"), rows = page.locator("#rows");
  await expect(alarm).toHaveText("Notes from the reading: 1");
  await alarm.click();
  await expect(notes).toHaveAttribute("open", "");
  await expect(notes).toContainText("Line looks like an item but has no title in bold memories/home/requests.md:61");
  expect((await notes.boundingBox())!.y).toBeLessThan((await rows.boundingBox())!.y);
});

test("notes that hide no item wait at the end of the list", async ({ desk }) => {
  const page = await desk("/#/all", (day) => { day.warnings = day.warnings.filter((each: { severity: string }) => each.severity === "warning"); });
  await expect(page.locator("#queue .left-out", { hasText: "Notes" })).toHaveCount(0);
  await expect(page.locator(".reads")).not.toHaveAttribute("open", "");
  expect((await page.locator(".reads").boundingBox())!.y).toBeGreaterThan((await page.locator("#rows").boundingBox())!.y);
});

test("work and sources say when each one was last touched", async ({ desk }) => {
  const page = await desk();
  await page.locator('#nav [data-do="view:work"]').click();
  await expect(page.locator("#part article")).toHaveCount(EXAMPLE.work.length);
  await expect(page.locator("#count")).toHaveText("Request list from today");
  await expect(page.locator("#part article").first()).toContainText("Updated today");
  await page.locator('#nav [data-do="view:sources"]').click();
  await expect(page.locator("#count")).toHaveText("6 of 11 sources read today");
  await expect(page.locator(".source")).toHaveCount(5);
  await page.locator('[data-do="behind:"]').click();
  await expect(page.locator(".source")).toHaveCount(11);
  await expect(page.locator(".source", { hasText: "Card invoices" })).toContainText("Monday, March 9");
  await expect(page.locator(".source", { hasText: "Voice notes" })).toContainText("No reading noted");
  await page.locator("#sq").fill("bank");
  await expect(page.locator(".source")).toHaveCount(1);
});

test("content that is not from today stands out, and its dates are worded again", async ({ desk }) => {
  const page = await desk("/", (day) => { day.content.oldest_list = "2026-03-16"; day.content.behind = 3; });
  await expect(page.locator("#content-date")).toHaveText("Request list from Monday, March 16");
  await expect(page.locator("#content-date")).toHaveClass(/old/);
  await expect(page.locator(".brand")).toContainText("Approved changes missing: 3");
  // The page stays open until the next morning, and the service still has yesterday's reading.
  await page.clock.setFixedTime(new Date("2026-03-19T06:30:00-03:00"));
  await page.reload();
  await expect(page.locator("#date b")).toHaveText("Thursday, March 19");
  await expect(page.locator("#content-date")).toHaveText("Request list from Monday, March 16 · read yesterday, 07:00");
  await expect(page.locator("#content-date")).toHaveClass(/old/);
  await expect(page.locator('.stop[data-do="go:storage-key"]')).toHaveAttribute("aria-label", /Was due yesterday/);
  await expect(page.locator('.stop[data-do="go:dentist-slot"]')).toHaveAttribute("aria-label", /Today, 09:20/);
});

test("work and sources never call an old content today's", async ({ desk }) => {
  const page = await desk("/#/work", (day) => { day.content.oldest_list = "2026-03-17"; });
  await expect(page.locator("#count")).toHaveText("Request list from yesterday");
  await page.clock.setFixedTime(new Date("2026-03-19T06:30:00-03:00"));
  await page.goto("/#/sources");
  await page.reload();
  await expect(page.locator("#count")).toHaveText("0 of 11 sources read today");
});

test("content without a date of its own shows when it was read", async ({ desk }) => {
  const page = await desk("/", (day) => { day.content = { newest: null, oldest_list: null, commit: null, commit_at: null, behind: 0 }; });
  await expect(page.locator("#content-date")).toHaveText("Read today, 07:00");
});

test("the date of the content stays in sight while the page scrolls", async ({ desk }) => {
  const page = await desk("/", (day) => { day.content.oldest_list = "2026-03-16"; day.content.behind = 1; }), pin = page.locator("#pin");
  await expect(pin).not.toBeInViewport();
  await page.mouse.move(200, 400);
  await page.mouse.wheel(0, 5000);
  await expect(page.locator(".brand")).not.toBeInViewport();
  await expect(pin).toBeInViewport({ ratio: 1 });
  await expect(pin).toHaveText("Request list from Monday, March 16Read onlyApproved changes missing: 1");
  // It covers nothing that has the focus, and nothing at the end of the page.
  await page.keyboard.press("Shift+Tab");
  const [focus, end, top] = await page.evaluate(() => [document.activeElement!, document.querySelector("#side .lines, #side p")!, document.querySelector("#pin")!].map((element) => element.getBoundingClientRect()));
  expect(focus.bottom).toBeLessThanOrEqual(top.top);
  expect(end.top).toBeLessThan(top.top);
  // By wheel, because the browser may still be scrolling to the focus, and would go on after scrollTo().
  await page.mouse.wheel(0, -5000);
  await expect(pin).not.toBeInViewport();
});

test("an empty list says so and shows no empty box", async ({ desk }) => {
  const page = await desk("/", (day) => Object.assign(day, {
    items: [], front: [], with_others: [], snoozed: [], undated: [], left_out_due: [], work: [], sources: [], resolved: [], warnings: []
  }));
  await expect(page.locator("#receipt h1")).toHaveText("Nothing is waiting for you");
  await expect(page.locator(".tray, .stop, .see-all, .band")).toHaveCount(0);
  await expect(page.locator("#side")).toBeHidden();
  await page.locator('#nav [data-do="view:work"]').click();
  await expect(page.locator("#part")).toHaveText("No work in progress.");
});

test("what enters the list, or stays in it, takes the place of the empty page", async ({ desk }) => {
  const only = (...codes: string[]) => (day: Day) => { day.items = day.items.filter((each: { code: string }) => codes.includes(each.code)); day.front = codes; };
  const page = await desk("/", only()), title = page.locator("#card-title");
  await expect(page.locator("#receipt h1")).toHaveText("Nothing is waiting for you");
  await comeBack(page, "2026-03-18T07:20:00-03:00", only("photo-rights"));
  await expect(title).toHaveText(headline("photo-rights"));
  // Everything in front was copied, and then closed in the conversation
  await page.locator('[data-do="general:did"]').click();
  await expect(page.locator("#receipt h1")).toHaveText("You copied one answer");
  await comeBack(page, "2026-03-18T07:30:00-03:00", only("storage-key"));
  await expect(title).toHaveText(headline("storage-key"));
  await expect(page.locator("#receipt")).toHaveCount(0);
});

test("what is due now and did not fit in front is still announced", async ({ desk }) => {
  const page = await desk("/", (day) => { day.front = ["kiln-inspection"]; day.left_out_due = ["storage-key", "garden-permit", "glaze-delivery"]; });
  if (isWide(page)) await expect(page.locator('.band.hot[data-do="all:today"]')).toHaveText("Today3");
  else {
    const more = page.locator(".left-out", { hasText: "more due now" });
    await expect(more).toHaveText("3 more due now");
    await more.click();
    await expect(page.locator("#rows .hot")).toHaveCount(4);
  }
});

test("one item or many that did not fit in front are said with the same words", async ({ desk }) => {
  const due = ["kiln-inspection", "storage-key", "garden-permit", "glaze-delivery"];
  for (const [language, says] of [["en", "{n} more due now"], ["es", "Otros que ya vencen: {n}"], ["pt", "Outros que já vencem: {n}"]])
    for (const n of [1, 2]) {
      const page = await desk("/", (day) => { day.language = language; day.front = due.slice(n); day.left_out_due = due.slice(0, n); });
      await expect(page.locator(".left-out.extra")).toHaveText(says.replace("{n}", `${n}`));
    }
});

test("the phone says on arrival what is due and at what time", async ({ desk }) => {
  const page = await desk(), counts = page.locator(".queue-head p"), soon = page.locator(".soon");
  await expect(soon).toBeVisible({ visible: isPhone(page) });
  await expect(counts).toHaveText("1 overdue3 today2 tomorrow");
  await expect(counts).toBeInViewport({ ratio: 1 });
  await expect(soon).toHaveText("17:40 Renew the storage key");
  test.skip(!isPhone(page), "the queue already has the hour of each item");
  await expect(soon).toBeInViewport({ ratio: 1 });
  expect(await page.evaluate(() => document.elementFromPoint(195, document.querySelector(".queue-head p")!.getBoundingClientRect().y + 8)!.closest(".queue-head") !== null)).toBe(true);
  await soon.click();
  await expect(page.locator("#card-title")).toHaveText(headline("storage-key"));
  // Once its hour has gone, or its answer is copied, it is not next any more.
  await page.locator('[data-do="answer:0"]').click();
  await expect(soon).toHaveCount(0);
});

test("the next hour of today is in sight when its item is not in the short list", async ({ desk }) => {
  const page = await desk("/", (day) => {
    day.front = day.front.filter((code: string) => code !== "storage-key"); day.left_out_due = ["storage-key"];
    find(day, "storage-key").title = "Renew the storage key, tell the neighbours of the studio and then ask for the two copies that never came back";
  }), soon = page.locator(".soon"), title = page.locator("#card-title");
  for (const width of widths(page)) {
    await page.setViewportSize({ ...page.viewportSize()!, width });
    await expect(soon).toBeInViewport({ ratio: 1 });
    await expect(soon).toContainText("17:40 Renew the storage key");
    const [head, line] = [await page.locator(".queue-head").boundingBox(), await soon.boundingBox()];
    expect(line!.x + line!.width, String(width)).toBeLessThanOrEqual(head!.x + head!.width + 0.5);
    expect(line!.height).toBeLessThan(isPhone(page) ? 32 : 84);
  }
  await soon.click();
  await expect(title).toHaveText(/^Renew the storage key/);
  // Once its hour has gone it is not next any more.
  await comeBack(page, "2026-03-18T17:41:00-03:00");
  await expect(soon).toHaveCount(0);
});

test("a question opens in sight, below the menu that stays on the screen", async ({ desk }) => {
  const page = await desk(), panel = page.locator(".panel h3"), nav = page.locator("#nav");
  for (const top of [150, 300]) for (const answer of ["general:later", "general:drop", "answer:2"]) {
    await page.goto("/#/work");
    await show(page, "kiln-inspection");
    const button = page.locator(`[data-do="${answer}"]`);
    await button.evaluate((element, top) => scrollBy(0, element.getBoundingClientRect().top - top), top);
    await button.click();
    await expect(panel).toBeInViewport({ ratio: 1 });
    // The page may still be moving there.
    await expect.poll(async () => {
      const [title, menu] = [await panel.boundingBox(), await nav.boundingBox()];
      return isPhone(page) ? title!.y >= menu!.y + menu!.height : title!.y >= 0;
    }, { message: `${answer} at ${top}` }).toBe(true);
  }
});

test("a key that opens a field types nothing in it", async ({ desk }) => {
  const page = await desk();
  test.skip(isPhone(page), "a phone has no keyboard at hand");
  await show(page, "garden-permit");
  await page.keyboard.press("4");
  await expect(page.locator("textarea#asked")).toBeFocused();
  await expect(page.locator("textarea#asked")).toHaveValue("");
  await page.keyboard.type("only 4 nights");
  await page.locator(".panel .cta").click();
  expect(await copied(page)).toBe("garden-permit: Change the text: only 4 nights");
  // The same with the key held down, which repeats itself.
  await show(page, "kiln-inspection");
  const drop = page.locator('[data-do="general:drop"]'), key = (await drop.getAttribute("data-n"))!;
  for (let n = 0; n < 4; n++) await page.keyboard.down(key);
  await page.keyboard.up(key);
  await expect(page.locator("textarea#asked")).toHaveValue("");
  await page.locator(".panel .cta").click();
  expect(await copied(page)).toBe("kiln-inspection: No longer needed");
});

test("the keyboard moves, answers, opens the link, searches and goes back", async ({ desk }) => {
  const page = await desk();
  test.skip(isPhone(page), "a phone has no keyboard at hand");
  const title = page.locator("#card-title");
  await page.keyboard.press("ArrowRight");
  await expect(title).toHaveText(headline("storage-key"));
  await expect(title).toBeFocused();
  await page.keyboard.press("k");
  await expect(title).toHaveText(item("kiln-inspection").question);
  await page.evaluate(() => document.querySelector("[data-main]")!.addEventListener("click", (event) => {
    event.preventDefault(); document.title = "link opened";
  }));
  await page.keyboard.press("o");
  await expect(page).toHaveTitle("link opened");
  await page.keyboard.press("2");
  expect(await copied(page)).toBe("kiln-inspection: Stop firing");
  await expect(title).toHaveText(headline("storage-key"));
  await page.keyboard.press("z");
  await expect(title).toHaveText(item("kiln-inspection").question);
  await expect(page.locator(".stop.marked")).toHaveCount(0);
  await page.keyboard.press("/");
  await expect(page.locator("#find")).toBeFocused();
  await page.keyboard.type("oven");
  await page.keyboard.press("Escape");
  await expect(title).toBeVisible();
  // Every control can be reached, and the one with the focus can be seen.
  await page.keyboard.press("Tab");
  expect(await page.evaluate(() => getComputedStyle(document.activeElement!).outlineStyle)).toBe("solid");
});

test("Escape and the arrows walk in and out of a question and of a list", async ({ desk }) => {
  const page = await desk();
  test.skip(isPhone(page), "a phone has no keyboard at hand");
  const rows = page.locator("#rows .row"), found = page.locator("#count");
  await page.locator('[data-do="answer:2"]').click();
  await page.keyboard.press("Escape");
  await expect(page.locator(".panel")).toHaveCount(0);
  await expect(page.locator("#card .answer").first()).toBeFocused();
  await page.keyboard.press("/");
  await page.keyboard.type("river");
  const count = await rows.count();
  expect(count).toBeGreaterThan(1);
  await page.keyboard.press("ArrowDown");
  await expect(rows.first()).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(rows.nth(1)).toBeFocused();
  await page.keyboard.press("ArrowUp");
  await expect(rows.first()).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("#card")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(found).toHaveText(`${count} of ${EXAMPLE.items.length}`);
  await expect(page.locator("#find")).toHaveValue("river");
  await page.keyboard.press("Escape");
  await expect(page.locator("#card")).toBeVisible();
});

test("a menu keeps its own keys, and the card does not move", async ({ desk }) => {
  const page = await desk(), menu = page.locator("#desk-language"), key = () => page.evaluate("S.key");
  // In the list the arrow goes from a field to its first line, but not from a menu
  for (const [view, name] of [..."ArrowDown ArrowUp j o / z".split(" ").map((name) => ["today", name]), ["all", "ArrowDown"]]) {
    await page.evaluate(`S.view === "${view}" || go("${view}")`);
    await menu.focus();
    // The open menu of the system cannot be seen from here: what matters is that the page leaves the key to it
    expect(await menu.evaluate((el, name) => el.dispatchEvent(new KeyboardEvent("keydown", { key: name, bubbles: true, cancelable: true })), name), name).toBe(true);
    expect(await key(), name).toBe("kiln-inspection");
    await expect(menu).toBeFocused();
  }
});

test("the first stop of the keyboard jumps over the queue", async ({ desk }) => {
  const page = await desk("/#/work");
  await page.locator("#skip").focus();
  await expect(page.locator("#skip")).toBeInViewport();
  await page.keyboard.press("Enter");
  await expect(page.locator("#view h1")).toBeFocused();
  await expect(page).toHaveURL(/#\/work$/);
});

for (const colorScheme of ["dark", "light"] as const) {
  test(`text can be read in the ${colorScheme} theme`, async ({ desk, page }) => {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await desk("/", (day) => { day.content.oldest_list = "2026-03-16"; });
    const states: [string, () => Promise<unknown>][] = [
      ["an item", async () => undefined],
      ["a question", () => page.locator('[data-do="answer:2"]').click()],
      ["a copied answer", async () => { await page.locator(".days button").first().click(); await page.locator(".stop").first().click(); }],
      ["an item without a card", () => page.goto("/#/item/van-insurance")],
      ["everything open", () => page.goto("/#/all")], ["work", () => page.goto("/#/work")], ["sources", () => page.goto("/#/sources")]
    ];
    for (const [name, reach] of states) {
      await reach();
      expect(await page.evaluate(faintText), name).toEqual([]);
    }
  });
}

test("the date of a stop can be read over the coloured ground", async ({ desk, page }) => {
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await desk();
    await page.locator(".stop").nth(3).click();
    const texts = await page.locator(".stop .when:visible").evaluateAll((all) => all.filter((element) => element.getBoundingClientRect().bottom < innerHeight).map((element) => {
      const range = document.createRange(), color = getComputedStyle(element).color, { y, height } = element.getBoundingClientRect();
      range.selectNodeContents(element);
      const { x, width } = range.getBoundingClientRect();
      return { color, text: element.textContent!, x, y, width, height };
    }));
    await page.locator(".stop .when").evaluateAll((all) => all.forEach((element) => element.style.setProperty("color", "transparent", "important")));
    const picture = (await page.screenshot({ scale: "css" })).toString("base64");
    const faint = await page.evaluate(async ({ picture, texts }) => {
      const image = new Image();
      image.src = `data:image/png;base64,${picture}`;
      await image.decode();
      const canvas = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
      Object.assign(canvas.canvas, { width: image.width, height: image.height });
      const light = (color: ArrayLike<number>) => [0, 1, 2].map((n) => color[n] / 255).map((n) => n <= 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4)
        .reduce((sum, n, at) => sum + n * [0.2126, 0.7152, 0.0722][at], 0);
      return texts.flatMap(({ color, text, x, y, width, height }) => {
        canvas.fillStyle = color; canvas.fillRect(0, 0, 1, 1);
        const ink = light(canvas.getImageData(0, 0, 1, 1).data);
        canvas.drawImage(image, 0, 0);
        const { data } = canvas.getImageData(Math.ceil(x), Math.ceil(y), Math.floor(width) - 1, Math.floor(height) - 1), ratios = [];
        for (let at = 0; at < data.length; at += 4) {
          const [a, b] = [ink, light(data.subarray(at, at + 3))].sort((p, q) => q - p);
          ratios.push((a + 0.05) / (b + 0.05));
        }
        const worst = Math.min(...ratios);
        return worst < 4.5 ? [`${text}: ${worst.toFixed(2)}`] : [];
      });
    }, { picture, texts });
    expect(faint, colorScheme).toEqual([]);
  }
});

test("a screen reader hears names, positions and what was copied", async ({ desk }) => {
  const page = await desk();
  const nameless = await page.evaluate(() => [...document.querySelectorAll("button, a[href], input, textarea")]
    .filter((element) => element.checkVisibility())
    .filter((element) => !(element.getAttribute("aria-label") || element.textContent!.trim())).map((element) => element.outerHTML.slice(0, 80)));
  expect(nameless).toEqual([]);
  await expect(page.locator("main")).toHaveCount(1);
  await expect(page.locator("h1:visible")).toHaveCount(1);
  await expect(page.getByRole("article", { name: item("kiln-inspection").question })).toBeVisible();
  await expect(page.locator('#nav [aria-current="page"]')).toHaveText("Today");
  await page.locator('[data-do="answer:0"]').click();
  await expect(page.locator('#live[role="status"]')).toHaveText("Copied. kiln-inspection: Book tomorrow");
});

test("the figure flies to the queue, unless the person asked for less motion", async ({ desk, page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await desk();
  await page.locator('[data-do="answer:0"]').click();
  await expect(page.locator(".fly")).toHaveCount(1);
  await expect(page.locator(".fly")).toHaveCount(0);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/#/item/storage-key");
  await page.evaluate(() => {
    const moves: string[] = Object.assign(window, { moves: [] as string[] }).moves, animate = Element.prototype.animate;
    Element.prototype.animate = function (...args) { moves.push(this.className); return animate.apply(this, args); };
  });
  await page.locator('[data-do="answer:0"]').click();
  await expect(page.locator("#card-title")).toHaveText(item("garden-permit").question);
  expect(await page.evaluate(() => [(window as unknown as { moves: string[] }).moves, document.getAnimations().length])).toEqual([[], 0]);
});

for (const [language, nav, readOnly, hint] of [
  ["es", ["Hoy", "Trabajo", "Fuentes"], "Solo lectura", "toca para copiar y pega en la conversación"],
  ["pt", ["Hoje", "Trabalho", "Fontes"], "Só leitura", "toque para copiar e cole na conversa"]
] as const) {
  test(`speaks the language of the wiki: ${language}`, async ({ desk }) => {
    const page = await desk("/", (day) => { day.language = language; });
    await expect(page.locator("html")).toHaveAttribute("lang", new RegExp(`^${language}-`));
    await expect(page.locator("#nav button")).toHaveText([...nav]);
    await expect(page.locator("#date .lock")).toHaveText(readOnly);
    await expect(page.locator("#asks")).toContainText(hint);
  });
}

test("another language of the interface words the dates too, and keeps the note of their author", async ({ desk }) => {
  const page = await desk("/", (day) => {
    find(day, "van-insurance").due.label = "tomorrow (Lisbon time)";
    // Its hour has passed, and a period that is open
    Object.assign(find(day, "boiler-noise").due, { date: "2026-03-18", time: "09:00", bucket: "overdue", label: "was due today, 09:00" });
    Object.assign(find(day, "course-choice").due, { opens: "2026-03-16", bucket: "week", label: "until Friday, April 10" });
  });
  const due = async (code: string) => { await page.evaluate(`go("today", "${code}")`); return page.locator("#card .meta span").filter({ has: page.locator("svg") }).first(); };
  await expect(await due("kiln-inspection")).toHaveText("Was due on Monday, March 16");
  await page.locator("#desk-language").selectOption("pt");
  for (const [code, words] of [
    ["kiln-inspection", "Venceu segunda-feira, 16/03"], ["storage-key", "Hoje, 17h40"], ["van-insurance", "Amanhã (Lisbon time)"],
    ["course-choice", "Vence sexta-feira, 10/04"], ["boiler-noise", "Venceu hoje, 9h"], ["speaker-bio", "Date to be confirmed"]
  ]) await expect(await due(code), code).toHaveText(words);
  await page.locator("#desk-language").selectOption("en");
  await expect(await due("course-choice")).toHaveText("Until Friday, April 10");
});

test("another language of the interface words a period to come, and no date", async ({ desk }) => {
  const page = await desk("/");
  const due = async (code: string) => { await page.evaluate(`go("today", "${code}")`); return page.locator("#card .meta span").filter({ has: page.locator("svg") }).first(); };
  await page.locator("#desk-language").selectOption("pt");
  await expect(await due("course-choice")).toHaveText("Abre segunda-feira, 30/03, vence sexta-feira, 10/04");
  await expect(await due("boiler-noise")).toHaveText("Sem prazo");
  await page.locator("#desk-language").selectOption("en");
  await expect(await due("course-choice")).toHaveText("Opens on Monday, March 30, until Friday, April 10");
});

test("text of the wiki stays text", async ({ desk }) => {
  const attack = '<img src=x onerror="document.title=\'broken\'"><script>document.title="broken"</script>';
  const page = await desk("/", (day) => {
    const first = day.items[0];
    Object.assign(first, {
      title: attack, question: attack, why: `${attack} [run](javascript:document.title='broken') [ok](https://example.org/ok)`, recommendation: attack,
      text: `${attack}\n\n- [x](<javascript:alert(1)>)\n- [y](data:text/html,1)`, waiting_on: attack, context_label: attack, code: '"><b>x', complete: false, missing: ["answers"],
      resolve: { label: attack, url: " JavaScript:alert(1)", text: attack }, verify: { label: attack, url: "vbscript:x" }
    });
    day.front = [first.code]; day.with_others = [first.code]; day.repo_id = attack;
    day.work[0].title = day.work[0].next_action = attack; day.sources[0].title = attack; day.sources[0].needs = attack; day.resolved[0].evidence = attack; day.warnings[0].message = attack;
  });
  await expect(page.locator("#card-title")).toHaveText(attack);
  for (const address of ["/#/all", "/#/work", "/#/sources"]) await page.goto(address);
  expect(await page.evaluate(() => [
    document.title.includes("broken"), document.querySelectorAll("img:not([src^='data:image/png']), body script").length,
    [...document.querySelectorAll("a")].filter((link) => !/^(?:https?|tel|file|chat-thread|http):/.test(link.href)).length
  ])).toEqual([false, 0, 0]);
});

test("Markdown of the wiki keeps its lists, links and code", async ({ desk }) => {
  const page = await desk();
  const shown = (text: string) => page.evaluate((text) => {
    const box = document.createElement("div");
    box.innerHTML = (window as unknown as { markdown(text: string): string }).markdown(text);
    for (const element of box.querySelectorAll("*")) for (const { name } of [...element.attributes]) if (name !== "href") element.removeAttribute(name);
    box.querySelectorAll("a span").forEach((hint) => hint.remove());
    return box.innerHTML;
  }, text);
  expect(await shown("Run `a < b` *now*, **see [the log](https://example.org/a_(b))**<br>and [[Page|the page]], not my_own_name."))
    .toBe('<p>Run <code>a &lt; b</code> <em>now</em>, <b>see <a href="https://example.org/a_(b)">the log</a></b><br>and the page, not my_own_name.</p>');
  expect(await shown("## Plan\nTwo lines\nof one paragraph:\n- first,\n  on two lines\n  1. inside\n- second\nand after."))
    .toBe("<p><b>Plan</b></p><p>Two lines of one paragraph:</p><ul><li>first, on two lines<ol><li>inside</li></ol></li><li>second</li></ul><p>and after.</p>");
  expect(await shown("3 * 4 \\*as is\\*, https://example.org/x.")).toBe('<p>3 * 4 *as is*, <a href="https://example.org/x">https://example.org/x</a>.</p>');
});

test("a page kept on this computer has its path copied, because the browser cannot open it", async ({ desk }) => {
  const page = await desk("/", (day) => { day.items[0].page.url = "/home/example/wiki/memories/my page.md"; });
  await page.getByRole("link", { name: /^Page in the wiki/ }).click();
  expect(await copied(page)).toBe("/home/example/wiki/memories/my page.md");
  await expect(page.locator("#notice")).toContainText("Address copied");
  await expect(page.locator(".stop.marked")).toHaveCount(0);
});

test("an address that a browser cannot open is copied, and the page says so", async ({ desk }) => {
  const page = await desk("/", (day) => Object.assign(day.items[0], {
    resolve: { label: "Resolve: chat with the shop", url: "chat-thread://example/12%20a", text: null },
    verify: { label: "Verify", url: "https://example.org/log", text: null }
  }));
  const main = page.locator("#card .links a").first();
  await expect(main).toHaveText("Chat with the shop (Copy)");
  await expect(main).not.toHaveClass(/first/);
  await expect(page.locator("#card .links a").last()).toHaveText("Verify (opens in a new tab)");
  await main.click();
  expect(await copied(page)).toBe("chat-thread://example/12%20a");
  await expect(page.locator("#notice")).toContainText("Address copied");
  await expect(page.locator("#notice")).toContainText("Paste it in the app that opens it.");
  await expect(page.locator(".stop.marked")).toHaveCount(0);
});

for (const [language, here, said] of [
  ["en", "answer here", "In the conversation: copy an answer and paste it there"],
  ["es", "Responder aquí", "En la conversación: copia una respuesta y pégala allí"],
  ["pt", "responder aqui.", "Na conversa: copie uma resposta e cole lá"]
] as const) {
  test(`the page never asks for an answer on itself: ${language}`, async ({ desk }) => {
    const page = await desk("/", (day) => { day.language = language; day.items[0].resolve = { label: "Resolve", url: null, text: here }; });
    await expect(page.locator("#card .would")).toContainText(said);
    await expect(page.locator("#card .would")).not.toContainText(here.slice(1));
  });
}

test("without the clipboard the text is shown and selected", async ({ desk, page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", { value: undefined });
    document.execCommand = () => false;
  });
  await desk();
  await page.locator('[data-do="answer:0"]').click();
  await expect(page.locator("#notice")).toContainText("The browser did not copy it.");
  expect(await page.evaluate(() => getSelection()!.toString())).toBe("kiln-inspection: Book tomorrow");
  await expect(page.locator(".stop.marked")).toHaveCount(0);
});

test("a reading that fails is explained and can be tried again", async ({ page }) => {
  await page.clock.setFixedTime(new Date(NOW));
  await page.route("**/today.json", (route) => route.fulfill({ status: 503, json: { error: { message: "origin/main is not a revision" } } }));
  await page.goto("/");
  await expect(page.getByRole("alert")).toContainText("The list did not arrive");
  await expect(page.getByRole("alert")).toContainText("origin/main is not a revision");
  await page.unroute("**/today.json");
  await page.route("**/today.json", (route) => route.fulfill({ json: { schema_version: "wiki_today.v9" } }));
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("alert")).toContainText("This page does not know the format wiki_today.v9.");
  await page.unroute("**/today.json");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.locator("#card-title")).toHaveText(item("kiln-inspection").question);
  // Later on, the last reading stays on the screen, with its date.
  await page.route("**/today.json", (route) => route.abort());
  await page.clock.setFixedTime(new Date("2026-03-18T07:40:00-03:00"));
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange", { bubbles: true })));
  await expect(page.locator(".notice.bad")).toContainText("The local service is not answering.");
  await expect(page.locator("#card-title")).toHaveText(item("kiln-inspection").question);
  // The day turns with the service still stopped, and the screen follows the day.
  await page.clock.setFixedTime(new Date("2026-03-19T06:30:00-03:00"));
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange", { bubbles: true })));
  await expect(page.locator("#date b")).toHaveText("Thursday, March 19");
  await expect(page.locator("#content-date")).toHaveText("Request list from yesterday · read yesterday, 07:00");
  await expect(page.locator('.stop[data-do="go:storage-key"]')).toHaveAttribute("aria-label", /Was due yesterday/);
  await expect(page.locator(".notice.bad")).toContainText("Read yesterday, 07:00");
});

test("the exported file opens without the service", async ({ page }) => {
  const folder = mkdtempSync(join(tmpdir(), "wiki-desk-"));
  const asked: string[] = [], problems: string[] = [];
  page.on("request", (request) => /^(?:data|blob):/.test(request.url()) || asked.push(request.url()));
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("console", (message) => message.type() === "error" && problems.push(message.text()));
  try {
    const file = join(folder, "desk.html");
    execFileSync(process.env.PYTHON ?? "python3", [COMMAND, "--data", join(DESK, "example/today.json"), "--export", file]);
    await page.clock.setFixedTime(new Date(NOW));
    await page.goto(pathToFileURL(file).href);
    await expect(page.locator("#card-title")).toHaveText(item("kiln-inspection").question);
    await expect(page.locator("#card .fig")).toBeVisible();
    await page.locator('[data-do="answer:0"]').click();
    await expect(page.locator('.stop[data-do="go:kiln-inspection"]')).toHaveClass(/marked/);
    await page.locator('#nav [data-do="view:sources"]').click();
    await expect(page.locator(".source")).toHaveCount(5);
    // Nothing can be read again, but the page left open knows that another day began.
    await page.clock.setFixedTime(new Date("2026-03-19T06:30:00-03:00"));
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange", { bubbles: true })));
    await expect(page.locator("#date b")).toHaveText("Thursday, March 19");
    await expect(page.locator("#content-date")).toHaveText("Request list from yesterday · read yesterday, 07:00");
    expect(new Set(asked)).toEqual(new Set([pathToFileURL(file).href]));
    expect(problems).toEqual([]);
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});

test("an exported catalogue opens projects without live-only code", async ({ page }) => {
  const folder = mkdtempSync(join(tmpdir(), "desk-projects-"));
  const errors: string[] = [];
  page.on("pageerror", e => errors.push(e.message));
  try {
    const file = join(folder, "desk.html"), input = join(folder, "day.json");
    const day = { ...EXAMPLE, areas:[{id:"life",name:"Life"}], project_catalog:[{id:"garden",name:"Garden",area:"life"}] };
    writeFileSync(input, JSON.stringify(day));
    execFileSync(process.env.PYTHON ?? "python3", [COMMAND, "--data", input, "--export", file]);
    await page.goto(pathToFileURL(file).href + "#/projects/garden");
    await expect(page.locator("#map h1")).toHaveText("Garden");
    await expect(page.locator("#desk-sync,.op-trigger")).toHaveCount(0);
    expect(errors).toEqual([]);
  } finally { rmSync(folder, { recursive:true, force:true }); }
});
