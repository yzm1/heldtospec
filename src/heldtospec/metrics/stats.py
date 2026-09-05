import math

import numpy as np
import polars as pl

from heldtospec.capabilities import MetricInputMode
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register


@register
class ZeroVarianceCheck:
    """Checks if a column has zero variance (i.e., all values are the same).

    Returns 1.0 if variance is zero (only 1 unique value), 0.0 otherwise, so
    **1.0 is the bad outcome** and the rule is ``max: 0``. Its neighbours
    `percentile_bounds` and `correlation_bounds` use the same 0/1 scale to mean
    the opposite - see the table on `outlier_count`.

    Ignores nulls. An empty or all-null column has no unique value at all and
    returns 0.0, which reads as "has variance"; that is the literal reading of
    "only one value" and is deliberate, but it means this metric alone will not
    catch an empty column. `row_count` or `data_exists_in_slice` will.
    """

    name = "zero_variance_check"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=0.0)

        col_name = col_names[0]

        # Calculate n_unique ignoring nulls
        # n_unique() in Polars includes nulls, so we drop them first
        n_unique = df.select(pl.col(col_name).drop_nulls().n_unique()).collect().item()

        # If n_unique is 1, variance is 0.
        # If n_unique is 0 (empty or all nulls), it's also "no variation", but strictly speaking not "one value".
        # However, for a "zero variance check", usually we care about columns that don't provide information.
        # Empty/all-null columns also don't provide information.
        # But let's stick to "only one value" as per description.

        is_zero_var = 1.0 if n_unique == 1 else 0.0
        return MetricResult(value=is_zero_var)


# 1.5 for IQR and 3.0 for Z-score are the values the parameter description has
# always named; a single shared default of 1.5 applied the IQR number as a
# Z-score cutoff.
DEFAULT_OUTLIER_THRESHOLDS = {"iqr": 1.5, "zscore": 3.0}


@register(
    description="Count outliers using IQR or Z-score method",
    parameters={
        "method": {
            "type": str,
            "required": False,
            "default": "iqr",
            "description": "Method to use: 'iqr' or 'zscore'",
        },
        "threshold": {
            "type": float,
            "required": False,
            "default": None,
            "description": (
                "Threshold multiplier. Left unset it follows the method: 1.5 "
                "for IQR, 3.0 for Z-score. A single shared default of 1.5 "
                "applied 1.5 standard deviations as a Z-score cutoff, which "
                "flags about 14% of a normal distribution."
            ),
        },
    },
)
def outlier_count(
    df: pl.LazyFrame, method: str = "iqr", threshold: float | None = None
) -> MetricResult:
    """Count outliers in a numeric column. Lower is better, so the rule is ``max:``.

    Args:
        df: LazyFrame with one numeric column.
        method: 'iqr' (Interquartile Range) or 'zscore' (Standard Score).
        threshold: Multiplier for the method. Unset, it follows the method -
                   1.5 for IQR, 3.0 for Z-score, the values the parameter
                   description has always named.
                   For IQR: outliers are < Q1 - threshold*IQR or > Q3 + threshold*IQR.
                   For Z-score: outliers are |z| > threshold.

    Returns:
        Count of outlier rows. ``details['threshold_used']`` records which
        multiplier was applied.

    One default of 1.5 was shared by both methods, so selecting Z-score and
    not overriding it applied a cutoff of 1.5 standard deviations::

        1000 samples from a standard normal
          method='zscore', default       -> 140 outliers
          method='zscore', threshold=3.0 ->   1 outlier

    14% of a normal distribution reported as outliers, from a number that
    looks deliberate. `test_outlier_count_zscore` in the suite carried the
    comment "Default Z-score 3.0 is too high for this small sample" - its
    author believed the default already was 3.0.

    Directions in this module are not uniform, so state the rule explicitly
    when thresholding:

    ======================  =========================  ==============  ======
    metric                  value                      1.0 means       rule
    ======================  =========================  ==============  ======
    zero_variance_check     1.0 / 0.0                  BAD (no info)   max:
    percentile_bounds       1.0 / 0.0                  GOOD (in range) min:
    correlation_bounds      1.0 / 0.0                  GOOD (in range) min:
    outlier_count           count of outlier rows      -               max:
    column_entropy          nats, or 0-1 normalised    -               min:
    column_skewness         Fisher skewness            -               (two-sided)
    column_kurtosis         excess kurtosis            -               (two-sided)
    ======================  =========================  ==============  ======

    `zero_variance_check` and the two `*_bounds` metrics all return 1.0 or 0.0
    and mean the opposite things by it.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=0)

    col_name = col_names[0]
    if not schema[col_name].is_numeric():
        return MetricResult(value=None, error=f"Column {col_name} is not numeric")

    if method not in DEFAULT_OUTLIER_THRESHOLDS:
        return MetricResult(value=None, error=f"Unknown method: {method}")
    if threshold is None:
        threshold = DEFAULT_OUTLIER_THRESHOLDS[method]

    try:
        if method == "iqr":
            # Calculate Q1, Q3
            # Note: quantile in lazy frame is an aggregation.
            stats = df.select(
                [
                    pl.col(col_name).quantile(0.25).alias("q1"),
                    pl.col(col_name).quantile(0.75).alias("q3"),
                ]
            ).collect()

            q1 = stats.item(0, "q1")
            q3 = stats.item(0, "q3")

            if q1 is None or q3 is None:
                return MetricResult(value=0)  # Not enough data

            iqr = q3 - q1
            lower_bound = q1 - (threshold * iqr)
            upper_bound = q3 + (threshold * iqr)

            outlier_count = (
                df.filter(
                    (pl.col(col_name) < lower_bound) | (pl.col(col_name) > upper_bound)
                )
                .collect()
                .height
            )
            return MetricResult(
                value=outlier_count,
                details={
                    "q1": q1,
                    "q3": q3,
                    "iqr": iqr,
                    "method": method,
                    "threshold_used": threshold,
                },
            )

        elif method == "zscore":
            # Calculate mean and std
            stats = df.select(
                [
                    pl.col(col_name).mean().alias("mean"),
                    pl.col(col_name).std().alias("std"),
                ]
            ).collect()

            mean = stats.item(0, "mean")
            std = stats.item(0, "std")

            if mean is None or std is None or std == 0:
                return MetricResult(value=0)

            if not math.isfinite(mean) or not math.isfinite(std):
                # Every comparison against a NaN limit is False, and none
                # exceeds an infinite one -- so a column carrying either made
                # this return 0. Not a NaN value, not an error: a clean-looking
                # zero, on the dirtiest data.
                #
                #   [10.0] * 30 + [1000.0, 2000.0]            -> 2 outliers
                #   the same column with one NaN appended     -> 0 outliers
                #
                # Three ways in. A NaN makes both statistics NaN; an infinity
                # makes the mean infinite and the deviation NaN; and two values
                # at opposite ends of the float range leave the mean *finite*
                # and only the deviation infinite. That last one is why this
                # reads `isfinite` on both, joined by `or`: it is the only
                # column of the three where one half of the condition is false,
                # and the only one an `isnan` check would miss entirely.
                #
                # This is the same family as `column_skewness` and
                # `column_kurtosis` further down, which already refuse to
                # report a NaN, and it answers the same way they do. The IQR
                # method is unaffected: it compares against quantiles, which
                # polars leaves finite.
                return MetricResult(
                    value=None,
                    error=(
                        f"Column {col_name} has a non-finite mean or standard "
                        f"deviation ({mean}, {std}), so no value can be "
                        f"compared against them. Filter or fill NaN and "
                        f"infinite values before counting Z-score outliers, "
                        f"or use method='iqr'."
                    ),
                )

            # |(x - mean) / std| > threshold
            # => |x - mean| > threshold * std

            limit = threshold * std
            outlier_count = (
                df.filter((pl.col(col_name) - mean).abs() > limit)
                .select(pl.len())
                .collect()
                .item()
            )
            return MetricResult(
                value=outlier_count,
                details={
                    "mean": mean,
                    "std": std,
                    "method": method,
                    "threshold_used": threshold,
                },
            )

        else:
            return MetricResult(value=None, error=f"Unknown method: {method}")

    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Check if a percentile value falls within a specified range",
    parameters={
        "percentile": {
            "type": float,
            "required": True,
            "description": "Percentile to check (0.0-1.0 or 0-100 depending on impl, let's use 0.0-1.0)",
        },
        "min_value": {
            "type": float,
            "required": False,
            "default": None,
            "description": "Minimum allowed value for the percentile",
        },
        "max_value": {
            "type": float,
            "required": False,
            "default": None,
            "description": "Maximum allowed value for the percentile",
        },
    },
)
def percentile_bounds(
    df: pl.LazyFrame,
    percentile: float,
    min_value: float | None = None,
    max_value: float | None = None,
) -> MetricResult:
    """Check if a percentile value is within bounds.

    Returns 1.0 if within bounds, 0.0 if outside, so **1.0 is the good
    outcome** and the rule is ``min: 1.0`` - the opposite of
    `zero_variance_check` in this same module, which uses the same scale for
    the reverse meaning. See the table on `outlier_count`.

    `min_value` and `max_value` decide the verdict but do not themselves fail
    the run: the verdict is the value, so a threshold rule is what turns it
    into a gate. Without one, an out-of-bounds percentile reports 0.0 and the
    run exits 0.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns")

    col_name = col_names[0]
    if not schema[col_name].is_numeric():
        return MetricResult(value=None, error=f"Column {col_name} is not numeric")

    try:
        # Polars quantile takes 0.0-1.0
        if percentile > 1.0:
            # Assume user meant 95 -> 0.95? Or just error?
            # Let's be strict or normalize?
            # Standard is 0-1 usually for quantile functions.
            if percentile <= 100.0:
                percentile = percentile / 100.0
            else:
                return MetricResult(
                    value=None, error="Percentile must be between 0 and 100"
                )

        val = df.select(pl.col(col_name).quantile(percentile)).collect().item()

        if val is None:
            return MetricResult(
                value=None, error="Could not calculate percentile (empty data?)"
            )

        valid = True
        if min_value is not None and val < min_value:
            valid = False
        if max_value is not None and val > max_value:
            valid = False

        return MetricResult(value=1.0 if valid else 0.0, details={"actual_value": val})

    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Check correlation between two columns",
    input_mode=MetricInputMode.SLICE,
    parameters={
        "min_correlation": {
            "type": float,
            "required": False,
            "default": None,
            "description": "Minimum allowed correlation (-1.0 to 1.0)",
        },
        "max_correlation": {
            "type": float,
            "required": False,
            "default": None,
            "description": "Maximum allowed correlation (-1.0 to 1.0)",
        },
        "method": {
            "type": str,
            "required": False,
            "default": "pearson",
            "description": "Correlation method (currently only 'pearson' supported)",
        },
    },
)
def correlation_bounds(
    df: pl.LazyFrame,
    min_correlation: float | None = None,
    max_correlation: float | None = None,
    method: str = "pearson",
) -> MetricResult:
    """Check correlation between two columns.

    Returns 1.0 if within bounds, 0.0 if outside, so **1.0 is the good
    outcome** and the rule is ``min: 1.0``. See the table on `outlier_count`;
    `zero_variance_check` uses the same scale the other way round.

    `min_correlation` and `max_correlation` decide the verdict but do not
    themselves fail the run - a threshold rule is what turns it into a gate.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if len(col_names) < 2:
        return MetricResult(value=None, error="Need 2 columns for correlation")

    col_a = col_names[0]
    col_b = col_names[1]

    if not (schema[col_a].is_numeric() and schema[col_b].is_numeric()):
        return MetricResult(value=None, error="Columns must be numeric")

    try:
        # Polars corr is pearson by default
        corr_val = df.select(pl.corr(col_a, col_b)).collect().item()

        if corr_val is None:
            # Can happen if variance is 0
            return MetricResult(
                value=None, error="Could not calculate correlation (zero variance?)"
            )

        valid = True
        if min_correlation is not None and corr_val < min_correlation:
            valid = False
        if max_correlation is not None and corr_val > max_correlation:
            valid = False

        return MetricResult(
            value=1.0 if valid else 0.0, details={"correlation": corr_val}
        )

    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Calculate Shannon entropy of a column's value distribution",
    parameters={
        "normalize": {
            "type": bool,
            "required": False,
            "default": False,
            "description": "If True, normalize to [0,1] by dividing by log(n_unique)",
        },
    },
)
def column_entropy(
    df: pl.LazyFrame,
    normalize: bool = False,
) -> MetricResult:
    """Calculate Shannon entropy of a column's value distribution.

    Higher entropy indicates more uniform distribution (more information).
    Lower entropy indicates more concentrated values (less diversity).

    Args:
        df: LazyFrame with one column.
        normalize: If True, normalize entropy to [0, 1] range.

    Returns:
        Entropy value (in nats if normalize=False, [0,1] if normalize=True).
    """
    import math

    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns")

    col_name = col_names[0]

    try:
        # Count value occurrences
        counts = (
            df.select(pl.col(col_name).drop_nulls())
            .group_by(col_name)
            .agg(pl.len().alias("count"))
            .collect()
        )

        if counts.is_empty():
            return MetricResult(value=0.0, details={"n_unique": 0})

        total = counts["count"].sum()
        if total == 0:
            return MetricResult(value=0.0, details={"n_unique": 0})

        # Calculate probabilities and entropy: -sum(p * log(p))
        probabilities = counts["count"] / total
        entropy = 0.0
        for p in probabilities:
            if p > 0:
                entropy -= p * math.log(p)

        n_unique = len(counts)

        if normalize and n_unique > 1:
            max_entropy = math.log(n_unique)
            entropy = entropy / max_entropy if max_entropy > 0 else 0.0

        return MetricResult(
            value=round(entropy, 6),
            details={"n_unique": n_unique, "total_count": total},
        )

    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Calculate skewness (asymmetry) of a numeric column's distribution",
)
def column_skewness(df: pl.LazyFrame) -> MetricResult:
    """Calculate skewness of a numeric column.

    Skewness measures the asymmetry of a distribution:
    - Positive skew: tail extends to the right (mean > median)
    - Negative skew: tail extends to the left (mean < median)
    - Zero skew: symmetric distribution

    Returns:
        Skewness value using Fisher's definition.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns")

    col_name = col_names[0]
    if not schema[col_name].is_numeric():
        return MetricResult(value=None, error=f"Column {col_name} is not numeric")

    try:
        # Polars has native skew() function
        skewness = df.select(pl.col(col_name).skew()).collect().item()

        # Polars answers `None` for an empty or all-null column, but **NaN**
        # when the input has no variance to be asymmetric about - a single
        # value, or a constant column. Skewness is undefined in both cases, and
        # a constant column is ordinary real data rather than an edge case.
        #
        # NaN must not be returned as a value: every threshold comparison
        # against it is False, so `column_skewness: {max: 2}` passed silently on
        # every constant column. That is finding 399's family, and the `None`
        # branch below was already written for exactly this situation - it just
        # did not recognise the shape polars actually returns.
        if skewness is None or math.isnan(skewness):
            return MetricResult(
                value=None, error="Could not calculate skewness (insufficient data?)"
            )

        return MetricResult(value=round(skewness, 6))

    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Calculate kurtosis (tail heaviness) of a numeric column's distribution",
    parameters={
        "excess": {
            "type": bool,
            "required": False,
            "default": True,
            "description": "If True, return excess kurtosis (Fisher's, normal=0). If False, return Pearson's kurtosis (normal=3).",
        },
    },
)
def column_kurtosis(df: pl.LazyFrame, excess: bool = True) -> MetricResult:
    """Calculate kurtosis of a numeric column.

    Kurtosis measures the 'tailedness' of a distribution:
    - Positive (excess) kurtosis: heavier tails than normal (leptokurtic)
    - Negative (excess) kurtosis: lighter tails than normal (platykurtic)
    - Zero excess kurtosis: similar to normal distribution

    Args:
        df: LazyFrame with one numeric column.
        excess: If True, return excess kurtosis (normal=0). Default True.

    Returns:
        Kurtosis value.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns")

    col_name = col_names[0]
    if not schema[col_name].is_numeric():
        return MetricResult(value=None, error=f"Column {col_name} is not numeric")

    try:
        # Polars has native kurtosis() function - returns excess kurtosis by default
        # fisher parameter: True = excess kurtosis (normal=0), False = Pearson's (normal=3)
        kurtosis = df.select(pl.col(col_name).kurtosis(fisher=excess)).collect().item()

        # Same as `column_skewness` above: polars returns NaN, not None, when
        # the column has no variance. Returning that as a value makes every
        # threshold on kurtosis pass silently.
        if kurtosis is None or math.isnan(kurtosis):
            return MetricResult(
                value=None, error="Could not calculate kurtosis (insufficient data?)"
            )

        return MetricResult(value=round(kurtosis, 6), details={"excess": excess})

    except Exception as e:
        return MetricResult(value=None, error=str(e))


@register(
    description="Calculate Population Stability Index (PSI) between two columns. Measures drift.",
    input_mode=MetricInputMode.SLICE,
    parameters={
        "actual": {
            "type": str,
            "required": True,
            "description": "Column name for actual/current distribution",
        },
        "expected": {
            "type": str,
            "required": True,
            "description": "Column name for expected/reference distribution",
        },
        "buckets": {
            "type": int,
            "required": False,
            "default": 10,
            "description": "Number of buckets for binning",
        },
    },
)
class PopulationStabilityIndex:
    """Population Stability Index between two columns of one frame.

    Measures how far an actual distribution has moved from an expected one.
    0.0 means identical; the scale is **unbounded above**, so lower is better
    and the rule is ``max:``. The conventional bands:

    ==============  ====================
    PSI             reading
    ==============  ====================
    < 0.1           no significant shift
    0.1 - 0.25      moderate shift
    > 0.25          significant shift
    ==============  ====================

    Both columns must be of the same kind - both numeric or both not. A
    numeric column against a string one used to fall through to the
    categorical branch and compare their values as opaque keys, which returns
    a large number for any such pair; it is an error now.

    Compare `ks_test` in this module, which answers the same question on a
    bounded 0-1 scale and needs SciPy.
    """

    name = "population_stability_index"

    def __call__(
        self,
        df: pl.LazyFrame,
        actual: str,
        expected: str,
        buckets: int = 10,
    ) -> MetricResult:
        try:
            schema = df.collect_schema()
            if actual not in schema.names() or expected not in schema.names():
                # Allow missing cols? No, critical error.
                return MetricResult(
                    value=None, error=f"Columns {actual} or {expected} not found"
                )

            data = df.select([pl.col(actual), pl.col(expected)]).collect()
            act_series = data[actual].drop_nulls()
            exp_series = data[expected].drop_nulls()

            if len(act_series) == 0 or len(exp_series) == 0:
                return MetricResult(value=None, error="One or both series are empty")

            # One numeric column against one string column fell through to the
            # categorical branch and compared their *values* as opaque keys.
            # Every key belonged to exactly one side, so PSI ran away:
            #
            #   actual=[1.0, 2.0, 3.0, 4.0]  expected=["a", "b", "c", "d"]
            #   -> 15.64, no error, is_numeric False
            #
            # a large, confident drift number from a comparison that means
            # nothing.
            if act_series.dtype.is_numeric() != exp_series.dtype.is_numeric():
                return MetricResult(
                    value=None,
                    error=(
                        f"Cannot compare distributions of different kinds: "
                        f"'{actual}' is {act_series.dtype} and '{expected}' is "
                        f"{exp_series.dtype}."
                    ),
                )

            epsilon = 1e-4
            psi_value = 0.0

            # Numeric Check
            is_numeric = act_series.dtype.is_numeric() and exp_series.dtype.is_numeric()

            if is_numeric:
                exp_array = exp_series.to_numpy()
                act_array = act_series.to_numpy()

                # Robust binning
                if len(np.unique(exp_array)) < buckets:
                    # Low cardinality: treat as categorical
                    is_numeric = False
                else:
                    try:
                        # Bins based on EXPECTED
                        quantiles = np.linspace(0, 100, buckets + 1)
                        bins = np.percentile(exp_array, quantiles)
                        bins = np.unique(bins)
                        bins[0] = -np.inf
                        bins[-1] = np.inf

                        expected_counts, _ = np.histogram(exp_array, bins=bins)
                        actual_counts, _ = np.histogram(act_array, bins=bins)

                        expected_pct = expected_counts / len(exp_array)
                        actual_pct = actual_counts / len(act_array)

                        expected_pct = np.clip(expected_pct, epsilon, 1.0)
                        actual_pct = np.clip(actual_pct, epsilon, 1.0)

                        psi_values = (actual_pct - expected_pct) * np.log(
                            actual_pct / expected_pct
                        )
                        psi_value = np.sum(psi_values)

                    except Exception as ex:
                        return MetricResult(
                            value=None, error=f"PSI numeric failed: {ex}"
                        )

            if not is_numeric:
                exp_vc = exp_series.value_counts()
                act_vc = act_series.value_counts()

                # Handle Polars value_counts returning a DataFrame.
                # Value and count columns come from the same DataFrame, so they
                # are always the same length; strict=True documents that.
                exp_map = dict(
                    zip(
                        exp_vc[exp_series.name].to_list(),
                        exp_vc["count"].to_list(),
                        strict=True,
                    )
                )
                act_map = dict(
                    zip(
                        act_vc[act_series.name].to_list(),
                        act_vc["count"].to_list(),
                        strict=True,
                    )
                )

                all_keys = set(exp_map.keys()) | set(act_map.keys())
                total_exp = len(exp_series)
                total_act = len(act_series)

                psi_sum = 0.0
                for key in all_keys:
                    c_exp = exp_map.get(key, 0)
                    c_act = act_map.get(key, 0)

                    pct_exp = max(c_exp / total_exp, epsilon)
                    pct_act = max(c_act / total_act, epsilon)

                    psi_sum += (pct_act - pct_exp) * np.log(pct_act / pct_exp)

                psi_value = psi_sum

            return MetricResult(
                value=float(psi_value), details={"is_numeric": is_numeric}
            )

        except Exception as e:
            return MetricResult(value=None, error=str(e))


@register(
    description="Calculate Kolmogorov-Smirnov (KS) statistic between two columns. Measures distance between CDFs.",
    input_mode=MetricInputMode.SLICE,
    parameters={
        "actual": {"type": str, "required": True, "description": "Actual column"},
        "expected": {"type": str, "required": True, "description": "Reference column"},
    },
)
class KSTest:
    """Kolmogorov-Smirnov two-sample statistic between two columns of one frame.

    The maximum distance between the two CDFs, from 0.0 to 1.0. 0.0 means the
    distributions are identical, so lower is better and the rule is ``max:``.
    `details['p_value']` carries the significance.

    **Requires SciPy**, which is the `heldtospec[stats]` extra. Without it the
    metric returns an error naming the install command - it used to say only
    "KS Test requires scipy", and scipy appeared in no dependency list at all,
    so the metric was advertised and unusable in every default install.

    Compare `population_stability_index` in this module, which answers the
    same question - have these two distributions diverged - on an unbounded
    scale with published bands rather than a bounded 0-1 distance.
    """

    name = "ks_test"

    def __call__(
        self,
        df: pl.LazyFrame,
        actual: str,
        expected: str,
    ) -> MetricResult:
        try:
            try:
                from scipy import stats
            except ImportError:
                # scipy was in no dependency list at all, so this metric was
                # registered, advertised by `--list-metrics` and docs/METRICS.md,
                # and could never run. It is the `stats` extra now, and the
                # message says so the way the ingest layer's do.
                return MetricResult(
                    value=None,
                    error=(
                        "ks_test requires SciPy. Install it with: "
                        "pip install 'heldtospec[stats]'"
                    ),
                )

            schema = df.collect_schema()
            if actual not in schema.names() or expected not in schema.names():
                return MetricResult(value=None, error="Columns not found")

            # Collect
            data = df.select([pl.col(actual), pl.col(expected)]).collect()
            act_data = data[actual].drop_nulls()
            exp_data = data[expected].drop_nulls()

            # On `act_data`/`exp_data`, not on `data`: the guard used to run
            # before nulls were dropped, so an all-null column passed it and
            # reached scipy, which failed with its own message about empty
            # input rather than naming the column.
            if len(act_data) == 0 or len(exp_data) == 0:
                empty = [
                    name
                    for name, series in ((actual, act_data), (expected, exp_data))
                    if len(series) == 0
                ]
                return MetricResult(
                    value=None,
                    error=f"No non-null values in {empty} - nothing to compare.",
                )

            if not (act_data.dtype.is_numeric() and exp_data.dtype.is_numeric()):
                return MetricResult(value=None, error="Requires numeric data")

            res = stats.ks_2samp(act_data.to_numpy(), exp_data.to_numpy())

            return MetricResult(
                value=float(res.statistic), details={"p_value": float(res.pvalue)}
            )

        except Exception as e:
            return MetricResult(value=None, error=str(e))
