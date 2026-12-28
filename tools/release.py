"""Check the kit's main push before creating its tag and GitHub release."""

import argparse
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "kimlage/wiki-viva-kit"


def run(*args: str, body: str | None = None) -> str:
    return subprocess.run(args, cwd=ROOT, input=body, text=True, stdout=subprocess.PIPE, check=True).stdout


def release(tag: str, *, publish: bool = False) -> None:
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise SystemExit("Expected a release tag such as v1.2.3.")
    sha = run("git", "rev-parse", "--verify", "HEAD").strip()
    version = run("git", "show", f"{sha}:wiki_core/__init__.py")
    notes = run("git", "show", f"{sha}:docs/references/releases/wiki-viva-{tag}.md")
    if f'__version__ = "{tag[1:]}"' not in version.splitlines() or "## Upgrading" not in notes.splitlines():
        raise SystemExit("Check the kit version and the Upgrading section at HEAD.")

    # A successful PR run, or a run for a different push, cannot certify this commit.
    endpoint = f"repos/{REPO}/actions/workflows/wiki.yml/runs?branch=main&event=push&head_sha={sha}&per_page=1"
    runs = json.loads(run("gh", "api", endpoint))["workflow_runs"]
    expected = dict(head_sha=sha, head_branch="main", event="push", status="completed", conclusion="success")
    if not runs or any(runs[0].get(key) != value for key, value in expected.items()):
        raise SystemExit(f"No successful main push check for {sha}. Nothing was published.")
    print(f"{tag} at {sha} passed the main push check.")
    if publish:
        # Creating the ref refuses an existing tag. Never let a release reuse one pointing elsewhere.
        run("gh", "api", "--method", "POST", f"repos/{REPO}/git/refs", "-f", f"ref=refs/tags/{tag}", "-f", f"sha={sha}")
        print(run("gh", "release", "create", tag, "--repo", REPO, "--verify-tag", "--title", f"Wiki Viva {tag}",
                  "--notes-file", "-", body=notes).strip())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("--publish", action="store_true", help="create the tag and release after the check")
    args = parser.parse_args()
    release(args.tag, publish=args.publish)
