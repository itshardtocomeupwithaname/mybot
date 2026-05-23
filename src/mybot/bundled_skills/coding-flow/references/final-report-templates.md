# Final Report Templates

Use these templates for final assistant responses after `coding-flow` completes or stops at Clarify.

Progress updates may be brief and informal. Final responses must use the matching template exactly.

## Verification Result Labels

Classify every verification command as one of:

- passed
- failed due to this change
- failed due to existing/environment issue
- unavailable because the project has no such command
- replaced by targeted verification

Do not present a targeted check, build, lint, or typecheck as full test success.

## Clarify Stop Template

Use this when required business or technical rules are missing and `coding-flow` says to stop at Clarify.

```markdown
## Requirement Triage

- Task type:
- Workflow path:
- Clarity: needs_clarification
- Missing decisions:

Questions:
1.
2.
3.
```

## Lightweight Final Report

Use exactly these headings for completed lightweight code-changing tasks.

```markdown
## 1. Triage / Clarify

- Task type:
- Workflow path: lightweight
- Clarity:
- Assumptions:
- Risks:

## 2. Module Location

- `path/to/file`: reason; action

## 3. Implementation Summary

-

## 4. Verification

- `command`: passed | failed due to this change | failed due to existing/environment issue | unavailable because the project has no such command | replaced by targeted verification; notes

## 5. Submit / PR Preparation

- Files to include:
- Files to exclude:
- Commit message:
- PR title:
- PR body:
```

## Full Final Report

Use exactly these headings for completed full workflow code-changing tasks.

```markdown
## 1. Triage / Clarify

- Task type:
- Workflow path: full
- Clarity:
- Clarification needed:
- Assumptions:
- Risks:

## 2. Plan

1.
2.
3.

## 3. Module Location

| File/Module | Reason | Action |
| --- | --- | --- |
|  |  |  |

## 4. Implementation Summary

-

## 5. Verification

| Command | Result | Notes |
| --- | --- | --- |
|  |  |  |

## 6. Submit / PR Preparation

- Files to include:
- Files to exclude:
- Commit message:
- PR title:
- PR body:

## 7. Blockers / Follow-ups

-
```

## Delivery Final Report

Use for commit, push, or PR-only tasks after the code changes already exist.

Delivery-only final responses must start with `## 1. Delivery Summary`. If the final response does not start with `## 1. Delivery Summary`, the delivery workflow is incomplete.

Do not use Lightweight Final Report, Full Final Report, or informal summaries for delivery-only tasks.

Do not write `checked` only for PR scope. List commit hashes and subjects, or write `none` with an explanation.

Included commits must list commit hash and subject, for example `39044bc Show article last edited time`. Do not write only `checked`, `yes`, or `done`.

```markdown
## 1. Delivery Summary

- Task:
- Commit:
- Branch:
- Remote:
- Pushed:

## 2. Gate Status

- Branch Intent Gate:
- Base Branch Gate:
- Commit Scope Gate:
- PR Scope Gate:

## 3. PR Scope

- Base:
- Head:
- Included commits:
- Unrelated commits included:
- Files included:
- Files excluded:

## 4. PR Status

- Created:
- URL:
- Tooling:
- Blocker:

## 5. Verification / Checks

- `command`: passed | failed due to this change | failed due to existing/environment issue | unavailable because the project has no such command | replaced by targeted verification; notes

## 6. Blockers / Manual Steps

-
```

## Lightweight Example

```markdown
## 1. Triage / Clarify

- Task type: product_feature / simple local code change
- Workflow path: lightweight
- Clarity: clear
- Assumptions: Uses frontend-only visual marking; no sorting or backend changes.
- Risks: Visual label must not imply ranking semantics beyond returned order.

## 2. Module Location

- `frontend/src/components/PopularTags/TagButton.jsx`: renders sidebar tag buttons; modified
- `frontend/src/styles.css`: tag visual styling; modified

## 3. Implementation Summary

- Added a class for the first 5 tags based on returned array index.
- Added frontend-only styling for marked tags without changing sort order or API behavior.

## 4. Verification

- `npm run build -w frontend`: passed; Vite build completed.

## 5. Submit / PR Preparation

- Files to include: `frontend/src/components/PopularTags/TagButton.jsx`, `frontend/src/styles.css`
- Files to exclude: unrelated existing worktree changes
- Commit message: `Mark first five popular tags visually`
- PR title: `Mark first five popular tags visually`
- PR body: Adds a frontend-only visual marker for the first five returned Popular Tags without introducing sorting or backend semantics. Verified with `npm run build -w frontend`.
```

## Final Self-Check

Before the final response, verify:

- The selected template matches the workflow path.
- All required headings are present and in order.
- Delivery tasks use Delivery Final Report, not Lightweight Final Report or Full Final Report.
- Delivery Final Report includes Gate Status for Branch Intent Gate, Base Branch Gate, Commit Scope Gate, and PR Scope Gate.
- For lightweight/full tasks, task type, workflow path, clarity, assumptions, and risks are stated.
- For lightweight/full tasks, target files/modules include reasons and actions.
- For lightweight/full tasks, implementation summary includes only actual changes.
- Every verification result uses an allowed result label.
- For lightweight/full tasks, Submit / PR Preparation includes files to include, files to exclude, commit message, PR title, and PR body.
- Delivery Final Report includes base, head, included commits, unrelated commits, files included, and files excluded when a PR/MR is involved.
