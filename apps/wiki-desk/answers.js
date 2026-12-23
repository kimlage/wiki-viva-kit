/* Answers that go to the wiki. The service loads this before desk.js, only when the wiki has them on.
   withAnswers() replaces some functions of desk.js. See docs/references/guides/desk.md. */
"use strict";
Object.assign(DESK_STRINGS, {
"record":["Answer","Responder","Responder"],
"record_hint":["It records your choice. It does not pay or send anything.","Registra tu elección. No paga ni envía nada.","Registra sua escolha. Não paga nem envia nada."],
"record_here":["Here: tap an answer.","Aquí mismo: toca una respuesta.","Aqui mesmo: toque numa resposta."],
"a_forMe_note":["Copies the request for an agent","Copia el pedido para un agente","Copia o pedido para um agente"],
"thisMac":["this Mac","este Mac","neste Mac"],
"thisComputer":["this computer","este equipo","neste computador"],
"saved":["Saved on {here}. It goes to the wiki in a moment.","Guardado en {here}. Irá a la wiki en un momento.","Guardado {here}. Vai para a wiki em instantes."],
"savedHeld":["Saved on {here}. It is not in the wiki yet.","Guardado en {here}. Todavía no está en la wiki.","Guardado {here}. Ainda não está na wiki."],
"inWiki":["In the wiki {when}.","En la wiki {when}.","Na wiki {when}."],
"atTime":["at {time}","a las {time}","às {time}"],
"atOne":["at {time}","a la {time}","à {time}"],
"mayBeOld":["The list may be old.","La lista puede ser antigua.","A lista pode estar antiga."],
"unsent_one":["1 answer is not in the wiki yet","1 respuesta todavía no está en la wiki","1 resposta ainda não está na wiki"],
"unsent_other":["{n} answers are not in the wiki yet","{n} respuestas todavía no están en la wiki","{n} respostas ainda não estão na wiki"],
"undo":["Undo","Deshacer","Desfazer"],
"undone":["Undone.","Deshecho.","Desfeito."],
"cameBack":["The item is back.","El asunto volvió.","O item voltou."],
"undoing":["Undone here. It leaves the wiki in a moment.","Deshecho aquí. Saldrá de la wiki en un momento.","Desfeito aqui. Sai da wiki em instantes."],
"undoingHeld":["Undone here. The wiki may still have it.","Deshecho aquí. Puede que siga en la wiki.","Desfeito aqui. Ainda pode estar na wiki."],
"notUndone":["It could not be undone.","No se pudo deshacer.","Não deu para desfazer."],
"gotIt":["Got it","Entendido","Entendi"],
"is_handled":["An agent already handled it. Answer again.","Un agente ya lo atendió. Responde otra vez.","Um agente já tratou. Responda de novo."],
"is_changed":["The item changed.","El asunto cambió.","O item mudou."],
"is_gone":["The item left the list.","El asunto salió de la lista.","O item saiu da lista."],
"is_unplaced":["The page of the item did not take it.","La página del asunto no lo aceptó.","A página do item não aceitou."],
"is_no_session":["Read only. Open it with the shortcut of the Desk.","Solo lectura. Ábrela con el atajo de la Mesa.","Só leitura. Abra pelo atalho da Mesa."],
"off_not_approved":["The page does not show the approved branch.","La pantalla no muestra la rama aprobada.","A tela não mostra a branch aprovada."],
"off_no_git":["This folder has no Git.","Esta carpeta no tiene Git.","Esta pasta não tem Git."],
"off_no_remote":["Git has no remote called origin.","Git no tiene un remoto llamado origin.","O Git não tem um remoto chamado origin."],
"off_no_identity":["Git does not know your name and email.","Git no sabe tu nombre y tu correo.","O Git não sabe seu nome e seu e-mail."],
"off_other_desk":["Another Desk of this computer has the answers.","Otra Mesa de este equipo tiene las respuestas.","Outra Mesa deste computador cuida das respostas."],
"off_state":["The file with your answers cannot be read.","No se puede leer el archivo de tus respuestas.","O arquivo das suas respostas não abre."],
"off_system":["Answers need macOS or Linux.","Las respuestas necesitan macOS o Linux.","As respostas precisam de macOS ou Linux."],
"why_secret":["It looks like a password or a code. I did not save it.","Parece una contraseña o un código. No lo guardé.","Parece senha ou código. Não guardei."],
"why_too_long":["The text is too long. Write up to 2,000 characters.","El texto es demasiado largo. Escribe hasta 2.000 caracteres.","O texto ficou longo demais. Escreva até 2.000 caracteres."],
"why_past_day":["Choose today or a day to come.","Elige hoy o un día que esté por venir.","Escolha hoje ou um dia à frente."],
"notIn":["Your answer did not go in.","Tu respuesta no entró.","Sua resposta não entrou."],
"notSaved":["Your answer was not saved.","Tu respuesta no se guardó.","Sua resposta não foi guardada."],
"confirm":["Confirm the answer","Confirmar la respuesta","Confirmar a resposta"],
"seeItem":["See the item","Ver el asunto","Ver o item"],
"discard":["Discard","Descartar","Descartar"],
"problem_offline":["The wiki did not answer. I will try again by myself.","La wiki no respondió. Lo intentaré otra vez.","A wiki não respondeu. Vou tentar de novo sozinha."],
"problem_busy":["The wiki kept changing. I will try again by myself.","La wiki no dejaba de cambiar. Lo intentaré otra vez.","A wiki mudou várias vezes. Vou tentar de novo sozinha."],
"problem_late":["The last try may still arrive. I will look again by myself.","El último envío aún puede llegar. Volveré a mirar.","O último envio ainda pode chegar. Vou conferir de novo sozinha."],
"problem_failed":["It could not be sent: {why}","No se pudo enviar: {why}","Não deu para enviar: {why}"],
"problem_credential":["Git could not enter the wiki: check its password.","Git no pudo entrar en la wiki: revisa su contraseña.","O Git não conseguiu entrar na wiki: confira a senha dele."],
"problem_protected":["The wiki does not take answers directly in its main branch.","La wiki no acepta respuestas directas en su rama principal.","A wiki não aceita respostas direto na branch principal."],
"problem_off":["Answers were turned off in the wiki.","Las respuestas se desactivaron en la wiki.","As respostas foram desligadas na wiki."],
"copyRequest":["Copy request","Copiar pedido","Copiar pedido"],
"request":["Handle my answers that are waiting in the list of the day. See them with: {how}. They record my choices. They do not authorize paying, sending, deleting or publishing.","Atiende mis respuestas que esperan en la lista del día. Míralas con: {how}. Registran mis elecciones. No autorizan a pagar, enviar, borrar ni publicar.","Trate as minhas respostas que esperam na lista do dia. Veja com: {how}. Elas registram as minhas escolhas. Não autorizam pagar, enviar, apagar nem publicar."]
});
LINES.record = "M5 13.5V18a1 1 0 001 1h12a1 1 0 001-1v-4.5M12 4v10.5M8 10.5l4 4 4-4";

// The code of --open works once, and leaves the address at once
const CODE = /^#([\w-]{20,})$/.exec(location.hash)?.[1];
if (CODE) history.replaceState(null, "", location.pathname);

function withAnswers() {
  const was = { header, center, side, answers, record, notice, read, answer, unmark: DO.unmark }, KEY = "wiki-desk:session";
  // What the service said last, how often this page changed it, the answers that did not go in, and why the words of one stay in the field
  const A = { status: null, turn: 0, stuck: [], why: null, asked: "", size: 0, told: [] };
  let session = "", timer;
  const stored = () => { try { session = localStorage.getItem(KEY) || ""; } catch { /* a private window may have none */ } };
  const rows = () => A.status?.answers || [], all = () => rows().concat(A.stuck), find = key => all().find(a => a.key === key);
  const kept = () => rows().filter(a => a.state === "saved");
  const keepStuck = test => { A.stuck = A.stuck.filter(test); };
  const waits = a => /saved|undoing/.test(a.state), line = a => `${a.title}: ${words(a)}`;
  // "Leave until" asks nothing of an agent
  const asks = a => a.label !== t("a_later");
  // As the page copies it: "Leave until Friday", "Another day, Friday"
  const words = a => a.day || a.time ? said(a).replace(`${a.label}. `, `${a.label}${asks(a) ? ", " : " "}`) : said(a);
  const here = () => t(/Mac/.test(navigator.userAgent) ? "thisMac" : "thisComputer");

  /* The service */
  async function ask(path, body) {
    const headers = { "X-Desk-Session": session, "Content-Type": "application/json" };
    const reply = await fetch(path, { method: body ? "POST" : "GET", headers, body: body && JSON.stringify(body), cache: "no-store" });
    const told = await reply.json();
    if (!reply.ok) throw Object.assign(new Error(), told.error, { status: reply.status });
    return told;
  }
  async function enter() {
    stored();
    try { if (CODE) localStorage.setItem(KEY, session = (await ask("session", { code: CODE })).session); } catch { /* the page only reads */ }
  }
  const entered = enter();
  function take(status) {
    A.status = status; clearTimeout(timer);
    // The service may have what this page thought lost
    keepStuck(a => find(a.key) === a);
    // Something is on its way, or the wiki is ahead of the list
    if (rows().some(waits) || status?.old || status?.commit && status.commit !== S.data?.content?.commit) timer = setTimeout(poll, status.problem || S.offline ? 1e4 : 3e3);
  }
  read = async () => {
    await entered;
    for (;;) {
      const { turn } = A, day = await was.read(), status = await ask("answers.json").catch(e => { if (e.status === 404) return null; throw e; });
      // Answered meanwhile: this reading is old
      if (turn === A.turn) { take(status); return day; }
    }
  };
  async function poll() {
    const { turn } = A;
    if (document.hidden || S.busy) return take(A.status);
    try {
      const status = await ask("answers.json");
      if (turn !== A.turn || S.busy) return;
      const moved = S.offline || JSON.stringify(status) !== JSON.stringify(A.status) || status.commit !== S.data.content?.commit;
      take(status); render(); if (moved) refresh();
    } catch { S.offline = true; take(A.status); render(); }
  }
  const post = async (path, body) => { const status = await ask(path, body); A.turn++; S.offline = false; take(status); };

  /* Who may answer, and what */
  function closed() {
    const why = A.status?.read_only;
    return !A.status ? t("readOnly") : why ? `${t("readOnly")}. ${reason("off", why)}` : A.status.session ? "" : is("no_session");
  }
  // Without words here, a reason is said as the service said it
  const reason = (kind, { code, message }) => DESK_STRINGS[`${kind}_${code}`] ? t(`${kind}_${code}`, { why: message }) : message;
  const is = code => reason("is", { code });
  verb = i => closed() || i.kind === "action" ? "copy" : "record";

  /* What the page says of an answer */
  const sheet = document.styleSheets[0];
  for (const rule of [
    ".lock{white-space:normal}", "#why .notice{flex:1}", "#news .notice>div{display:flex;flex-wrap:wrap;gap:8px;margin-left:auto}",
    "@media(min-width:641px) and (max-width:1099px){.left-out{width:calc(100% + 14px);margin-inline:-7px}}"
  ]) sheet.insertRule(rule, sheet.cssRules.length);
  function where(a, pending = asks(a)) {
    if (a.state === "refused") return "";
    const at = a.in_wiki_at || "", time = hour(at), one = /^(?:0h|1[h:])/.test(time);
    if (waits(a)) return t(a.state + (A.status.problem || S.offline ? "Held" : ""), { here: here() });
    const when = at.startsWith(today) ? t(one ? "atOne" : "atTime", { time }) : `${near(at)}, ${time}`;
    return t("inWiki", { when }) + (pending ? ` ${t("pending")}.` : "");
  }
  const way = (what, k, sign) => act(what, (sign ? icon(sign) : "") + h(k), "quiet");
  const undoes = (a, cls, attrs) => a?.undo && !closed() ? act(`undo:${a.key}`, icon("back") + h("undo"), cls, attrs) : "";
  header = () => {
    was.header();
    const why = closed(), n = all().filter(a => !/in_wiki|undoing/.test(a.state)).length;
    const html = (A.status?.old ? `<span class="old">${h("mayBeOld")}</span>` : "") + (why ? icon("lock") + esc(why) : n ? icon("turn") + esc(many("unsent", n)) : "");
    for (const el of $$(".lock")) if (el.told !== html) { el.innerHTML = el.told = html; el.title = ""; }
  };
  notice = () => {
    const n = S.notice, a = find(n.answer);
    if (!n.answer) return was.notice();
    // An older answer may keep the item aside
    const note = a ? where(a) : t("undone") + (S.by.get(n.undone)?.mine ? ` ${t("cameBack")}` : "");
    Object.assign(n, { note, icon: n.undone ? "back" : a?.state === "saved" ? "record" : "check" });
    return box(n, undoes(a, "quiet", 'title="Z" aria-keyshortcuts="Z"'), 'id="notice"');
  };
  record = r => {
    const a = r.kind === "answered" && row(r);
    return a ? banner("pen", `<b>${h("record_answered")}:</b> ${esc(words(r))}<br><span class="muted" id="a-${a.key}"></span>`, undoes(a, "sec")) : was.record(r);
  };
  const same = (r, a) => ["at", "label", "text", "day"].every(k => r[k] === a[k]), row = r => rows().find(a => a.code === S.key && same(r, a));
  function trouble() {
    const { problem } = A.status || {}, waiting = rows().filter(waits);
    if (!problem || !waiting.length) return "";
    // The answer just given is in the notice, with its undo
    const others = waiting.filter(a => a.key !== S.notice?.answer), lines = others.filter(a => a.state === "saved").map(line);
    if (lines.length > 3) lines.splice(3, 999, low(t("more", { n: lines.length - 3 })));
    const note = others.length && [t(lines.length ? "savedHeld" : "undoingHeld", { here: here() }), ...lines].join("\n");
    return box({ bad: true, title: reason("problem", problem), note },
      `<div>${closed() ? "" : way("retry", "tryAgain")}${kept().length ? way("copyKept", "copy", "copy") : ""}</div>`);
  }
  // An answer that did not go in, or that could not be undone. One without a state is only in this page
  function refusal(a) {
    const why = is(a.problem), ended = a.problem === "no_session", failed = a.state === "in_wiki", open = !closed(), changed = open && a.problem === "changed" && S.by.has(a.code);
    const title = failed ? `${t("notUndone")} ${why}` : ended ? why : why ? `${why} ${t("notIn")}` : t("notSaved");
    const ways = [
      changed && (S.view === "today" && S.key === a.code ? way(`confirm:${a.key}`, "confirm", "check") : way(`open:${a.code}`, "seeItem")),
      open && (ended || !why) && way(`resend:${a.key}`, "tryAgain"), !changed && !failed && way(`copyOne:${a.key}`, "copy", "copy"),
      (open || !a.state) && way(`discard:${a.key}`, failed ? "gotIt" : "discard")
    ];
    return box({ bad: true, title, note: line(a) }, `<div role="group" aria-label="${esc(line(a))}">${ways.filter(Boolean).join("")}</div>`);
  }
  const texts = q => $$(q).map(el => el.textContent);
  center = () => {
    // A problem has a place of its own. An answer that the service no longer has was undone here, or changed somewhere else
    const n = S.notice, a = find(n?.answer);
    if (n?.answer && (a ? a.problem : !n.undone)) S.notice = null;
    was.center();
    // These change while the person writes, and the card is not painted again
    if (!$("#news")) $("#top").insertAdjacentHTML("beforebegin", '<div id="news" tabindex="-1"></div>');
    if (A.why?.at !== S.key) A.why = null;
    paint("#news", trouble() + all().filter(a => a.problem).map(refusal).join(""));
    paint("#why", A.why ? `<div class="foot">${box({ bad: true, title: A.why.text })}</div>` : "");
    for (const r of arr(S.by.get(S.key)?.history)) { const a = row(r); if (a) paint(`#a-${a.key}`, esc(where(a, r.pending))); }
    // Whoever does not see the page hears what is new
    const told = texts(S.notice?.answer ? "#news b,#notice p>*" : "#news b"), fresh = told.filter(text => !A.told.includes(text));
    A.told = told; if (fresh.length) say(fresh.join(" "));
  };
  answers = i => `${was.answers(i)}${S.panel && verb(i) !== "copy" ? `<p class="muted">${h("record_hint")}</p>` : ""}<div id="why"></div>`;
  side = () => {
    was.side();
    const text = request(), done = text === A.asked;
    if (!$("#request")) $('.tray[data-tab="answered"]')?.insertAdjacentHTML("beforeend", '<div class="foot" id="request"></div>');
    paint("#request", text && act("request", icon(done ? "check" : "copy") + h(done ? "copied" : "copyRequest"), "sec"));
  };
  function request() {
    const lines = S.items.filter(i => i.pending).map(i => `${i.code}: ${arr(i.history).filter(r => r.pending).map(words).join(" ")}`);
    return lines.length ? [t("request", { how: "git fetch && python3 scripts/wiki_today.py --answers --ref origin/main" }), ...lines].join("\n") : "";
  }

  /* Answering and undoing */
  answer = (label, kind, value) => {
    if (verb(S.by.get(S.key)) === "copy" || label === t("a_forMe")) return was.answer(label, kind, value);
    give({ label, [kind === "date" ? "day" : kind]: value });
  };
  // The mark is of the item the person read; the service refuses it for another one
  async function give({ label, day, time, text }, key = crypto.randomUUID(), i = S.by.get(S.key)) {
    const sent = { key, code: i.code, mark: i.mark, label, day, time, text }, card = $("#card");
    await leave(async () => {
      const slow = setTimeout(() => { card.style.opacity = .6; }, 250);
      A.why = null;
      try { await post("answers", sent); } catch (e) { return refuse(e.code, { ...sent, title: i.name || i.title }); } finally { clearTimeout(slow); }
      const a = find(key); keepStuck(a => a.code !== i.code);
      return a && (sooner(a, true), { answer: key, title: line(a) });
    });
    if (!A.why) refresh();
  }
  function refuse(code, sent) {
    $("#card").style.opacity = "";
    const text = reason("why", { code });
    if (text) {
      A.why = { at: sent.code, text }; render(); say(text);
      return $("#why").scrollIntoView({ block: "nearest" });
    }
    keepStuck(a => a.code !== sent.code);
    // The service may already say it of the same words
    if (!rows().some(a => a.code === sent.code && a.problem === code && words(a) === words(sent))) A.stuck.push({ ...sent, problem: code || "other" });
    S.panel = null; render(); say(texts("#news b").at(-1));
    focusOn($("#news")); $("#news").scrollIntoView({ block: "center" });
  }
  // What was just done shows at once
  function sooner(a, given) {
    A.size = Math.max(A.size, S.batch);
    // The next notice is new, also with the same words
    A.told = texts("#news b");
    const d = S.data, i = d.items.find(x => x.code === a.code), open = S.mine.map(x => x.code).filter(c => c !== a.code);
    if (!i) return;
    for (const k of ["answered", "to_handle", "left_out_due", "snoozed"]) d[k] = arr(d[k]).filter(c => c !== a.code);
    i.history = arr(i.history).filter(r => !same(r, a));
    if (given) i.history.push({ ...a, kind: "answered", pending: asks(a) });
    const last = i.history.at(-1), away = given || last?.kind === "answered" && !(last.day <= today);
    if (away) d.answered.push(a.code);
    if (last?.pending) d.to_handle.push(a.code);
    i.comes_back = away && last.day > today ? last.day : null;
    d.front = (away ? open : [a.code, ...open]).slice(0, A.size); apply(d);
  }
  // The next reading says when the service does not answer
  function fail({ code }, other) {
    const title = is(code) || other;
    if (title) { set("notice", { bad: true, title }); say(title); }
    refresh();
  }
  Object.assign(DO, {
    undo: async key => {
      const a = find(key), at = location.hash;
      try { await post("answers/undo", { key }); } catch (e) { return fail(e, t("notUndone")); }
      sooner(a, false); if (!a.label) S.drafts[a.code] = a.text;
      // Not for whoever went to another item meanwhile, or when this one left the list
      if (at === location.hash && S.by.has(a.code)) DO.open(a.code);
      set("notice", { answer: key, undone: a.code, title: a.title }); refresh();
    },
    confirm: key => give(find(key)), resend: key => { const a = find(key); if (S.by.has(a.code)) { DO.open(a.code); give(a, key, a); } else { a.problem = "gone"; render(); } },
    discard: async key => {
      keepStuck(a => a.key !== key);
      if (find(key)) await post("answers/undo", { key }).catch(fail);
      render(); refresh();
    },
    retry: async () => { await post("answers/retry", {}).catch(fail); render(); },
    copyKept: () => share(kept()), copyOne: key => share([find(key)]),
    request: async () => { const text = request(); if (await copy(text)) { A.asked = text; say(t("copied")); render(); } },
    again: () => was.answer(S.marks[S.key].text),
    unmark: key => { const undo = !key && $('#notice [data-do^="undo:"]'); if (undo) undo.click(); else was.unmark(key); }
  });
  async function share(list) {
    const title = list.map(a => `${a.code}: ${words(a)}`).join("\n");
    if (await copy(title)) { set("notice", { title, note: t("copiedNote") }); say(t("copiedNote")); }
  }
  on("input", () => { if (A.why) { A.why = null; paint("#why", ""); } });
  // These texts are only here
  on("beforeunload", e => { if (A.stuck.length) e.preventDefault(); });
  on("storage", e => { if (e.key === KEY) { stored(); A.turn++; refresh(); } });
  document.addEventListener("visibilitychange", () => S.data && poll());
}
