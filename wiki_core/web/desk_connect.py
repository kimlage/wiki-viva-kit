"""Private command of the signed app. Never print an address, key or exception."""

import hashlib
import http.client
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import time


def probe(port: int, repo: str) -> str:
    server = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        server.request("GET", "/answers.json")
        reply = server.getresponse()
        if reply.status == 404:
            if identity := reply.getheader("X-Desk-Repo"):
                return "readonly" if identity == repo else "unknown"
            # Older services only identify themselves in the list.
            reply.read()
            server.request("GET", "/today.json")
            reply = server.getresponse()
            today = json.loads(reply.read())
            if reply.status == 200 and today.get("schema_version") == "wiki_today.v1" and today.get("repo_id") == repo:
                return "readonly"
        elif reply.status == 200:
            status = json.loads(reply.read())
            if status.get("schema_version") == "wiki_desk_answers.v1" and status.get("repo_id") == repo:
                return "readonly" if status["read_only"] else "ready"
    except ConnectionRefusedError:
        return "down"
    except (OSError, http.client.HTTPException, ValueError, KeyError, AttributeError):
        pass
    return "unknown"


def restart(info: dict) -> None:
    """Only bootstrap the exact job installed alongside this signed bundle."""
    label = info["DeskAgent"]
    domain = f"gui/{os.getuid()}"
    agent = Path.home() / "Library/LaunchAgents" / f"{label}.plist"
    if any(part.is_symlink() for part in (agent, *agent.parents)) or not agent.is_file():
        return
    if hashlib.sha256(agent.read_bytes()).hexdigest() != info["DeskJobDigest"]:
        return

    def launch(*args: str) -> int:
        return subprocess.run(["/bin/launchctl", *args], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=5).returncode

    if launch("kickstart", f"{domain}/{label}"):
        launch("bootstrap", domain, str(agent))


if __name__ == "__main__":
    resources = Path(__file__).resolve().parent
    info = plistlib.loads((resources.parent / "Info.plist").read_bytes())
    repo, port = info["DeskRepo"], info["DeskPort"]
    status = probe(port, repo)
    if sys.argv[1] == "probe":
        if status == "down" and info.get("DeskAgent"):
            restart(info)
            for _ in range(20):
                time.sleep(.25)
                status = probe(port, repo)
                if status != "down":
                    break
        print(status)
    elif sys.argv[1] == "code" and status == "ready" and not sys.stdout.isatty():
        sys.path.insert(0, str(resources))
        from state import Sessions, private_folder, state_folder

        print(Sessions(private_folder(state_folder(repo))).new_code())
