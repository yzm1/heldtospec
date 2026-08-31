# Roadmap

What is still worth doing, and what has been decided against. Salvaged from
`docs/TASK_TRACKER.md`, a 2,365-line tracker removed in `9a6fae7` as obsolete
internal documentation.

That tracker held 1,348 tasks: 1,053 marked completed and 295 not. Its status
column had gone stale — a dozen "not-started" entries were demonstrably done,
including the CI workflows, Dependabot, CodeQL and `SECURITY.md`. **Every status
below was verified against the repository rather than carried over.**

Anything not listed here was dropped. That is roughly 90 speculative
integrations (Snowflake, BigQuery, Kafka, HDFS, SFTP, Vault, OpenTelemetry,
async execution, checkpoint/resume, orchestrator packages) and nine
announcement chores (tweet with a demo GIF, post to r/Python, submit to Python
Weekly). They are recoverable from `git show 9a6fae7^:docs/TASK_TRACKER.md` if
any turn out to be wanted.

## Open

### Security

The remaining security work, with what is already true stated plainly so the
gaps are visible.

| Item | Status |
|---|---|
| Static security scan of our own code (`bandit`) | **Done** — runs in CI's lint job and in CONTRIBUTING's gate, configured in `pyproject.toml` where every skip carries its reason. Clean at zero findings. It earned its place immediately: `B104` caught the health server publishing `/health`, `/ready` and `/metrics` on every interface by default. Four false positives are suppressed at the site with the argument beside them, and a test asserts each suppression still suppresses something. |
| Path traversal in file handling | **Not applicable, deliberately.** There is no guard, and adding one would be wrong: a config naming `/mnt/data/sales.csv` must work, and that is indistinguishable from `../../secrets.csv` without a trust boundary to measure against. Lydite reads configs from the local filesystem only — `config/loader.py` has no URL handling — so the config author and the person running it are the same, and reading any path they can already read is the feature rather than an escalation. This becomes real the moment configs arrive from somewhere untrusted; the obvious trigger is remote config fetching, which is listed as a dropped feature. If that is ever built, this entry reopens with it. |
| Size limits on remote reads | **Done, with its limits stated** — `LYDITE_MAX_REMOTE_BYTES` caps a single remote object, checked via one `fsspec` `info()` call that serves both this and the content-type check below. Unset by default, because a ceiling that rejects the file someone meant to read is worse than none. It is documented as a guard against a mistyped path and **not** as a security boundary: the server chooses the `Content-Length` it reports, may omit it under chunked encoding, and can serve different bytes to the read than it described to the check. Calling that a defence would be the wrong claim. |
| Content-type validation for remote files | **Done** — and it turned out to be a correctness bug, not a hardening exercise. An HTTP source serving `text/html` at a `.csv` URL — an expired session, a captive portal, an error page answering 200 — was parsed by Polars without complaint into a frame of **zero rows whose single column name was the HTML**. Downstream that is a green run over no data, or a `row_count` violation blaming the data for a fetch that never succeeded; nothing in the output said the file was not retrieved. Reproduced against a local server before the fix and asserted after. Deliberately narrow: only HTML/XHTML, only where a data file was expected, with `LYDITE_ALLOW_HTML_SOURCE` as the escape hatch. `text/plain` and `application/octet-stream` are permitted, since servers label CSV that way constantly and rejecting them would break more than it protects. |
| File permissions on written output | **Done** — opt-in `file_mode` on any output that writes a file. The umask default (0644) stays, because a report another job has to read is the common case; what was missing was a way to say otherwise for a violation list, which quotes offending values straight out of the data. The file is created with the mode *before* content is written, so results never sit on disk under looser permissions, and an existing file is tightened rather than skipped — both asserted. An unparseable value raises rather than falling back to the umask: an option that fails open leaves the file as exposed as it was under a config that says otherwise. The test enumerates the output registry rather than naming formats, which is how `prometheus` was caught ignoring the option entirely — it writes through a temporary file and rename, so the mode has to be reapplied after. Teeth-checked by reverting that fix. |
| ReDoS in `regex_match` | **Done** — `b0c09b8`. Polars' linear Rust engine is tried first and Python's `re` is the fallback for the lookahead and backreference patterns it rejects. `^(a+)+$` over 20 values of 41 characters went from hours to 0.0035s, and the common path got faster too (0.066s → 0.046s over 300k rows). A pattern that *both* needs the dialect and backtracks catastrophically still hangs; that is stated in the docstring. |
| Secure defaults | **Improved** — the health server now binds `127.0.0.1` rather than `0.0.0.0`, and logs a warning when a wider bind is asked for. It is opt-in, but a default that has to be narrowed is the wrong way round, and there are no users yet to break. Containers set `0.0.0.0` deliberately; `docs/DEPLOYMENT.md` says why it does. |
| Incident response plan | **Done** — `docs/INCIDENT_RESPONSE.md`, linked from `SECURITY.md` and in the docs nav. Written around the real constraint rather than an imagined team: one maintainer, no rotation, no second reviewer, so the 7-day acknowledgement is named as a target rather than an SLA and the compensating control for absent separation of duties is stated — the fix goes through the same automated gate as anything else. Severity bands are Lydite-specific and lean on `SECURITY.md`'s out-of-scope boundary, since a config importing a module is documented behaviour and treating it as an incident would bury the reports that matter. Every referenced mechanism was verified in the repository, not assumed: the byte-for-byte artifact comparison (`normalize_distributions.py` plus `cmp`), the history-wide Gitleaks scan, `pip-audit`. Writing the Gitleaks playbook turned up a live trap — see below. |
| `.gitleaksignore` entries for deleted files look stale and are load-bearing | **Documented in the file itself.** Two entries name `docs/AUDIT_BY_FILE.md`, which no longer exists, so tidying them looks obviously correct — and removing them makes the scan report 2 leaks, because CI runs `gitleaks git .` over every reachable commit and the finding stays live at the commit that introduced it. Verified by removing them and rescanning. This is the same property that makes a committed secret survive deletion, and it is the exact inverse of the "a suppression that suppresses nothing is rot" rule applied to `nosec` elsewhere in this repository. The warning now sits where someone tidying would be looking. |
| Dependency vulnerability scan | **Done** — `pip-audit` runs in CI. |
| SBOM generation | **Done** — CycloneDX in CI. |
| Credential handling audit | **Done** — passwords, webhook URLs and connection strings verified redacted across `--show-resolved`, `--plan`, logs at DEBUG, all seven output formats and failure paths. |
| Secrets redaction in logs | **Done** — `errors.redact_url_in_message`, after a failed webhook was found logging the token that is its whole credential. |
| YAML code injection | **Done** — `yaml.safe_load` throughout; no `eval`, `exec`, `pickle.load` or `shell=True` anywhere in `src/`. |
| SQL injection | **Done** — no query built by string concatenation. |
| I/O timeouts | **Done** — 23 timeout call sites across ingest and output. |
| Security policy | **Done** — `SECURITY.md`, with GitHub private vulnerability reporting preferred. |

### Documentation

| Item | Status |
|---|---|
| Publish the docs site | **Done** — `.github/workflows/docs.yml` publishes to `gh-pages` on every push to main, after a strict build. It needs one repository setting to serve: Settings → Pages → Source → "Deploy from a branch" → `gh-pages` / root. Until that is set the branch is written and nothing serves it, which is a harmless no-op rather than a failure. |
| Usage examples in docstrings for key functions | **Partly done.** `lydite.validate` carries a worked example; most do not. |
| Docstring examples are not executed, and 8 are wrong | **Done** — all 8 fixed and a guard added (`test_docstring_examples_are_accurate.py`). Nothing ran the `>>>` examples except one module-specific guard, so they rotted unwatched: of 111 across the package, 8 ran and printed something other than what they documented — wrong reprs, `# No error` comments in the expected-output position, an exception message the code does not raise, `INFO:` lines that go to the logger and never to stdout, and `>>>` used for continuation lines. The guard separates "printed the wrong thing" from "could not run at all", because only the first is unambiguously a defect and `testmod` collapses them. Both teeth-checked by injection. The convention it enforces: **`>>>` means the example is executed and checked**; an example needing a file or a placeholder is written as a plain `.. code-block:: python`. That is what makes rot detectable at all — without it a broken example and an illustrative one are indistinguishable. |
| Convert the remaining placeholder examples to runnable ones | **Done** — `KNOWN_UNRUNNABLE` is empty. All 115 `>>>` examples in the package run and are checked, across 14 modules; the count started at 111 examples with 46 failing. Nine were made runnable, including `lydite.api`'s reprs, both metric examples and every `lydite.testing` entry point. Three became plain blocks for reasons stated where they sit: `lydite.api` needs a config on disk and has an executed twin in `docs/LIBRARY_USAGE.md` (whose Python blocks `test_library_usage_examples_run.py` runs in document order), `ingest.duckdb` needs an optional dependency and a database file, and `stable.register` would leave a metric in the process-wide registry — which this repository already has tests sensitive to, so a docstring must not do it. |
| `ValidationResult.passed` is a constructor argument that is always discarded | **Done** — it is a derived read-only property now, so the contradiction cannot be expressed. `__post_init__` recomputed it as `exit_code == SUCCESS`, and `from_pipeline` computed the identical expression one line earlier, so the argument was written three times and honoured never. All 28 call sites were in tests; two passed `False` without an `exit_code` and got the opposite of what they wrote — one built a result rendering a green ✓ PASSED badge above its own violations. Neither was a live bug, and both are now coherent. `test_create_plugin` had to change with it: it asserted `passed` was a dataclass *field* where it meant the scaffold can *read* it, so it now checks fields plus properties, as `test_documentation_accuracy` already did. |

### Test coverage

| Item | Status |
|---|---|
| Coverage analysis, and tests for uncovered branches | **Measured; the named modules were the wrong target.** Repo-wide branch coverage is 86.08%. The four modules this item named are in decent shape — `config/loader.py` 62/78 branches, `evaluator.py` 104/126, `ingest/core.py` 66/76, `validator.py` 77/86. The real holes are elsewhere: `contracts/docs_generator.py` at 14.3% of branches, `builder/utils/inspection.py` at 18.2%, `log.py` at 31.0%, `cli/init.py` at 40.9%. The item was written from assumption; the data disagrees. Also worth noting that `tools/check_coverage.py`'s per-file floor applies to a "core" set that excludes `config/loader.py`, `ingest/core.py` and `validator.py`. Reading `log.py`'s uncovered branches found a real defect — see below. |
| Remaining low-coverage modules | **Done, and one deliberately left low.** `contracts/docs_generator.py` 14.3% → 94.16% branches, `builder/utils/inspection.py` 18.2% → 91.78%, `builder/interactive.py` 44.2% → 61.5%. **`cli/init.py` stays at ~42% on purpose.** Its uncovered mass is two `questionary` prompt loops, and covering those means scripting an answer for every prompt in order — which asserts that the mock returns what the mock was told to return. The number would move and nothing would be safer. What was worth taking there was covered: the three handlers mapping a wizard ending early to an exit code (`_NoTerminal` and `EOFError` → 1, `KeyboardInterrupt` → 9, none leaving a partial file behind), and the no-`rich` fallback paths, which run where `rich` is absent and so are least likely to be noticed by the people developing. Teeth-checked by changing Ctrl-C's exit code. The same reasoning applies to `builder/interactive.py`: its startup block is held — cancel, decline, and a config that does not parse must not end the session, since someone opening the builder to *fix* a broken config is the likeliest person to have one — and its main menu loop is not. |
| Two JSON log formatters disagreed on every field name | **Done** — `lydite.log.JSONFormatter` emitted `logger`/`function`/`line` with a naive local timestamp; `observability.LyditeJsonFormatter`, which the CLI uses, emits `name`/`funcName`/`lineNo` with a UTC offset. So `LYDITE_LOG_FORMAT=json` produced a different shape depending on whether logging was configured by the library or the CLI, and a shipper parsing one got nothing from the other. Known to be an accident rather than a decision because `LyditeJsonFormatter`'s docstring documents fixing the naive-timestamp bug that the other copy still had — the fix reached one of the two. Found by reading `log.py`'s uncovered branches: its `format()` was executed by no test at all, while a neighbouring test checked that the json branch is *selected* by an enum. The wiring was verified; the thing wired was not. The duplicate is removed (reached from nothing outside its own module, never exported), the correlation-id contextvar moved to `observability/context.py` so the surviving formatter can read it without an import cycle — which also gives the CLI path correlation ids it never had — and a test now asserts both entry points name the same formatter. |
| Mutation testing (`mutmut`) to verify test quality | **Done** — configured in `pyproject.toml`, scoped to `redaction.py`, documented in CONTRIBUTING. It was worth more than coverage exactly as predicted: the first run scored **13 of 49** on a module whose lines were all covered, because the tests asserted the secret was *absent* and nothing else — a redactor returning a bare `[REDACTED]` for any input passed all 50 tests across the five files touching redaction, as did one that silently ignored caller-supplied patterns. Closing it found a real defect: an optional group that did not participate rendered the literal string `None` into redacted output. Now **45 of 47**, the two survivors verified equivalent rather than assumed. |
| Large-file handling (>1GB) | **Done** — the capability already existed and nothing held it in place. `docs/PERFORMANCE.md` promises operators that Parquet, CSV, JSONL, Arrow IPC and TSV benefit from predicate and projection pushdown, which is the whole answer to "can this read a file larger than memory", and that promise rests entirely on the loaders calling `pl.scan_*`. Swapping `scan_csv` for `read_csv` returns identical values for every metric, so the regression is invisible: demonstrated by making that swap — **584 metric tests passed** while a file larger than memory was being read in full. `test_large_file_loaders_stay_lazy.py` asserts on the query plan (`Csv SCAN [...]` versus `DF [...]`) rather than on peak memory, which would be slow, machine-dependent and would not say what broke. A third test ties the list to the sentence in `PERFORMANCE.md`, so the docs and the check cannot drift apart. |
| Concurrent execution scenarios | **Partly done** — `--parallel` is now swept against serial across every shipped example, and library reuse is tested across threads. |
| Coverage enforced in CI | **Done**, and better than asked: `diff-cover --fail-under=95` on changed lines rather than a global floor. |
| Edge cases: empty files, single row, all nulls | **Done** — six registry-driven property sweeps cover NaN, nulls, row order, degenerate columns, numeric dtypes and large offsets. |
| Metric edge cases (division by zero) | **Done.** |

### Correctness and consistency

Not from the old tracker. These are open questions found during the August 2026
audit and recorded here so they are not lost.

| Item | Detail |
|---|---|
| Three implementations answer "can this config run?" | `--validate-config` and `doctor -c` now share `collect_config_issues`, but `--plan` still uses `DryRunExecutor` and disagrees with both. |
| Exit 2 means two things | `DATA_ERROR` and an argparse usage error. Documented, and it misled this audit six separate times. |
| A missing column exits 3 or 1 | `contract verify` calls it a violation, a run calls it a config error. Both defensible, now documented. |
| `ConfigError` raised during task execution surfaces as exit 4 | With tracebacks, rather than exit 1. Reaching a clean exit 1 means reworking how the pipeline wraps task exceptions. |
| `evaluator.py` is at exactly 900 of 900 lines | The next line added to it fails the maintainability gate. |

### Release readiness

| Item | Status |
|---|---|
| Rename | Known, in hand. Blocks publication. |
| Publish `lydite-ml` and `lydite-llm` | Blocked on the rename. Documented as source-only until then. |
| Backward-compatibility cleanup for a clean first release | **Open.** Deprecated view-strategy names, v0.1 config support, deprecated metric aliases. Cheaper to remove before there are users than after. |
| `pre-commit install` in this checkout | **Open.** The hooks are configured and not installed, which is how formatting debt reached two commits. |

## Conventions

An item is **Done** only when something in the repository demonstrates it — a
test, a workflow step, a guard. "It looks right" is not a status.

When an item moves, the commit that moves it says which test or file proves it.
