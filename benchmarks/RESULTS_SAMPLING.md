# Sampling Performance Benchmark Results

**Date**: 2026-01-12  
**Environment**: Dev Container (Debian GNU/Linux 13)  
**Dataset**: 10 million rows (Parquet format)  
**Sample Size**: 100,000 rows (1% sampling)  
**Metric**: Simple row_count on table scope

## Results Summary

| Strategy | Avg Duration (s) | Speedup vs No Sampling | Peak Memory (MB) | Memory Reduction |
|----------|------------------|------------------------|------------------|------------------|
| **No Sampling** | 0.63 | 1.0x (baseline) | 0.20 | 1.0x (baseline) |
| **Head Sampling** | 0.09 | **7.0x faster** | 0.01 | 20.0x less |
| **Random Sampling** | 1.68 | 0.4x slower | 0.02 | 10.0x less |

## Detailed Results

### Run 1
```
No Sampling:             0.4621s, 0.20MB
Head Sampling:           0.0672s, 0.01MB (6.9x faster)
Random Sampling:         1.3020s, 0.02MB (2.8x slower)
```

### Run 2
```
No Sampling:             0.5488s, 0.20MB
Head Sampling:           0.0738s, 0.01MB (7.4x faster)
Random Sampling:         1.3959s, 0.02MB (2.5x slower)
```

### Run 3
```
No Sampling:             0.8768s, 0.20MB
Head Sampling:           0.1216s, 0.01MB (7.2x faster)
Random Sampling:         2.3505s, 0.02MB (2.7x slower)
```

## Analysis

### Head Sampling Performance
- **Best for**: Development, data profiling, quick validation checks
- **Speed**: ~7x faster than full scan
- **Memory**: 20x reduction in memory usage
- **Trade-off**: Only samples first N rows, may miss patterns in later data

### Random Sampling Performance
- **Surprising Finding**: Random sampling is **slower** than no sampling at all
- **Reason**: Polars `LazyFrame.sample()` requires materializing the DataFrame to compute random indices
- **Memory**: Still achieves 10x memory reduction
- **Trade-off**: Better statistical representation but higher computational cost

### No Sampling (Baseline)
- **Use case**: Production validation where all data must be checked
- **Speed**: Moderate (~0.6s for 10M rows)
- **Memory**: Highest usage but still efficient with Polars lazy evaluation

## Recommendations

### When to Use Head Sampling
- ✅ Development and testing
- ✅ Quick data profiling
- ✅ Schema inference
- ✅ Rapid iteration on validation rules
- ❌ Production validation (unless data is uniformly distributed)

### When to Use Random Sampling
- ✅ Statistical validation where representative sample needed
- ✅ When memory is constrained and computational time is acceptable
- ❌ Performance-critical paths
- ❌ When data can be processed with streaming/lazy evaluation

### When to Skip Sampling
- ✅ Production validation (ensure all data checked)
- ✅ When full scan is already fast enough (<1s)
- ✅ When Polars lazy optimization is sufficient
- ❌ Large datasets where even lazy evaluation struggles

## Future Optimizations

1. **Lazy Random Sampling**: Investigate if Polars can support true lazy random sampling without materializing
2. **Stratified Sampling**: Add support for stratified sampling by key columns
3. **Reservoir Sampling**: Implement for streaming datasets
4. **Adaptive Sampling**: Auto-adjust sample size based on data distribution

## Benchmark Script

See `benchmarks/bench_sampling.py` for the complete benchmark implementation.

## Related Documentation

- [CONFIG_REFERENCE.md](../docs/CONFIG_REFERENCE.md) - Sampling configuration
- [PERFORMANCE.md](../docs/PERFORMANCE.md) - Performance tuning guide
