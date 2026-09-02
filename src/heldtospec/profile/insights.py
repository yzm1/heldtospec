from heldtospec.profile.models import ColumnProfile, TableProfile


def generate_insights(profile: TableProfile) -> None:
    # Table level insights
    if profile.row_count == 0:
        profile.warnings.append("Table is empty")
        return

    for col in profile.columns.values():
        _analyze_column(col)


def _analyze_column(col: ColumnProfile) -> None:
    # Null checks
    if col.null_pct > 50:
        col.warnings.append(f"High null percentage: {col.null_pct:.1f}%")
    elif col.null_pct > 5:
        col.warnings.append(f"Moderate null percentage: {col.null_pct:.1f}%")

    if col.null_pct == 100:
        col.warnings.append("Column is completely empty")

    non_null = col.total_count - col.null_count

    # Constant check
    if col.distinct_count is not None:
        # `distinct_count` is `series.n_unique()`, and polars counts null as one
        # of the distinct values. Comparing it to 1 therefore only ever caught
        # columns with no nulls at all: five 5s and ninety-five nulls scored
        # distinct=2 and went unflagged, though every value present in it is
        # identical - which is exactly what a profiler is for.
        distinct_non_null = col.distinct_count - (1 if col.null_count else 0)
        if distinct_non_null == 1 and non_null:
            col.warnings.append("Constant column (single value)")
        if (
            col.distinct_count == col.total_count
            and col.total_count > 0
            and col.null_count == 0
        ):
            col.warnings.append("Unique column (candidate key)")

    # Numeric checks
    if col.numeric_stats:
        stats = col.numeric_stats

        # Skew check (simple mean vs median)
        mean_median_gap = abs(stats.mean - stats.median)
        if stats.mean == 0:
            # A zero mean is not evidence of symmetry: one large negative
            # value can cancel a majority clustered above zero.  The old
            # division guard skipped that case entirely.
            highly_skewed = mean_median_gap > 0
        else:
            highly_skewed = mean_median_gap / abs(stats.mean) > 1.0
        if highly_skewed:
            col.warnings.append("Highly skewed distribution (mean vs median)")

        # Zeros
        # `zeros` is counted over the *non-null* series (see
        # `analyzers/numeric.py`, which works on `clean`), so dividing by
        # `total_count` mixed two populations. A column of ten zeros and ninety
        # nulls scored 10% and stayed silent, though every value it holds is
        # zero.
        zero_pct = (stats.zeros / non_null * 100) if non_null > 0 else 0
        if zero_pct > 50:
            col.warnings.append(f"High zero percentage: {zero_pct:.1f}%")
