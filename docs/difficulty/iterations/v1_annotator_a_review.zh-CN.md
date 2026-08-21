# V1 Annotator A（Codex）首轮结果

## 1. 状态与限制

Codex 已完成32条盲标包中的首位审阅。该结果不是人工 Gold，也不能替代第二名独立标注者。不得让 Annotator B 在完成盲标前查看本文件、共同讨论初判或 `codex_annotator_a.completed.jsonl`。

## 2. 首位审阅分布

| Cohort | Simple | Medium | Hard | 合计 |
|---|---:|---:|---:|---:|
| 当前 enriched | 10 | 12 | 2 | 24 |
| 历史 degraded | 5 | 3 | 0 | 8 |
| 合计 | 15 | 15 | 2 | 32 |

平均 confidence 为 0.8603。4 条低于 0.8：

- Google ADK session state 丢失：0.72，历史输入缺少候选，定位范围不确定；
- LangGraph PULL task 缺少 manager：0.78，Hard/Medium 边界不稳定；
- mini-swe-agent capturing regex：0.75，难度强依赖正则经验；
- Qwen top-k 参数顺序：0.70，历史输入缺少 API 上下文。

## 3. 暂时观察

如果把同一审阅者完成的共同讨论8条也作为探索性观察，当前 enriched 32条合计为：Simple 15、Medium 14、Hard 3。这个数字仍不能估计全量分布，因为样本按仓库覆盖构建，不是总体随机样本，而且共同讨论与盲标程序不同。

首位审阅不支持“全部都是简单题”，但支持以下更窄的判断：

- 许多任务在合成 Issue 明确描述错误规律后，定位变得较直接；
- Medium 主要来自状态生命周期、规范化/API 契约、工具协议和配置组合；
- 首位审阅认为 Hard 很少，且集中在嵌套工具生命周期和框架调度内部；
- 历史 degraded 输入的 confidence 更低，缺少 candidate/explanation 会影响 localization 判断；
- regression risk 与 difficulty 必须分开，公共路径高风险任务仍可能是 Simple。

## 4. 第二位标注重点验证的问题

1. 是否同意以 solver-visible 的定位、修复和验证工作量作为总难度主轴；
2. LangGraph task preparation 和 OpenAI nested interruption 应判 Medium 还是 Hard；
3. `defaultdict`、regex、AsyncExitStack 等“概念依赖型”局部 Bug 应判 Simple 还是 Medium；
4. 合成 Issue 对实现机制描述过清时，是否需要单独标记 `issue_leakage_risk`；
5. 历史 degraded cohort 是否大量出现 `cannot_judge`，而不是强行三级分类。

只有 Annotator B 完成后，才能计算一致率、加权 Cohen's kappa、逐维度一致性和冲突矩阵。
