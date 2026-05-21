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
- **相关文件**：[`src/mybot/app/prompt.py`](../src/mybot/app/prompt.py)（`system_prompt`）
- **后续**：若在 **启动时只构建一次** `system`，长会话里注入时间会过期，见下条。

---

### 每轮刷新系统提示中的当前时间（长会话）

- **日期**：2026-03-28
- **现象**：mybot 不退出运行较长时间后，再问「现在几点 / 今天日期」，模型仍按**进程启动时**写入 system 里的时间回答，与真实时间不符。
- **背景**：`system_prompt()` 虽含 `datetime.now().astimezone()`，但旧逻辑在 `main()` 里**只调用一次** `system_prompt(settings)`，之后整段 REPL 复用同一字符串。
- **原因**：注入时间写在 **system 字符串**里，字符串不重建就不会更新；模型不会自动「想到」要去调 `bash date`。
- **解决**：在 [`cli/commands.py`](../src/mybot/cli/commands.py) 的 REPL 循环内，每次用户提交有效输入后、调用 `agent_loop(...)` 之前刷新 `system_prompt(settings)`，保证本轮（含其内多轮工具）所见的 Current local time 至少与用户发话时刻一致。
- **相关文件**：[`src/mybot/cli/commands.py`](../src/mybot/cli/commands.py)
- **备注**：同一条用户消息触发的多轮 `messages` API 仍共用本轮开始时那份 `system`；若要在**每次**模型请求前刷新时间，需把重建逻辑挪入 `agent_loop` 内部，一般不必。每轮 system 时间行变化会带来极小的 input token 波动。

---

### REPL 无流式输出（需等整段生成完才显示）

- **日期**：2026-03-28
- **现象**：终端里模型回复要等待 API **整轮响应结束**后，才由 CLI 一次性打印整段文字，长时间无反馈，体验像「卡住」。
- **背景**：早期实现使用 **`client.messages.create(...)`** 阻塞返回完整 `response`；CLI 再在 `agent_loop` 结束后遍历 `history[-1]` 的文本块打印。
- **原因**：非流式 API 本身不在传输过程中产生可消费片段；宿主侧也未订阅 SSE/增量事件，故无法边生成边显示。
- **解决**（当前方案）：
  1. 在 [`runtime/agent_stream.py`](../src/mybot/runtime/agent_stream.py) 中通过统一 `LLMClient.stream_create()` 处理流式请求，具体 provider 适配由 `llm/` 层完成。
  2. 当 **`settings.stream_output`** 为 `true` 时，在 `with` 上下文中遍历 **`stream.text_stream`**，对每个文本增量做**边收边打**（见下条 **`rich.console`** 方案）；再用 **`stream.get_final_message()`** 得到与 `create` 等价的完整消息，继续 **`stop_reason` / `tool_use`** 分支与历史写入（工具行为不变）。
  3. 配置项 **`stream_output`** 写入 [`app/config.py`](../src/mybot/app/config.py) 默认配置与 `Settings`；`false` 时不打印增量，仍依赖 CLI 在回合结束后整段打印（便于脚本或调试）。
  4. 开启流式时，CLI 不再在 `agent_loop` 返回后重复 **`print(block.text)`**，避免同一回复打印两遍。
- **相关文件**：[`src/mybot/runtime/agent.py`](../src/mybot/runtime/agent.py)、[`src/mybot/runtime/agent_stream.py`](../src/mybot/runtime/agent_stream.py)、[`src/mybot/cli/commands.py`](../src/mybot/cli/commands.py)、[`src/mybot/app/config.py`](../src/mybot/app/config.py)（`stream_output`）
- **备注**：`count_tokens` 仍用官方计数接口，与流式无关；仅含 `tool_use`、无前置文本时 `text_stream` 可能为空，属预期。

---

### 流式增量输出与 Rich `Console` 统一

- **日期**：2026-03-28
- **现象**：引入 Rich 美化 REPL（Panel、Prompt、Markdown）后，若模型流式片段仍只用内置 **`print`**，与用户输入行的样式、着色不一致，且 Rich 与裸 **`print` 混排时终端表现容易「两套风格」。
- **背景**：[`cli/commands.py`](../src/mybot/cli/commands.py) 已使用 Rich console；[`runtime/agent_stream.py`](../src/mybot/runtime/agent_stream.py) 负责 **`text_stream`** 消费。
- **解决**：
  - CLI 侧创建**单例式** `console = Console()`，调用 **`agent_loop(..., console=console)`** 传入同一实例。
  - 在 **`agent_loop`** 内对流式正文使用 **`console.print(chunk, end="", highlight=False, soft_wrap=True)`**，并与需要时 **`sys.stdout.flush()`** 配合，保证增量及时出现在终端；助手行前缀（如 **`Assistant ›:`**）同样用 **`console.print(..., end="")`** 打印，以便 **Rich 标记**（如 `[bold bright_magenta]…[/]`）生效。
  - **`console is None`** 时回退 **`print(..., end="", flush=True)`**，保留无 Rich、纯脚本或测试场景的可测性。
- **相关文件**：[`src/mybot/runtime/agent_stream.py`](../src/mybot/runtime/agent_stream.py)、[`src/mybot/cli/commands.py`](../src/mybot/cli/commands.py)

---

### 首次启动因默认空配置直接报错

- **日期**：2026-03-31
- **现象**：用户第一次运行 **`mybot`** 时，程序会生成 **`~/.mybot/config.json`**（或 `-c` 指定路径）模板，其中 **`model_id`、`anthropic_api_key`** 默认为空；紧接着 **`load_settings()`** 校验失败，终端出现 **`Config error: config.json 中的 model_id 不能为空`**（或 API key 为空），尚未进入 REPL。
- **背景**：`ensure_config_file()` 只负责「有文件、键齐全」，必填项有意留空由用户填写；旧逻辑在生成文件后立刻加载并严格校验，未给首次使用留出交互录入步骤。
- **原因**：首次启动路径上 **`load_settings` 与空默认值冲突**；非交互环境也无法在终端里提问。
- **解决**（当前方案）：
  1. **`credentials_configured()`**：在 [`app/config.py`](../src/mybot/app/config.py) 中与 `load_settings` 规则对齐，判断当前 active model 档案是否完整。
  2. **`run_interactive_config()`**：在 [`cli/config_wizard.py`](../src/mybot/cli/config_wizard.py) 内用 **Rich `Prompt` / `Confirm`** 引导录入 **`api_type`、`model_id`、`api_key`**，以及可选的 **`base_url`**；写回由 **`save_config_dict()`** 统一持久化。
  3. **默认 `mybot`**：若凭证未就绪且 **`stdin.isatty()`**，先跑向导再 `load_settings`；**非 TTY** 则打印配置路径并 **`typer.Exit(2)`**，提示使用 **`mybot init`** 或手动编辑。
  4. **`mybot init`** 子命令：`reconfigure=True`，在磁盘上**已有 API key** 时可选择是否更新密钥，便于改模型或 base URL 而无需重复粘贴 key。
- **相关文件**：[`src/mybot/cli/commands.py`](../src/mybot/cli/commands.py)、[`src/mybot/cli/config_wizard.py`](../src/mybot/cli/config_wizard.py)、[`src/mybot/app/config.py`](../src/mybot/app/config.py)、[`README.md`](../README.md)（首次使用 / `mybot init` 说明）

---

### REPL 单会话：无法并行保留多段对话

- **日期**：2026-03-31
- **现象**：进程内只有**一条**连续 `history`，换话题只能清空或覆写；退出后若要接着聊，只能靠「同一段内存式历史」的旧设计，无法按主题切换、也不便于与「每条线程单独落盘」对齐。
- **背景**：早期 REPL 在 CLI 中维护单一列表，作为发给模型的 `messages`；没有持久化的「会话」抽象，多窗口/多任务心智模型与产品预期不符。
- **原因**：未引入**会话标识**与**按会话存储**；压缩/归并逻辑若绑定在全局历史上，也无法按线程隔离。
- **解决**（当前会话管理方案）：
  1. **模型**：[`sessions/manager.py`](../src/mybot/sessions/manager.py) 中 **`Session`**（`key`、`title`、`messages`、元数据如滚动摘要 **`consolidated_prefix`**）与 **`SessionManager`**；每条会话对应 **`state_dir/sessions/<safe_key>.jsonl`**，读写 JSONL。
  2. **REPL**：启动时用 **`uuid4().hex`** 作为 **`chat_id`**，`get_or_create` 加载或新建；每轮用户发言后 **`agent_loop`** 仍操作当前 **`session.messages`**（与 `history` 同一引用），回合结束 **`manager.save(session)`**。
  3. **切换**：**`/session`**（及 **`/session list`**、**`/session <n>`**、**`/session new`**）经 **`_handle_slash_session`** 保存当前会话、**`load_fresh`** 目标或新建会话，更新 **`session` / `history`**；列表由磁盘会话与「仅内存未落盘当前会话」**`merge_list_with_current`** 合并展示。
  4. **agent**：[`runtime/agent.py`](../src/mybot/runtime/agent.py) 入口使用 **`Session`**，通过 **`build_api_messages(session)`** 组装 API 消息（含摘要前缀），并在会话粒度上归并。
- **相关文件**：[`src/mybot/sessions/manager.py`](../src/mybot/sessions/manager.py)、[`src/mybot/cli/commands.py`](../src/mybot/cli/commands.py)、[`src/mybot/runtime/agent.py`](../src/mybot/runtime/agent.py)、[`src/mybot/runtime/agent_context.py`](../src/mybot/runtime/agent_context.py)

---

### 多会话下 agent 无法默认「记住」用户信息

- **日期**：2026-03-31
- **现象**：切换 **`/session new`** 或另开会话后，**模型上下文不包含**其他会话里聊过的昵称、偏好、技术栈等；用户期望「你们都叫 mybot、同一份 workspace，就该像一直认识我」，但实际每条线程的 **`messages`** 相互独立，API 侧没有全局用户记忆。
- **背景**：会话隔离是刻意设计（见上条）；**持久化**只落在各 **`sessions/*.jsonl`**，没有把「用户画像」自动合并进每一条新会话的 prompt。
- **原因**：大模型无独立长期记忆；跨会话共性只能来自 **workdir 内可读文件** 或 **每轮显式注入 system**。此前若未约定「写哪里、谁来维护」，模型不会稳定地把偏好落到磁盘，新会话也读不到。
- **解决**：在 **系统提示词** 中固定两件事（由 [`app/prompt.py`](../src/mybot/app/prompt.py) 的 **`system_prompt()`** 拼接）：
  1. **`USER.md`**：非空时通过 **`_user_profile_block()`** 注入 **「User profile」** 节，把全局 `~/.mybot/USER.md` 的内容并入 **system**，使不同项目与会话都能共享同一份长期用户说明。
  2. **维护规则**：通过 user profile 专用工具维护 **`USER.md`**，要求模型在用户透露**可持续**的画像信息时，先读再做小步精确更新；避免把聊天流水写入文件，也不要每条用户消息都改。首次同步的模板见 [`templates/USER.md`](../src/mybot/templates/USER.md)。
- **相关文件**：[`src/mybot/app/prompt.py`](../src/mybot/app/prompt.py)、[`src/mybot/tools/user_profile.py`](../src/mybot/tools/user_profile.py)、[`src/mybot/templates/USER.md`](../src/mybot/templates/USER.md)

---

### provider 不支持 `count_tokens` 时，压缩逻辑若无回退会失去上下文预算依据

- **日期**：2026-04-03
- **现象**：某些 provider 或代理接口不支持 `count_tokens`，或者直接返回 404 / 异常；若宿主完全依赖官方计数接口，就无法估算当前上下文大小，进而影响压缩阈值判断、日志观测与后续请求预算控制。
- **背景**：mybot 会在会话压缩与请求准备阶段统计输入 token 数，但不同 provider 对 token counting endpoint 的支持并不一致。
- **原因**：旧实现把 `count_tokens` 视为理所当然可用；一旦 provider 不支持，统计链路就直接中断，没有降级方案。
- **解决**：
  1. 在 [`src/mybot/compaction/estimate.py`](../src/mybot/compaction/estimate.py) 中优先调用 `LLMClient.count_tokens()`。
  2. 若返回 `None`，或调用过程中抛出异常，则自动回退到本地粗略估算。
  3. 估算策略按字符近似：英文约 4 字符 / token，中文约 1.5 字符 / token，并把 `system`、`tools` 与 `messages` 一并纳入估算。
  4. 日志中区分 `input_tokens (api)` 与 `input_tokens (estimate)`，让调用方知道当前数字来自官方接口还是降级估算。
- **相关文件**：[`src/mybot/compaction/estimate.py`](../src/mybot/compaction/estimate.py)、[`tests/unit/test_compaction_estimate.py`](../tests/unit/test_compaction_estimate.py)
- **备注**：本地估算不是为了追求计费级精度，而是为了在 provider 能力不完整时，仍保留一个足够可用的上下文预算信号。

---

### 网络异常会把整段 REPL 直接打崩，用户只能重启进程

- **日期**：2026-04-16
- **现象**：模型请求若因网络波动、provider 临时异常或其他 `agent_loop` 内错误失败，旧 REPL 可能直接抛异常退出；用户不仅当前这一轮失败，连整个交互进程都被打断，只能重新启动 `mybot`。
- **背景**：这类问题常见于本地网络不稳定、远端 API 短暂不可用、或工具链路内部抛出运行时异常时。
- **原因**：旧 REPL 在主输入循环里直接调用 `agent_loop(...)`，但缺少对通用异常的边界保护；一旦异常冒泡到最外层，整个会话循环就会终止。
- **解决**：
  1. 在 [`src/mybot/cli/commands.py`](../src/mybot/cli/commands.py) 的主 REPL 循环中，为 `agent_loop(...)` 增加通用 `except Exception` 保护。
  2. 终端只提示 `Agent error (...)`，保留当前 REPL 进程，允许用户直接重试或开启新会话。
  3. 若本轮用户消息刚 append 进历史但 agent 失败，则把这条尾部 user message 回滚，避免把一次失败请求残留到会话历史里。
  4. 同时记录 warning 日志，便于后续定位真实异常，而不把整个恢复成本转嫁给用户。
- **相关文件**：[`src/mybot/cli/commands.py`](../src/mybot/cli/commands.py)
- **备注**：这条修复的重点是把「单轮失败」降级为「可恢复错误」，而不是承诺所有网络异常都能自动重试成功。

---

### MCP 连接超时时直接取消任务，会与 anyio cancel scope 冲突

- **日期**：2026-04-17
- **现象**：配置 MCP 后，某些 server 在连接超时路径上不只是简单失败，而是抛出额外的运行时异常；表现上像「明明只是超时，为什么还炸出一串 event loop / cancel scope 错误」。
- **背景**：问题出现在 MCP 连接管理器为每个 server 设置独立超时时。底层 MCP 客户端内部使用 anyio `TaskGroup` / cancel scope，而宿主侧又希望在超时后尽快放弃等待。
- **原因**：若直接用 `asyncio.wait_for()` 或类似会主动取消任务的超时机制，超时时会向底层连接协程注入取消；这会与 MCP 内部 anyio 的 cancel scope 语义冲突，进而触发额外的运行时异常，而不只是一个干净的 timeout 状态。
- **解决**：
  1. 在 [`src/mybot/remote/mcp_manager.py`](../src/mybot/remote/mcp_manager.py) 的单 server 连接逻辑中，改用 `asyncio.wait()` 实现超时等待。
  2. `asyncio.wait()` 到时后只停止等待，不主动取消底层任务，避免向 MCP 内部 anyio 结构注入 `CancelledError`。
  3. 超时 server 仅标记为 `timeout` 并记录 warning，其余 server 继续正常连接，不让单点失败污染整体初始化。
- **相关文件**：[`src/mybot/remote/mcp_manager.py`](../src/mybot/remote/mcp_manager.py)
- **备注**：这条的关键教训是，跨 `asyncio` / `anyio` 边界做超时控制时，要区分「停止等待」和「取消底层任务」两件事。

---

### `Ctrl+C` 中断后，后续对话可能直接报 OpenAI 400

- **日期**：2026-04-20
- **现象**：用户在 REPL 中按 **`Ctrl+C`** 中断一轮生成后，下一次继续聊天可能直接失败，报错类似：`messages[168] assistant must provide content, reasoning_content or tool_calls`。
- **背景**：常见于模型尚未真正开始输出文本时就中断，终端会出现 **`Interrupted before streaming started`**；之后同一会话继续提问即可复现。
- **原因**：中断路径会构造一个 **空的 assistant 响应**（`content=[]`），旧逻辑仍把它写入 `session.messages`。后续 OpenAI 适配层把这条消息转换成 **`{"role": "assistant", "content": null}`** 一类非法请求体，而 OpenAI 要求 assistant 消息至少包含 `content`、`reasoning_content` 或 `tool_calls` 之一，因此直接返回 400。
- **解决**：
  1. 在 [`runtime/agent.py`](../src/mybot/runtime/agent.py) 中，若本轮 `response.content` 为空，则**不要写入** assistant 历史。
  2. 在 [`llm/adapter.py`](../src/mybot/llm/adapter.py) 的 **`_anthropic_to_openai_messages()`** 中，遇到既无文本也无工具调用的 assistant 消息时**直接跳过**，避免生成非法 OpenAI message。
  3. 对“用户主动中断”这种空响应不再打 warning，避免每次 `Ctrl+C` 都出现误导性日志。
- **相关文件**：[`src/mybot/runtime/agent.py`](../src/mybot/runtime/agent.py)、[`src/mybot/llm/adapter.py`](../src/mybot/llm/adapter.py)

---

### MCP 首次冷启动常失败，第二次重试却成功

- **日期**：2026-04-20
- **现象**：配置 MCP 后，首次启动 REPL 经常看到 MCP 连接失败；不改配置直接再启动一次，又能正常连上。
- **背景**：主要出现在使用 **`npx -y ...`** 启动的 stdio MCP server（如官方 filesystem server）时。首次运行需要下载 npm 包，后续运行命中本地缓存。
- **原因**：旧逻辑在 [`remote/mcp_manager.py`](../src/mybot/remote/mcp_manager.py) 中把单个 MCP 连接超时写死为 **15 秒**。`npx` 冷启动常常超过这个阈值，导致第一次被判定为 timeout；第二次因依赖已缓存在 npm cache 中，启动只需几秒，所以表面上表现为“第一次失败、第二次成功”。
- **解决**：把 MCP 连接默认超时提高到 **30 秒**，覆盖大多数 `npx` 冷启动场景；README 也补充说明该现象与 npm 首次下载缓存有关，而不是单纯网络偶发抖动。
- **相关文件**：[`src/mybot/remote/mcp_manager.py`](../src/mybot/remote/mcp_manager.py)、[`README.md`](../README.md)

---

### plan mode 生成草案时没有 thinking 状态，交互体验像卡住

- **日期**：2026-05-02
- **现象**：进入 plan mode 后让模型生成计划草案时，终端在请求发出后长时间没有任何可见反馈；即使底层其实仍在正常等待模型返回，用户主观体验也很像「卡住」或「没开始工作」。
- **背景**：普通 build 模式下，agent 主循环已有 `mybot is thinking...` 状态提示；但 plan mode 的草案生成走了另一套入口，交互反馈没有完全对齐。
- **原因**：plan mode 与常规 agent loop 的 UI 路径分离，旧实现只关注计划文本生成本身，没有把 loading / thinking 指示一并补上，导致两种模式的等待体验不一致。
- **解决**：
  1. 在 plan mode 生成草案的 CLI 路径中补上与主 agent 一致的 `console.status("mybot is thinking...")`。
  2. 在成功、失败与中断路径上统一关闭 thinking 状态，避免残留 spinner。
  3. 保持 plan mode 与 build mode 的交互反馈一致，减少用户误判为卡死的情况。
- **相关文件**：[`src/mybot/cli/plan_handlers.py`](../src/mybot/cli/plan_handlers.py)、[`tests/unit/test_plan_mode_status.py`](../tests/unit/test_plan_mode_status.py)
- **备注**：这条更偏交互体验问题，但在命令行代理里很重要，因为用户通常先根据「有没有反馈」判断程序是否还活着。

---

### LLM 遇到 429 限流时，旧逻辑会把整轮任务直接判失败

- **日期**：2026-05-05
- **现象**：在调用 Anthropic 或 OpenAI 兼容接口时，若短时间内请求较多，provider 返回 **429 rate limit**；旧逻辑会把这一轮直接当作失败，导致用户看到报错，或 eval / agent 执行半途终止。
- **背景**：这类错误常见于多轮工具调用、批量评测或短时间重复请求。很多场景下限流是暂时性的，稍等几秒后重试即可恢复。
- **原因**：旧实现缺少面向限流的重试机制，把 429 与普通不可恢复错误同等处理；结果是把 provider 的瞬时节流直接暴露成产品侧失败。
- **解决**：
  1. 在 LLM 适配层为 429 增加指数退避重试。
  2. 同时覆盖 Anthropic 与 OpenAI 两类接入，避免不同 provider 行为不一致。
  3. 设定最大重试次数，既提高成功率，也避免在持续限流时无限等待。
  4. eval 相关策略同步减少无效请求，降低触发限流的概率。
- **相关文件**：[`src/mybot/llm/adapter.py`](../src/mybot/llm/adapter.py)、[`src/mybot/eval/strategies/plan_then_execute.py`](../src/mybot/eval/strategies/plan_then_execute.py)、[`src/mybot/eval/task_types/workspace_task.py`](../src/mybot/eval/task_types/workspace_task.py)
- **备注**：这条修复的重点不是「永远规避限流」，而是在可恢复的节流场景下把瞬时失败转成自动恢复。

---

### OpenAI 兼容流式返回里的 usage 位置不稳定，token 统计可能缺失

- **日期**：2026-05-05
- **现象**：同样一轮请求，模型回复文本正常，但 token 使用统计有时为空或不完整；表现为功能没坏，但成本统计、调试信息或 eval 数据不准。
- **背景**：OpenAI 兼容接口在非流式与流式场景下，`usage` 字段出现的位置并不完全一致；有的在最终 response 上，有的在 stream chunk 上，还有的包在 response wrapper 里。
- **原因**：旧适配逻辑若只从单一固定位置读取 `usage`，就会在某些 provider / SDK 返回结构下漏掉 token 统计信息。
- **解决**：
  1. 在 OpenAI 兼容适配层中优先读取标准位置上的 `usage`。
  2. 若标准位置缺失，则从 stream chunk 或 response wrapper 中做 fallback 提取。
  3. 保持「回复内容正常」与「usage 尽可能补全」两条逻辑解耦，避免为统计问题影响主流程。
- **相关文件**：[`src/mybot/llm/openai_adapter.py`](../src/mybot/llm/openai_adapter.py)、[`tests/unit/test_llm_openai_usage.py`](../tests/unit/test_llm_openai_usage.py)
- **备注**：这条更偏可观测性与成本核算问题；若不记录，后续很容易误以为是 token 追踪器本身不稳定。

---

### provider 偶发返回空 assistant 响应，单轮对话直接失败

- **日期**：2026-05-06
- **现象**：请求已成功发出，但某些 provider 偶发返回一条空的 assistant 响应；CLI 侧没有正文、也没有工具调用，用户看到的效果通常是本轮直接失败，或像「模型什么都没说」。
- **背景**：出现在 `agent_loop` 正常请求模型后，返回结果既无文本块、也无 `tool_use` 内容的场景。该问题不是用户输入可稳定复现，更像底层模型或网关偶发异常响应。
- **原因**：旧逻辑默认认为 provider 只要成功返回 HTTP 响应，就一定会带合法 assistant 内容；但实际接入层偶尔会给出空 `content`，而宿主没有兜底重试机制，导致这一轮直接报错或静默失败。
- **解决**：
  1. 在 [`src/mybot/runtime/agent.py`](../src/mybot/runtime/agent.py) 中增加空 assistant 响应重试逻辑。
  2. 若 `response.content` 为空且并非用户主动中断，则允许按 `_EMPTY_ASSISTANT_RETRY_LIMIT` 进行一次重试。
  3. 只有在重试后仍为空时，才抛出 `provider returned empty assistant response`，避免把 provider 的偶发空包直接暴露成用户侧失败。
- **相关文件**：[`src/mybot/runtime/agent.py`](../src/mybot/runtime/agent.py)、[`tests/behavior/test_agent_basic_reply.py`](../tests/behavior/test_agent_basic_reply.py)
- **备注**：该修复针对的是「provider 返回了空响应」而不是「用户中断」；用户 `Ctrl+C` 的空响应问题见 2026-04-20 那条记录。

---

### `/init` 分析结果为空时，不能反向覆盖已有 AGENTS.md 有效内容

- **日期**：2026-05-08
- **现象**：执行 `/init` 或刷新 AGENTS 文档时，如果 LLM 分析结果为空、缺节或结构不完整，旧流程可能仍继续写文件；最坏情况下会把原本可用的 **`AGENTS.md`** 自动块覆盖成更差甚至空的内容。
- **背景**：AGENTS 初始化与刷新依赖代码扫描和 LLM 分析结果；而分析结果并不总是稳定，有时会出现 `empty`、缺少支持节、或无法可靠解析的情况。
- **原因**：旧逻辑对「分析失败 / 分析为空」与「分析成功但内容更新」区分不够严格，导致自动刷新步骤在低质量结果下仍可能落盘。
- **解决**：
  1. 将 AGENTS 初始化入口统一到 `/init`，收敛逻辑分支，减少不同入口行为漂移。
  2. 在刷新流程中把 `analysis_empty` 视为**不更新文件**，保留当前 `AGENTS.md`。
  3. 自动区块更新时继续保留手写的 manual notes，避免自动分析覆盖人工维护内容。
  4. 只有在分析结果足够完整、可解析时，才写回自动生成区块。
- **相关文件**：[`src/mybot/app/agents_init.py`](../src/mybot/app/agents_init.py)、[`src/mybot/app/agents_analyzer.py`](../src/mybot/app/agents_analyzer.py)、[`tests/unit/test_agents_init.py`](../tests/unit/test_agents_init.py)
- **备注**：这类问题的风险不在于「命令报错」，而在于自动化流程悄悄把已有正确文档变坏，因此值得单独记录。

---

### 远程模式错误暴露本地 CLI slash 命令，导致帮助信息误导

- **日期**：2026-05-09
- **现象**：在远程模式下查看 slash 帮助时，用户可能看到 `/plan`、`/build`、`/clear-plan`、`/session`、`/compact` 等命令，但其中不少其实只适用于本地 CLI，会让远程用户误以为这些命令同样可用。
- **背景**：项目同时支持本地 REPL 与远程服务，两者共用部分 slash 命令格式化逻辑。
- **原因**：旧的帮助输出没有严格区分运行模式；本地 CLI 才支持的命令被一并展示给远程入口，导致「帮助信息比真实能力更大」。
- **解决**：
  1. 在 [`src/mybot/cli/slash_commands.py`](../src/mybot/cli/slash_commands.py) 的 `format_slash_help()` 中按 `mode` 区分输出。
  2. 仅当 `mode == "cli"` 时展示 `/plan`、`/build`、`/clear-plan`、`/session`、`/compact`、`q/exit/bye` 等本地专属命令。
  3. 远程模式只保留真正可用的公共命令，避免用户因帮助文案而误操作。
- **相关文件**：[`src/mybot/cli/slash_commands.py`](../src/mybot/cli/slash_commands.py)、[`tests/unit/test_slash_commands.py`](../tests/unit/test_slash_commands.py)
- **备注**：这类问题本质上是「产品能力边界未在帮助文本中准确表达」，比实现报错更隐蔽，因为用户通常先相信帮助文案。

---

### QQ/远程回复里截图已生成，但消息没有把图片带回去

- **日期**：2026-05-09
- **现象**：模型成功调用截图相关工具后，远程用户能收到文本回复，但看不到实际截图；表面上像「工具执行成功了，但机器人没把图发出来」。
- **背景**：问题主要出现在 QQ 等远程 transport。截图可能来自桌面截图工具，也可能来自 Playwright 一类工具；两者在 `tool_result` 中返回路径的格式并不完全一致。
- **原因**：旧逻辑主要关注 assistant 最后一段文本，没有系统地从工具结果里提取可回传的图片路径。桌面截图通常以 JSON 字段返回 `path` / `abs_path`，而 Playwright 截图可能只在 markdown 文本里给出类似 `./xxx.png` 的链接，导致回复组装层漏掉附件。
- **解决**：
  1. 在回复组装逻辑中统一扫描工具结果，提取桌面截图结果中的图片路径。
  2. 同时兼容从 markdown 链接里识别 Playwright 截图路径，避免只支持单一结果格式。
  3. 远程 transport 返回消息时显式携带 `image_paths`，让文本与图片一起发出。
  4. 当截图数量超过单次回传上限时，只回前 N 张，并在文本中补充说明，避免 silently drop。
- **相关文件**：[`src/mybot/runtime/message_reply.py`](../src/mybot/runtime/message_reply.py)、[`src/mybot/transports/qq.py`](../src/mybot/transports/qq.py)、[`tests/unit/test_message_router.py`](../tests/unit/test_message_router.py)

---

### 远程 slash 命令在移动端文本格式下容易识别失败

- **日期**：2026-05-09
- **现象**：同样是输入 `/status`、`/help` 这类远程 slash 命令，在移动端或 IM 平台转发后，机器人有时识别不到；用户看起来明明发的是命令，但系统却把它当普通聊天文本处理。
- **背景**：远程命令并不像本地 CLI 那样来自干净的终端输入。QQ / 移动端文本里可能混入全角斜杠、零宽字符、尾随空白、换行，或大小写差异。
- **原因**：若命令提取逻辑只按「首字符必须是标准 `/`，且整串完全匹配」这种理想输入判断，就会被移动端注入的格式噪音干扰，导致本来合法的命令落不到 slash 路径。
- **解决**：
  1. 在远程命令解析前先做标准化：把全角 `／` 归一成 `/`，移除零宽字符，裁剪多余空白与换行。
  2. 命令名统一转小写，兼容 `/HELP` 之类输入。
  3. 只接受明确支持的远程命令，对 `/init-agents`、`/refresh-agents`、未知命令或「帮我解释 /status」这类自然语言引用保持拒绝，避免误触发。
- **相关文件**：[`src/mybot/runtime/remote_commands.py`](../src/mybot/runtime/remote_commands.py)、[`src/mybot/runtime/message_router.py`](../src/mybot/runtime/message_router.py)、[`tests/unit/test_message_router.py`](../tests/unit/test_message_router.py)
- **备注**：这类兼容问题往往不出现在本地开发终端，而是在真实移动端输入链路里暴露出来，因此很适合记录进排障笔记。

---

### 后台进程注册表写在 workspace 内，跨项目或清理仓库时容易丢状态

- **日期**：2026-05-11
- **现象**：通过 shell 工具启动的后台服务虽然仍在运行，但其注册信息若写在项目工作目录内，可能在切换项目、清理 workspace、或多个项目并行时变得混乱；表现为后台服务「还活着」，但工具侧查不到、日志也不在稳定位置。
- **背景**：mybot 支持记录后台进程的 PID、命令与日志路径，但这份注册表早期放在 `workdir/services/...` 一类路径下。
- **原因**：
  - 工作区目录不是稳定状态目录，会随项目切换、仓库清理、临时目录变化而变化。
  - 后台进程本质上属于 mybot 的运行时状态，更适合归档到 `state_dir`，而不是业务仓库本身。
  - 旧路径还会让代码文件和运行时元数据混在一起，增加误删和误提交风险。
- **解决**：
  1. 将后台服务注册表迁移到 `state_dir/background/registry.json`。
  2. 将后台日志目录统一放到 `state_dir/background/logs/`。
  3. 在 [`src/mybot/tools/bg_registry.py`](../src/mybot/tools/bg_registry.py) 中保留对旧 `workdir/services/registry.json` 的只读兼容加载，避免升级后立刻丢失已登记记录。
  4. 工具注册与 shell 启动逻辑同步改为使用新的 `state_dir` 位置。
- **相关文件**：[`src/mybot/tools/bg_registry.py`](../src/mybot/tools/bg_registry.py)、[`src/mybot/tools/shell.py`](../src/mybot/tools/shell.py)、[`src/mybot/tools/registry.py`](../src/mybot/tools/registry.py)
- **备注**：这次调整的核心不是「后台进程能力增强」，而是把运行状态从业务工作区里剥离出来，降低状态漂移与误清理风险。

---

### skills 仅靠静态提示暴露不全，模型不知道有哪些可用技能

- **日期**：2026-05-12
- **现象**：即使本地或用户目录里已经存在 skill，模型也可能不知道当前有哪些技能可用、技能来自哪里、该读取哪个文件，导致 skill 体系「实际装了，但模型不会用」。
- **背景**：项目开始支持从多个位置加载 skill，包括工作区与用户级目录；skill 数量和来源不再固定。
- **原因**：
  - 旧设计更偏向静态注入或固定列表，随着 skill 目录变成动态来源后，提示词里那份「可用技能列表」容易过期。
  - 模型不知道某个 skill 是否存在，也不知道该去读 `SKILL.md` 还是其他资源文件，因此经常退化成「假设有某技能」或完全忽略 skill。
- **解决**：
  1. 引入动态 skill 发现机制，由运行时根据当前工作区和用户 skills 目录实时生成可用 skill 摘要。
  2. 新增显式工具用于列出技能与读取技能资源，让模型不再依赖猜测。
  3. 对 skill 资源路径做目录逃逸校验，要求资源路径必须是 skill 目录内的相对路径，避免读取越界文件。
  4. 同步补充用户画像读取和更新工具，形成「长期用户信息」与「可复用技能说明」两条独立但都可被模型主动读取的知识来源。
- **相关文件**：[`src/mybot/app/skills_loader.py`](../src/mybot/app/skills_loader.py)、[`src/mybot/tools/skills.py`](../src/mybot/tools/skills.py)、[`src/mybot/tools/schemas.py`](../src/mybot/tools/schemas.py)、[`src/mybot/app/config.py`](../src/mybot/app/config.py)
- **备注**：这条更偏「能力可发现性」问题。不是 skill 功能本身不存在，而是模型缺少一套可靠的发现与读取路径。

---

### `USER.md` 不存在时，跨会话画像维护容易落空

- **日期**：2026-05-12
- **现象**：系统虽然要求模型维护用户画像，但当全局 `USER.md` 尚未创建时，模型侧第一次读写容易失败，导致「规则里说会记住，实际没有落盘」。
- **背景**：此前系统提示已要求维护全局用户画像，但文件存在性依赖外部准备。
- **原因**：长期记忆文件如果不是天然存在，模型第一次尝试维护时就会遇到目标文件缺失；只靠提示词约束不足以保证文件生命周期稳定。
- **解决**：
  1. 在 [`src/mybot/tools/user_profile.py`](../src/mybot/tools/user_profile.py) 中增加 `_ensure_user_profile()`。
  2. 当 `USER.md` 不存在时，从模板目录自动复制初始化，再执行读取或替换。
  3. 这样既保留了统一格式，也避免首次维护画像时因为文件不存在而失败。
- **相关文件**：[`src/mybot/tools/user_profile.py`](../src/mybot/tools/user_profile.py)、[`src/mybot/templates/USER.md`](../src/mybot/templates/USER.md)

---

### 系统提示词过重，轻消息也带大量无关上下文导致 token 浪费

- **日期**：2026-05-13
- **现象**：用户仅发送一句 `hi`，input token 就达到 `10.1k`，成本约 `$0.03`；即使不涉及任何代码或项目任务，系统提示词中也包含了完整的项目说明文档、工具枚举表和用户画像模板。
- **背景**：mybot 的 `system_prompt()` 在每轮请求中都会将 `AGENTS.md` 全文、一张包含 20+ 工具的 Markdown 表格、以及默认 `USER.md` 模板拼入 system prompt。
- **原因**：
  - `AGENTS.md` 全文通过 `_steering_block()` 直接注入 system prompt，即使当前对话只是闲聊。
  - 工具信息在 API 层已通过 `tools=` 参数完整传给模型，prompt 里那张长表属于重复描述，额外消耗约 2k-4k token。
  - 默认 `USER.md` 模板内容为空壳，但仍被整段注入。
  - 三者叠加使得每次请求的固定开销远超实际需要。
- **解决**（分三步）：
  1. **`AGENTS.md` 改为按需读取**：移除 `_steering_block()` 全文注入，在 system prompt 中仅保留一条短规则，说明 `AGENTS.md` 的路径和读取时机（涉及代码、调试、测试、构建、仓库约定时先读，闲聊不读）。
  2. **删除长工具表，改为短工具策略**：移除 `_builtin_tool_rows` / `_tools_table` 整张 Markdown 表，替换为 6-8 行工具使用策略，保留关键偏好（`glob`/`grep` 优先搜索、`apply_patch` 优先编辑等）。
  3. **新增 `list_tools` 工具**：在 `tools/schemas.py` 中声明 `list_tools` schema，在 `tools/tooling.py` 中实现，在 `tools/registry.py` 中接入；返回当前 session 实际注册的工具列表（含 builtin 和 MCP），prompt 中要求模型在用户询问工具时优先调用 `list_tools` 而非凭记忆回答。
- **效果**：
  - `hi` 的 input token 从 `10.1k` 降至 `6.3k`。
  - 项目类任务因 `AGENTS.md` 按需读取，减少无效注入。
  - 工具列表回答更准确，不再混入外层环境工具（如 `image_gen`、`multi_tool_use.parallel`）。
- **相关文件**：[`src/mybot/app/prompt.py`](../src/mybot/app/prompt.py)、[`src/mybot/tools/schemas.py`](../src/mybot/tools/schemas.py)、[`src/mybot/tools/tooling.py`](../src/mybot/tools/tooling.py)、[`src/mybot/tools/registry.py`](../src/mybot/tools/registry.py)
- **备注**：工具幻觉无法 100% 根治（LLM 自然语言生成仍可能口嗨），但通过 `list_tools` 真实查询 + prompt 约束可显著降低概率。

---

### DeepSeek / 小米推理模型返回 `reasoning_content` 未回传导致 400

- **日期**：2026-05-13
- **现象**：使用 DeepSeek 或小米等支持 thinking mode 的模型时，第一轮对话正常，第二轮开始偶发报错：`The reasoning_content in the thinking mode must be passed back to the API`，HTTP 400。GPT-5.5 等模型不受影响。
- **背景**：mybot 的 OpenAI 兼容适配层只处理了 `content` 和 `tool_calls`，没有处理 `reasoning_content` 字段。
- **原因**：
  - DeepSeek / 小米的推理模型在 assistant 响应中会返回 `reasoning_content` 字段，表示模型的思考过程。
  - API 要求后续请求必须把 `reasoning_content` 原样传回。
  - 旧 adapter 在三个环节都丢失了该字段：
    1. `_openai_response_to_llm()` 只提取 `msg.content` 和 `msg.tool_calls`，丢弃 `msg.reasoning_content`。
    2. `_OpenAIStream.text_stream` 只收集 `delta.content`，不收集 `delta.reasoning_content`。
    3. `_anthropic_to_openai_messages()` 回传 assistant 消息时没有 `reasoning_content` 字段。
  - 结果：第 1 轮收到的 `reasoning_content` 被丢掉 → 存入 session 时没有 → 第 2 轮回传时缺失 → API 拒绝。
  - GPT 模型不返回 `reasoning_content`，所以不受影响。
- **解决**：
  1. **`LLMResponse` 新增可选字段**：`reasoning_content: str | None = None`，默认不影响任何现有代码。
  2. **非流式接收**：在 `_openai_response_to_llm()` 中从 `msg.reasoning_content` 提取思考内容，传入 `LLMResponse`。
  3. **流式接收**：在 `_OpenAIStream.__init__` 中初始化 `_reasoning_parts`，在 `text_stream` 中收集 `delta.reasoning_content`，在 `get_final_response()` 中拼接后传入 `LLMResponse`。
  4. **session 存储**：在 `agent.py` 和 `subagent.py` 中，存 assistant 消息时检查 `response.reasoning_content`，非空则写入消息 dict。
  5. **回传**：在 `_anthropic_to_openai_messages()` 中，检查 assistant 消息的 `reasoning_content`，非空则加入 OpenAI assistant message。
- **相关文件**：[`src/mybot/llm/adapter.py`](../src/mybot/llm/adapter.py)、[`src/mybot/llm/openai_adapter.py`](../src/mybot/llm/openai_adapter.py)、[`src/mybot/runtime/agent.py`](../src/mybot/runtime/agent.py)、[`src/mybot/runtime/subagent.py`](../src/mybot/runtime/subagent.py)、[`tests/unit/test_llm_openai_usage.py`](../tests/unit/test_llm_openai_usage.py)
- **备注**：对 GPT 和 Anthropic 模型零影响——GPT 不返回 `reasoning_content`，Anthropic 走独立适配层不经过 `_anthropic_to_openai_messages()`。

---

### OpenAI 兼容推理模型的 `reasoning_content` 捕获与持久化补丁

- **日期**：2026-05-13
- **现象**：修复基础 `reasoning_content` 回传后，远程 QQ 会话仍可能在 `mybot serve` 重启后报 `The reasoning_content in the thinking mode must be passed back to the API`；同时观察 `sessions/*.jsonl` 时，会看到同一个新会话里有些 assistant 行带 `reasoning_content`，有些没有。
- **背景**：问题主要发生在 OpenAI-compatible thinking mode 模型（如小米 / DeepSeek 类接口）。本地 CLI 与远程 `serve` 的复现差异很明显：CLI 默认启动随机新 `chat_id`，只有手动 `/session` 切换后才加载旧 JSONL；QQ 远程会话 key 固定为 `qq:private:<openid>`，`serve` 重启后会自然恢复同一个 JSONL。
- **原因**：
  - 部分 OpenAI SDK / 兼容服务不会把扩展字段暴露为 `msg.reasoning_content` 或 `delta.reasoning_content`，而是放在 `model_extra["reasoning_content"]` 或 dict 结构里。若只读直接属性，流式和非流式都可能漏捕获。
  - `SessionManager.save()` 原先只把消息落盘为 `role + content`，会丢弃 assistant 消息上的 `reasoning_content`。进程内缓存还在时下一轮可能正常；一旦 `serve` 重启从 JSONL 恢复，就会缺字段并触发 provider 校验。
  - 并非每条 assistant 消息都一定有 `reasoning_content`。只有 provider 当轮实际返回了该字段，宿主才应保存和回传；工具调用轮或简单文本轮可能本来就没有，不能伪造。
- **解决**：
  1. 在 OpenAI 兼容适配层新增统一提取逻辑，依次兼容直接属性、`model_extra` 和 dict 形式的 `reasoning_content`。
  2. 非流式 `_openai_response_to_llm()` 与流式 `_OpenAIStream.text_stream` 都改用统一提取逻辑，确保新响应进入 `LLMResponse.reasoning_content`。
  3. `SessionManager._message_to_jsonable()` 保存消息时保留非空 `reasoning_content`，使 `state_dir/sessions/*.jsonl` 可在进程重启后恢复完整上下文。
  4. 对缺失字段的旧历史不做伪造修复；建议通过 `/new` 或删除对应远程 session JSONL 开启新会话。
  5. 判断标准：新 JSONL 中“有些 assistant 行没有 `reasoning_content`”本身不代表 bug，只有 provider 实际返回过但宿主未保存时才是问题。
- **相关文件**：[`src/mybot/llm/openai_adapter.py`](../src/mybot/llm/openai_adapter.py)、[`src/mybot/sessions/manager.py`](../src/mybot/sessions/manager.py)、[`tests/unit/test_llm_openai_usage.py`](../tests/unit/test_llm_openai_usage.py)、[`tests/unit/test_session.py`](../tests/unit/test_session.py)
- **备注**：这条记录补充上一条的后续排障细节。核心经验是：thinking mode 的“必须回传”要求跨越三层边界（provider 响应对象 → 内存 session → JSONL 持久化），任一层漏字段都会在后续请求中表现为 400。

---

### 跨模型历史中的工具调用缺少 `reasoning_content` 时，小米 thinking mode 仍会 400

- **日期**：2026-05-13
- **现象**：同一会话先使用 GPT/OpenAI-compatible 档案产生工具调用历史，再切换到小米 `mimo-v2.5-pro` 后继续对话，可能报 `The reasoning_content in the thinking mode must be passed back to the API`。观察 JSONL 可见部分 assistant `tool_use` 消息没有 `reasoning_content`。
- **背景**：小米文档要求 thinking mode 的多轮 Agent 工具调用历史必须回传 assistant tool call 对应的 `reasoning_content`。实测最小请求矩阵显示：历史 assistant tool call 完全缺少该字段会 400；携带 `reasoning_content: ""` 可以通过校验。
- **原因**：旧修复只保存 provider 实际返回的非空 `reasoning_content`。但跨模型历史中，旧模型可能生成过没有 reasoning 字段的 assistant tool call；切到小米后，这些历史被转成 OpenAI `tool_calls` 回传时缺少 `reasoning_content`，触发 thinking mode 校验。
- **解决**：
  1. 在 OpenAI 兼容消息转换层中，assistant 消息已存在 `reasoning_content` 时即使为空字符串也原样传出。
  2. assistant 消息包含工具调用但缺少 `reasoning_content` 时，仅在请求体转换阶段补 `reasoning_content: ""`，不扫描改写旧 session 历史。
  3. `SessionManager._message_to_jsonable()` 保存消息时改为只要存在 `reasoning_content` key 就保留，避免已有空字符串在落盘时被 truthy 判断丢弃。
- **相关文件**：[`src/mybot/llm/openai_adapter.py`](../src/mybot/llm/openai_adapter.py)、[`src/mybot/sessions/manager.py`](../src/mybot/sessions/manager.py)、[`tests/unit/test_llm_openai_usage.py`](../tests/unit/test_llm_openai_usage.py)、[`tests/unit/test_session.py`](../tests/unit/test_session.py)
- **备注**：这次不做 `/model` 切换时的历史扫描修复，也不做 handoff 摘要；兼容字段只在 OpenAI 请求视图中按需补齐。远程服务重启后即使从旧 JSONL 恢复，后续请求仍会经过同一转换层，因此仍可补齐缺失字段。

---

### 单一模型配置切换成本高，改为多模型档案与 `/model` 切换

- **日期**：2026-05-13
- **现象**：配置文件只能保存一个模型配置；用户想在不同模型之间切换时，需要反复编辑 `model_id`、API key、base URL 等字段，容易填错，也不利于在 GPT、小米、DeepSeek 等多个兼容端之间快速比较。
- **背景**：mybot 运行时通过 `Settings` 提供 `model_id`、API key、base URL 和接口类型，LLM client、token tracker、工具注册等都依赖当前 settings 初始化。早期配置结构更适合“固定使用一个模型”，不适合频繁切换。
- **原因**：
  - 配置结构缺少模型档案列表，只能表达“当前唯一模型”。
  - 切换模型不仅是改 `model_id`，还可能同时更换 API key、base URL 和 API 类型。
  - 如果在 REPL 运行中切换，还需要同步刷新 LLM client、工具注册和 token tracker，否则 UI 显示与实际请求可能不一致。
- **解决**：
  1. 将配置结构改为 `active_model + models`，每个模型档案保存独立的 `api_type`、`model_id`、`api_key` 和 `base_url`。
  2. `load_settings()` 只从 `models[active_model]` 解析当前模型档案，并填充运行时 settings。
  3. `mybot init` 改为创建或覆盖模型档案，而不是只写单一顶层模型字段。
  4. 在 REPL 中新增 `/model`：展示模型档案表格，输入序号即可切换，输入 `add` 可添加或覆盖档案。
  5. 切换模型后立即重新加载 settings，重建 LLM client、工具注册和 `TokenTracker`，使后续请求立刻使用新模型，token 统计也从新模型重新开始。
  6. `/status` 显示当前 `active_model`、`api_type` 和 `model_id`，便于核对实际生效模型。
- **相关文件**：[`src/mybot/app/config.py`](../src/mybot/app/config.py)、[`src/mybot/cli/config_wizard.py`](../src/mybot/cli/config_wizard.py)、[`src/mybot/cli/commands.py`](../src/mybot/cli/commands.py)、[`src/mybot/cli/slash_commands.py`](../src/mybot/cli/slash_commands.py)、[`src/mybot/llm/client.py`](../src/mybot/llm/client.py)、[`tests/unit/test_config.py`](../tests/unit/test_config.py)、[`tests/unit/test_model_slash.py`](../tests/unit/test_model_slash.py)
- **备注**：模型切换不会清空当前会话历史；新模型会继续接收当前会话上下文。但 token usage 统计器会随模型切换重建，因此切换后的成本统计从新模型重新开始。

---

### 多模型配置中 `provider` 语义误导，改为 `api_type`

- **日期**：2026-05-13
- **现象**：支持多个模型档案后，用户通过 `/model` 切换模型，再询问「你是什么模型」时，模型可能把 `provider=openai` 理解为“由 OpenAI 提供”，甚至编造不存在的模型名；同时配置文件中的 `provider` 字段也容易让用户误以为它表示模型供应商。
- **背景**：许多第三方服务、小米、DeepSeek 或自建网关都使用 OpenAI-compatible API，但并不是 OpenAI 官方模型。mybot 中原 `provider` 字段实际用于选择 Anthropic adapter 或 OpenAI-compatible adapter。
- **原因**：
  - `provider` 字段名语义不准确；在 mybot 中它实际表示“选择哪种 API adapter / 协议格式”，而不是供应商。
  - system prompt 中暴露 `Current provider` 也会强化这种误解，导致模型回答身份时混淆“API 类型”和“模型来源”。
- **解决**：
  1. 将模型档案字段从 `provider` 改为 `api_type`，例如 `api_type=openai` 表示 OpenAI-compatible API。
  2. `Settings.provider` 同步改为 `Settings.api_type`，LLM client factory 按 `api_type` 选择 Anthropic 或 OpenAI adapter。
  3. `/status` 输出 `api_type`，`/model` 表格列名改为 `API Type`。
  4. `system_prompt()` Runtime 段从 `Current provider` 改为 `Current API type`，同时保留 `Current model profile` 和 `Current model ID`。
  5. 配置文件不再兼容旧的 `provider` 字段，旧用户需要将模型档案里的 `provider` 手动迁移为 `api_type`。
- **相关文件**：[`src/mybot/app/config.py`](../src/mybot/app/config.py)、[`src/mybot/app/prompt.py`](../src/mybot/app/prompt.py)、[`src/mybot/llm/client.py`](../src/mybot/llm/client.py)、[`src/mybot/cli/commands.py`](../src/mybot/cli/commands.py)、[`src/mybot/cli/config_wizard.py`](../src/mybot/cli/config_wizard.py)、[`src/mybot/cli/slash_commands.py`](../src/mybot/cli/slash_commands.py)、[`src/mybot/app/doctor.py`](../src/mybot/app/doctor.py)
- **备注**：`api_type=openai` 只表示请求/响应格式兼容 OpenAI API，不代表模型由 OpenAI 提供。

---

### 多模型切换下的 provider metadata 隔离与 request view 调试

- **日期**：2026-05-15
- **现象**：同一 session 在 `gpt`、`xiaomi-openai`、`xiaomi-anthropic` 等模型之间切换后，后续请求可能因历史中混入其他 provider 的协议结构而报错，例如 `The reasoning_content in the thinking mode must be passed back to the API.`。
- **背景**：`xiaomi-anthropic` 在 thinking mode + tool continuation 场景下要求上一轮 assistant 的 thinking 状态以标准 Anthropic `thinking` block 回放；而 `gpt` / `xiaomi-openai` 的历史协议结构与其不兼容。
- **原因**：旧逻辑把不同 provider 的 `tool_use` / `tool_result` 历史原样继续发给当前模型。对 `xiaomi-anthropic` 而言，这些 foreign provider 的结构化协议历史缺少它要求的 `thinking` 状态，因此会被严格校验并返回 400。
- **解决**：
  1. 给每条消息增加 `model` 字段，记录 `profile / api_type / model_id`。
  2. 引入 `provider_metadata[profile]` 作为 provider 专属 replay 字段的唯一权威来源。
  3. 新增 `provider_policy.py`：
     - same-provider/profile：恢复本 provider 的专属 replay 字段。
     - cross-provider/profile：把 foreign provider 的 `tool_use` / `tool_result` / `thinking` 协议结构降级成纯文本说明。
  4. Anthropic-compatible 只长期保存真实返回的 `thinking/signature`；OpenAI-compatible 若真实返回 `reasoning_content` 才保存。
  5. 在 `build_api_messages()` 增加 request view 调试日志：
     - `request_view.raw`
     - `request_view.restore`
     - `request_view.downgrade`
     - `request_view.final`
     便于直接观察原始 session 消息、same-provider 恢复结果和 cross-provider 降级结果。
- **相关文件**：[`src/mybot/llm/model_ref.py`](../src/mybot/llm/model_ref.py)、[`src/mybot/llm/provider_policy.py`](../src/mybot/llm/provider_policy.py)、[`src/mybot/runtime/agent_context.py`](../src/mybot/runtime/agent_context.py)、[`src/mybot/llm/openai_adapter.py`](../src/mybot/llm/openai_adapter.py)、[`src/mybot/llm/anthropic_adapter.py`](../src/mybot/llm/anthropic_adapter.py)、[`docs/MODEL_SWITCH_CONVERSION_GUIDE.md`](./MODEL_SWITCH_CONVERSION_GUIDE.md)

---

### 默认 system prompt 调优：提升 reference 对齐能力而非只做“近似正确”实现

- **日期**：2026-05-19
- **现象**：在 `opencode-bench` 的真实工程任务里，agent 经常能做出“功能大体对”的实现，但仍被 judge 判错。典型表现是 API 签名通过，但 `logic-equivalence`、`integration-points`、`test-coverage` 失分，因为实现细节没有贴近参考改动。
- **背景**：
  - 主要观察来自 `sentry-uptime-detector`、`sst-opencode-session-rename`、`helix-db-cli-update` 等任务。
  - 这些任务不是完全不会做，而是经常出现以下偏差：
    1. 代码库里有多个相似实现时，先盯上“相似旧路径”，没有优先锁定真正目标落点。
    2. 产出语义上可工作的改法，但状态来源、条件 shape、结构包装、文案字面量或测试 setup 与相邻实现不一致。
    3. 验证阶段只确认“功能出现了”，没有检查是否与既有实现模式机械对齐。
- **原因**：旧的默认 prompt 已强调 existing implementation first、smallest diff first、behavior-first verification，但对“目标路径识别”和“精确复刻相邻模式”的约束仍不够强，导致模型容易产出“合理但不够像 reference”的实现。
- **解决**：在 [`src/mybot/app/prompt.py`](../src/mybot/app/prompt.py) 的默认 system prompt 中做三处通用增强，不增加 benchmark 专用分支：
  1. **目标落点优先**：在 `Coding task workflow` 中明确，当代码库里有多个相似实现时，先识别哪个才是当前任务真正的目标路径，其他相似代码只能当参考，不能把“相似实现已存在”误当成“目标实现已完成”。
  2. **优先精确匹配本地模式**：在 `Edit precisely` 中明确，扩展已有行为时，优先复用相邻实现的 state source、condition shape、helper/component family、registration scope、layout wrapper 以及附近文案/常量，而不是做语义相近但结构不同的重写。
  3. **验证结构与状态分支对齐**：在 `Finish with verification` 中要求验证不仅覆盖最终功能，还要检查 state branches、call arguments、structural insertion point、visible strings 和 test setup 是否与周边实现保持一致。
- **相关文件**：[`src/mybot/app/prompt.py`](../src/mybot/app/prompt.py)
- **验证结果**：
  - 在 `sentry-uptime-detector` 上，这轮通用 prompt 调优后，使用同一 judge（`gpt-5.4`）重跑，分数从 `0.200` 提升到 `0.500`。
  - 具体变化：
    - `api-signature`：`1.000` -> `1.000`
    - `logic-equivalence`：`0.000` -> `1.000`
    - `integration-points`：仍为 `0.000`
    - `test-coverage`：仍为 `0.000`
  - 同时输入 token 从 `505822` 降到 `338792`，说明这轮 prompt 增强没有拖慢任务，反而减少了无效探索。
- **备注**：这次改动的目标不是针对某一个 benchmark 任务打补丁，而是提升一类任务上的通用能力：在相似实现并存、参考细节重要的仓库里，避免“做出了一个可用版本，但没有做成项目里真正想要的那个版本”。

---

### `read_file` 反复读取同一批文件，简单任务迟迟不进入编辑

- **日期**：2026-05-21
- **现象**：在 Conduit 训练任务中，模型已经完整读取关键短文件后仍反复调用 `read_file`，例如 Profile 页新增 About Me Tab 时，多次重复读取 `Profile.jsx`、`main.jsx`、`NavItem.jsx`、`getProfile.js` 等文件。日志里这些文件只有几十行，已经完整读完，但模型仍继续确认，导致小前端任务耗时、耗 token，体验像“卡住在读文件”。
- **背景**：该问题主要出现在 plan -> build 的小功能实现流程。系统会插入如下模式切换提示：

  ```xml
  <system-reminder>
  Your operational mode has changed from plan to build.
  You are no longer in read-only mode.
  You are permitted to make file changes, run shell commands, and utilize your arsenal of tools as needed.
  </system-reminder>
  ```

  这类提示能告知模型“现在可以编辑”，但不会强制它停止重复读取；模型在不确定时仍可能继续用 `read_file` 恢复上下文或延迟决策。
- **原因**：
  1. 模型没有宿主侧显式的“已完整读取文件清单”，每轮只是从越来越长的消息历史中重新注意工具结果。
  2. 旧 `read_file` 默认窗口只有 200 行，容易让模型形成“需要分段继续读”的习惯；即使本次文件较短，也没有足够强的 End-of-file 信号。
  3. 工具描述只说“可按窗口读文件”，没有明确要求：若输出已经到文件末尾，不要重复读取同一范围，而应进入编辑、总结或提出具体问题。
  4. 参考 opencode 后确认，主流实现通常通过更大的默认读取窗口、明确的 EOF/offset 提示和工具说明减少重复读取；显式 duplicate-read guard 不一定是默认策略。
- **解决**：先采用低侵入的 opencode 风格调整，不增加硬性重复读取拦截：
  1. 将 `read_file` 默认读取窗口从 200 行提高到 2000 行，尽量一次给足小/中等源码文件上下文。
  2. 当文件已读到末尾时，在工具输出中明确追加 `End of file - total N lines`。
  3. 当还有剩余内容时，输出明确提示 `Use offset=... to continue`，避免模型猜测下一段位置。
  4. 增强 `read_file` tool schema 描述：默认返回 2000 行；看到 End of file 后不要重复读取同一范围；只有提示 more lines not shown 时才使用更大 offset；避免 tiny repeated slices。
- **相关文件**：[`src/mybot/tools/filesystem.py`](../src/mybot/tools/filesystem.py)、[`src/mybot/tools/schemas.py`](../src/mybot/tools/schemas.py)、[`tests/unit/test_filesystem.py`](../tests/unit/test_filesystem.py)
- **验证结果**：`python -m pytest tests/unit/test_filesystem.py` 通过（13 passed）。后续在 Conduit 小任务中观察到重复读取现象有所缓解，但这不是严格的防重复机制；若再次出现明显循环，应考虑增加 runtime 级 read range 去重/探索预算 guard。

---

### 默认 system prompt 调优：需求前置判断、跨模块拆解与反模式识别

- **日期**：2026-05-21
- **现象**：复杂或模糊需求下，agent 可能直接进入实现，缺少对关键业务规则、跨模块影响和高风险反模式的前置判断；如果单纯加强“主动澄清”，又容易让简单任务被过度追问。
- **解决**：在 [`src/mybot/app/prompt.py`](../src/mybot/app/prompt.py) 的默认 system prompt 中新增 `Requirement triage before implementation`，要求 agent 在实现前判断需求是否清晰、是否跨模块、是否存在风险：简单低风险任务直接做，关键歧义最多追问 3 个问题，跨模块需求先拆解，高风险或反模式需求先指出风险并给出替代方案。同时将原 `If the request is ambiguous` 融合为 `Ambiguity handling`，保留“不要默认追问”和“短 bug report 先查代码证据”的约束，避免重复和过度澄清。
- **相关文件**：[`src/mybot/app/prompt.py`](../src/mybot/app/prompt.py)、[`tests/unit/test_config.py`](../tests/unit/test_config.py)

---

### `Ctrl+C` 打断工具调用后，DeepSeek/OpenAI 后续请求报未配对 `tool_calls`

- **日期**：2026-05-22
- **现象**：使用 DeepSeek 等 OpenAI-compatible 模型时，如果在一轮工具调用附近按 **`Ctrl+C`** 中断，后续同一会话再次请求可能直接失败，报错类似：`An assistant message with 'tool_calls' must be followed by tool messages responding to each 'tool_call_id'`。同一轮还可能先出现 `provider returned empty assistant response`。
- **背景**：agent 收到模型返回的 `tool_use` 后，会先把 assistant 消息追加进 `session.messages`，再执行工具并追加对应的 `tool_result`。CLI 外层 `finally` 会保存当前 session。
- **原因**：如果中断发生在 assistant `tool_use` 已追加、但 `_execute_tool_blocks(...)` 尚未成功追加 `tool_result` 之间，会话历史就会残留一条未配对的工具调用。下一次请求时，OpenAI 适配层会把这条 `tool_use` 转成 assistant `tool_calls`，但后面没有紧跟对应 `role=tool` 消息，因此 OpenAI-compatible API 按协议返回 400。
- **解决**：在 [`runtime/agent.py`](../src/mybot/runtime/agent.py) 中记录本轮 assistant 消息的追加位置；若工具执行阶段抛出 `KeyboardInterrupt` 或其他 `BaseException`，且这条 assistant 消息仍是最后一条，就回滚删除它，再继续抛出中断/异常。这样保存 session 时不会落盘半截 `tool_use` 历史。
- **相关文件**：[`src/mybot/runtime/agent.py`](../src/mybot/runtime/agent.py)、[`tests/behavior/test_agent_basic_reply.py`](../tests/behavior/test_agent_basic_reply.py)
- **验证结果**：新增行为测试模拟工具执行中 `KeyboardInterrupt`，确认 session 不残留 assistant `tool_use`；`pytest tests/behavior/test_agent_basic_reply.py tests/unit/test_llm_openai_usage.py tests/unit/test_session.py` 通过（25 passed）。

---

### 模板（复制后填写）

- **日期**：
- **现象**：
- **背景**：
- **原因**：
- **解决**：
- **相关文件**：
