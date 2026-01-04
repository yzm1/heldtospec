# Plan: Phase 10.3 - Split LLM/ML/Stats into Optional Packages

## Objective
Split heavy dependencies (scikit-learn, openai, etc.) into optional packages `quivra-ml` and `quivra-llm` to keep the core lightweight.

## Tasks

### 1. Create `quivra-ml` Package
- [ ] Create `packages/quivra-ml/pyproject.toml`
- [ ] Create `packages/quivra-ml/README.md`
- [ ] Move `src/metrics/ml/` to `packages/quivra-ml/src/quivra_ml/`
- [ ] Move `src/metrics/pearson_r.py` and `linreg_r2.py` to `packages/quivra-ml/src/quivra_ml/`
- [ ] Update imports in moved files.
- [ ] Create `packages/quivra-ml/src/quivra_ml/__init__.py` to expose metrics.

### 2. Create `quivra-llm` Package
- [ ] Create `packages/quivra-llm/pyproject.toml`
- [ ] Create `packages/quivra-llm/README.md`
- [ ] Move `src/metrics/llm/` to `packages/quivra-llm/src/quivra_llm/`
- [ ] Update imports.

### 3. Update Core `quivra`
- [ ] Update `pyproject.toml` to add optional dependencies `quivra[ml]` and `quivra[llm]`.
- [ ] Update `src/quivra/metric_loader.py` to try importing from optional packages if available.
- [ ] Ensure core tests pass without optional packages.

### 4. Testing
- [ ] Create tests for optional package loading.
- [ ] Verify installation of optional packages.

## Migration Guide
- Users using ML metrics need to install `quivra[ml]`.
- Users using LLM metrics need to install `quivra[llm]`.
