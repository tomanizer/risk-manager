from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from agent_runtime.storage.sqlite import (
    RuntimeArtifactRecord,
    RuntimeEventRecord,
    RuntimeMessageRecord,
    RuntimeRunRecord,
    WorkItemStateRecord,
    append_runtime_event,
    append_runtime_message,
    initialize_database,
    load_runtime_artifacts,
    load_runtime_events,
    load_runtime_messages,
    load_runtime_run,
    load_work_item_state,
    record_runtime_artifact,
    upsert_runtime_run,
    upsert_work_item_state,
)


def _table_columns(db_path: Path, table_name: str) -> set[str]:
    with sqlite3.connect(db_path) as connection:
        return {str(row[1]) for row in connection.execute(f"PRAGMA table_info({table_name})").fetchall()}


def test_initialize_database_creates_control_plane_tables(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"

    initialize_database(db_path)

    assert {
        "run_id",
        "work_item_id",
        "role",
        "status",
        "started_at",
        "completed_at",
    }.issubset(_table_columns(db_path, "runtime_runs"))
    assert {
        "id",
        "run_id",
        "work_item_id",
        "event_type",
        "payload_json",
        "artifact_refs_json",
        "causation_id",
        "correlation_id",
    }.issubset(_table_columns(db_path, "runtime_events"))
    assert {
        "id",
        "sender_role",
        "recipient_role",
        "message_type",
        "status",
        "consumed_at",
    }.issubset(_table_columns(db_path, "runtime_messages"))
    assert {"artifact_id", "artifact_type", "uri", "content_sha256", "media_type"}.issubset(_table_columns(db_path, "runtime_artifacts"))
    assert {"work_item_id", "definition_path", "status", "current_run_id", "blocked_reason"}.issubset(_table_columns(db_path, "work_item_state"))


def test_runtime_events_are_append_only_and_loadable_by_run_and_work_item(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"

    first_id = append_runtime_event(
        db_path,
        RuntimeEventRecord(
            run_id="run-1",
            work_item_id="WI-MAINT-5A",
            event_type="runner.dispatch.started",
            actor="runtime",
            role="coding",
            payload={"attempt": 1, "nested": {"ok": True}},
            artifact_refs=("artifact-1",),
            causation_id="cause-1",
            correlation_id="corr-1",
            created_at="2026-05-27T10:00:00Z",
        ),
    )
    second_id = append_runtime_event(
        db_path,
        RuntimeEventRecord(
            run_id="run-1",
            work_item_id="WI-MAINT-5A",
            event_type="runner.dispatch.completed",
            actor="runtime",
            role="coding",
            payload={"status": "completed"},
            artifact_refs=("artifact-2",),
            causation_id=str(first_id),
            correlation_id="corr-1",
            created_at="2026-05-27T09:59:00Z",
        ),
    )

    events_by_run = load_runtime_events(db_path, run_id="run-1")
    events_by_work_item = load_runtime_events(db_path, work_item_id="WI-MAINT-5A")

    assert [event.id for event in events_by_run] == [first_id, second_id]
    assert [event.event_type for event in events_by_work_item] == [
        "runner.dispatch.started",
        "runner.dispatch.completed",
    ]
    assert events_by_run[0].payload == {"attempt": 1, "nested": {"ok": True}}
    assert events_by_run[0].artifact_refs == ("artifact-1",)
    assert events_by_run[1].causation_id == str(first_id)


def test_runtime_messages_preserve_roles_payload_and_artifact_refs(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"

    append_runtime_message(
        db_path,
        RuntimeMessageRecord(
            run_id="run-2",
            work_item_id="WI-MAINT-5A",
            sender_role="pm",
            recipient_role="coding",
            message_type="handoff.bundle.created",
            payload={"summary": "Implement schema only.", "ready": True},
            artifact_refs=("handoff-json", "handoff-md"),
            status="pending",
            causation_id="event-1",
            correlation_id="corr-2",
            created_at="2026-05-27T11:00:00Z",
        ),
    )
    append_runtime_message(
        db_path,
        RuntimeMessageRecord(
            run_id="run-2",
            work_item_id="WI-MAINT-5A",
            sender_role="coding",
            recipient_role="review",
            message_type="coding.result.submitted",
            payload={"result": "completed"},
            artifact_refs=("diff",),
            status="ready",
            correlation_id="corr-2",
            created_at="2026-05-27T10:30:00Z",
        ),
    )

    messages = load_runtime_messages(db_path, run_id="run-2")

    assert [(message.sender_role, message.recipient_role) for message in messages] == [("pm", "coding"), ("coding", "review")]
    assert messages[0].message_type == "handoff.bundle.created"
    assert messages[0].payload == {"summary": "Implement schema only.", "ready": True}
    assert messages[0].artifact_refs == ("handoff-json", "handoff-md")
    assert messages[0].status == "pending"
    assert messages[1].artifact_refs == ("diff",)


def test_runtime_payloads_reject_non_json_values(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"

    with pytest.raises(TypeError):
        append_runtime_event(
            db_path,
            RuntimeEventRecord(
                event_type="runner.dispatch.started",
                payload={"invalid": object()},
            ),
        )

    with pytest.raises(TypeError):
        append_runtime_message(
            db_path,
            RuntimeMessageRecord(
                sender_role="pm",
                recipient_role="coding",
                message_type="handoff.bundle.created",
                payload={"invalid": object()},
            ),
        )


def test_runtime_artifact_references_round_trip(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"

    record_runtime_artifact(
        db_path,
        RuntimeArtifactRecord(
            artifact_id="artifact-prompt",
            run_id="run-3",
            work_item_id="WI-MAINT-5A",
            artifact_type="rendered_prompt",
            uri=".agent_runtime/runs/run-3/prompt.md",
            content_sha256="abc123",
            media_type="text/markdown",
            created_at="2026-05-27T12:00:00Z",
        ),
    )

    artifacts = load_runtime_artifacts(db_path, run_id="run-3")

    assert len(artifacts) == 1
    assert artifacts[0].artifact_id == "artifact-prompt"
    assert artifacts[0].artifact_type == "rendered_prompt"
    assert artifacts[0].uri == ".agent_runtime/runs/run-3/prompt.md"
    assert artifacts[0].content_sha256 == "abc123"
    assert artifacts[0].media_type == "text/markdown"


def test_work_item_state_projection_upserts_without_file_moves(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"

    upsert_work_item_state(
        db_path,
        WorkItemStateRecord(
            work_item_id="WI-MAINT-5A",
            definition_path="work_items/ready/WI-MAINT-5A-control-plane-schema-foundation.md",
            status="ready",
            owner_role="coding",
        ),
    )
    upsert_work_item_state(
        db_path,
        WorkItemStateRecord(
            work_item_id="WI-MAINT-5A",
            definition_path="work_items/ready/WI-MAINT-5A-control-plane-schema-foundation.md",
            status="running",
            current_run_id="run-4",
            pr_number=209,
            owner_role="coding",
        ),
    )

    state = load_work_item_state(db_path, "WI-MAINT-5A")

    assert state is not None
    assert state.status == "running"
    assert state.current_run_id == "run-4"
    assert state.pr_number == 209
    assert state.definition_path == "work_items/ready/WI-MAINT-5A-control-plane-schema-foundation.md"


def test_runtime_runs_upsert_and_load(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"

    assert load_runtime_run(db_path, "run-1") is None

    upsert_runtime_run(
        db_path,
        RuntimeRunRecord(
            run_id="run-1",
            work_item_id="WI-MAINT-5A",
            role="coding",
            status="running",
            target_repo_root="/path/to/repo",
            branch_name="feature/branch",
            pr_number=123,
            started_at="2026-05-27T10:00:00Z",
        ),
    )

    run = load_runtime_run(db_path, "run-1")
    assert run is not None
    assert run.work_item_id == "WI-MAINT-5A"
    assert run.role == "coding"
    assert run.status == "running"
    assert run.target_repo_root == "/path/to/repo"
    assert run.branch_name == "feature/branch"
    assert run.pr_number == 123
    assert run.result_status is None
    assert run.result_summary is None
    assert run.started_at == "2026-05-27T10:00:00Z"
    assert run.completed_at is None

    upsert_runtime_run(
        db_path,
        RuntimeRunRecord(
            run_id="run-1",
            work_item_id="WI-MAINT-5A",
            role="coding",
            status="completed",
            target_repo_root="/path/to/repo",
            branch_name="feature/branch",
            pr_number=123,
            result_status="success",
            result_summary="Done",
            started_at="2026-05-27T10:00:00Z",
            completed_at="2026-05-27T11:00:00Z",
        ),
    )

    updated_run = load_runtime_run(db_path, "run-1")
    assert updated_run is not None
    assert updated_run.status == "completed"
    assert updated_run.result_status == "success"
    assert updated_run.result_summary == "Done"
    assert updated_run.completed_at == "2026-05-27T11:00:00Z"
