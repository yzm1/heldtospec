# Design: Quiet Flag and Output Verbosity

**Status**: Draft  
**Priority**: Should  
**Complexity**: Low  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra lacks fine-grained control over output verbosity:

1. **No quiet mode** - CI/CD pipelines get flooded with output
2. **No silent mode** - Can't suppress all output for scripting
3. **No verbose mode** - Can't get extra debugging info when needed
4. **Inconsistent verbosity** - Different commands have different output levels
5. **No output to stderr** - Makes it hard to separate errors from info

## 2. Goals

- **G1**: Add `--quiet` flag to suppress informational output
- **G2**: Add `--verbose` flag for detailed debugging output
- **G3**: Add `--silent` flag to suppress all output except errors
- **G4**: Consistent verbosity behavior across all commands
- **G5**: Proper stdout/stderr separation

## 3. Non-Goals

- **NG1**: Structured logging configuration (separate feature)
- **NG2**: Log file configuration (separate feature)
- **NG3**: Custom log formats

## 4. Technical Design

### 4.1 Verbosity Levels

| Level | Flag | stdout | stderr | Use Case |
|-------|------|--------|--------|----------|
| Silent | `--silent` | Nothing | Errors only | Scripting |
| Quiet | `--quiet` | Pass/fail only | Warnings, errors | CI/CD |
| Normal | (default) | Progress, results | Warnings, errors | Interactive |
| Verbose | `--verbose` | Everything | Everything | Debugging |
| Debug | `--debug` | Everything + internals | Everything | Development |

### 4.2 Output Classification

| Output Type | Silent | Quiet | Normal | Verbose | Debug |
|-------------|--------|-------|--------|---------|-------|
| Pass/fail result | ✅ | ✅ | ✅ | ✅ | ✅ |
| Metric results | ❌ | ❌ | ✅ | ✅ | ✅ |
| Progress bars | ❌ | ❌ | ✅ | ✅ | ✅ |
| Info messages | ❌ | ❌ | ✅ | ✅ | ✅ |
| Warnings | ❌ | ✅ | ✅ | ✅ | ✅ |
| Errors | ✅ | ✅ | ✅ | ✅ | ✅ |
| Debug info | ❌ | ❌ | ❌ | ✅ | ✅ |
| Internal traces | ❌ | ❌ | ❌ | ❌ | ✅ |

### 4.3 CLI Flags

```bash
# Default: normal verbosity
quivra run config.yaml

# Quiet: minimal output for CI
quivra run config.yaml --quiet
quivra run config.yaml -q

# Silent: only errors and exit code
quivra run config.yaml --silent

# Verbose: extra detail
quivra run config.yaml --verbose
quivra run config.yaml -v

# Debug: maximum detail
quivra run config.yaml --debug
quivra run config.yaml -vv  # Alternative

# Combining with log level (deprecated, but supported)
quivra run config.yaml --log-level WARNING
```

### 4.4 Configuration Schema

```yaml
# quivra.yaml
runtime:
  output:
    verbosity: normal  # silent | quiet | normal | verbose | debug
    
    # Stream configuration
    stdout:
      - results
      - progress
    stderr:
      - warnings
      - errors
```

### 4.5 Core Components

#### 4.5.1 Verbosity Enum

```python
# src/quivra/output.py

from enum import IntEnum
import sys
from typing import TextIO

class Verbosity(IntEnum):
    """Output verbosity levels."""
    SILENT = 0
    QUIET = 1
    NORMAL = 2
    VERBOSE = 3
    DEBUG = 4
    
    @classmethod
    def from_flags(cls, quiet: bool, verbose: bool, silent: bool, debug: bool) -> "Verbosity":
        """Determine verbosity from CLI flags."""
        if silent:
            return cls.SILENT
        if debug:
            return cls.DEBUG
        if verbose:
            return cls.VERBOSE
        if quiet:
            return cls.QUIET
        return cls.NORMAL


class OutputManager:
    """Manages output based on verbosity level."""
    
    def __init__(
        self,
        verbosity: Verbosity = Verbosity.NORMAL,
        stdout: TextIO = sys.stdout,
        stderr: TextIO = sys.stderr,
    ):
        self.verbosity = verbosity
        self.stdout = stdout
        self.stderr = stderr
    
    def result(self, message: str):
        """Always output (pass/fail result)."""
        print(message, file=self.stdout)
    
    def info(self, message: str):
        """Output at normal verbosity and above."""
        if self.verbosity >= Verbosity.NORMAL:
            print(message, file=self.stdout)
    
    def detail(self, message: str):
        """Output at verbose verbosity and above."""
        if self.verbosity >= Verbosity.VERBOSE:
            print(message, file=self.stdout)
    
    def debug(self, message: str):
        """Output at debug verbosity only."""
        if self.verbosity >= Verbosity.DEBUG:
            print(f"[DEBUG] {message}", file=self.stderr)
    
    def warning(self, message: str):
        """Output warnings at quiet and above."""
        if self.verbosity >= Verbosity.QUIET:
            print(f"⚠️  {message}", file=self.stderr)
    
    def error(self, message: str):
        """Always output errors."""
        print(f"❌ {message}", file=self.stderr)
    
    def should_show_progress(self) -> bool:
        """Whether to show progress bars."""
        return self.verbosity >= Verbosity.NORMAL
```

#### 4.5.2 CLI Integration

```python
# src/quivra/cli/main.py

import typer
from quivra.output import Verbosity, OutputManager

app = typer.Typer()

@app.callback()
def main(
    ctx: typer.Context,
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Minimal output"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Detailed output"),
    silent: bool = typer.Option(False, "--silent", help="Errors only"),
    debug: bool = typer.Option(False, "--debug", help="Debug output"),
):
    """Quivra data validation CLI."""
    verbosity = Verbosity.from_flags(quiet, verbose, silent, debug)
    ctx.obj = {"output": OutputManager(verbosity)}


@app.command()
def run(ctx: typer.Context, config_path: Path):
    """Run validation."""
    output: OutputManager = ctx.obj["output"]
    
    output.info("Loading configuration...")
    output.debug(f"Config path: {config_path}")
    
    # ... validation logic ...
    
    if passed:
        output.result("✅ Validation passed")
    else:
        output.result("❌ Validation failed")
```

### 4.6 stdout/stderr Separation

| Stream | Content |
|--------|---------|
| stdout | Results, data output, progress bars |
| stderr | Warnings, errors, debug info |

This allows:
```bash
# Capture only results
quivra run config.yaml > results.json 2>/dev/null

# Capture only errors
quivra run config.yaml 2> errors.log

# Separate streams
quivra run config.yaml > results.json 2> errors.log
```

### 4.7 Integration with Logging

```python
# Map verbosity to logging level
VERBOSITY_TO_LOG_LEVEL = {
    Verbosity.SILENT: logging.ERROR,
    Verbosity.QUIET: logging.WARNING,
    Verbosity.NORMAL: logging.INFO,
    Verbosity.VERBOSE: logging.DEBUG,
    Verbosity.DEBUG: logging.DEBUG,  # Same as verbose for logging
}

def configure_logging_from_verbosity(verbosity: Verbosity):
    level = VERBOSITY_TO_LOG_LEVEL[verbosity]
    logging.basicConfig(level=level)
```

### 4.8 CI/CD Examples

```yaml
# GitHub Actions - quiet mode
- name: Run validation
  run: quivra run config.yaml --quiet
  
# GitLab CI - silent with exit code check
- script:
    - quivra run config.yaml --silent || exit 1

# Jenkins - verbose for debugging
- sh 'quivra run config.yaml --verbose'
```

## 5. Implementation Plan

### Phase 1: Core Verbosity Infrastructure (Must)
1. Create `src/quivra/output.py` with Verbosity enum
2. Implement OutputManager class
3. Add CLI flags (--quiet, --verbose, --silent, --debug)

### Phase 2: Command Integration (Must)
4. Integrate with `run` command
5. Integrate with `validate` command
6. Integrate with other commands

### Phase 3: Stream Separation (Should)
7. Route output to appropriate streams
8. Test stream capture
9. Document stream usage

### Phase 4: Configuration (Could)
10. Add `runtime.output.verbosity` config option
11. Support stream configuration

## 6. Testing Strategy

### Unit Tests
- Test Verbosity.from_flags() with all combinations
- Test OutputManager methods at each verbosity
- Test stream routing

### Integration Tests
- Test CLI with --quiet flag
- Test CLI with --verbose flag
- Capture stdout/stderr separately

### Manual Testing
- Run in CI environment
- Verify progress bars suppressed with --quiet
- Verify debug info visible with --debug

## 7. Backward Compatibility

The existing `--log-level` flag will be supported but deprecated:

```python
@app.callback()
def main(
    log_level: str = typer.Option(
        None,
        "--log-level",
        help="[DEPRECATED] Use --quiet or --verbose instead",
    ),
):
    if log_level:
        import warnings
        warnings.warn(
            "--log-level is deprecated, use --quiet or --verbose",
            DeprecationWarning,
        )
```

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.7.1 | Create `src/quivra/output.py` with Verbosity enum | Low | Must |
| 17.7.2 | Implement OutputManager class | Medium | Must |
| 17.7.3 | Add `--quiet` flag to CLI | Low | Must |
| 17.7.4 | Add `--verbose` flag to CLI | Low | Should |
| 17.7.5 | Add `--silent` flag to CLI | Low | Should |
| 17.7.6 | Add `--debug` flag to CLI | Low | Could |
| 17.7.7 | Integrate OutputManager with `run` command | Medium | Must |
| 17.7.8 | Integrate OutputManager with other commands | Low | Should |
| 17.7.9 | Route output to stdout/stderr appropriately | Low | Should |
| 17.7.10 | Integrate verbosity with progress indicators | Low | Should |
| 17.7.11 | Map verbosity to logging levels | Low | Should |
| 17.7.12 | Deprecate `--log-level` flag | Low | Should |
| 17.7.13 | Write unit tests for verbosity handling | Low | Must |
| 17.7.14 | Document verbosity flags | Low | Should |
