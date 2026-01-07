# Design: Auto-Sampling for Large Datasets

**Status**: Draft  
**Priority**: Should  
**Complexity**: Medium  
**Author**: Quivra Team  
**Created**: 2026-01-05  

---

## 1. Problem Statement

Quivra processes entire datasets even when sampling would suffice:

1. **Memory exhaustion** - 100GB datasets may not fit in memory
2. **Slow feedback** - Full dataset validation takes hours for quick checks
3. **Development friction** - Iterating on configs is slow with large data
4. **No quick mode** - Can't quickly validate a subset during development
5. **Resource waste** - Often 1% sample reveals same issues as 100%

## 2. Goals

- **G1**: Auto-detect large datasets and offer/apply sampling
- **G2**: Configurable sampling strategies (random, head, stratified)
- **G3**: Maintain statistical validity warnings for sampled results
- **G4**: Support explicit sample size configuration
- **G5**: Allow full-data mode with explicit opt-in

## 3. Non-Goals

- **NG1**: Complex statistical sampling (importance sampling, etc.)
- **NG2**: Streaming validation without loading data
- **NG3**: Approximate/probabilistic metrics

## 4. Technical Design

### 4.1 Sampling Strategies

| Strategy | Description | Use Case |
|----------|-------------|----------|
| `head` | First N rows | Quick preview, ordered data |
| `tail` | Last N rows | Recent data, time series |
| `random` | Random sample | General purpose, unbiased |
| `stratified` | Sample per group | Categorical balance |
| `auto` | Intelligent selection | Default mode |

### 4.2 Auto-Detection Thresholds

| Metric | Threshold | Action |
|--------|-----------|--------|
| Row count | > 10M rows | Suggest sampling |
| File size | > 1GB | Suggest sampling |
| Memory estimate | > 50% available | Force sampling |
| Column count × Rows | > 100M cells | Suggest sampling |

### 4.3 Configuration Schema

```yaml
# quivra.yaml
runtime:
  sampling:
    enabled: auto  # auto | true | false
    strategy: random  # head | tail | random | stratified | auto
    
    # Size limits
    max_rows: 1_000_000  # Max rows to process
    sample_fraction: 0.1  # Alternative: fraction of data
    
    # Auto-detection thresholds
    auto_threshold_rows: 10_000_000
    auto_threshold_gb: 1.0
    
    # Stratified sampling
    stratify_column: null  # Column to stratify by
    
    # Reproducibility
    seed: null  # Random seed for reproducibility

# Per-source overrides
sources:
  - name: large_table
    path: s3://bucket/huge.parquet
    sampling:
      strategy: head
      max_rows: 100_000
```

### 4.4 Core Components

#### 4.4.1 SamplingConfig

```python
# src/quivra/sampling.py

from dataclasses import dataclass
from enum import Enum
from typing import Optional
import polars as pl
import random

class SamplingStrategy(Enum):
    HEAD = "head"
    TAIL = "tail"
    RANDOM = "random"
    STRATIFIED = "stratified"
    AUTO = "auto"

@dataclass
class SamplingConfig:
    """Configuration for data sampling."""
    
    enabled: bool | str = "auto"  # True, False, or "auto"
    strategy: SamplingStrategy = SamplingStrategy.RANDOM
    max_rows: int = 1_000_000
    sample_fraction: Optional[float] = None
    auto_threshold_rows: int = 10_000_000
    auto_threshold_gb: float = 1.0
    stratify_column: Optional[str] = None
    seed: Optional[int] = None
    
    @classmethod
    def from_config(cls, config: dict) -> "SamplingConfig":
        sampling = config.get("runtime", {}).get("sampling", {})
        return cls(
            enabled=sampling.get("enabled", "auto"),
            strategy=SamplingStrategy(sampling.get("strategy", "random")),
            max_rows=sampling.get("max_rows", 1_000_000),
            sample_fraction=sampling.get("sample_fraction"),
            auto_threshold_rows=sampling.get("auto_threshold_rows", 10_000_000),
            auto_threshold_gb=sampling.get("auto_threshold_gb", 1.0),
            stratify_column=sampling.get("stratify_column"),
            seed=sampling.get("seed"),
        )
```

#### 4.4.2 DataSampler

```python
# src/quivra/sampling.py (continued)

@dataclass
class SamplingResult:
    """Result of sampling operation."""
    
    df: pl.LazyFrame
    original_rows: int
    sampled_rows: int
    strategy_used: SamplingStrategy
    was_sampled: bool
    
    @property
    def sample_ratio(self) -> float:
        return self.sampled_rows / self.original_rows if self.original_rows > 0 else 1.0


class DataSampler:
    """Applies sampling strategies to datasets."""
    
    def __init__(self, config: SamplingConfig):
        self.config = config
        if self.config.seed is not None:
            random.seed(self.config.seed)
    
    def should_sample(self, row_count: int, size_gb: float) -> bool:
        """Determine if sampling is needed."""
        if self.config.enabled is False:
            return False
        if self.config.enabled is True:
            return True
        # Auto mode
        return (
            row_count > self.config.auto_threshold_rows or
            size_gb > self.config.auto_threshold_gb
        )
    
    def calculate_sample_size(self, row_count: int) -> int:
        """Calculate number of rows to sample."""
        if self.config.sample_fraction:
            return int(row_count * self.config.sample_fraction)
        return min(self.config.max_rows, row_count)
    
    def sample(self, df: pl.LazyFrame, row_count: int, size_gb: float) -> SamplingResult:
        """Apply sampling strategy to dataframe."""
        
        if not self.should_sample(row_count, size_gb):
            return SamplingResult(
                df=df,
                original_rows=row_count,
                sampled_rows=row_count,
                strategy_used=SamplingStrategy.AUTO,
                was_sampled=False,
            )
        
        sample_size = self.calculate_sample_size(row_count)
        strategy = self._select_strategy()
        
        sampled_df = self._apply_strategy(df, strategy, sample_size, row_count)
        
        return SamplingResult(
            df=sampled_df,
            original_rows=row_count,
            sampled_rows=sample_size,
            strategy_used=strategy,
            was_sampled=True,
        )
    
    def _select_strategy(self) -> SamplingStrategy:
        """Select actual strategy (resolve 'auto')."""
        if self.config.strategy == SamplingStrategy.AUTO:
            # Auto selects random for general use
            if self.config.stratify_column:
                return SamplingStrategy.STRATIFIED
            return SamplingStrategy.RANDOM
        return self.config.strategy
    
    def _apply_strategy(
        self,
        df: pl.LazyFrame,
        strategy: SamplingStrategy,
        sample_size: int,
        row_count: int,
    ) -> pl.LazyFrame:
        """Apply the sampling strategy."""
        
        if strategy == SamplingStrategy.HEAD:
            return df.head(sample_size)
        
        elif strategy == SamplingStrategy.TAIL:
            return df.tail(sample_size)
        
        elif strategy == SamplingStrategy.RANDOM:
            fraction = sample_size / row_count
            return df.collect().sample(fraction=fraction, seed=self.config.seed).lazy()
        
        elif strategy == SamplingStrategy.STRATIFIED:
            if not self.config.stratify_column:
                raise ValueError("stratify_column required for stratified sampling")
            return self._stratified_sample(df, sample_size)
        
        else:
            raise ValueError(f"Unknown strategy: {strategy}")
    
    def _stratified_sample(self, df: pl.LazyFrame, sample_size: int) -> pl.LazyFrame:
        """Stratified sampling maintaining group proportions."""
        col = self.config.stratify_column
        collected = df.collect()
        
        # Calculate samples per group
        group_counts = collected.group_by(col).count()
        total = collected.height
        
        samples = []
        for row in group_counts.iter_rows(named=True):
            group_value = row[col]
            group_size = row["count"]
            group_sample_size = int((group_size / total) * sample_size)
            
            group_df = collected.filter(pl.col(col) == group_value)
            if group_sample_size > 0:
                samples.append(
                    group_df.sample(n=min(group_sample_size, group_size), seed=self.config.seed)
                )
        
        return pl.concat(samples).lazy() if samples else collected.head(0).lazy()
```

### 4.5 Integration with Validation

```python
# src/quivra/evaluator.py

from quivra.sampling import DataSampler, SamplingConfig

def evaluate_with_sampling(
    df: pl.LazyFrame,
    metrics: List[Metric],
    sampling_config: SamplingConfig,
) -> ValidationResult:
    """Evaluate metrics with optional sampling."""
    
    # Get row count (this may trigger partial scan)
    row_count = df.select(pl.count()).collect().item()
    size_gb = estimate_size_gb(df)  # Estimate from schema
    
    sampler = DataSampler(sampling_config)
    sample_result = sampler.sample(df, row_count, size_gb)
    
    if sample_result.was_sampled:
        log.info(
            f"Sampling applied: {sample_result.sampled_rows:,} of "
            f"{sample_result.original_rows:,} rows ({sample_result.sample_ratio:.1%}) "
            f"using {sample_result.strategy_used.value} strategy"
        )
    
    # Evaluate on sampled data
    results = evaluate_metrics(sample_result.df, metrics)
    
    # Attach sampling metadata to results
    return ValidationResult(
        metrics=results,
        sampling=SamplingMetadata(
            was_sampled=sample_result.was_sampled,
            original_rows=sample_result.original_rows,
            sampled_rows=sample_result.sampled_rows,
            strategy=sample_result.strategy_used.value,
        ),
    )
```

### 4.6 CLI Integration

```bash
# Auto sampling (default)
quivra run config.yaml

# Force full data (no sampling)
quivra run config.yaml --no-sample

# Explicit sample size
quivra run config.yaml --sample 100000

# Explicit sample fraction
quivra run config.yaml --sample-fraction 0.1

# Sample strategy
quivra run config.yaml --sample-strategy random
```

### 4.7 Result Warnings

When sampling is applied, results include warnings:

```yaml
validation_result:
  status: passed
  sampling:
    applied: true
    original_rows: 50_000_000
    sampled_rows: 1_000_000
    strategy: random
    ratio: 0.02
    warning: "Results based on 2% sample. Run with --no-sample for full validation."
```

### 4.8 Statistical Validity

For sampled results, metrics that depend on exact counts add confidence intervals:

```yaml
metrics:
  - name: null_fraction
    column: email
    result: 0.023
    sampled: true
    confidence_interval:
      lower: 0.021
      upper: 0.025
      level: 0.95
```

## 5. Implementation Plan

### Phase 1: Core Sampling Infrastructure (Must)
1. Create `src/quivra/sampling.py` with SamplingConfig
2. Implement DataSampler class
3. Implement head, tail, random strategies

### Phase 2: Auto-Detection (Should)
4. Implement row count estimation
5. Implement file size detection
6. Implement auto-sampling threshold logic

### Phase 3: Stratified Sampling (Should)
7. Implement stratified sampling strategy
8. Add stratify_column configuration

### Phase 4: CLI Integration (Must)
9. Add --sample, --sample-fraction flags
10. Add --no-sample flag
11. Add --sample-strategy flag

### Phase 5: Result Metadata (Should)
12. Add sampling metadata to results
13. Add confidence intervals for sampled metrics
14. Add sampling warnings

## 6. Testing Strategy

### Unit Tests
- Test each sampling strategy
- Test auto-detection thresholds
- Test sample size calculation
- Test stratified sampling balance

### Integration Tests
- Test with large mock datasets
- Test CLI flag combinations
- Test result metadata

### Statistical Tests
- Verify random sampling is unbiased
- Verify stratified maintains proportions
- Test reproducibility with seed

## 7. Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Sampled results miss rare issues | High | Warn users, suggest full validation |
| Random sampling is slow for huge datasets | Medium | Use streaming sample techniques |
| Stratified on high-cardinality column | Medium | Limit unique values, fallback to random |

## 8. Open Questions

1. Should we support reservoir sampling for truly streaming data?
2. Should sampling be per-source or global?
3. Should we auto-increase sample for failing metrics?

---

## Tasks

| ID | Task | Complexity | Priority |
|----|------|------------|----------|
| 17.8.1 | Create `src/quivra/sampling.py` with SamplingConfig | Medium | Must |
| 17.8.2 | Implement DataSampler class | Medium | Must |
| 17.8.3 | Implement head/tail sampling strategies | Low | Must |
| 17.8.4 | Implement random sampling strategy | Low | Must |
| 17.8.5 | Implement stratified sampling strategy | Medium | Should |
| 17.8.6 | Implement auto-detection for large datasets | Medium | Should |
| 17.8.7 | Add file size estimation | Low | Should |
| 17.8.8 | Add `--sample` and `--sample-fraction` CLI flags | Low | Must |
| 17.8.9 | Add `--no-sample` CLI flag | Low | Must |
| 17.8.10 | Add `--sample-strategy` CLI flag | Low | Should |
| 17.8.11 | Integrate sampling with evaluator | Medium | Must |
| 17.8.12 | Add sampling metadata to validation results | Low | Should |
| 17.8.13 | Add sampling warnings to output | Low | Should |
| 17.8.14 | Add reproducibility via seed configuration | Low | Should |
| 17.8.15 | Write unit tests for sampling strategies | Medium | Must |
| 17.8.16 | Document sampling configuration | Low | Should |
