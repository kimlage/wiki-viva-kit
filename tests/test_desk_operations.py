"""Resolve is explicit, scoped to an approved context and independent of the execution adapter."""

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from test_desk import _serving
from test_desk_answers import PAGE, LIST, first_place, place  # noqa: F401
from test_desk_service import send
from wiki_core.web.desk_answers import Refused
from wiki_core.web.desk_operations import Operations
from wiki_core.work import wiki_work
from wiki_core.work_service import WorkService


CONFIG = """
work:
  proposals: off
  executors: [t3-code]
  agent_projects: [studio, spare]
  projects:
    - {id: house, name: House, items: [paid-plan, kitchen-colour], contexts: [home]}
    - {id: art, name: Art, contexts: [art]}
"""


class Recorder:
    def __init__(self):
        self.projects_here = [{"id": name, "name": name.title(), "binding": "desk-a"} for name in ("studio", "excluded")]
        self.calls = []
        self.receipts = {}
        self.base = ("folder", "")

    def projects(self):
        return self.projects_here

    def receipt(self, key):
        return self.receipts.get(key)

    def workspace(self, project_id, binding):
        return self.base

    def start(self, *, key, project_id, prompt, expected_binding, expected_workspace):
        assert expected_workspace == self.base
        self.calls.append((project_id, prompt, expected_binding))
        self.receipts[key] = {"state": "started", "link": "local://example"}
        return self.receipts[key]


@pytest.fixture
def desk(place):
    place.push({
        "wiki.config.yaml": place.config() + CONFIG,
        "AGENTS.md": "# House rules\n",
        "memories/home/index.md": "---\ncontext: home\npage_type: context_hub\npage_id: hub-home\n---\n",
        "memories/home/skills.md": "# Skills\n- **Forecast**\n- **Builder**\n",
        "memories/home/rules.md": "# Rules\n## Check soil first\n",
        "memories/home/processes.md": "# Processes\n## Annual inspection\n",
        "memories/art/index.md": "---\ncontext: art\npage_type: context_hub\npage_id: hub-art\n---\n",
        "memories/art/rules.md": "# Rules\n## Unrelated advice\n",
    })
    with place.desk() as answers:
        answers._download()
        reader = wiki_work(place.root, today=answers.read, reader=WorkService)
        destination = Recorder()
        ops = Operations(reader, answers, "example", {"t3-code": ("Example adapter", destination)})
        req = {"project_id": "house", "ref": {"kind": "item", "id": "paid-plan"}}
        yield SimpleNamespace(ops=ops, dest=destination, answers=answers, req=req, place=place)


def inspect(desk):
    return desk.ops.request(dict(desk.req, op="inspect"))


def settings(desk, **changes):
    view = inspect(desk)
    context, = view["contexts"]
    target, = view["destinations"]
    policy = {**context["policy"], "enabled": True, "target": target["id"], **changes}
    return dict(desk.req, op="configure", context_id=context["id"], version=view["version"], policy=policy)


def prepare(desk, note="Prefer a reversible change", **changes):
    configured = desk.ops.request(settings(desk, **changes))
    preview = dict(desk.req, op="preview", version=configured["version"], context_id=configured["suggested"], note=note)
    reviewed = desk.ops.request(preview)
    return reviewed, dict(preview, op="start", ticket=reviewed["ticket"])


def test_read_only_by_default_and_local_scope(desk):
    view = inspect(desk)
    assert view["name"] == "House" and view["suggested"] == "home" and not view["receipt"]
    context, = view["contexts"]
    assert not context["policy"]["enabled"] and not context["policy"]["target"]
    assert [target["name"] for target in view["destinations"]] == ["Studio"]
    assert "excluded" not in str(view) and "Unrelated" not in str(view)
    assert "Forecast" in str(context["tools"]) and "Check soil" in str(context["rules"])
    assert not desk.ops.folder.exists()
    with pytest.raises(Refused, match="not enabled"):
        desk.ops.request(dict(desk.req, op="preview", version=view["version"], context_id="home", note=""))


def test_inspect_and_preview_include_ancestor_guides_without_their_contents(desk):
    desk.place.push({"memories/AGENTS.md": "Private operating instructions",
                     "memories/rules.md": "## Opening hours\n",
                     "memories/processes.md": "## Unrelated process\n"})
    desk.answers._download()
    view = inspect(desk)
    paths = {r["path"] for r in view["contexts"][0]["rules"]}
    assert {"AGENTS.md", "memories/AGENTS.md", "memories/rules.md", "memories/home/rules.md"} <= paths
    prompt = prepare(desk)[0]["prompt"]
    assert "(AGENTS.md)" in prompt and "(memories/AGENTS.md)" in prompt and "Opening hours" in prompt
    assert "House rules" not in prompt and "Private operating instructions" not in prompt and "Unrelated process" not in prompt
    assert not desk.dest.calls


@pytest.mark.parametrize(("mode", "words"), [("folder", "original files"), ("local", "local commit"), ("origin", "default branch")])
def test_workspace_is_reviewed_and_the_exact_commit_is_bound(desk, mode, words):
    desk.dest.base = mode, "" if mode == "folder" else "a" * 40
    preview, start = prepare(desk)
    assert words in preview["prompt"] and "original wiki page" in preview["prompt"]
    desk.dest.base = ("local" if mode == "folder" else mode), "b" * 40
    with pytest.raises(Refused) as caught:
        desk.ops.request(start)
    assert caught.value.code == "changed" and not desk.dest.calls


def test_an_inspect_is_not_an_execution_and_only_one_review_can_start(desk):
    tool = next(r["id"] for r in inspect(desk)["contexts"][0]["tools"] if r["title"] == "Forecast")
    preview, start = prepare(desk, details=True, tools=[tool], guidance="Keep the original folder")
    prompt = preview["prompt"]
    assert "Keep the paid plan?" in prompt and "Keep the original folder" in prompt
    assert "Forecast" in prompt and "Builder" not in prompt
    assert "memories/home/rules.md" in prompt and "memories/home/index.md" not in prompt
    assert preview["provider_name"] == "Example adapter" and preview["target_name"] == "Studio"
    assert not desk.dest.calls
    stored, = desk.ops.folder.glob("*.json")
    assert stored.stat().st_mode & 0o777 == 0o600
    assert "paid-plan" not in stored.read_text() and "Prefer a reversible change" not in stored.read_text()
    assert inspect(desk)["contexts"][0]["policy"]["tools"] == [tool]

    def run(_):
        try:
            return desk.ops.request(start)["receipt"]["state"]
        except Refused as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(run, [1, 2])) == ["started", "uncertain"]
    assert desk.dest.calls == [("studio", prompt, "desk-a")]
    assert inspect(desk)["receipt"]["state"] == "started"
    assert not desk.dest.receipt("paid-plan")


def test_sources_details_and_tools_are_opt_in(desk):
    result, _ = prepare(desk)
    assert "paid-plan" in result["prompt"] and "Keep the paid plan?" not in result["prompt"]
    assert "Forecast" not in result["prompt"] and "memories/home/index.md" not in result["prompt"]
    result, _ = prepare(desk, sources=True)
    assert "memories/home/index.md" in result["prompt"]


@pytest.mark.parametrize("field,value", [
    ("tools", ["not-a-tool"]), ("details", 1), ("sources", "yes"), ("target", "excluded"),
    ("enabled", 1), ("guidance", "132495"), ("guidance", "q" * 801), ("extra", True),
])
def test_reject_bad_policy_or_implicit_access(desk, field, value):
    with pytest.raises(Refused):
        desk.ops.request(settings(desk, **{field: value}))
    assert not desk.ops.folder.exists() and not desk.dest.calls


@pytest.mark.parametrize("change", ["moved", "wiki", "note", "tools", "project", "ticket", "other", "revoked", "command"])
def test_recheck_after_review(desk, change):
    _, request = prepare(desk)
    if change == "moved":
        desk.dest.projects_here[0]["binding"] = "desk-b"
    if change == "wiki":
        desk.place.push({LIST: PAGE.replace("Keep the paid plan", "Change the plan")})
        desk.answers._download()
    if change == "note":
        request["note"] = "Something else"
    if change == "tools":
        desk.ops.request(settings(desk, details=True))
    if change == "project":
        request["project_id"] = "art"
    if change == "ticket":
        request["ticket"] = "another-review"
    if change == "other":
        request["ref"] = {"kind": "item", "id": "kitchen-colour"}
    if change == "revoked":
        desk.ops.request(settings(desk, enabled=False))
    if change == "command":
        request["command"] = "unexpected"
    with pytest.raises(Refused):
        desk.ops.request(request)
    assert not desk.dest.calls


def test_rule_changes_are_proposals_and_do_not_edit_the_wiki(desk):
    desk.req["ref"] = None
    before = desk.place.head()
    with pytest.raises(Refused):
        prepare(desk, note=" ")
    review, send_it = prepare(desk, note="Add an inspection before planting")
    assert "proposed rule change" in review["prompt"]
    assert "paid-plan" not in review["prompt"]
    assert desk.ops.request(send_it)["receipt"]["state"] == "started"
    assert desk.place.head() == before


def test_an_unassigned_item_does_not_inherit_the_project_destination(desk):
    prepare(desk)
    desk.req = {"project_id": "~", "ref": {"kind": "item", "id": "old-lamp"}}
    context, = inspect(desk)["contexts"]
    assert not context["policy"]["enabled"] and context["path"] == "."
    assert "home/rules" not in str(context)


def test_operation_route_requires_an_owner_and_same_origin(desk):
    with _serving(desk.answers.read, answers=desk.answers, repo_id="example", operations=desk.ops) as server:
        port = server.server_port
        page = send(port, "/").body
        assert b"operations.css" in page and page.index(b"operations.js") < page.index(b"desk.js")
        data = dict(desk.req, op="inspect")
        assert send(port, "/operations").status == 404
        assert send(port, "/operations", data).status == 401
        code = desk.answers.sessions.new_code()
        auth = dict(X_Desk_Session=desk.answers.sessions.enter(code))
        assert send(port, "/operations", data, Origin="https://example.org", **auth).status == 403
        assert send(port, "/operations", data, **auth).body["name"] == "House"
    with _serving(dict, operations=desk.ops) as server:
        assert b"operations.js" not in send(server.server_port, "/").body
        assert send(server.server_port, "/operations", {}).status == 405
    assert not desk.dest.calls


@pytest.mark.parametrize("language,expected", [("pt", "Etapa privada"), ("es", "Paso privado"), ("en", "Private step")])
def test_prepare_without_sharing_the_secret_request(language, expected):
    from wiki_core.web.desk_operations import _brief, _defaults

    policy = {**_defaults(), "details": True}
    ctx = dict(name="Garden", path="garden", policy=policy, rules=[], tools=[], processes=[], sources=[])
    item = dict(question="What is the password?", title="Access", why="Do not share this detail")
    result = _brief(language, "example", "abc123", "studio", "Studio", {"kind": "item", "id": "help"}, item, ctx, "")
    assert expected in result and "Do not share" not in result and "password" not in result


def test_explicit_action_context_cannot_borrow_the_policy_of_an_item_selector(desk):
    prepare(desk)
    from test_desk_answers import ACTION
    desk.place.push({
        "wiki.config.yaml": desk.place.config() + CONFIG.replace("paid-plan, kitchen-colour", "paid-plan, kitchen-colour, action-permit"),
        "memories/home/actions/permit.md": ACTION.replace("context: home", "context: art").replace("waiting_human", "in_progress"),
    })
    desk.answers._download()
    desk.req["ref"] = {"kind": "action", "id": "action-permit"}
    view = inspect(desk)
    assert view["contexts"] == [] and not view["suggested"]
    with pytest.raises(Refused):
        desk.ops.request(dict(desk.req, op="preview", version=view["version"], context_id="home", note=""))
    assert not desk.dest.calls


def test_same_agent_words_and_time_do_not_redirect_a_review_to_a_later_message():
    from wiki_core.web.desk_operations import _item

    request = {"kind": "agent", "id": "garden", "question": "Pick the seeds", "since": "2026-03-18T12:00:00Z"}
    row = {"project_id": "plants", "project": "garden", "question": request["question"], "since": request["since"],
           "event": "b" * 64}
    day = {"agents": {"state": "ok"}, "needs_you": [row]}
    assert _item(day, dict(request, event=row["event"]), "plants") == row
    for other in (request, dict(request, event="a" * 64), dict(request, event=None)):
        with pytest.raises(Refused):
            _item(day, other, "plants")


@pytest.mark.parametrize("state", ["started", "uncertain"])
def test_legacy_agent_receipt_blocks_preview_and_reviewed_start(desk, monkeypatch, state):
    from wiki_core.web.desk_operations import _digest

    legacy = {"kind": "agent", "id": "garden", "question": "Pick the seeds", "since": "2026-03-18T12:00:00Z"}
    row = dict(project_id="house", project="garden", question=legacy["question"], since=legacy["since"], event="b" * 64)
    day = dict(desk.answers.read(), agents={"state": "ok"}, needs_you=[row])
    monkeypatch.setattr(desk.ops.service, "desk_day", lambda *, fresh: (day, {}))
    desk.req["ref"] = dict(legacy, event=row["event"])
    _, start = prepare(desk)
    desk.dest.receipts[_digest("example", legacy, None)] = {"state": state}
    preview = dict(start, op="preview")
    del preview["ticket"]
    for request in (preview, start):
        with pytest.raises(Refused) as caught:
            desk.ops.request(request)
        assert caught.value.code == "uncertain"
    assert inspect(desk)["receipt"] == {"state": state}
    assert not desk.dest.calls


def test_minimal_agent_request_omits_the_question_and_private_fields():
    from wiki_core.web.desk_operations import _brief, _defaults

    context = dict(name="Garden", path="garden", policy=_defaults(), rules=[], tools=[], processes=[], sources=[])
    ref = {"kind": "agent", "id": "garden"}
    data = {"question": "What should we do about flowers?", "why": "Private notes from an agent"}
    def brief():
        return _brief("en", "example", "abc123", "plants", "Plants", ref, data, context, "")
    assert "flowers" not in brief() and "Private notes" not in brief()
    context["policy"]["details"] = True
    assert "flowers" in brief() and "Private notes" in brief()
    data.update(owner_only=True)
    assert "Private step" in brief() and "flowers" not in brief() and "Private notes" not in brief()
    data.update(owner_only=False, why="password: 123456")
    assert "123456" not in brief() and "[…]" in brief()
    for text in ("132495", "I need you to: 132495", "132-495"):
        data.update(question=text)
        assert "Private step" in brief() and "132" not in brief()


@pytest.mark.parametrize("kind, form", [
    ("secret_request", {"label": "Check `paid-plan`"}),
    ("secret_request", {"label": "Keep the paid plan?"}),
    ("approval_request", {"reason": "Changes to `paid-plan`"}),
    ("user_input_request", {"questions": [{"question": "Which colour?"}, {"question": "Confirm `paid-plan`?"}]}),
    ("user_input_request", {"questions": [{"question": "Which colour?"}, {"question": "Keep the **paid plan**?"}]}),
    ("user_input_request", {"questions": [{"question": "Keep the paid plan?"}, {"question": "Which colour?"}]}),
])
def test_private_host_step_matching_a_list_item_invalidates_a_previous_review(desk, monkeypatch, tmp_path, kind, form):
    from test_work_t3_code import T3

    host = T3(tmp_path / "host")
    monkeypatch.setenv("T3CODE_HOME", str(tmp_path / "host"))
    host.thread("garden")
    host.thread("ordinary")
    host.message("ordinary", "I need you to: Please check `paid-plan`", 3)
    config = CONFIG.replace("  proposals: off", "  agents: t3-code\n  proposals: off").replace("[studio, spare]", "[p, studio]")
    desk.place.push({"wiki.config.yaml": desk.place.config() + config})
    desk.answers._download()
    first, request = prepare(desk, details=True)
    assert "Work on this item" in first["prompt"]
    host.item("garden", kind, "waiting", 1, run=host.run("garden"), **form)
    with pytest.raises(Refused) as err:
        desk.ops.request(request)
    assert err.value.code == "changed" and not desk.dest.calls
    latest = inspect(desk)
    assert latest["version"] != request["version"]
    preview = desk.ops.request(dict(desk.req, op="preview", version=latest["version"], context_id="home", note=""))
    assert "Private step" in preview["prompt"] and "Work on this item" not in preview["prompt"]
    assert "Keep the paid plan" not in preview["prompt"]
    day, _ = desk.ops.service.desk_day(fresh=True)
    assert "owner_refs" not in str(day) and "Keep the **paid plan**?" not in str(day)
    assert next(i for i in day["items"] if i["code"] == "paid-plan")["owner_only"]
    assert not next(i for i in day["items"] if i["code"] == "kitchen-colour").get("owner_only")


def test_an_action_in_a_later_form_field_is_also_protected(desk, monkeypatch, tmp_path):
    from test_desk_answers import ACTION
    from test_work_t3_code import T3

    host = T3(tmp_path / "host")
    monkeypatch.setenv("T3CODE_HOME", str(tmp_path / "host"))
    host.thread("garden")
    config = CONFIG.replace("  proposals: off", "  agents: t3-code\n  proposals: off").replace("[studio, spare]", "[p, studio]")
    desk.place.push({
        "wiki.config.yaml": desk.place.config() + config,
        "memories/home/actions/permit.md": ACTION.replace("waiting_human", "in_progress").replace("owner_kind: human", "owner_kind: agent"),
    })
    desk.answers._download()
    desk.req["ref"] = {"kind": "action", "id": "action-permit"}
    _, request = prepare(desk, details=True)
    host.item("garden", "user_input_request", "waiting", 1, run=host.run("garden"),
              questions=[{"question": "Colour?"}, {"question": "Confirm `action-permit`?"}])
    with pytest.raises(Refused) as err:
        desk.ops.request(request)
    assert err.value.code == "changed" and not desk.dest.calls
    day, _ = desk.ops.service.desk_day(fresh=True)
    assert next(row for row in day["work"] if row["page_id"] == "action-permit")["owner_only"]
