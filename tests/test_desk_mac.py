"""Mac installation boundaries, browser selection and an off-screen WebKit journey."""

from __future__ import annotations

import json
import os
from pathlib import Path
import plistlib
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
    monkeypatch.setattr(os, "getuid", lambda: 501, raising=False)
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
                                   "Library/LaunchAgents", "Library/LaunchAgents/org.wikiviva.desk.sample.plist"])
def test_install_never_follows_links(sandbox, file):
    target = sandbox / file
    target.parent.mkdir(exist_ok=True, parents=True)
    target.symlink_to(sandbox.parent)
    with pytest.raises(ValueError, match="link|replace"):
        setup_app(sandbox)
    assert target.is_symlink()


def test_missing_tools_and_unknown_listener(sandbox, monkeypatch):
    monkeypatch.setattr(desk_mac, "run", lambda *a, **k: False)
    with pytest.raises(ValueError, match="xcode-select.*--open"):
        setup_app(sandbox)
    monkeypatch.setattr(desk_mac, "run", lambda *a, **k: True)
    monkeypatch.setattr(desk_mac, "probe", lambda *a: "unknown")
    with pytest.raises(ValueError, match="cannot verify"):
        setup_app(sandbox)
    assert list(sandbox.iterdir()) == []


def test_job_imports_installed_program_only(tmp_path):
    job = plistlib.loads(desk_mac.service("example", tmp_path, 41230, tmp_path))
    args = job["ProgramArguments"]
    assert job["WorkingDirectory"] == "/" and args[1:3] == ["-IB", "-c"]
    assert args[4:] == [str(desk_mac.KIT), "--root", str(tmp_path), "--ref", "origin/main", "--port", "41230"]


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


@swift
def test_mac_app_with_an_existing_service(tmp_path, monkeypatch):
    from test_desk_answers import Place
    from test_desk_service import free_port, running

    home = tmp_path.resolve() / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CFFIXED_USER_HOME", str(home))
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    place = Place(tmp_path.resolve())
    place.make()
    port = free_port()
    binary = home / "Applications/Wiki Viva.app/Contents/MacOS/Desk"
    link = home / "Desktop/Wiki Viva.app"
    real = desk_mac.run

    def command(*args, **kwargs):
        assert args[0] != "/bin/launchctl"
        return args[0] == desk_mac.REGISTER or real(*args, **kwargs)

    def check(renewed):
        result = subprocess.run([binary, "--check"], text=True, capture_output=True, timeout=65)
        report = json.loads(result.stdout)
        assert result.returncode == 0 and report["title"] and report["elapsed_ms"] > 0
        assert report["can_answer"] and report["renewed"] is renewed and not report["errors"]
        assert report["page_shown"] and report["badge"] == 1
        assert report["contract_version"] == 1 and report["app_version"] == report["page_version"] == __version__

    monkeypatch.setattr(desk_mac, "run", command)
    with running(place, port):
        assert probe(port, "wrong") == "unknown" and probe(port, "example") == "ready"
        for new in (True, False):
            desk_mac.install(place.root, port, shortcut=True, remove=False)
            assert link.is_symlink()
            contents = binary.parents[1]
            info = plistlib.loads((contents / "Info.plist").read_bytes())
            assert info["CFBundleVersion"] == info["CFBundleShortVersionString"] == __version__
            assert info["CFBundleLocalizations"] == ["en"]
            assert "DeskJobDigest" not in info
            icon = (contents / "Resources/Desk.icns").read_bytes()
            if new:
                (place.root / "custom.icns").write_bytes(icon)
                with (place.root / "wiki.config.yaml").open("a", encoding="utf-8") as file:
                    file.write("desk_app: {icon: custom.icns}\n")
            else:
                assert icon == (place.root / "custom.icns").read_bytes()
            check(new)
        for session in (home / ".local/state/wiki-desk/example/sessions").iterdir():
            session.write_text("0")
        check(True)
    down = subprocess.run([binary, "--check"], capture_output=True, timeout=65)
    assert down.returncode and json.loads(down.stdout)["errors"] == ["service"]
    assert json.loads(down.stdout)["page_shown"] is False
    check_other_pages(tmp_path.resolve(), port, binary)
    desk_mac.install(place.root, port, shortcut=False, remove=True)
    assert not binary.exists() and not link.is_symlink()


def check_other_pages(folder, port, binary):
    """A page update without an app update, including one with no adapter at all."""
    import shutil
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


@pytest.fixture
def machine(sandbox, monkeypatch):
    """Real files with a simulated registration database and launchd."""
    from types import SimpleNamespace
    app = sandbox / "Applications/Wiki Viva.app"
    job = sandbox / "Library/LaunchAgents/org.wikiviva.desk.sample.plist"
    mac = SimpleNamespace(home=sandbox, app=app, job=job, registered=set(), loaded=None, fail=False)
    monkeypatch.setattr(os, "getuid", lambda: sandbox.stat().st_uid)

    def build(path, settings, icon):
        (path / "Contents").mkdir(parents=True)
        (path / "Contents/Info.plist").write_bytes(plistlib.dumps(settings))

    def run(cmd, action, *args, optional=False):
        if cmd == desk_mac.REGISTER:
            if action == "-u":
                mac.registered.discard(args[0])
            else:
                mac.registered.add(args[0])
                if mac.fail:
                    mac.fail = False
                    raise ValueError("registration failed")
        elif cmd == "/bin/launchctl":
            if action in ("print", "kickstart"):
                return mac.loaded is not None
            if action == "bootstrap":
                mac.loaded = job.read_bytes()
            elif action == "bootout":
                mac.loaded = None
        return True

    def probe(port, repo):
        return "ready" if mac.loaded and plistlib.loads(mac.loaded)["ProgramArguments"][-1] == str(port) else "down"

    monkeypatch.setattr(desk_mac, "build", build)
    monkeypatch.setattr(desk_mac, "run", run)
    monkeypatch.setattr(desk_mac, "probe", probe)
    return mac


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
@pytest.mark.parametrize("installed", [False, True])
def test_preserve_unproven_job(machine, installed):
    m = machine
    if installed:
        setup_app(m.home)
    m.job.parent.mkdir(parents=True, exist_ok=True)
    other = plistlib.dumps(dict(Label=m.job.stem, WorkingDirectory="/", ProgramArguments=["/bin/echo", str(m.home.parent)]))
    m.job.write_bytes(other)
    for remove in (True, False):
        with pytest.raises(ValueError, match=str(m.job)):
            setup_app(m.home, remove=remove)
        assert m.job.read_bytes() == other and m.app.exists() == installed


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
@pytest.mark.parametrize("installed", [False, True])
def test_registration_failure_rolls_back_everything(machine, installed):
    m = machine
    if installed:
        setup_app(m.home)
    old = m.loaded
    m.fail = True
    with pytest.raises(ValueError, match="registration failed"):
        setup_app(m.home, 41231)
    assert m.loaded == old and (m.job.read_bytes() if m.job.exists() else None) == old
    assert m.registered == ({m.app} if installed else set())
    assert (m.home / "Desktop/Wiki Viva.app").is_symlink() == m.app.exists() == installed
    if installed:
        assert plistlib.loads((m.app / "Contents/Info.plist").read_bytes())["DeskPort"] == 41230


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
@pytest.mark.parametrize("migrate", [True, False])
def test_rename_or_uninstall_by_identity(machine, migrate):
    m = machine
    setup_app(m.home)
    (m.home.parent / "wiki.config.yaml").write_text("repo_id: sample\ndesk_app: {name: Nueva Mesa}\n")
    if migrate:
        desk_mac.install(m.home.parent, 41230, shortcut=False, remove=False)
        new = m.app.with_name("Nueva Mesa.app")
        assert m.registered == {new} and new.exists()
        assert (m.home / "Desktop/Nueva Mesa.app").readlink() == new
    setup_app(m.home, remove=True)
    assert not m.job.exists() and not m.registered and not m.loaded
    assert not any(m.app.parent.iterdir()) and not any((m.home / "Desktop").iterdir())


@pytest.mark.skipif(os.name == "nt", reason="POSIX shortcuts")
@pytest.mark.parametrize("installed", [False, True])
def test_job_failure_after_registration(machine, installed, monkeypatch):
    m = machine
    if installed:
        setup_app(m.home)
    old = m.loaded
    (m.home.parent / "wiki.config.yaml").write_text("repo_id: sample\ndesk_app: {name: Nueva Mesa}\n")
    run = desk_mac.run

    def fail_once(cmd, action, *args, **kwargs):
        if action == "bootstrap" and m.job.read_bytes() != old:
            raise ValueError("bootstrap failed")
        return run(cmd, action, *args, **kwargs)

    monkeypatch.setattr(desk_mac, "run", fail_once)
    with pytest.raises(ValueError, match="bootstrap failed"):
        setup_app(m.home, 41231)
    assert m.loaded == old and (m.job.read_bytes() if m.job.exists() else None) == old
    assert m.registered == ({m.app} if installed else set())
    assert not (m.home / "Desktop/Nueva Mesa.app").is_symlink()
    assert (m.home / "Desktop/Wiki Viva.app").is_symlink() == m.app.exists() == installed


@swift
@pytest.mark.parametrize("manual", [False, True])
def test_expire_wake_and_answer_in_one_window(tmp_path, monkeypatch, manual):
    """Keep --check alive across a simulated wake, only in this synthetic test build."""
    import shutil

    from test_desk_answers import Place
    from test_desk_service import free_port, running, send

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
    port = free_port()
    source = folder / "source"
    shutil.copytree(desk_mac.SOURCE, source)
    monkeypatch.setattr(desk_mac, "SOURCE", source)
    main = source / "main.swift"
    hook = r'''
        if errors.last == "session" { return }
        guard canAnswer == true else { exit(10) }
        let start = """
          copy = () => { throw Error("unexpected copy") };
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
                  window.retried = true;
                  button.click();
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
    real = desk_mac.run
    monkeypatch.setattr(desk_mac, "run", lambda *a, **kw: a[0] == desk_mac.REGISTER or real(*a, **kw))
    with running(place, port):
        desk_mac.install(place.root, port, shortcut=False, remove=False)
        binary = home / "Applications/Wiki Viva.app/Contents/MacOS/Desk"
        result = subprocess.run([binary, "--check"], capture_output=True, text=True, timeout=65)
        assert result.returncode == 0 and result.stdout.strip() == "submitted", (result.returncode, result.stdout)
        answers = send(port, "/answers.json").body["answers"]
        assert [(a["code"], a["text"]) for a in answers] == [("paid-plan", "keep these words")]
