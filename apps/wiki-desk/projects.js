/* A single list of requests, seen by project or by date. Older day files and wikis
   without areas keep their day view, with a link here if they have a catalogue. */
"use strict";
Object.assign(DESK_STRINGS, {
"respondHere":["Reply","Responder","Responder"],
"conversation":["Agent replies","Respuestas a agentes","Respostas aos agentes"],
"checkReply":["Check delivery","Comprobar envío","Conferir envio"],
"replyDone":["Sent","Enviada","Enviada"],
"projects":["Projects","Proyectos","Projetos"],
"dates":["Deadlines","Plazos","Prazos"],
"yourDesk":["Your desk","Tu mesa","Central"],
"projectGone":["This project is not here any more","Este proyecto ya no está aquí","Este projeto não está mais aqui"],
"quickFind":["Search","Buscar","Buscar"],
"deskSearch":["Search the desk","Buscar en la mesa","Buscar na Central"],
"unassigned":["Unassigned","Por clasificar","A classificar"],
"dueNow":["Due now","Para ahora","Para agora"],
"overall":["{n} total","{n} en total","{n} no total"],
"requests_one":["1 request","1 pedido","1 pedido"],
"requests_other":["{n} requests","{n} pedidos","{n} pedidos"],
"crew_one":["1 agent","1 agente","1 agente"],
"crew_other":["{n} agents","{n} agentes","{n} agentes"],
"halted_one":["1 stalled","1 detenido","1 parado"],
"halted_other":["{n} stalled","{n} detenidos","{n} parados"],
"moreProjects_one":["1 more project","1 proyecto más","Mais 1 projeto"],
"moreProjects_other":["{n} more projects","{n} proyectos más","Mais {n} projetos"],
"nowWork":["In progress","En marcha","Em andamento"],
"changes":["What changed","Qué cambió","O que mudou"],
"upNext":["Up next","Después","Depois"],
"connected":["Connected projects","Proyectos relacionados","Projetos ligados"],
"chats":["Conversations","Conversaciones","Conversas"],
"proposals":["Proposals","Propuestas","Propostas"],
"stepsToday":["Tasks completed today","Tareas terminadas hoy","Tarefas concluídas hoje"],
"beforeVisit":["Before your visit","Antes de tu visita","Antes da sua visita"],
"noWaiting":["No requests in this list","Sin pedidos en esta lista","Nenhum pedido nesta lista"],
"agentRequest":["Agent request","Pedido del agente","Pedido do agente"],
"earlier":["Earlier requests","Pedidos anteriores","Pedidos anteriores"],
"maybe":["You may have answered","Tal vez ya respondiste","Talvez já respondido"],
"already":["I already answered","Ya respondí","Já respondi"],
"keepOpen":["Still open","Sigue pendiente","Ainda vale"],
"reviewing":["To check on this device","Para verificar en este dispositivo","Em conferência neste aparelho"],
"restore":["Put back","Restaurar","Devolver à lista"],
"prepare":["Prepare a reply","Preparar respuesta","Preparar resposta"],
"chooseChat":["Choose a conversation","Elige una conversación","Escolha a conversa"],
"unsent":["Still to send","Falta enviar","Falta enviar"],
"draftHint":["Open the conversation and send the text there. The request stays here.","Abre la conversación y envía el texto allí. El pedido sigue aquí.","Abra a conversa e envie o texto por lá. O pedido continua aqui."],
"noChat":["No conversation linked. The text stays here.","Sin conversación vinculada. El texto se queda aquí.","Sem conversa vinculada. O texto fica aqui."],
"moreOptions":["More options","Más opciones","Mais opções"],
"copyReply":["Copy the reply text","Copiar el texto de la respuesta","Copiar o texto da resposta"],
"openChat":["Open conversation","Abrir conversación","Abrir conversa"],
"closeItem":["Close","Cerrar","Fechar"],
"pReadHint":["Read only. Open the desk from your shortcut to answer.","Solo lectura. Abre la mesa desde tu acceso directo para responder.","Só leitura. Abra a Central pelo atalho para responder."],
"workRead":["Activity at {time}","Actividad a las {time}","Atividade às {time}"]
});

function projectHeader() {
  document.body.classList.add("p-desk");
  const page = S.view === "work" || S.view === "sources" ? S.view : S.board.dates ? "dates" : "projects";
  paint("#nav", [["projects", "list"], ["dates", "calendar"], ["work", "work"], ["sources", "sources"]].map(([v, ic]) =>
    act(["work","sources"].includes(v) ? `view:${v}` : `board:${v}`, icon(ic) + h(v), "", v === page ? 'aria-current="page"' : "")).join(""));
  paint("#box", input("p-find", "deskSearch"));
  if (phone()) $("#p-find").placeholder = t("quickFind");
  $("#date b").textContent = "Wiki Viva";
  for (const e of $$(".lock")) e.title = t("pReadHint");
}

function withProjects() {
  const was = { route, trace, settle, answer, answers, bar, step, queue, view: DO.view };
  const map = document.createElement("div"), panel = document.createElement("dialog");
  map.id = "map"; panel.id = "p-dialog"; panel.setAttribute("aria-labelledby", "card-title");
  const board = { show, finish, stay, recover, said, went: (ref, text) => { const k = keyFor(ref); if (k) agentDrafts.went.set(k, text); }, left: ref => forgotten(ref) && [...model.rows, ...model.held].find(r => !r.item && r.project === ref.id && r.question === ref.question)?.key, total: () => requests().filter(r => !checking(r) && !r.sent).length };
  const expanded = new Set(), hints = new Map(), scenes = new Map();
  // What is written for an agent stays in this window. What is written for an item is a draft of the page
  const agentDrafts = new Map();
  agentDrafts.went = new Map(); // what is already in a conversation, or was copied for one
  let id = "", filter = "", query = "", origin, agent, sequence = [], model, lastVisit;
  // The short key in a link is not a safe identity for a private draft.
  const draftId = r => r?.item ? r.key : r && JSON.stringify([r.project, r.link, r.question, r.since, r.event]);
  const replies = globalThis.withReplies?.(() => agent, draftId, agentDrafts);
  const available = () => arr(S.data?.project_catalog).length || arr(S.data?.areas).length;
  const inCard = () => S.view === "today" || S.view === "agent";
  const chat = url => /^t3code:\/\/threads\/[\w:.%~-]+\/[\w:.%~-]+$/.test(url || "");
  const open = (url, html, cls = "") => chat(url) ? `<a class="${cls}" href="${esc(url)}">${html}</a>` : anchor(url, html, `class="${cls}"`);
  const stamp = stampOf;
  const activity = () => S.activity?.data;
  const incomplete = () => S.offline || S.activity?.off || S.activity?.blocked || ["partial", "unread"].includes(S.data.agents?.state);
  board.incomplete = incomplete;
  board.blocking = () => requests().filter(r => !r.item && r.blocking && !r.sent && !checking(r)).length;
  const incoming = globalThis.watchRequests?.(draftId) || (() => arr(S.data.needs_you));
  const whenAsked = r => r.item ? when(r.item, true) : dots(t("agentRequest"), stamp(r.since));
  const hintKey = r => JSON.stringify([r.key, r.item?.mark, r.maybe_answered?.at, r.question]);
  const checking = r => hints.get(hintKey(r)) === "check";
  const fromDay = i => ({ code: i.code, key: i.code, item: i, question: i.ask, project_id: i.project_id ?? i.project, maybe_answered: i.maybe_answered });
  // The day owns requests (including agents). The activity feed only adds work.
  // An optimistic save or undo changes S.mine before the next full day arrives.
  function requests() {
    const current = incoming(), linked = new Map(current.filter(n => n.code).map(n => [n.code, n]));
    const list = S.mine.map(i => {
      const n = linked.get(i.code);
      return { ...fromDay(i), ...n, bucket: band(i) };
    });
    return list.concat(current.filter(n => !n.code).map(n => ({
      ...n, sent:replies?.sent(n), key: `@${hash(draftId(n))}`, bucket: "undated"
    })));
  }
  const nowDue = r => ["today", "overdue"].includes(r.bucket);
  const empty = () => S.tables ? "partialDesk" : "noWaiting";
  const rank = p => p.rows.some(r => r.bucket === "overdue") ? 0 : p.rows.some(nowDue) ? 1 : p.stopped ? 2 : p.running ? 3 : 4;
  const unplaced = "~", other = { id: unplaced, area: unplaced };
  function group() {
    const day = S.data, work = activity(), areas = new Map(arr(day.areas).map(a => [a.id, { ...a, members: [] }]));
    const all = new Map(), incoming = requests(), rows = incoming.filter(r => !r.sent && !checking(r)), conversations = new Map();
    for (const p of [...arr(day.project_catalog), { ...other, name: t("unassigned") }]) {
      const hue = /^#[a-f\d]{6}$/i.test(p.color) ? p.color : color(hash(p.id) % 7);
      const shape = /^\d /.test(p.figure) || Object.hasOwn(FRONT, p.figure) || Object.hasOwn(WORDS, p.figure) || ABSTRACT.includes(p.figure) ? p.figure : subject(p.name, "", p.id);
      if (/^\d /.test(shape)) FRONT[shape] = shape;
      all.set(p.id, { ...p, hue, shape, rows: [], aside: [], tasks: [], actions: [], news: [], sources: [], chats: [], links: new Map(), proposals: new Map() });
    }
    const owner = r => all.get(r.project_id) || all.get(unplaced);
    for (const p of arr(S.activity?.projects)) {
      conversations.set(p.id, p);
      owner(p).chats.push(p);
    }
    function connect(r, c) {
      if (!c || owner(r) === owner(c) || !all.has(c.project_id) || !all.has(r.project_id)) return;
      const a = owner(r), b = owner(c), title = r.title || r.question;
      a.links.set(b.id, { p: b, title }); b.links.set(a.id, { p: a, title });
    }
    for (const r of incoming) {
      r.p = owner(r);
      if (r.sent) continue;
      if (!checking(r)) r.p.rows.push(r);
      for (const x of arr(r.origins).length ? r.origins : [r]) connect(r, conversations.get(x.project));
    }
    for (const i of S.items.filter(i => !i.mine)) owner(i).aside.push(fromDay(i));
    for (const s of arr(day.sources)) owner(s).sources.push(s);
    for (const a of arr(day.work)) owner(a).actions.push(a);
    for (const x of arr(work?.done_today)) owner(x).news.push(x);
    for (const p of conversations.values()) {
      for (const task of p.tasks) {
        const x = task.own ? { ...task, project_id: p.project_id, title: p.title } : task;
        owner(x).tasks.push({ ...x, chat: p }); connect(x, p);
      }
      for (const x of arr(p.proposals).filter(x => x.state !== "merged")) {
        owner(x).proposals.set(x.link, x); connect(x, p);
      }
    }
    for (const x of arr(work?.proposals).filter(x => x.state !== "merged")) owner(x).proposals.set(x.link, x);
    for (const p of all.values()) {
      p.stopped = p.tasks.filter(x => /^(stuck|failed)$/.test(x.state)).length;
      p.running = p.tasks.filter(x => x.state === "working" && x.kind !== "machine").length;
      if (p.id === unplaced && ![p.rows, p.aside, p.tasks, p.actions, p.news, p.sources, p.chats].some(l => l.length) && !p.proposals.size) continue;
      const k = areas.has(p.area) ? p.area : p.id === unplaced ? unplaced : "";
      if (!areas.has(k)) areas.set(k, { id: k, name: t(k ? "unassigned" : "projects"), members: [] });
      areas.get(k).members.push(p);
    }
    const groups = [...areas.values()].filter(a => a.members.length);
    for (const a of groups) {
      a.art = a.members.slice(0, 3); a.members.sort((x, y) => rank(x) - rank(y));
      a.rows = a.members.flatMap(p => p.rows);
    }
    groups.sort((a, b) => rank(a.members[0]) - rank(b.members[0]));
    rows.sort((a, b) => BANDS.indexOf(a.bucket) - BANDS.indexOf(b.bucket) || Number(b.blocking || false) - Number(a.blocking || false));
    return { all, groups, rows, sent:incoming.filter(r => r.sent), held: incoming.filter(checking), due: rows.filter(nowDue), total: rows.length };
  }

  // Reuse the block renderer. Three catalogue figures share one island per area.
  function island(members) {
    const key = JSON.stringify([light.matches, members.map(p => [p.shape, p.hue])]);
    if (!scenes.has(key)) {
      const bright = light.matches, hue = members[0].hue, base = bright ? "#e5edf3" : "#0b1c31";
      const voxels = new Map(), put = (x, y, z, c) => voxels.set([x,y,z].join(","), [x,y,z,c]);
      for (let x = -16; x <= 16; x++) for (let y = -16; y <= 16; y++) {
        const r = hypot((x-y)/22, (x+y)/18);
        if (r > 1.01) continue;
        const river = members.length > 1 && abs(x-y-5*sin((x+y)*.3)-4) < 2.2;
        const c = river ? "#237bb1" : mix(base, hue, (r > .89 ? .45 : .16) + .055*cos(x*y));
        put(x, y, -2, mix(c, base, .55)); put(x, y, -1, c);
      }
      const offsets = members.length === 3 ? [[-9,3],[-3,-3],[6,-6]] : members.length === 2 ? [[-6,2],[2,-6]] : [[0,0]];
      members.forEach((p, n) => {
        const palette = inks(p.hue, bright), [u, v] = offsets[n];
        for (const [x,y,z,c] of cells(p.shape, []).values()) put(x+u, y+v, z, palette[c] || c);
      });
      scenes.set(key, blocks(voxels, 4.2, inks(hue, bright), bright).canvas.toDataURL());
    }
    return `<img alt="" class="p-art" data-scene="${esc(key)}">`;
  }
  const tag = p => `<i class="dot" data-color="${p.hue}"></i>${esc(p.name)}`;
  const chevron = icon("right", "turn");
  const line = (name, note, end = "") => `<span class="p-text">${note ? `<small>${note}</small>` : ""}<b>${name}</b></span>${end}`;
  function status(p) {
    const overdue = p.rows.filter(r => r.bucket === "overdue").length, due = p.rows.filter(nowDue).length;
    const count = overdue || due;
    return (count ? `<span class="${overdue ? "hot" : "amber"}">${count} ${low(h(overdue ? "overdue" : "today"))}</span>` : "")
      + (p.running ? `<span class="p-green">${many("crew", p.running)}</span>` : "")
      + (p.stopped ? `<span class="amber">${icon("alert")}${many("halted", p.stopped)}</span>` : "");
  }
  const areaRow = p => act(`pj:${p.id}`, `<span>${tag(p)}</span><span class="p-stats">${status(p) || many("requests", p.rows.length)}</span>${chevron}`, "p-row");
  function district(a) {
    if (a.id === unplaced) return areaRow(a.members[0]);
    const open = expanded.has(a.id), size = Math.max(1, a.members.filter(p => rank(p) < 4).length), rest = a.members.length - size;
    return `<section class="p-area" data-color="${a.art[0].hue}">${island(a.art)}<div>
      <h2>${esc(a.name)}<small>${many("requests", a.rows.length)}</small></h2>
      ${(open ? a.members : a.members.slice(0, size)).map(areaRow).join("")}
      ${rest ? act(`expandArea:${a.id}`, open ? h("less") : many("moreProjects", rest), "p-expand", `aria-expanded="${open}"`) : ""}</div></section>`;
  }
  function compact(a) {
    const stopped = a.members.reduce((n,p) => n+p.stopped, 0), due = a.rows.filter(nowDue).length;
    const note = due ? `${due} ${low(h("dueNow"))}` : stopped ? many("halted", stopped) : many("requests", a.rows.length);
    return act(`expandArea:${a.id}`, island(a.art) + `<span><b>${esc(a.name)}</b><small>${note}</small></span>`, "p-tile",
      `data-color="${a.art[0].hue}" aria-expanded="${expanded.has(a.id)}"`);
  }
  const count = () => act("dates:dueNow", line(`${model.due.length} ${low(h("dueNow"))}`, h("overall", { n: model.total }), chevron), "p-count");
  const headingOf = title => `<div class="p-title"><h1 tabindex="-1">${title}</h1>${count()}</div>`;
  const cardBox = (title, body, n = "") => body ? `<section class="p-box"><h2>${title} <span class="amber">${n}</span></h2>${body}</section>` : "";
  // The name stays when the count changes, and tells apart the lists of one page
  const details = (k, l, row, name = k) => l.length ? `<details data-name="${esc(`${id}:${name}`)}"><summary>${h(k)} · ${l.length}</summary>${l.map(row).join("")}</details>` : "";
  const more = (l, row, name) => l.slice(0, 4).map(row).join("") + details("seeAll", l.slice(4), row, name);
  function request(r, showProject = true) {
    const note = [showProject && tag(r.p), esc(whenAsked(r)), !r.item && incomplete() && h("syncPartial"), r.maybe_answered && !hints.has(hintKey(r)) && h("maybe"), r.item && globalThis.wikiDelegate?.told("item", r.code)].filter(Boolean).join(" · ");
    const row = act(`pItem:${r.key}`, line(esc(r.item?.name || r.short || r.question), note, chevron), "p-request");
    return globalThis.wikiDelegate?.beside(row, r.item ? wikiDelegate.item(r.item) : wikiDelegate.agent(r)) || row;
  }
  function messages(rows) {
    if (!replies) return "";
    const list = rows.filter(r => !r.item && (r.reply_id || r.delivery)).map(r => ({ r, ...replies.state(r) }))
      .filter(x => x.enabled || x.locked || incomplete());
    if (!list.length) return "";
    const button = ({r, locked}) => {
      const key = r.sent ? "replyDone" : incomplete() ? "syncPartial" : locked ? "checkReply" : "respondHere";
      return act(`pItem:${r.key}`, line(esc(r.question), tag(r.p) + " · " + esc(dots(r.reply_to || r.blocks, stamp(r.delivered_at))),
        `<span class="p-intent">${h(key)}${icon(r.sent ? "check" : "right")}</span>`), "p-request");
    };
    return `<section class="p-inbox p-box"><h2>${icon("pen")}${h("conversation")}</h2>${more(list, button, "conversation")}</section>`;
  }
  function home() {
    const { groups, rows, due, total } = model, sources = arr(S.data.sources), tomorrow = rows.filter(r => r.bucket === "tomorrow").length;
    const areas = groups.filter(a => a.id !== unplaced);
    const all = act("dates:all", h("overall", { n: total }) + chevron, "p-expand");
    const now = ["overdue", "today"].map(b => {
      const l = due.filter(r => r.bucket === b);
      return l.length ? `<h3 class="${b === "today" ? "amber" : "hot"}">${icon(b === "today" ? "today" : "clock")} ${h(b)} · ${l.length}</h3>${l.map(r => request(r)).join("")}` : "";
    }).join("");
    const links = `<div class="p-actions">${tomorrow ? act("dates:tomorrow", h("tomorrow") + " · " + tomorrow + chevron, "sec") : ""}${act("dates:all", h("seeAll") + chevron, "sec")}</div>`;
    const held = details("reviewing", model.held, recheck);
    const src = sources.length ? act("view:sources", icon("sources") + line(h("sourcesRead", { n: sources.filter(fresh).length, total: sources.length }), h("sources"), chevron), "p-box p-summary") : "";
    return `<div class="p-title"><div><h1 tabindex="-1">${h("yourDesk")}</h1><p>${esc(dots(heading(today), hour(wall(S.data.now))))}</p></div><div id="p-refresh"></div></div>
      <div class="p-home"><div class="p-areas">${groups.map(district).join("")}</div>
      <div class="p-compact">${areas.map(compact).join("")}${areas.filter(a => expanded.has(a.id)).map(a => cardBox(esc(a.name), a.members.map(areaRow).join(""))).join("")}${groups.some(a => a.id === unplaced) ? areaRow(model.all.get(unplaced)) : ""}</div>
      <div class="p-now">${messages(rows.concat(model.sent))}<section class="p-box"><h2><strong class="amber">${due.length}</strong> ${low(h("dueNow"))}${all}</h2>
      ${now || `<p class="muted">${h(empty())}</p>`}${links}</section>${src}${held}</div></div>`;
  }
  const row = x => {
    const told = x.page_id && globalThis.wikiDelegate?.told("action", x.page_id);
    const source = open(x.link || x.url, line(esc(plain(x.title)), [told, esc(x.next_action || stamp(x.at))].filter(Boolean).join(" · "), chevron), "p-request");
    return x.page_id && globalThis.wikiDelegate?.beside(source, wikiDelegate.action(x)) || source;
  };
  function project(p) {
    const waiting = p.rows, held = model.held.filter(r => r.p === p);
    const task = x => act(`pTask:${x.id}`, line(esc(x.title), esc(dots(t(`st_${x.state}`), stamp(x.last_sign_at), x.chat.title, (x.unconfirmed || x.chat.unconfirmed) && t("syncPartial"))), icon(/failed|stuck/.test(x.state) ? "alert" : "right")), "p-request");
    const actions = p.actions.filter(a => a.state === "in_progress");
    const steps = p.news.filter(x => x.kind === "task"), changes = p.news.filter(x => x.kind !== "task");
    // The wiki gives only the day: what it closed on the day of the visit may be newer than the visit
    const earlier = x => lastVisit && x.at && (/T/.test(x.at) ? x.at <= lastVisit : x.at < lastVisit.slice(0, 10));
    const connections = [...p.links.values()].map(x => act(`pj:${x.p.id}`, line(tag(x.p), esc(x.title), chevron), "p-request")).join("");
    const chats = p.chats.map(c => act(`pChat:${c.id}`, line(esc(c.name), esc(dots(c.said || stamp(c.last_sign_at), c.unconfirmed && t("syncPartial"))), chevron), "p-request")).join("");
    const sources = p.sources.map(s => open(s.url, line(esc(source(s)), esc(s.last_read ? near(s.last_read) : t("neverRead")), chevron), "p-request")).join("");
    return `<div class="p-title p-project">${act("board:projects", icon("left")+h("projects"), "back")}${island([p])}
      <div><h1 tabindex="-1">${esc(p.name)}</h1><p class="p-stats">${status(p)}</p>${globalThis.wikiDelegate?.project(p) || ""}</div>${count()}</div>
      <div class="p-cols"><div>
      ${cardBox(h("waiting"), waiting.map(r => request(r, false)).join("") || none(empty()), p.rows.length)}
      ${cardBox(h("reviewing"), held.map(recheck).join(""))}
      ${messages(model.sent.filter(r => r.p === p))}
      ${cardBox(h("nowWork"), more(p.tasks, task, "nowWork") + actions.map(row).join(""), p.tasks.filter(x => x.state === "working").length + actions.length)}
      ${cardBox(h("chats"), chats)}</div><div>
      ${cardBox(h("changes"), changes.filter(x => !earlier(x)).map(row).join("") + details("beforeVisit", changes.filter(earlier), row)
        + details("stepsToday", steps, row) + details("answered", p.aside.filter(r => r.item.aside === "answered"), r => request(r, false)))}
      ${cardBox(h("upNext"), p.actions.filter(a => !actions.includes(a)).map(row).join("") + p.aside.filter(r => r.item.aside !== "answered").map(r => request(r,false)).join(""))}
      ${cardBox(h("connected"), connections)}${cardBox(h("proposals"), more([...p.proposals.values()], row, "proposals"))}
      ${cardBox(h("sources"), sources)}</div></div>`;
  }
  function recheck(r) {
    return `<div class="p-row">${request(r, false)}${act(`restore:${r.key}`, h("restore"), "sec")}</div>`;
  }
  function dates() {
    const by = b => model.rows.filter(r => b === "all" || (b === "dueNow" ? nowDue(r) : b === r.bucket));
    const filters = ["all", "dueNow", ...BANDS].map(b => chip(`dates:${b}`, filter === b, h(b), by(b).length));
    const selected = by(filter);
    const groups = BANDS.map(b => {
      const l = selected.filter(r => r.bucket === b);
      return cardBox(h(b), l.map(r => request(r)).join(""), l.length);
    }).join("");
    const review = cardBox(h("reviewing"), model.held.map(recheck).join(""));
    return headingOf(h("dates")) + chips("byDate", filters) + `<div class="p-deadlines">${groups || review ? groups + review : none(empty())}</div>`;
  }
  function search() {
    const list = [...model.all.values()].filter(p => p.id !== unplaced);
    const hits = list.filter(p => matches(query, p.name, p.short)).map(areaRow).join("");
    const needs = model.rows.filter(r => matches(query, r.p.name, r.key, r.question, r.short, r.item?.name, r.why)).map(r => request(r)).join("");
    const active = [...model.all.values()].flatMap(p => p.tasks.filter(x => matches(query, x.title, p.name)).map(x => act(`pTask:${x.id}`, line(esc(x.title), tag(p), chevron), "p-request"))).join("");
    return headingOf(esc(query)) + (cardBox(h("projects"), hits) + cardBox(h("waiting"), needs) + cardBox(h("nowWork"), active) || none("noMatch"));
  }

  // A link only opens the place. Keep the draft here until the person chooses
  // to copy it. Never append a reply or a private draft to a URL.
  const current = () => agent || [...model.rows,...model.held].find(r => r.code === S.key) || (S.by.has(S.key) && fromDay(S.by.get(S.key)));
  // What was written for the request of an agent
  const keyFor = ({ id, since = null, question, event }) => [...agentDrafts.keys()].find(k => {
    const [who, , asked, at, what] = k[0] === "[" ? JSON.parse(k) : [];
    return who === id && asked === question && at === since && (what ?? null) === (event ?? null);
  });
  function said(ref) { return agentDrafts.get(keyFor(ref)) || ""; }
  // What was written for another question of the same conversation, which nobody can reach anymore
  function forgotten({ id }) {
    const live = new Set(incoming().concat(arr(S.data.sent_replies)).map(draftId));
    return !incomplete() && [...agentDrafts].find(([k, text]) => text && text !== agentDrafts.went.get(k) && k[0] === "[" && JSON.parse(k)[0] === id && !live.has(k));
  }
  const leftover = old => old ? `<p class="amber">${h("askedAnew")}</p><p>«${esc(old[1])}»</p>${act("pOld", h("readIt"), "sec")}` : "";
  const noteLine = '<p class="muted" id="p-note"></p>';
  function agentNote() {
    const note = $("#p-note"); if (!note) return;
    note.textContent = $("#p-text")?.value ? t("draftHere") : $(".p-draft .dg") ? t("delegateWay") : "";
  }
  function draft(r) {
    if (globalThis.wikiDelegate?.ready()) {
      const reply = replies?.body(incomplete() ? { ...r, reply_id:null } : r), id = draftId(r);
      if (!incomplete() && !incoming().concat(arr(S.data.sent_replies)).some(n => draftId(n) === id))
        return `<div class="p-draft"><p class="amber">${h("requestGone")}</p><textarea id="p-text" rows="3" aria-label="${h("prepare")}"></textarea>
          ${act("copyDraft", icon("copy") + h("copyReply"), "sec")}</div>`;
      const old = forgotten({ id: r.project });
      return `<div class="p-draft">${incomplete() ? `<p class="amber">${h("syncPartial")}</p>` : ""}${leftover(old)}${reply || ""}${/id="p-text"/.test(reply || "") ? "" : `<textarea id="p-text" rows="3" aria-label="${h("delegateFree")}" placeholder="${h("delegateFree")}"></textarea>`}
        ${wikiDelegate.asked(r, chat(r.link) && !reply)}${noteLine}</div>`;
    }
    const chats = arr(S.activity?.projects).filter(p => chat(p.link));
    const direct = [r.link, r.open, r.item?.resolve?.url].map(url => String(url || "").replace(/^t3-thread:\/\/v2\//, "t3code://threads/")).find(chat);
    const select = !direct && chats.length ? `<select id="p-dest" aria-label="${h("chooseChat")}"><option value="">${h("chooseChat")}</option>${chats.map(p =>
      `<option value="${esc(p.link)}">${esc(dots(p.name, stamp(p.last_sign_at)))}</option>`).join("")}</select>` : "";
    // A different object cancels a pending review. Keep the editor under its original private draft key.
    const paused = r === agent && incomplete();
    const reply = r === agent && direct && replies?.body(paused ? { ...r, reply_id:null } : r);
    // A reply that is on its way takes no more words
    const closed = r === agent && replies?.state(r).locked, old = r === agent && !closed && forgotten({ id: r.project });
    return `<div class="p-draft">${paused ? `<p class="amber">${h("syncPartial")}</p>` : ""}${leftover(old && old[0] !== draftId(r) && old)}${reply || `<h3>${h("prepare")}</h3>${select}<textarea id="p-text" rows="3" aria-label="${h("prepare")}"></textarea>
      <p class="amber">${h("unsent")}</p><p class="muted">${h(direct || chats.length ? "draftHint" : "noChat")}</p>`}${closed ? "" : r.item ? '<p class="muted" id="draft-note"></p>' : noteLine}
      <div id="p-destination">${direct ? open(direct, h("openChat"), "sec") : ""}</div>
      <details><summary>${h("moreOptions")}</summary>${act("copyDraft", icon("copy")+h("copyReply"), "sec")}</details></div>`;
  }
  function proof(r) {
    const clue = r.maybe_answered;
    if (!clue || hints.has(hintKey(r))) return "";
    return banner("alert", open(clue.link, h("maybe") + " · " + esc(stamp(clue.at))), act("pCheck",h("already"),"sec") + act("pKeep",h("keepOpen"),"sec"), "amber");
  }
  const earlier = r => details("earlier", arr(r.earlier), x => open(x.link, line(esc(x.question), esc(stamp(x.since))), "p-request"), `earlier:${r.link}`);
  const agentCard = r => {
    if ((S.data.agent_scope || activity()?.agent_scope) && !incoming().some(n => draftId(n) === draftId(r))) {
      replies?.body({ ...r, reply_id:null });
      return `<article class="p-agent"><h1 id="card-title" tabindex="-1">${h("syncPartial")}</h1>
        <div class="p-draft"><textarea id="p-text" rows="4" aria-label="${h("prepare")}"></textarea>${noteLine}
        <details><summary>${h("moreOptions")}</summary>${act("copyDraft", h("copyReply"), "sec")}</details></div></article>`;
    }
    return `<article class="p-agent"><h1 id="card-title" tabindex="-1">${esc(r.question)}</h1>
    <p>${esc(r.why)}</p><p class="muted">${esc(dots(r.blocks, stamp(r.since)))}</p>${proof(r)}${earlier(r)}${draft(r)}</article>`;
  };
  const talks = i => globalThis.wikiDelegate?.talks("item", i.code) || "";
  function itemAnswers(i) {
    const r = current();
    const agentNote = r?.project ? `<details><summary>${h("agentRequest")}</summary>${(arr(r.origins).length ? r.origins : [r]).map(x =>
      open(x.link, line(esc(x.question), esc(stamp(x.since))), "p-request") + earlier(x)).join("")}</details>` : "";
    const prompt = (r ? proof(r) : "") + agentNote;
    if (i.kind === "action") return prompt + (stale(i) ? anew(i) : globalThis.wikiDelegate?.on() ? writing(i, wikiDelegate.item(i, true), "delegateFree") : draft(r)) + talks(i);
    const mode = verb(i);
    if (mode !== "record") return prompt + `<div class="p-read">${mode === "login" ? act("pLogin", icon("lock") + h("login"), "cta") : h("pReadHint")}
      ${arr(i.answers).map(x => `<button class="answer" disabled>${two(plain(x.label), plain(x.effect))}</button>`).join("")}</div>`;
    return prompt + was.answers(i) + talks(i);
  }
  const rowOf = key => [...model.rows,...model.held,...model.sent].find(r => r.key === key);
  // What left the list since the card was opened is skipped. The open one keeps its place
  const path = () => sequence.filter(k => k === current()?.key || S.by.has(k) || rowOf(k));
  function barFor(r) {
    const p = r?.p || model.all.get(r?.project_id) || model.all.get(unplaced), keys = path(), at = keys.indexOf(r?.key);
    const step = (n, k, ic) => act(`step:${n}`, icon(ic), "ico", `aria-label="${h(k)}" ${keys[at+n] ? "" : "disabled"}`);
    return `<div class="p-bar">${act(`pj:${p.id}`, tag(p) + chevron)}
      ${at >= 0 ? step(-1, "previous", "left") + h("of", {n:at+1,total:keys.length}) + step(1, "next", "right") : ""}
      ${act("dismiss", icon("cross"), "ico", `aria-label="${h("closeItem")}"`)}</div>`;
  }
  function show() {
    if (!map.isConnected) { $("#desk").append(map); document.body.append(panel); }
    if (S.view === "projects") S.key = null;
    model = group();
    const active = inCard() && !!(agent || S.key), dest = $("#p-dest")?.value;
    const page = $("#center");
    if (active && !panel.open) { panel.append(page); panel.showModal(); if ($("#dg-told")) panel.append($("#dg-told")); }
    else if (!active && panel.open) { panel.close(); map.before(page); }
    if (!active && inCard()) S.view = "projects";
    board.home = S.view === "projects" && !model.all.has(id) && !filter && !query;
    const rfNode = $("#rf");
    if (rfNode && map.contains(rfNode)) page.prepend(rfNode);
    center();
    map.hidden = !active && S.view !== "projects";
    if (!active && S.view === "projects") {
      const w = S.activity, data = activity(), p = model.all.get(id), agents = S.data.agents;
      const issue = w?.off || arr(data?.readers || [agents]).find(x => /unread|partial/.test(x?.state))?.reason;
      const gone = id && !p ? box({ title:t("projectGone"), bad:true }) : "";
      const warnings = issue && S.embedded ? box({ title:t("partialDesk"), note:issue, bad:true }) : "";
      const success = w?.success.agents || lastRead(agents);
      const info = success ? t("workRead", { time: stamp(success) }) : w ? t(data ? "syncWait" : "readingWork") : "";
      const footer = `<footer>${act("all:all",h("allTitle") + chevron,"back")}<span>${esc(dots(contentLine(), info))}</span></footer>`;
      const notes = S.broken ? act("all:all", icon("alert")+h("warnings",{n:S.broken})+" "+esc(S.tables), "sec hot") : "";
      const body = query ? search() : filter ? dates() : p ? project(p) : home();
      const rf = $("#rf");
      paint("#map", notes + gone + warnings + body + footer);
      if (rf && $("#p-refresh")) $("#p-refresh").append(rf);
      else if (rf && !page.contains(rf)) page.prepend(rf);
      for (const node of $$("[data-scene]", map)) if (!node.src) node.src = scenes.get(node.dataset.scene);
      if (p && success && !issue && !document.hidden) {
        try { localStorage.setItem(visit(p.id), success); } catch { /* private browsing */ }
      }
    }
    for (const node of $$("[data-color]")) node.style.setProperty("--a", node.dataset.color);
    if (active) {
      for (const e of $$(".would p", page)) {
        if (e.textContent.includes(t("copy_here"))) e.remove();
      }
    }
    const find = $("#p-find"); if (find && find !== document.activeElement) find.value = query;
    const text = $("#p-text");
    if (text && text.draft !== draftId(current())) {
      text.draft = draftId(current());
      text.value = (S.key ? drafts.text(S.key) : agentDrafts.get(text.draft)) || "";
      if (dest && $("#p-dest")) { $("#p-dest").value = dest; destination(); }
    }
    const more = $(".p-draft details");
    if (more) more.hidden = !text?.value;
    agentNote(); replies?.sync();
    if (active) {
      if (!$(".p-bar")) $("#top").insertAdjacentHTML("beforebegin", barFor(current()));
    }
  }
  const visit = key => `wiki-desk:${S.data.repo_id}:${key}:visited`;
  function destination() {
    const to = $("#p-dest").value;
    paint("#p-destination", chat(to) ? open(to, h("openChat"), "sec") : "");
  }
  function display(key, keep = false) {
    const row = rowOf(key);
    if (!row && !S.by.has(key)) return;
    if (!keep) {
      sequence = $$('[data-do^="pItem:"]', map).filter(el => el.offsetParent).map(el => el.dataset.do.slice(6));
      origin = { key, focus:document.activeElement?.dataset.do };
    }
    agent = row && !row.item ? row : null; S.picked = false;
    Object.assign(S, { key: agent ? null : key, view: agent ? "agent" : "today", panel:null, notice:null });
    render(); trace(); settle();
  }
  function finish(notice) {
    const focus = origin?.focus, { key, picked } = S;
    agent = origin = S.read = null; sequence = []; S.picked = false;
    if (picked) {
      go("all"); const row = $(`#rows [data-do="open:${CSS.escape(key)}"]`);
      focusOn(row); row?.scrollIntoView({ block: "nearest" }); return;
    }
    Object.assign(S, { view:"projects", key:null, panel:null, notice });
    render(); trace();
    restore(focus);
  }
  // What was recorded stays where it was given, with the way to undo it.
  function stay() {
    Object.assign(S, { panel:null, notice:null }); render();
    focusOn($("#done")); $("#done")?.scrollIntoView({block:"nearest"}); say($("#done")?.innerText.replace(/\s+/g, " "));
  }
  // The receipt may arrive after dismissal. Only follow the current focus.
  function recover(el) {
    if (S.view !== "projects" || !el.closest(".p-inbox")) return false;
    restore(el.dataset.do, el.matches("summary"));
    return true;
  }
  function restore(focus, summary = false) {
    const row = summary ? $(".p-inbox summary") : focus && $(`[data-do="${CSS.escape(focus)}"]`, map);
    const target = row?.closest("details:not([open])")?.querySelector("summary") || row;
    if (target?.getClientRects().length) {
      focusOn(target); target.scrollIntoView({block:"nearest"});
    } else focusOn($("#map h1"));
  }
  function navigate(projectId = "", band = "", text = "", typing = false) {
    id = projectId; filter = band; query = text; board.dates = !!filter;
    try { lastVisit = id && localStorage.getItem(visit(id)); } catch { lastVisit = ""; }
    agent = origin = S.read = null; S.picked = false;
    Object.assign(S, { board, view:"projects", key:null, panel:null, notice:null });
    render(); trace(); if (!typing) settle();
  }
  VIEWS.projects = () => [""];
  VIEWS.agent = () => [agentCard(agent)];
  queue = () => {
    was.queue();
    if (available() && !$("#project-open")) $("#queue").insertAdjacentHTML("afterbegin", act("board:projects", h("projects") + chevron, "sec", 'id="project-open"'));
  };
  route = () => {
    was.route();
    const [, page, arg] = /^#\/(projects|dates|item|agent)(?:\/(.*))?$/.exec(location.hash) || [];
    if (!available() || !(arr(S.data.areas).length || page === "projects" || page === "dates" || S.board)) return;
    S.board = board; agent = null; query = "";
    if (page === "agent") agent = requests().find(r => !r.item && r.key === arg);
    if (agent) { S.view = "agent"; S.key = null; }
    else if (page !== "item" && !["work","sources","all"].includes(S.view)) {
      id = page === "projects" ? decode(arg || "") : "";
      try { lastVisit = id && localStorage.getItem(visit(id)); } catch { lastVisit = ""; }
      filter = page === "dates" && ["dueNow", ...BANDS].includes(arg) ? arg : page === "dates" ? "all" : "";
      board.dates = !!filter; S.picked = false; S.view = "projects"; S.key = null;
    }
  };
  trace = () => {
    if (S.view !== "projects" && S.view !== "agent") return was.trace();
    const to = agent ? `#/agent/${agent.key}` : filter ? `#/dates/${filter}` : id ? `#/projects/${encodeURIComponent(id)}` : "#/projects";
    if (location.hash !== to) history.pushState(null, "", to);
  };
  settle = () => {
    if (!S.board) return was.settle();
    if (panel.open) { panel.scrollTop = 0; focusOn($("#card-title")); }
    else { focusOn($("#map:not([hidden]) h1") || $("#center h1")); scrollTo(0,0); }
  };
  step = by => {
    if (!S.board) return was.step(by);
    const keys = path(), key = keys[keys.indexOf(current()?.key) + by]; if (key) display(key, true);
  };
  bar = () => S.board ? barFor(current()) : was.bar();
  answers = i => S.board ? itemAnswers(i) : was.answers(i);
  answer = (...args) => {
    if (!S.board) return was.answer(...args);
    const i = S.by.get(S.key);
    if (i && !i.withdrawn && verb(i) === "record" && args[0] !== t("a_forMe")) return was.answer(...args);
  };
  Object.assign(DO, {
    skip: () => focusOn($("#map:not([hidden]) h1") || $("#center h1")),
    board: name => navigate("", name === "dates" ? "all" : ""), dates: b => navigate("", b), pj: k => navigate(k), pItem: key => display(key),
    expandArea: k => { expanded.has(k) ? expanded.delete(k) : expanded.add(k); render(); },
    dismiss: () => finish(null), pLogin: () => globalThis.wikiVivaDesk?.signIn?.(),
    pTask: key => { was.view("work"); DO.task(key); }, pChat: key => { was.view("work"); DO.project(key); },
    pKeep: () => { hints.set(hintKey(current()), "keep"); render(); },
    pCheck: () => { hints.set(hintKey(current()), "check"); finish(null); },
    restore: key => { const r = model.held.find(x => x.key === key); if (r) hints.delete(hintKey(r)); render(); },
    pOld: () => {
      const r = current(), [k, text] = forgotten({ id: r.project }) || [], to = draftId(r); if (!k) return;
      agentDrafts.delete(k); agentDrafts.set(to, [text, agentDrafts.get(to)].filter(Boolean).join("\n")); $("#p-text").draft = null; render(); focusOn($("#p-text"));
    },
    copyDraft: async () => {
      const text = $("#p-text")?.value, key = agent && $("#p-text").draft; if (text && await copy(text)) { if (key) agentDrafts.went.set(key, text); say(t("copied")); if ($('[data-do="copyDraft"]')) $('[data-do="copyDraft"]').textContent = t("copied"); }
    },
    view: v => S.board && v === "today" ? navigate() : was.view(v)
  });
  panel.addEventListener("cancel", e => { e.preventDefault(); if (!held()) finish(null); });
  on("change", e => { if (e.target.id === "p-dest") destination(); });
  on("input", e => {
    if (e.target.id === "p-text") { if (S.key) { drafts.set(S.key, e.target.value); draftNote(); } else agentDrafts.set(e.target.draft, e.target.value); const more = $(".p-draft details"); if (more) more.hidden = !e.target.value; agentNote(); replies?.sync(true); }
    if (e.target.id === "p-find") navigate("", "", e.target.value, true);
  });
  on("keydown", e => {
    if (!S.board || (S.view === "work" && S.activity) || !panel.open && e.target.matches("select") || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "Escape" && !panel.open) { e.preventDefault(); e.stopImmediatePropagation(); navigate(); $("#p-find").value = ""; }
    if (e.key === "/" && panel.open && !e.target.matches("input,textarea")) { e.stopImmediatePropagation(); return; }
    if (e.key === "/" && !panel.open && !e.target.matches("input,textarea")) { e.preventDefault(); e.stopImmediatePropagation(); $("#p-find")?.focus(); }
    if (panel.open && e.key === "Escape") e.stopImmediatePropagation();
    if (panel.open && e.target.matches("select")) e.stopImmediatePropagation();
  }, true);
}
