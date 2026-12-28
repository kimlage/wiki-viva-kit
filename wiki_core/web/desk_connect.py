"""Private command of the signed app. Never print an address, key or exception."""

import http.client
import json
from pathlib import Path
import plistlib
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


if __name__ == "__main__":
    resources = Path(__file__).resolve().parent
    info = plistlib.loads((resources.parent / "Info.plist").read_bytes())
    repo, port = info["DeskRepo"], info["DeskPort"]
    action = sys.argv[1]
    if action == "serve":
        import os
        import signal
        import threading

        # The window is the only writer. EOF also covers an abrupt exit.
        def watch_window():
            os.read(0, 1)
            os.kill(os.getpid(), signal.SIGTERM)

        threading.Thread(target=watch_window, daemon=True).start()
        sys.path.insert(0, info["DeskKit"])
        from wiki_core.web.desk import main
        from wiki_core.web.desk_clone import approved_ref

        root = Path(info["DeskRoot"])
        args = ["--port", str(port)]
        if ref := approved_ref(root):
            args.extend(["--ref", ref])
        raise SystemExit(main(args, root=root))
    status = probe(port, repo)
    if action == "wait":
        for _ in range(80):
            if status != "down":
                break
            time.sleep(.25)
            status = probe(port, repo)
    if action in ("probe", "wait"):
        print(status)
    elif action == "code" and status == "ready" and not sys.stdout.isatty():
        sys.path.insert(0, str(resources))
        from state import Sessions, private_folder, state_folder

        print(Sessions(private_folder(state_folder(repo))).new_code())
