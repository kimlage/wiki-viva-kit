/* What is happening, on the Work page: an island for each project of the agents. Loaded before desk.js when the wiki says
   which program has its agents, to replace some of its functions. See docs/references/guides/desk.md. */
"use strict";
Object.assign(DESK_STRINGS, {
"findWork":["Find a task, a request or something ready","Buscar una tarea, un pedido o algo listo","Achar uma tarefa, um pedido ou algo pronto"],
"skipWork":["Go to what is happening","Ir a lo que está pasando","Ir para o que está andando"],
"readingWork":["Reading the conversations of the agents","Leyendo las conversaciones de los agentes","Lendo as conversas dos agentes"],
"atHour":["at {time}","a las {time}","às {time}"],
"atOneHour":["at {time}","a la {time}","à {time}"],
"readHour":["Read {at}","Leído {at}","Lido {at}"],
"seenHour":["seen {at}","visto {at}","visto {at}"],
"sinceWhen":["since {when}","desde {when}","desde {when}"],
"ago":["{time} ago","hace {time}","há {time}"],
"justNow":["now","ahora","agora"],
"calmAll":["Nothing waits for you","Nada te espera","Nada espera você"],
"calmWork":["No work waits for you","Ningún trabajo te espera","Nenhum trabalho parado por você"],
"calmSeen":["I saw no work that waits for you","No vi ningún trabajo que te espere","Não vi trabalho parado por você"],
"calmNote":["The agents have all that they need.","Los agentes tienen todo lo que necesitan.","Os agentes têm tudo de que precisam."],
"needUnknown":["I do not know if an agent waits for you","No sé si algún agente te espera","Não sei se algum agente espera você"],
"holds":["Holds up: {what}","Frena: {what}","Segura: {what}"],
"inTheList":["In the list of the day","En la lista del día","Na lista do dia"],
"youAsked":["You asked","Pediste","Você pediu"],
"asked_unread":["No answer","Sin respuesta","Sem resposta"],
"asked_working":["At work","En marcha","Andando"],
"asked_answered":["Answered","Respondido","Respondido"],
"moving_one":["1 task at work","1 tarea en marcha","1 tarefa andando"],
"moving_other":["{n} tasks at work","{n} tareas en marcha","{n} tarefas andando"],
"noneMoving":["No task at work","Ninguna tarea en marcha","Nenhuma tarefa andando"],
"noneStuck":["none stopped","ninguna parada","nenhuma parada"],
"stuck_one":["1 stopped","1 parada","1 parada"],
"stuck_other":["{n} stopped","{n} paradas","{n} paradas"],
"failed_one":["1 failed","1 falló","1 falhou"],
"failed_other":["{n} failed","{n} fallaron","{n} falharam"],
"idle_one":["1 waiting","1 esperando","1 esperando"],
"idle_other":["{n} waiting","{n} esperando","{n} esperando"],
"delivered_one":["1 delivered, to be checked","1 entregó, falta revisar","1 entregou, falta conferir"],
"delivered_other":["{n} delivered, to be checked","{n} entregaron, falta revisar","{n} entregaram, falta conferir"],
"going":["{n} at work","{n} en marcha","{n} andando"],
"onComputer":["{n} on the computer","{n} en el computador","{n} no computador"],
"goingComputer":["{n} at work on the computer","{n} en marcha en el computador","{n} andando no computador"],
"nothingGoing":["Nothing at work","Nada en marcha","Nada andando"],
"goingThen":["{at}: {n} at work","{at}: {n} en marcha","{at}: {n} andando"],
"unknownNow":["I do not know what is happening now","No sé qué está pasando ahora","Não sei o que está andando agora"],
"below":["Below is what I saw {at}.","Abajo está lo que vi {at}.","Abaixo, o que vi {at}."],
"couldNot":["I could not read the conversations {at}","No pude leer las conversaciones {at}","Não consegui ler as conversas {at}"],
"readAgain":["Read again","Leer otra vez","Ler de novo"],
"lack_agents":["The conversations, {at}: {why}","Las conversaciones, {at}: {why}","As conversas, {at}: {why}"],
"lack_wiki":["The wiki, {at}: {why}","La wiki, {at}: {why}","A wiki, {at}: {why}"],
"lack_proposals":["GitHub, {at}: {why}","GitHub, {at}: {why}","O GitHub, {at}: {why}"],
"lastSign":["last sign {when}","última señal {when}","último sinal {when}"],
"noSign":["no sign for {time}","sin señal hace {time}","sem sinal há {time}"],
"st_working":["At work","En marcha","Andando"],
"st_waiting":["Waiting","Esperando","Esperando"],
"st_delivered":["Delivered","Entregó","Entregou"],
"st_stuck":["No sign","Sin señal","Sem sinal"],
"st_talk":["Stopped","Detenida","Parada"],
"st_failed":["Failed","Falló","Falhou"],
"tell_working":["The agent is working.","El agente está trabajando.","O agente está trabalhando."],
"tell_machine":["It runs by itself on the computer. The agent comes back when it ends.","Corre solo en el computador. El agente vuelve cuando acabe.","Roda sozinho no computador. O agente volta quando acabar."],
"tell_waiting":["It waits for {what}.","Espera: {what}.","Espera: {what}."],
"tell_line":["It waits for something that runs, or for its turn.","Espera algo que está en marcha, o su turno.","Espera algo que está rodando, ou a sua vez."],
"tell_delivered":["The agent ended. The main conversation still has to check it.","El agente terminó. La conversación principal aún tiene que revisarlo.","O agente terminou. A conversa principal ainda vai conferir."],
"theTalk":["The conversation itself","La propia conversación","A própria conversa"],
"tell_talk":["It failed, or it says that it works and gives no sign.","Falló, o dice que trabaja y no da señal.","Falhou, ou diz que trabalha e não dá sinal."],
"tell_stuck":["It says that it works, but it gives no sign and waits for nothing.","Dice que trabaja, pero no da señal y no espera nada.","Diz que trabalha, mas não dá sinal e não espera nada."],
"tell_failed":["It stopped with an error.","Se detuvo con un error.","Parou com um erro."],
"parts":["{done} of {total} parts ready","{done} de {total} partes listas","{done} de {total} partes prontas"],
"agentsAt_one":["1 agent working","1 agente trabajando","1 agente trabalhando"],
"agentsAt_other":["{n} agents working","{n} agentes trabajando","{n} agentes trabalhando"],
"tasksOf_one":["1 task","1 tarea","1 tarefa"],
"tasksOf_other":["{n} tasks","{n} tareas","{n} tarefas"],
"readyToday":["Ready today","Listo hoy","Pronto hoje"],
"readyIn":["Ready today in {project}","Listo hoy en {project}","Pronto hoje em {project}"],
"news_one":["1 new","1 nueva","1 nova"],
"news_other":["{n} new","{n} nuevas","{n} novas"],
"afterVisit":["after your last visit","después de tu última visita","depois da sua última visita"],
"nothingReady":["Nothing yet.","Todavía nada.","Nada ainda."],
"seeMore":["See {n} more","Ver {n} más","Ver mais {n}"],
"comesNext":["Next","Después","Depois"],
"nothingNext":["Nothing noted.","Nada anotado.","Nada anotado."],
"waitsFor":["Waits for: {what}","Espera: {what}","Espera: {what}"],
"startsOn":["For {date}","Para {date}","Para {date}"],
"agentCan":["An agent can start it","Un agente puede empezar","Um agente pode começar"],
"inWikiPages":["At work in the wiki","En marcha en la wiki","Andando na wiki"],
"spentMost":["Who spends the most today","Quién gasta más hoy","Quem gasta mais hoje"],
"spentLine":["{project} spent {n}% of what can be measured.","{project} gastó el {n}% de lo que se puede medir.","{project} gastou {n}% do que dá para medir."],
"spentPart":["Of {projects}, only a part shows.","De {projects}, solo se ve una parte.","De {projects}, só uma parte aparece."],
"spentLess":["less than 1","menos de 1","menos de 1"],
"previousProject":["Previous project","Proyecto anterior","Projeto anterior"],
"nextProject":["Next project","Proyecto siguiente","Próximo projeto"],
"otherProjects":["Other projects","Otros proyectos","Outros projetos"],
"openTalk":["Open the conversation","Abrir la conversación","Abrir a conversa"],
"openTask":["Open the task","Abrir la tarea","Abrir a tarefa"],
"askFor":["Ask for something","Pedir algo","Pedir algo"],
"askNote":["It opens the conversation with the text already written. You send it.","Abre la conversación con el texto ya escrito. Tú lo envías.","Abre a conversa com o texto já escrito. Quem envia é você."],
"copyThis":["Copy: {text}","Copiar: {text}","Copiar: {text}"],
"writeStop":["Write a request to stop it","Escribir un pedido para pararla","Escrever um pedido para parar"],
"writeRetry":["Write a request to try again","Escribir un pedido para repetirla","Escrever um pedido para tentar de novo"],
"say_stop":["Stop the task «{title}» and tell me what is already ready in it.","Para la tarea «{title}» y dime qué quedó listo en ella.","Pare a tarefa «{title}» e me diga o que já ficou pronto nela."],
"say_retry":["Try the task «{title}» again and tell me why it failed.","Intenta otra vez la tarea «{title}» y dime por qué falló.","Tente de novo a tarefa «{title}» e me diga por que falhou."],
"say_status":["In three sentences: what is ready, what is missing and what you need from me.","En tres frases: qué quedó listo, qué falta y qué necesitas de mí.","Em três frases: o que ficou pronto, o que falta e o que você precisa de mim."],
"say_ready":["Show me what got ready today, with a link to see it.","Muéstrame lo que quedó listo hoy, con enlace para verlo.","Mostre o que ficou pronto hoje, com link para eu ver."],
"say_finish":["Finish what is open and do not start anything else today.","Termina lo que está abierto y no empieces nada más hoy.","Termine o que está aberto e não abra mais nada hoje."],
"say_halt":["Stop everything now and tell me where you stopped.","Para todo ahora y dime dónde quedaste.","Pare tudo agora e me diga onde parou."],
"beingDone":["What is being done","Lo que se está haciendo","O que está sendo feito"],
"askedWhen":["asked {when}","pedido {when}","pedido {when}"],
"whyYou":["Why you","Por qué tú","Por que você"],
"frees":["What this frees","Lo que esto libera","O que isso solta"],
"seeInList":["See it in the list of the day","Verlo en la lista del día","Ver na lista do dia"],
"found_one":["1 found","1 encontrado","1 achado"],
"found_other":["{n} found","{n} encontrados","{n} achados"],
"noneFound":["Nothing with these words","Nada con estas palabras","Nada com essas palavras"],
"left":["It is not here any more","Ya no está aquí","Não está mais aqui"],
"goTo":["Go to","Ir a","Ir para"],
"to_need":["You","Tú","Você"],
"to_now":["Now","Ahora","Agora"],
"to_asked":["Requests","Pedidos","Pedidos"],
"to_ready":["Ready","Listo","Pronto"],
"to_next":["Next","Después","Depois"]
});
LINES.talk = "M20 11.5a7.5 7.5 0 01-7.5 7.5H4.5l1.5-3A7.5 7.5 0 1120 11.5z";

function withWork() {
  const was = { render, route, settle }, EVERY = 2500, SOON = 5e3, BEAT = 120, FEW = 4, SOME = 6;
  // What the page shows of the reading, and what the person opened in it
  const W = { view: "all", id: "", task: "", asking: false, q: "", ready: SOME, next: SOME, pages: FEW, tries: 0, at: 0 };

  /* The reading: again and again while somebody looks, and never while nobody does */
  S.activity = W;
  let timer;
  W.success = {};
  W.clear = () => {
    W.data = W.good = null; W.success = {}; W.glimpse = ""; W.projects = []; W.blocked = true;
  };
  const watched = () => !document.hidden && (S.data || /^#\/work\b/.test(location.hash));
  const plan = () => {
    clearTimeout(timer);
    if (watched()) timer = setTimeout(look, W.tries ? Math.min(SOON * 2 ** (W.tries - 1), 30000) : EVERY);
    else W.missed = true;
  };
  const reader = id => arr(W.data?.readers).find(r => r.id === id) || { state: "off" };
  const look = readings(W, async () => {
    if (!watched()) { W.missed = true; return; }
    W.missed = false; clearTimeout(timer);
    let changed = !!W.off;
    try {
      const reply = await fetch("work.json", { cache: "no-store", signal: AbortSignal.timeout(1e4) }), body = await reply.json().catch(() => null);
      if (!reply.ok || !body) throw new Error(body?.error?.message || "");
      if (!/^work\.v1\b/.test(body.schema || "") || !arr(body.readers).some(r => r.id === "agents")) throw new Error(t("errorFormat", { version: body.schema || "?" }));
      // The day establishes the time zone before any conversation is displayed.
      W.off = null;
      if (S.data) changed = take(body) || changed; else W.early = body;
      W.tries = body.readers.some(r => r.id === "agents" && r.state === "unread") ? W.tries + 1 : 0;
    } catch (e) { W.off = e.name === "Error" && e.message || t("errorService"); W.tries++; changed = true; }
    W.at = Date.now();
    if (S.data && watched() && changed) {
      if (S.board || S.view === "work") render(); else syncStatus();
    }
    plan();
  });
  W.sync = look.again;
  function take(data) {
    // Older example files may have no identity. A live service must supply one.
    if (S.wrong || (S.data.work_identity || data.repo_id != null) && data.repo_id !== S.data.repo_id) {
      W.clear(); W.off = t("otherWiki"); return true;
    }
    const agents = data.readers.find(r => r.id === "agents");
    const blind = agents?.state === "unread", partial = blind || agents?.state === "partial";
    if (W.data && W.data.agent_scope !== data.agent_scope) W.clear();
    for (const r of data.readers) if (lastRead(r)) W.success[r.id] = lastRead(r);
    if (agents?.state === "partial") W.glimpse = agents.read_at;
    // A changing assembly time alone should neither redraw the map nor touch local storage.
    const signature = JSON.stringify({ ...data, read_at: undefined, readers: data.readers.map(r => ({
      ...r, refreshing:undefined, read_at: wall(r.read_at), attempt_at: wall(r.attempt_at), success_at: wall(r.success_at)
    })) });
    const blocked = W.blocked;
    reconcileActivity(W, data);
    if (W.data && W.signature === signature) return blocked !== W.blocked;
    W.signature = signature;
    const last = W.data, before = last && new Set(blocking().map(keyOf));
    if (partial && last && !data.agent_scope) data = preserveActivity(data, last, keyOf);
    if (!partial) W.good = data;
    else data = { ...data, projects: arr(data.projects).map(p => ({ ...p, unconfirmed:true })) };
    W.data = data; W.blind = blind;
    arrange(arr(data.projects));
    const fresh = before && blocking().filter(n => !before.has(keyOf(n)));
    if (fresh?.length && S.view === "work") say(`${t("waiting")}: ${fresh.map(n => n.question).join(". ")}`);
    return true;
  }
  /* Each project keeps its place, the one in the configuration of the wiki or the one that it had here, its color and its figure, so that the person finds it without reading */
  const places = () => `wiki-desk:${S.data.repo_id || ""}:projects`;
  function arrange(projects) {
    let known = arr(W.places); try { known = arr(JSON.parse(localStorage.getItem(places())) || known); } catch { /* a private window */ }
    const placed = projects.filter(p => p.place).sort((a, b) => a.place - b.place).map(p => p.id), ids = projects.map(p => p.id).filter(id => !placed.includes(id));
    const order = [...placed, ...known.filter(id => ids.includes(id)), ...ids.filter(id => !known.includes(id))];
    W.places = order; try { localStorage.setItem(places(), JSON.stringify(order)); } catch { /* a private window */ }
    const used = new Set(), own = p => /^#[0-9a-f]{6}$/i.test(p.color || "") && p.color;
    for (const p of [...projects].sort((a, b) => a.id < b.id ? -1 : 1)) if (!own(p)) {
      const from = hash(p.id) % 7, n = [..."0123456"].map(k => (from + +k) % 7).find(k => !used.has(k)) ?? from;
      used.add(n); p.tone = n;
    }
    const ready = new Set([...Object.keys(FRONT), ...Object.keys(WORDS), ...ABSTRACT]);
    W.projects = projects.map(p => {
      const drawing = /^\d /.test(p.figure || "") && p.figure, tasks = arr(p.tasks).filter(x => x.state !== "done");
      if (drawing) FRONT[drawing] = drawing;
      // What the main conversation does by itself, when none of its tasks tells it
      if (/working|stuck/.test(p.state) ? !tasks.some(x => x.state === p.state) : p.state === "waiting" && !tasks.length)
        tasks.push({ id: p.id, own: true, title: t("theTalk"), kind: "agent", state: p.state, last_sign_at: p.last_sign_at, link: p.link });
      return {
        ...p, tasks: tasks.sort((a, b) => RANK[a.state] - RANK[b.state]), asked: arr(p.asked), name: p.title || "?", brief: p.short || p.title || "?",
        a: own(p) || `var(--tone${p.tone})`, hue: () => own(p) || color(p.tone), shape: drawing || ready.has(p.figure) && p.figure || subject(p.title, "", p.id)
      };
    }).sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id));
    W.awake = W.projects.filter(p => p.tasks.length || needs(p.id).length); W.quiet = W.projects.filter(p => !W.awake.includes(p));
    W.order = [...W.awake, ...W.quiet];
  }
  const RANK = { stuck: 0, failed: 1, working: 2, waiting: 3, delivered: 4 };
  const by = id => W.projects.find(p => p.id === id), count = (p, state) => p.tasks.filter(x => x.state === state).length;
  const total = state => W.projects.reduce((n, p) => n + count(p, state), 0);
  const blocking = () => arr(W.data.needs_you).filter(n => n.blocking ?? n.project), needs = id => blocking().filter(n => n.project === id);
  // The list of the day may be newer than the reading, or older
  const waits = () => { if (S.board) return S.board.total(); const codes = new Set(blocking().map(n => n.code)); return Math.max(arr(W.data.needs_you).length, codes.size && blocking().length + S.mine.filter(i => !codes.has(i.code)).length); };
  const keyOf = n => n.code || String(hash(`${n.project} ${n.question} ${n.event || ""}`));
  // What is shown is old: of another reading, or of a service that went silent
  const old = () => W.blind || W.off, whole = () => wall(W.success.agents);
  // When no reading was whole yet, what is shown came from the last partial one
  const seen = () => whole() || wall(W.glimpse);

  /* Moments and durations */
  const inHour = iso => { const time = hour(wall(iso)); return t(/^1(?:h|:|$)/.test(time) ? "atOneHour" : "atHour", { time }); };
  const at = iso => { const w = wall(iso), time = hour(w), d = gap(w); return [d ? d === -1 ? low(t("yesterday")) : brief(w) : "", time].filter(Boolean).join(", "); };
  const minutes = iso => Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 6e4));
  const lasting = (m, exact) => m < 60 ? `${Math.max(1, m)} min` : m < 1440 ? `${Math.floor(m / 60)} h${exact && m % 60 ? ` ${String(m % 60).padStart(2, "0")}` : ""}` : many("days", Math.floor(m / 1440));
  const ago = iso => minutes(iso) < 2 ? t("justNow") : t("ago", { time: lasting(minutes(iso), true) });

  /* The islands. Each figure is a fact: who works moves, what was delivered is a box, what runs alone is a machine */
  const CREW = {
    agent: [[0, 2, 0, 1, 0, 0, x => x === 1 ? "n" : "m"], [0, 2, 0, 1, 1, 2, "l"], [0, 2, 0, 1, 3, 4, "w"], [0, 0, 1, 1, 3, 3, "n"], [2, 2, 1, 1, 3, 3, "n"], [1, 1, 1, 1, 5, 5, "h"]],
    box: [[0, 3, 0, 3, 0, 2, (x, y, z) => x === 1 || y === 1 ? "h" : z === 2 ? "l" : "m"]],
    machine: [[0, 3, 0, 2, 0, 5, (x, y, z) => z % 2 ? "l" : "d"], [3, 3, 2, 2, 1, 1, "h"], [3, 3, 2, 2, 3, 3, "h"], [1, 1, 2, 2, 1, 1, "h"], [2, 2, 2, 2, 3, 3, "h"]],
    beacon: [[0, 2, 0, 2, 0, 2, "#ffc65c"]], stop: [[0, 0, 0, 0, 0, 0, "#ffb02e"], [0, 0, 0, 0, 2, 5, "#ffb02e"]]
  };
  const R = 10, pics = new Map();
  /* One figure, kept. disc puts it on its ground, with a green stretch of the edge for each thing ready today */
  function pic(name, hue, s, { off, disc, ready = 0 } = {}) {
    const bright = light.matches, id = [name, hue, s, off ? 1 : 0, disc ? 1 : 0, ready, bright ? 1 : 0].join("|");
    if (pics.has(id)) return pics.get(id);
    const map = CREW[name] && !disc ? new Map() : cells(name, []), put = (x, y, z, k) => map.set(`${x},${y},${z}`, [x, y, z, k]);
    if (CREW[name] && !disc) for (const [a, b, c, d, e, f, k] of CREW[name]) for (let x = a; x <= b; x++) for (let y = c; y <= d; y++) for (let z = e; z <= f; z++) put(x, y, z, k.call ? k(x, y, z) : k);
    if (disc) for (let x = -R; x <= R; x++) for (let y = -R; y <= R; y++) { const far = Math.hypot(x, y); if (far <= R + .4) put(x, y, -1, far > R - .7 ? "r" : "p"); }
    for (let k = 0, n = Math.min(ready, 9); k < n; k++) for (let q = -1; q <= 1; q++) { const a = Math.PI / 4 + (k - (n - 1) / 2) * .3 + q * .07; put(Math.round(Math.cos(a) * R), Math.round(Math.sin(a) * R), -1, "g"); }
    const own = off ? mix(hue, "#5a6b7c", .88) : hue, plate = bright ? "#c6d4e2" : "#13263a";
    const { canvas, g, x, y, width, height } = blocks(map, s, { ...inks(own, bright), p: mix(plate, own, .09), r: mix(plate, own, off ? .1 : .36) }, bright);
    if (!off && !bright) {
      g.globalCompositeOperation = "lighter";
      for (const [a, b, c, k] of map.values()) if (k === "g" || k === "h" && !map.has(`${a},${b},${c + 1}`)) {
        const X = (a - b) * s, Y = (a + b) * s / 2 - c * s, r = s * 2.2, light = g.createRadialGradient(X, Y, 0, X, Y, r), ink = k === "g" ? "#5fe3a1" : own;
        light.addColorStop(0, `${ink}30`); light.addColorStop(1, `${ink}00`); g.fillStyle = light; g.fillRect(X - r, Y - r, r * 2, r * 2);
      }
    }
    const made = { id, src: canvas.toDataURL(), x, y, width, height };
    pics.set(id, made); return made;
  }
  const img = (f, cls = "", place = "") => `<img class="${cls}" data-pic="${esc(f.id)}" ${place && `data-at="${place}"`} width="${Math.round(f.width)}" height="${Math.round(f.height)}" alt="">`;
  const kind = x => x.state === "delivered" ? "box" : x.kind === "machine" ? "machine" : "agent", hueOf = (p, x) => x.state === "failed" ? "#ff6f66" : p.hue();
  function isle(p, W0, H0, s, big) {
    const off = !!old() || !!p.unconfirmed, ready = arr(W.data.done_today).filter(d => d.project === p.id).length, base = pic(p.shape, p.hue(), s, { off, disc: true, ready });
    const cx = W0 / 2, cy = H0 - (R + .5) * s - s * 1.6 - (big ? 8 : 3), crew = [...p.tasks].sort((a, b) => (a.state === "delivered") - (b.state === "delivered")).slice(0, 16), bs = s * (big ? .5 : .56), slots = [];
    const ring = (r, n, from, to) => { for (let i = 0; i < n; i++) { const a = (n === 1 ? (from + to) / 2 : from + (to - from) * i / (n - 1)) * Math.PI / 180; slots.push([Math.cos(a) * r * s * 1.414, Math.sin(a) * r * s * .707]); } };
    const m = crew.length, front = Math.ceil(m * .58);
    if (m <= 7) ring(7.6, m, m < 3 ? 58 : m < 5 ? 38 : 14, m < 3 ? 122 : m < 5 ? 142 : 166);
    else { ring(8.2, front, 4, 176); ring(5.2, m - front, m - front < 4 ? 50 : 22, m - front < 4 ? 130 : 158); }
    const r = n => Math.round(n * 10) / 10;
    let html = img(base, "w-base", `${r(cx - base.x)},${r(cy - base.y)}`);
    slots.map(([x, y], i) => [x, y, crew[i]]).sort((a, b) => a[1] - b[1]).forEach(([x, y, task], i) => {
      const f = pic(kind(task), hueOf(p, task), bs, { off: off || /stuck|waiting/.test(task.state) }), top = cy + y - f.height + bs * 2.6, go = !off && task.state === "working";
      html += img(f, `w-bot ${go ? task.kind === "machine" ? "w-blink" : "w-hop" : ""}`, `${r(cx + x - f.width / 2)},${r(top)},${-(i * .37 % 1.5).toFixed(2)}`);
      if (/stuck|failed/.test(task.state)) { const w = pic("stop", "#ffb02e", bs); html += img(w, "", `${r(cx + x - w.width / 2)},${r(top - w.height + bs * 4)}`); }
    });
    if (needs(p.id).length && !off) html += img(pic("beacon", "#ffc65c", s * .8), "w-beacon", `${r(cx + 4.6 * s)},${big ? r(s * 1.2) : 2}`);
    return `<div class="w-isle" aria-hidden="true">${html}</div>`;
  }

  /* Words for a state */
  function sum(p) {
    const going = p.tasks.filter(x => x.state === "working"), m = going.filter(x => x.kind === "machine").length, a = going.length - m;
    if (old()) return `<span>${h("goingThen", { at: cap(inHour(seen())), n: going.length })}</span>`;
    const said = [["stuck", "amber"], ["failed", "hot"]].map(([k, cls]) => count(p, k) && `<span class="${cls}">${many(k, count(p, k))}</span>`)
      .concat(a && `<span class="w-go">${h("going", { n: a })}</span>`, m && `<span class="w-go">${h(a ? "onComputer" : "goingComputer", { n: m })}</span>`,
        count(p, "waiting") && `<span>${many("idle", count(p, "waiting"))}</span>`, count(p, "delivered") && `<span>${many("delivered", count(p, "delivered"))}</span>`);
    return said.filter(Boolean).join("") || `<span>${h("nothingGoing")}</span>`;
  }
  const STEPS = { unread: 1, working: 2, answered: 3 };
  function path(a, whole) {
    const done = STEPS[a.state] || 1, more = !whole ? "" : a.state === "answered" && a.answered_at ? ` ${inHour(a.answered_at)}` : a.state === "working" && arr(a.task_ids).length > 1 ? `, ${many("tasksOf", a.task_ids.length)}` : "";
    return `<span class="w-path w-${esc(a.state)} ${old() ? "w-still" : ""}"><s aria-hidden="true">${[1, 2, 3].map(i => `<u class="${i <= done ? "w-f" : ""}"></u>`).join("")}</s>${h(`asked_${a.state}`)}${esc(more)}</span>`;
  }
  // An agent wrote the title, and the person sends the text: it cannot close its own quotes, nor be long enough to say something else
  const cited = title => String(title ?? "").replace(/[«»"“”\s]+/g, " ").trim().slice(0, 80);
  // A conversation opens in its program. With a text, it opens with the text written, and nothing is sent
  const talks = url => /^t3code:\/\/threads\/[\w:.%~-]+\/[\w:.%~-]+$/.test(url || "");
  const talk = (url, html, cls, text = "") => talks(url) ? `<a class="${cls}" href="${esc(url)}${text && `?prompt=${esc(encodeURIComponent(text))}`}">${html}</a>`
    : text ? act(`copied:${text}`, html, cls) : link(url, html, `class="${cls}"`);
  const link = (url, html, attrs) => talks(url) ? `<a ${attrs} href="${esc(url)}">${html}</a>` : address(url) ? anchor(url, html, attrs) : `<span ${attrs}>${html}</span>`;
  const sideNote = () => old() && W.good ? `<span class="w-side">${h("seenHour", { at: inHour(seen()) })}</span>` : "";
  // What a reader left out, with the hour and why
  function lack(id, whole = "unread") {
    const r = reader(id);
    return r.state === "partial" || r.state === whole ? `<p class="w-lack">${icon("alert")}<span>${esc(cap(t(`lack_${id}`, { at: inHour(r.attempt_at || r.read_at), why: r.reason })))}</span></p>` : "";
  }

  /* The left: what waits for the person, and what they asked for */
  function whose(n) {
    const p = n.project && by(n.project), i = !p && S.by.get(n.code);
    return p ? { a: p.a, name: p.name, p } : i ? { a: `var(--tone${tone(i)})`, name: i.area || t("inTheList"), i } : { a: "var(--t3)", name: t("inTheList") };
  }
  // The conversation of a project holds up the project itself, which is already named
  const held = n => n.blocks !== whose(n).name && n.blocks;
  const since = n => n.since ? `<time>${h("sinceWhen", { when: at(n.since) })}</time>` : "";
  function left() {
    const first = blocking(), bands = BANDS.map(b => [b, S.mine.filter(i => band(i) === b).length]).filter(b => b[1]);
    const cards = first.map(n => {
      const { a, name } = whose(n), key = keyOf(n);
      return act(`need:${key}`, `<span class="w-who"><i></i><span class="w-name">${esc(name)}</span>${since(n)}</span><b>${esc(dots(n.question, n.unconfirmed && t("syncPartial")))}</b>${held(n) ? `<span class="w-hold">${h("holds", { what: n.blocks })}</span>` : ""}${icon("right")}`,
        "w-need", `data-key="${esc(key)}" data-a="${a}" ${W.view === "need" && W.id === key ? 'aria-current="true"' : ""}`);
    }).join("");
    const unsure = W.blind && !W.good, half = reader("agents").state === "partial", past = !unsure && old();
    const calm = S.tables ? [t("partialDesk"), S.tables] : past ? [t("calmSeen"), cap(t("seenHour", { at: inHour(seen()) }))] : unsure || half ? [t(half ? "calmSeen" : "needUnknown"), cap(reader("agents").reason)] : [t(S.mine.length ? "calmWork" : "calmAll"), t("calmNote")];
    const list = S.mine.length ? `<div class="w-list"><h3>${h("inTheList")}</h3><div>${bands.map(([b, n]) => act(`all:${b}`, `<span>${h(b)}</span><b>${n}</b>`, b === "overdue" ? "hot" : "")).join("")}</div></div>` : "";
    const asked = W.projects.filter(p => p.asked[0]).sort((a, b) => a.asked[0].at < b.asked[0].at ? 1 : -1);
    const n = waits();
    return `<section class="w-s-need" id="w-need"><div class="w-hd"><h2>${h("waiting")}</h2>${n ? `<b class="num ${first.length ? "amber" : ""}">${n}</b>` : ""}${first.length ? sideNote() : ""}</div>`
      + (cards ? `<div class="w-needs">${cards}</div>` : `<div class="w-calm ${unsure || past ? "w-bad" : ""}"><b>${esc(calm[0])}</b>${esc(calm[1])}</div>`) + list + lack("wiki") + "</section>"
      + (asked.length ? `<section class="w-s-asked" id="w-asked"><div class="w-hd"><h2>${h("youAsked")}</h2>${sideNote()}</div><ul class="w-asks">${asked.map(p => {
        const a = p.asked[0];
        return `<li data-key="${esc(p.id)}">${act(`asked:${p.id}`, `<span class="w-who"><i></i><span class="w-name">${esc(p.brief)}</span><time>${esc(at(a.at))}</time>${path(a)}</span><q>${esc(a.text)}</q>`, "w-ask", `data-a="${p.a}"`)}</li>`;
      }).join("")}</ul></section>` : "");
  }

  /* The right: what is ready, what comes next and who spends the most */
  function right() {
    const D = W.data, p = W.view === "project" && by(W.id), mine = l => arr(l).filter(x => !p || x.project === p.id), ready = mine(D.done_today), next = mine(D.next), pages = mine(D.under_way);
    const isNew = d => !old() && d.project && by(d.project)?.seen_at && Date.parse(d.at) > Date.parse(by(d.project).seen_at), news = ready.filter(isNew).length;
    const mark = id => by(id) ? `<i data-a="${by(id).a}" title="${esc(by(id).name)}"></i>` : "<i></i>", of = id => by(id) ? `<span class="sr">${esc(by(id).name)}: </span>` : "";
    const row = (x, body, cls = "") => {
      const delegate = globalThis.wikiDelegate, action = delegate && x.link && !x.kind && arr(S.data.work).find(a => a.url === x.link && a.title === x.title);
      const source = link(x.link, `${mark(x.project)}<b>${of(x.project)}${esc(x.title)}</b>${body}`, `class="w-row ${cls}"`);
      return `<li data-key="${esc(`${x.link || ""} ${x.title}`)}">${source}${action ? delegate.action(action) : ""}</li>`;
    };
    const more = (list, n, shown = W[list]) => n > shown ? act(`reveal:${list}`, h("seeMore", { n: Math.min(20, n - shown) }) + icon("right"), "w-unfold") : "";
    const limit = W.ready + (p ? 14 : 0), why = n => n.depends_on ? t("waitsFor", { what: n.depends_on }) : n.due ? t("startsOn", { date: near(n.due) }) : n.waits_on === "agent" ? t("agentCan") : "";
    const spent = W.projects.filter(x => x.spent).sort((a, b) => b.spent.share - a.spent.share), part = spent.filter(x => !x.spent.complete && x.spent.share > .01), share = x => x.spent.share < .01 ? t("spentLess") : Math.round(x.spent.share * 100);
    return `<section class="w-s-ready" id="w-ready"><div class="w-hd"><h2>${p ? h("readyIn", { project: p.name }) : h("readyToday")}</h2>${ready.length ? `<b class="num w-ok">${ready.length}</b>` : ""}${news && !p ? `<span class="w-side w-new">${many("news", news)}</span>` : sideNote()}</div>`
      + (ready.length ? `<ul class="w-done">${ready.slice(0, limit).map(d => row(d, `<time>${esc(/T/.test(d.at) ? at(d.at) : "")}${isNew(d) ? `<span class="sr">, ${h("afterVisit")}</span>` : ""}</time>`, isNew(d) ? "w-fresh" : "")).join("")}</ul>`
        + more("ready", ready.length, limit) : lack("proposals") || lack("agents") ? "" : `<p class="muted">${h("nothingReady")}</p>`)
      + lack("proposals") + "</section>"
      + (p && !next.length ? "" : `<section class="w-s-next w-rule" id="w-next"><div class="w-hd"><h2>${h("comesNext")}</h2></div>`
        + (next.length ? `<ul class="w-next">${next.slice(0, W.next).map(n => row(n, why(n) ? `<span class="w-dep">${icon(n.waits_on === "date" ? "calendar" : n.waits_on === "person" ? "people" : "clock")}<span>${esc(why(n))}</span></span>` : "")).join("")}</ul>${more("next", next.length)}`
          : reader("wiki").state === "unread" ? lack("wiki") : `<p class="muted">${h("nothingNext")}</p>`) + "</section>")
      + (pages.length && !p ? `<section class="w-s-pages w-rule"><div class="w-hd"><h2>${h("inWikiPages")}</h2></div><ul class="w-next">${pages.slice(0, W.pages).map(n => row(n, n.next_step ? `<span class="w-dep"><span>${esc(n.next_step)}</span></span>` : "")).join("")}</ul>${more("pages", pages.length)}</section>` : "")
      + (spent.length > 1 && !p ? `<section class="w-s-spent w-rule"><div class="w-hd"><h2>${h("spentMost")}</h2>${sideNote()}</div><div class="w-bar" role="img" aria-label="${esc(spent.map(x => `${x.name} ${share(x)}%`).join(", "))}">`
        + spent.map(x => `<i class="${x.spent.complete ? "" : "w-un"}" data-a="${x.a}"></i>`.repeat(Math.max(1, Math.round(x.spent.share * 30)))).join("")
        + `</div><p class="muted">${h("spentLine", { project: spent[0].name, n: share(spent[0]) })}${part.length ? ` ${h("spentPart", { projects: join(part.map(x => x.name)) })}` : ""}</p></section>` : "");
  }

  /* The middle: all the projects, one of them, what waits for the person or what was looked for */
  const quietFor = p => old() || !p.last_sign_at || minutes(p.last_sign_at) < 15 ? "" : `<small>${h("lastSign", { when: ago(p.last_sign_at) })}</small>`;
  // some-model-5-6-20260101 is Some Model 5.6
  const maker = name => name && name.replace(/\[.*|-\d{8}$/g, "").replace(/(\d)-(?=\d)/g, "$1.").replace(/[-_]/g, " ").replace(/\b(?:[b-df-hj-np-tv-z]+\b|[a-z])/g, s => s.toUpperCase());
  const facts = x => [maker(x.model), x.since && t("sinceWhen", { when: at(x.since) }), x.last_sign_at && t("lastSign", { when: ago(x.last_sign_at) })].filter(Boolean).join(", ");
  // The service gives one state to a conversation that failed and to one without a sign
  const stateOf = x => t(x.own && x.state === "stuck" ? "st_talk" : `st_${x.state}`);
  function job(p, x, few) {
    const tail = !x.own && x.state === "stuck" && x.last_sign_at ? `, ${t("noSign", { time: lasting(minutes(x.last_sign_at)) })}` : /stuck|failed/.test(x.state) ? `, ${low(stateOf(x))}` : "";
    const time = !few && !old() && x.state === "working" && x.since ? `<time><span class="sr">${h("sinceWhen", { when: "" })}</span>${lasting(minutes(x.since))}</time>` : x.state === "waiting" && !few ? `<time>${low(h("st_waiting"))}</time>` : "";
    return act(`task:${x.id}`, `<span>${esc(dots(x.title + tail, x.unconfirmed && t("syncPartial")))}</span>${time}${few ? `<small>${esc(facts(x))}</small>` : ""}`, `w-job w-${esc(x.state)}`, `data-key="${esc(x.id)}" title="${esc(facts(x))}"`);
  }
  function rows() {
    const { awake, quiet } = W, few = awake.length < 3, one = innerWidth >= 1340 && awake.length < 2;
    const card = (p, picture, small) => `<article class="w-pj" data-key="${esc(p.id)}" data-a="${p.a}">${picture}<div><h2>${act(`project:${p.id}`, esc(p.name))}${p.unconfirmed ? `<small class="amber">${h("syncPartial")}</small>` : quietFor(p)}${icon("right")}</h2><p class="w-sum">${sum(p)}</p>`
      + (small ? "" : `<div class="w-jobs">${p.tasks.map(x => job(p, x, few)).join("")}${act(`project:${p.id}`, "", "w-job w-rest", 'data-key="rest"')}</div>`) + "</div></article>";
    return (awake.length ? `<div class="w-rows ${few ? "w-few" : ""} ${old() ? "w-old" : ""}">${awake.map(p => card(p, few ? one ? isle(p, 420, 370, 14, true) : isle(p, 330, 290, 11, true) : isle(p, 178, 142, 5.3))).join("")}</div>` : "")
      + (quiet.length ? `<div class="w-rows w-small ${old() ? "w-old" : ""}">${quiet.map(p => card(p, isle(p, 178, 142, 5.3), true)).join("")}</div>` : "");
  }
  function title() {
    const w = total("working"), k = total("stuck"), f = total("failed");
    if (old()) return h("unknownNow");
    if (k || f) return [h("going", { n: w }), k && `<span class="amber">${many("stuck", k)}</span>`, f && `<span class="hot">${many("failed", f)}</span>`].filter(Boolean).join(", ");
    return w ? `${many("moving", w)}, ${h("noneStuck")}` : h("noneMoving");
  }
  function overview() {
    const r = reader("agents"), why = W.off ? [t("couldNot", { at: inHour(new Date(W.at).toISOString()) }), W.off] : [t("couldNot", { at: inHour(r.attempt_at || r.read_at) }), r.reason];
    return `<div class="w-head"><h1 tabindex="-1">${title()}</h1></div>`
      + (old() ? `<div class="notice bad" role="alert">${icon("alert")}<p><b>${esc(why[0])}</b><span>${esc(cap(why[1]).replace(/([^.!?…])$/, "$1."))} ${W.projects.length ? h("below", { at: inHour(seen()) }) : ""}</span></p>${act("look", icon("turn") + h("readAgain"), "quiet")}</div>` : lack("agents", "")) + rows();
  }
  const crumb = others => `<div class="w-crumb">${act("up", icon("back") + h("back"), "back")}${others && W.order.length > 1 ? `<nav aria-label="${h("otherProjects")}">${act("beside:-1", icon("left"), "ico", `aria-label="${h("previousProject")}"`)}${act("beside:1", icon("right"), "ico", `aria-label="${h("nextProject")}"`)}</nav>` : ""}</div>`;
  const copyIcon = text => act(`copied:${text}`, icon(W.copied === text ? "check" : "copy"), `ico ${W.copied === text ? "w-ok" : ""}`, `aria-label="${h("copyThis", { text })}"`);
  function told(x) {
    const text = x.state === "working" && x.kind === "machine" ? t("tell_machine") : x.own && x.state === "stuck" ? t("tell_talk") : x.state === "waiting" && !x.waiting_for ? t("tell_line") : t(`tell_${x.state}`, { what: x.waiting_for });
    const more = [x.steps?.total > 1 && t("parts", x.steps), x.agents > 1 && many("agentsAt", x.agents)].filter(Boolean).join(", ");
    return `<p>${esc(text)}${more ? ` ${esc(cap(more))}.` : ""}</p>${x.said ? `<p>«${esc(x.said)}»</p>` : ""}`;
  }
  function taskRow(p, x) {
    const open = W.task === x.id, again = x.state === "failed", text = t(again ? "say_retry" : "say_stop", { title: cited(x.title) }), steps = x.steps?.total > 1 && x.steps;
    return `<li data-key="${esc(x.id)}">${act(`fold:${x.id}`, `${img(pic(kind(x), hueOf(p, x), 2.6, { off: !!old() || /stuck|waiting/.test(x.state) }))}<span><b>${esc(x.title)}</b><small>${esc([maker(x.model), x.since && t("sinceWhen", { when: at(x.since) })].filter(Boolean).join(", "))}</small>`
      + (steps ? `<span class="w-steps" role="img" aria-label="${h("parts", steps)}">${Array.from({ length: Math.min(steps.total, 24) }, (_, i) => `<i class="${i < Math.round(steps.done * Math.min(steps.total, 24) / steps.total) ? "w-f" : ""}"></i>`).join("")}</span>` : "")
      + `</span><span class="w-st ${{ stuck: "amber", failed: "hot" }[x.state] || ""}">${esc(stateOf(x))}${x.last_sign_at ? `<small>${esc(ago(x.last_sign_at))}</small>` : ""}</span>`, "w-task", `aria-expanded="${open}"`)}`
      + (open ? `<div class="w-more">${told(x)}<div class="w-acts">${talks(x.link) ? talk(x.link, icon("talk") + h(x.own ? "openTalk" : "openTask"), "sec") : ""}${x.own || x.state === "delivered" || p.unconfirmed || old() ? "" : talk(p.link, icon("pen") + h(again ? "writeRetry" : "writeStop"), "sec", text) + copyIcon(text)}</div></div>` : "") + "</li>";
  }
  const asksFor = p => `<div class="w-ready"><p class="muted">${h("askNote")}</p><ul>${["status", "ready", "finish", "halt"].map(k => { const text = t(`say_${k}`); return `<li>${talk(p.link, esc(text), "w-say", text)}${copyIcon(text)}</li>`; }).join("")}</ul></div>`;
  function project(p) {
    const waiting = needs(p.id);
    return `${crumb(true)}<div data-a="${p.a}" class="w-in"><div class="w-hero ${old() ? "w-old" : ""}">${isle(p, 270, 215, 8, true)}<div><h1 tabindex="-1">${esc(p.name)}</h1>${p.unconfirmed ? `<p class="amber">${h("syncPartial")}</p>` : ""}<p class="w-sum">${sum(p)}</p>${p.said ? `<blockquote>${esc(cap(at(p.said_at)))}: «${esc(p.said)}»</blockquote>` : ""}</div></div>`
      + `<div class="w-panel"><div class="w-acts">${talk(p.link, icon("talk") + h("openTalk"), "cta")}${p.unconfirmed || old() ? "" : act("asking", icon("pen") + h("askFor"), "sec", `aria-expanded="${W.asking}"`)}${waiting.map(n => act(`need:${keyOf(n)}`, icon("people") + `<span>${esc(n.short || n.question)}</span>`, "sec amber w-narrow")).join("")}</div>`
      + (W.asking && !p.unconfirmed && !old() ? asksFor(p) : "") + (p.tasks.length ? `<h2>${h("beingDone")}</h2><ul class="w-tasks">${p.tasks.map(x => taskRow(p, x)).join("")}</ul>` : "")
      + (p.asked.length ? `<h2 id="w-p-asked">${h("youAsked")}</h2>${p.asked.map(a => `<div class="w-qa"><q>${esc(a.text)}</q>${path(a, true)} <time>${h("askedWhen", { when: at(a.at) })}</time>${a.answer ? `<p>${esc(a.answer)}</p>` : ""}</div>`).join("")}` : "") + "</div></div>";
  }
  function needCard(n) {
    const { a, name, p, i } = whose(n), opens = address(n.open) && !talks(n.open);
    const picture = p ? isle(p, 270, 215, 8, true) : `<div class="w-isle w-alone" aria-hidden="true">${i ? img(pic(subject(i.name, i.ask, i.code), color(tone(i)), 8, { disc: true })) : ""}</div>`;
    return `${crumb()}<div data-a="${a}" class="w-in"><div class="w-hero">${picture}<div><p class="w-who"><i></i><span class="w-name">${esc(name)}</span>${since(n)}</p><h1 tabindex="-1" class="${n.question.length > 90 ? "w-long" : ""}">${esc(n.question)}</h1></div></div><div class="w-panel">`
      + (n.why ? `<h2>${h("whyYou")}</h2><p>${esc(n.why)}</p>` : "") + (held(n) ? `<h2>${h("frees")}</h2><p class="w-frees">${icon("lock")}${esc(n.blocks)}</p>` : "") + (n.due ? `<p class="muted">${esc(cap(n.due))}</p>` : "")
      + `<div class="w-acts w-last">${opens ? anchor(n.open, icon("out") + h("resolve"), 'class="cta"') : ""}${i ? act(`open:${n.code}`, icon("today") + h("seeInList"), opens ? "sec" : "cta") : ""}${talks(n.link) ? talk(n.link, icon("talk") + h("openTalk"), opens || i ? "sec" : "cta") : ""}${globalThis.wikiDelegate ? (i ? wikiDelegate.item(i) : wikiDelegate.agent(n)) : ""}</div></div></div>`;
  }
  function found() {
    const hits = [], hit = (p, text, note, what) => matches(W.q, p?.name || "", text) && hits.push([p, text, note, what]);
    for (const p of W.order) {
      hit(p, p.name, "", `project:${p.id}`);
      for (const x of p.tasks) hit(p, x.title, t(`st_${x.state}`), `task:${x.id}`);
      for (const a of p.asked) hit(p, `«${a.text}»`, t("youAsked"), `asked:${p.id}`);
    }
    const ready = arr(W.data.done_today).filter(d => matches(W.q, by(d.project)?.name || "", d.title));
    const row = (p, text, note) => `<i ${p ? `data-a="${p.a}"` : ""}></i><span>${esc(text)}</span><small>${esc(note)}</small>`;
    return `${crumb()}<div class="w-panel"><h1 class="w-found" tabindex="-1">${hits.length + ready.length ? many("found", hits.length + ready.length) : h("noneFound")}</h1>`
      + hits.map(([p, text, note, what]) => act(what, row(p, text, note), "w-res")).join("") + ready.slice(0, 40).map(d => link(d.link, row(by(d.project), d.title, `${t("to_ready")} ${/T/.test(d.at) ? at(d.at) : ""}`), 'class="w-res"')).join("") + "</div>";
  }

  /* Painting. Only what changed is touched, so nothing blinks, moves or loses the focus while the person looks */
  function morph(old, next) {
    const name = n => n.nodeName + (n.dataset?.key ?? ""), keep = new Set([...next.children].map(name));
    for (const n of [...old.children]) if (n.dataset.key && !keep.has(name(n))) n.remove();
    let at = old.firstChild;
    for (const want of [...next.childNodes]) {
      let same = at; while (same && name(same) !== name(want)) same = same.nextSibling;
      if (!same) { old.insertBefore(want, at); continue; }
      if (same === at) at = at.nextSibling; else old.insertBefore(same, at);
      if (want.nodeType !== 1) { if (same.data !== want.data) same.data = want.data; continue; }
      for (const { name, value } of [...want.attributes]) if (same.getAttribute(name) !== value) same.setAttribute(name, value);
      for (const { name } of [...same.attributes]) if (!want.hasAttribute(name) && !/^(?:style|src|hidden)$/.test(name)) same.removeAttribute(name);
      morph(same, want);
    }
    while (at) { const n = at.nextSibling; at.remove(); at = n; }
  }
  function put(q, html) {
    const el = $(q), next = document.createElement("template"); if (el.shown === html) return;
    next.innerHTML = el.shown = html; morph(el, next.content);
  }
  // The policy of the page refuses a style written in the HTML, so the script gives each part its color and its place
  function dress() {
    for (const el of $$("[data-a]", page)) if (el.a !== el.dataset.a) el.style.setProperty("--a", el.a = el.dataset.a);
    for (const el of $$("[data-at]", page)) if (el.at !== el.dataset.at) {
      const [x, y, wait] = (el.at = el.dataset.at).split(","); Object.assign(el.style, { left: `${x}px`, top: `${y}px`, animationDelay: wait ? `${wait}s` : "" });
    }
    for (const el of $$("[data-pic]", page)) if (el.pic !== el.dataset.pic) el.src = pics.get(el.pic = el.dataset.pic).src;
  }
  // Two lines of tasks for each project, and how many more there are
  function fit() {
    const few = W.awake.length < 3, limit = W.awake.length < 2 ? 5 : 3;
    for (const box of $$(".w-jobs", page)) {
      const all = $$(".w-job:not(.w-rest)", box), rest = $(".w-rest", box), show = n => { all.forEach((x, i) => { x.hidden = i >= n; }); rest.hidden = n >= all.length; rest.textContent = low(t("more", { n: all.length - n })); };
      let n = few ? limit : phone() ? 2 : all.length; show(n);
      if (few || phone()) { if (!few) rest.hidden = true; continue; }
      while (n > 1 && box.scrollHeight > 66) show(--n);
    }
  }
  function show() {
    const middle = !W.data ? "" : W.q ? found() : W.view === "project" && by(W.id) ? project(by(W.id)) : W.view === "need" && blocking().some(n => keyOf(n) === W.id) ? needCard(blocking().find(n => keyOf(n) === W.id)) : overview();
    const gone = W.data && W.view !== "all" && !by(W.id) && !blocking().some(n => keyOf(n) === W.id) && !W.q;
    page.className = `in-${W.q ? "find" : gone ? "all" : W.view}`;
    if (!W.data) {
      put("#w-left", ""); put("#w-right", ""); put("#w-jump", "");
      put("#w-mid", W.off ? `<div class="w-head"><h1 tabindex="-1">${h("unknownNow")}</h1></div>${box({ bad: true, title: W.off }, act("look", h("tryAgain"), "quiet"))}` : `<p class="none w-reading">${h("readingWork")}</p>`);
    } else {
      put("#w-left", left()); put("#w-right", right());
      put("#w-mid", (S.notice ? notice() : gone ? box({ bad: true, title: t("left") }) : "") + middle);
      put("#w-jump", [["need", waits()], ["now", old() ? "?" : total("working")], ["asked", ""], ["ready", arr(W.data.done_today).length], ["next", ""]].map(([k, n]) => act(`jump:${k}`, h(`to_${k}`) + (n === "" ? "" : `<b>${n}</b>`))).join(""));
      dress(); fit();
    }
    const read = whole();
    // With answers on, who may answer here and what is still on its way are told in every page
    const lock = $("#date .lock");
    paint("#w-read", (read ? `<span class="${old() || reader("agents").state === "partial" ? "old" : ""}">${h("readHour", { at: inHour(read) })}</span>` : "") + (lock?.told === undefined ? "" : `<span class="lock">${lock.told}</span>`)); layRoads();
  }

  /* The ground: a road joins the projects, and a lit one goes from what waits for the person to the island that it holds up */
  let laid = 0, drawn = "";
  const layRoads = () => { laid = laid || requestAnimationFrame(() => { laid = 0; roads(); }); };
  function roads() {
    const canvas = $("#w-ground"), isles = $$("#w-mid .w-isle"), box = rect(page), bright = light.matches;
    canvas.hidden = phone() || !isles.length; if (canvas.hidden) return;
    const width = Math.round(Math.min(box.width, rect($("#w-mid")).right - box.left)), height = Math.round(box.height);
    const all = isles.map(el => {
      const r = rect(el), big = r.width > 200, near = el.closest("[data-key]")?.dataset.key || W.id, p = by(near) || by(blocking().find(n => keyOf(n) === W.id)?.project);
      return { x: Math.round(r.left + r.width / 2 - box.left), y: Math.round(r.bottom - box.top - r.height * (big ? .36 : .42)), r: r.width * (big ? .4 : .44), hue: old() ? "#5a6b7c" : p?.hue() || "#8fb3c9", id: p?.id };
    });
    const ways = all.slice(1).map((b, i) => [[all[i].x, all[i].y], [b.x, b.y]]), lit = [];
    if (wide() && !old()) for (const card of $$(".w-need", page)) {
      const n = blocking().find(n => keyOf(n) === card.dataset.key), to = n?.project && all.find(i => i.id === n.project); if (!to) continue;
      const r = rect(card), x = Math.round(r.right - box.left + 2), y = Math.round(r.top + r.height / 2 - box.top), way = [[x, y], [x + 14, y]], off = Math.abs(to.y - y);
      if (off > 4) way.push([x + 14 + Math.min(16, off / 2), to.y]);
      way.push([Math.max(to.x - to.r * .98, x + 32), to.y]); lit.push(way);
    }
    const sign = JSON.stringify([width, height, all, lit, bright]); if (sign === drawn) return;
    drawn = sign;
    const g = sheet(canvas, width, height), look = looks(bright), parts = [...ways, ...lit].flatMap(w => w.slice(1).map((b, i) => [w[i], b]));
    for (let j = 0; j * B < height; j++) for (let i = 0; i * 2 * A < width + 20; i++) {
      const X = i * 2 * A + (j % 2 ? A : 0), Y = j * B, r = noise(i, j), isle = all.reduce((m, s) => !m || far(X, Y, s) / s.r < far(X, Y, m) / m.r ? s : m, null), on = far(X, Y, isle) / isle.r;
      const road = Math.min(99, ...parts.map(([a, b]) => apart(X, Y, a, b))) / 15; let lift = 0; g.globalAlpha = 1;
      if (on >= 1 && road >= 1) { const d = Math.min((on - 1) * 1.7, (road - 1) * .6); if (d >= 1 || r < d * 1.08) continue; lift = -4 - r * 9; g.globalAlpha = (1 - d) * .7; }
      slab(g, X, Y - lift, on < 1 ? mix(look.base, isle.hue, look.plain) : look.base, look, r);
    }
    g.globalAlpha = 1;
    for (const [list, fill, glow] of [[ways, look.dot], [lit, bright ? "#c77f00" : "#ffc65c", !bright && "#ffc65c"]]) for (const way of list) {
      let from = 5;
      for (let k = 1; k < way.length; k++) {
        const [a, b] = way[k - 1], [c, d] = way[k], long = Math.hypot(c - a, d - b);
        for (; from < long; from += 11) { const x = a + (c - a) * from / long, y = b + (d - b) * from / long; if (glow || list === lit || !all.some(s => far(x, y, s) < s.r * .95)) stone(g, x, y, fill, glow); }
        from -= long;
      }
    }
  }

  /* The movement. The figures step together, and stop when nobody looks */
  let beats = 0, beat = 0;
  function move() {
    const on = S.view === "work" && watched() && !calm.matches && $(".w-hop,.w-blink,.w-beacon,.w-path.w-working:not(.w-still)", page);
    if (!on) { clearInterval(beats); beats = 0; }
    else beats = beats || setInterval(() => { beat += BEAT; for (const one of page.getAnimations({ subtree: true })) if (one.animationName) one.currentTime = beat; }, BEAT);
  }
  calm.addEventListener("change", move);

  /* The page goes before the one of the list, which stays as it is */
  const page = document.createElement("main"), jump = document.createElement("nav"), form = document.createElement("form"), date = $("#date"), head = document.createElement("div");
  page.id = "work"; page.hidden = jump.hidden = true; jump.id = "w-jump"; form.id = "w-box"; form.className = "box"; form.setAttribute("role", "search");
  page.innerHTML = '<canvas id="w-ground" width="0" height="0" aria-hidden="true"></canvas><div class="w-col" id="w-left"></div><div class="w-mid" id="w-mid" tabindex="-1"></div><div class="w-col" id="w-right"></div>';
  $("#desk").before(page); page.after(jump); $("#box").after(form); date.replaceWith(head); head.append(date);
  head.insertAdjacentHTML("beforeend", '<p class="facts" id="w-read"></p>');
  $("#w-ground").addEventListener("contextrestored", () => { drawn = ""; layRoads(); });

  render = () => {
    const on = S.view === "work", el = document.activeElement;
    $("#desk").hidden = on; page.hidden = jump.hidden = !on;
    if (W.early) { take(W.early); W.early = null; }
    if (!on) {
      if (watched() && (W.missed || !W.at || Date.now() - W.at > EVERY)) look();
      move(); return was.render();
    }
    header(); paint("#w-box", input("w-find", "findWork")); $("#skip").textContent = t("skipWork"); jump.setAttribute("aria-label", t("goTo"));
    if ($("#w-find") !== el) $("#w-find").value = W.q;
    show(); move();
    if (el !== document.activeElement) { const same = el?.dataset?.do && $$(`[data-do="${CSS.escape(el.dataset.do)}"]`, page).find(x => x.offsetParent); focusOn(same || $("#w-mid h1")); }
    if (W.missed || !W.at || Date.now() - W.at > EVERY) look();
  };
  settle = () => { if (S.view !== "work") return was.settle(); focusOn($("#w-mid h1")); if (rect(page).top < -10) scrollTo({ top: 0 }); };
  route = () => {
    was.route();
    const [, view, id] = /^#\/work\/(project|need)\/(.+)$/.exec(location.hash) || [];
    Object.assign(W, { view: view || "all", id: decode(id || ""), task: "", asking: false, copied: "", q: "" });
  };
  // Inside this page the address follows what is open, and the button of the browser goes back
  function goto(view, id = "", more = {}) {
    Object.assign(W, { view, id, task: "", asking: false, copied: "", q: "", ...more }); S.notice = null;
    const to = view === "all" ? "#/work" : `#/work/${view}/${encodeURIComponent(id)}`;
    if (location.hash !== to) history.pushState(null, "", to);
    render(); settle();
  }
  const view = DO.view, skip = DO.skip, smooth = () => ({ behavior: calm.matches ? "auto" : "smooth", block: "start" });
  Object.assign(DO, {
    look: () => { W.tries = 0; look.again(); }, up: () => goto("all"), skip: () => S.view === "work" ? focusOn($("#w-mid h1")) : skip(),
    view: v => { if (v === "work") Object.assign(W, { view: "all", id: "", q: "" }); view(v); },
    project: id => goto("project", id), need: key => goto("need", key),
    task: id => { const p = W.projects.find(p => p.tasks.some(x => x.id === id)); if (!p) return; goto("project", p.id, { task: id }); $('.w-task[aria-expanded="true"]')?.scrollIntoView({ block: "nearest" }); },
    asked: id => { goto("project", id); $("#w-p-asked")?.scrollIntoView({ block: "center" }); },
    beside: n => goto("project", W.order[(W.order.findIndex(p => p.id === W.id) + +n + W.order.length) % W.order.length].id),
    fold: id => { W.task = W.task === id ? "" : id; W.copied = ""; render(); }, asking: () => { W.asking = !W.asking; W.copied = ""; render(); },
    copied: async text => { if (await copy(text)) { W.copied = text; say(t("copiedNote")); render(); } },
    reveal: list => { const rows = () => $$(`.w-s-${list} a`, page), n = rows().length; W[list] += 20; render(); rows()[n]?.focus(); },
    jump: k => { if (W.view !== "all" || W.q) goto("all"); $(k === "now" ? "#w-mid" : `#w-${k}`)?.scrollIntoView(smooth()); }
  });
  on("input", ({ target }) => { if (target.id === "w-find") { W.q = target.value.trim(); show(); } });
  on("submit", e => { if (e.target === form) $(".w-res")?.focus(); });
  // The keys of the list do nothing here
  on("keydown", e => {
    if (S.view !== "work" || !S.data || e.metaKey || e.ctrlKey || e.altKey) return;
    const at = document.activeElement, field = at?.matches("input"); e.stopImmediatePropagation(); if (at?.matches("select")) return;
    if (e.key === "Escape") { if (field) at.blur(); if (W.q || W.view !== "all") goto("all"); }
    else if (!field && e.key === "/") { e.preventDefault(); $("#w-find").focus(); }
    else if (!field && /^[1-9]$/.test(e.key) && W.order?.[e.key - 1]) goto("project", W.order[e.key - 1].id);
  }, true);
  document.addEventListener("visibilitychange", () => {
    move();
    if (document.hidden) { clearTimeout(timer); W.missed = true; }
    else if (watched()) look();
  });
  on("online", look);
  look();
}
