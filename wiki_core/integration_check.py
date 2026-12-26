"""Read-only observations for proposal integration and Git lifecycle hygiene.

A result is advisory. It is not an authorization, a gate run or proof of a
runtime identity. Only an explicit, exact-head handoff can supply local evidence.
"""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta, timezone
import re
import subprocess
from pathlib import Path
from typing import Any

import yaml

from wiki_core.action_contribution import ContributionError, _blob, _gh, _git, _repository
from wiki_core.action_transition import ActionTransitionError, _assert_no_secrets, _receipt_id
from wiki_core.action_state import NON_TERMINAL_ACTION_STATES, TERMINAL_ACTION_STATES
from wiki_core.config import config_from_mapping
from wiki_core.frontmatter import parse_frontmatter
from wiki_core.paths import WikiPaths

SHA = re.compile(r"^[0-9a-f]{40,64}$")
FIELDS = ("number,url,state,createdAt,author,headRefName,headRefOid,headRepositoryOwner,isCrossRepository,"
          "baseRefName,baseRefOid,mergeCommit,isDraft,reviewDecision,statusCheckRollup,"
          "reviews,comments,mergeStateStatus,closedAt,mergedAt")


def _field(body: str, key: str) -> str:
    match = re.search(r"(?im)^" + re.escape(key) + r":\s*([^\r\n]+)\s*$", body)
    return match.group(1).strip() if match else ""


def policy(root: Path, base: str) -> dict[str, Any] | None:
    """Use policy in the observed destination base, never in the candidate."""
    try:
        obj = yaml.safe_load(_blob(root, base, "wiki.config.yaml"))
        approval = obj.get("approval", {}) if isinstance(obj, dict) else None
        if not isinstance(approval, dict):
            return None
        return approval
    except (ContributionError, yaml.YAMLError, UnicodeError):
        return None


def _thread_ref(value: str) -> str | None:
    # Provider data is untrusted. Only bounded thread identifiers, never free
    # text, terminal control sequences, credentials or arbitrary URLs.
    if not re.fullmatch(r"(?:thread:[A-Za-z0-9:%_-]{1,220}|mcp:launch:[0-9a-f]{64}|[0-9a-f]{8}-[0-9a-f-]{27,36})", value):
        return None
    try:
        _assert_no_secrets(value)
    except ActionTransitionError:
        return None
    return value


def _event_time(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else None
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return stamp if stamp.tzinfo is not None else None
    except ValueError:
        return None


def _comment_evidence(pr: dict, head: str) -> tuple[bool, bool, bool, str | None]:
    decisions: dict[str, list[tuple[datetime | None, str]]] = {}
    thread = None
    raw_author = (pr.get("author") or {}).get("login")
    author = raw_author.casefold() if isinstance(raw_author, str) else None
    for item in pr.get("comments") or []:
        body = item.get("body", "")
        if not isinstance(body, str) or _field(body, "Head") != head:
            continue
        raw_commenter = (item.get("author") or {}).get("login")
        commenter = raw_commenter.casefold() if isinstance(raw_commenter, str) else None
        decision = _field(body, "Review").lower().replace(" ", "_")
        if author and commenter and commenter != author and decision in {"approved", "rejected", "changes_requested", "blocked"}:
            decisions.setdefault(commenter, []).append((_event_time(item.get("createdAt")), decision))
        thread = _thread_ref(_field(body, "Responsible-Thread")) or thread
    for item in pr.get("reviews") or []:
        raw_reviewer = (item.get("author") or {}).get("login")
        reviewer = raw_reviewer.casefold() if isinstance(raw_reviewer, str) else None
        if author and reviewer and reviewer != author and (item.get("commit") or {}).get("oid") == head:
            decision = str(item.get("state") or "").lower()
            if (decision in {"changes_requested", "dismissed"}
                    or (decision == "approved" and head in str(item.get("body") or ""))):
                decisions.setdefault(reviewer, []).append((_event_time(item.get("submittedAt")), decision))
    latest = []
    uncertain = False
    for events in decisions.values():
        if len({decision for _, decision in events}) == 1:
            latest.append(events[0][1])
        elif any(stamp is None for stamp, _ in events) or len({stamp for stamp, _ in events}) != len(events):
            uncertain = True
        else:
            latest.append(max(events, key=lambda event: event[0])[1])
    blocked = any(x in {"rejected", "changes_requested", "blocked"} for x in latest)
    return "approved" in latest, blocked, uncertain, thread


def _failed_ci_checks(pr: dict) -> list[str]:
    """Completed failures from the provider rollup associated with this PR head."""
    failures = []
    for item in pr.get("statusCheckRollup") or []:
        if not isinstance(item, dict):
            continue
        status = str(item.get("status") or "").upper()
        conclusion = str(item.get("conclusion") or "").upper()
        state = str(item.get("state") or "").upper()
        is_failure = (status == "COMPLETED" and conclusion in {"FAILURE", "TIMED_OUT", "STARTUP_FAILURE"})
        is_failure |= (item.get("__typename") == "StatusContext" and state in {"FAILURE", "ERROR"})
        if not is_failure:
            continue
        name = item.get("name") or item.get("context")
        if (not isinstance(name, str) or not name.strip() or len(name) > 160
                or any(ord(char) < 32 or ord(char) == 127 for char in name)):
            name = "check_name_unavailable"
        else:
            name = name.strip()
            try:
                _assert_no_secrets(name)
            except ActionTransitionError:
                name = "check_name_unavailable"
        if name not in failures:
            failures.append(name)
    return failures


def evaluate(pr: dict, approval: dict, *, ancestry: str, human_approved: bool,
             closure_reason_required: bool = False) -> dict:
    """Evaluate supplied observations; never execute commands or mutate state."""
    head = pr.get("headRefOid") or ""
    out = {"number": pr.get("number"), "url": pr.get("url"), "head": head,
           "base": pr.get("baseRefOid"), "status": "waiting:observation"}
    review, review_blocked, review_uncertain, thread = _comment_evidence(pr, head)
    if thread:
        out["responsible_thread"] = thread
    state = str(pr.get("state", "")).upper()
    if state in {"MERGED", "CLOSED"}:
        out["action_reconciliation"] = "unverified"
        out["status"] = "done"
        if state == "CLOSED" and closure_reason_required:
            reasons = [str(c.get("body") or "") for c in pr.get("comments") or []]
            out["status"] = ("done" if any(re.search(r"(?im)^(?:Disposition-Reason|Motivo(?: do descarte)?|Reason for (?:closure|discard))\s*:\s*\S", b) for b in reasons)
                             else "waiting:verify_closure_reason" if reasons else "fix:closure_reason_missing")
        return out
    if state != "OPEN" or not SHA.fullmatch(head):
        return out
    failed_checks = _failed_ci_checks(pr)
    if failed_checks:
        out["status"] = "fix:ci_failed"
        out["ci_failed_checks"] = failed_checks
        return out
    if not SHA.fullmatch(str(pr.get("baseRefOid") or "")):
        return out
    if approval.get("gate", "github_pr") != "github_pr":
        out["status"] = "waiting:policy_adapter"
    elif approval.get("contribution_validation", "github_checks") not in {"github_checks", "local_gates"} or not isinstance(approval.get("require_human_review", False), bool):
        out["status"] = "waiting:policy_adapter"
    elif (approval.get("contribution_validation", "github_checks") == "local_gates"
          and (not isinstance(approval.get("contribution_gates", []), list)
               or any(not isinstance(gate, list) or not gate
                      or any(not isinstance(arg, str) or not arg for arg in gate)
                      for gate in approval.get("contribution_gates", [])))):
        out["status"] = "fix:invalid_policy_gates"
    elif pr.get("baseRefName") != str(approval.get("default_branch") or "main"):
        out["status"] = "fix:wrong_base"
    elif ancestry == "unknown":
        out["status"] = "waiting:local_git_objects"
    elif ancestry != "current":
        out["status"] = "fix:base_outdated"
    elif pr.get("mergeStateStatus") in {"DIRTY", "CONFLICTING"} or pr.get("reviewDecision") == "CHANGES_REQUESTED" or review_blocked:
        out["status"] = "fix:conflict_or_changes_requested"
    else:
        pending = []
        if pr.get("isDraft"):
            pending.append("ready_for_review")
        if review_uncertain:
            pending.append("review_event_order")
        elif not review:
            pending.append("exact_head_review")
        if pr.get("mergeStateStatus") != "CLEAN" or pr.get("reviewDecision") == "REVIEW_REQUIRED":
            pending.append("github_mergeability")
        checks = pr.get("statusCheckRollup") or []
        if (approval.get("contribution_validation", "github_checks") == "github_checks" and not checks) or any((c.get("conclusion") or c.get("state")) != "SUCCESS" for c in checks):
            pending.append("github_checks")
        if approval.get("require_human_review", False) and not human_approved:
            pending.append("human_review_identity")
        if approval.get("contribution_validation", "github_checks") == "local_gates":
            # Integration must run these; they have not been observed passing.
            out["required_at_integration"] = ["run_local_gates_on_exact_head"]
        out["status"] = "waiting:" + pending[0] if pending else "integrable"
        if pending:
            out["pending"] = pending

    return out


def _ancestry(root: Path, base: str, head: str) -> str:
    if not SHA.fullmatch(base) or not SHA.fullmatch(head):
        return "unknown"
    for sha in (base, head):
        if subprocess.run(["git", "cat-file", "-e", sha + "^{commit}"], cwd=root,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
            return "unknown"
    p = subprocess.run(["git", "merge-base", "--is-ancestor", base, head], cwd=root,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return "current" if p.returncode == 0 else "outdated" if p.returncode == 1 else "unknown"


def _human_review(root: Path, repo: str, pr: dict) -> bool:
    # A GitHub account of type User may be shared with an automated agent. The
    # provider does not attest who operated it, so this adapter cannot prove a
    # human approval. A future adapter may supply a stronger observation.
    return False


def _action_reference(text: str, number: int, repository: str, *, numeric: bool = False) -> bool | None:
    """Prefer repository-qualified evidence; do not resolve a collision locally."""
    host, owner, repo = repository.lower().split("/", 2)
    def repo_id(link_host: str, link_owner: str, link_repo: str) -> tuple[str, str, str]:
        return link_host.lower(), link_owner.lower(), link_repo.lower().removesuffix('.git')
    target = repo_id(host, owner, repo)
    explicit: set[tuple[str, str, str]] = set()
    file_suffixes = ('.md', '.py', '.yaml', '.yml', '.json', '.toml', '.txt', '.sh', '.ts', '.tsx')
    path_roots = {'docs', 'memories', 'memorias', 'scripts', 'tests', 'src', 'data', 'apps', 'packs',
                  'tools', 'bin', 'examples', 'assets', 'lib', 'include', 'config', 'resources',
                  'build', 'templates', 'frontend', 'backend', 'server', 'client', 'acoes', 'decisoes'}
    ambiguous_path = False
    urls = re.compile(r"(?<![\w/@.-])(?:https?://)?([^/\s]+)/([^/\s]+)/([^/\s]+)/(pull|pull-requests|issues)/([0-9]+)(?![A-Za-z0-9_])", re.I)
    for match in urls.finditer(text):
        if ('.' in match.group(1) or match.group(1).lower() == host) and match.group(5) == str(number):
            linked_repo = repo_id(*match.group(1, 2, 3))
            if match.group(4).lower() in {'pull', 'pull-requests'} or linked_repo != target:
                explicit.add(linked_repo)
    merge_requests = re.compile(r"https?://([^/\s]+)/([^\s?#]+?)/-/merge_requests/([0-9]+)(?![A-Za-z0-9_])", re.I)
    for match in merge_requests.finditer(text):
        if match.group(3) == str(number):
            parts = match.group(2).split('/')
            explicit.add(repo_id(match.group(1), '/'.join(parts[:-1]), parts[-1]))
    hosted = re.compile(r"(?<![\w/@.-])(?:https?://)?([^/\s]+)/([^/\s]+)/([^/\s#]+)#([0-9]+)(?![A-Za-z0-9_])", re.I)
    for match in hosted.finditer(text):
        if match.group(4) == str(number):
            if match.group(1).lower() in {host, 'github.com', 'gitlab.com', 'bitbucket.org'}:
                explicit.add(repo_id(*match.group(1, 2, 3)))
            elif '.' in match.group(1):
                # A fragment on an unknown host could be a Git reference or
                # a document anchor; do not infer its repository.
                ambiguous_path = True
    qualified = re.compile(r"(?<![\w/.:@-])([\w.-]+)/([\w.-]+)#([0-9]+)(?![A-Za-z0-9_])", re.I)
    for match in qualified.finditer(text):
        if match.group(3) == str(number):
            if match.group(1).lower() in path_roots:
                if not match.group(2).lower().endswith(file_suffixes):
                    ambiguous_path = True
                continue
            explicit.add(repo_id(host, match.group(1), match.group(2)))
    # Also bind forms such as "repo=owner/repo PR #502" and the reverse.
    repo_name = (r"(?<![\w/.:@-])(?:(?:repo(?:sitory)?|reposit[oó]rio)[ \t]*[:=]?[ \t]*)?"
                 r"(?:([\w.-]+\.[A-Za-z]{2,})/)?([\w.-]+)/([\w.-]+)")
    pr_number = rf"(?:(?:PR|pull[ \t]+request|proposta)[ \t]*[:=]?[ \t]*#?[ \t]*|#){number}(?![A-Za-z0-9_])"
    def add_separate(match: re.Match, destination: set[tuple[str, str, str]]) -> None:
        nonlocal ambiguous_path
        named_host, named_owner, named_repo = match.group(1, 2, 3)
        labeled = bool(re.search(r"\b(?:repo(?:sitory)?|reposit[oó]rio)[ \t]*[:=]", match.group(0), re.I))
        if not named_host and not labeled and named_repo.lower().endswith(file_suffixes):
            return
        if not named_host and not labeled and named_owner.lower() in path_roots:
            ambiguous_path = True
            return
        destination.add(repo_id(named_host or host, named_owner, named_repo))
    for pattern in (repo_name + r"[ \t]*[,;:]?[ \t]*\(?[ \t]*" + pr_number,
                    pr_number + r"[ \t]*\(?[ \t]*(?:(?:do|da|de|of|in|no|na)[ \t]+)?" + repo_name):
        for match in re.finditer(pattern, text, re.I):
            add_separate(match, explicit)
    if target in explicit:
        return True
    if explicit:
        return False
    # A bare repository and number on one line, or an explicit Repo: label
    # elsewhere in the action, make the short number repository-qualified.
    contextual: set[tuple[str, str, str]] = set()
    root_urls = re.compile(r"(?<![\w/@.-])(?:https?://)?([^/\s]+)/([^/\s]+)/([\w.-]+)/?(?=$|[?#\s)>\]},;])", re.I)
    ssh_urls = re.compile(r"(?<![\w/@.-])git@([\w.-]+):([\w.-]+)/([\w.-]+)(?=$|[?#\s)\]},;])", re.I)
    def repository_url(match: re.Match, source: str) -> bool:
        link_host = match.group(1).lower()
        known = link_host in {host, 'github.com', 'gitlab.com', 'bitbucket.org'}
        # An unknown host with a fragment may be an ordinary documentation link.
        return known or ('.' in link_host and source[match.end():match.end() + 1] != '#')
    number_pattern = re.compile(r"(?i)(?:\b(?:PR|pull[ \t]+request|proposta)[ \t]*[:=]?[ \t]*#?[ \t]*|(?<![\w/])#)([0-9]+)(?![A-Za-z0-9_])")
    for line in text.splitlines():
        for segment in line.split(';'):
            numbers = {item.group(1) for item in number_pattern.finditer(segment)}
            if str(number) not in numbers:
                continue
            names = list(re.finditer(repo_name, segment, re.I))
            links = [match for match in root_urls.finditer(segment)
                     if repository_url(match, segment)]
            ssh_links = list(ssh_urls.finditer(segment))
            if len(numbers) > 1 and (names or links or ssh_links):
                ambiguous_path = True
                continue
            for match in names:
                add_separate(match, contextual)
            for match in links:
                contextual.add(repo_id(*match.group(1, 2, 3)))
            for match in ssh_links:
                contextual.add(repo_id(*match.group(1, 2, 3)))
    label = (r"(?i)\b(?:repo(?:sitory)?|reposit[oó]rio)[ \t]*[:=][ \t]*"
             r"(?:(?:https?://|git@)?([\w.-]+\.[A-Za-z]{2,})(?::|/))?([\w.-]+)/([\w.-]+)")
    all_labels = list(re.finditer(label, text))
    all_numbers = {item.group(1) for item in number_pattern.finditer(text)}
    if numeric:
        all_numbers.add(str(number))
    if all_numbers == {str(number)}:
        hints: set[tuple[str, str, str]] = set()
        for match in re.finditer(repo_name, text, re.I):
            add_separate(match, hints)
        for match in root_urls.finditer(text):
            if repository_url(match, text):
                hints.add(repo_id(*match.group(1, 2, 3)))
        for match in ssh_urls.finditer(text):
            hints.add(repo_id(*match.group(1, 2, 3)))
        contextual.update(hints)
    if len(all_labels) == 1 and all_numbers == {str(number)}:
        add_separate(all_labels[0], contextual)
    for block in re.split(r"\n[ \t]*\n", text):
        labels = list(re.finditer(label, block))
        for index, match in enumerate(labels):
            end = labels[index + 1].start() if index + 1 < len(labels) else len(block)
            following = {item.group(1) for item in number_pattern.finditer(block[match.end():end])}
            if str(number) in following:
                add_separate(match, contextual)
                continue
            if following:
                continue
            start = labels[index - 1].end() if index else 0
            previous = {item.group(1) for item in number_pattern.finditer(block[start:match.start()])}
            if previous == {str(number)}:
                add_separate(match, contextual)
            elif str(number) in previous:
                ambiguous_path = True
    if contextual:
        return True if contextual == {target} else None if target in contextual else False
    if ambiguous_path:
        return None
    local = rf"(?i)(?:\b(?:PR|pull\s+request|proposta)\s*[:=]?\s*#?\s*|(?<![\w/])#){number}(?![A-Za-z0-9_])"
    return numeric or bool(re.search(local, text))


def _receipt_associates(frontmatter: dict, number: int, repository: str) -> bool:
    """Accept a qualified PR URL in an intact transition receipt's reason.

    A branch name or an unqualified number is not a durable identity across
    repositories or branch reuse. An invalid receipt is never association proof.
    """
    history = frontmatter.get("action_state_history") or []
    if not isinstance(history, list):
        return False
    expected = re.compile(r"(?<![\w/])https?://" + re.escape(repository)
                          + r"/pull/" + str(number) + r"(?![\w/.-])", re.I)
    for entry in history:
        if (not isinstance(entry, dict) or not isinstance(entry.get("reason"), str)
                or entry.get("page_id") != frontmatter.get("page_id")
                or entry.get("reason_recorded") is not True):
            continue
        if not expected.search(entry["reason"]):
            continue
        try:
            intact = entry.get("receipt_id") == _receipt_id(entry)
        except (TypeError, ValueError):
            intact = False
        if intact:
            return True
    return False


def _evidence_references(frontmatter: dict) -> list:
    references = frontmatter.get("evidence_refs") or []
    return references if isinstance(references, list) else [references]


def _cited_text(frontmatter: dict, body: str) -> str:
    """The text of an action where a proposal may be cited."""
    return "\n".join((str(frontmatter.get("next_action") or ""),
                      *(str(ref) for ref in _evidence_references(frontmatter)), body))


def _numbers_in_action(frontmatter: dict, body: str) -> set[str]:
    """Every whole number in the text and in the receipts of an action.

    An association always needs the number of the proposal in one of them, so a
    proposal whose number is absent has no observation and needs no reading.
    """
    history = frontmatter.get("action_state_history") or []
    reasons = [entry["reason"] for entry in (history if isinstance(history, list) else [])
               if isinstance(entry, dict) and isinstance(entry.get("reason"), str)]
    return set(re.findall(r"(?<![0-9])[0-9]+(?![A-Za-z0-9_])",
                          "\n".join((_cited_text(frontmatter, body), *reasons))))


def _action_observation(frontmatter: dict, body: str, pr: dict, repository: str) -> dict | None:
    if frontmatter.get("page_type") != "action":
        return None
    action_id = str(frontmatter.get("page_id") or "")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", action_id):
        return None
    try:
        _assert_no_secrets(action_id)
    except ActionTransitionError:
        return None
    number = pr.get("number")
    if not isinstance(number, int):
        return None
    references = _evidence_references(frontmatter)
    cited = _cited_text(frontmatter, body)
    numeric_reference = any(str(ref).strip() == str(number) for ref in references)
    numeric_next = str(frontmatter.get("next_action") or "").strip() == str(number)
    numeric_body = body.strip() == str(number)
    association = _action_reference(cited, number, repository, numeric=numeric_reference or numeric_next or numeric_body)
    if _receipt_associates(frontmatter, number, repository):
        association = True
    if association is False:
        return None
    state = frontmatter.get("action_state")
    responsible = str(frontmatter.get("owner_ref") or frontmatter.get("owner") or "action_owner")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", responsible):
        responsible = "action_owner"
    try:
        _assert_no_secrets(responsible)
    except ActionTransitionError:
        responsible = "action_owner"
    result = {"action_id": action_id, "pr": number, "responsible": responsible}
    if association is None:
        return {**result, "status": "waiting:action_reconciliation", "event": "repository_reference_ambiguous"}
    if state in TERMINAL_ACTION_STATES:
        return {**result, "status": "terminal", "event": "action_already_terminal"}
    if pr.get("state") == "OPEN":
        return {**result, "status": "linked", "event": "action_associated"}
    event = _event_time(pr.get("mergedAt") if pr.get("state") == "MERGED" else pr.get("closedAt"))
    if state not in NON_TERMINAL_ACTION_STATES or event is None:
        return {**result, "status": "waiting:action_reconciliation", "event": "action_state_or_closure_time_unavailable"}
    updated = frontmatter.get("updated_at")
    updated_str = str(updated or "")
    updated_time = _event_time(updated_str)
    try:
        updated_date = date.fromisoformat(updated_str) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", updated_str) else None
    except ValueError:
        updated_date = None
    if updated_date and updated_date >= event.date():
        return {**result, "status": "current", "event": "action_updated_after_proposal"}
    history = frontmatter.get("action_state_history") or []
    if not isinstance(history, list) or (history and not isinstance(history[-1], dict)):
        return {**result, "status": "waiting:action_reconciliation", "event": "receipt_time_unavailable"}
    last_receipt = (_event_time(history[-1].get("at") or history[-1].get("recorded_at")) if history else None)
    intervals: list[tuple[datetime, datetime]] = []
    if updated_time:
        intervals.append((updated_time, updated_time))
    elif updated_date:
        # A date without a timezone may refer to any local time at a UTC
        # offset from -12 to +14 hours. Only compare non-overlapping ranges.
        midnight = datetime.combine(updated_date, time.min, tzinfo=timezone.utc)
        intervals.append((midnight - timedelta(hours=14), midnight + timedelta(days=1, hours=12)))
    if last_receipt:
        intervals.append((last_receipt, last_receipt))
    if any(start >= event for start, _ in intervals):
        return {**result, "status": "current", "event": "action_updated_after_proposal"}
    if history and last_receipt is None:
        return {**result, "status": "waiting:action_reconciliation", "event": "receipt_time_unavailable"}
    if intervals and all(end <= event for _, end in intervals):
        return {**result, "status": "fix:action_stale", "event": "proposal_closed_after_action"}
    return {**result, "status": "waiting:action_reconciliation", "event": "action_update_time_ambiguous"}


def _action_findings(root: Path, base: str, prs: list[dict], repository: str) -> tuple[list[dict], bool]:
    """Read canonical action blobs from the observed target commit; never checkout."""
    try:
        config = config_from_mapping(yaml.safe_load(_blob(root, base, "wiki.config.yaml")))
        paths = WikiPaths(root, config)
        names = _git(root, "ls-tree", "-r", "--name-only", "-z", base).split("\0")
        considered = [p for p in prs if p.get("state") in {"OPEN", "MERGED", "CLOSED"}]
        findings = []
        for name in names:
            if not name.endswith(".md") or paths.collection_root(root / name, "actions_dirname") is None:
                continue
            fm, body = parse_frontmatter(_blob(root, base, name))
            numbers = _numbers_in_action(fm, body)
            for pr in considered:
                if str(pr.get("number")) not in numbers:
                    continue
                observation = _action_observation(fm, body, pr, repository)
                if observation is not None:
                    findings.append(observation)
        return findings, True
    except (OSError, ValueError, TypeError, ContributionError, yaml.YAMLError):
        return [], False


_WORKTREE_OWNER = re.compile(r"(?:^|\s)owner=(\S+)")


def _worktree_owner(reason: str | None) -> str | None:
    """A lock reason `owner=<thread reference>` declares the active owner."""
    match = _WORKTREE_OWNER.search(reason or "")
    return _thread_ref(match.group(1)) if match else None


OWNER_ACTIVITY_STATES = ("active", "ended")
_OWNER_ACTIVITY_MAX_BYTES = 64 * 1024


def owner_activity_from_mapping(data: Any) -> dict[str, str]:
    """Host observation `{owner reference: "active" | "ended"}`, bounded and filtered.

    Only owner references that pass the thread-reference filter and the two
    known states are kept; anything else is dropped, so it stays unknown.
    """
    if not isinstance(data, dict) or len(data) > 1000:
        raise ValueError("owner activity must be an object of at most 1000 entries")
    activity = {}
    for key, value in data.items():
        owner = _thread_ref(key) if isinstance(key, str) else None
        state = value.strip().lower() if isinstance(value, str) else ""
        if owner and state in OWNER_ACTIVITY_STATES:
            activity[owner] = state
    return activity


def load_owner_activity(path: Path) -> dict[str, str]:
    """Read a host-exported owner-activity JSON file; ValueError when unusable."""
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise ValueError("owner activity unreadable") from exc
    if len(raw) > _OWNER_ACTIVITY_MAX_BYTES:
        raise ValueError("owner activity too large")
    try:
        return owner_activity_from_mapping(json.loads(raw.decode("utf-8")))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("owner activity is not JSON") from exc


def _owner_finding(wt: dict, activity: dict[str, str] | None, proposal_head: str | None = None) -> dict:
    """Classify a worktree owner declaration against the host observation.

    An ended owner's folder is only `fix:` when its head is the one of the
    proposal, so its work is in the PR. A different head, or no proposal, may be
    unique work: `waiting:compare_worktree_head` (kit issue #531).
    """
    if not wt.get("locked"):
        # Declaration status only: an unlocked worktree may still be in use.
        return {"status": "warn:worktree_owner_undeclared", **wt}
    if not wt.get("owner"):
        return {"status": "warn:worktree_owner_unidentified", **wt}
    state = (activity or {}).get(wt["owner"], "unknown")
    if state == "ended":
        same = proposal_head is not None and wt.get("head") == proposal_head
        return {"status": "fix:worktree_owner_ended" if same else "waiting:compare_worktree_head",
                "owner_activity": state, "head_matches_proposal": same, **wt}
    if state == "active":
        return {"status": "observe:worktree_owner_active", "owner_activity": state, **wt}
    return {"status": "waiting:verify_worktree_owner", "owner_activity": "unknown", **wt}


def _pages_config(root: Path, repo: str) -> dict | None:
    """Read the platform's publication setting for the repository, read-only.

    `None` means the platform publishes no site from it. Anything that cannot be
    read raises, so that no branch is taken for leftover by guess (#508).
    """
    host, _, path = repo.partition("/")
    try:
        p = subprocess.run(["gh", "api", "--hostname", host, f"repos/{path}/pages"],
                           cwd=root, text=True, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ContributionError("publication_unverified") from exc
    if p.returncode:
        if "HTTP 404" in p.stderr:
            return None
        raise ContributionError("publication_unverified")
    try:
        config = json.loads(p.stdout)
    except json.JSONDecodeError as exc:
        raise ContributionError("publication_unverified") from exc
    if not isinstance(config, dict):
        raise ContributionError("publication_unverified")
    return config


def _publication(config: dict | None) -> dict | None:
    """The branch an active publication serves, with its evidence; a name alone is none."""
    if not config or config.get("build_type") == "workflow":
        return None
    source = config.get("source") if isinstance(config.get("source"), dict) else {}
    branch = source.get("branch")
    if not isinstance(branch, str) or not branch:
        return None
    return {"branch": branch, "evidence": {
        "provider": "github_pages", "build_type": config.get("build_type") or "legacy",
        "source_branch": branch, "source_path": source.get("path"),
        "status": config.get("status"), "html_url": config.get("html_url")}}


def _worktrees(root: Path) -> list[dict]:
    records = _git(root, "worktree", "list", "--porcelain").split("\n\n")
    result = []
    for index, record in enumerate(records):
        lines = record.splitlines()
        fields = dict(line.split(" ", 1) for line in lines if " " in line)
        flags = {line for line in lines if " " not in line}
        path = fields.get("worktree")
        if not path:
            continue
        branch = fields.get("branch", "").removeprefix("refs/heads/")
        prunable = "prunable" in flags or "prunable" in fields
        locked = "locked" in flags or "locked" in fields
        dirty = None
        if not prunable:
            try:
                p = subprocess.run(["git", "--no-optional-locks", "status", "--porcelain", "--untracked-files=normal"],
                                   cwd=path, text=True, capture_output=True)
                dirty = bool(p.stdout) if p.returncode == 0 else None
            except OSError:
                dirty = None
        item = {"path": path, "branch": branch or None, "head": fields.get("HEAD"), "dirty": dirty,
                "main": index == 0, "locked": locked, "prunable": prunable}
        owner = _worktree_owner(fields.get("locked")) if locked else None
        if owner:
            item["owner"] = owner
        result.append(item)
    return result


def _closure_reason_scope(pr: dict, approval: dict, *, residue: bool) -> str:
    """Check only recent closed PRs or ones with observable Git residue."""
    if residue:
        return "required"
    raw = approval.get("closure_reason_after")
    if raw is None or raw == "":
        return "out_of_scope"
    try:
        if isinstance(raw, datetime):
            raise ValueError
        cutoff = raw if isinstance(raw, date) else date.fromisoformat(str(raw))
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(raw)):
            raise ValueError
    except ValueError:
        return "waiting:closure_reason_policy"
    closed = _event_time(pr.get("closedAt"))
    if closed is None:
        return "waiting:closure_time"
    return "required" if closed.date() > cutoff else "out_of_scope"


def _missing_action_association(pr: dict, approval: dict | None, available: bool) -> dict:
    """Separate known legacy from new missing bindings and unknown evidence."""
    result = {"responsible": "integrator"}
    if not available:
        return {**result, "status": "waiting:action_reconciliation", "event": "action_source_unavailable"}
    cutoff = _event_time((approval or {}).get("action_association_adopted_at"))
    if cutoff is None:
        return {**result, "status": "waiting:action_reconciliation", "event": "action_association_cutoff_unavailable"}
    created = _event_time(pr.get("createdAt"))
    if created is None:
        return {**result, "status": "waiting:action_reconciliation", "event": "proposal_creation_time_unavailable"}
    if created <= cutoff:
        return {**result, "status": "informational", "event": "legacy_without_action_receipt"}
    return {**result, "status": "fix:action_association_required", "event": "new_proposal_missing_action_association",
            "scope": "observed_default_branch"}


def inspect(root: Path, number: int | None = None, owner_activity: dict[str, str] | None = None) -> dict:
    """Read Git and GitHub state. No fetch, checkout, gate execution or writes.

    `owner_activity` is an optional host observation of worktree owner threads
    (`owner_activity_from_mapping`). Without it every declared owner stays
    `unknown`: the check never infers that a thread is active or ended.
    """
    root = root.resolve()
    try:
        repo = _repository(root)
        default_lines = _git(root, "ls-remote", "--symref", "origin", "HEAD").splitlines()
        if not default_lines:
            return {"ok": False, "status": "waiting:default_branch"}
        default_line = default_lines[0]
        if not default_line.startswith("ref: refs/heads/") or not default_line.endswith("\tHEAD"):
            return {"ok": False, "status": "waiting:default_branch"}
        default = default_line.removeprefix("ref: refs/heads/").removesuffix("\tHEAD")
        remote_lines = _git(root, "ls-remote", "--heads", "origin").splitlines()
        remote = {line.split("\t", 1)[1].removeprefix("refs/heads/"): line.split("\t", 1)[0] for line in remote_lines if "\t" in line}
        base = remote.get(default, "")
        # Many proposals share one destination: read each destination commit once.
        policies: dict[str, dict[str, Any] | None] = {}
        def policy_at(sha: str) -> dict[str, Any] | None:
            if not SHA.fullmatch(sha):
                return None
            if sha not in policies:
                policies[sha] = policy(root, sha)
            return policies[sha]
        default_policy = policy_at(base)
        if default_policy is not None and default_policy.get("gate", "github_pr") != "github_pr":
            return {"ok": False, "status": "waiting:policy_adapter"}
        if number is None:
            prs = _gh(root, "pr", "list", "--repo", repo, "--state", "all", "--limit", "1000", "--json", FIELDS)
            if len(prs) >= 1000:
                return {"ok": False, "status": "waiting:proposal_inventory_truncated"}
        else:
            prs = [_gh(root, "pr", "view", str(number), "--repo", repo, "--json", FIELDS)]
        owner = repo.split("/")[1].lower()
        own = lambda p: (p.get("isCrossRepository") is False
                         and str((p.get("headRepositoryOwner") or {}).get("login") or "").lower() == owner)
        proposals = []
        closure_policies = []
        for pr in prs:
            target_base = remote.get(str(pr.get("baseRefName") or ""), "")
            approval = policy_at(target_base)
            # A deleted historical target falls back to the current default
            # branch; an existing but unreadable target remains unknown.
            closure_policies.append(approval if SHA.fullmatch(target_base) else default_policy)
            if pr.get("state") in {"MERGED", "CLOSED"}:
                proposals.append(evaluate(pr, {}, ancestry="unknown", human_approved=False))
                continue
            # A completed CI failure must be visible for every open proposal,
            # including drafts or those waiting on base, policy or review.
            if pr.get("state") == "OPEN" and _failed_ci_checks(pr):
                if own(pr) and remote.get(str(pr.get("headRefName") or "")) != pr.get("headRefOid"):
                    proposals.append({"number": pr.get("number"), "url": pr.get("url"),
                                      "head": pr.get("headRefOid"), "base": pr.get("baseRefOid"),
                                      "status": "waiting:head_observation"})
                else:
                    proposals.append(evaluate(pr, {}, ancestry="unknown", human_approved=False))
                continue
            if approval is None:
                proposals.append({"number": pr.get("number"), "url": pr.get("url"),
                                  "head": pr.get("headRefOid"), "base": pr.get("baseRefOid"),
                                  "status": "waiting:destination_policy"})
                continue
            if not own(pr) or remote.get(str(pr.get("headRefName") or "")) != pr.get("headRefOid"):
                proposals.append({"number": pr.get("number"), "url": pr.get("url"),
                                  "head": pr.get("headRefOid"), "base": pr.get("baseRefOid"),
                                  "status": "waiting:head_observation"})
                continue
            if pr.get("baseRefOid") != target_base:
                ancestry = "unknown"
            else:
                ancestry = _ancestry(root, target_base, str(pr.get("headRefOid") or ""))
            proposals.append(evaluate(pr, approval, ancestry=ancestry,
                                      human_approved=_human_review(root, repo, pr) if approval.get("require_human_review") is True else False))
        local_lines = _git(root, "for-each-ref", "--format=%(refname:short)%09%(objectname)", "refs/heads/").splitlines()
        local_heads = {line.split("\t", 1)[0]: line.split("\t", 1)[1]
                       for line in local_lines if "\t" in line}
        local = [line.split("\t", 1)[0] for line in local_lines]
        worktrees = _worktrees(root)
        open_heads = {p.get("headRefName") for p in prs if p.get("state") == "OPEN" and own(p)}
        open_refs = {(p.get("headRefName"), p.get("headRefOid")) for p in prs if p.get("state") == "OPEN" and own(p)}
        closed_heads = {p.get("headRefName") for p in prs if p.get("state") == "MERGED" and own(p)} - open_heads
        in_use = {w["branch"] for w in worktrees if w["branch"] and w.get("locked") and w.get("owner")
                  and (owner_activity or {}).get(w["owner"]) == "active"}
        present = set(local) | set(remote) | {w["branch"] for w in worktrees}
        for pr, observation, destination_policy in zip(prs, proposals, closure_policies):
            if pr.get("state") == "CLOSED" and not pr.get("mergedAt"):
                branch = pr.get("headRefName")
                head = pr.get("headRefOid")
                possible_branch = bool(branch and branch != default and branch in present)
                unknown_owner = bool(possible_branch and not own(pr) and pr.get("isCrossRepository") is not True)
                branch_present = bool(own(pr) and branch and branch != default and branch in present)
                residue = bool(own(pr) and branch and branch != default and head and
                               (branch, head) not in open_refs and
                               (remote.get(branch) == head or local_heads.get(branch) == head))
                detached = bool(head and any(w.get("head") == head and w.get("branch") is None
                                             for w in worktrees))
                residue |= bool(own(pr) and head and any(w.get("head") == head and
                                w.get("branch") == branch and branch != default and
                                (branch, head) not in open_refs for w in worktrees))
                uncertain_reuse = bool(number is not None and (branch_present or residue))
                if number is not None:
                    # A filtered view cannot tell whether another open PR uses
                    # the same branch and SHA, even when they still exist.
                    residue = False
                if number is None and branch_present and branch not in open_heads:
                    residue = True
                scope = (_closure_reason_scope(pr, destination_policy, residue=residue)
                         if destination_policy is not None else
                         "required" if residue else "waiting:destination_policy")
                if scope == "required":
                    observation["status"] = evaluate(pr, {}, ancestry="unknown", human_approved=False,
                                                     closure_reason_required=True)["status"]
                elif scope.startswith("waiting:"):
                    observation["status"] = scope
                elif unknown_owner:
                    observation["status"] = "waiting:head_repository"
                elif uncertain_reuse:
                    observation["status"] = "waiting:verify_branch_reuse"
                elif detached:
                    observation["status"] = "waiting:verify_detached_worktree"
            if pr.get("state") == "MERGED" and own(pr) and pr.get("headRefName") in closed_heads & present:
                observation["status"] = ("waiting:verify_branch_reuse" if number is not None
                                         else "observe:worktree_owner_active" if pr.get("headRefName") in in_use
                                         else "fix:merged_branch_or_worktree_remaining")
            if pr.get("state") == "MERGED" and any(w.get("branch") is None and w.get("head") == pr.get("headRefOid") for w in worktrees):
                observation["status"] = "waiting:verify_detached_worktree"
        # A filtered PR view cannot establish global inventory safely.
        hygiene = []
        if number is None:
            unowned = [branch for branch in remote if branch != default and branch not in open_heads]
            publication: dict | None = None
            publication_known = True
            if unowned:
                # Deleting the branch a site is served from takes the site down (#508).
                try:
                    publication = _publication(_pages_config(root, repo))
                except ContributionError:
                    publication_known = False
            leftover = [(branch, "fix:local_branch_without_pr") for branch in local
                        if branch != default and branch not in open_heads]
            for branch, without_pr in [*leftover, *((branch, "fix:remote_branch_without_pr") for branch in unowned)]:
                status = "fix:merged_branch_remaining" if branch in closed_heads else without_pr
                if publication and branch == publication["branch"]:
                    hygiene.append({"status": "observe:publication_branch_active", "branch": branch,
                                    "evidence": publication["evidence"]})
                elif not publication_known and branch in unowned:
                    hygiene.append({"status": "waiting:publication_unverified", "branch": branch})
                elif branch in in_use:  # Its owner is working in it: what is left to clean stays as information (#531).
                    hygiene.append({"status": "observe:worktree_owner_active", "branch": branch, "condition": status})
                else:
                    hygiene.append({"status": status, "branch": branch})
        action_findings, action_available = _action_findings(root, base, prs, repo)
        for pr, observation, destination_policy in zip(prs, proposals, closure_policies):
            if pr.get("state") in {"OPEN", "MERGED", "CLOSED"}:
                related = [f for f in action_findings if f["pr"] == observation["number"]]
                verified = any(f.get("event") != "repository_reference_ambiguous" for f in related)
                missing = None if verified else _missing_action_association(pr, destination_policy, action_available)
                observation["action_reconciliation"] = related + ([missing] if missing else [])
                if (pr.get("state") == "OPEN" and missing
                        and missing["event"] == "new_proposal_missing_action_association"):
                    observation.setdefault("pending", []).append("action_association")
                    if observation["status"] == "integrable":
                        observation["status"] = "waiting:action_association"
        hygiene.extend(f for f in action_findings if f["status"] == "fix:action_stale")
        open_oids = {p.get("headRefName"): p.get("headRefOid") for p in prs if p.get("state") == "OPEN" and own(p)}
        for wt in worktrees:
            if wt.get("prunable"):
                hygiene.append({"status": "fix:prunable_worktree", **wt})
                continue
            before = len(hygiene)
            if wt["dirty"] is None:
                hygiene.append({"status": "waiting:worktree_status", **wt})
            elif wt["dirty"]:
                hygiene.append({"status": "fix:dirty_worktree", **wt})
            elif wt["branch"] in closed_heads:
                hygiene.append({"status": "waiting:verify_branch_reuse" if number is not None
                                else "fix:merged_worktree_remaining", **wt})
            elif number is None and wt["branch"] != default and wt["branch"] not in open_heads:
                hygiene.append({"status": "fix:worktree_without_pr", **wt})
            elif number is None and not wt.get("main") and wt["branch"] != default:
                # An executor's worktree lives only while its owner is active:
                # it declares itself with `git worktree lock --reason
                # "owner=<thread>"` and removes the worktree after push. Whether
                # that thread is active or ended comes only from the host's
                # observation; without one, the owner stays unknown.
                hygiene.append(_owner_finding(wt, owner_activity, open_oids.get(wt["branch"])))
            # A running owner's folder is never a cleanup order: the condition stays as information (#531).
            if (len(hygiene) > before and hygiene[-1]["status"].startswith("fix:") and wt.get("locked")
                    and wt.get("owner") and (owner_activity or {}).get(wt["owner"]) == "active"):
                hygiene[-1] = {**hygiene[-1], "status": "observe:worktree_owner_active",
                               "owner_activity": "active", "condition": hygiene[-1]["status"]}
        return {"ok": True, "repository": repo, "base": base, "proposals": proposals, "hygiene": hygiene}
    except (ContributionError, OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return {"ok": False, "status": "waiting:observation_unavailable"}
