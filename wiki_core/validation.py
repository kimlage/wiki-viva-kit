"""Strict input checks shared by configuration, traversal and ingestion."""
from __future__ import annotations

import json
from pathlib import PurePosixPath

import yaml

from .detectors import contains_secret_structure
from .frontmatter import FRONTMATTER_RE


class ValidationError(ValueError): pass


class UniqueLoader(yaml.SafeLoader): pass

def _mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if not isinstance(key, str) or key in result: raise ValidationError('duplicate or invalid YAML key')
        result[key] = loader.construct_object(value_node, deep=deep)
    return result
UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def safe_path(value, *, allow_root=False):
    if allow_root and value == '.': return value
    if not isinstance(value, str) or not value or '\\' in value or value.startswith('/') or any(ord(c) < 32 or ord(c) == 127 for c in value): raise ValidationError('invalid relative path')
    if any(x in ('', '.', '..') for x in value.split('/')) or any(c in value for c in '*?[]'): raise ValidationError('invalid relative path')
    return str(PurePosixPath(value))


def within(path, scope): return scope == '.' or path == scope or path.startswith(scope + '/')


def reject_secrets(value):
    try:
        found = contains_secret_structure(value)
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValidationError('invalid query input') from exc
    if found: raise ValidationError('secret detected in query input')


def strict_metadata(item):
    """Read unambiguous page metadata for local source receipts."""
    match = FRONTMATTER_RE.match(item['text'])
    if match is None:
        if item['text'].startswith('---'): raise ValidationError('malformed query frontmatter')
        return {}
    try:
        if any(isinstance(token, yaml.AliasToken) for token in yaml.scan(match.group(1))):
            raise ValidationError('YAML aliases unsupported in query metadata')
        values = yaml.load(match.group(1), Loader=UniqueLoader)
    except (yaml.YAMLError, ValueError, TypeError) as exc: raise ValidationError('ambiguous query frontmatter') from exc
    if not isinstance(values, dict): raise ValidationError('invalid query frontmatter')
    reject_secrets(values)
    return values


def strict_json_loads(text):
    """Ambiguous JSON never supplies a request or receipt."""
    def pairs(values):
        result = {}
        for key, value in values:
            if key in result: raise ValueError('duplicate JSON key')
            result[key] = value
        return result
    def constant(_): raise ValueError('non-finite JSON value')
    return json.loads(text, object_pairs_hook=pairs, parse_constant=constant)


def blocker(action, target, reason, owner, required_action, resume_condition, status='pending', interface=None):
    if status not in ('pending', 'denied', 'uncertain'):
        raise ValidationError('invalid blocker status')
    if not all(isinstance(x, str) and x for x in (action, target, reason, owner, required_action, resume_condition)):
        raise ValidationError('incomplete blocker')
    return {'action': action, 'target': target, 'reason': reason, 'owner': owner,
            'required_action': required_action, 'interface': interface,
            'resume_condition': resume_condition, 'status': status}
