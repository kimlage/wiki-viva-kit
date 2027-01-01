"""Mac installation boundaries, browser selection and an off-screen WebKit journey."""

from __future__ import annotations

import json
import os
from pathlib import Path
import plistlib
import shutil
import signal
import subprocess
import sys

import pytest

from wiki_core import __version__
from wiki_core.config import config_from_mapping
from wiki_core.web import desk, desk_mac
from wiki_core.web.desk_connect import probe

MAC = sys.platform == "darwin"
mac = pytest.mark.skipif(not MAC, reason="macOS integration")
swift = pytest.mark.skipif(not MAC or subprocess.run(
    ["/usr/bin/xcrun", "--find", "swiftc"], capture_output=True).returncode != 0, reason="needs swiftc")


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setattr(os, "getuid", lambda: home.stat().st_uid, raising=False)
    monkeypatch.setattr(desk_mac, "application_folders", lambda home: [home / "Applications"])
    monkeypatch.setattr(sys, "platform", "darwin")
    (tmp_path / "wiki.config.yaml").write_text("repo_id: sample\n", encoding="utf-8")
    return home


def setup_app(home, port=41230, remove=False):
    desk_mac.install(home.parent, port, shortcut=True, remove=remove)


def test_app_arguments(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, "platform", "linux")
    assert desk.main(["--install"], root=tmp_path) == 2
    assert "requires macOS" in capsys.readouterr().err
    for words in (["--shortcut"], ["--install", "--open"], ["--uninstall", "--ref", "main"], ["--install", "--port", "0"]):
        with pytest.raises(SystemExit):
            desk.main(words, root=tmp_path)


@pytest.mark.parametrize("name", ["../Example", "/tmp/App", "Foo:Bar", "", "one\ntwo"])
def test_bad_app_names(name):
    with pytest.raises(ValueError, match="desk_app"):
        config_from_mapping({"desk_app": {"name": name}})


def test_invalid_repo_or_port(sandbox):
    for port in (0, 65536):
        with pytest.raises(ValueError, match="repo_id or port"):
            setup_app(sandbox, port)
    (sandbox.parent / "wiki.config.yaml").write_text("language: en\n")
    with pytest.raises(ValueError, match="repo_id"):
        setup_app(sandbox)
    (sandbox.parent / "wiki.config.yaml").write_text("repo_id: ../other\n")
    with pytest.raises(ValueError, match="repo_id or port"):
        setup_app(sandbox)


@pytest.mark.skipif(os.name == "nt", reason="POSIX links")
@pytest.mark.parametrize("file", ["Applications", "Applications/Wiki Viva.app", "Desktop/Wiki Viva.app",
                                   "Applications/.org.wikiviva.desk.sample.install"])
def test_install_never_follows_links(sandbox, file):
    target = sandbox / file
    target.parent.mkdir(exist_ok=True, parents=True)
    target.symlink_to(sandbox.parent)
    with pytest.raises(ValueError, match="link|replace"):
        setup_app(sandbox)
    assert target.is_symlink()


def test_missing_tools(sandbox, monkeypatch):
    monkeypatch.setattr(desk_mac, "run", lambda *a, **k: False)
    with pytest.raises(ValueError, match="xcode-select.*--open"):
        setup_app(sandbox)


def test_browser_override_or_fail_closed(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.delenv("BROWSER", raising=False)
    address = "http://127.0.0.1:41230/"
    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, args)
    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(desk.DeskError, match=address) as refusal:
        desk._browser("file:///private/page", address)
    assert "private" not in str(refusal.value)
    def denied(*args, **kwargs):
        raise subprocess.CalledProcessError(77, args)
    monkeypatch.setattr(subprocess, "run", denied)
    with pytest.raises(desk.DeskError, match="Privacy & Security > Automation"):
        desk._browser("file:///private/page", address)
    monkeypatch.setenv("BROWSER", "chosen")
    seen = []
    class Browser:
        def open(self, url):
            seen.append(url)
            return True
    monkeypatch.setattr(desk.webbrowser, "get", lambda name: Browser() if name == "chosen" else None)
    desk._browser("file:///private/page", address)
    assert seen == ["file:///private/page"]


@mac
def test_two_browsers():
    def choose(*processes):
        return subprocess.check_output(["/usr/bin/osascript", "-l", "JavaScript", desk_mac.SOURCE / "browser.js",
                                        "--choose", json.dumps(processes)], text=True).strip()
    human = dict(regular=True, pid=100, command="Chrome", started=1)
    later = dict(human, pid=50, started=2)
    assert choose(human) == "open"
    assert choose(later, human) == "100"
    assert choose() == "launch"
    assert choose(dict(human, regular=False)) == "unknown"
    assert choose(human, dict(human, pid=101)) == "unknown"
    for flag in ("--headless=new", "--user-data-dir=/tmp/test", "--remote-debugging-port=1", "--enable-automation"):
        agent = dict(later, command="Chrome " + flag)
        assert choose(agent, human) == "100" and choose(agent) == "unknown"


@swift
def test_link_destinations(tmp_path):
    folder = tmp_path.resolve()
    main = folder / "main.swift"
    main.write_text('import Foundation\nfor item in CommandLine.arguments.dropFirst() { print(Destination.forURL(URL(string: item)!).rawValue) }')
    cases = {"https://example.org": "browser", "http://example.org": "refuse", "t3code://threads/a/b": "system",
             "mailto:test@example.org": "system", "tel:123": "system", "javascript:alert(1)": "refuse",
             "file://server/share/a.pdf": "refuse", "data:text/html,x": "refuse"}
    for suffix, result in (("pdf", "preview"), ("jpg", "preview"), ("mp4", "player"), ("wav", "player"),
                           ("md", "text"), ("txt", "text"), ("sh", "reveal"), ("app", "reveal"), ("html", "reveal")):
        file = folder / f"doc.{suffix}"
        file.touch()
        cases[file.as_uri()] = result
    executable = folder / "script.txt"
    executable.touch(mode=0o755)
    alias = folder / "alias.pdf"
    alias.symlink_to(executable)
    cases[alias.as_uri()] = cases[executable.as_uri()] = "reveal"
    binary = folder / "links"
    subprocess.run(["/usr/bin/swiftc", main, desk_mac.SOURCE / "Destination.swift", "-o", binary], check=True)
    assert subprocess.check_output([binary, *cases], text=True).splitlines() == list(cases.values())


@pytest.fixture
def trial(tmp_path, monkeypatch):
    from test_desk_answers import Place
    from test_desk_service import free_port

    folder = tmp_path.resolve()
    home = folder / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CFFIXED_USER_HOME", str(home))
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    place = Place(folder)
    place.make()
    real = desk_mac.run
    monkeypatch.setattr(desk_mac, "run", lambda *a, **kw: a[0] == desk_mac.REGISTER or real(*a, **kw))
    source = folder / "source"
    shutil.copytree(desk_mac.SOURCE, source)
    monkeypatch.setattr(desk_mac, "SOURCE", source)
    return place, free_port(), home / "Applications/Wiki Viva.app/Contents/MacOS/Desk", source / "main.swift"


@swift
def test_window_and_service_lifetime(trial):
    from test_desk_service import running

    place, port, binary, main = trial
    link = Path.home() / "Desktop/Wiki Viva.app"
    # In this synthetic build only, simulate abrupt app loss after the service is ready.
    main.write_text(main.read_text().replace("        stopDesk()", """
        if getenv("TEST_CRASH") != nil, let child = service, canAnswer == true {
            print(child.processIdentifier); fflush(stdout); kill(getpid(), SIGKILL)
        }
        stopDesk()"""))

    def check(renewed):
        result = subprocess.run([binary, "--check"], text=True, capture_output=True, timeout=65)
        report = json.loads(result.stdout)
        assert result.returncode == 0 and report["title"] and report["elapsed_ms"] > 0
        assert report["can_answer"] and report["renewed"] is renewed and not report["errors"]
        assert report["page_shown"] and report["badge"] == 1
        assert report["contract_version"] == 1 and report["app_version"] == report["page_version"] == __version__

    with running(place, port):
        assert probe(port, "wrong") == "unknown" and probe(port, "example") == "ready"
        for new in (True, False):
            desk_mac.install(place.root, port, shortcut=True, remove=False)
            assert link.is_symlink()
            contents = binary.parents[1]
            info = plistlib.loads((contents / "Info.plist").read_bytes())
            assert info["CFBundleVersion"] == info["CFBundleShortVersionString"] == __version__
            assert info["CFBundleLocalizations"] == ["en"]
            assert info["DeskRoot"] == str(place.root) and info["DeskKit"] == str(desk_mac.KIT)
            icon = (contents / "Resources/Desk.icns").read_bytes()
            if new:
                (place.root / "custom.icns").write_bytes(icon)
                with (place.root / "wiki.config.yaml").open("a", encoding="utf-8") as file:
                    file.write("desk_app: {icon: custom.icns}\n")
            else:
                assert icon == (place.root / "custom.icns").read_bytes()
            check(new)
        for session in (Path.home() / ".local/state/wiki-desk/example/sessions").iterdir():
            session.write_text("0")
        check(True)
        assert probe(port, "example") == "ready"
        # The version that installed the app is gone, and the desk of another version is running.
        path = binary.parents[1] / "Info.plist"
        path.write_bytes(plistlib.dumps({**info, "DeskKit": str(place.base / "missing")}))
        check(False)
        path.write_bytes(plistlib.dumps(info))
        assert probe(port, "example") == "ready"
    check(False)
    assert probe(port, "example") == "down"
    crash = subprocess.run([binary, "--check"], capture_output=True, env={**os.environ, "TEST_CRASH": "1"}, timeout=65)
    assert crash.returncode == -signal.SIGKILL
    from test_desk_answers import until
    until(lambda: probe(port, "example") == "down")
    def exited():
        try:
            os.kill(int(crash.stdout), 0)  # existence check only
        except ProcessLookupError:
            return True
        return False
    until(exited)
    check(False)
    assert probe(port, "example") == "down"
    check_other_pages(place.base, port, binary)
    for dependency in ("DeskKit", "DeskPython"):
        path.write_bytes(plistlib.dumps({**info, dependency: str(place.base / "missing")}))
        result = subprocess.run([binary, "--check"], capture_output=True, timeout=15)
        assert result.returncode and json.loads(result.stdout)["errors"] == ["reinstall"]
    path.write_bytes(plistlib.dumps(info))
    desk_mac.install(place.root, port, shortcut=False, remove=True)
    assert not binary.exists() and not link.is_symlink()


def check_other_pages(folder, port, binary):
    """A page update without an app update, including one with no adapter at all."""
    import threading

    from wiki_core.web.desk_clone import GitProblem

    app = folder / "changed"
    shutil.copytree(desk.APP, app)
    adapter = app / "native.js"
    original = adapter.read_text(encoding="utf-8")
    blocked = GitProblem("no_remote", "no remote")

    def run():
        result = subprocess.run([binary, "--check"], capture_output=True, timeout=20)
        report = json.loads(result.stdout)
        assert report["page_shown"] and report["elapsed_ms"] < 20000
        assert report["renewed"] is False
        return report

    def bad_list():
        raise ValueError("A broken list that the page can explain")

    with desk.DeskServer(bad_list, port, app=app, answers=blocked, repo_id="example") as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            server.repo_id = "another"
            wrong = subprocess.run([binary, "--check"], capture_output=True, timeout=30)
            assert wrong.returncode and json.loads(wrong.stdout)["errors"] == ["port_in_use"]
            assert probe(port, "another") == "readonly"
            server.repo_id = "example"
            assert run()["errors"] == ["reading"]
            server.answers = None
            server.pages.pop("/answers.js")
            assert probe(port, "wrong") == "unknown" and probe(port, "example") == "readonly"
            assert run()["errors"] == ["reading"]
            server.read = desk.file_reader(desk.APP / "example/today.json")
            adapter.write_text(original.replace("S.mine", "S.renamed"), encoding="utf-8")
            assert run()["errors"] == ["adapter"]
            adapter.write_text(original.replace("version = 1,", "version = 42,"), encoding="utf-8")
            unknown = run()
            assert unknown["contract_version"] == 42 and unknown["badge"] is None and not unknown["errors"]
            adapter.unlink()
            absent = run()
            assert absent["contract_version"] is None and absent["badge"] is None and not absent["errors"]
        finally:
            server.shutdown()
            thread.join()


@swift
def test_menu_reloads_after_interrupted_startup(trial):
    """A page error before the first list read must release the real Mac Reload command."""
    from test_desk_service import serving
    from wiki_core.web.desk_clone import GitProblem

    place, _, binary, main = trial
    # Use the windowless app. At the first failure check the recovery button and
    # perform the menu action once, without touching any other running instance.
    anchor = "    func report(_ canAnswer: Bool?, title: String? = nil) {"
    hook = """
        if canAnswer == nil && errors.contains("page") && !retried {
            guard !busy, let menu = NSApp.mainMenu?.item(withTitle: "View")?.submenu,
                  let reload = menu.item(withTitle: "Reload") else { exit(11) }
            retried = true
            web.evaluateJavaScript("!!document.querySelector('#center [role=alert] button')") { result, _ in
                guard result as? Bool == true else { exit(12) }
                self.errors.removeAll()
                menu.performActionForItem(at: menu.index(of: reload))
            }
            return
        }
    """
    main.write_text(main.read_text().replace(anchor, "    var retried = false\n" + anchor + hook))
    day = {**json.loads((desk.APP / "example/today.json").read_text()), "repo_id": "example"}
    starts = []
    with serving(GitProblem("no_git", "read only"), read=lambda: day) as server:
        page = server.page

        def interrupt_once(name, **options):
            if name == "projects.js":
                starts.append(name)
                if len(starts) == 1:
                    return b'function withProjects() { throw Error("interrupted startup"); }'
            return page(name, **options)

        server.page = interrupt_once
        desk_mac.install(place.root, server.server_port, shortcut=False, remove=False)
        result = subprocess.run([binary, "--check"], text=True, capture_output=True, timeout=25)
        assert result.returncode == 0 and len(starts) == 2, (result.returncode, result.stdout, starts)
        report = json.loads(result.stdout)
        assert report["page_shown"] and report["can_answer"] is False and not report["errors"]


@pytest.fixture
def packages(sandbox, monkeypatch):
    def build(path, settings, icon):
        (path / "Contents").mkdir(parents=True)
        (path / "Contents/Info.plist").write_bytes(plistlib.dumps(settings))

    monkeypatch.setattr(desk_mac, "build", build)
    monkeypatch.setattr(desk_mac, "run", lambda *args, **kw: True)
    return sandbox / "Applications/Wiki Viva.app"


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
@pytest.mark.parametrize("interrupted", [False, True])
def test_reinstall_in_place_never_accesses_desktop(sandbox, packages, monkeypatch, interrupted):
    setup_app(sandbox)
    desktop = sandbox / "Desktop"
    shortcut = desktop / packages.name
    old_link = shortcut.lstat()
    if interrupted:
        stage = stage_linked_app(packages, packages)
        assert not packages.exists()

    def guard(method):
        def checked(path, *args, **kwargs):
            if path == desktop or desktop in path.parents:
                pytest.fail(f"unexpected Desktop access via {method.__name__}")
            return method(path, *args, **kwargs)
        return checked

    with monkeypatch.context() as patch:
        for name in ("stat", "lstat", "glob", "iterdir", "open", "readlink"):
            patch.setattr(Path, name, guard(getattr(Path, name)))
        desk_mac.install(sandbox.parent, 41231, shortcut=False, remove=False)

    assert plistlib.loads((packages / "Contents/Info.plist").read_bytes())["DeskPort"] == 41231
    assert shortcut.readlink() == packages and shortcut.lstat().st_ino == old_link.st_ino
    if interrupted:
        assert not stage.exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
@pytest.mark.parametrize("asked", [True, False])
def test_a_new_icon_reaches_the_shortcut_or_says_how(sandbox, packages, monkeypatch, capsys, asked):
    """Finder kept drawing the icon of 10.0.0 on the shortcut after the app got another one (issue 620)."""
    drawn = [b"old"]
    plain = desk_mac.build

    def build(path, settings, icon):
        plain(path, settings, icon)
        (path / "Contents/Resources").mkdir()
        (path / "Contents/Resources/Desk.icns").write_bytes(drawn[-1])

    monkeypatch.setattr(desk_mac, "build", build)
    shortcut = sandbox / "Desktop" / packages.name
    gone = []
    monkeypatch.setattr(desk_mac.time, "sleep", lambda seconds: gone.append(not shortcut.is_symlink()))
    setup_app(sandbox)
    assert not gone  # the first shortcut has nothing to renew
    capsys.readouterr()
    desk_mac.install(sandbox.parent, 41230, shortcut=False, remove=False)
    assert "The icon is new" not in capsys.readouterr().out  # the same one
    drawn.append(b"new")
    desk_mac.install(sandbox.parent, 41230, shortcut=asked, remove=False)
    assert ("install again with --shortcut" in capsys.readouterr().out) is not asked
    assert gone == [True] * asked and shortcut.readlink() == packages
    if not asked:  # the advice works, although by now the icon is the same
        setup_app(sandbox)
        assert gone == [True] and shortcut.readlink() == packages


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
def test_an_interruption_while_the_shortcut_is_renewed_leaves_it_there(sandbox, packages, monkeypatch):
    setup_app(sandbox)

    def stop(seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(desk_mac.time, "sleep", stop)
    with pytest.raises(KeyboardInterrupt):
        setup_app(sandbox)
    assert packages.exists() and (sandbox / "Desktop" / packages.name).readlink() == packages


def stage_linked_app(previous, new):
    """Reproduce an interrupted install using the marker written by 9.6.0."""
    label = "org.wikiviva.desk.sample"
    stage = previous.parent / f".{label}.install"
    stage.mkdir()
    (stage / ".owner").write_text(f"{label}\n{previous.name}\n{new.name}\n")
    (stage / "linked").touch()
    previous.rename(stage / previous.name)
    return stage


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
@pytest.mark.parametrize("target", ["expected", "other", "file"])
def test_resume_rename_after_creating_new_shortcut(sandbox, packages, target):
    setup_app(sandbox)
    new = packages.with_name("New Desk.app")
    stage = stage_linked_app(packages, new)
    shutil.copytree(stage / packages.name, new)
    (sandbox.parent / "wiki.config.yaml").write_text("repo_id: sample\ndesk_app: {name: New Desk}\n")
    old_link = sandbox / "Desktop" / packages.name
    link = old_link.with_name(new.name)
    if target == "file":
        link.write_text("keep")
    else:
        link.symlink_to(new if target == "expected" else sandbox)
    inode = link.lstat().st_ino

    if target == "expected":
        desk_mac.install(sandbox.parent, 41231, shortcut=False, remove=False)
        assert not stage.exists() and not old_link.is_symlink()
        assert link.readlink() == new and new.is_dir()
    else:
        with pytest.raises(ValueError, match="would replace"):
            desk_mac.install(sandbox.parent, 41231, shortcut=False, remove=False)
        assert old_link.readlink() == packages and (stage / packages.name).is_dir()
        assert link.read_text() == "keep" if target == "file" else link.readlink() == sandbox
    assert link.lstat().st_ino == inode


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
def test_rename_recovers_inside_install_when_old_link_removal_is_interrupted(sandbox, packages, monkeypatch):
    setup_app(sandbox)
    (sandbox.parent / "wiki.config.yaml").write_text("repo_id: sample\ndesk_app: {name: New Desk}\n")
    new = packages.with_name("New Desk.app")
    old_link = sandbox / "Desktop" / packages.name
    link = old_link.with_name(new.name)
    unlink = Path.unlink

    def interrupt(path, *args, **kwargs):
        if path == old_link:
            monkeypatch.setattr(Path, "unlink", unlink)
            assert link.readlink() == new
            raise KeyboardInterrupt
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", interrupt)
    with pytest.raises(KeyboardInterrupt):
        setup_app(sandbox)
    assert not (packages.parent / ".org.wikiviva.desk.sample.install").exists()
    assert not old_link.is_symlink() and not packages.exists()
    assert link.readlink() == new and new.is_dir()
    setup_app(sandbox)
    assert link.readlink() == new and not old_link.is_symlink()


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
@pytest.mark.parametrize("renamed", [False, True])
def test_first_shortcut_can_be_repeated_after_an_interruption(sandbox, packages, monkeypatch, renamed):
    app = packages
    if renamed:
        desk_mac.install(sandbox.parent, 41230, shortcut=False, remove=False)
        (sandbox.parent / "wiki.config.yaml").write_text("repo_id: sample\ndesk_app: {name: New Desk}\n")
        app = packages.with_name("New Desk.app")
    symlink_to = Path.symlink_to

    def interrupt(path, *args, **kwargs):
        monkeypatch.setattr(Path, "symlink_to", symlink_to)
        symlink_to(path, *args, **kwargs)
        raise KeyboardInterrupt

    monkeypatch.setattr(Path, "symlink_to", interrupt)
    with pytest.raises(KeyboardInterrupt):
        setup_app(sandbox)
    link = sandbox / "Desktop" / app.name
    assert link.readlink() == app and packages.is_dir() is renamed
    setup_app(sandbox)
    assert link.readlink() == app and app.is_dir()
    assert [path.name for path in app.parent.iterdir()] == [app.name]


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
@pytest.mark.parametrize("operation", ["first shortcut", "shortcut", "rename", "uninstall"])
def test_denied_desktop_read_leaves_app_and_shortcut_alone(sandbox, packages, monkeypatch, capsys, operation):
    desktop = sandbox / "Desktop"
    desktop.mkdir()
    link = desktop / packages.name
    if operation != "first shortcut":
        setup_app(sandbox)
        original = packages.stat()
    if operation == "rename":
        (sandbox.parent / "wiki.config.yaml").write_text("repo_id: sample\ndesk_app: {name: New Desk}\n")

    def denied(path):
        if path == desktop:
            raise PermissionError("synthetic private detail")
        return iterdir(path)

    iterdir = Path.iterdir
    monkeypatch.setattr(Path, "iterdir", denied)
    args = ["--uninstall"] if operation == "uninstall" else ["--install"]
    if "shortcut" in operation:
        args.append("--shortcut")
    assert desk.main(args, root=sandbox.parent) == 2
    message = capsys.readouterr().err
    assert "macOS denied access to the Desktop folder" in message and "private detail" not in message
    if operation == "first shortcut":
        assert not packages.exists() and not link.is_symlink()
    else:
        assert packages.stat().st_ino == original.st_ino and link.readlink() == packages
    assert not packages.with_name("New Desk.app").exists()
    assert not (packages.parent / ".org.wikiviva.desk.sample.install").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
def test_broken_unrelated_app_and_custom_link(sandbox, packages, capsys):
    bad = packages.parent / "Other.app/Contents/Info.plist"
    bad.parent.mkdir(parents=True)
    bad.write_text('<?xml version="1.0"?><plist><dict>')
    setup_app(sandbox)
    custom = (sandbox / "Desktop/Wiki Viva.app").rename(sandbox / "Desktop/Other")
    setup_app(sandbox, remove=True)
    assert str(custom) in capsys.readouterr().err and custom.is_symlink() and bad.is_file()


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
def test_failed_cleanup_never_restores_a_partial_app(sandbox, packages, monkeypatch):
    setup_app(sandbox)
    with monkeypatch.context() as patch:
        patch.setattr(shutil, "rmtree", lambda path: (_ for _ in ()).throw(PermissionError()))
        with pytest.raises(ValueError, match="files remain in"):
            setup_app(sandbox, remove=True)
    assert not packages.exists() and not (sandbox / "Desktop/Wiki Viva.app").is_symlink()
    setup_app(sandbox, remove=True)
    assert not any(packages.parent.iterdir())


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
@pytest.mark.parametrize("remove,step", [(False, 1), (False, 2), (False, 3), (True, 1), (True, 2)])
def test_resume_at_each_rename(sandbox, packages, monkeypatch, remove, step, capsys):
    setup_app(sandbox)
    (sandbox.parent / "wiki.config.yaml").write_text("repo_id: sample\ndesk_app: {name: Nueva Mesa}\n")
    rename = Path.rename

    def interrupt(path, target):
        nonlocal step
        result = rename(path, target)
        step -= 1
        if step == 0:
            raise KeyboardInterrupt
        return result

    # Leave files exactly as at a hard stop, with no opportunity for in-process recovery.
    recover = desk_mac.recover
    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", interrupt)
        patch.setattr(desk_mac, "recover", lambda *args: recover(*args) if step else None)
        args = ["--uninstall"] if remove else ["--install", "--shortcut"]
        assert desk.main([*args, "--port", "41230"], root=sandbox.parent) == 130
        assert "Interrupted" in capsys.readouterr().err
    setup_app(sandbox, remove=remove)
    new = packages.with_name("Nueva Mesa.app")
    assert list(packages.parent.iterdir()) == ([] if remove else [new])
    assert not (sandbox / "Desktop/Wiki Viva.app").is_symlink()
    if not remove:
        assert (sandbox / "Desktop/Nueva Mesa.app").readlink() == new


@swift
@pytest.mark.parametrize("manual", [False, True])
def test_expire_wake_and_answer_in_one_window(trial, manual):
    """Keep --check alive across a simulated wake, only in this synthetic test build."""
    from test_desk_service import running, send

    place, port, binary, main = trial
    hook = r'''
        if errors.last == "session" { return }
        guard canAnswer == true else { exit(10) }
        let start = """
          copy = text => { window.copied = text; return false; };
          Object.defineProperty(document, "hidden", {value:false});
          DO.open("paid-plan");
          window.beforeWake = location.href;
          const request = window.fetch;
          window.fetch = async (path, options) => {
            if (MANUAL && path === "session" && !window.refused) {
              window.refused = true;
              throw Error("one failed exchange");
            }
            const reply = await request(path, options);
            if (path === "answers" && reply.ok) window.received = true;
            return reply;
          };
          const field = document.querySelector("#free");
          field.value = "keep these words";
          field.dispatchEvent(new Event("input", {bubbles:true}));
          S.readAt = 0;
          """
        web.evaluateJavaScript(start) { _, error in
            if error != nil { exit(11) }
            let sessions = ProcessInfo.processInfo.environment["HOME"]! + "/.local/state/wiki-desk/example/sessions"
            for file in try! FileManager.default.contentsOfDirectory(atPath: sessions) {
                try! "0".write(toFile: sessions + "/" + file, atomically: true, encoding: .utf8)
            }
            self.wake()
            let test = """
              const wait = () => new Promise(r => setTimeout(r, 80));
              for (let n = 0; n < 100; n++) {
                await wait();
                if (S.busy || !S.readAt) continue;
                if (window.beforeWake !== location.href || S.key !== "paid-plan" ||
                    document.querySelector("#free").value !== "keep these words") return "draft lost";
                const button = document.querySelector(".free button");
                if (button.textContent.trim() === "Copy") return "copy instead of answer";
                if (MANUAL && window.refused && !window.retried) {
                  if (button.textContent.trim() !== "Sign in to answer") return "missing retry";
                  DO.open("action-permit");
                  document.querySelector("#free").value = "half written";
                  document.querySelector(".free button").click();
                  if (window.copied !== "action-permit: half written") return "copy intercepted";
                  DO.open("paid-plan");
                  window.retried = true;
                  document.querySelector(".free button").click();
                  continue;
                }
                if (button.textContent.trim() !== "Answer") continue;
                if (MANUAL && !window.retried || window.received) return "unexpected submission";
                button.click();
                while (!window.received && n++ < 120) await wait();
                return "submitted";
              }
              return "no renewal";
              """
            self.web.callAsyncJavaScript(test, arguments: [:], in: nil, in: .page) { result in
                guard case .success(let outcome) = result else { exit(12) }
                print(outcome)
                exit(0)
            }
        }
        return
    '''
    anchor = "    func report(_ canAnswer: Bool?, title: String? = nil) {"
    main.write_text(main.read_text().replace(anchor, anchor + hook.replace("MANUAL", json.dumps(manual))))
    with running(place, port):
        desk_mac.install(place.root, port, shortcut=False, remove=False)
        result = subprocess.run([binary, "--check"], capture_output=True, text=True, timeout=65)
        assert result.returncode == 0 and result.stdout.strip() == "submitted", (result.returncode, result.stdout)
        answers = send(port, "/answers.json").body["answers"]
        assert [(a["code"], a["text"]) for a in answers] == [("paid-plan", "keep these words")]


@swift
def test_external_desk_restart_and_takeover(trial):
    """Drop a real external desk while its WebKit window stays open."""
    import time
    from contextlib import contextmanager

    place, port, binary, main = trial
    # A local folder keeps the port hand-off independent of Git sync time.
    (place.root / ".git").rename(place.base / "git-away")
    (place.root / "wiki.config.yaml").write_text(place.config(answers="false"))

    @contextmanager
    def external():
        cmd = [sys.executable, desk_mac.KIT / "scripts/wiki_desk.py", "--root", place.root, "--port", str(port)]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as process:
            try:
                assert process.stdout.readline().startswith("Desk, read only:")
                yield process
            finally:
                process.kill()

    # On the first load simulate wake. Finish only when the page has reported
    # offline and then reported successful recovery through the normal adapter.
    hook = """
        guard canAnswer == false && errors.isEmpty else { exit(10) }
        print("connected"); fflush(stdout)
        guard readLine() != nil else { exit(11) }
        // --check never shows a window. Reproduce a visible wake so the Desk
        // can actually request the list while its external service is down.
        web.evaluateJavaScript("Object.defineProperty(document, 'hidden', {value:false}); void 0") { _, error in
            if error != nil { exit(12) }
            self.wake()
        }
        return
    """
    anchor = "    func report(_ canAnswer: Bool?, title: String? = nil) {"
    finish = """
        if recovering && body["canAnswer"] != nil {
            cancelRetry()
            print(service?.isRunning == true ? "child" : "external")
            stopDesk()
            exit(0)
        }
    """
    mark = '        if let error = body["error"]'
    main.write_text(main.read_text().replace(anchor, anchor + hook).replace(mark, finish + mark))
    desk_mac.install(place.root, port, shortcut=False, remove=False)
    for restart in (True, False):
        with external():
            app = subprocess.Popen([binary, "--check"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            assert app.stdout.readline().strip() == "connected"
        with app:
            start = time.monotonic()
            if restart:
                app.stdin.write("wake\n")
                app.stdin.flush()
                time.sleep(5)
                with external() as owner:
                    result, _ = app.communicate(timeout=55)
                    assert result.strip() == "external"
                    assert owner.poll() is None and probe(port, "example") == "readonly"
            else:
                # One wake while another server owns the port. No more signals
                # after it leaves: the window must schedule its own next try.
                from http.server import BaseHTTPRequestHandler, HTTPServer
                class Other(BaseHTTPRequestHandler):
                    def do_GET(self):
                        self.send_error(404)
                    def log_message(self, *args):
                        pass
                with HTTPServer(("127.0.0.1", port), Other) as other:
                    app.stdin.write("wake\n")
                    app.stdin.flush()
                    other.timeout = 4
                    for _ in range(3):  # list, then the helper's two identity checks
                        other.handle_request()
                result, _ = app.communicate(timeout=55)
                assert result.strip() == "child" and time.monotonic() - start >= 20
                assert probe(port, "example") == "down"
            assert app.returncode == 0


@swift
def test_own_desk_with_another_default_and_without_origin(trial):
    from test_desk_answers import git

    place, port, binary, _ = trial
    git(place.remote, "branch", "stable", "main")
    git(place.remote, "symbolic-ref", "HEAD", "refs/heads/stable")
    git(place.root, "fetch", "origin", "stable:refs/remotes/origin/stable")
    git(place.root, "remote", "set-head", "origin", "stable")
    git(place.root, "branch", "-dr", "origin/main")
    desk_mac.install(place.root, port, shortcut=False, remove=False)
    for remote in (True, False):
        if not remote:
            git(place.root, "remote", "remove", "origin")
        report = json.loads(subprocess.check_output([binary, "--check"], timeout=65))
        assert report["page_shown"] and report["title"] and not report["errors"]
        assert report["can_answer"] is remote


def only_case(home, name):
    """Ask for the same name with other upper and lower case, on a disk where both are the same file."""
    (home.parent / "wiki.config.yaml").write_text(f"repo_id: sample\ndesk_app: {{name: {name}}}\n", encoding="utf-8")
    if not (home.parent / "WIKI.CONFIG.YAML").exists():
        pytest.skip("this disk tells upper and lower case apart")


def names(folder):
    return [path.name for path in folder.iterdir()]


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
@pytest.mark.parametrize("shortcut", [True, False])
def test_a_new_name_may_change_only_upper_and_lower_case(sandbox, packages, shortcut):
    desk_mac.install(sandbox.parent, 41230, shortcut=shortcut, remove=False)
    desktop = sandbox / "Desktop"
    for name in ("WIKI Viva", "wiki viva", "Casa", "casa"):
        only_case(sandbox, name)
        desk_mac.install(sandbox.parent, 41230, shortcut=False, remove=False)
        app = packages.with_name(f"{name}.app")
        assert names(app.parent) == [app.name]
        assert plistlib.loads((app / "Contents/Info.plist").read_bytes())["CFBundleName"] == name
        if shortcut:
            assert names(desktop) == [app.name] and (desktop / app.name).readlink() == app
        else:
            assert not desktop.exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
def test_other_upper_and_lower_case_never_takes_what_belongs_to_another(sandbox, packages):
    setup_app(sandbox)
    other = packages.with_name("Casa.app")
    other.mkdir()
    only_case(sandbox, "casa")
    with pytest.raises(ValueError, match="another app already uses"):
        setup_app(sandbox)
    other.rmdir()
    link = sandbox / "Desktop/Casa.app"
    link.symlink_to(sandbox)
    with pytest.raises(ValueError, match="would replace"):
        setup_app(sandbox)
    assert link.readlink() == sandbox and names(packages.parent) == [packages.name]


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
@pytest.mark.parametrize("step", ["rename 1", "rename 2", "unlink 1", "symlink_to 1", "rename 3"])
def test_resume_when_only_upper_and_lower_case_change(sandbox, packages, monkeypatch, step):
    setup_app(sandbox)
    only_case(sandbox, "WIKI Viva")
    method, left = step.split()
    left, real, recover = int(left), getattr(Path, method), desk_mac.recover

    def interrupt(path, *args, **kwargs):
        nonlocal left
        real(path, *args, **kwargs)
        left -= path.suffix == ".app"
        if left == 0:
            raise KeyboardInterrupt

    with monkeypatch.context() as patch:  # as at a hard stop, without the recovery of the same process
        patch.setattr(Path, method, interrupt)
        patch.setattr(desk_mac, "recover", lambda *args: recover(*args) if left else None)
        with pytest.raises(KeyboardInterrupt):
            setup_app(sandbox)
    assert left == 0
    desk_mac.install(sandbox.parent, 41230, shortcut=False, remove=False)
    app = packages.with_name("WIKI Viva.app")
    assert names(app.parent) == [app.name]
    assert names(sandbox / "Desktop") == [app.name] and (sandbox / "Desktop" / app.name).readlink() == app


@pytest.mark.skipif(os.name == "nt", reason="Mac installation folders")
@pytest.mark.parametrize("remove", [False, True])
@pytest.mark.parametrize("stopped_at", ["write_text", "rmdir"])
def test_resume_with_nothing_to_restore(sandbox, packages, monkeypatch, stopped_at, remove):
    """Stopped after creating the folder and before its marker, or after deleting the marker and before the folder."""
    setup_app(sandbox)
    stage = packages.parent / ".org.wikiviva.desk.sample.install"
    with monkeypatch.context() as patch:
        patch.setattr(Path, stopped_at, lambda *args, **kw: (_ for _ in ()).throw(KeyboardInterrupt()))
        with pytest.raises(KeyboardInterrupt):
            setup_app(sandbox)
    assert stage.is_dir() and not any(stage.iterdir())
    setup_app(sandbox, remove=remove)
    assert not stage.exists() and packages.exists() is not remove
    # The same, with the marker created and not yet written.
    stage.mkdir()
    (stage / ".owner").touch()
    setup_app(sandbox, remove=remove)
    assert not stage.exists() and packages.exists() is not remove


@pytest.mark.skipif(os.name == "nt", reason="Mac installation folders")
def test_never_clean_a_marker_with_other_content(sandbox, packages):
    stage = packages.parent / ".org.wikiviva.desk.sample.install"
    stage.mkdir(parents=True)
    (stage / ".owner").write_text("preserve")
    with pytest.raises(ValueError, match="unrecognized installation folder"):
        setup_app(sandbox)
    assert (stage / ".owner").read_text() == "preserve"


@pytest.mark.skipif(os.name == "nt", reason="Mac installation folders")
@pytest.mark.parametrize("mark,extra", [(None, "unrelated.txt"), ("other", "linked"),
                                         ("org.wikiviva.desk.sample", "build/extra.txt"),
                                         ("org.wikiviva.desk.sample", "discard/Contents/Resources/extra.txt")])
def test_never_clean_unknown_staging_content(sandbox, packages, mark, extra):
    stage = packages.parent / ".org.wikiviva.desk.sample.install"
    target = stage / extra
    target.parent.mkdir(parents=True)
    target.write_text("preserve")
    if mark:
        (stage / ".owner").write_text(f"{mark}\nWiki Viva.app\nWiki Viva.app\n")
    for remove in (True, False):
        with pytest.raises(ValueError, match=str(stage)):
            setup_app(sandbox, remove=remove)
        assert target.read_text() == "preserve"
