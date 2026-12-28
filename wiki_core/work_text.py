"""Write the ``work.v1`` payload as a short Markdown answer, and keep its texts in each language."""

from __future__ import annotations

import datetime as dt
from typing import Any

from wiki_core.today_dates import Moment, day_label, hour_label, long_day_label, moment_label
from wiki_core.today_text import _link as link_text, _md as plain

NEEDS_SHOWN = 8
TASKS_SHOWN = 4  # of each project
READY_SHOWN = 6
NEXT_SHOWN = 3
QUIET_SHOWN = 20

WORK_STRINGS: dict[str, dict[str, Any]] = {
    "en": {
        "hidden": "(hidden: it has an access key)",
        "you": "your answer",
        "another_task": "another task: {title}",
        "queue": "its place in the queue",
        "command": "a command",
        "machine": "A command on this computer",
        "command_named": "a command: {title}",
        "asks_permission": "An agent asks for permission to go on",
        "asks_something": "An agent needs something from you to go on",
        "more_questions_one": "And 1 more question there",
        "more_questions_many": "And {count} more questions there",
        "answered_one": "You answered 1 question",
        "answered_many": "You answered {count} questions",
        "attachment": "(an attachment)",
        # How the lines begin that an agent leaves at the end of an answer. The wiki may choose others.
        "ready_line": "For you:",
        "needs_line": "I need you to:",
        "readers": {"wiki": "the wiki", "proposals": "the proposals on GitHub", "agents": "the conversations of the agents"},
        "reasons": {
            "off": "it is off in the configuration of the wiki",
            "on_its_way": "it is being read now",
            "failed": "the reading failed ({error})",
            "wiki_failed": "the pages could not be read ({error}). Run the check of the wiki",
            "wiki_broken_one": "one page has something that could not be read. `wiki today --check` says which",
            "wiki_broken_many": "{count} places in the pages could not be read. `wiki today --check` says which",
            "agents_off": "the configuration of the wiki does not say which program has them",
            "agents_absent": "the program of the agents has no conversations on this computer",
            "agents_version": "I do not know how to read this version of the program of the agents",
            "agents_slow": "it took too long, because the computer is busy. Try again",
            "agents_failed": "the file of the conversations could not be read now",
            "agents_links": "conversation links could not be read",
            "agents_partial_timeout": "partial reading, T3 Code timed out",
            "agents_words": "the tasks were read, and some of the messages were not",
            "agents_spent": "everything but how much each project spent today",
            "proposals_nowhere": "the wiki does not come from GitHub, and no repository is in the configuration",
            "proposals_absent": "the GitHub command, `gh`, was not found on this computer",
            "proposals_login": "the GitHub command has no account here. `gh auth login` starts it",
            "proposals_slow": "GitHub took too long to answer",
            "proposals_failed": "GitHub did not give an answer that could be read",
            "proposals_missing": "GitHub did not show: {names}",
            "proposals_cut": "only the {count} that changed last were read in: {names}",
        },
        "heading": "{day}, {hour}: what is happening",
        "needs_you": "Waiting for you: {count}",
        "needs_you_blocking": "Waiting for you: {count}, and work is stopped for {blocking}",
        "more_needs_one": "and 1 more in the list of the day",
        "more_needs_many": "and {count} more in the list of the day",
        "needs_nothing": "Nothing waits for you.",
        "needs_unknown": "Nothing waits for you in what could be read.",
        "under_way": "Being done",
        "nothing_under_way": "No agent is working.",
        "under_way_unknown": "Whether an agent is working could not be read.",
        "counts": {
            "working": "{count} working", "waiting": "{count} waiting", "delivered": "{count} delivered, to be checked",
            "stuck": "{count} stopped", "failed": "{count} failed",
        },
        "project_waits": "it waits for you",
        "project_stuck": "it stopped",
        "project_alone": "at work",
        "more_tasks_one": "and 1 more task",
        "more_tasks_many": "and {count} more tasks",
        "since": "since {moment}",
        "waits_for": "waits for {what}",
        "quiet": "With nothing going on: {names}.",
        "in_the_wiki": "In progress in the wiki, by its own pages: {names}.",
        "stopped": "Stopped",
        "no_sign": "no sign since {moment}",
        "no_sign_ever": "no sign at all",
        "failed_at": "failed, {moment}",
        "ready": "Ready today: {count}",
        "ready_nothing": "Nothing is ready yet today.",
        "ready_unknown": "Nothing is ready today in what could be read.",
        "more_ready_one": "and 1 more",
        "more_ready_many": "and {count} more",
        "next": "What comes next",
        "depends_on": "depends on {what}",
        "unread": "I could not read",
        "partly": "I read only in part",
    },
    "es": {
        "hidden": "(oculto: tiene una clave de acceso)",
        "you": "tu respuesta",
        "another_task": "otra tarea: {title}",
        "queue": "su turno en la cola",
        "command": "un comando",
        "machine": "Un comando en este equipo",
        "command_named": "un comando: {title}",
        "asks_permission": "Un agente pide permiso para seguir",
        "asks_something": "Un agente necesita algo de ti para seguir",
        "more_questions_one": "Y 1 pregunta más allí",
        "more_questions_many": "Y {count} preguntas más allí",
        "answered_one": "Respondiste 1 pregunta",
        "answered_many": "Respondiste {count} preguntas",
        "attachment": "(un adjunto)",
        "ready_line": "Para ti:",
        "needs_line": "Necesito de ti:",
        "readers": {"wiki": "la wiki", "proposals": "las propuestas en GitHub", "agents": "las conversaciones de los agentes"},
        "reasons": {
            "off": "está apagado en la configuración de la wiki",
            "on_its_way": "se está leyendo ahora",
            "failed": "la lectura falló ({error})",
            "wiki_failed": "no se pudieron leer las páginas ({error}). Pasa la revisión de la wiki",
            "wiki_broken_one": "una página tiene algo que no se pudo leer. `wiki today --check` dice cuál",
            "wiki_broken_many": "{count} puntos de las páginas no se pudieron leer. `wiki today --check` dice cuáles",
            "agents_off": "la configuración de la wiki no dice qué programa las tiene",
            "agents_absent": "el programa de los agentes no tiene conversaciones en este ordenador",
            "agents_version": "no sé leer esta versión del programa de los agentes",
            "agents_slow": "tardó demasiado, porque el ordenador está ocupado. Prueba otra vez",
            "agents_failed": "el archivo de las conversaciones no se pudo leer ahora",
            "agents_links": "no se pudieron leer los enlaces de las conversaciones",
            "agents_partial_timeout": "lectura parcial, se agotó el tiempo de T3 Code",
            "agents_words": "se leyeron las tareas, y algunos mensajes no",
            "agents_spent": "faltó cuánto gastó hoy cada proyecto",
            "proposals_nowhere": "la wiki no viene de GitHub y no hay repositorios en la configuración",
            "proposals_absent": "no se encontró el comando de GitHub, `gh`, en este ordenador",
            "proposals_login": "el comando de GitHub no tiene cuenta aquí. `gh auth login` la inicia",
            "proposals_slow": "GitHub tardó demasiado en responder",
            "proposals_failed": "GitHub no dio una respuesta que se pudiera leer",
            "proposals_missing": "GitHub no mostró: {names}",
            "proposals_cut": "solo se leyeron las {count} que cambiaron al final en: {names}",
        },
        "heading": "{day}, {hour}: qué está pasando",
        "needs_you": "Te espera a ti: {count}",
        "needs_you_blocking": "Te espera a ti: {count}, y hay trabajo parado por {blocking}",
        "more_needs_one": "y 1 más en la lista del día",
        "more_needs_many": "y {count} más en la lista del día",
        "needs_nothing": "Nada te espera.",
        "needs_unknown": "Nada te espera en lo que se pudo leer.",
        "under_way": "En marcha",
        "nothing_under_way": "Ningún agente está trabajando.",
        "under_way_unknown": "No se pudo leer si algún agente está trabajando.",
        "counts": {
            "working": "{count} trabajando", "waiting": "{count} esperando", "delivered": "{count} por revisar, ya con entrega",
            "stuck": "{count} sin moverse", "failed": "{count} con fallo",
        },
        "project_waits": "te espera a ti",
        "project_stuck": "se paró",
        "project_alone": "trabajando",
        "more_tasks_one": "y 1 tarea más",
        "more_tasks_many": "y {count} tareas más",
        "since": "desde {moment}",
        "waits_for": "espera {what}",
        "quiet": "Sin nada en marcha: {names}.",
        "in_the_wiki": "En curso en la wiki, según sus páginas: {names}.",
        "stopped": "Se paró",
        "no_sign": "sin señal desde {moment}",
        "no_sign_ever": "sin ninguna señal",
        "failed_at": "falló, {moment}",
        "ready": "Listo hoy: {count}",
        "ready_nothing": "Hoy todavía no hay nada listo.",
        "ready_unknown": "Hoy no hay nada listo en lo que se pudo leer.",
        "more_ready_one": "y 1 más",
        "more_ready_many": "y {count} más",
        "next": "Lo que viene después",
        "depends_on": "depende de {what}",
        "unread": "No pude leer",
        "partly": "Leí solo una parte",
    },
    "pt": {
        "hidden": "(oculto: tem uma chave de acesso)",
        "you": "sua resposta",
        "another_task": "outra tarefa: {title}",
        "queue": "a vez na fila",
        "command": "um comando",
        "machine": "Um comando neste computador",
        "command_named": "um comando: {title}",
        "asks_permission": "Um agente pede permissão para continuar",
        "asks_something": "Um agente precisa de algo seu para continuar",
        "more_questions_one": "E mais 1 pergunta lá",
        "more_questions_many": "E mais {count} perguntas lá",
        "answered_one": "Você respondeu a 1 pergunta",
        "answered_many": "Você respondeu a {count} perguntas",
        "attachment": "(um anexo)",
        "ready_line": "Para você:",
        "needs_line": "Preciso de você:",
        "readers": {"wiki": "a wiki", "proposals": "as propostas no GitHub", "agents": "as conversas dos agentes"},
        "reasons": {
            "off": "está desligado na configuração da wiki",
            "on_its_way": "está sendo lido agora",
            "failed": "a leitura falhou ({error})",
            "wiki_failed": "as páginas não puderam ser lidas ({error}). Rode a verificação da wiki",
            "wiki_broken_one": "uma página tem algo que não deu para ler. `wiki today --check` diz qual",
            "wiki_broken_many": "{count} pontos das páginas não puderam ser lidos. `wiki today --check` diz quais",
            "agents_off": "a configuração da wiki não diz em que programa elas estão",
            "agents_absent": "o programa dos agentes não tem conversas neste computador",
            "agents_version": "não sei ler esta versão do programa dos agentes",
            "agents_slow": "demorou demais, porque o computador está ocupado. Tente de novo",
            "agents_failed": "o arquivo das conversas não pôde ser lido agora",
            "agents_links": "não foi possível ler os links das conversas",
            "agents_partial_timeout": "leitura parcial, o tempo do T3 Code acabou",
            "agents_words": "as tarefas foram lidas, e parte das mensagens não",
            "agents_spent": "faltou quanto cada projeto gastou hoje",
            "proposals_nowhere": "a wiki não vem do GitHub e não há repositório na configuração",
            "proposals_absent": "o comando do GitHub, `gh`, não foi encontrado neste computador",
            "proposals_login": "o comando do GitHub está sem conta aqui. `gh auth login` entra",
            "proposals_slow": "o GitHub demorou demais para responder",
            "proposals_failed": "o GitHub não deu uma resposta que desse para ler",
            "proposals_missing": "o GitHub não mostrou: {names}",
            "proposals_cut": "só foram lidas as {count} que mudaram por último em: {names}",
        },
        "heading": "{day}, {hour}: o que está acontecendo",
        "needs_you": "Espera você: {count}",
        "needs_you_blocking": "Espera você: {count}, e há trabalho parado por {blocking}",
        "more_needs_one": "e mais 1 na lista do dia",
        "more_needs_many": "e mais {count} na lista do dia",
        "needs_nothing": "Nada espera você.",
        "needs_unknown": "Nada espera você no que deu para ler.",
        "under_way": "Sendo feito",
        "nothing_under_way": "Nenhum agente está trabalhando.",
        "under_way_unknown": "Não deu para ler se algum agente está trabalhando.",
        "counts": {
            "working": "{count} trabalhando", "waiting": "{count} esperando", "delivered": "{count} por conferir, já com entrega",
            "stuck": "{count} sem sinal", "failed": "{count} com falha",
        },
        "project_waits": "espera você",
        "project_stuck": "parou",
        "project_alone": "trabalhando",
        "more_tasks_one": "e mais 1 tarefa",
        "more_tasks_many": "e mais {count} tarefas",
        "since": "desde {moment}",
        "waits_for": "espera {what}",
        "quiet": "Sem nada em andamento: {names}.",
        "in_the_wiki": "Em andamento na wiki, pelas páginas dela: {names}.",
        "stopped": "O que parou",
        "no_sign": "sem sinal desde {moment}",
        "no_sign_ever": "sem nenhum sinal",
        "failed_at": "falhou, {moment}",
        "ready": "Pronto hoje: {count}",
        "ready_nothing": "Ainda não há nada pronto hoje.",
        "ready_unknown": "Nada ficou pronto hoje no que deu para ler.",
        "more_ready_one": "e mais 1",
        "more_ready_many": "e mais {count}",
        "next": "O que vem depois",
        "depends_on": "depende de {what}",
        "unread": "Não consegui ler",
        "partly": "Li só em parte",
    },
}


def work_strings(language: str) -> dict[str, Any]:
    return WORK_STRINGS.get(language, WORK_STRINGS["en"])


class _Writer:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload, self.language = payload, payload["language"]
        self.strings = work_strings(self.language)
        self.now = dt.datetime.fromisoformat(payload["read_at"])
        self.readers = {row["id"]: row["state"] for row in payload["readers"]}
        self.titles = {row["id"]: row["title"] for row in payload["projects"]}
        self.lines: list[str] = []

    def was_read(self, *readers: str) -> bool:
        return all(self.readers[reader] == "ok" for reader in readers)

    def counted(self, key: str, count: int) -> str:
        return self.strings[f"{key}_one" if count == 1 else f"{key}_many"].format(count=count)

    def first(self, rows: list[str], limit: int) -> list[str]:
        """The first rows, and how many more there are."""
        return rows if len(rows) <= limit else [*rows[:limit], self.counted("more_ready", len(rows) - limit)]

    def moment(self, iso: str) -> str:
        """The hour, for something of today; the day before it, for the rest."""
        at = dt.datetime.fromisoformat(iso)
        if len(iso) == 10:
            return day_label(at.date(), self.now.date(), self.language)
        if at.date() == self.now.date():
            return hour_label(at.time(), self.language)
        return moment_label(Moment(at.date(), at.time()), self.now.date(), self.language)

    def since(self, iso: str | None) -> str:
        return self.strings["since"].format(moment=self.moment(iso)) if iso else ""

    def section(self, title: str, rows: list[str]) -> None:
        self.lines += ["", f"**{title}**", "", *rows]

    # -- the parts ---------------------------------------------------------------

    def needs_you(self) -> None:
        rows = self.payload["needs_you"]
        if not rows:
            self.lines += ["", self.strings["needs_nothing" if self.was_read("wiki", "agents") else "needs_unknown"]]
            return
        blocking = self.payload["needs_you_counts"]["blocking"]
        shown = rows[:max(NEEDS_SHOWN, blocking)]
        lines = [_row(link_text(row["question"], row["link"]), row["due"] or self.since(row["since"]),
                      plain(self.titles.get(row["project"] or "", row["blocks"] or ""))) for row in shown]
        if len(rows) > len(shown):
            lines.append(f"- {self.counted('more_needs', len(rows) - len(shown))}")
        self.section(self.strings["needs_you_blocking" if blocking else "needs_you"].format(count=len(rows), blocking=blocking), lines)

    def under_way(self) -> None:
        moving = [row for row in self.payload["projects"] if row["state"] != "quiet"]
        rows = [line for project in moving for line in self.project(project)]
        if rows:
            self.section(self.strings["under_way"], rows)
        else:
            self.lines += ["", self.strings["nothing_under_way" if self.was_read("agents") else "under_way_unknown"]]
        if quiet := [plain(row["title"]) for row in self.payload["projects"] if row["state"] == "quiet"]:
            self.lines += ["", self.strings["quiet"].format(names=", ".join(self.first(quiet, QUIET_SHOWN)))]
        if written := self.payload["under_way"]:
            names = self.first([link_text(row["title"], row["link"]) for row in written], NEXT_SHOWN)
            self.lines += ["", self.strings["in_the_wiki"].format(names=", ".join(names))]

    def project(self, project: dict[str, Any]) -> list[str]:
        words, tasks = self.strings["counts"], project["tasks"]
        counts = [words[state].format(count=count) for state in words if (count := sum(task["state"] == state for task in tasks))]
        if project["state"] == "needs_you":
            counts.insert(0, self.strings["project_waits"])
        elif not counts:
            counts = [self.strings["project_stuck" if project["state"] == "stuck" else "project_alone"]]
        rows = [f"- **{link_text(project['title'], project['link'])}**: {', '.join(counts)}"]
        open_tasks = [task for task in tasks if task["state"] in ("working", "waiting", "delivered")]
        for task in open_tasks[:TASKS_SHOWN]:
            waits = self.strings["waits_for"].format(what=plain(task["waiting_for"])) if task["waiting_for"] else ""
            rows.append("  " + _row(link_text(task["title"], task["link"]), self.since(task["since"]), waits))
        if len(open_tasks) > TASKS_SHOWN:
            rows.append(f"  - {self.counted('more_tasks', len(open_tasks) - TASKS_SHOWN)}")
        return rows

    def stopped(self) -> None:
        rows = []
        for project in self.payload["projects"]:
            for task in project["tasks"]:
                if task["state"] == "stuck":
                    sign = task["last_sign_at"]
                    what = self.strings["no_sign"].format(moment=self.moment(sign)) if sign else self.strings["no_sign_ever"]
                elif task["state"] == "failed":
                    what = self.strings["failed_at"].format(moment=self.moment(task["ended_at"]))
                else:
                    continue
                rows.append(_row(link_text(task["title"], task["link"]), what, plain(project["title"])))
        if rows:
            self.section(self.strings["stopped"], rows)

    def ready(self) -> None:
        rows = self.payload["done_today"]
        if not rows:
            self.lines += ["", self.strings["ready_nothing" if self.was_read("wiki", "proposals", "agents") else "ready_unknown"]]
            return
        # What reached the wiki or the approved branch says more than the end of a task.
        shown = sorted(rows, key=lambda row: row["kind"] == "task")[:READY_SHOWN]
        lines = [_row(link_text(row["title"], row["link"]), self.moment(row["at"]) if row["at"] and len(row["at"]) > 10 else "",
                      plain(self.titles.get(row["project"] or "", ""))) for row in shown]
        if len(rows) > len(shown):
            lines.append(f"- {self.counted('more_ready', len(rows) - len(shown))}")
        self.section(self.strings["ready"].format(count=len(rows)), lines)

    def next(self) -> None:
        rows = [_row(link_text(row["title"], row["link"]), self.moment(row["due"]) if row["due"] else "",
                     self.strings["depends_on"].format(what=plain(row["depends_on"])) if row["depends_on"] else "")
                for row in self.payload["next"][:NEXT_SHOWN]]
        if (more := len(self.payload["next"]) - NEXT_SHOWN) > 0:
            rows.append(f"- {self.counted('more_ready', more)}")
        if rows:
            self.section(self.strings["next"], rows)

    def unread(self) -> None:
        for state, title in (("unread", "unread"), ("partial", "partly")):
            rows = [f"- {self.strings['readers'][row['id']]}, {hour_label(dt.datetime.fromisoformat(row['read_at']).time(), self.language)}: {row['reason']}."
                    for row in self.payload["readers"]
                    # A part that is off by choice is not missed, except for the agents, which are most of the answer.
                    if row["state"] == state or state == "unread" and row["state"] == "off" and row["id"] == "agents"]
            if rows:
                self.section(self.strings[title], rows)


def _row(*parts: str) -> str:
    return f"- {', '.join(part for part in parts if part)}"


def render_work(payload: dict[str, Any]) -> str:
    """What waits for the person, what is being done, what stopped, what is ready and what comes next."""
    writer = _Writer(payload)
    heading = writer.strings["heading"].format(day=long_day_label(writer.now.date(), writer.language), hour=hour_label(writer.now.time(), writer.language))
    writer.lines.append(f"**{heading}**")
    for part in (writer.needs_you, writer.under_way, writer.stopped, writer.ready, writer.next, writer.unread):
        part()
    return "\n".join(writer.lines) + "\n"
