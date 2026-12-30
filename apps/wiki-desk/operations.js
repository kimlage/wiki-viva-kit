/* Keep the dialog outside the repainted region. */
(() => {
  "use strict";
  Object.assign(DESK_STRINGS, {
    "opRunning": ["Work in progress", "En curso", "Em andamento"],
    "opWaiting": ["Waiting for input", "Esperando una respuesta", "Aguardando resposta"],
    "opDone": ["Conversation finished. Check the result in the wiki.", "Conversación terminada. Comprueba el resultado en la wiki.", "Conversa encerrada. Confira o resultado na wiki."],
    "opLink": ["Open link", "Abrir enlace", "Abrir link"],
    "opAccess": ["Context and access", "Contexto y accesos", "Contexto e acessos"],
    "opResolve": ["Resolve", "Resolver", "Resolver"],
    "opPropose": ["Propose a rule change", "Proponer un cambio de regla", "Propor ajuste de regra"],
    "opContext": ["Context", "Contexto", "Contexto"],
    "opChoose": ["Choose a context", "Elige un contexto", "Escolha um contexto"],
    "opEmpty": ["No context is available for this project.", "Este proyecto no tiene contextos disponibles.", "Não há contexto disponível para este projeto."],
    "opRules": ["Inherited rules", "Reglas heredadas", "Regras herdadas"],
    "opAlways": ["These rules always apply.", "Estas reglas se aplican siempre.", "Estas regras sempre se aplicam."],
    "opProcesses": ["Processes", "Procesos", "Processos"],
    "opTools": ["Tools to include", "Herramientas que se incluirán", "Ferramentas a incluir"],
    "opNone": ["None listed", "Ninguno en la lista", "Nenhum registro"],
    "opLocal": ["Access on this device", "Acceso en este dispositivo", "Acessos neste dispositivo"],
    "opLimit": ["This only controls what the Desk sends. It grants no credentials and does not change the executor’s permissions.",
      "Solo controla lo que envía la Mesa. No concede credenciales ni cambia los permisos del ejecutor.",
      "Controla apenas o que a Central envia. Não concede credenciais nem altera as permissões do executor."],
    "opEnable": ["Allow requests from this context", "Permitir pedidos desde este contexto", "Permitir pedidos deste contexto"],
    "opTarget": ["Destination", "Destino", "Destino"],
    "opPick": ["Choose a destination", "Elige un destino", "Escolha um destino"],
    "opMissing": ["No destination available. You can still review this context.", "No hay destinos disponibles. Puedes revisar el contexto.", "Nenhum destino disponível. Você pode consultar o contexto."],
    "opReset": ["The previous settings no longer apply. Review the destination and tools.", "Los ajustes anteriores ya no se aplican. Revisa el destino y las herramientas.", "Os ajustes anteriores perderam a validade. Revise o destino e as ferramentas."],
    "opDetails": ["Share request details", "Compartir detalles del pedido", "Compartilhar detalhes do pedido"],
    "opSources": ["Share source references", "Compartir referencias de las fuentes", "Compartilhar referências das fontes"],
    "opGuide": ["Local guidance for this context", "Orientación local para este contexto", "Diretriz local deste contexto"],
    "opSave": ["Save access settings", "Guardar accesos", "Salvar acessos"],
    "opSaved": ["Saved on this device.", "Guardado en este dispositivo.", "Salvo neste dispositivo."],
    "opUnsaved": ["Save your changes before continuing.", "Guarda los cambios para continuar.", "Salve as alterações para continuar."],
    "opNote": ["Instructions (optional)", "Instrucciones (opcional)", "Orientações (opcional)"],
    "opChange": ["What should change and why?", "¿Qué debe cambiar y por qué?", "O que deve mudar e por quê?"],
    "opNew": ["This opens a new conversation to propose a change. The rules stay in effect.", "Se abrirá una conversación para proponer el cambio. Las reglas siguen vigentes.", "Uma nova conversa vai tratar da proposta. As regras continuam em vigor."],
    "opPreview": ["Preview message", "Ver mensaje", "Ver prévia"],
    "opReview": ["Review before sending", "Revisar antes de enviar", "Revisar antes de enviar"],
    "opCheck": ["I reviewed the destination and message", "Revisé el destino y el mensaje", "Revisei o destino e a mensagem"],
    "opStart": ["Start now", "Iniciar ahora", "Iniciar agora"],
    "opStarted": ["Request started. Follow the conversation for the result.", "Pedido iniciado. Consulta el resultado en la conversación.", "Pedido iniciado. Acompanhe o resultado na conversa."],
    "opUncertain": ["Start unconfirmed. Check the destination before taking any further action.", "Inicio sin confirmar. Comprueba el destino antes de continuar.", "Início sem confirmação. Confira o destino antes de continuar."],
    "opBusy": ["Please wait…", "Espera un momento…", "Aguarde…"],
    "opChanged": ["The request or context changed. Reopen it to review the latest version.", "El pedido o el contexto cambió. Vuelve a abrirlo para revisarlo.", "O pedido ou contexto mudou. Abra de novo para revisar a versão atual."],
    "opUnavailable": ["Service unavailable. Check the connection.", "Servicio no disponible. Comprueba la conexión.", "Serviço indisponível. Confira a conexão."],
    "opSecret": ["Remove passwords or access codes.", "Quita las contraseñas o códigos de acceso.", "Retire senhas ou códigos de acesso."],
    "opForbidden": ["This operation is not allowed.", "Esta operación no está permitida.", "Esta operação não é permitida."],
    "opBad": ["Check the fields and the destination.", "Revisa los campos y el destino.", "Confira os campos e o destino."],
    "opSession": ["Reopen the Desk from its shortcut to sign in.", "Abre la Mesa desde su acceso directo para iniciar sesión.", "Abra a Central pelo atalho para entrar de novo."]
});

  const trigger = (project, ref) => {
    const key = JSON.stringify({ project_id: project || "~", ref });
    return `<button type="button" class="sec op-trigger" data-operations="${esc(key)}" aria-haspopup="dialog">${h(ref ? "opResolve" : "opAccess")}</button>`;
  };
  function updateStatus() {
    const el = $("#op-progress");
    if (!el) return;
    const w = S.activity, feed = w?.data, link = el.dataset.link;
    const reader = arr(feed?.readers).find(r => r.id === "agents");
    const row = arr(feed?.projects).find(p => p.link === link);
    const done = arr(feed?.done_today).some(p => p.kind === "conversation" && p.link === link);
    const state = w?.off || reader?.state !== "ok" ? "" : done ? "opDone" : row?.state === "working" ? "opRunning"
      : ["waiting", "needs_you"].includes(row?.state) ? "opWaiting" : "";
    const value = state ? t(state) : "";
    if (el.textContent !== value) el.textContent = value;
  }
  globalThis.wikiOperations = Object.freeze({
    updateStatus,
    link: (l, name) => name === "resolve" && (!l.label || /^(resolve|resolver)$/i.test(plain(l.label))) ? t("opLink") : "",
    request: (r, row) => `<div class="op-row op-need">${row}${r.item ? wikiOperations.item(r.item) : wikiOperations.agent(r)}</div>`,
    project: p => trigger(p.id, null),
    item: i => trigger(i.project_id, { kind: "item", id: i.code }),
    action: a => trigger(a.project_id, { kind: "action", id: a.page_id }),
    agent: r => trigger(r.project_id, { kind: "agent", id: r.project, since: r.since ?? null, question: r.question })
  });

  addEventListener("keydown", e => {
    if (document.querySelector("#op-dialog[open]")) e.stopImmediatePropagation();
  }, true);
  addEventListener("click", e => {
    const origin = e.target.closest("[data-operations]");
    if (origin && !$("#op-dialog") && !held()) open(origin);
  });

  const errors = new Map(Object.entries({
    changed: "opChanged", unavailable: "opUnavailable", secret: "opSecret", forbidden: "opForbidden",
    bad_request: "opBad", no_session: "opSession", uncertain: "opUncertain"
  }));
  const button = (action, key, primary = false) =>
    `<button type="button" class="${primary ? "cta" : "sec"}" data-op="${action}">${h(key)}</button>`;
  const option = (id, name, selected) => `<option value="${esc(id)}"${selected ? " selected" : ""}>${esc(name)}</option>`;
  const check = (key, label, checked) =>
    `<label class="op-check"><input type="checkbox" id="op-${key}"${checked ? " checked" : ""}>${h(label)}</label>`;
  const editor = (id, key, max) => `<label for="op-${id}">${h(key)} <small>· ${max}</small></label>
    <textarea id="op-${id}" rows="3" maxlength="${max}" autocomplete="off" spellcheck="false"></textarea>`;
  const destination = (name, provider) => `<p class="op-dest"><small>${h("opTarget")}</small>
    <strong>${esc(name)}</strong> · ${esc(provider)}</p>`;
  function resources(key, rows, tools) {
    const list = rows.map(r => {
      const title = esc(r.title || r.path || r.id);
      const link = /^(?:https?:\/\/|file:\/\/\/|\/[^/])/i.test(r.url) ? anchor(r.url, title) : title;
      const box = tools ? `<input type="checkbox" value="${esc(r.id)}" aria-label="${title}"${tools.includes(r.id) ? " checked" : ""}>` : "";
      return `<li>${box}<div>${link}<small>${esc(r.path)}</small></div></li>`;
    });
    const contents = list.length ? `<ul>${list.join("")}</ul>` : `<small>${h("opNone")}</small>`;
    const note = key === "opRules" ? `<p>${h("opAlways")}</p>` : "";
    if (list.length > 5) return `<section><details><summary>${h(key)} · ${list.length}</summary>${note}${contents}</details></section>`;
    return `<section><h3>${h(key)}</h3>${note}${contents}</section>`;
  }

  // Pending actions and drafts stay in memory.
  const pending = new Set(), unconfirmed = new Set(), savedNotes = new Map();
  function open(origin) {
    const request = JSON.parse(origin.dataset.operations), { project_id, ref } = request;
    const repo = S.data.repo_id, key = JSON.stringify([repo, project_id, ref]);
    const dialog = document.createElement("dialog");
    dialog.id = "op-dialog";
    dialog.setAttribute("aria-labelledby", "op-title");
    dialog.innerHTML = `<header><h2 id="op-title" tabindex="-1" autofocus></h2>
      <button type="button" class="ico" data-op="close" aria-label="${h("closeItem")}">${icon("cross")}</button></header>
      <div class="op-scroll"></div><div class="op-bottom"><p role="status"></p><div class="op-actions"></div></div>`;
    const find = q => $(q, dialog), body = find(".op-scroll"), status = find('[role="status"]');
    const title = find("h2"), actions = find(".op-actions"), notes = savedNotes.get(key) || new Map(), drafts = new Map();
    let info, context, stage, busy = false, stale = false, preview, start;
    dialog.addEventListener("close", () => {
      dialog.remove();
      const back = origin.isConnected ? origin : $$("[data-operations]").find(b => b.dataset.operations === origin.dataset.operations && b.getClientRects().length);
      focusOn(back || $("#p-dialog[open] h1") || $("#map:not([hidden]) h1") || $("#center h1"));
    });
    document.body.append(dialog);
    title.textContent = t(ref ? "opResolve" : "opAccess");
    dialog.showModal();

    const target = () => context?.policy.enabled && info.destinations.find(d => d.id === context.policy.target);
    const screen = (name, heading, content, buttons = "") => {
      stage = name;
      title.textContent = t(heading);
      body.innerHTML = content;
      actions.innerHTML = buttons;
      status.textContent = "";
      body.scrollTop = 0;
      focusOn(title);
    };
    const selection = () => `<p class="op-name">${esc(dots(info.name, ref && info.title))}</p>
      <label for="op-context">${h("opContext")}</label>
      <select id="op-context">${option("", t("opChoose"), !context)}
        ${info.contexts.map(c => option(c.id, c.name, c === context)).join("")}</select>
      <small>${esc(context?.path)}</small>`;
    const policy = () => ({
      enabled: find("#op-enabled").checked, target: find("#op-target").value,
      details: find("#op-details").checked, sources: find("#op-sources").checked,
      tools: $$("li input:checked", dialog).map(el => el.value), guidance: find("#op-guide").value
    });
    function settings() {
      const top = selection();
      if (!context) return screen("choose", "opAccess", info.contexts.length ? top : `<p>${h("opEmpty")}</p>`);
      const { rules, tools, processes, sources } = context, p = drafts.get(context.id) || context.policy;
      const destinations = info.destinations.map(d => option(d.id, dots(d.name, d.provider_name), d.id === p.target));
      screen("settings", "opAccess", `${top}
        <section><h3>${h("opLocal")}</h3><p>${h("opLimit")}</p>
          ${context.policy.needs_review ? `<p class="amber">${h("opReset")}</p>` : ""}
          ${destinations.length ? "" : `<p class="amber">${h("opMissing")}</p>`}
          ${check("enabled", "opEnable", p.enabled)}
          <label for="op-target">${h("opTarget")}</label>
          <select id="op-target">${option("", t("opPick"), !p.target)}${destinations.join("")}</select>
          ${check("details", "opDetails", p.details)}${check("sources", "opSources", p.sources)}
          ${editor("guide", "opGuide", 800)}
        </section>
        ${resources("opRules", rules)}${resources("opProcesses", processes)}
        ${resources("opTools", tools, p.tools)}${resources("sources", sources)}`,
        (target() && !info.receipt ? button("compose", ref ? "opResolve" : "opPropose") : "") + button("save", "opSave", true));
      find("#op-guide").value = p.guidance;
      find("#op-target").disabled = !destinations.length;
      find("#op-enabled").disabled = !destinations.length && !p.enabled;
      validate();
    }
    function compose() {
      const dest = target();
      if (!dest || info.receipt) return settings();
      screen("compose", ref ? "opResolve" : "opPropose", `${selection()}${destination(dest.name, dest.provider_name)}
        ${ref ? "" : `<p>${h("opNew")}</p>`}${editor("note", ref ? "opNote" : "opChange", 1000)}`,
        button("settings", "opAccess") + button("preview", "opPreview", true));
      find("#op-note").value = notes.get(context.id) || "";
      validate();
    }
    function review() {
      screen("review", "opReview", `<p class="op-name">${esc(dots(info.name, context.name))}</p>
        ${destination(preview.target_name, preview.provider_name)}
        <pre tabindex="0" dir="auto"></pre>`,
        check("reviewed", "opCheck", false) + button("compose", "back") + button("start", "opStart", true));
      find("pre").textContent = preview.prompt;
      validate();
    }
    function receipt(r) {
      const started = r?.state === "started", url = String(r?.link || "").replace(/^t3-thread:\/\/v2\//, "t3code://threads/");
      const link = /^t3code:\/\/threads\/[\w:.%~-]+\/[\w:.%~-]+$/.test(url) ? `<a class="sec" href="${esc(url)}">${h("openChat")}</a>`
        : url.toLowerCase().startsWith("https://") ? anchor(url, h("openChat"), 'class="sec"') : "";
      info.receipt = r || { state: "uncertain" };
      screen("receipt", ref ? "opResolve" : "opPropose", `<p class="${started ? "op-success" : "amber"}">${h(started ? "opStarted" : "opUncertain")}</p>`,
        button("settings", "opAccess") + link);
      if (started && link) {
        body.insertAdjacentHTML("beforeend", `<p id="op-progress" role="status" data-link="${esc(url)}"></p>`);
        updateStatus();
      }
    }
    function validate() {
      const disable = (name, value) => { const b = find(`[data-op="${name}"]`); if (b) b.disabled = busy || stale || value; };
      if (stage === "settings") {
        const p = policy(), saved = context.policy;
        const dirty = Object.keys(p).some(k => k === "tools" ? p.tools.length !== saved.tools.length || p.tools.some(id => !saved.tools.includes(id)) : p[k] !== saved[k]);
        disable("save", !dirty || p.enabled && !p.target || p.guidance.length > 800);
        disable("compose", dirty);
        if (!busy && !stale) status.textContent = dirty && target() ? t("opUnsaved") : "";
      } else if (stage === "compose") {
        const note = find("#op-note").value;
        disable("preview", !ref && !note.trim() || note.length > 1000);
      } else if (stage === "review") disable("start", !find("#op-reviewed").checked);
    }

    async function run(payload) {
      if (busy || stale || !dialog.open) return;
      const { op } = payload, sending = op === "start";
      if (sending && (pending.has(key) || unconfirmed.has(key) || info.receipt)) return receipt(info.receipt);
      if (sending) pending.add(key);
      const previous = document.activeElement;
      busy = body.inert = actions.inert = true;
      status.textContent = t("opBusy");
      let failure;
      try {
        if (S.wrong || S.data.repo_id !== repo) throw { code: "changed" };
        const data = await S.operate({ ...request, ...payload });
        if (S.wrong || data.repo_id !== repo || S.data.repo_id !== repo) throw { code: sending ? "uncertain" : "changed" };
        if (sending && data.receipt?.state !== "started") unconfirmed.add(key);
        else if (sending) savedNotes.delete(key);
        if (!dialog.open) return;
        if (sending) return receipt(data.receipt);
        if (op === "preview") {
          if (!data.ticket || !data.prompt || !data.target_name || !data.provider_name) throw { code: "unavailable" };
          if (data.target_name !== target().name || data.provider_name !== target().provider_name) throw { code: "changed" };
          preview = data;
          start = { ...payload, op: "start", ticket: data.ticket };
          return review();
        }
        info = data;
        if (op === "configure") drafts.delete(payload.context_id);
        const id = payload.context_id || info.suggested;
        context = info.contexts.find(c => c.id === id) || (!id && info.contexts.length === 1 ? info.contexts[0] : null);
        if (info.receipt?.state === "started") unconfirmed.delete(key);
        if (info.receipt || pending.has(key) || unconfirmed.has(key)) return receipt(info.receipt);
        if (ref && target() && !drafts.has(context.id)) compose(); else settings();
      } catch (e) {
        const uncertain = e.code === "uncertain" || sending && !errors.has(e.code);
        if (uncertain) unconfirmed.add(key);
        if (!dialog.open) return;
        if (uncertain && info) return receipt(null);
        failure = errors.get(e.code) || "opUnavailable";
        stale = e.code === "changed" || e.code === "no_session" || e.code === "forbidden";
        if (op === "inspect") screen("error", ref ? "opResolve" : "opAccess", "", stale || uncertain ? "" : button("inspect", "tryAgain"));
        else if (sending) compose();
      } finally {
        if (sending) pending.delete(key);
        busy = body.inert = actions.inert = false;
        if (dialog.open) {
          validate();
          status.textContent = failure ? t(failure) : op === "configure" ? t("opSaved") : "";
          status.classList.toggle("amber", !!failure);
          if (stale) {
            for (const control of $$("input,select,textarea,.op-actions button", dialog)) control.disabled = true;
            focusOn(title);
          } else if (previous.isConnected && !previous.disabled) focusOn(previous);
        }
      }
    }

    dialog.addEventListener("input", e => {
      if (e.target.id === "op-context" || busy) return;
      status.textContent = "";
      status.classList.remove("amber");
      if (stage === "compose") {
        notes.set(context.id, find("#op-note").value);
        savedNotes.set(key, notes);
      }
      if (stage === "settings") drafts.set(context.id, policy());
      validate();
    });
    dialog.addEventListener("change", e => {
      if (e.target.id !== "op-context" || busy) return;
      context = info.contexts.find(c => c.id === e.target.value);
      if (stage === "compose" && target() && !drafts.has(context.id)) compose(); else settings();
      find("#op-context")?.focus();
    });
    dialog.addEventListener("click", e => {
      const b = e.target.closest("[data-op]");
      if (!b || b.disabled) return;
      const what = b.dataset.op;
      if (what === "close") return dialog.close();
      if (busy) return;
      if (what === "inspect") return run({ op: "inspect" });
      if (what === "settings") return settings();
      if (what === "compose") return compose();
      const scope = { version: info.version, context_id: context.id };
      if (what === "save") run({ op: "configure", ...scope, policy: policy() });
      if (what === "preview") run({ op: "preview", ...scope, note: find("#op-note").value });
      if (what === "start" && find("#op-reviewed").checked) run(start);
    });
    run({ op: "inspect" });
  }
})();
