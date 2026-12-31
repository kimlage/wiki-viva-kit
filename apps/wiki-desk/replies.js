/* Only a request identified by the service can receive a reply here. */
"use strict";
Object.assign(DESK_STRINGS, {
"replyFor":["Reply in “{who}”","Responder en «{who}»","Responder em “{who}”"],
"replyReview":["Review before sending","Revisar antes de enviar","Revisar antes de enviar"],
"replySend":["Send to T3","Enviar a T3","Enviar ao T3"],
"replyEdit":["Edit","Editar","Editar"],
"replyNotice":["The agent receives it right away. It cannot be undone.","El agente lo recibe enseguida. No se puede deshacer.","O agente recebe na hora. Não dá para desfazer."],
"replyLimit":["Shorten your reply to 4,000 bytes or less.","Acorta la respuesta a un máximo de 4000 bytes.","Encurte a resposta para até 4.000 bytes."],
"reply_sending":["Sending to T3…","Enviando a T3…","Enviando ao T3…"],
"reply_started":["T3 received a reply and started a turn.","T3 recibió una respuesta e inició un turno.","O T3 recebeu a resposta e iniciou uma rodada."],
"reply_queued":["T3 queued a reply for the next turn.","T3 dejó una respuesta en cola para el próximo turno.","O T3 colocou a resposta na fila para a próxima rodada."],
"reply_uncertain":["Delivery unconfirmed. Check the conversation before sending again.","Envío sin confirmar. Comprueba la conversación antes de volver a enviar.","Envio sem confirmação. Confira a conversa antes de enviar de novo."],
"reply_changed":["The request changed. Check the conversation.","La solicitud cambió. Consulta la conversación.","O pedido mudou. Confira a conversa."],
"reply_unavailable":["T3 is unavailable. Your draft is still here.","T3 no está disponible. Tu borrador sigue aquí.","T3 indisponível. Seu rascunho continua aqui."],
"reply_secret":["Remove any passwords or private codes before sending.","Elimina las contraseñas y los códigos privados antes de enviar.","Remova senhas e códigos privados antes de enviar."],
"reply_no_session":["Session expired. Sign in again to send.","Sesión caducada. Vuelve a iniciar sesión para enviar.","A sessão expirou. Entre de novo para enviar."]
});

function withReplies(current, draftId, drafts) {
  const attempts = new Map(), received = ["started", "queued"];
  let review;
  const tooLong = text => new TextEncoder().encode(text).length > 4000;
  const recipient = r => r.reply_to || r.blocks;

  // The dialog deliberately keeps the old request while the person writes.
  // Recheck it against the current day, including just before confirmation.
  function state(r) {
    const id = draftId(r), row = arr(S.data.needs_you).concat(arr(S.data.sent_replies)).find(n => !n.code && draftId(n) === id);
    const local = attempts.get(id);
    // A concurrent reading may have caught the service reserving this send.
    const result = local === "sending" || received.includes(local) ? local : row?.delivery || r.delivery || local;
    if (received.includes(result) || ["sending", "uncertain"].includes(result)) return { result, locked: true };
    if (!r.reply_id || !recipient(r) || S.embedded) return {};
    if (r.reply_id !== row?.reply_id || r.project_id !== row.project_id || recipient(r) !== recipient(row) || result === "changed") return { result:"changed" };
    return { result, enabled: !S.wrong && !S.offline && verb({kind:"question"}) === "record" };
  }

  function body(r) {
    const { result, locked, enabled } = state(r);
    if (review && (review.request !== r || !enabled)) review = null;
    if (!result && !enabled) return "";
    const title = h("replyFor", {who: recipient(r)}), editor =
      `<textarea id="p-text" rows="4" aria-label="${title}" ${locked || review ? "readonly" : ""}></textarea>`;
    const headline = `<h3 id="p-recipient" tabindex="-1">${title}</h3>`;
    if (review) return headline + editor + `<p>${h("replyNotice")}</p><div class="p-reply">
      ${act("replyEdit", h("replyEdit"), "sec")}<button type="button" class="cta" id="p-send">${h("replySend")}</button></div>`;
    const note = result && `<p id="p-result" role="status" class="${received.includes(result) ? "" : "amber"} ${result === "secret" ? "p-sensitive" : ""}">${h(`reply_${result}`)}</p>`;
    return headline + (locked && !drafts.get(draftId(r)) ? "" : editor) + (note || "") +
      (enabled ? `<p id="p-limit" class="amber" role="status"></p><div class="p-reply">${act("replyReview", h("replyReview"), "cta", "disabled")}</div>` : "");
  }

  function sync(changed = false) {
    if (review && review.request !== current()) review = null;
    const id = draftId(current());
    if (changed && ["secret", "unavailable", "no_session"].includes(attempts.get(id))) {
      attempts.delete(id);
      $("#p-result")?.remove();
    }
    const button = $('[data-do="replyReview"]');
    if (!button) return;
    const text = $("#p-text").value;
    const over = tooLong(text);
    button.disabled = !text.trim() || over || attempts.get(id) === "secret";
    $("#p-limit").textContent = over ? t("replyLimit") : "";
  }

  DO.replyReview = () => {
    const request = current(), text = $("#p-text").value;
    if (!request || !state(request).enabled || !text.trim() || tooLong(text) || attempts.get(draftId(request)) === "secret") return;
    drafts.set(draftId(request), text);
    review = { request, text };
    render();
    $("#p-recipient").scrollIntoView({block:"nearest"}); focusOn($("#p-recipient"));
  };
  DO.replyEdit = () => { review = null; render(); focusOn($("#p-text")); };
  on("keydown", e => { if (e.target.id === "p-send" && e.key === "Enter") e.preventDefault(); });
  on("click", async e => {
    if (!review || e.target.id !== "p-send" || !e.isTrusted || e.detail > 1) return;
    const { request, text } = review, id = draftId(request);
    review = null;
    if (current() !== request || !state(request).enabled || $("#p-text").value !== text) return render();

    // Keep the result tied to the request even if the owner closes the dialog.
    attempts.set(id, "sending"); render();
    let result;
    try {
      const { delivery } = await S.sendReply(request.reply_id, text);
      result = received.includes(delivery) ? delivery : "uncertain";
    } catch ({code}) {
      result = ["changed", "unavailable", "secret", "no_session"].includes(code) ? code :
        code === "read_only" ? "no_session" : "uncertain";
    }
    attempts.set(id, result);
    if (received.includes(result)) drafts.went.set(id, text);
    render();
    if (current() === request) { say(t(`reply_${result}`)); focusOn($("#p-recipient")); }
    if (received.includes(result) || result === "no_session") refresh();
  });
  return { body, sync, state, sent: r => received.includes(r.delivery) || received.includes(attempts.get(draftId(r))) };
}
