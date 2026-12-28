"""Install the Mac window and, only when needed, its per-user service."""

from __future__ import annotations

import hashlib
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

from wiki_core import __version__
from wiki_core.config import _load_yaml_mapping, config_from_mapping
from wiki_core.web.desk_connect import probe
from wiki_core.web.desk_state import write_private

KIT = Path(__file__).resolve().parents[2]
SOURCE = KIT / "apps/wiki-desk-mac"
REGISTER = "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"


def checked(path: Path) -> Path:
    for part in (*reversed(path.parents), path):
        if part.is_symlink() or part.name == "..":
            raise ValueError(f"refusing a link or parent traversal: {part}")
    return path


def run(*args: str | Path, optional: bool = False) -> bool:
    result = subprocess.run(args, cwd="/", capture_output=True)
    if result.returncode and not optional:
        raise ValueError(f"{Path(args[0]).name} failed ({result.returncode})")
    return result.returncode == 0


def application_folders(home: Path) -> list[Path]:
    import pwd

    system = Path("/Applications")
    personal = home / "Applications"
    if home != Path(pwd.getpwuid(os.getuid()).pw_dir):
        return [personal]
    return [system, personal] if os.access(system, os.W_OK) else [personal, system]


def make_icon(icon: Path, output: Path, icons: Path) -> None:
    """Keep custom artwork for each pixel size, including in a supplied icon family."""
    if icon.suffix.lower() == ".icns":
        run("/usr/bin/iconutil", "-c", "iconset", icon, "-o", icons)
        shutil.copyfile(icon, output)
        return
    icons.mkdir()
    for size in (16, 32, 128, 256, 512):
        for scale, suffix in ((1, ""), (2, "@2x")):
            pixels = size * scale
            source = icon
            if icon == SOURCE / "icon.svg" and pixels in (16, 32):
                source = checked(SOURCE / f"icon-{pixels}.svg")
            run("/usr/bin/sips", "-s", "format", "png", "-z", str(pixels), str(pixels), source, "--out",
                icons / f"icon_{size}x{size}{suffix}.png")
    run("/usr/bin/iconutil", "-c", "icns", icons, "-o", output)


def build(app: Path, settings: dict, icon: Path) -> None:
    contents = app / "Contents"
    resources = contents / "Resources"
    resources.mkdir(parents=True)
    binary = contents / "MacOS/Desk"
    binary.parent.mkdir()
    (contents / "Info.plist").write_bytes(plistlib.dumps(settings))
    shutil.copyfile(checked(SOURCE / "browser.js"), resources / "browser.js")
    for module in ("connect", "state"):
        shutil.copyfile(checked(Path(__file__).with_name(f"desk_{module}.py")), resources / f"{module}.py")
    run("/usr/bin/swiftc", *(checked(SOURCE / f) for f in ("main.swift", "Window.swift", "Links.swift", "Destination.swift")), "-o", binary)
    make_icon(icon, resources / "Desk.icns", app.parent / "Desk.iconset")
    run("/usr/bin/codesign", "--force", "--sign", "-", app)
    run("/usr/bin/codesign", "--verify", "--strict", app)


def installed(home: Path, repo: str, label: str, agent: Path) -> tuple[Path | None, bytes | None]:
    """Find the previous app by identity, and require its receipt for an existing job."""
    previous = None
    digest = None
    for folder in application_folders(home):
        for app in checked(folder).glob("*.app"):
            path = app / "Contents/Info.plist"
            if app.is_symlink() or path.parent.is_symlink() or path.is_symlink() or not path.is_file():
                continue
            try:
                info = plistlib.loads(path.read_bytes())
            except (OSError, plistlib.InvalidFileException):
                continue
            if not isinstance(info, dict) or info.get("CFBundleIdentifier") != label:
                continue
            if previous or info.get("DeskRepo") != repo or app.stat().st_uid != os.getuid():
                raise ValueError(f"conflicting installation at {app}; check {previous or folder}")
            previous = app
            if info.get("DeskAgent") == label:
                digest = info.get("DeskJobDigest")
    job = agent.read_bytes() if agent.exists() else None
    if job is not None and hashlib.sha256(job).hexdigest() != digest:
        raise ValueError(f"cannot verify ownership; left this service unchanged: {agent}")
    return previous, job


def replace_job(domain: str, label: str, agent: Path, previous: bytes | None, job: bytes | None, undo: ExitStack) -> None:
    """Restore both the file and its previous loaded state if a later step fails."""
    if previous is None and job is None:
        return
    loaded = run("/bin/launchctl", "print", f"{domain}/{label}", optional=True)
    if loaded and previous is None:
        raise ValueError(f"another job uses {label}; check {agent}")
    if (checked(agent).read_bytes() if agent.exists() else None) != previous:
        raise ValueError(f"service changed during installation: {agent}")
    if loaded and previous == job:
        run("/bin/launchctl", "kickstart", f"{domain}/{label}")
        return
    if loaded:
        run("/bin/launchctl", "bootout", domain, agent)
        undo.callback(run, "/bin/launchctl", "bootstrap", domain, agent)
    if previous is not None:
        undo.callback(write_private, agent, previous.decode())
    if job is None:
        agent.unlink()
        return
    agent.parent.mkdir(parents=True, exist_ok=True)
    write_private(agent, job.decode())
    if previous is None:
        undo.callback(agent.unlink, missing_ok=True)
    run("/bin/launchctl", "bootstrap", domain, agent)
    undo.callback(run, "/bin/launchctl", "bootout", domain, agent, optional=True)


def install(root: Path, port: int, *, shortcut: bool, remove: bool) -> None:
    if sys.platform != "darwin":
        raise ValueError("the app requires macOS; use wiki desk --open with a running desk")
    if not checked(root / "wiki.config.yaml").is_file():
        raise ValueError("the app needs a wiki.config.yaml")
    raw = _load_yaml_mapping(root / "wiki.config.yaml")
    if not isinstance(raw.get("repo_id"), str):
        raise ValueError("set a repo_id before installing the app")
    config = config_from_mapping(raw)
    repo, name = config.repo_id, config.desk_app["name"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", repo) or not 1 <= port <= 65535:
        raise ValueError("invalid repo_id or port for the Mac app")
    home = checked(Path.home())
    label = "org.wikiviva.desk." + repo.replace("_", "-5f-")
    domain = f"gui/{os.getuid()}"
    agent = checked(home / "Library/LaunchAgents" / f"{label}.plist")
    previous, old_job = installed(home, repo, label, agent)
    desktop = checked(home / "Desktop")
    old_link = desktop / previous.name if previous else None
    if old_link and not (old_link.is_symlink() and old_link.readlink() == previous):
        old_link = None
    if remove:
        if not previous:
            print("No installed app for this wiki.")
            return
        with ExitStack() as undo:
            replace_job(domain, label, agent, old_job, None, undo)
            run(REGISTER, "-u", previous)
            undo.callback(run, REGISTER, "-f", previous)
            if old_link:
                old_link.unlink()
                undo.callback(old_link.symlink_to, previous)
            shutil.rmtree(previous)
            undo.pop_all()
        print(f"Removed {previous} and its managed service if present. Answers and sessions were kept.")
        return
    app = checked((previous.parent if previous else application_folders(home)[0]) / f"{name}.app")
    link = desktop / app.name
    if app.exists() and app != previous:
        raise ValueError(f"another app already uses {app}")
    if (shortcut or old_link) and link != old_link and (link.is_symlink() or link.exists()):
        raise ValueError(f"the shortcut would replace {link}")
    if not run("/usr/bin/xcrun", "--find", "swiftc", optional=True):
        raise ValueError("install Xcode Command Line Tools (xcode-select --install); wiki desk --open still works")
    icon = SOURCE / "icon.svg"
    if config.desk_app["icon"]:
        relative = Path(config.desk_app["icon"])
        if relative.is_absolute() or relative.suffix.lower() not in {".png", ".icns"}:
            raise ValueError("desk_app.icon must be a PNG or ICNS file in the wiki")
        icon = root / relative
    if not checked(icon).is_file():
        raise ValueError(f"missing icon: {icon}")
    status = probe(port, repo)
    if status == "unknown":
        raise ValueError(f"cannot verify this wiki on port {port}; check the service or choose --port")
    managed = status == "down" or (old_job is not None and str(port) == plistlib.loads(old_job)["ProgramArguments"][-1])
    if managed:
        checked(home / ".local/state/wiki-desk" / repo)
    job = service(label, root, port, home) if managed else None
    settings = dict(CFBundleName=name, CFBundleDisplayName=name, CFBundleExecutable="Desk", CFBundlePackageType="APPL",
                    CFBundleIdentifier=label, CFBundleVersion=__version__, CFBundleShortVersionString=__version__,
                    CFBundleLocalizations=[config.language], CFBundleDevelopmentRegion=config.language,
                    LSMultipleInstancesProhibited=True,
                    NSAppleEventsUsageDescription="Open links in your browser.", CFBundleIconFile="Desk", NSHighResolutionCapable=True,
                    NSAppTransportSecurity={"NSAllowsLocalNetworking": True}, DeskPort=port, DeskRepo=repo,
                    DeskPython=sys.executable, DeskLanguage=config.language, DeskAgent=label if managed else "")
    if job:
        settings["DeskJobDigest"] = hashlib.sha256(job).hexdigest()
    app.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=app.parent) as staging:
        new = Path(staging) / app.name
        build(new, settings, icon)
        with ExitStack() as undo:
            if previous:
                old = Path(staging) / "previous"
                run(REGISTER, "-u", previous)
                undo.callback(run, REGISTER, "-f", previous)
                previous.rename(old)
                undo.callback(old.rename, previous)
            new.rename(app)
            undo.callback(app.rename, new)
            undo.callback(run, REGISTER, "-u", app, optional=True)
            run(REGISTER, "-f", app)
            if (shortcut or old_link) and old_link != link:
                desktop.mkdir(parents=True, exist_ok=True)
                link.symlink_to(app)
                undo.callback(link.unlink)
                if old_link:
                    old_link.unlink()
                    undo.callback(old_link.symlink_to, previous)
            replace_job(domain, label, agent, old_job, job, undo)
            if managed:
                deadline = time.monotonic() + 40
                while time.monotonic() < deadline:
                    status = probe(port, repo)
                    if status in ("ready", "readonly"):
                        break
                    time.sleep(.5)
                else:
                    raise ValueError(f"desk did not start on port {port}; installation rolled back")
            undo.pop_all()
    print(f"Installed {app}" + (f" with {link}" if shortcut or old_link else "") + ". Quit and reopen it to use this version.")
    print("Managed login service." if managed else "Kept the running service.")
    if status == "ready":
        print("Ready for answers.")
    else:
        print("Read only. Check today.answers, Git and the approved branch.")


def service(label: str, root: Path, port: int, home: Path) -> bytes:
    # Isolated Python imports only the installed kit. The wiki is data, never the working directory.
    code = "import sys;sys.path.insert(0,sys.argv.pop(1));from wiki_core.web.desk import main;sys.exit(main())"
    args = [sys.executable, "-IB", "-c", code, str(KIT), "--root", str(root), "--ref", "origin/main", "--port", str(port)]
    return plistlib.dumps(dict(Label=label, ProgramArguments=args, WorkingDirectory="/", RunAtLoad=True, KeepAlive=True,
                               EnvironmentVariables={"HOME": str(home), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"}))
