/* Delegate opens a draft in the program of the agents, with the task and what the person wrote. The person sends it there.
   Nothing starts, and nothing is recorded, from here. */
"use strict";
Object.assign(DESK_STRINGS, {
"delegate":["Delegate","Delegar","Delegar"],
"delegateTask":["Delegate: {what}","Delegar: {what}","Delegar: {what}"],
"delegateHere":["Reply in T3","Responder en T3","Responder no T3"],
"choosePlace":["Choose where","Elegir dónde","Escolher onde"],
"newTalkIn":["New conversation in {name}","Conversación nueva en {name}","Conversa nova em {name}"],
"goOnIn":["Continue in “{name}”","Continuar en «{name}»","Continuar em “{name}”"],
"twoWays":["Answer records it in the wiki, and you can undo it. Delegate opens a conversation in T3 with all of this, for you to send.","Responder lo registra en la wiki, y puedes deshacerlo. Delegar abre una conversación en T3 con todo esto, para que tú la envíes.","Responder registra na wiki, e dá para desfazer. Delegar abre uma conversa no T3 com tudo isto, para você enviar."],
"freeAll":["Write an answer, a question or a request","Escribe una respuesta, una duda o un pedido","Escreva uma resposta, uma dúvida ou um pedido"],
"delegateFree":["Write a question or what you want done","Escribe una duda o lo que quieres que se haga","Escreva uma dúvida ou o que você quer que façam"],
"delegateWay":["Delegate opens a conversation in T3 with all of this, for you to send.","Delegar abre una conversación en T3 con todo esto, para que tú la envíes.","Delegar abre uma conversa no T3 com tudo isto, para você enviar."],
"newTalk":["New conversation without a project","Conversación nueva sin proyecto","Conversa nova sem projeto"],
"beginNow":["To have it done now, delegate it","Para que empiece ahora, delega","Para começar agora, delegue"],
"delegateOpening":["Preparing the draft…","Preparando el borrador…","Preparando o rascunho…"],
"delegateOpened":["The draft is open in T3, in {name}. Nothing starts until you send it there.","El borrador está abierto en T3, en {name}. Nada empieza hasta que lo envíes allí.","O rascunho está aberto no T3, em {name}. Nada começa até você enviar lá."],
"delegateAlone":["The draft is open in T3. Nothing starts until you send it there.","El borrador está abierto en T3. Nada empieza hasta que lo envíes allí.","O rascunho está aberto no T3. Nada começa até você enviar lá."],
"delegateStays":["T3 did not open. Copy the message and paste it in a conversation.","T3 no se abrió. Copia el mensaje y pégalo en una conversación.","O T3 não abriu. Copie a mensagem e cole numa conversa."],
"copyMessage":["Copy the message","Copiar el mensaje","Copiar a mensagem"],
"taskTalks":["Conversations of this task","Conversaciones de esta tarea","Conversas desta tarefa"],
"told_one":["1 conversation","1 conversación","1 conversa"],
"told_other":["{n} conversations","{n} conversaciones","{n} conversas"],
"talk_closed":["Closed","Cerrada","Encerrada"],
"talk_needs_you":["Needs you","Te necesita","Precisa de você"],
"talk_working":["At work","En marcha","Andando"],
"talk_waiting":["Waiting","Esperando","Esperando"],
"talk_stuck":["Stopped","Detenida","Parada"],
"talk_quiet":["Open","Abierta","Aberta"],
"delegate_changed":["The task changed. Look at it again.","La tarea cambió. Mírala de nuevo.","A tarefa mudou. Veja de novo."],
"delegate_secret":["Take out the password or the code. It would go to the conversation.","Quita la contraseña o el código. Iría a la conversación.","Tire a senha ou o código. Iria para a conversa."],
"delegate_too_long":["Write up to 3,000 characters.","Escribe hasta 3.000 caracteres.","Escreva até 3.000 caracteres."],
"delegate_no_session":["The session ended. Open the desk again.","La sesión terminó. Abre la mesa de nuevo.","A sessão terminou. Abra a Central de novo."],
"delegate_nowhere":["This wiki allows none of the projects that are in T3.","Esta wiki no permite ninguno de los proyectos de T3.","Esta wiki não libera nenhum dos projetos do T3."],
"delegate_other":["The draft could not be prepared. Try again.","No se pudo preparar el borrador. Inténtalo de nuevo.","Não deu para preparar o rascunho. Tente de novo."]
});

{
  const D = { places: new Map(), open: "", busy: false };
  const chat = url => /^t3code:\/\/threads\/[\w:.%~-]+\/[\w:.%~-]+$/.test(url || "");
  const ready = () => !!S.delegate && !S.wrong && !S.offline && verb({ kind: "question" }) === "record";
  const task = (project_id, ref) => ({ project_id: project_id || "~", ref });
  const ofItem = i => task(i.project_id, { kind: "item", id: i.code, mark: i.mark });
  const ofAgent = r => task(r.project_id, { kind: "agent", id: r.project, since: r.since ?? null, question: r.question, ...r.event && { event: r.event } });
  const button = (one, what, cls = "sec", to = "", text = icon("out") + h("delegate")) =>
    `<button type="button" class="${cls} dg" data-delegate="${esc(JSON.stringify({ ...one, to }))}" aria-label="${esc(to ? t("delegateHere") : t("delegateTask", { what }))}">${text}</button>`;
  // The arrow shows the other places inside the card: another project, or a conversation that already exists
  function withPlaces(one, what, cls) {
    const key = JSON.stringify(one), on = D.open === key, list = D.places.get(key);
    const rows = arr(list).map(p => button(one, what, "dg-place", p.id,
      icon(p.kind === "conversation" ? "pen" : "out") + `<span>${h(p.kind === "conversation" ? "goOnIn" : p.name ? "newTalkIn" : "newTalk", { name: p.name })}</span>`).replace(/ aria-label="[^"]*"/, "")).join("");
    return `<span class="dg-both">${button(one, what, cls)}<button type="button" class="${cls} dg-more" data-places="${esc(key)}" aria-expanded="${on}" aria-label="${h("choosePlace")}" title="${h("choosePlace")}">${icon("right")}</button></span>`
      + (on ? `<div class="dg-places" role="group" aria-label="${h("choosePlace")}">${list ? rows : `<p class="muted">${h("loading")}</p>`}</div>` : "");
  }
  const talksOf = (kind, id) => arr(S.activity?.data?.delegated).filter(x => x.kind === kind && x.id === id && chat(x.link));
  globalThis.wikiDelegate = Object.freeze({
    ready,
    item: (i, places) => !ready() ? "" : places ? withPlaces(ofItem(i), i.name, "sec") : button(ofItem(i), i.name || i.ask),
    action: a => ready() ? button(task(a.project_id, { kind: "action", id: a.page_id }), plain(a.title)) : "",
    agent: r => ready() ? button(ofAgent(r), r.short || r.question) : "",
    project: p => ready() ? withPlaces(task(p.id, null), p.name, "sec") : "",
    // To answer who asked, or to take the request to somebody else
    asked: (r, here) => `<div class="free-acts">${here ? button(ofAgent(r), "", "cta", `in:${r.project}`, icon("out") + h("delegateHere")) : ""}${withPlaces(ofAgent(r), r.short || r.question, "sec")}</div>`,
    beside: (row, other) => other && `<div class="dg-row">${row}${other}</div>`,
    told: (kind, id) => { const n = talksOf(kind, id).length; return n ? many("told", n) : ""; },
    talks: (kind, id) => {
      const list = talksOf(kind, id);
      return list.length ? `<section class="dg-talks"><h3 class="label">${h("taskTalks")}</h3><ul>${list.slice(0, 6).map(x =>
        `<li><a href="${esc(x.link)}">${esc(x.title)}</a> <span class="muted">${esc(dots(t(`talk_${x.state}`), stampOf(x.at)))}</span></li>`).join("")}</ul></section>` : "";
    }
  });

  // The line stays in sight, also over the card, until the person closes it
  function tell(text, message = "", bad = false) {
    $("#dg-told")?.remove();
    if (!text) return;
    const box = document.createElement("div");
    box.id = "dg-told"; box.className = bad ? "bad" : "";
    box.innerHTML = `${icon(bad ? "alert" : "out")}<p>${esc(text)}</p>${message ? `<button type="button" class="sec" data-told="copy">${h("copyMessage")}</button>` : ""}
      <button type="button" class="ico" data-told="close" aria-label="${h("closeItem")}">${icon("cross")}</button>`;
    box.message = message;
    ($("dialog[open]") || document.body).append(box); say(text);
  }
  document.addEventListener("close", () => { const told = $("#dg-told"); if (told) document.body.append(told); }, true);
  const key = ref => ref?.kind === "item" ? ref.id : "";
  function words({ ref }) {
    if (ref?.kind === "agent") return $("#p-text")?.closest(".p-draft") && S.view === "agent" ? $("#p-text").value : "";
    const k = key(ref), i = k && S.by.get(k);
    return i && !stale(i) ? drafts.text(k) : "";
  }
  async function draft(request) {
    if (D.busy) return;
    D.busy = true; tell(t("delegateOpening"));
    try {
      const made = await S.delegate({ op: "draft", ...request, text: words(request) });
      if (!/^t3code:\/\/(?:new\?|threads\/)/.test(made.url)) throw Error();
      const left = await openApp(made.url);
      tell(t(!left ? "delegateStays" : made.place ? "delegateOpened" : "delegateAlone", { name: made.place }), made.message, !left);
      D.places.clear();
    } catch (error) {
      const known = DESK_STRINGS[`delegate_${error?.code}`] ? error.code : "other";
      if (known === "secret" && key(request.ref)) S.hideDraft?.(request.ref.id);
      tell(t(`delegate_${known}`), "", true);
      if (known === "changed" || known === "no_session") refresh();
    } finally { D.busy = false; }
  }
  async function places(id) {
    D.open = D.open === id ? "" : id; render();
    if (!D.open) return;
    try { D.places.set(id, (await S.delegate({ op: "places", ...JSON.parse(id) })).places); } catch (error) {
      D.open = ""; tell(t(DESK_STRINGS[`delegate_${error?.code}`] ? `delegate_${error.code}` : "delegate_other"), "", true);
    }
    render(); if (D.open === id) focusOn($(".dg-places button"));
  }
  addEventListener("click", async e => {
    const el = e.target.closest?.("[data-delegate],[data-places],[data-told]");
    if (!el || e.detail > 1) return;
    if (el.dataset.delegate) return draft(JSON.parse(el.dataset.delegate));
    if (el.dataset.places) return places(el.dataset.places);
    const { message } = $("#dg-told");
    if (el.dataset.told === "close") return tell("");
    if (await copy(message)) el.textContent = t("copied");
  });
}
