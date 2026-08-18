# Runtime workspace

This directory keeps large, generated, external, or migration-related files out
of the project root.

- `repos/`: local clones of repositories under test; ignored by Git.
- `vendor/SWE-agent-upstream/`: Teacher agent source and raw trajectories;
  ignored by Git.
- `trajectories_sft*/`: converted SFT datasets; ignored by Git and transferred
  through the checked archive workflow.
- `migration/`: migration scripts and documentation are versioned; generated
  datasets and pilot artifacts below it are ignored by Git.

Do not use these directory names as Profile IDs. The production entry point is
still `./run_dataset_pipeline.sh` from the project root.
