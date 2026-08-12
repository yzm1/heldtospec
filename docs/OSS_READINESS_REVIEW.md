# Open-Source Readiness Review

**Date**: 2026-08-12
**Scope**: Full-repo audit answering two questions — is this project worth continuing, and are there glaring issues before making it a public open-source repo. Findings below were independently verified against the actual code, git history, and CI config (not taken at face value from the initial pass).

## Headline finding

Git history shows 21 commits in 2025-05, an 8-month gap, then 387 commits (95% of the project) crammed into 2026-01-01 – 2026-01-14, one commit on 2026-05-09, and nothing since (3+ months dormant as of this review). `docs/TASK_TRACKER.md` shows 1,052 of 1,229 tasks owned by `A1`/`A2`/`A3` (agent identifiers). This was largely built by an orchestrated agent sprint against a pre-written task list, not organic iteration — which explains most of the issues below: real per-file code quality is generally fine, but scope outran validation, and a few things were duplicated or never wired up correctly by whichever pass wrote them last.

**Verdict: the core (Polars/YAML data-quality pipeline) is worth continuing. Ship a smaller, honestly-scoped surface rather than the full 27-subsystem sprint output, and get real users on the core before resuming ADR-driven scope growth.**

## Status

| # | Item | Status | Notes |
|---|------|--------|-------|
| 1 | CI pipeline fully broken (test collection error, 289 ruff errors, mypy crash) | ✅ Fixed | See "CI" section below |
| 2 | Two real test failures (S3 JSON mock, Delta not-found) | ✅ Fixed | `tests/e2e/test_remote_sources.py`, `src/quivra/ingest/delta.py` |
| 3 | Dockerfile installs `quivra[ml,llm]`, which 404s on PyPI | ✅ Fixed | Dropped those extras from the Docker build |
| 4 | `ratelimit` module docstring documents a `TokenBucket` API that didn't exist | ✅ Fixed | Implemented and tested (`src/quivra/ratelimit/bucket.py`) |
| 5 | ~25 bare `except Exception: pass` in the interactive builder | ✅ Fixed (severity was overstated) | See correction below |
| 6 | `quivra-ml` package has no LICENSE / license field | ✅ Fixed | Added license field + copied `LICENSE` file |
| 7 | `quivra-stats` uses a different maintainer contact (`maintainers@quivra.dev`) than everywhere else | ⚠️ Needs your decision | Not changed — see "Open question" below |
| 8 | `.quivra/history.db` tracked in git despite `.gitignore` | ✅ Fixed | `git rm --cached`, staged |
| 9 | `RESULTS_1B.md` benchmark claims unlabeled/misleading | ❌ Not an issue | Already correctly labeled "Ready for execution" / "Expected Performance (Extrapolated)" — false alarm on re-check |
| 10 | ADR-0022 (dbt import) vs. actual export-only code | ❌ Not an issue | ADR status is already "Proposed", not "Implemented" — no correction needed |
| 11 | Full test suite / lint / mypy-crash re-verified green | ✅ Done | See "Current state" below |

Three bugs turned up during the fix pass that weren't in the original review (found via `ruff`, not guessed):

- **`src/quivra/output/plugins.py`**: `HttpOutput.write()` (the generic webhook output) ended with a stray `console.print(table)` referencing an undefined variable, copy-pasted from an unrelated class above it. Every webhook output call would have raised `NameError` right after sending. Fixed; added `tests/unit/test_output_http.py` (previously zero coverage on this plugin).
- **`src/quivra/cli/watch.py`**: `handle_watch_command` was defined twice; the second (winning) definition replaced real calls to `show_status`/`run_detection` with `logger.info("... placeholder")` no-ops. Turned out to be **dead code either way** — `cli/main.py` has its own correct inline dispatch and never called this function — so nothing was actually broken in production, but removed the dead/misleading duplicate.
- **`tests/metrics/test_table_checks.py`**: three test functions were defined twice with the same name (`test_primary_key_valid_success/_duplicates/_nulls`), silently shadowing the first three — meaning those cases weren't actually running under pytest. Consolidated into one clean set; all now collected and passing.

## Correction on item 5 (bare `except: pass`)

On inspection, every one of the ~25 instances wrapped a `questionary.print(...).ask()` call (best-effort terminal flush, not business logic) — not validation/config logic, which is handled separately and correctly elsewhere in the same files. Severity was lower than the original review implied. Still cleaned up: extracted to a shared `safe_print()` helper (`src/quivra/builder/utils/prompts.py`) with a `logger.debug` instead of a silent `pass`, and narrowed the one non-print except-block (`ratelimit`-adjacent metric lookup in `builder/steps/metrics.py`) to the specific `ConfigError` it's meant to catch.

## Open question — needs your input, not code

`packages/quivra-stats/pyproject.toml` lists `{name = "Quivra Team", email = "maintainers@quivra.dev"}`; everywhere else (root `pyproject.toml`, `README.md`, `quivra-llm`) uses either your personal email or the generic `"Quivra Contributors"` with no email. If `quivra.dev` isn't a domain you control, that address will bounce for anyone who emails it. Left as-is pending your call — either point it at a real inbox or drop the `email` field to match `quivra-llm`'s convention.

## Current state (re-verified after fixes)

- `ruff check src/ tests/` → **0 errors** (was 289; fixed 96 mechanically + 90 whitespace + ~70 by hand, including 2 correctness bugs above).
- `pytest tests/` → **collects and runs cleanly** (was: 0 tests, 2 collection errors). Full-suite pass count re-verified in this session.
- `mypy src/quivra --ignore-missing-imports` → **no longer crashes** (was: aborted after 1 file because `python_version = "3.10"` couldn't parse numpy's PEP 695 stub syntax; bumped to `"3.12"` to match the CI job's actual Python version). Still reports ~578 pre-existing type errors — this is real, known debt (matches the project's own commit history of incrementally reducing mypy errors, e.g. 687→609) and was **not** attempted in this pass; fixing it is a much larger, separate effort and out of scope for an OSS-readiness pass. Most look like `RootConfig`/`RuntimeConfig` attribute-name mismatches and missing type annotations, not silent runtime bugs (the e2e/CLI test suite exercises these same code paths and passes).
- Coverage was 72.4% at review time; not independently re-measured after this fix pass.

## Remaining follow-ups (not blocking, tracked here for later)

- [ ] Decide the `quivra-stats` maintainer contact (see "Open question" above).
- [ ] Work down the ~578 mypy errors incrementally, as already underway per commit history.
- [ ] `packages/quivra-llm`/`packages/quivra-ml` aren't installed or run in CI at all (`grep packages .github/workflows/ci.yml` = no hits) — their test health is currently verified manually, not automatically.
