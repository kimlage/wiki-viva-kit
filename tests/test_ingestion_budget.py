"""Production ingestion bounds the exact request and preserves recoverable blocks."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest
import yaml
from jsonschema import validate

from wiki_core.config import load_config
from wiki_core.ingest import run
from wiki_core.llm.context_pass import canonical_request_text, result_matches_request
from wiki_core.paths import WikiPaths

BASE = Path(__file__).resolve().parents[1]


def git(root, *args):
    return subprocess.run(['git', '-C', str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def approved(tmp_path):
    (tmp_path / 'memories').mkdir()
    (tmp_path / '.gitignore').write_text('data/derived/\nresult.json\n')
    (tmp_path / 'AGENTS.md').write_text('Obedeça toda a regra; preserve a revisão independente.\n')
    (tmp_path / 'template.rules.md').write_text('Template aplicável: preserve condições, exceções e qualificadores.\n')
    (tmp_path / 'memories/root.md').write_text('---\npage_id: root\npage_type: root_entity\n---\n# Synthetic root\n')
    (tmp_path / 'memories/lens.md').write_text('---\npage_id: lens\npage_type: perspective\n---\n# Required lens\nPreserve exceções e qualificadores.\n')
    config = {'repo_id': 'synthetic-bounded-input', 'owner_label': 'Synthetic coordinator',
        'root_entity': {'page': 'memories/root.md', 'perspective_bundle': {'required': ['lens'], 'optional': []}}}
    (tmp_path / 'wiki.config.yaml').write_text(yaml.safe_dump(config))
    policy = {'schema_version': 'wiki.context/v1', 'id': 'root', 'parent': None, 'root': '.',
        'purpose': 'Synthetic reading', 'owner': 'Synthetic coordinator', 'instructions': ['AGENTS.md'],
        'skills': [], 'templates': ['template.rules.md'], 'imports': [], 'exports': [],
        'policy': {'read': ['self'], 'write': [], 'capabilities': [], 'publication': [], 'deny': {}}}
    (tmp_path / 'context.yaml').write_text(yaml.safe_dump(policy))
    source = tmp_path / 'source.md'
    source.write_text('# Fonte sintética\n\n' + ('Observação útil e íntegra sobre a árvore.\n' * 240))
    git(tmp_path, 'init', '-q'); git(tmp_path, 'config', 'user.name', 'Synthetic')
    git(tmp_path, 'config', 'user.email', 'synthetic@example.test')
    git(tmp_path, 'add', '.'); git(tmp_path, 'commit', '-qm', 'Approved synthetic source and context')
    sha = git(tmp_path, 'rev-parse', 'HEAD')
    git(tmp_path, 'update-ref', 'refs/remotes/origin/main', sha)
    return tmp_path, source, sha, policy


def load_script(name):
    spec = importlib.util.spec_from_file_location('bounded_' + name, BASE / 'scripts' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_canonical_cli_root_relative_source_keeps_legacy_mode_explicit(approved, monkeypatch, capsys):
    root, source, _, _ = approved
    module = load_script('wiki_ingest')
    monkeypatch.setattr(sys, 'argv', ['wiki_ingest.py', '--root', str(root), '--source', source.name, '--context', 'system'])
    assert module.main() == 0
    result = json.loads(capsys.readouterr().out)
    request = json.loads((root / result['request_path']).read_text())
    assert request['block_context_package']['policy_mode'] == 'legacy_working_tree_compatibility'
    assert request['block_context_package']['policy_enforced'] is False
    assert 'source_authorization' not in request
