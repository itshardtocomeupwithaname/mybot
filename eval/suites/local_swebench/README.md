# local_swebench

`local_swebench` 是一组 SWE-bench 风格的本地离线任务集（当前共 **50 个任务**，全部由生成器产出）：给 agent 一个 issue 描述、一个带缺陷的小型代码库和一个隐藏在任务目录内的 smoke test，让 agent 修改源码并通过验收。

它和 SWE-bench 的相似点：

- 任务入口是 issue/problem statement，而不是直接告诉具体改哪一行。
- seed workspace 中已经包含有缺陷的源码。
- 验收要求 agent 不改测试，只改相关源码。
- 运行结束后由 eval runner 自动执行命令检查和修改范围检查。

它和 SWE-bench 的区别：

- 不 clone GitHub 仓库。
- 不下载 Hugging Face 数据集。
- 不依赖 Docker 镜像或 swebench harness。
- 任务规模更小，适合快速回归、提示词迭代和网络不稳定环境。

运行方式：

```bash
python -m mybot.eval --suite local_swebench
python -m mybot.eval --task-id local_user_service_auth_fix
```

添加新任务时，复制任一任务目录并保持这些约定：

- `task.json` 的 `suite` 使用 `local_swebench`。
- `seed/ISSUE.md` 写成用户可见的问题描述。
- `seed/smoke_test.py` 是自动验收入口。
- `checks` 至少包含 `command`、`modified_files_none_of`，最好再加 `modified_files_only` 限制修复范围。

## 批量生成

如果需要新增或重新生成任务，运行生成器：

```bash
python eval/scripts/generate_local_swebench.py --count 50
```

生成器定义在 `eval/scripts/generate_local_swebench.py`，任务按 10 个领域（auth、billing、validate、data、string、math、search、config、convert、api）各 5 个变体组织。修改生成器后重新运行即可产生新一批任务。
