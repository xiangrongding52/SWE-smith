# SWE-smith 难度可判定性实验 V1 标注指南

## 1. 实验目的

V1 不生产正式难度真值，只验证两名人工标注者能否根据现有任务证据稳定判断难度。遇到证据不足时必须使用 `cannot_judge`，不能为了填满三级标签而猜测。

标注者看不到 Teacher 轨迹、`resolved`、roll 和模型结果。`audit_evidence` 中的 Bug patch 是审计证据，不是 Agent 解题时可见的信息；判断定位难度时必须以 `solver_visible` 为准，不能因为已经看到 patch 就认为目标容易定位。

## 2. 标注字段

### 2.1 `difficulty`

- `simple`：Issue/失败测试能较直接地缩小到单一实体，所需推理主要是局部条件、参数、赋值或遗漏调用，修复风险局部。
- `medium`：需要在一个文件或模块内追踪多个方法、状态或调用关系，或 Issue 只描述间接症状，需要一定搜索和验证。
- `hard`：需要跨模块理解，或涉及异步/并发、长生命周期状态、工具/消息协议、上下文管理、公共接口契约等高风险机制。
- `cannot_judge`：现有证据不足、互相冲突，或无法区分代码难度和环境/测试难度。

难度判断的是一个合格软件工程 Agent 从 Issue 出发定位、修复并验证的预期工作量，不是制造 Bug patch 的行数。

### 2.2 `localization_scope`

- `single_entity`：Issue 或失败测试基本指向一个函数/方法；
- `single_file`：需要在一个文件中搜索多个实体；
- `single_module`：需要理解同一模块的多个文件或组件；
- `cross_module`：需要跨包/跨层追踪；
- `cannot_judge`：证据不足。

### 2.3 `reasoning_types`

可多选：

- `control_flow`：条件、分支、循环、提前返回；
- `data_flow`：参数、返回值、字段传递；
- `state_lifecycle`：初始化、跨步骤状态、重置、终止；
- `error_handling`：异常、重试、失败恢复；
- `async_concurrency`：异步或并发顺序；
- `api_contract`：公共 API、类型或调用约定；
- `tool_protocol`：工具选择、参数、动作/观察协议；
- `context_management`：prompt、消息角色、历史或上下文压缩；
- `cannot_judge`：无法可靠判断，且不能与其他类型同时使用。

### 2.4 `issue_clarity`

- `high`：症状、触发条件、实际和预期行为充分；
- `medium`：症状明确，但定位或触发信息有限；
- `low`：描述含糊、答案泄漏或与证据冲突；
- `cannot_judge`：Issue 缺失或不可用。

### 2.5 `regression_risk`

- `low`：局部逻辑，影响范围清楚；
- `medium`：公共方法或模块内共享状态；
- `high`：核心 Agent loop、协议边界、异步状态或广泛公共接口；
- `cannot_judge`：缺少代码上下文，无法判断影响面。

## 3. 标注步骤

1. 只读 `solver_visible`，初步判断 Issue 清晰度和可能的定位范围；
2. 查看测试名称，判断症状是否直接指向实现；
3. 再读 `audit_evidence`，确认 Bug 机制和影响风险；
4. 回答“如果不知道 patch 在哪里，是否仍容易找到”；
5. 填写各维度、`confidence`、`evidence` 和 `uncertainty`；
6. 证据不足时选择 `cannot_judge`，不要通过 patch 行数补推难度。

## 4. 共同讨论规则

共同讨论的 8 条用于发现 taxonomy 问题，不计入盲标一致性：

- 两名标注者先独立口头给出判断；
- 记录分歧来自定义、证据缺失还是不同代码经验；
- 可以修改本指南，但修改后必须更新版本/hash；
- 不以“达成一致”为唯一目标，无法判定本身也是有效结果。

## 5. 盲标规则

- Annotator A/B 独立填写各自文件；
- 不交换判断，不查看 outcome；
- 不修改任务证据；
- 每条必须提供 evidence；
- `confidence < 0.8` 时必须填写 uncertainty；
- 完成前不做冲突仲裁。

V1 完成后只报告观察到的一致性与冲突类型。样本规模不足以证明标签已成为正式真值。
