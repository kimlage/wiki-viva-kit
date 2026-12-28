"""What each problem of the wiki check says to a person, in the language of the wiki.

The checks keep the exact English messages that other tools read. This module
turns one of them into the page, the line, what is wrong and how to fix it. A
message that no rule knows is shown as it came, so nothing is ever left out.

Use that asked for it: whoever kept a wiki in another language had to know the
kit to act on ``claims references missing page_id``.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from wiki_core.check_reasons import reason_in
from wiki_core.command_names import runs_here
from wiki_core.config import SUPPORTED_LANGUAGES
from wiki_core.detectors import contains_secret_structure
from wiki_core.today_answers import replace_answers


@dataclass(frozen=True)
class Problem:
    """One message of a check, ready to be shown."""

    path: str
    line: int | None
    code: str
    what: str
    how: str
    detail: str


@dataclass(frozen=True)
class Rule:
    code: str
    how: str
    pattern: re.Pattern[str]


# In a pattern, ``path`` and ``line`` say where the problem is. Without a line,
# the first one that has the text of ``target`` is shown, or the one of the
# header that declares ``field``. The other groups only fill the sentence.
def _rules(*rows: tuple[str, str, str]) -> tuple[Rule, ...]:
    return tuple(Rule(code, how, re.compile(pattern, re.DOTALL)) for code, how, pattern in rows)


# The audit writes a sentence and the code of the receipt, the queue only the code.
_MESSAGE_WITH_CODE = r"(?:[^\[\]]* \[)?(?P<reason>{})\]?"

RULES = _rules(
    # Header and fields.
    ("header_unreadable", "header", r"invalid YAML header: (?P<reason>.+)"),
    ("header_unreadable", "header", r"(?P<reason>missing frontmatter block|unterminated frontmatter block)"),
    ("header_unreadable", "header", r"invalid (?:queue )?frontmatter(?P<reason>)"),
    ("header_line", "header", r"invalid frontmatter line: (?P<target>.*)"),
    ("yaml_unreadable", "yaml", r"invalid YAML: (?P<reason>.+)"),
    # The commands of the actions read every page, and give the code to one that has no action.
    ("not_utf8", "encoding", _MESSAGE_WITH_CODE.format("invalid_action_utf8") + r"|this file is not valid UTF-8"),
    ("future_date", "date", r"updated_at (?P<value>\S+) is in the future \(today is (?P<today>\S+)\)"),
    ("dates_invalid", "date", r"invalid (?:operation )?updated_at or stale_after_days"),
    ("field_missing", "field_add",
     r"missing keys: (?P<fields>.+)|missing required shape (?:field|alternative) `(?P<fields2>.+)`"
     r"|missing declared pack field `(?P<fields3>.+)`|missing (?P<fields4>purpose)"),
    ("field_choice", "value", r"(?P<field>[\w.-]+) must be one of (?P<value>.+)"),
    ("field_kind", "value",
     r"(?P<field>[\w.-]+) must be (?P<kind>a non-empty string|an ISO date|an ISO date or offset instant|a list"
     r"|an object|boolean-like)"),
    ("field_fixed", "value", r"`(?P<field>[^`]+)` must remain `(?P<value>.*)` for this page type"),
    ("field_fixed", "value", r"(?P<field>page_type|stale_after_days) must be `?(?P<value>\w+)`?"),
    ("type_unknown", "type", r"page_type `(?P<value>.*)` is not declared in wiki\.page-types\.yaml"),
    ("type_folder", "move", r"page_type `(?P<value>.*)` not allowed in .+"),
    ("section_missing", "section", r"missing required section `(?P<value>.*)`"),
    ("page_missing", "page_create", r"missing primary page"),
    ("page_id_repeated", "page_id",
     r"duplicate page_id `(?P<target>.*?)` also in (?P<other>.+)|duplicate page_id(?P<other2>)"),
    ("page_id_invalid", "page_id_shape", r"invalid page_id"),
    ("types_file", "types_file",
     r"(?P<reason>missing page type registry|schema_version must be .+|active experience-pack page types .+"
     r"|page_type `(?P<target>.*?)` (?:has|template|installed pack) .+)"),
    ("shape_contract", "types_file", r"(?P<reason>invalid required frontmatter alternative contract)"),
    ("context_hub", "hub",
     r"(?P<reason>multiple context hubs: .+|no root context hub|unsafe context hub path|cyclic context hub ancestry: .+"
     r"|unsafe editorial context identity)"),
    ("queue_page", "queue_page",
     r"(?:pointer contains unsupported or materialized metadata|queue must contain only the exact derived pointer"
     r"|invalid queue path)|pending queue path .+"),
    ("outside", "outside",
     r"nested repository must be inspected separately|invalid (?:primary page )?path.*|invalid configured path for audit"
     r"|[^:]*crosses a (?:nested )?repository or symlink boundary|nested repository or symlink boundary limits .+"
     r"|configured audit location is invalid|symlink memory cannot establish freshness evidence"),
    ("no_repository", "repository", r"this folder is not in a Git repository"),
    ("no_inventory", "git_status", r"Git did not say which files this wiki has"),
    ("closed", "permission", r"no permission to open it, so what it has was not read"),
    # Links and references.
    ("section_link_broken", "section_link_closest",
     r"markdown link section does not exist: `(?P<target>[^`]*)`; the closest is (?P<closest>`[^`]*`)"),
    ("section_link_broken", "section_link", r"markdown link section does not exist: `(?P<target>[^`]*)`"),
    ("link_broken", "link", r"markdown link target does not exist: `(?P<target>.*)`"),
    ("path_not_link", "make_link",
     r"local path must be a markdown link(?:, not inline code)?: `(?P<target>.*)`"
     r"|command mentions local path without same-line link: `(?P<target2>.*)`"),
    ("path_of_one_computer", "make_link",
     r"absolute local source path must be a markdown link: `(?P<target>.*)`"
     r"|path traversal to home Downloads is not portable"),
    ("old_path", "old_path", r"old docs path (?P<reason>is still tracked|reference outside migration history)"),
    ("concept_without_link", "make_link",
     r"operational concepts without links to `(?P<target>.*)`: (?P<value>.+)"),
    ("config_value", "config",
     r"(?P<reason>configured operational concept audit page does not exist|operational concept target is empty"
     r"|operational concept target does not exist: .+)"),
    ("reference_missing", "reference",
     r"(?P<field>[\w.\[\]-]+) (?:references missing page_id|references missing page|path does not exist:)"
     r" `(?P<target>.*)`"),
    ("reference_shared", "page_id",
     r"(?P<field>[\w.-]+) references page_id `(?P<target>.*)`, which several pages use"),
    ("reference_address", "reference_page",
     r"(?P<field>[\w.-]+) references `(?P<target>.*)`, which is an address and not a page of the memory"),
    ("reference_file", "reference_page",
     r"(?P<field>[\w.-]+) references `(?P<target>.*)`, which is not a page of the memory"),
    ("reference_relative", "reference_root",
     r"(?P<field>[\w.-]+) references `(?P<target>.*)`, which is not written from the root of the repository"),
    ("reference_secret", "secret",
     r"(?P<field>[\w.-]+) references a value that looks like an access secret instead of a page"),
    ("reference_kind", "reference", r"(?P<field>[\w.-]+) target `(?P<target>.*)` has unexpected prefix"),
    ("relation_case", "reference",
     r"(?P<field>relation_cases)\[(?P<value>\d+)\] is incomplete or its target is not a page"),
    ("relation_unusable", "reference",
     r"(?P<reason>[a-z ]+) in (?P<field>[\w.\[\]-]+)"),
    ("requirement", "information",
     r"(?P<reason>information_requirements must .+|(?:information|normative|query) requirement needs .+"
     r"|invalid (?:information|query) .+|consumed_revision must .+|authority format requires .+"
     r"|query authority proof required|invalid relative path|invalid anchored query|query scope must .+"
     r"|bounded query filters required|duplicate query value|ambiguous query selector|secret detected in query input)"),
    ("projection", "information",
     r"(?P<reason>(?:invalid|empty) (?:explicit )?projection .+|projection path depth .+)"),
    ("supersede", "supersede",
     r"(?P<field>supersedes) `(?P<target>.*?)` but (?P<other>.+?) declares superseded_by .+ \(non-reciprocal supersede\)"),
    ("references_waiting", "header",
     r"(?P<value>\d+) reference\(s\) to `(?P<target>.*)` cannot be followed until the header of this page can be read"),
    ("entity_repeated", "entity", r"duplicate entity canonical name `.*?`: (?P<other>(?P<path>.+?) \(`(?P<target>.+?)`\).*)"),
    ("not_a_perspective", "reference",
     r"(?:required )?(?P<field>perspective|[\w.]+) `(?P<target>.*)` is not a perspective page"
     r"|config root_entity\.perspective_bundle\.(?P<field2>\w+) `(?P<target2>.*)` is not a perspective page"),
    ("orphan", "orphan", r"orphan memory page(?: \(no inbound body/frontmatter link\))?"),
    ("unreachable", "reach", r"unreachable from (?P<other>.+)"),
    ("mention", "mention", r"names known entities without a link: (?P<value>(?P<target>.+?) \(.+)"),
    # Secrets and personal data.
    ("secret", "secret",
     r"possible (?P<value>.+) secret \((?P<excerpt>.*)\)"
     r"|public_candidate contains secret (?P<value2>.+) \((?P<excerpt2>.*)\)"),
    ("personal_data", "personal",
     r"PII in (?P<reason>.+) page: (?P<value>.+) \((?P<excerpt>.*)\)"
     r"|PII with private_sensitive_allowed=false: (?P<value2>.+) \((?P<excerpt2>.*)\)"
     r"|public_candidate contains pii (?P<value3>.+) \((?P<excerpt3>.*)\)"),
    ("public_checklist", "public_checklist", r"public_candidate missing publication/redaction checklist"),
    ("promotion", "field_add", r"visibility promotion without required fields: (?P<fields>.+)"),
    # Actions.
    ("action_needs", "action_field",
     r"(?:[\w-]+) action requires `(?P<value>\w+)`"
     r"|missing_(?P<value2>next_action|blocker_reason|completion_receipt|cancellation_receipt|completed_at)"),
    ("action_refuses", "action_state",
     r"(?:[\w-]+) action forbids `(?P<field>\w+)`|only (?:\w+) action may carry `(?P<field2>\w+)`"
     r"|(?P<field3>next_action|blocker_reason|blocked_by|completion_receipt|cancellation_receipt|completed_at)"
     r"_not_allowed|invalid_(?P<field4>blocked_by)"),
    ("action_state", "action_state", r"invalid (?P<field>action_state)|" + _MESSAGE_WITH_CODE.format(
        "invalid_current_action_state|invalid_action_lifecycle_contract")),
    ("action_dialogue", "action_restore", r"invalid_action_dialogue"),
    ("action_history", "action_restore",
     r"`?(?P<field>action_state_history(?:\[\d+\])?)`?:? (?P<reason>.+)"
     r"|(?P<reason2>terminal `(?P<field2>completed_at)` must match its transition receipt instant)"),
    ("action_deleted", "action_retire",
     _MESSAGE_WITH_CODE.format("action_page_deleted") + r"|action missing from current inventory"),
    ("action_no_receipt", "action_tool", _MESSAGE_WITH_CODE.format("missing_action_transition_receipt")),
    ("action_identity", "action_restore",
     _MESSAGE_WITH_CODE.format("action_page_type_changed|action_page_id_changed|ambiguous_base_action_identity")),
    ("action_rewritten", "action_restore",
     _MESSAGE_WITH_CODE.format("action_history_rewritten|terminal_action_receipt_rewritten|action_dialogue_rewritten"
                               "|action_adoption_receipt_deleted|action_adoption_receipt_rewritten")),
    ("action_new_history", "action_new", _MESSAGE_WITH_CODE.format("new_action_history_not_allowed")),
    ("action_base", "action_base",
     _MESSAGE_WITH_CODE.format("invalid_base_action_state|invalid_base_action_history|malformed_base_action")
     + r"|(?P<reason2>base action (?:inventory|blob) unavailable)"),
    ("action_receipt", "action_tool",
     _MESSAGE_WITH_CODE.format(r"\w*action_transition\w*|action_\w+_mismatch|action_updated_at_regressed"
                               r"|invalid_current_action_history|invalid_action_adoption_receipt"
                               r"|consolidation_mixed_body_changes|invalid_body_consolidation")),
    # Sources.
    ("source_transition", "source_tool",
     _MESSAGE_WITH_CODE.format(r"illegal_source_\w+|source_\w+_receipt_required|ambiguous_base_source_identity")),
    ("source_state", "source_state",
     r"(?P<reason>invalid `(?P<field>[^`]+)` value[ ;].+|unknown `(?P<field2>source_lifecycle)` field .+"
     r"|conflicting declarations for `(?P<field3>[^`]+)`; .+|`(?P<field4>\w+)` must .+"
     r"|(?:ingested|blocked) lifecycle requires .+|(?:accepted|reviewed-no-change) adoption requires .+"
     r"|a blocker reason or failed attempt requires .+|never-synced freshness cannot .+)"),
    # Events and what they change.
    ("event_not_integrated", "event",
     r"event has no consolidated_into .+|consolidated_into contains only source identity pages; .+"
     r"|deep read is complete but its event does not say where it was integrated|event without consolidated_into"),
    ("event_no_source", "event_source", r"event without source_ref or source_refs"),
    ("source_no_event", "event_create", r"ingested source without a closed event"),
    ("event_missing", "event_create", r"deep read of `(?P<value>.*)` is complete but has no event"),
    ("request_old", "llm_pass", r"local request `(?P<value>.*)` has to be emitted again"),
    ("event_no_way_back", "event_back",
     r"consolidated_into `(?P<target>.*)` does not reference the source back \(source_refs missing any of: (?P<value>.*)\)"
     r"|queue history does not reference the source back"),
    ("event_history", "config", r"queue history provenance unavailable or invalid"),
    ("event_claims", "event_claims", r"candidate claims present but none linked .+"),
    ("events_folder", "event_folder", r"missing normalized event directory"),
    ("quadrant", "quadrant",
     r"missing quadrants section|missing quadrant `(?P<value>.*)`"
     r"|quadrant `(?P<target>.*)` not filled \(placeholder/empty\)"),
    ("gate_state", "gate_state",
     r"ingestion proposal without gate_state|invalid (?P<field>gate_state) `(?P<value>.*)`"),
    ("closure", "closure",
     r"affected_pages\.must_update present without (?P<field>impact_closure)"
     r"|must_update `(?P<target>.*)` is not closed in impact_closure"
     r"|impact_closure\.(?:no_change|blocked) `(?P<target2>.*)` missing reason"),
    ("deep_read", "llm_pass", r"pending LLM pass in (?P<value>\d+) chunk\(s\) with required_context_pass=true"),
    ("deep_read_file", "llm_file",
     r"(?P<reason>unreadable LLM pass request .+|retained local request has no source capture"
     r"|(?:local )?result cache unavailable or unsafe|local result cache unavailable or unsafe"
     r"|cache result missing `.+`|invalid JSON|missing perspectives object|missing required perspective `.+`"
     r"|perspective `.+` missing status)"),
    # Repetition and quality.
    ("text_repeated", "copy", r"this paragraph is now in (?P<value>\d+) pages \(also (?P<other>.+?)\); .+"),
    ("text_repeated", "copy", r"the same paragraph is in (?P<value>\d+) pages of this subject and type \(also (?P<other>.+)\)"),
    ("thin_page", "thin", r"low information density page"),
    ("exemption_reason", "exemption", r"quality_exempt without quality_exempt_reason"),
    ("no_parent", "parent", r"relation page without parent"),
    ("responsibility_idle", "responsibility", r"responsibility without action"),
    ("action_alone", "action_owner", r"action without responsibility"),
    ("context_no_role", "role", r"context `(?P<target>.*)` without role"),
    ("role_one_way", "role_pair",
     r"role `(?P<value>.*)` and responsibility `(?P<target>.*)` do not name each other"),
    ("too_many", "quality", r"(?P<value>\w+)=(?P<count>\d+) above the limit of (?P<limit>-?\d+)"),
    ("config_value", "config", r"(?P<reason>invalid quality limit for \w+)"),
    # Generated pages, storage, log and freshness.
    ("generated_missing", "generate", r"generated page is missing; run `(?P<command>.+)`"),
    ("generated_missing", "page_create", r"missing operation cockpit"),
    ("generated_old", "generate", r"generated page is out of date; run `(?P<command>.+)`"),
    ("short_text_command", "short_text_command", r"short text does not name the command `(?P<command>.+)`"),
    ("short_text_leftover", "short_text_leftover", r"short text still has `projection_inputs`, which the command wrote"),
    ("short_text_contents", "short_text_contents",
     r"short text still has links with a `(?P<target>.+)` comment, which the command wrote"),
    ("stored_outside", "store",
     r"wiki content must be text; .+|externally catalogued source must remain outside wiki content"),
    ("kit_path", "take_out", r"in the path of a file of the kit that runs"),
    ("kit_same", "take_out_same", r"the same as the file of the kit that runs"),
    ("log", "log", r"[^:]+ changed without updating (?P<path>.+)"),
    ("budget", "stale",
     r"freshness budget exceeded: (?P<value>\d+) stale page\(s\) > budget (?P<limit>\d+) .+"),
    ("config_value", "config",
     r"(?P<reason>audit\.[\w.]+ .+|[\w ]*(?:freshness|query audit|use-scoped)[\w ]* (?:options? )?requires? .+"
     r"|unknown check `.*` in check\.run|\S+ must be a list of relative directory prefixes.*)"),
    # Impact, only when it is turned on.
    ("impact", "impact", r"impacted by changed page\(s\) (?P<other>.+); update it in this diff .+"),
    ("impact", "impact", r"(?P<reason>[^:]+) in freshness impact \((?:.*; )?seed=(?P<other>.+)\)"),
    # The repository of the kit.
    ("command_unknown", "command_row",
     r"undocumented CLI: (?P<value>.+)|documented but nonexistent CLI: (?P<value2>.+)"
     r"|missing command reference page .+"),
    ("prompt", "prompt",
     r"(?P<reason>missing prompt checksums file .+|invalid checksum line .+|prompt not pinned .+"
     r"|prompt checksum mismatch .+|pinned prompt does not exist: .+)"),
    ("methodology", "methodology", r"methodology: (?P<reason>.+)"),
)

WHAT: dict[str, dict[str, str]] = {
    "en": {
        "header_unreadable": "the header of this page cannot be read{reason}",
        "header_line": "this line of the header is not `field: value`: `{target}`",
        "yaml_unreadable": "this file cannot be read{reason}",
        "not_utf8": "this file is not in UTF-8, so part of its text cannot be read",
        "future_date": "`updated_at` is {value}, which is in the future",
        "dates_invalid": "`updated_at` or `stale_after_days` is missing or is not valid",
        "field_missing": "the header does not have {fields}",
        "field_choice": "`{field}` has a value that is not accepted; it can be {value}",
        "field_kind": "`{field}` must be {kind}",
        "field_fixed": "`{field}` must be `{value}` in this page",
        "type_unknown": "the type `{value}` does not exist",
        "type_folder": "a page of type `{value}` cannot be in this folder",
        "section_missing": "the section `{value}` is missing",
        "page_missing": "this page is required and does not exist",
        "page_id_repeated": "another page has the same `page_id`{other}",
        "page_id_invalid": "the `page_id` is missing or has characters that are not accepted",
        "types_file": "the list of page types has a problem: {reason}",
        "shape_contract": "the list of page types has a problem: {reason}",
        "context_hub": "a subject of the wiki does not have one entry page: {reason}",
        "queue_page": "this page may only point to the list of actions, and it has something else",
        "outside": "this path leaves the wiki or enters another repository, so it was not read",
        "no_repository": "this folder is not a copy made with Git, so nothing says which files the wiki has",
        "no_inventory": "Git did not answer which files this wiki has",
        "closed": "whoever runs this command cannot open it, so what it has was not read",
        "link_broken": "the link leads to a file that does not exist: `{target}`",
        "section_link_broken": "the link leads to a section that the page does not have: `{target}`",
        "path_not_link": "the path `{target}` is written as text and nobody can open it",
        "path_of_one_computer": "this path only exists on one computer{target}",
        "old_path": "this uses a folder that the wiki no longer has",
        "concept_without_link": "these terms are not linked to `{target}`: {value}",
        "config_value": "the configuration has a value that cannot be used: {reason}",
        "reference_missing": "`{field}` cites `{target}`, which does not exist",
        "reference_shared": "`{field}` cites `{target}`, and more than one page has this `page_id`",
        "reference_address": "`{field}` cites the address `{target}`, and it only accepts pages of the wiki",
        "reference_file": "`{field}` cites `{target}`, which is not a page of the wiki",
        "reference_relative": "`{field}` cites `{target}` from this folder, and it has to be from the root",
        "reference_secret": "`{field}` has what looks like a password or an access key",
        "reference_kind": "`{field}` cites `{target}`, which is a page of another kind",
        "relation_case": "`{field}` number {value} is incomplete or cites what is not a page",
        "relation_unusable": "`{field}` has a relation that cannot be used: {reason}",
        "requirement": "`information_requirements` has an item that cannot be used: {reason}",
        "projection": "`projection_inputs` has an item that cannot be used: {reason}",
        "supersede": "this page says it replaces `{target}`, but {other} says another page replaced it",
        "references_waiting": "{value} reference(s) to `{target}` wait until the header of this page can be read",
        "entity_repeated": "the same name is in more than one page: {other}",
        "not_a_perspective": "`{field}` cites `{target}`, which is not a perspective page",
        "orphan": "no page leads to this one",
        "unreachable": "nobody gets here starting from {other}",
        "mention": "names pages that exist without a link: {value}",
        "secret": "there is what looks like a password or an access key here ({value}: {excerpt})",
        "personal_data": "there is personal data here ({value}: {excerpt})",
        "public_checklist": "this page is to be published and has no list of what was checked",
        "promotion": "this page was opened to more people and the header does not have {fields}",
        "action_needs": "an action in this state needs `{value}`",
        "action_refuses": "an action in this state cannot have `{field}`",
        "action_state": "the state of the action is not valid or does not match its fields",
        "action_dialogue": "the conversation of the action was changed by hand and cannot be read",
        "action_history": "the history of the action does not add up in `{field}`: {reason}",
        "action_deleted": "an action that was still open was deleted",
        "action_no_receipt": "the action changed without a receipt of the change",
        "action_identity": "the action lost its identity ({reason})",
        "action_rewritten": "what was already recorded in the action was rewritten or deleted ({reason})",
        "action_new_history": "a new action cannot bring a history",
        "action_base": "the action already has a problem on the main branch ({reason})",
        "action_receipt": "the receipt of the action does not match the page ({reason})",
        "source_transition": "the state of the source changed in a way that is not accepted ({reason})",
        "source_state": "the state of the source does not add up: {reason}",
        "event_not_integrated": "what this event brought was not integrated into any page",
        "event_no_source": "this event does not cite the page of its source",
        "event_missing": "the reading of `{value}` is finished and no event records it",
        "source_no_event": "the source is marked as ingested and no integrated event cites it",
        "request_old": "the reading request of `{value}` is in an old format",
        "event_no_way_back": "a page that received this event does not cite its source{target}",
        "event_history": "the page with the history of the queue is missing or not valid",
        "event_claims": "the event lists claims and no claim page is linked",
        "events_folder": "the folder of events does not exist",
        "quadrant": "a quadrant is missing or empty{value}",
        "gate_state": "the proposal does not say in which state it is, or the state is not valid",
        "closure": "this event has to change a page and does not say what was done{target}",
        "deep_read": "the reading of {value} part(s) of this source was not done",
        "deep_read_file": "a file of the reading of sources cannot be used: {reason}",
        "text_repeated": "this paragraph is in {value} pages, also in {other}",
        "thin_page": "the page has almost nothing written",
        "exemption_reason": "the page is excused from a check and does not say why",
        "no_parent": "the page does not say which page it belongs to",
        "responsibility_idle": "no action takes care of this responsibility",
        "action_alone": "this action is not part of any responsibility",
        "context_no_role": "the subject `{target}` has no role",
        "role_one_way": "`{value}` and `{target}` should cite each other, and only one does",
        "too_many": "{count} page(s) in `{value}`, and the limit is {limit}",
        "generated_missing": "this page is generated and does not exist",
        "generated_old": "this page is generated and does not have the latest content",
        "short_text_command": "this short text does not say which command shows the contents of the page",
        "short_text_leftover": "this page has the mark of a short text and still has what the command wrote",
        "short_text_contents": "this page has the mark of a short text and still has contents that the command wrote",
        "stored_outside": "this file is not text and cannot be kept inside the wiki",
        "kit_path": "the kit that this wiki runs has this file, and the command `wiki` uses that one, not this",
        "kit_same": "this file is the same as the one of the kit that this wiki runs, and nobody updates it here",
        "log": "the wiki changed and `{path}` does not tell it",
        "budget": "{value} pages are past their review date, and the limit is {limit}",
        "impact": "this page depends on {other}, which changed",
        "command_unknown": "the list of commands and the folder of commands do not match{value}",
        "prompt": "an instruction for the model changed without being recorded: {reason}",
        "methodology": "something that the methodology asks for is missing: {reason}",
        "other": "{reason}",
        "stopped": "the check of {checks} did not reach the end: {reason}",
    },
    "es": {
        "header_unreadable": "no se puede leer el encabezado de esta página{reason}",
        "header_line": "esta línea del encabezado no es `campo: valor`: `{target}`",
        "yaml_unreadable": "no se puede leer este archivo{reason}",
        "not_utf8": "este archivo no está en UTF-8, así que parte de su texto no se puede leer",
        "future_date": "`updated_at` es {value}, que está en el futuro",
        "dates_invalid": "`updated_at` o `stale_after_days` falta o no es válido",
        "field_missing": "el encabezado no tiene {fields}",
        "field_choice": "`{field}` tiene un valor que no se acepta; puede ser {value}",
        "field_kind": "`{field}` debe ser {kind}",
        "field_fixed": "`{field}` debe ser `{value}` en esta página",
        "type_unknown": "el tipo `{value}` no existe",
        "type_folder": "una página del tipo `{value}` no puede estar en esta carpeta",
        "section_missing": "falta la sección `{value}`",
        "page_missing": "esta página es obligatoria y no existe",
        "page_id_repeated": "otra página tiene el mismo `page_id`{other}",
        "page_id_invalid": "el `page_id` falta o tiene caracteres que no se aceptan",
        "types_file": "la lista de tipos de página tiene un problema: {reason}",
        "shape_contract": "la lista de tipos de página tiene un problema: {reason}",
        "context_hub": "un tema de la wiki no tiene una única página de entrada: {reason}",
        "queue_page": "esta página solo puede apuntar a la lista de acciones, y tiene otra cosa",
        "outside": "esta ruta sale de la wiki o entra en otro repositorio, y por eso no se leyó",
        "no_repository": "esta carpeta no es una copia hecha con Git, así que nada dice qué archivos tiene la wiki",
        "no_inventory": "Git no respondió qué archivos tiene esta wiki",
        "closed": "quien ejecuta este comando no puede abrirlo, y por eso no se leyó lo que tiene",
        "link_broken": "el enlace lleva a un archivo que no existe: `{target}`",
        "section_link_broken": "el enlace lleva a una sección que la página no tiene: `{target}`",
        "path_not_link": "la ruta `{target}` está escrita como texto y nadie puede abrirla",
        "path_of_one_computer": "esta ruta solo existe en un ordenador{target}",
        "old_path": "esto usa una carpeta que la wiki ya no tiene",
        "concept_without_link": "estos términos no tienen enlace a `{target}`: {value}",
        "config_value": "la configuración tiene un valor que no se puede usar: {reason}",
        "reference_missing": "`{field}` cita `{target}`, que no existe",
        "reference_shared": "`{field}` cita `{target}`, y más de una página tiene ese `page_id`",
        "reference_address": "`{field}` cita la dirección `{target}`, y solo acepta páginas de la wiki",
        "reference_file": "`{field}` cita `{target}`, que no es una página de la wiki",
        "reference_relative": "`{field}` cita `{target}` desde esta carpeta, y tiene que ser desde la raíz",
        "reference_secret": "`{field}` tiene lo que parece una contraseña o una clave de acceso",
        "reference_kind": "`{field}` cita `{target}`, que es una página de otra clase",
        "relation_case": "`{field}` número {value} está incompleto o cita algo que no es una página",
        "relation_unusable": "`{field}` tiene una relación que no se puede usar: {reason}",
        "requirement": "`information_requirements` tiene un elemento que no se puede usar: {reason}",
        "projection": "`projection_inputs` tiene un elemento que no se puede usar: {reason}",
        "supersede": "esta página dice que sustituye a `{target}`, pero {other} dice que la sustituyó otra",
        "references_waiting": "{value} referencia(s) a `{target}` esperan hasta que se pueda leer el encabezado",
        "entity_repeated": "el mismo nombre está en más de una página: {other}",
        "not_a_perspective": "`{field}` cita `{target}`, que no es una página de perspectiva",
        "orphan": "ninguna página lleva a esta",
        "unreachable": "nadie llega aquí empezando por {other}",
        "mention": "nombra páginas que existen sin enlace: {value}",
        "secret": "aquí hay lo que parece una contraseña o una clave de acceso ({value}: {excerpt})",
        "personal_data": "aquí hay un dato personal ({value}: {excerpt})",
        "public_checklist": "esta página se va a publicar y no tiene la lista de lo que se revisó",
        "promotion": "esta página se abrió a más personas y el encabezado no tiene {fields}",
        "action_needs": "una acción en este estado necesita `{value}`",
        "action_refuses": "una acción en este estado no puede tener `{field}`",
        "action_state": "el estado de la acción no es válido o no concuerda con sus campos",
        "action_dialogue": "la conversación de la acción se cambió a mano y no se puede leer",
        "action_history": "el historial de la acción no cuadra en `{field}`: {reason}",
        "action_deleted": "se borró una acción que todavía estaba abierta",
        "action_no_receipt": "la acción cambió sin el recibo del cambio",
        "action_identity": "la acción perdió su identidad ({reason})",
        "action_rewritten": "se reescribió o borró lo que ya estaba registrado en la acción ({reason})",
        "action_new_history": "una acción nueva no puede traer un historial",
        "action_base": "la acción ya tiene un problema en la rama principal ({reason})",
        "action_receipt": "el recibo de la acción no concuerda con la página ({reason})",
        "source_transition": "el estado de la fuente cambió de una forma que no se acepta ({reason})",
        "source_state": "el estado de la fuente no cuadra: {reason}",
        "event_not_integrated": "lo que trajo este evento no se integró en ninguna página",
        "event_no_source": "este evento no cita la página de su fuente",
        "event_missing": "la lectura de `{value}` terminó y ningún evento la registra",
        "source_no_event": "la fuente figura como leída y ningún evento integrado la cita",
        "request_old": "el pedido de lectura de `{value}` está en un formato antiguo",
        "event_no_way_back": "una página que recibió este evento no cita su fuente{target}",
        "event_history": "la página con el historial de la cola falta o no es válida",
        "event_claims": "el evento lista afirmaciones y ninguna página de afirmación está enlazada",
        "events_folder": "la carpeta de eventos no existe",
        "quadrant": "falta un cuadrante o está vacío{value}",
        "gate_state": "la propuesta no dice en qué estado está, o el estado no es válido",
        "closure": "este evento tiene que cambiar una página y no dice qué se hizo{target}",
        "deep_read": "no se hizo la lectura de {value} parte(s) de esta fuente",
        "deep_read_file": "un archivo de la lectura de fuentes no se puede usar: {reason}",
        "text_repeated": "este párrafo está en {value} páginas, también en {other}",
        "thin_page": "la página no tiene casi nada escrito",
        "exemption_reason": "la página está dispensada de una comprobación y no dice por qué",
        "no_parent": "la página no dice a qué página pertenece",
        "responsibility_idle": "ninguna acción se ocupa de esta responsabilidad",
        "action_alone": "esta acción no forma parte de ninguna responsabilidad",
        "context_no_role": "el tema `{target}` no tiene ningún papel",
        "role_one_way": "`{value}` y `{target}` deberían citarse entre sí, y solo una lo hace",
        "too_many": "{count} página(s) en `{value}`, y el límite es {limit}",
        "generated_missing": "esta página se genera y no existe",
        "generated_old": "esta página se genera y no tiene el contenido más reciente",
        "short_text_command": "este texto corto no dice qué comando muestra el contenido de la página",
        "short_text_leftover": "esta página tiene la marca de texto corto y todavía tiene lo que escribió el comando",
        "short_text_contents": "esta página tiene la marca de texto corto y todavía tiene contenido que escribió el comando",
        "stored_outside": "este archivo no es texto y no se puede guardar dentro de la wiki",
        "kit_path": "el kit que esta wiki ejecuta ya tiene este archivo, y el comando `wiki` usa el del kit, no este",
        "kit_same": "este archivo es igual al del kit que esta wiki ejecuta, y aquí nadie lo actualiza",
        "log": "la wiki cambió y `{path}` no lo cuenta",
        "budget": "{value} páginas pasaron la fecha de revisión, y el límite es {limit}",
        "impact": "esta página depende de {other}, que cambió",
        "command_unknown": "la lista de comandos y la carpeta de comandos no coinciden{value}",
        "prompt": "una instrucción para el modelo cambió sin quedar registrada: {reason}",
        "methodology": "falta algo que la metodología pide: {reason}",
        "other": "{reason}",
        "stopped": "la comprobación de {checks} no llegó al final: {reason}",
    },
    "pt": {
        "header_unreadable": "não dá para ler o cabeçalho desta página{reason}",
        "header_line": "esta linha do cabeçalho não é `campo: valor`: `{target}`",
        "yaml_unreadable": "não dá para ler este arquivo{reason}",
        "not_utf8": "este arquivo não está em UTF-8, então parte do texto dele não pode ser lida",
        "future_date": "`updated_at` é {value}, que está no futuro",
        "dates_invalid": "`updated_at` ou `stale_after_days` falta ou não é válido",
        "field_missing": "o cabeçalho não tem {fields}",
        "field_choice": "`{field}` tem um valor que não é aceito; pode ser {value}",
        "field_kind": "`{field}` precisa ser {kind}",
        "field_fixed": "`{field}` precisa ser `{value}` nesta página",
        "type_unknown": "o tipo `{value}` não existe",
        "type_folder": "uma página do tipo `{value}` não pode ficar nesta pasta",
        "section_missing": "falta a seção `{value}`",
        "page_missing": "esta página é obrigatória e não existe",
        "page_id_repeated": "outra página tem o mesmo `page_id`{other}",
        "page_id_invalid": "o `page_id` falta ou tem caracteres que não são aceitos",
        "types_file": "a lista de tipos de página tem um problema: {reason}",
        "shape_contract": "a lista de tipos de página tem um problema: {reason}",
        "context_hub": "um assunto da wiki não tem uma única página de entrada: {reason}",
        "queue_page": "esta página só pode apontar para a lista de ações, e tem outra coisa",
        "outside": "este caminho sai da wiki ou entra em outro repositório, e por isso não foi lido",
        "no_repository": "esta pasta não é uma cópia feita com o Git, então nada diz quais arquivos a wiki tem",
        "no_inventory": "o Git não respondeu quais arquivos esta wiki tem",
        "closed": "quem roda este comando não consegue abrir, e por isso o que há ali não foi lido",
        "link_broken": "o link leva a um arquivo que não existe: `{target}`",
        "section_link_broken": "o link leva a uma seção que a página não tem: `{target}`",
        "path_not_link": "o caminho `{target}` está escrito como texto e ninguém consegue abrir",
        "path_of_one_computer": "este caminho só existe em um computador{target}",
        "old_path": "isto usa uma pasta que a wiki não tem mais",
        "concept_without_link": "estes termos estão sem link para `{target}`: {value}",
        "config_value": "a configuração tem um valor que não pode ser usado: {reason}",
        "reference_missing": "`{field}` cita `{target}`, que não existe",
        "reference_shared": "`{field}` cita `{target}`, e mais de uma página tem esse `page_id`",
        "reference_address": "`{field}` cita o endereço `{target}`, e só aceita páginas da wiki",
        "reference_file": "`{field}` cita `{target}`, que não é uma página da wiki",
        "reference_relative": "`{field}` cita `{target}` a partir desta pasta, e precisa ser a partir da raiz",
        "reference_secret": "`{field}` tem o que parece ser uma senha ou uma chave de acesso",
        "reference_kind": "`{field}` cita `{target}`, que é uma página de outro tipo",
        "relation_case": "`{field}` número {value} está incompleto ou cita o que não é uma página",
        "relation_unusable": "`{field}` tem uma relação que não pode ser usada: {reason}",
        "requirement": "`information_requirements` tem um item que não pode ser usado: {reason}",
        "projection": "`projection_inputs` tem um item que não pode ser usado: {reason}",
        "supersede": "esta página diz que substitui `{target}`, mas {other} diz que foi substituída por outra",
        "references_waiting": "{value} referência(s) a `{target}` esperam até dar para ler o cabeçalho desta página",
        "entity_repeated": "o mesmo nome está em mais de uma página: {other}",
        "not_a_perspective": "`{field}` cita `{target}`, que não é uma página de perspectiva",
        "orphan": "nenhuma página leva a esta",
        "unreachable": "ninguém chega aqui a partir de {other}",
        "mention": "cita páginas que existem sem colocar o link: {value}",
        "secret": "aqui há o que parece ser uma senha ou uma chave de acesso ({value}: {excerpt})",
        "personal_data": "aqui há um dado pessoal ({value}: {excerpt})",
        "public_checklist": "esta página vai ser publicada e não tem a lista do que foi conferido",
        "promotion": "esta página foi aberta a mais pessoas e o cabeçalho não tem {fields}",
        "action_needs": "uma ação neste estado precisa de `{value}`",
        "action_refuses": "uma ação neste estado não pode ter `{field}`",
        "action_state": "o estado da ação não é válido ou não combina com os campos dela",
        "action_dialogue": "a conversa da ação foi mudada à mão e não dá para ler",
        "action_history": "o histórico da ação não fecha em `{field}`: {reason}",
        "action_deleted": "uma ação que ainda estava aberta foi apagada",
        "action_no_receipt": "a ação mudou sem o recibo da mudança",
        "action_identity": "a ação perdeu a identidade ({reason})",
        "action_rewritten": "o que já estava registrado na ação foi reescrito ou apagado ({reason})",
        "action_new_history": "uma ação nova não pode trazer um histórico",
        "action_base": "a ação já tem um problema na branch principal ({reason})",
        "action_receipt": "o recibo da ação não combina com a página ({reason})",
        "source_transition": "o estado da fonte mudou de um jeito que não é aceito ({reason})",
        "source_state": "o estado da fonte não fecha: {reason}",
        "event_not_integrated": "o que este evento trouxe não foi integrado a nenhuma página",
        "event_no_source": "este evento não cita a página da fonte dele",
        "event_missing": "a leitura de `{value}` terminou e nenhum evento registra isso",
        "source_no_event": "a fonte está marcada como lida e nenhum evento integrado a cita",
        "request_old": "o pedido de leitura de `{value}` está em um formato antigo",
        "event_no_way_back": "uma página que recebeu este evento não cita a fonte dele{target}",
        "event_history": "a página com o histórico da fila falta ou não é válida",
        "event_claims": "o evento lista afirmações e nenhuma página de afirmação está ligada",
        "events_folder": "a pasta de eventos não existe",
        "quadrant": "um quadrante falta ou está vazio{value}",
        "gate_state": "a proposta não diz em que estado está, ou o estado não é válido",
        "closure": "este evento precisa mudar uma página e não diz o que foi feito{target}",
        "deep_read": "a leitura de {value} parte(s) desta fonte não foi feita",
        "deep_read_file": "um arquivo da leitura de fontes não pode ser usado: {reason}",
        "text_repeated": "este parágrafo está em {value} páginas, também em {other}",
        "thin_page": "a página não tem quase nada escrito",
        "exemption_reason": "a página está dispensada de uma verificação e não diz por quê",
        "no_parent": "a página não diz a que página pertence",
        "responsibility_idle": "nenhuma ação cuida desta responsabilidade",
        "action_alone": "esta ação não faz parte de nenhuma responsabilidade",
        "context_no_role": "o assunto `{target}` não tem nenhum papel",
        "role_one_way": "`{value}` e `{target}` deveriam citar uma à outra, e só uma cita",
        "too_many": "{count} página(s) em `{value}`, e o limite é {limit}",
        "generated_missing": "esta página é gerada e não existe",
        "generated_old": "esta página é gerada e não tem o conteúdo mais recente",
        "short_text_command": "este texto curto não diz que comando mostra o conteúdo da página",
        "short_text_leftover": "esta página tem a marca de texto curto e ainda tem o que o comando escreveu",
        "short_text_contents": "esta página tem a marca de texto curto e ainda tem conteúdo que o comando escreveu",
        "stored_outside": "este arquivo não é texto e não pode ficar dentro da wiki",
        "kit_path": "o kit que esta wiki roda já tem este arquivo, e o comando `wiki` usa o do kit, não este",
        "kit_same": "este arquivo é igual ao do kit que esta wiki roda, e aqui ninguém o atualiza",
        "log": "a wiki mudou e `{path}` não conta isso",
        "budget": "{value} páginas passaram da data de revisão, e o limite é {limit}",
        "impact": "esta página depende de {other}, que mudou",
        "command_unknown": "a lista de comandos e a pasta de comandos não batem{value}",
        "prompt": "uma instrução para o modelo mudou sem ficar registrada: {reason}",
        "methodology": "falta algo que a metodologia pede: {reason}",
        "other": "{reason}",
        "stopped": "a verificação de {checks} não chegou ao fim: {reason}",
    },
}

HOW: dict[str, dict[str, str]] = {
    "en": {
        "header": "correct the header between the two `---` lines; a value with `: ` or `#` goes in quotes",
        "yaml": "correct it near this line: what opens with `[`, `{{` or a quote has to close, and a value with "
                "`: ` or `#` goes in quotes",
        "repository": "run it inside the copy of the repository; in a new wiki, `git init` starts one",
        "git_status": "run `git status` in this folder: it tells what is wrong",
        "permission": "give yourself permission to read it, and run it again",
        "encoding": "save the file again in UTF-8, and look at the letters with accents in it",
        "date": "write the date as YYYY-MM-DD, of today or before, and the days as a number",
        "field_add": "add it to the header",
        "value": "correct the value in the header",
        "type": "use a type listed in `wiki.page-types.yaml`, or add the new one there",
        "move": "move the page to a folder of this type, or correct `page_type`",
        "section": "add the section with exactly this title",
        "page_create": "create the page, or take it out of the configuration",
        "page_id": "give one of them another `page_id` and correct who cites it",
        "page_id_shape": "use letters, numbers, `-`, `_` and `.`, without spaces",
        "types_file": "correct `wiki.page-types.yaml`",
        "hub": "keep one `context_hub` page in the folder of the subject",
        "queue_page": "put back the page of the kit; actions live each one in its own page",
        "outside": "keep the file itself inside the wiki, without a shortcut to another place",
        "link": "correct the path, or take the link out",
        "section_link": "write after `#` the name of a section that the page has, as GitHub writes it, or take `#` and the name out",
        "section_link_closest": "write {closest}, the section of that page with the most similar name, or take `#` and the name out",
        "make_link": "write it as a link: `[name](path)`",
        "old_path": "use the folder that replaced it",
        "config": "correct it in `wiki.config.yaml`",
        "reference": "correct what is cited, or take it out of the field",
        "reference_page": "cite here only pages of the wiki, and put the rest in the text of the page",
        "reference_root": "write the whole path from the root, or the `page_id` of the page",
        "information": "correct the item in the header; `docs/references/guides/information-impact.md` says what each "
                       "field is for",
        "supersede": "correct one of the two pages, so that both say the same",
        "entity": "join the pages in one, or give them names that tell them apart",
        "orphan": "link to it from the entry page of its subject, or from a page that uses it",
        "reach": "link to it from a page that already leads there",
        "mention": "link the first time each name appears",
        "secret": "take it out of the file, change it where it is used, and write only where it is kept",
        "personal": "take the data out, or keep the page private",
        "public_checklist": "write in the page what was checked before publishing",
        "action_field": "fill in the field, or correct the state of the action",
        "action_state": "correct the state on the action board, which changes the fields together",
        "action_restore": "put back what the main branch has and make the change again on the action board",
        "action_retire": "put the page back and close the action on the board, with the reason",
        "action_tool": "undo the change and make it again on the action board, which writes the receipt",
        "action_new": "take `action_state_history` out of the new page",
        "action_base": "correct the action in a change of its own, before the others",
        "source_tool": "undo the change of state; the ingestion commands are the ones that write it",
        "source_state": "correct the fields of the state of the source, so that they agree",
        "event": "write the news in the pages it changes and list them in `consolidated_into`",
        "event_source": "confirm which source it is and put its page in `source_refs`; `source_id` is not a link to it",
        "event_create": "create the event with `wiki consolidate` and integrate it",
        "event_back": "add the source to `source_refs` of that page",
        "event_claims": "link the claims in `claims`, or write the reason in `sem_claim`",
        "event_folder": "create the folder, or correct the path in `wiki.config.yaml`",
        "quadrant": "write the content of the four quadrants",
        "gate_state": "write a valid `gate_state` in the header",
        "closure": "write in `impact_closure` what was updated, or the reason for not updating",
        "llm_pass": "do the reading with `wiki llm-context-pass` and record the result",
        "llm_file": "generate the file again with `wiki llm-context-pass`",
        "copy": "keep the paragraph in one page and link to it from the others; a page that must repeat it lists "
                "`repetition` in `quality_exempt` and says why in `quality_exempt_reason`",
        "thin": "write at least three lines, or join it with another page",
        "exemption": "write the reason in `quality_exempt_reason`",
        "parent": "fill in `moc_parent` with the page above it",
        "responsibility": "link an action to it, or close the responsibility",
        "action_owner": "write this action in `actions` of the page of its responsibility, or take the empty "
                        "`responsibilities` out of this one",
        "role": "create a role page for the subject",
        "role_pair": "fill in `responsibilities` in the page of the role and `roles` in the page of the responsibility",
        "quality": "correct pages until the count is within the limit of `wiki.config.yaml`",
        "generate": "do not edit it by hand; run `{command}`",
        "short_text_command": "write `{command}` in the text",
        "short_text_leftover": "leave only the short text, and take `projection_inputs` out of the header",
        "short_text_contents": "leave only the short text, and take out what comes with a `wiki-link-role` comment",
        "store": "keep the original outside the wiki and cite its link",
        "take_out": "delete it, or give it another name when it is of the wiki",
        "take_out_same": "delete it, and the wiki uses the one of the kit; if a `context.yaml` names it, take the name out too",
        "log": "add a line to it with what changed",
        "stale": "review the oldest pages, or correct their `stale_after_days`",
        "impact": "review the page in this change, or record why it stays the same",
        "command_row": "correct the table of the command reference",
        "prompt": "update the list of checksums in the same change",
        "methodology": "complete the page or the file",
        "other": "see what this check asks for in the guide of the wiki check",
        "stopped": "correct the other problems and run it again",
        "stopped_detail": "correct the other problems and run it again; the technical detail is in the error output",
        "update_copy": "update the copy and run the check again",
        "history": "download the whole history with `git fetch --unshallow`; if it is already here, start the "
                   "change from the main branch",
        "main_branch": "bring it with `{command}`; if the main branch has another name, that name goes before the `:`",
        "main_branch_name": "the main branch has to be called `main`: if it has another name here, change it with "
                            "`git branch -m NAME main`, with that name in the place of `NAME`",
    },
    "es": {
        "header": "corrija el encabezado entre las dos líneas `---`; un valor con `: ` o `#` va entre comillas",
        "yaml": "corríjalo cerca de esta línea: lo que abre con `[`, `{{` o comillas tiene que cerrar, y un valor "
                "con `: ` o `#` va entre comillas",
        "repository": "ejecútela dentro de la copia del repositorio; en una wiki nueva, `git init` empieza uno",
        "git_status": "ejecute `git status` en esta carpeta: dice qué está mal",
        "permission": "dese permiso para leerlo y ejecútela de nuevo",
        "encoding": "guarde el archivo de nuevo en UTF-8 y revise las letras con acento",
        "date": "escriba la fecha como AAAA-MM-DD, de hoy o antes, y los días como número",
        "field_add": "agréguelo al encabezado",
        "value": "corrija el valor en el encabezado",
        "type": "use un tipo que esté en `wiki.page-types.yaml`, o agregue allí el nuevo",
        "move": "mueva la página a una carpeta de este tipo, o corrija `page_type`",
        "section": "agregue la sección con ese título exacto",
        "page_create": "cree la página, o quítela de la configuración",
        "page_id": "dé a una de ellas otro `page_id` y corrija quién la cita",
        "page_id_shape": "use letras, números, `-`, `_` y `.`, sin espacios",
        "types_file": "corrija `wiki.page-types.yaml`",
        "hub": "deje una sola página `context_hub` en la carpeta del tema",
        "queue_page": "vuelva a poner la página del kit; cada acción vive en su propia página",
        "outside": "deje el propio archivo dentro de la wiki, sin atajo a otro lugar",
        "link": "corrija la ruta, o quite el enlace",
        "section_link": "escriba después de `#` el nombre de una sección que la página tiene, como lo escribe GitHub, o quite `#` y el nombre",
        "section_link_closest": "escriba {closest}, la sección de esa página con el nombre más parecido, o quite `#` y el nombre",
        "make_link": "escríbala como enlace: `[nombre](ruta)`",
        "old_path": "use la carpeta que la sustituyó",
        "config": "corríjalo en `wiki.config.yaml`",
        "reference": "corrija lo que se cita, o quítelo del campo",
        "reference_page": "cite aquí solo páginas de la wiki, y ponga lo demás en el texto de la página",
        "reference_root": "escriba la ruta completa desde la raíz, o el `page_id` de la página",
        "information": "corrija el elemento en el encabezado; `docs/references/guides/information-impact.md` dice "
                       "para qué sirve cada campo",
        "supersede": "corrija una de las dos páginas, para que las dos digan lo mismo",
        "entity": "una las páginas en una sola, o deles nombres que las distingan",
        "orphan": "enlácela desde la página de entrada de su tema, o desde una página que la use",
        "reach": "enlácela desde una página que ya lleve hasta allí",
        "mention": "ponga el enlace la primera vez que aparece cada nombre",
        "secret": "quítela del archivo, cámbiela donde se usa y escriba solo dónde está guardada",
        "personal": "quite el dato, o deje la página privada",
        "public_checklist": "escriba en la página lo que se revisó antes de publicar",
        "action_field": "complete el campo, o corrija el estado de la acción",
        "action_state": "corrija el estado en el tablero de acciones, que cambia los campos juntos",
        "action_restore": "vuelva a poner lo que tiene la rama principal y rehaga el cambio en el tablero de acciones",
        "action_retire": "vuelva a poner la página y cierre la acción en el tablero, con el motivo",
        "action_tool": "deshaga el cambio y rehágalo en el tablero de acciones, que escribe el recibo",
        "action_new": "quite `action_state_history` de la página nueva",
        "action_base": "corrija la acción en un cambio propio, antes de los demás",
        "source_tool": "deshaga el cambio de estado; quienes lo escriben son los comandos de ingestión",
        "source_state": "corrija los campos del estado de la fuente, para que concuerden",
        "event": "escriba la novedad en las páginas que cambia y enumérelas en `consolidated_into`",
        "event_source": "confirme cuál es la fuente y ponga su página en `source_refs`; `source_id` no la enlaza",
        "event_create": "cree el evento con `wiki consolidate` e intégrelo",
        "event_back": "agregue la fuente a `source_refs` de esa página",
        "event_claims": "enlace las afirmaciones en `claims`, o escriba el motivo en `sem_claim`",
        "event_folder": "cree la carpeta, o corrija la ruta en `wiki.config.yaml`",
        "quadrant": "escriba el contenido de los cuatro cuadrantes",
        "gate_state": "escriba un `gate_state` válido en el encabezado",
        "closure": "escriba en `impact_closure` lo que se actualizó, o el motivo para no actualizar",
        "llm_pass": "haga la lectura con `wiki llm-context-pass` y registre el resultado",
        "llm_file": "genere el archivo de nuevo con `wiki llm-context-pass`",
        "copy": "deje el párrafo en una sola página y enlácela desde las demás; la página que tiene que repetirlo "
                "pone `repetition` en `quality_exempt` y dice por qué en `quality_exempt_reason`",
        "thin": "escriba al menos tres líneas, o únala a otra página",
        "exemption": "escriba el motivo en `quality_exempt_reason`",
        "parent": "complete `moc_parent` con la página que está por encima",
        "responsibility": "enlace una acción a ella, o cierre la responsabilidad",
        "action_owner": "escriba esta acción en `actions` de la página de su responsabilidad, o quite de esta el campo "
                        "`responsibilities` vacío",
        "role": "cree una página de papel para el tema",
        "role_pair": "complete `responsibilities` en la página del papel y `roles` en la página de la responsabilidad",
        "quality": "corrija páginas hasta quedar dentro del límite de `wiki.config.yaml`",
        "generate": "no la edite a mano; ejecute `{command}`",
        "short_text_command": "escriba `{command}` en el texto",
        "short_text_leftover": "deje solo el texto corto, y quite `projection_inputs` del encabezado",
        "short_text_contents": "deje solo el texto corto, y quite lo que tiene un comentario `wiki-link-role`",
        "store": "guarde el original fuera de la wiki y cite su enlace",
        "take_out": "bórrelo, o dele otro nombre si es de la wiki",
        "take_out_same": "bórrelo, y la wiki usa el del kit; si un `context.yaml` lo nombra, quite también el nombre",
        "log": "agregue una línea con lo que cambió",
        "stale": "revise las páginas más antiguas, o corrija su `stale_after_days`",
        "impact": "revise la página en este cambio, o registre por qué queda igual",
        "command_row": "corrija la tabla de la referencia de comandos",
        "prompt": "actualice la lista de sumas en el mismo cambio",
        "methodology": "complete la página o el archivo",
        "other": "vea lo que pide esta comprobación en la guía de la verificación",
        "stopped": "corrija los otros problemas y ejecútela de nuevo",
        "stopped_detail": "corrija los otros problemas y ejecútela de nuevo; el detalle técnico está en la salida "
                          "de error",
        "update_copy": "actualice la copia y repita la verificación",
        "history": "descargue el historial completo con `git fetch --unshallow`; si ya está aquí, empiece el "
                   "cambio desde la rama principal",
        "main_branch": "tráigala con `{command}`; si la rama principal tiene otro nombre, ese nombre va antes de "
                       "los `:`",
        "main_branch_name": "la rama principal tiene que llamarse `main`: si aquí tiene otro nombre, cámbielo con "
                            "`git branch -m NOMBRE main`, con ese nombre en el lugar de `NOMBRE`",
    },
    "pt": {
        "header": "corrija o cabeçalho entre as duas linhas `---`; um valor com `: ` ou `#` vai entre aspas",
        "yaml": "corrija perto desta linha: o que abre com `[`, `{{` ou aspas precisa fechar, e um valor com "
                "`: ` ou `#` vai entre aspas",
        "repository": "rode dentro da cópia do repositório; em uma wiki nova, `git init` começa um",
        "git_status": "rode `git status` nesta pasta: ele diz o que está errado",
        "permission": "dê a si mesmo permissão de leitura e rode de novo",
        "encoding": "salve o arquivo de novo em UTF-8 e confira as letras com acento",
        "date": "escreva a data como AAAA-MM-DD, de hoje ou antes, e os dias como número",
        "field_add": "acrescente ao cabeçalho",
        "value": "corrija o valor no cabeçalho",
        "type": "use um tipo que está em `wiki.page-types.yaml`, ou acrescente o novo lá",
        "move": "leve a página para uma pasta desse tipo, ou corrija `page_type`",
        "section": "acrescente a seção com esse título exato",
        "page_create": "crie a página, ou tire-a da configuração",
        "page_id": "dê outro `page_id` a uma delas e corrija quem a cita",
        "page_id_shape": "use letras, números, `-`, `_` e `.`, sem espaços",
        "types_file": "corrija `wiki.page-types.yaml`",
        "hub": "deixe uma só página `context_hub` na pasta do assunto",
        "queue_page": "ponha de volta a página do kit; cada ação fica na sua própria página",
        "outside": "deixe o próprio arquivo dentro da wiki, sem atalho para outro lugar",
        "link": "corrija o caminho, ou tire o link",
        "section_link": "escreva depois de `#` o nome de uma seção que a página tem, como o GitHub escreve, ou tire `#` e o nome",
        "section_link_closest": "escreva {closest}, a seção daquela página com o nome mais parecido, ou tire `#` e o nome",
        "make_link": "escreva como link: `[nome](caminho)`",
        "old_path": "use a pasta que ficou no lugar dela",
        "config": "corrija em `wiki.config.yaml`",
        "reference": "corrija o que é citado, ou tire do campo",
        "reference_page": "cite aqui só páginas da wiki, e ponha o resto no texto da página",
        "reference_root": "escreva o caminho inteiro a partir da raiz, ou o `page_id` da página",
        "information": "corrija o item no cabeçalho; `docs/references/guides/information-impact.md` diz para que "
                       "serve cada campo",
        "supersede": "corrija uma das duas páginas, para as duas dizerem o mesmo",
        "entity": "junte as páginas em uma só, ou dê nomes que as diferenciem",
        "orphan": "coloque um link para ela na página de entrada do assunto, ou em uma página que a use",
        "reach": "coloque um link para ela em uma página que já leva até lá",
        "mention": "coloque o link na primeira vez que cada nome aparece",
        "secret": "tire do arquivo, troque onde ela é usada e escreva só onde está guardada",
        "personal": "tire o dado, ou deixe a página privada",
        "public_checklist": "escreva na página o que foi conferido antes de publicar",
        "action_field": "preencha o campo, ou corrija o estado da ação",
        "action_state": "corrija o estado no quadro de ações, que muda os campos juntos",
        "action_restore": "ponha de volta o que está na branch principal e refaça a mudança no quadro de ações",
        "action_retire": "ponha a página de volta e feche a ação no quadro, com o motivo",
        "action_tool": "desfaça a mudança e refaça no quadro de ações, que escreve o recibo",
        "action_new": "tire `action_state_history` da página nova",
        "action_base": "corrija a ação em uma mudança só dela, antes das outras",
        "source_tool": "desfaça a mudança de estado; quem escreve isso são os comandos de ingestão",
        "source_state": "corrija os campos do estado da fonte, para eles combinarem",
        "event": "escreva a novidade nas páginas que ela muda e liste essas páginas em `consolidated_into`",
        "event_source": "confirme qual é a fonte e ponha a página dela em `source_refs`; `source_id` não liga a ela",
        "event_create": "crie o evento com `wiki consolidate` e integre",
        "event_back": "acrescente a fonte em `source_refs` daquela página",
        "event_claims": "ligue as afirmações em `claims`, ou escreva o motivo em `sem_claim`",
        "event_folder": "crie a pasta, ou corrija o caminho em `wiki.config.yaml`",
        "quadrant": "escreva o conteúdo dos quatro quadrantes",
        "gate_state": "escreva um `gate_state` válido no cabeçalho",
        "closure": "escreva em `impact_closure` o que foi atualizado, ou o motivo de não atualizar",
        "llm_pass": "faça a leitura com `wiki llm-context-pass` e registre o resultado",
        "llm_file": "gere o arquivo de novo com `wiki llm-context-pass`",
        "copy": "deixe o parágrafo em uma página só e coloque nas outras um link para ela; a página que precisa "
                "repetir põe `repetition` em `quality_exempt` e diz por quê em `quality_exempt_reason`",
        "thin": "escreva pelo menos três linhas, ou junte a página a outra",
        "exemption": "escreva o motivo em `quality_exempt_reason`",
        "parent": "preencha `moc_parent` com a página que fica acima",
        "responsibility": "ligue uma ação a ela, ou encerre a responsabilidade",
        "action_owner": "escreva esta ação em `actions` da página da responsabilidade dela, ou tire desta o campo "
                        "`responsibilities` vazio",
        "role": "crie uma página de papel para o assunto",
        "role_pair": "preencha `responsibilities` na página do papel e `roles` na página da responsabilidade",
        "quality": "corrija páginas até ficar dentro do limite de `wiki.config.yaml`",
        "generate": "não edite à mão; rode `{command}`",
        "short_text_command": "escreva `{command}` no texto",
        "short_text_leftover": "deixe só o texto curto, e tire `projection_inputs` do cabeçalho",
        "short_text_contents": "deixe só o texto curto, e tire o que tem um comentário `wiki-link-role`",
        "store": "guarde o original fora da wiki e cite o link dele",
        "take_out": "apague-o, ou dê outro nome a ele se for da wiki",
        "take_out_same": "apague-o, e a wiki usa o do kit; se um `context.yaml` o nomeia, tire também o nome",
        "log": "acrescente nela uma linha com o que mudou",
        "stale": "revise as páginas mais antigas, ou corrija o `stale_after_days` delas",
        "impact": "revise a página nesta mudança, ou registre por que ela fica igual",
        "command_row": "corrija a tabela da referência de comandos",
        "prompt": "atualize a lista de somas na mesma mudança",
        "methodology": "complete a página ou o arquivo",
        "other": "veja no guia da verificação o que ela pede",
        "stopped": "corrija os outros problemas e rode de novo",
        "stopped_detail": "corrija os outros problemas e rode de novo; o detalhe técnico está na saída de erro",
        "update_copy": "atualize a cópia e rode a verificação de novo",
        "history": "baixe o histórico inteiro com `git fetch --unshallow`; se ele já está aqui, comece a "
                   "mudança a partir da branch principal",
        "main_branch": "traga com `{command}`; se a branch principal tem outro nome, esse nome vai antes dos `:`",
        "main_branch_name": "a branch principal precisa se chamar `main`: se aqui ela tem outro nome, mude com "
                            "`git branch -m NOME main`, com esse nome no lugar de `NOME`",
    },
}

# What a field may be, in the words of the audit.
KINDS: dict[str, dict[str, str]] = {
    "es": {
        "a non-empty string": "un texto que no esté vacío", "an ISO date": "una fecha AAAA-MM-DD",
        "an ISO date or offset instant": "una fecha AAAA-MM-DD, o con hora y huso",
        "a list": "una lista", "an object": "un grupo de campos", "boolean-like": "`true` o `false`",
    },
    "pt": {
        "a non-empty string": "um texto que não esteja vazio", "an ISO date": "uma data AAAA-MM-DD",
        "an ISO date or offset instant": "uma data AAAA-MM-DD, ou com hora e fuso",
        "a list": "uma lista", "an object": "um grupo de campos", "boolean-like": "`true` ou `false`",
    },
    "en": {
        "a non-empty string": "a text that is not empty", "an ISO date": "a date like YYYY-MM-DD",
        "an ISO date or offset instant": "a date like YYYY-MM-DD, or with the time and its offset",
        "a list": "a list", "an object": "a group of fields", "boolean-like": "`true` or `false`",
    },
}

# The end of the report: what was read and what nobody should take as checked.
NOTES: dict[str, dict[str, str]] = {
    "en": {
        "where": "Wiki: {root}, branch {branch}, kit {version}.",
        "answered_by": "Wiki: {root}, branch {branch}, kit {version}, answered by {command}.",
        "kit": "Kit: {kit}.",
        "clean": "No problem found.",
        "problems": "{problems} problem(s) in {files} file(s).",
        "incomplete": "The check did not reach the end, so there may be more problems.",
        "old_entries": "{count} citation(s) in old entries of the log or of the ingestion events no longer match the "
                       "files. They are not problems: an old entry stays as it was written. "
                       "`wiki check --json` lists them in `old_entries`.",
        "read": "{pages} pages read in {seconds} s.",
        "past_review": "{count} page(s) are past their review date; "
                       "`wiki audit --only frontmatter,stale_coverage` lists them.",
        "not_checked": "Not checked:",
        "not_run": "These checks did not run: {names}.",
        "actions_first": "an action that it lists has a problem",
        "no_history": "this copy does not have the commit where the change left `{base}`",
        "no_main_branch": "this copy does not have the main branch, so nobody can say what changed",
        "no_configuration": "without it nothing else can be checked",
        "truth": "if what is written is true, and if the addresses outside the wiki still open",
        "use": "who uses what changed, and the record of those reviews "
               "(`wiki audit --only impact --check`)",
        "others": "what is not in `check.run` of `wiki.config.yaml`: {names}",
        "off": "what these keys of `wiki.config.yaml` leave off: {keys}",
        "no_base": "what a change does to what was already there ({names}), because this wiki has no commit in a "
                   "branch called `main` yet",
        "unchanged": "the header, the secrets and the personal data of the pages that did not change",
        "not_counted": "how many pages are past their review date, because it was not possible to count them",
    },
    "es": {
        "where": "Wiki: {root}, rama {branch}, kit {version}.",
        "answered_by": "Wiki: {root}, rama {branch}, kit {version}, respuesta de {command}.",
        "kit": "Kit: {kit}.",
        "clean": "Ningún problema encontrado.",
        "problems": "{problems} problema(s) en {files} archivo(s).",
        "incomplete": "La verificación no llegó al final, así que puede haber más problemas.",
        "old_entries": "{count} cita(s) en entradas antiguas del log o de los eventos de ingestión ya no coinciden "
                       "con los archivos. No son problemas: una entrada antigua queda como se escribió. "
                       "`wiki check --json` las lista en `old_entries`.",
        "read": "{pages} páginas leídas en {seconds} s.",
        "past_review": "{count} página(s) pasaron la fecha de revisión; "
                       "`wiki audit --only frontmatter,stale_coverage` las lista.",
        "not_checked": "No se comprobó:",
        "not_run": "Estas comprobaciones no se ejecutaron: {names}.",
        "actions_first": "una acción que lista tiene un problema",
        "no_history": "esta copia no tiene el punto en que el cambio salió de `{base}`",
        "no_main_branch": "esta copia no tiene la rama principal, así que nadie puede decir qué cambió",
        "no_configuration": "sin ella no se puede comprobar nada más",
        "truth": "si lo escrito es verdad, y si las direcciones de fuera de la wiki todavía abren",
        "use": "quién usa lo que cambió, y el registro de esas revisiones "
               "(`wiki audit --only impact --check`)",
        "others": "lo que no está en `check.run` de `wiki.config.yaml`: {names}",
        "off": "lo que estas claves de `wiki.config.yaml` dejan apagado: {keys}",
        "no_base": "lo que un cambio le hace a lo que ya estaba ({names}), porque esta wiki todavía no tiene un "
                   "commit en una rama llamada `main`",
        "unchanged": "el encabezado, los secretos y los datos personales de las páginas que no cambiaron",
        "not_counted": "cuántas páginas pasaron la fecha de revisión, porque no fue posible contarlas",
    },
    "pt": {
        "where": "Wiki: {root}, branch {branch}, kit {version}.",
        "answered_by": "Wiki: {root}, branch {branch}, kit {version}, resposta de {command}.",
        "kit": "Kit: {kit}.",
        "clean": "Nenhum problema encontrado.",
        "problems": "{problems} problema(s) em {files} arquivo(s).",
        "incomplete": "A verificação não chegou ao fim, então pode haver mais problemas.",
        "old_entries": "{count} citação(ões) em entradas antigas do log ou dos eventos de ingestão não batem mais "
                       "com os arquivos. Não são problemas: uma entrada antiga fica como foi escrita. "
                       "`wiki check --json` lista em `old_entries`.",
        "read": "{pages} páginas lidas em {seconds} s.",
        "past_review": "{count} página(s) passaram da data de revisão; "
                       "`wiki audit --only frontmatter,stale_coverage` lista quais são.",
        "not_checked": "Não foi conferido:",
        "not_run": "Estas verificações não rodaram: {names}.",
        "actions_first": "uma ação que ela lista tem um problema",
        "no_history": "esta cópia não tem o ponto em que a mudança saiu de `{base}`",
        "no_main_branch": "esta cópia não tem a branch principal, então ninguém consegue dizer o que mudou",
        "no_configuration": "sem ela não dá para conferir mais nada",
        "truth": "se o que está escrito é verdade, e se os endereços de fora da wiki ainda abrem",
        "use": "quem usa o que mudou, e o registro dessas revisões "
               "(`wiki audit --only impact --check`)",
        "others": "o que não está em `check.run` do `wiki.config.yaml`: {names}",
        "off": "o que estas chaves do `wiki.config.yaml` deixam desligado: {keys}",
        "no_base": "o que uma mudança faz com o que já estava lá ({names}), porque esta wiki ainda não tem um "
                   "commit em uma branch chamada `main`",
        "unchanged": "o cabeçalho, os segredos e os dados pessoais das páginas que não mudaram",
        "not_counted": "quantas páginas passaram da data de revisão, porque não foi possível contar",
    },
}

HIDDEN = "[...]"
CONFIG_FILE = "wiki.config.yaml"
# The name of a file may have a line break.
_WHERE = re.compile(r"(?P<path>.+?)(?::(?P<line>[1-9]\d*))?", re.DOTALL)
_PLACE = re.compile(r"config|context [\w-]+|.*/.*|.*\.[A-Za-z0-9]{1,8}(?::\d+)?", re.DOTALL)
_LINK_OR_CODE = re.compile(r"!?\[[^\]]*\]\([^)]*\)|`[^`]*`")
_HOLE = re.compile(r"(?P<joined>(?<=[^\W\d_])|(?<=`))\{(?P<name>\w+)\}\Z")


# The line that decides the problem, when the message does not name a field.
_FIELD = {
    "type_unknown": "page_type", "type_folder": "page_type", "page_id_repeated": "page_id", "page_id_invalid": "page_id",
    "requirement": "information_requirements", "projection": "projection_inputs", "short_text_leftover": "projection_inputs",
    "dates_invalid": "updated_at", "future_date": "updated_at", "section_missing": "page_type",
    "exemption_reason": "quality_exempt", "action_needs": "action_state", "action_state": "action_state",
    "action_no_receipt": "action_state", "action_receipt": "action_state_history",
    "action_rewritten": "action_state_history", "action_new_history": "action_state_history",
    "action_dialogue": "action_dialogue", "source_transition": "source_lifecycle", "source_state": "source_lifecycle",
    "event_not_integrated": "consolidated_into", "event_no_source": "source_id",
    "public_checklist": "visibility", "promotion": "visibility",
    "source_no_event": "ingestion_state", "closure": "impact_closure",
}


def explain(message: str, *, language: str, memory_root: str, read: Callable[[str], str | None]) -> Problem:
    """The page, the line, what is wrong and how to fix it.

    ``read`` answers the text of a file of the repository, or ``None`` when it
    does not exist or is not text.
    """
    language = language if language in SUPPORTED_LANGUAGES else "en"
    at_base = message.startswith("base: ")
    path, line, rule, groups = read_message(message.removeprefix("base: "))
    if path.startswith("context "):
        path = f"{memory_root}/{path.removeprefix('context ')}"
    elif path == "config":
        path = CONFIG_FILE
    code, how = ((rule.code, rule.how) if rule else ("config_value", "config") if path == CONFIG_FILE
                 else ("other", "other"))
    if line is None and (text := read(path)) is not None:
        target = groups.get("target") or ("\ufffd" if code == "not_utf8" else None)  # What a lost letter is read as.
        line = _line_of(text, groups.get("field") or _FIELD.get(code), target, in_body=code == "mention",
                        in_answers=code == "not_utf8")
    if "fields" in groups:
        groups["fields"] = ", ".join(" / ".join(f"`{name.strip(' `')}`" for name in field.split(" | "))
                                     for field in groups["fields"].split(","))
    if "reason" in groups:
        groups["reason"] = reason_in(language, groups["reason"])
    if "other" in groups:
        groups["other"] = re.sub(r" and (\d+) more\Z", r" (+\1)", groups["other"])
    if "kind" in groups:
        groups["kind"] = KINDS[language][groups["kind"]]
    groups.setdefault("value", groups.get("target", ""))
    groups.setdefault("path", path)
    # A message may repeat what the page has, and a secret is never repeated.
    groups = {name: HIDDEN if contains_secret_structure(value) else " ".join(value.split())
              for name, value in groups.items()}
    detail = HIDDEN if contains_secret_structure(message) and code != "secret" else message
    what = _filled(WHAT[language][code], groups)
    if at_base:  # What is wrong is in the page of the main branch, whatever this copy has now.
        code, how, what = "action_base", "action_base", _filled(WHAT[language]["action_base"], {"reason": what})
    return Problem(path, line, code, what, _filled(runs_here(HOW[language][how]), groups), detail)


def unexplained(message: str, *, language: str, memory_root: str) -> Problem:
    """A message as it came, for when explaining it fails: a mistake in the words never hides a problem."""
    language = language if language in SUPPORTED_LANGUAGES else "en"
    said = HIDDEN if contains_secret_structure(message) else " ".join(message.split())
    return Problem(memory_root or CONFIG_FILE, None, "other", said, HOW[language]["other"], said)


def stopped(checks: Iterable[str], reason: str, *, language: str) -> str:
    """What to say of the checks that did not reach the end for one reason."""
    language = language if language in SUPPORTED_LANGUAGES else "en"
    names = ", ".join(f"`{name}`" for name in checks)
    return WHAT[language]["stopped"].format(checks=names, reason=reason)


def read_message(message: str) -> tuple[str, int | None, Rule | None, dict[str, str]]:
    """Find the rule of a message, which starts by the place, or has none."""
    place, separator, _text = message.partition(": ")
    placed = bool(separator and _PLACE.fullmatch(place))
    for cut in (None, *(found.start() for found in re.finditer(": ", message))):
        text = message if cut is None else message[cut + 2:]
        for rule in RULES:
            if cut is None and placed and "path" not in rule.pattern.groupindex:
                continue  # The sentence starts after the place.
            found = rule.pattern.fullmatch(text)
            if not found:
                continue
            groups: dict[str, str] = {}
            for name, value in found.groupdict().items():
                if value is not None:
                    groups.setdefault(name.rstrip("0123456789"), value)
            where = _WHERE.fullmatch(groups.get("path") or message[:cut] if cut is not None or "path" in groups
                                     else CONFIG_FILE)
            return where["path"], int(where["line"]) if where["line"] else None, rule, groups
    if placed:
        where = _WHERE.fullmatch(place)
        return where["path"], int(where["line"]) if where["line"] else None, None, {"reason": message[len(place) + 2:]}
    return CONFIG_FILE, None, None, {"reason": message}


def _line_of(text: str, field: str | None, target: str | None, *, in_body: bool = False,
             in_answers: bool = False) -> int:
    """The line that has the problem, or the first when it is something that the page lacks."""
    lines = text.splitlines()
    start, declared = 0, 1
    if in_body and lines and lines[0] == "---" and "---" in lines[1:]:
        start = lines.index("---", 1) + 1
    elif field:
        name = re.escape(re.split(r"[.\[]", field)[0])
        for number, content in enumerate(lines):
            if re.match(rf"[\s-]*[\"']?{name}[\"']?\s*:", content):
                start, declared = number, number + 1
                break
    if target:
        wanted = " ".join(target.split()).casefold()
        # Nobody edits the words of the owner, so a line with an answer is not the one to repair. A lost letter is
        # a problem of the file, wherever it is.
        shown = text if in_answers else replace_answers(text, lambda _answer: "")
        for number, seen in enumerate(shown.splitlines()[start:], start + 1):
            content = _LINK_OR_CODE.sub("", seen) if in_body else seen
            if wanted in " ".join(content.split()).casefold():
                return number
    return declared


def _filled(template: str, groups: dict[str, str]) -> str:
    """Fill a sentence; a hole that touches the word before it only appears when there is something to say."""
    template = _HOLE.sub(lambda hole: f": {groups[hole['name']]}".replace("{", "{{").replace("}", "}}")
                         if groups.get(hole["name"]) else "", template)
    return template.format_map(_Known(groups))


class _Known(dict):
    def __missing__(self, key: str) -> str:
        return ""
