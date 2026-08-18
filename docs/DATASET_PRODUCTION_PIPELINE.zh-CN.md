# SWE-smith 数据集生产流程

本文描述当前仓库从目标代码仓库开始，生成可验证的软件修复任务，再生成可用于 SFT 的 Agent 修复轨迹的完整流程。

历史运行记录、故障排查和当时的统计数字见 [SWE-smith 数据生成复盘](SWE_SMITH_DATA_GENERATION_REVIEW.md)。本文关注可以重复执行的流程、各阶段输入输出，以及进入下一阶段前必须满足的质量门槛。

## 一、流程总览

数据生产分为相接的上下游两层：

```text
上游：生成代码修复任务
Repo Profile → Bug 候选 → clean/buggy 测试验证 → Task Instance → Issue

下游：生成训练轨迹
Task Instance → Teacher Rollout → Patch 评测 → SFT Messages → 质量过滤
```

最终训练数据不是所有生成的 Bug，也不是所有 Teacher 轨迹，而是经过测试确认的有效任务中，Teacher patch 再次通过自动评测的 `resolved=true` 轨迹。

## 二、准备仓库和执行环境

每个目标仓库首先需要一个固定版本的 `RepoProfile`。Profile 定义：

- 上游仓库与固定 commit；
- SWE-smith 内部使用的仓库 ID；
- Docker 或 Modal 测试镜像；
- 安装命令；
- 测试命令；
- 测试输出解析方法。

通用 Profile 位于 `swesmith/profiles/`，部分定制配置位于 `configs/profiles/`。

固定 commit 是整个流程的基准。Bug patch、测试镜像、GitHub Bug 分支和 Teacher checkout 必须对应同一份源代码，否则会出现 patch 能应用但测试环境不一致的问题。

### 2.1 本地仓库目录

所有运行期大文件统一放在项目根目录的 `workspace/` 下：

```text
SWE-smith/
├── swesmith/                  SWE-smith 源码
├── scripts/                   数据生产脚本
├── configs/                   Profile 和生成配置
├── logs/                      生成、验证和评测产物
├── configs/agents/            SWE-agent 配置
└── workspace/
    ├── trajectories_sft/      转换后的训练数据
    ├── migration/             数据迁移材料
    ├── vendor/
    │   └── SWE-agent-upstream/
    └── repos/                 被测仓库 clone，不进入 Git
        ├── agentscope-ai__agentscope.3a4e2ae3/
        └── ...
```

`RepoProfile.clone()` 默认使用 `workspace/repos/<repo_name>`。如果需要把大仓库放到其他磁盘，可以设置：

```bash
export SWESMITH_REPOS_DIR=/data/swesmith-repos
```

显式传给 `clone(dest=...)` 的目录不受这个变量影响，因此 Gather 使用的临时 cache 仍会放在其独立临时目录中。脚本中的 `repo`、`repo_name` 和 `TRAJ_REPOS` 仍然是 Profile ID，不要在这些字段前添加 `workspace/repos/`。

`workspace/repos/` 和 `workspace/vendor/` 已由 `.gitignore` 排除。目标仓库 clone 可以根据固定 commit 和 Profile 重新构建，不属于需要发布的数据集产物。迁移归档会跳过目标仓库，保留 SWE-agent 源码，但排除它内部可重建的 `.git`、`.venv` 和大体积原始轨迹。

整个生产流程所需的项目文件现在都收口在 `SWE-smith/` 下。唯一不写入项目的是 API key 和 GitHub token；它们应通过环境变量或本机认证文件注入，不能进入归档或 Git。

生产代码按职责分层，避免在 Shell 和不同阶段重复实现相同逻辑：

```text
run_dataset_pipeline.sh           唯一推荐的人工启动入口
scripts/dataset_pipeline.py       阶段编排和外部命令调用
scripts/bug_gen.py                Modal gen/val/gather/issue 实现
scripts/traj_pipeline/            Teacher rollout 的兼容入口
swesmith/pipeline/                可复用的路径、认证、任务和质检逻辑
scripts/legacy/harness_scaling/   历史一次性扩容与恢复脚本
```

新增流程能力时应优先写入 `swesmith/pipeline/`，命令行脚本只负责解析环境变量和调用这些公共函数。历史脚本保留用于复现，不再作为新生产任务的入口。

进入下一阶段前应确认：

1. Profile 能通过 registry 查到；
2. 镜像可以成功构建；
3. clean commit 上测试能够稳定执行；
4. 测试输出能被 Profile 的 parser 正确解析。

## 三、生成 Bug 候选

仓库中存在两种 Bug 生成方式。

### 3.1 通用 Modal 流程

当前实现文件为 `scripts/bug_gen.py`。它按语言选择 Profile，并使用 procedural modifiers 对代码实体执行 AST 变换。

生成阶段会：

1. 根据 `--language` 和可选的 `--repos` 选仓库；
2. 从代码中抽取函数、方法等候选实体；
3. 用 procedural modifier 制造 Bug；
4. 收集 diff 和 metadata；
5. 把结果写入名为 `swesmith-bug-gen` 的 Modal Volume；
6. 通过 `done.txt` 和 `error.txt` 支持断点续跑。

主要产物为：

```text
<language>/bug_gen/<repo_id>/bugs.zip
<language>/bug_gen/<repo_id>/done.txt
<language>/bug_gen/<repo_id>_all_patches.json
```

根据项目根目录的 `AGENTS.md`，JavaScript 数据使用下面的标准命令启动：

```bash
PYTHONUNBUFFERED=1 stdbuf -oL -eL uv run modal run --detach scripts/bug_gen.py --language javascript 2>&1 | tee validation.log
```

默认 `--phases gen,val,gather,issue` 会依次完成生成、验证、Gather 和 Issue 生成。也可以用 `--phases` 单独重跑某些阶段，或用 `--show-stats` 只读取已有结果。

### 3.2 Harness 定向 LLM 流程

历史 Agent Harness 数据主要使用 `swesmith.bug_gen.llm.modify`。它不会在全仓库无约束地修改，而是通过 `configs/bug_gen/*.yml` 指定目标文件、实体和 Bug 语义。

Harness Bug 被分为四类：

| 分类 | 生命周期位置 | 典型错误 |
|---|---|---|
| `on_init` | 初始化、工具注册、状态重置 | 工具漏注册、旧状态未清理 |
| `make_pre_hint` | 调模型前构造 prompt/history | 约束丢失、读取过时状态 |
| `on_before_action` | 模型输出后、工具执行前 | 非法 action 未拦截、action 改写错误 |
| `on_post_step` | 工具执行后的 observation 和重试 | observation 丢失、错误终止 |

配置中的 `candidate_selection` 决定允许修改的文件和实体，`metadata` 记录 Hook 分类。例如：

```yaml
strategy: llm_hook_on_post_step
metadata:
  hook_category: on_post_step
candidate_selection:
  include:
    - files: [path/to/runtime.py]
      entities: [commit, after_step]
```

这些 Hook 是数据分类标签，不代表为所有框架实现了一套统一的 Hook API。

生成量不是主要质量指标。只有测试实际覆盖到候选函数，Bug 才可能在下一阶段被验证为有效任务。

## 四、验证 Bug

验证阶段使用同一个 Profile 和测试命令比较 clean 与 buggy 两种状态。

### 4.1 Clean baseline

每个仓库先在固定 commit 上运行一次测试并保存输出：

```text
固定 commit → Profile.test_cmd → pre-gold test_output.txt
```

如果 baseline 超时、安装失败或无法解析，整个仓库不能继续做可靠验证。

### 4.2 Buggy validation

对每个候选 patch：

```text
固定 commit + Bug patch
  ↓
执行相同测试
  ↓
与 clean baseline 比较
  ↓
写出 test_output.txt 和 report.json
```

报告中的核心字段是：

- `FAIL_TO_PASS`：clean 上通过、加入 Bug 后失败；Teacher 修复后应重新通过；
- `PASS_TO_PASS`：加入 Bug 后仍然通过，修复后也必须继续通过。

验证产物通常位于：

```text
logs/run_validation/<repo_id>/<instance_id>/
├── patch.diff
├── test_output.txt
└── report.json
```

有效任务至少需要满足：

```text
FAIL_TO_PASS 非空
PASS_TO_PASS 非空
测试没有超时
报告能够被 Profile 正确解析
```

对应实现主要在：

- `swesmith/harness/grading.py`；
- `swesmith/harness/valid.py`；
- `swesmith/harness/gather.py`。

## 五、Gather：构造 Task Instance

Gather 读取验证产物，把有效 Bug 变成 SWE-agent 可以执行的任务。它会：

1. 丢弃没有有效 `FAIL_TO_PASS` 或 `PASS_TO_PASS` 的候选；
2. 把 Bug patch 应用到固定 commit；
3. 将 buggy 状态推送为 GitHub mirror 上的独立分支；
4. 生成 SWE-bench 风格的 task instance。

核心数据结构为：

```json
{
  "instance_id": "...",
  "repo": "mirror_owner/repo_id",
  "image_name": "...",
  "patch": "<gold bug patch>",
  "FAIL_TO_PASS": ["..."],
  "PASS_TO_PASS": ["..."],
  "problem_statement": ""
}
```

这里的 `patch` 是用来制造 Bug 的 gold patch，不是 Teacher 后续提交的修复 patch。

Bug 分支不能省略。SWE-agent 运行任务时需要从远程仓库 checkout 到每道题对应的 buggy 状态。Gather 因此需要可用的 GitHub token，并应检查实际 push 是否成功。

## 六、生成 Issue

Task Instance 还需要自然语言 `problem_statement` 才能交给 Teacher。Issue 应当：

- 描述用户能观察到的症状；
- 给出触发条件、实际行为与预期行为；
- 不提已有测试失败；
- 不展示正确实现；
- 不泄露 gold patch、具体修改位置或目标改法。

历史 Harness 流程使用：

```text
scripts/traj_pipeline/build_task_insts.py
scripts/traj_pipeline/gen_issues.py
```

主要产物为：

```text
logs/task_insts/scale_all.json
logs/task_insts/scale_all_issues.jsonl
```

当前 Modal 通用流程则在 `issue` phase 中调用 `swesmith.issue_gen.generate.IssueGen`，将结果写入语言对应的 Volume 目录。

Issue 生成完成后应做单独的泄露检查，并确认所有准备进入 rollout 的任务都有非空 `problem_statement`。

## 七、Teacher Agent 生成轨迹

带有 Issue 的 Task Instance 进入 `scripts/traj_pipeline/run_traj_pipeline.py`。

每个仓库执行两轮 rollout：

```text
roll1：全部任务运行一次 SWE-agent
  ↓
收集 .traj 和 .pred
  ↓
自动评测 Teacher patch
  ↓
筛出 unresolved 任务
  ↓
roll2：只重跑 unresolved
  ↓
再次评测
```

Pipeline 支持：

- 多仓库并行；
- 单仓库内部多 worker；
- `progress.json` 断点续跑；
- `REPO_ONLY` 单仓库重跑；
- roll2 只处理第一次未解决的任务。

历史 Teacher 配置位于 `configs/agents/swesmith_gen_relay_luna.yaml`。原始轨迹、预测和评测报告分别保存到：

```text
workspace/vendor/SWE-agent-upstream/trajectories/
logs/traj_pipeline/preds/
logs/run_evaluation/
```

运行时的 `done`、Agent 正常退出或存在 `.pred` 都不代表任务已经解决。是否成功只能由下一阶段的测试评测决定。

## 八、评测 Teacher Patch

Teacher 的 `.pred` 包含其最终修复 patch。评测器在对应 buggy 环境中应用该 patch，然后检查：

1. patch 是否可以正常应用；
2. `FAIL_TO_PASS` 是否全部恢复；
3. `PASS_TO_PASS` 是否继续通过；
4. 测试是否超时；
5. 是否发生镜像、网络或仓库 checkout 等基础设施错误。

评测结果为每条轨迹提供 `resolved` 标签：

```json
{
  "instance_id": "...",
  "resolved": true
}
```

必须把基础设施错误与模型修复失败分开统计，避免把环境故障错误标记为 unresolved。

## 九、转换为 SFT Messages

每个 roll 的 `.traj` 通过下面的模块转换：

```bash
uv run python -m swesmith.train.traj_mgr.collect_trajs
```

输出结构为：

```json
{
  "instance_id": "...",
  "resolved": true,
  "messages": [
    {"role": "system", "content": "..."},
    {"role": "user", "content": "..."},
    {"role": "assistant", "content": "..."}
  ]
}
```

历史正式产物位于：

```text
workspace/trajectories_sft/<repo>__roll1/*.jsonl
workspace/trajectories_sft/<repo>__roll2/*.jsonl
```

新生产运行必须通过 `TRAJ_SFT_ROOT` 使用独立目录。统一入口默认写入 `workspace/trajectories_sft_runs/<language>/`，current pipeline 写入 `workspace/trajectories_sft_runs/current/`。只有完成独立质量校验后，数据才应合并进正式的 `workspace/trajectories_sft/`。这样失败的 collect 不会用空 JSONL 覆盖历史正式数据。

一项任务可能同时留下 roll1 的失败轨迹和 roll2 的成功或失败轨迹，因此轨迹总数通常大于任务数。

## 十、最终质量门禁

训练前不能只相信运行时累计数字，至少应独立检查：

- Task `instance_id` 是否唯一；
- `problem_statement` 是否非空、是否泄露答案；
- `FAIL_TO_PASS` 和 `PASS_TO_PASS` 是否非空；
- SFT `messages` 是否为非空数组；
- 消息中是否存在 `{}` 或空 `content`；
- trajectory、pred、eval report 和 SFT 能否通过 `instance_id` 对齐；
- `resolved` 数量是否与评测报告一致；
- 是否把基础设施失败计为模型失败；
- roll1 和 roll2 的样本是否被错误去重或重复统计。

做 Rejection Sampling SFT 时只使用：

```python
sample["resolved"] is True
```

历史 1007 题数据的最终校验结果为：

| 指标 | 数量 |
|---|---:|
| Bug 修复任务 | 1007 |
| 导出轨迹 | 1113 |
| `resolved=true` | 940 |
| `resolved=false` | 173 |
| 有轨迹的唯一任务 | 1000 |
| resolved 的唯一任务 | 939 |
| 空 messages | 0 |

因此这一批可直接用于干净 SFT 的是 940 条成功轨迹，而不是全部 1113 条。940 条成功轨迹覆盖 939 个唯一任务，因为早期 pilot 与正式 roll1 有一条重复成功实例。1007 个任务中还有 7 个历史 Qwen 实例缺少 `PASS_TO_PASS` 且没有轨迹；新流水线会排除这类任务。

## 十一、数据版本与目录边界

当前工作区至少包含三套用途不同的产物：

| 数据 | 用途 |
|---|---|
| `logs/task_insts/scale_all.*` | 历史 1007 条 Harness 数据集 |
| `logs/task_insts/current_valid_*` | 从当前 validation logs 重新扫描得到的任务 |
| Modal Volume `<language>/...` | 新的通用多语言生产流程 |

这些数据不应直接混合统计。

另外，`logs/traj_pipeline/current_progress.json` 中存在若干 `done=true`、但同时 `resolved=0`、`sft_n=0` 的仓库记录。这些记录不能作为成功完成的证据，需要继续核对新的评测目录和 collect 输入。历史正式结果应以 `logs/traj_pipeline/progress.json` 及其对应评测报告为准。

## 十二、推荐的日常操作顺序

### 12.1 统一启动入口

完整生产流程由 `scripts/dataset_pipeline.py` 统一编排，并通过项目根目录的 Shell 脚本启动：

```bash
./run_dataset_pipeline.sh
```

默认依次执行：

```text
bug → sync → tasks → rollout → qa
```

其中 `bug` 在 Modal 上执行 `gen,val,gather,issue`，`sync` 把 Modal Volume 中的生成、验证、Task 和 Issue 产物同步回 `logs/modal_sync/`，`tasks` 合并带 Issue 的有效任务，`rollout` 执行两轮 Teacher 和评测并转换 SFT，`qa` 生成最终质量报告。

常用环境变量：

```bash
# 指定语言和部分仓库
PIPELINE_LANGUAGE=javascript \
PIPELINE_REPOS='owner/repo1,owner/repo2' \
./run_dataset_pipeline.sh

# 断点续跑，只同步并执行后半段
PIPELINE_STAGES='sync,tasks,rollout,qa' ./run_dataset_pipeline.sh

# 只重新做最终检查
PIPELINE_STAGES=qa ./run_dataset_pipeline.sh
```

Teacher 阶段需要 `CODEX_RELAY_API_KEY` 或 `SWESMITH_LLM_API_KEY`，Gather/远程仓库访问需要既有的 GitHub token 配置。密钥不会写进项目目录。

流水线日志默认写到 `logs/dataset_pipeline/pipeline.log`，最终质量报告写到 `logs/dataset_pipeline/<language>_qa.json`。

质量门禁会把以下情况直接判为失败：任务 ID 或轨迹 ID 重复、问题描述或两类测试集合缺失、SFT 文件为空、任务没有对应轨迹、轨迹缺少 ID、轨迹引用未知任务、`resolved` 不是布尔值，以及 messages 为空或含空对象。失败运行的数据仍保留在隔离目录中，不会自动覆盖正式 SFT。

### 12.2 分阶段检查顺序

每次新增语言或仓库时，建议按下面的顺序推进：

1. 注册并单独验证 Profile；
2. 少量生成 Bug 候选；
3. 检查 clean baseline 和测试解析；
4. 评估候选函数的实际测试覆盖率；
5. 扩大 Bug 生成规模；
6. 验证并筛选有效任务；
7. Gather、推送 Bug 分支；
8. 生成并审查 Issue；
9. 小规模 Teacher pilot；
10. 扩大 rollout，并对 unresolved 做第二轮；
11. 独立评测 Teacher patch；
12. 转换 SFT，并执行最终数据质量检查。

其中最重要的两个检查点是：Bug 是否真的让测试从通过变为失败，以及 Teacher patch 是否真的让这些测试重新通过。只有这两个条件都成立，样本才具备可追溯、可复现的训练价值。

2026-08-19 对当前目录、正式数据和迁移归档的完整复核结果见 [仓库与数据完整性审计](REPOSITORY_AUDIT_2026-08-19.zh-CN.md)。
