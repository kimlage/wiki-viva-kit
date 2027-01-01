"use strict";
const rect = el => el?.getBoundingClientRect(), focusOn = el => el?.focus?.({ preventScroll: true });
const root = document.documentElement, $ = (q, from = document) => from.querySelector(q), $$ = (q, from = document) => [...from.querySelectorAll(q)];
const calm = matchMedia("(prefers-reduced-motion)"), light = matchMedia("(prefers-color-scheme: light)");
const phone = () => innerWidth <= 640, wide = () => innerWidth >= 1100, arr = v => Array.isArray(v) ? v : [];
const BANDS = ["overdue", "today", "tomorrow", "week", "later", "undated"], PLACES = [...BANDS, "withOthers", "snoozed", "answered"];
const S = { view: "today", key: null, band: "all", area: "", q: "", sq: "", behind: true, open: {} };

function apply(data) {
  const version = data?.schema_version;
  if (!/^wiki_today\.v1\b/.test(version || "")) throw Object.assign(new Error("format"), { version });
  speak(globalThis.interfaceLanguage?.(data.repo_id) || data.language); clock(data.now);
  if (S.activity?.data && S.activity.data.agent_scope !== data.agent_scope) S.activity.clear();
  const fresh = data !== S.data, by = new Map(), used = new Set(), here = l => arr(l).filter(k => by.has(k));
  for (const i of arr(data.items)) if (i?.code) {
    const on = k => arr(data[k]).includes(i.code), others = on("with_others"), late = on("left_out_due"), aside = ["answered", "snoozed"].find(on) || others && "withOthers";
    by.set(i.code, {
      ...i, due: i.due || {}, name: plain(i.title || i.code), ask: plain(i.question || i.title || i.code), area: i.context_label || i.context || "",
      others, late, aside, mine: on("front") || late || !aside, pending: on("to_handle"), back: aside === "snoozed" ? i.snoozed_until : i.comes_back
    });
  }
  const first = here(data.front), more = here(S.more).filter(k => by.get(k).mine);
  Object.assign(S, {
    data, by, items: [...by.values()], fresh: data.today === today, batch: first.length || 7, front: more.length ? more : first, tones: new Map(),
    broken: arr(data.warnings).filter(w => w.severity === "error" || w.code === "unread_table").length,
    tables: arr(data.warnings).filter(w => w.code === "unread_table").map(w => `${w.path}:${w.line} · ${w.message}`).join(" ")
  });
  S.mine = S.items.filter(i => i.mine);
  // Stable area colors.
  for (const id of [...new Set([...S.items, ...arr(data.work)].map(i => i.context).filter(Boolean))].sort()) {
    const from = hash(id) % 7, n = [..."0123456"].map(k => (from + +k) % 7).concat(7, 8).find(k => !used.has(k)) ?? from;
    used.add(n); S.tones.set(id, n);
  }
  // A new deadline or history reopens the item.
  S.marks = Object.fromEntries(Object.entries(remember()).filter(([k, m]) => by.has(k) && m.due === deadline(by.get(k))));
  if (!by.has(S.key)) S.key = null;
  drafts.load(fresh);
}
const store = () => `wiki-desk:${S.data.repo_id || ""}:copied`;
const remember = () => { try { return JSON.parse(localStorage.getItem(store())) || {}; } catch { return {}; } };
const keep = () => { try { localStorage.setItem(store(), JSON.stringify(S.marks)); } catch { /* a private window forgets them */ } };

// What is only written stays here, with the mark of the question that was read, until the person gives it or deletes it.
const drafts = {
  all: {}, unsafe: new Set(), days: 30,
  store: () => `wiki-desk:${S.data.repo_id || ""}:drafts`,
  saved() { try { return JSON.parse(localStorage.getItem(this.store())) || {}; } catch { return {}; } },
  keep(l) { try { if (Object.keys(l).length) localStorage.setItem(this.store(), JSON.stringify(l)); else localStorage.removeItem(this.store()); return true; } catch { return false; } },
  load(fresh) {
    const old = Date.now() - this.days * 864e5, disk = this.saved(), was = JSON.stringify(disk);
    for (const k in disk) {
      if (!(disk[k]?.at > old) || typeof disk[k].text !== "string" && !disk[k].hid) delete disk[k];
      else if (this.secret(k)) disk[k] = { at: disk[k].at, hid: true }; // it became private: each window keeps its own text
      else if (fresh && disk[k].hid && S.by.has(k)) delete disk[k];
    }
    if (JSON.stringify(disk) !== was) this.keep(disk);
    for (const k in disk) if (disk[k].hid) { if (this.all[k]) this.all[k].here ||= "hidden"; } else if (!this.all[k]?.here) this.all[k] = disk[k];
    // Each field with this text always shows what would be sent
    if (!S.key) return;
    const text = this.text(S.key), reason = S.panel?.asks === "text";
    if (reason) S.panel.draft = text;
    for (const el of $$(reason ? "#free,#asked" : "#free,#p-text")) if (el.value !== text) el.value = text;
  },
  // Another window changed them. What is only in this one stays
  reload() {
    const disk = this.saved();
    for (const k in this.all) if (!this.all[k].here && !disk[k]) delete this.all[k];
    this.load();
  },
  text(k) { return this.all[k]?.text || ""; },
  // Where a password may be asked for, the text only stays in this window
  secret(k) { const i = S.by.get(k); return !!(i?.private || i?.owner_only); },
  hides(k) { return this.unsafe.has(k) || this.secret(k); },
  set(k, text, mark = S.by.get(k)?.mark) {
    const was = this.all[k];
    this.all[k] = { text, mark: was?.text ? was.mark ?? mark : mark, at: Date.now(), here: was?.here };
    if (!text) this.unsafe.delete(k);
    this.save(k);
  },
  // "here" says why a text is only in this window: it is "hidden", or the browser did not keep it ("lost").
  // While it is hidden, what the disk has is of another window, and stays there
  save(k) {
    const l = this.saved(), d = this.all[k], other = l[k]?.hid || d.here === "hidden" && l[k];
    d.here = other || this.hides(k) ? "hidden" : undefined;
    if (!d.here && d.text) l[k] = d; else if (!other) delete l[k];
    if (!d.text && !l[k]) delete this.all[k];
    if (!this.keep(l) && d.text && !d.here) d.here = "lost";
  },
  // It went to a conversation. It is not a part of the next answer, unless the person changes it or sends it as one
  take(k) { if (this.all[k]) { this.all[k].taken = true; this.save(k); } },
  along(k) { return this.all[k]?.taken ? "" : this.text(k).trim(); }
};
const deadline = i => [i.due.date, i.due.time, i.due.opens, i.snoozed_until, arr(i.history).length].join();
const tone = i => S.tones.get(i.context) ?? 7, starts = i => i.due.opens > today ? i.due.opens : i.due.date;
function band(i) {
  const start = starts(i), n = start && gap(start);
  if (S.fresh && BANDS.includes(i.due.bucket)) return i.due.bucket;
  return !start ? "undated" : n < 0 ? "overdue" : n < 1 ? "today" : n < 2 ? "tomorrow" : n < 8 ? "week" : "later";
}
const place = i => i.mine ? band(i) : i.aside, urgent = i => i.late || ["overdue", "today"].includes(band(i));
const ahead = k => S.front.includes(k), nextOpen = () => S.front.find(k => !S.marks[k]) || null;
function when(i, short) {
  const d = i.due, start = starts(i), date = start && (short ? brief : near)(start), words = short ? "" : plain(d.label), own = S.data.language?.startsWith(lang);
  if (!start) return words && (own || d.raw) ? cap(words) : t("undated");
  if (words && S.fresh && own) return cap(words);
  // In another language or on another day it is worded here, with its note
  return (start === d.opens ? t("opens", { date }) + (words && d.date > start ? `, ${low(t("due", { date: near(d.date) }))}` : "")
    : (band(i) === "overdue" ? t("wasDue", { date }) : d.opens ? t("due", { date }) : cap(gap(start) < 2 ? near(start) : date)) + (d.time ? `, ${hour(d.time)}` : "")) + (/ \([^()]*\)$/.exec(words) || "");
}
// Until its hour, lead with the title.
const lead = i => i.due.time && `${i.due.date}T${i.due.time}` > now() ? i.name : i.ask;
function copiedAt(m) {
  const at = wall(m.at), time = hour(at);
  return t("copiedAt", { when: at.startsWith(today) ? time : `${brief(at)}, ${time}` });
}
const readAt = () => { const at = wall(S.data.now); return t("readAt", { date: near(at), time: hour(at) }); };
const contentDay = () => S.data.content?.oldest_list;
const lastRead = r => r?.success_at || (r?.state === "ok" && r.read_at);
const dots = (...parts) => parts.filter(Boolean).join(" · ");
function contentLine(brief) {
  const from = contentDay();
  return dots(from && t("contentFrom", { date: near(from) }), !from ? readAt() : !brief && !S.fresh && low(readAt()));
}
// The date of a request list, a repository revision and a successful read are independent.
const stampOf = iso => {
  const at = wall(iso);
  return at ? dots(!at.startsWith(today) && brief(at), hour(at)) : "";
};
const term = i => cap(dots(
  i.pending && t("pending"), i.back && low(t("comesBack", { date: near(i.back) })), (starts(i) ? starts(i) !== i.back : !i.back && !i.pending) && low(when(i))
));
const hot = i => urgent(i) && place(i) !== "withOthers" ? "hot" : "";

const paint = (q, html) => {
  const el = $(q); if (!el || el.shown === html) return;
  el.innerHTML = el.shown = html; $$("[data-tone]", el).forEach(e => e.style.setProperty("--a", `var(--tone${e.dataset.tone})`));
};
const say = text => { $("#live").textContent = ""; requestAnimationFrame(() => { $("#live").textContent = text; }); };
const act = (what, html, cls = "", attrs = "") => `<button class="${cls}" data-do="${esc(what)}" ${attrs}>${html}</button>`;
const two = (name, note, cls = "") => `<b>${esc(name)}</b>${note ? `<span class="${cls}">${esc(note)}</span>` : ""}`;
const label = (k, tag = "h3", note = "") => `<${tag} class="label ${note && "aged"}">${h(k)}${note}</${tag}>`, dot = n => `<i class="dot" data-tone="${n}"></i>`;
const input = (id, name) => `${icon("search")}<input id="${id}" type="search" placeholder="${h(name)}" aria-label="${h(name)}" autocomplete="off" spellcheck="false">`;
const color = n => getComputedStyle(root).getPropertyValue(`--tone${n}`).trim();
function figure(name, n, size, cls = "", options = {}) {
  const f = draw(name, color(n), size, { ...options, light: light.matches });
  return `<img class="fig ${cls}" src="${f.src}" width="${f.width}" height="${f.height}" alt="">`;
}
const picture = (i, size, cls, options) => figure(subject(`${i.name} ${i.code}`.replace(/-/g, " "), i.ask, i.code), tone(i), size, cls, options);

function header() {
  const from = contentDay(), behind = S.data.content?.behind, old = !S.fresh || from && from !== today;
  const date = S.fresh && S.data.language?.startsWith(lang) && S.data.today_label || heading(today), on = S.view === "all" ? "today" : S.view;
  const facts = `class="${old ? "old" : ""}">${esc(contentLine(S.board))}</span><span class="lock" title="${h("readOnlyHint")}">${icon("lock")}${h("readOnly")}</span>`
    + (behind > 0 ? `<span class="old">${h("behind", { n: behind })}</span>` : "");
  paint("#date", `<b>${esc(date)}</b><p class="facts"><span id="content-date" ${facts}</p>`); paint("#pin", `<span ${facts}`);
  globalThis.syncStatus?.();
  if (S.board) projectHeader(); else paint("#nav", ["today", "work", "sources"].map(v => act(`view:${v}`, icon(v) + h(v), "", v === on ? 'aria-current="page"' : "")).join(""));
  if (!S.board) paint("#box", input("find", "search"));
  $("#nav").setAttribute("aria-label", t("title")); $("#skip").textContent = t("skip");
  document.title = `${t("title")} · ${date}`; document.body.dataset.view = S.view;
}

function queue() {
  const { mine } = S, left = mine.filter(i => !ahead(i.code));
  const next = mine.find(i => band(i) === "today" && i.due.time && lead(i) === i.name && !S.marks[i.code]);
  const lots = (l, bands) => bands.map(b => [b, l.filter(i => band(i) === b)]).filter(([, l]) => l.length);
  const counts = lots(mine, BANDS.slice(0, 3)).map(([b, l]) => `<span>${l.length} ${low(h(b))}</span>`).join("");
  const stops = S.front.map(k => {
    const i = S.by.get(k), m = S.marks[k], on = S.view === "today" && S.key === k, done = m && copiedAt(m);
    const words = `<span class="when ${hot(i)}">${esc(when(i, !wide()))}</span>${done && wide() ? `<span class="when copied">${esc(done)}</span>` : ""}<span class="short">${esc(i.name)}</span>`;
    return `<li>${act(`go:${k}`, `<span class="node">${picture(i, 2.7)}${m ? `<span class="tick">${icon("check")}</span>` : ""}</span><span class="words">${words}</span>`,
      `stop ${on ? "on" : ""} ${m ? "marked" : ""}`, `data-tone="${tone(i)}" ${on ? 'aria-current="step"' : ""} aria-label="${esc(`${i.name}. ${dots(when(i), done)}`)}"`)}</li>`;
  }).join("");
  const rest = lots(left, BANDS).map(([b, l]) => {
    const dots = l.map(i => act(`go:${i.code}`, "<i></i>", S.marks[i.code] ? "marked" : "", `data-tone="${tone(i)}" aria-label="${esc(i.name)}"`)).join("");
    return `<div>${act(`all:${b}`, `<span>${h(b)}</span><b>${l.length}</b>`, `band ${urgent(l[0]) ? "hot" : ""}`)}<div class="dots">${dots}</div></div>`;
  }).join("");
  // What only waits for an agent is no alarm
  const warn = (to, k, l, cls = l.every(i => i.pending) ? "" : "hot") => l.length ? act(`all:${to}`, `${icon("alert")}<span>${h(k, { n: l.length, what: t(to) })}</span>`, `left-out ${cls}`) : "";
  paint("#queue", `<div class="queue-head"><h2>${h("waiting")}</h2><b class="num">${mine.length}</b><p class="${counts ? "" : "calm"}">${counts || h("calm")}</p>${next ? act(`go:${next.code}`, `<span><b>${hour(next.due.time)}</b> ${esc(next.name)}</span>`, `soon ${ahead(next.code) ? "shown" : ""}`) : ""}</div>`
    + (stops && `<ol class="trail">${stops}</ol>`)
    + warn("all", "warnings", Array(S.broken), "hot") + ["snoozed", "answered"].map(b => warn(b, "asideDue", S.items.filter(i => place(i) === b && urgent(i)))).join("") + warn("all", "leftOut", left.filter(urgent), "hot extra")
    + (S.items.length ? act("all:all", `${icon("list")}<span>${h("seeAll")}</span><b>${S.items.length}</b>`, `see-all ${S.view === "all" ? "on" : ""}`) : "")
    + `<div class="rest">${rest}</div>`);
  $("#queue").setAttribute("aria-label", t("waiting"));
}

const box = (n, buttons = "", id = "") => `<div class="notice ${n.bad ? "bad" : ""}" ${id}>${icon(n.bad ? "alert" : n.icon || "copy")}<p>${two(n.title, n.note)}</p>${buttons}</div>`;
function notice() {
  const n = S.notice, all = Object.keys(S.marks).length;
  return box(n, (n.key && all > 1 ? act("together", icon("copy") + h("copyAll", { n: all }), "quiet") : "")
    + (n.key ? act(`unmark:${n.key}`, icon("back") + h("unmark"), "quiet", 'title="Z" aria-keyshortcuts="Z"') : ""), 'id="notice"');
}
function bar() {
  const at = S.front.indexOf(S.key), step = (by, k, ic, key) => act(`step:${by}`, icon(ic), "ico", `aria-label="${h(k)}" title="${h(k)} (${key})"`);
  return `<div class="bar ${S.listed ? "listed" : ""}">${S.listed ? act("all:keep", icon("back") + h("back"), "back") : ""}`
    + (at >= 0 && S.front.length > 1 ? `${step(-1, "previous", "left", "←")}<span class="muted">${h("of", { n: at + 1, total: S.front.length })}</span>${step(1, "next", "right", "→")}` : "") + "</div>";
}

const GENERAL = { did: "check", ...!globalThis.wikiDelegate && { forMe: "people" }, later: "calendar", drop: "cross" }, ASKS = { date: "calendar", time: "clock", text: "pen" };
function verb() { return "copy"; }
const sender = (i, cls = "") => `<button class="${cls}">${icon(verb(i))}${h(verb(i))}</button>`;
const tile = (n, what, name, note, ic, on, cls) => act(what, two(name, note, cls) + icon(on ? "check" : ic), `answer ${on ? "marked" : ""}`, n < 10 ? `data-n="${n}"` : "");
// The question that the person read, or wrote about, is no longer this one
const stale = i => (verb(i) === "record" || globalThis.wikiDelegate?.ready()) && (S.read?.key === i.code && S.read.mark !== i.mark || drafts.text(i.code) && drafts.all[i.code].mark !== i.mark);
const writing = (i, buttons, words = globalThis.wikiDelegate ? "freeAll" : "free") => `<form class="free" data-form="free"><textarea id="free" rows="2" aria-label="${h(words)}" placeholder="${h(words)}" autocomplete="off"></textarea><div class="free-acts">${buttons}</div></form>`
  + '<p class="muted" id="draft-note"></p>';
const anew = i => `<div class="say"><p>${icon("alert", "amber")}<span>${h("askedAnew")}</span></p></div>${writing(i, act("reread", h("readIt"), "cta"))}`;
function answers(i) {
  if (stale(i)) return anew(i);
  if (S.panel) return question(i);
  const list = arr(i.answers), n = list.length, text = S.marks[i.code]?.text || "", on = name => text.startsWith(name) && /^(?:[,:] |$)/.test(text.slice(name.length));
  const own = list.map((a, k) => tile(k + 1, `answer:${k}`, plain(a.label), plain(a.effect), ASKS[a.asks] || verb(i), on(plain(a.label)))).join("");
  const any = Object.keys(GENERAL).filter(k => !list.some(a => plain(a.label) === t(`a_${k}`))).map((k, x) => {
    const name = t(`a_${k}`), note = t(`a_${k}_note`), at = n + x + 1, what = `general:${k}`;
    return n ? act(what, icon(GENERAL[k]) + two(name, note), "", at < 10 ? `data-n="${at}"` : "") : tile(at, what, name, note, GENERAL[k], on(name));
  }).join("");
  return `<p class="label asks" id="asks">${h("answers")} <span>· ${h(`${verb(i)}_hint`)}</span></p>`
    + `<div class="answers ${n ? "" : "quick"} ${n === 3 || n > 4 ? "" : "two"}" role="group" aria-labelledby="asks">${own || any}</div>${n ? `<div class="general">${any}</div>` : ""}`
    + writing(i, sender(i, "cta") + (globalThis.wikiDelegate?.item(i, true) || ""));
}
function question(i) {
  const along = S.panel.asks !== "text" && verb(i) === "record" && drafts.along(i.code);
  const { name, asks, general } = S.panel, head = h({ date: "whichDay", time: "whichTime", text: general ? "whyDrop" : "whichText" }[asks]);
  const send = sender(i, "cta"), monday = 3 + (12 - day(today).getUTCDay()) % 7;
  const days = [1, 2, monday, monday + 7].map((n, k) => {
    const d = shift(today, n), late = i.due.date >= today && d > i.due.date;
    return tile(k + 1, `day:${d}`, cap(n < 2 ? near(d) : long(d)), late && t("pastDue"), late ? "alert" : "calendar", false, "hot");
  }).join("");
  return `<div class="panel"><div class="panel-head"><h3 tabindex="-1">${esc(name)}: ${head}</h3>${act("close", icon("back") + h("otherAnswers"), "back")}</div>`
    + (asks === "date" ? `<div class="answers days">${days}</div>` : "")
    + (asks === "text" ? `<form data-form="text"><textarea id="asked" rows="3" aria-label="${head}" ${general ? "" : "required"}></textarea><div class="foot">${send}<span class="muted">${general ? h("whyDropNote") : ""}</span></div></form>`
      : `<form class="foot" data-form="${asks}"><label class="other">${h(asks === "date" ? "otherDay" : "whichTime")}<input type="${asks}" id="asked" ${asks === "date" ? `min="${today}"` : ""} required></label>${send}</form>`) + `${along ? `<p>${h("goesAlong")} «${esc(along)}»</p>` : ""}<p class="muted" id="draft-note"></p></div>`;
}

function main(l, name, cls) {
  const to = address(l?.url), ic = !OPENS.test(to) ? "copy" : /^tel:/i.test(to) ? "phone" : /^file:/i.test(to) ? "page" : "out";
  return to && anchor(to, `${icon(ic)}<span>${esc(cap(plain(l.label).replace(/^(?:resolve|resolver)(?:: *|$)/i, "")) || t(name))}</span>`, `class="link ${ic === "copy" ? "" : cls}" title="O" data-main`);
}
const banner = (ic, text, buttons = "", cls = "") => `<div class="say"><p>${icon(ic, cls)}<span>${text}</span></p>${buttons}</div>`;
const unfold = (k, n, cls = "unfold") => act(`unfold:${k}`, h(S.open[k] ? "less" : "more", { n }), cls, `aria-expanded="${!!S.open[k]}"`);
const linkList = l => arr(l).map(x => anchor(x.url, esc(plain(x.label) || x.url))).join(" ");
function checks(list) {
  const times = list.map(c => wall(c.at)), last = times.filter(x => x.startsWith(today) && x[15]).sort().at(-1);
  const rows = list.map((c, k) => {
    const at = times[k], time = at.startsWith(today) && at[15] ? hour(at) : at && brief(at);
    return `<li>${time ? `<time>${esc(time)}</time>` : icon("check")}<span>${inline(c.text)} ${linkList(c.links)}</span></li>`;
  }).join("");
  return phone() ? `<details class="checked"><summary>${h("checked")}: ${list.length}${last ? `, ${hour(last)}` : ""}</summary><ul>${rows}</ul></details>`
    : `<div class="checked">${label("checked")}<ul>${rows}</ul></div>`;
}
function record(r) {
  const at = wall(r.at), own = r.kind === "answered", when = dots(at && near(at) + (at[15] ? `, ${hour(at)}` : ""), r.pending && low(t("pending")));
  return banner(own ? "pen" : "check", `<b>${h(`record_${r.kind}`)}:</b> ${own ? esc(said(r)) : `${inline(r.text)} ${linkList(r.links)}`} <span class="muted">${esc(when)}</span>`);
}
const said = r => [r.label && `${r.label}.`, r.day && long(r.day), hour(r.time), r.text && `«${r.text}»`].filter(Boolean).join(" ");
function card(i) {
  const m = S.marks[i.code], d = i.due, ready = i.complete, gone = arr(i.missing), has = k => gone.includes(k) ? "" : i[k];
  const checked = arr(i.checked), who = i.others && plain(i.waiting_on), next = !ready && i.action?.next_action, head = lead(i), length = head.length;
  const seen = new Set([i.resolve?.url, i.verify?.url, i.page?.url]), more = arr(i.links).filter(l => address(l?.url) && !seen.has(l.url) && seen.add(l.url));
  const dates = arr(d.dates).filter(x => x > d.date + (d.time ? `T${d.time}` : "")).slice(0, 2).map(x => `<span>${esc(cap(near(x)))}${x[15] ? `, ${hour(x)}` : ""}</span>`).join("");
  const meta = (i.area ? `<span><i class="dot"></i>${esc(i.area)}</span>` : "")
    + `<span class="${urgent(i) ? "hot" : ""}">${icon(starts(i) ? "clock" : "calendar")}${esc(when(i))}${d.approximate ? ` (${h("approximate")})` : ""}</span>${dates}`
    + (ready ? "" : `<span class="amber">${icon("alert")}${h("notReady")}</span>`);
  const banners = arr(i.history).map(record).join("") + (m ? banner("copy", h("copiedBefore", { text: m.text, when: copiedAt(m) }), act("again", h("copyAgain"), "sec") + act(`unmark:${i.code}`, h("unmark"), "sec")) : "")
    + (who ? banner("people", h(i.mine ? "followUp" : "withWho", { who })) : "")
    + (i.back ? banner(i.after_due ? "alert" : "calendar", h("comesBack", { date: near(i.back) }) + (i.after_due ? ` · ${low(h("pastDue"))}` : ""), "", i.after_due ? "amber" : "") : "")
    + (!ready && gone.length ? banner("alert", h("missing", { list: join(gone.map(x => t(`missing_${x}`))) }), "", "amber") : "");
  // Preserve the date of a relative question.
  const aged = i.written_at && i.written_at !== today ? ` · ${h("writtenOn", { date: near(i.written_at) })}` : "";
  const why = (has("why") ? `${label("whyNow", "h3", aged)}<p>${inline(i.why)}</p>` : "")
    + (ready || !i.text || has("why") && plain(i.text) === plain(i.why) ? "" : `${label("fullText", "h3", has("why") ? "" : aged)}<div class="md">${markdown(i.text)}</div>`)
    + (next ? `${label("nextStep")}<p class="next">${inline(next)}</p>` : "");
  const line = (k, text) => text ? `<p>${label(k, "b")}${inline(cap(text))}</p>` : "", told = line("iWould", has("recommendation"))
    + line("where", /^(?:answer|reply|respond\w+) (?:here|aqui)\W*$/.test(fold(i.resolve?.text)) ? t(`${verb(i)}_here`) : i.resolve?.text);
  const links = main(i.resolve, "resolve", verb(i) === "record" ? "" : "first") + (i.verify?.url === i.resolve?.url ? "" : main(i.verify, "verify", ""));
  const choices = globalThis.wikiDelegate && arr(i.answers).length, reply = answers(i);
  const origin = `<code>${esc(i.code)}</code>${i.since ? `<span>${h("since", { date: brief(i.since) })}${i.days_open > 0 ? `, ${many("days", i.days_open)}` : ""}</span>` : ""}`
    + (address(i.page?.url) ? anchor(i.page.url, h("page")) : "")
    + (ready && plain(i.text).length > plain(i.why).length + 40 ? `<details><summary>${h("fullText")}</summary><div class="md">${markdown(i.text)}</div></details>` : "")
    + (more.length ? `<details><summary>${h("links")}: ${more.length}</summary><div class="more">${linkList(more)}</div></details>` : "");
  return `<article class="card" id="card" data-tone="${tone(i)}" aria-labelledby="card-title"><div class="card-head">`
    + `<div class="stage">${picture(i, phone() ? 5 : 7.4, "big", { base: 1, ticks: checked.length })}</div><div class="card-title"><p class="meta">${meta}</p>`
    + `<h1 id="card-title" tabindex="-1" class="${length > 130 ? "longer" : length > 62 ? "long" : ""}">${esc(head)}</h1>${head === i.ask ? "" : `<p class="ask">${esc(i.ask)}</p>`}</div></div>`
    + `<div class="body">${banners}<div class="cols ${checked.length ? "" : "one"}"><div class="why ${ready ? "asked" : ""}">${why}</div>${checked.length ? checks(checked) : ""}</div>`
    + `<div class="low">${choices ? reply : ""}${told || links ? `<div class="would"><div>${told || label("where", "b")}</div>${links ? `<div class="links${choices ? "" : " primary"}">${links}</div>` : ""}</div>` : ""}`
    + `${choices ? "" : reply}<div class="origin muted">${origin}</div></div></div></article>`
    + (S.front.length > 1 && ahead(i.code) ? `<div class="phone-foot">${act("step:-1", icon("left") + h("previous"), "sec")}${act("step:1", h("next") + icon("right"), "sec")}</div>` : "");
}

const nextBatch = () => S.mine.filter(i => !ahead(i.code) && !S.marks[i.code]).slice(0, S.batch);
function receipt() {
  const { mine } = S, n = mine.length, keys = Object.keys(S.marks), all = keys.length, some = n && all, more = nextBatch().length, due = mine.find(i => starts(i) && !S.marks[i.code]);
  const rows = keys.map(k => {
    const i = S.by.get(k), m = S.marks[k];
    return `<li>${picture(i, 2.6)}<div class="grow">${two(`${i.name}: ${m.text}`, copiedAt(m))}</div>${act(`unmark:${k}`, h("unmark"), "mini")}</li>`;
  }).join("");
  const image = n ? figure("tree", 0, phone() ? 3.8 : 4.8, "", { base: 1, radius: 5, leaves: mine.slice(0, 66).map(i => color(tone(i))) }) : figure("plant", 6, 8, "", { base: 1 });
  return `<div class="receipt" id="receipt"><div class="picture">${image}</div><h1 tabindex="-1">${some ? many("receipt", all) : h(S.tables ? "partialDesk" : "emptyTitle")}</h1>${esc(S.tables)}`
    + (some ? `<p class="lead">${h("receiptLead", { n })} ${due ? h("nextDue", { date: low(when(due)), title: due.name }) : ""}</p><ul>${rows}</ul>` : "") + '<div class="foot">'
    + (some ? act("together", icon("copy") + (all > 1 ? h("copyAll", { n: all }) : h("copyAgain")), "cta") : "") + (some && more ? act("more", h("keepGoing", { n: more }), "sec") : "")
    + (S.items.length ? act("all:all", h("seeAll"), "sec") : "") + "</div></div>";
}

const source = s => plain(s.title).replace(/^(?:source|fonte|fuente)\s*[-–—:]\s+/i, "");
const matches = (q, ...parts) => fold(q).split(/\s+/).every(w => fold(parts.join(" ")).includes(w));
const inBand = (i, b) => ({ all: true, notReady: !i.complete, copied: !!S.marks[i.code], withOthers: i.others, answered: i.pending || i.aside === b })[b] ?? place(i) === b;
const pick = (b, area) => S.items.filter(i => inBand(i, b) && (!area || i.context === area) && matches(S.q, i.title, i.question, i.why, i.text, i.code, i.area, i.waiting_on, when(i)));
const chip = (what, on, html, n) => act(what, html + (n === undefined ? "" : `<b>${n}</b>`), "", `aria-pressed="${on}" ${n === 0 && !on ? "disabled" : ""}`);
const chips = (k, l) => `<div class="chips" role="group" aria-label="${h(k)}">${l.join("")}</div>`, none = (k, more = "") => `<p class="none">${h(k)}${more}</p>`;
const view = (name, tail = "") => `<div class="view" id="view"><div class="view-head"><h1 tabindex="-1">${h(name)}</h1><span class="muted" id="count"></span>${act("view:today", icon("back") + h("back"), "back")}</div>${tail}<div id="part"></div></div>`;
const STATE = { blocked: ["alert", "amber"], waiting_human: ["people", ""], in_progress: ["turn", ""] };
function fresh(s) { return s.last_read === today; }
// Search keeps its field while results change.
const VIEWS = {
  all: () => [view("allTitle"), () => {
    const l = pick(S.band, S.area).sort((a, b) => PLACES.indexOf(place(a)) - PLACES.indexOf(place(b))), bad = arr(S.data.warnings);
    const names = [...new Map(S.items.filter(i => i.context).map(i => [i.context, i.area]))].sort((a, b) => a[1].localeCompare(b[1]));
    const lots = names.length > 10, size = ([id]) => S.items.filter(i => i.context === id).length, large = [...names].sort((a, b) => size(b) - size(a)).slice(0, 8);
    const areas = lots && !S.open.areas ? names.filter(a => a[0] === S.area || large.includes(a)) : names;
    const rows = l.map((i, x) => {
      const p = place(i), m = S.marks[i.code];
      const head = lead(i), sub = dots(head !== i.ask && i.ask, i.area, i.others && i.waiting_on && t("withWho", { who: plain(i.waiting_on) }), !i.complete && low(t("notReady")));
      const aside = `${m ? `<span class="copied">${esc(copiedAt(m))}</span>` : ""}<span class="${hot(i)}">${esc(term(i))}</span>`;
      return (x && p === place(l[x - 1]) ? "" : label(p, "h2")) + act(`open:${i.code}`, `${picture(i, 1.8)}<span class="grow">${two(head, sub)}</span><span class="aside">${aside}</span>`, "row", `data-tone="${tone(i)}"`);
    }).join("");
    const byDate = ["all", ...PLACES, "notReady", "copied"].map(b => [b, pick(b, S.area).length]).filter(([b, n]) => n || b === S.band || BANDS.includes(b));
    // What could not be read may hide an item, so it comes first
    const notes = bad.length ? `<details class="reads" ${S.broken ? "open" : ""}><summary>${h("warnings", { n: bad.length })}</summary><ul>${bad.map(w => `<li>${esc(w.message)} <span class="muted">${esc([w.path, w.line].filter(Boolean).join(":"))}</span></li>`).join("")}</ul></details>` : "";
    const list = `<div id="rows">${rows || none("noMatch", act("all:all", h("seeAll"), "sec"))}</div>`;
    return [t("of", { n: l.length, total: S.items.length }), chips("byDate", byDate.map(([b, n]) => chip(`band:${b}`, S.band === b, h(b), b === "all" ? undefined : n)))
      + (names.length > 1 ? chips("byArea", areas.map(([id, name]) => chip(`area:${id}`, S.area === id, dot(S.tones.get(id)) + esc(name), pick(S.band, id).length))
        .concat(lots ? unfold("areas", names.length - areas.length, "") : [])) : "")
      + (S.broken ? notes + list : list + notes)];
  }],
  work: () => [view("workTitle"), () => [contentLine(), (S.board ? `<p class="muted">${h("enableAgents")} ${anchor("https://github.com/kimlage/wiki-viva-kit/blob/main/docs/references/guides/work.md#where-it-looks", h("workGuide"))}</p>` : "") + (arr(S.data.work).map(w => {
    const [ic, cls] = STATE[w.state] || ["clock", ""], n = tone(w), name = plain(w.title);
    const fine = dots(w.owner && t("withWho", { who: plain(w.owner) }), w.due && t("due", { date: near(w.due) }), w.updated_at && t("updated", { date: near(w.updated_at) }));
    return `<article data-tone="${n}">${figure(subject(name, w.next_action, w.page_id), n, 2.9, "", { base: 1 })}<div><p class="state ${cls}">${icon(ic)}${h(`state_${w.state}`)}</p><h2>${esc(name)}</h2>`
      + `${label("nextStep")}<p>${w.next_action ? inline(w.next_action) : h("noNextStep")}</p><p class="muted">${esc(fine)}<br>${address(w.url) ? anchor(w.url, h("page")) : ""}</p>${globalThis.wikiDelegate?.action(w) || ""}</div></article>`;
  }).join("") || none("noWork"))]],
  sources: () => [view("sources", `<label class="search">${input("sq", "findSource")}</label>`), () => {
    const all = arr(S.data.sources), off = all.filter(s => !fresh(s)).length, l = all.filter(s => S.sq ? matches(S.sq, s.title, s.group, s.needs) : !S.behind || !fresh(s));
    const rows = l.map((s, x) => {
      const name = source(s), cls = `class="source ${s.needs ? "off" : ""}"`;
      const body = `<span class="badge">${esc([...name][0]?.toUpperCase())}</span><span class="grow">${two(name, plain(s.needs), "amber")}</span><span class="aside">${s.last_read ? esc(cap(near(s.last_read))) : h("neverRead")}</span>`;
      return (s.group && s.group !== l[x - 1]?.group ? `<h2 class="label">${esc(s.group)}</h2>` : "") + (address(s.url) ? anchor(s.url, body, cls) : `<div ${cls}>${body}</div>`);
    }).join("");
    return [t("sourcesRead", { n: all.length - off, total: all.length }),
      chips("sources", [chip("behind:1", S.behind, h("notReadToday"), off), chip("behind:", !S.behind, h("allSources"), all.length)]) + (rows || none(S.sq ? "noMatch" : "allRead"))];
  }]
};

/* The side. No data, no box */
function side() {
  const D = S.data, work = arr(D.work), src = arr(D.sources), off = src.filter(s => !fresh(s)), max = wide() ? 4 : 5, trays = [];
  const lines = (id, l, make) => `<ul class="lines">${l.slice(0, S.open[id] ? 999 : max).map(make).join("")}</ul>` + (l.length > max ? unfold(id, l.length - max) : "");
  const line = (i, name, note, cls) => `<li>${dot(tone(i))}${act(`open:${i.code}`, two(name, note, cls), "grow")}</li>`, tray = (head, body) => trays.push(`<div class="tray"><h2>${head}</h2>${body}</div>`);
  if (work.length && S.view !== "work") tray(act("view:work", `${h("workTitle")}<b>${work.length}</b>${icon("right", "turn")}`, "wide"),
    lines("work", work, w => `<li>${dot(tone(w))}<div class="grow">${two(plain(w.title), plain(w.next_action) || t("noNextStep"))}</div></li>`));
  if (src.length && S.view !== "sources") {
    const names = off.sort((a, b) => !a.needs - !b.needs).slice(0, 4).map(source).concat(off.length > 4 ? low(t("more", { n: off.length - 4 })) : []);
    const ticks = src.map(s => fresh(s) ? "" : s.needs ? "off" : "dim").sort().map(c => `<i class="${c}"></i>`).join("");
    tray(act("view:sources", h("sourcesRead", { n: src.length - off.length, total: src.length }) + icon("right", "turn"), "wide"),
      `<div class="ticks" aria-hidden="true">${ticks}</div><p class="muted">${off.length ? `${h("notReadToday")}: ${esc(join(names))}.` : h("allRead")}</p>`);
  }
  const tabs = [
    ["withOthers", S.items.filter(i => i.others), i => line(i, plain(i.waiting_on) || i.name, `${i.waiting_on ? `${i.name}, ` : ""}${low(when(i))}`)],
    ...["snoozed", "answered"].map(b => [b, S.items.filter(i => inBand(i, b)), i => line(i, i.name, term(i), hot(i))]),
    ["resolved", arr(D.resolved), r => {
      // Deduplicate the title and proof.
      const proof = String(r.evidence ?? ""), bare = text => plain(text).replace(/\.$/, "");
      const at = [...proof.matchAll(/[.!?](?!\S)|$/g)].map(m => m.index + 1).find(n => bare(proof.slice(0, n)) === bare(r.title)), more = proof.slice(at).trim();
      return `<li>${icon("check")}<div class="grow"><b>${at ? inline(proof.slice(0, at)) : esc(plain(r.title))}</b><span>${r.closed_at ? esc(cap(near(wall(r.closed_at)))) + (more ? ". " : "") : ""}${inline(more)}</span></div></li>`;
    }]
  ].filter(x => x[1].length), on = (tabs.find(x => x[0] === S.tab) || tabs[0] || [])[0], heads = tabs.map(([k, l]) => chip(`tab:${k}`, k === on, h(k), l.length)).join("");
  for (const [id, l, make] of tabs) trays.push(`<div class="tray ${id === on ? "" : "off"}" data-tab="${id}"><div class="tabs" role="group">${heads}</div><h2>${h(id)}<b>${l.length}</b></h2>${id === "answered" ? `<p class="muted">${h("pending")}: ${l.filter(i => i.pending).length}</p>` : ""}${lines(id, l, make)}</div>`);
  paint("#side", trays.join("")); $("#side").hidden = !trays.length; $("#desk").classList.toggle("alone", !trays.length);
}

/* Keep keyboard focus when repainting. */
function center() {
  const i = S.by.get(S.key), [shell, part] = (VIEWS[S.view] || (() => [i ? card(i) : receipt()]))();
  const offline = i?.withdrawn && S.view === "today" ? box({ bad: true, title: t("gone") }) : S.offline ? box({ bad: true, title: t(S.wrong ? "otherWiki" : "errorService"), note: readAt() }, act("refresh", h("tryAgain"), "quiet")) : "";
  const asked = $("#asked"), written = asked?.value || asked?.validity.badInput;
  paint("#center", `<div id="top"></div>${shell}`); paint("#top", offline + (S.notice ? notice() : i && !part ? bar() : ""));
  // Keep the field, cursor and partial dates.
  if (written && !asked.isConnected) $("#asked")?.replaceWith(asked);
  if (!asked && S.panel?.draft && $("#asked")) $("#asked").value = S.panel.draft;
  if (part) { const [count, html] = part(); $("#count").textContent = count; paint("#part", html); }
  draftNote();
  for (const [id, value] of [["find", S.q], ["sq", S.sq], ["free", drafts.text(S.key)]]) { const el = $(`#${id}`); if (el && el !== document.activeElement) el.value = value || ""; }
}
function draftNote() {
  const box = $("#draft-note"), i = S.by.get(S.key), text = i && drafts.text(S.key);
  if (!box || !i) return;
  const buttons = stale(i) ? "" : globalThis.wikiDelegate?.ready() && !S.panel ? $("#card .free .cta") ? "twoWays" : "delegateWay" : verb(i) === "record" ? "oneWay" : "";
  const words = !text ? buttons : drafts.all[S.key].taken ? "draftTaken" : drafts.hides(S.key) || drafts.all[S.key].here ? "draftHere" : "draftKept";
  box.textContent = words && t(words);
}
// The words of a list that opens may count what is in it, so the lists of a project also have a name
const nameOf = d => d.dataset.name || $("summary", d)?.textContent;
function render() {
  if (S.view === "today" && S.key && S.read?.key !== S.key) S.read = { key: S.key, mark: S.by.get(S.key)?.mark };
  const el = document.activeElement;
  const selection = el?.selectionStart != null ? [el.selectionStart, el.selectionEnd, el.selectionDirection] : null;
  const open = $$("details[open]").map(d => [d, nameOf(d)]);
  header();
  if (S.board) S.board.show(); else { queue(); center(); side(); layGround(); }
  for (const [node, name] of open) if (!node.isConnected && name) {
    const same = $$("details").filter(d => nameOf(d) === name);
    if (same.length === 1) same[0].open = true;
  }
  globalThis.wikiVivaDesk?.update();
  if (!el || el === document.activeElement || S.board?.recover?.(el)) return;
  const by = ["do", "places", "delegate"].find(k => el.dataset[k]);
  const alike = by ? $$(`[data-${by}="${CSS.escape(el.dataset[by])}"]`) : el.matches("summary") ? $$("summary").filter(x => nameOf(x.parentElement) === nameOf(el.parentElement))
    : el.matches("a[href]") ? $$("a").filter(x => x.href === el.href) : [];
  // What went into a closed list waits behind the name of that list
  const shut = x => !x?.matches("summary") && x?.closest("details:not([open])"), seen = alike.filter(x => x.offsetParent && !shut(x));
  const again = el.id ? $(`#${el.id}`) : seen.find(x => x.textContent === el.textContent) || seen[0];
  focusOn(again || shut(alike[0])?.querySelector("summary") || $("#center h1") || $("#map h1"));
  if (again && selection && again.value === el.value && again.selectionStart != null) again.setSelectionRange(...selection);
}
let laid = 0;
const layGround = () => { laid = laid || requestAnimationFrame(() => { laid = 0; pave(); }); };
function pave() {
  if (S.board) return;
  const canvas = $("#ground"), box = rect($("#desk")), r = rect($(".stage"));
  const stops = $$(".stop").map(b => {
    const n = rect($(".node", b));
    return { x: n.left + n.width / 2 - box.left, y: n.bottom - box.top - 9, color: color(b.dataset.tone), on: b.classList.contains("on") };
  });
  const stage = r && { x: r.left + r.width / 2 - box.left, y: r.bottom - box.top - r.height * .27, r: r.width * .68, color: color($("#card").dataset.tone) };
  canvas.hidden = phone() || !stops.length && !stage;
  if (canvas.hidden) return;
  const width = Math.min(rect($("#center")).right - box.left + 24, box.width), height = Math.max(stops.length ? stops.at(-1).y + 60 : 0, stage ? stage.y + stage.r * .5 + 40 : 0);
  ground(canvas, { stops, stage, wide: wide(), light: light.matches, width: Math.round(width), height: Math.round(height) });
}

const nodeOf = k => k && rect($(`.stop[data-do="go:${CSS.escape(k)}"] .node`)), mid = r => [r.left + r.width / 2, r.top + r.height / 2];
function trace() {
  const to = S.view !== "today" ? `#/${S.view}` : S.key ? `#/item/${encodeURIComponent(S.key)}` : "#/";
  try { if (location.hash !== to) history.pushState({ listed: S.listed }, "", to); } catch { /* a file may refuse it */ }
}
function settle() {
  const at = $(phone() ? "#queue" : "#center"); focusOn($("#center h1"));
  if (rect(at).top < (phone() ? 46 : -10)) at.scrollIntoView({ block: "start" });
}
const enter = () => calm.matches || $$("#card .card-title,#card .body,#receipt,#view").forEach(el => el.animate(
  [{ transform: "translateY(12px)", opacity: 0 }, {}], { duration: 280, delay: 60, easing: "cubic-bezier(.2,.8,.3,1)", fill: "backwards" }));
function climb(from) {
  const big = $(".big");
  if (!big || !from?.width || calm.matches) return;
  const [a, b] = mid(from), [c, d] = mid(rect(big));
  big.animate([{ transform: `translate(${a - c}px,${b - d}px) scale(.26)` }, {}], { duration: 420, easing: "cubic-bezier(.3,.6,.2,1)", fill: "backwards" });
}
function go(view, key = S.key, listed = false) {
  const from = view === "today" && nodeOf(key);
  if (view !== "today" || S.view !== "today") S.picked = view === "today" && S.view === "all"; // from the list, which is where it goes back
  Object.assign(S, { view, key: S.by.has(key) ? key : nextOpen(), listed, panel: null, notice: null });
  render(); trace(); enter(); climb(from); settle();
}
function step(by) {
  const l = S.front, at = l.indexOf(S.key);
  if (l.length) go("today", l[at < 0 ? (by > 0 ? 0 : l.length - 1) : (at + by + l.length) % l.length]);
}
function route() {
  const [, name, code] = /^#\/(all|work|sources|item)(?:\/(.+))?$/.exec(location.hash) || [], key = decode(code || ""), known = S.by.has(key);
  Object.assign(S, {
    view: VIEWS[name] ? name : "today", key: known ? key : nextOpen(), panel: null, listed: !!history.state?.listed || known && !ahead(key),
    notice: name === "item" && !known ? { title: t("gone"), bad: true } : null
  });
}

async function copy(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* the older way below */ }
  const area = document.createElement("textarea"), back = document.activeElement; let ok = false;
  area.value = text; area.className = "sr"; area.readOnly = true; document.body.append(area); area.select();
  try { ok = document.execCommand("copy"); } catch { /* the text is shown instead */ }
  area.remove(); focusOn(back);
  if (!ok) { set("notice", { bad: true, title: text, note: t("copyFailed") }); getSelection().selectAllChildren($("#notice b")); say(t("copyFailed")); }
  return ok;
}
// Another program opens its own link. This window only knows whether the focus left it
const LEFT = 1500;
async function openApp(link) {
  let left = false;
  const gone = () => { left = true; };
  addEventListener("blur", gone); document.addEventListener("visibilitychange", gone);
  Object.assign(document.createElement("a"), { href: link }).click();
  await new Promise(done => { setTimeout(done, LEFT); });
  removeEventListener("blur", gone); document.removeEventListener("visibilitychange", gone);
  return left || document.hidden || !document.hasFocus();
}
// While a card leaves, nothing else is taken from it
const going = new Set();
const held = () => S.view === "today" && going.has(S.key);
async function answer(name, kind, value) {
  const { key } = S, due = deadline(S.by.get(key)), words = kind === "text" ? value.replace(/\s+/g, " ") : value && (kind === "date" ? exact : hour)(value);
  const text = [name, words].filter(Boolean).join(kind === "text" ? ": " : S.panel?.general ? " " : ", "), line = `${key}: ${text}`;
  leave(async () => {
    if (!await copy(line)) return;
    S.marks[key] = { text, due, at: new Date().toISOString() }; keep(); say(`${t("copied")}. ${line}`);
    return { key, title: line, note: t("copiedNote") };
  }, kind === "text" ? value : "");
}
// The item leaves once its answer is taken, and the next one comes
async function leave(take, sent = "") {
  const { key, listed, front } = S, from = rect($(".big")); let fly;
  if (held()) return;
  going.add(key); const notice = await take();
  if (!notice) return going.delete(key);
  if (sent && drafts.text(key).trim() === sent.trim()) drafts.set(key, ""); // what was written since, or for a conversation, stays
  if (S.board) { going.delete(key); return S.board.stay(notice); }
  const moved = (el, frames, duration, easing) => el.animate(frames, { duration, easing, fill: "forwards" }).finished.catch(() => {});
  const big = S.view === "today" && S.key === key && $(".big"); // a reading may have painted it again meanwhile
  if (!calm.matches && big) {
    fly = big.cloneNode(); fly.className = "fly"; document.body.append(fly);
    Object.assign(fly.style, { left: `${from.left + scrollX}px`, top: `${from.top + scrollY}px`, width: `${from.width}px`, height: `${from.height}px` });
    await moved($("#card"), [{}, { transform: "scale(.97)", opacity: 0 }], 150, "ease-in");
  }
  going.delete(key);
  if (S.view !== "today" || S.key !== key) { fly?.remove(); return render(); }
  Object.assign(S, {
    panel: null, listed: false, notice, view: listed ? "all" : "today",
    key: front.slice(front.indexOf(key) + 1).concat(S.front).find(k => ahead(k) && !S.marks[k]) || null
  });
  const next = !listed && nodeOf(S.key); render(); trace(); settle();
  if (!fly) return;
  enter(); climb(next); $("#notice").classList.add("lands");
  // Fly back to the queue or notice.
  const stop = !phone() && nodeOf(key), to = stop && stop.top > 0 && stop.bottom < innerHeight ? stop : rect($("#notice .i")), [a, b] = mid(from), [c, d] = mid(to), x = c - a, y = d - b;
  await moved(fly, [
    {}, { transform: `translate(${x * .42}px,${y * .42 - 70}px) scale(.62)`, opacity: 1, offset: .45 }, { transform: `translate(${x}px,${y}px) scale(.18)`, opacity: .9 }
  ], 560, "cubic-bezier(.5,.05,.25,1)");
  fly.remove();
}
const byTime = () => Object.entries(S.marks).sort((a, b) => a[1].at < b[1].at ? -1 : 1);
function choose(name, asks, general) {
  if (!asks) return answer(name);
  S.panel = { name, asks, general, item: S.by.get(S.key), draft: asks === "text" && drafts.text(S.key) }; render();
  focusOn($("#asked[type=time],textarea#asked") || $(".panel h3"));
  $(".panel").scrollIntoView({ block: "nearest", behavior: calm.matches ? "auto" : "smooth" });
}

function sameWiki(data) {
  S.repo ??= data.repo_id;
  if (data.repo_id !== S.repo) {
    S.wrong = S.offline = true;
    S.activity?.clear();
    throw Object.assign(Error(), {note: t("otherWiki")});
  }
  return data;
}
async function read() {
  const inside = $("#today-data");
  if (inside) { S.embedded = true; return JSON.parse(inside.textContent); }
  const reply = await fetch("today.json", { cache: "no-store", signal: AbortSignal.timeout(3e4) }), body = await reply.json().catch(() => null);
  if (!reply.ok || !body) throw Object.assign(new Error("service"), { note: body?.error?.message });
  return sameWiki(body);
}
// Polls share a read. Retries share the next one.
function readings(state, load) {
  const start = () => state.busy ||= load().finally(() => { state.busy = null; });
  start.again = async () => { await state.busy; return start(); };
  return start;
}
// The open item stays when it leaves the list: the next one would take its answer. All the rest advances.
function renew(data) {
  const was = S.key, item = S.view === "today" && S.by.get(was);
  apply(data);
  if (item && !S.by.has(was)) { S.key = was; S.by.set(was, { ...item, withdrawn: true }); return true; }
}
const refresh = readings(S, async () => {
  S.readAt = Date.now();
  try {
    const next = await read(), was = S.key; S.wrong = S.offline = false;
    if (!renew(next) && !S.key && S.view === "today" && (was || !byTime()[0])) S.key = nextOpen();
  } catch { S.offline = true; }
  render();
});
async function boot() {
  S.bootFailed = false; speak(navigator.language); paint("#center", none("loading"));
  try { apply(await read()); S.wrong = S.offline = false; S.readAt = Date.now(); route(); render(); enter(); } catch (e) {
    S.bootFailed = Date.now();
    const why = e.message === "format" ? t("errorFormat", { version: e.version || "?" }) : e.note || t("errorService");
    paint("#center", `<div class="view" id="view" role="alert"><h1>${h("errorTitle")}</h1><p class="none">${esc(why)}${act("boot", h("tryAgain"), "cta")}</p></div>`);
    globalThis.wikiVivaDesk?.update("reading");
  }
}

const on = addEventListener;
const set = (k, v) => { S[k] = v; render(); };
const DO = {
  boot, sync: globalThis.syncNow, refresh: refresh.again, skip: () => focusOn($("#center h1")), step: n => step(+n), go: k => go("today", k), open: k => go("today", k, S.view === "all" || !ahead(k)),
  view: v => go(v, v === "today" && (S.marks[S.key] || !ahead(S.key)) ? nextOpen() : S.key),
  all: b => { if (b !== "keep") Object.assign(S, { band: b, area: "", q: "" }); go("all"); },
  band: b => set("band", b), area: a => set("area", S.area === a ? "" : a), tab: k => set("tab", k), behind: v => { S.sq = ""; set("behind", !!v); },
  unfold: k => { S.open[k] = !S.open[k]; render(); }, close: () => { set("panel", null); focusOn($("#card .answers button")); },
  reread: () => {
    const i = S.by.get(S.key), d = drafts.all[S.key];
    S.read = { key: S.key, mark: i.mark }; S.panel = null; if (d) { d.mark = i.mark; drafts.save(S.key); }
    render(); focusOn($("#free"));
  },
  answer: k => { const a = arr(S.by.get(S.key).answers)[k]; choose(plain(a.label), ASKS[a.asks] && a.asks); },
  general: k => choose(t(`a_${k}`), { later: "date", drop: "text" }[k], true),
  day: d => answer(S.panel.name, "date", d), again: () => answer(S.marks[S.key].text),
  unmark: k => {
    k = k || byTime().at(-1)?.[0]; if (!S.marks[k]) return;
    delete S.marks[k]; keep(); go("today", k, !ahead(k)); say(t("unmarked"));
  },
  together: async () => {
    const l = byTime(), title = many("receipt", l.length);
    if (await copy(l.map(([k, m]) => `${k}: ${m.text}`).join("\n"))) { set("notice", { title, note: t("copiedNote") }); say(`${t("copied")}. ${title}`); }
  },
  more: () => { S.front = S.more = nextBatch().map(i => i.code); go("today", S.front[0]); },
  path: async url => {
    const title = url.replace(/^file:\/\/(?:localhost)?(.+)/i, (_, file) => decode(file)), note = t("pathCopied");
    if (await copy(title)) { set("notice", { title, note }); say(note); }
  }
};
on("click", e => {
  const b = e.target.closest("[data-do]"), [, name, arg] = /^(\w+):?(.*)$/s.exec(b?.dataset.do) || [];
  if (b?.href) e.preventDefault();
  // Ignore a double answer.
  if (b && !held() && !(e.detail > 1 && /^(?:answer|general|day|undo|reread)$/.test(name))) DO[name](arg);
});
on("submit", e => {
  e.preventDefault(); const kind = e.target.dataset.form, field = $("input,textarea", e.target), value = field.value.trim();
  if (!kind) return $(S.board ? "#map button" : "#rows .row")?.focus();
  if (kind === "free") return value && !stale(S.by.get(S.key)) ? answer("", "text", value) : field.focus();
  if (value || S.panel.general) answer(S.panel.name, kind, value);
});
on("input", ({ target: { id, value } }) => {
  if (id === "free") { drafts.set(S.key, value); draftNote(); }
  // One text for each item, wherever it is written
  if (id === "asked" && S.panel) { S.panel.draft = value; if (S.panel.asks === "text") { drafts.set(S.key, value); draftNote(); } }
  if (id === "sq") { S.sq = value; center(); }
  if (id !== "find") return;
  S.q = value;
  if (S.view === "all") center(); else { Object.assign(S, { view: "all", band: "all", area: "", notice: null, panel: null, listed: false }); render(); trace(); }
});
on("keydown", e => {
  const at = document.activeElement, field = at.matches("input,textarea"), hold = () => e.preventDefault(), mod = e.metaKey || e.ctrlKey;
  // Where the text would be recorded, Enter only makes a new line
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing
    && (at.id === "free" ? (mod || S.data && verb(S.by.get(S.key)) !== "record") && $("#card .free .cta") : mod && at.matches("textarea#asked"))) { hold(); return at.form.requestSubmit(); }
  if (e.repeat && field && !at.value && !e.key[1]) hold(); // held since it opened the field, it types nothing there
  if (!S.data || at.matches("select") || held() || mod || e.altKey || e.repeat && !/^(?:Arrow|[jk]$)/.test(e.key)) return;
  const k = e.key.length > 1 ? e.key : e.key.toLowerCase(), rows = $$("#rows .row"), down = /Down|Right|j/.test(k);
  if (field) {
    if (k === "Escape") { if (S.view === "all") DO.view("today"); else at.blur(); } else if (k === "ArrowDown" && rows.length) { hold(); rows[0].focus(); }
  } else if (k === "/") { hold(); if (phone() && S.view === "today") go("all"); $(S.view === "sources" ? "#sq" : "#find").focus(); }
  else if (k === "Escape") { if (S.panel) DO.close(); else if (S.view !== "today") DO.view("today"); else if (S.listed) go("all"); }
  else if (k === "z") DO.unmark(); else if (k === "o") $("#card [data-main]")?.click();
  else if (/^[1-9]$/.test(k)) { hold(); const el = $(`#card [data-n="${k}"]`); if (el) verb(S.by.get(S.key)) === "record" ? el.focus() : el.click(); } // it would be recorded
  else if (!/^(Arrow\w+|[jk])$/.test(k)) return;
  else if (S.view === "today" || S.view === "agent") { hold(); step(down ? 1 : -1); }
  else if (rows.length && !/Left|Right/.test(k)) { hold(); rows[Math.max(0, Math.min(rows.length - 1, rows.indexOf(at) + (down ? 1 : -1)))].focus(); }
});
let width = innerWidth;
const again = () => S.data && render();
light.onchange = again;
on("resize", () => { if (innerWidth !== width) { width = innerWidth; again(); } });
on("scroll", () => root.classList.toggle("past", scrollY > 50), { passive: true });
on("popstate", () => { if (S.data) { route(); render(); settle(); } });
on("storage", e => { if (S.data && [store(), drafts.store()].includes(e.key)) { if (e.key !== store()) drafts.reload(); renew(S.data); render(); } });
// A local day read asks for the approved revision. Keep it independent of Work and source status.
function due(wake = false) {
  if (document.hidden) return;
  if (!S.data) { if (S.bootFailed && (wake || Date.now() - S.bootFailed >= 1e4)) boot(); return; }
  const turned = now().slice(0, 10) !== today;
  if (turned) { clock(S.data.now); S.fresh = S.data.today === today; }
  if (turned || wake || S.minute !== now()) { S.minute = now(); render(); }
  if (!S.embedded && (turned || Date.now() - S.readAt >= (wake ? 2000 : S.offline ? 5000 : 30000))) refresh();
}
document.addEventListener("visibilitychange", () => due(true));
on("online", () => due(true));
on("pageshow", e => { if (e.persisted) due(true); });
setInterval(() => due(), 2500);
globalThis.withAnswers?.(); withProjects(); globalThis.withWork?.(); boot();
