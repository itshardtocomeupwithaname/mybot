# OpenCode Bench MyBot Adapter

This adapter targets `https://github.com/anomalyco/opencode-bench` and its current agent interface in `src/agents/index.ts`:

```ts
run(model: string, prompt: string, options: { cwd: string; logger: Logger.Instance }): Promise<RunResult>
```

Copy the file below into `opencode-bench/src/agents/mybot.ts`, then register it from `opencode-bench/src/agents/index.ts`.

## `src/agents/mybot.ts`

```ts
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { spawn } from "node:child_process";
import { join } from "node:path";
import { tmpdir } from "node:os";
import process from "node:process";

import type { Agent } from "./index.js";

type MyBotResult = {
  status: "success" | "error" | string;
  strategy?: string;
  final_answer?: string;
  error?: string | null;
  duration_ms?: number | null;
  request_count?: number;
  input_tokens?: number | null;
  output_tokens?: number | null;
  session_id?: string | null;
  history_path?: string | null;
  phase_summary?: Record<string, unknown>;
};

export const models = ["mybot/default"] as const;

function mybotCommand(): { command: string; argsPrefix: string[] } {
  const configured = process.env.MYBOT_COMMAND?.trim();
  if (configured) return { command: configured, argsPrefix: [] };

  const python = process.env.MYBOT_PYTHON?.trim() || "python";
  return { command: python, argsPrefix: ["-m", "mybot.cli"] };
}

async function runProcess(command: string, args: string[], cwd: string) {
  return await new Promise<{ code: number | null; stdout: string; stderr: string }>((resolve, reject) => {
    const child = spawn(command, args, {
      cwd,
      shell: process.platform === "win32",
      env: {
        ...process.env,
        CI: process.env.CI ?? "1",
      },
      stdio: ["ignore", "pipe", "pipe"],
    });

    let stdout = "";
    let stderr = "";
    child.stdout?.on("data", (chunk) => {
      stdout += chunk.toString();
    });
    child.stderr?.on("data", (chunk) => {
      stderr += chunk.toString();
    });
    child.on("error", reject);
    child.on("close", (code) => resolve({ code, stdout, stderr }));
  });
}

const mybotAgent: Agent.Definition<(typeof models)[number]> = {
  async run(model, prompt, options) {
    options.logger.log(`mybot run-task --model ${model}`);

    const temp = await mkdtemp(join(tmpdir(), "mybot-bench-"));
    const promptPath = join(temp, "prompt.txt");
    const resultPath = join(temp, "result.json");
    await writeFile(promptPath, prompt, "utf8");

    const { command, argsPrefix } = mybotCommand();
    const args = [
      ...argsPrefix,
      "run-task",
      "--workdir",
      options.cwd,
      "--prompt-file",
      promptPath,
      "--output-json",
      resultPath,
      "--strategy",
      process.env.MYBOT_STRATEGY || "build-only",
      "--approval-policy",
      process.env.MYBOT_APPROVAL_POLICY || "risk_aware_auto",
      "--max-requests",
      process.env.MYBOT_MAX_REQUESTS || "30",
    ];

    if (process.env.MYBOT_CONFIG) {
      args.push("--config", process.env.MYBOT_CONFIG);
    }
    if (process.env.MYBOT_DISABLE_SUBAGENT === "1") {
      args.push("--disable-subagent");
    }
    if (process.env.MYBOT_DISABLE_COMPACTION === "1") {
      args.push("--disable-compaction");
    }
    if (process.env.MYBOT_ENABLE_MCP === "1") {
      args.push("--enable-mcp");
    }
    if (process.env.MYBOT_ENABLE_DESKTOP_TOOLS === "1") {
      args.push("--enable-desktop-tools");
    }

    try {
      options.logger.log([command, ...args].join(" "));
      const proc = await runProcess(command, args, options.cwd);
      if (proc.stdout.trim()) options.logger.log(proc.stdout.trim());
      if (proc.stderr.trim()) options.logger.error(proc.stderr.trim());

      const raw = await readFile(resultPath, "utf8");
      const result = JSON.parse(raw) as MyBotResult;
      options.logger.log(JSON.stringify(result));

      if (proc.code !== 0 || result.status !== "success") {
        throw new Error(result.error || `mybot exited with code ${proc.code}`);
      }

      return {
        actions: [JSON.stringify(result)],
        usage: {
          input: result.input_tokens ?? 0,
          output: result.output_tokens ?? 0,
          cost: 0,
        },
      };
    } finally {
      await rm(temp, { recursive: true, force: true });
    }
  },
};

export default mybotAgent;
```

## Register the Agent

Patch `opencode-bench/src/agents/index.ts`:

```diff
 import * as opencodeAgent from "./opencode.js";
 import * as codexAgent from "./codex.js";
 import * as claudeCodeAgent from "./claude-code.js";
+import * as mybotAgent from "./mybot.js";
@@
   const agents: Record<string, Registration<any>> = {
     opencode: createRegistration("opencode", opencodeAgent),
+    mybot: createRegistration("mybot", mybotAgent),
   };
```

## Example

```bash
MYBOT_CONFIG=/path/to/config.json \
MYBOT_MAX_REQUESTS=30 \
bun run dev -- mybot --model mybot/default --eval DataDog/datadog-lambda-python
```

The adapter reads `mybot run-task` JSON output and maps token usage into OpenCode Bench's `RunResult` shape. Cost is reported as `0` because `mybot` currently exports token counts but not benchmark-specific pricing.
