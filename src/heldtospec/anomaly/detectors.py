import statistics
from abc import ABC, abstractmethod
from typing import Literal

from .models import AnomalyConfig, AnomalyResult, Baseline, BaselineStats

Severity = Literal["info", "low", "medium", "high"]


class AnomalyDetector(ABC):
    """Base class for anomaly detectors."""

    @abstractmethod
    def detect(
        self, value: float, baseline: Baseline, config: AnomalyConfig
    ) -> AnomalyResult:
        """Detect if the value is an anomaly based on the baseline."""
        pass

    @abstractmethod
    def learn(self, values: list[float]) -> BaselineStats:
        """Compute baseline statistics from a list of values."""
        pass

    def _get_sensitivity_multiplier(self, config: AnomalyConfig) -> float:
        """Get the multiplier based on sensitivity level."""
        # This is abstract, but we can provide defaults or override in subclasses
        return 1.0


class ZScoreDetector(AnomalyDetector):
    """
    Detects anomalies using Z-Score (Standard Score).
    Anomaly if |(value - mean) / stddev| > threshold
    """

    def _get_threshold(self, sensitivity: str) -> float:
        if sensitivity == "low":
            return 3.0
        if sensitivity == "medium":
            return 2.0
        if sensitivity == "high":
            return 1.5
        return 2.0

    def learn(self, values: list[float]) -> BaselineStats:
        if not values:
            return BaselineStats(sample_count=0)

        n = len(values)
        if n < 2:
            return BaselineStats(
                sample_count=n,
                mean=values[0] if n == 1 else None,
                stddev=0.0,
                min=min(values),
                max=max(values),
            )

        return BaselineStats(
            sample_count=n,
            mean=statistics.mean(values),
            stddev=statistics.stdev(values),
            min=min(values),
            max=max(values),
            median=statistics.median(values),
        )

    def detect(
        self, value: float, baseline: Baseline, config: AnomalyConfig
    ) -> AnomalyResult:
        stats = baseline.stats
        if stats.mean is None or stats.stddev is None:
            # Genuinely no baseline to compare against.
            return AnomalyResult(
                identity=baseline.identity,
                is_anomaly=False,
                severity="info",
                score=0.0,
                current_value=value,
                algorithm="zscore",
                message="Insufficient baseline data for Z-Score",
            )

        if stats.stddev == 0:
            # A constant baseline is not missing data - it is the strongest
            # possible signal. Any deviation from a metric that has never moved
            # is definitively anomalous, which is how IQR and MAD already treat
            # it. Previously this returned "not an anomaly" with the misleading
            # message "Insufficient baseline data", so the DEFAULT algorithm
            # silently missed the clearest kind of anomaly there is.
            is_anomaly = value != stats.mean
            return AnomalyResult(
                identity=baseline.identity,
                is_anomaly=is_anomaly,
                severity="high" if is_anomaly else "info",
                score=float("inf") if is_anomaly else 0.0,
                current_value=value,
                expected_range=(stats.mean, stats.mean),
                algorithm="zscore",
                message=(
                    "Value deviates from constant baseline" if is_anomaly else "Normal"
                ),
            )

        z_score = (value - stats.mean) / stats.stddev
        threshold = self._get_threshold(config.sensitivity)
        is_anomaly = abs(z_score) > threshold

        severity: Severity = "low"
        if abs(z_score) > threshold * 1.5:
            severity = "medium"
        if abs(z_score) > threshold * 2.0:
            severity = "high"

        # Expected range
        min_val = stats.mean - (threshold * stats.stddev)
        max_val = stats.mean + (threshold * stats.stddev)

        return AnomalyResult(
            identity=baseline.identity,
            is_anomaly=is_anomaly,
            severity=severity if is_anomaly else "info",
            score=z_score,
            current_value=value,
            expected_range=(min_val, max_val),
            algorithm="zscore",
            message=f"Z-Score {z_score:.2f} exceeds threshold {threshold}"
            if is_anomaly
            else "Normal",
        )


class IQRDetector(AnomalyDetector):
    """
    Detects anomalies using Interquartile Range (IQR).
    Anomaly if value < Q1 - k*IQR or value > Q3 + k*IQR
    """

    def _get_k(self, sensitivity: str) -> float:
        if sensitivity == "low":
            return 3.0
        if sensitivity == "medium":
            return 1.5
        if sensitivity == "high":
            return 1.0
        return 1.5

    def learn(self, values: list[float]) -> BaselineStats:
        if not values:
            return BaselineStats(sample_count=0)

        n = len(values)
        sorted_vals = sorted(values)

        # Simple quantile calculation
        def quantile(p: float) -> float:
            idx = (n - 1) * p
            i = int(idx)
            rem = idx - i
            if i >= n - 1:
                return sorted_vals[-1]
            return sorted_vals[i] * (1 - rem) + sorted_vals[i + 1] * rem

        q1 = quantile(0.25)
        q3 = quantile(0.75)
        median = statistics.median(values)

        return BaselineStats(
            sample_count=n,
            mean=statistics.mean(values),
            min=min(values),
            max=max(values),
            median=median,
            q1=q1,
            q3=q3,
        )

    def detect(
        self, value: float, baseline: Baseline, config: AnomalyConfig
    ) -> AnomalyResult:
        stats = baseline.stats
        if stats.q1 is None or stats.q3 is None or stats.median is None:
            return AnomalyResult(
                identity=baseline.identity,
                is_anomaly=False,
                severity="info",
                score=0.0,
                current_value=value,
                algorithm="iqr",
                message="Insufficient baseline data for IQR",
            )

        iqr = stats.q3 - stats.q1
        k = self._get_k(config.sensitivity)

        lower_bound = stats.q1 - (k * iqr)
        upper_bound = stats.q3 + (k * iqr)

        is_anomaly = value < lower_bound or value > upper_bound

        # Score: how many IQRs away from median?
        # Or just distance from bounds normalized by IQR
        if iqr == 0:
            score = float("inf") if value != stats.median else 0.0
        else:
            score = (value - stats.median) / iqr

        severity: Severity = "low"
        if is_anomaly:
            if iqr > 0:
                dist = min(abs(value - lower_bound), abs(value - upper_bound))
                factor = dist / iqr
                if factor > 1.0:
                    severity = "medium"
                if factor > 2.0:
                    severity = "high"
            else:
                # A collapsed IQR means the baseline never varied, so the
                # deviation is unbounded - three lines above, this same branch
                # scores it `inf`. The escalation is guarded by `iqr > 0` to
                # avoid dividing by zero, and the zero case fell through to the
                # initialised "low": a metric that had read 5.0 for thirty runs
                # jumping to 500 was reported as the *least* severe kind of
                # anomaly, and a 100x jump and a 10% one were graded alike.
                #
                #   flat baseline -> 500    zscore high   iqr low   mad high
                #   flat baseline -> 5.5    zscore high   iqr low   mad high
                #
                # Both siblings return "high" from their own constant-baseline
                # branch. This is the case a stable metric exists to surface.
                severity = "high"

        return AnomalyResult(
            identity=baseline.identity,
            is_anomaly=is_anomaly,
            severity=severity if is_anomaly else "info",
            score=score,
            current_value=value,
            expected_range=(lower_bound, upper_bound),
            algorithm="iqr",
            message=f"Value {value} outside IQR bounds [{lower_bound:.2f}, {upper_bound:.2f}]"
            if is_anomaly
            else "Normal",
        )


class MADDetector(AnomalyDetector):
    """
    Detects anomalies using Median Absolute Deviation (MAD).
    Anomaly if |value - median| / MAD > threshold
    """

    def _get_threshold(self, sensitivity: str) -> float:
        if sensitivity == "low":
            return 3.5
        if sensitivity == "medium":
            return 2.5
        if sensitivity == "high":
            return 2.0
        return 2.5

    def learn(self, values: list[float]) -> BaselineStats:
        if not values:
            return BaselineStats(sample_count=0)

        median = statistics.median(values)
        # MAD = median(|xi - median|)
        abs_devs = [abs(x - median) for x in values]
        mad = statistics.median(abs_devs)

        return BaselineStats(
            sample_count=len(values),
            median=median,
            mad=mad,
            min=min(values),
            max=max(values),
        )

    def detect(
        self, value: float, baseline: Baseline, config: AnomalyConfig
    ) -> AnomalyResult:
        stats = baseline.stats
        if stats.median is None or stats.mad is None:
            return AnomalyResult(
                identity=baseline.identity,
                is_anomaly=False,
                severity="info",
                score=0.0,
                current_value=value,
                algorithm="mad",
                message="Insufficient baseline data for MAD",
            )

        if stats.mad == 0:
            # If MAD is 0, all values in baseline are same (or >50% are same).
            # Any deviation is technically infinite anomaly score.
            is_anomaly = value != stats.median
            score = float("inf") if is_anomaly else 0.0
            return AnomalyResult(
                identity=baseline.identity,
                is_anomaly=is_anomaly,
                severity="high" if is_anomaly else "info",
                score=score,
                current_value=value,
                expected_range=(stats.median, stats.median),
                algorithm="mad",
                message="Value deviates from constant baseline"
                if is_anomaly
                else "Normal",
            )

        # Modified Z-score = 0.6745 * (x - median) / MAD
        # But we can just use raw ratio
        score = abs(value - stats.median) / stats.mad
        threshold = self._get_threshold(config.sensitivity)

        is_anomaly = score > threshold

        severity: Severity = "low"
        if score > threshold * 1.5:
            severity = "medium"
        if score > threshold * 2.0:
            severity = "high"

        # Range
        dev = threshold * stats.mad
        return AnomalyResult(
            identity=baseline.identity,
            is_anomaly=is_anomaly,
            severity=severity if is_anomaly else "info",
            score=score,
            current_value=value,
            expected_range=(stats.median - dev, stats.median + dev),
            algorithm="mad",
            message=f"MAD Score {score:.2f} exceeds threshold {threshold}"
            if is_anomaly
            else "Normal",
        )


def get_detector(algorithm: str) -> AnomalyDetector:
    if algorithm == "zscore":
        return ZScoreDetector()
    if algorithm == "iqr":
        return IQRDetector()
    if algorithm == "mad":
        return MADDetector()
    raise ValueError(f"Unknown algorithm: {algorithm}")
