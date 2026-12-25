"""The local Google Workspace helper, when it is missing or when it is not complete."""

from __future__ import annotations

import importlib
import sys

import pytest

from test_drive_links import _FakeDrive, _install_fake_google, _publisher


def test_the_missing_helper_is_not_taken_for_a_missing_library(tmp_path, monkeypatch):
    pub, artifact = _publisher(tmp_path, monkeypatch)
    _install_fake_google(monkeypatch, _FakeDrive())
    for name in "common", "common.google_clients":
        monkeypatch.delitem(sys.modules, name)
    helper = tmp_path / "helper"
    monkeypatch.setenv("GOOGLE_WORKSPACE_SCRIPTS", str(helper))
    with pytest.raises(RuntimeError, match="helper is not in .*; GOOGLE_WORKSPACE_SCRIPTS names its folder"):
        pub.publish([artifact], "synthetic-folder")
    # A library that the helper itself needs keeps its name, which says what to install.
    (helper / "common").mkdir(parents=True)
    (helper / "common/google_clients.py").write_text("import synthetic_library\n", encoding="utf-8")
    importlib.invalidate_caches()  # Python remembers that the folder did not exist.
    with pytest.raises(ModuleNotFoundError) as missing:
        pub.publish([artifact], "synthetic-folder")
    assert missing.value.name == "synthetic_library"
