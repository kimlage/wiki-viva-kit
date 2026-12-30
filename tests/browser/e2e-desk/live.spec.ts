import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

// Serve only the public examples. Inject the optional adapters without opening a session or contacting a host.
const asset = (name: string) => readFileSync(new URL("../../../apps/wiki-desk/" + name, import.meta.url), "utf8");
const sample = (name: string) => JSON.parse(asset("example/" + name + ".json"));
const start = "2026-03-18T23:59:45-03:00";

async function live(page: Page, language = "en") {
  const day = sample("today"), work = sample("work"), round = sample("refresh");
  const question = { project: "garden", project_id: "plants", link: "t3code://threads/local/garden", question: "Which seeds?", since: start };
  const requests = { work: 0, day: 0, round: 0, posts: 0, down: false, checking: false };
  const errors: string[] = [];
  page.on("pageerror", e => errors.push(e.message));
  Object.assign(day, {
    language, now: start, areas: [{id:"nature", name:"Nature"}], project_catalog: [{id:"plants", name:"Plants", area:"nature"}],
    needs_you: [{ ...question, reply_to:"Garden", reply_id:"a".repeat(64) }], reply_version:"one",
    agents: {state:"ok", read_at:start}
  });
  day.work[0].project_id = "plants";
  Object.assign(work, { needs_you:[question], reply_version:"one" });
  for (const p of work.projects) p.project_id = "plants";
  Object.assign(round, { proposal:null, commit:day.content.commit, round:{state:"finished", label:"Finished"} });
  await page.route("**/*", async route => {
    const url = new URL(route.request().url());
    if (url.hostname !== "127.0.0.1" || route.request().method() !== "GET") {
      requests.posts++;
      return route.abort();
    }
    if (url.pathname === "/") {
      const response = await route.fetch();
      const body = (await response.text()).replace('<script src="desk.js" defer></script>',
        ["answers","replies","work","desk","refresh"].map(name => `<script src="${name}.js" defer></script>`).join(""));
      return route.fulfill({ response, body });
    }
    if (/^\/(work|answers|replies|refresh)\.js$/.test(url.pathname))
      return route.fulfill({body:asset(url.pathname.slice(1)), contentType:"text/javascript"});
    if (url.pathname === "/today.json") {
      requests.day++;
      return requests.down ? route.abort() : route.fulfill({ json:day });
    }
    if (url.pathname === "/work.json") {
      requests.work++;
      work.read_at = new Date(1900000000000 + requests.work * 1000).toISOString();
      return route.fulfill({ json:work });
    }
    if (url.pathname === "/refresh.json") { requests.round++; return route.fulfill({ json:round }); }
    if (url.pathname === "/answers.json")
      return route.fulfill({json:{repo_id:day.repo_id, answers:[], session:true, commit:day.content.commit, checking:requests.checking}});
    return route.continue();
  });
  await page.clock.install({time:new Date(start)});
  await page.goto("/#/projects/plants");
  await expect(page.locator('[data-do^="pChat:"]')).toHaveCount(5);
  return {day, work, round, requests, errors};
}

for (const [language, button, list, missing] of [
  ["en","Sync now","Request list from yesterday","Unconfirmed"],
  ["es","Sincronizar ahora","Lista de pedidos de ayer","Sin confirmar"],
  ["pt","Sincronizar agora","Lista de pedidos de ontem","Sem confirmação"]
]) test(`live reads across midnight and an external round in ${language}`, async ({page}) => {
  const {day, work, round, requests, errors} = await live(page, language);
  const sync = page.getByRole("button",{name:button,exact:true});
  await expect(sync).toBeVisible();
  const conversations = page.locator('[data-do^="pChat:"]');
  const all = work.projects;
  work.projects = [{...all[0], title:"New activity"}];
  Object.assign(work.readers[0], {state:"partial", read_at:"2026-03-18T23:58:00-03:00", reason:"Incomplete"});
  await page.clock.fastForward(3000);
  await expect(conversations).toHaveCount(5);
  await expect(conversations.first()).toContainText("New activity");
  await expect(conversations.last()).toContainText(missing);
  await expect(page.locator("#map footer")).toContainText(language === "pt" ? "17h40" : "17:40");
  work.projects = [];
  work.readers[0].state = "unread";
  await page.clock.fastForward(3000);
  await expect.poll(() => requests.work).toBe(3);
  await expect(conversations).toHaveCount(5);
  expect(requests.day).toBe(1);
  work.readers[0].state = "ok";
  work.projects = all.slice(1);
  day.today = "2026-03-19";
  day.now = "2026-03-19T00:00:01-03:00";
  day.content.commit = "abc1234";
  day.work[0].title = "Approved change";
  round.round = {state:"open", label:"Round started elsewhere"};
  await page.clock.fastForward(11000);
  await expect(conversations).toHaveCount(4);
  await expect(page.locator("#content-date")).toHaveText(list);
  await expect(page.locator("#map")).toContainText("Approved change");
  await expect(page.locator("#rf")).toContainText("Round started elsewhere");
  await page.locator("#desk-sync summary").click();
  await expect(page.locator("#sync-times")).toContainText("abc1234");
  const before = {...requests};
  await sync.click();
  await expect.poll(() => requests.day).toBe(before.day+1);
  await expect.poll(() => requests.round).toBe(before.round+1);
  expect(requests.posts).toBe(0);
  expect(errors).toEqual([]);
});

test("stable decorated requests never reload the day and a focused private draft survives a partial read", async ({page}) => {
  const {day, work, requests, errors} = await live(page);
  await page.locator('#map [data-do^="pItem:@"]').first().click();
  const text = page.locator("#p-text"), review = page.locator('[data-do="replyReview"]');
  await text.fill("Use the blue seeds");
  await text.evaluate((e: HTMLTextAreaElement) => e.setSelectionRange(4,12,"backward"));
  const selected = () => text.evaluate((e: HTMLTextAreaElement) => [e.selectionStart,e.selectionEnd,e.selectionDirection]);
  for (let n = 2; n <= 4; n++) {
    await page.clock.fastForward(3000);
    await expect.poll(() => requests.work).toBe(n);
  }
  expect(requests.day).toBe(1);
  await expect(review).toBeEnabled();
  work.readers[0].state = "partial";
  await page.clock.fastForward(3000);
  await expect(review).toHaveCount(0);
  await expect(text).toBeFocused();
  expect(await selected()).toEqual([4,12,"backward"]);
  work.readers[0].state = "ok";
  await page.clock.fastForward(3000);
  await expect(review).toBeEnabled();
  await review.click();
  await expect(page.locator("#p-send")).toBeVisible();
  day.needs_you[0].delivery = "queued";
  delete day.needs_you[0].reply_id;
  work.reply_version = day.reply_version = "two";
  await page.clock.fastForward(3000);
  await expect(page.locator("#p-send")).toHaveCount(0);
  await expect.poll(() => requests.day).toBe(3); // midnight, then the new delivery
  await page.clock.fastForward(3000);
  await expect(page.locator("#p-result")).toContainText("queued");
  await expect(text).toHaveValue("Use the blue seeds");
  expect(requests.posts).toBe(0);
  expect(errors).toEqual([]);
});

test("sources keep the search and resume from sleep or a failed day read", async ({page}) => {
  const {day, work, requests, errors} = await live(page);
  await page.locator('#nav [data-do="view:sources"]').click();
  await page.locator("#sq").fill("mail");
  const hide = (hidden: boolean) => page.evaluate(hidden => {
    Object.defineProperty(document, "hidden", {value:hidden,configurable:true});
    document.dispatchEvent(new Event("visibilitychange"));
  },hidden);
  await hide(true);
  const before = {...requests};
  await page.clock.fastForward(90000);
  expect(requests).toEqual(before);
  requests.down = true;
  await hide(false);
  await expect(page.locator(".notice.bad").first()).toBeVisible();
  requests.down = false;
  day.content.commit = "def5678";
  work.projects[0].title = "Another activity";
  await page.clock.fastForward(6000);
  await expect(page.locator("#sync-times")).toContainText("def5678");
  await expect(page.locator("#sq")).toBeFocused();
  await expect(page.locator("#sq")).toHaveValue("mail");
  expect(requests.work).toBeGreaterThan(before.work);
  expect(requests.posts).toBe(0);
  expect(errors).toEqual([]);
});

test("a late download updates the visible day without a second daily read interval", async ({page}) => {
  const {day, requests, errors} = await live(page);
  requests.checking = true;
  await page.getByRole("button", {name:"Sync now"}).click();
  await expect.poll(() => page.evaluate("S.checking && !S.syncing")).toBe(true);
  const reads = requests.day;
  await page.clock.fastForward(3500);
  await expect(page.getByRole("button", {name:"Syncing…"})).toBeVisible();
  expect(requests.day).toBe(reads);
  requests.checking = false;
  day.content.commit = "abc1234";
  day.work[0].title = "The late revision";
  await page.clock.fastForward(3500);
  await expect(page.locator("#map")).toContainText("The late revision");
  await expect(page.getByRole("button", {name:"Sync now"})).toBeVisible();
  expect(requests.day).toBe(reads+1);
  expect(requests.posts).toBe(0);
  expect(errors).toEqual([]);
});

test("a stable day checks an unrelated approved action within a minute", async ({page}) => {
  const {day, work, requests, errors} = await live(page);
  day.today = "2026-03-19";
  day.now = "2026-03-19T00:00:02-03:00";
  await page.clock.fastForward(17000);
  await expect(page.locator("#content-date")).toContainText("yesterday");
  await expect.poll(() => requests.day).toBe(2);
  const before = requests.day;
  day.content.commit = "b321cde";
  day.work[0].title = "New instructions for the garden";
  await page.clock.fastForward(33000);
  await expect(page.locator("#map")).toContainText(day.work[0].title);
  expect(requests.day).toBe(before+1);
  const chats = page.locator('[data-do^="pChat:"]');
  await expect(chats).toHaveCount(5);
  day.agent_scope = work.agent_scope = "narrower";
  work.projects = [];
  work.readers[0].state = "partial";
  await page.clock.fastForward(3000);
  await expect(chats).toHaveCount(0);
  expect(requests.posts).toBe(0);
  expect(errors).toEqual([]);
});

test("a scoped move clears old conversations and destinations without losing private text", async ({page}) => {
  const {day, work, requests, errors} = await live(page);
  await page.locator('#map [data-do^="pItem:@"]').first().click();
  const text = page.locator("#p-text");
  await text.fill("A private draft");
  day.agent_scope = work.agent_scope = "updated-members";
  day.needs_you = work.needs_you = [];
  work.projects = [];
  work.readers[0].state = "partial";
  await page.clock.fastForward(3000);
  await expect(page.locator("#card-title")).toHaveText("Unconfirmed");
  await expect(page.locator("#p-destination a, #p-send, [data-do=replyReview]")).toHaveCount(0);
  await expect(text).toHaveValue("A private draft");
  await expect(text).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.locator('[data-do^="pChat:"]')).toHaveCount(0);
  await expect(page.locator("#map")).not.toContainText("Which seeds?");
  expect(requests.posts).toBe(0);
  expect(errors).toEqual([]);
});

test("a healthy Work read catches up after the day returned an incomplete snapshot", async ({page}) => {
  const {day,work,requests,errors} = await live(page);
  const moved = {...work.needs_you[0], question:"Where to water?"};
  work.needs_you = [moved];
  day.needs_you = [];
  day.agents = {state:"unread"};
  await page.clock.fastForward(3000);
  await expect.poll(() => requests.day).toBe(2);
  await expect.poll(() => page.evaluate("S.data.agents?.state")).toBe("unread");
  await expect(page.locator("#map")).not.toContainText("Where to water?");
  day.agents = {state:"ok"};
  day.needs_you = [moved];
  await page.clock.fastForward(3000);
  await expect(page.locator("#map")).toContainText("Where to water?");
  expect(requests.day).toBe(3);
  expect(requests.posts).toBe(0);
  expect(errors).toEqual([]);
});

test("a foreign activity feed cannot populate the current wiki or a draft", async ({page}) => {
  const {day,work,requests,errors} = await live(page);
  await page.locator('#map [data-do^="pItem:@"]').first().click();
  const field = page.locator("#p-text");
  await field.fill("Private answer");
  work.repo_id = "different-wiki";
  work.projects[0].title = "Foreign destination";
  work.projects[0].id = "foreign";
  await page.clock.fastForward(3000);
  await expect.poll(() => requests.work).toBe(2);
  expect(await page.evaluate("S.activity.projects.some(p => p.id==='foreign')")).toBe(false);
  await expect(field).toHaveValue("Private answer");
  day.repo_id = "different-wiki";
  delete work.repo_id;
  await page.evaluate("refresh.again()");
  await page.clock.fastForward(3000);
  await expect(field).toHaveValue("Private answer");
  expect(await page.evaluate("S.wrong && S.activity.projects.length===0")).toBe(true);
  expect(requests.posts).toBe(0);
  expect(errors).toEqual([]);
});
