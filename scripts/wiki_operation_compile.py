#!/usr/bin/env python3
"""Compile the daily operation cockpit from the living wiki and Git state.

The cockpit page (config key `paths.operation_page`, default
`memories/operations.md`) is generated from real sources, never from hardcoded
personal content:

- repo_id / owner_label come from `wiki.config.yaml` (via `load_config`);
- decisions come from `<memory_root>/<decisions_dirname>/*.md` (one per file);
- actions come from configured action directories under memory (legacy root
  and nested contexts); the queue is derived from those action pages;
- context vitality is derived from `updated_at` + `stale_after_days` of the
  context hubs (`<memory_root>/**/index.md`, including the root hub);
- Git state is intentionally not persisted in the versioned cockpit because it
  goes stale as soon as a proposal branch is merged; check it live before acting.

`build_page(root, config)` takes an injectable `root`, so it can be exercised
against a minimal repo in tests without touching the real working tree.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys
import unicodedata
import yaml
from dataclasses import dataclass
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_ROOT))
from scripts._common import ROOT

from wiki_core.action_queue import read_queue
from wiki_core.action_state import (
    legacy_action_state_from_body,
    resolve_action_state,
)
from wiki_core.closure import build_ingestion_closure_report
from wiki_core.command_names import runs_here
from wiki_core.consolidate import pending_consolidations
from wiki_core.config import WikiConfig, load_config
from wiki_core.freshness import age_days
from wiki_core.frontmatter import (
    parse_frontmatter as parse_structured_frontmatter,
    parse_frontmatter_flat as parse_frontmatter,
)
from wiki_core.page_reads import read_page_text
from wiki_core.paths import WikiPaths
from wiki_core.traversal import wiki_markdown_files
from wiki_core.score import compute_karma, load_events, record_event, resolve_events_path
from wiki_core.short_pages import checked, not_written, short_text, short_text_problem

# Context hubs are the pages that carry living context per area. Their
# freshness drives the "Context vitality" table.
CONTEXT_HUB_TYPE = "context_hub"

H1_RE = re.compile(r"^#\s+(.*\S)\s*$")
# Bilingual: H1 titles may carry "Decisao - " / "Decision - " / "Acao - " /
# "Action - " prefixes; the cockpit tables list the bare title.
TITLE_PREFIX_RE = re.compile(r"^(?:Decisao|Decision|Acao|Action)\s*-\s*")

# Deterministic sections derived from the memory-tree content (independent of
# date/git state): fine granularity, still used by per-section drift tests.
# Their header prefixes come from the ACTIVE language's string table (see
# checked_section_prefixes) — a fixed pt tuple silently matched nothing on en.
CHECKED_SECTION_KEYS = ("h_decisions", "h_actions", "h_queue")

# VOLATILE parts of the cockpit (depend on date, git state or karma/score). They
# stay out of the stable view used by --check. Includes the markers in every language
# so that --check works regardless of `language` in the config.
VOLATILE_FRONTMATTER_KEYS = ("updated_at", "generated_from_commit", "generated_from_branch")
VOLATILE_SECTIONS = (
    "Vitalidad del contexto", "Vitalidade dos contextos", "Context vitality",
    "Karma y vitalidad", "Karma e vitalidade", "Karma and vitality",
)
VOLATILE_BODY_PREFIXES = (
    "Actualizado el:", "Atualizado em:", "Updated at:",
    "- Compilado desde:", "- Compilado de:", "- Compiled from:",
    "- Estado al compilar", "- Estado no momento da compilacao", "- Compile-time state",
    "- Rama de propuesta", "- Branch de proposta", "- Proposal branch",
    "- Estado aprobado", "- Estado aprovado", "- Approved state",
    "- Branch `",
    "- Contextos desactualizados que requieren revisión:", "- Contextos stale para revisar:", "- Stale contexts to review:",
    # Depends on the gitignored derived cache (llm-cache/extraction-events):
    # present locally, absent on a clean clone — volatile by construction.
    "- Fuentes pendientes de consolidación:", "- Fontes aguardando consolidacao:", "- Sources awaiting consolidation:",
)

# Cockpit string table per language (drives the GENERATED output via config.language).
# Keys with {placeholders} are formatted in build_page.
COCKPIT_STRINGS: dict[str, dict[str, str]] = {
    "es": {
        "purpose": "Panel de resumen operativo diario de la wiki.",
        "title": "Operaciones - {repo}",
        "owner": "Responsable: {owner}.",
        "updated": "Actualizado el: {now}.",
        "h_state": "## Estado actual",
        "git_state_hint": "- Estado actual de Git: verifique en vivo con `git status --short --branch` y el PR antes de actuar; el commit y la rama no se fijan en el panel porque quedan obsoletos después de una fusión.",
        "generated_by": "- Generado por `wiki operation-compile`; el contenido determinista del panel se verifica en CI mediante `--check`.",
        "biggest_risk": "- Mayor riesgo: consolidar memoria canónica sin un PR o una fuente vinculada.",
        "h_decisions": "## Decisiones pendientes",
        "th_decisions": "| Decisión | Contexto | Fuente |",
        "empty_decisions": "| No hay decisiones pendientes registradas. | - | - |",
        "h_actions": "## Acciones del responsable ({owner})",
        "th_actions": "| Acción | Contexto | Estado | Fuente |",
        "empty_actions": "| No hay acciones abiertas del responsable registradas. | - | - | - |",
        "h_queue": "## Cola de acciones pendientes",
        "queue_listed": "Identificadores derivados de las páginas de acción ([cola]({pending_path})):",
        "empty_queue": "No hay acciones pendientes registradas.",
        "consolidation_pending": "- Fuentes pendientes de consolidación: {count} — consulte `wiki consolidate`.",
        "consolidation_unavailable": "- Fuentes pendientes de consolidación: no disponible — consulte `wiki consolidate`.",
        "h_alerts": "## Alertas",
        "alert_stale": "- La página de operaciones queda desactualizada después de 1 día.",
        "alert_quadrants": "- Los eventos de ingestión relevantes deben declarar los cuatro cuadrantes o una ausencia explícita.",
        "alert_pii": "- Los datos personales (PII: nombres, importes, identificadores fiscales, contrapartes) son bienvenidos en la wiki privada; redacte solo antes de exportar o publicar.",
        "alert_secrets": "- Los secretos de acceso (tokens, contraseñas, claves, cookies) nunca deben guardarse.",
        "alert_stale_contexts": "- Contextos desactualizados que requieren revisión: {contexts}.",
        "h_closure": "## Cierre de ingestión",
        "closure_intro": "Señal honesta: una fuente solo cuenta como ingerida cuando su evento se cierra (consolidado en la memoria canónica). 0 fuentes sin evento cerrado = saludable.",
        "th_closure": "| Métrica | Valor |",
        "closure_events_closed": "| Eventos de ingestión cerrados | {closed}/{total} |",
        "closure_sources_closed": "| Fuentes ingeridas con evento cerrado | {closed}/{total} |",
        "closure_sources_gap": "| Fuentes ingeridas SIN evento cerrado (0 = saludable) | {gap} |",
        "closure_compression": "| Candidato -> compresión de destino | {candidates} -> {targets} ({ratio} por destino) |",
        "closure_report_link": "- Informe detallado: `wiki ingestion-closure-report`.",
        "closure_empty": "Todavía no hay eventos de ingestión registrados.",
        "closure_unavailable": "(informe de cierre no disponible: {error})",
        "h_vitality": "## Vitalidad del contexto",
        "th_vitality": "| Contexto | Actualizado | Ventana (días) | Vitalidad | Hub |",
        "empty_vitality": "| No hay hubs de contexto registrados. | - | - | - | - |",
        "h_karma": "## Karma y vitalidad (gamificación)",
        "karma_summary": "Eventos de puntuación: {n} | karma total (con decaimiento): {total}.",
        "th_karma": "| Dimensión | Puntos |",
        "empty_karma": "No hay eventos de puntuación registrados (score-events.jsonl vacío o ausente).",
        "h_links": "## Enlaces para retomar",
        "link_wiki": "Wiki",
        "link_log": "Registro",
        "link_coverage": "Cobertura",
        "link_coverage_meth": "Cobertura metodológica",
        "link_operational_pass": "Pasada operativa",
        "vit_fresh": "vigente",
        "vit_stale": "desactualizado",
        "vit_undetermined": "indeterminado",
        "no_state": "sin estado",
        "no_date": "sin fecha",
    },
    "pt": {
        "purpose": "cockpit de retomada operacional diaria da wiki",
        "title": "Operacao - {repo}",
        "owner": "Dono: {owner}.",
        "updated": "Atualizado em: {now}.",
        "h_state": "## Estado agora",
        "git_state_hint": "- Estado Git atual: verifique ao vivo com `git status --short --branch` e o PR antes de agir; commit e branch nao sao versionados no cockpit porque ficam obsoletos apos merge.",
        "generated_by": "- Gerado por `wiki operation-compile`; o conteudo deterministico do cockpit e verificado no CI via `--check`.",
        "biggest_risk": "- Maior risco: consolidar memoria canonica sem PR ou sem fonte linkada.",
        "h_decisions": "## Decisoes pendentes",
        "th_decisions": "| Decisao | Contexto | Fonte |",
        "empty_decisions": "| Sem decisoes pendentes registradas. | - | - |",
        "h_actions": "## Acoes do dono ({owner})",
        "th_actions": "| Acao | Contexto | Estado | Fonte |",
        "empty_actions": "| Sem acoes abertas registradas. | - | - | - |",
        "h_queue": "## Fila de acoes pendentes",
        "queue_listed": "Identificadores derivados das páginas de ação ([fila]({pending_path})):",
        "empty_queue": "Sem acoes pendentes registradas.",
        "consolidation_pending": "- Fontes aguardando consolidacao: {count} — ver `wiki consolidate`.",
        "consolidation_unavailable": "- Fontes aguardando consolidacao: indisponivel — ver `wiki consolidate`.",
        "h_alerts": "## Alertas",
        "alert_stale": "- A pagina de operacao fica stale apos 1 dia.",
        "alert_quadrants": "- Eventos de ingestao relevantes devem declarar quatro quadrantes ou ausencia explicita.",
        "alert_pii": "- Dados pessoais (PII: nomes, valores, CPF/CNPJ, contrapartes) sao bem-vindos na wiki privada; redigir so antes de exportar/publicar.",
        "alert_secrets": "- Segredos de acesso (tokens, senhas, chaves, cookies) nunca entram em lugar nenhum.",
        "alert_stale_contexts": "- Contextos stale para revisar: {contexts}.",
        "h_closure": "## Fechamento da ingestao",
        "closure_intro": "Sinal honesto: fonte ingerida so vale quando o evento e fechado (consolidado na memoria canonica). 0 fonte sem evento fechado = saudavel.",
        "th_closure": "| Metrica | Valor |",
        "closure_events_closed": "| Eventos de ingestao fechados | {closed}/{total} |",
        "closure_sources_closed": "| Fontes ingeridas com evento fechado | {closed}/{total} |",
        "closure_sources_gap": "| Fontes ingeridas SEM evento fechado (0 = saudavel) | {gap} |",
        "closure_compression": "| Compressao candidatos -> alvos | {candidates} -> {targets} ({ratio} por alvo) |",
        "closure_report_link": "- Relatorio detalhado: `wiki ingestion-closure-report`.",
        "closure_empty": "Sem eventos de ingestao registrados ainda.",
        "closure_unavailable": "(relatorio de closure indisponivel: {error})",
        "h_vitality": "## Vitalidade dos contextos",
        "th_vitality": "| Contexto | Atualizacao | Janela (dias) | Vitalidade | Hub |",
        "empty_vitality": "| Sem hubs de contexto registrados. | - | - | - | - |",
        "h_karma": "## Karma e vitalidade (gamificacao)",
        "karma_summary": "Eventos de score: {n} | karma total (com decaimento): {total}.",
        "th_karma": "| Dimensao | Pontos |",
        "empty_karma": "Sem eventos de score registrados (score-events.jsonl vazio/ausente).",
        "h_links": "## Links de retomada",
        "link_wiki": "Wiki", "link_log": "Log",
        "link_coverage": "Cobertura", "link_coverage_meth": "Cobertura metodologia",
        "link_operational_pass": "Passagem operacional",
        "vit_fresh": "fresca", "vit_stale": "stale", "vit_undetermined": "indeterminada",
        "no_state": "sem estado",
        "no_date": "sem data",
    },
    "en": {
        "purpose": "daily operational resume cockpit of the wiki",
        "title": "Operations - {repo}",
        "owner": "Owner: {owner}.",
        "updated": "Updated at: {now}.",
        "h_state": "## Current state",
        "git_state_hint": "- Current Git state: check live with `git status --short --branch` and the PR before acting; commit and branch are not versioned in the cockpit because they go stale after merge.",
        "generated_by": "- Generated by `wiki operation-compile`; the cockpit's deterministic content is verified in CI via `--check`.",
        "biggest_risk": "- Biggest risk: consolidating canonical memory without a PR or a linked source.",
        "h_decisions": "## Pending decisions",
        "th_decisions": "| Decision | Context | Source |",
        "empty_decisions": "| No pending decisions recorded. | - | - |",
        "h_actions": "## Owner actions ({owner})",
        "th_actions": "| Action | Context | State | Source |",
        "empty_actions": "| No open owner actions recorded. | - | - | - |",
        "h_queue": "## Pending action queue",
        "queue_listed": "Identifiers derived from action pages ([queue]({pending_path})):",
        "empty_queue": "No pending actions recorded.",
        "consolidation_pending": "- Sources awaiting consolidation: {count} — see `wiki consolidate`.",
        "consolidation_unavailable": "- Sources awaiting consolidation: unavailable — see `wiki consolidate`.",
        "h_alerts": "## Alerts",
        "alert_stale": "- The operations page goes stale after 1 day.",
        "alert_quadrants": "- Relevant ingestion events must declare the four quadrants or explicit absence.",
        "alert_pii": "- Personal data (PII: names, amounts, tax IDs, counterparties) is welcome in the private wiki; redact only before exporting/publishing.",
        "alert_secrets": "- Access secrets (tokens, passwords, keys, cookies) never go anywhere.",
        "alert_stale_contexts": "- Stale contexts to review: {contexts}.",
        "h_closure": "## Ingestion closure",
        "closure_intro": "Honest signal: an ingested source only counts once its event is closed (consolidated into canonical memory). 0 sources without a closed event = healthy.",
        "th_closure": "| Metric | Value |",
        "closure_events_closed": "| Closed ingestion events | {closed}/{total} |",
        "closure_sources_closed": "| Ingested sources with a closed event | {closed}/{total} |",
        "closure_sources_gap": "| Ingested sources WITHOUT a closed event (0 = healthy) | {gap} |",
        "closure_compression": "| Candidate -> target compression | {candidates} -> {targets} ({ratio} per target) |",
        "closure_report_link": "- Detailed report: `wiki ingestion-closure-report`.",
        "closure_empty": "No ingestion events recorded yet.",
        "closure_unavailable": "(closure report unavailable: {error})",
        "h_vitality": "## Context vitality",
        "th_vitality": "| Context | Updated | Window (days) | Vitality | Hub |",
        "empty_vitality": "| No context hubs recorded. | - | - | - | - |",
        "h_karma": "## Karma and vitality (gamification)",
        "karma_summary": "Score events: {n} | total karma (with decay): {total}.",
        "th_karma": "| Dimension | Points |",
        "empty_karma": "No score events recorded (score-events.jsonl empty/absent).",
        "h_links": "## Resume links",
        "link_wiki": "Wiki", "link_log": "Log",
        "link_coverage": "Coverage", "link_coverage_meth": "Methodology coverage",
        "link_operational_pass": "Operational pass",
        "vit_fresh": "fresh", "vit_stale": "stale", "vit_undetermined": "undetermined",
        "no_state": "no state",
        "no_date": "no date",
    },
}


def _cs(language: str) -> dict[str, str]:
    """Cockpit string table for the language (fallback en)."""
    return COCKPIT_STRINGS.get(language, COCKPIT_STRINGS["en"])


def stable_cockpit_view(page: str) -> str:
    """Deterministic view of the cockpit for --check.

    Keeps everything that comes from the CONTENT of the memory tree and removes
    whatever depends on date, git state or karma/score. Covers the whole body (stable
    frontmatter, Current state, Decisions, Actions, Queue, Alerts, Links), not just
    3 sections. Commit hash equality is NOT required (by design: the recompile commit
    cannot contain its own hash, and merge commits always differ); the gate is the content.
    """
    out: list[str] = []
    in_fm = False
    fm_closed = False
    in_volatile_section = False
    for line in page.splitlines():
        if not fm_closed and line.strip() == "---":
            in_fm = not in_fm
            if not in_fm:
                fm_closed = True
            out.append(line)
            continue
        if in_fm:
            key = line.split(":", 1)[0].strip() if ":" in line else ""
            if key in VOLATILE_FRONTMATTER_KEYS:
                continue
            out.append(line)
            continue
        if line.startswith("## "):
            header = line[3:].strip()
            in_volatile_section = header.startswith(VOLATILE_SECTIONS)
            if in_volatile_section:
                continue
            out.append(line)
            continue
        if in_volatile_section:
            continue
        if line.startswith(VOLATILE_BODY_PREFIXES):
            continue
        out.append(line)
    return "\n".join(out).strip()


def page_sections(page: str) -> dict[str, str]:
    blocks: dict[str, str] = {}
    current: str | None = None
    buf: list[str] = []
    for line in page.splitlines():
        if line.startswith("## "):
            if current is not None:
                blocks[current] = "\n".join(buf).strip()
            current = line[3:].strip()
            buf = []
        elif current is not None:
            buf.append(line)
    if current is not None:
        blocks[current] = "\n".join(buf).strip()
    return blocks


def checked_section_prefixes(language: str) -> tuple[str, ...]:
    """Header prefixes of the deterministic sections in the active language.

    Derived from the string table ("## Header" / "## Header ({owner})" shapes),
    so the per-section drift check works for every supported language.
    """
    s = _cs(language)
    prefixes: list[str] = []
    for key in CHECKED_SECTION_KEYS:
        header = s[key]
        if header.startswith("## "):
            header = header[3:]
        prefixes.append(header.split("{", 1)[0].rstrip(" ("))
    return tuple(prefixes)


def checked_sections(page: str, language: str) -> dict[str, str]:
    prefixes = checked_section_prefixes(language)
    return {
        header: body
        for header, body in page_sections(page).items()
        if header.startswith(prefixes)
    }


def first_h1(text: str) -> str:
    for line in text.splitlines():
        match = H1_RE.match(line)
        if match:
            return match.group(1)
    return ""


def first_state(text: str) -> str:
    return legacy_action_state_from_body(text)


def _action_body_state(text: str) -> str:
    _values, body = parse_structured_frontmatter(text)
    return legacy_action_state_from_body(body)


def _clean_title(title: str) -> str:
    """Strip a leading "Decisao - "/"Decision - "/"Acao - "/"Action - " prefix
    and any markdown links."""
    title = TITLE_PREFIX_RE.sub("", title)
    title = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", title)
    return title.strip()


@dataclass(frozen=True)
class Decision:
    page_id: str
    title: str
    context: str
    rel_link: str


@dataclass(frozen=True)
class Action:
    page_id: str
    title: str
    context: str
    state: str
    rel_link: str


def _rel_to_page_dir(path: Path, page_dir: Path) -> str:
    """Link target relative to the cockpit page's directory (POSIX)."""
    return Path(os.path.relpath(path, page_dir)).as_posix()


# Sibling pages that live next to decision/action items but are not items
# themselves. Superset (pt + en) for compatibility with localized repos.
NON_ITEM_BASENAMES = frozenset({"index.md", "concluidas.md", "completed.md"})
NON_PENDING_DECISION_STATUS_SLUGS = frozenset(
    {
        "active",
        "ativa",
        "ativo",
        "closed",
        "complete",
        "completed",
        "concluida",
        "concluido",
        "concluded",
        "decided",
        "decidida",
        "decidido",
        "done",
        "resolved",
        "resolvida",
        "resolvido",
    }
)
NON_PENDING_DECISION_STATUS_PREFIXES = (
    "closed_at_",
    "closed_em_",
    "completed_at_",
    "completed_em_",
    "concluida_at_",
    "concluida_em_",
    "concluido_at_",
    "concluido_em_",
    "concluded_at_",
    "concluded_em_",
    "decided_at_",
    "decided_em_",
    "decidida_at_",
    "decidida_em_",
    "decidido_at_",
    "decidido_em_",
    "done_at_",
    "done_em_",
    "resolved_at_",
    "resolved_em_",
    "resolvida_at_",
    "resolvida_em_",
    "resolvido_at_",
    "resolvido_em_",
)
def _status_slug(status: str) -> str:
    from wiki_core.action_state import normalize_status_label
    return normalize_status_label(status)


def _decision_is_pending(values: dict[str, str], text: str) -> bool:
    status = str(values.get("status") or first_state(text) or "").strip()
    if not status:
        return False
    slug = _status_slug(status)
    return slug not in NON_PENDING_DECISION_STATUS_SLUGS and not any(
        slug.startswith(prefix) for prefix in NON_PENDING_DECISION_STATUS_PREFIXES
    )


def _projected_link(label: str, target: str, fields: list[str]) -> str:
    from wiki_core.markdown_link_roles import declare_projection
    return declare_projection(f"[{label}]({target})", consumes=fields)


def collect_decisions(paths: WikiPaths) -> list[Decision]:
    decisions_dir = paths.decisions_dir
    if not decisions_dir.is_dir():
        return []
    page_dir = paths.operation_page.parent
    decisions: list[Decision] = []
    for path in sorted(decisions_dir.glob("*.md")):
        if path.name in NON_ITEM_BASENAMES:
            continue
        text = read_page_text(path)
        fm = parse_frontmatter(text)
        page_type = fm.get("page_type")
        # Accept decision pages (and untyped files); skip indexes/other types.
        if page_type is not None and page_type != "decision":
            continue
        if not _decision_is_pending(fm, text):
            continue
        title = _clean_title(first_h1(text)) or path.stem
        decisions.append(
            Decision(
                page_id=fm.get("page_id", path.stem),
                title=title,
                context=fm.get("context", paths.config.default_context),
                rel_link=_rel_to_page_dir(path, page_dir),
            )
        )
    return decisions


def collect_actions(paths: WikiPaths) -> list[Action]:
    page_dir = paths.operation_page.parent
    # The pending-queue file is configurable; skip the known default names too
    # (pt + en superset) for compatibility with localized repos.
    skip = NON_ITEM_BASENAMES | {
        paths.pending_actions_file.name,
        "pendentes.md",
        "pending.md",
    }
    actions: list[Action] = []
    for path in paths.action_files():
        if path.name in skip:
            continue
        text = read_page_text(path)
        fm = parse_frontmatter(text)
        if fm.get("page_type") != "action":
            continue
        resolution = resolve_action_state(fm, legacy_state=_action_body_state(text))
        if resolution.terminal:
            continue
        title = _clean_title(first_h1(text)) or path.stem
        display_state = (
            resolution.state
            if resolution.source == "action_state"
            else resolution.raw
        )
        actions.append(
            Action(
                page_id=fm.get("page_id", path.stem),
                title=title,
                context=fm.get("context", paths.config.default_context),
                # Canonical pages display their machine state. Legacy pages keep
                # their old wording; a truly missing state still renders the
                # language-table fallback.
                state=display_state,
                rel_link=_rel_to_page_dir(path, page_dir),
            )
        )
    return actions


def pending_action_ids(paths: WikiPaths) -> list[str]:
    rows, errors = read_queue(paths.root, config=paths.config, allow_legacy=True)
    if errors:
        raise ValueError("Invalid action queue: " + "; ".join(errors))
    return [row["page_id"] for row in rows]


@dataclass(frozen=True)
class ContextVitality:
    context: str
    rel_link: str
    updated_at: str
    stale_after_days: int | None
    vitality: str


def _vitality_for(updated_at: str, stale_after_days: str, today: dt.date) -> tuple[str, int | None]:
    """Returns a canonical vitality KEY (stale/fresh/undetermined) + window. The
    translation for display happens in build_page via the language table.

    Unlike the canonical `freshness_state`, a window <= 0 stays computable here
    (the hub is judged against its own `updated_at` date) and the unparseable
    verdict is "undetermined"."""
    try:
        stale_after = int(stale_after_days)
    except (ValueError, TypeError):
        return "undetermined", None
    age = age_days(updated_at, today)
    if age is None:
        return "undetermined", None
    return ("stale" if age > stale_after else "fresh"), stale_after


def collect_context_vitality(paths: WikiPaths, today: dt.date) -> list[ContextVitality]:
    rows: list[ContextVitality] = []
    if not paths.memory_root.is_dir():
        return rows
    page_dir = paths.operation_page.parent
    # Editorial vitality only: nested hubs and the root index are included iff
    # explicitly typed context_hub. Never follow directory or file symlinks.
    if any(p.is_symlink() for p in (paths.memory_root, *paths.memory_root.parents)):
        return rows
    indexes = [path for path in wiki_markdown_files(paths.memory_root, wiki_root=paths.root) if path.name == "index.md"]
    for index_path in sorted(indexes):
        fm = parse_frontmatter(read_page_text(index_path))
        if fm.get("page_type") != CONTEXT_HUB_TYPE:
            continue
        updated_at = fm.get("updated_at", "")
        vitality, stale_after = _vitality_for(updated_at, fm.get("stale_after_days", ""), today)
        rows.append(
            ContextVitality(
                context=fm.get("context", index_path.parent.name),
                rel_link=_rel_to_page_dir(index_path, page_dir),
                updated_at=updated_at,
                stale_after_days=stale_after,
                vitality=vitality,
            )
        )
    return rows


def _closure_section_lines(root: Path, config: WikiConfig, s: dict[str, str]) -> list[str]:
    """Deterministic "ingestion closure" section (Phase 4.1 primary metric).

    Built from `build_ingestion_closure_report`, whose inputs are versioned page
    frontmatter only — so the output is reproducible from committed content and
    safe to keep in the --check stable view. On any read error we degrade to an
    explicit "report unavailable" line rather than crashing the cockpit — and
    never fake a healthy "no ingestion events" state.
    """
    lines = ["", s["h_closure"], ""]
    try:
        summary = build_ingestion_closure_report(root, config)["summary"]
    except Exception as exc:  # noqa: BLE001 - degrade, but say WHY
        lines.append(s["closure_unavailable"].format(error=f"{type(exc).__name__}: {exc}"))
        return lines
    if not summary or int(summary["events_total"]) == 0:
        lines.append(s["closure_empty"])
        return lines
    lines.append(s["closure_intro"])
    lines += ["", s["th_closure"], "| --- | ---: |"]
    lines.append(
        s["closure_events_closed"].format(
            closed=int(summary["events_closed"]), total=int(summary["events_total"])
        )
    )
    lines.append(
        s["closure_sources_closed"].format(
            closed=int(summary["ingested_sources"])
            - int(summary["ingested_sources_without_closed_event"]),
            total=int(summary["ingested_sources"]),
        )
    )
    lines.append(
        s["closure_sources_gap"].format(
            gap=int(summary["ingested_sources_without_closed_event"])
        )
    )
    lines.append(
        s["closure_compression"].format(
            candidates=int(summary["candidate_total"]),
            targets=int(summary["consolidated_targets"]),
            ratio=summary["candidate_units_per_target"],
        )
    )
    lines.append("")
    lines.append(s["closure_report_link"])
    return lines


def build_page(root: Path, config: WikiConfig, *, generated_at: dt.datetime | None = None) -> str:
    """Compile the cockpit Markdown for ``root`` using ``config``.

    ``root`` is injectable so this can run against a minimal repo in tests.
    """
    paths = WikiPaths(root, config)
    now = (generated_at or dt.datetime.now()).replace(microsecond=0)
    today = now.date()
    owner_label = config.owner_label
    repo_id = config.repo_id

    s = _cs(config.language)
    decisions = collect_decisions(paths)
    actions = collect_actions(paths)
    pending_ids = pending_action_ids(paths)
    vitality = collect_context_vitality(paths, today)

    # The page id is derived from the configured cockpit filename, so localized
    # repos keep generating their localized ids (e.g. operacao-* vs operations-*).
    page_id_prefix = Path(config.paths["operation_page"]).stem
    lines: list[str] = [
        "---",
        f"page_id: {page_id_prefix}-{config.repo_id}",
        "page_type: dashboard",
        f"context: {config.default_context}",
        f"visibility: {config.default_visibility}",
        f"updated_at: {today.isoformat()}",
        "stale_after_days: 1",
        "sources_policy: memorias_logs_git_e_artefatos_derivados",
        f"gate: {config.approval.get('gate', 'github_pr')}",
        "sensitive_data_policy: private_sensitive_allowed",
        f"purpose: {s['purpose']}",
        f"moc_parent: {config.paths['memory_root']}/index.md",
        *yaml.safe_dump({'projection_inputs':[
            *([{'paths':['wiki.config.yaml'],'fields':['body']}] if (root/'wiki.config.yaml').is_file() else []),
            {'page_types':[None,'decision'],'path_prefix':paths.rel(paths.decisions_dir),'path_depth':1,
             'exclude_names':sorted(NON_ITEM_BASENAMES),'fields':['page_id','page_type','status']},
            {'page_types':[None,'decision'],'path_prefix':paths.rel(paths.decisions_dir),'path_depth':1,
             'exclude_names':sorted(NON_ITEM_BASENAMES),'fields':['body','context'],
             'status_excludes':sorted(set(NON_PENDING_DECISION_STATUS_SLUGS)|{''}),
             'status_exclude_prefixes':list(NON_PENDING_DECISION_STATUS_PREFIXES)},
            {'page_types':['action'],**paths.collection_selector('actions_dirname'),
             'exclude_names':sorted(NON_ITEM_BASENAMES|{paths.pending_actions_file.name,'pendentes.md','pending.md'}),
             'fields':['page_type','action_state']},
            {'page_types':['action'],**paths.collection_selector('actions_dirname'),
             'exclude_names':sorted(NON_ITEM_BASENAMES|{paths.pending_actions_file.name,'pendentes.md','pending.md'}),
             'fields':['body','context','page_id'],'action_state_excludes':['done','cancelled']},
            {'page_types':['action'],**paths.collection_selector('actions_dirname'),
             'exclude_names':sorted(NON_ITEM_BASENAMES|{paths.pending_actions_file.name,'pendentes.md','pending.md'}),
             'fields':['status'],'missing_fields':['action_state']},
            {'page_types':['action'], **paths.collection_selector('actions_dirname'),
             'fields':['page_id','page_type','title','action_state','state','status',
                       'next_action','blocker_reason','blocked_by','completed_at',
                       'completion_receipt','cancellation_receipt']},
            {'page_types':['action'], **paths.collection_selector('actions_dirname'),
             'fields':['body'], 'missing_fields':['action_state']},
            {'page_types':['source'],**paths.collection_selector('sources_dirname'),
             'fields':['page_id','ingestion_state']},
            {'page_types':[],'path_prefix':paths.rel(paths.ingest_events_dir),
             'exclude_names':['index.md','README.md','readme.md'],
             'fields':['page_type','event_id','page_id','source_id','source_refs','source_ref',
                'consolidated_into','claims','decisions','actions','body']},
            {'page_types':['context_hub'],'path_prefix':paths.rel(paths.memory_root),
             'file_names':['index.md'],'fields':['context','updated_at','stale_after_days']},
        ]},sort_keys=False).rstrip().splitlines(),
        "---",
        "",
        f"# {s['title'].format(repo=repo_id)}",
        "",
        s["owner"].format(owner=owner_label),
        s["updated"].format(now=now.isoformat(sep=' ', timespec='minutes')),
        "",
        s["h_state"],
        "",
        s["git_state_hint"],
        s["generated_by"],
        s["biggest_risk"],
        "",
        s["h_decisions"],
        "",
        s["th_decisions"],
        "| --- | --- | --- |",
    ]

    if decisions:
        for decision in decisions:
            lines.append(
                f"| {_projected_link(decision.title, decision.rel_link, ['body', 'status', 'context', 'page_id', 'page_type'])} | {decision.context} | "
                f"`{decision.page_id}` |"
            )
    else:
        lines.append(s["empty_decisions"])

    lines += [
        "",
        s["h_actions"].format(owner=owner_label),
        "",
        s["th_actions"],
        "| --- | --- | --- | --- |",
    ]

    if actions:
        for action in actions:
            state = action.state or s["no_state"]
            lines.append(
                f"| {_projected_link(action.title, action.rel_link, ['body', 'action_state', 'status', 'context', 'page_id', 'page_type'])} | {action.context} | {state} | "
                f"{_projected_link(action.page_id, action.rel_link, ['page_id'])} |"
            )
    else:
        lines.append(s["empty_actions"])

    lines += [
        "",
        s["h_queue"],
        "",
    ]
    if pending_ids:
        pending_rel = _rel_to_page_dir(paths.pending_actions_file, paths.operation_page.parent)
        lines.append(s["queue_listed"].format(pending_path=pending_rel))
        lines.append("")
        for action_id in pending_ids:
            lines.append(f"- `{action_id}`")
    else:
        lines.append(s["empty_queue"])

    lines += [
        "",
        s["h_alerts"],
        "",
        s["alert_stale"],
        s["alert_quadrants"],
        s["alert_pii"],
        s["alert_secrets"],
    ]
    stale_contexts = [row for row in vitality if row.vitality == "stale"]
    if stale_contexts:
        rendered = ", ".join(sorted(row.context for row in stale_contexts))
        lines.append(s["alert_stale_contexts"].format(contexts=rendered))
    # Consolidation backlog (volatile: derived cache is local-only). Keeps the
    # "ingesting = integrating" loop visible on every daily resume.
    try:
        consolidation_count = len(pending_consolidations(root, config))
    except Exception:
        lines.append(s["consolidation_unavailable"])
    else:
        lines.append(s["consolidation_pending"].format(count=consolidation_count))

    # PRIMARY HONEST METRIC (Phase 4.1): ingestion closure. The karma score left
    # the cockpit; closure takes its place. This is DETERMINISTIC — derived from
    # VERSIONED page frontmatter (source pages + ingestion-event pages), not from
    # the gitignored derived cache — so it stays IN the --check stable view: a
    # divergence between committed cockpit and recompile is a real signal, not
    # churn. "0 sources without a closed event" is the healthy target.
    lines += _closure_section_lines(root, config, s)

    lines += [
        "",
        s["h_vitality"],
        "",
        s["th_vitality"],
        "| --- | --- | --- | --- | --- |",
    ]
    if vitality:
        for row in vitality:
            window = "-" if row.stale_after_days is None else str(row.stale_after_days)
            updated = row.updated_at or s["no_date"]
            vit = s.get(f"vit_{row.vitality}", row.vitality)
            lines.append(
                f"| {row.context} | {updated} | {window} | {vit} | "
                f"{_projected_link(row.rel_link, row.rel_link, ['context', 'updated_at', 'stale_after_days', 'page_type'])} |"
            )
    else:
        lines.append(s["empty_vitality"])

    # Operational karma (gamification, opt-in via config.karma.enabled). When the
    # repo disables karma, the cockpit omits the whole score section. The karma
    # heading is already a VOLATILE_SECTION, so the --check stable view is
    # unaffected either way.
    if config.karma_enabled:
        # Read the live ledger (gitignored) or the versioned mirror (clean clone/CI).
        events = load_events(resolve_events_path(paths.derived_root))
        karma = compute_karma(events)
        lines += [
            "",
            s["h_karma"],
            "",
        ]
        if events:
            lines.append(s["karma_summary"].format(n=len(events), total=round(float(karma["total"]), 2)))
            lines += ["", s["th_karma"], "| --- | --- |"]
            for dim, points in sorted(karma["by_dimension"].items(), key=lambda kv: kv[1], reverse=True):
                if points:
                    lines.append(f"| {dim} | {round(float(points), 2)} |")
        else:
            lines.append(s["empty_karma"])

    # Resume links: labels are the repo-relative paths, targets are relative to
    # the cockpit page's directory — both derived from the configured layout.
    page_dir = paths.operation_page.parent
    # A wiki that closed its log (`require_log_update: false`) sends no reader there.
    log_open = config.approval.get("require_log_update", True) is not False
    coverage_matrix = root / str(config.coverage["coverage_matrix_page"])
    resume_targets = tuple(target for target in (
        ("link_wiki", paths.memory_root / "index.md"),
        ("link_log", paths.log_page),
        ("link_operational_pass", paths.operational_pass_page),
        ("link_coverage", root / config.paths["wiki_coverage_page"]),
        # No check asks for this page, so a new wiki may not have it.
        *([("link_coverage_meth", coverage_matrix)] if coverage_matrix.is_file() else ()),
    ) if log_open or target[0] != "link_log")
    lines += ["", s["h_links"], ""]
    for label_key, target_path in resume_targets:
        from wiki_core.markdown_link_roles import declare_link_role
        lines.append(
            f"- {s[label_key]}: "
            + declare_link_role(f"[{paths.rel(target_path)}]({_rel_to_page_dir(target_path, page_dir)})",'navigation')
        )
    lines.append("")
    return "\n".join(lines)


def page_problem(root: Path, config: WikiConfig) -> str | None:
    """Why the committed cockpit is not the one of these pages, or ``None`` when it is."""
    paths = WikiPaths(root, config)
    target = paths.operation_page
    if (text := short_text(target)) is not None:
        return short_text_problem(paths.rel(target), text, "operation-compile")
    page = build_page(root, config)
    if not target.exists():
        return f"{paths.rel(target)}: missing"
    if stable_cockpit_view(page) != stable_cockpit_view(read_page_text(target)):
        return (f"{paths.rel(target)} out of date: recompile with {runs_here('`wiki operation-compile --write`')} "
                "(the cockpit's deterministic content diverges from a recompile at HEAD).")
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--write", action="store_true")
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if the cockpit's deterministic content diverges from a recompile at HEAD",
    )
    args = parser.parse_args()
    config = load_config(ROOT)
    paths = WikiPaths(ROOT, config)
    target = paths.operation_page
    rel_target = paths.rel(target)
    if args.check:
        problem = page_problem(ROOT, config)
        if problem:
            print(problem, file=sys.stderr)
            return 1
        print(checked(rel_target, target, f"{rel_target}: cockpit deterministic content equal to a recompile at HEAD."))
        return 0
    if args.write and short_text(target) is not None:
        print(not_written(rel_target, "operation-compile"), file=sys.stderr)
        return 1
    page = build_page(ROOT, config)
    if args.write:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(page, encoding="utf-8")
        # Stewardship: recompiling the cockpit generates a score-event (idempotent per day),
        # only where karma is on: with `karma.enabled: false` nothing is scored (kit issue #513).
        # event_type is FROZEN ledger vocabulary (score-events.jsonl); do not localize.
        if config.karma_enabled:
            record_event(
                paths.derived_root / "score-events.jsonl",
                event_type="recompilar_pagina_antiga",
                actor=config.owner_label,
                context=config.default_context,
                dedup_key=f"recompile-cockpit:{dt.date.today().isoformat()}",
            )
        print(rel_target)
        return 0
    print(page)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
