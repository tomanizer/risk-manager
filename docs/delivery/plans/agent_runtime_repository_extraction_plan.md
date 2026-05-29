# Agent Runtime Repository Extraction Plan

## Document Status

- Initiative: `agent-runtime-repository-extraction`
- Status: Draft plan
- Owner: PM / Coordination Agent
- Linked ADR: [ADR-005](../../adr/ADR-005-agent-runtime-repository-boundary.md)
- Related initiative: [agent_runtime_modernization_plan.md](./agent_runtime_modernization_plan.md)
- Related control-plane plan: [agent_runtime_control_plane_plan.md](./agent_runtime_control_plane_plan.md)
- Last updated: `2026-05-27`

## 1. Purpose

Prepare the repository for a future split between:

- **Risk Manager** as the run-the-bank product repository
- **Agent Runtime** as the change-the-bank delivery runtime

The goal is not to move directories first. The goal is to create and verify a boundary that makes a later physical extraction low-risk.

## 2. Target Ownership Model

### Risk Manager repository owns

- `src/modules/`
- `src/walkers/`
- `src/orchestrators/`
- `src/shared/`
- `fixtures/`
- product tests under `tests/`
- domain PRDs, ADRs, methodology canon, roadmap, registry, and shared-infrastructure canon
- Risk Manager work items and lifecycle state
- Risk Manager prompts, skills, and drift policy until an agent-pack split is explicitly approved

### Agent Runtime repository eventually owns

- runner contracts and dispatch
- PM/spec/coding/review/drift runner surfaces
- handoff-bundle builder and renderers
- runtime checkout/worktree management
- PR, review, and CI ingestion
- runtime storage, artifacts, and execution history
- runtime telemetry and audit event helpers
- generic drift framework and scanner extension interfaces

### Risk Manager agent pack owns

Initially this remains in the Risk Manager repository. It may later become its own package or repository.

- role prompts and invocation templates
- repo-specific skills
- work-item schema and lifecycle policy
- registry paths and governance-source paths
- repo-specific drift scanner configuration and baselines

## 2A. Plane Separation Model

The extraction is not only a repository split. It is a separation of planes.

### Product plane

Purpose:

- define and verify Risk Manager behavior

Examples:

- `src/`
- `fixtures/`
- product unit, integration, and replay tests
- product API contracts

Storage rule:

- tracked in the Risk Manager repository

### Governance and planning plane

Purpose:

- define what should be built, why it is valid, and how review should judge it

Examples:

- PRDs
- ADRs
- work-item definitions
- roadmaps
- delivery canon
- acceptance criteria and stop conditions

Storage rule:

- stable governed definitions may be tracked in git
- lifecycle movement should be explicit and reviewable
- this plane is not a live agent message bus

### Project-operation plane

Purpose:

- explain how humans and tools operate the repository and project

Examples:

- runbooks
- setup instructions
- manual invocation docs
- release and maintenance procedures

Storage rule:

- stable operator procedures may be tracked in git
- run-specific status should not be encoded as prose edits unless it is a deliberate governance update

### Agent-runtime communication plane

Purpose:

- coordinate runtime execution between agents, tools, PRs, checks, and human gates

Examples:

- handoff bundles
- runner dispatch state
- PR and CI snapshots
- review-thread snapshots
- inter-agent messages
- run artifacts
- append-only execution history

Storage rule:

- live runtime state belongs in explicit runtime storage or artifacts
- schemas, templates, and policy may be tracked in git
- transient handoffs and execution messages should not be committed as source canon

This model is intended to remove the current ambiguity where `work_items/`, runtime metadata, prompts, and source code can appear to be one blended mechanism for planning, implementation, project operation, and inter-agent communication. The detailed storage and migration design for that separation lives in [agent_runtime_control_plane_plan.md](./agent_runtime_control_plane_plan.md).

## 3. Boundary Rules

1. Product code under `src/` must not import `agent_runtime`.
2. `agent_runtime` must not import product modules from `src/`.
3. Runtime behavior must accept an explicit target repository root instead of assuming the current Python package root is the target repo.
4. Runtime code may read target-repo files through configured paths, but generic runtime modules must not hard-code Risk Manager policy.
5. Risk Manager prompts, skills, and drift policies must be treated as target-repo data or adapters.
6. Agent-to-agent communication and run-specific execution state must not be stored as ordinary source-control work-item prose.
7. Physical repo extraction must not happen until the internal package boundary is enforced by tests.

## 4. Extraction Phases

### Phase 0 - Boundary Audit

Purpose: establish the current coupling map.

Scope:

- inventory imports between `src/`, `agent_runtime/`, `scripts/`, tests, prompts, and skills
- classify each coupling as product, runtime, or Risk Manager agent-pack behavior
- classify tracked content by plane: product, governance/planning, project-operation, or agent-runtime communication
- identify runtime code that assumes in-repo `docs/`, `work_items/`, `prompts/`, `skills/`, registry, or artifact paths
- identify any transient handoff or execution-state files that should move out of source-control canon

Exit criteria:

- a reviewed coupling report exists
- each coupling has an owner category
- each tracked workflow surface has a plane classification
- the first boundary-hardening work items are ready

### Phase 1 - Runtime Repo-Root Abstraction

Purpose: make `agent_runtime` operate on an explicit target repository root.

Scope:

- introduce or standardize a runtime target-repo context object
- route handoff-bundle, work-item discovery, prompt loading, drift scans, PR publication, and artifact paths through that context
- preserve current CLI behavior by defaulting to the current repository when no explicit target root is supplied

Exit criteria:

- existing manual and runtime flows still work in this repo
- tests cover non-default target-root behavior using temporary repositories
- no product code imports `agent_runtime`

### Phase 2 - Agent-Pack Boundary

Purpose: separate generic runtime mechanics from Risk Manager governance data.

Scope:

- define the minimum agent-pack shape consumed by the runtime
- treat prompts, skills, work-item conventions, and drift policy as target-repo configuration
- keep the Risk Manager agent pack in this repository initially
- remove hard-coded Risk Manager paths from generic runtime modules where practical

Exit criteria:

- runtime tests can execute against a small synthetic agent pack
- Risk Manager-specific prompt and drift behavior remains covered by repo-local tests
- generic runtime modules no longer need to know Risk Manager PRD or work-item naming beyond configured rules

### Phase 3 - Packaging Split Preparation

Purpose: make the codebase mechanically ready for a separate `agent-runtime` repo.

Scope:

- split packaging metadata so `agent_runtime` and Risk Manager product code can be built independently
- define local development installation flow
- define CI matrix for product tests, runtime tests, and integrated Risk Manager agent-pack tests
- decide versioning and compatibility policy between Risk Manager and Agent Runtime

Exit criteria:

- product tests can run without installing runtime extras
- runtime tests can run without importing product modules
- integrated tests cover Risk Manager using the runtime as an installed dependency or local path dependency

### Phase 4 - Physical Extraction

Purpose: move Agent Runtime to its own repository after the boundary is proven.

Scope:

- create `agent-runtime` repository
- preserve history where practical
- publish or path-install runtime package for Risk Manager
- update Risk Manager CI and developer setup
- keep a rollback path until the integrated test suite is stable

Exit criteria:

- Risk Manager CI is green using external Agent Runtime
- Agent Runtime CI is green independently
- runtime release notes or version pins explain the compatibility boundary

## 5. Non-Goals

- Moving `src/walkers/` out of Risk Manager
- Changing Risk Manager domain contracts as part of the split
- Replacing repo-local work items with GitHub issues
- Moving prompts and skills into a separate repository before the runtime can consume them as explicit configuration
- Introducing auto-merge or autonomous execution policy changes

## 6. Initial Work-Item Candidates

These are planning candidates only. They must be reviewed by PM / Issue Planner before implementation.

### WI-MAINT-4A - Agent Runtime Boundary Audit

Purpose:

- produce a coupling and plane-separation map for `agent_runtime`, `src`, scripts, prompts, skills, tests, work items, and drift artifacts

Target area:

- docs/delivery/plans/
- agent_runtime/drift/architecture_boundaries.py
- tests covering import-boundary reporting, if needed

Acceptance focus:

- every major workflow surface is classified as product, governance/planning, project-operation, or agent-runtime communication
- transient execution state is identified separately from stable source-controlled definitions

### WI-MAINT-4B - Target Repository Context

Purpose:

- introduce a shared runtime context for target repository paths and route core runtime file access through it

Target area:

- agent_runtime/config/
- agent_runtime/handoff_bundle.py
- agent_runtime/runners/prompt_loader.py
- agent_runtime/orchestrator/
- agent_runtime/tests/

### WI-MAINT-4C - Agent-Pack Configuration Surface

Purpose:

- define how the runtime discovers prompts, skills, work-item lifecycle directories, and drift policy from the target repo

Target area:

- agent_runtime/config/
- agent_runtime/runners/
- agent_runtime/drift/
- scripts/invoke.py
- tests/unit/agent_runtime/

### WI-MAINT-4D - Independent Packaging Preparation

Purpose:

- prepare packaging and CI so the product and runtime can be installed and tested independently before physical extraction

Target area:

- pyproject.toml
- requirements / lockfiles
- CI workflows
- README / developer setup docs

## 7. Governance Notes

- Runtime extraction is a delivery-infrastructure initiative and should use `WI-MAINT-*` work items.
- The PM -> Issue Planner -> Coding -> Review relay remains in force.
- Runtime-managed execution should not become the default executor for extraction work until the boundary and artifact model are stable enough to make failures diagnosable.
- Any decision to create a third `risk-manager-agent-pack` repository requires a separate ADR or an explicit update to ADR-005.
