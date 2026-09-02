# 1BRC Research: One Billion Row Challenge

## Overview

The [One Billion Row Challenge (1BRC)](https://github.com/gunnarmorling/1brc) is a performance benchmark originally designed for Java, created by Gunnar Morling in January 2024. The goal is to process a 1 billion row text file as fast as possible.

## Data Format

### File Structure

- **Format**: Plain text CSV (semicolon-delimited)
- **Line ending**: `\n` on all platforms
- **Encoding**: UTF-8
- **File size**: ~12-13 GB for 1 billion rows

### Row Format

```
<station_name>;<temperature>
```

Example rows:
```
Hamburg;12.0
Bulawayo;8.9
Palembang;38.8
St. John's;15.2
Cracow;12.6
```

### Column Specifications

| Field | Type | Constraints |
|-------|------|-------------|
| `station_name` | String | Non-null, 1-100 bytes UTF-8, no `;` or `\n` chars |
| `temperature` | Float | Non-null, -99.9 to 99.9, exactly 1 decimal place |

### Data Characteristics

- **Maximum unique stations**: 10,000
- **Default station set**: 413 distinct weather stations
- **Data distribution**: Random, no guaranteed distribution per station

## Task

Calculate min, mean, and max temperature per weather station, sorted alphabetically:

```
{Abha=-23.0/18.0/59.2, Abidjan=-16.2/26.0/67.3, ...}
```

## Performance Results (Reference)

### 8-Core Benchmark (Official)

Top results on AMD EPYC 7502P (32 cores, using 8):

| Rank | Time | Implementation | Notes |
|------|------|----------------|-------|
| 1 | 1.535s | Thomas Wuerthinger et al. | GraalVM native, Unsafe |
| 2 | 1.587s | Artsiom Korzun | GraalVM native, Unsafe |
| 3 | 1.608s | Jaromir Hamala | GraalVM native, Unsafe |
| ... | ... | ... | ... |
| Baseline | 4:49 | Gunnar Morling | Java Streams |

### 32-Core Benchmark (All Threads)

| Rank | Time | Notes |
|------|------|-------|
| 1 | 0.323s | GraalVM native |
| 2 | 0.326s | GraalVM native |
| 3 | 0.349s | GraalVM native |

## Key Optimization Techniques

From the top implementations:

1. **Memory-mapped files** - Avoid I/O overhead
2. **Parallel processing** - Chunk the file across cores
3. **Custom hash tables** - Avoid HashMap overhead
4. **SIMD operations** - Vectorized parsing
5. **GraalVM native** - AOT compilation
6. **Unsafe operations** - Direct memory access
7. **Fixed-point arithmetic** - Avoid floating-point parsing
8. **Custom string handling** - Avoid String object creation

## Relevance for HeldToSpec Benchmarking

### Test Scenarios for HeldToSpec

1. **Large file ingestion benchmark**
   - 1B rows CSV read time
   - Memory usage during load

2. **Basic aggregation metrics**
   - `column_min`, `column_max`, `column_mean`
   - Performance per column

3. **Group-by operations**
   - 413 groups (original) vs 10K groups
   - Aggregation over grouped data

4. **Null handling**
   - Original data has no nulls
   - Variant: inject nulls for completeness checks

### Proposed HeldToSpec Benchmark Dataset

To adapt for HeldToSpec testing:

```
station_name,temperature
Hamburg,12.0
Bulawayo,8.9
...
```

**Variants**:
- `1M_rows.csv` - Quick tests (~12 MB)
- `10M_rows.csv` - Medium tests (~120 MB)
- `100M_rows.csv` - Performance tests (~1.2 GB)
- `1B_rows.csv` - Full benchmark (~12 GB)

### Metrics to Benchmark

| Metric | Type | Expected Performance |
|--------|------|---------------------|
| `row_count` | Table | O(1) with Polars |
| `column_null_percentage` | Column | O(n) scan |
| `column_min` | Column | O(n) scan |
| `column_max` | Column | O(n) scan |
| `column_mean` | Column | O(n) scan |
| `column_uniqueness_percentage` | Column | O(n log n) or O(n) with hash |

### Data Generation

The 1BRC repository provides scripts:
- `create_measurements.sh` - Java generator (authoritative)
- `src/main/python/create_measurements.py` - Python alternative

For HeldToSpec, we can create a Python script using Polars:

```python
import polars as pl
import random

STATIONS = [...413 station names...]

def generate_1brc_data(n_rows: int, output_path: str):
    # Use Polars for efficient generation
    data = {
        "station_name": [random.choice(STATIONS) for _ in range(n_rows)],
        "temperature": [round(random.uniform(-99.9, 99.9), 1) for _ in range(n_rows)]
    }
    df = pl.DataFrame(data)
    df.write_csv(output_path)
```

## Implementation Plan

1. **Task 11.4.1** ✅ - Research complete
2. **Task 11.4.2** - Generate test data (Python script)
3. **Task 11.4.3** - Create benchmark suite (pytest-benchmark)
4. **Task 11.4.4** - Profile HeldToSpec on 1B dataset
5. **Task 11.4.5** - Document results in RESULTS_1B.md

## References

- [1BRC GitHub Repository](https://github.com/gunnarmorling/1brc)
- [1BRC Results Announcement](https://www.morling.dev/blog/1brc-results-are-in/)
- [1BRC Blog Posts & Analysis](https://github.com/gunnarmorling/1brc#1brc-on-the-web)
- [Polars Documentation](https://pola.rs/)
