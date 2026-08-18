# Writing Config. Files for Bug Generation

To create bugs using `swesmith.bug_gen.llm.modify`, the script takes in a configuration file
that allows one to (1) define what kind of bug(s) the LLM should generate, and (2) identify
what functions to run this generation for.

Here are the steps to create a config file for creating a specific kind of bug.

1. Create a `configs/bug_gen/*.yaml file`. Typically, the naming convention is `func_<name_of_bug>.yaml`.
2. Within the `.yaml` file, define the following prompts / fields:
```yaml
name: <name of bug, usually func_*>
criteria: reference to criteria in swesmith/bug_gen/llm/criteria.py
parameters: any additional information you'd like to include + can be referenced in the prompts
system: |-
    prompt
demonstration: |-
    prompt
instance: |-
    prompt
```
3. (Optional) You can use one of the existing criteria, or create a new one in `swesmith/bug_gen/llm/criteria.py`
    * The purpose of defining a criteria is to only consider functions where it would be possible to introduce such a bug.
    * For example, if you write a prompt for off by one bugs, but the function doesn't have loops or list indexing, then it's likely the LLM cannot generate a reasonably effective and difficult bug.

> A criteria function usually follows the below form:
```python
def filter_<criteria>(code_entity: CodeEntity) -> bool:
    """
    `code_entity` is an object representing a function. It includes several
    pieces of information, most notably:
        * `src_code`: The raw string repr. of a function
        * `src_node`: An AST node representation of a function.
    """
    node = code_entity.src_node
    # Logic for checking whether a function has a property has typically been
    # enforced by checking node properties (of course, you're not limited to this)
    if satisfies_criteria:
        return True
    return False
```

## Restricting generation to runtime lifecycle categories

`lm_modify` also accepts declarative candidate selectors. Include rules are
ORed, then exclude rules are applied. File paths are repository-relative glob
patterns and entity names support shell-style globs.
Selectors may also set `min_source_lines` or `max_source_lines`; this is useful
for excluding one-line abstract protocol stubs from LLM rewrites.

```yaml
strategy: llm_hook_on_before_action
metadata:
  hook_category: on_before_action
candidate_selection:
  include:
    - files: [sweagent/tools/parsing.py]
      entities: [__call__, _parse_tool_call]
  exclude:
    - entities: [debug_*]
```

The optional `strategy` becomes the generated bug's strategy, while arbitrary
values under `metadata` are copied to its metadata JSON. Candidate file, entity,
and line information are recorded automatically. Configurations without these
fields retain the previous behavior.

The fixed SWE-agent profile has four Harness-R1-inspired category configs:

- `lm_hook_on_init.yml`
- `lm_hook_make_pre_hint.yml`
- `lm_hook_on_before_action.yml`
- `lm_hook_on_post_step.yml`

These categorize existing SWE-agent lifecycle code; they do not add a new hook
runtime API to SWE-agent.

For example, after exporting the provider API key, generate `on_init` bugs with:

```bash
uv run python -m swesmith.bug_gen.llm.modify \
    SWE-agent__SWE-agent.3ea751c0 \
    --config_file configs/bug_gen/lm_hook_on_init.yml \
    --model deepseek/deepseek-v4-flash \
    --n_bugs 1 \
    --n_workers 1
```

Once you create the `.yaml` with a specified criteria, from this repo, run:
```bash
uv run python -m swesmith.bug_gen.llm.modify \
    tkrajina__gpxpy.09fc46b3 \
    --config_file configs/bug_gen/lm_modify.yml \
    --model openai/gpt-4o \
    --n_workers 1
```
The positional repository name must match a registered RepoProfile.
