# SWE-smith 仓库与数据完整性审计

审计时间：2026-08-19（Asia/Shanghai）

审计范围是 `/root/SWE-smith` 下的生产代码、配置、Shell 入口、目标仓库 clone、SWE-agent vendor、历史 Task、原始轨迹关联、正式 SFT、评测报告和迁移归档。结论是：当前目录结构和正式历史数据可以继续使用；本次检查发现的会导致空 SFT、错误评测归因或静默产出空数据的问题已修复。昂贵的 Modal 全量生成和 Docker 全量集成评测没有重新执行，因此这里的“通过”不等于重新生产了一遍全部数据。

## 1. 目录边界

当前生产相关文件已收口在 SWE-smith 内：

```text
SWE-smith/
├── run_dataset_pipeline.sh
├── scripts/
│   ├── dataset_pipeline.py
│   ├── bug_gen.py
│   ├── traj_pipeline/
│   └── legacy/
├── swesmith/pipeline/
├── configs/agents/
├── logs/
└── workspace/
    ├── migration/
    ├── repos/
    ├── trajectories_sft/
    ├── trajectories_sft.corrupt-20260819/
    └── vendor/SWE-agent-upstream/
```

`workspace/repos/` 是可重建 clone，`workspace/vendor/` 是被流水线调用的 SWE-agent 源码，`workspace/trajectories_sft/` 是正式训练数据。新运行写入 `workspace/trajectories_sft_runs/<run>/`，质量校验通过后才能人工合并到正式目录。损坏备份不会进入质量统计或迁移归档。

运行期脚本不再写死 `/root/.local/bin/uv`，默认从 `PATH` 使用 `uv`，也可通过 `UV_BIN` 覆盖。带有 `/root/SWE-smith` 绝对路径的旧 systemd unit 已移入 `scripts/legacy/traj_pipeline/`，不属于当前推荐入口。

## 2. 本次发现并修复的问题

### 2.1 正式 SFT 曾被空文件覆盖

检查发现原目录中 33 个 JSONL 有 30 个为零字节。时间戳证明清空发生在目录整理之前，不是移动文件造成。根因是旧轨迹流程从自定义评测目录读取报告，而 `swesmith.harness.eval` 实际固定写入 `logs/run_evaluation/`；报告未找到后，旧流程仍继续 collect，最终用空 JSONL 覆盖目标文件。

已完成以下处理：

- 从历史训练归档恢复正式 `workspace/trajectories_sft/`；
- 损坏副本保留为 `workspace/trajectories_sft.corrupt-20260819/`；
- 强制轨迹评测使用规范目录 `logs/run_evaluation/`；
- 给不同运行增加 run ID 前缀，避免评测结果互相覆盖；
- 新 SFT 写入隔离目录，不再直接写正式目录；
- 缺少 prediction、评测失败、报告缺失、转换失败或非空 prediction 产生零条 SFT 时，流水线立即失败。

### 2.2 Modal 启动依赖不存在的 `.env`

`scripts/bug_gen.py` 原先无条件把项目根目录 `.env` 挂载到 Modal image，但当前仓库没有该文件。现在只有文件真实存在时才挂载；认证继续通过环境变量或被忽略的本机凭据文件注入。

### 2.3 质量检查过于宽松

统一 QA 现在会检查并拒绝：

- 重复 Task ID 或 trajectory ID；
- 空 `problem_statement`、`FAIL_TO_PASS` 或 `PASS_TO_PASS`；
- 零字节 SFT 文件；
- Task 没有任何轨迹；
- 轨迹缺少 `instance_id` 或 `traj_id`；
- 轨迹引用 Task 集合之外的实例；
- `resolved` 不是布尔值；
- `messages` 不是非空数组，或包含空对象。

### 2.4 凭据和迁移包边界

`github_token.env` 和 `deepseekapi.env` 均被 Git 忽略，权限已收紧为 `0600`。迁移脚本排除凭据、目标仓库 clone、虚拟环境、SWE-agent 内部原始轨迹、新运行隔离目录和损坏 SFT 备份。实际生成的审计归档已通过 SHA256 和内容边界检查。

### 2.5 `ghapi 2.x` 同步调用不兼容

环境曾解析到 2026-08-13 发布的 `ghapi 2.1.2`，其 endpoint 已变为 coroutine，而现有 mirror、branch 和 PR 收集代码使用同步接口。这会产生未 await warning，并可能把未实际执行的镜像查询误判为成功。`pyproject.toml` 和 `uv.lock` 现已固定到 `ghapi<2`，实际安装版本为 1.1.1；相关 endpoint 已确认是同步函数。两个原先会意外访问公网的单元测试也补齐了 mock。

## 3. 正式历史数据复核

基础 Task 文件与有效 Bug 数据各有 1007 条，ID 集合完全一致且无重复。1007 条都有 patch、`FAIL_TO_PASS` 和问题描述；其中 7 条历史 Qwen 实例缺少 `PASS_TO_PASS`，因此不会进入新版 rollout-ready Task 集合。

正式 SFT 复核结果：

| 指标 | 结果 |
|---|---:|
| JSONL 文件 | 26 |
| 零字节文件 | 0 |
| 轨迹行 | 1113 |
| `resolved=true` 轨迹 | 940 |
| `resolved=false` 轨迹 | 173 |
| 有轨迹的唯一任务 | 1000 |
| resolved 的唯一任务 | 939 |
| 无效 messages | 0 |
| 重复 trajectory ID | 0 |

1113 条由 1000 个正式任务的 1112 条 roll 轨迹，加 1 条早期 DeepSeek Pro pilot 组成。Pilot 与正式 roll1 有一个重复成功实例，所以 940 条成功轨迹覆盖 939 个唯一任务。用于 Rejection Sampling SFT 时应筛选 `resolved is true`，而不是训练全部 1113 条。

逐行关联检查确认：

- 每条 SFT 都能找到原始 `.traj` 和对应 eval report；
- SFT 的 `resolved` 与 eval report 一致；
- SFT 中的实例全部属于基础 Task 集合；
- `progress.json` 的唯一 resolved ID 集合与 SFT 一致；
- 特殊 pilot 目录名 `deepseek-v4-pro-pilot` 已正确映射到原始运行名 `deepseek-v4-pro-pilot-clean`。

## 4. 目标仓库和 Profile 检查

`workspace/repos/` 下 5 个 clone 均为干净工作树、远程地址正确。AgentScope 和 Trae 保留上游 Git 历史，所以 HEAD 等于 Profile 中记录的上游 commit。Agno、Haystack 和 Llama Agents 的 mirror 是重新提交的 `Initial snapshot`，因此 snapshot commit SHA 与上游 SHA 不同，这是 mirror 创建方式造成的正常现象，不应强制 checkout 一个在 mirror 中不存在的上游对象。

额外拉取上游对象并比较文件树后：

- Agno snapshot 与 Profile 上游 commit 文件树相同；
- Haystack snapshot 与 Profile 上游 commit 文件树相同；
- Llama Agents snapshot 少 2 个被根 `.gitignore` 命中的文件：一个 `.claude/settings.json`，以及旁支包 `llama-index-utils-workflow` 的 `__init__.py`。

当前 Llama Profile 只从 `packages/llama-index-workflows/src/workflows` 取样，只安装并测试 `llama-index-workflows`，所以上述两个文件不影响当前生成和评测。如果以后扩展到 `llama-index-utils-workflow` 或 `llamactl`，必须先重建 mirror snapshot 并强制加入这两个文件。

## 5. 代码、配置和入口验证

已完成的静态与轻量回归包括：

- `uv run python -m compileall -q swesmith scripts workspace/migration` 通过；
- 根入口及 `scripts/`、迁移目录内全部 Shell 脚本通过 `bash -n`；
- 109 个 YAML 文件通过语法解析；
- 152 个关键 JSON 文件和 5732 条关键 JSONL 记录可解析；
- 文档内 18 个本地 Markdown 链接无断链；
- 工作区无损坏符号链接；
- `git diff --check` 通过；
- 不含 Docker 集成评测的 pytest：1012 passed；
- SWE-agent vendor 环境重建成功，可导入，版本为 1.1.0；
- `PIPELINE_STAGES='' ./run_dataset_pipeline.sh` 入口 dry-run 成功；
- 迁移归档生成、SHA256 和必需/禁止路径检查通过。

## 6. 未宣称通过的部分

以下项目没有被包装成“已经验证”：

1. `tests/harness/test_eval.py` 的 4 个 Docker 集成测试会真正启动评测环境；本次全量 pytest 在进入该文件时长时间运行，因此单独排除。其他 1012 个测试已通过。
2. 未重新运行 Modal 全量 Bug 生成。它会产生费用、修改 Modal Volume，并在 Gather 阶段推送远程分支；静态加载和本地入口已验证。
3. 未重新跑 1000 道 Teacher rollout 和 Docker patch 评测；历史产物采用逐行交叉校验确认完整性。
4. 本机未安装 MkDocs 和 Ruff，所以执行的是 YAML/链接、compileall、pytest 和 `git diff --check`，没有声称 `mkdocs build` 或 Ruff 已通过。

## 7. 最终判断

当前正式历史 SFT 没有空文件、断链、标签错配或未知 Task；统一入口、隔离输出、评测目录和失败传播已经修复。仓库可以继续做数据生成或把 940 条成功轨迹用于第一轮 SFT。

继续生产时只使用：

```bash
./run_dataset_pipeline.sh
```

JavaScript Bug 生成的底层标准命令仍为：

```bash
PYTHONUNBUFFERED=1 stdbuf -oL -eL uv run modal run --detach scripts/bug_gen.py --language javascript 2>&1 | tee validation.log
```

每次运行必须保留独立 `TRAJ_SFT_ROOT`，等待 `qa` 阶段通过后再合并正式数据；不要把 `done=true`、Agent 正常退出或存在 prediction 当成 resolved 的证据。
