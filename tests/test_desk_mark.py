"""A local header image never adds a file server or travels with exported data."""

import base64
from pathlib import Path

import pytest

from wiki_core.config import config_from_mapping
from wiki_core.web.desk import DeskServer, desk_mark, export_page

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")


def test_service_shows_a_local_mark_in_browser_and_mac_only(tmp_path: Path):
    mark = "assets/garden/spring.png"
    app = config_from_mapping({"desk_app": {"mark": mark}}).desk_app
    path = tmp_path / mark
    path.parent.mkdir(parents=True)
    path.write_bytes(PNG)
    data = desk_mark(tmp_path, app["mark"])
    assert data == b"data:image/png;base64," + base64.b64encode(PNG)
    with DeskServer(dict, port=0, mark=data) as server:
        path.unlink()
        assert "/" + mark not in server.pages
        for native in (True, False):
            page = server.page("index.html", native=native)
            assert page.count(data) == 2 and b'<img alt=""' in page
            assert mark.encode() not in page
    assert data.decode() not in export_page({})
    assert not desk_mark(tmp_path, mark)


@pytest.mark.parametrize("name", ["/assets/mark.png", "assets/../a.png", "assets/a.svg", "a.png", 3])
def test_mark_is_a_relative_png(name):
    with pytest.raises(ValueError, match="desk_app.mark"):
        config_from_mapping({"desk_app": {"mark": name}})


def test_unsupported_mark_keeps_the_default(tmp_path: Path):
    name = "assets/garden.png"
    path = tmp_path / name
    path.parent.mkdir()
    for content in (b"text", PNG + bytes(32768)):
        path.write_bytes(content)
        assert not desk_mark(tmp_path, name)
    path.unlink()
    (tmp_path / "other.png").write_bytes(PNG)
    path.symlink_to(tmp_path / "other.png")
    assert not desk_mark(tmp_path, name)
