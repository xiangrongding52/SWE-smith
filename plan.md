# SWE-smith 任务难度分类与数据应用计划

## 1. 目标与边界

本计划为 SWE-smith 增加可复现、可审计的任务难度标签，并将标签用于：

1. 数据审计：识别难度分布失衡、异常样本、测试薄弱样本和潜在标签错误；
2. 分层评测：按难度、仓库、语言和 Bug 类型报告 Teacher/Agent 的修复表现；
3. 定向补数据：根据覆盖缺口选择仓库、代码实体和 Bug 生成策略；

本计划不包含模型训练、课程学习或训练采样实现。难度标签在完成稳定性验证前，不参与训练数据加权。

本文件采用**滚动计划**，不是一次性实现清单。当前只批准实施“首版事实基线”；后续阶段仅记录候选方向，必须根据上一阶段的真实产物、误差和人工复核结果修改本文件后，才能继续实施。不得为了追赶本文档中的远期设计，一次性完成所有 Schema、标签器、评测和补数据功能。

### 1.1 当前批准范围

当前只实施 V0：

1. 冻结本次输入数据的路径、数量、唯一 ID 和 SHA-256；
2. 提取不依赖 LLM 的基础静态特征；
3. 输出历史 1007 集和当前 1272 集的事实分布；
4. 抽取一小批人工观察样本，记录现有字段是否足以判断难度；
5. 根据首版结果修订 taxonomy、Schema 和下一阶段计划。

当前明确不实施：

- 全量 LLM 难度标注；
- 轨迹复杂度全量提取；
- difficulty 与 `resolved` 的正式分层评测；
- 自动生成定向补数据配置；
- curriculum、采样权重或任何训练改动。

### 1.2 滚动决策规则

每轮只允许有一个正在实施的版本。完成后先提交一份结果记录：

```text
docs/difficulty/iterations/v<N>_review.zh-CN.md
```

结果记录至少回答：

- 实际处理了多少任务，缺失和解析失败多少；
- 哪些原计划字段能稳定获得，哪些不能；
- 不同仓库和语言之间的字段是否可比；
- 人工查看时哪些维度确实能区分难度；
- 哪些假设被数据否定；
- 下一版本建议新增、删除或修改什么；

只有结果记录完成并据此更新 `plan.md` 后，下一版本才进入批准范围。

## 2. 核心原则

### 2.1 三个概念必须分离

- **任务固有难度（task difficulty）**：由问题描述、Bug、代码结构和测试契约决定；标注时不得读取 Teacher 是否修复成功。
- **轨迹复杂度（trajectory complexity）**：描述某条 Agent 轨迹实际进行了多少搜索、阅读、修改和测试。
- **模型表现（outcome）**：包括 `resolved`、尝试轮次、修复耗时和失败原因。

长轨迹不等于困难任务；未解决任务也不自动等于 Hard。`resolved` 只能在标签冻结后用于分层评测。

### 2.2 代码提取事实，LLM 只判断语义

- 文件数、diff 行数、测试数、工具调用数等由代码确定性计算；
- LLM 只能从冻结枚举中选择标签，并给出简短证据；
- 不允许 LLM 改写 `instance_id`、客观统计值或创建新的分类；
- 所有标签保存模型、prompt、schema 和输入哈希。

### 2.3 标签用于分析，不直接决定删除

难度、低置信度和异常组合先生成 review flags。只有现有质量规则明确失败的样本才能自动拒绝；Hard、长轨迹或低成功率本身不能成为删除理由。

## 3. 数据范围与版本

第一阶段同时处理两套数据，但分别出报告，不混合计数：

| 数据集 | 输入 | 用途 |
|---|---|---|
| 历史正式集 | `logs/task_insts/scale_all.json` | 校准标签、结合 1113 条历史轨迹做分层评测 |
| 当前有效集 | `logs/task_insts/current_valid_tasks.json` | 审计当前 1272 个 validation-valid tasks、指导补数据 |

轨迹输入默认来自：

```text
workspace/trajectories_sft/*/*.jsonl
```

新流水线运行使用其独立 `TRAJ_SFT_ROOT`。报告必须记录任务文件和轨迹目录的 SHA-256，不允许把历史正式轨迹与未完成的新运行静默合并。

## 4. 标签体系

### 4.1 Task Difficulty Schema

建议输出 `swesmith-task-difficulty-v1`：

```json
{
  "schema_version": "swesmith-task-difficulty-v1",
  "instance_id": "...",
  "difficulty": "simple|medium|hard|needs_review",
  "localization_scope": "single_entity|single_file|single_module|cross_module|unknown",
  "change_scope": "single_entity|single_file|multi_file|cross_package|unknown",
  "reasoning_types": [
    "control_flow",
    "data_flow",
    "state_lifecycle",
    "error_handling",
    "async_concurrency",
    "api_contract",
    "tool_protocol",
    "context_management",
    "test_infrastructure"
  ],
  "test_complexity": "low|medium|high|unknown",
  "dependency_knowledge": "low|medium|high|unknown",
  "interface_risk": "low|medium|high|unknown",
  "regression_risk": "low|medium|high|unknown",
  "issue_clarity": "low|medium|high|unknown",
  "confidence": 0.0,
  "evidence": "不超过 120 个汉字的依据",
  "label_provenance": {
    "model": "...",
    "prompt_version": "task-difficulty-v1",
    "input_sha256": "..."
  }
}
```

`reasoning_types` 是多选枚举；空数组只允许与 `needs_review` 或输入缺失同时出现。

### 4.2 静态客观特征

单独输出 `swesmith-task-features-v1`，至少包括：

```json
{
  "instance_id": "...",
  "repo": "...",
  "language": "...",
  "hook_category": "...",
  "strategy": "...",
  "changed_files": 1,
  "changed_hunks": 1,
  "added_lines": 2,
  "deleted_lines": 1,
  "changed_entities": 1,
  "fail_to_pass_count": 2,
  "pass_to_pass_count": 140,
  "problem_statement_chars": 320,
  "has_bug_explanation": true,
  "has_candidate_metadata": true
}
```

首版只提取能够稳定获得的字段。AST 实体数、依赖图距离等高级特征在不同语言 Profile 上验证一致后再加入，不能因为某种语言取不到就默认为零。

### 4.3 Trajectory Complexity Schema

建议输出 `swesmith-trajectory-complexity-v1`：

```json
{
  "schema_version": "swesmith-trajectory-complexity-v1",
  "instance_id": "...",
  "traj_id": "...",
  "complexity": "simple|medium|hard|needs_review",
  "tool_calls": 0,
  "search_calls": 0,
  "files_inspected": 0,
  "files_modified": 0,
  "test_runs": 0,
  "failed_test_runs": 0,
  "patch_attempts": 0,
  "repeated_actions": 0,
  "input_tokens": null,
  "output_tokens": null,
  "context_pressure": "low|medium|high|unknown",
  "resolved": true,
  "roll": "roll1|roll2|pilot|unknown",
  "flags": []
}
```

首版优先从结构化轨迹事件提取。无法可靠解析的指标使用 `null` 或 `unknown`，禁止猜测为零。

## 5. 难度定义

### 5.1 Simple

多数条件成立：

- 症状和触发条件明确；
- 定位集中在单函数或单文件；
- Bug 是局部条件、参数、遗漏调用或简单数据处理；
- 不需要理解跨模块状态或隐含协议；
- 测试反馈直接、快速且稳定；
- 修复的接口和回归风险较低。

### 5.2 Medium

存在一项或多项：

- 需要在单模块内搜索多个候选实体；
- 需要追踪多个方法之间的数据或状态；
- Issue 只描述间接症状；
- 需要多轮测试定位或验证；
- 需要理解仓库内部 API；
- 修改或回归风险达到中等。

### 5.3 Hard

存在一项强条件或多项中等条件：

- 跨模块、跨包定位或协调修改；
- 涉及异步、并发、缓存、重试、终止或长生命周期状态；
- 涉及工具协议、消息格式、上下文管理或公共接口契约；
- 测试为复杂集成测试或环境反馈间接；
- 存在多个表面合理但会造成不同回归的修复方案；
- 需要较强的框架知识才能定位和验证。

### 5.4 Needs Review

以下情况不强制三分类：

- `problem_statement`、patch 或测试集合缺失；
- 标签证据与静态特征明显冲突；
- LLM `confidence < 0.8`；
- 多次独立标注不一致；
- 任务包含基础设施问题，无法区分任务难度和环境难度。

## 6. 实施阶段

以下阶段是滚动路线图，不代表已全部批准。状态含义：

- `当前`：本轮允许实现；
- `候选`：只保留方向，不允许提前实现；
- `待修订`：必须根据上一轮结果重新定义后才能实施。

| 版本 | 内容 | 状态 |
|---|---|---|
| V0 | 输入基线、基础静态特征、事实分布、小样本人工观察 | 已完成，见 V0 review |
| V1 | 小规模 taxonomy 可判定性实验 | 进行中：Codex A 已完成32条，等待独立 Annotator B |
| V2 | LLM 难度标注器 | 候选 |
| V3 | 轨迹复杂度与分层评测 | 候选 |
| V4 | 定向补数据 proposal | 候选 |

每一版本结束时必须停止扩展，先产出 iteration review 并更新本表。除非用户再次确认，不得从 V0 自动进入 V1。

### V0：首版事实基线（当前实施范围）

交付：

- `docs/difficulty/iterations/v0_review.zh-CN.md`：首版结果、问题和下一版建议；
- `logs/difficulty/baseline_manifest.json`：输入路径、行数、唯一 ID 数和哈希；
- `logs/difficulty/<dataset>/task_features_v0.jsonl`：基础静态事实；
- `logs/difficulty/<dataset>/feature_stats_v0.json`：按仓库、Hook 和特征分布的统计；
- `logs/difficulty/v0_manual_sample.jsonl`：确定性分层抽取的人工观察样本，不预填难度结论；

验收：

- 历史 1007 个 task ID 唯一；
- 当前有效集单独记录数量和哈希；
- V0 不读取 `resolved`、roll 或 Teacher 轨迹；
- 同一输入重复运行产生相同的特征和抽样结果；
- review 明确列出字段缺失率、解析失败和跨仓库不可比项；
- 完成 V0 后停止，由人工决定是否进入 V1。

V0 首版只实现以下保守字段：

- repo、Hook category、strategy；
- patch 修改文件数、hunk 数、增删行数；
- F2P/P2P 数量；
- Issue 字符数；
- candidate metadata 是否存在及候选文件/实体是否可用；
- bug explanation 是否存在。

V0 不实现 AST 实体解析、依赖图、LLM 语义判断或难度规则打分。

### V0 实现：确定性静态特征提取

建议新增：

```text
swesmith/difficulty/v0.py
scripts/difficulty/build_v0_baseline.py
tests/difficulty/test_v0.py
```

输出：

```text
logs/difficulty/<dataset>/task_features_v0.jsonl
logs/difficulty/<dataset>/feature_stats_v0.json
```

要求：

- 使用统一 diff parser 统计文件、hunk 和增删行；
- 缺失字段显式记录，不将 unknown 当作 low/0；
- 输出按 `instance_id` 排序；
- 拒绝重复 ID；
- 输出 metadata 和 SHA-256；
- 同一输入重复运行字节级一致。

### V1 候选：小规模 taxonomy 可判定性实验

V0 表明 patch scope、原始测试数量和 Issue 长度都缺少足够区分度；历史集还完全缺少 candidate/explanation 元数据。因此 V1 不直接建立 120 条 Gold，也不进行全量 LLM 标注，而是先验证人类能否基于现有证据稳定判断。

候选实验：

- 从当前集选择 32 条，覆盖 16 个仓库和不同 Hook；
- 两名标注者先共同讨论 8 条，用于修改定义和正反例；
- 对剩余 24 条独立盲标，记录所有冲突原因；
- 另取 8 条历史无 candidate/explanation 任务，测试降级输入是否仍可判断；
- 标注过程中不可见 `resolved`、轨迹、roll 和 Teacher patch；
- 本轮目标是验证 taxonomy 可判定性，不追求数据规模。

Gold 文件：

```text
data/difficulty/pilot_v1.jsonl
data/difficulty/pilot_v1.metadata.json
```

验收目标：

- 输出观察到的一致性，不预设必须达成的 kappa；样本过小，不把该数值当最终质量证明；
- Simple/Hard 直接冲突必须回到 taxonomy，不能只通过仲裁隐藏；
- 每条判断都有非空 evidence 和不确定性说明；
- 当前集与历史降级输入分开报告；
- V1 review 决定是否值得扩展成正式 Gold，以及应保留三级总标签还是只标可观察维度。

### V2 候选：LLM 难度标注器

建议新增：

```text
swesmith/difficulty/labels.py
swesmith/difficulty/prompts.py
scripts/difficulty/label_tasks.py
tests/difficulty/test_labels.py
```

LLM 输入只包含：

- `instance_id`；
- `problem_statement`；
- `bug_explanation`、Hook metadata；
- gold Bug patch 的受控摘要或结构化 diff；
- `FAIL_TO_PASS` / `PASS_TO_PASS` 名称；
- 阶段 1 的静态特征；

明确禁止输入：

- `resolved`；
- Teacher patch；
- roll1/roll2；
- 轨迹长度、token 和工具调用；
- 当前模型的成功率。

实现要求：

- 严格 JSON Schema；
- 枚举值、ID 集合、confidence 和 evidence 校验；
- 支持断点续跑；
- 原始模型响应与清洗标签分开保存；
- Schema 修复重试不能改变任务内容；
- 记录 prompt/model/config/input hash；
- 可选双次标注；分歧样本进入 `needs_review`。

校准验收：

- 在人工 Gold 上 macro-F1 ≥ 0.75；
- Simple 与 Hard 的直接混淆率 ≤ 5%；
- 低置信度能覆盖多数错误样本，而不是虚假高置信；
- 若未达标，修改 taxonomy/prompt 后产生新版本，不覆盖 v1。

### V3 候选：轨迹复杂度提取

建议新增：

```text
swesmith/difficulty/trajectory.py
scripts/difficulty/extract_trajectory_complexity.py
tests/difficulty/test_trajectory_complexity.py
```

先建立 SWE-agent 消息/事件到标准事件的 parser，再计算指标。复杂度阈值在历史轨迹分布上冻结，例如使用分位数生成候选阈值，但最终阈值必须写入版本化配置，不能每次运行动态漂移。

Review flags 至少包括：

- `simple_task_long_trajectory`；
- `hard_task_short_success`；
- `repeated_action`；
- `no_test_before_patch`；
- `resolved_without_test_evidence`；
- `excessive_patch_attempts`；
- `trajectory_parse_incomplete`；
- `infrastructure_failure`。

这些 flags 用于审计，不自动删除样本。

### V3 候选：数据审计报告

建议新增：

```text
swesmith/difficulty/audit.py
scripts/difficulty/build_audit_report.py
tests/difficulty/test_audit_report.py
```

输出：

```text
logs/difficulty/<dataset>/audit.json
logs/difficulty/<dataset>/audit.md
logs/difficulty/<dataset>/review_queue.jsonl
```

报告至少包含：

- 总任务数、已标注数、缺失数、低置信度数；
- Simple/Medium/Hard/Needs Review 分布；
- 按仓库、语言、Hook、strategy 的难度交叉表；
- changed files/lines、F2P/P2P 与难度的分布；
- Task difficulty 与 trajectory complexity 的交叉表；
- 异常组合和对应 `instance_id`；
- 输入和输出文件哈希；
- 标签模型与 prompt 版本。

首轮重点回答：

1. 1007 个历史任务是否过度集中在 Simple/单文件局部修改；
2. 1272 个当前有效任务相比历史集新增了哪些难度和 Hook 覆盖；
3. 哪些仓库贡献了大量同质样本；
4. 哪些 Hard 标签实际是测试或基础设施复杂，而非代码修复复杂；
5. 哪些任务需要人工复核或增强测试。

### V3 候选：分层评测

在现有 `swesmith/pipeline/quality.py` 的基础上增加独立难度报告，不改变当前 QA pass/fail 语义。

建议输出：

```text
logs/difficulty/<dataset>/evaluation_by_difficulty.json
logs/difficulty/<dataset>/evaluation_by_difficulty.md
```

指标按唯一任务和轨迹分别报告：

- task count；
- trajectory count；
- resolved trajectories；
- unique resolved tasks；
- unique-task resolve rate；
- roll1 resolve rate；
- roll2 incremental gain；
- 无轨迹任务数；
- 基础设施无效数；
- 平均/中位工具调用、测试次数和 patch attempts；

切片维度：

```text
difficulty
difficulty × repo
difficulty × hook_category
difficulty × reasoning_type
difficulty × issue_clarity
difficulty × trajectory_complexity
```

报告规则：

- 主成功率使用唯一任务作为分母；
- pilot 和正式 roll 的重复成功轨迹不能重复提高任务成功率；
- 基础设施失败单列，同时保留固定总分母和 valid-only 分母；
- 小于 20 题的切片显示数量和置信区间警告，不做强结论；
- 不把历史 1007 集与 current-valid 集的未完成轨迹混算。

### V4 候选：定向补数据规划器

建议新增：

```text
swesmith/difficulty/gaps.py
scripts/difficulty/plan_data_generation.py
tests/difficulty/test_generation_plan.py
```

输出不是直接生成 Bug，而是版本化 proposal：

```text
logs/difficulty/<dataset>/generation_gap_report.json
logs/difficulty/<dataset>/generation_plan.json
logs/difficulty/<dataset>/generation_plan.md
```

每条 proposal 包含：

```json
{
  "language": "javascript",
  "repo": "owner/repo.commit",
  "target_difficulty": "hard",
  "reasoning_types": ["state_lifecycle", "async_concurrency"],
  "hook_categories": ["on_post_step"],
  "target_valid_tasks": 50,
  "rationale": "当前 Hard async lifecycle 仅占 2.1%",
  "candidate_constraints": {
    "include_files": [],
    "include_entities": [],
    "exclude_patterns": []
  },
  "approval_status": "proposed"
}
```

补数据优先级综合考虑：

- 相对目标覆盖的缺口；
- 当前有效 Bug 产出率；
- 测试覆盖和解析稳定性；
- 仓库/语言多样性；
- 已有数据的近重复程度；
- Teacher 在该切片上的成功率；
- 预计生成与验证成本。

生成建议必须先人工审批。批准后才转换为 `configs/bug_gen/*.yml` 或 Modal 参数，并使用项目规定命令启动 JavaScript Bug 生成：

```bash
PYTHONUNBUFFERED=1 stdbuf -oL -eL uv run modal run --detach scripts/bug_gen.py --language javascript 2>&1 | tee validation.log
```

补数据完成后必须重新经过 validation、Task 构建、难度标注和审计，不能按目标标签预先认定新任务一定属于 Hard。

## 7. 定向补数据策略

### 7.1 覆盖目标

第一版不强制人为的 30/50/20 比例。先测量自然分布，并定义最低覆盖门槛：

- 每个纳入报告的核心仓库至少有可用任务；
- 四类 Hook 均有 Medium/Hard 样本；
- `state_lifecycle`、`error_handling`、`api_contract`、`tool_protocol` 至少形成可评测切片；
- Hard 切片达到足以计算稳定成功率的规模；
- 不通过复制或轻微改写同一任务填充缺口。

具体目标数量在首轮审计后写入 `generation_plan.json`，避免在不知道真实分布前拍脑袋设比例。

### 7.2 优先补什么

优先级从高到低：

1. 测试稳定且当前覆盖不足的 reasoning type；
2. Teacher 成功率明显下降但基础设施稳定的切片；
3. 当前集中于单仓库、需要跨仓库扩展的切片；
4. 当前 validation 有效但还未 rollout 的高价值任务；
5. 需要修 Profile/test parser 才能恢复的现有有效 Bug；
6. 完全重新进行高成本、低验证率的生成。

根据现有审计，先评估恢复 Trae 的有效 Bug，再决定是否继续 AgentScope 大规模生成。

### 7.3 近重复控制

补数据前后至少按以下键检查重复和同质化：

- 相同 `instance_id`；
- 相同 repo + candidate entity；
- 规范化 patch hash；
- 相同 Hook semantics；
- 高相似 problem statement；
- 相同 F2P 测试集合；

重复报告保留 selected/discarded 及选择理由。难度标签不能作为保留重复样本的唯一理由。

## 8. 测试与质量门禁

### 8.1 单元测试

- diff 统计覆盖新增、删除、重命名、多 hunk 和二进制文件；
- 缺失字段不得静默变为零；
- 标签 Schema 和所有枚举严格验证；
- label ID 必须与请求 ID 完全一致；
- 标签输入中不得出现 `resolved`、`traj_id`、roll 或 Teacher patch；
- 重复任务和未知任务必须报错；
- 轨迹 parser 对解析不完整显式打 flag；
- 分层统计按唯一任务去重；
- fixed seed split/抽样结果可复现；
- manifest 中行数与 SHA-256 一致。

所有 Python 命令按仓库要求使用 `uv run`，例如：

```bash
uv run pytest tests/difficulty -q
```

### 8.2 发布门禁

一版 difficulty 数据只有同时满足以下条件才能标记为 frozen：

- 输入 task ID 无重复；
- 100% 任务有标签或显式 `needs_review`；
- 标签文件无重复/未知 ID；
- 人工校准指标达到阶段 3 门槛；
- 所有低置信度和双标分歧进入 review queue；
- 评测集/训练候选边界检查通过；
- metadata、prompt、配置、行数和哈希齐全；
- 审计报告可从冻结输入确定性重建。

## 9. 里程碑与交付顺序

### M0：首版事实基线（已完成）

- 冻结历史 1007 集和当前 1272 集输入 manifest；
- 只提取基础静态特征，不产生难度标签；
- 输出事实分布和确定性人工观察样本；
- 完成 `v0_review.zh-CN.md`；
- 根据结果修改后续里程碑并停止，等待下一步确认。

### M1：小规模 taxonomy 可判定性实验（候选）

- 当前集 32 条、历史降级输入 8 条；
- 先共同讨论，再进行小规模双人盲标；
- 判断三级难度是否可稳定区分，再决定是否建设正式 Gold。

### M2：历史 1007 任务全量标签（候选）

- 生成静态特征与难度标签；
- 产生首份难度分布和 review queue；
- 不接入训练或自动删样本。

### M3：1113 条轨迹复杂度与分层评测（候选）

- 建立 task/trajectory/outcome 三表关联；
- 输出按唯一任务计算的分层成功率；
- 分析 Simple-long、Hard-short-success 等异常组合。

### M4：当前 1272 有效任务审计（候选）

- 与历史 1007 集分开标注和统计；
- 识别新增覆盖、近重复和无 Issue/无 rollout 项；
- 给出可继续 rollout 的优先任务清单。

### M5：定向补数据 proposal（候选）

- 依据真实缺口生成 proposal；
- 人工审批目标仓库、Hook 和规模；
- 小批量生成、验证和复审；
- 只有达到预期有效率和覆盖收益后再扩量。

## 10. 完成标准

远期计划完成时，应能够稳定回答：

1. 当前数据中 Simple、Medium、Hard 各有多少，置信度如何；
2. 每个难度在各仓库、Hook 和 reasoning type 中如何分布；
3. Agent 在各难度上的唯一任务成功率和 roll2 增益是多少；
4. 哪些长轨迹来自困难任务，哪些来自低效或基础设施问题；
5. 哪些切片缺数据，为什么缺，最经济的补数路径是什么；
6. 任意标签、统计和 proposal 能否由带哈希的冻结输入复现；
7. 是否存在用 outcome 定义难度、评测泄漏或重复样本抬高覆盖的情况。

满足以上条件后，任务难度分类才可作为后续数据选择或训练实验的可信输入；在此之前，它只用于审计、评测和生成规划。
