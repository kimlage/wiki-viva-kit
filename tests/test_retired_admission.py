"""Legacy switches must fail before an unrestricted operation can begin."""
from pathlib import Path
import subprocess
import sys

import pytest

from tests.test_wiki_check import TOLD, clean, git, wiki  # noqa: F401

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


@pytest.mark.parametrize("manifest", ["wiki.config.yaml", "context.yaml", "memories/garden/context.yaml"])
def test_denial_stops_before_ordinary_reads_until_removed(wiki, manifest, monkeypatch):
    import json
    import yaml
    from scripts import wiki_audit, wiki_page_graph
    from wiki_core.check import report_to_dict, run_check
    from wiki_core.config import load_config
    from wiki_core.ingest import run

    source = "memories/garden/beds.md"
    rule = {"owner": "Synthetic", "policy": {"read": ["self"], "deny": {"read": ["self/" + source]}}}
    if manifest == "wiki.config.yaml":
        wiki.add(manifest, yaml.safe_dump({"context_access": {".": rule}}))
    else:
        wiki.write(manifest, yaml.safe_dump({"schema_version": "wiki.context/v1", **rule}))
    original = Path.open

    def guard(path, *args, **kwargs):
        if path == wiki.path / source:
            pytest.fail("opened denied content")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", guard)
        report = report_to_dict(run_check(wiki_audit))
        assert not report["ok"] and not report["complete"] and report["pages_read"] == 0
        assert report["errors"][0]["code"] == "legacy_denial"
        assert wiki.old(wiki_audit, "--check", "--only", "secrets") == 1
        assert wiki.old(wiki_page_graph, "--check") == 1
        result = run(str(wiki.path / source), "garden", wiki.path, load_config(wiki.path), entry_folder="memories/garden")
        assert result.context_error_code == "legacy_access_denied" and not result.written
        for response in (report, result.to_dict()):
            message = json.dumps(response)
            assert "outside the wiki folder" in message and "Remove the denial" in message
            assert source not in message

    rule["policy"]["deny"] = {}
    if manifest == "wiki.config.yaml":
        config = yaml.safe_load(wiki.read(manifest))
        config["context_access"] = {".": rule}
        wiki.write(manifest, yaml.safe_dump(config))
    else:
        wiki.write(manifest, yaml.safe_dump(rule))
    wiki.add("memories/system/log.md", TOLD)
    wiki.commit()
    assert wiki.check()["ok"], wiki.text


def test_legacy_rules_do_not_cross_repository_or_symlink_boundaries(tmp_path):
    from wiki_core.config import WikiConfig, legacy_access_problem
    root = tmp_path / "wiki"
    other = root / "other"
    (other / ".git").mkdir(parents=True)
    (other / "context.yaml").write_text("policy: {deny: {read: [self]}}\n")
    (root / "linked").symlink_to(other, target_is_directory=True)
    assert legacy_access_problem(root, WikiConfig()) is None


@pytest.mark.parametrize("folder", ["data/raw/export", "data/raw/Exportac\u0327a\u0303o"])
@pytest.mark.parametrize("original", ["policy: {deny: {read: [other]}}\n", "policy: [unclosed\n"])
def test_an_ignored_original_is_never_opened_nor_taken_for_a_rule(wiki, monkeypatch, folder, original):
    from scripts import wiki_audit
    from wiki_core.check import report_to_dict, run_check
    from wiki_core.config import load_config
    from wiki_core.ingest import run

    ignored = folder + "/context.yaml"
    wiki.write(".gitignore", "/data/raw/\n")
    for name in ("AGENTS.md", "index.md", "leaf.txt"):
        wiki.write("work/" + name, "Synthetic\n")
    wiki.add("memories/system/log.md", TOLD)
    wiki.commit()
    wiki.write(ignored, original)
    opened, original_open = [], Path.open

    def watched(path, *args, **kwargs):
        opened.append(path.name)
        return original_open(path, *args, **kwargs)

    def intake():
        return run(str(wiki.path / "work/leaf.txt"), "garden", wiki.path, load_config(wiki.path),
                   entry_folder="work", write=False, record_score=False)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", watched)
        assert wiki.check()["ok"], wiki.text
        assert intake().context_error_code is None
        assert "wiki.config.yaml" in opened and "context.yaml" not in opened

    # A rule that Git tracks counts, even below an ignored folder.
    rule = "data/raw/kept/context.yaml"
    wiki.write(rule, "policy: {deny: {read: [other]}}\n")
    subprocess.run(["git", "add", "-f", rule], cwd=wiki.path, check=True)
    report = report_to_dict(run_check(wiki_audit))
    assert [row["code"] for row in report["errors"]] == ["legacy_denial"] and report["pages_read"] == 0
    assert intake().context_error_code == "legacy_access_denied"


def test_a_tracked_rule_counts_when_git_spells_its_folder_in_another_way(wiki):
    from wiki_core.config import _policy_manifests, legacy_access_problem, load_config

    # On macOS, Git can list one file as tracked and, with composed accents, as ignored.
    rule = "vault/Exportac\u0327a\u0303o/context.yaml"
    wiki.write(".gitignore", "/vault/\n")
    wiki.write(rule, "policy: {deny: {read: [self/leaf.txt]}}\n")
    for command in (["config", "core.precomposeunicode", "false"], ["add", "-f", ".gitignore", rule],
                    ["commit", "-qm", "Synthetic rule"], ["config", "core.precomposeunicode", "true"]):
        git(wiki.path, *command)
    assert [path.name for path in _policy_manifests(wiki.path)] == ["context.yaml"]
    problem = legacy_access_problem(wiki.path, load_config(wiki.path))
    assert problem and "cannot enforce" in problem[0]


def test_rules_are_not_skipped_when_git_cannot_tell_what_it_ignores(tmp_path):
    from wiki_core.config import WikiConfig, legacy_access_problem
    (tmp_path / "context.yaml").write_text("owner: Synthetic\n")
    assert legacy_access_problem(tmp_path, WikiConfig()) is None
    (tmp_path / ".git").mkdir()
    problem = legacy_access_problem(tmp_path, WikiConfig())
    assert problem and "could not be checked safely" in problem[0]
