# SWE-smith 难度审计 V0 复盘

## 1. 本轮范围

V0 只建立事实基线，没有生成任何 Simple/Medium/Hard 标签，也没有读取 Teacher 轨迹、`resolved`、roll 或模型表现。

本轮完成：

- 冻结历史正式任务集和当前 validation-valid 任务集的行数、唯一 ID 与 SHA-256；
- 从任务本身提取 patch、测试、Issue、Hook 和候选实体等基础事实；
- 输出按仓库、Hook、strategy 和数值特征统计；
- 为每套数据确定性抽取 60 条人工观察样本；
- 记录字段缺失和 patch 解析异常。

## 2. 冻结输入

| 数据集 | 行数 | 唯一 ID | SHA-256 |
|---|---:|---:|---|
| `logs/task_insts/scale_all.json` | 1007 | 1007 | `05513bcc7677161434b39a563a73258d1fb78f2d30cae42f81f8baf539262f40` |
| `logs/task_insts/current_valid_tasks.json` | 1272 | 1272 | `0a1d924070ed8fe51cfeebe4c74b96403a70cc6b1850aa941311201d52da9fbc` |

两套数据有 997 个共同 ID。当前有效集新增 275 个 ID：AgentScope 90、Agno 16、Haystack 169；同时历史集中的 10 个 SWE-agent procedural 任务不在当前有效集中。因此不能把 1272 简单描述为“在历史 1007 上新增 265 条”，它是一次重新扫描后形成的不同集合。

## 3. 主要事实结果

### 3.1 字段完整性

| 指标 | 历史 1007 | 当前 1272 |
|---|---:|---:|
| 缺失必需字段的任务 | 7 | 7 |
| 缺失 `PASS_TO_PASS` | 7 | 7 |
| patch 完整解析 | 997 | 1272 |
| patch 部分解析 | 10 | 0 |
| 有 `bug_explanation` | 0 | 1272 |
| 有 candidate metadata | 0 | 1272 |
| 有 candidate file/entity | 0 | 1272 |

7 条缺失 `PASS_TO_PASS` 的任务仍是已知的 Qwen 历史实例。它们可以留在事实审计中，但不属于 rollout-ready 任务。

历史集中的 10 条 partial patch 都是 SWE-agent procedural modifier 任务。它们包含 hunk，但没有 V0 parser 用来识别文件的标准 `diff --git` header。V0 保留 `changed_files=null` 和 `patch_parse_status=partial`，没有错误写成零。

### 3.2 Patch 结构高度集中

| 特征 | 历史 1007 | 当前 1272 |
|---|---:|---:|
| changed files p50 / p90 | 1 / 1 | 1 / 1 |
| changed files max | 1 | 1 |
| hunks p50 / p90 | 1 / 1 | 1 / 1 |
| added lines p50 / p90 | 1 / 2 | 1 / 2 |
| deleted lines p50 / p90 | 1 / 2 | 1 / 2 |
| patch chars p50 / p90 | 656 / 908 | 658 / 928 |

结论：这批 Harness Bug 的制造 patch 几乎都是单文件、单 hunk、1–2 行变异。patch LOC 和文件数缺少区分度，不能成为首要难度标准。即使最终修复只需要改一行，定位过程仍可能涉及跨方法状态、Agent 生命周期或协议理解。

### 3.3 测试规模不能直接跨仓库比较

| 特征 | 历史 1007 | 当前 1272 |
|---|---:|---:|
| F2P p50 / p90 / max | 3 / 31 / 397 | 3 / 33 / 397 |
| P2P p50 / p90 / max | 424 / 1613 / 1623 | 318 / 506 / 1623 |

P2P 数量主要受仓库测试规模和 parser 输出影响。它可以用于仓库内部观察或识别异常，但不适合直接把“P2P 多”解释为任务更难。F2P 数量同样可能由参数化测试或一个公共故障点放大。

### 3.4 Issue 长度区分度有限

| 特征 | 历史 1007 | 当前 1272 |
|---|---:|---:|
| Issue 字符 p50 | 789 | 788 |
| Issue 字符 p90 | 939 | 939 |
| 平均值 | 788.567 | 791.185 |

Issue 长度分布非常接近，且文本由相同生成流程产生。字符数只能用于发现空值或极端异常，不能代替 Issue 清晰度的语义判断。

### 3.5 Hook 分布发生变化

历史集 Hook 分布：

- `on_post_step`: 301
- `on_before_action`: 263
- `on_init`: 242
- `make_pre_hint`: 191
- 缺失/旧 procedural: 10

当前有效集 Hook 分布：

- `on_init`: 406
- `on_post_step`: 316
- `on_before_action`: 281
- `make_pre_hint`: 269

当前集新增数据明显提高了 `on_init` 和 `make_pre_hint` 的占比。后续校准抽样必须按 repo × Hook 分层，否则人工样本会被新增仓库和 `on_init` 主导。

## 4. 人工观察样本

产物 `logs/difficulty/v0_manual_sample.jsonl` 共 120 行，每套数据 60 行：

- 当前集样本覆盖 16 个仓库和 4 类 Hook；
- 历史集样本覆盖 13 个仓库、4 类 Hook 和旧 procedural 样本；
- 优先覆盖 repo × Hook strata，同时纳入 patch、P2P 和 Issue 长度极值及缺失/partial 样本；
- P2P 只保存前 20 个名称和 omitted 数量，避免人工样本膨胀；
- `human_observation` 保持为空，没有预填难度结论。

样本文件从最初完整携带 P2P 的约 5 MB 降至约 800 KB，更适合人工查看。

## 5. 被数据否定或需要修改的假设

### 5.1 不能依赖 patch scope 做三级分类

原计划中的 `single_file/multi_file/cross_package` 在当前生成 Bug 数据上几乎没有分布。V1 不应通过固定权重把单文件任务自动标成 Simple。

### 5.2 两套数据不能使用完全相同的 LLM 输入

历史集没有 `bug_explanation` 和 candidate metadata，当前集则 100% 具备。V1 必须选择：

1. 先只在当前集建立人工校准和标签实验；或
2. 为历史集从原始 bug_gen metadata 回填字段；或
3. 明确设计 degraded-input 标签，并单独评估准确率。

在验证这些方案前，不应直接对历史 1007 全量调用 LLM。

### 5.3 测试数量需要仓库内标准化

F2P/P2P 原始数量跨仓库不可比。若 V1 使用测试规模，应增加 repo 内 percentile 或 log bucket，并把它作为辅助证据而非难度真值。

### 5.4 首个人工集不应直接固定为 120 条 Gold

V0 的 120 行是观察样本，不是 Gold。应先由人工检查其中约 30–40 条，确认任务文本、patch 和元数据是否足以一致判断，再决定正式 Gold 数量、标注员和一致性目标。

## 6. V1 建议修订（尚未批准实施）

建议下一轮只做 taxonomy 校准，不做全量 LLM 标注：

1. 从当前集人工观察样本选择 32 条，覆盖 16 repo × 至少两类 Hook；
2. 两名标注者先共同讨论 8 条，修改定义和示例；
3. 对剩余 24 条盲标，测量等级与各维度一致性；
4. 单独抽取 8 条历史无 metadata 任务，测试 degraded-input 是否还能可靠判断；
5. 根据冲突记录决定是否保留三级标签，或先只标注可观察维度；
6. 在 V1 review 完成前，不构建 LLM 批量标注器。

建议优先验证的语义维度：

- `localization_scope`：Issue 和测试能否直接定位候选实体；
- `reasoning_type`：局部控制流、状态生命周期、协议/上下文等；
- `issue_clarity`：症状、触发条件和预期行为是否充分；
- `regression_risk`：受影响逻辑是否位于公共 Agent loop 或协议边界；

建议暂缓：

- 用 patch 文件数区分难度；
- 用原始 P2P 数量区分难度；
- 轨迹复杂度和 `resolved` 分层；
- 自动定向补数据。

## 7. V0 产物

```text
scripts/difficulty/build_v0_baseline.py
swesmith/difficulty/v0.py
tests/difficulty/test_v0.py
logs/difficulty/baseline_manifest.json
logs/difficulty/historical_1007/task_features_v0.jsonl
logs/difficulty/historical_1007/feature_stats_v0.json
logs/difficulty/current_valid_1272/task_features_v0.jsonl
logs/difficulty/current_valid_1272/feature_stats_v0.json
logs/difficulty/v0_manual_sample.jsonl
```

复现命令：

```bash
uv run pytest tests/difficulty/test_v0.py -q
uv run python scripts/difficulty/build_v0_baseline.py
```

V0 聚焦测试结果为 `7 passed`。本轮到此停止，不自动进入 V1。
