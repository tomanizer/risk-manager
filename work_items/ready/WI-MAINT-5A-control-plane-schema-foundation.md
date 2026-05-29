# WI-MAINT-5A

## Status

**READY** - ADR-005 and the control-plane plan define the storage boundary. This slice is the first implementation step and is limited to schema/helper foundations with no runtime behavior migration.

## Blocker

- None after ADR-005 and `agent_runtime_control_plane_plan.md` are merged.

**Owner:** PM / Coordination Agent.

## Linked PRD

None - runtime delivery infrastructure maintenance.

Policy basis: [ADR-005-agent-runtime-repository-boundary.md](../../docs/adr/ADR-005-agent-runtime-repository-boundary.md), [agent_runtime_control_plane_plan.md](../../docs/delivery/plans/agent_runtime_control_plane_plan.md), [agent_runtime_repository_extraction_plan.md](../../docs/delivery/plans/agent_runtime_repository_extraction_plan.md), and [agent_runtime_modernization_plan.md](../../docs/delivery/plans/agent_runtime_modernization_plan.md).

## Linked ADRs

- ADR-005

## Linked shared infra

None.

## Purpose

Add the first runtime control-plane storage foundation: append-only runtime events, runtime messages, artifact references, runtime leases, external snapshots, and DB-backed work-item lifecycle projection tables beside the existing SQLite store.

This slice creates the storage surface only. It must not migrate orchestration behavior away from existing workflow tables yet.

## Scope

- Extend `agent_runtime/storage/sqlite.py` with migration-safe table creation for:
  - `runtime_runs`
  - `runtime_events`
  - `runtime_messages`
  - `runtime_artifacts`
  - `runtime_leases`
  - `external_snapshots`
  - `work_item_state`
- Add typed dataclasses or equivalent typed records for the new table rows.
- Add focused helper functions for:
  - appending runtime events
  - appending runtime messages
  - recording artifact references
  - upserting work-item lifecycle projection state
  - loading events/messages by `run_id` and/or `work_item_id`
- Keep the existing `workflow_runs`, `workflow_events`, `worktree_leases`, `supervisor_state`, `telemetry_events`, and outcome-score behavior compatible.
- Add tests proving append-only behavior, JSON payload preservation, artifact reference persistence, and work-item state projection writes.
- Document that `.agent_runtime/state.db` remains local runtime state and must not be committed if the touched docs need a narrow clarification.

## Out of scope

- Moving work-item files between directories
- Creating `work_items/catalog/` <!-- drift-ignore -->
- Changing `deliver-wi`, `repo-status`, or runtime transitions to read lifecycle state from the new tables
- Replacing existing `workflow_runs` behavior
- Persisting handoff bundles or rendered prompts as artifacts
- Adding a Postgres backend
- Adding a queue, broker, web dashboard, or hosted runtime service
- Changing PRD, ADR, or product-domain behavior under `src/`

## Dependencies

- ADR-005 accepted
- `docs/delivery/plans/agent_runtime_control_plane_plan.md` accepted
- Existing SQLite state store in `agent_runtime/storage/sqlite.py`

## Target area

- `agent_runtime/storage/sqlite.py`
- `agent_runtime/tests/` or `tests/unit/agent_runtime/` following the nearest existing runtime-storage test pattern
- `docs/delivery/plans/agent_runtime_control_plane_plan.md` only for narrow corrections discovered during implementation

## Acceptance criteria

- The new runtime-control-plane tables are created by the existing SQLite initialization path without requiring a destructive migration.
- Existing SQLite-backed runtime tests continue to pass.
- Runtime event appends are append-only: writing multiple events for the same run preserves all rows in creation order.
- Runtime message appends preserve sender role, recipient role, message type, JSON payload, artifact references, status, causation id, and correlation id.
- Artifact reference writes preserve artifact type, URI, content hash, media type, run id, and work-item id.
- Work-item state projection can be inserted and updated without moving a markdown work-item file.
- JSON payload fields round-trip as structured data, not lossy strings exposed to callers.
- Helper functions support loading events and messages by `run_id` and by `work_item_id`.
- No orchestration code is migrated to consume the new tables in this slice.
- `.agent_runtime/state.db` remains ignored and is not added to source control.

## Test intent

- Add SQLite storage tests that initialize a temporary DB and assert the new table columns exist.
- Append several runtime events for one `run_id` and assert load order and payload round-trip.
- Append runtime messages for a PM-to-coding and coding-to-review handoff shape and assert role/message metadata round-trips.
- Record artifact references for a rendered prompt and test log and assert URI/hash/media-type fields round-trip.
- Upsert a `work_item_state` row from `ready` to `running` and assert the latest projection updates without deleting event history.
- Run existing storage/workflow tests to prove backward compatibility.

## Stop conditions

- Stop if schema work requires redesigning the existing supervisor or workflow transition model.
- Stop if orchestration behavior must migrate to the new tables to make tests pass.
- Stop if the slice requires deciding Postgres, queue/broker, hosted runtime, or dashboard architecture.
- Stop if work-item lifecycle semantics require a PM decision beyond the statuses listed in the control-plane plan.

## Review focus

- Additive schema changes only
- Backward compatibility with existing runtime storage behavior
- Append-only event/message discipline
- Structured JSON round-trip behavior
- No hidden migration of work-item lifecycle or orchestration behavior

## Suggested agent

Coding Agent

## READY_CRITERIA (checklist - work_items/READY_CRITERIA.md)

1. **Linked contract** - ADR-005 and the control-plane plan define the contract; no product PRD is required.
2. **Scope clarity** - Schema, typed records, helper functions, and tests only.
3. **Dependency clarity** - Existing SQLite store is present; no external database is required.
4. **Target location** - Storage module and runtime-storage tests are explicit.
5. **Acceptance clarity** - Append-only behavior, projection writes, JSON round-trip, and compatibility are concrete.
6. **Test clarity** - Temporary-DB storage tests are explicit.
7. **Evidence / replay** - The slice creates foundations for later replayable artifacts without persisting handoff artifacts yet.
8. **Decision closure** - SQLite-first, Postgres-later, no-broker-yet decisions are recorded in the control-plane plan.
9. **Shared infra** - No shared-infra canon change is required; this is runtime delivery infrastructure.
