/* Only the local service loads this module. An exported page has no live connection. */
"use strict";
Object.assign(DESK_STRINGS, {
"syncShort":["Reads","Lecturas","Leituras"],
"syncIssue":["Partial","Parcial","Parcial"],
"syncNow":["Sync now","Sincronizar ahora","Sincronizar agora"],
"syncing":["Syncing…","Sincronizando…","Sincronizando…"],
"syncSuccess":["Last successful reads","Últimas lecturas correctas","Últimas leituras bem-sucedidas"],
"syncRound":["Source status","Estado de las fuentes","Estado das fontes"],
"syncDay":["Local list","Lista local","Lista local"],
"syncWiki":["Approved wiki","Wiki aprobada","Wiki aprovada"],
"syncAttempt":["Attempt at {time}","Intento a las {time}","Tentativa às {time}"],
"syncReaders":["Conversations","Conversaciones","Conversas"],
"interfaceLanguage":["Interface language","Idioma de la interfaz","Idioma da interface"]
});

const localeKey = repo => "wiki-desk:" + repo + ":language";
function interfaceLanguage(repo) {
  try {
    const value = localStorage.getItem(localeKey(repo));
    if (LANGUAGES.includes(value)) return value;
  } catch { /* The setting is optional. */ }
  return S.localeChoice;
}
document.addEventListener("change", e => {
  if (e.target.id !== "desk-language" || !LANGUAGES.includes(e.target.value)) return;
  S.localeChoice = e.target.value;
  try { localStorage.setItem(localeKey(S.data.repo_id), S.localeChoice); } catch { /* this window only */ }
  speak(S.localeChoice);
  render();
});

function syncStatus() {
  if (S.embedded) return;
  globalThis.wikiOperations?.updateStatus();
  if (!$("#desk-sync")) $(".top").insertAdjacentHTML("afterend",
    '<div id="desk-sync"><button class="quiet" data-do="sync"></button><details><summary></summary><div id="sync-times"></div></details><select id="desk-language" dir="ltr"><option value="en">English</option><option value="es">Español</option><option value="pt">Português</option></select></div>');
  const top = $(".top"), controls = $("#desk-sync"), compact = !S.board && S.view === "work" && !wide() && !phone();
  if (compact && controls.parentNode !== top) top.append(controls);
  if (!compact && controls.parentNode === top) top.after(controls);
  const languages = $("#desk-language");
  languages.setAttribute("aria-label", t("interfaceLanguage"));
  if (document.activeElement !== languages) languages.value = lang;
  const w = S.activity, status = S.roundStatus, content = S.data.content;
  const line = (name, at, failed, attempted) => {
    const note = failed && (attempted ? t("syncAttempt", { time: stampOf(attempted) }) : t("syncPartial"));
    return `<p>${esc(dots(name, stampOf(at) || t("syncWait")))}${note ? ` <span class="amber">${esc(note)}</span>` : ""}</p>`;
  };
  const rows = arr(w?.data?.readers).filter(r => r.state !== "off").map(r => {
    const name = { agents: t("syncReaders"), wiki: "Wiki", proposals: "GitHub" }[r.id] || r.id;
    return line(name, w.success[r.id], w.off || r.state !== "ok", w.off ? new Date(w.at).toISOString() : r.attempt_at || r.read_at)
      + (r.state !== "ok" && r.reason ? `<p>${esc(r.reason)}</p>` : "");
  });
  const warning = S.offline || S.downloadFailed || ["partial","unread"].includes(S.data.agents?.state) || status?.off || w?.off || arr(w?.data?.readers).some(r => ["partial","unread"].includes(r.state));
  paint("#desk-sync button", icon("turn") + h(S.syncing || S.checking ? "syncing" : "syncNow"));
  $("#desk-sync").classList.toggle("sync-warning", !!warning);
  $("#desk-sync").classList.toggle("sync-live", !warning && !!content?.downloaded_at);
  const label = t(warning ? "partialDesk" : "syncSuccess");
  paint("#desk-sync summary", esc(compact || phone() ? t(warning ? "syncIssue" : "syncShort") : label));
  $("#desk-sync summary").setAttribute("aria-label", label);
  $("#desk-sync summary").classList.toggle("amber", !!warning);
  paint("#sync-times", line(t("syncDay"), S.data.now, S.offline, new Date(S.readAt).toISOString())
    + (content?.commit ? `<p>${esc(dots("Wiki", stampOf(content.commit_at), content.commit))}</p>` : "")
    + (content && "downloaded_at" in content ? line(t("syncWiki"), content.downloaded_at, S.downloadFailed) : "")
    + (status ? line(t("syncRound"), status.at, status.off, status.off) : "") + rows.join(""));
}
async function syncNow() {
  if (S.syncing || S.embedded || document.hidden || !S.data) return;
  S.syncing = true; syncStatus();
  try { await Promise.all([refresh.again(), S.activity?.sync(), S.roundStatus?.sync()]); }
  finally { S.syncing = false; syncStatus(); }
}

// Compare only fields shared by the feeds. A delivery token captures changes hidden by day-only decoration.
function reconcileActivity(W, data) {
  if (!S.board) return;
  const decorated = arr(data.needs_you).some(n => n.delivery || n.reply_id || n.reply_to);
  const keyOf = d => JSON.stringify([d.agent_scope, data.reply_version != null && d.reply_version,
    arr(d.needs_you).map(n => JSON.stringify([
        n.code, n.project, n.project_id, n.question, n.link, n.since, n.blocks, n.blocking, n.open, n.owner_only,
      n.maybe_answered?.at, n.maybe_answered?.link, arr(n.origins).map(x => [x.project, x.link, x.since, x.question]),
      decorated && [n.reply_id, n.reply_to, n.delivery]
    ])).sort()]);
  const key = keyOf(data), mismatch = key !== keyOf(S.data);
  const incomplete = data.readers.some(r => ["agents","wiki"].includes(r.id) && ["partial","unread"].includes(r.state));
  W.blocked = incomplete || mismatch;
  if (incomplete && data.agent_scope === S.data.agent_scope) { W.requested = null; return; }
  const moved = data.wiki_commit && data.wiki_commit !== S.data.content?.commit;
  if (!moved && !mismatch && !["partial","unread"].includes(S.data.agents?.state)) { W.requested = null; return; }
  const request = JSON.stringify([key, data.wiki_commit]);
  if (W.requested === request) return;
  W.requested = request;
  refresh().then(() => {
    if (W.requested === request && (S.offline || ["partial","unread"].includes(S.data.agents?.state))) {
      W.requested = null; return;
    }
    if (W.requested === request && W.blocked && !S.offline && !incomplete && key === keyOf(S.data)) {
      W.blocked = false; render();
    }
  });
}

function preserveActivity(data, last, keyOf) {
  const merge = (rows, previous, key) => {
    const keys = new Set(arr(rows).map(key));
    return arr(rows).concat(arr(previous).filter(x => !keys.has(key(x))).map(x => ({ ...x, unconfirmed:true })));
  };
  const earlier = new Map(arr(last.projects).map(p => [p.id, p]));
  const projects = merge(data.projects, last.projects, p => p.id).map(p => ({
    ...p, tasks: merge(p.tasks, earlier.get(p.id)?.tasks, x => x.id)
  }));
  return { ...data, projects,
    needs_you: merge(data.needs_you, arr(last.needs_you).filter(n => n.project), keyOf),
    done_today: merge(data.done_today, arr(last.done_today).filter(d => wall(d.at).startsWith(today)), d => d.link || d.title)
      .sort((a, b) => a.at < b.at ? 1 : -1) };
}

function watchRequests(draftId) {
  let kept = [], scope;
  return () => {
    if (scope !== S.data.agent_scope) { kept = []; scope = S.data.agent_scope; }
    if (S.activity?.data && S.activity?.data.agent_scope !== scope) return [];
    const rows = arr(S.data.needs_you).concat(arr(S.data.sent_replies));
    if (scope) return S.activity?.off || ["partial","unread"].includes(S.data.agents?.state) ? [] : rows;
    if (!["partial","unread"].includes(S.data.agents?.state)) {
      kept = rows.filter(r => !r.code);
      return rows;
    }
    const keys = new Set(rows.map(draftId));
    return rows.concat(kept.filter(r => !keys.has(draftId(r))).map(r => ({ ...r, unconfirmed:true })));
  };
}
