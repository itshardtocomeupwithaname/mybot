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

### REPL 单会话：无法并行保留多段对话

- **日期**：2026-03-31
- **现象**：进程内只有**一条**连续 `history`，换话题只能清空或覆写；退出后若要接着聊，只能靠「同一段内存式历史」的旧设计，无法按主题切换、也不便于与「每条线程单独落盘」对齐。
- **背景**：早期 REPL 在 [`cli.py`](../src/mybot/cli.py) 中维护单一列表，作为发给模型的 `messages`；没有持久化的「会话」抽象，多窗口/多任务心智模型与产品预期不符。
- **原因**：未引入**会话标识**与**按会话存储**；压缩/归并逻辑若绑定在全局历史上，也无法按线程隔离。
- **解决**（当前会话管理方案）：
  1. **模型**：[`session.py`](../src/mybot/session.py) 中 **`Session`**（`key`、`title`、`messages`、元数据如滚动摘要 **`consolidated_prefix`**）与 **`SessionManager`**；每条会话对应 **`workdir/sessions/<safe_key>.jsonl`**，读写 JSONL。
  2. **REPL**：启动时用 **`uuid4().hex`** 作为 **`chat_id`**，`get_or_create` 加载或新建；每轮用户发言后 **`agent_loop`** 仍操作当前 **`session.messages`**（与 `history` 同一引用），回合结束 **`manager.save(session)`**。
  3. **切换**：**`/session`**（及 **`/session list`**、**`/session <n>`**、**`/session new`**）经 **`_handle_slash_session`** 保存当前会话、**`load_fresh`** 目标或新建会话，更新 **`session` / `history`**；列表由磁盘会话与「仅内存未落盘当前会话」**`merge_list_with_current`** 合并展示。
  4. **agent**：[`agent.py`](../src/mybot/agent.py) 入口改为 **`Session`**，通过 **`build_api_messages(session)`** 组装 API 消息（含摘要前缀），**`_ensure_context_under_threshold`** / **`consolidate_session`** 在会话粒度上归并。
- **相关文件**：[`src/mybot/session.py`](../src/mybot/session.py)、[`src/mybot/cli.py`](../src/mybot/cli.py)、[`src/mybot/agent.py`](../src/mybot/agent.py)

---

### 多会话下 agent 无法默认「记住」用户信息

- **日期**：2026-03-31
- **现象**：切换 **`/session new`** 或另开会话后，**模型上下文不包含**其他会话里聊过的昵称、偏好、技术栈等；用户期望「你们都叫 mybot、同一份 workspace，就该像一直认识我」，但实际每条线程的 **`messages`** 相互独立，API 侧没有全局用户记忆。
- **背景**：会话隔离是刻意设计（见上条）；**持久化**只落在各 **`sessions/*.jsonl`**，没有把「用户画像」自动合并进每一条新会话的 prompt。
- **原因**：大模型无独立长期记忆；跨会话共性只能来自 **workdir 内可读文件** 或 **每轮显式注入 system**。此前若未约定「写哪里、谁来维护」，模型不会稳定地把偏好落到磁盘，新会话也读不到。
- **解决**：在 **系统提示词** 中固定两件事（由 [`config.py`](../src/mybot/config.py) 的 **`system_prompt()`** 拼接）：
  1. **`USER.md`**：非空时通过 **`_user_profile_block()`** 注入 **「User profile」** 节，把 workdir 根目录下该文件全文并入 **system**，使**任意会话**只要加载同一 workdir 就能看到同一份长期说明。
  2. **维护规则**：通过 **`_user_profile_maintain_block()`** 写明 **`USER.md`** 绝对路径，要求模型在用户透露**可持续**的画像信息时，用 **`read_file` / `replace_in_file`（或 `write_file`）** 做**小步更新**；避免把聊天流水写入文件，也不要每条用户消息都改。首次同步的模板见 [`templates/USER.md`](../src/mybot/templates/USER.md)（由 steering 同步到 workdir）。
- **相关文件**：[`src/mybot/config.py`](../src/mybot/config.py)（`_user_profile_block`、`_user_profile_maintain_block`、`system_prompt`）、[`src/mybot/templates/USER.md`](../src/mybot/templates/USER.md)

---

### `Ctrl+C` 中断后，后续对话可能直接报 OpenAI 400

- **日期**：2026-04-20
- **现象**：用户在 REPL 中按 **`Ctrl+C`** 中断一轮生成后，下一次继续聊天可能直接失败，报错类似：`messages[168] assistant must provide content, reasoning_content or tool_calls`。
- **背景**：常见于模型尚未真正开始输出文本时就中断，终端会出现 **`Interrupted before streaming started`**；之后同一会话继续提问即可复现。
- **原因**：中断路径会构造一个 **空的 assistant 响应**（`content=[]`），旧逻辑仍把它写入 `session.messages`。后续 OpenAI 适配层把这条消息转换成 **`{"role": "assistant", "content": null}`** 一类非法请求体，而 OpenAI 要求 assistant 消息至少包含 `content`、`reasoning_content` 或 `tool_calls` 之一，因此直接返回 400。
- **解决**：
  1. 在 [`agent.py`](../src/mybot/agent.py) 中，若本轮 `response.content` 为空，则**不要写入** assistant 历史。
  2. 在 [`llm/adapter.py`](../src/mybot/llm/adapter.py) 的 **`_anthropic_to_openai_messages()`** 中，遇到既无文本也无工具调用的 assistant 消息时**直接跳过**，避免生成非法 OpenAI message。
  3. 对“用户主动中断”这种空响应不再打 warning，避免每次 `Ctrl+C` 都出现误导性日志。
- **相关文件**：[`src/mybot/agent.py`](../src/mybot/agent.py)、[`src/mybot/llm/adapter.py`](../src/mybot/llm/adapter.py)

---

### MCP 首次冷启动常失败，第二次重试却成功

- **日期**：2026-04-20
- **现象**：配置 MCP 后，首次启动 REPL 经常看到 MCP 连接失败；不改配置直接再启动一次，又能正常连上。
- **背景**：主要出现在使用 **`npx -y ...`** 启动的 stdio MCP server（如官方 filesystem server）时。首次运行需要下载 npm 包，后续运行命中本地缓存。
- **原因**：旧逻辑在 [`mcp_manager.py`](../src/mybot/mcp_manager.py) 中把单个 MCP 连接超时写死为 **15 秒**。`npx` 冷启动常常超过这个阈值，导致第一次被判定为 timeout；第二次因依赖已缓存在 npm cache 中，启动只需几秒，所以表面上表现为“第一次失败、第二次成功”。
- **解决**：把 MCP 连接默认超时提高到 **30 秒**，覆盖大多数 `npx` 冷启动场景；README 也补充说明该现象与 npm 首次下载缓存有关，而不是单纯网络偶发抖动。
- **相关文件**：[`src/mybot/mcp_manager.py`](../src/mybot/mcp_manager.py)、[`README.md`](../README.md)

---

### 模板（复制后填写）

- **日期**：
- **现象**：
- **背景**：
- **原因**：
- **解决**：
- **相关文件**：
