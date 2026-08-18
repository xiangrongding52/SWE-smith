#!/usr/bin/env python3
"""Batch-generate issue (problem_statement) for all harness bugs using the relay gpt-5.6-luna.

Input : logs/task_insts/scale_all.json
Output: logs/task_insts/scale_all_issues.jsonl  (instance_id + problem_statement)

Resumable: instances already present in the output file are skipped.
"""
import json
import os
import time
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from swesmith.pipeline.auth import get_llm_api_key
from swesmith.pipeline.paths import PROJECT_ROOT

ROOT = PROJECT_ROOT
TASK = Path(os.environ.get("TRAJ_TASK_PATH", ROOT / "logs/task_insts/scale_all.json"))
OUT = Path(os.environ.get("TRAJ_ISSUES_OUT", ROOT / "logs/task_insts/scale_all_issues.jsonl"))

API_BASE = os.environ.get("SWESMITH_LLM_API_BASE", "https://gmn.chuangzuoli.com/v1")
MODEL = os.environ.get("SWESMITH_LLM_MODEL", "openai/gpt-5.6-luna")
KEY = get_llm_api_key()

SYSTEM = """You are a software engineer creating a realistic dataset of synthetic GitHub issues.

You will be given a bug: a code patch that introduces a behavioral bug, plus a description of what the bug does.

Write a realistic GitHub issue for this bug.

Guidelines:
- DO NOT reveal the fix or show the correct (pre-bug) code. The solution must never appear in your response.
- DO NOT mention that existing tests failed, and DO NOT suggest running pytest or any testing command.
- DO NOT reference the patch, diff, or "the bug was introduced by..." framing.
- Instead describe the *symptom* the user would observe and how to reproduce it from a clean checkout (e.g. what input/action triggers the wrong behavior, and what output/error is seen vs expected).
- Keep it focused and reasonably concise.
- Output in this exact format:
**Title:** <short title>

**Body:**
<issue body>

Only output the title and body. No preamble, no code fences."""


def render_instance_prompt(rec: dict) -> str:
    patch = rec["patch"]
    expl = rec.get("bug_explanation", "")
    hook = rec.get("hook_category", "")
    files = set()
    for line in patch.splitlines():
        if line.startswith("+++ b/"):
            files.add(line[6:])
    inst = (
        "<bug_patch>\n" + patch[:6000] + "\n</bug_patch>\n\n"
        + "<bug_description>\n" + (expl or "(none)")[:2000] + "\n</bug_description>\n\n"
        + "<affected_files>\n" + "\n".join(sorted(files)) + "\n</affected_files>\n\n"
        + f"<hook_category>{hook}</hook_category>\n\n"
        + "Write the issue now."
    )
    return inst


def gen_one(rec: dict) -> dict:
    import litellm

    litellm.drop_params = True
    last_err = None
    for attempt in range(int(os.environ.get("ISSUE_RETRIES", "6"))):
        try:
            resp = litellm.completion(
                model=MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": render_instance_prompt(rec)},
                ],
                api_base=API_BASE,
                api_key=KEY,
                max_tokens=800,
                temperature=0.7,
            )
            text = resp.choices[0].message.content or ""
            return {"instance_id": rec["instance_id"], "problem_statement": text.strip()}
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(min(60, 5 * (attempt + 1)))
    return {"instance_id": rec["instance_id"], "problem_statement": "", "error": str(last_err)[:200]}


def main() -> None:
    instances = json.loads(TASK.read_text())
    existing = {}
    if OUT.exists():
        for line in OUT.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            existing[rec["instance_id"]] = rec

    # Retry records that were written after exhausting all attempts without a
    # usable issue statement; transient relay failures must not make them
    # permanently look complete.
    todo = [
        i
        for i in instances
        if not existing.get(i["instance_id"], {}).get("problem_statement")
    ]
    print(f"total={len(instances)} done={len(existing)} todo={len(todo)}")

    n_workers = int(os.environ.get("ISSUE_WORKERS", "8"))
    done = 0
    with open(OUT, "a") as f, ThreadPoolExecutor(max_workers=n_workers) as ex:
        futs = {ex.submit(gen_one, rec): rec for rec in todo}
        for fut in as_completed(futs):
            rec = fut.result()
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            done += 1
            if done % 50 == 0:
                print(f"  progress: {done}/{len(todo)}", flush=True)
    print("done")


if __name__ == "__main__":
    main()
