# Plan: Logging Handlers & JSON Support (Task 21.3.x)

## Goal
Enable pluggable logging backends and structured JSON logging for Quivra. This allows integration with log aggregation systems (Splunk, ELK, Datadog) where JSON is preferred over unstructured text.

## Current State
- `src/quivra/log.py` configures `logging.basicConfig` on import.
- Uses `logging.StreamHandler` with a hardcoded text format.
- No support for structured logging.

## Design

### 1. Observability Package
Move logging configuration logic to a dedicated module `src/quivra/observability/`.

### 2. Formatter vs Handler
We will implement a **Formatter** approach for JSON.
- `TextFormatter`: The current format `%(levelname)-8s [%(name)s] %(message)s`.
- `JsonFormatter`: Outputs one JSON object per line. Fields: `timestamp`, `level`, `name`, `message`, plus any extra keys passed in `extra={} dict`.

### 3. Configuration Function
Implement `setup_logging(level: str, format: LogFormat)` in `src/quivra/observability/logging.py`.
This function will:
1.  Get the root `quivra` logger.
2.  Clear existing handlers.
3.  Create a `StreamHandler` (stderr).
4.  Attach the correct `Formatter` (Text or JSON).
5.  Set the level.

### 4. Integration Points
- **CLI**: `quivra --log-format=json ...`
- **Config**: `runtime: logging: format: json`

## Tasks

### 21.3.1: Design & Foundation
- Create `src/quivra/observability/`
- Create `src/quivra/observability/types.py` for `LogFormat` Enum.
- Create `src/quivra/observability/json_formatter.py`.

### 21.3.2: Implementation
- Implement `QuivraJsonFormatter`.
- Implement `setup_logging` in `src/quivra/observability/setup.py`.

### 21.3.3: CLI Support
- Add argument to `src/quivra/cli/parser.py`.
- Call `setup_logging` in `src/quivra/cli/main.py`.

### 21.3.4: Configuration Support
- Update `src/quivra/config/models.py`.

## Migration Strategy
- `src/quivra/log.py` will remain as the "getter" for loggers (`getLogger`).
- Its "on-import" configuration will be minimized to a "default fallback" if not configured yet, or delegated to `observability`.
