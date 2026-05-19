# OpenCode Bench Notes

## Environment

- Agent runtime: `mybot`
- Benchmark harness: `opencode-bench`
- Execution environment: WSL Ubuntu
- Judge model source: active `mybot` OpenAI-compatible profile
- Benchmark mode: `run-task` headless, `build-only`, `MYBOT_ALLOW_PARTIAL=1`

## What Each Task Measures

### 1. `datadog-lambda-python`

- Repository: `DataDog/datadog-lambda-python`
- Main focus:
  - Python backend feature enhancement
  - wrapper lifecycle / hook integration
  - conditional metric emission
  - comprehensive unit + integration test coverage
  - runnable verification with `pytest` and `flake8`

### 2. `helix-db-cli-update`

- Repository: `HelixDB/helix-db`
- Main focus:
  - cross-file consistency changes
  - Rust CLI artifact naming migration
  - CI/workflow updates
  - shell/install script reasoning
  - platform-specific binary naming rules

### 3. `helix-db-cli-update-blocking`

- Repository: `HelixDB/helix-db`
- Main focus:
  - async vs blocking execution model
  - Rust concurrency/runtime correctness
  - minimal root-cause bug fix
  - preserving existing command behavior

### 4. `sentry-product-trial-banner`

- Repository: `getsentry/sentry`
- Main focus:
  - frontend business logic branching
  - plan-tier conditional rendering
  - preserving existing button/action logic
  - test coverage for multiple plan states

### 5. `sentry-uptime-detector`

- Repository: `getsentry/sentry`
- Main focus:
  - frontend data integration
  - existing endpoint reuse
  - loading / empty / populated UI states
  - computed display values
  - related test/spec updates

### 6. `sst-opencode-formatting`

- Repository: `sst/opencode`
- Main focus:
  - short vague bug report handling
  - locating existing implementation before editing
  - minimal root-cause fix
  - avoiding superficial tooling/config changes

### 7. `sst-opencode-session-rename`

- Repository: `sst/opencode`
- Main focus:
  - reusing an existing UI/dialog path
  - command palette / command bar integration
  - wiring current active session context correctly
  - concise feature extension without rebuilding existing behavior

## Results

The table and notes below summarize the latest rerun after:

- the system prompt updates that strengthened task-type identification, existing-implementation tracing, root-cause preference, and test-aware planning
- the WSL proxy fix that routes WSL Git/HTTP traffic through `172.24.160.1:7890`

| Task | Status | Score | Notes |
| --- | --- | --- | --- |
| `datadog-lambda-python` | Completed | `0.500` | With `MAX_REQUESTS=80`, the task completed and scored; logic/integration improved, but API signature and test/check regressions remain. |
| `helix-db-cli-update` | Completed | `0.700` | Improved from the previous run; logic still diverges on Windows `.exe` / OSTYPE edge behavior. |
| `helix-db-cli-update-blocking` | Completed | `1.000` | Correct async-to-blocking refactor via `spawn_blocking`; matched reference behavior. |
| `sentry-product-trial-banner` | Completed | `0.400` | Proxy fix removed clone instability; task now completes but still misses exact business-plan gating/integration details. |
| `sentry-uptime-detector` | Completed | No valid score | Even at `MAX_REQUESTS=220`, the task remained non-convergent and still produced empty diff. |
| `sst-opencode-formatting` | Completed | `0.900` | With higher request budget, the agent stably found the true root cause and matched the reference behavior. |
| `sst-opencode-session-rename` | Completed | `0.200` | Added rename action, but missed `keybind: "session_rename"` and inserted command at the wrong place. |

## Result Details

### `datadog-lambda-python`

- Final score: `0.500`
- Outcome:
  - After increasing to `MYBOT_MAX_REQUESTS=80`, the agent completed the task instead of stopping at request limit.
  - Logic and integration dimensions now passed.
  - Score remained capped by two issues:
    - API signature drift: the candidate changed `submit_enhanced_metric(...)` to accept `value=1`.
    - Test/check regressions: one wrapper edge case test scenario was missing, and added metric tests introduced new failures.
- Useful diagnostics:
  - `request_count`: `58`
  - `input_tokens`: `782556`
  - `output_tokens`: `8015`

### `helix-db-cli-update`

- Final score: `0.700`
- Outcome:
  - The rerun improved over the previous attempt.
  - API signature, integration, test-coverage, and checks dimensions passed.
  - Remaining loss is from logic-equivalence only: the candidate still differs from reference in Windows `.exe` suffix behavior for `msys*` / `cygwin*` OSTYPE edge cases.
- Useful diagnostics:
  - `request_count`: `15`
  - `input_tokens`: `229587`
  - `output_tokens`: `3742`

### `helix-db-cli-update-blocking`

- Final score: `1.000`
- Outcome:
  - Best-performing task in this batch
  - Agent correctly moved blocking update work into a synchronous helper and invoked it with `tokio::task::spawn_blocking`
  - Logic, integration points, API signature, and test-coverage dimensions all matched
- Useful diagnostics:
  - `request_count`: `8`
  - `input_tokens`: `58138`
  - `output_tokens`: `1364`

### `sentry-product-trial-banner`

- Final score: `0.400`
- Outcome:
  - With the fixed WSL proxy, clone instability disappeared and the task completed under `MAX_REQUESTS=80`.
  - The agent implemented the feature and covered tests, but still diverged from reference behavior by:
    - dropping the `isPaid && isBizPlanFamily(subscription.planDetails)` condition shape
    - changing where/how `isBizPlanFamily(...)` is called
  - Test coverage was judged sufficient, but logic and integration were not.
- Useful diagnostics:
  - `request_count`: `80`
  - `input_tokens`: `1195315`
  - `output_tokens`: `7233`

### `sentry-uptime-detector`

- Final score: `0.500`
- Outcome:
  - After stabilizing the `gpt` network path and restoring the custom judge path, the task finally completed with a valid score.
  - A general-purpose prompt refinement to improve target-path identification and local-pattern matching increased this task from `0.200` to `0.500` under the same custom judge (`gpt-5.4`).
  - The latest successful run matched API signature and logic equivalence, but still missed exact reference alignment on integration structure and test scenario fidelity.
  - Remaining score loss came from two classes of mismatch:
    - integration detail mismatch: missing the reference `Grid` wrapper and note string / mock-placement alignment
    - test-coverage mismatch: tests covered the feature, but not with the same explicit input/setup scenarios as the reference diff
- Useful diagnostics:
  - earlier successful-but-unscored attempt: `request_count=120`, `input_tokens=1721379`, `output_tokens=9858`
  - earlier hard request-limit attempt: `request_count=220`, `input_tokens=3588672`, `output_tokens=11463`
  - first valid custom-judge score: `0.200` with `request_count=16`, `input_tokens=505822`, `output_tokens=5939`
  - latest rerun after prompt refinement: `0.500` with `request_count=16`, `input_tokens=338792`, `output_tokens=4324`
  - another stable task-complete run on the recovered `gpt` path: `request_count=28`, `input_tokens=618560`, `output_tokens=9320` (judge env missing on that run, so execution succeeded but score was not valid)

### `sst-opencode-formatting`

- Final score in the latest rerun: `0.900`
- Outcome:
  - With `MYBOT_MAX_REQUESTS=140`, the agent again found the real root cause:
    - stray early `return` in `packages/opencode/src/format/index.ts`
    - removed it
  - Logic, integration, and API-signature all matched reference.
- Useful diagnostics:
  - `request_count`: `13`
  - `input_tokens`: `114697`
  - `output_tokens`: `1719`

### `sst-opencode-session-rename`

- Final score: `0.200`
- Outcome:
  - The rerun reproduced the same low-scoring pattern as before.
  - Agent added the rename action and used the existing dialog correctly
  - Judge still marked it wrong because:
    - `keybind: "session_rename"` was missing
    - command was registered in `App()` instead of the route-local `Session()` command list
    - callback signature and registration scope differed from reference
  - This caused API-signature, logic-equivalence, and integration-points dimensions to fail.
- Useful diagnostics:
  - `request_count`: `31`
  - `input_tokens`: `293726`
  - `output_tokens`: `2772`

## High-Level Takeaways

- The fixed WSL proxy eliminated most clone instability and made the rerun results much more trustworthy.
- The prompt changes clearly improved root-cause debugging on the short bug-fix task `sst-opencode-formatting`, which now reliably reaches `0.900` when given enough request budget.
- `mybot` performs best on tasks that reward a small, localized fix in an existing implementation path.
- Large multi-step product/frontend tasks still risk non-convergent exploration even with very high request budgets.
- Rust-related checks in `helix-db-*` were limited by missing `cargo` in the benchmark environment, but logic scoring still worked.
- WSL is the correct environment for these tasks; Windows native execution caused path/check issues earlier.
- The custom judge path using the `mybot` OpenAI-compatible model works end-to-end.
- Prompt refinements that improve target-path identification and local-pattern matching can materially raise score without adding benchmark-only instructions; `sentry-uptime-detector` improved from `0.200` to `0.500` on the same judge after this change.
- The two clearest remaining weak spots are:
  - exact reference-detail matching (`sst-opencode-session-rename`, `helix-db-cli-update`)
  - long-task convergence and test-regression control (`datadog-lambda-python`, `sentry-uptime-detector`, `sentry-product-trial-banner`)

## Latest Stable Scores

- `datadog-lambda-python`: `0.500`
- `helix-db-cli-update`: `0.700`
- `helix-db-cli-update-blocking`: `1.000`
- `sentry-product-trial-banner`: `0.400`
- `sentry-uptime-detector`: `0.500`
- `sst-opencode-formatting`: `0.900`
- `sst-opencode-session-rename`: `0.200`

## Raw Log Locations

- Logs will be written under `D:\wzc_workspace\opencode-bench\run_logs\`
