# Historical Harness scaling scripts

These scripts record the repository-specific generation, validation, recovery,
and scaling commands used for the historical Agent Harness dataset. They are
kept for reproducibility, but they are not the primary production entry point.

For new runs, use the repository-root command:

```bash
./run_dataset_pipeline.sh
```

The scripts in this directory still expect to be launched from the SWE-smith
project root. Repository names inside them are Profile IDs, not local paths.
