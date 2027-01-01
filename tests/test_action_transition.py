from __future__ import annotations

import hashlib
import multiprocessing
import os
import stat
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import yaml

from wiki_core.action_transition import (
    ACTION_TRANSITION_RECEIPT_VERSION,
    ActionTransitionError,
    action_transition_diagnostics,
    transition_action_page,
)
from wiki_core.frontmatter import parse_frontmatter, parse_frontmatter_flat_with_errors
import wiki_core.action_transition as transition_module


FIXED_AT = "2026-07-11T14:30:00Z"


def _multiprocess_transition_attempt(
    root: str,
    page: str,
    target: str,
    expected_sha256: str,
    barrier,
    queue,
) -> None:
    barrier.wait()
    try:
        receipt = transition_action_page(
            Path(root),
            Path(page),
            target,
            blocker_reason=(
                "Synthetic dependency is unavailable." if target == "blocked" else None
            ),
            expected_sha256=expected_sha256,
            recorded_at=FIXED_AT,
        )
        queue.put(("ok", receipt.next_state))
    except ActionTransitionError as exc:
        queue.put(("error", exc.code))


def _write_action(
    root: Path,
    *,
    action_state: str | None = "open",
    status: str | None = "pending",
    body_state: str = "",
    extra: dict[str, object] | None = None,
) -> Path:
    values: dict[str, object] = {
        "page_id": "action-synthetic-review",
        "page_type": "action",
        "title": "Action - synthetic review",
        "context": "example",
        "visibility": "private_self",
        "updated_at": "2026-07-10",
        "stale_after_days": 30,
        "next_action": "Review the synthetic evidence.",
        "owner_kind": "unassigned",
        "created_at": "2026-07-10",
        "priority": "normal",
        "attention_basis": "Synthetic transition coverage.",
        "source_refs": [],
        "moc_parent": "memories/index.md",
    }
    if action_state is not None:
        values["action_state"] = action_state
    if status is not None:
        values["status"] = status
    values.update(extra or {})
    path = root / "memories/actions/action-synthetic-review.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    body_line = f"\n{body_state}\n" if body_state else "\n"
    path.write_text(
        "---\n"
        + yaml.safe_dump(values, sort_keys=False, allow_unicode=True)
        + "---\n\n# Synthetic action\n"
        + body_line
        + "Body is preserved verbatim.\n",
        encoding="utf-8",
    )
    return path


def _values(path: Path) -> dict[str, object]:
    return parse_frontmatter(path)[0]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_writer_output_is_compatible_with_structured_and_flat_frontmatter_parsers(
    tmp_path: Path,
) -> None:
    long_attention = " ".join(["Synthetic downstream pressure"] * 20) + "."
    path = _write_action(
        tmp_path,
        extra={
            "attention_basis": long_attention,
            "related_holons": ["holon-synthetic-one", "holon-synthetic-two"],
        },
    )

    transition_action_page(
        tmp_path,
        path,
        "in_progress",
        reason="Exercise the canonical writer under long localized content.",
        recorded_at=FIXED_AT,
    )

    rendered = path.read_text(encoding="utf-8")
    structured, _body = parse_frontmatter(rendered)
    flat, errors = parse_frontmatter_flat_with_errors(rendered)

    assert errors == []
    assert structured["attention_basis"] == long_attention
    assert structured["related_holons"] == [
        "holon-synthetic-one",
        "holon-synthetic-two",
    ]
    assert flat["related_holons"] == [
        "holon-synthetic-one",
        "holon-synthetic-two",
    ]
    assert "\n  Synthetic downstream pressure" not in rendered


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_transition_keeps_the_other_header_values_as_written(tmp_path: Path, newline: str) -> None:
    path = _write_action(tmp_path)
    written = (
        "resolve_ref: 02071234567\nphone: +442071234567\nversion: 1.10\nhour: 12:30\nurgent: yes\n"
        "contact:\n  extension: 0123\n  0456: desk\ncalls:\n  - 2026-07-20T10:00:00Z\n  - 1_000"
    )
    before = path.read_text(encoding="utf-8").replace("\n---\n", f"\n{written}\n---\n", 1)
    path.write_bytes(before.replace("\n", newline).encode("utf-8"))

    transition_action_page(tmp_path, path, "waiting_human", recorded_at=FIXED_AT)

    after = path.read_bytes().decode("utf-8")
    assert f"\n{written}\n" in after
    assert "action_state: waiting_human\n" in after
    assert "action_state: open\n" not in after
    assert action_transition_diagnostics(before.replace("\n", newline), after) == ()


def test_transition_writes_a_header_with_shared_values(tmp_path: Path) -> None:
    path = _write_action(tmp_path)
    before = path.read_text(encoding="utf-8").replace("updated_at: ", "updated_at: &day ", 1)
    path.write_text(before.replace("\n---\n", "\nseen_at: *day\n---\n", 1), encoding="utf-8")

    transition_action_page(tmp_path, path, "waiting_human", recorded_at=FIXED_AT)

    values, _ = parse_frontmatter(path)
    assert (values["action_state"], str(values["updated_at"]), str(values["seen_at"])) == (
        "waiting_human", "2026-07-11", "2026-07-10")


def test_valid_transition_is_atomic_receipted_and_auditable(tmp_path: Path) -> None:
    path = _write_action(tmp_path)
    before = path.read_text(encoding="utf-8")

    receipt = transition_action_page(
        tmp_path,
        path.relative_to(tmp_path),
        "in_progress",
        reason="Synthetic review started.",
        expected_sha256=_sha(path),
        recorded_at=FIXED_AT,
    )

    values = _values(path)
    assert receipt.changed is True
    assert receipt.idempotent is False
    assert receipt.previous_state == "open"
    assert receipt.next_state == "in_progress"
    assert receipt.page_ref == "memories/actions/action-synthetic-review.md"
    assert receipt.page_id == "action-synthetic-review"
    assert receipt.receipt_id.startswith("sha256:")
    assert receipt.before_sha256 != receipt.after_sha256
    assert "Synthetic review started" not in str(receipt.to_dict())
    assert values["action_state"] == "in_progress"
    assert values["status"] == "pending"
    assert values["updated_at"] == "2026-07-11"
    assert values["action_state_history"] == [
        {
            "schema_version": "wiki_action_transition_receipt.v8",
            "calendar_utc_offset_minutes": transition_module._local_calendar_offset_minutes(transition_module._parsed_transition_instant(FIXED_AT)),
            "kind": "transition",
            "page_id": "action-synthetic-review",
            "from": "open",
            "to": "in_progress",
            "at": FIXED_AT,
            "state_source": "action_state",
            "before_sha256": receipt.before_sha256,
            "before_revision": transition_module._state_revision(parse_frontmatter(before)[0], "open"),
            "payload_sha256": values["action_state_history"][0]["payload_sha256"],
            "support_fields": [],
            "governed_support_sha256": values["action_state_history"][0][
                "governed_support_sha256"
            ],
            "prior_receipt_id": "",
            "reason_recorded": True,
            "receipt_id": receipt.receipt_id,
            "reason": "Synthetic review started.",
        }
    ]
    assert "Body is preserved verbatim." in path.read_text(encoding="utf-8")
    assert action_transition_diagnostics(before, path.read_text(encoding="utf-8")) == ()


def test_atomic_persistence_fsyncs_file_before_rename_and_parent_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = _write_action(tmp_path)
    synced: list[str] = []
    original_fsync = transition_module.os.fsync

    def recording_fsync(descriptor: int) -> None:
        mode = os.fstat(descriptor).st_mode
        synced.append("directory" if stat.S_ISDIR(mode) else "file")
        original_fsync(descriptor)

    monkeypatch.setattr(transition_module.os, "fsync", recording_fsync)

    transition_action_page(
        tmp_path,
        path,
        "in_progress",
        recorded_at=FIXED_AT,
    )

    assert synced == ["file", "directory"]


def test_directory_fsync_failure_returns_success_warning_after_committed_replace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = _write_action(tmp_path)
    before = path.read_bytes()
    original_fsync = transition_module.os.fsync

    def fail_only_directory_sync(descriptor: int) -> None:
        if stat.S_ISDIR(os.fstat(descriptor).st_mode):
            raise OSError("synthetic directory fsync failure")
        original_fsync(descriptor)

    monkeypatch.setattr(transition_module.os, "fsync", fail_only_directory_sync)

    receipt = transition_action_page(
        tmp_path,
        path,
        "in_progress",
        expected_sha256=hashlib.sha256(before).hexdigest(),
        recorded_at=FIXED_AT,
    )

    assert receipt.changed is True
    assert "directory_fsync_unavailable" in receipt.warnings
    assert path.read_bytes() != before
    assert _values(path)["action_state"] == "in_progress"
    assert len(_values(path)["action_state_history"]) == 1


def test_invalid_transition_fails_closed_without_touching_file(tmp_path: Path) -> None:
    path = _write_action(tmp_path, action_state="in_progress")
    before = path.read_bytes()

    with pytest.raises(ActionTransitionError) as raised:
        transition_action_page(tmp_path, path, "open", recorded_at=FIXED_AT)

    assert raised.value.code == "invalid_transition"
    assert raised.value.current_state == "in_progress"
    assert raised.value.next_state == "open"
    assert raised.value.allowed_next_states == (
        "blocked",
        "cancelled",
        "done",
        "waiting_human",
    )
    assert path.read_bytes() == before


@pytest.mark.parametrize("terminal", ["done", "cancelled"])
def test_terminal_state_cannot_reopen(tmp_path: Path, terminal: str) -> None:
    extra = (
        {"completion_receipt": "commit:synthetic"}
        if terminal == "done"
        else {"cancellation_receipt": "decision:synthetic"}
    )
    path = _write_action(tmp_path, action_state=terminal, extra=extra)
    before = path.read_bytes()

    with pytest.raises(ActionTransitionError, match="invalid_transition"):
        transition_action_page(tmp_path, path, "open", recorded_at=FIXED_AT)

    assert path.read_bytes() == before


def test_repeated_transition_is_a_true_noop_with_same_receipt(tmp_path: Path) -> None:
    path = _write_action(tmp_path)
    first = transition_action_page(
        tmp_path,
        path,
        "in_progress",
        reason="Start.",
        recorded_at=FIXED_AT,
    )
    after_first = path.read_bytes()

    second = transition_action_page(tmp_path, path, "in_progress")

    assert second.changed is False
    assert second.idempotent is True
    assert second.receipt_id == first.receipt_id
    assert second.before_sha256 == second.after_sha256
    assert path.read_bytes() == after_first
    assert len(_values(path)["action_state_history"]) == 1


def test_concurrent_same_revision_attempts_serialize_and_one_fails_stale(
    tmp_path: Path,
) -> None:
    path = _write_action(tmp_path)
    expected = _sha(path)

    def attempt(target: str):
        try:
            return transition_action_page(
                tmp_path,
                path,
                target,
                blocker_reason=(
                    "Synthetic dependency is unavailable."
                    if target == "blocked"
                    else None
                ),
                expected_sha256=expected,
                recorded_at=FIXED_AT,
            )
        except ActionTransitionError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(attempt, ("in_progress", "blocked")))

    successes = [result for result in results if not isinstance(result, Exception)]
    failures = [
        result for result in results if isinstance(result, ActionTransitionError)
    ]
    assert len(successes) == 1
    assert [failure.code for failure in failures] == ["stale_action_revision"]
    assert _values(path)["action_state"] in {"in_progress", "blocked"}
    assert len(_values(path)["action_state_history"]) == 1


def test_multiprocess_same_revision_attempts_are_serialized_by_file_lock(
    tmp_path: Path,
) -> None:
    path = _write_action(tmp_path)
    expected = _sha(path)
    context = multiprocessing.get_context("spawn")
    barrier = context.Barrier(2)
    queue = context.Queue()
    processes = [
        context.Process(
            target=_multiprocess_transition_attempt,
            args=(str(tmp_path), str(path), target, expected, barrier, queue),
        )
        for target in ("in_progress", "blocked")
    ]
    for process in processes:
        process.start()
    outcomes = [queue.get(timeout=15) for _process in processes]
    for process in processes:
        process.join(timeout=15)
        assert process.exitcode == 0

    assert sorted(kind for kind, _value in outcomes) == ["error", "ok"]
    assert ("error", "stale_action_revision") in outcomes
    assert _values(path)["action_state"] in {"in_progress", "blocked"}
    assert len(_values(path)["action_state_history"]) == 1


@pytest.mark.parametrize(
    ("status", "body_state", "target", "extra", "expected_previous"),
    [
        ("completed", "", "done", {"completion_receipt": "commit:legacy"}, "done"),
        (
            None,
            "Estado: em andamento",
            "blocked",
            {"blocker_reason": "Synthetic dependency is unavailable."},
            "in_progress",
        ),
        ("pending", "", "in_progress", {}, "open"),
    ],
)
def test_legacy_aliases_remain_readable_and_are_canonicalized_once(
    tmp_path: Path,
    status: str | None,
    body_state: str,
    target: str,
    extra: dict[str, object],
    expected_previous: str,
) -> None:
    path = _write_action(
        tmp_path,
        action_state=None,
        status=status,
        body_state=body_state,
        extra=extra,
    )
    before = path.read_text(encoding="utf-8")

    receipt = transition_action_page(
        tmp_path,
        path,
        target,
        recorded_at=FIXED_AT,
    )

    values = _values(path)
    assert receipt.previous_state == expected_previous
    assert receipt.canonicalized_legacy is True
    assert "legacy_action_state" in receipt.warnings
    assert "legacy_action_state_canonicalized" in receipt.warnings
    assert values["action_state"] == target
    if status is not None:
        assert values["status"] == status
    assert action_transition_diagnostics(before, path.read_text(encoding="utf-8")) == ()


def test_legacy_alias_is_not_accepted_as_a_new_authored_target(tmp_path: Path) -> None:
    path = _write_action(tmp_path)
    before = path.read_bytes()

    with pytest.raises(ActionTransitionError) as raised:
        transition_action_page(tmp_path, path, "completed")

    assert raised.value.code == "invalid_target_state"
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    ("target", "expected_code"),
    [
        ("done", "missing_completion_receipt"),
        ("cancelled", "missing_cancellation_receipt"),
        ("blocked", "missing_blocker_reason"),
    ],
)
def test_transition_contract_fields_are_enforced_before_write(
    tmp_path: Path,
    target: str,
    expected_code: str,
) -> None:
    path = _write_action(tmp_path)
    before = path.read_bytes()

    with pytest.raises(ActionTransitionError) as raised:
        transition_action_page(tmp_path, path, target, recorded_at=FIXED_AT)

    assert raised.value.code == expected_code
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    ("field", "value", "expected_code"),
    [
        (
            "completion_receipt",
            "commit:premature",
            "completion_receipt_not_allowed",
        ),
        (
            "cancellation_receipt",
            "decision:premature",
            "cancellation_receipt_not_allowed",
        ),
        (
            "blocker_reason",
            "Premature blocker.",
            "blocker_reason_not_allowed",
        ),
        (
            "blocked_by",
            ["source:premature"],
            "blocked_by_not_allowed",
        ),
    ],
)
def test_state_specific_evidence_cannot_be_pre_recorded(
    tmp_path: Path,
    field: str,
    value: str,
    expected_code: str,
) -> None:
    path = _write_action(tmp_path)
    before = path.read_bytes()

    with pytest.raises(ActionTransitionError) as raised:
        transition_action_page(
            tmp_path,
            path,
            "in_progress",
            recorded_at=FIXED_AT,
            **{field: value},
        )

    assert raised.value.code == expected_code
    assert path.read_bytes() == before


def test_terminal_receipts_are_write_once(tmp_path: Path) -> None:
    path = _write_action(
        tmp_path,
        action_state="done",
        extra={"completion_receipt": "commit:first"},
    )
    before = path.read_bytes()

    with pytest.raises(ActionTransitionError) as raised:
        transition_action_page(
            tmp_path,
            path,
            "done",
            completion_receipt="commit:replacement",
            recorded_at=FIXED_AT,
        )

    assert raised.value.code == "immutable_receipt_conflict"
    assert path.read_bytes() == before


def test_same_state_update_needs_no_receipt(
    tmp_path: Path,
) -> None:
    path = _write_action(tmp_path)
    before = path.read_text(encoding="utf-8")

    receipt = transition_action_page(
        tmp_path,
        path,
        "open",
        next_action="Review the second synthetic evidence packet.",
        recorded_at=FIXED_AT,
    )

    values = _values(path)
    assert receipt.changed and not receipt.receipt_id and not receipt.reason_recorded
    assert receipt.previous_state == receipt.next_state == "open"
    assert "action_state_history" not in values
    assert action_transition_diagnostics(before, path.read_text(encoding="utf-8")) == ()


def test_leaving_blocked_clears_stale_blocker_and_receipts_the_support_delta(
    tmp_path: Path,
) -> None:
    path = _write_action(
        tmp_path,
        action_state="blocked",
        extra={
            "blocked_by": ["source-synthetic-dependency"],
            "blocker_reason": "Synthetic dependency unavailable.",
        },
    )
    before = path.read_text(encoding="utf-8")

    transition_action_page(
        tmp_path,
        path,
        "in_progress",
        recorded_at=FIXED_AT,
    )

    values = _values(path)
    assert "blocker_reason" not in values
    assert "blocked_by" not in values
    assert values["action_state_history"][-1]["support_fields"] == [
        "blocked_by",
        "blocker_reason",
    ]
    assert action_transition_diagnostics(before, path.read_text(encoding="utf-8")) == ()


@pytest.mark.parametrize(
    ("current", "target", "receipt_field", "receipt_value"),
    [
        ("in_progress", "done", "completion_receipt", "commit:synthetic-done"),
        ("blocked", "cancelled", "cancellation_receipt", "decision:synthetic-cancel"),
    ],
)
def test_terminal_transition_clears_actionable_fields_and_records_exact_instant(
    tmp_path: Path,
    current: str,
    target: str,
    receipt_field: str,
    receipt_value: str,
) -> None:
    path = _write_action(
        tmp_path,
        action_state=current,
        extra={
            "blocked_by": ["source-synthetic-dependency"],
            "blocker_reason": "Synthetic dependency unavailable.",
            # A malformed legacy page can carry the opposite receipt. The
            # canonical writer repairs it rather than publishing contradiction.
            "cancellation_receipt" if target == "done" else "completion_receipt": "receipt:premature",
        },
    )
    before = path.read_text(encoding="utf-8")

    transition_action_page(
        tmp_path,
        path,
        target,
        recorded_at=FIXED_AT,
        **{receipt_field: receipt_value},
    )

    values = _values(path)
    assert values["action_state"] == target
    assert values["completed_at"] == FIXED_AT
    assert values[receipt_field] == receipt_value
    for stale in (
        "next_action",
        "blocked_by",
        "blocker_reason",
        "cancellation_receipt" if target == "done" else "completion_receipt",
    ):
        assert stale not in values
    assert values["action_state_history"][-1]["at"] == FIXED_AT
    assert "completed_at" in values["action_state_history"][-1]["support_fields"]
    assert action_transition_diagnostics(before, path.read_text(encoding="utf-8")) == ()


@pytest.mark.parametrize(
    "recorded_at",
    ["2026-07-11", "2026-07-11T14:30Z", "2026-07-11T14:30:00"],
)
def test_terminal_transition_refuses_imprecise_or_timezone_free_clock(
    tmp_path: Path,
    recorded_at: str,
) -> None:
    path = _write_action(tmp_path, action_state="in_progress")
    before = path.read_bytes()

    with pytest.raises(ActionTransitionError) as raised:
        transition_action_page(
            tmp_path,
            path,
            "done",
            completion_receipt="commit:synthetic",
            recorded_at=recorded_at,
        )

    assert raised.value.code == "invalid_recorded_at"
    assert path.read_bytes() == before


def test_writer_rejects_causal_clock_regression_and_preserves_latest_revision(
    tmp_path: Path,
) -> None:
    path = _write_action(tmp_path)
    transition_action_page(
        tmp_path,
        path,
        "in_progress",
        recorded_at="2026-07-11T14:30:00.000001Z",
    )
    before = path.read_bytes()

    with pytest.raises(ActionTransitionError) as raised:
        transition_action_page(
            tmp_path,
            path,
            "waiting_human",
            recorded_at="2026-07-11T14:30:00Z",
        )

    assert raised.value.code == "non_monotonic_recorded_at"
    assert path.read_bytes() == before


def test_writer_rejects_first_receipt_before_existing_updated_at(
    tmp_path: Path,
) -> None:
    path = _write_action(tmp_path)
    before = path.read_bytes()

    with pytest.raises(ActionTransitionError) as raised:
        transition_action_page(
            tmp_path,
            path,
            "in_progress",
            recorded_at="2026-07-09T12:00:00Z",
        )

    assert raised.value.code == "recorded_at_before_updated_at"
    assert path.read_bytes() == before


def test_invalid_canonical_source_never_falls_back_to_legacy_done(
    tmp_path: Path,
) -> None:
    path = _write_action(
        tmp_path,
        action_state="finished",
        status="completed",
        extra={"completion_receipt": "commit:legacy"},
    )

    with pytest.raises(ActionTransitionError) as raised:
        transition_action_page(tmp_path, path, "done")

    assert raised.value.code == "invalid_current_state"
    assert raised.value.warnings == ("invalid_action_state",)


def test_stale_revision_secret_and_path_escapes_have_safe_diagnostics(
    tmp_path: Path,
) -> None:
    path = _write_action(tmp_path)
    before = path.read_bytes()

    with pytest.raises(ActionTransitionError) as stale:
        transition_action_page(
            tmp_path,
            path,
            "in_progress",
            expected_sha256="0" * 64,
        )
    assert stale.value.to_dict() == {
        "ok": False,
        "error": "action transition refused",
        "error_code": "stale_action_revision",
    }

    secret = "AKIAIOSFODNN7EXAMPLE"
    with pytest.raises(ActionTransitionError) as blocked:
        transition_action_page(
            tmp_path,
            path,
            "in_progress",
            reason=secret,
        )
    assert blocked.value.code == "secret_blocked"
    assert secret not in str(blocked.value.to_dict())

    external = tmp_path.parent / "external-action.md"
    external.write_text("external\n", encoding="utf-8")
    with pytest.raises(ActionTransitionError) as escaped:
        transition_action_page(tmp_path, external, "in_progress")
    assert escaped.value.code == "path_outside_repo"
    assert str(external) not in str(escaped.value.to_dict())
    assert path.read_bytes() == before


def test_action_symlink_is_refused_and_external_target_is_preserved(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    external = tmp_path / "external.md"
    external.write_text("external bytes\n", encoding="utf-8")
    link = root / "memories/actions/link.md"
    link.parent.mkdir(parents=True)
    link.symlink_to(external)

    with pytest.raises(ActionTransitionError) as raised:
        transition_action_page(root, link, "in_progress")

    assert raised.value.code == "symlink_action_path"
    assert external.read_text(encoding="utf-8") == "external bytes\n"


def test_lock_directory_symlink_escape_is_refused_without_external_write(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    path = _write_action(root)
    before = path.read_bytes()
    external = tmp_path / "external-lock-root"
    external.mkdir()
    keeper = external / "keep.txt"
    keeper.write_text("preserve me\n", encoding="utf-8")
    (root / "data").symlink_to(external, target_is_directory=True)

    with pytest.raises(ActionTransitionError) as raised:
        transition_action_page(root, path, "in_progress")

    assert raised.value.code == "action_lock_symlink"
    assert path.read_bytes() == before
    assert keeper.read_text(encoding="utf-8") == "preserve me\n"
    assert sorted(item.name for item in external.iterdir()) == ["keep.txt"]


def test_hardlinked_lock_is_refused_before_any_lock_file_write(
    tmp_path: Path,
) -> None:
    path = _write_action(tmp_path)
    before = path.read_bytes()
    lock_directory = tmp_path / "data/derived/action-transition-locks"
    lock_directory.mkdir(parents=True)
    external = tmp_path / "external-lock-bytes"
    sentinel = b"preserve hardlink referent\n"
    external.write_bytes(sentinel)
    page_ref = path.relative_to(tmp_path).as_posix()
    lock_path = lock_directory / f"{hashlib.sha256(page_ref.encode()).hexdigest()}.lock"
    os.link(external, lock_path)

    with pytest.raises(ActionTransitionError) as raised:
        transition_action_page(tmp_path, path, "in_progress")

    assert raised.value.code == "action_lock_hardlink"
    assert external.read_bytes() == sentinel
    assert lock_path.read_bytes() == sentinel
    assert path.read_bytes() == before


def test_missing_platform_lock_backend_refuses_instead_of_racing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = _write_action(tmp_path)
    before = path.read_bytes()
    monkeypatch.setattr(transition_module, "_fcntl", None)
    monkeypatch.setattr(transition_module, "_msvcrt", None)

    with pytest.raises(ActionTransitionError) as raised:
        transition_action_page(tmp_path, path, "in_progress")

    assert raised.value.code == "action_lock_backend_unavailable"
    assert path.read_bytes() == before
    assert not (tmp_path / "data").exists()


def test_audit_rejects_manual_valid_or_invalid_state_edits_without_receipt(
    tmp_path: Path,
) -> None:
    path = _write_action(tmp_path)
    previous = path.read_text(encoding="utf-8")
    manual_valid = previous.replace("action_state: open", "action_state: in_progress")
    valid_diagnostics = action_transition_diagnostics(previous, manual_valid)
    assert [item.code for item in valid_diagnostics] == [
        "missing_action_transition_receipt"
    ]

    manual_invalid = previous.replace("action_state: open", "action_state: cancelled")
    manual_invalid = manual_invalid.replace(
        "next_action: Review the synthetic evidence.\n",
        "next_action: Review the synthetic evidence.\n"
        "cancellation_receipt: decision:synthetic\n",
    )
    invalid_diagnostics = action_transition_diagnostics(previous, manual_invalid)
    assert [item.code for item in invalid_diagnostics] == [
        "invalid_action_lifecycle_contract"
    ]
    assert "next_action_not_allowed" in invalid_diagnostics[0].message


def test_audit_rejects_existing_action_page_id_rewrite(tmp_path: Path) -> None:
    path = _write_action(tmp_path)
    previous = path.read_text(encoding="utf-8")
    rewritten = previous.replace(
        "page_id: action-synthetic-review",
        "page_id: action-foreign-identity",
    )

    diagnostics = action_transition_diagnostics(previous, rewritten)

    assert [item.code for item in diagnostics] == ["action_page_id_changed"]


def test_audit_rejects_appended_receipt_bound_to_foreign_page_id(
    tmp_path: Path,
) -> None:
    path = _write_action(tmp_path)
    previous = path.read_text(encoding="utf-8")
    transition_action_page(
        tmp_path,
        path,
        "in_progress",
        recorded_at=FIXED_AT,
    )
    current = path.read_text(encoding="utf-8")
    values, body = transition_module._parse_document(current)
    entry = values["action_state_history"][-1]
    entry["page_id"] = "action-foreign-identity"
    entry["receipt_id"] = transition_module._receipt_id(entry)
    tampered = transition_module._render_document(values, body)

    diagnostics = action_transition_diagnostics(previous, tampered)

    assert [item.code for item in diagnostics] == [
        "invalid_action_transition_receipt"
    ]
    assert "page_id" in diagnostics[0].message


def test_action_writes_fail_closed_on_windows_boundary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = _write_action(tmp_path)
    before = path.read_bytes()
    monkeypatch.setattr(transition_module.os, "name", "nt")

    with pytest.raises(ActionTransitionError) as raised:
        transition_action_page(tmp_path, path, "in_progress")

    assert raised.value.code == "action_writes_unsupported_on_windows"
    assert path.read_bytes() == before


def test_audit_accepts_next_step_but_rejects_terminal_receipt_rewrite(
    tmp_path: Path,
) -> None:
    path = _write_action(tmp_path)
    previous = path.read_text(encoding="utf-8")
    support_edit = previous.replace(
        "next_action: Review the synthetic evidence.",
        "next_action: Bypass the governed writer.",
    )
    diagnostics = action_transition_diagnostics(previous, support_edit)
    assert diagnostics == ()

    terminal = _write_action(
        tmp_path,
        action_state="done",
        extra={
            "next_action": "",
            "completed_at": FIXED_AT,
            "completion_receipt": "commit:original",
        },
    ).read_text(encoding="utf-8")
    rewritten = terminal.replace("commit:original", "commit:replacement")
    diagnostics = action_transition_diagnostics(terminal, rewritten)
    assert [item.code for item in diagnostics] == ["terminal_action_receipt_rewritten"]


def test_audit_allows_semantically_equal_legacy_schema_migration(
    tmp_path: Path,
) -> None:
    path = _write_action(tmp_path, action_state=None, status="pending")
    previous = path.read_text(encoding="utf-8")
    values, body = parse_frontmatter(path)
    values["action_state"] = "open"
    migrated = (
        "---\n"
        + yaml.safe_dump(values, sort_keys=False, allow_unicode=True)
        + "---\n"
        + body
    )

    assert action_transition_diagnostics(previous, migrated) == ()


def test_canonicalization_without_a_state_change_needs_no_receipt(
    tmp_path: Path,
) -> None:
    path = _write_action(tmp_path, action_state=None, status="pending")
    previous = path.read_text(encoding="utf-8")

    transition_action_page(
        tmp_path,
        path,
        "open",
        next_action="Use the migrated canonical action contract.",
        recorded_at=FIXED_AT,
    )

    values = _values(path)
    assert values["action_state"] == "open"
    assert not values.get("action_state_history")
    assert (
        action_transition_diagnostics(previous, path.read_text(encoding="utf-8")) == ()
    )


def test_legacy_v1_receipt_remains_readable_but_cannot_bind_v2_only_fields(
    tmp_path: Path,
) -> None:
    path = _write_action(tmp_path)
    previous = path.read_text(encoding="utf-8")
    transition_action_page(
        tmp_path,
        path,
        "in_progress",
        board_proof=True,
        recorded_at=FIXED_AT,
    )
    values, body = transition_module._parse_document(
        path.read_text(encoding="utf-8")
    )
    entry = values["action_state_history"][-1]
    entry["schema_version"] = "wiki_action_transition_receipt.v1"
    entry.pop("calendar_utc_offset_minutes")
    entry["governed_support_sha256"] = transition_module._governed_support_sha256(
        values,
        schema_version="wiki_action_transition_receipt.v1",
    )
    entry["receipt_id"] = transition_module._receipt_id(entry)
    legacy_current = transition_module._render_document(values, body)

    assert action_transition_diagnostics(previous, legacy_current) == ()

    values["action_state"] = "blocked"
    values["blocker_reason"] = "Synthetic blocker."
    values["blocked_by"] = ["source-new-v2-field"]
    entry["to"] = "blocked"
    entry["support_fields"] = ["blocker_reason"]
    entry["governed_support_sha256"] = transition_module._governed_support_sha256(
        values,
        schema_version="wiki_action_transition_receipt.v1",
    )
    entry["receipt_id"] = transition_module._receipt_id(entry)
    weakened = transition_module._render_document(values, body)
    diagnostics = action_transition_diagnostics(previous, weakened)
    assert [item.code for item in diagnostics] == [
        "action_transition_receipt_support_mismatch"
    ]


def test_audit_accepts_multi_step_receipt_chain_from_one_pr(tmp_path: Path) -> None:
    path = _write_action(tmp_path)
    previous = path.read_text(encoding="utf-8")
    first = transition_action_page(
        tmp_path,
        path,
        "in_progress",
        recorded_at="2026-07-11T14:30:00Z",
    )
    second = transition_action_page(
        tmp_path,
        path,
        "done",
        completion_receipt="commit:synthetic-finish",
        recorded_at="2026-07-11T14:31:00Z",
    )

    assert first.receipt_id != second.receipt_id
    assert (
        action_transition_diagnostics(previous, path.read_text(encoding="utf-8")) == ()
    )
    history = _values(path)["action_state_history"]
    assert history[1]["prior_receipt_id"] == history[0]["receipt_id"]


def test_tampered_receipt_and_rewritten_history_are_rejected(tmp_path: Path) -> None:
    path = _write_action(tmp_path)
    previous = path.read_text(encoding="utf-8")
    transition_action_page(
        tmp_path,
        path,
        "in_progress",
        recorded_at=FIXED_AT,
    )
    values, body = parse_frontmatter(path)
    values["action_state_history"][0]["payload_sha256"] = "f" * 64
    tampered = (
        "---\n"
        + yaml.safe_dump(values, sort_keys=False, allow_unicode=True)
        + "---\n"
        + body
    )

    diagnostics = action_transition_diagnostics(previous, tampered)
    assert [item.code for item in diagnostics] == ["invalid_action_transition_receipt"]
    assert "does not match" in diagnostics[0].message


def test_audit_rejects_receipt_time_inversion_and_updated_at_regression(
    tmp_path: Path,
) -> None:
    path = _write_action(tmp_path)
    previous = path.read_text(encoding="utf-8")
    transition_action_page(
        tmp_path,
        path,
        "in_progress",
        recorded_at="2026-07-11T14:30:00Z",
    )
    transition_action_page(
        tmp_path,
        path,
        "waiting_human",
        next_action="Review the second packet.",
        recorded_at="2026-07-11T14:31:00Z",
    )
    values, body = transition_module._parse_document(
        path.read_text(encoding="utf-8")
    )
    second = values["action_state_history"][-1]
    second["at"] = "2026-07-11T14:29:00Z"
    second["receipt_id"] = transition_module._receipt_id(second)
    inverted = transition_module._render_document(values, body)

    diagnostics = action_transition_diagnostics(previous, inverted)
    assert [item.code for item in diagnostics] == [
        "invalid_action_transition_receipt"
    ]
    assert "causally monotonic" in diagnostics[0].message

    values, body = transition_module._parse_document(
        path.read_text(encoding="utf-8")
    )
    values["updated_at"] = "2026-07-09"
    regressed = transition_module._render_document(values, body)
    diagnostics = action_transition_diagnostics(previous, regressed)
    assert [item.code for item in diagnostics] == ["action_updated_at_regressed"]


def test_terminal_legacy_canonicalization_binds_completed_at_to_receipt_clock(
    tmp_path: Path,
) -> None:
    path = _write_action(
        tmp_path,
        action_state=None,
        status="completed",
        extra={"completion_receipt": "commit:legacy-terminal"},
    )
    previous = path.read_text(encoding="utf-8")
    transition_action_page(
        tmp_path,
        path,
        "done",
        recorded_at=FIXED_AT,
    )
    values, body = transition_module._parse_document(
        path.read_text(encoding="utf-8")
    )
    entry = values["action_state_history"][-1]
    assert entry["from"] == entry["to"] == "done"
    assert "completed_at" in entry["support_fields"]
    values["completed_at"] = "1900-01-01"
    entry["governed_support_sha256"] = transition_module._governed_support_sha256(
        values
    )
    entry["receipt_id"] = transition_module._receipt_id(entry)
    forged = transition_module._render_document(values, body)

    diagnostics = action_transition_diagnostics(previous, forged)
    assert [item.code for item in diagnostics] == [
        "action_terminal_timestamp_mismatch"
    ]


def test_priority_update_is_canonical_and_stale_revision_is_rejected(tmp_path):
    path = _write_action(tmp_path)
    before = path.read_text()
    sha = hashlib.sha256(before.encode()).hexdigest()
    receipt = transition_action_page(tmp_path, path, "open", priority="urgent", expected_sha256=sha, recorded_at=FIXED_AT)
    after = path.read_text()
    assert receipt.changed
    assert "priority: urgent" in after
    assert action_transition_diagnostics(before, after) == ()
    with pytest.raises(ActionTransitionError, match="stale_action_revision"):
        transition_action_page(tmp_path, path, "open", priority="low", expected_sha256=sha)
    assert path.read_text() == after
    tampered = after.replace("priority: urgent", "priority: low")
    assert action_transition_diagnostics(before, tampered) == ()


@pytest.mark.parametrize("value", ["highest", 1, True, {}, ""])
def test_priority_rejects_invalid_values_without_writing(tmp_path, value):
    path = _write_action(tmp_path)
    before = path.read_bytes()
    with pytest.raises(ActionTransitionError, match="invalid_priority"):
        transition_action_page(tmp_path, path, "open", priority=value, recorded_at=FIXED_AT)
    assert path.read_bytes() == before


def test_v2_receipt_can_be_followed_by_unreceipted_priority_update(tmp_path, monkeypatch):
    path = _write_action(tmp_path)
    before = path.read_text()
    with monkeypatch.context() as patch:
        patch.setattr(transition_module, "_CALENDAR_RECEIPT_VERSION", "wiki_action_transition_receipt.v2")
        patch.setattr(transition_module, "_local_calendar_offset_minutes", lambda _: 0)
        patch.setattr(transition_module, "_SUPPORT_FIELDS", transition_module._SUPPORT_FIELDS_V2)
        transition_action_page(tmp_path, path, "in_progress", board_proof=True, recorded_at=FIXED_AT)
    values, body = transition_module._parse_document(path.read_text())
    entry = values["action_state_history"][-1]
    entry.pop("calendar_utc_offset_minutes")
    entry["receipt_id"] = transition_module._receipt_id(entry)
    path.write_text(transition_module._render_document(values, body))
    v2 = path.read_text()
    assert action_transition_diagnostics(before, v2) == ()
    transition_action_page(tmp_path, path, "in_progress", priority="high", recorded_at="2026-07-11T14:31:00Z")
    assert action_transition_diagnostics(v2, path.read_text()) == ()


@pytest.mark.parametrize("contribution_first", [False, True])
def test_page_edits_interleave_with_legacy_v4_contribution_and_dialogue(tmp_path: Path, contribution_first: bool) -> None:
    from wiki_core.action_transition import integrate_action_body
    path = _write_action(tmp_path)
    base = path.read_text()
    digest = lambda: hashlib.sha256(path.read_bytes()).hexdigest()
    def contribution(at):
        integrate_action_body(tmp_path, path, "# Reviewed synthetic body\n", expected_sha256=digest(),
            contribution={"effect_key": "synthetic-mixed-edit", "material_sha256": "a" * 64}, recorded_at=at)
        fm, body = transition_module._parse_document(path.read_text())
        entry = fm["action_state_history"][-1]
        entry["schema_version"] = "wiki_action_transition_receipt.v4"
        entry.pop("calendar_utc_offset_minutes")
        entry["receipt_id"] = transition_module._receipt_id(entry)
        path.write_text(transition_module._render_document(fm, body))
    def edit(at):
        transition_action_page(tmp_path, path, "open", expected_sha256=digest(), recorded_at=at,
            board_proof=True, page_edit={"title": "Edited title", "body": "# Operator text\n", "owner_kind": "human", "owner_ref": "synthetic-owner"})
    if contribution_first:
        contribution("2026-07-11T14:30:01Z"); edit("2026-07-11T14:30:02Z")
    else:
        edit("2026-07-11T14:30:01Z"); contribution("2026-07-11T14:30:02Z")
    transition_action_page(tmp_path, path, "open", expected_sha256=digest(), recorded_at="2026-07-11T14:30:03Z",
        dialogue_event={"event_id": "synthetic-question-1", "kind": "question", "coordinator": "example", "text": "Which source?"},
        dialogue_actor="coordinator:example")
    current = path.read_text()
    assert action_transition_diagnostics(base, current) == ()
    values, _ = parse_frontmatter(current)
    assert {e["schema_version"] for e in values["action_state_history"]} == {
        "wiki_action_transition_receipt.v4", "wiki_action_transition_receipt.v6"}
    # An unreceipted body overwrite cannot hide behind either kind of receipt.
    tampered = current + "\nUnbound content.\n"
    assert action_transition_diagnostics(base, tampered)[0].code == "action_body_integration_mismatch"


@pytest.mark.parametrize("edit,code", [
    ({"title": ""}, "missing_title"), ({"action_dialogue": []}, "invalid_page_edit"),
    ({"title": "x\nowner_kind: agent"}, "invalid_page_edit"),
    ({"owner_kind": "agent"}, "owner_pair_required"),
    ({"owner_kind": "agent", "owner_ref": ""}, "invalid_owner_ref"),
    ({"owner_kind": "unassigned", "owner_ref": "someone"}, "invalid_owner_ref"),
])
def test_page_edit_rejects_invalid_inputs_without_writes(tmp_path: Path, edit: dict, code: str) -> None:
    path = _write_action(tmp_path)
    before = path.read_bytes()
    with pytest.raises(ActionTransitionError, match=code):
        transition_action_page(tmp_path, path, "open", board_proof=True, page_edit=edit, expected_sha256=hashlib.sha256(before).hexdigest())
    assert path.read_bytes() == before


def test_terminal_page_edit_cannot_rewrite_result(tmp_path: Path) -> None:
    path = _write_action(tmp_path)
    transition_action_page(tmp_path, path, "done", completion_receipt="synthetic:reviewed")
    before = path.read_bytes()
    with pytest.raises(ActionTransitionError, match="terminal_page_read_only"):
        transition_action_page(tmp_path, path, "done", board_proof=True, page_edit={"body": "A different result"})
    assert path.read_bytes() == before


@pytest.mark.parametrize("edit", ["append", "remove"])
def test_page_edit_preserves_trailing_newline_only_changes(tmp_path: Path, edit: str) -> None:
    path = _write_action(tmp_path)
    before = path.read_text()
    original, body = parse_frontmatter(before)
    requested_body = body + "\n" if edit == "append" else body.rstrip("\r\n")
    receipt = transition_action_page(tmp_path, path, "open",
        board_proof=True, page_edit={"body": requested_body}, expected_sha256=hashlib.sha256(before.encode()).hexdigest(),
        recorded_at=FIXED_AT)
    after = path.read_text()
    current, stored_body = parse_frontmatter(after)
    assert receipt.changed and not receipt.idempotent
    assert stored_body == requested_body
    assert current["page_id"] == original["page_id"]
    assert current["action_state"] == original["action_state"]
    assert receipt.after_sha256 == hashlib.sha256(after.encode()).hexdigest()
    assert receipt.after_sha256 != receipt.before_sha256
    assert action_transition_diagnostics(before, after) == ()
    # The normal Git-base wrapper strips terminal newlines; its audit contract
    # must remain compatible without weakening the writer's exact-byte CAS.
    assert action_transition_diagnostics(before.rstrip("\r\n"), after) == ()


def test_page_edit_keeps_previous_v5_receipts_and_validates_exact_body_binding(tmp_path: Path) -> None:
    import copy
    path = _write_action(tmp_path)
    before = path.read_text()
    transition_action_page(tmp_path, path, "open", board_proof=True, page_edit={"body": "# Different body\n"}, recorded_at=FIXED_AT)
    fm, body = transition_module._parse_document(path.read_text())
    # V5 receipts issued before exact-byte witnesses remain valid unchanged.
    legacy = copy.deepcopy(fm)
    entry = legacy["action_state_history"][-1]
    entry["schema_version"] = "wiki_action_transition_receipt.v5"
    entry.pop("calendar_utc_offset_minutes")
    entry["page_edit"].pop("body_bytes")
    entry["page_edit"]["fields"].remove("body_bytes")
    entry["receipt_id"] = transition_module._receipt_id(entry)
    assert action_transition_diagnostics(before, transition_module._render_document(legacy, body)) == ()
    entry = fm["action_state_history"][-1]
    entry["page_edit"]["body_bytes"]["after_sha256"] = entry["page_edit"]["body_bytes"]["before_sha256"]
    entry["receipt_id"] = transition_module._receipt_id(entry)
    diagnostics = action_transition_diagnostics(before, transition_module._render_document(fm, body))
    assert diagnostics[0].code == "invalid_action_transition_receipt"


@pytest.mark.parametrize('writer', ['transition', 'body'])
@pytest.mark.parametrize('newline', ['lf', 'crlf', 'mixed', 'cr_in_body', 'cr_only'])
def test_action_writer_cas_binds_exact_file_bytes(tmp_path, writer, newline):
    from wiki_core.action_transition import integrate_action_body

    path = _write_action(tmp_path)
    logical_before = path.read_text(encoding='utf-8')
    raw_before = logical_before.encode('utf-8')
    if newline == 'crlf':
        raw_before = raw_before.replace(b'\n', b'\r\n')
    elif newline == 'mixed':
        raw_before = raw_before.replace(b'\n', b'\r\n', 1)
    elif newline == 'cr_in_body':
        raw_before = raw_before.replace(b'Body is preserved verbatim.', b'Body is preserved\rverbatim.')
    elif newline == 'cr_only':
        raw_before = raw_before.replace(b'\n', b'\r')
    path.write_bytes(raw_before)
    exact_sha = hashlib.sha256(raw_before).hexdigest()
    normalized = raw_before.decode('utf-8').replace('\r\n', '\n').replace('\r', '\n')
    normalized_sha = hashlib.sha256(normalized.encode('utf-8')).hexdigest()

    def apply(expected):
        if writer == 'transition':
            return transition_action_page(tmp_path, path, 'in_progress', expected_sha256=expected,
                                          recorded_at=FIXED_AT)
        return integrate_action_body(tmp_path, path, '# Reviewed synthetic body\n', expected_sha256=expected,
                                     contribution={'effect_key': 'crlf-fixture', 'material_sha256': 'a' * 64},
                                     recorded_at=FIXED_AT)

    if newline != 'lf':
        assert normalized_sha != exact_sha
        with pytest.raises(ActionTransitionError, match='stale_action_revision'):
            apply(normalized_sha)
        assert path.read_bytes() == raw_before
    receipt = apply(exact_sha)
    receipt_before = receipt.before_sha256 if writer == 'transition' else receipt['before_sha256']
    assert receipt_before == exact_sha
    assert action_transition_diagnostics(raw_before.decode('utf-8'), path.read_bytes().decode('utf-8')) == ()
    from wiki_core.page_types import _action_history_shape_errors
    fm, _ = transition_module._parse_document(path.read_bytes().decode('utf-8'))
    entry = fm['action_state_history'][-1]
    assert entry['schema_version'] == ('wiki_action_transition_receipt.v8' if writer == 'transition' else
                                       'wiki_action_transition_receipt.v6' if newline == 'lf' else 'wiki_action_transition_receipt.v7')
    assert _action_history_shape_errors('synthetic', fm, fm['action_state']) == []


@pytest.mark.parametrize('newline', ['lf', 'crlf'])
def test_idempotent_action_returns_exact_unchanged_sha(tmp_path, newline):
    path = _write_action(tmp_path)
    original = path.read_bytes()
    if newline == 'crlf':
        original = original.replace(b'\n', b'\r\n')
        path.write_bytes(original)
    expected = hashlib.sha256(original).hexdigest()
    receipt = transition_action_page(tmp_path, path, 'open', expected_sha256=expected, recorded_at=FIXED_AT)
    assert not receipt.changed and receipt.idempotent
    assert receipt.before_sha256 == receipt.after_sha256 == expected
    assert path.read_bytes() == original


def test_mixed_legacy_and_eol_receipts_bind_body_across_checkout_conversion(tmp_path):
    path = _write_action(tmp_path)
    base = path.read_bytes().decode('utf-8')
    transition_action_page(tmp_path, path, 'open', expected_sha256=_sha(path),
        board_proof=True, page_edit={'body': '# First synthetic body\n'}, recorded_at='2026-07-11T14:30:00Z')
    path.write_bytes(path.read_bytes().replace(b'\n', b'\r\n'))
    transition_action_page(tmp_path, path, 'open', expected_sha256=_sha(path),
        board_proof=True, page_edit={'body': '# Second synthetic body\n'}, recorded_at='2026-07-11T14:30:01Z')
    after = path.read_bytes().decode('utf-8')
    fm, _ = transition_module._parse_document(after)
    assert [entry['schema_version'] for entry in fm['action_state_history']] == [
        'wiki_action_transition_receipt.v6', 'wiki_action_transition_receipt.v7']
    assert action_transition_diagnostics(base, after) == ()
    tampered = after.replace('# Second synthetic body', '# Different synthetic body')
    assert action_transition_diagnostics(base, tampered)


@pytest.mark.parametrize('first_body,second_body', [
    ('# First\r\nBody\r\n', '# Second\nBody\n'),
    ('# First\nBody\n', '# Second\r\nBody\r\n'),
])
def test_new_content_receipts_bind_mixed_line_ending_chains(tmp_path, first_body, second_body):
    path = _write_action(tmp_path)
    base = path.read_bytes().decode('utf-8')
    transition_action_page(tmp_path, path, 'open', expected_sha256=_sha(path),
        board_proof=True, page_edit={'body': first_body}, recorded_at='2026-07-11T14:30:00Z')
    transition_action_page(tmp_path, path, 'open', expected_sha256=_sha(path),
        board_proof=True, page_edit={'body': second_body}, recorded_at='2026-07-11T14:30:01Z')
    after = path.read_bytes().decode('utf-8')
    assert action_transition_diagnostics(base, after) == ()
    assert action_transition_diagnostics(base, after.replace('\r\n', '\n')) == ()
    assert action_transition_diagnostics(base, after.replace('# Second', '# Forged'))


def test_legacy_physical_crlf_body_chain_without_intermediate_witness_fails_closed(tmp_path):
    path = _write_action(tmp_path)
    base = path.read_bytes().decode('utf-8')
    base_fm, base_body = transition_module._parse_document(base)
    transition_action_page(tmp_path, path, 'open', expected_sha256=_sha(path),
        board_proof=True, page_edit={'body': '# Historical first\r\nBody\r\n'}, recorded_at='2026-07-11T14:30:00Z')
    fm, body = transition_module._parse_document(path.read_bytes().decode('utf-8'))
    entry = fm['action_state_history'][-1]
    # Historical v6 receipts recorded physical body projections; reconstruct
    # that valid fixture without pretending a missing intermediate is stored.
    entry['schema_version'] = 'wiki_action_transition_receipt.v6'
    entry['before_revision'] = transition_module._revision_sha256(base)
    entry['page_edit']['before'] = transition_module._page_edit_projection(base_fm, base_body)
    entry['page_edit']['after'] = transition_module._page_edit_projection(fm, body)
    entry['receipt_id'] = transition_module._receipt_id(entry)
    path.write_bytes(transition_module._render_document(fm, body).encode('utf-8'))
    middle = path.read_bytes().decode('utf-8')
    assert action_transition_diagnostics(base, middle) == ()
    transition_action_page(tmp_path, path, 'open', expected_sha256=_sha(path),
        board_proof=True, page_edit={'body': '# New synthetic body\n'}, recorded_at='2026-07-11T14:30:01Z')
    after = path.read_bytes().decode('utf-8')
    assert action_transition_diagnostics(middle, after) == ()
    assert action_transition_diagnostics(base, after)[0].code == 'action_page_edit_mismatch'


def test_comment_typed_comparison_bounds_shared_aliases_and_rejects_cycles():
    left = {'value': 0}
    right = {'value': 0}
    for _ in range(35):
        left = {'a': left, 'b': left}
        right = {'a': right, 'b': right}
    assert transition_module._comment_typed_equal(left, right)
    cycle_left, cycle_right = {}, {}
    cycle_left['self'] = cycle_left
    cycle_right['self'] = cycle_right
    assert not transition_module._comment_typed_equal(cycle_left, cycle_right)
    assert not transition_module._comment_typed_equal({'nested': [True]}, {'nested': [1]})
    assert not transition_module._comment_typed_equal({'a': 1, 'b': 2}, {'a': 1, 'b': 2}, max_nodes=2)
    many = {str(i): i for i in range(6000)}
    assert transition_module._comment_typed_equal(many, dict(reversed(list(many.items()))))


def test_comment_typed_comparison_limits_scheduled_work_before_expansion():
    expanded = []
    class WatchedList(list):
        def __iter__(self):
            expanded.append(True)
            return super().__iter__()
    child_left = WatchedList([0] * 80)
    child_right = WatchedList([0] * 80)
    assert not transition_module._comment_typed_equal([child_left] * 80, [child_right] * 80, max_nodes=100)
    assert expanded == []


def test_comment_typed_comparison_preserves_local_offsets_and_float_sign():
    from datetime import datetime, timedelta, timezone
    utc = datetime(2026, 11, 14, 0, 30, tzinfo=timezone.utc)
    local = datetime(2026, 11, 13, 21, 30, tzinfo=timezone(timedelta(hours=-3)))
    assert utc == local  # Same instant, but different authored local date and offset.
    assert not transition_module._comment_typed_equal({'at': utc}, {'at': local})
    assert not transition_module._comment_typed_equal({utc: 'x'}, {local: 'x'})
    assert not transition_module._comment_typed_equal({'value': -0.0}, {'value': 0.0})
    assert not transition_module._comment_typed_equal({-0.0: 'x'}, {0.0: 'x'})


def test_comment_typed_comparison_handles_colliding_integer_keys():
    import sys
    # CPython hashes these distinct integers identically; compare them without
    # the quadratic probing caused by their original numeric hashes.
    modulus = sys.hash_info.modulus
    left = {i * modulus: i for i in range(6000)}
    right = dict(reversed(list(left.items())))
    assert transition_module._comment_typed_equal(left, right)
    right[modulus] = -1
    assert not transition_module._comment_typed_equal(left, right)


def test_comment_typed_comparison_handles_large_integer_without_decimal_conversion():
    value = 2 ** 16000 + 123
    assert transition_module._comment_typed_equal({'value': value, value: 'x'}, {'value': value, value: 'x'})
    assert not transition_module._comment_typed_equal({'value': value}, {'value': -value})


def test_comment_typed_comparison_memoizes_scalars_and_limits_value_work():
    left = 2 ** 8192 + 1
    right = int.from_bytes(left.to_bytes(1025, 'big'), 'big')
    assert left == right and left is not right
    assert transition_module._comment_typed_equal([left] * 5000, [right] * 5000, max_value_bytes=2000)
    values = [left + i for i in range(4)]
    assert not transition_module._comment_typed_equal(values, list(values), max_value_bytes=2000)
    too_large = -(2 ** 8_000_000)
    assert not transition_module._comment_typed_equal({too_large: 'x'}, {too_large: 'x'})


def test_comment_typed_comparison_budgets_unicode_without_encoding_copy():
    assert not transition_module._comment_typed_equal('😀', '😀', max_value_bytes=2)
    assert transition_module._comment_typed_equal('😀', '😀', max_value_bytes=8)


def test_state_receipt_survives_edits_on_both_sides_of_transition(tmp_path):
    path = _write_action(tmp_path)
    original = path.read_text()
    transition_action_page(tmp_path, path, "open", next_action="Prepare", recorded_at=FIXED_AT)
    before = path.read_text()
    edge = transition_action_page(tmp_path, path, "in_progress", recorded_at="2026-07-11T15:00:00Z")
    history = _values(path)["action_state_history"]
    assert edge.before_sha256 == hashlib.sha256(before.encode()).hexdigest()
    change = transition_action_page(tmp_path, path, "in_progress", next_action="Inspect",
        page_edit={"body": "# Updated\n"}, recorded_at="2026-07-12T15:00:00Z", reason="See Git")
    assert change.changed and not change.receipt_id and not change.reason_recorded
    assert _values(path)["action_state_history"] == history
    assert action_transition_diagnostics(original, path.read_text()) == ()
    assert action_transition_diagnostics(before, path.read_text()) == ()
    transition_action_page(tmp_path, path, "done", completion_receipt="Reviewed",
                           recorded_at="2026-07-12T16:00:00Z")
    assert action_transition_diagnostics(original, path.read_text()) == ()
    forged = path.read_text().replace("completion_receipt: Reviewed", "completion_receipt: Forged")
    assert action_transition_diagnostics(original, forged)[0].code == "action_transition_receipt_support_mismatch"


def test_v8_extends_legacy_history_without_rebinding_editable_fields(tmp_path):
    path = _write_action(tmp_path)
    transition_action_page(tmp_path, path, "open", next_action="Legacy step",
                           board_proof=True, recorded_at=FIXED_AT)
    baseline = path.read_text()
    legacy = _values(path)["action_state_history"][0]
    transition_action_page(tmp_path, path, "open", next_action="Changed step",
                           recorded_at="2026-07-11T15:00:00Z")
    assert _values(path)["action_state_history"] == [legacy]
    assert action_transition_diagnostics(baseline, path.read_text()) == ()
    transition_action_page(tmp_path, path, "cancelled", cancellation_receipt="Duplicate",
                           recorded_at="2026-07-11T16:00:00Z")
    history = _values(path)["action_state_history"]
    assert len(history) == 2 and history[0] == legacy
    assert history[1]["schema_version"] == "wiki_action_transition_receipt.v8"
    assert history[1]["prior_receipt_id"] == legacy["receipt_id"]
    assert action_transition_diagnostics(baseline, path.read_text()) == ()
    forged = path.read_text().replace("cancellation_receipt: Duplicate", "cancellation_receipt: Forged")
    assert action_transition_diagnostics(baseline, forged)[0].code == "action_transition_receipt_support_mismatch"
