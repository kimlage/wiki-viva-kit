"""Issue #555: archiving a proposal never rewrites an entry that was already written."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROPOSAL = "memories/system/ingestion/2026-01-08-almanac.md"
ARCHIVED = "memories/system/ingestion/archive/2026-01-08-almanac.md"
OLD_LINE = "The [proposal](ingestion/2026-01-08-almanac.md) waits for a review."
EVENT_LINE = "Read in the [proposal](../2026-01-08-almanac.md)."


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout


def write(root: Path, rel: str, text: str) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text, encoding="utf-8")


def synthetic_wiki(root: Path) -> None:
    write(root, "wiki.config.yaml", "repo_id: synthetic-almanac\ncontexts: example\n")
    write(root, PROPOSAL, "---\npage_id: almanac-proposal\ngate_state: rejected\n---\n\n"
          "# Almanac\n\nSee the [log](../log.md).\n")
    write(root, "memories/system/log.md", "---\npage_id: log\npage_type: system_log\n"
          f"related_pages:\n  - {PROPOSAL}\n---\n\n# Log\n\n## [2026-01-08] Read the almanac\n\n"
          f"{OLD_LINE}\nAlso cited as {PROPOSAL}.\n")
    write(root, "memories/system/ingestion/events/2026-01-09-other.md",
          "---\npage_id: other-event\npage_type: ingestion_event\n"
          f"related_pages:\n  - {PROPOSAL}\n---\n\n# Other event\n\n{EVENT_LINE}\n")
    write(root, "memories/example/index.md", "---\npage_id: example-hub\n---\n\n"
          "# Example\n\nThe [almanac](../system/ingestion/2026-01-08-almanac.md) was rejected.\n")
    git(root, "init", "-q", "-b", "main")
    git(root, "-c", "user.name=Synthetic", "-c", "user.email=synthetic@example.test", "add", ".")
    git(root, "-c", "user.name=Synthetic", "-c", "user.email=synthetic@example.test",
        "commit", "-qm", "synthetic base")


def test_archive_moves_an_event_that_links_to_its_proposal(tmp_path):
    synthetic_wiki(tmp_path)
    event = "memories/system/ingestion/events/2026-01-08-almanac.md"
    write(tmp_path, event, f"---\npage_id: almanac-event\npage_type: ingestion_event\n---\n\n{EVENT_LINE}\n")
    text = (tmp_path / PROPOSAL).read_text(encoding="utf-8")
    write(tmp_path, PROPOSAL, text.replace("gate_state: rejected\n", f"gate_state: rejected\nevent_ref: {event}\n"))
    git(tmp_path, "add", ".")
    git(tmp_path, "-c", "user.name=Synthetic", "-c", "user.email=synthetic@example.test", "commit", "-qm", "event")
    done = run_script(tmp_path, "wiki_archive.py", "--apply")
    assert done.returncode == 0, done.stderr
    archived_event = tmp_path / "memories/system/ingestion/archive/events/2026-01-08-almanac.md"
    assert archived_event.is_file() and not (tmp_path / event).exists()
    link = archived_event.read_text(encoding="utf-8").split("](")[1].split(")")[0]
    assert (archived_event.parent / link).resolve() == (tmp_path / ARCHIVED).resolve()
    # Everything that changed is staged, so a plain commit records what is on disk.
    assert git(tmp_path, "diff", "--name-only") == ""
    assert "gate_state: archived" in git(tmp_path, "show", f":{ARCHIVED}")


def run_script(wiki: Path, name: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / name), *args],
                          capture_output=True, text=True, cwd=wiki,
                          env={**os.environ, "WIKI_INSTALLED_CONTENT_ROOT": str(wiki)})


def test_proposals_of_different_sources_do_not_replace_each_other(tmp_path):
    synthetic_wiki(tmp_path)

    def propose(source: str, date: str) -> tuple[Path, str]:
        done = run_script(tmp_path, "wiki_new_ingest.py", "--source", source, "--date", date)
        assert done.returncode == 0, done.stderr
        path, _, rest = done.stdout.partition("\n")
        return Path(path), rest

    first, _ = propose("https://video.example.com/watch?v=AAA", "2026-01-10")
    second, said = propose("https://video.example.com/watch?v=BBB", "2026-01-10")
    home, _ = propose("https://one.example.com/", "2026-01-10")
    other_home, _ = propose("https://two.example.com/", "2026-01-10")
    assert said == ""
    assert len({first, second, home, other_home}) == 4
    assert first.name.startswith("2026-01-10-system-watch-")
    for path in (first, second, home, other_home):
        text = path.read_text(encoding="utf-8")
        assert "gate_state: created" in text and f"page_id: ingestion-{path.stem}\n" in text
        assert f"event_ref: memories/system/ingestion/events/{path.name}\n" in text
    # A later proposal of the same source still takes the place of the one that waits.
    _, said = propose("https://video.example.com/watch?v=AAA", "2026-01-11")
    assert said == f"superseded: {first.name}\n"
    # Also of one from before the hash, and not of another source with the same name.
    for path in (second, home):
        former = path.read_text(encoding="utf-8")
        for line in former.splitlines():
            if line.startswith("rebase_key: "):
                former = former.replace(line, line[:-9])
        path.write_text(former, encoding="utf-8")
    _, said = propose("https://video.example.com/watch?v=BBB", "2026-01-12")
    assert said == f"superseded: {second.name}\n"
    assert "gate_state: superseded" in second.read_text(encoding="utf-8")
    assert "gate_state: created" in home.read_text(encoding="utf-8")


@pytest.mark.parametrize("extra", [[], ["--dry-run"]])
def test_a_source_address_with_a_secret_never_becomes_a_proposal(tmp_path, extra):
    synthetic_wiki(tmp_path)
    token = "ghp_" + "Zk7Qw2Lm9Xr4Tb6Vn8Cy1Hd3Jf5Pg0Ns2RaT"
    done = run_script(tmp_path, "wiki_new_ingest.py", "--source",
                      f"https://files.example.com/d/report?access_token={token}", *extra)
    assert done.returncode == 2
    assert done.stderr.startswith("BLOCKED: 1 secret(s)")
    assert token not in done.stdout + done.stderr
    assert git(tmp_path, "status", "--short") == ""


def test_archive_keeps_log_entries_and_events_and_updates_the_rest(tmp_path):
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    synthetic_wiki(wiki)
    event = "memories/system/ingestion/events/2026-01-09-other.md"
    event_before = (wiki / event).read_text()
    done = run_script(wiki, "wiki_archive.py", "--apply")
    assert done.returncode == 0, done.stderr
    assert (wiki / ARCHIVED).is_file() and not (wiki / PROPOSAL).exists()
    log = (wiki / "memories/system/log.md").read_text()
    # The entries stay as they were written; the header says what is true today.
    assert OLD_LINE in log and f"Also cited as {PROPOSAL}." in log
    assert log.split("\n---\n", 1)[0].endswith(f"related_pages:\n  - {ARCHIVED}")
    # An event that stays where it is keeps its text and its header.
    assert (wiki / event).read_text() == event_before
    # An ordinary page follows the move, and so do the relative links of the moved page.
    assert "(../system/ingestion/archive/2026-01-08-almanac.md)" in (wiki / "memories/example/index.md").read_text()
    assert "[log](../../log.md)" in (wiki / ARCHIVED).read_text()
    assert "memories/system/log.md" in done.stderr and "entry" in done.stderr


def test_only_a_wiki_with_an_open_log_is_told_to_write_in_it(tmp_path):
    """Issue #566: a wiki that closed its log is not sent there."""
    for name, more in (("open", ""), ("closed", "approval: {require_log_update: false}\n")):
        wiki = tmp_path / name
        wiki.mkdir()
        synthetic_wiki(wiki)
        write(wiki, "wiki.config.yaml", (wiki / "wiki.config.yaml").read_text() + more)
        done = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/wiki_archive.py"), "--apply"],
                              capture_output=True, text=True, cwd=wiki,
                              env={**os.environ, "WIKI_INSTALLED_CONTENT_ROOT": str(wiki)})
        assert done.returncode == 0 and ("Add an entry to memories/system/log.md" in done.stderr) == (name == "open"), done.stderr


def test_a_proposal_takes_a_context_that_only_the_config_has(tmp_path):
    synthetic_wiki(tmp_path)
    done = run_script(tmp_path, "wiki_new_ingest.py", "--source", "https://example.com/seeds", "--context", "example", "--dry-run")
    assert done.returncode == 0, done.stderr
    assert "context: example\n" in done.stdout and "example/index.md" in done.stdout


def test_ingesting_what_is_not_one_file_says_so_and_writes_nothing(tmp_path):
    synthetic_wiki(tmp_path)
    for source, problem in (("none.txt", "is not there"), ("memories", "is a folder")):
        done = run_script(tmp_path, "wiki_ingest.py", "--root", str(tmp_path), "--source", source, "--context", "system")
        assert done.returncode == 2 and problem in done.stderr, done.stderr
    assert not (tmp_path / "data").exists()
