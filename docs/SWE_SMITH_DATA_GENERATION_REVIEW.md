# 用 SWE-smith 生成 Agent Harness 修复数据：从合成 Bug 到 1113 条轨迹

项目目录：`/root/SWE-smith`

这篇文章复盘的是一次完整的数据生产过程。

一开始只是想用 SWE-smith 给几个 Agent 框架制造一些 Bug，后面逐渐扩展成了一条完整的 Pipeline：选仓库、构建镜像、生成 Bug、运行测试、筛选有效实例、生成 Issue、让 Teacher Agent 修复、自动评测，最后转成可以训练的 SFT messages。

最后实际跑完了 13 个仓库、1007 个 Bug 修复任务，导出了 1113 条轨迹，其中 940 条通过测试，可以作为干净的 SFT 数据。

本文主要依据下面两类记录整理：

- `/root/.claude/history.jsonl` 以及它指向的完整 Claude 会话转录；
- 当前机器上实际存在的脚本、配置、评测报告、progress 和 `trajectories_sft` 文件。

有一些数字在运行过程中不断变化，所以文中会区分“当时的中间结果”和“最后落盘的结果”。

---

## 一、为什么要生成 Agent Harness 的 Bug

普通的代码修复数据，大多来自 Web 框架、数据库、工具库或者业务项目。

这次想做的稍微不一样：把 Agent Harness 自己当成待修复的软件。

所谓 Harness，可以简单理解为包在模型外面的那层运行时。它负责整理 history、拼 prompt、注册工具、解析模型输出、执行 action、处理 observation、控制重试和终止。

模型本身没有变化，但 Harness 只要在其中一个环节出错，Agent 的行为就可能完全不同。

比如：

- 初始化时漏掉了一个工具说明；
- 调模型之前用了旧状态拼 prompt；
- 执行命令之前没有拦截非法 action；
- 工具执行后丢掉 observation；
- 一个可恢复错误被错误地当成任务终止。

所以这类数据不是简单地“随机删一行代码”，而是希望制造和 Agent 生命周期有关、能被测试复现、又能由编码 Agent 修复的问题。

我参考 Harness-R1 的思路，把 Bug 分成四种 Hook 类型：

| Hook | 所在阶段 | 典型问题 |
|---|---|---|
| `on_init` | Agent 初始化、工具安装、状态重置 | 工具漏注册、初始化顺序错误、旧状态未清理 |
| `make_pre_hint` | 调模型前组装 history 和 prompt | 丢约束、重复提示、读取过时状态 |
| `on_before_action` | 模型输出后、执行工具前 | 非法命令未拦截、action 改写错误、绕过 blocklist |
| `on_post_step` | 工具执行后的 observation、恢复和重试 | observation 丢失、重试计数错误、错误终止 |

这里需要说明一下：本项目实现的是“分类映射”。

也就是说，仍然使用 SWE-smith 的 LLM Modify 去修改真实仓库中的函数，只是在提示词、候选文件和 metadata 中指定它应该生成哪一类 Hook Bug。

并没有真的给每个仓库实现一套统一的 `on_init()`、`on_post_step()` 接口。

这样做的优点是对不同 Agent 框架侵入较小，也更容易扩展仓库；缺点是最终得到的是 Harness 代码修复任务，还不是 Harness-R1 论文定义的“失败轨迹 → 修改 Harness → 重跑验证”的完整闭环。

---

## 二、先把 SWE-smith 改造成适合 Harness 的数据工厂

完整的数据流可以概括成下面这样：

```text
仓库 Profile
  ↓
固定 commit + GitHub mirror + Docker 镜像
  ↓
在指定文件和函数中生成 Hook Bug
  ↓
clean / buggy 两份代码分别运行 pytest
  ↓
筛选 FAIL_TO_PASS 实例
  ↓
推送 Bug 分支并生成 problem_statement
  ↓
Teacher Agent 两次 rollout
  ↓
自动评测 patch
  ↓
轨迹转成 SFT messages
```

为了跑通这条链路，对 SWE-smith 做了几类改动。

### 2.1 增加仓库 Profile

在 `swesmith/profiles/python.py` 中增加了一批 Agent 框架的 `RepoProfile`。

每个 Profile 固定了：

- 上游仓库和 commit；
- 本地目录和公开 mirror；
- Docker 镜像；
- 安装命令；
- 测试命令；
- pytest 输出解析方式。

固定 commit 很重要。Bug patch、基础镜像、Bug 分支和最终 task instance 必须指向同一份代码，否则评测时很容易出现 patch 能应用但测试环境不一致的问题。

### 2.2 让 LLM Modify 能定向选择 Harness 代码

在 `swesmith/bug_gen/llm/modify.py` 中增加了按文件路径和实体名筛选候选的能力，同时给生成结果记录 Hook 分类 metadata。

这一步解决的是“在哪里制造 Bug”。

如果直接让模型在整个仓库里随机挑函数，大量样本会落在 CLI 输出、辅助函数或者测试覆盖不到的路径上。Patch 看起来像 Bug，但测试根本不会失败，最后不能成为有效训练实例。

同时还加了并发落盘锁。因为后面会同时启动多个生成进程，如果多个 worker 一起写同一个结果文件，JSONL 很容易出现交叉写入或记录丢失。

### 2.3 支持 `async def` 实体

Agent 框架里异步函数很多，但原来的 Python adapter 对 `async def` 的实体提取不完整。

因此修改了 `swesmith/bug_gen/adapters/python.py`，并补充了对应测试 `tests/bug_gen/adapters/test_python_async.py`。

如果不补这一层，很多真正关键的模型调用、工具调用和生命周期函数根本不会进入候选池。

### 2.4 修复测试结果格式兼容

`swesmith/harness/gather.py` 增加了对旧版 `FAIL_TO_PASS` / `PASS_TO_FAIL` 格式的兼容。

同时修改了相关测试，避免 gather 阶段因为历史数据格式差异把有效 Bug 丢掉。

这条流水线的判断标准不是“模型说它生成了一个 Bug”，而是：

```text
clean commit 上测试通过
buggy patch 上同一批测试失败
```

其中由通过变失败的测试就是 `FAIL_TO_PASS`。后续 Teacher Agent 修好之后，这些测试应该重新通过。

---

## 三、Bug 是怎么批量生成的

仓库里为不同框架和四类 Hook 准备了独立配置，例如：

```text
configs/bug_gen/lm_hook_ag2_on_init.yml
configs/bug_gen/lm_hook_ag2_make_pre_hint.yml
configs/bug_gen/lm_hook_ag2_on_before_action.yml
configs/bug_gen/lm_hook_ag2_on_post_step.yml
```

其他仓库也是同样的组织方式。

Bug 生成模型使用的是 `deepseek-v4-flash`。这个阶段的目标不是直接修题，而是大量提出代码变异，所以更看重吞吐和成本。

仓库里先后写了多套扩容与续跑脚本：

- `scripts/legacy/harness_scaling/scale_harness_500.sh`
- `scripts/legacy/harness_scaling/scale_latest_harness_500.sh`
- `scripts/legacy/harness_scaling/continue_hook_scale_to_500.sh`
- `scripts/legacy/harness_scaling/resume_new_harness_to_500.sh`
- `scripts/legacy/harness_scaling/resume_trae_agentscope_to_500.sh`
- 各仓库单独的 scale 脚本

目标规模是每个仓库大约生成 500 次，再做去重、质量过滤和测试验证。

中间大约得到 3600 个去重后的 Bug patch，经过测试验证后，官方解析得到 1007 个有效 Bug。

有效率大约是 29%。

这个数字一开始看起来不高，但后来发现，真正决定有效率的不是模型会不会改代码，而是候选函数有没有被基准测试覆盖。

比如 OpenHands 的有效率可以达到 46.7%，Qwen-Agent 只有 12.5%。Qwen 当时只有 7 个主要候选函数，而且离线测试覆盖比较窄。模型可以不停生成“看上去合理”的错误，但测试不经过这些路径，它们就不能变成可验证任务。

所以这次最重要的经验之一是：

> Bug 生成数量不是核心指标，测试覆盖到的有效 Bug 数量才是。

### 3.1 质量过滤

生成后还做了几类过滤：

- 去掉改动范围过大的 patch；
- 去掉和目标 Hook 无关的噪声修改；
- 去掉只有抽象 stub、没有真实行为变化的修改；
- 去掉 clean 和 buggy 测试结果没有差异的样本；
- 保留至少存在一个 `FAIL_TO_PASS` 的实例。

后面 gather 会把有效 patch 推到 mirror 的独立 Bug 分支，并整理成 SWE-bench 风格的 task instance。

---

## 四、从有效 Bug 到可以交给 Agent 的题目

有了 patch 和失败测试还不够。

编码 Agent 需要一个 `problem_statement`，也就是类似 GitHub Issue 的自然语言问题描述。这个描述应该告诉 Agent 发生了什么，但不能直接泄露 gold patch。

为此新增了：

- `scripts/traj_pipeline/build_task_insts.py`
- `scripts/traj_pipeline/gen_issues.py`
- `scripts/traj_pipeline/gather_all.sh`

`build_task_insts.py` 从有效 Bug 数据中构建基础实例；`gen_issues.py` 根据 patch 和 `bug_explanation` 调模型生成 Issue，并支持断点续跑；`gather_all.sh` 负责按仓库 gather 和推送 Bug 分支。

最终的基础任务文件是：

```text
logs/task_insts/scale_all.json
logs/task_insts/scale_all_issues.jsonl
```

`scale_all.json` 当前约 51 MB，包含 1007 个任务。

Issue 生成实测速度大约是每分钟 46 条。生成时重点检查了两件事：

1. 是否只描述症状和预期行为；
2. 是否泄露具体代码修改、目标函数实现或 gold patch。

### 4.1 为什么需要 GitHub mirror 和 Bug 分支

SWE-agent 启动实例时，需要获得一个可 checkout 的仓库状态。

当时检查发现，除了 SWE-agent 自己的 mirror，其他大部分仓库还没有对应的 Bug 分支。所以不能直接把 1007 道题扔给 Agent，必须先执行 gather，把每个 patch 推成独立分支。

这也是为什么完整 Pipeline 里 gather 不是一个可选步骤。

---

## 五、Teacher 模型怎么选

Bug 生成可以用便宜的 Flash，但修复轨迹要求模型能稳定调用工具、读代码、运行测试并提交 patch。

最开始做了三个对照。

### 5.1 DeepSeek Pro Pilot

同一个 Hook Bug 上，`deepseek-v4-pro` 成功修复：

| 指标 | 结果 |
|---|---:|
| resolved | 1/1 |
| Agent steps | 63 |
| 轨迹消息 | 102 |
| 成本 | 约 0.063 美元 |

这证明了从 task instance 到轨迹再到评测和 SFT 的闭环是可行的。

### 5.2 DeepSeek Flash 对照

Flash 在修复阶段是 0/1。

主要问题不是不会写代码，而是工具调用格式反复错误，最后提交了空 patch。

所以得到一个很明确的结论：

> 适合批量生成代码变异的便宜模型，不一定适合当 Agent 轨迹 Teacher。

### 5.3 中转站的 `gpt-5.6-luna`

之后把 `/root/codex` 的中转站配置接进 SWE-agent，新增：

```text
configs/agents/swesmith_gen_relay_luna.yaml
```

首条 Pilot 成功，修复结果和 gold patch 逐行一致，评测为 resolved 1/1，共 48 步。

同一任务的实际费用大约是 DeepSeek Pro 的六分之一。因此后续规模化轨迹选择了 `gpt-5.6-luna`。

---

## 六、`reasoning_effort=max` 的兼容问题是怎么查清楚的

这个地方中间走了一次弯路。

第一批 10 条任务一开始尝试配置 `reasoning_effort=max`，请求长时间没有返回。由于测试 timeout 只有 90 到 100 秒，当时误以为“max + tool calling 不兼容”。

先退回不带 reasoning 的配置，10 条结果是：

| 指标 | 不带 reasoning |
|---|---:|
| resolved | 5/10 |
| 成功率 | 50% |
| 总成本 | 约 0.087 美元 |
| 平均成本 | 约 0.0087 美元/条 |

但用户指出，Codex 第一次明明可以在 high reasoning 下使用工具，所以又继续往下排查。

排查顺序是：

1. 直接调用 Responses API，验证 `high/max + tools`；
2. 直接调用 Chat Completions，验证同样参数；
3. 使用 LiteLLM 单独复现；
4. 打开 LiteLLM debug，检查实际请求地址和参数；
5. 用原先“卡死”的完整参数重新测试，并把 timeout 放宽。

最后发现：

- 中转站的 Responses API 支持 `high/max + tools`；
- Chat Completions 也支持；
- LiteLLM 看到 `reasoning_effort` 后，会把调用转换到 `/v1/responses`；
- `max` 并没有卡死，只是单步耗时波动很大，常见 30 到 130 秒；
- 原来的 timeout 太短，把慢请求误判成了兼容错误。

使用完全相同的 10 条任务重新跑 max，结果是：

| 指标 | 不带 reasoning | `reasoning_effort=max` |
|---|---:|---:|
| resolved | 5/10 | 6/10 |
| 成功率 | 50% | 60% |
| 总成本 | 约 $0.087 | 约 $0.044 |
| 平均成本 | 约 $0.0087 | 约 $0.0044 |
| 平均步数 | 19.4 | 18.0 |
| API 调用数 | 189 | 171 |

max 虽然单步更慢，但总步数和新输入 token 更少，同时缓存命中更多，所以实际费用反而更低。

最后确定的关键配置是：

```yaml
temperature: 1.0
top_p: null
completion_kwargs:
  reasoning_effort: max
```

这次排查带来的经验也很直接：

> Agent 请求没有返回，不要马上判断模型不支持工具。先分清协议转换、服务端执行时间和客户端 timeout。

---

## 七、规模化轨迹 Pipeline

验证完模型后，新增了主控脚本：

```text
scripts/traj_pipeline/run_traj_pipeline.py
```

以及 systemd 服务定义：

```text
scripts/legacy/traj_pipeline/traj-scale.service
```

每个仓库的处理过程是：

```text
读取带 problem_statement 的实例
  ↓
roll1：全部任务运行一次 SWE-agent
  ↓
评测 roll1 patch
  ↓
筛出 unresolved 实例
  ↓
roll2：只重跑失败实例
  ↓
再次评测
  ↓
roll1 / roll2 分别转换成 SFT JSONL
  ↓
写入 progress.json
```

Pipeline 支持：

- 按仓库并行；
- 每仓库内部多 worker；
- roll2 只处理第一次失败的任务；
- `progress.json` 断点续跑；
- 单仓库 `REPO_ONLY` 重跑；
- 轨迹、预测、评测报告和 SFT 分目录保存。

核心目录如下：

```text
workspace/vendor/SWE-agent-upstream/trajectories/ 原始 Agent 轨迹和 pred
logs/traj_pipeline/                      实例切片、预测、运行日志、进度
logs/run_evaluation/                     每批评测结果
workspace/trajectories_sft/              转换后的训练 JSONL
```

---

## 八、规模化运行中遇到的几个真实问题

### 8.1 GitHub API 504，三个仓库 0 产出

ag2、crewAI 和 google_adk 一开始在 progress 中被标记为完成，但实际上没有生成轨迹。

继续检查日志后发现，SWE-agent 启动时会调用 GitHub API 判断仓库是否私有。匿名请求返回 504，但带 token 请求返回 200。

根因是：

```text
评测阶段传了 GITHUB_TOKEN
轨迹生成 run_roll 阶段没有传 GITHUB_TOKEN
```

因此做了双重修复：

1. `run_traj_pipeline.py` 的 `run_roll()` 从 `github_token.env` 读取 token 并注入环境；
2. `workspace/vendor/SWE-agent-upstream/sweagent/utils/github.py` 给仓库可见性请求增加 10 秒 timeout 和容错，API 不可用时按公开仓库继续。

然后清除这三个仓库错误的 done 标记并重跑。

修复后 504 消失，三者都正常产出。最后 ag2 得到 70 条 resolved，crewAI 54 条，google_adk 52 条。

### 8.2 SFT 中出现 `messages: [{}]`

运行中途检查导出数据时，发现部分样本的 `messages` 是 `[{}]`。

这不是模型真的生成了一条空消息，而是轨迹转换工具对当前 SWE-agent `.traj` 的消息对象序列化不兼容。

因此修改了：

```text
swesmith/train/traj_mgr/utils.py
```

让转换逻辑正确提取消息内容，再重新 collect。

修复后对当前全部 SFT 文件做校验：

```json
{
  "total": 1113,
  "resolved": 940,
  "empty_messages": 0
}
```

也就是说，最终落盘数据中已经没有 `{}` 消息。

### 8.3 空 JSONL 和空目录

504 崩溃时，部分仓库还没真正进入 rollout，后面的 collect 已经创建了目录或空 JSONL。

当时一共清理了 7 个空 JSONL。

有一种空 roll2 是正常的：如果某仓库 roll1 已经全部 resolved，就没有任务需要进入 roll2。比如 Qwen 当时 6 个实际产出全部在 roll1 解决，因此 roll2 没有数据。

所以判断空目录不能只看大小，还要结合：

- roll1 是否完成；
- 是否存在 unresolved id；
- roll2 是否应该被执行；
- progress 中记录的 pred 数量。

### 8.4 统计脚本自己也出过错

过程中有两个统计问题：

- glob 匹配到了只有目录、没有 JSONL 的路径；
- 统计代码假设目录名一定包含 `__roll`，但 `deepseek-v4-pro-pilot` 不符合这个命名。

数据本身没有损坏，但统计脚本报错会让人误判运行状态。

后续统计改为直接遍历实际 JSONL，并单独兼容 pilot 目录。

---

## 九、最终结果

13 个仓库全部完成后，`traj-scale.service` 自动退出。此时 inactive 是正常完成，不是服务故障。

最终各仓库结果如下：

| 仓库 | resolved / total | 成功率 |
|---|---:|---:|
| microsoft agent-framework | 121 / 129 | 93.8% |
| huggingface smolagents | 112 / 120 | 93.3% |
| OpenHands software-agent-sdk | 108 / 115 | 93.9% |
| mini-swe-agent | 92 / 100 | 92.0% |
| pydantic-ai | 86 / 90 | 95.6% |
| ag2 | 70 / 75 | 93.3% |
| openai-agents-python | 64 / 68 | 94.1% |
| Aider | 62 / 68 | 91.2% |
| langgraph | 62 / 66 | 93.9% |
| crewAI | 54 / 55 | 98.2% |
| google-adk | 52 / 56 | 92.9% |
| SWE-agent | 50 / 52 | 96.2% |
| Qwen-Agent | 6 / 13 | 46.2% |
| **总计（唯一任务）** | **939 / 1007** | **93.2%** |

轨迹层面的最终统计是：

| 指标 | 数量 |
|---|---:|
| Bug 修复任务 | 1007 |
| 导出轨迹 | 1113 |
| resolved 轨迹 | 940 |
| unresolved 轨迹 | 173 |
| 有轨迹的唯一任务 | 1000 |
| resolved 的唯一任务 | 939 |
| 含空 messages 的轨迹 | 0 |

为什么任务是 1007 条，但轨迹是 1113 条？

因为第一次没有解决的任务会进入 roll2。一道题可能同时保留第一次失败轨迹和第二次成功或失败轨迹，所以轨迹数会大于任务数。

此外，最早的 DeepSeek Pro pilot 与正式 roll1 使用了同一个实例，两条轨迹都 resolved。因此“940 条 resolved 轨迹”对应 939 个唯一 resolved 任务。另有 7 个 Qwen 历史实例缺少 `PASS_TO_PASS`，没有产生轨迹；新流水线会在 Task 汇总阶段排除这类实例。

训练时如果只要干净的成功示范，应过滤：

```python
sample["resolved"] is True
```

如果后续要研究失败轨迹、错误分析或 preference data，那 173 条 unresolved 也可以保留，不需要删除。

---

## 十、还有哪些数据没有跑完

会话最后确认还有两个仓库可以继续处理。

### 10.1 Trae Agent

Trae 有 17 条真实有效 Bug，但官方解析记成了 0。

原因是 Trae 的 `pyproject.toml` 默认带 `-q`，抵消了外部传入的 verbose 输出。pytest 只打印点号，SWE-smith 解析器没有得到逐测试的 PASSED / FAILED 行。

现有 258 份 test output 中可以恢复出 17 条失败：

- `on_before_action`：12 条；
- `on_init`：4 条；
- `on_post_step`：1 条。

这个仓库不需要重新调用 LLM 生成 Bug。只需要修 Profile 或解析器、恢复实例、gather 推分支，再跑轨迹。

### 10.2 AgentScope

AgentScope 原计划生成 500 次，只完成了 108 次，得到 78 个 patch，但还没有进入完整验证。

它需要：

```text
继续生成剩余约 392 次
  ↓
全量 clean / buggy pytest 验证
  ↓
筛有效 Bug
  ↓
gather + issue + rollout + eval + SFT
```

工作量明显比 Trae 大，而且由于测试覆盖情况未知，最终收益也不确定。

所以合理顺序是先恢复 Trae，再决定是否继续 AgentScope。

---

## 十一、这次数据生产最值得记住的几件事

第一，**测试覆盖比生成次数更重要**。

模型可以生成很多看似合理的 patch，但只有能稳定改变测试结果的 Bug 才能进入训练集。扩数据前应该先看候选函数和测试覆盖，而不是直接把 500 次提高到 1000 次。

第二，**Bug 模型和 Teacher 模型是两种工作**。

Flash 很适合低成本提出变异，但工具调用不稳定，不适合直接生成高质量修复轨迹。Teacher 需要在真实环境里完成搜索、编辑、测试和提交。

第三，**两次 rollout 的收益很高**。

Pilot 时 max 只有 6/10，看起来成功率大约 60%。规模化后，两次 rollout 加上独立 pilot 共得到 940 条成功轨迹；按唯一任务计算，解决了 939/1007，约为 93.2%。

第四，**流水线错误很容易伪装成模型问题**。

max 的“卡死”实际是 timeout；三个仓库 0 产出实际是 token 没传；`messages: [{}]` 实际是序列化兼容；空目录也不一定代表失败。

如果没有把每一步的输入、输出、日志和 progress 分开保存，这些问题最后都会被笼统地归结为“模型不稳定”。

第五，**最终数据必须重新做一次独立校验**。

不能只相信运行时打印的累计数字。至少应该重新检查：

- task instance 数量；
- 每仓库 resolved id 是否去重；
- JSONL 总行数；
- `resolved` 分布；
- `messages` 是否为非空数组；
- 是否存在 `{}` 消息；
- trajectory、pred 和 eval report 能否互相对应。

这次最终复核结果是 1113 条轨迹、940 条 resolved 轨迹、939 个唯一 resolved 任务、0 条空 messages，与 progress 中的 13 仓库结果一致。

---

## 十二、结尾

回头看，这次真正完成的不是“让模型写了 940 个答案”，而是搭了一条可以重复运行的数据生产线。

它把一个模糊目标拆成了几个可以独立验证的环节：

```text
Bug 是否真实存在？
测试是否能稳定复现？
Issue 是否泄露答案？
Agent 是否真的提交了 patch？
patch 是否通过原测试？
轨迹能否无损转成 messages？
最终样本是否带有可靠的 resolved 标签？
```

只有这些问题都能回答，最后的 JSONL 才不只是“看起来像训练数据”，而是真正可以追溯、筛选和复现的数据。

当前 940 条 resolved 轨迹已经可以用于第一轮 SFT。独立质量门禁已经集成到统一流水线；后续如果继续扩展，优先级应该是恢复 Trae 的 17 条有效 Bug，再考虑 AgentScope 或更多仓库。
