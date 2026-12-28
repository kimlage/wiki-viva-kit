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
  let last, ready = false;
  function changed() {
    if (document.querySelector("#center #view[role=alert]")) return send({ offline: true });
    if (typeof S === "undefined" || !S.data || !S.mine) return;
    const badge = S.mine.filter(i => BANDS.slice(0, 2).includes(band(i))).length;
    if (last !== badge) { last = badge; send({ badge }); }
    if (ready) return;
    ready = true;
    if (typeof withAnswers !== "function") return send({ session: false });
    fetch("/answers.json", {headers: {"X-Desk-Session": localStorage.getItem("wiki-desk:session") || ""}})
      .then(r => r.json()).then(a => send({ session: a.session === true })).catch(() => send({ offline: true }));
  }
  addEventListener("DOMContentLoaded", () => {
    new MutationObserver(changed).observe(document.body, {childList: true, subtree: true});
    changed();
  });
})();
