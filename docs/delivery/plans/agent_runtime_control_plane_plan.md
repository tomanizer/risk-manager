# Agent Runtime Control Plane Plan

## Document Status

- Initiative: `agent-runtime-control-plane`
- Status: Draft plan
- Owner: PM / Coordination Agent
- Linked ADR: [ADR-005](../../adr/ADR-005-agent-runtime-repository-boundary.md)
- Related plans:
  - [agent_runtime_modernization_plan.md](./agent_runtime_modernization_plan.md)
  - [agent_runtime_repository_extraction_plan.md](./agent_runtime_repository_extraction_plan.md)
- Last updated: `2026-05-27`

## 1. Problem Statement

The repository currently uses source-controlled files for several different jobs:

- product code and tests
- PRDs, ADRs, roadmap, registry, and methodology canon
- work-item definitions and lifecycle state
- manual invocation prompts and skills
- runtime state, handoff context, and drift artifacts

This creates ambiguity. A file movement under `work_items/` can mean a governed planning change, a runtime state transition, an agent handoff, or project-operation bookkeeping. Those are different concerns and should not share one mechanism.

The desired control-plane model is:

- git stores stable governed definitions
- the runtime database stores live coordination and lifecycle state
- the artifact store stores durable execution evidence
- GitHub mirrors selected state for collaboration, but is not the sole source of runtime truth

## 2. Design Principles

1. **Source control is canon, not a message bus.**
   Git should store stable intent and reviewed changes, not transient inter-agent messages.

2. **Work-item files are contracts, not state machines.**
   A work-item markdown file should define the work. Its live status should be stored in the runtime control plane.

3. **Runtime state is append-only first, latest-state second.**
   The system should preserve events and messages, then derive current status from them or keep current-status tables as projections.

4. **Local-first, cloud-ready.**
   SQLite should be the default implementation while the system is single-operator and repo-local. The schema and APIs should be designed so a later Postgres backend can replace SQLite without changing agent behavior.

5. **Artifacts are referenced, not embedded.**
   Large rendered prompts, agent responses, logs, diffs, check outputs, and review bundles should live as artifact files or object-store entries referenced by database rows.

6. **Human gates remain explicit.**
   Moving state out of git must not weaken the PM -> Coding -> Review -> Human merge relay.

## 3. Target Plane Ownership

### Git: governed canon

Tracked in git:

- product code under `src/`
- fixtures and product tests
- PRDs, ADRs, roadmap, registry, methodology, and shared-infra canon
- stable work-item definitions
- stable prompt templates, skills, and policy schemas
- migration scripts and runtime schema definitions

Not tracked in git:

- live work-item status
- current run state
- handoff instances
- inter-agent messages
- PR/CI/review snapshots
- transient generated prompt outputs
- local runtime database files

### Runtime database: control plane

Stored in SQLite first, Postgres-compatible later:

- work-item lifecycle state
- runs
- events
- messages
- leases and locks
- human gates and decisions
- external-system snapshots
- artifact references
- latest-state projections

### Artifact store: execution evidence

Stored under `.agent_runtime/runs/<run_id>/` locally first, object storage later:

- rendered handoff bundles
- rendered prompts
- agent input/output transcripts where policy permits
- patch/diff snapshots
- test and check logs
- review and CI bundles
- final run summaries

### GitHub: collaboration mirror

GitHub remains useful for:

- PR review
- CI checks
- human discussion
- optional issue or project-board visibility

GitHub should mirror selected runtime state, not replace the runtime state store.

## 4. Work-Item Model

### Current model

The current directory structure encodes lifecycle state:

- `work_items/ready/`
- `work_items/in_progress/`
- `work_items/blocked/`
- `work_items/done/`
- `work_items/archived/`

This makes lifecycle state part of the git diff. It also means an agent may need a PR or commit just to record that a work item moved from ready to in progress.

### Target model

Work-item files become stable planning contracts:

```text
work_items/
  catalog/
    WI-4.3.2-time-series-walker-contracts.md
    WI-MAINT-4A-agent-runtime-boundary-audit.md
  archived/
    WI-EXAMPLE-template.md
  README.md
  READY_CRITERIA.md
```

The runtime database stores lifecycle state:

```text
work_item_state
  work_item_id
  definition_path
  status
  current_run_id
  pr_number
  owner_role
  blocked_reason
  updated_at
```

Valid status values should initially be:

- `proposed`
- `ready`
- `running`
- `blocked`
- `review`
- `done`
- `archived`

The directory-based lifecycle can remain during migration, but it becomes a legacy projection until tools no longer depend on it.

## 5. Runtime Data Model

The runtime control plane should be event-sourced enough to preserve history, but simple enough to operate locally.

### Core tables

```text
runtime_runs
  run_id
  work_item_id
  role
  status
  started_at
  completed_at
  target_repo_root
  branch_name
  pr_number
  result_status
  result_summary
```

```text
runtime_events
  id
  run_id
  work_item_id
  event_type
  actor
  role
  payload_json
  artifact_refs_json
  causation_id
  correlation_id
  created_at
```

```text
runtime_messages
  id
  run_id
  work_item_id
  sender_role
  recipient_role
  message_type
  payload_json
  artifact_refs_json
  status
  causation_id
  correlation_id
  created_at
  consumed_at
```

```text
runtime_artifacts
  artifact_id
  run_id
  work_item_id
  artifact_type
  uri
  content_sha256
  media_type
  created_at
```

```text
runtime_leases
  lease_id
  run_id
  work_item_id
  lease_type
  resource
  status
  acquired_at
  released_at
```

```text
external_snapshots
  snapshot_id
  run_id
  work_item_id
  source
  external_id
  payload_json
  captured_at
```

### Projection tables

Projection tables keep common queries cheap:

- `work_item_state`
- `supervisor_state`
- `latest_pr_state`
- `latest_ci_state`

Projection tables may be updated transactionally when events are appended. They should not be the only record of what happened.

## 6. Message Types

Initial runtime message/event types should be explicit and small.

Planning:

- `work_item.definition_registered`
- `work_item.state_changed`
- `pm.assessment.created`
- `issue_planner.items_created`

Handoff:

- `handoff.bundle.created`
- `handoff.prompt.rendered`
- `human.gate.required`
- `human.decision.recorded`

Execution:

- `runner.dispatch.requested`
- `runner.dispatch.started`
- `runner.dispatch.completed`
- `runner.dispatch.failed`
- `coding.result.submitted`
- `review.findings.created`

External snapshots:

- `github.pr.snapshot_captured`
- `github.review_threads.snapshot_captured`
- `github.ci.snapshot_captured`

Lifecycle:

- `pr.opened`
- `pr.updated`
- `pr.ready_for_review`
- `pr.merged`
- `work_item.completed`
- `work_item.blocked`

## 7. Storage Backend Strategy

### Default: SQLite

Use SQLite for the first implementation because:

- it already exists in `.agent_runtime/state.db`
- it has low operator burden
- it is deterministic and easy to inspect
- it is sufficient for one operator or one local runtime supervisor
- it supports transactional appends and simple projections

The SQLite database must remain gitignored.

### Future: Postgres

Add Postgres only when one or more are true:

- multiple machines need to coordinate
- multiple runtime supervisors can run concurrently
- a hosted dashboard needs live state
- cloud-hosted agents need shared state
- local SQLite backup/export is no longer sufficient

The application code should depend on a storage interface rather than importing SQLite helpers directly from orchestration code.

### Not yet: queue or broker

Do not add Kafka, Redis Streams, SQS, or similar broker infrastructure until database-backed polling or notification has become a proven bottleneck. A transactional database is the simpler first message bus.

## 8. Gitignore and Persistence Rules

Runtime state should live under `.agent_runtime/` by default:

```text
.agent_runtime/state.db
.agent_runtime/runs/
.agent_runtime/tmp/
.agent_runtime/exports/
```

These paths should not be committed except for intentionally tracked documentation placeholders such as README files.

If an execution summary becomes a governance record, promote it deliberately into `docs/`, a PR comment, or another reviewed surface. Do not commit raw runtime state as a side effect.

## 9. Migration Phases

### Phase 0 - Freeze the semantics

Purpose:

- document that file-based work-item directories are legacy lifecycle projections
- define git, database, and artifact-store responsibilities

Exit criteria:

- ADR and plan are accepted
- no code behavior changes yet

### Phase 1 - Add control-plane schema

Purpose:

- add the new tables beside the existing SQLite schema
- keep current runtime behavior working

Scope:

- add storage dataclasses and append/load helpers
- add migration-safe table creation
- add unit tests for event append, message append, artifact references, and work-item state projections

Exit criteria:

- tests prove append-only behavior
- existing workflow tables still work
- `.agent_runtime/state.db` remains untracked

### Phase 2 - Register work-item definitions

Purpose:

- create DB rows for existing work-item markdown contracts without moving files yet

Scope:

- scan `work_items/ready/`, `in_progress/`, `blocked/`, `done/`, and `archived/`
- register each file as a work-item definition
- infer initial lifecycle state from current directory only as a migration input
- write `work_item_state` rows

Exit criteria:

- runtime can list ready work from DB state
- current directory layout still works as a fallback
- drift detects mismatches between file-derived state and DB state during the transition

### Phase 3 - Move lifecycle transitions to DB

Purpose:

- stop using git file moves as the primary state transition mechanism

Scope:

- PM/runtime actions update `work_item_state`
- lifecycle transitions append `work_item.state_changed` events
- runtime handoffs reference `definition_path` instead of lifecycle directory path semantics
- GitHub PR descriptions/comments can mirror state changes

Exit criteria:

- assigning work does not require moving a markdown file to `in_progress/`
- completing work does not require moving a markdown file to `done/`
- manual and runtime flows can both read the same DB lifecycle state

### Phase 4 - Flatten work-item definitions

Purpose:

- remove lifecycle meaning from work-item paths after tools no longer depend on it

Scope:

- introduce `work_items/catalog/` <!-- drift-ignore -->
- move active definitions into catalog in one governed PR
- keep `archived/` for superseded examples or retired work
- update docs, skills, prompts, and drift checks

Exit criteria:

- `work_items/ready/`, `in_progress/`, `blocked/`, and `done/` are removed or retained only as compatibility shims
- lifecycle comes only from DB state and events
- drift no longer treats directory placement as authoritative lifecycle state

### Phase 5 - Optional cloud backend

Purpose:

- support multi-agent or hosted operation

Scope:

- add a Postgres storage backend behind the same runtime storage interface
- add configuration for local SQLite vs remote Postgres
- add export/import tooling for local-to-cloud migration

Exit criteria:

- local SQLite remains the default
- cloud backend is opt-in
- integrated tests prove equivalent behavior across storage backends where practical

## 10. Documentation Changes Required

Update these docs during the migration:

- `work_items/README.md`
- `work_items/READY_CRITERIA.md`
- `AGENTS.md`
- `docs/guides/agent_framework.md`
- `docs/guides/overnight_agent_runbook.md`
- `docs/guides/agent_workflow_guide.md`
- `agent_runtime/README.md`
- `agent_runtime/manual_supervisor_workflow.md`
- `skills/deliver-wi/SKILL.md`
- `skills/repo-status/SKILL.md`
- `skills/babysit/SKILL.md` only if PR lifecycle mirroring changes

The first documentation update should state the transitional rule:

> Work-item markdown files define governed work contracts. During migration, lifecycle directories remain supported as a legacy projection. The runtime control plane will become authoritative for live lifecycle state.

## 11. Risks and Mitigations

### Risk: local DB loss

Mitigation:

- keep source-of-truth work-item definitions in git
- export run summaries and important evidence artifacts
- add backup/export commands before relying on DB-only state for important decisions

### Risk: state drift between DB and git

Mitigation:

- append events for all transitions
- add drift checks comparing DB state to known PR/work-item definitions
- make state reconciliation an explicit PM/runtime operation

### Risk: hidden coupling to old lifecycle directories

Mitigation:

- add tests that consume work items through `definition_path` and DB state
- keep compatibility shims until all prompts, skills, and runtime code are migrated

### Risk: cloud backend too early

Mitigation:

- build storage interfaces now
- keep SQLite default
- add Postgres only after concurrency or hosting needs are real

### Risk: agents treat DB state as governance canon

Mitigation:

- keep PRDs, ADRs, and work-item definitions in git
- make DB state reference definition paths and commit SHAs where appropriate
- require human-reviewed PRs for changes to governed intent

## 12. Initial Work-Item Candidates

These are planning candidates only. PM / Issue Planner should convert them into bounded implementation-ready work items before coding.

### WI-MAINT-5A - Control Plane Schema Foundation

Purpose:

- add runtime events, messages, artifacts, leases, and work-item state tables beside the existing SQLite store

Target area:

- `agent_runtime/storage/`
- `agent_runtime/tests/`
- `docs/delivery/plans/`

Acceptance focus:

- append-only event and message writes are tested
- work-item state projection writes are tested
- existing runtime SQLite behavior remains compatible

Materialized work item:

- [WI-MAINT-5A-control-plane-schema-foundation.md](../../../work_items/ready/WI-MAINT-5A-control-plane-schema-foundation.md)

### WI-MAINT-5B - Work-Item Definition Registry

Purpose:

- register existing work-item markdown files as definitions and initialize DB lifecycle state from current directories

Target area:

- `agent_runtime/orchestrator/work_item_registry.py`
- `agent_runtime/orchestrator/work_item_state.py`
- `agent_runtime/tests/`
- `work_items/README.md`

Acceptance focus:

- runtime can list ready/running/blocked/done state from DB
- directory-derived state remains a migration fallback
- no source file movement is required for runtime state changes

### WI-MAINT-5C - Runtime Handoffs as Messages and Artifacts

Purpose:

- store handoff bundles, rendered prompts, and agent results as runtime messages plus artifact references

Target area:

- `agent_runtime/handoff_bundle.py`
- `agent_runtime/orchestrator/execution.py`
- `agent_runtime/runners/`
- `.agent_runtime/` artifact layout docs

Acceptance focus:

- each dispatch appends a handoff message
- rendered prompt and bundle artifacts are written under a run directory
- runner completion appends a result message/event

### WI-MAINT-5D - Lifecycle Transitions From DB

Purpose:

- make lifecycle transitions update runtime state instead of requiring markdown file moves

Target area:

- `agent_runtime/orchestrator/transitions.py`
- `agent_runtime/orchestrator/graph.py`
- `skills/deliver-wi/SKILL.md`
- `skills/repo-status/SKILL.md`
- `work_items/READY_CRITERIA.md`

Acceptance focus:

- assigning, blocking, reviewing, and completing work append lifecycle events
- repo-status can read lifecycle state from DB
- documentation marks lifecycle directories as legacy projection during transition

### WI-MAINT-5E - Work-Item Catalog Flattening

Purpose:

- move stable active work-item definitions into `work_items/catalog/` after DB lifecycle state is authoritative <!-- drift-ignore -->

Target area:

- `work_items/`
- `agent_runtime/drift/`
- prompts and skills that reference lifecycle directories

Acceptance focus:

- no runtime behavior depends on `ready/`, `in_progress/`, `blocked/`, or `done/`
- drift checks validate definition presence separately from lifecycle state
- archive behavior remains explicit for superseded definitions

## 13. Open Questions

1. Should local runtime state include a periodic export command before lifecycle directories are deprecated?
2. Should `work_item_state` reference the commit SHA of the definition file used for each run?
3. Should GitHub issue/project status mirror DB lifecycle state, and if so, which fields are mirrored?
4. Should the first Postgres backend use SQLAlchemy or a minimal repository-owned storage interface?
5. How much agent transcript content may be stored as artifacts under local policy?

None of these questions block Phase 1. They must be resolved before Phase 4 or Phase 5.
