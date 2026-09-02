from enum import Enum


class ValidationErrorCode(str, Enum):
    """
    Standardized error codes for HeldToSpec validation.

    Ranges:
    - E1xxx: Configuration Errors
    - E2xxx: Data Source Errors
    - E3xxx: Connection/IO Errors
    - E4xxx: Metric/Evaluation Errors
    - E5xxx: System/Runtime Errors
    """

    # E1xxx: Config Errors
    CONFIG_INVALID = "E1001"
    CONFIG_MISSING = "E1002"
    UNKNOWN_METRIC = "E1003"
    UNKNOWN_SOURCE = "E1004"
    INVALID_THRESHOLD = "E1005"
    CONFIG_MISSING_FIELD = "E1006"

    # E2xxx: Data Source Errors
    SOURCE_NOT_FOUND = "E2001"
    SCHEMA_MISMATCH = "E2002"
    EMPTY_DATASET = "E2003"
    COLUMN_NOT_FOUND = "E2004"
    DATA_LOAD_ERROR = "E2005"

    # E3xxx: Connection Errors
    CONNECTION_FAILED = "E3001"
    TIMEOUT = "E3002"
    AUTH_FAILED = "E3003"

    # E4xxx: Metric Errors
    METRIC_EXECUTION_FAILED = "E4001"
    TYPE_CONVERSION_ERROR = "E4002"
    METRIC_EXECUTION_ERROR = "E4003"
    THRESHOLD_VIOLATION = "E4004"

    # E5xxx: Runtime Errors
    INTERNAL_ERROR = "E5001"
    MEMORY_LIMIT_EXCEEDED = "E5002"
    CANCELLED = "E5003"

    def __str__(self) -> str:
        return self.value
