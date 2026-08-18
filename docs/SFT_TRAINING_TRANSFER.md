# SWE-smith SFT 训练迁移说明

这份迁移包用于把当前服务器上的 SWE-smith 数据生产成果迁移到另一台服务器继续进行 SFT 训练。

## 1. 打包原则

本包采用“尽可能完整、排除可重建的大文件”的策略。

包内保留：

- SWE-smith 全部源码、配置、脚本和测试；
- 生成 Harness Bug 时使用的配置与自动化脚本；
- task instances、Issue、Bug 生成和验证日志；
- trajectory pipeline 的进度、预测和评测报告；
- `workspace/trajectories_sft/` 中的全部 SFT JSONL；
- `workspace/migration/` 中的有效 Bug 数据、Pilot 和迁移工具；
- 项目文档、复盘文档、`pyproject.toml` 和 `uv.lock`。

包外排除：

- Docker 镜像和容器数据；
- `.venv/`；
- 本地 clone 的目标仓库；
- `.git/`、Python 缓存和测试缓存；
- API key、GitHub token、认证文件；
- `workspace/vendor/SWE-agent-upstream/trajectories/` 和 `trajectories_current/` 原始轨迹目录。

SWE-agent 源码现在位于项目内的 `workspace/vendor/SWE-agent-upstream/`，会随迁移包保留；其中原始轨迹约 2.2 GB，而且正式 SFT 已经转换为 `workspace/trajectories_sft/`，因此原始轨迹不属于训练服务器的必要输入。需要逐步审计原始 Agent 行为时，再单独迁移。

## 2. 核心数据

SFT 数据位于：

```text
workspace/trajectories_sft/*/*.jsonl
```

当前已校验结果：

| 指标 | 数量 |
|---|---:|
| Bug 修复任务 | 1007 |
| SFT 轨迹 | 1113 |
| `resolved: true` | 940 |
| `resolved: false` | 173 |
| 有轨迹的唯一任务 | 1000 |
| resolved 的唯一任务 | 939 |
| 空 messages | 0 |

正式做 Rejection Sampling SFT 时，只训练 `resolved == true` 的 940 条数据。不要直接把 1113 条全部交给训练器。注意其中有一个实例同时保留了 pilot 和正式 roll1 两条成功轨迹，因此它们覆盖 939 个唯一 resolved 任务。

单条数据的主要结构为：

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

训练器使用 `messages` 作为 OpenAI conversation 格式输入，并关闭对 system/user 输入部分的 loss，只训练 assistant response。

## 3. 与数据质量有关的文件

以下目录用于追溯数据来源：

```text
logs/task_insts/                 原始任务实例和 problem statement
logs/traj_pipeline/progress.json 每个仓库的最终进度和 resolved id
logs/traj_pipeline/              rollout 切片、pred 和运行记录
logs/run_evaluation/             patch 自动评测报告
logs/run_validation/             clean / buggy 测试验证结果
workspace/migration/data/        统一有效 Bug 数据
docs/SWE_SMITH_DATA_GENERATION_REVIEW.md
```

如果训练时发现异常样本，可以用 `instance_id` 从 SFT JSONL 反查 task instance、评测结果和生成日志。

## 4. 训练代码现状

仓库内已有两套参考实现：

```text
swesmith/train/run/ft_torchtune.py
swesmith/train/run/ft_unsloth.py
configs/train/full_ft_qwen_7b.yml
configs/train/full_ft_qwen_32b.yml
```

它们原本面向 Modal，路径和部分环境配置是写死的。换到独立训练服务器后，应根据实际 GPU 和目标模型改成本地启动方式。

至少需要调整：

- 基础模型名称和本地 checkpoint 路径；
- 数据路径；
- GPU 数量；
- full fine-tuning 或 LoRA/QLoRA；
- `max_seq_len`；
- batch size 和 gradient accumulation；
- 输出目录；
- WandB 是否启用；
- CUDA、PyTorch、Flash Attention 和训练框架版本。

现有 `configs/train/` 是参考配置，不应不加修改地直接启动。

## 5. 新服务器恢复步骤

验证归档：

```bash
sha256sum -c swe-smith-sft-training-*.tar.zst.sha256
```

解压：

```bash
tar --zstd -xf swe-smith-sft-training-*.tar.zst
cd SWE-smith
```

安装项目环境时遵循本仓库约定，Python 命令使用 `uv run`：

```bash
uv sync --extra all
uv run python workspace/migration/verify_transfer.py
```

注意：`uv.lock` 主要复现 SWE-smith 数据工具环境，GPU 训练栈仍建议按新服务器 CUDA 版本单独建立并锁定。

## 6. 训练前必须再次检查

1. 只保留 `resolved == true`。
2. `messages` 必须是非空数组，且不能包含 `{}`。
3. 根据目标 tokenizer 重新统计 token 长度，而不是用字符数估计。
4. 明确超长样本的截断规则，避免直接从末尾截掉最终修复。
5. 固定随机种子并保存 train/eval split。
6. 保存最终数据 SHA256、训练配置、Git/代码快照和模型 checkpoint 名称。
7. 做少量样本 dry-run，确认 tool call 与 tool result 的 chat template 能被目标 tokenizer 正确编码。

## 7. 不在包内的敏感文件

下列本机文件不会进入归档：

```text
github_token.env
deepseekapi.env
deepseek.env
/root/codex/auth.json
```

新服务器需要的 Hugging Face、WandB 等凭据应通过环境变量或服务器密钥管理重新配置，不要写回训练数据或 YAML。

## 8. 归档内容验证

归档由 `workspace/migration/create_sft_training_archive.sh` 生成，同时生成：

```text
<archive>.sha256
<archive>.contents.txt
```

`sha256` 用于确认传输没有损坏；`contents.txt` 可以在不解压归档的情况下检查具体包含了哪些文件。
