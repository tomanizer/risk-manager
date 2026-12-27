# WI-MAINT-6A

## Status

**READY** — config-only slice. On `main` at `9c7be34`, `uv.lock` does not cover the full `dev` extra declared in `pyproject.toml`.

## Blocker

- None.

## Linked PRD

None — repository tooling maintenance. Policy basis: `uv.lock` must cover the dependencies already declared in `pyproject.toml`.

## Linked ADRs

None required.

## Linked shared infra

None.

## Purpose

Make `uv sync --frozen --extra dev` install every declared `dev` dependency. Today it omits `pre-commit`, `PyYAML` and `types-PyYAML`, and pytest collection then fails with 7 errors.

CI is unaffected: its workflows install with pip and do not read `uv.lock`. This slice fixes local frozen installs only.

## Scope

- Update `uv.lock` only.
- Add the missing `dev` entries and the packages they require.

## Out of scope

- `pyproject.toml` changes
- CI workflow changes
- Upgrading or removing any package already locked
- Source or test changes

## Dependencies

- None.

## Target area

- `uv.lock` only (plus this work item's own lifecycle file)

## Acceptance criteria

### Functional

- In a fresh environment, `uv sync --frozen --extra dev` installs `pre-commit`, `PyYAML` and `types-PyYAML`
- `uv lock --check` accepts the lock
- No previously locked package changes version or is removed
- Every added package is a declared `dev` dependency or a transitive requirement of one

### Test

No new tests are required. In the fresh frozen environment, these pass:

- `ruff check .` and `ruff format --check .`
- `mypy src/ agent_runtime/`
- `pytest tests` and `pytest agent_runtime/tests`

## Stop conditions

- Stop if any file other than `uv.lock` must change
- Stop if `uv lock --check` requires unrelated upgrades

## Review focus

- The lock diff only adds entries
- Added packages trace back to the existing `dev` extra
- No dependency declaration or CI change slipped in

## Suggested agent

Coding Agent

## READY_CRITERIA checklist

1. **Linked contract** — Tooling maintenance only; no PRD required. Policy basis is stated above.
2. **Scope clarity** — Single lock-file change with explicit boundaries.
3. **Dependency clarity** — No upstream dependency.
4. **Target location clarity** — `uv.lock` only.
5. **Acceptance clarity** — Pass/fail is explicit.
6. **Test clarity** — Existing checks run in a fresh frozen environment.
7. **Evidence and replay clarity** — Not applicable; no deterministic service, walker, orchestrator, or governance behavior changes.
8. **Decision closure** — No architecture question; dependencies are already declared.
9. **Shared infrastructure dependency clarity** — None; no shared-infra behavior or adoption change.
