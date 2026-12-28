"""Legacy switches must fail before an unrestricted operation can begin."""
from pathlib import Path
import subprocess
import sys

import pytest

from tests.test_wiki_check import TOLD, clean, wiki  # noqa: F401

from wiki_core.validation import safe_path, strict_json_loads, strict_metadata


@pytest.mark.parametrize("command,options", [
    ("audit", ["--check", "--only", "secrets", "--context-guard", ""]),
    ("audit", ["--check", "--only", "impact"]),
    ("audit", ["--check", "--query-context", "root"]),
    ("input_stage", ["--write", "--context-guard", "root"]),
    ("check_methodology_coverage", ["--check", "--context-plan"]),
    ("coordination", ["--source-stage", "prepare"]),
    ("page_graph", ["--impact", "--write"]),
])
def test_retired_routes_do_not_fall_back_to_local_read_or_write(tmp_path, command, options):
    script = Path(__file__).parents[1] / "scripts" / f"wiki_{command}.py"
    result = subprocess.run([sys.executable, str(script), *options], input="", text=True,
                            capture_output=True, cwd=tmp_path)
    assert result.returncode == 2 and not result.stdout
    assert "usage:" in result.stderr and "Traceback" not in result.stderr
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("path", [".", "..", "a/../b", "/a", "a//b", "a\\b", "a\n", "a/*", "a/[ab]"])
def test_path_must_be_literal_and_relative(path):
    with pytest.raises(ValueError):
        safe_path(path)
    assert safe_path(".", allow_root=True) == "."


@pytest.mark.parametrize("value", ['{"a":{"x":1,"x":2}}', "[NaN]", "[Infinity]", "[-Infinity]"])
def test_ambiguous_receipt_is_rejected(value):
    with pytest.raises(ValueError):
        strict_json_loads(value)


@pytest.mark.parametrize("fields", ["name: a\nname: b", "name: &a x\nref: *a", "api_key: " + "aB3dE9fG2hJ7kL4mN8pQ5rS6tU1vW0xY"])
def test_untrusted_metadata_is_rejected_without_echo(fields):
    with pytest.raises(ValueError) as exc:
        strict_metadata({"text": f"---\n{fields}\n---\n"})
    assert fields.split()[-1] not in str(exc.value).split()

def test_historical_fields_do_not_require_a_policy_or_a_ledger(wiki):
    page = "memories/garden/beds.md"
    wiki.swap(page, "title: Beds", """title: Beds
information_requirements:
  - target: memories/old.md
    query: {scope: retired}
    authority_digest: historical
affected_pages:
  must_update: [memories/old.md]
impact_closure: {}""")
    wiki.swap("wiki.config.yaml", "run: [wiki, kit]", "run: [wiki, kit, impact]")
    wiki.add("memories/system/log.md", TOLD)
    wiki.commit()
    report = wiki.check()
    assert report["ok"], wiki.text
    assert "impact" not in {row["name"] for row in report["checks"]}
