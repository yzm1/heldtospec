import numpy as np
import polars as pl
from scipy import stats

from quivra.capabilities import MetricInputMode
from quivra.metric_result import MetricResult
from quivra.registry import register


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
    """Calculates Population Stability Index (PSI) to measure distribution shift.

    PSI measures the difference between an actual and expected distribution.
    PSI < 0.1: No significant shift
    PSI 0.1-0.25: Moderate shift
    PSI > 0.25: Significant shift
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

                # Handle Polars value_counts returning a DataFrame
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
    """Calculates Kolmogorov-Smirnov consistency test between two samples.

    The KS statistic represents the maximum distance between the CDFs of the
    two distributions. A value close to 0 indicates identical distributions.
    """

    name = "ks_test"

    def __call__(
        self,
        df: pl.LazyFrame,
        actual: str,
        expected: str,
    ) -> MetricResult:
        try:
            # We can use global import now since this package requires scipy
            # from scipy import stats (already imported)

            schema = df.collect_schema()
            if actual not in schema.names() or expected not in schema.names():
                return MetricResult(value=None, error="Columns not found")

            # Collect
            data = df.select([pl.col(actual), pl.col(expected)]).collect()
            act_data = data[actual].drop_nulls()
            exp_data = data[expected].drop_nulls()

            # Guard the *deduplicated* series, not the frame. Testing
            # `len(data)` only caught a frame with no rows at all: a column of
            # three nulls has len(data) == 3, so an all-null column reached
            # `ks_2samp` with an empty array and scipy returned NaN. That NaN
            # was reported as `MetricResult(value=nan, error=None)` - a silent
            # success - and every threshold comparison against NaN is False, so
            # a 100% null column passed a drift gate in either direction.
            #
            # `PopulationStabilityIndex` in this same module already checks the
            # post-`drop_nulls` lengths; this is the sibling that did not.
            if len(act_data) == 0 or len(exp_data) == 0:
                return MetricResult(
                    value=None,
                    error=(
                        f"No non-null values to compare: '{actual}' has "
                        f"{len(act_data)}, '{expected}' has {len(exp_data)}"
                    ),
                )

            if not (act_data.dtype.is_numeric() and exp_data.dtype.is_numeric()):
                return MetricResult(value=None, error="Requires numeric data")

            res = stats.ks_2samp(act_data.to_numpy(), exp_data.to_numpy())

            return MetricResult(
                value=float(res.statistic), details={"p_value": float(res.pvalue)}
            )

        except Exception as e:
            return MetricResult(value=None, error=str(e))
