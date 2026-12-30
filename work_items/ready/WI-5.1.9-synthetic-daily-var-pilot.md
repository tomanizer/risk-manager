# WI-5.1.9

## Status

**READY** — Publish the existing Sterling Curve solo exercise as one reproducible, offline example. No blockers remain.

## Linked PRD

`docs/prds/phase-2/PRD-5.1-daily-risk-investigation-orchestrator-v2.md` governs the public entry point, run identity, saved results and methodology caveats. The worksheet is a downstream example outside the production UI and orchestrator contracts.

## Linked ADRs

ADR-001, ADR-002, ADR-003 and ADR-004 apply unchanged to the typed inputs, replay, evidence and pinned calendar.

## Linked shared infra

`docs/shared_infra/index.md`, `docs/shared_infra/telemetry.md` and `docs/shared_infra/adoption_matrix.md`. Use the existing workflow unchanged. No new shared infrastructure, adoption or migration.

## Purpose

Let one reviewer make a morning risk decision from fictional evidence, then judge whether the actual v2 result helps. Keep the exercise reproducible for another reader.

## Dependencies

WI-5.1.8 supplies the public v2 API and saved-result validation. WI-2.1.8 supplies control-row validation. Both are done on `main`.

## Scope and target area

- Add one discovery link in the root README. Put the self-contained `Pilot.html`, editable HTML, CSS and JavaScript, Python generator, fixed scenario inputs, usage instructions, separate debrief and optional browser checks in `examples/daily_var_pilot/`.
- Add focused Python integration and replay tests under `tests/`. Only the ready-to-open worksheet needs a generated copy in Git.

## Acceptance criteria

1. Open the blank worksheet from disk offline without a server or sign-in. Label the desk and data fictional and the reported one-day 99% VaR in GBP millions. Explain how to save and resume locally and when to read the debrief. Make no claims about production readiness, causes, time savings or analyst agreement.
2. Preserve the warm-up, ten chronological mornings over 69 business dates and separate post-cutoff correction. Each decision sees its original 60-date history, available controls and dated exhibits. Keep later information out of earlier decisions. D10R supersedes D10 without replacing it. Only D1 through D10 count.
3. Lock the initial call before revealing the actual result. Preserve missing checks, trust states, skipped stages, evidence and caveats. Keep the human-only notes separate from v2 inputs. Retain the final call, disagreement, usefulness, incomplete cases, local export and validated restore.
4. Document a clean-checkout rebuild and a read-only comparison. Use public `start_daily_run_v2` with explicit risk and control indexes for every release. Require no Git history, particular checkout SHA, external data, private files or machine-specific paths.

## Test intent, evidence and replay

- Rebuild all 12 cases from the tracked synthetic inputs. Validate saved results with `DailyRunResultV2.model_validate_json`, replay pinned packs, compare results and verify the correction link. Exercise missing or degraded evidence and blocked routing.
- Compare the regenerated packet and worksheet against the original `solo-1` baseline. Preserve `d6e2aed1f01b46307f253e32cbd25969c193f6e6` as source provenance. The original packet file SHA-256 is `d8aae16714dd8e8f26943fc1e2984b22d33722f2f2b94fa81ed950066e4230ca`. The worksheet SHA-256 is `ac0e1c0d2bea0e547c54ceb406793e690ab36bf4fc0959fbb6eb6787c24de9f5`. Test byte equality with the committed HTML and fail on drift.
- Provide portable optional browser checks for offline operation, reveal order, correction timing, export and restore, including malformed imports. Run them with disposable fictional answers and keep outputs local.

## Out of scope

No changes to v1, v2, services, walkers, run IDs, telemetry, shared fixtures or production UI. No attribution, `validated_daily_json()`, real data, uploads, grading or participant research. Exclude responses, local paths, internal notes, test logs and duplicate generated packs or results.

## Review focus and stop conditions

Check the public file list and embedded content, clean rebuild, chronological evidence and offline behaviour. Stop and return to PM if reproduction needs a contract change, the baseline differs or private material cannot be excluded. Never refresh expected values to hide a mismatch.

## Suggested agent

Coding Agent, followed by an independent Review Agent.
