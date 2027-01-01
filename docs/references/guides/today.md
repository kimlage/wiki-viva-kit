# Today

`wiki today` answers the question an owner asks almost every day:
what do I have for today? It reads the pages, puts what is due first and prints
a short list to paste in a conversation. The owner answers with the code of an
item. It needs no index and no model, and it writes nothing.

```bash
wiki today               # the short list
wiki today --all         # everything open, by date, and the work in progress
wiki today --item CODE   # one item in full, by its code or the page_id of its action
wiki today --json        # the wiki_today.v1 payload
wiki today --check       # reading errors, and what is still to prepare
wiki today --answers     # what the owner answered and waits for an agent
wiki today --only-answers A..B   # whether nothing but answers changed between two commits
```

Each one but `--only-answers`, which takes only `--root`, accepts `--ref origin/main`,
`--now 2026-03-18T07:00`, `--max-items 5`, `--root FOLDER` and
`--links web|local|raw`. The exit code is 1 when `--check`
finds an error or `--only-answers` finds another change, and 2 for a wrong
option, a folder without a wiki, a revision that does not exist, a broken
configuration or an unknown code.

`--ref` reads a branch, tag or commit from the objects of the repository, and
leaves its branch and files as they are. Use it when the folder may be on another
branch or behind. It fetches nothing, so run `git fetch` first for the latest
pages. Without it, the last line says when approved changes that are already on
this disk are missing. The [desk](desk.md) shows the same list as a page, and
[`wiki work`](work.md) puts it together with what the agents are doing.

## Configuration

```yaml
today:
  max_items: 7      # size of the short list
  timezone: ""      # a name such as Europe/Madrid; empty uses the machine
  lists: []         # pages with one request per line
  owner_refs: []    # page_id of the owner; empty means any human owner
  link_base: ""     # address of the pages; empty takes it from a GitHub origin
  answers: false    # true lets the desk record answers in the approved branch
```

An unknown key is an error. The output is in the `language` of the wiki.

## Who enters

- **Waits for the owner:** an action in `waiting_human`, an active action whose
  `waiting_on` is the owner, an active action of the owner with `due_at`, and
  every open line of a list page.
- **Waits for someone else:** `waiting_on` names another person. It comes to the
  front only on its date, which is the day to chase the answer.
- **Snoozed:** `snoozed_until` is after today.
- **Answered:** the owner [answered](#what-was-answered), and the day to come
  back is still ahead.
- **Work in progress:** every other active action, with its next step. The last
  line of the short list links what is overdue or due today.

An action of a person (`owner_kind: human`) with an empty `owner_ref` is the
owner's, because nobody else would see its date.

A list line whose `Verify` or `Resolve` link points to an action page, by its
path or by its full address, or whose code is the `page_id` of one, is that
action, and appears once. If the two dates or hours disagree, the earlier one
counts.

What is overdue or due today comes first, then tomorrow, the next seven days,
later dates and what has no date. Inside each group the order is date and hour,
`priority`, the oldest and the title. A range enters on the day it opens. The
last line of the short list says what is not in it, with the code of everything
overdue or due today that did not fit.

The question of an item leads it. When the item has an hour that is still ahead,
its title leads and the question goes below, because the question of an
appointment is often about how it went.

## Fields of an action

All four are optional.

| Field | What it keeps |
|---|---|
| `due_at` | A day, or an instant with its offset: `2026-03-18T17:40:00-05:00` |
| `snoozed_until` | The day a snoozed action comes back |
| `waiting_on` | Who has to act now: a page id, a link to a page or a name. `owner_ref` still answers for the action |
| `resolve_ref` | Where it is resolved: a link, a phone number, a conversation, a page or a short text |

## One line per request

A list page is any page named in `today.lists`. Each request is one bullet: the
date and the title in bold, a text, where to resolve it, where to verify it, its
code and the day it was opened. Only the title and the code are required. The
label of a link may say more after a colon or a comma: `[Resolve: chat with the
workshop](…)`.

```markdown en
## With a date

- **Wednesday, 2026-03-18, 17:40 · Paid plan.** It renews by itself. [Resolve](https://example.org/plan) · [Verify](../sources/plan.md) · `paid-plan`, since 2026-03-10
  - **Question:** Keep the paid plan or go back to the free one?
  - **Why now:** It renews at that time for $40.
  - **Already checked:** 3 of 12 months used. (2026-03-18, 09:10, [usage](https://example.org/usage))
  - **I would:** cancel, and export the files first.
  - **Answers:**
    - **Cancel.** I export the files, and you confirm on the site.
    - **Keep.** Closes the item.
    - **Decide later.** Comes back on the day you pick. (asks: date)

## Without a date

- **Colour of the kitchen.** Two samples are on the wall. Resolve: answer here · `kitchen-colour`, since 2026-03-12

## Closed

| Code | Item | Closed | Evidence |
|---|---|---|---|
| `lease` | Send the lease | 2026-03-17 | [Receipt](../sources/lease.md) |
```

```markdown es
## Con fecha

- **Miércoles, 18/03, 17:40 · Plan de pago.** Se renueva solo. [Resolver](https://example.org/plan) · [Verificar](../sources/plan.md) · `plan-de-pago`, desde 10/03
  - **Pregunta:** ¿Seguir con el plan de pago o volver al gratuito?
  - **Por qué ahora:** Se renueva a esa hora por 40 dólares.
  - **Ya comprobé:** Se usaron 3 de 12 meses. (18/03, 9:10, [uso](https://example.org/usage))
  - **Yo haría:** cancelar, y antes exportar los archivos.
  - **Respuestas:**
    - **Cancelar.** Exporto los archivos, y tú confirmas en el sitio.
    - **Seguir.** Cierra el asunto.
    - **Decidir después.** Vuelve el día que elijas. (pide: fecha)

## Sin fecha

- **Color de la cocina.** Hay dos muestras en la pared. Resolver: responder aquí · `color-cocina`, desde 12/03

## Cerrados

| Código | Asunto | Cerrado | Evidencia |
|---|---|---|---|
| `contrato` | Enviar el contrato | 17/03/2026 | [Recibo](../sources/lease.md) |
```

```markdown pt
## Com prazo

- **Quarta-feira, 18/03, 17h40 · Plano pago.** Renova sozinho. [Resolver](https://example.org/plan) · [Verificar](../sources/plan.md) · `plano-pago`, desde 10/03
  - **Pergunta:** Manter o plano pago ou voltar ao grátis?
  - **Por que agora:** Ele renova nessa hora por 40 dólares.
  - **Já conferi:** Foram usados 3 de 12 meses. (18/03, 9h10, [uso](https://example.org/usage))
  - **Eu faria:** cancelar, e antes exportar os arquivos.
  - **Respostas:**
    - **Cancelar.** Exporto os arquivos, e você confirma no site.
    - **Manter.** Encerra o item.
    - **Decidir depois.** Pergunto de novo na data marcada. (pede: dia)

## Sem prazo

- **Cor da cozinha.** Há duas amostras na parede. Resolver: responder aqui · `cor-cozinha`, desde 12/03

## Encerrados

| Código | Item | Encerrado | Evidência |
|---|---|---|---|
| `contrato` | Enviar o contrato | 17/03/2026 | [Recibo](../sources/lease.md) |
```

The headings above a line are kept as its section and group. Rows closed in the
last seven days are listed as resolved.

### Dates

| Meaning | English | Spanish | Portuguese |
|---|---|---|---|
| Day and hour | `2026-03-18, 17:40` or `March 18, 6 p.m.` | `Miércoles, 18/03, 17:40` | `Quarta-feira, 18/03, 17h40` |
| Counted from the page | `Today`, `Tomorrow, 9:20`, `This week` | `Hoy`, `Mañana, 9:20`, `Esta semana` | `Hoje`, `Amanhã, 9h20`, `Esta semana` |
| Approximate | `2026-03-20 (inference)` | `20/03 (inferencia)` | `20/03 (inferência)` |
| Opens and ends | `From March 30 to April 10` | `Del 30/03 al 10/04` | `De 30/03 a 10/04` |
| Two dates, the first still ahead counts | `March 25 and March 27` | `25/03 y 27/03` | `25/03 e 27/03` |
| Not known yet | `Deadline to be confirmed` | `Fecha por confirmar` | `Data-limite a confirmar` |

`Today` is the day in `updated_at` of the page, not the day of the run, so keep
that field true. `This week` is its Friday, marked as approximate. An English
page writes the month by name or in ISO, because `03/04` is ambiguous. The first
of the month may also be `1º/04`, `1º de abril` or `1er de abril`. The day is
always in figures: one in words, as in `March eighteenth`, is only part of the
title, and the check does not report it. Any other note in parentheses, such as
`(Lisbon time)`, stays beside the date.

A deadline without a year within 60 days of `updated_at`, before or after, is
that day. Farther away, it may be long overdue or be next year's, so three things
decide, in this order: the item was opened after the past day; the weekday
matches only one of the two years; the past day is the nearer one, and the item
was already open. When they do not decide, `--check` asks for the year, and the
list says that the date is to be checked. It does the same for a February 29
that would be years ahead. A range takes its year from its end,
and began the last time its first day came.

### The card

The bullets below the line are the card, and they are optional. An item is
complete with a question, why now, what I would do and at least two answers.
Without them it still appears: its title is the question, its first sentences
are the reason, and `missing` says what to prepare. An action page has the same
bullets in a `## Card` section (`## Tarjeta`, `## Cartão`).

### What was answered

An item keeps what the owner answered and what was done about it, in the order it
came, between its text and its card:

```markdown
- **2026-03-20 · Paid plan.** It renews by itself. `paid-plan`, since 2026-03-10
  - **Answered:** **Cancel.** «export the files first» (2026-03-18, 07:12, on the desk)
  - **Handled:** The files are exported, and the plan ends on March 20. (2026-03-18, 09:40, [mail](https://example.org/mail))
  - **Answered:** **Leave until.** 2026-04-02 (2026-03-18, 10:05, on the desk)
  - **Question:** Is there anything left to export?
```

| Line | English | Spanish | Portuguese |
|---|---|---|---|
| Of the owner | `Answered`, `on the desk` | `Respondido`, `en la pantalla` | `Respondido`, `na tela` |
| Of the agent | `Handled` | `Atendido` | `Tratado` |
| To put it off | `Leave until` | `Dejar para` | `Deixar para` |

An answer has the name of the one that was chosen, the day or the hour that it
asked for and the owner's own words between `«` and `»`. The name or the words
are enough. **It records a choice. It does not authorize paying, sending, deleting
or publishing.**

The line of the owner is never edited. An agent adds its own line below, in a
proposal, with the proof, and then closes the item or writes its question again.
When the owner says that it is done and nothing proves it, the question becomes
what is still to check, and the same answer again closes the item. Neither line
changes `updated_at`, because `Today` is counted from it. A day without a year in the
line of an agent is read from the answer above it. Only the
[desk](desk.md#recording-answers) writes the line of the owner, when `today.answers`
is on, and nobody writes it for the owner. The page of an action has no such lines:
what is only there is answered in the conversation.

An answered item leaves the front and returns:

- with a day, on that day, and the list says when it is after the deadline;
- without a day, on its deadline, or on the day after the answer when the
  deadline had already come;
- without a day or a deadline, when an agent handles it;
- once handled, at once, if it is still open and has no day ahead.

The words of the owner stay in one line of plain text and come back as they were
written. `write_answer` and `read_answer`, in
[today_answers.py](../../../wiki_core/today_answers.py), are the only ones that
know how:

- the text is in the NFC form, without control characters or marks that turn its
  direction, and a line break is ` ↵ `;
- `&`, `<` and `>` are `&amp;`, `&lt;` and `&gt;`;
- a backslash goes before `` \ ` * _ [ ] ~ | ``, before a `(` that follows a `]`
  and before a `↵` that was typed;
- an `http` or `https` address goes between `<` and `>`.

A line that is not exactly what `write_answer` writes is no answer. `--check`
reports it, and the item stays in front. The audit asks for no links in an answer,
neither for a path nor for a known name, because nobody may edit it. It still
looks for secrets there.

### For whoever handles or integrates them

```bash
git fetch
wiki today --answers --ref origin/main
wiki today --only-answers A..B
```

`--answers` lists each answer with what the card says now about that choice, and
the line to propose when it is handled. The card may be another one since the owner
answered: when they do not fit together, the history of the page has the one that
the owner saw. The last word counts: an item that was left until a day waits for
nobody, and is not there. A line that could not be read is announced with its place,
because it may be an answer.

`--only-answers` says whether the approved branch moved only because of answers:
from `A` to `B`, which comes after it, only whole lines of the owner came into the
pages of `today.lists` or went out of them, in items that are the same. How an item
was handled is not an answer. One that went from an item to another counts as one out
and one in. A wiki may use it in a rule of its own, such as not reviewing again a
proposal that touches none of those pages.

## Check

`--check` fails on anything that could hide or mix up a request: a line, a date,
a closed row, a card line or an answer that could not be read, a date that fits
two years, a code block that never closes, an item without a code or with a
repeated one, a list page, a source or an action that could not be read, and text
that looks like an access secret, which is hidden. It also fails when an item
that is still open had an answer in the commits of the last 90 days and has it no
more, as when a conflict is solved with the wrong side. A commit that ends with
`Answer-Via: desk` is the owner undoing an answer, and is no error. Neither is an
answer that left with its item, even if another item takes the code later. An item
that took another code in that same commit, with the same title, did not leave, unless
the table of closed items had the old code in that commit or has it now. When this copy
of the repository does not have that history, the check says so and goes on.

The rest is advice: an answer that no agent handled in two days, two dates that
disagree, an action still active after its date, a second `Resolve` link or one
that could not be read, or an item due within ten days without a complete card.
In the payload each warning has a `severity`, `error` or `warning`.

A request is read only from its own bullet, and one that is somewhere else is
reported: below plain text or below another item, in a quote, a paragraph, a
heading or a table, or without the bold. The signs are a code with its `since`, a
`Resolve` or `Verify` link, and a day before a title. In a title, a day to come
that is not in the form above, such as `Today: pay`, `Pay · March 20`,
`This Friday · pay` or `18-03 · pay`, is reported too, and the item says that its
date is to be checked. A title about a past day, such as `Bill of March 2`, is
only a title. When a title has to name a day and there is no deadline yet, start
it with `Deadline to be confirmed ·`.

On a page in `today.lists`, a table outside the closed-item format can
hide requests. `wiki today`, `wiki today --check`, `wiki check` and the
Desk report the page, header line and number of unread rows. The
`unread_table` warning does not create requests or block a check. To make
the rows actionable, write [one list item per request](#one-line-per-request).

## The payload

`wiki_core.today.build_today` returns what `--json` prints. A few things are not
obvious from the names:

- `items` has first what waits for the owner, exactly `counts.open` items in
  order, and then what waits for others, what is snoozed and what was answered.
- `history` has the answers of an item and how each was handled. `pending` marks
  the ones that wait for an agent, and `to_handle` has the codes of their items.
- `comes_back` is the day an answered item returns, while it is ahead, and
  `after_due` says that the owner chose a day after the deadline.
- `mark` tells whether the item on a screen is still the one in the wiki. Its
  first half changes with the title, the text, the dates and the card, except for
  what was checked and the links. The second half changes with the lines of
  `history`, except for those that the desk itself wrote.
- `text`, `next_action` and `evidence` are Markdown with full links. Every other
  text is plain.
- `due.date` is the deadline and `due.opens` the opening day. `due.label` is
  written for the moment of the run. It leaves out the approximate mark and the
  second date, which are in `due.approximate` and `due.dates`. When a date could
  not be read, `due.unreadable` is true and the item has no date.
- `written_at` is the day of the page the text comes from. The Markdown adds it
  to an older text that says `tomorrow` or the like.
- `depends_on`, in the rows of `work`, is what a blocked action waits for: its
  `blocker_reason` or, without one, the actions in `blocked_by`. `blocks`, in an item,
  has the titles of the blocked actions that name its action there.
- `project_catalog` gives the [shared catalog](work.md#projects-across-the-desk).
  Items, resolved entries, work and sources carry `project_id` and its alias `project`.
  A missing assignment is `null`. The desk can also show a possible reply with its evidence.
- `counts.opens_today` counts the ranges that open today, which are not in
  `counts.due_today`.
- `content.behind` counts the commits of the approved branch that are on this
  disk and not in what was read. The last line of the list says so.
- `last_read` of a source comes only from a recorded reading. A page that was
  edited, generated or tried without success does not count.

`build_revision_today` returns the same for a `RevisionFolder`, which is how
`--ref` works here and in the desk. The commit and the links are those of the
repository, never of the private folder.

## Adopting it

The sync brings the commands, the desk and the guides. Each wiki adds its own part:

1. the `today` section of `wiki.config.yaml`, with the list pages in `lists`;
2. the fields of the `action` type in `wiki.page-types.yaml`, before using them:
   `due_at: date_or_instant`, `snoozed_until: date`, `waiting_on: string` and
   `resolve_ref: string`, and the same fields in its action template.

Then run `--check`. With `--ref`, here and in the desk, the configuration is also
the one of that revision: the `today` section counts only after it is there, and
before that the list has the actions and none of the list pages.
