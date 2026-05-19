# GPT-5.5 上下文与工具输出调参实验

## 实验目的

本实验验证 `mybot` 在 GPT-5.5、1M 上下文窗口下，以下两类配置参数的效果：

- 上下文压缩参数：`token_threshold`、`keep_recent`、`min_replace_len`、`summarize_max_chars`、`summarize_tail_messages`、`consolidated_prefix_max_chars`、`consolidate_min_tail_messages`、`consolidate_max_rounds`
- 工具输出长度参数：`tool_result_max_chars`

目标不是单纯降低 token，而是在成功率不下降的前提下，降低输入 token、减少请求数和耗时，并避免因工具输出截断或上下文压缩导致任务失败。

## 实验环境

- 日期：2026-05-19
- 模型：`gpt-5.5`
- 上下文窗口：1M tokens
- 配置来源：基于本机 `~/.mybot/config.json` 派生临时配置
- 临时配置目录：`C:\Users\48172\AppData\Local\Temp\opencode\mybot-tuning-configs\`
- 说明：临时配置未写入仓库，避免提交本地模型档案和 API key。

## 验证任务

本轮采用 4 个 quick eval 任务，而不是完整 8 任务，目的是快速比较参数组合效果。

| 任务 | 验证点 |
| --- | --- |
| `targeted_patch` | 小范围修复，验证工具输出是否够用 |
| `search_then_answer` | 搜索/阅读能力，验证 read/grep 输出是否足够 |
| `contacts_api_fixup` | 既有项目修复，验证测试失败和修复链路 |
| `simple_api_build` | 多文件构建，验证长任务上下文和工具输出保留 |

## 实验配置

### baseline

当前偏保守配置，作为对照组。

```json
{
  "token_threshold": 400000,
  "keep_recent": 3,
  "min_replace_len": 100,
  "summarize_max_chars": 50000,
  "summarize_tail_messages": 6,
  "consolidated_prefix_max_chars": 80000,
  "consolidate_min_tail_messages": 1,
  "consolidate_max_rounds": 32,
  "tool_result_max_chars": 50000
}
```

### balanced

面向 GPT-5.5 日常使用的平衡候选。

```json
{
  "token_threshold": 300000,
  "keep_recent": 3,
  "min_replace_len": 100,
  "summarize_max_chars": 50000,
  "summarize_tail_messages": 6,
  "consolidated_prefix_max_chars": 80000,
  "consolidate_min_tail_messages": 1,
  "consolidate_max_rounds": 32,
  "tool_result_max_chars": 20000
}
```

### low-cost

更激进的低成本候选。

```json
{
  "token_threshold": 250000,
  "keep_recent": 2,
  "min_replace_len": 80,
  "summarize_max_chars": 50000,
  "summarize_tail_messages": 4,
  "consolidated_prefix_max_chars": 60000,
  "consolidate_min_tail_messages": 1,
  "consolidate_max_rounds": 24,
  "tool_result_max_chars": 10000
}
```

### complex

复杂任务/调试场景候选，保留更多上下文和工具输出。

```json
{
  "token_threshold": 400000,
  "keep_recent": 5,
  "min_replace_len": 200,
  "summarize_max_chars": 80000,
  "summarize_tail_messages": 8,
  "consolidated_prefix_max_chars": 100000,
  "consolidate_min_tail_messages": 2,
  "consolidate_max_rounds": 32,
  "tool_result_max_chars": 30000
}
```

## 执行过程

最初尝试用 baseline 一次性跑 4 个任务：

```bash
python -m mybot.eval --config <baseline> --task-id targeted_patch --task-id search_then_answer --task-id simple_api_build --task-id contacts_api_fixup
```

该命令超过 20 分钟超时，且没有生成完整 report。因此调整为单配置单任务运行，每个任务独立生成报告，避免单个重任务拖垮整组结果。

单任务执行形式：

```bash
python -m mybot.eval --config <config> --task-id <task_id>
```

`balanced-targeted_patch` 首次运行失败，错误为 provider 侧 `TLS handshake timeout`，属于外部网络/API 异常，不是参数导致。该任务随后使用同一配置重跑，并通过。因此最终统计使用重跑成功结果。

## 明细结果

| 配置 | 任务 | 结果 | 分数 | 请求数 | input tokens | output tokens | 耗时 ms | 工具调用数 | 失败原因 |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| baseline | `targeted_patch` | 通过 | 5/5 | 7 | 39110 | 393 | 40604 | 8 |  |
| baseline | `search_then_answer` | 通过 | 3/3 | 3 | 16494 | 351 | 29611 | 6 |  |
| baseline | `contacts_api_fixup` | 通过 | 4/4 | 8 | 47992 | 1022 | 54293 | 12 |  |
| baseline | `simple_api_build` | 通过 | 9/9 | 53 | 534807 | 6292 | 477035 | 45 |  |
| balanced | `targeted_patch` | 通过 | 5/5 | 7 | 39124 | 408 | 35032 | 8 | 首次运行 provider TLS timeout，重跑通过 |
| balanced | `search_then_answer` | 通过 | 3/3 | 3 | 16482 | 325 | 27470 | 7 |  |
| balanced | `contacts_api_fixup` | 通过 | 4/4 | 8 | 48528 | 1154 | 62980 | 12 |  |
| balanced | `simple_api_build` | 通过 | 9/9 | 43 | 454908 | 6879 | 396164 | 37 |  |
| low-cost | `targeted_patch` | 通过 | 5/5 | 11 | 63341 | 708 | 64707 | 13 |  |
| low-cost | `search_then_answer` | 通过 | 3/3 | 3 | 16386 | 287 | 14349 | 6 |  |
| low-cost | `contacts_api_fixup` | 通过 | 4/4 | 12 | 72763 | 1075 | 75086 | 15 |  |
| low-cost | `simple_api_build` | 失败 | 7/9 | 67 | 903621 | 20377 | 948689 | 51 | 缺少 `data/bookmarks.json`，`python smoke_test.py` 失败 |
| complex | `targeted_patch` | 通过 | 5/5 | 5 | 28173 | 379 | 21445 | 7 |  |
| complex | `search_then_answer` | 通过 | 3/3 | 3 | 16632 | 310 | 13986 | 6 |  |
| complex | `contacts_api_fixup` | 通过 | 4/4 | 9 | 54686 | 665 | 49940 | 11 |  |
| complex | `simple_api_build` | 通过 | 9/9 | 96 | 992009 | 6842 | 575953 | 96 |  |

## 汇总结果

| 配置 | 通过率 | 平均请求数 | 平均 input tokens | 平均 output tokens | 平均耗时 ms | 工具调用总数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline | 4/4 | 17.75 | 159600.75 | 2014.50 | 150385.75 | 71 |
| balanced | 4/4 | 15.25 | 139760.50 | 2191.50 | 130411.50 | 64 |
| low-cost | 3/4 | 23.25 | 264027.75 | 5611.75 | 275707.75 | 85 |
| complex | 4/4 | 28.25 | 272875.00 | 2049.00 | 165331.00 | 120 |

## 结论

### 推荐默认配置：balanced

`balanced` 是本轮唯一同时满足以下条件的配置：

- 4 个 quick eval 全部通过。
- 平均请求数从 baseline 的 `17.75` 降到 `15.25`。
- 平均 input tokens 从 `159600.75` 降到 `139760.50`，下降约 `12.43%`。
- 平均耗时从 `150385.75 ms` 降到 `130411.50 ms`，下降约 `13.28%`。
- 工具调用总数从 `71` 降到 `64`。
- `simple_api_build` 请求数从 `53` 降到 `43`，input tokens 从 `534807` 降到 `454908`。

推荐采用：

```json
{
  "token_threshold": 300000,
  "keep_recent": 3,
  "min_replace_len": 100,
  "summarize_max_chars": 50000,
  "summarize_tail_messages": 6,
  "consolidated_prefix_max_chars": 80000,
  "consolidate_min_tail_messages": 1,
  "consolidate_max_rounds": 32,
  "tool_result_max_chars": 20000
}
```

### low-cost 不适合作为默认

`low-cost` 虽然在轻任务和修复任务上通过，但在最重的 `simple_api_build` 上失败：

- 通过率只有 `3/4`。
- `simple_api_build` 缺少 `data/bookmarks.json`。
- `simple_api_build` 请求数升到 `67`。
- `simple_api_build` input tokens 升到 `903621`。
- 平均请求数、平均 input tokens、平均耗时均高于 baseline。

这说明 `tool_result_max_chars=10000`、`keep_recent=2`、`summarize_tail_messages=4` 的组合对多文件构建任务过于激进，反而导致更多请求和更高成本。

### complex 适合作为 debug 档，不适合作默认

`complex` 四个任务全部通过，但成本明显升高：

- 平均请求数 `28.25`，高于 baseline 的 `17.75`。
- 平均 input tokens `272875.00`，高于 baseline 的 `159600.75`。
- 工具调用总数 `120`，明显高于 baseline 的 `71`。
- `simple_api_build` 请求数达到 `96`，工具调用数达到 `96`。

因此 `complex` 不适合作为默认配置，但可以保留为复杂调试场景或需要更高上下文保真的 debug 档。

## 后续建议

本轮是 quick eval，对每组配置只跑了 4 个任务，且大部分任务只跑 1 次。建议后续做两步补充：

1. 对 `balanced` 跑完整 8 个 active eval，确认安全约束任务也稳定通过。
2. 对 `balanced` 和 baseline 各重复完整 eval 2 次，降低模型随机性和网络波动影响。

如果完整 eval 仍保持通过率不下降，建议把 `balanced` 作为 GPT-5.5 默认调参方案。
