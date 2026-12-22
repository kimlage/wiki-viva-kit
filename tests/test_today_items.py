"""Request lists and cards: one line per item, in English, Spanish and Portuguese."""

from __future__ import annotations

import datetime as dt
import re

import pytest

from wiki_core.today_items import (
    first_sentences, markdown_href, plain_text, read_card_section, read_request_list, rewrite_links,
)

PAGE_DATE = dt.date(2026, 3, 18)

# The same page in the three languages, with every variation of the format.
PAGES = {
    "en": """# Requests

## With a date

### This week

- **Wednesday, 2026-03-18, 17:40 · Renew the storage key.** The key expires at that time. [Resolve](https://example.org/keys) · [Verify](../sources/keys.md) · `storage-key`, since 2026-03-10
- **Tomorrow, 9:20 · Take the violin to the workshop.** [Resolve: chat with the workshop](chat-thread://example/12) · `violin`, since March 16
- **This week · Send the form.** Resolve: answer here · [Verify](#rules) · `form`, since 2026-03-17
- **Friday, March 20 (inferred) · Buy the tickets.** [Resolve](tel:+15550100) · `tickets`, since 2026-03-17

### Later

- **From Monday, March 30, to Friday, April 10 · Choose the course.** [Resolve](https://example.org/courses) · `course`, since 2026-03-02
- **Tuesday, March 24, 10:15, and Thursday, March 26, 19:00 · Attend the rehearsals.** `rehearsals`, since 2026-03-02
- **Deadline to be confirmed · Talk at the library.** [Verify](file:///tmp/talk.md) · `talk`, since 2026-03-02

## Without a date

- **[Garden plan](garden.md): choose the beds.** Two drawings are ready. [Resolve](https://example.org/garden) · `beds`, since 2026-02-27
- **Boiler noise.** It started in January. `boiler`, since 2026-01-30

## Closed

| Code | Item | Closed | Evidence |
|---|---|---|---|
| `hose` | Hose for the greenhouse | 2026-03-17 | Bought. [Receipt](receipts/hose.md) |
""",
    "es": """# Solicitudes

## Con fecha

### Esta semana

- **Miércoles, 18/03, 17:40 · Renovar la clave del depósito.** La clave vence a esa hora. [Resolver](https://example.org/keys) · [Verificar](../sources/keys.md) · `storage-key`, desde 10/03
- **Mañana, 9:20 · Llevar el violín al taller.** [Resolver: chat con el taller](chat-thread://example/12) · `violin`, desde 16/03
- **Esta semana · Enviar el formulario.** Resolver: responder aquí · [Comprobar](#rules) · `form`, desde 17/03
- **Viernes, 20/03 (inferencia) · Comprar las entradas.** [Resolver](tel:+15550100) · `tickets`, desde 17/03

### Más adelante

- **Del lunes, 30/03, al viernes, 10/04 · Elegir el curso.** [Resolver](https://example.org/courses) · `course`, desde 02/03
- **Martes, 24/03, 10:15, y jueves, 26/03, 19:00 · Ir a los ensayos.** `rehearsals`, desde 02/03
- **Fecha por confirmar · Charla en la biblioteca.** [Verificar](file:///tmp/talk.md) · `talk`, desde 02/03

## Sin fecha

- **[Plan del jardín](garden.md): elegir los bancales.** Hay dos dibujos listos. [Resolver](https://example.org/garden) · `beds`, desde 27/02
- **Ruido de la caldera.** Empezó en enero. `boiler`, desde 30/01

## Cerrados

| Código | Asunto | Cerrado | Evidencia |
|---|---|---|---|
| `hose` | Manguera del invernadero | 17/03 | Comprada. [Recibo](receipts/hose.md) |
""",
    "pt": """# Pedidos

## Com prazo

### Esta semana

- **Quarta-feira, 18/03, 17h40 · Renovar a chave do depósito.** A chave expira nessa hora. [Resolver](https://example.org/keys) · [Verificar](../sources/keys.md) · `storage-key`, desde 10/03
- **Amanhã, 9h20 · Levar o violino à oficina.** [Resolver: conversa da oficina](chat-thread://example/12) · `violin`, desde 16/03
- **Esta semana · Enviar o formulário.** Resolver: responder aqui · [Conferir](#rules) · `form`, desde 17/03
- **Sexta-feira, 20/03 (inferência) · Comprar os ingressos.** [Resolver](tel:+15550100) · `tickets`, desde 17/03

### Mais adiante

- **De segunda-feira, 30/03, a sexta-feira, 10/04 · Escolher o curso.** [Resolver](https://example.org/courses) · `course`, desde 02/03
- **Terça-feira, 24/03, 10h15, e quinta-feira, 26/03, 19h · Ir aos ensaios.** `rehearsals`, desde 02/03
- **Data-limite a confirmar · Palestra na biblioteca.** [Verificar](file:///tmp/talk.md) · `talk`, desde 02/03

## Sem prazo

- **[Plano do jardim](garden.md): escolher os canteiros.** Há dois desenhos prontos. [Resolver](https://example.org/garden) · `beds`, desde 27/02
- **Barulho da caldeira.** Começou em janeiro. `boiler`, desde 30/01

## Encerrados

| ID | Pedido | Encerrado em | Evidência |
|---|---|---|---|
| `hose` | Mangueira da estufa | 17/03 | Comprada. [Recibo](receipts/hose.md) |
""",
}
# code: dates, opens, approximate, since, resolve, verify, position of section and group
EXPECTED = {
    "storage-key": (["2026-03-18T17:40"], None, False, "2026-03-10", "https://example.org/keys", "../sources/keys.md", (0, 0)),
    "violin": (["2026-03-19T09:20"], None, False, "2026-03-16", "chat-thread://example/12", None, (0, 0)),
    "form": (["2026-03-20"], None, True, "2026-03-17", "", "#rules", (0, 0)),
    "tickets": (["2026-03-20"], None, True, "2026-03-17", "tel:+15550100", None, (0, 0)),
    "course": (["2026-04-10"], "2026-03-30", False, "2026-03-02", "https://example.org/courses", None, (0, 1)),
    "rehearsals": (["2026-03-24T10:15", "2026-03-26T19:00"], None, False, "2026-03-02", None, None, (0, 1)),
    "talk": ([], None, False, "2026-03-02", None, "file:///tmp/talk.md", (0, 1)),
    "beds": ([], None, False, "2026-02-27", "https://example.org/garden", None, (1, None)),
    "boiler": ([], None, False, "2026-01-30", None, None, (1, None)),
}


def read(body: str, language: str = "en", **extra):
    return read_request_list(body, language=language, page_date=PAGE_DATE, **extra)


@pytest.mark.parametrize("language", sorted(PAGES))
def test_every_variation_is_read_the_same_in_every_language(language: str) -> None:
    body = PAGES[language]
    found = read(body, language, first_line=11)
    assert found.problems == []
    sections = re.findall(r"^## (.+)$", body, re.MULTILINE)
    groups = re.findall(r"^### (.+)$", body, re.MULTILINE)
    actual = {
        item.code: (
            [moment.iso() for moment in item.deadline.moments],
            item.deadline.opens.isoformat() if item.deadline.opens else None,
            item.deadline.approximate,
            item.since.isoformat() if item.since else None,
            item.resolve.href if item.resolve else None,
            item.verify.href if item.verify else None,
            (sections.index(item.section), groups.index(item.group) if item.group else None),
        )
        for item in found.items
    }
    assert actual == EXPECTED
    lines = body.split("\n")
    assert all(f"`{item.code}`" in lines[item.line - 11] for item in found.items)

    [closed] = found.closed
    assert (closed.code, closed.closed_at) == ("hose", dt.date(2026, 3, 17))
    assert closed.evidence.endswith("(receipts/hose.md)")


@pytest.mark.parametrize(
    ("language", "title", "text", "own_label", "answer_here", "linked_title"),
    [
        ("en", "Renew the storage key", "The key expires at that time.", "Resolve: chat with the workshop", "answer here",
         "Garden plan: choose the beds"),
        ("es", "Renovar la clave del depósito", "La clave vence a esa hora.", "Resolver: chat con el taller",
         "responder aquí", "Plan del jardín: elegir los bancales"),
        ("pt", "Renovar a chave do depósito", "A chave expira nessa hora.", "Resolver: conversa da oficina",
         "responder aqui", "Plano do jardim: escolher os canteiros"),
    ],
)
def test_text_labels_and_links_of_an_item(language, title, text, own_label, answer_here, linked_title) -> None:
    items = {item.code: item for item in read(PAGES[language], language).items}
    assert (items["storage-key"].title, items["storage-key"].text) == (title, text)
    assert items["violin"].resolve.label == own_label
    assert items["form"].resolve_text == answer_here
    assert items["beds"].title == linked_title
    assert [link.href for link in items["beds"].links] == ["garden.md"]


@pytest.mark.parametrize(
    ("language", "resolve", "verify"),
    [("en", "Resolve, on this computer", "Verify, by phone"), ("es", "Resolver, en este equipo", "Comprobar, por teléfono"),
     ("pt", "Resolver, no Mac", "Conferir, por telefone")],
)
def test_the_label_of_a_link_may_go_on_after_a_comma(language: str, resolve: str, verify: str) -> None:
    since = "since" if language == "en" else "desde"
    found = read(f"- **Violin.** Text. [{resolve}](file:///tmp/violin.html) · [{verify}](tel:+15550100) · `violin`, {since} 2026-03-10\n", language)
    [item] = found.items
    assert found.problems == [] and item.text == "Text." and item.links == []
    assert (item.resolve.label, item.verify.label) == (resolve, verify)


@pytest.mark.parametrize(
    ("language", "written", "reported"),
    [
        ("en", "[Resolve on this computer](a.md) ·", ["Resolve on this computer"]),
        ("en", "See [verify the receipt](a.md) first.", ["verify the receipt"]),
        ("es", "[Resolver (en este equipo)](a.md) ·", ["Resolver (en este equipo)"]),
        ("pt", "[Conferir no Mac](a.md) ·", ["Conferir no Mac"]),
        # Only one link is the place to resolve it.
        ("pt", "[Resolver](a.md) · [Resolver](b.md) ·", ["Resolver"]),
        ("en", "[Check-in at the hotel](a.md) and [Resolved in March](b.md) ·", []),
    ],
)
def test_a_link_that_seems_a_role_and_is_not_read_as_one_is_reported(language: str, written: str, reported: list[str]) -> None:
    since = "since" if language == "en" else "desde"
    found = read(f"# Requests\n\n- **Violin.** {written} `violin`, {since} 2026-03-10\n", language, first_line=8)
    assert [(problem.code, problem.line, problem.excerpt) for problem in found.problems] == [
        ("unread_role", 10, label) for label in reported
    ]
    # It stays among the links of the item.
    assert set(reported) <= {link.label for link in found.items[0].links}


# --- cards --------------------------------------------------------------------

CARDS = {
    "en": """- **2026-03-20 · Paid plan.** It renews by itself. [Resolve](https://example.org/plan) · `plan`, since 2026-03-10
  - **Question:** Keep the paid plan or go back to the free one?
  - **Why now:** It renews on March 20 for $40.
  - **Already checked:** 3 of 12 months used. (2026-03-18, 09:10, [usage](https://example.org/usage))
  - **I would:** cancel, and export the files first.
  - **Answers:**
    - **Cancel.** I export the files, and you confirm on the site.
    - **Keep.** Closes the item.
    - **Decide later.** Comes back on the day you pick. (asks: date)
""",
    "es": """- **20/03 · Plan de pago.** Se renueva solo. [Resolver](https://example.org/plan) · `plan`, desde 10/03
  - **Pregunta:** ¿Seguir con el plan de pago o volver al gratuito?
  - **Por qué ahora:** Se renueva el 20 de marzo por 40 dólares.
  - **Ya comprobé:** 3 de 12 meses usados. (18/03, 9:10, [uso](https://example.org/usage))
  - **Yo haría:** cancelar, y exportar antes los archivos.
  - **Respuestas:**
    - **Cancelar.** Exporto los archivos y tú confirmas en el sitio.
    - **Seguir.** Cierra el asunto.
    - **Decidir después.** Vuelve el día que elijas. (pide: fecha)
""",
    "pt": """- **20/03 · Plano pago.** Renova sozinho. [Resolver](https://example.org/plan) · `plan`, desde 10/03
  - **Pergunta:** Manter o plano pago ou voltar ao grátis?
  - **Por que agora:** Ele renova em 20 de março por 40 dólares.
  - **Já conferi:** 3 de 12 meses usados. (18/03, 9h10, [uso](https://example.org/usage))
  - **Eu faria:** cancelar, e exportar os arquivos antes.
  - **Respostas:**
    - **Cancelar.** Exporto os arquivos, e você confirma no site.
    - **Manter.** Encerra o item.
    - **Decidir depois.** Pergunto de novo na data marcada. (pede: dia)
""",
}


def check_card(card, language: str) -> None:
    questions = {"en": "Keep the paid plan", "es": "¿Seguir con el plan", "pt": "Manter o plano pago"}
    assert card.question.startswith(questions[language]) and card.question.endswith("?")
    assert "40" in card.why
    [checked] = card.checked
    assert checked.at.iso() == "2026-03-18T09:10"
    assert "(" not in checked.text and checked.text.startswith("3 ")
    assert [link.href for link in checked.links] == ["https://example.org/usage"]
    assert card.recommendation[-1] == "."
    labels = {
        "en": ["Cancel", "Keep", "Decide later"], "es": ["Cancelar", "Seguir", "Decidir después"],
        "pt": ["Cancelar", "Manter", "Decidir depois"],
    }
    assert [answer.label for answer in card.answers] == labels[language]
    assert [answer.asks for answer in card.answers] == [None, None, "date"]
    assert all(answer.effect and "(" not in answer.effect for answer in card.answers)


@pytest.mark.parametrize("language", sorted(CARDS))
def test_a_card_below_a_list_item(language: str) -> None:
    found = read(CARDS[language], language)
    assert found.problems == []
    [item] = found.items
    check_card(item.card, language)
    # The card is not repeated in the text of the item.
    assert "\n" not in item.text


@pytest.mark.parametrize(("language", "heading"), [("en", "Card"), ("es", "Tarjeta"), ("pt", "Cartão")])
def test_the_same_card_in_a_section_of_an_action(language: str, heading: str) -> None:
    card = "\n".join(line[2:] for line in CARDS[language].split("\n")[1:])
    body = f"# Action\n\nText.\n\n## {heading}\n\n{card}\n## Notes\n\n- **Question:** not this one.\n"
    found, problems = read_card_section(body, language=language, page_date=PAGE_DATE)
    assert problems == []
    check_card(found, language)
    assert read_card_section("# Action\n\nText.\n", language=language, page_date=PAGE_DATE) == (None, [])


@pytest.mark.parametrize(
    ("language", "line", "asks"),
    [
        ("en", "  - **Pick an hour.** I book it. (asks: time)", "time"),
        ("es", "  - **Otra respuesta.** Uso tu texto. (pide: texto)", "text"),
        ("pt", "  - **Outra hora.** Eu marco. (pede: hora)", "time"),
        ("pt", "  - **Outra resposta.** Uso o seu texto. (pede: texto)", "text"),
    ],
)
def test_an_answer_may_ask_for_a_day_an_hour_or_a_text(language: str, line: str, asks: str) -> None:
    labels = {"en": "Answers", "es": "Respuestas", "pt": "Respostas"}
    body = f"## Card\n\n- **{labels[language]}:**\n{line}\n"
    card, problems = read_card_section(body, language=language, page_date=PAGE_DATE)
    assert problems == [] and card.answers[0].asks == asks


def test_a_mistake_inside_a_card_is_reported_at_its_line() -> None:
    body = "## Card\n\n- **Question:** Go?\n- **Whynow:** Soon.\n- **Answers:**\n  - **Yes.** Done. (asks: colour)\n"
    card, problems = read_card_section(body, language="en", page_date=PAGE_DATE, first_line=20)
    assert card.question == "Go?"
    assert [(problem.code, problem.line) for problem in problems] == [("unparsed_card", 23), ("unparsed_card", 25)]


def test_other_sub_items_stay_in_the_text() -> None:
    found = read(
        "- **Choose the paint.** Two rooms. `paint`, since 2026-03-01\n"
        "  - **Kitchen:** white or [grey](grey.md).\n"
        "  - **I would:** white.\n"
    )
    [item] = found.items
    assert found.problems == []
    assert item.text == "Two rooms.\n\n- **Kitchen:** white or [grey](grey.md)."
    assert item.card.recommendation == "white."
    assert [link.href for link in item.links] == ["grey.md"]


# --- nothing disappears -------------------------------------------------------


@pytest.mark.parametrize(
    ("line", "code"),
    [
        ("- Renew the key. [Resolve](https://example.org) · `key`, since 2026-03-10", "unparsed_item"),
        ("- 2026-03-20 · Renew the key.", "unparsed_item"),
        ("- [ ] Renew the key. `key`, since 2026-03-10", "unparsed_item"),
        # Ticked, but not closed: it belongs in the table, with a day.
        ("- [x] **Renew the key.** It is done.", "unparsed_item"),
        ("Renew the key. `key`, since 2026-03-10", "unparsed_item"),
        ("> - **Renew the key.** `key`, since 2026-03-10", "unparsed_item"),
        ("- **Renew the key. `key`, since 2026-03-10", "unparsed_item"),
        ("- **03/04 · Renew the key.** `key`, since 2026-03-10", "unparsed_date"),
        ("- **March 32 · Renew the key.** `key`, since 2026-03-10", "unparsed_date"),
        ("- **2026-03-20: Renew the key.** `key`, since 2026-03-10", "unparsed_date"),
        ("- **Renew the key.** `key`, since someday", "unparsed_date"),
        ("- **Renew the key.** It has no code.", "missing_code"),
        ("- **Friday, 2026-03-18 · Renew the key.** `key`, since 2026-03-10", "weekday_mismatch"),
    ],
)
def test_a_line_that_looks_like_an_item_is_read_or_reported(line: str, code: str) -> None:
    found = read(f"# Requests\n\nHow this page works.\n\n{line}\n", first_line=8)
    assert [(problem.code, problem.line) for problem in found.problems] == [(code, 12)]
    # A problem in one part of the line does not take the item out of the list.
    assert len(found.items) == (0 if code == "unparsed_item" else 1)


def test_an_open_checkbox_is_only_a_bullet() -> None:
    [item] = read("- [ ] **2026-03-20 · Renew the key.** `key`, since 2026-03-10\n").items
    assert (item.title, item.code, item.deadline.raw) == ("Renew the key", "key", "2026-03-20")


def test_an_unreadable_date_is_marked_and_keeps_its_text() -> None:
    [item] = read("- **March 32 · Renew the key.** `key`, since 2026-03-10\n").items
    assert (item.title, item.deadline.raw, item.deadline.unreadable) == ("Renew the key", "March 32", True)


def test_an_item_without_a_code_gets_one_from_its_title() -> None:
    [item] = read("- **Renew the key of the old storage before the summer comes.** Soon.\n").items
    assert item.code == "renew-the-key-of-the-old-storage-before"


def test_a_request_inside_another_table_or_a_closed_row_without_a_day_is_reported() -> None:
    found = read(
        "| Topic | Notes |\n|---|---|\n| Key | Renew it. `key`, since 2026-03-10 |\n| Other | Nothing here |\n\n"
        "| Code | Item | Closed |\n|---|---|---|\n| `hose` | Hose | soon |\n"
    )
    assert [(problem.code, problem.line) for problem in found.problems] == [("unparsed_item", 3), ("unparsed_closed", 8)]


def test_text_code_and_comments_are_not_items() -> None:
    found = read(
        "Plain text with **bold** and `code`.\n\n- a plain bullet\n- [a link](x.md)\n\n"
        "```markdown\n- **2026-03-20 · Example.** `example`, since 2026-03-10\n```\n\n"
        "<!--\n- **2026-03-20 · Hidden.** `hidden`, since 2026-03-10\n-->\n\n- **Real.** `real`, since 2026-03-10\n"
    )
    assert [item.code for item in found.items] == ["real"] and found.problems == []


@pytest.mark.parametrize("marker", ["-", "*", "+", "1.", "12)"])
def test_wrapped_lines_second_paragraphs_and_any_list_marker(marker: str) -> None:
    indent = " " * (len(marker) + 1)
    found = read(
        f"{marker} **Renew the key.** It expires\n{indent}soon, and the backup needs it.\n\n"
        f"{indent}The guide is [here](guide.md).\n{indent}[Resolve](https://example.org) · `key`, since 2026-03-10\n"
        f"{marker} **Next.** `next`, since 2026-03-10\n"
    )
    assert [item.code for item in found.items] == ["key", "next"] and found.problems == []
    assert "soon, and the backup needs it." in found.items[0].text
    assert "guide.md" in [link.href for link in found.items[0].links]


# --- text ---------------------------------------------------------------------


def test_first_sentences_never_cut_a_sentence() -> None:
    short = "One. Two."
    assert first_sentences(short) == short
    text = "The first sentence is here. Dr. Vega signs it, e.g. on Monday. Then " + "word " * 60 + "end. Last one."
    assert first_sentences(text, 80) == "The first sentence is here. Dr. Vega signs it, e.g. on Monday."
    long = "word " * 80 + "end."
    assert first_sentences(long + " More.") == long
    assert first_sentences("no final stop " * 40) == ("no final stop " * 40).strip()


@pytest.mark.parametrize(
    ("markdown", "expected"),
    [
        ("**Bold** and *soft* and _soft_ words", "Bold and soft and soft words"),
        ("[a link](https://example.org/a_b) and `some_code`", "a link and some_code"),
        ("[[pages/x|the page]] and [[other]]", "the page and other"),
        ("snake_case_name and 2 * 3 * 4", "snake_case_name and 2 * 3 * 4"),
        (r"a \*literal\* star", "a *literal* star"),
    ],
)
def test_plain_text(markdown: str, expected: str) -> None:
    assert plain_text(markdown) == expected


def test_links_are_rewritten_outside_code_only() -> None:
    source = "[a](x.md) `[b](x.md)` ![c](y.png) [d](<my file.md>) [e](javascript:alert(1))"
    seen: list[str] = []

    def address(href: str) -> str | None:
        seen.append(href)
        return None if href.startswith("javascript:") else f"/root/{href}"

    assert rewrite_links(source, address) == (
        "[a](/root/x.md) `[b](x.md)` ![c](/root/y.png) [d](</root/my file.md>) e"
    )
    assert seen == ["x.md", "y.png", "my file.md", "javascript:alert(1)"]
    assert markdown_href("https://example.org/a_(b)") == "https://example.org/a_(b)"
    assert markdown_href("https://example.org/a)b") == "<https://example.org/a)b>"
