"""Ordinary requests must survive an upgrade from 9.6.0 without another reading."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.test_local_result_cache import result_for

KIT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("pin,expected", [
    (None, "32a9c549d4476a00f787d8ea01136b0c06b19db291e32a1c17575c51a0a73ef8"),
    ("v6", "7106234e3b7824d656478822cce15464b04b82ebbf2ae94be40222ca80bca33c"),
])
def test_record_and_repeat_a_previous_folder_request(tmp_path, pin, expected):
    """IDs captured with the released kit and these exact synthetic inputs."""
    root = tmp_path.resolve()
    folder = root / "memories/garden"
    folder.mkdir(parents=True)
    (root / "memories/system/ingestion/events").mkdir(parents=True)
    config = "repo_id: synthetic\ncontexts: garden\n"
    if pin:
        config += f"llm:\n  prompt_versions:\n    context_deep_read: {pin}\n"
    (root / "wiki.config.yaml").write_text(config, encoding="utf-8")
    (root / "AGENTS.md").write_bytes(b"Synthetic instructions.\n")
    (folder / "AGENTS.md").write_bytes(b"Garden instructions.\n")
    (folder / "index.md").write_bytes(b"# Garden\n")
    (folder / "beds.md").write_bytes(b"## Beds\nSynthetic observations.\n")
    selection = ["--source", "memories/garden/beds.md", "--folder", "memories/garden", "--context", "garden"]

    def command(name, *args):
        output = subprocess.run([sys.executable, str(KIT / "wiki_launcher.py"), "--root", str(root),
                                 name.replace("_", "-"), *args], env={**os.environ, "WIKI_KIT": str(KIT)},
                                cwd=root, capture_output=True, text=True)
        assert output.returncode == 0, (output.stdout, output.stderr)
        return output.stdout

    def prepare():
        return root / json.loads(command("ingest", *selection, "--no-score"))["request_path"]

    path = prepare()
    original = path.read_bytes()
    request = json.loads(original)
    assert request["folder_request_id"] == expected
    results = [result_for(request, row) for row in request["chunks"]]
    (root / "result.json").write_text(json.dumps(results), encoding="utf-8")
    command("llm_context_pass", *selection, "--record-result", "result.json", "--request", str(path))
    event = root / command("consolidate", "--source", request["source_id"], "--request", str(path),
                           "--emit-event", "--source-ref", "source-almanac", "--context", "garden").strip()
    event.write_text(event.read_text().replace("consolidated_into: []", "consolidated_into: [memories/garden/beds.md]"))
    command("consolidate", "--check")
    assert prepare() == path
    assert path.read_bytes() == original
    command("llm_context_pass", *selection, "--check")
    command("consolidate", "--check")
