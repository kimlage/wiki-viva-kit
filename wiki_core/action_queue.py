"""Read the pending queue from canonical actions, without a shared generated file."""
from __future__ import annotations

import re
from pathlib import Path

from wiki_core.action_state import (CANONICAL_ACTION_STATES, NON_TERMINAL_ACTION_STATES,
                                    legacy_action_state_from_body, resolve_action_state)
from wiki_core.action_transition import (
    ActionTransitionError, _lifecycle_contract_error, _parse_document,
    action_transition_diagnostics,
)
from wiki_core.config import WikiConfig, load_config
from wiki_core.git_env import git_tree_blobs, local_git_tree, read_git_blobs
from wiki_core.git_safety import GitSafetyError
from wiki_core.page_reads import read_page_text
from wiki_core.paths import WikiPaths

DERIVED_POINTER = """# Pending actions

<!-- wiki-viva:derived-action-queue -->
The active queue is derived from action pages.
Run `wiki action-queue` or open the action board."""
# The text that a wiki may still have, from before the commands were written by their names.
FORMER_POINTER = DERIVED_POINTER.replace("wiki action-queue", "python3 -m scripts.wiki_action_queue")
POINTER_METADATA_KEYS = frozenset({
    'page_id', 'page_type', 'title', 'context', 'visibility', 'updated_at',
    'stale_after_days', 'sources_policy', 'gate', 'sensitive_data_policy',
    'owner', 'moc_parent', 'status',
})


def pointer_errors(root: Path, paths: WikiPaths) -> list[str]:
    """Accept only the complete static pointer, never a materialized queue."""
    path = paths.pending_actions_file
    try:
        relative = path.relative_to(root)
        if '..' in relative.parts:
            raise ValueError
        path.resolve().relative_to(root)
    except ValueError:
        return ['pending queue path outside repository']
    cursor = root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            return ['pending queue path contains a symlink']
    if not path.exists():
        return []
    rel = relative.as_posix()
    try:
        fm, body = _parse_document(read_page_text(path))
    except ActionTransitionError:
        return [f'{rel}: invalid queue frontmatter']
    if set(fm) - POINTER_METADATA_KEYS or any(isinstance(v, (list, dict, set)) for v in fm.values()):
        return [f'{rel}: pointer contains unsupported or materialized metadata']
    normalized = body.replace('\r\n', '\n').replace('\r', '\n')
    if normalized not in (f'\n{DERIVED_POINTER}\n', f'\n{FORMER_POINTER}\n'):
        return [f'{rel}: queue must contain only the exact derived pointer']
    return []


def _inventory(documents: dict[str, str], *, allow_legacy: bool = False,
               parsed: dict[str, tuple[dict, str]] | None = None) -> tuple[dict[str, tuple[str, dict, str]], list[str]]:
    """The actions by ``page_id``. ``parsed`` keeps each text that was interpreted, for a second inventory."""
    parsed = {} if parsed is None else parsed
    actions = {}
    errors = []
    for path, text in sorted(documents.items()):
        try:
            if text not in parsed:
                parsed[text] = _parse_document(text)
            fm, body = parsed[text]
        except ActionTransitionError:
            errors.append(f'{path}: invalid frontmatter')
            continue
        if fm.get('page_type') != 'action':
            continue
        page_id = fm.get('page_id')
        state = fm.get('action_state')
        if allow_legacy and 'action_state' not in fm:
            # A copy: ``parsed`` keeps this header for the inventory of the base too, where the same text
            # must stay without the state read from its body. Without it, an error of the base is lost.
            fm = dict(fm)
            state = resolve_action_state(fm, legacy_state=legacy_action_state_from_body(body)).state
            fm['action_state'] = state
            legacy = True
        else:
            legacy = False
        if not isinstance(page_id, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,160}', page_id):
            errors.append(f'{path}: invalid page_id')
            continue
        if page_id in actions:
            errors.append(f'{path}: duplicate page_id')
            continue
        if state not in CANONICAL_ACTION_STATES:
            errors.append(f'{path}: invalid action_state')
        elif not legacy:
            error = _lifecycle_contract_error(fm, state)
            if error:
                errors.append(f'{path}: {error}')
        actions[page_id] = (path, fm, text)
    return actions, errors


def _documents(root: Path, paths: WikiPaths) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): read_page_text(p)
            for p in paths.action_files() if p != paths.pending_actions_file}


def _row(page_id: str, path: str, fm: dict) -> dict:
    return {'page_id': page_id, 'path': path, 'title': str(fm.get('title') or page_id),
            'state': fm.get('action_state'), 'next_action': str(fm.get('next_action') or '')}


def read_actions(root: Path, *, config: WikiConfig | None = None) -> tuple[list[dict], list[str]]:
    """The actions in any state, by path, with the rows of the queue, and what is wrong in the ones with a problem."""
    root = root.resolve()
    actions, errors = _inventory(_documents(root, WikiPaths(root, config or load_config(root))), allow_legacy=True)
    rows = [_row(page_id, path, fm) for page_id, (path, fm, _text) in actions.items()]
    return sorted(rows, key=lambda row: row['path'].split('/')), errors


def base_actions(root: Path, base: str, *, paths: WikiPaths | None = None,
                 parsed: dict[str, tuple[dict, str]] | None = None):
    """Index the base by stable page ID, including actions renamed since the fork."""
    paths = paths or WikiPaths(root, load_config(root))
    try:
        blobs = git_tree_blobs(local_git_tree(root, 'ls-tree', '-r', '-z', base))
    except (OSError, GitSafetyError):
        return None, ['base action inventory unavailable']
    dirname = paths.config.paths['actions_dirname']
    selected = [rel for rel in blobs if rel.endswith('.md') and dirname in rel
                and paths.collection_root(root / rel, 'actions_dirname') is not None]
    try:
        contents = read_git_blobs(lambda args, data: local_git_tree(root, *args, input_bytes=data),
                                  [blobs[rel] for rel in selected])
        return _inventory({rel: raw.decode('utf-8') for rel, raw in zip(selected, contents)}, parsed=parsed)
    except (OSError, GitSafetyError, UnicodeError):
        return None, ['base action blob unavailable']


def read_queue(root: Path, *, base: str | None = None, config: WikiConfig | None = None,
               allow_legacy: bool = False) -> tuple[list[dict], list[str]]:
    """Read all configured action collections; optionally audit against a Git base."""
    root = root.resolve()
    paths = WikiPaths(root, config or load_config(root))
    parsed: dict[str, tuple[dict, str]] = {}
    current, errors = _inventory(_documents(root, paths), allow_legacy=allow_legacy, parsed=parsed)
    if base is not None:
        errors.extend(pointer_errors(root, paths))
        previous, base_errors = base_actions(root, base, paths=paths, parsed=parsed)
        if previous is None:
            return [], errors + base_errors
        errors.extend(f'base: {error}' for error in base_errors)
        for page_id, (old_path, _fm, old_text) in previous.items():
            if page_id not in current:
                errors.append(f'{old_path}: action missing from current inventory')
                continue
            path, _fm, text = current[page_id]
            if text != old_text:
                errors.extend(f'{path}: {item.code}' for item in action_transition_diagnostics(old_text, text))
    rows = [_row(page_id, path, fm)
            for page_id, (path, fm, _text) in current.items() if fm.get('action_state') in NON_TERMINAL_ACTION_STATES]
    order = {'in_progress': 0, 'open': 1, 'blocked': 2, 'waiting_human': 3}
    rows.sort(key=lambda row: (order[row['state']], row['title'].casefold(), row['page_id']))
    return rows, errors
