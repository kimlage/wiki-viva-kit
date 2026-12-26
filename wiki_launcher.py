"""The command `wiki`: run, for the wiki of the current folder, the version of the kit that this wiki names.

`wiki check` runs `scripts/wiki_check.py` of that version. The wiki names it in `wiki.lock`, with a published version
and its commit. The first use on a computer downloads it from the repository of the kit to a folder that can only be
read. A repository that has a copy of the kit runs its copy, and so does the repository of the kit.

This file is installed apart from the versions that it runs, and a defect in it stops every wiki of the computer.
So it is small, it changes little and it uses only the standard library.
"""

from __future__ import annotations

import importlib
import os
import re
import runpy
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

KIT = "https://github.com/kimlage/wiki-viva-kit"  # Here and not in the wiki, so that no branch of a wiki can change it.
CONFIG_FILE, LOCK_FILE = "wiki.config.yaml", "wiki.lock"
PROGRAM_FILES = "wiki.program-files.txt"  # In each version, what it takes from the repository of the kit.
CORE = "wiki_core/__init__.py"
VERSION = "v[0-9A-Za-z._-]+"
# The command could not start. It is not 1, which says that a problem was found, nor 2, which an agent reads in a hook
# as "go on".
NOT_STARTED = 125
# Git waits for ever for a server that says nothing, unless it is told to give up. While a safe connection is being made
# this limit is not used, and Git waits for five minutes. So the first question to the server has a limit of its own.
SECONDS_IN_SILENCE, SECONDS_TO_ANSWER = 30, 60
HELP = "help", "-h", "--help"
DRIVE = {"google", "google_auth_oauthlib", "googleapiclient", "keyring"}
FORMS = """\
wiki use [version]          write in wiki.lock the version that this wiki runs, or the newest one
wiki path                   show the folder of the kit in use, with its guides, skills and code
wiki version                show the wiki, the version of the kit and its folder
wiki help                   show this list
wiki --root <folder> ...    work on the wiki in that folder, and not on the one of the current folder
WIKI_KIT=<folder> wiki ...  use the kit in that folder, to try a change of the kit in a wiki
"""


def stop(problem: str) -> NoReturn:
    print(f"wiki: {problem}. Nothing was checked.", file=sys.stderr)
    raise SystemExit(NOT_STARTED)


# The wiki and what it names ---------------------------------------------------

def find_wiki(given: str | None) -> Path:
    """The folder that was written, or the wiki of the current one, without leaving the Git repository that it is in."""
    if given is not None:
        if (Path(given) / CONFIG_FILE).is_file():
            return Path(given).resolve()
        stop(f"there is no {CONFIG_FILE} in '{given}', which is the folder of `--root`")
    here = Path.cwd()
    for folder in (here, *here.parents):
        if (folder / CONFIG_FILE).is_file():
            return folder
        if (folder / ".git").exists():
            break
    stop(f"there is no {CONFIG_FILE} in the current folder, nor above it in the same repository. "
         "Go to the folder of a wiki, or name it with `wiki --root <folder>`")


def lines_of(text: str) -> list[str]:
    """The lines that say something. The others are empty or a comment."""
    return [line for line in text.split("\n") if line.strip() and not line.startswith("#")]


def read_lock(wiki: Path) -> tuple[str, str]:
    """The version and the commit in `wiki.lock`. Nothing else is accepted, such as the two sides of a conflict."""
    if not (wiki / LOCK_FILE).exists():
        stop(f"this wiki has no {LOCK_FILE}, nor a copy of the kit. `wiki use` writes it")
    try:
        lines = lines_of((wiki / LOCK_FILE).read_text(encoding="utf-8"))
    except UnicodeDecodeError:
        lines = []
    found = re.fullmatch(rf"version: ({VERSION})\ncommit: ([0-9a-f]{{40}})", "\n".join(lines))
    if not found:
        stop(f"{LOCK_FILE} has to have one line `version: ` and one line `commit: `, and nothing else but comments. "
             "Correct it, or write it again with `wiki use <version>`")
    return found[1], found[2]


def has_copy(wiki: Path) -> bool:
    return (wiki / CORE).is_file()


def find_kit(wiki: Path) -> tuple[Path, str]:
    """The folder of the kit that this wiki runs, and how to call it."""
    def number(kit: Path) -> str:
        found = re.search(r'^__version__ = "(.+)"', (kit / CORE).read_text(encoding="utf-8"), re.MULTILINE)
        return found[1] if found else "without a number"

    if folder := os.environ.get("WIKI_KIT"):
        kit = Path(folder).resolve()
        print(f"wiki: this is the kit in {kit}, because of WIKI_KIT, and not the one of the wiki", file=sys.stderr)
        return kit, f"the kit in WIKI_KIT ({number(kit)})"
    if has_copy(wiki):
        return wiki, f"the copy of the kit in this repository ({number(wiki)})"
    version, commit = read_lock(wiki)
    return find_version(version, commit), version


# The versions on this computer ------------------------------------------------

def git(*args: str, seconds: int | None = None, failure: str = "Git could not get the kit") -> str:
    """What Git answers. It never asks the person, and a hook of Git does not tell it which repository to use.

    It runs in `/`, because the settings of the repository of the current folder may have been written by other people.
    """
    options = "http.lowSpeedLimit=1", f"http.lowSpeedTime={SECONDS_IN_SILENCE}", "core.autocrlf=false"
    environment = {name: value for name, value in os.environ.items()
                   if not name.startswith("GIT_") or name.startswith(("GIT_CONFIG_", "GIT_SSH", "GIT_SSL_"))}
    environment |= {"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "", "GIT_DEFAULT_HASH": "sha1"}
    try:
        done = subprocess.run(["git", *(word for option in options for word in ("-c", option)), *args], env=environment,
                              cwd="/", stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
                              timeout=seconds)
    except subprocess.TimeoutExpired:
        stop(f"{KIT} did not answer in {seconds} seconds")
    if done.returncode:
        stop(f"{failure}: {' '.join(done.stderr.split())}")
    return done.stdout


def published() -> dict[str, str]:
    """The commit of each published version."""
    commits = {}
    for line in git("ls-remote", KIT, "refs/tags/v*", seconds=SECONDS_TO_ANSWER).splitlines():
        commit, _, name = line.partition("\t")
        # A tag with a message has two lines. The last one ends with ^{} and has the commit.
        name = name.removeprefix("refs/tags/").removesuffix("^{}")
        if re.fullmatch(VERSION, name):
            commits[name] = commit
    return commits


def find_version(version: str, commit: str) -> Path:
    """The folder of a version on this computer. The first time, it is downloaded."""
    store = Path(os.environ.get("WIKI_VIVA_HOME") or Path.home() / ".local/share/wiki-viva").absolute()
    folder = store / f"{version}-{commit}"
    if not folder.is_dir():
        print(f"wiki: getting {version} of the kit, for the first time on this computer", file=sys.stderr)
        # The version proves that the kit published this commit. GitHub also gives commits of the copies of other people.
        tag = published().get(version)
        if tag is None:
            stop(f"the kit has no version {version}")
        if tag != commit:
            stop(f"{version} is the commit {tag[:12]} in the kit and {commit[:12]} in {LOCK_FILE}")
        download(version, commit, folder)
    return folder


# A download that started this long ago is no longer running: its folder was left by `kill -9` or a computer that
# turned off. A download that runs now is younger, so another process never loses the folder it writes in.
LEFTOVER_SECONDS = 24 * 60 * 60


def remove_leftovers(store: Path) -> None:
    """Take away the folders of the downloads that were stopped more than a day ago. They are never a version."""
    import re
    import shutil
    import time

    for leftover in store.glob(".new-*"):
        if not re.fullmatch(r"\.new-[a-z0-9_]{8}", leftover.name):  # as `tempfile` names them. Another one is of somebody.
            continue
        try:
            if leftover.is_symlink() or not leftover.is_dir() or time.time() - leftover.stat().st_mtime < LEFTOVER_SECONDS:
                continue
            # The download closes its files to changes as it ends, and a closed folder cannot be emptied.
            for path in [leftover, *leftover.rglob("*")]:
                if path.is_dir() and not path.is_symlink():
                    path.chmod(0o755)
            shutil.rmtree(leftover)
        except OSError:
            continue  # Another process took it away first, or it cannot be read. It does no harm where it is.


def download(version: str, commit: str, folder: Path) -> None:
    """Make the folder beside its place, whole and closed to changes, and then only give it its name."""
    import compileall
    import tempfile
    import zipfile

    folder.parent.mkdir(parents=True, exist_ok=True)
    remove_leftovers(folder.parent)
    with (tempfile.TemporaryDirectory(prefix="wiki-viva-") as temporary,
          tempfile.TemporaryDirectory(prefix=".new-", dir=folder.parent) as new):
        repository, package = f"--git-dir={temporary}/git", f"{temporary}/kit.zip"
        git(repository, "init", "--quiet", "--bare")
        git(repository, "fetch", "--quiet", "--no-tags", "--depth=1", KIT, f"refs/tags/{version}")
        files = lines_of(git(repository, "show", f"{commit}:{PROGRAM_FILES}",
                             failure=f"{version} is from before the command `wiki`, and it only runs as a copy"))
        git(repository, "archive", "--format=zip", f"--output={package}", commit, "--", *files)
        with zipfile.ZipFile(package) as archive:
            archive.extractall(new)
        compileall.compile_dir(new, quiet=2, stripdir=new, prependdir=str(folder))
        # Whoever opens this code to understand a command cannot change it by mistake for every wiki of the computer.
        for path in (*Path(new).rglob("*"), Path(new)):
            path.chmod(0o555 if path.is_dir() else 0o444)
        try:
            os.rename(new, folder)
        except OSError:
            if not folder.is_dir():  # If it is there, another process was faster, and its folder is the same.
                raise


# The command ------------------------------------------------------------------

def newest(commits: dict[str, str]) -> str:
    numbers = [name for name in commits if re.fullmatch(r"v\d+\.\d+\.\d+", name)]
    return max(numbers, key=lambda name: [int(part) for part in name[1:].split(".")], default="")


def lock_text(version: str, commit: str) -> str:
    return f"# The Wiki Viva Kit this wiki runs. Install: {KIT}#install\nversion: {version}\ncommit: {commit}\n"


def use(wiki: Path, version: str | None) -> None:
    """Write `wiki.lock`."""
    if has_copy(wiki):
        stop(f"this repository has a copy of the kit, and that is what runs here. {LOCK_FILE} is for a wiki without one")
    if (wiki / LOCK_FILE).is_symlink():
        stop(f"{LOCK_FILE} is a link, and what it leads to may be outside this wiki. Put a file in its place")
    commits = published()
    if version is None:
        version = newest(commits)
    if version not in commits:
        stop(f"the kit has no version '{version}'")
    find_version(version, commits[version])
    (wiki / LOCK_FILE).write_text(lock_text(version, commits[version]), encoding="utf-8")
    print(f"{LOCK_FILE} has {version} now. The next step is `wiki check`.")


def commands(kit: Path) -> dict[str, Path]:
    return {script.stem.removeprefix("wiki_").replace("_", "-"): script
            for script in sorted((kit / "scripts").glob("wiki_*.py"))}


def show_help(wiki: Path, kit: Path, name: str) -> None:
    print(f"The wiki is {wiki}, and it runs {name}. The commands are:\n")
    for command, script in commands(kit).items():
        about = re.search(r'^"""(.*?)(?:"""|$)', script.read_text(encoding="utf-8"), re.MULTILINE)
        print(f"wiki {command:<27} {about[1] if about else ''}".rstrip())


def tell(script: Path, wiki: Path) -> None:
    """Say to the code of the kit which wiki it works on and which program answers, and to nothing that it starts.

    `wiki contribution` checks a proposal in a folder of its own, and there the wiki is that folder.
    """
    said = {"WIKI_INSTALLED_CONTENT_ROOT": str(wiki), "WIKI_COMMAND": os.path.abspath(sys.argv[0])}
    os.environ.update(said)
    sys.path.insert(0, str(script.parent))
    # This file of the kit reads the two when it is imported. The commands import it by one name or by the other.
    sys.modules["scripts._common"] = importlib.import_module("_common")
    for name in said:
        os.environ.pop(name, None)  # That file may have taken it out already.


def answer(words: list[str]) -> tuple[Path, list[str], str] | None:
    """Do what this file does by itself, or say which command of the kit to run, with its words and the kit it is in."""
    given = None
    if words[:1] == ["--root"]:
        given, words = "".join(words[1:2]), words[2:]
    elif words and words[0].startswith("--root="):
        given, words = words[0].removeprefix("--root="), words[1:]
    if given == "":
        stop("`--root` needs the folder of a wiki after it")
    command, *rest = words or ["help"]
    if command in HELP and not rest:
        print(FORMS, flush=True)  # Before anything can stop, because it is also for a person who has no wiki yet.
    wiki = find_wiki(given)
    if command not in ("use", "path", "version", *HELP):
        kit, name = find_kit(wiki)
        script = commands(kit).get(command)
        if script is None:
            stop(f"there is no command '{command}' in {name}. `wiki help` lists them")
        try:
            tell(script, wiki)
        except (Exception, SystemExit) as error:  # Also an exit, whose code would be taken for the one of the command.
            stop(f"{name} could not start: {type(error).__name__}: {error}")
        return script, rest, name
    if len(rest) > (command == "use"):
        stop(f"`wiki {command}` does not take '{rest[-1]}'")
    if command == "use":
        use(wiki, rest[0] if rest else None)
        return None
    kit, name = find_kit(wiki)
    if command == "path":
        print(kit)
    elif command == "version":
        print(f"wiki     {wiki}\nversion  {name}\nkit      {kit}")
    else:
        show_help(wiki, kit, name)
    return None


def main() -> None:
    try:
        chosen = answer(sys.argv[1:])
    except Exception as error:  # noqa: BLE001 - whatever it is, no command of the kit has started
        stop(str(error) or type(error).__name__)
    if chosen is None:
        return
    script, words, name = chosen
    # From here on it is as when Python runs the file of the command, in this same process.
    sys.argv = [str(script), *words]
    try:
        runpy.run_path(str(script), run_name="__main__")
    except ModuleNotFoundError as error:
        library = str(error.name).partition(".")[0]
        # A command that only this wiki has may use a library that the kit does not use.
        how = ("Install `wiki` with the extra `drive`" if library in DRIVE else
               "If the kit uses it, install `wiki` again with `--reinstall`; if only this wiki uses it, `wiki` does not bring it")
        stop(f"{name} needs the library '{library}', and this installation does not have it. {how}: {KIT}#install")
    except SystemExit as end:
        # In a hook, 2 holds the agent. An option that this version does not have would hold it for ever.
        if end.code == 2 and script.stem == "wiki_session_hook":
            raise SystemExit(NOT_STARTED) from None
        raise


if __name__ == "__main__":
    main()
