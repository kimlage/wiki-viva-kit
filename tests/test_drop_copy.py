"""The tool that takes the copy of the kit out of a wiki: what it changes, what it leaves for a person, and the way back."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import test_wiki_check as example  # noqa: E402
import wiki_launcher  # noqa: E402
from test_wiki_launcher import Computer, git, publish, write  # noqa: E402
from tools import drop_copy  # noqa: E402
from wiki_core import kit_files  # noqa: E402
from wiki_core.today_answers import Answered, write_answer  # noqa: E402

COPIED, RUNS = "v1.2.0", "v1.10.0"  # The version that the wiki copied, and the newest one, that it will run.
PROGRAM = {
    "wiki_core/config.py": "",
    "scripts/_common.py": "",
    "scripts/README.md": "# The commands\n",
    "scripts/wiki_check.py": '"""Check the wiki."""\n',
    "scripts/wiki_new_ingest.py": '"""Start an ingestion."""\n',
    "scripts/wiki_old.py": '"""A command that the newest version does not have."""\n',
    "scripts/wiki_sync.py": '"""Serve the repository of the kit."""\n',
    ".skills/wiki-viva/SKILL.md": "# How to work\n",
    "docs/references/guides/today.md": "# Today\n",
    "docs/references/templates/wiki/action.md": "# Action\n",
    "docs/pictures/the map.png": "a picture\n",
    "wiki.page-types.yaml": "page_types: {}\n",
    "LICENSE": "The license of the kit.\n",
    "wiki.program-files.txt": ("wiki_core\nscripts\n.skills\ndocs/references/guides\ndocs/references/templates\n"
                               "wiki.page-types.yaml\nLICENSE\nwiki.program-files.txt\n:(exclude)scripts/wiki_sync.py\n"),
}
SETTINGS = "repo_id: synthetic-garden\ncontexts: garden\npaths:\n  memory_root: memories\n"
BEDS, LOG, EVENT = "memories/garden/beds.md", "memories/system/log.md", "memories/system/ingestion/events/sowing.md"
CATALOGUE = "memories/system/wiki/command-reference.md"
OLD_GUIDE, OLD_TEXT = "docs/references/guides/first.md", "docs/pictures/README.md"  # Copies that `kit.lock` does not list.
# The kit had these once, and every wiki has its own. An empty file says nothing about where it came from.
OF_ANY_WIKI = {"AGENTS.md": "# A wiki\n", "memories/index.md": "# Index\n", "wiki_core/empty.txt": ""}
HEADER = "---\npage_id: beds\npage_type: concept\n---\n\n# Beds\n\n"


def lock_of(folder: Path, names: list[str], source: str) -> str:
    """The list of a copy, as the sync writes it."""
    return yaml.safe_dump({"schema_version": "wiki_viva_kit_lock.v1", "source_sha": source, "managed_files": {
        name: {"mode": "100755" if (folder / name).stat().st_mode & 0o100 else "100644",
               "sha256": hashlib.sha256((folder / name).read_bytes()).hexdigest()} for name in names}})


@pytest.fixture(scope="module")
def kit(tmp_path_factory) -> Path:
    """A clone of a kit that published three versions, with work of a person that nobody published."""
    folder = tmp_path_factory.mktemp("published") / "kit"
    folder.mkdir()
    git(folder, "init", "-q", "-b", "main")
    write(folder, {OLD_GUIDE: "# The first guide\n", OLD_TEXT: "One picture.\n", **OF_ANY_WIKI})
    publish(folder, "v1.0.0", {"scripts/wiki_check.py": ""})
    git(folder, "rm", "-q", OLD_GUIDE, *OF_ANY_WIKI)
    publish(folder, COPIED, {**PROGRAM, OLD_TEXT: "Two pictures.\n"})
    git(folder, "rm", "-q", "scripts/wiki_old.py")
    publish(folder, RUNS, {"docs/references/guides/today.md": "# Today, in other words\n", "scripts/wiki_newer.py": ""})
    clone = folder.parent / "clone"
    git(folder.parent, "clone", "-q", str(folder), str(clone))
    git(clone, "switch", "-qc", "an-idea")
    write(clone, {"notes.md": "# An idea\n"})
    git(clone, "add", "notes.md")
    git(clone, "commit", "-qm", "An idea")
    return clone


def make_wiki(folder: Path, kit: Path, files: dict[str, str]) -> Path:
    folder.mkdir()
    git(folder, "init", "-q", "-b", "main")
    write(folder, {**PROGRAM, "wiki_core/__init__.py": f'__version__ = "{COPIED[1:]}"\n', "wiki.config.yaml": SETTINGS,
                   OLD_GUIDE: "# The first guide\n", OLD_TEXT: "One picture.\n", "notes.md": "# An idea\n", **OF_ANY_WIKI,
                   "docs/references/guides/ours.md": "# A guide of this wiki\n", **files})
    write(folder, {"kit.lock": lock_of(folder, sorted({*PROGRAM, "wiki_core/__init__.py"}),
                                       git(kit, "rev-parse", f"{COPIED}^{{commit}}"))})
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "A wiki with a copy of the kit")
    git(folder, "switch", "-qc", "without-the-copy")
    return folder


class Tool:
    """The tool, in a computer where the address of the kit is the one of the clone."""

    def __init__(self, kit: Path, folder: Path, monkeypatch, capsys) -> None:
        self.kit, self.folder, self.capsys = kit, folder, capsys
        computer = Computer(folder / "home", str(kit.parent / "kit"))
        monkeypatch.setattr(drop_copy, "KIT", kit)
        monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(computer.home / "gitconfig"))
        monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
        monkeypatch.setenv("GIT_DIR", str(folder / "of-a-hook"))  # A hook of Git says this about another repository.

    def wiki(self, files: dict[str, str]) -> Path:
        return make_wiki(self.folder / "wiki", self.kit, files)

    def run(self, *words: str, wiki: Path | None = None) -> str:
        assert drop_copy.main(["--wiki", str(wiki or self.folder / "wiki"), *words]) == 0
        return self.capsys.readouterr().out

    def lists(self, *words: str) -> dict[str, tuple[str, str, str]]:
        """What it says of each file, in one of its two lists: whether that holds the removal, the lines and the kind."""
        found, holds = {}, None
        for line in self.run(*words).splitlines():
            if line.startswith("These "):
                holds = "holds" if line.startswith("These hold") else "listed"
            elif row := re.match(r"  (.+?):([\d, ]+)  ([\w ]+): ", line) if holds else None:
                found[row[1]] = holds, row[2], row[3]
        return found

    def refuses(self, *words: str, wiki: Path | None = None) -> str:
        """What it says when it stops. The wiki stays as it was."""
        folder = wiki or self.folder / "wiki"
        before = git(folder, "status", "--porcelain"), git(folder, "rev-parse", "HEAD")
        with pytest.raises(SystemExit) as stopped:
            drop_copy.main(["--wiki", str(folder), *words])
        assert stopped.value.code == drop_copy.REFUSED
        assert (git(folder, "status", "--porcelain"), git(folder, "rev-parse", "HEAD")) == before
        said = self.capsys.readouterr().err
        assert "Nothing was changed" in said
        return said


@pytest.fixture
def tool(kit, tmp_path, monkeypatch, capsys) -> Tool:
    return Tool(kit, tmp_path, monkeypatch, capsys)


def commit(wiki: Path, message: str) -> str:
    git(wiki, "commit", "-qm", message)
    return git(wiki, "rev-parse", "HEAD")


# What changes in a page -----------------------------------------------------------------------------------------------

HERE, OLD = "../../docs/references/guides", "../../scripts"
CHANGED = {
    "a link to a guide": ("See [the guide](../../docs/references/guides/today.md).",
                          "See [the guide]({blob}/docs/references/guides/today.md)."),
    "a link to a part of a guide": ("[today](../../docs/references/guides/today.md#the-list)",
                                    "[today]({blob}/docs/references/guides/today.md#the-list)"),
    "a link with a title": ('[the types](<../../wiki.page-types.yaml> "All of them")',
                            '[the types](<{blob}/wiki.page-types.yaml> "All of them")'),
    "a link from the root": ("[the license](/LICENSE)", "[the license]({blob}/LICENSE)"),
    "a folder": ("[the skill](../../.skills/wiki-viva/)", "[the skill]({tree}/.skills/wiki-viva)"),
    "a picture": ("![the map](../../docs/pictures/the%20map.png)", "![the map]({raw}/docs/pictures/the%20map.png)"),
    "a guide of an older version": (f"[first](../../{OLD_GUIDE})", f"[first]({{first}}/{OLD_GUIDE})"),
    "a file that the kit changed before the copy": (f"[pictures](../../{OLD_TEXT})", f"[pictures]({{first}}/{OLD_TEXT})"),
    "a command that is no more": ("[old](../../scripts/wiki_old.py)", "[old]({blob}/scripts/wiki_old.py)"),
    "a command with its file as text": ("Run [wiki_check.py](../../scripts/wiki_check.py) now.", "Run `wiki check` now."),
    "a command with its path in backticks": ("[`scripts/wiki_new_ingest.py`](../../scripts/wiki_new_ingest.py)",
                                             "`wiki new-ingest`"),
    "a command with other words": ("[the check](../../scripts/wiki_check.py) says it", "the check (`wiki check`) says it"),
    "a call with its file beside it": ("`python3 scripts/wiki_check.py --json` ([program](../../scripts/wiki_check.py)), then",
                                       "`wiki check --json`, then"),
    "a call with the file of another command": ("`python3 scripts/wiki_check.py` ([new](../../scripts/wiki_new_ingest.py))",
                                                "`wiki check` (new (`wiki new-ingest`))"),
    "a command in a link with a title": ('[the check](../../scripts/wiki_check.py "All of it")',
                                         '[the check]({blob}/scripts/wiki_check.py "All of it")'),
    "the old list": ("[`kit.lock`](../../kit.lock) has a digest of each file", "[`kit.lock`](../../wiki.lock) has a digest of each file"),
    "the old list with other words": ("[the version](../../kit.lock)", "[the version](../../wiki.lock)"),
    "a call in backticks": ("Run `python3 scripts/wiki_check.py --json`.", "Run `wiki check --json`."),
    "a call in two backticks": ("``python scripts/wiki_check.py``", "``wiki check``"),
    "a call with ./": ("`python3 ./scripts/wiki_new_ingest.py`", "`wiki new-ingest`"),
    "a call with the path of Python": ("`/opt/tools/bin/python3.12 scripts/wiki_check.py`", "`wiki check`"),
    "a call with an absolute path": ("`python3 /home/ana/garden/scripts/wiki_check.py --json`",
                                     "`wiki --root /home/ana/garden check --json`"),
    "a call without Python": ("`./scripts/wiki_check.py --json` or `wiki_new_ingest.py start --dry-run`",
                              "`wiki check --json` or `wiki new-ingest start --dry-run`"),
    "a call in the text": ("Then python3 scripts/wiki_check.py, and read.", "Then wiki check, and read."),
    "a block of code": ("```sh\ntrue && python3 scripts/wiki_check.py | tail -5  # `all`\npython3 scripts/wiki_check.py\n```",
                        "```sh\ntrue && wiki check | tail -5  # `all`\nwiki check\n```"),
    "a block of code in a list": ("- One:\n\n  ~~~\n  python3 scripts/wiki_check.py\n  ~~~\n", "- One:\n\n  ~~~\n  wiki check\n  ~~~\n"),
    "two in a line": ("| [a](../../LICENSE) | `python3 scripts/wiki_check.py` | [b](../../LICENSE) |",
                      "| [a]({blob}/LICENSE) | `wiki check` | [b]({blob}/LICENSE) |"),
}
KEPT = {
    "a guide of the wiki": "[ours](../../docs/references/guides/ours.md)",
    "a folder that still has a file": "[guides](../../docs/references/guides)",
    "an address": "[the kit](https://github.com/kimlage/wiki-viva-kit/blob/main/scripts/wiki_check.py)",
    "another page": "[the paths](paths.md) and [this one](#beds)",
    "a file only mentioned": "The file `wiki_check.py` was - as `scripts/wiki_check.py` says - long.",
    "a file with a dash after it": "`wiki_check.py - reads all`",
    "a script of the wiki": "`python3 scripts/water.py` and `python3 scripts/wiki_checks.py`",
}
# Each one is the only thing in a page, from its line 8 on. With each one comes the line that is said.
BY_HAND = {
    "an option of Python": ("`python3 -B scripts/wiki_check.py`", 8, "call"),
    "a module": ("`python3 -m scripts.wiki_check`", 8, "call"),
    "a variable": ('`python3 "$KIT/scripts/wiki_check.py"`', 8, "call"),
    "a call in two lines": ("Run `python3\nscripts/wiki_check.py`.", 9, "call"),
    "a call with uv": ("`uv run --script scripts/wiki_check.py`", 8, "call"),
    "a file alone in a block": ("```\nscripts/wiki_check.py\n```", 9, "call"),
    "a call after a change of folder": ("`cd ../other && python3 scripts/wiki_check.py`", 8, "call"),
    "a call after a change of folder in a block": ("```\ncd ../other\n\npython3 scripts/wiki_check.py\n```", 11, "call"),
    "a command that only the repository of the kit has": ("`python3 scripts/wiki_sync.py`", 8, "call"),
    "a link in a block of code": ("```\n[a](../../LICENSE)\n```", 9, "link"),
    "a link in a block that shows how a block opens": ("````\n```\n[a](../../LICENSE)\n````", 10, "link"),
    "a link in a block that opens in a list": ("- 1. ```sh\n     [a](../../LICENSE)\n     ```", 9, "link"),
    "a link by reference": ("See [the license].\n\n[the license]: ../../LICENSE", 10, "link"),
    "a link with a mark of what it is for": ("[a](../../LICENSE)<!-- wiki-link-role.v1 navigation sha256:00 -->", 8, "link"),
    "a link with something after the path": ("[a](../../scripts/wiki_check.py?plain=1#L3)", 8, "link"),
    "a link with a title in parentheses": ("[a](../../LICENSE (All of it))", 8, "link"),
    "a link of HTML": ('<a href="../../LICENSE">a</a>', 8, "link"),
    "an import": ("```python\nfrom wiki_core.config import load_config\n```", 9, "import"),
    "an import of a command": ("```python\nimport sys, wiki_check\n```", 9, "import"),
}


def expected(kit: Path, text: str) -> str:
    commit, first = (git(kit, "rev-parse", f"{name}^{{commit}}") for name in (COPIED, "v1.0.0"))
    for kind in ("blob", "tree", "raw"):
        text = text.replace(f"{{{kind}}}", f"{wiki_launcher.KIT}/{kind}/{commit}")
    return text.replace("{first}", f"{wiki_launcher.KIT}/blob/{first}")


def test_links_and_calls_change_and_what_is_around_them_does_not(tool):
    """Each case is in one page, with the others around it, and taking the changes back gives the page that was there."""
    before = HEADER + "\n\n".join([*(old for old, _new in CHANGED.values()), *KEPT.values()]) + "\n"
    wiki = tool.wiki({BEDS: before, "memories/garden/paths.md": "# Paths\r\n",
                      "memories/garden/lines.md": "\ufeff" + "Run `python3 scripts/wiki_check.py`.\r\nLast one."})
    said = tool.run("--texts", "--write")
    after = (wiki / BEDS).read_bytes().decode()
    assert after == HEADER + "\n\n".join([*(expected(tool.kit, new) for _old, new in CHANGED.values()), *KEPT.values()]) + "\n"
    assert (wiki / "memories/garden/lines.md").read_bytes().decode() == "\ufeffRun `wiki check`.\r\nLast one."
    assert git(wiki, "diff", "--cached", "--name-status").split() == [
        "M", BEDS, "M", "memories/garden/lines.md", "A", "wiki.lock"]
    assert "These " not in said and "It is ready to commit" in said and "\n0 line(s) found that still name the copy" in said
    # The proof does not depend on the tool: what it says of each change, taken back by hand.
    back = after
    for old, new in reversed(re.findall(r"^  \d+: (.+?)  ->  (.+)$", said.partition(BEDS)[2].partition("\n\n")[0], re.M)):
        assert back.count(new)
        back = old.join(back.rsplit(new, 1))
    assert back.count("\n") == before.count("\n")
    assert [a for a, b in zip(back.split("\n"), before.split("\n")) if a != b] == []


def test_what_it_does_not_change_comes_out_with_its_line_and_only_what_leads_nowhere_holds_the_removal(tool):
    pages = {case: f"memories/garden/{case.replace(' ', '-').lower()}.md" for case in BY_HAND}
    before = {pages[case]: HEADER + text + "\n" for case, (text, _line, _kind) in BY_HAND.items()}
    wiki = tool.wiki(before)
    expected = {pages[case]: ("holds" if kind == "link" else "listed", str(line), kind) for case, (_text, line, kind) in BY_HAND.items()}
    assert tool.lists("--texts", "--write") == expected
    assert {page: (wiki / page).read_text(encoding="utf-8") for page in before} == before
    commit(wiki, "The new list")

    links = [page for page, (holds, _line, _kind) in expected.items() if holds == "holds"]
    assert f"0 page(s) still have what --texts changes with these options, and {len(links)} line(s) above hold the removal" in tool.refuses("--remove", "--write")
    git(wiki, "rm", "-q", *links)
    commit(wiki, "Only calls and imports")
    said = tool.run("--remove", "--write")
    calls = len(expected) - len(links)
    assert f"\n{calls} line(s) found that still name the copy: 0 hold the removal, and {calls} are only listed.\n" in said
    assert not (wiki / "scripts/wiki_check.py").exists()


def test_a_call_stays_when_the_wiki_has_another_file_with_that_name(tool):
    """Which one runs depends on the folder, and a page does not always say it."""
    calls = "- `python3 scripts/wiki_check.py`\n- `python3 private/scripts/wiki_check.py`\n- `python3 scripts/wiki_new_ingest.py`\n"
    wiki = tool.wiki({BEDS: HEADER + calls, "private/scripts/wiki_check.py": ""})
    assert tool.lists("--texts", "--write") == {BEDS: ("listed", "8", "call")}
    assert (wiki / BEDS).read_text(encoding="utf-8") == HEADER + calls.replace("python3 scripts/wiki_new_ingest.py", "wiki new-ingest")


def test_what_is_not_a_page_in_utf_8_is_listed_and_a_source_is_never_changed(tool):
    text = "[the check](../../scripts/wiki_check.py), and run `python3 scripts/wiki_check.py`.\n"
    wiki = tool.wiki({BEDS: HEADER, "data/raw/told.md": text, "picture.bin": "\0"})
    (wiki / "memories/garden/old.md").write_bytes("Caf\u00e9 [a](../../LICENSE)\n".encode("latin-1"))
    (wiki / "memories/garden/wide.md").write_bytes("[a](../../LICENSE)\n".encode("utf-16"))
    (wiki / ".claude").mkdir()
    (wiki / ".claude/skill").symlink_to("../.skills/wiki-viva", target_is_directory=True)
    (wiki / ".claude/ours").symlink_to("../docs/references/guides/ours.md")
    git(wiki, "add", "-A")
    commit(wiki, "Old files")
    assert tool.lists("--texts", "--write") == {
        "data/raw/told.md": ("listed", "1", "call"), "memories/garden/old.md": ("listed", "1", "not read"),
        "memories/garden/wide.md": ("listed", "1", "not read"), ".claude/skill": ("listed", "1", "shortcut")}
    assert git(wiki, "diff", "--cached", "--name-only") == "wiki.lock"
    commit(wiki, "The new list")
    assert "\n4 line(s) found" in tool.run("--remove", "--write")


def test_records_and_answers_of_the_owner_stay_as_they_were_written(tool):
    link = "[the check](../../scripts/wiki_check.py)"
    answer = write_answer(Answered(dt.datetime(2026, 3, 18, 7, 12), text=(
        "Yes, by [the license](../../LICENSE), and then `python3 scripts/wiki_check.py`.")), "en")
    assert "LICENSE" in answer and "scripts" in answer
    pages = {LOG: f"---\npage_type: system_log\n---\n\n- Ran {link}.\n",
             EVENT: "---\npage_type: ingestion_event\n---\n\nRan `python3 scripts/wiki_check.py`.\n",
             BEDS: f"{HEADER}- Dig.\n  - {answer}\n"}
    wiki = tool.wiki(pages)
    said = tool.run("--texts", "--write")
    assert git(wiki, "diff", "--cached", "--name-only") == "wiki.lock"
    assert "which stay as they were written | 2 |" in said
    assert "sowing.md" not in said and BEDS not in said


def test_a_page_of_what_was_done_on_a_day_keeps_its_calls_and_its_words(tool):
    """`wiki check` did not exist on that day. Only a link that would lead nowhere changes."""
    record, other = "memories/garden/november.md", "memories/garden/spring.md"
    text = (f"{HEADER}On the 12th these passed: `python3 scripts/wiki_check.py --json` and\n\n```sh\nscripts/wiki_check.py\n"
            "python3 scripts/wiki_new_ingest.py\n```\n\nSee [wiki_check.py](../../scripts/wiki_check.py), "
            "[`kit.lock`](../../kit.lock) and [the guide](../../docs/references/guides/today.md).\n")
    wiki = tool.wiki({record: text, other: text})
    assert f"\n{record}\n  8: python3 scripts/wiki_check.py  ->  wiki check\n" in tool.run("--texts")

    said = tool.run("--texts", "--write", "--as-written", record)
    assert (wiki / record).read_text(encoding="utf-8") == expected(tool.kit, text.replace(
        "(../../scripts/wiki_check.py)", "({blob}/scripts/wiki_check.py)").replace("../../kit.lock", "../../wiki.lock").replace(
        "../../docs/references/guides/today.md", "{blob}/docs/references/guides/today.md"))
    assert "Run" not in said and "`wiki check --json` and" in (wiki / other).read_text(encoding="utf-8")
    assert f"  {record}:" not in said and "`--as-written`, which stay as they were written | 3 |" in said
    commit(wiki, "The pages")
    assert "1 page(s) still have what --texts changes with these options" in tool.refuses("--remove")
    assert "file(s) go away" in tool.run("--remove", "--as-written", record)
    for name in "scripts/wiki_check.py", "memories/garden/no-such-page.md", "wiki.config.yaml":
        assert f"--as-written is for pages that stay in the wiki, and these are not. Nothing was changed.\n  {name}\n" in (
            tool.refuses("--texts", "--as-written", record, name))


def test_what_an_agent_follows_today_and_what_is_not_a_page_are_only_listed(tool):
    call = "Run `python3 scripts/wiki_check.py`.\n"
    followed = ["AGENTS.md", "memories/garden/rules.md", "memories/garden/skills.md", ".claude/commands/check.md",
                ".skills/ours/SKILL.md", ".github/pull_request_template.md", "docs/references/templates/wiki/ours.md"]
    code = {
        "src/checks.py": "import wiki_check\n# See https://example.org/scripts/wiki_check.py\n",
        "src/costs.py": "import sys\nfrom wiki_core.config import load_config\n",
        "src/names.py": "from scripts import (\n    wiki_check,\n)\nimport scripts.water\n",
        ".claude/settings.json": '{"command": "\\"$ROOT/scripts/wiki_check.py\\" --json"}\n',
        "settings.yaml": "# See wiki_core/config.py.\nargv: [python3, scripts/wiki_check.py]\nother: scripts/water.py\n",
        "scripts/water.py": "import _common\n",
        "scripts/wiki_newer.py": "# A command of this wiki, with the name of one that the newest version has.\n",
    }
    told = call + "The file `scripts/wiki_check.py` reads it.\n"
    wiki = tool.wiki({**dict.fromkeys(followed, call), CATALOGUE: call * 3, "docs/AGENTS.md": told, **code})
    said = tool.run("--texts", "--write")
    assert git(wiki, "diff", "--cached", "--name-only") == "wiki.lock"
    holding, _, listed = said[said.index("These hold"):].partition("These are only listed")
    for path in followed:
        assert f"  {path}:1  call: python3 scripts/wiki_check" in holding
    assert f"  {CATALOGUE}:1, 2, 3  page: a file of the copy" in holding and "docs/AGENTS.md:1  call: " in holding
    assert {line.split("  ")[1] for line in listed.partition("\n\n")[0].splitlines()[1:]} == {
        "src/checks.py:1", "src/costs.py:2", "src/names.py:1", ".claude/settings.json:1", "settings.yaml:1", "settings.yaml:2",
        "scripts/water.py:1", "scripts/wiki_newer.py:1", "docs/AGENTS.md:2"}
    assert "| Lines that hold the removal, and lines that are only listed | 11, 9 |" in said


# The two changes ------------------------------------------------------------------------------------------------------

def test_the_same_wiki_gives_the_same_tree_and_the_removal_only_deletes(tool):
    page = HEADER + "[the check](../../scripts/wiki_check.py) and [first](../../docs/references/guides/first.md)\n"
    wiki = tool.wiki({BEDS: page, "Ana Synthetic.md": "Run `python3 scripts/wiki_check.py`.\n",
                      "docs/ours.md": "", CATALOGUE: "Run `python3 scripts/wiki_check.py`.\n"})
    other = tool.folder / "other"
    git(tool.folder, "clone", "-q", str(wiki), str(other))
    git(other, "switch", "-qc", "another-branch")
    plan = tool.run("--texts")
    assert "only the plan" in plan and git(wiki, "status", "--porcelain") == ""

    def table(said: str) -> str:
        return said[said.index("| What"):].rpartition("|\n")[0]

    texts = [table(tool.run("--texts", "--write", wiki=folder)) for folder in (wiki, other)]
    assert texts[0] == texts[1] and f"| Git tree after | `{git(wiki, 'write-tree')}` " in texts[0]
    for folder in (wiki, other):
        commit(folder, "The pages without the copy")
    assert "There was nothing to change" in tool.run("--texts", "--write")

    refused = tool.refuses("--remove", "--write")  # The page of the commands still has a call of a file that goes away.
    assert "1 line(s) above hold the removal" in refused
    words = "--remove", "--also", CATALOGUE, "--keep", "docs/references/guides/first.md"
    assert "notes.md" not in tool.run(*words) and git(wiki, "status", "--porcelain") == ""
    removed = [table(tool.run(*words, "--write", wiki=folder)) for folder in (wiki, other)]
    assert removed[0].replace(git(wiki, "rev-parse", "HEAD"), "") == removed[1].replace(git(other, "rev-parse", "HEAD"), "")
    assert git(wiki, "write-tree") == git(other, "write-tree")
    gone = {*PROGRAM, "wiki_core/__init__.py", "kit.lock", CATALOGUE, OLD_TEXT}
    status = git(wiki, "diff", "--cached", "--no-renames", "--name-status", "-z").split("\0")
    assert set(zip(status[::2], status[1::2])) == {("D", name) for name in gone}
    # Work that nobody published and a guide of the wiki are not of the kit.
    assert {"notes.md", *OF_ANY_WIKI, "docs/ours.md", "docs/references/guides/ours.md", OLD_GUIDE} <= set(
        git(wiki, "ls-files").splitlines())
    # The table goes to a pull request, and a page may have the name of a person.
    names = {Path(name).stem for name in git(wiki, "ls-files", "-z", "--with-tree=HEAD").split("\0") if name.endswith(".md")}
    assert "Ana Synthetic" in names and not [name for name in names for text in (*texts, *removed) if name in text]


def test_a_copy_that_the_list_does_not_have_is_found_by_its_content(tool):
    wiki = tool.wiki({})
    assert f"--keep the ones that this wiki uses:\n  {OLD_TEXT}\n  {OLD_GUIDE}\n" in tool.run("--texts")
    (wiki / OLD_GUIDE).write_text("# The first guide, with words of this wiki\n", encoding="utf-8")
    git(wiki, "commit", "-qam", "Change it")
    assert OLD_GUIDE not in tool.run("--texts")


def test_what_a_person_names_goes_or_stays_or_is_refused_with_the_reason(tool):
    wiki = tool.wiki({})
    for words, why in ((("--keep", "scripts/README.md"), "kit.lock lists them"), (("--keep", "kit.lock"), "kit.lock lists them"),
                       (("--also", OLD_GUIDE, "--keep", OLD_GUIDE), "with --also and with --keep"),
                       (("--also", "wiki.config.yaml"), "needs these files to run the installed kit")):
        assert why in (said := tool.refuses("--texts", "--write", *words)) and f"\n  {words[-1]}\n" in said
    tool.run("--texts", "--write")
    commit(wiki, "The new list")
    assert "\n  wiki.lock\n" in tool.refuses("--remove", "--write", "--also", "wiki.lock")


def test_a_file_of_the_list_that_every_wiki_has_its_own_is_named_before_it_goes(tool):
    wiki = tool.wiki({})
    assert "where every wiki has its own file" not in tool.run("--texts")
    lock = yaml.safe_load((wiki / "kit.lock").read_text(encoding="utf-8"))
    write(wiki, {"kit.lock": lock_of(wiki, [*lock["managed_files"], "AGENTS.md", "memories/index.md"], lock["source_sha"])})
    git(wiki, "commit", "-qam", "An older kit gave these too")
    assert "where every wiki has its own file. They go away too:\n  AGENTS.md\n  memories/index.md\n" in tool.run("--texts")


def test_the_version_is_the_one_that_was_asked_or_the_newest(tool):
    wiki = tool.wiki({})
    tool.run("--texts", "--write", "--version", COPIED)
    commit(wiki, "The older one")
    assert wiki_launcher.read_lock(wiki) == (COPIED, git(tool.kit, "rev-parse", f"{COPIED}^{{commit}}"))
    assert f"{COPIED}, `" in tool.run("--remove")  # The file says which one it is.
    assert "names v1.2.0" in tool.refuses("--remove", "--version", RUNS)
    tool.run("--texts", "--write", "--version", RUNS)
    commit(wiki, "The newest one")
    assert wiki_launcher.read_lock(wiki) == (RUNS, git(tool.kit, "rev-parse", f"{RUNS}^{{commit}}"))


# When it stops --------------------------------------------------------------------------------------------------------

def test_it_stops_before_a_change_that_nobody_could_undo(tool, tmp_path):
    wiki = tool.wiki({BEDS: HEADER + "[the check](../../scripts/wiki_check.py)\n",
                      "wiki.config.yaml": SETTINGS + "approval:\n  default_branch: beds/all\n"})
    (wiki / "caf\u00e9.md").write_text("Not in Git.\n", encoding="utf-8")
    assert "not in a commit" in (said := tool.refuses("--texts", "--write")) and "\n  ?? caf\u00e9.md\n" in said
    (wiki / "caf\u00e9.md").unlink()
    git(wiki, "branch", "beds/all")  # The main one, by the configuration of the wiki.
    git(wiki, "branch", "plants/all")  # The main one, by what the clone knows of the repository that it came from.
    git(wiki, "update-ref", "refs/remotes/origin/plants/all", "main")
    git(wiki, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/plants/all")
    for place in ("main", "beds/all", "plants/all", "HEAD~0"):
        git(wiki, "switch", "-q", *(["--detach"] if place == "HEAD~0" else []), place)
        assert "Make a branch" in tool.refuses("--texts", "--write")
    git(wiki, "switch", "-q", "without-the-copy")
    assert "Run --texts first" in tool.refuses("--remove", "--write")
    for version, why in (("v9.9.9", "did not publish the version 'v9.9.9'"), ("v1.0.0", "from before the command")):
        assert why in tool.refuses("--texts", "--write", "--version", version)
    assert "not in the wiki:" not in (said := tool.refuses("--texts", "--also", "no.md")) and "  no.md" in said

    write(wiki, {"wiki.lock": wiki_launcher.lock_text(RUNS, "a" * 40)})
    git(wiki, "add", "wiki.lock")
    commit(wiki, "By hand")
    assert "has a commit that is not the one of v1.10.0" in tool.refuses("--remove", "--write")
    write(wiki, {"wiki.lock": wiki_launcher.lock_text(RUNS, git(tool.kit, "rev-parse", f"{RUNS}^{{commit}}"))})
    git(wiki, "add", "wiki.lock")
    commit(wiki, "The right one, and the page still has its link")
    assert "1 page(s) still have what --texts changes" in tool.refuses("--remove", "--write")


def test_a_path_in_the_version_in_use_is_only_listed(tool):
    guide = (ROOT / "docs/references/guides/drop-the-copy.md").read_text(encoding="utf-8")
    form = re.search(r"`\$\(wiki path\)/[^`]+`", guide)[0]
    tool.wiki({"AGENTS.md": f"# A wiki\n\nRead {form}.\n"})
    assert tool.lists("--texts")["AGENTS.md"] == ("listed", "3", "path")
    tool.run("--texts", "--write")
    commit(tool.folder / "wiki", "The pages")
    assert "It is ready to commit" in tool.run("--remove", "--write")


def test_a_change_that_git_was_told_not_to_see_is_not_lost(tool):
    wiki = tool.wiki({})
    for mark in ("assume-unchanged", "skip-worktree"):
        git(wiki, "update-index", f"--{mark}", "scripts/wiki_check.py")
        (wiki / "scripts/wiki_check.py").write_text('"""Check my wiki."""\n', encoding="utf-8")
        assert git(wiki, "status", "--porcelain") == ""
        assert "Git was told not to look" in (said := tool.refuses("--texts", "--write")) and "\n  scripts/wiki_check.py\n" in said
        git(wiki, "update-index", f"--no-{mark}", "scripts/wiki_check.py")
        git(wiki, "restore", "scripts/wiki_check.py")
    # A program that tells Git which files changed, and that never saw one.
    write(wiki, {".git/asleep": "#!/bin/sh\nprintf 'now\\0'\n"})
    (wiki / ".git/asleep").chmod(0o755)
    git(wiki, "config", "core.fsmonitor", str(wiki / ".git/asleep"))
    git(wiki, "status")
    (wiki / "scripts/wiki_check.py").write_text('"""Check my wiki."""\n', encoding="utf-8")
    assert git(wiki, "status", "--porcelain") == ""
    with pytest.raises(SystemExit):
        tool.run("--texts", "--write")
    assert "not in a commit" in (said := tool.capsys.readouterr().err) and "\n   M scripts/wiki_check.py\n" in said


def test_it_stops_before_any_change_where_git_ignores_the_new_list(tool):
    wiki = tool.wiki({BEDS: HEADER + "[the check](../../scripts/wiki_check.py)\n"})
    write(wiki, {".gitignore": "*.lock\n"})
    git(wiki, "add", ".gitignore")
    commit(wiki, "Ignore every list")
    assert "ignored by one of your .gitignore files: wiki.lock" in tool.refuses("--texts", "--write")


def test_when_git_refuses_the_change_it_says_that_the_pages_changed(tool, capsys, monkeypatch):
    wiki = tool.wiki({BEDS: HEADER + "[the check](../../scripts/wiki_check.py)\n"})
    lock_text = wiki_launcher.lock_text

    def meanwhile(*words: str) -> str:
        (wiki / ".git/index.lock").touch()  # Another Git is at work.
        return lock_text(*words)

    monkeypatch.setattr(wiki_launcher, "lock_text", meanwhile)
    with pytest.raises(SystemExit):
        tool.run("--texts", "--write")
    assert "`git restore .` puts them back" in capsys.readouterr().err


def test_it_stops_in_a_wiki_that_changed_the_kit_or_that_copied_work_that_nobody_published(tool):
    wiki = tool.wiki({})
    (wiki / "scripts/wiki_check.py").write_text('"""Check my wiki."""\n', encoding="utf-8")
    (wiki / "scripts/README.md").chmod(0o755)
    git(wiki, "commit", "-qam", "Change two files of the kit")
    said = tool.refuses("--texts", "--write")
    assert "changed 2 file(s) of the kit" in said and "\n  scripts/README.md\n  scripts/wiki_check.py\n" in said
    lock = yaml.safe_load((wiki / "kit.lock").read_text(encoding="utf-8"))
    write(wiki, {"kit.lock": lock_of(wiki, sorted(lock["managed_files"]), lock["source_sha"])})
    git(wiki, "commit", "-qam", "Say that they are of the kit")
    assert "did not publish 1 file(s) that kit.lock lists" in tool.refuses("--texts", "--write")
    git(wiki, "rm", "-q", "kit.lock")
    commit(wiki, "No list")
    assert "no copy of the kit" in tool.refuses("--texts", "--write")


def test_it_stops_in_a_clone_of_the_kit_without_the_history(tool, monkeypatch):
    tool.wiki({})
    git(tool.folder, "clone", "-q", "--depth=1", f"file://{tool.kit.parent / 'kit'}", "shallow")
    monkeypatch.setattr(drop_copy, "KIT", tool.folder / "shallow")
    git(tool.folder / "shallow", "fetch", "-q", "--depth=1", "origin", "tag", RUNS)
    assert "does not have the whole history" in tool.refuses("--texts")


# What `wiki check` says afterwards --------------------------------------------------------------------------------------

def test_the_list_of_the_program_is_read_as_git_reads_it():
    listed = wiki_launcher.lines_of((ROOT / kit_files.PROGRAM_FILES).read_text(encoding="utf-8"))
    names = set(git(ROOT, "ls-files").splitlines())
    taken = set(git(ROOT, "ls-files", "--", *listed).splitlines())
    assert {name for name in names if kit_files.of_the_program(name, listed)} == taken
    assert "scripts/wiki_check.py" in taken and "scripts/wiki_sync_from_kit.py" not in taken


def test_a_wiki_that_runs_the_installed_kit_has_no_file_in_the_path_of_the_kit(tmp_path):
    same = (ROOT / "wiki.page-types.yaml").read_text(encoding="utf-8")
    files = {"scripts/wiki_check.py": "# Of this wiki.\n", "scripts/water.py": "", "pyproject.toml": "# Of this wiki.\n",
             "wiki.page-types.yaml": same, "wiki.templates.yaml": "views: {}\n", "wiki.config.yaml": SETTINGS,
             "scripts/wiki_sync_from_kit.py": "# The program does not have it.\n"}
    write(tmp_path, files)
    assert dict(kit_files.left_from_a_copy(tmp_path, files)) == {"scripts/wiki_check.py": False, "wiki.page-types.yaml": True}
    write(tmp_path, {kit_files.CORE: ""})
    assert dict(kit_files.left_from_a_copy(tmp_path, files)) == {}  # It runs its copy.
    assert dict(kit_files.left_from_a_copy(ROOT, ["scripts/wiki_check.py"])) == {}


def test_after_what_the_check_says_the_wiki_still_has_its_packs(tmp_path):
    """The program reads some files with a path of the kit only in the wiki, and there each one is in use."""
    wiki, computer = tmp_path / "wiki", Computer(tmp_path / "home", "nowhere")
    listed = wiki_launcher.lines_of((ROOT / kit_files.PROGRAM_FILES).read_text(encoding="utf-8"))
    names = [name for name in git(ROOT, "ls-files", "--", *listed).splitlines() if not name.startswith("wiki_core/")]
    for name in names:
        (wiki / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, wiki / name)
    registry = yaml.safe_load((wiki / "packs/registry.yaml").read_text(encoding="utf-8"))
    del registry["packs"]["study-research"]
    write(wiki, {"wiki.config.yaml": SETTINGS, "packs/registry.yaml": yaml.safe_dump(registry)})

    def packs() -> list[str]:
        done = computer.run("pack", "list", folder=wiki, WIKI_KIT=str(ROOT))
        assert done.returncode == 0, done.stdout + done.stderr
        return [pack["id"] for pack in json.loads(done.stdout)["packs"]]

    assert packs() == ["personal-finance"]
    taken = [name for name, _the_same in kit_files.left_from_a_copy(wiki, names)]
    for name in taken:
        (wiki / name).unlink()
    assert packs() == ["personal-finance"]
    assert {"LICENSE", ".skills/wiki-viva/reference/coordinator.md", "packs/registry.yaml"} <= {
        name for name in names if (wiki / name).exists()}
    assert {"scripts/wiki_pack.py", "wiki.page-types.yaml", "docs/references/guides/today.md"} <= set(taken)


# There, another version, back and there again ----------------------------------------------------------------------------

def test_a_wiki_goes_to_the_installed_kit_changes_version_comes_back_and_goes_again(tmp_path):
    """With the whole program of this folder, published twice, and the tool run from a clone, as a person runs it."""
    published, first, second = tmp_path / "kit", "v91.0.0", "v91.1.0"
    listed = wiki_launcher.lines_of((ROOT / kit_files.PROGRAM_FILES).read_text(encoding="utf-8"))
    for name in git(ROOT, "ls-files", "--cached", "--others", "--exclude-standard", "--", *listed, "tools").splitlines():
        (published / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, published / name)
    git(published, "init", "-q", "-b", "main")
    source = publish(published, first, {})

    # The example has its own types and templates. The rest of the program is a copy, with its list.
    wiki = tmp_path / "wiki"
    own = {name: text for name, text in example.PAGES.items() if name not in example.KIT_FILES}
    own |= dict.fromkeys(["README.md", "docs/README.md", "AGENTS.md"], "# Garden\n")  # The templates of the kit link these.
    own["memories/people/index.md"] = example.page("people", **example.RELATIONS)
    own["memories/index.md"] += "- [People](people/index.md)\n"
    # The generated pages change here, and name a page of the example without a link.
    own["wiki.config.yaml"] = example.SETTINGS.replace("[wiki, kit]", "[wiki]").replace("on_changed: error", "on_changed: warn")
    own[".gitignore"] = "__pycache__/\n"  # Python leaves it beside the copy.
    own[BEDS] += "\nSee [the guide](../../docs/references/guides/today.md) and run `python3 scripts/wiki_check.py`.\n"
    copied = sorted({*git(published, "ls-files").splitlines()} - own.keys() - {*git(published, "ls-files", "tools").splitlines()})
    shutil.copytree(published, wiki, ignore=shutil.ignore_patterns(".git", "tools"))
    write(wiki, {**own, "kit.lock": lock_of(wiki, copied, source)})
    git(wiki, "init", "-q", "-b", "main")
    computer = Computer(tmp_path / "home", str(published))

    def write_generated_pages() -> None:
        for name in ("input-stage", "source-registry", "operation-compile", "operational-pass"):  # The last ones read the first.
            dated = ["--date", example.DAY] if name in ("source-registry", "operational-pass") else []
            assert computer.run(name, "--write", *dated, folder=wiki).returncode == 0, name

    write_generated_pages()
    publish(published, second, {"docs/references/guides/today.md": "# Today, in other words\n"})
    git(tmp_path, "clone", "-q", str(published), str(tmp_path / "clone"))
    git(wiki, "add", "-A")
    git(wiki, "commit", "-qm", "A wiki with a copy")
    git(wiki, "update-ref", "refs/remotes/origin/main", "main")
    git(wiki, "switch", "-qc", "without-the-copy")

    def drop(*words: str) -> str:
        done = subprocess.run([sys.executable, str(tmp_path / "clone/tools/drop_copy.py"), "--wiki", str(wiki), *words],
                              env=computer.environment({}), capture_output=True, text=True)
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout

    def check() -> int:
        done = computer.run("check", folder=wiki)
        assert done.returncode == 0, done.stdout + done.stderr
        found = re.search(r"^([\d,]+) pages read", done.stdout, re.M)
        assert found, done.stdout
        return int(found[1].replace(",", ""))

    # The page of the commands has only the ones of the kit, so it goes away by hand, with its link and a line in the log.
    said = drop("--texts", "--version", first, "--write")
    assert "These hold" in said and f"  {CATALOGUE}:" in said
    git(wiki, "rm", "-qf", CATALOGUE)
    index = (wiki / "memories/index.md").read_text(encoding="utf-8")
    link = "- [Commands](system/wiki/command-reference.md)\n"
    assert link in index
    write(wiki, {"memories/index.md": index.replace(link, ""), LOG: (wiki / LOG).read_text(encoding="utf-8") + example.TOLD})
    git(wiki, "add", "-u")
    commit(wiki, "The pages without the copy")
    pages = check()
    said = drop("--remove", "--write")
    removal = commit(wiki, "The copy goes away")
    of_the_kit = int(re.search(r"\| Pages \(`\.md`\) among them \| (\d+) \|", said)[1])
    assert check() == pages - of_the_kit

    assert computer.run("use", second, folder=wiki).returncode == 0
    with (wiki / BEDS).open("a", encoding="utf-8") as page:
        page.write("\nOne more line.\n")
    git(wiki, "commit", "-qam", "Another version, and work in a page that the tool changed")
    there = git(wiki, "rev-parse", "HEAD^{tree}")
    check()
    # The way back, in the order of the guide.
    git(wiki, "revert", "--no-edit", removal)
    copy_back = git(wiki, "rev-parse", "HEAD")
    assert git(wiki, "diff", "--name-only", "main", "--", *copied, "kit.lock") == ""
    assert "One more line." in (wiki / BEDS).read_text(encoding="utf-8")
    assert computer.run("path", folder=wiki).stdout.strip() == str(wiki)  # The copy runs while it is there.
    git(wiki, "checkout", "main", "--", CATALOGUE)
    with (wiki / "memories/index.md").open("a", encoding="utf-8") as page:
        page.write(link)
    git(wiki, "add", "-u")
    page_back = commit(wiki, "The page of the commands")
    write_generated_pages()
    write(wiki, {LOG: (wiki / LOG).read_text(encoding="utf-8") + "- 2026-01-12: the copy is back.\n"})
    git(wiki, "commit", "-qam", "The generated pages, with the copy")
    done = computer.run("audit", "--check", folder=wiki)
    assert done.returncode == 0, done.stdout + done.stderr

    # There again. Only what is written again is not as it was.
    git(wiki, "revert", "--no-edit", page_back)
    git(wiki, "revert", "--no-edit", copy_back)
    write_generated_pages()
    git(wiki, "commit", "-qam", "The generated pages, without the copy", "--allow-empty")
    changed = set(git(wiki, "diff", "--name-only", there).splitlines())
    assert LOG in changed and changed <= {LOG, "memories/operations.md", "memories/system/input-stage.md",
                                          "memories/system/operational-pass.md", "memories/system/source-registry.md"}
    check()

    # A wiki that uses the packs or the role of a coordinator brings them back. The guide of that role is only in the kit.
    role, guide = ".skills/wiki-viva/reference/coordinator.md", "docs/references/guides/context-coordinators.md"
    git(wiki, "checkout", f"{removal}^", "--", "packs", role)
    text = (wiki / role).read_text(encoding="utf-8")
    assert f"](../../../{guide}#" in text
    write(wiki, {role: text.replace(f"](../../../{guide}#", f"]({wiki_launcher.KIT}/blob/{second}/{guide}#")})
    git(wiki, "add", role)
    commit(wiki, "The packs and the role that this wiki uses")
    check()
