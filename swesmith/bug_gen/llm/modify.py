"""
Purpose: Given a repository, generate bug patches for functions/classes/objects in the repository.

Usage: python -m swesmith.bug_gen.llm.modify \
    --n_bugs <n_bugs> \
    --config_file <config_file> \
    --model <model> \
    repo  # e.g., tkrajina__gpxpy.09fc46b3

Where model follows the litellm format.

Example:

python -m swesmith.bug_gen.llm.modify tkrajina__gpxpy.09fc46b3 --config_file configs/bug_gen/class_basic.yml --model claude-3-7-sonnet-20250219 --n_bugs 1
"""

import argparse
import dataclasses
import fnmatch
import shutil
import jinja2
import json
import litellm
import logging
import os
import random
import threading
import yaml

from concurrent.futures import ThreadPoolExecutor, as_completed
from dotenv import load_dotenv
from litellm import completion
from litellm.cost_calculator import completion_cost
from swesmith.bug_gen.llm.utils import PROMPT_KEYS, extract_code_block
from swesmith.bug_gen.utils import (
    apply_code_change,
    get_bug_directory,
    get_patch,
)
from swesmith.constants import (
    LOG_DIR_BUG_GEN,
    PREFIX_BUG,
    PREFIX_METADATA,
    BugRewrite,
    CodeEntity,
)
from swesmith.profiles import registry
from tqdm.auto import tqdm
from tqdm.contrib.logging import logging_redirect_tqdm
from typing import Any


load_dotenv(dotenv_path=os.getenv("SWEFT_DOTENV_PATH"))

logging.getLogger("LiteLLM").setLevel(logging.WARNING)
litellm.suppress_debug_info = True


def _matches_candidate_selector(candidate: CodeEntity, selector: dict) -> bool:
    """Return whether a code entity matches one candidate-selection rule.

    File patterns are matched against a normalized path and may be written
    relative to the repository root. Entity patterns use shell-style globs.
    Omitting either field makes that part of the rule unrestricted.
    """

    file_patterns = selector.get("files", [])
    entity_patterns = selector.get("entities", [])
    normalized_path = str(candidate.file_path).replace(os.sep, "/")
    source_lines = candidate.line_end - candidate.line_start + 1

    file_matches = not file_patterns or any(
        fnmatch.fnmatch(normalized_path, pattern)
        or fnmatch.fnmatch(normalized_path, f"*/{pattern.lstrip('/')}")
        for pattern in file_patterns
    )
    entity_matches = not entity_patterns or any(
        fnmatch.fnmatch(candidate.name, pattern) for pattern in entity_patterns
    )
    min_lines_matches = source_lines >= selector.get("min_source_lines", 1)
    max_lines_matches = source_lines <= selector.get("max_source_lines", float("inf"))
    return file_matches and entity_matches and min_lines_matches and max_lines_matches


def filter_candidates(
    candidates: list[CodeEntity], candidate_selection: dict | None
) -> list[CodeEntity]:
    """Filter entities with declarative include/exclude rules from a config.

    Multiple include rules are ORed. Exclude rules are applied afterwards.
    An absent selection block preserves the original lm_modify behaviour.
    """

    if not candidate_selection:
        return candidates

    include = candidate_selection.get("include", [])
    exclude = candidate_selection.get("exclude", [])
    selected = [
        candidate
        for candidate in candidates
        if (
            not include
            or any(_matches_candidate_selector(candidate, rule) for rule in include)
        )
        and not any(_matches_candidate_selector(candidate, rule) for rule in exclude)
    ]
    return selected


def gen_bug_from_code_lm(
    candidate: CodeEntity, configs: dict, n_bugs: int, model: str
) -> list[BugRewrite]:
    """
    Given the source code of a function, return `n` bugs with an LM
    """

    def format_prompt(prompt: str | None, config: dict, candidate: CodeEntity) -> str:
        if not prompt:
            return ""
        env = jinja2.Environment()

        def jinja_shuffle(seq):
            result = list(seq)
            random.shuffle(result)
            return result

        env.filters["shuffle"] = jinja_shuffle
        template = env.from_string(prompt)

        candidate_dict = {
            field.name: getattr(candidate, field.name)
            for field in dataclasses.fields(candidate)
        }
        candidate_dict.update(
            {
                "name": candidate.name,
                "signature": candidate.signature,
            }
        )
        return template.render(**candidate_dict, **config.get("parameters", {}))

    def get_role(key: str) -> str:
        if key == "system":
            return "system"
        return "user"

    bugs = []
    messages = [
        {"content": format_prompt(configs[k], configs, candidate), "role": get_role(k)}
        for k in PROMPT_KEYS
    ]
    # Remove empty messages
    messages = [x for x in messages if x["content"]]
    # Optional per-attempt nonce prevents a repeated candidate/config pair from
    # producing the same patch hash when scaling large datasets.  It is only
    # enabled by callers that explicitly set the environment variable.
    generation_nonce = os.getenv("SWESMITH_GENERATION_NONCE")
    if generation_nonce:
        messages.append(
            {
                "role": "user",
                "content": (
                    "Generate an independent variant for this attempt. "
                    f"Variation nonce: {generation_nonce}"
                ),
            }
        )
    # Allow an OpenAI-compatible relay (for example the local Luna config) to
    # replace the default provider without changing the bug-gen CLI.  The
    # variables are intentionally opt-in so existing DeepSeek invocations keep
    # their previous behaviour.
    completion_kwargs: dict[str, Any] = {}
    relay_base = os.getenv("SWESMITH_LLM_API_BASE")
    relay_key = os.getenv("SWESMITH_LLM_API_KEY")
    reasoning_effort = os.getenv("SWESMITH_LLM_REASONING_EFFORT")
    relay_timeout = os.getenv("SWESMITH_LLM_TIMEOUT")
    if relay_base:
        completion_kwargs["api_base"] = relay_base
    if relay_key:
        completion_kwargs["api_key"] = relay_key
    if reasoning_effort:
        completion_kwargs["reasoning_effort"] = reasoning_effort
    if relay_timeout:
        completion_kwargs["timeout"] = float(relay_timeout)
    response: Any = completion(
        model=model,
        messages=messages,
        n=n_bugs,
        temperature=1,
        **completion_kwargs,
    )
    for choice in response.choices:
        message = choice.message
        explanation = (
            message.content.split("Explanation:")[-1].strip()
            if "Explanation" in message.content
            else message.content.split("```")[-1].strip()
        )
        bugs.append(
            BugRewrite(
                rewrite=extract_code_block(message.content),
                explanation=explanation,
                cost=completion_cost(completion_response=response) / n_bugs,
                output=message.content,
                strategy=configs.get("strategy", "llm"),
            )
        )
    return bugs


def main(
    config_file: str,
    model: str,
    n_bugs: int,
    repo: str,
    n_workers: int = 1,
    max_bugs: int = -1,
):
    # Check arguments
    assert os.path.exists(config_file), f"{config_file} not found"
    assert n_bugs > 0, "n_bugs must be greater than 0"
    configs = yaml.safe_load(open(config_file))
    assert all(key in configs for key in PROMPT_KEYS + ["name"]), (
        f"Missing keys in {config_file}"
    )

    # Clone repository, identify valid candidates
    print("Cloning repository...")
    rp = registry.get(repo)
    rp.clone()
    print("Extracting candidates...")
    candidates = rp.extract_entities()
    n_candidates_before_filter = len(candidates)
    candidates = filter_candidates(candidates, configs.get("candidate_selection"))
    print(
        f"{len(candidates)} candidates selected from "
        f"{n_candidates_before_filter} entities found in {repo}"
    )
    if not candidates:
        print(f"No candidates found in {repo}.")
        return

    # Adjust candidates if max_bugs is specified
    if max_bugs > 0:
        max_candidates = max_bugs // n_bugs
        if max_candidates < len(candidates):
            candidates = candidates[:max_candidates]
            print(
                f"Limited to {len(candidates)} candidates to generate ~{len(candidates) * n_bugs} bugs (max: {max_bugs})"
            )
        else:
            print(f"Will generate {len(candidates) * n_bugs} bugs (max: {max_bugs})")

    print(f"Generating bugs in {repo} using {model}...")

    # Set up logging
    log_dir = LOG_DIR_BUG_GEN / repo
    log_dir.mkdir(parents=True, exist_ok=True)
    print(f"Logging bugs to {log_dir}")
    repo_lock = threading.Lock()

    def _process_candidate(candidate: CodeEntity):
        # Run bug generation
        bugs = gen_bug_from_code_lm(candidate, configs, n_bugs, model)
        cost, n_bugs_generated, n_generation_failed = sum([x.cost for x in bugs]), 0, 0

        for bug in bugs:
            # Create artifacts
            bug_dir = get_bug_directory(log_dir, candidate)
            bug_dir.mkdir(parents=True, exist_ok=True)
            uuid_str = f"{configs['name']}__{bug.get_hash()}"
            metadata_path = f"{PREFIX_METADATA}__{uuid_str}.json"
            bug_path = f"{PREFIX_BUG}__{uuid_str}.diff"

            try:
                metadata = bug.to_dict()
                metadata.update(configs.get("metadata", {}))
                metadata["candidate"] = {
                    "file_path": candidate.file_path,
                    "name": candidate.name,
                    "line_start": candidate.line_start,
                    "line_end": candidate.line_end,
                }
                with open(bug_dir / metadata_path, "w") as f:
                    json.dump(metadata, f, indent=2)
                # All workers share one clean checkout. LLM calls can run in
                # parallel, but applying/resetting a rewrite must be atomic.
                with repo_lock:
                    try:
                        apply_code_change(candidate, bug)
                        patch = get_patch(repo, reset_changes=True)
                    except Exception:
                        # Recover the shared checkout before another worker
                        # enters the critical section.
                        get_patch(repo, reset_changes=True)
                        raise
                if not patch:
                    raise ValueError("Patch is empty.")
                with open(bug_dir / bug_path, "w") as f:
                    f.write(patch)
            except Exception as e:
                print(
                    f"Error applying bug to {candidate.name} in {candidate.file_path}: {e}",
                )
                # import traceback
                # print(f"Traceback:\n{''.join(traceback.format_exc())}")
                (bug_dir / metadata_path).unlink(missing_ok=True)
                n_generation_failed += 1
                continue
            else:
                n_bugs_generated += 1
        return {
            "cost": cost,
            "n_bugs_generated": n_bugs_generated,
            "n_generation_failed": n_generation_failed,
        }

    stats = {"cost": 0.0, "n_bugs_generated": 0, "n_generation_failed": 0}
    with ThreadPoolExecutor(max_workers=n_workers) as executor:
        futures = [
            executor.submit(_process_candidate, candidate) for candidate in candidates
        ]

        with logging_redirect_tqdm():
            with tqdm(total=len(candidates), desc="Candidates") as pbar:
                for future in as_completed(futures):
                    cost = future.result()
                    for k, v in cost.items():
                        stats[k] += v
                    pbar.set_postfix(stats, refresh=True)
                    pbar.update(1)

    shutil.rmtree(repo)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "repo",
        type=str,
        help="Name of a SWE-smith repository to generate bugs for.",
    )
    parser.add_argument(
        "-c",
        "--config_file",
        type=str,
        help="Configuration file containing bug gen. strategy prompts",
        required=True,
    )
    parser.add_argument(
        "--model",
        type=str,
        help="Model to use for bug generation",
        default="openai/gpt-4o",
    )
    parser.add_argument(
        "-n",
        "--n_bugs",
        type=int,
        help="Number of bugs to generate per entity",
        default=1,
    )
    parser.add_argument(
        "-m",
        "--max_bugs",
        type=int,
        help="Total, maximum number of bugs to generate",
        default=-1,
    )
    parser.add_argument(
        "-w", "--n_workers", type=int, help="Number of workers to use", default=1
    )
    args = parser.parse_args()
    main(**vars(args))
