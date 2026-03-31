# Development notes

本文档记录 mybot 开发与运行过程中遇到的问题及解决方案，便于日后查阅与 onboarding。

## 使用方式

每新增一条时在下方 **「问题记录」** 中追加一节，建议包含：

| 字段 | 说明 |
|------|------|
| 日期 | `YYYY-MM-DD` |
| 现象 | 用户或开发者看到的问题 |
| 背景 | 相关配置、环境、复现步骤（可选） |
| 原因 | 根因或推断（可选） |
| 解决 | 具体改动、配置或操作 |
| 相关文件 | 仓库内路径或 PR |

---

## 问题记录

### 模型无法感知「当前」日期与时间

- **日期**：2026-03-28
- **现象**：在 REPL 中询问「今天几号 / when is today」等，模型可能给出错误日期（例如编造为某年 6 月），且语气像事实陈述。
- **背景**：仅通过自然语言对话提问，未使用 `bash` 等工具查询本机时间时即可复现。
- **原因**：
  - 大模型**没有内置实时时钟**，若提示词与上下文中**未显式写入当前时间**，只能依赖训练数据里的统计模式「猜」一个常见日期。
  - 此前系统提示里虽有运行时、工作区等信息，但**未包含日历时间**，因此模型对「today」没有可引用的权威来源。
- **解决**：在 **`system_prompt()`** 中注入**主机本地时区下的当前时间**（`datetime.now().astimezone()`，ISO 8601 格式写入 **Runtime** 一节），并简短说明：除非用户另行指定时区或日期，否则以此为「today」与本地时钟依据。
- **相关文件**：[`src/mybot/config.py`](../src/mybot/config.py)（`system_prompt`）
- **后续**：若在 **启动时只构建一次** `system`，长会话里注入时间会过期，见下条。

---

### 每轮刷新系统提示中的当前时间（长会话）

- **日期**：2026-03-28
- **现象**：mybot 不退出运行较长时间后，再问「现在几点 / 今天日期」，模型仍按**进程启动时**写入 system 里的时间回答，与真实时间不符。
- **背景**：`system_prompt()` 虽含 `datetime.now().astimezone()`，但旧逻辑在 `main()` 里**只调用一次** `system_prompt(settings)`，之后整段 REPL 复用同一字符串。
- **原因**：注入时间写在 **system 字符串**里，字符串不重建就不会更新；模型不会自动「想到」要去调 `bash date`。
- **解决**：在 [`cli.py`](../src/mybot/cli.py) 的 REPL 循环内，每次用户提交有效输入后、**`history.append(user)` 与 `agent_loop(...)` 之前**执行 `system = system_prompt(settings)`，保证本轮（含其内多轮工具）所见的 Current local time 至少与用户发话时刻一致。
- **相关文件**：[`src/mybot/cli.py`](../src/mybot/cli.py)
- **备注**：同一条用户消息触发的多轮 `messages` API 仍共用本轮开始时那份 `system`；若要在**每次**模型请求前刷新时间，需把重建逻辑挪入 `agent_loop` 内部，一般不必。每轮 system 时间行变化会带来极小的 input token 波动。

---

### REPL 无流式输出（需等整段生成完才显示）

- **日期**：2026-03-28
- **现象**：终端里模型回复要等待 API **整轮响应结束**后，才由 CLI 一次性打印整段文字，长时间无反馈，体验像「卡住」。
- **背景**：早期实现使用 **`client.messages.create(...)`** 阻塞返回完整 `response`；[`cli.py`](../src/mybot/cli.py) 再在 `agent_loop` 结束后遍历 `history[-1]` 的文本块打印。
- **原因**：非流式 API 本身不在传输过程中产生可消费片段；宿主侧也未订阅 SSE/增量事件，故无法边生成边显示。
- **解决**（当前方案）：
  1. 在 [`agent.py`](../src/mybot/agent.py) 中用 **`client.messages.stream(...)`** 替代 `create`，参数（`model` / `system` / `messages` / `tools` / `max_tokens`）与原先一致。
  2. 当 **`settings.stream_output`** 为 `true` 时，在 `with` 上下文中遍历 **`stream.text_stream`**，对每个文本增量做**边收边打**（见下条 **`rich.console`** 方案）；再用 **`stream.get_final_message()`** 得到与 `create` 等价的完整消息，继续 **`stop_reason` / `tool_use`** 分支与历史写入（工具行为不变）。
  3. 配置项 **`stream_output`** 写入 [`config.py`](../src/mybot/config.py) 默认配置与 `Settings`；`false` 时不打印增量，仍依赖 CLI 在回合结束后整段打印（便于脚本或调试）。
  4. 开启流式时，**[`cli.py`](../src/mybot/cli.py) 不再**在 `agent_loop` 返回后重复 **`print(block.text)`**，避免同一回复打印两遍。
- **相关文件**：[`src/mybot/agent.py`](../src/mybot/agent.py)、[`src/mybot/cli.py`](../src/mybot/cli.py)、[`src/mybot/config.py`](../src/mybot/config.py)（`stream_output`）
- **备注**：`count_tokens` 仍用官方计数接口，与流式无关；仅含 `tool_use`、无前置文本时 `text_stream` 可能为空，属预期。

---

### 流式增量输出与 Rich `Console` 统一

- **日期**：2026-03-28
- **现象**：引入 Rich 美化 REPL（Panel、Prompt、Markdown）后，若模型流式片段仍只用内置 **`print`**，与用户输入行的样式、着色不一致，且 Rich 与裸 **`print` 混排时终端表现容易「两套风格」。
- **背景**：[`cli.py`](../src/mybot/cli.py) 已使用 **`rich.console.Console`**；[`agent.py`](../src/mybot/agent.py) 负责 **`text_stream`** 消费。
- **解决**：
  - CLI 侧创建**单例式** `console = Console()`，调用 **`agent_loop(..., console=console)`** 传入同一实例。
  - 在 **`agent_loop`** 内对流式正文使用 **`console.print(chunk, end="", highlight=False, soft_wrap=True)`**，并与需要时 **`sys.stdout.flush()`** 配合，保证增量及时出现在终端；助手行前缀（如 **`Assistant ›:`**）同样用 **`console.print(..., end="")`** 打印，以便 **Rich 标记**（如 `[bold bright_magenta]…[/]`）生效。
  - **`console is None`** 时回退 **`print(..., end="", flush=True)`**，保留无 Rich、纯脚本或测试场景的可测性。
- **相关文件**：[`src/mybot/agent.py`](../src/mybot/agent.py)、[`src/mybot/cli.py`](../src/mybot/cli.py)

---

### 首次启动因默认空配置直接报错

- **日期**：2026-03-31
- **现象**：用户第一次运行 **`mybot`** 时，程序会生成 **`~/.mybot/config.json`**（或 `-c` 指定路径）模板，其中 **`model_id`、`anthropic_api_key`** 默认为空；紧接着 **`load_settings()`** 校验失败，终端出现 **`Config error: config.json 中的 model_id 不能为空`**（或 API key 为空），尚未进入 REPL。
- **背景**：`ensure_config_file()` 只负责「有文件、键齐全」，必填项有意留空由用户填写；旧逻辑在生成文件后立刻加载并严格校验，未给首次使用留出交互录入步骤。
- **原因**：首次启动路径上 **`load_settings` 与空默认值冲突**；非交互环境也无法在终端里提问。
- **解决**（当前方案）：
  1. **`credentials_configured()`**：在 [`config.py`](../src/mybot/config.py) 中与 `load_settings` 规则对齐，判断两项凭证是否已非空。
  2. **`run_interactive_config()`**：在 [`cli.py`](../src/mybot/cli.py) 内用 **Rich `Prompt` / `Confirm`** 引导录入 **`model_id`、`anthropic_api_key`**，以及可选的 **`anthropic_base_url`**；写回由 **`save_config_dict()`** 统一持久化。
  3. **默认 `mybot`**：若凭证未就绪且 **`stdin.isatty()`**，先跑向导再 `load_settings`；**非 TTY** 则打印配置路径并 **`typer.Exit(2)`**，提示使用 **`mybot init`** 或手动编辑。
  4. **`mybot init`** 子命令：`reconfigure=True`，在磁盘上**已有 API key** 时可选择是否更新密钥，便于改模型或 base URL 而无需重复粘贴 key。
- **相关文件**：[`src/mybot/cli.py`](../src/mybot/cli.py)、[`src/mybot/config.py`](../src/mybot/config.py)、[`README.md`](../README.md)（首次使用 / `mybot init` 说明）

---

### 模板（复制后填写）

- **日期**：
- **现象**：
- **背景**：
- **原因**：
- **解决**：
- **相关文件**：
