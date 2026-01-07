# Design: Machine-Readable Validation Output

**Status**: Draft  
**Priority**: Should  
**Complexity**: Medium  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra validation output is primarily human-readable:

1. **Hard to parse** - Table output is difficult to parse programmatically
2. **CI/CD integration** - Build systems need machine-readable results
3. **No structured errors** - Error messages are plain text
4. **No exit code granularity** - Only 0/1 exit codes
5. **Integration difficulty** - Hard to build tooling on top of Quivra

## 2. Goals

- **G1**: JSON output format for programmatic consumption
- **G2**: YAML output format for config-like output
- **G3**: JUnit XML format for CI/CD integration
- **G4**: Structured error objects with codes
- **G5**: Consistent schema across output formats

## 3. Non-Goals

- **NG1**: HTML report generation (separate feature)
- **NG2**: Custom output templating
- **NG3**: Real-time streaming output

## 4. Technical Design

### 4.1 Output Formats

| Format | Use Case | CLI Flag |
|--------|----------|----------|
| Table (default) | Human reading | `--format table` |
| JSON | Programmatic parsing | `--format json` |
| YAML | Config-like output | `--format yaml` |
| JUnit XML | CI/CD integration | `--format junit` |
| SARIF | Security tools | `--format sarif` |

### 4.2 Output Schema (JSON)

```json
{
  "$schema": "https://quivra.dev/schemas/result-v1.json",
  "version": "1.0",
  "validation_id": "abc123-def456",
  "timestamp": "2026-01-05T10:30:00Z",
  "duration_seconds": 12.5,
  
  "summary": {
    "status": "failed",
    "total_metrics": 10,
    "passed": 8,
    "failed": 2,
    "skipped": 0,
    "error": 0
  },
  
  "sources": [
    {
      "name": "users",
      "path": "data/users.csv",
      "row_count": 50000,
      "column_count": 15,
      "load_time_seconds": 0.5
    }
  ],
  
  "metrics": [
    {
      "name": "row_count",
      "source": "users",
      "status": "passed",
      "expected": {"min": 1000},
      "actual": 50000,
      "message": null,
      "duration_ms": 10
    },
    {
      "name": "null_check",
      "source": "users",
      "column": "email",
      "status": "failed",
      "expected": {"max_null_fraction": 0.01},
      "actual": 0.05,
      "message": "Null fraction 0.05 exceeds threshold 0.01",
      "duration_ms": 25
    }
  ],
  
  "errors": [],
  
  "metadata": {
    "quivra_version": "0.2.0",
    "config_path": "config.yaml",
    "config_version": "1"
  }
}
```

### 4.3 Error Object Schema

```json
{
  "errors": [
    {
      "code": "E1001",
      "type": "ConfigValidationError",
      "message": "Unknown metric type 'foo'",
      "location": {
        "file": "config.yaml",
        "line": 15,
        "column": 5
      },
      "suggestion": "Did you mean 'row_count'?",
      "docs_url": "https://quivra.dev/docs/metrics"
    }
  ]
}
```

### 4.4 Error Codes

| Code Range | Category | Example |
|------------|----------|---------|
| E1xxx | Config errors | E1001: Unknown metric |
| E2xxx | Data errors | E2001: File not found |
| E3xxx | Connection errors | E3001: Database timeout |
| E4xxx | Metric errors | E4001: Invalid threshold |
| E5xxx | Runtime errors | E5001: Memory exceeded |

### 4.5 JUnit XML Format

```xml
<?xml version="1.0" encoding="UTF-8"?>
<testsuites name="Quivra Validation" tests="10" failures="2" time="12.5">
  <testsuite name="users" tests="5" failures="1" time="5.2">
    <testcase name="row_count" time="0.01">
    </testcase>
    <testcase name="null_check[email]" time="0.025">
      <failure message="Null fraction 0.05 exceeds threshold 0.01" type="ThresholdExceeded">
        Column: email
        Expected: max_null_fraction=0.01
        Actual: 0.05
      </failure>
    </testcase>
  </testsuite>
</testsuites>
```

### 4.6 Core Components

#### 4.6.1 OutputFormat Enum

```python
# src/quivra/output/formats.py

from enum import Enum

class OutputFormat(Enum):
    TABLE = "table"
    JSON = "json"
    YAML = "yaml"
    JUNIT = "junit"
    SARIF = "sarif"
```

#### 4.6.2 ValidationResult Model

```python
# src/quivra/output/models.py

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional, Any

@dataclass
class MetricResult:
    name: str
    source: str
    status: str  # passed, failed, skipped, error
    expected: dict
    actual: Any
    message: Optional[str] = None
    duration_ms: int = 0
    column: Optional[str] = None

@dataclass
class SourceInfo:
    name: str
    path: str
    row_count: int
    column_count: int
    load_time_seconds: float

@dataclass
class ErrorInfo:
    code: str
    type: str
    message: str
    location: Optional[dict] = None
    suggestion: Optional[str] = None

@dataclass
class ValidationResult:
    validation_id: str
    timestamp: datetime
    duration_seconds: float
    summary: dict
    sources: List[SourceInfo]
    metrics: List[MetricResult]
    errors: List[ErrorInfo] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
```

#### 4.6.3 Output Formatters

```python
# src/quivra/output/formatters.py

import json
from abc import ABC, abstractmethod
from typing import TextIO

class OutputFormatter(ABC):
    @abstractmethod
    def format(self, result: ValidationResult) -> str:
        pass
    
    @abstractmethod
    def write(self, result: ValidationResult, output: TextIO):
        pass

class JsonFormatter(OutputFormatter):
    def __init__(self, pretty: bool = True):
        self.pretty = pretty
    
    def format(self, result: ValidationResult) -> str:
        data = self._to_dict(result)
        if self.pretty:
            return json.dumps(data, indent=2, default=str)
        return json.dumps(data, default=str)
    
    def write(self, result: ValidationResult, output: TextIO):
        output.write(self.format(result))
    
    def _to_dict(self, result: ValidationResult) -> dict:
        return {
            "$schema": "https://quivra.dev/schemas/result-v1.json",
            "version": "1.0",
            "validation_id": result.validation_id,
            "timestamp": result.timestamp.isoformat(),
            "duration_seconds": result.duration_seconds,
            "summary": result.summary,
            "sources": [vars(s) for s in result.sources],
            "metrics": [vars(m) for m in result.metrics],
            "errors": [vars(e) for e in result.errors],
            "metadata": result.metadata,
        }

class JunitFormatter(OutputFormatter):
    def format(self, result: ValidationResult) -> str:
        # Generate JUnit XML
        lines = ['<?xml version="1.0" encoding="UTF-8"?>']
        lines.append(f'<testsuites name="Quivra Validation" tests="{result.summary["total_metrics"]}" '
                    f'failures="{result.summary["failed"]}" time="{result.duration_seconds}">')
        
        # Group by source
        by_source = {}
        for metric in result.metrics:
            by_source.setdefault(metric.source, []).append(metric)
        
        for source, metrics in by_source.items():
            failures = sum(1 for m in metrics if m.status == "failed")
            lines.append(f'  <testsuite name="{source}" tests="{len(metrics)}" failures="{failures}">')
            
            for metric in metrics:
                name = f"{metric.name}[{metric.column}]" if metric.column else metric.name
                lines.append(f'    <testcase name="{name}" time="{metric.duration_ms/1000:.3f}">')
                
                if metric.status == "failed":
                    lines.append(f'      <failure message="{metric.message}" type="ThresholdExceeded">')
                    lines.append(f'        Expected: {metric.expected}')
                    lines.append(f'        Actual: {metric.actual}')
                    lines.append('      </failure>')
                elif metric.status == "error":
                    lines.append(f'      <error message="{metric.message}"/>')
                
                lines.append('    </testcase>')
            
            lines.append('  </testsuite>')
        
        lines.append('</testsuites>')
        return '\n'.join(lines)
```

### 4.7 CLI Integration

```bash
# JSON output
quivra run config.yaml --format json

# JSON to file
quivra run config.yaml --format json --output results.json

# JUnit for CI
quivra run config.yaml --format junit --output junit-results.xml

# Compact JSON (no pretty print)
quivra run config.yaml --format json --compact
```

### 4.8 Exit Codes

| Code | Meaning |
|------|---------|
| 0 | All metrics passed |
| 1 | One or more metrics failed |
| 2 | Configuration error |
| 3 | Data loading error |
| 4 | Runtime error |
| 130 | Interrupted (SIGINT) |
| 143 | Terminated (SIGTERM) |

## 5. Implementation Plan

### Phase 1: JSON Output (Must)
1. Create `src/quivra/output/` package
2. Define ValidationResult model
3. Implement JsonFormatter

### Phase 2: CLI Integration (Must)
4. Add --format flag
5. Add --output flag for file output
6. Add --compact flag

### Phase 3: JUnit Output (Should)
7. Implement JunitFormatter
8. Test with CI systems

### Phase 4: Error Codes (Should)
9. Define error code taxonomy
10. Add structured errors
11. Add suggestions

### Phase 5: Additional Formats (Could)
12. Implement YAML formatter
13. Implement SARIF formatter

## 6. Testing Strategy

### Unit Tests
- Test each formatter
- Test error serialization
- Test schema compliance

### Integration Tests
- Parse JSON output programmatically
- Validate JUnit XML with CI tools
- Test with jq for JSON queries

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.13.1 | Create `src/quivra/output/` package structure | Low | Must |
| 17.13.2 | Define ValidationResult and MetricResult models | Medium | Must |
| 17.13.3 | Implement JsonFormatter | Medium | Must |
| 17.13.4 | Add --format flag to CLI | Low | Must |
| 17.13.5 | Add --output flag for file output | Low | Must |
| 17.13.6 | Add --compact flag for compact JSON | Low | Should |
| 17.13.7 | Implement JunitFormatter | Medium | Should |
| 17.13.8 | Implement YamlFormatter | Low | Should |
| 17.13.9 | Define error code taxonomy (E1xxx-E5xxx) | Low | Should |
| 17.13.10 | Add structured ErrorInfo objects | Medium | Should |
| 17.13.11 | Add suggestion field to errors | Low | Could |
| 17.13.12 | Implement SARIF formatter | Medium | Could |
| 17.13.13 | Publish JSON schema for output | Low | Should |
| 17.13.14 | Write unit tests for formatters | Medium | Must |
| 17.13.15 | Document output formats | Low | Should |
