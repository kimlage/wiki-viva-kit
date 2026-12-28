// Only simple status reaches the app. The page exchanges its own code as in a browser.
(() => {
  const send = data => window.webkit.messageHandlers.desk.postMessage(data);
  addEventListener("error", () => send({ error: true }), true);
  addEventListener("unhandledrejection", () => send({ error: true }));
  // On the web these are copied because browsers refuse local documents.
  addEventListener("click", e => {
    const a = e.target.closest("a[data-do^='path:']");
    if (!a || !e.isTrusted) return;
    e.preventDefault(); e.stopImmediatePropagation();
    send({ link: a.href });
  }, true);
  let last, ready = false, offline = false;
  function changed() {
    if (document.querySelector("#center #view[role=alert]")) return send({ offline: true });
    if (typeof S === "undefined" || !S.data || !S.mine) return;
    if (ready && offline !== Boolean(S.offline)) {
      offline = Boolean(S.offline);
      if (offline) send({ disconnected: true });
    }
    const badge = S.mine.filter(urgent).length;
    if (last !== badge) { last = badge; send({ badge }); }
    if (ready) return;
    ready = true;
    // The desk already checked the session while reading. Ask its rule for a regular
    // question, even on days with an empty queue or only actions that must be copied.
    send({ title: document.title, session: verb({kind: "question"}) === "record" });
  }
  addEventListener("DOMContentLoaded", () => {
    new MutationObserver(changed).observe(document.body, {childList: true, subtree: true});
    changed();
  });
})();
