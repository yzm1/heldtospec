# Plan for Tasks 22.3.6 and 22.6.5

## Task 22.3.6: Benchmark column pruning impact on 10M row dataset

**Goal:** Verify that column pruning is working and quantify the performance benefit.

**Steps:**
1.  **Preparation**: Ensure we have a dataset with many columns (e.g., 20+ cols), where only a few are needed for a specific check.
2.  **Benchmark Script**: Create `benchmarks/bench_column_pruning.py`.
    *   Generate a wide CSV/Parquet (e.g. 50 columns, 100k rows - 10M might be too slow for dev container, start smaller then scale if possible).
    *   Run Quivra with a config that only checks 1 column.
    *   Measure execution time and memory usage.
    *   Compare against a baseline where `columns` optimization is disabled (we might need to hack the code temporarily or use a flag if available to disable pruning, or just compare against `pl.read_csv` reading everything).
    *   Actually, `quivra` should already be pruning. So we can measure against a manual Polars script that doesn't prune.
    *   Better yet: Create a Quivra config that uses 1 column. Run it. Then create a Quivra config that uses *all* columns (by adding checks on all columns). Compare the load times?
    *   Wait, the task is about "Column Pruning at Scan Time".
    *   I should Verify `src/quivra/ingest/core.py` passes `columns` to scan methods.
    *   The benchmark should compare:
        *   Case A: Check 1 column (Pruning active).
        *   Case B: Check all columns (Pruning ineffective).
        *   Measure the *ingest* time specifically if possible, or total time.

## Task 22.6.5: Support cProfile/py-spy integration via --profile flag

**Goal:** Allow users to easily profile Quivra execution.

**Steps:**
1.  **CLI Argument**: Add `--profile` global argument to `src/quivra/cli/parser.py`.
    *   Note: `src/quivra/cli/profile.py` handles the `profile` *subcommand* (data profiling). We need a global flag for *code* profiling.
    *   Maybe name it `--profile-execution` to avoid confusion with `quivra profile`?
    *   Or check if `--profile` is already taken. `quivra profile` is a subcommand. `--profile` as a flag on the root command `quivra --profile run ...` is fine.
2.  **Implementation**:
    *   In `src/quivra/cli/main.py` (or wherever the entry point is), check for `args.profile`.
    *   If set, wrap the execution in `cProfile`.
    *   Dump stats to a file (e.g. `quivra.prof`).
    *   Print a message to the user.
3.  **Py-Spy**:
    *   Py-spy is an external tool. We can't really "integrate" it inside python easily without running it as a subprocess or documented wrapper.
    *   The task says "integration via --profile flag". For `cProfile` it's easy.
    *   Maybe `--profile=cprofile` (default) or `--profile=viz` (snakeviz compatible output).
    *   Let's stick to `cProfile` for now as it's standard lib.

**Refined Plan for 22.6.5:**
1.  Modify `src/quivra/cli/parser.py` to add `--profile-execution`.
2.  Modify `src/quivra/cli/main.py`:
    *   Import `cProfile`, `pstats`.
    *   Wrap `main_logic` or the command handler.
    *   Save to `quivra_profile_{timestamp}.prof`.
