# SWE-smith Harness 数据迁移与复现

本目录用于把本次 Agent Harness 数据工作迁移到一台全新的 Linux 服务器。迁移包不包含 Docker 镜像、Python 虚拟环境、GitHub 源码镜像副本或 API 密钥；这些内容都可以在新服务器重新下载。

## 1. 包内内容

- SWE-smith 源码以及本次修改。
- 15 个 Python harness 的 `RepoProfile`。
- `on_init`、`make_pre_hint`、`on_before_action`、`on_post_step` 四类 hook 配置。
- LLM 生成的原始 bug、pytest 验证报告和运行汇总。
- 统一整理的 1,007 条官方有效 bug：`workspace/migration/data/valid_harness_bugs.jsonl`。
- DeepSeek V4 Pro 单任务轨迹试验、评测报告和一条 SFT JSONL。
- 生成、验证和扩展到 500 次的脚本。

AgentScope 的生成在网络错误后中断，原始候选仍保存在 `logs/bug_gen/agentscope-ai__agentscope.3a4e2ae3/`，但没有进入 1,007 条有效集。

## 2. 新服务器要求

建议使用 Ubuntu 22.04 或 24.04、x86_64、Docker 和至少 500GB 可用磁盘。仅重新验证 bug 不需要 GPU；生成修复轨迹需要模型 API，或一张 A100 80GB/GH200 96GB 来部署开源 teacher。

安装基础工具：

```bash
sudo apt-get update
sudo apt-get install -y git git-lfs docker.io zstd
curl -LsSf https://astral.sh/uv/install.sh | sh
sudo usermod -aG docker "$USER"
```

重新登录，使 Docker 用户组生效，然后测试：

```bash
docker run --rm hello-world
uv --version
```

## 3. 解压与安装

```bash
mkdir -p /root/SWE-smith
tar --zstd -xf swe-smith-harness-transfer-20260817.tar.zst -C /root/SWE-smith
cd /root/SWE-smith
uv sync
uv run pytest tests/profiles/test_profiles_python.py -q
uv run python workspace/migration/verify_transfer.py
```

最后一条命令必须输出 `valid_tasks=1007`。

如果不是以 `/root/SWE-smith` 为工作目录运行，源码本身仍可使用，但旧的 systemd 示例和部分历史日志包含原服务器绝对路径；新运行请始终从当前仓库目录启动脚本。

Teacher rollout 所需的 SWE-agent 源码现统一位于 `workspace/vendor/SWE-agent-upstream/`，被测仓库 clone 位于 `workspace/repos/`。认证信息仍需在目标机器上通过环境变量或本机认证文件重新配置，不包含在迁移包内。

## 4. 密钥（不在迁移包中）

按需创建以下文件，文件内容只放 token 本身，不写变量名：

```text
deepseekapi.env
github_token.env
```

并限制权限：

```bash
chmod 600 deepseekapi.env github_token.env
```

也可以直接导出 `DEEPSEEK_API_KEY` 和 `GITHUB_TOKEN`。不要把密钥提交到 Git 或再次打入归档。

## 5. GitHub mirrors

RepoProfile 使用 `xiangrongding52` 下的公开固定快照仓库。只要这些仓库仍然公开，新服务器不需要搬运本地源码副本。主要 mirror 和固定提交信息都在 `swesmith/profiles/python.py` 中。

检查一个 mirror：

```bash
git ls-remote https://github.com/xiangrongding52/SWE-agent__SWE-agent.3ea751c0.git
```

如果 mirror 不再可用，需要按照 RepoProfile 中的 `owner`、`repo`、`commit` 重新创建同名公开仓库。

## 6. 重新构建 Docker 环境

列出 profile：

```bash
uv run python -m swesmith.build_repo.create_images --list-envs | grep -Ei 'swe-agent|mini-swe|trae|aider|openhands|smolagents|qwen|pydantic|openai-agents|adk|langgraph|agent-framework|crewai|ag2|agentscope'
```

按仓库构建，例如：

```bash
uv run python -m swesmith.build_repo.create_images \
  --workers 1 --repos agentscope.3a4e2ae3 --proceed
```

也可以把多个 profile 模式放在 `--repos` 后。镜像很大，建议逐个构建；验证某条数据时只需要对应仓库的镜像。

## 7. 数据结构

统一有效集每行是一个 JSON 对象，关键字段为：

```json
{
  "instance_id": "固定任务 ID",
  "repo": "RepoProfile ID",
  "image_name": "可重新构建的 Docker 镜像名",
  "patch": "向干净仓库注入 bug 的 diff",
  "FAIL_TO_PASS": ["被 bug 破坏的测试"],
  "PASS_TO_PASS": ["必须继续通过的回归测试"],
  "hook_category": "on_init | make_pre_hint | on_before_action | on_post_step",
  "candidate": {"file_path": "...", "name": "..."}
}
```

从原始日志重新生成统一数据集：

```bash
uv run python workspace/migration/build_valid_dataset.py
uv run python workspace/migration/verify_transfer.py
```

原始生成数据位于 `logs/bug_gen/`，每条 pytest 运行证据位于 `logs/run_validation/<repo>/<instance_id>/report.json`。

## 8. 继续生成 bug

四类 YAML 位于 `configs/bug_gen/`。单次生成示例：

```bash
export DEEPSEEK_API_KEY="$(head -n 1 deepseekapi.env)"
PYTHONUNBUFFERED=1 uv run python -m swesmith.bug_gen.llm.modify \
  SWE-agent__SWE-agent.3ea751c0 \
  --config_file configs/bug_gen/lm_hook_on_init.yml \
  --model deepseek/deepseek-v4-flash \
  --n_bugs 1 --n_workers 2
```

批量脚本包括：

- `scripts/legacy/harness_scaling/scale_harness_500.sh`
- `scripts/legacy/harness_scaling/scale_latest_harness_500.sh`
- `scripts/legacy/harness_scaling/scale_framework_harness_500.sh`
- `scripts/legacy/harness_scaling/scale_agentscope_500.sh`

这些脚本按“总生成尝试次数”设计。已有数据会去重，因此 500 次尝试通常少于 500 条唯一 patch。重新运行前应修改输出批次名或先检查已有日志，避免把旧批次误当作新批次。

## 9. pytest 验证

收集某个仓库的 patch：

```bash
uv run python -m swesmith.bug_gen.collect_patches \
  logs/bug_gen/SWE-agent__SWE-agent.3ea751c0 --type lm_hook
```

验证 patch 文件：

```bash
PYTHONUNBUFFERED=1 uv run python -m swesmith.harness.valid \
  logs/bug_gen/SWE-agent__SWE-agent.3ea751c0_lm_hook_patches.json \
  --workers 1
```

有效 bug 必须具有非空 `FAIL_TO_PASS`，且基准 `PASS_TO_PASS` 没有回归。

## 10. 生成修复轨迹与 SFT

克隆并安装 SWE-agent 1.1.x：

```bash
git clone https://github.com/SWE-agent/SWE-agent.git /root/SWE-agent
cd /root/SWE-agent
uv sync
git apply /root/SWE-smith/workspace/migration/patches/sweagent_scrub_git_history.patch
```

补丁会在每个临时任务容器内重新初始化 Git，使 Agent 无法通过父提交直接读取标准答案。还应在批量生产时禁止访问上游 GitHub，避免 Agent 下载被隐藏的测试文件。

先用 `swesmith.harness.gather` 将验证记录变成任务分支，再生成静态或 LLM issue：

```bash
cd /root/SWE-smith
uv run python -m swesmith.harness.gather logs/run_validation/<repo>
uv run python -m swesmith.issue_gen.get_static logs/task_insts/<repo>.json
```

`gather` 会向公开 mirror 推送 bug 分支，因此需要 GitHub 写权限。随后从 SWE-agent 运行 `sweagent run-batch`，配置模板可参考 `configs/agents/swesmith_gen_deepseek_pro.yaml`。

得到预测后进行真实评测：

```bash
uv run python -m swesmith.harness.eval \
  --dataset_path logs/task_insts/<tasks>.json \
  --predictions_path /path/to/trajectories/<run>/preds.json \
  --run_id <run-id> --workers 4
```

只将 `resolved: true` 的轨迹转换为训练集：

```bash
uv run python -m swesmith.train.traj_mgr.collect_trajs \
  --traj_dir /path/to/trajectories/<run> \
  --eval_dir logs/run_evaluation/<run-id> \
  --out_dir trajectories_sft \
  --style tool
```

注意：当前 `collect_trajs` 会写出有评测报告的所有轨迹，并附带 `resolved` 字段。正式训练前必须再次过滤，只保留 `resolved == true`。

## 11. 单卡开源 teacher

推荐在一张 GH200 96GB 上以 BF16 部署 `zai-org/GLM-4.7-Flash`，或者在 A100 80GB 上将上下文限制为 24K–32K、并发设为 1。使用 vLLM 提供 OpenAI 兼容接口，然后把 SWE-agent 配置中的 `api_base` 指向该服务。

本仓库旧的 `swesmith/train/serve_sglang.py` 固定了过时的 SGLang 版本，不建议直接用于新模型；应使用模型官方要求的最新版 vLLM/SGLang。

## 12. 完整性检查

归档旁边提供 SHA-256 文件：

```bash
sha256sum -c swe-smith-harness-transfer-20260817.tar.zst.sha256
```

解压后再运行：

```bash
uv run python workspace/migration/verify_transfer.py
```

只要哈希通过、有效集是 1,007 条、Profile 测试通过，即完成数据和代码恢复。
