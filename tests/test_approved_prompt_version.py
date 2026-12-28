"""Approved captures cannot deliver legacy unbound recording instructions."""

import json
import shutil
import sys

import pytest
import yaml

from test_ingestion_budget import approved, git, load_script  # noqa: F401
from wiki_core.config import load_config
from wiki_core.ingest import run
from wiki_core.llm import context_pass
from wiki_core.paths import WikiPaths
def _pin_version(root, version):
    path = root / 'wiki.config.yaml'
    config = yaml.safe_load(path.read_text())
    config.setdefault('llm', {}).setdefault('prompt_versions', {})['context_deep_read'] = version
    path.write_text(yaml.safe_dump(config))
    git(root, 'add', 'wiki.config.yaml')
    git(root, 'commit', '-qm', 'Configure synthetic prompt version')
    sha = git(root, 'rev-parse', 'HEAD')
    git(root, 'update-ref', 'refs/remotes/origin/main', sha)
    return sha


@pytest.mark.parametrize('version', ['v1', 'v2', 'v3'])
def test_historical_prompt_versions_still_work_in_working_tree_compatibility(approved, version, monkeypatch, capsys):
    root, source, _, _ = approved
    _pin_version(root, version)
    result = run(str(source), 'system', root, load_config(root))
    assert not result.blocked and result.request_path
    request = json.loads((root / result.request_path).read_text())
    assert request['prompt_version'] == version
    assert f'context_deep_read {version}' in request['prompt']
    assert '--record-result <file-or-stdin>.json --context <context>' in request['prompt']
    assert 'source_authorization' not in request

    llm = load_script('wiki_llm_context_pass')
    monkeypatch.setattr(sys, 'argv', ['wiki_llm_context_pass.py', '--root', str(root),
        '--source', str(source), '--context', 'system', '--emit-request'])
    assert llm.main() == 0
    reemitted = root / capsys.readouterr().out.strip()
    renewed = json.loads(reemitted.read_text())
    assert renewed['prompt_version'] == version
    assert f'context_deep_read {version}' in renewed['prompt']
    assert 'source_authorization' not in renewed
