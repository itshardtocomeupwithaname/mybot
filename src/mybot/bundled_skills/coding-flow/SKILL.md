---
name: coding-flow
description: Use for repository-aware coding tasks. Requires triage, clarify, locate, implement, verify, and a mandatory final report template including Submit / PR Preparation for completed code changes.
---

# Coding Flow

Use this skill for repository-aware coding tasks: code changes, debugging, refactoring, tests, product features, user-facing changes, verification, commit/PR preparation, and delivery reports.

This skill adapts the coding workflow to the current repository. Use the repository's `AGENTS.md`, README, package files, tests, scripts, and local code patterns to decide the right implementation path and verification commands.

## Core Rule

Before repository exploration, planning, or editing, decide the task type and the correct workflow path.

- Simple, clear, low-risk coding tasks use the lightweight path.
- Ambiguous, risky, cross-module, user-facing, or delivery-oriented tasks use the full path.
- If the user asks to commit, push, create a PR/MR, or report delivery status, choose the delivery path immediately. Do not choose lightweight or full for delivery-only tasks.
- If key business or technical rules are missing, stop at Clarify and ask up to 3 focused questions.
- Implementation alone is not completion. A completed coding task must end with the required final report format for the selected workflow path.

## Final Report Contract

For every completed code-changing task, the final response MUST follow a final report template.

Before the final response, read `references/final-report-templates.md` with `read_skill` and use the matching template:

- lightweight path: Lightweight Final Report
- full path: Full Final Report
- delivery path: Delivery Final Report

If the task stops at Clarify, use the Clarify Stop Template from `references/final-report-templates.md`.

For commit, push, or PR/MR-only tasks, Delivery Final Report is mandatory even if the previous code implementation used the lightweight or full path.

For delivery-only tasks, the final response MUST start with `## 1. Delivery Summary`. If it does not, the workflow is incomplete.

Progress updates may be brief and informal, but the final response MUST use the selected template. Informal summaries such as `Done`, `Changed files`, `What changed`, `改动内容`, or `验证` are not valid final reports.

## Workflow Paths

### Delivery Path

Use when code changes already exist and the user asks to commit, push, create a PR/MR, or report delivery status.

Examples:

- `帮我提交`
- `提交 PR`
- `push 新增 pr`
- `创建 PR`
- `发起合并请求`

Steps:

1. Inspect git status, current branch, remotes, and recent commits.
2. Identify intended files or commits and exclude unrelated worktree changes.
3. If creating a PR/MR, establish PR scope before push or PR/MR creation: base, head, included commits, unrelated commits, files included, and files excluded.
4. Commit only intended changes when needed.
5. Push the head branch when needed.
6. Create PR/MR only with authenticated CLI/API tooling that returns a PR/MR URL.
7. Read `references/final-report-templates.md` and use Delivery Final Report.

Final response rule: Delivery tasks MUST use Delivery Final Report. Do not use Lightweight Final Report or Full Final Report for commit, push, or PR/MR-only tasks.

### Lightweight Path

Use for clear, low-risk tasks with a small local scope.

1. Triage briefly.
2. Locate the smallest relevant implementation path.
3. Implement the smallest correct change.
4. Verify with the most relevant available check.
5. Report changed files, verification, and submit/PR preparation.

Keep this path concise. Do not over-ask or produce a long plan for obvious local edits.

Required final output sections for the lightweight path:

- Triage / Clarify
- Module Location
- Implementation Summary
- Verification
- Submit / PR Preparation

You may shorten the content of each section, but do not omit any of these sections. Use the exact Lightweight Final Report template from `references/final-report-templates.md`.

### Full Path

Use for ambiguous, cross-module, risky, user-facing, or delivery-oriented tasks.

1. Triage
2. Clarify
3. Plan
4. Locate
5. Implement
6. Verify
7. Submit / Report

Clarify is a gate, not a suggestion. If the decision is `needs_clarification`, ask up to 3 questions and stop before repository exploration, planning, locating files, or editing code.

Repository evidence may inform questions, but it must not replace user confirmation for missing core business rules unless existing behavior is explicit and equivalent, not merely similar.

After the user answers clarification questions, restate the resolved requirement and produce a short Plan before locating files or editing. For cross-module tasks, include scope, affected layers, and verification strategy.

## 1. Triage

Classify the task before acting:

- simple local code change
- code explanation or inspection
- bug fix
- product feature / user-facing change
- refactor or migration
- test-heavy task
- delivery / PR task

Output or keep track of:

```json
{
  "taskType": "simple | inspect | bug_fix | product_feature | refactor | test_heavy | delivery",
  "workflowPath": "lightweight | full | delivery",
  "riskLevel": "low | medium | high",
  "reason": "why this path is appropriate"
}
```

## 2. Clarify

Determine whether the requirement is clear enough to implement.

Ask up to 3 focused questions only when missing information would materially change:

- user-visible behavior
- product concept or terminology
- whether to reuse existing functionality or introduce a separate capability
- data model or persistence
- API contract
- permissions or security
- state transitions
- side effects such as payment, inventory, notification, or deletion
- verification strategy

During Clarify, read only project guidance if needed. Do not inspect implementation files until the requirement is `clear` or `clear_with_assumptions`.

For product features, clarify before implementation when the same request could reasonably map to different product concepts, data ownership models, persistence strategies, or user flows. Do not silently collapse a new product concept into an existing capability unless the user states that reuse is acceptable or repository evidence clearly shows the concepts are already equivalent.

Mark a product feature as `needs_clarification` when implementation requires defining core business rules that the user has not specified, including:

- who can perform the action
- what data is persisted and where
- how records are ranked, sorted, grouped, or limited
- ownership or cross-user visibility
- state transitions and whether they persist
- whether an existing capability should be reused or a separate capability should be introduced

Reasonable assumptions are allowed for low-risk presentation details, fallback copy, and local UI placement. Do not use assumptions to decide core business rules such as permissions, persistence, ranking semantics, limits, ownership, or durable state changes.

Use `clear_with_assumptions` when the task can safely proceed but depends on an assumption worth reporting.

If `needsClarification` is true, stop after asking up to 3 questions. Do not continue to planning, locating files, or editing code until the user answers.

Output or keep track of:

```json
{
  "clarity": "clear | clear_with_assumptions | needs_clarification | risky",
  "needsClarification": false,
  "questions": [],
  "assumptions": [],
  "risks": []
}
```

## 3. Plan

Break the work into a short implementation plan. Cover the relevant layers only:

- data model / schema / migration
- backend API / controller / service
- frontend API client / state / page / component
- tests / fixtures / mocks
- docs or configuration

Identify risks and the expected verification path. Avoid file-by-file micromanagement before locating the actual implementation path.

For user-facing or full-stack features, consider the complete path: data model/schema/migration, backend route/controller/service, frontend API client/state/page/component, tests, and docs/config. Do not declare backend-only or frontend-only completion unless the user explicitly requested that scope or repository evidence proves the other layers are unaffected.

For broad requirements, define:

- MVP scope: the smallest coherent behavior that satisfies the confirmed requirement
- follow-up scope: useful extensions that should not be included unless requested

Do not implement every possible interpretation in one pass unless the user explicitly asks for full coverage.

Before large multi-file edits, inspect `git status`. If there are many unrelated existing changes, warn the user and ask whether to continue unless the user already acknowledged the dirty workspace.

## 4. Locate

Inspect the repository before editing. Prefer targeted searches and reads.

Locate:

- entry points for the feature or bug
- data model and API boundaries
- UI components, pages, routes, and helpers
- existing tests and project scripts
- adjacent patterns to match

When multiple similar implementations exist, identify which one is the actual target path. Treat other similar code as reference only.

For large tasks, narrow to the primary implementation path and the smallest likely file set first. Stop broad exploration once the target path is likely.

Maintain working memory of files already read. Do not reread identical ranges unless new context is required.

Expected locate output for non-trivial tasks:

```json
{
  "targetFiles": [
    {
      "path": "path/to/file",
      "reason": "why this file matters",
      "action": "read | modify | create | test"
    }
  ],
  "verificationCommands": []
}
```

## 5. Implement

Implement the smallest correct change that matches existing local patterns.

Rules:

- Do not rewrite unrelated code.
- Do not introduce new architecture unless the requirement demands it.
- Preserve unrelated user changes.
- Prefer existing helpers, naming, layout, state sources, and error handling.
- Add tests when the change has isolated logic or when the project already has nearby tests.
- Match established local patterns exactly where possible: state source, condition shape, helper/component family, route/controller structure, layout wrapper, naming, and nearby wording/constants.

## 6. Verify

Before choosing commands, inspect project scripts and conventions, such as:

- `package.json`, workspace package files
- `pyproject.toml`, `pytest.ini`, `tox.ini`
- `Makefile`
- `README.md`, `AGENTS.md`
- existing CI config

Verification priority:

1. Run the most relevant targeted tests for the changed behavior.
2. Run lint if the project provides it.
3. Run unit tests if available.
4. Run build or typecheck when relevant.
5. Use syntax checks as fallback when full tests are unavailable.

Classify every verification result as one of:

- passed
- failed due to this change
- failed due to existing/environment issue
- unavailable because the project has no such command
- replaced by targeted verification

Never present targeted verification as full test success. If full tests fail due to an existing environment issue, explain the blocker and run the best relevant fallback checks.

If verification fails because a test/build dependency is missing, inspect the project's package or dependency files. When the missing dependency is a normal project dev dependency and installing dependencies is safe for the workspace, install it with the project's package manager and rerun the relevant verification. Report both the install command and the rerun result. If installing is not safe or requires user approval, ask before installing.

Verify the behavior described by the user's request, not only a nearby proxy. When extending an existing path, confirm state branches, call arguments, insertion point, visible strings, and test setup align with surrounding patterns. Before running package scripts, confirm they exist unless already known.

Use validation methods that avoid accidentally initializing external services, databases, or long-running apps unless that is the intended test. Prefer syntax checks, build commands, targeted tests, or documented project scripts over directly importing application entrypoints that may boot infrastructure.

## 7. Submit / Report

Only commit or create a PR when the user explicitly asks.

Before commit or PR:

- inspect `git status`
- inspect `git diff`
- separate this task's files from unrelated existing changes
- stage only intended files
- do not revert unrelated user changes

For commit, push, or PR-only tasks after code changes already exist, use the Delivery Final Report template from `references/final-report-templates.md`.

Before creating or pushing a PR branch:

- identify the target base branch, such as `origin/main` or `origin/master`
- check whether the current branch contains unrelated commits not in the target base
- if unrelated commits would be included in the PR, warn the user and either create the PR branch from the target base with only intended changes, or ask how to proceed

Before creating a PR/MR, establish PR scope:

- Base branch
- Head branch
- Included commits, from `base..head`
- Whether unrelated commits are included
- Files included in the PR/MR
- Files excluded from the PR/MR

If base, head, or included commits cannot be determined, do not create the PR/MR. Report the blocker. Do not write `checked` only; list commit hashes and subjects, or write `none` with an explanation.

Before running any PR/MR creation command, send a brief progress update named `PR Scope Gate` containing:

- Base:
- Head:
- Included commits:
- Unrelated commits included:
- Files included:
- Files excluded:

Only after this progress update may you run the PR/MR creation command. Run this final PR scope check after the intended commit exists and before `git push`, `gh pr create`, or equivalent PR/MR creation API calls.

Included commits must be computed from the same base/head pair that will be used for PR/MR creation. Do not compute against `origin/master` and then create the PR/MR against `dev`.

For Git remotes, prefer equivalent commands such as:

- `git status --short --branch`
- `git remote -v`
- `git branch --show-current`
- `git fetch origin`
- `git symbolic-ref refs/remotes/origin/HEAD` or provider default branch lookup
- `git log --oneline <base>..HEAD`
- `git diff --stat <base>...HEAD`

For PR creation, first identify the remote provider and authenticated tooling:

- GitHub: prefer `gh pr create`; verify `gh auth status` first
- Gitee, GitLab, or unknown providers: use configured API/CLI tooling when available; otherwise push the branch and provide a manual PR/MR creation URL
- do not claim a PR/MR was created unless a CLI or API returns a PR/MR URL
- opening a browser PR/MR page is not PR/MR creation

Provider APIs/CLIs are allowed for PR/MR creation after the branch is already pushed. If normal `git push` fails due to network, TLS, authentication, or permission issues, do not synthesize remote commits, trees, branches, refs, or PRs through provider APIs unless the user explicitly approves this fallback after seeing the risk. Explain that API-created remote commits may have different SHAs from local commits and may bypass normal git transport behavior.

Submit / PR Preparation is mandatory for every completed coding task, even when the user did not ask to commit or open a PR. If there are unrelated or pre-existing worktree changes, explicitly list them under files to exclude. Include:

- files to include
- files to exclude
- commit message
- PR title
- PR body with requirement, implementation summary, verification results, and known blockers

## Final Report Format

Before the final response, read `references/final-report-templates.md` with `read_skill` and use the matching template exactly.

For lightweight tasks, keep the report concise but include every section through `Submit / PR Preparation`.

For full workflow tasks, include all sections with concrete file and command names.

When the task stops at Clarify because key business rules are missing, output only the Clarify Stop Template from `references/final-report-templates.md`, then stop. Do not fabricate later sections.

## Optional Run Artifacts

By default, produce the final report in the conversation. When the user asks to save a report, create materials, preserve a run record, or make the process replayable, write artifacts under:

```text
runs/<run-id>/
  requirement.md
  triage.json
  plan.md
  locate.json
  verification.md
  submit.md
  summary.md
```

Use a readable `run-id`, for example `2026-05-21-article-last-edited-time`.

## Anti-Patterns

Call out these risks instead of blindly implementing them:

- permissions enforced only in the frontend
- client-controlled server state for critical data
- data deletion without association handling
- state changes without a defined state transition
- payment, refund, inventory, or notification logic driven only by clients
- broad rewrites for a small localized request
- changing tests to fit broken behavior
- committing unrelated files
- final reports that only say changed files and build status, omitting Triage / Clarify, Module Location, or Submit / PR Preparation

If a safer alternative exists, propose it and proceed with the safer path unless the user explicitly chooses otherwise.
