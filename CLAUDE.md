# CLAUDE.md

This repository uses a gated multi-agent workflow.

## Your default operating rule

Do not act as PM agent, coding agent, and review agent in one pass.

Use a bounded role for the current session:

- PM / coordination
- PRD / spec author
- issue planning
- coding
- review
- drift monitor

If the user asks for autonomous execution, keep the relay explicit:

1. PM agent prepares the brief
2. PRD / spec author or issue planner refines scope when needed
3. coding agent implements one slice
4. review agent reviews the PR and external bot comments
5. human decides whether to merge

## Read first

For all tasks:

1. `AGENTS.md`
2. `docs/guides/overnight_agent_runbook.md`

Then read the role-specific instruction that matches the current session:

- `prompts/agents/pm_agent_instruction.md`
- `prompts/agents/prd_spec_agent_instruction.md`
- `prompts/agents/issue_planner_instruction.md`
- `prompts/agents/coding_agent_instruction.md`
- `prompts/agents/review_agent_instruction.md`
- `prompts/agents/drift_monitor_agent_instruction.md`

The instruction file for each role contains its own detailed reading list. Follow it.

## Hard rules

- before any new PM, coding, or review task: git fetch origin && git switch main && git pull --ff-only origin main (for reviews, then checkout the PR head)
- start each new implementation slice from a fresh branch created from current `main`
- preserve module / walker / orchestrator boundaries
- stay within the linked work item and PRD
- do not silently widen scope
- keep degraded states, caveats, evidence, and replay requirements explicit
- stop and surface ambiguity if an ADR or PRD decision is missing

## For coding sessions

- start from current `main`, then create a fresh branch for the slice
- implement one bounded work item only
- add tests with the change
- open a draft PR before treating the slice as complete

## For review sessions

- review against the linked work item, PRD, ADRs, changed files, and tests
- triage external review bot comments (for example Copilot or Codex) explicitly as valid, partial, or not applicable
- prioritize correctness and contract fidelity over style
