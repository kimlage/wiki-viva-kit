"use strict";
Object.assign(DESK_STRINGS, {
"record":["Answer","Responder","Responder"],
"record_hint":["a tap records it in the wiki, with what you write","un toque lo registra en la wiki, con lo que escribas","um toque já registra na wiki, com o que você escrever"],
"oneWay":["Answer records it in the wiki. You can undo it. It does not pay or send anything.","Responder lo registra en la wiki. Puedes deshacerlo. No paga ni envía nada.","Responder registra na wiki. Dá para desfazer. Não paga nem envia nada."],
"askedAnew":["The question changed after you read it. See it above before you answer.","La pregunta cambió después de que la leíste. Mírala arriba antes de responder.","A pergunta mudou depois que você leu. Veja acima antes de responder."],
"readIt":["I read it","Ya la leí","Já li"],
"youAnswered":["You answered","Respondiste","Você respondeu"],
"record_here":["Here: tap an answer.","Aquí mismo: toca una respuesta.","Aqui mesmo: toque numa resposta."],
"a_did_note":["In their next round, the agents look for the proof and close it","En la próxima ronda, los agentes buscan la prueba y lo cierran","Na próxima rodada, os agentes conferem e fecham"],
"a_forMe_note":["Copies the request for an agent","Copia el pedido para un agente","Copia o pedido para um agente"],
"a_drop_note":["In their next round, the agents close it, with your reason","En la próxima ronda, los agentes lo cierran, con tu motivo","Na próxima rodada, os agentes fecham, com o seu motivo"],
"thisMac":["this Mac","este Mac","neste Mac"],
"thisComputer":["this computer","este equipo","neste computador"],
"saved":["Recording in the wiki…","Registrando en la wiki…","Registrando na wiki…"],
"savedHeld":["Saved on {here}. It is not in the wiki yet.","Guardado en {here}. Todavía no está en la wiki.","Guardado {here}. Ainda não está na wiki."],
"inWiki":["Recorded in the wiki {when}.","Registrado en la wiki {when}.","Registrado na wiki {when}."],
"atTime":["at {time}","a las {time}","às {time}"],
"atOne":["at {time}","a la {time}","à {time}"],
"list_downloading":["Getting the newest list.","Bajando la lista más nueva.","Baixando a lista mais nova."],
"list_old":["The list may be old.","La lista puede ser antigua.","A lista pode estar antiga."],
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
"is_no_session":["Read only. Open it with the shortcut of the Desk.","Solo lectura. Ábrela con el atajo de la Mesa.","Só leitura. Abra pelo atalho da Central."],
"off_not_fetched":["Fetch the default branch from origin and reopen.","Trae la rama principal de origin y vuelve a abrir.","Busque a branch principal de origin e reabra."],
"off_not_approved":["The page does not show the approved branch.","La pantalla no muestra la rama aprobada.","A tela não mostra a branch aprovada."],
"off_no_git":["This folder has no Git.","Esta carpeta no tiene Git.","Esta pasta não tem Git."],
"off_no_remote":["Git has no remote called origin.","Git no tiene un remoto llamado origin.","O Git não tem um remoto chamado origin."],
"off_no_identity":["Git does not know your name and email.","Git no sabe tu nombre y tu correo.","O Git não sabe seu nome e seu e-mail."],
"off_other_desk":["Another Desk of this computer has the answers.","Otra Mesa de este equipo tiene las respuestas.","Outra Central deste computador cuida das respostas."],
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
LINES.record = "M5 5h14a1 1 0 011 1v9a1 1 0 01-1 1h-7l-4 4v-4H5a1 1 0 01-1-1V6a1 1 0 011-1z";

const CODE = /^#([\w-]{20,})$/.exec(location.hash)?.[1];
if (CODE) history.replaceState(null, "", location.pathname);

function withAnswers() {
  const was = { header, center, side, answers, record, notice, read, answer, unmark: DO.unmark }, KEY = "wiki-desk:session";
  const A = { turn: 0, stuck: [], size: 0, told: [], how: "python3 scripts/wiki_today.py --answers --ref origin/main" };
  let session = "", timer;
  const stored = () => { try { session = localStorage.getItem(KEY) || ""; } catch { /* a private window */ } };
  const rows = () => A.status?.answers || [], all = () => rows().concat(A.stuck), find = key => all().find(a => a.key === key);
  S.codeOf = key => find(key)?.code;
  const kept = () => rows().filter(a => a.state === "saved");
  const keepStuck = test => { A.stuck = A.stuck.filter(test); };
  const waits = a => /saved|undoing/.test(a.state), line = a => `${a.title}: ${words(a)}`;
  // "Leave until" asks nothing of an agent, in whatever language it was given
  const asks = a => !DESK_STRINGS.a_later.includes(a.label);
  const words = a => a.day || a.time ? said(a).replace(`${a.label}. `, `${a.label}${asks(a) ? ", " : " "}`) : said(a);
  const here = () => t(/Mac/.test(navigator.userAgent) ? "thisMac" : "thisComputer");

  async function identify() {
    const reply = await fetch("answers.json?identity", { cache: "no-store", signal: AbortSignal.timeout(1e4) });
    if (!reply.ok) throw Error();
    sameWiki(await reply.json());
  }
  async function ask(path, body) {
    if (body && S.wrong) throw Error();
    if (S.repo) await identify();
    if (path === "reply" && (S.board?.incomplete() || !arr(S.data.needs_you).some(n => n.reply_id === body.reply_id && !n.delivery)))
      throw Object.assign(Error(), { code: "changed" });
    const headers = { "X-Desk-Session": session, "Content-Type": "application/json" };
    const reply = await fetch(path, { method: body ? "POST" : "GET", headers, body: body && JSON.stringify(body), cache: "no-store",
      signal: !body ? AbortSignal.timeout(10000) : path === "reply" || path === "delegate" ? AbortSignal.timeout(45000) : undefined });
    const told = await reply.json();
    if (!reply.ok) throw Object.assign(new Error(), told.error, { status: reply.status });
    return path === "session" ? told : sameWiki(told);
  }
  S.delegate = request => ask("delegate", request);
  S.sendReply = (reply_id, text) => ask("reply", { reply_id, text });
  async function enter(code) {
    session = (await ask("session", { code })).session;
    localStorage.setItem(KEY, session);
  }
  stored();
  let entered;
  const app = globalThis.wikiVivaDesk;
  S.enter = async code => {
    await enter(code);
    const status = await ask("answers.json");
    A.turn++; take(status); render();
    return status.session;
  };
  function take(status) {
    S.login = app?.signIn && status && !status.read_only && !status.session;
    S.downloadFailed = status?.problem || status?.list;
    S.checking = !!status?.checking;
    A.status = status; A.how = status?.how_to_read || A.how; clearTimeout(timer);
    keepStuck(a => find(a.key) === a);
    if (S.checking || rows().some(waits) || status?.list || status?.commit && status.commit !== S.data?.content?.commit) timer = setTimeout(poll, status.problem || S.offline ? 1e4 : 3e3);
  }
  read = async () => {
    for (;;) {
      const { turn } = A, day = await was.read();
      if (CODE) await (entered ??= enter(CODE).catch(() => {}));
      const status = await ask("answers.json").catch(e => { if (e.status === 404) return null; throw e; });
      if (turn === A.turn) { take(status); return day; }
    }
  };
  async function poll() {
    const { turn } = A;
    if (document.hidden || S.busy) return take(A.status);
    if (S.wrong) return refresh();
    try {
      const status = await ask("answers.json");
      if (turn !== A.turn || S.busy) return;
      const moved = S.offline || S.checking && !status.checking || status.commit && status.commit !== S.data.content?.commit
        || status.list !== A.status?.list || JSON.stringify(status.answers) !== JSON.stringify(A.status?.answers);
      take(status); render(); if (moved) refresh();
    } catch { S.offline = true; take(A.status); render(); }
  }
  const post = async (path, body) => { const status = await ask(path, body); A.turn++; S.offline = false; take(status); };

  function closed() {
    const why = A.status?.read_only;
    return !A.status ? t("readOnly") : why ? `${t("readOnly")}. ${reason("off", why)}` : A.status.session ? "" : S.login ? t("login") : is("no_session");
  }
  const reason = (kind, { code, message }) => DESK_STRINGS[`${kind}_${code}`] ? t(`${kind}_${code}`, { why: message }) : message;
  const is = code => reason("is", { code });
  verb = i => i.kind === "action" ? "copy" : S.login ? "login" : closed() ? "copy" : "record";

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
    const html = (A.status?.list ? `<span class="${A.status.list}">${h(`list_${A.status.list}`)}</span>` : "") + (why ? icon("lock") + esc(why) : n ? icon("turn") + esc(many("unsent", n)) : "");
    for (const el of $$(".lock")) if (el.told !== html) { el.innerHTML = el.told = html; el.title = ""; }
  };
  notice = () => {
    const n = S.notice, a = find(n.answer);
    if (!n.answer) return was.notice();
    // An older answer may keep the item aside
    const note = a ? where(a) : t("undone") + (S.by.get(n.undone)?.mine ? ` ${t("cameBack")}` : "");
    return box({ ...n, note, icon: n.undone ? "back" : a?.state === "saved" ? "record" : "check" }, undoes(a, "quiet", 'title="Z" aria-keyshortcuts="Z"'), 'id="notice"');
  };
  record = r => {
    const a = r.kind === "answered" && row(r);
    if (a && a === given(S.by.get(S.key))) return ""; // it is where the answers were
    return a ? banner("pen", `<b>${h("record_answered")}:</b> ${esc(words(r))}<br><span class="muted" id="a-${a.key}"></span>`, undoes(a, "sec")) : was.record(r);
  };
  const same = (r, a) => ["at", "label", "text", "day", "time"].every(k => r[k] === a[k]), row = (r, code = S.key) => rows().find(a => a.code === code && same(r, a));
  // One answer at a time: while it can be undone, the item does not take another one, unless its day came and brought it back
  const given = i => { const r = arr(i?.history).at(-1), a = r?.kind === "answered" && row(r, i.code); return a && a.undo && !a.problem && a.state !== "undoing" && !(a.day <= today && i.aside !== "answered") ? a : null; };
  function trouble() {
    const { problem } = A.status || {}, waiting = rows().filter(waits);
    if (!problem || !waiting.length) return "";
    const others = waiting.filter(a => a.key !== S.notice?.answer), lines = others.filter(a => a.state === "saved").map(line);
    if (lines.length > 3) lines.splice(3, 999, low(t("more", { n: lines.length - 3 })));
    const note = others.length && [t(lines.length ? "savedHeld" : "undoingHeld", { here: here() }), ...lines].join("\n");
    return box({ bad: true, title: reason("problem", problem), note },
      `<div>${closed() ? "" : way("retry", "tryAgain")}${kept().length ? way("copyKept", "copy", "copy") : ""}</div>`);
  }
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
    const n = S.notice, a = find(n?.answer);
    if (n?.answer && (a ? a.problem : !n.undone)) S.notice = null;
    if (A.note !== (A.note = S.notice)) A.told = texts("#news b");
    was.center();
    if (!$("#news")) $("#top").insertAdjacentHTML("beforebegin", '<div id="news" tabindex="-1"></div>');
    paint("#news", trouble() + all().filter(a => a.problem).map(refusal).join(""));
    paint("#why", A.why?.at === S.key ? `<div class="foot">${box({ bad: true, title: A.why.text })}</div>` : "");
    for (const r of arr(S.by.get(S.key)?.history)) { const a = row(r); if (a) paint(`#a-${a.key}`, esc(where(a, r.pending))); }
    // Whoever only hears the page hears what is new
    const told = texts(S.notice?.answer ? "#news b,#notice p>*" : "#news b"), fresh = told.filter(s => !A.told.includes(s)).join(" ");
    A.told = told; if (fresh) say(fresh);
  };
  answers = i => {
    const a = given(i), delegate = globalThis.wikiDelegate?.item(i, true);
    if (!a) return `${was.answers(i)}<div id="why"></div>`;
    return `<div class="done" id="done" tabindex="-1">${icon("check")}<div><p class="label">${h("youAnswered")}</p><b>${esc(words(a))}</b><p class="muted" id="a-${a.key}"></p></div>${undoes(a, "sec", 'title="Z" aria-keyshortcuts="Z"')}</div>`
      + (stale(i) ? anew(i) : delegate ? `<p class="label asks">${h("beginNow")}</p>${writing(i, delegate, "delegateFree")}` : "") + '<div id="why"></div>';
  };
  side = () => {
    was.side();
    const text = request(), done = text === A.asked;
    if (!$("#request")) $('.tray[data-tab="answered"]')?.insertAdjacentHTML("beforeend", '<div class="foot" id="request"></div>');
    paint("#request", text && act("request", icon(done ? "check" : "copy") + h(done ? "copied" : "copyRequest"), "sec"));
  };
  function request() {
    const lines = S.items.filter(i => i.pending).map(i => `${i.code}: ${arr(i.history).filter(r => r.pending).map(words).join(" ")}`);
    return lines.length ? [t("request", { how: `git fetch && ${A.how}` }), ...lines].join("\n") : "";
  }

  answer = (label, kind, value) => {
    if (S.wrong) return;
    const mode = verb(S.by.get(S.key));
    if (mode === "login") return app.signIn();
    if (mode === "copy") return was.answer(label, kind, value);
    // What is written goes with the answer that is tapped
    const text = kind === "text" ? "" : drafts.along(S.key);
    if (label === t("a_forMe")) return text && !kind ? was.answer(label, "text", text) : was.answer(label, kind, value);
    give({ label, ...text && { text }, [kind === "date" ? "day" : kind]: value }, undefined, S.panel?.item);
  };
  // The mark is of the item the person read
  async function give({ label, day, time, text }, key = crypto.randomUUID(), i = S.by.get(S.key)) {
    if (S.wrong) return;
    const sent = { key, code: i.code, mark: i.mark, label, day, time, text }, card = $("#card");
    await leave(async () => {
      const slow = setTimeout(() => { card.style.opacity = .6; }, 250);
      A.why = null;
      if (i.withdrawn) { clearTimeout(slow); return refuse("gone", { ...sent, title: i.name }); }
      try { await post("answers", sent); } catch (e) { card.style.opacity = ""; return refuse(e.code, { ...sent, title: i.name || i.title }); } finally { clearTimeout(slow); }
      const a = find(key); keepStuck(a => a.code !== i.code);
      return a && (sooner(a, true), { answer: key, title: line(a) });
    }, text);
    if (!A.why) refresh();
  }
  function refuse(code, sent) {
    if (S.wrong) return render();
    if (code === "no_session" && app?.signIn) { take({ ...A.status, session: false }); return render(); }
    const text = reason("why", { code });
    if (code === "secret") hide(sent.code);
    if (text) {
      A.why = { at: sent.code, text }; render(); say(text);
      return $("#why")?.scrollIntoView({ block: "nearest" });
    }
    keepStuck(a => a.code !== sent.code);
    if (!rows().some(a => a.code === sent.code && a.problem === code && words(a) === words(sent))) A.stuck.push({ ...sent, problem: code || "other" });
    S.panel = null; render(); say(texts("#news b").at(-1));
    if (held()) focusOn($("#news")); $("#news").scrollIntoView({ block: "center" });
  }
  // A text that was refused leaves the disk, and stays on the screen to be corrected
  function hide(code) { drafts.unsafe.add(code); drafts.set(code, drafts.text(code)); }
  S.hideDraft = hide;
  function sooner(a, given) {
    A.size = Math.max(A.size, S.batch);
    const d = S.data, i = d.items.find(x => x.code === a.code), open = S.mine.map(x => x.code).filter(c => c !== a.code);
    if (!i) return;
    for (const k of ["answered", "to_handle", "left_out_due", "snoozed"]) d[k] = arr(d[k]).filter(c => c !== a.code);
    i.history = arr(i.history).filter(r => !same(r, a));
    if (given) i.history.push({ ...a, kind: "answered", pending: asks(a) });
    const last = i.history.at(-1), away = given || last?.kind === "answered" && !(last.day <= today);
    if (away) d.answered.push(a.code);
    if (last?.pending) d.to_handle.push(a.code);
    i.comes_back = away && last.day > today && last.day;
    d.front = (away ? open : [a.code, ...open]).slice(0, A.size); apply(d);
  }
  function fail({ code }, other) {
    const title = is(code) || other;
    if (title) { set("notice", { bad: true, title }); say(title); }
    refresh();
  }
  Object.assign(DO, {
    undo: async key => {
      const a = find(key), at = location.hash, i = S.by.get(a.code), old = S.read?.key === a.code && stale(i) && S.read;
      try { await post("answers/undo", { key }); } catch (e) { return fail(e, t("notUndone")); }
      sooner(a, false); S.read = old || null; // a question that changed since then is still to be read
      if (a.text) { const more = drafts.text(a.code).trim(); drafts.set(a.code, more && more !== a.text ? `${a.text}\n${more}` : a.text, old ? old.mark : undefined); }
      // Not for whoever went on, or when it left the list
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
    unmark: key => { const undo = !key && $('#notice [data-do^="undo:"],#done [data-do^="undo:"]'); undo ? undo.click() : was.unmark(key); }
  });
  async function share(list) {
    const title = list.map(a => `${a.code}: ${words(a)}`).join("\n"), note = t("copiedNote");
    if (await copy(title)) { set("notice", { title, note }); say(note); }
  }
  on("input", () => { if ($("#why .notice")) { A.why = null; paint("#why", ""); } });
  on("beforeunload", e => { if (A.stuck.length) e.preventDefault(); });
  on("storage", e => { if (e.key === KEY) { stored(); A.turn++; refresh(); } });
  document.addEventListener("visibilitychange", () => S.data && poll());
}
