/* The service ships this adapter with the page. An installed window may be much older. */
(() => {
  "use strict";
  const channel = window.webkit?.messageHandlers?.desk;
  if (!channel) return;
  const version = 1, kit = document.currentScript.dataset.kit;
  const send = body => channel.postMessage({ version, kit, ...body });

  // boot() paints the loading message before its first await. If a deferred script
  // failed earlier, even the normal rendering and translation helpers may be missing.
  document.addEventListener("DOMContentLoaded", () => {
    const center = document.querySelector("#center:empty");
    if (!center || document.querySelector("input, textarea, select, button, [contenteditable]")) return;
    send({error: "startup"}); // Release the Mac window’s Reload command.
    const language = navigator.language.slice(0, 2);
    const [title, hint, retry] = ({
      pt: ["A Central não abriu", "Você também pode pressionar ⌘R para recarregar a janela.", "Tentar de novo"],
      es: ["La Mesa no se abrió", "También puedes pulsar ⌘R para recargar la ventana.", "Reintentar"]
    })[language] || ["The Desk could not start", "You can also press ⌘R to reload the window.", "Try again"];
    document.documentElement.lang = ["pt", "es"].includes(language) ? language : "en";
    document.body.classList.add("p-desk");
    document.querySelector("#box:empty")?.remove();
    document.querySelector("#date:empty")?.insertAdjacentHTML("afterbegin", "<b>Wiki Viva</b>");
    center.innerHTML = '<div class="view" role="alert"><h1></h1><div class="none"><button class="cta"></button><p></p></div></div>';
    center.querySelector("h1").textContent = title;
    center.querySelector("p").textContent = hint;
    const button = center.querySelector("button");
    button.textContent = retry;
    button.addEventListener("click", () => location.reload());
  }, { once: true });

  const login = window.webkit.messageHandlers.deskSignIn;
  const label = ["Sign in to answer", "Entrar para responder", "Entrar para responder"];
  Object.assign(DESK_STRINGS, {login: label, login_hint: label, login_here: label});
  LINES.login = LINES.lock;
  let previous, pending = false, attempted = false;

  // One automatic attempt for each lapse. A manual retry only signs in, never submits.
  async function signIn() {
    if (pending || S.wrong || !S.login) return;
    pending = attempted = true;
    try {
      const code = await login.postMessage(version);
      if (!await S.enter(code)) throw Error();
    } catch {
      send({error: "session"});
    } finally { pending = false; }
  }

  addEventListener("submit", e => {
    if (!e.target.closest("#card") || verb(S.by.get(S.key)) !== "login") return;
    e.preventDefault(); e.stopImmediatePropagation();
    signIn();
  }, true);

  window.wikiVivaDesk = Object.freeze({
    version, kit,
    signIn: login && signIn,
    wake() { if (S.data) syncNow(); else due(true); },
    update(error = null) {
      // Only this adapter knows how the current page counts and enables answers.
      // A broken adapter must never break a render or replace the page's own explanation.
      try {
        if (!error && !S.offline && S.login) {
          previous = null;
          if (!attempted) signIn();
          return;
        }
        if (!S.login) attempted = false;
        const state = {
          title: document.title, error: error || (S.offline ? "offline" : null),
          canAnswer: !error && verb({kind: "question"}) === "record",
          readOnly: !S.login && verb({kind: "question"}) === "copy",
          badge: error ? null : S.mine.filter(urgent).length + (S.board?.blocking() || 0)
        };
        const key = JSON.stringify(state);
        if (key !== previous) { send(state); previous = key; }
      } catch { send({error: "adapter"}); }
    }
  });

  addEventListener("error", () => send({error: "page"}), true);
  addEventListener("unhandledrejection", () => send({error: "page"}));
  // The browser copies paths. A trusted click in the window uses its document policy.
  addEventListener("click", e => {
    const a = e.target.closest("a[data-do^='path:']");
    if (!a || !e.isTrusted) return;
    e.preventDefault(); e.stopImmediatePropagation();
    send({link: a.href});
  }, true);
})();
