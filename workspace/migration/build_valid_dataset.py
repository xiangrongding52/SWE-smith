"""Build a portable JSONL dataset from hook patches and validation reports."""

from __future__ import annotations

import json
from pathlib import Path

from swesmith.profiles import registry


ROOT = Path(__file__).resolve().parents[2]
BUG_DIR = ROOT / "logs" / "bug_gen"
VALIDATION_DIR = ROOT / "logs" / "run_validation"
OUTPUT = ROOT / "workspace" / "migration" / "data" / "valid_harness_bugs.jsonl"


def main() -> None:
    metadata: dict[str, dict] = {}
    for patch_file in sorted(BUG_DIR.glob("*_patches.json")):
        try:
            items = json.loads(patch_file.read_text())
        except (json.JSONDecodeError, OSError):
            continue
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, dict) and item.get("instance_id"):
                metadata.setdefault(item["instance_id"], item)

    rows: dict[str, dict] = {}
    for repo_dir in sorted(VALIDATION_DIR.iterdir()):
        if not repo_dir.is_dir() or "__" not in repo_dir.name:
            continue
        for report_path in sorted(repo_dir.glob("*/report.json")):
            instance_id = report_path.parent.name
            patch_path = report_path.parent / "patch.diff"
            if not patch_path.exists():
                continue
            report = json.loads(report_path.read_text())
            fail_to_pass = report.get("FAIL_TO_PASS", [])
            if not fail_to_pass:
                continue
            item = metadata.get(instance_id, {})
            profile = registry.get_from_inst({"instance_id": instance_id})
            rows[instance_id] = {
                "instance_id": instance_id,
                "repo": repo_dir.name,
                "image_name": profile.image_name,
                "patch": patch_path.read_text(),
                "FAIL_TO_PASS": fail_to_pass,
                "PASS_TO_PASS": report.get("PASS_TO_PASS", []),
                "hook_category": item.get("hook_category"),
                "hook_semantics": item.get("hook_semantics"),
                "strategy": item.get("strategy"),
                "candidate": item.get("candidate"),
                "bug_explanation": item.get("explanation", ""),
                "generation_cost": item.get("cost"),
            }

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w") as handle:
        for instance_id in sorted(rows):
            handle.write(json.dumps(rows[instance_id], ensure_ascii=False) + "\n")
    print(f"Wrote {len(rows)} valid tasks to {OUTPUT}")


if __name__ == "__main__":
    main()
