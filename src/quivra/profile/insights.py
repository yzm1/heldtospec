from quivra.profile.models import ColumnProfile, TableProfile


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

    # Constant check
    if col.distinct_count is not None:
        if col.distinct_count == 1 and col.null_count < col.total_count:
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
        if stats.mean != 0:
            skew = abs(stats.mean - stats.median) / abs(stats.mean)
            if skew > 1.0:
                col.warnings.append("Highly skewed distribution (mean vs median)")

        # Zeros
        zero_pct = (stats.zeros / col.total_count * 100) if col.total_count > 0 else 0
        if zero_pct > 50:
            col.warnings.append(f"High zero percentage: {zero_pct:.1f}%")
