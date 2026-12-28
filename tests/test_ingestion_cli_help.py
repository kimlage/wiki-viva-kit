"""Public command help distinguishes folder policy from compatibility."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("script", ["wiki_ingest.py", "wiki_llm_context_pass.py"])
def test_help_redirect_matches_retired_cli_behavior(script, tmp_path):
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / script), "--root", str(tmp_path),
         "--source", "missing.md", "--context", "synthetic",
         "--approved-revision", "a" * 40, "--policy-context", "root"],
        capture_output=True, text=True,
    )
    assert result.returncode == 2
    assert "new approved v1 ingestion is retired" in result.stderr
    assert "--source-stage" not in result.stderr
    assert not list(tmp_path.iterdir())
