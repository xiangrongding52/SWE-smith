# Annotator B 独立标注说明

请使用：

```text
data/difficulty/v1/blind_annotator_b.jsonl
docs/difficulty/taxonomy_v1.zh-CN.md
```

不要查看以下文件，以免受到首位审阅结论影响：

```text
data/difficulty/v1/codex_annotator_a.annotations.json
data/difficulty/v1/codex_annotator_a.completed.jsonl
docs/difficulty/iterations/v1_discussion_draft.zh-CN.md
docs/difficulty/iterations/v1_annotator_a_review.zh-CN.md
```

逐条填写 `annotation`：

- `difficulty`
- `localization_scope`
- `reasoning_types`
- `issue_clarity`
- `regression_risk`
- `confidence`
- `evidence`
- `uncertainty`

证据不足时使用 `cannot_judge`，不要根据单行 patch 自动判断 Simple。`audit_evidence.bug_patch` 是审计证据，不是 Agent 解题时可见的信息；判断定位难度时以 `solver_visible` 为准。

完成后另存文件，不覆盖冻结空白包。建议命名：

```text
data/difficulty/v1/annotator_b.completed.jsonl
```

提交前运行 Schema/ID 校验；如采用独立 annotation map，可使用：

```bash
uv run python scripts/difficulty/materialize_v1_annotations.py \
  --packet data/difficulty/v1/blind_annotator_b.jsonl \
  --annotations /path/to/annotator_b.annotations.json \
  --output data/difficulty/v1/annotator_b.completed.jsonl
```
