# ADR-005: Agent Runtime Repository Boundary

## Status

Accepted

## Date

2026-05-27

## Context

The repository currently contains both the Risk Manager product code and the agent delivery runtime:

- `src/` contains deterministic risk services, domain walkers, domain orchestrators, shared domain contracts, and product replay surfaces.
- `agent_runtime/` contains PM/spec/coding/review runner orchestration, handoff construction, worktree management, PR publication, drift scanning, runtime storage, and delivery telemetry.
- `docs/`, `prompts/`, `skills/`, `work_items/`, and `scripts/` contain a mix of domain canon, delivery canon, role instructions, manual invocation tooling, and drift/governance controls.

The current package configuration installs both `src*` and `agent_runtime*` from one Python project. That is convenient while the delivery runtime is immature, but it weakens the conceptual boundary between:

- the system being operated and changed
- the system that coordinates governed change

The intended split has been described informally as "run the bank" and "change the bank." That framing is useful, but it is too broad if applied as "risk-manager code versus agents." Some agents are product behavior: for example, `src/walkers/*` are domain interpretation surfaces and belong with the Risk Manager product. The separable component is the delivery runtime, not every agent-like object.

There is a second source of confusion: the repository currently tracks product code, work planning, delivery instructions, runtime execution state, and inter-agent handoff material close together. Those concerns operate on different planes. Mixing them makes it harder to tell whether a file is:

- product behavior
- governed delivery intent
- project operating procedure
- transient runtime communication
- durable execution evidence

The repository should keep source-controlled governance canon, but it should not treat the source tree as the live message bus for agent execution.

The runtime is also not fully generic today. It reads this repository's documentation, work-item lifecycle, prompts, skills, registry, and drift rules. Extracting it by moving directories immediately would create brittle cross-repository coupling and make routine delivery require synchronized changes across two repos.

## Decision

The repository will adopt the following boundary:

1. **Risk Manager remains the run-the-bank repository.**
   It owns product and domain behavior:
   - deterministic services under `src/modules/`
   - domain walkers under `src/walkers/`
   - domain orchestrators under `src/orchestrators/`
   - domain shared contracts under `src/shared/`
   - product fixtures, replay tests, and integration tests
   - domain PRDs, ADRs, methodology canon, and shared-infrastructure canon

2. **Agent Runtime is the change-the-bank runtime.**
   It owns governed delivery execution:
   - runner contracts and role dispatch
   - handoff-bundle construction and rendering
   - runtime-managed checkout and worktree ownership
   - PR, review, and CI ingestion
   - run state, run artifacts, and append-only execution history
   - delivery telemetry and audit events
   - generic drift-scanner framework and extension points

3. **Risk-manager-specific governance remains configuration or an agent pack, not hard-coded runtime behavior.**
   Repo-specific prompts, skills, work-item conventions, registry paths, and drift policies may stay in this repository initially. The runtime must consume them through explicit paths, configuration, or plugin-style adapters rather than assuming it is installed inside the Risk Manager repository.

4. **The split will be staged.**
   The first implementation step is not a physical repo extraction. The first step is to create a stable internal boundary:
   - `agent_runtime` must accept an explicit target repository root.
   - runtime code must avoid importing product modules from `src/`.
   - product code under `src/` must not import `agent_runtime`.
   - repo-specific drift and prompt behavior must be identifiable as Risk Manager configuration or adapters.
   - tests must prove the boundary before any separate repository is created.

5. **A physical `agent-runtime` repository may be created only after the boundary is proven inside this repo.**
   Until then, runtime modernization remains governed by the existing `WI-MAINT-*` work-item path and should not be treated as a packaging-only move.

6. **Delivery, operation, and inter-agent communication are separate planes.**
   The repository will distinguish:
   - **Product plane:** code and tests that define Risk Manager behavior.
   - **Governance/planning plane:** PRDs, ADRs, work-item definitions, roadmaps, and delivery canon that define what should be built and reviewed.
   - **Project-operation plane:** runbooks, manual operator procedures, setup, release, and maintenance instructions.
   - **Agent-runtime plane:** dispatch state, runner state, handoff bundles, review/CI snapshots, inter-agent messages, and run artifacts.

   Source control may own stable definitions for the first three planes. The agent-runtime plane should use explicit runtime storage and artifacts, with only stable schemas, policies, and templates tracked in git.

## Consequences

### Positive

- Product code remains deployable and reviewable without delivery-runtime dependencies.
- The domain walkers stay with the product, preserving the deterministic-core / agentic-domain-edge architecture.
- Runtime modernization can progress toward reuse without forcing premature cross-repo release management.
- Repo-specific governance can evolve into a portable agent pack or configuration layer over time.
- The extraction path creates testable seams before the operational cost of a second repository is introduced.
- Work planning, project operation, and inter-agent runtime communication become reviewable as different concerns instead of one blended workflow.

### Negative

- The repo will continue to contain both product and delivery-runtime code during the boundary-hardening phase.
- Some `agent_runtime` code must be refactored before extraction because it currently assumes in-repo `docs/`, `work_items/`, `prompts/`, `skills/`, and drift artifacts.
- Drift and governance tests will need to distinguish generic runtime behavior from Risk Manager policy.
- A later physical split will require packaging, CI, versioning, and local-development workflow decisions.
- Additional naming and storage discipline is required so agents do not write transient communication back into governed source-control surfaces.

## Alternatives considered

### Immediate two-repo split

Rejected for now. The runtime still has repo-specific assumptions about work items, prompts, skills, drift baselines, and documentation layout. Moving it immediately would convert those assumptions into cross-repo coupling instead of removing them.

### Keep everything permanently in one repository

Rejected as the long-term target. The runtime is already a delivery framework with concerns beyond the Risk Manager product. Keeping it permanently co-located would keep product delivery and delivery infrastructure unnecessarily entangled.

### Split all agents out of Risk Manager

Rejected. `src/walkers/*` are product-domain interpretation surfaces. They consume typed deterministic outputs and are part of the Risk Manager runtime contract. They should not move with the delivery runtime.

### Create a third repository immediately for prompts and governance packs

Deferred. A separate agent-pack repository may become useful, but the first priority is to make `agent_runtime` consume repo-specific governance through explicit configuration while keeping the Risk Manager pack in place.

## Follow-up

The extraction and control-plane work is governed by:

- `docs/delivery/plans/agent_runtime_repository_extraction_plan.md`
- `docs/delivery/plans/agent_runtime_control_plane_plan.md`

This ADR does not authorize implementation changes by itself. Concrete work must be decomposed into bounded `WI-MAINT-*` work items before coding.
