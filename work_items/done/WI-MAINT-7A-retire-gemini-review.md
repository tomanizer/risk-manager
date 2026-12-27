# WI-MAINT-7A

## Status

**DONE** - Merged to `main` on 2026-12-27 as df99832: [PR #228](https://github.com/tomanizer/risk-manager/pull/228). CI passed before the merge. An independent agent review passed at 6bf93cc. After it, 58cabcb changed two labels in the babysit skill and its mirrors to headings, and the final commit 26786d9 merged `main`. Both had CI and Codex checks but no separate agent review, which the new procedure asks for on the final commit. The Codex review of the final commit, a merge of `main`, had no findings and completed about 40 seconds after the merge. Agent and Codex reviews are model output, not human approval.

## Blocker

- None. Work complete.

## Linked PRD

None - review workflow maintenance.

Policy basis: repository owner decision, 2026-12-27, verbatim: "there is no more gmini review. we need to change this gooogle retired gemini review".

## Linked ADRs

None required.

## Linked shared infra

None.

## Purpose

Remove the Gemini code-review step from the repository's review procedure. The draft-stage gate in the `babysit` skill waits for a review that no longer arrives, so it can never pass.

## Scope

- Replace the draft-stage Gemini gate in `skills/babysit/SKILL.md`: a draft PR is marked ready when CI passes and the independent review agent has reported PASS.
- After ready, wait at most 15 minutes for external review bots. Codex responded on every PR in #210-#227. Copilot did not appear on any of them; it is still checked because it reviewed earlier PRs (last on #209). If no bot responds, report that and leave the merge decision to the human.
- Require a valid independent PASS for the current head in every PR state; a source or test change after the PASS needs a new verdict.
- Describe the Codex review shapes observed on PRs #210-#227.
- Regenerate the skill mirrors, the skill READMEs, and the generated skills section in `AGENTS.md`.
- Replace "Gemini and Copilot" review wording in the instruction, guide, prompt, and presentation files with wording that does not depend on one bot.

## Out of scope

- Gemini API provider settings in `agent_runtime/config`, `.env.example`, and their tests (a different product)
- Historical records: completed work items and past audit reports
- The drift scanner and its workflow
- Editing or deleting `GEMINI.md` or `.gemini/styleguide.md`. Both stay unchanged. They are out of date, because they still describe Gemini as a reviewer, and they await an owner decision.
- Runtime-managed mode. In `agent_runtime/orchestrator/transitions.py` (lines 366-381), a draft PR with no bot feedback goes to `WAIT_FOR_REVIEWS`, whatever its CI state, so no independent review starts. A draft goes to `RUN_REVIEW` only when it has new review comments or unresolved review threads. A completed review PASS on an unchanged PR goes to `HUMAN_UPDATE_REPO`; no transition marks the PR ready. The runtime therefore does not follow the new draft gate and needs its own work item.

## Dependencies

None.

## Target area

- `skills/babysit/SKILL.md` and its generated mirrors
- `skills/README.md`, `.cursor/skills/README.md`, `.github/skills/README.md`
- `AGENTS.md` (generated skills section only)
- `CLAUDE.md` (bot triage line only)
- `.github/agents/review.agent.md`
- `docs/guides/agent_framework.md`
- `docs/guides/overnight_agent_runbook.md`
- `presentation/03-change-the-bank.md`
- `prompts/agents/coding_agent_instruction.md`
- `prompts/agents/review_agent_instruction.md`
- `prompts/agents/invocation_templates/review_invocation.md`

## Acceptance criteria

- No review procedure step in the target area waits for or names Gemini as a reviewer. `GEMINI.md` and `.gemini/styleguide.md` still do, pending the owner decision.
- A draft PR is promoted only after CI passes and an independent review agent PASS.
- A PR in any state is reported as lacking a valid PASS when none covers the current head.
- The wait for external bots is bounded at 15 minutes and a missing bot review is reported, not treated as a pass or a permanent block.
- Every bot comment that arrives is still triaged.
- Babysit still does not merge unless the user asks, and still makes small fixes only.
- Mirrors match the canonical skill.

## Test intent

- `scripts/skills/check_skill_mirrors.py` passes.
- The push gate, drift suite, and work-item validation pass with no new findings.
- A final search accounts for every remaining Gemini reference.

## Stop conditions

- Stop if the change requires editing the drift scanner or the runtime provider settings.
- Stop if the change requires deleting a tool-specific instruction file.

## Review focus

- The draft gate cannot deadlock and cannot be passed by the change author
- Accuracy of the observed Codex shapes, with unobserved shapes marked as such
- Scope discipline in `CLAUDE.md` and `AGENTS.md`

## Suggested agent

Coding Agent
