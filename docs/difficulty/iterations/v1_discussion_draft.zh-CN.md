# V1 共同讨论 8 条：Codex 初始判断

本文不是 Gold，也不是双人共识。它只记录第一位审阅者（Codex）对共同讨论样本的初始判断，用于暴露 taxonomy 的问题。Annotator A/B 的盲标文件不包含这些判断。

## 1. Smolagents：多模态消息中图片排在任务文本之前

- 初判：`simple`
- localization：`single_entity`
- reasoning：`context_management`, `data_flow`
- issue clarity：`high`
- regression risk：`medium`
- confidence：`0.90`
- 依据：Issue 明确指出消息内容顺序和多模态场景，单个 `to_messages` 实体即可解释，修复局部但影响模型输入协议。
- 讨论点：只看 patch 是一次列表顺序调整，但其语义影响属于上下文协议；总难度是否仍应为 Simple？

## 2. Pydantic AI：工具执行成功但返回 `None`

- 初判：`simple`
- localization：`single_entity`
- reasoning：`data_flow`, `tool_protocol`
- issue clarity：`high`
- regression risk：`medium`
- confidence：`0.95`
- 依据：症状直接指向 `ToolManager` 执行返回链路，失败机制是遗漏 return，定位和修复都较集中。
- 讨论点：大量 F2P 测试不应把任务自动升级为困难；它更多表示公共路径影响面。

## 3. AG2：新 stream 首次保存事件触发 `KeyError`

- 初判：`medium`
- localization：`single_file`
- reasoning：`state_lifecycle`, `error_handling`
- issue clarity：`high`
- regression risk：`medium`
- confidence：`0.78`
- 依据：Issue 明确指向 `MemoryStorage`，但仍需理解新 stream 的惰性初始化契约和多种 history 操作的一致性。
- 讨论点：如果熟悉 `defaultdict`，修复极简单；难度应按通用工程工作量还是按所需概念复杂度判断？这是三级总标签潜在不稳定来源。

## 4. Microsoft Agent Framework：每隔一个 criterion 被忽略

- 初判：`simple`
- localization：`single_entity`
- reasoning：`control_flow`
- issue clarity：`high`
- regression risk：`low`
- confidence：`0.96`
- 依据：可观察规律“每隔一个”强烈指向迭代步长，函数职责单一，测试和修复范围都很集中。
- 讨论点：基本没有。

## 5. Agno：run-level dependencies 污染后续 workflow run

- 初判：`medium`
- localization：`single_file`
- reasoning：`state_lifecycle`, `data_flow`
- issue clarity：`high`
- regression risk：`medium`
- confidence：`0.86`
- 依据：需要理解默认依赖与单次运行依赖的合并和对象可变性，症状跨两次 run 才出现；修复虽局部，但状态生命周期不是单步条件错误。
- 讨论点：是否把“需要两次运行复现”作为 Medium 的稳定证据。

## 6. CrewAI：初始化时 executor 忽略传入 task

- 初判：`simple`
- localization：`single_entity`
- reasoning：`control_flow`, `state_lifecycle`
- issue clarity：`high`
- regression risk：`medium`
- confidence：`0.92`
- 依据：Issue 明确给出 task 为非空时未赋值，目标位于 executor 参数更新路径，核心错误是条件方向颠倒。
- 讨论点：它位于 Agent 初始化公共路径，回归风险不低，但定位/修复工作量仍较小；难度和风险必须保持独立。

## 7. Pydantic AI：历史处理后 resumed request 索引漂移

- 初判：`hard`
- localization：`single_module`
- reasoning：`state_lifecycle`, `context_management`, `data_flow`
- issue clarity：`medium`
- regression risk：`high`
- confidence：`0.84`
- 依据：需要理解恢复请求、history processor、索引平移、消息清理和后续 tool loop 的关系；症状跨步骤且存在对象匹配、位置匹配等回退机制。
- 讨论点：gold patch 只改一个符号，极易诱导审阅者低估定位难度。该样本可用于验证“审计证据与 solver-visible 难度分离”是否有效。

## 8. OpenAI Agents：显式 processed response 被旧 run state 覆盖

- 初判：`simple`
- localization：`single_entity`
- reasoning：`control_flow`, `state_lifecycle`
- issue clarity：`high`
- regression risk：`medium`
- confidence：`0.91`
- 依据：Issue 明确描述新值、缓存旧值和 fallback 规则，辅助函数职责集中，正确优先级清晰。
- 讨论点：状态相关并不必然是 Medium/Hard；若 Issue 已直接给出优先级契约，定位成本可能很低。

## 初始分布与暴露的问题

初判分布：Simple 5、Medium 2、Hard 1。该分布不能外推到 1272 条数据，因为共同讨论样本只有 8 条，且不是为了估计总体比例而抽样。

本轮已经暴露四个 taxonomy 问题：

1. **局部修复与概念复杂度冲突**：`defaultdict`、对象复制等概念可能一眼可见，也可能需要状态推理；
2. **影响面与解题难度冲突**：公共工具路径的 P2P 很多，但遗漏 return 本身很容易；
3. **Issue 清晰度强烈影响定位难度**：合成 Issue 往往精确描述错误机制，可能使原本复杂的框架 Bug 变简单；
4. **gold patch 造成后见偏差**：索引正负号任务最明显，看到 patch 后很容易把 Hard 定位问题误判成 Simple 修改。

共同讨论时应优先决定：总 `difficulty` 是以 solver-visible 的预期定位与验证工作量为主，还是综合概念复杂度。建议以前者为主，并把 reasoning type、regression risk 单独保留。
