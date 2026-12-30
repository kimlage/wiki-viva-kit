/* Ask for a reading. Only the person sends the request. */
"use strict";
Object.assign(DESK_STRINGS, {
"rfAll":["Check sources","Consultar fuentes","Consultar fontes"],
"rfCopyAll":["Copy the request","Copiar el pedido","Copiar o pedido"],
"rfOne":["Update this one","Actualizar esta","Atualizar esta"],
"rfCopyOne":["Copy its request","Copiar su pedido","Copiar o pedido"],
"rfGoOn":["Continue","Continuar","Continuar"],
"rfSend":["Send the request in T3 Code.","Envía el pedido en T3 Code.","Envie o pedido no T3."],
"rfCopied":["If T3 Code did not open, the request is copied: paste it in a new conversation.","Si T3 Code no se abrió, el pedido está copiado: pégalo en una conversación nueva.","Se o T3 não abriu, o pedido está copiado: cole numa conversa nova."],
"rfCopiedHere":["The request is copied: paste it in a new conversation of T3 Code.","El pedido está copiado: pégalo en una conversación nueva de T3 Code.","O pedido está copiado: cole numa conversa nova do T3."],
"rfNew":["New","Nuevo","Novo"],
"rfChanged":["Changed","Cambió","Mudou"],
"rfClosed":["Closed","Cerrado","Fechou"],
"rfOut":["not in the wiki yet","todavía no está en la wiki","falta entrar na wiki"],
"rfChangedCard":["This changed in the proposal, and it is not in the wiki yet.","Esto cambió en la propuesta, y todavía no está en la wiki.","Isto mudou na proposta, e ainda falta entrar na wiki."],
"rfClosedCard":["This closed in the proposal, and it is not in the wiki yet.","Esto se cerró en la propuesta, y todavía no está en la wiki.","Isto fechou na proposta, e ainda falta entrar na wiki."],
"rfLater":["You can answer it once it is in the wiki.","Podrás responder cuando esté en la wiki.","Dá para responder depois que entrar na wiki."],
"rfStale":["The desk did not answer at {time}. Below is what it said at {at}.","La mesa no respondió a las {time}. Abajo está lo que dijo a las {at}.","A Central não respondeu às {time}. Abaixo, o que ela disse às {at}."],
"rfNone":["The desk did not say how the sources are, at {time}.","La mesa no dijo cómo están las fuentes, a las {time}.","A Central não disse como estão as fontes, às {time}."],
"rfAgent":["An agent reads","Un agente lee","Um agente lê"],
"rfLogin":["Your login is needed","Necesitan que entres en la cuenta","Precisam do seu login"],
"rfOutside":["This button does not read","Este botón no lee","Este botão não lê"],
"rfMore":["With {n} more","Con {n} más","Com mais {n}"],
"rfWith":["With {names}.","Con {names}.","Com {names}."],
"rfCount":["The button reads {n} of {total} sources, in {lines} readings","El botón lee {n} de {total} fuentes, en {lines} lecturas","O botão lê {n} de {total} fontes, em {lines} leituras"]
});

function withRefresh() {
  const was = { center, card, answer, answers, fresh, sources: VIEWS.sources }, EVERY = 1e4, SLOW = 15e3, ASKED = 18e5, ARRIVES = 1e5, LEFT = 1500, SHOWN = 5;
  const R = { data: null, at: "", off: "", asked: 0, told: "", one: "", was: "", ended: 0, held: false };
  let timer, busy = false, last = 0;
  const has = () => arr(R.data?.lines).length > 0, round = () => R.data?.round, kinds = ["new", "changed", "closed"];
  const reads = () => { const c = R.data?.counts || {}; return t("rfCount", { n: (c.sources || 0) - (c.outside || 0), total: c.sources || 0, lines: arr(R.data?.lines).length }); };
  const kind = code => kinds.find(k => arr(R.data?.proposal?.[k]).some(i => i.code === code));

  // A round has other hours once an agent began, went on or ended
  const hours = r => [r?.started_at, r?.sign_at, r?.finished_at].join();
  // A different window may start a round, even after a finished or empty reading.
  const plan = () => {
    clearTimeout(timer);
    const soon = round()?.state === "open" || R.held || Date.now() - R.asked < ASKED;
    if (!document.hidden) timer = setTimeout(look, soon ? EVERY : SLOW);
  };
  async function look() {
    clearTimeout(timer);
    if (busy || document.hidden) return;
    busy = true; last = Date.now();
    const before = R.told;
    if (last - R.asked >= ASKED) R.told = "";
    try {
      const reply = await fetch("refresh.json", { cache: "no-store", signal: AbortSignal.timeout(3 * EVERY) }), body = await reply.json().catch(() => null);
      if (!reply.ok || !/^wiki_refresh\.v1\b/.test(body?.schema_version || "")) throw new Error("service");
      if (S.wrong || S.data && body.repo_id && body.repo_id !== S.data.repo_id) throw new Error("service");
      const said = body.round?.label, had = R.data;
      // Keep a pending proposal marked until the approved list arrives.
      if (had && body.round?.finished_at && body.round.finished_at !== round()?.finished_at) R.ended = last;
      R.held = !body.proposal && !!had && (!!had.proposal || kinds.some(k => body.round?.counts?.[k])) && body.commit === had.commit && last - R.ended < ARRIVES;
      if (R.held) body.proposal = had.proposal;
      // Only transitions need an extra day read. Ordinary polls already check the approved branch.
      const moved = had && (body.commit !== had.commit || R.ended === last || !!body.proposal !== !!had.proposal);
      if (moved && S.data) await refresh.again();
      if (body.round?.state === "open" || hours(body.round) !== R.was) R.told = ""; // the request arrived: the round says the rest
      if (R.data && said && said !== R.data.round?.label) say(said);
      const key = JSON.stringify({ ...body, now: undefined, held: R.held });
      const changed = R.key !== key || R.off || R.told !== before;
      Object.assign(R, { data: body, at: new Date().toISOString(), off: "", key });
      if (S.data) { if (changed) render(); else { protect(); syncStatus(); } }
    } catch { R.off = new Date().toISOString(); if (S.data) render(); }
    finally { busy = false; plan(); }
  }
  const again = () => { if (!document.hidden) Date.now() - last > 2e3 ? look() : plan(); }; // hiding the window stopped the clock

  /* The request: T3 Code opens with it written, and the person sends it. Where the link does not open, it is copied */
  const one = id => { const r = typeof id === "string" && /^[a-z0-9][a-z0-9._-]{0,120}$/.test(id) && R.data?.request?.one; return r && { text: r.text.replaceAll("{source}", id), link: r.link.replaceAll("{source}", encodeURIComponent(id)) }; };
  const opens = r => !phone() && /^t3code:\/\//.test(r?.link || "");
  const tell = text => { R.told = text; say(text); render(); };
  async function ask(r, id = "") {
    if (!r?.text) return;
    const was = hours(round());
    Object.assign(R, { asked: Date.now(), one: id, was }); plan();
    const copied = async key => { if (await copy(r.text) && hours(round()) === was) tell(t(key)); };
    if (!opens(r)) return copied("rfCopiedHere");
    let left = false;
    const gone = () => { left = true; }, off = () => { removeEventListener("blur", gone); document.removeEventListener("visibilitychange", gone); };
    addEventListener("blur", gone); document.addEventListener("visibilitychange", gone);
    Object.assign(document.createElement("a"), { href: r.link }).click();
    setTimeout(() => { off(); if (hours(round()) !== was) return; if (left) tell(t("rfSend")); else copied("rfCopied"); }, LEFT);
  }

  const news = (k, i) => (k === "new" ? i.question : k === "changed" ? i.why : i.evidence) || "";

  /* The line of the round, at the top of the day and of the sources */
  function strip() {
    if (!R.data) return `<p class="rf-stale">${icon("alert")}<span>${h("rfNone", { time: hour(wall(R.off)) })}</span></p>`;
    const D = R.data, r = round(), st0 = ["open", "silent", "finished"].find(s => s === r?.state), p = D.proposal, all = D.request?.all;
    const told = st0 !== "open" && !R.one && R.told, bad = !r?.reached || arr(r.not_read).some(s => s.reason !== "login");
    const st = told ? "" : st0 === "finished" && bad ? "missed" : st0; // a source that failed is no success
    const go = st0 === "open" ? "" : act("rfall", icon("turn") + h(st0 === "silent" ? "rfGoOn" : opens(all) ? "rfAll" : "rfCopyAll"), S.board?.home && S.view === "projects" ? "sec" : "cta");
    const text = told || r?.label || `${reads()}.`, mark = st === "open" ? '<i class="rf-on"></i>' : icon(/silent|missed/.test(st) ? "alert" : st === "finished" ? "check" : "turn");
    const stale = R.off ? `<p class="rf-stale">${icon("alert")}<span>${h("rfStale", { time: hour(wall(R.off)), at: hour(wall(R.at)) })}</span></p>` : "";
    const head = `<div class="rf-head ${st || ""}">${mark}<p role="status">${esc(text || "")}</p>${go}</div>`;
    if (!p || R.held || !["today", "projects"].includes(S.view)) return head + stale;
    const rows = kinds.flatMap(k => arr(p[k]).map(i => [k, i])), open = S.open.rf, shown = open ? rows : rows.slice(0, SHOWN);
    const items = shown.map(([k, i]) => {
      const title = plain(i.title || i.code), says = plain(news(k, i)); // without a question of its own, an item asks its title
      const name = `<b>${esc(title)}</b>`, sub = `<span>${esc(says && says !== title ? says : t("rfOut"))}</span>`;
      const body = `<em class="rf-tag ${k}">${h(k === "new" ? "rfNew" : k === "changed" ? "rfChanged" : "rfClosed")}</em><span class="grow">${name}${sub}</span>`;
      return `<li>${k !== "new" && S.by.has(i.code) ? act(`go:${i.code}`, body, "rf-item") : `<div class="rf-item">${body}</div>`}</li>`;
    }).join("");
    return head + stale + `<div class="rf-prop"><p class="muted">${esc(p.label)}</p><ul>${items}</ul>${rows.length > SHOWN ? unfold("rf", rows.length - SHOWN) : ""}</div>`;
  }
  const protect = () => $$('#news [data-do^="confirm:"],#news [data-do^="resend:"]').forEach(b => { b.style.display = kind(S.codeOf?.(b.dataset.do.split(":")[1])) === "changed" ? "none" : ""; });
  center = () => {
    was.center();
    protect();
    let el = $("#rf");
    if (!(has() || R.off && !R.data) || S.view !== "sources" && !(S.board ? S.board.home : S.view === "today")) return el?.remove();
    if (!el) { el = Object.assign(document.createElement("div"), { id: "rf", className: "rf" }); $("#center").prepend(el); }
    paint("#rf", strip());
  };

  /* A changed item waits for the wiki before it takes an answer. A question that is already open stays, with its text, and
     sends nothing until then */
  card = i => {
    const k = kind(i.code), html = was.card(i), says = k && plain(news(k, R.data.proposal[k].find(x => x.code === i.code)));
    return k && k !== "new" ? html.replace('<div class="body">', `<div class="body">${banner(k === "closed" ? "check" : "alert", h(k === "closed" ? "rfClosedCard" : "rfChangedCard") + (says ? ` <b>${esc(says)}</b>` : ""), "", "amber")}`) : html;
  };
  answers = i => kind(i.code) !== "changed" ? was.answers(i) : `<p class="label asks rf-later">${h("rfLater")}</p>${S.panel ? was.answers(i) : ""}`;
  answer = (...words) => kind(S.key) === "changed" ? say(t("rfLater")) : was.answer(...words);

  /* A source without anything new has no other day on its page, and it was read today all the same */
  fresh = s => was.fresh(s) || arr(R.data?.lines).some(l => ["read", "unchanged", "written", "partial"].includes(l.state)
    && l.at && wall(l.at).startsWith(today) && [l, ...arr(l.with)].some(x => x.id === s.page_id));

  /* The sources: each line with its last reading and its own button, and at the end the ones that the button does not read */
  VIEWS.sources = () => {
    if (!has()) return was.sources();
    const [shell] = was.sources(), D = R.data;
    return [shell, () => {
      const hit = (...parts) => !S.sq || matches(S.sq, ...parts.map(plain)), r = D.request?.one;
      const titled = s => `<b>${address(s.url) ? anchor(s.url, esc(source(s))) : esc(source(s))}</b>`;
      const badge = s => `<span class="badge">${esc([...source(s)][0]?.toUpperCase())}</span>`;
      const line = s => {
        const with_ = arr(s.with).map(source), bad = ["failed", "login", "blocked"].includes(s.state) || s.by === "login" && s.state !== "read";
        if (!hit(s.title, s.label, ...with_)) return "";
        const told = R.one === s.id && R.told, n = with_.length, names = join(with_);
        const more = n > 2 ? `<details><summary>${h("rfMore", { n })}</summary>${esc(names)}</details>` : "";
        const label = told || [s.label, !more && n && t("rfWith", { names })].filter(Boolean).join(" ");
        return `<div class="source rf-line ${bad ? "off" : ""}">${badge(s)}<div class="grow">${titled(s)}<span>${esc(label)}</span>${more}</div>`
          + (one(s.id) && round()?.state !== "open" ? act(`rfone:${s.id}`, h(opens(r) ? "rfOne" : "rfCopyOne"), "mini") : "") + "</div>";
      };
      const group = (k, l) => { const html = l.map(line).join(""); return html && `<h2 class="label">${h(k)}</h2>${html}`; };
      const lines = arr(D.lines), out = arr(D.outside).filter(s => hit(s.title, s.why, s.reason)).map(s =>
        `<div class="source rf-line">${badge(s)}<span class="grow">${titled(s)}<span>${esc(dots(s.why, plain(s.reason || "")))}</span></span><span class="aside">${esc(s.label)}</span></div>`).join("");
      // What the line of the round already says is not said again below it
      const failed = arr(D.failures).filter(f => !(D.round?.label || "").includes(f.label)).map(f => box({ bad: true, title: f.label })).join("");
      const html = failed + group("rfAgent", lines.filter(s => s.by !== "login")) + group("rfLogin", lines.filter(s => s.by === "login"))
        + (out && `<h2 class="label">${h("rfOutside")}</h2>${out}`);
      return [round()?.label ? reads() : "", html || none("noMatch")]; // before the first round, the line at the top says it
    }];
  };

  Object.assign(DO, { rfall: () => ask(R.data?.request?.all), rfone: id => ask(one(id), id) });
  document.addEventListener("visibilitychange", () => { if (document.hidden) clearTimeout(timer); else again(); });
  S.roundStatus = R; R.sync = look;
  addEventListener("online", look);
  addEventListener("focus", again);
  look();
}
withRefresh();
