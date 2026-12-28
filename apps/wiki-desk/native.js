/* The service ships this adapter with the page. An installed window may be much older. */
(() => {
  "use strict";
  const channel = window.webkit?.messageHandlers?.desk;
  if (!channel) return;
  const version = 1, kit = document.currentScript.dataset.kit;
  const send = body => channel.postMessage({ version, kit, ...body });
  let previous;

  window.wikiVivaDesk = Object.freeze({
    version, kit,
    wake() { due(60000); },
    update(error = null) {
      // Only this adapter knows how the current page counts and enables answers.
      // A broken adapter must never break a render or replace the page's own explanation.
      try {
        const state = {
          title: document.title, error: error || (S.offline ? "offline" : null),
          canAnswer: !error && verb({kind: "question"}) === "record",
          badge: error ? null : S.mine.filter(urgent).length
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
