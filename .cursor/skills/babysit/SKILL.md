---
name: babysit
description: >-
  Keep a GitHub PR merge-ready: triage review comments, resolve inline threads,
  promote a draft once CI and the independent review pass, wait a bounded time
  for external review bots, fix merge conflicts when intent is clear, and repair
  merge-blocking CI with small scoped commits until checks are green.
  Tool-agnostic — use in Cursor, Claude Code, Codex, Copilot, or any agent
  that can run git and gh.
---
<!-- GENERATED SKILL MIRROR: do not edit directly -->

# babysit

## Mandatory first output

Before doing anything else, print:

```text
[babysit] Skill active. Working PR merge-readiness...
```

## When to use

- User says **babysit**, **babysit PR**, **`/babysit`**, or **`/babysit 154`** (PR number).
- Review agent or operator wants the branch **green**, **threads resolved**, and **no trivial blockers** before merge.
- Team workflow uses a **draft PR -> CI green and review agent PASS -> ready for review -> external bot review** relay and wants that sequence handled with minimal manual prompting.

> **HARD CONSTRAINT — small, scoped fixes only:** Only small, scoped fixes for CI, merge hygiene, or obvious comment-driven nits. No feature work or contract changes unless the user explicitly widens scope.
>
> **HARD CONSTRAINT — do not merge:** Do not merge the PR unless the user explicitly asks you to merge; babysit stops at merge-ready.
>
> **HARD CONSTRAINT — stop on judgment calls:** If a conflict or comment requires product or architecture judgment, stop and ask instead of guessing.
>
> **HARD CONSTRAINT — bounded waiting only:** Poll for bot activity on a bounded loop (for example, every 30 seconds for up to 15 minutes) and then report what is still missing. Do not wait forever.

## Inputs

1. **PR number** — from the user message (e.g. `154`). If missing, ask: `Which PR number should I babysit?`
2. **Repo** — current working tree should be this repository (`risk-manager`), with `origin` pointing at GitHub.

## Prerequisites

- **`gh` CLI** authenticated (`gh auth status`).
- **git** with fetch access to `origin`.
- GitHub API access via `gh api` for reviews, comments, requested reviewers, and GraphQL thread resolution.

## Procedure (loop until stable or blocked)

### 1. Snapshot PR state

```bash
gh pr view {pr_number} --json title,state,isDraft,url,mergeable,mergeStateStatus,baseRefName,headRefName,reviewDecision
gh pr checks {pr_number}
```

Report: mergeable, merge-state (e.g. blocked by rules), and which checks passed / failed / pending.

If checks are **still running**, wait and re-run `gh pr checks` before declaring done.

Capture `{owner}` and `{repo}` once from `origin` or `gh repo view --json name,owner`.

### 2. Checkout PR head (before any local commits)

```bash
gh pr checkout {pr_number}
```

Confirm your branch matches the PR head (`headRefName` from step 1). If you only read state and make **no commits**, checkout is optional; once you edit or commit, you must be on the PR head branch.

### 3. Branch freshness and conflicts

```bash
git fetch origin
```

Use **`baseRefName`** from step 1 (often `main`, not always). Compare the PR head to **`origin/<baseRefName>`**.

- If the PR branch is **behind** `origin/<baseRefName>` and CI or review expect an updated base, merge or rebase per repo convention (prefer **merge** from base into PR branch if unsure, to avoid force-push surprises).
- If **merge conflicts** exist, open conflicted files. Resolve only when the correct resolution is obvious from both sides; otherwise stop with a short conflict summary for the human.

### 4. Bot review inventory helpers

Use these endpoints repeatedly during the babysit loop:

```bash
gh api repos/{owner}/{repo}/pulls/{pr_number}/reviews
gh api repos/{owner}/{repo}/issues/{pr_number}/comments
gh api repos/{owner}/{repo}/pulls/{pr_number}/comments
gh api repos/{owner}/{repo}/pulls/{pr_number}/requested_reviewers
```

Use a GraphQL thread query when you need thread ids and resolution state:

```bash
gh api graphql -f query='query($owner:String!, $repo:String!, $pr:Int!) { repository(owner: $owner, name: $repo) { pullRequest(number: $pr) { reviewThreads(first: 100) { nodes { id isResolved comments(first: 20) { nodes { author { login } body url createdAt } } } } } } }' -F owner={owner} -F repo={repo} -F pr={pr_number}
```

Use the bot identities and shapes already observed in this repository. REST logins carry a `[bot]` suffix; GraphQL logins do not.

#### Copilot

- **Review via REST:** `reviews[].user.login == "copilot-pull-request-reviewer[bot]"` with a body starting `## Pull request overview`
- **Inline thread via GraphQL:** `reviewThreads.nodes[].comments.nodes[].author.login == "copilot-pull-request-reviewer"` with focused file-level comments and occasional ```suggestion``` blocks
- **Inline comment via REST:** `pulls/{pr_number}/comments[].user.login == "Copilot"`
- **Pending request:** `requested_reviewers.users[].login` includes `Copilot`; this means triggered, not completed

#### Codex

- **Summary via REST:** one issue comment with `issues/{pr_number}/comments[].user.login == "chatgpt-codex-connector[bot]"`, titled `Codex Review Summary`. Codex edits this comment in place, so re-read its body on every poll instead of waiting for a new comment.
- **State marker:** the body contains `<!-- codex-review-state:v1 {...} -->`. Read `code_review.status` (`running`, then `completed`), `code_review.commit_sha`, `code_review.has_any_findings`, and `code_review.has_unresolved_findings`. The finding fields are `null` while the review runs.
- **No findings:** `status` is `completed` and `has_any_findings` is `false`. Codex also changes its reaction on the PR from `eyes` to `+1`. It posts no review and no inline comment.
- **Findings:** `has_any_findings` is `true`. Codex says it comments when it has suggestions, but no Codex finding has been observed in this repository yet, so the exact shape is unconfirmed. Look for its login (with and without `[bot]`) in reviews, inline comments, and issue comments, and triage everything found. If the marker reports findings that you cannot locate, report that to the human.
- **Trigger:** opening a PR for review, marking a draft ready, or an explicit review-request comment. Codex does not list a new push as a trigger.

Copilot has **completed** when its review exists. Codex has **completed** when its state is `completed` for the current head commit. A requested reviewer or a `running` state is only **pending**. A bot comment that says its review was skipped is not a review.

Bots change over time. Treat a review from any other bot the same way: triage it, but do not wait for it.

If a bot already reviewed the current head when babysit starts, triage that review; do not wait for a second copy.

### 5. Review verdict and draft gate

#### Review verdict (every PR state)

A PR needs a valid PASS from the independent review agent before you call it merge-ready. This applies to a draft, to a PR that you promoted, and to a PR that was never a draft.

- **Source:** the verdict must come from a separate review session, not from the agent that wrote the change or from babysit itself. Accept it from the PR (review or comment) or from the operator.
- **Commits after the PASS:** the PASS stays valid only if every later commit is the work-item lifecycle move or a small merge-readiness fix. Small merge-readiness fixes are the ones that `prompts/agents/review_agent_instruction.md` step 0 allows: branch sync, trivial conflict resolution, and mechanical doc/config/markdown/drift hygiene.
- **Any other commit ends the PASS.** This includes every source or test fix, even a small one made for CI or a bot comment. Ask for a new review verdict on the new head.

#### Draft gate

If `isDraft` is `true`, do **not** mark the PR ready until both conditions hold for the current head commit:

1. **CI passes.** Required checks are green in `gh pr checks` (see step 8 for failures).
2. **A valid PASS covers the head**, as defined above.

If either condition is missing, do not promote the PR, and report which condition is missing. Only promotion stops: CI repair (step 8) and comment and thread triage (step 7) still run on a draft. When babysit runs inside the review agent's own pass, this is expected: finish the review first, then run babysit again after PASS.

Triage any bot or human comments already on the draft (step 7) before promoting it.

### 6. Promote to ready and wait for external bots

When the draft gate holds:

```bash
gh pr ready {pr_number}
```

If `isDraft` is already `false`, skip the command and continue here.

Then wait for the external review bots, Copilot and Codex, with one shared deadline of **15 minutes**:

1. Poll the step 4 endpoints (for example, every 30 seconds).
2. Stop early when both bots have completed. Otherwise stop at the deadline.
3. Triage every bot comment that arrives (step 7), including from a bot that you did not expect.
4. At the deadline, report each bot as completed, pending, or not observed. A missing bot review does not block babysit: if **no** bot responded, say so plainly and leave the merge decision to the human.

Never describe a missing or pending bot review as a pass.

Bots may not review later pushes automatically: GitHub documents that Copilot normally reviews only when a PR is opened or **first** marked ready, unless the repo enables re-review, and Codex lists the triggers in step 4. After a fix push, do not start a new wait unless a bot shows a pending review; report which commit each bot reviewed. If the push ended the PASS (step 5), ask for a new review verdict.

### 7. Comments and review threads

Run this step before making the PR ready, again after each bot review arrives, and again after each push that may satisfy feedback. Every bot comment must be triaged as valid, partial, or not applicable.

**Inline review threads** (external review bots and humans on files):

1. List threads and resolution state with the GraphQL query from step 4.
2. For each **unresolved** thread: **valid** -> fix or track in required work; **not applicable / already fixed** -> reply briefly, then **resolve**:

```graphql
mutation {
  resolveReviewThread(input: { threadId: "PRRT_..." }) {
    thread { id isResolved }
  }
}
```

Batch several `resolveReviewThread` fields in one `mutation { a: ... b: ... }` when GitHub allows.

1. **Re-query** threads after each push that might address feedback.

**Timeline / issue comments** (not file-attached): reply when triage needs a public answer; there is no `resolveReviewThread` for those.

### 8. CI failures attributable to this PR

For each **failing** required check:

- **Lint / type / tests** tied to files touched on the PR: fix minimally, run the same commands locally if possible (`ruff`, `mypy`, `pytest` as in `.github/workflows/ci.yml`), **commit**, **push** the PR head branch, then re-check `gh pr checks`.
- **Unrelated** (flaky, infra, main broken): note on the PR or in your summary; do not spend unbounded time unless the user asks.

Repeat until required checks are green, the bot-review loop is stable, or you hit a hard blocker.

### 9. Closing summary

Return a short report:

- PR URL, mergeable / merge-state, **CI** outcome
- **Review verdict**: the verdict and the commit it covers. If no valid PASS covers the current head, say so explicitly and do not call the PR merge-ready, whether or not it is a draft
- **Draft gate**: whether the PR was promoted to ready, or which condition is missing
- **External bots**: for each bot, completed / pending / not observed and the commit reviewed; what was accepted / declined; any comments still awaiting human judgment
- **Threads**: how many resolved this session, any left open and why
- **Commits pushed** (if any) and **remaining blockers** (reviews, branch protection, unclear conflicts)

## Cross-references

- Review agent thread hygiene: `prompts/agents/review_agent_instruction.md` (GitHub actions during review).
- Freshness before heavy git moves: `AGENTS.md` (fetch main, pull, then PR head when reviewing).
