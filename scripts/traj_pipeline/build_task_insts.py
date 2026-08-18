#!/usr/bin/env python3
"""Build SWE-bench-style task instances for all valid harness bugs.

Input : workspace/migration/data/valid_harness_bugs.jsonl (1007 records)
Output: logs/task_insts/scale_all.json

Each record gets repo rewritten to the xiangrongding52 mirror prefix. problem_statement
is filled by a separate step (issue gen); here we leave a placeholder that gets
overwritten if a generated-issue file exists.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "workspace/migration/data/valid_harness_bugs.jsonl"
OUT = ROOT / "logs/task_insts/scale_all.json"
USER = "xiangrongding52"

GEN_ISSUES = ROOT / "logs/task_insts/scale_all_issues.jsonl"


def build() -> list[dict]:
    gen = {}
    if GEN_ISSUES.exists():
        for line in GEN_ISSUES.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            gen[rec["instance_id"]] = rec.get("problem_statement", "")

    instances = []
    for line in SRC.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        rec = json.loads(line)
        inst = {
            "instance_id": rec["instance_id"],
            "repo": f"{USER}/{rec['repo']}",
            "image_name": rec["image_name"],
            "patch": rec["patch"],
            "FAIL_TO_PASS": rec["FAIL_TO_PASS"],
            "PASS_TO_PASS": rec["PASS_TO_PASS"],
            "hook_category": rec.get("hook_category"),
            "problem_statement": gen.get(rec["instance_id"], ""),
        }
        instances.append(inst)
    return instances


def main() -> None:
    instances = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(instances, indent=2))
    n_with_ps = sum(1 for i in instances if i["problem_statement"])
    print(f"wrote {len(instances)} instances -> {OUT}")
    print(f"  with problem_statement: {n_with_ps}")
    # per-repo breakdown
    from collections import Counter
    c = Counter(i["repo"] for i in instances)
    for repo, n in c.most_common():
        print(f"  {n:5d}  {repo}")


if __name__ == "__main__":
    main()
