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
from pathlib import Path

from wiki_core import __version__
from wiki_core.config import _load_yaml_mapping, config_from_mapping
from wiki_core.web.desk_connect import probe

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


def applications(home: Path) -> Path:
    import pwd

    system = Path("/Applications")
    if home == Path(pwd.getpwuid(os.getuid()).pw_dir) and os.access(system, os.W_OK):
        return system
    return home / "Applications"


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
    app = checked(applications(home) / f"{name}.app")
    personal = checked(home / "Applications" / app.name)
    if not app.exists() and personal.exists():
        app = personal
    link = checked(home / "Desktop") / app.name
    if app.exists():
        info = plistlib.loads(checked(app / "Contents/Info.plist").read_bytes())
        if info.get("DeskRepo") != repo or info.get("CFBundleIdentifier") != label or app.stat().st_uid != os.getuid():
            raise ValueError(f"another app already uses {app}")
    if agent.exists():
        saved = plistlib.loads(agent.read_bytes())
        if saved.get("Label") != label or saved.get("WorkingDirectory") != "/" or str(root) not in saved.get("ProgramArguments", []):
            raise ValueError(f"another service already uses {agent}")
    linked = link.is_symlink() and link.readlink() == app
    if remove:
        if agent.exists():
            unload(domain, label, agent)
            agent.unlink()
        if linked:
            link.unlink()
        if app.exists():
            run(REGISTER, "-u", app, optional=True)
            shutil.rmtree(app)
        print(f"Removed {app} and its managed service if present. Answers, sessions and other services were kept.")
        return
    if shortcut and not linked and (link.is_symlink() or link.exists()):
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
    managed = agent.exists() or status == "down"
    if managed:
        checked(home / ".local/state/wiki-desk" / repo)
    job = service(label, root, port, home) if managed else b""
    settings = dict(DeskJobDigest=hashlib.sha256(job).hexdigest(), CFBundleName=name, CFBundleDisplayName=name, CFBundleExecutable="Desk", CFBundlePackageType="APPL",
                    CFBundleIdentifier=label, CFBundleVersion=__version__, CFBundleShortVersionString=__version__,
                    CFBundleLocalizations=[config.language], CFBundleDevelopmentRegion=config.language,
                    LSMultipleInstancesProhibited=True,
                    NSAppleEventsUsageDescription="Open links in your browser.", CFBundleIconFile="Desk", NSHighResolutionCapable=True,
                    NSAppTransportSecurity={"NSAllowsLocalNetworking": True}, DeskPort=port, DeskRepo=repo,
                    DeskPython=sys.executable, DeskLanguage=config.language, DeskAgent=label if managed else "")
    app.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=app.parent) as staging:
        new = Path(staging) / app.name
        build(new, settings, icon)
        if managed:
            start(domain, label, agent, job)
        old = Path(staging) / "previous"
        if app.exists():
            app.rename(old)
        try:
            new.rename(app)
            run(REGISTER, "-f", app)
        except BaseException:
            if app.exists():
                app.rename(new)
            if old.exists():
                old.rename(app)
            raise
    if shortcut and not linked:
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(app)
    print(f"Installed {app}" + (f" with {link}" if shortcut else "") + ". Quit and reopen it to use this version.")
    print("Managed login service." if managed else "Kept the running service.")
    deadline = time.monotonic() + 40
    while managed and time.monotonic() < deadline:
        status = probe(port, repo)
        if status in ("ready", "readonly"):
            break
        time.sleep(.5)
    if status == "ready":
        print("Ready for answers.")
    elif status == "readonly":
        print("Read only. Check today.answers, Git and the approved branch.")
    else:
        raise ValueError(f"installed, but the desk is not ready on port {port}; check the service")


def unload(domain: str, label: str, agent: Path) -> None:
    if run("/bin/launchctl", "print", f"{domain}/{label}", optional=True):
        run("/bin/launchctl", "bootout", domain, agent)


def service(label: str, root: Path, port: int, home: Path) -> bytes:
    # Isolated Python imports only the installed kit. The wiki is data, never the working directory.
    code = "import sys;sys.path.insert(0,sys.argv.pop(1));from wiki_core.web.desk import main;sys.exit(main())"
    args = [sys.executable, "-IB", "-c", code, str(KIT), "--root", str(root), "--ref", "origin/main", "--port", str(port)]
    return plistlib.dumps(dict(Label=label, ProgramArguments=args, WorkingDirectory="/", RunAtLoad=True, KeepAlive=True,
                               EnvironmentVariables={"HOME": str(home), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"}))


def start(domain: str, label: str, agent: Path, data: bytes) -> None:
    agent.parent.mkdir(parents=True, exist_ok=True)
    if agent.exists() and agent.read_bytes() == data and run("/bin/launchctl", "kickstart", f"{domain}/{label}", optional=True):
        return
    previous = agent.read_bytes() if agent.exists() else None
    if previous:
        unload(domain, label, agent)
    with tempfile.NamedTemporaryFile(dir=agent.parent, delete=False) as file:
        file.write(data)
    os.replace(file.name, agent)
    try:
        run("/bin/launchctl", "bootstrap", domain, agent)
    except BaseException:
        agent.unlink()
        if previous:
            with agent.open("xb") as file:
                file.write(previous)
            run("/bin/launchctl", "bootstrap", domain, agent, optional=True)
        raise
