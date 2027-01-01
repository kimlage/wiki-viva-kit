"""Write the ``wiki_today.v1`` payload as Markdown for a conversation.

Everything here works from the payload alone, so a list, an item or a check can
be written again from a saved JSON. The person who reads the list never sees a
state code or a file path; those are in the JSON and in the check.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

from wiki_core.today_answers import ANSWER_WORDS, written_moment
from wiki_core.today_dates import Moment, ages, day_label, hour_label, moment_label
from wiki_core.today_items import markdown_href, plain_text, without_controls

# An item this close to its date should already have its card.
PREPARE_WITHIN_DAYS = 10

TODAY_STRINGS: dict[str, dict[str, Any]] = {
    "en": {
        "open_none": "Nothing is waiting for you.",
        "incomplete_list": "Some requests may be missing.",
        "unread_table_one": "1 table row not read. Write requests as list items.",
        "unread_table_many": "{count} table rows not read. Write requests as list items.",
        "open_one": "1 open item",
        "open_many": "{count} open items",
        "overdue_one": "1 overdue",
        "overdue_many": "{count} overdue",
        "today_one": "1 due today",
        "today_many": "{count} due today",
        "opening_one": "1 opening today",
        "opening_many": "{count} opening today",
        "tomorrow_one": "1 tomorrow",
        "tomorrow_many": "{count} tomorrow",
        "nothing_soon": "nothing due today or tomorrow",
        "left_out": "Not in this list: {parts}.",
        "left_due_one": "1 overdue or due today ({codes})",
        "left_due_many": "{count} overdue or due today ({codes})",
        "later_one": "1 due later",
        "later_many": "{count} due later",
        "undated_one": "1 without a date",
        "undated_many": "{count} without a date",
        "aside": "Set aside: {parts}.",
        "others_one": "1 waiting on someone else",
        "others_many": "{count} waiting on someone else",
        "snoozed_one": "1 snoozed",
        "snoozed_many": "{count} snoozed",
        "snoozed_due": "Snoozed, but already due: {codes}.",
        "answered_one": "1 answered",
        "answered_many": "{count} answered",
        "to_handle": "Answered, and waiting for an agent: {codes}.",
        "answered_note": "answered, not handled yet",
        "comes_back": "comes back {day}",
        "comes_back_late": "comes back {day}, after its date",
        "comes_back_handled": "comes back when an agent handles it",
        "no_authority": "This does not authorize paying, sending, deleting or publishing.",
        "answers_none": "No answer is waiting for an agent.",
        "answers_one": "1 answered item is waiting for an agent.",
        "answers_many": "{count} answered items are waiting for an agent.",
        "card_says": "The card says now:",
        "how_to_handle": "When one is handled, propose this line below its answer, which stays as it is:",
        "handled_example": "what was done. ({moment}, [proof](…))",
        "date_to_check": "Date to check: {codes}.",
        "unread_one": "1 line could not be read and may be missing here.",
        "unread_many": "{count} lines could not be read and may be missing here.",
        "unread_rest": "Part of a list could not be read, and requests may be missing here.",
        "work_due": "Work in progress, overdue or due today: {titles}.",
        "content": "Content read up to {day}.",
        "behind_one": "1 approved change is still missing here.",
        "behind_many": "{count} approved changes are still missing here.",
        "oldest_list": "The oldest list is from {day}, {ago}.",
        "ago_one": "1 day ago",
        "ago_many": "{count} days ago",
        "written": "(written {day})",
        "answer": "Answer with the code.",
        "i_would": "I would:",
        "answers": "Answers:",
        "why_now": "Why now:",
        "checked": "Already checked:",
        "next_step": "Next step:",
        "missing": "Still to prepare: {parts}.",
        "parts": {
            "question": "the question", "why": "why now", "recommendation": "what I would do", "answers": "the answers",
        },
        "asks": {"date": "asks for a day", "time": "asks for an hour", "text": "asks for a text"},
        "waiting_on": "waiting on {who}",
        "snoozed_until": "snoozed until {day}",
        "since": "open since {day}, {ago}",
        "since_today": "open since today",
        "resolve": "Resolve",
        "verify": "Verify",
        "page": "Page",
        "links": "Links:",
        "no_item": "No open item has the code {code}.",
        "only_answers": "Between {range} there is nothing but answers: {added} in and {removed} out.",
        "not_only_answers": "Between {range} there is more than answers, in: {pages}.",
        "heads": {
            "due": "Overdue and today", "tomorrow": "Tomorrow", "week": "Next seven days", "later": "Later",
            "undated": "Without a date", "others": "Waiting on someone else", "snoozed": "Snoozed", "answered": "Answered",
            "work": "Work in progress",
        },
        "due": {
            "none": "no date",
            "overdue": "was due {day}",
            "opens": "opens {opens}, until {day}",
            "until": "until {day}",
            "then": "{day}, then {next}",
            "approximate": "{day} (approximate)",
            "unreadable": "date to check: {raw}",
        },
        "needs": {
            "needs_auth": "sign in again",
            "secret_blocked": "remove an access secret from the content",
            "failed": "read again, the last attempt failed",
            "blocked": "unblock the reading",
            "due": "read again",
            "never": "first reading",
        },
        "hidden": "[hidden: looks like an access secret]",
        "error": "ERROR",
        "warning": "WARNING",
        "check_passed": "{items} items and {actions} active actions read without errors. Warnings: {warnings}.",
        "check_failed": "{items} items and {actions} active actions read. Errors: {errors}. Warnings: {warnings}.",
        "messages": {
            "unparsed_item": "this line looks like an item and could not be read: {text}",
            "unparsed_date": "this date could not be read: {text}",
            "doubtful_year": "this date fits two years, so write its year: {text}",
            "unclosed_code": "a code block opens here and never closes, so nothing after it was read",
            "unparsed_closed": "this closed row has no readable day: {text}",
            "unparsed_card": "this line of the card could not be read: {text}",
            "unparsed_answer": "this line should be an answer or how it was handled, and could not be read: {text}",
            "missing_code": "this item has no code, so its title is used for now: {text}",
            "duplicate_code": "another item already uses the code {text}",
            "weekday_mismatch": "the weekday and the day do not match: {text}",
            "unread_role": "this link starts as Resolve or Verify and is not read as one: {text}",
            "missing_updated_at": "the page has no readable update date, so its dates are counted from today",
            "missing_list": "this list page is in the configuration and does not exist",
            "unreadable_action": "the header, the type or the state of this action could not be read",
            "unreadable_list": "the header of this list page could not be read as it is, and requests may be missing",
            "invalid_source_id": "invalid source page_id. Use a lowercase id such as source-mail (up to 121 characters)",
            "unreadable_page": "the header of this page could not be read as it is",
            "date_mismatch": "the list says {list} and the action says {action}, so the earlier one is used: {text}",
            "past_due_action": "the action is still active after its date: {text}",
            "closed_action": "the item is still open in the list, and its action is already closed: {text}",
            "snoozed_due": "the item is snoozed, and its date has arrived: {text}",
            "unhandled_answer": "the owner answered more than two days ago, and no agent has handled it: {text}",
            "lost_answer": "an answer that was in this open item is gone, and nobody undid it: {text}",
            "unread_history": "the history of this list could not be read, so nobody looked for an answer that is gone",
            "secret_hidden": "part of this item looks like an access secret and was hidden: {text}",
            "incomplete_soon": "{text} ({due}). Still to prepare: {parts}",
        },
    },
    "es": {
        "open_none": "Nada te espera.",
        "incomplete_list": "Pueden faltar pedidos.",
        "unread_table_one": "No se leyó 1 fila de la tabla. Escribe los pedidos como elementos de una lista.",
        "unread_table_many": "No se leyeron {count} filas de la tabla. Escribe los pedidos como elementos de una lista.",
        "open_one": "1 asunto abierto",
        "open_many": "{count} asuntos abiertos",
        "overdue_one": "1 venció",
        "overdue_many": "{count} vencieron",
        "today_one": "1 vence hoy",
        "today_many": "{count} vencen hoy",
        "opening_one": "1 abre hoy",
        "opening_many": "{count} abren hoy",
        "tomorrow_one": "1 mañana",
        "tomorrow_many": "{count} mañana",
        "nothing_soon": "nada vence hoy ni mañana",
        "left_out": "Fuera de esta lista: {parts}.",
        "left_due_one": "1 que ya venció o vence hoy ({codes})",
        "left_due_many": "{count} que ya vencieron o vencen hoy ({codes})",
        "later_one": "1 vence más adelante",
        "later_many": "{count} vencen más adelante",
        "undated_one": "1 sin plazo",
        "undated_many": "{count} sin plazo",
        "aside": "Aparte: {parts}.",
        "others_one": "1 espera a otra persona",
        "others_many": "{count} esperan a otras personas",
        "snoozed_one": "1 pospuesto",
        "snoozed_many": "{count} pospuestos",
        "snoozed_due": "Pospuesto, pero ya vence: {codes}.",
        "answered_one": "1 respondido",
        "answered_many": "{count} respondidos",
        "to_handle": "Respondidos que esperan a un agente: {codes}.",
        "answered_note": "respondido, falta atenderlo",
        "comes_back": "vuelve {day}",
        "comes_back_late": "vuelve {day}, después de su fecha",
        "comes_back_handled": "vuelve cuando un agente lo atienda",
        "no_authority": "No autoriza a pagar, enviar, borrar ni publicar.",
        "answers_none": "Ninguna respuesta espera a un agente.",
        "answers_one": "1 asunto respondido espera a un agente.",
        "answers_many": "{count} asuntos respondidos esperan a un agente.",
        "card_says": "La tarjeta dice ahora:",
        "how_to_handle": "Al atender uno, propón esta línea debajo de su respuesta, que queda como está:",
        "handled_example": "lo que se hizo. ({moment}, [prueba](…))",
        "date_to_check": "Fecha por revisar: {codes}.",
        "unread_one": "1 línea no se pudo leer y puede faltar aquí.",
        "unread_many": "{count} líneas no se pudieron leer y pueden faltar aquí.",
        "unread_rest": "No se pudo leer una parte de una lista, y aquí pueden faltar asuntos.",
        "work_due": "Trabajo en curso que ya venció o vence hoy: {titles}.",
        "content": "Contenido leído hasta {day}.",
        "behind_one": "Aquí falta 1 cambio ya aprobado.",
        "behind_many": "Aquí faltan {count} cambios ya aprobados.",
        "oldest_list": "La lista más antigua es del {day}, {ago}.",
        "ago_one": "hace 1 día",
        "ago_many": "hace {count} días",
        "written": "(escrito {day})",
        "answer": "Responde con el código.",
        "i_would": "Yo haría:",
        "answers": "Respuestas:",
        "why_now": "Por qué ahora:",
        "checked": "Ya comprobé:",
        "next_step": "Próximo paso:",
        "missing": "Falta preparar: {parts}.",
        "parts": {
            "question": "la pregunta", "why": "por qué ahora", "recommendation": "lo que yo haría",
            "answers": "las respuestas",
        },
        "asks": {"date": "pide un día", "time": "pide una hora", "text": "pide un texto"},
        "waiting_on": "espera a {who}",
        "snoozed_until": "pospuesto hasta {day}",
        "since": "abierto desde {day}, {ago}",
        "since_today": "abierto desde hoy",
        "resolve": "Resolver",
        "verify": "Comprobar",
        "page": "Página",
        "links": "Enlaces:",
        "no_item": "Ningún asunto abierto tiene el código {code}.",
        "only_answers": "Entre {range} no hay más que respuestas: {added} entraron y {removed} salieron.",
        "not_only_answers": "Entre {range} hay algo más que respuestas, en: {pages}.",
        "heads": {
            "due": "Vencidos y hoy", "tomorrow": "Mañana", "week": "Próximos siete días", "later": "Más adelante",
            "undated": "Sin plazo", "others": "Con otras personas", "snoozed": "Pospuestos", "answered": "Respondidos",
            "work": "Trabajo en marcha",
        },
        "due": {
            "none": "sin plazo",
            "overdue": "venció {day}",
            "opens": "abre {opens}, va hasta {day}",
            "until": "hasta {day}",
            "then": "{day}, luego {next}",
            "approximate": "{day} (aproximado)",
            "unreadable": "fecha por revisar: {raw}",
        },
        "needs": {
            "needs_auth": "entrar de nuevo en la cuenta",
            "secret_blocked": "quitar un secreto de acceso del contenido",
            "failed": "leer de nuevo, el último intento falló",
            "blocked": "desbloquear la lectura",
            "due": "leer de nuevo",
            "never": "primera lectura",
        },
        "hidden": "[oculto: parece un secreto de acceso]",
        "error": "ERROR",
        "warning": "AVISO",
        "check_passed": "{items} asuntos y {actions} acciones activas leídos sin errores. Avisos: {warnings}.",
        "check_failed": "{items} asuntos y {actions} acciones activas leídos. Errores: {errors}. Avisos: {warnings}.",
        "messages": {
            "unparsed_item": "esta línea parece un asunto y no se pudo leer: {text}",
            "unparsed_date": "esta fecha no se pudo leer: {text}",
            "doubtful_year": "esta fecha sirve para dos años, así que escribe el año: {text}",
            "unclosed_code": "aquí se abre un bloque de código que no se cierra, y no se leyó nada de lo que sigue",
            "unparsed_closed": "esta fila cerrada no tiene un día legible: {text}",
            "unparsed_card": "esta línea de la tarjeta no se pudo leer: {text}",
            "unparsed_answer": "esta línea debería ser una respuesta o cómo se atendió, y no se pudo leer: {text}",
            "missing_code": "este asunto no tiene código; por ahora se usa el título: {text}",
            "duplicate_code": "otro asunto ya usa el código {text}",
            "weekday_mismatch": "el día de la semana y la fecha no coinciden: {text}",
            "unread_role": "este enlace empieza como Resolver o Verificar y no se lee como tal: {text}",
            "missing_updated_at": "la página no tiene fecha de actualización legible; sus fechas se cuentan desde hoy",
            "missing_list": "esta página de lista está en la configuración y no existe",
            "unreadable_action": "no se pudo leer el encabezado, el tipo o el estado de esta acción",
            "unreadable_list": "no se pudo leer el encabezado de esta página de lista tal como está, y pueden faltar asuntos",
            "invalid_source_id": "page_id de fuente no válido. Use un nombre como source-mail (hasta 121 caracteres)",
            "unreadable_page": "no se pudo leer el encabezado de esta página tal como está",
            "date_mismatch": "la lista dice {list} y la acción dice {action}; vale lo que llega antes: {text}",
            "past_due_action": "la acción sigue activa después de su fecha: {text}",
            "closed_action": "el asunto sigue abierto en la lista y su acción ya está cerrada: {text}",
            "snoozed_due": "el asunto está pospuesto y su fecha llegó: {text}",
            "unhandled_answer": "la respuesta tiene más de dos días y ningún agente la atendió: {text}",
            "lost_answer": "una respuesta que estaba en este asunto abierto ya no está, y nadie la deshizo: {text}",
            "unread_history": "no se pudo leer el historial de esta lista, así que nadie buscó una respuesta que falte",
            "secret_hidden": "parte de este asunto parece un secreto de acceso y se ocultó: {text}",
            "incomplete_soon": "{text} ({due}). Falta preparar: {parts}",
        },
    },
    "pt": {
        "open_none": "Nada espera você.",
        "incomplete_list": "Pode haver pedidos fora da lista.",
        "unread_table_one": "1 linha da tabela não foi lida. Escreva os pedidos como itens de lista.",
        "unread_table_many": "{count} linhas da tabela não foram lidas. Escreva os pedidos como itens de lista.",
        "open_one": "1 item aberto",
        "open_many": "{count} itens abertos",
        "overdue_one": "1 venceu",
        "overdue_many": "{count} venceram",
        "today_one": "1 vence hoje",
        "today_many": "{count} vencem hoje",
        "opening_one": "1 abre hoje",
        "opening_many": "{count} abrem hoje",
        "tomorrow_one": "1 amanhã",
        "tomorrow_many": "{count} amanhã",
        "nothing_soon": "nada vence hoje nem amanhã",
        "left_out": "Fora desta lista: {parts}.",
        "left_due_one": "1 que já venceu ou vence hoje ({codes})",
        "left_due_many": "{count} que já venceram ou vencem hoje ({codes})",
        "later_one": "1 vence mais adiante",
        "later_many": "{count} vencem mais adiante",
        "undated_one": "1 sem prazo",
        "undated_many": "{count} sem prazo",
        "aside": "À parte: {parts}.",
        "others_one": "1 espera outra pessoa",
        "others_many": "{count} esperam outras pessoas",
        "snoozed_one": "1 adiado",
        "snoozed_many": "{count} adiados",
        "snoozed_due": "Adiado, mas já vence: {codes}.",
        "answered_one": "1 respondido",
        "answered_many": "{count} respondidos",
        "to_handle": "Respondidos que esperam um agente: {codes}.",
        "answered_note": "respondido, falta tratar",
        "comes_back": "volta {day}",
        "comes_back_late": "volta {day}, depois do prazo",
        "comes_back_handled": "volta quando um agente tratar",
        "no_authority": "Não autoriza pagar, enviar, apagar nem publicar.",
        "answers_none": "Nenhuma resposta espera um agente.",
        "answers_one": "1 item respondido espera um agente.",
        "answers_many": "{count} itens respondidos esperam um agente.",
        "card_says": "O cartão diz agora:",
        "how_to_handle": "Ao tratar um deles, proponha esta linha abaixo da resposta, que fica como está:",
        "handled_example": "o que foi feito. ({moment}, [prova](…))",
        "date_to_check": "Data a conferir: {codes}.",
        "unread_one": "1 linha não pôde ser lida e pode faltar aqui.",
        "unread_many": "{count} linhas não puderam ser lidas e podem faltar aqui.",
        "unread_rest": "Uma parte de uma lista não pôde ser lida, e aqui podem faltar itens.",
        "work_due": "Trabalho em andamento que já venceu ou vence hoje: {titles}.",
        "content": "Conteúdo lido até {day}.",
        "behind_one": "Falta aqui 1 mudança já aprovada.",
        "behind_many": "Faltam aqui {count} mudanças já aprovadas.",
        "oldest_list": "A lista mais antiga é de {day}, {ago}.",
        "ago_one": "há 1 dia",
        "ago_many": "há {count} dias",
        "written": "(escrito {day})",
        "answer": "Responda pelo código.",
        "i_would": "Eu faria:",
        "answers": "Respostas:",
        "why_now": "Por que agora:",
        "checked": "Já conferi:",
        "next_step": "Próximo passo:",
        "missing": "Falta preparar: {parts}.",
        "parts": {
            "question": "a pergunta", "why": "por que agora", "recommendation": "o que eu faria",
            "answers": "as respostas",
        },
        "asks": {"date": "pede um dia", "time": "pede uma hora", "text": "pede um texto"},
        "waiting_on": "espera {who}",
        "snoozed_until": "adiado até {day}",
        "since": "aberto desde {day}, {ago}",
        "since_today": "aberto desde hoje",
        "resolve": "Resolver",
        "verify": "Conferir",
        "page": "Página",
        "links": "Links:",
        "no_item": "Nenhum item aberto tem o código {code}.",
        "only_answers": "Entre {range} só há respostas: {added} entraram e {removed} saíram.",
        "not_only_answers": "Entre {range} há mais do que respostas, em: {pages}.",
        "heads": {
            "due": "Venceu e hoje", "tomorrow": "Amanhã", "week": "Próximos sete dias", "later": "Mais adiante",
            "undated": "Sem prazo", "others": "Com outras pessoas", "snoozed": "Adiados", "answered": "Respondidos",
            "work": "Trabalho em andamento",
        },
        "due": {
            "none": "sem prazo",
            "overdue": "venceu {day}",
            "opens": "abre {opens}, vai até {day}",
            "until": "até {day}",
            "then": "{day}, depois {next}",
            "approximate": "{day} (aproximado)",
            "unreadable": "data a conferir: {raw}",
        },
        "needs": {
            "needs_auth": "entrar de novo na conta",
            "secret_blocked": "tirar um segredo de acesso do conteúdo",
            "failed": "ler de novo, a última tentativa falhou",
            "blocked": "desbloquear a leitura",
            "due": "ler de novo",
            "never": "primeira leitura",
        },
        "hidden": "[escondido: parece um segredo de acesso]",
        "error": "ERRO",
        "warning": "AVISO",
        "check_passed": "{items} itens e {actions} ações ativas lidos sem erro. Avisos: {warnings}.",
        "check_failed": "{items} itens e {actions} ações ativas lidos. Erros: {errors}. Avisos: {warnings}.",
        "messages": {
            "unparsed_item": "esta linha parece um item e não pôde ser lida: {text}",
            "unparsed_date": "esta data não pôde ser lida: {text}",
            "doubtful_year": "esta data serve para dois anos, então escreva o ano: {text}",
            "unclosed_code": "aqui se abre um bloco de código que não se fecha, e nada depois dele foi lido",
            "unparsed_closed": "esta linha encerrada não tem um dia legível: {text}",
            "unparsed_card": "esta linha do cartão não pôde ser lida: {text}",
            "unparsed_answer": "esta linha devia ser uma resposta ou como ela foi tratada, e não pôde ser lida: {text}",
            "missing_code": "este item não tem código; por enquanto vale o título: {text}",
            "duplicate_code": "outro item já usa o código {text}",
            "weekday_mismatch": "o dia da semana e a data não batem: {text}",
            "unread_role": "este link começa como Resolver ou Verificar e não é lido assim: {text}",
            "missing_updated_at": "a página não tem data de atualização legível; as datas dela contam de hoje",
            "missing_list": "esta página de lista está na configuração e não existe",
            "unreadable_action": "o cabeçalho, o tipo ou o estado desta ação não pôde ser lido",
            "unreadable_list": "o cabeçalho desta página de lista não pôde ser lido como está, e podem faltar itens",
            "invalid_source_id": "page_id de fonte inválido. Use um nome como source-mail (até 121 caracteres)",
            "unreadable_page": "o cabeçalho desta página não pôde ser lido como está",
            "date_mismatch": "a lista diz {list} e a ação diz {action}; vale o que vem antes: {text}",
            "past_due_action": "a ação continua ativa depois da data dela: {text}",
            "closed_action": "o item continua aberto na lista e a ação dele já foi encerrada: {text}",
            "snoozed_due": "o item está adiado e a data dele chegou: {text}",
            "unhandled_answer": "a resposta tem mais de dois dias e nenhum agente tratou: {text}",
            "lost_answer": "uma resposta que estava neste item aberto sumiu, e ninguém desfez: {text}",
            "unread_history": "o histórico desta lista não pôde ser lido, então ninguém procurou uma resposta que tenha sumido",
            "secret_hidden": "parte deste item parece um segredo de acesso e foi escondida: {text}",
            "incomplete_soon": "{text} ({due}). Falta preparar: {parts}",
        },
    },
}


def today_strings(language: str) -> dict[str, Any]:
    return TODAY_STRINGS.get(language, TODAY_STRINGS["en"])


# --- pieces -------------------------------------------------------------------


def _md(text: str) -> str:
    """Plain text that stays plain, on one line, inside Markdown."""
    text = re.sub(r"([\\`*\[\]]|<(?=[A-Za-z/!?])|(?<!\w)_|_(?!\w))", r"\\\1", " ".join(without_controls(text).split()))
    return re.sub(r"^(\d*)([-+#>.)])(?=\s)", r"\1\\\2", text)


def _link(label: str, url: str | None) -> str:
    """A link, or its label alone when the address was hidden."""
    return f"[{_md(label)}]({markdown_href(url)})" if url else _md(label)


def _counted(strings: dict[str, Any], key: str, count: int, **values: str) -> str:
    return strings[f"{key}_one" if count == 1 else f"{key}_many"].format(count=count, **values)


def table_warnings(language: str, path: str, tables: dict[int, int]) -> list[dict[str, Any]]:
    return [{"code": "unread_table", "path": path, "line": line, "severity": "warning", "rows": count,
             "message": _counted(today_strings(language), "unread_table", count)}
            for line, count in tables.items()]


def _codes(codes: list[str]) -> str:
    return ", ".join(f"`{code}`" for code in codes)


class _Writer:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload
        self.language = payload["language"]
        self.strings = today_strings(self.language)
        self.today = dt.date.fromisoformat(payload["today"])
        # The payload lists what waits for the owner first, already in order.
        self.waiting = payload["items"][: payload["counts"]["open"]]

    def day(self, iso: str, *, relative: bool = True) -> str:
        return day_label(dt.date.fromisoformat(iso), self.today, self.language, form="until", relative=relative)

    def moment(self, iso: str) -> str:
        time = dt.time.fromisoformat(iso[11:]) if len(iso) > 10 else None
        return moment_label(Moment(dt.date.fromisoformat(iso[:10]), time), self.today, self.language)

    def ago(self, iso: str) -> str:
        return _counted(self.strings, "ago", max(0, (self.today - dt.date.fromisoformat(iso)).days))

    def dated(self, text: str, written_at: str | None) -> str:
        """Markdown that says when it was written, if it has a word such as ``tomorrow``."""
        if not text or not written_at or written_at == self.payload["today"] or not ages(text):
            return text
        day = day_label(dt.date.fromisoformat(written_at), self.today, self.language, form="on")
        return f"{text} {self.strings['written'].format(day=day)}"

    def lead(self, item: dict[str, Any]) -> tuple[str, str]:
        """What names the item, and what goes below it.

        The question of an appointment is often about how it went. Until its hour
        the title leads, with the question below; after that the question is enough.
        """
        due = item["due"]
        ahead = due["time"] and f"{due['date']}T{due['time']}" > self.payload["now"][:16]
        if ahead and item["title"] != item["question"]:
            return item["title"], item["question"]
        return item["question"], ""

    def due(self, item: dict[str, Any]) -> str:
        """The label of the date, with the second date and the mark of a guess."""
        due, words = item["due"], self.strings["due"]
        label = due["label"]
        chosen = (due["date"] or "", due["time"] or "24:00")
        ahead = [other for other in due["dates"] if (other[:10], other[11:] or "24:00") > chosen]
        if ahead:
            label = words["then"].format(day=label, next=self.moment(ahead[0]))
        return _md(words["approximate"].format(day=label) if due["approximate"] else label)

    def handles(self, item: dict[str, Any]) -> str:
        """Where to resolve it, where to verify it and the code to answer with."""
        parts = []
        for link in (item["resolve"], item["verify"]):
            if link and link["url"]:
                parts.append(_link(link["label"], link["url"]))
            elif link and link.get("text"):
                parts.append(f"{_md(link['label'])}: {_md(link['text'])}")
        if not any(link and link["url"] for link in (item["resolve"], item["verify"])):
            parts.append(_link(self.strings["page"], item["page"]["url"]))
        return " · ".join([*parts, f"`{item['code']}`"])

    def tables(self) -> list[str]:
        return [f"{_md(row['path'])}:{row['line']} · {row['message']}" for row in self.payload["warnings"]
                if row["code"] == "unread_table"]

    def headline(self) -> str:
        counts = self.payload["counts"]
        day = f"**{self.payload['today_label']}.**"
        if not counts["open"]:
            return f"{day} {self.strings['incomplete_list' if self.tables() else 'open_none']}"
        parts = [
            _counted(self.strings, key, counts[name])
            for key, name in (
                ("overdue", "overdue"), ("today", "due_today"), ("opening", "opens_today"), ("tomorrow", "due_tomorrow"),
            )
            if counts[name]
        ]
        soon = ", ".join(parts) or self.strings["incomplete_list" if self.tables() else "nothing_soon"].rstrip(".")
        return f"{day} {_counted(self.strings, 'open', counts['open'])}: {soon}."

    def left_out(self) -> str:
        rest = self.waiting[len(self.payload["front"]):]
        due = self.payload["left_out_due"]
        others = [item for item in rest if item["code"] not in due]
        parts = [_counted(self.strings, "left_due", len(due), codes=_codes(due))] if due else []
        for key, buckets in (
            ("opening", ("today",)), ("tomorrow", ("tomorrow",)), ("later", ("week", "later")), ("undated", ("undated",)),
        ):
            count = sum(item["due"]["bucket"] in buckets for item in others)
            if count:
                parts.append(_counted(self.strings, key, count))
        return self.strings["left_out"].format(parts=", ".join(parts)) if parts else ""

    def closing(self, *, short: bool) -> str:
        """What is not above, how old the content is and how to answer."""
        strings, payload, counts = self.strings, self.payload, self.payload["counts"]
        said = [self.left_out()] if short else []
        # On the day to chase somebody, the item is above and still waits on them.
        above = {item["code"] for item in self.waiting}
        others = sum(code not in above for code in payload["with_others"])
        aside = [
            _counted(strings, key, count)
            for key, count in (("others", others), ("snoozed", counts["snoozed"]), ("answered", counts["answered"]))
            if count
        ]
        if short and aside:
            said.append(strings["aside"].format(parts=", ".join(aside)))
        snoozed_due = [
            item["code"] for item in payload["items"]
            if (item["code"] in payload["snoozed"] or item["after_due"]) and (item["due"]["date"] or "9999") <= payload["today"]
        ]
        if snoozed_due:
            said.append(strings["snoozed_due"].format(codes=_codes(snoozed_due)))
        if payload["to_handle"]:
            said.append(strings["to_handle"].format(codes=_codes(payload["to_handle"])))
        work_due = [row for row in payload["work"] if (row["due"] or "9999") < f"{payload['today']}T24"]
        if short and work_due:
            said.append(strings["work_due"].format(titles=" · ".join(_link(row["title"], row["url"]) for row in work_due)))
        to_check = [item["code"] for item in payload["items"] if item["due"]["unreadable"]]
        if to_check:
            said.append(strings["date_to_check"].format(codes=_codes(to_check)))
        said.append(self.unread()[0])
        newest, oldest = payload["content"]["newest"], payload["content"]["oldest_list"]
        old = oldest and oldest != payload["today"]
        if newest and not (old and newest == oldest):
            said.append(strings["content"].format(day=self.day(newest, relative=False)))
        if old:
            said.append(strings["oldest_list"].format(
                day=day_label(dt.date.fromisoformat(oldest), self.today, self.language, relative=False),
                ago=self.ago(oldest),
            ))
        if payload["content"]["behind"]:
            said.append(_counted(strings, "behind", payload["content"]["behind"]))
        if counts["open"]:
            said.append(strings["answer"])
        return " ".join(part for part in said if part)

    def unread(self) -> tuple[str, list[str]]:
        """What could not be read and may hide a request or an answer, and the places where it is."""
        lines, rest = (
            [f"{row['path']}:{row['line']}" for row in self.payload["warnings"] if row["code"] in codes]
            for codes in (("unparsed_item", "unparsed_answer", "missing_list"), ("unclosed_code", "unreadable_list"))
        )
        said = [_counted(self.strings, "unread", len(lines))] if lines else []
        return " ".join([*said, *self.tables(), *([self.strings["unread_rest"]] if rest else [])]), lines + rest

    def notes(self, item: dict[str, Any]) -> list[str]:
        """Who has to act, until when it was put aside and whether an answer was handled."""
        notes = []
        if item["code"] in self.payload["with_others"] and item["waiting_on"]:
            notes.append(_md(self.strings["waiting_on"].format(who=item["waiting_on"])))
        if item["code"] in self.payload["snoozed"]:
            notes.append(self.strings["snoozed_until"].format(day=self.day(item["snoozed_until"])))
        if item["code"] in self.payload["to_handle"]:
            notes.append(self.strings["answered_note"])
        if item["comes_back"]:
            back = self.strings["comes_back_late" if item["after_due"] else "comes_back"]
            notes.append(back.format(day=self.day(item["comes_back"])))
        elif item["code"] in self.payload["answered"]:
            notes.append(self.strings["comes_back_handled"])
        return notes

    def proved(self, text: str, row: dict[str, Any]) -> str:
        """A text with the moment and the links that go with it."""
        proof = [self.moment(row["at"])] if row["at"] else []
        proof.extend(_link(link["label"], link["url"]) for link in row["links"])
        return text + (f" ({', '.join(proof)})" if proof else "")

    def record(self, row: dict[str, Any]) -> str:
        """An answer of the owner, or how an agent handled it."""
        answered, handled, _place = ANSWER_WORDS[self.language]
        if row["kind"] == "handled":
            return self.proved(f"**{handled}:** {_md(row['text'])}", row)
        said = [
            f"{_md(row['label'])}." if row["label"] else "",
            self.day(row["day"], relative=False) if row["day"] else "",
            hour_label(dt.time.fromisoformat(row["time"]), self.language) if row["time"] else "",
            f"«{_md(row['text'].replace(chr(10), ' ↵ '))}»" if row["text"] else "",
        ]
        return self.proved(f"**{answered}:** {' '.join(part for part in said if part)}", row)


# --- outputs ------------------------------------------------------------------


def render_list(payload: dict[str, Any]) -> str:
    """The short list: what comes first, ready to paste in a conversation."""
    writer = _Writer(payload)
    strings = writer.strings
    blocks = []
    for number, item in enumerate(writer.waiting[: len(payload["front"])], 1):
        marker, (lead, question) = f"{number}. ", writer.lead(item)
        lines = [f"{marker}**{_md(lead)}** · " + " · ".join([writer.due(item), *writer.notes(item)])]
        if question:
            lines.append(_md(question))
        if item["history"]:
            lines.append(writer.record(item["history"][-1]))
        if item["why"]:
            lines.append(writer.dated(_md(item["why"]), item["written_at"]))
        said = []
        if item["recommendation"]:
            said.append(f"**{strings['i_would']}** {_md(item['recommendation'])}")
        if item["answers"]:
            said.append(f"**{strings['answers']}** {' · '.join(_md(answer['label']) for answer in item['answers'])}")
        if said:
            lines.append(" ".join(said))
        lines.append(writer.handles(item))
        # Two spaces at the end keep each part on its own line in any Markdown reader.
        blocks.append(f"  \n{' ' * len(marker)}".join(lines))
    return "\n\n".join(part for part in (writer.headline(), "\n".join(blocks), writer.closing(short=True)) if part) + "\n"


def render_all(payload: dict[str, Any]) -> str:
    """Everything open, one line each, by date."""
    writer = _Writer(payload)
    heads = writer.strings["heads"]
    shown = {item["code"] for item in writer.waiting}
    groups: list[tuple[str, list[dict[str, Any]]]] = [
        (name, [item for item in writer.waiting if item["due"]["bucket"] in buckets])
        for name, buckets in (
            ("due", ("overdue", "today")), ("tomorrow", ("tomorrow",)), ("week", ("week",)), ("later", ("later",)),
            ("undated", ("undated",)),
        )
    ]
    for name, key in (("others", "with_others"), ("snoozed", "snoozed"), ("answered", "answered")):
        groups.append((name, [item for item in payload["items"] if item["code"] in payload[key] and item["code"] not in shown]))
    parts = [writer.headline()]
    for name, items in groups:
        if items:
            lines = [
                f"- **{_md(item['title'])}** · {' · '.join([writer.due(item), *writer.notes(item), writer.handles(item)])}"
                for item in items
            ]
            parts.append(f"### {heads[name]} ({len(items)})\n\n" + "\n".join(lines))
    if payload["work"]:
        lines = [
            f"- {_link(row['title'], row['url'])}"
            + (f" · {writer.dated(row['next_action'], row['updated_at'])}" if row["next_action"] else "")
            for row in payload["work"]
        ]
        parts.append(f"### {heads['work']} ({len(lines)})\n\n" + "\n".join(lines))
    return "\n\n".join([*parts, writer.closing(short=False)]).rstrip() + "\n"


def render_item(payload: dict[str, Any], code: str) -> str | None:
    """One item in full, by its code or by the ``page_id`` of its action, or ``None`` when no open item has it."""
    writer = _Writer(payload)
    strings = writer.strings
    named = [row for row in payload["items"] if code in (row["code"], (row["action"] or {}).get("page_id"))]
    item = min(named, key=lambda row: row["code"] != code, default=None)
    if item is None:
        return None
    notes = [writer.due(item), *writer.notes(item)]
    if item["since"]:
        notes.append(
            strings["since"].format(day=writer.day(item["since"], relative=False), ago=writer.ago(item["since"]))
            if item["days_open"] else strings["since_today"]
        )
    lead, question = writer.lead(item)
    parts = [f"**{_md(lead)}**  \n{' · '.join(notes)}", *([_md(question)] if question else [])]
    if item["history"]:
        parts.append("\n".join(f"- {writer.record(row)}" for row in item["history"]))
    prepared = "why" not in item["missing"]
    if prepared:
        parts.append(f"**{strings['why_now']}** {writer.dated(_md(item['why']), item['written_at'])}")
    if item["checked"]:
        rows = [f"- {writer.proved(_md(row['text']), row)}" for row in item["checked"]]
        parts.append(f"**{strings['checked']}**\n\n" + "\n".join(rows))
    if item["recommendation"]:
        parts.append(f"**{strings['i_would']}** {_md(item['recommendation'])}")
    if item["answers"]:
        rows = []
        for answer in item["answers"]:
            asks = f"({strings['asks'][answer['asks']]})" if answer["asks"] else ""
            rows.append("- " + " ".join(part for part in (f"**{_md(answer['label'])}.**", _md(answer["effect"]), asks) if part))
        parts.append(f"**{strings['answers']}**\n\n" + "\n".join(rows))
    if item["text"] and not (prepared and plain_text(item["text"]) == item["why"]):
        parts.append(writer.dated(item["text"], item["written_at"]))
    if item["action"] and item["action"]["next_action"] and item["action"]["next_action"] not in item["text"]:
        parts.append(f"**{strings['next_step']}** {item['action']['next_action']}")
    if item["missing"]:
        parts.append(strings["missing"].format(parts=", ".join(strings["parts"][name] for name in item["missing"])))
    elsewhere = [_link(link["label"], link["url"]) for link in item["links"] if (link["url"] or "") not in item["text"]]
    if elsewhere:
        parts.append(f"{strings['links']} " + " · ".join(elsewhere))
    handles, page = writer.handles(item), item["page"]["url"]
    shown = f"({markdown_href(page)})" in handles
    parts.append(handles if shown else f"{handles} · {_link(strings['page'], page)}")
    return "\n\n".join(parts) + "\n"


def render_answers(payload: dict[str, Any]) -> str:
    """The answers that wait for an agent, each with what the card says now about that choice."""
    writer = _Writer(payload)
    strings = writer.strings
    count = len(payload["to_handle"])
    said = _counted(strings, "answers", count) if count else strings["answers_none"]
    unread, places = writer.unread()
    parts = [" ".join(part for part in (f"**{strings['no_authority']}**", said, unread, _codes(places)) if part)]
    for number, item in enumerate((item for item in payload["items"] if item["code"] in payload["to_handle"]), 1):
        pending = [row for row in item["history"] if row["pending"]]
        effects = {answer["label"]: answer["effect"] for answer in item["answers"]}
        lines = [f"{number}. **{_md(item['title'])}** · {writer.due(item)}"]
        lines += [_md(item["question"])] if item["question"] != item["title"] else []
        for row in pending:
            lines.append(writer.record(row))
            lines += [f"**{strings['card_says']}** {_md(effects[row['label']])}"] if effects.get(row["label"]) else []
        page = _link(strings["page"], item["page"]["url"])
        handles = writer.handles(item)
        lines.append(handles if page in handles else f"{handles} · {page}")
        parts.append(f"  \n{' ' * len(f'{number}. ')}".join(lines))
    if count:
        _answered, handled, _place = ANSWER_WORDS[writer.language]
        now = dt.datetime.fromisoformat(payload["now"])
        example = strings["handled_example"].format(moment=written_moment(now, writer.language))
        parts.append(f"{strings['how_to_handle']}\n\n`- **{handled}:** {example}`")
    return "\n\n".join(parts) + "\n"


def render_check(payload: dict[str, Any]) -> tuple[str, bool]:
    """Reading errors and what is still to prepare, one line each, and whether it passed."""
    writer = _Writer(payload)
    strings = writer.strings
    rows = list(payload["warnings"])
    for item in writer.waiting:
        due = item["due"]
        day = min(filter(None, (due["date"], due["opens"] if (due["opens"] or "") >= payload["today"] else None)), default=None)
        if item["complete"] or day is None or (dt.date.fromisoformat(day) - writer.today).days > PREPARE_WITHIN_DAYS:
            continue
        rows.append({
            "code": "incomplete_soon", "path": item["page"]["path"], "line": item["page"]["line"], "severity": "warning",
            "message": strings["messages"]["incomplete_soon"].format(
                due=writer.due(item), parts=", ".join(strings["parts"][name] for name in item["missing"]), text=item["title"],
            ),
        })
    errors = sum(row["severity"] == "error" for row in rows)
    lines = [f"{strings[row['severity']]} {row['path']}:{row['line']}: {row['message']}" for row in rows]
    actions = {row["action"]["path"] for row in payload["items"] if row["action"]}
    lines.append(strings["check_failed" if errors else "check_passed"].format(
        items=len(payload["items"]), actions=len(actions) + len(payload["work"]), errors=errors, warnings=len(rows) - errors,
    ))
    return "\n".join(lines) + "\n", not errors
