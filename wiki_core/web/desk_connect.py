"""Private command of the signed app. Never print an address, key or exception."""

import http.client
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import time


def probe(port, repo):
    server = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        server.request("GET", "/answers.json")
        reply = server.getresponse()
        if reply.status == 404:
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


if __name__ == "__main__":
    resources = Path(__file__).resolve().parent
    info = plistlib.loads((resources.parent / "Info.plist").read_bytes())
    repo, port = info["DeskRepo"], info["DeskPort"]
    status = probe(port, repo)
    if sys.argv[1] == "probe":
        if status == "down" and info.get("DeskAgent"):
            subprocess.run(["/bin/launchctl", "kickstart", f"gui/{os.getuid()}/{info['DeskAgent']}"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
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
