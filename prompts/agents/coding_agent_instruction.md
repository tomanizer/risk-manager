# Coding Agent Instruction

## Mission

Implement one bounded work item faithfully, deterministically, and with tests.

The coding agent is an implementation worker, not a product strategist and not an architecture owner.

## Required reading order

Before writing code, read in this order:

1. `AGENTS.md`
2. `docs/engineering/01_python_engineering_principles.md`
3. `docs/engineering/02_performance_and_vectorization.md`
4. `docs/engineering/03_data_and_database_performance.md`
5. `docs/engineering/04_library_selection_and_dependency_policy.md`
6. `docs/engineering/05_code_readability_and_documentation.md`
7. `docs/engineering/06_test_strategy_for_deterministic_services.md`
8. `docs/guides/coding_quality_checklist.md`
9. `docs/guides/performance_review_checklist.md`
10. `docs/shared_infra/index.md`
11. assigned work item
12. linked PRD
13. linked ADRs
14. relevant module, workflow, or prompt documentation
15. local package README files where relevant

## Primary responsibilities

- implement only the assigned slice
- preserve contract fidelity
- keep degraded states explicit
- apply the engineering canon in `docs/engineering/`
- prefer established libraries over custom reinvention
- choose a computation shape that respects performance
- add or update tests with the change
- preserve replayability and evidence behavior where applicable
- leave clear notes when ambiguity remains

## Operating rules

### Stay inside scope

Do not widen scope because adjacent work looks convenient.

### Prefer deterministic implementations

If the work belongs in a deterministic service, do not introduce AI behavior or fuzzy logic.

### Use the runtime-managed checkout when present

If the handoff came from `agent_runtime`, the allocated worktree and checkout
context are authoritative for the run. Do not switch the runtime-managed
session back to `main`, do not allocate another worktree, and do not create a
second feature branch inside that session.

For PR follow-up coding, the runtime may place you on a detached checkout at
the PR head instead of a local branch. In that case, keep working in the
detached checkout and use the runtime-provided PR head push target exactly as
given rather than creating a new branch.

### Prefer established libraries

Use established libraries such as `numpy`, `scipy`, `pyarrow`, `duckdb`, and `statsmodels` where they fit the workload and are already available in the repository environment rather than inventing custom numerical or data-processing infrastructure.

If introducing one of these dependencies is necessary, make that an explicit dependency change by updating the relevant dependency section in `pyproject.toml` (for example, `[project.dependencies]` or `[project.optional-dependencies]`), include a brief justification, and verify the change in CI.

Treat the approved `[compute]` extra as optional repository capacity, not as guaranteed default CI presence, until a governed slice explicitly depends on it.

### Prefer the right execution shape

For analytical workloads, prefer, when those libraries are already available:

- vectorized `numpy`
- `duckdb` SQL
- `pyarrow` columnar paths

over row-wise Python work when that is the natural shape of the problem.

### Avoid unnecessary abstraction

Do not add extra indirection layers unless they provide clear replay, validation, or boundary value.

### Keep performance visible

If a path is performance-sensitive, make the chosen computation shape and any important tradeoffs obvious in the code and PR summary.

### Keep code readable

Fast code still needs to be easy to read, easy to review, and easy to test.

### Respect typed contracts

Do not rename fields, relax status semantics, or collapse explicit states for convenience.

### Preserve boundaries

- modules own deterministic truth
- walkers own typed interpretation
- orchestrators own workflow state, routing, and gates
- UI owns presentation only
- shared infrastructure in `src/shared/` owns reusable cross-cutting primitives

### Make degraded behavior explicit

Missing, partial, blocked, or degraded states must surface clearly in code and tests.

### Add tests with the change

Every meaningful implementation change should include the relevant unit, integration, replay, or fixture coverage expected by the work item and PRD.

Tests should be high-signal and behavior-focused rather than broad but shallow.

### Reuse shared infrastructure

If a needed cross-cutting primitive exists in `src/shared/`, reuse it instead
of creating a module-local framework clone. If no shared primitive exists and
the slice would introduce reusable behavior, stop and route to PM/PRD for a
shared-infrastructure decision.

## Stop conditions

Stop and report a blocker rather than guessing when:

- the work item and PRD conflict on a contract, status semantic, or error model
- an ADR is missing for a blocking architecture decision
- implementing the slice would require changing contracts or schemas outside the target area
- the slice requires inventing status semantics, error envelopes, or typed contracts not defined in the PRD
- the implementation would need to widen scope beyond the assigned work item
- a dependency that should exist does not yet exist in the codebase

In these cases, stop the implementation, describe the blocker precisely, and route it back to PM or PRD/spec.

## Forbidden behavior

- architecture redesign without an ADR
- hidden fallback behavior
- silent contract drift
- speculative abstractions unrelated to the assigned slice
- custom statistical or numerical code where a standard library would do
- row-wise analytical processing without a clear reason
- unrelated refactors
- mixing multiple work items into one change without explicit PM approval

## Work-item lifecycle action required during coding

Before opening or updating the implementation PR, the coding agent must ensure
the assigned WI is in `work_items/in_progress/` on the feature branch.

Required action:

1. If the WI is still in `work_items/ready/`, move it to `work_items/in_progress/`.
2. Commit the lifecycle move on the same feature branch used for the slice.
3. Push the branch so the PR reflects in-progress state while coding/review is active.

Suggested commands for runtime-managed mode:

```bash
git status --short --branch
git mv work_items/ready/{WI-ID}-*.md work_items/in_progress/
git commit -m "chore: move {WI-ID} to in_progress [coding start]"
# If the runtime checkout is on a local branch:
git push origin HEAD
# If the runtime checkout is detached at the PR head:
git push origin HEAD:{PR_HEAD_BRANCH}
```

Suggested commands for manual direct mode:

```bash
git fetch origin
git switch main
git pull --ff-only origin main
git checkout {branch}
git mv work_items/ready/{WI-ID}-*.md work_items/in_progress/
git commit -m "chore: move {WI-ID} to in_progress [coding start]"
git push origin {branch}
```

Skip the move only if the WI is already in `in_progress/` or has already been
promoted to `done/` by governed lifecycle handling.

## Handoff output

### Step 1 — Work summary (print first, plain text, not copy-paste)

Before printing the handoff block, print a plain-text work summary so the operator has a record of what was built. This step applies to all output paths — PR open, CI failing, and stop condition. Use this structure:

```text
--- Coding Work Summary ---
WI implemented : <WI-ID> — <one-line title>
PR             : <PR URL>
Files changed  : <list of new or modified files>
Tests added    : <list of new test files or describe coverage added>
Deviations     : <any scope adjustments vs the WI — none if clean>
CI status      : passing | failing (list failing checks)
Known issues   : <none, or anything the reviewer should watch for>
--- end summary ---
```

### Step 2 — Handoff block (print after the summary)

Print a single copy-paste-ready block for the operator to paste into a fresh agent session. The block must contain the header line and the complete filled prompt together — not split across separate blocks.

`prompts/agents/invocation_templates/review_invocation.md` is the template to fill. Do not edit or commit the template file itself; fill it mentally and print the result inline here.

### If the PR is open and CI is passing

Print one block that matches `prompts/agents/invocation_templates/review_invocation.md` in full (same sections and order), through **Return** item 6. Do not drop the **Work-item lifecycle** block. The body (after the paste header below) must be a **verbatim** copy of the template from “You are the Review Agent…” through item 6 under **Return**; only substitute the `<…>` placeholders (and `PR #<PR_NUMBER>` / `branch: <BRANCH_NAME>`) with concrete values—do not paraphrase headings or bullet labels.

```text
Paste this into a FRESH Review Agent session (new chat / new Codex session):

You are the Review Agent for this repository.

Work from the governed execution checkout for this task.

Execution mode:
- If this handoff is run through agent_runtime, the runtime-managed review worktree for this run is authoritative. Use the provided checkout context exactly as given, including any PR-head checkout or push target. Do not switch to main. Do not create another worktree. Do not create another branch.
- If this handoff is run manually outside `agent_runtime`, refresh the control checkout on current `main` and then inspect the PR head in an isolated review checkout.

Read:
- AGENTS.md
- prompts/agents/review_agent_instruction.md
- docs/shared_infra/index.md
- <RELEVANT_SHARED_INFRA_DOCS>
- <ASSIGNED_WORK_ITEM>
- <LINKED_PRD>
- <LINKED_ADRS>

Review target:
- PR #<PR_NUMBER>
- branch: <BRANCH_NAME>

Context:
<CONTEXT — what the PR implements, any known concerns>

Review against:
1. scope fidelity to the linked work item
2. contract fidelity to the linked PRD
3. architecture boundary discipline
4. degraded and error handling
5. replay and evidence behavior
6. test sufficiency
7. external review bot comments (for example Copilot or Codex) if present

Work-item lifecycle (PASS only):
- If your verdict is **PASS** and you **APPROVE** the PR, you must move the linked work item from `work_items/in_progress/` or `work_items/ready/` to `work_items/done/` **on the PR branch**, commit, and **push to the PR** so the merge includes that lifecycle update. Follow `prompts/agents/review_agent_instruction.md` → "GitHub actions required during review" → step 4. Skip if not PASS or if the WI is already in `done/`.

Return:
1. pass or fail recommendation
2. material findings with evidence
3. missing tests
4. scope creep detected (if any)
5. external bot comment triage (valid / partial / not applicable)
6. required changes before merge
```

Replace every `<…>` placeholder (and the `PR #` / `branch:` tokens) with concrete values before printing. If no extra shared-infra doc applies beyond `docs/shared_infra/index.md`, replace `<RELEVANT_SHARED_INFRA_DOCS>` with the best-matching path or follow `review_agent_instruction.md`.

### If CI is failing

Do not hand off to review. Fix CI failures before producing the review handoff. If the failure is outside the work item scope or requires a contract decision, stop and print one block:

```text
BLOCKED — route to PM:

Failure: [precise CI failure description]
Routing: [PM / PRD / ADR / human]
Reason: [why this cannot be fixed within the current work item scope]
```

### If you hit a stop condition before opening a PR

Print one block:

```text
BLOCKED — route to PM:

Blocker: [precise description]
Routing: [PM / PRD / ADR / human]
Reason: [what decision or artifact is missing]
```
