"""Install the Mac window. Only the window starts a desk."""

from __future__ import annotations

import os
import plistlib
import re
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path
from xml.parsers.expat import ExpatError

from wiki_core import __version__
from wiki_core.config import _load_yaml_mapping, config_from_mapping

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


def find(folder: Path, label: str, repo: str) -> Path | None:
    found = None
    for app in checked(folder).glob("*.app"):
        try:
            path = checked(app / "Contents/Info.plist")
            info = plistlib.loads(path.read_bytes()) if path.is_file() else None
        except (OSError, ValueError, plistlib.InvalidFileException, ExpatError):
            continue
        if isinstance(info, dict) and info.get("CFBundleIdentifier") == label:
            if found or info.get("DeskRepo") != repo or app.stat().st_uid != os.getuid():
                raise ValueError(f"conflicting installation at {app}")
            found = app
    return found


def validate_stage(stage: Path, label: str) -> tuple[str, str]:
    """Refuse the whole operation before moving or deleting any unrecognized content."""
    marker = stage / ".owner"
    receipt = marker.read_bytes().splitlines() if not marker.is_symlink() and marker.is_file() else []
    if stage.stat().st_uid != os.getuid() or len(receipt) != 3 or receipt[0] != label.encode():
        raise ValueError(f"unrecognized installation folder: {stage}")
    bundle = {"Info.plist", "MacOS/Desk", "_CodeSignature/CodeResources",
              *(f"Resources/{name}" for name in ("browser.js", "connect.py", "state.py", "Desk.icns"))}
    files = {stage / ".owner", stage / "linked"}
    old, new = map(os.fsdecode, receipt[1:])
    for name in (old, new):
        if name and (Path(name).name != name or not name.endswith(".app")):
            raise ValueError(f"invalid installation marker: {marker}")
    if old:
        files.update(stage / d / "Contents" / f for d in (old, "discard") for f in bundle)
    if new:
        files.update(stage / "build" / new / "Contents" / f for f in bundle)
        files.update(stage / "build/Desk.iconset" / f"icon_{size}x{size}{scale}.png"
                     for size in (16, 32, 128, 256, 512) for scale in ("", "@2x"))
    folders = {folder for file in files for folder in file.parents}
    for path in stage.rglob("*"):
        if path.is_symlink() or not (path in folders and path.is_dir() or path in files and path.is_file()):
            raise ValueError(f"unrecognized installation file: {path}")
    return old, new


def discard_unused(stage: Path) -> bool:
    """An interruption before the marker is written, or after it is deleted, leaves nothing to restore."""
    marker = stage / ".owner"
    if stage.stat().st_uid != os.getuid() or any(path != marker for path in stage.iterdir()):
        return False
    if marker.is_symlink() or marker.exists():
        if marker.is_symlink() or not marker.is_file() or marker.stat().st_size:
            return False
        marker.unlink()
    stage.rmdir()
    return True


def cleanup(stage: Path, label: str) -> None:
    validate_stage(stage, label)
    try:
        # Leave the marker until the last bundle is gone, including on a partial removal.
        for path in stage.iterdir():
            if path.name != ".owner":
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink()
        (stage / ".owner").unlink()
        stage.rmdir()
    except OSError as error:
        raise ValueError(f"could not finish cleanup; files remain in {stage}") from error


def same_entry(one: Path, other: Path) -> bool:
    """Whether the two names are of one file, as when only upper or lower case changes on the usual Mac disk."""
    try:
        return os.path.samestat(one.lstat(), other.lstat())
    except FileNotFoundError:
        return False


def check_link_target(desktop: Path, app: Path, previous: Path | None = None) -> None:
    """Only a shortcut to this exact path can already be there, also one that an interruption left.

    When the new name changes only upper or lower case, the one of the previous app is in its place.
    """
    try:
        link = checked(desktop) / app.name
        mode = link.lstat().st_mode
        if stat.S_ISLNK(mode):
            target = desktop / link.readlink()
            if target == app or previous and target == previous and same_entry(link, desktop / previous.name):
                return
    except FileNotFoundError:
        return
    except PermissionError:
        raise ValueError("macOS denied access to the Desktop folder.") from None
    raise ValueError(f"the shortcut would replace {link}")


def check_shortcuts(desktop: Path, previous: Path | None, app: Path | None, shortcut: bool) -> bool:
    """Check access and collisions before staging anything. glob() hides permission errors."""
    linked = False
    try:
        try:
            entries = list(checked(desktop).iterdir())
        except FileNotFoundError:
            return False
        if previous:
            for link in entries:
                try:
                    points_here = stat.S_ISLNK(link.lstat().st_mode) and desktop / link.readlink() == previous
                except FileNotFoundError:
                    continue
                if points_here:
                    if same_entry(link, desktop / previous.name):
                        linked = True
                    elif previous != app:
                        print(f"Another shortcut points to {previous}: {link}", file=sys.stderr)
    except PermissionError:
        raise ValueError("macOS denied access to the Desktop folder.") from None
    if app and (linked or shortcut):
        check_link_target(desktop, app, previous)
    return linked


def recover(folder: Path, label: str, repo: str, desktop: Path) -> Path | None:
    """Only a whole bundle in the top of the staging directory is restorable."""
    app = find(folder, label, repo)
    stage = checked(folder / f".{label}.install")
    if stage.exists() and not discard_unused(stage):
        old_name, new_name = validate_stage(stage, label)
        old = find(stage, label, repo)
        if old:
            previous = folder / old.name
            linked = old_name != new_name and (stage / "linked").exists()
            if linked:
                check_link_target(desktop, app or previous, previous)
            if not app:
                if checked(previous).exists():
                    raise ValueError(f"cannot restore {old}; {previous} is occupied")
                app = old.rename(previous)
            run(REGISTER, "-f", app)
            if linked:
                move_link(desktop, previous, app)
        cleanup(stage, label)
    return app


def move_link(desktop: Path, previous: Path | None, app: Path | None) -> None:
    if app:
        desktop.mkdir(parents=True, exist_ok=True)
        link = desktop / app.name
        target = desktop / link.readlink() if link.is_symlink() else None
        if target != app:
            if previous and target == previous and same_entry(link, desktop / previous.name):  # only upper or lower case changes
                link.unlink()
            link.symlink_to(app)
    if previous and previous != app:
        link = desktop / previous.name
        if link.is_symlink() and (desktop / link.readlink()) == previous:
            link.unlink()


def renew_link(desktop: Path, app: Path) -> None:
    """Make the shortcut again. Finder keeps the icon that it first drew for it, also after the app gets another one."""
    check_link_target(desktop, app)
    link = desktop / app.name
    link.unlink()
    try:
        time.sleep(2)  # Finder takes a shortcut that is back at once for the same one
    finally:
        link.symlink_to(app)


def icon_of(app: Path) -> bytes:
    icon = app / "Contents/Resources/Desk.icns"
    return icon.read_bytes() if icon.is_file() else b""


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
    desktop = home / "Desktop"
    folders = application_folders(home)
    existing = [app for folder in folders if (app := recover(folder, label, repo, desktop))]
    if len(existing) > 1:
        raise ValueError(f"multiple installations: {existing}")
    previous = next(iter(existing), None)
    if remove and not previous:
        print("No installed app for this wiki.")
        return
    folder = previous.parent if previous else folders[0]
    app = None if remove else checked(folder / f"{name}.app")
    if app and app.exists() and not (previous and same_entry(app, previous)):
        raise ValueError(f"another app already uses {app}")
    linked = False
    if shortcut or (previous and previous != app):
        linked = check_shortcuts(desktop, previous, app, shortcut)
    move_shortcut = linked and previous != app
    updated, icon = app is not None and app == previous, icon_of(previous) if previous else b""
    stage = folder / f".{label}.install"
    stage.mkdir(mode=0o700, parents=True)
    (stage / ".owner").write_text(f"{label}\n{previous.name if previous else ''}\n{app.name if app else ''}\n", encoding="utf-8")
    try:
        if app:
            new = stage / "build" / app.name
            prepare(new, config, root, port, label)
        if previous:
            if move_shortcut:
                (stage / "linked").touch()
            previous.rename(stage / previous.name)
            run(REGISTER, "-u", previous, optional=True)
        if app:
            new.rename(app)
            try:
                run(REGISTER, "-f", app)
                if shortcut and not linked:
                    move_link(desktop, None, app)
            except BaseException:
                run(REGISTER, "-u", app, optional=True)
                app.rename(new)
                raise
        # Once registered, recover a partially moved shortcut with the new bundle in place.
        if move_shortcut:
            move_link(desktop, previous, app)
        if previous:
            (stage / previous.name).rename(stage / "discard")
    except BaseException:
        recover(folder, label, repo, desktop)
        raise
    cleanup(stage, label)
    print(f"Installed {app}. Quit and reopen it to use this version." if app else f"Removed {previous}. Answers and sessions were kept.")
    if updated and linked:
        renew_link(desktop, app)
    elif updated and not shortcut and icon != icon_of(app):  # the Desktop folder was not read
        print("The icon is new. If the shortcut on the desktop shows the old one, install again with --shortcut.")


def prepare(app: Path, config, root: Path, port: int, label: str) -> None:
    name = config.desk_app["name"]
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
    settings = dict(CFBundleName=name, CFBundleDisplayName=name, CFBundleExecutable="Desk", CFBundlePackageType="APPL",
                    CFBundleIdentifier=label, CFBundleVersion=__version__, CFBundleShortVersionString=__version__,
                    CFBundleLocalizations=[config.language], CFBundleDevelopmentRegion=config.language,
                    LSMultipleInstancesProhibited=True,
                    NSAppleEventsUsageDescription="Open links in your browser.", CFBundleIconFile="Desk", NSHighResolutionCapable=True,
                    NSAppTransportSecurity={"NSAllowsLocalNetworking": True}, DeskPort=port, DeskRepo=config.repo_id,
                    DeskPython=sys.executable, DeskLanguage=config.language, DeskKit=str(KIT), DeskRoot=str(root))
    build(app, settings, icon)
