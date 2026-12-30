import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

// The public example has no executor or session. Mount the optional assets in its
// response and exercise the real triggers, authenticated client and operation modal.
const asset = (name: string) => readFileSync(new URL("../../../apps/wiki-desk/" + name, import.meta.url), "utf8");
const day = JSON.parse(asset("example/today.json"));
const repo_id = day.repo_id, target = "opaque<&\"-id", provider_name = "Example runner";
const destination = { id: target, name: "Workshop", provider: "example", provider_name };
const bad = '<img src=x onerror="alert(1)">';
const prompt = "\nInspect the kiln.\n" + bad + "\n" + "x".repeat(400);
const agent = { project: "clay", project_id: "studio", since: "2026-03-18T08:00:00Z", question: 'Choose "glaze" & clay?' };
const item = { kind: "item", id: day.items[0].code };
const action = { kind: "action", id: day.work[0].page_id };
const context = (id: string, enabled = false) => ({
  id, name: id.toUpperCase(), path: "memories/" + id,
  policy: { enabled, target: enabled ? target : "", details: false, sources: false, tools: [] as string[], guidance: "" },
  rules: [{ title: "Always review " + bad, path: "AGENTS.md", url: "javascript:alert(1)" }],
  processes: [{ title: "Check kiln", path: "process.md", url: "https://example.org/process" }],
  tools: [{ id: 'oven"<>', title: "Thermometer", path: "tools.md", url: "" }],
  sources: [{ title: "Guidelines", path: "manual.md", url: "https://example.org/manual" }]
});

type Call = { op: string; project_id: string; ref: unknown; context_id?: string; policy?: ReturnType<typeof context>["policy"] };
type Kind = "item" | "project" | "agent" | "action";
const dialog = (page: Page) => page.locator("#op-dialog");
const op = (page: Page, action: string) => dialog(page).locator(`[data-op="${action}"]`);
const scrollFits = async (page: Page) => {
  expect(await dialog(page).evaluate(d => [d, d.querySelector(".op-scroll")!].every(el => el.scrollWidth <= el.clientWidth))).toBe(true);
};

async function desk(page: Page, language: string, kind: Kind, enabled = true, project = "studio") {
  const list = structuredClone(day);
  list.language = language;
  list.areas = [{ id: "arts", name: "Arts" }];
  list.project_catalog = [{ id: "studio", name: "Studio", area: "arts" }];
  list.items[0].project_id = project;
  list.work[0].project_id = "studio";
  list.needs_you = [agent];
  const calls: Call[] = [], problems: string[] = [];
  const model = {
    repo_id, name: "Studio", title: "Kiln", version: "one", suggested: "kiln",
    contexts: [context("kiln", enabled), context("glaze")],
    destinations: [{ ...destination, id: "other", name: "Other" }, destination],
    receipt: null as null | {state: string; link: string | null}
  };
  const result = {
    error: "", wait: null as Promise<void> | null,
    receipt: { state: "started", link: "t3code://threads/local/example" as string | null }
  };
  page.on("pageerror", error => problems.push(error.message));
  page.on("dialog", d => { problems.push(d.type()); return d.dismiss(); });
  const handle = async (call: Call) => {
    calls.push(call);
    if (result.wait) await result.wait;
    if (result.error) return { error: result.error };
    if (call.op === "preview") return { repo_id, target_name: destination.name, provider_name, ticket: "reviewed", prompt };
    if (call.op === "start") return { repo_id, receipt: result.receipt };
    if (call.op === "configure") {
      model.contexts.find(c => c.id === call.context_id)!.policy = call.policy!;
      model.version = "two";
    }
    return model;
  };
  await page.route("**/*", async route => {
    const url = new URL(route.request().url());
    if (url.hostname !== "127.0.0.1") { problems.push(url.hostname); return route.abort(); }
    if (url.pathname === "/today.json") return route.fulfill({ json: list });
    if (url.pathname === "/answers.js") return route.fulfill({ body: asset("answers.js"), contentType: "text/javascript" });
    if (url.pathname === "/answers.json") return route.fulfill({ json: { repo_id, answers: [], session: true } });
    if (url.pathname === "/operations") {
      expect(route.request().method()).toBe("POST");
      const data = await handle(route.request().postDataJSON());
      if ("error" in data) return route.fulfill({status: 409, json: { error: {code: data.error} }});
      return route.fulfill({json: data});
    }
    if (url.pathname === "/operations.js") return route.fulfill({ body: asset("operations.js"), contentType: "text/javascript" });
    if (url.pathname === "/operations.css") return route.fulfill({ body: asset("operations.css"), contentType: "text/css" });
    if (url.pathname === "/") {
      const response = await route.fetch();
      const body = (await response.text()).replace('<script src="desk.js"',
        '<link rel="stylesheet" href="operations.css"><script src="answers.js" defer></script><script src="operations.js" defer></script><script src="desk.js"');
      return route.fulfill({ response, body });
    }
    return route.continue();
  });
  await page.goto(kind === "item" ? "/#/item/" + item.id : "/#/projects/studio");
  if (kind === "agent") await page.locator('#map [data-do^="pItem:@"]').first().click();
  const parent = page.locator(kind === "item" || kind === "agent" ? "#p-dialog[open]" : "#map .p-project");
  await expect(parent).toBeVisible();
  const origin = kind === "action" ? page.locator("#map .op-row:not(.op-need) .op-trigger").first() : parent.locator(".op-trigger").first();
  await expect(origin).toBeVisible();
  return { origin, calls, problems, model, result, list };
}

test("choose a destination explicitly, review inherited material and propose a change in Portuguese", async ({ page }) => {
  const { origin, calls, problems } = await desk(page, "pt-BR", "project", false);
  const d = dialog(page);
  await expect(origin).toHaveText("Contexto e acessos");
  await origin.click();
  await expect(d.locator("#op-target")).toHaveValue("");
  await expect(d.getByText("Regras herdadas")).toBeVisible();
  await expect(d.locator("li").first()).toContainText(bad);
  await expect(d.locator("li").first().locator("input,a,img")).toHaveCount(0);
  await expect(d.getByRole("link", { name: "Check kiln" })).toHaveAttribute("href", "https://example.org/process");
  await expect(d.getByText("Guidelines")).toBeVisible();
  await expect(d.getByText(/Não concede credenciais/)).toBeVisible();
  await scrollFits(page);
  await d.locator("#op-enabled").check();
  await expect(op(page, "save")).toBeDisabled();
  await d.locator("#op-target").selectOption(target);
  await d.locator("#op-details").check();
  await d.locator("#op-sources").check();
  await d.getByRole("checkbox", { name: "Thermometer" }).check();
  const guide = d.locator("#op-guide");
  await expect(guide).toHaveAttribute("maxlength", "800");
  await guide.fill("Conferir o forno.");
  await d.locator("#op-context").selectOption("glaze");
  await expect(guide).toHaveValue("");
  await expect(d.locator("#op-target")).toHaveValue("");
  await d.locator("#op-context").selectOption("kiln");
  await expect(guide).toHaveValue("Conferir o forno.");
  await op(page, "save").click();
  await expect(op(page, "compose")).toHaveText("Propor ajuste de regra");
  expect(calls).toEqual([
    { op: "inspect", project_id: "studio", ref: null },
    { op: "configure", project_id: "studio", ref: null, context_id: "kiln", version: "one",
      policy: { enabled: true, target, sources: true, details: true, tools: ['oven"<>'], guidance: "Conferir o forno." } }
  ]);
  await op(page, "compose").click();
  await d.locator("#op-note").fill("  ");
  await expect(op(page, "preview")).toBeDisabled();
  await d.locator("#op-note").fill("Revisar prazo");
  await op(page, "preview").click();
  await expect(d.locator("pre")).toHaveJSProperty("textContent", prompt);
  await expect(d.locator("img")).toHaveCount(0);
  await expect(op(page, "start")).toHaveText("Iniciar agora");
  await expect(op(page, "start")).toBeDisabled();
  expect(calls[2]).toEqual({ op: "preview", project_id: "studio", ref: null, version: "two", context_id: "kiln", note: "Revisar prazo" });
  expect(calls).toHaveLength(3);
  await scrollFits(page);
  expect(problems).toEqual([]);
});

test("Resolve preserves the editor across a real refresh and Escape leaves the item open", async ({ page }) => {
  const { origin, calls, problems, list } = await desk(page, "en", "item");
  const d = dialog(page), note = d.locator("#op-note"), previous = page.locator("#p-dialog");
  await expect(origin).toHaveText("Resolve");
  await origin.press("Enter");
  await expect(d.locator(".op-dest")).toContainText("Workshop · Example runner");
  await expect(note).toHaveAttribute("maxlength", "1000");
  const draft = "Use the blue glaze only.";
  await note.fill(draft);
  await note.evaluate((el: HTMLTextAreaElement) => el.setSelectionRange(4, 12, "backward"));
  list.items[0].question = "Different wording";
  await page.evaluate("refresh.again()");
  await expect(note).toBeFocused();
  await expect(note).toHaveValue(draft);
  expect(await note.evaluate((el: HTMLTextAreaElement) => [el.selectionStart, el.selectionEnd, el.selectionDirection])).toEqual([4, 12, "backward"]);
  await op(page, "preview").click();
  await expect(op(page, "start")).toBeDisabled();
  await op(page, "compose").click();
  await expect(note).toHaveValue(draft);
  await op(page, "preview").click();
  await d.locator("#op-reviewed").check();
  await op(page, "start").dblclick();
  await expect(d).toContainText("Request started");
  await expect(d.getByRole("link")).toHaveAttribute("href", "t3code://threads/local/example");
  expect(calls).toHaveLength(4);
  expect(calls[0]).toEqual({ op: "inspect", project_id: "studio", ref: item });
  expect(calls[2]).toEqual({ op: "preview", project_id: "studio", ref: item, version: "one", context_id: "kiln", note: draft });
  expect(calls[3]).toEqual({ ...calls[2], op: "start", ticket: "reviewed" });
  expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage, location.href]))).not.toContain(draft);
  await page.keyboard.press("Escape");
  await expect(d).toHaveCount(0);
  await expect(previous).toBeVisible();
  await expect(origin).toBeFocused();
  expect(problems).toEqual([]);
});

test("Resolver for a wiki action keeps manual review available with no executor", async ({ page }) => {
  const { origin, model, calls, problems } = await desk(page, "es", "action");
  model.destinations = [];
  model.suggested = "";
  await expect(origin).toHaveText("Resolver");
  await origin.click();
  await expect(dialog(page).locator("#op-context")).toHaveValue("");
  await dialog(page).locator("#op-context").selectOption("kiln");
  await expect(dialog(page)).toContainText("No hay destinos disponibles");
  await expect(dialog(page)).toContainText("Reglas heredadas");
  await expect(dialog(page).locator("#op-target")).toBeDisabled();
  await expect(op(page, "preview")).toHaveCount(0);
  await expect(op(page, "compose")).toHaveCount(0);
  await scrollFits(page);
  await page.keyboard.press("Escape");
  await expect(dialog(page)).toHaveCount(0);
  await expect(origin).toBeFocused();
  expect(calls).toEqual([{ op: "inspect", project_id: "studio", ref: action }]);
  expect(problems).toEqual([]);
});

test("Resolver identifies the exact agent question and stops on an uncertain receipt", async ({ page }) => {
  const { origin, calls, result, problems } = await desk(page, "pt", "agent");
  result.receipt = { state: "uncertain", link: "javascript:alert(1)" };
  const d = dialog(page);
  await expect(origin).toHaveText("Resolver");
  await origin.click();
  await op(page, "preview").click();
  await d.locator("#op-reviewed").check();
  await op(page, "start").click();
  await expect(d).toContainText("Início sem confirmação");
  await expect(d.locator("a")).toHaveCount(0);
  await expect(op(page, "start")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await origin.click();
  await expect(d).toContainText("Início sem confirmação");
  await op(page, "settings").click();
  await expect(op(page, "compose")).toHaveCount(0);
  expect(calls[0]).toEqual({ op: "inspect", project_id: "studio", ref: { kind: "agent", id: agent.project, since: agent.since, question: agent.question } });
  expect(calls.filter(c => c.op === "start")).toHaveLength(1);
  expect(problems).toEqual([]);
});

test("a settings conflict keeps local guidance but reloads access choices from the service", async ({page}) => {
  const {origin, result, calls, problems} = await desk(page, "en", "project");
  const d = dialog(page), guide = d.locator("#op-guide"), share = d.locator("#op-details");
  await origin.click();
  await guide.fill("Check the oven.");
  await share.check();
  result.error = "changed";
  await op(page, "save").click();
  await expect(guide).toBeDisabled();
  await op(page, "close").click();
  result.error = "";
  await origin.click();
  await expect(guide).toHaveValue("Check the oven.");
  await expect(share).not.toBeChecked();
  await expect(op(page, "compose")).toBeDisabled();
  await d.locator("#op-context").selectOption("glaze");
  await expect(guide).toHaveValue("");
  await d.locator("#op-context").selectOption("kiln");
  await expect(guide).toHaveValue("Check the oven.");
  await share.check();
  await op(page, "save").click();
  await expect(op(page, "compose")).toBeEnabled();
  expect(calls.at(-1)?.policy).toMatchObject({guidance:"Check the oven.", details:true});
  expect(problems).toEqual([]);
});

test("an uncertain proposal blocks only that change in that context", async ({page}) => {
  const {origin, result, calls, model, problems} = await desk(page, "en", "project");
  model.contexts[1] = context("glaze", true);
  const d = dialog(page), field = d.locator("#op-note");
  await origin.click();
  await op(page, "compose").click();
  await field.fill("Check the oven.");
  result.error = "uncertain";
  await op(page, "preview").click();
  await expect(d).toContainText("Start unconfirmed");
  await op(page, "close").click();
  result.error = "";
  await origin.click();
  await op(page, "compose").click();
  await expect(field).toHaveValue("Check the oven.");
  await op(page, "preview").click();
  await expect(d).toContainText("Start unconfirmed");
  expect(calls.filter(c => c.op === "preview")).toHaveLength(1);
  await op(page, "settings").click();
  await d.locator("#op-context").selectOption("glaze");
  await op(page, "compose").click();
  await expect(field).toHaveValue("");
  await field.fill("Check the oven.");
  await op(page, "preview").click();
  await expect(d.locator("pre")).toHaveText(prompt);
  await op(page, "compose").click();
  await d.locator("#op-context").selectOption("kiln");
  await field.fill("Review delivery times.");
  await op(page, "preview").click();
  await expect(d.locator("pre")).toHaveText(prompt);
  expect(calls.filter(c => c.op === "preview").map(c => c.context_id)).toEqual(["kiln", "glaze", "kiln"]);
  expect(calls.some(c => c.op === "start")).toBe(false);
  expect(problems).toEqual([]);
});

test("a refused or stale preview keeps the draft and never starts the request", async ({ page }) => {
  const { origin, result, calls, problems } = await desk(page, "en", "item");
  await origin.click();
  const d = dialog(page), note = d.locator("#op-note"), message = d.getByRole("status");
  await note.fill("Use the blue glaze.");
  for (const [code, text] of [["secret", "Remove passwords"], ["bad_request", "Check the fields"],
    ["unavailable", "Service unavailable"], ["changed", "request or context changed"]]) {
    result.error = code;
    await op(page, "preview").click();
    await expect(message).toContainText(text);
    await expect(note).toHaveValue("Use the blue glaze.");
    await expect(op(page, "start")).toHaveCount(0);
  }
  await expect(op(page, "preview")).toBeDisabled();
  await op(page, "close").click();
  result.error = "";
  await origin.click();
  await expect(note).toHaveValue("Use the blue glaze.");
  await expect(op(page, "start")).toHaveCount(0);
  for (const [code, text] of [["no_session", "Reopen the Desk"], ["forbidden", "not allowed"]]) {
    await op(page, "close").click();
    await expect(d).toHaveCount(0);
    result.error = code;
    await origin.click();
    await expect(message).toContainText(text);
    await expect(d.locator("textarea")).toHaveCount(0);
  }
  expect(calls.some(c => c.op === "start")).toBe(false);
  expect(problems).toEqual([]);
});

test("a late start after dismissal cannot replace a different dialog or start again", async ({ page }) => {
  const { origin, calls, result, model, problems } = await desk(page, "en", "item");
  await origin.click();
  await op(page, "preview").click();
  await dialog(page).locator("#op-reviewed").check();
  let finish!: () => void;
  result.wait = new Promise<void>(resolve => { finish = resolve; });
  await op(page, "start").click();
  await expect.poll(() => calls.at(-1)?.op).toBe("start");
  await page.keyboard.press("Escape");
  await expect(dialog(page)).toHaveCount(0);
  result.wait = null;
  await origin.click();
  await expect(dialog(page)).toContainText("Start unconfirmed");
  await op(page, "settings").click();
  const guide = dialog(page).locator("#op-guide");
  await guide.fill("Look again later");
  model.receipt = result.receipt;
  finish();
  await page.evaluate("refresh.again()");
  await expect(guide).toBeFocused();
  await expect(guide).toHaveValue("Look again later");
  await expect(op(page, "compose")).toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(dialog(page)).toHaveCount(0);
  await origin.click();
  await expect(dialog(page)).toContainText("Request started");
  await expect(op(page, "start")).toHaveCount(0);
  expect(calls.filter(c => c.op === "start")).toHaveLength(1);
  expect(problems).toEqual([]);
});

test("a long rule list and its scroll position survive a refresh on the board", async ({ page }) => {
  const { origin, model, problems } = await desk(page, "pt", "project");
  const c = model.contexts[0];
  c.rules = Array.from({ length: 40 }, (_, i) => ({ title: "Procedimento " + i, path: "r".repeat(120), url: "" }));
  await origin.click();
  const d = dialog(page), scroll = d.locator(".op-scroll");
  await d.getByText("Regras herdadas · 40").click();
  await d.getByText("Procedimento 39").scrollIntoViewIfNeeded();
  const before = await scroll.evaluate(el => el.scrollTop);
  expect(before).toBeGreaterThan(0);
  await page.evaluate("refresh.again()");
  await expect(d.locator("details[open]")).toHaveCount(1);
  expect(await scroll.evaluate(el => el.scrollTop)).toEqual(before);
  await scrollFits(page);
  expect(problems).toEqual([]);
});

test("an unassigned item cannot borrow a destination from another context", async ({ page }) => {
  const { origin, model, calls, problems } = await desk(page, "pt", "item", false, "");
  model.contexts[1] = context("glaze", true);
  const d = dialog(page);
  await expect(origin).toHaveText("Resolver");
  await origin.click();
  await expect(d.locator("#op-context")).toHaveValue("kiln");
  await expect(d.locator("#op-target")).toHaveValue("");
  await expect(op(page, "preview")).toHaveCount(0);
  await d.locator("#op-enabled").check();
  await expect(op(page, "save")).toBeDisabled();
  await d.locator("#op-target").selectOption(target);
  await op(page, "save").click();
  await expect(d.locator(".op-dest")).toContainText("Workshop · Example runner");
  await op(page, "preview").click();
  await expect(op(page, "start")).toBeDisabled();
  expect(calls.map(c => [c.op, c.project_id, c.ref])).toEqual([
    ["inspect", "~", item], ["configure", "~", item], ["preview", "~", item]
  ]);
  expect(problems).toEqual([]);
});

test("the interface language survives new readings without translating the wiki", async ({ page }) => {
  const { origin, list, calls, problems } = await desk(page, "pt", "project");
  const language = page.locator("#desk-language");
  await expect(language).toHaveValue("pt");
  await expect(origin).toHaveText("Contexto e acessos");
  await language.selectOption("en");
  await expect(origin).toHaveText("Context and access");
  await expect(page.locator("#map .op-need .op-trigger").first()).toHaveText("Resolve");
  await page.evaluate("refresh.again()");
  await expect(language).toHaveValue("en");
  await expect(page.locator("#map h1")).toHaveText("Studio");
  expect(list.language).toBe("pt");
  await page.reload();
  await expect(language).toHaveValue("en");
  await expect(origin).toHaveText("Context and access");
  await language.selectOption("es");
  await expect(origin).toHaveText("Contexto y accesos");
  expect(calls).toHaveLength(0);
  expect(problems).toEqual([]);
});

test("a project request opens Resolve directly, with an unambiguous link action", async ({page}) => {
  const { calls, problems } = await desk(page, "en", "project");
  const request = page.locator('#map .op-need').filter({has: page.locator('[data-do="pItem:' + item.id + '"]')});
  await request.getByRole("button", {name: "Resolve", exact: true}).click();
  await expect(dialog(page).locator("#op-note")).toBeVisible();
  expect(calls[0].ref).toEqual(item);
  await page.keyboard.press("Escape");
  await request.locator('[data-do^="pItem:"]').click();
  const card = page.locator("#p-dialog #card");
  await expect(card.getByRole("button", {name:"Resolve", exact:true})).toHaveCount(1);
  await expect(card.getByRole("link", {name:"Resolve", exact:true})).toHaveCount(0);
  expect(problems).toEqual([]);
});
