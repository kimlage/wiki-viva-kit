"""Synthetic secrets in local metadata and private reader output."""
import json
import subprocess
import sys
from pathlib import Path
import pytest
from wiki_core.detectors import scan_text

from tests.test_repository_reader import repository, commit  # noqa: F401

def test_safe_private_text_remains_available():
    private='Synthetic CPF 529.982.247-25'
    assert any(f.category=='pii' for f in scan_text(private))


def test_reader_keeps_safe_synthetic_private_field(repository):
    collection = repository
    (collection / "finance/costs").mkdir(parents=True, exist_ok=True)
    private='Synthetic CPF 529.982.247-25'
    (collection/'finance/costs/private.md').write_text('---\npage_id: synthetic-private\nnote: "'+private+'"\n---\nSafe.\n')
    commit(collection)
    script=Path(__file__).resolve().parents[1]/'scripts/wiki_read.py'
    out=subprocess.run([sys.executable,str(script),'--root',str(collection),'--revision','HEAD','--mode','read','--allow-path','finance/costs/private.md','--ref','finance/costs/private.md','--field','note'],capture_output=True,text=True)
    assert out.returncode==0 and json.loads(out.stdout)['value']==private


def test_cyclic_structured_data_fails_without_echo():
    from wiki_core.detectors import contains_secret_structure
    value=[];value.append(value)
    with pytest.raises(ValueError) as error: contains_secret_structure(value)
    assert str(error.value)=='invalid structured data'
