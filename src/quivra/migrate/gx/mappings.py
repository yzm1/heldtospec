from typing import Any, Dict, Optional, Callable, List
from dataclasses import dataclass, field

@dataclass
class QuivraCheckDef:
    """Definition of a single Quivra check derived from an expectation."""
    name: str # Metric name
    params: Dict[str, Any] = field(default_factory=dict)
    thresholds: Optional[Dict[str, Any]] = None
    # scope is implied by the mapped function (usually 'each_column' or 'table')

MappingFunc = Callable[[Dict[str, Any]], Optional[QuivraCheckDef]]

class ExpectationMapper:
    """Registry for GX expectation mappings."""
    
    _registry: Dict[str, MappingFunc] = {}

    @classmethod
    def register(cls, expectation_type: str):
        """Decorator to register a mapping function."""
        def decorator(func: MappingFunc):
            cls._registry[expectation_type] = func
            return func
        return decorator

    @classmethod
    def map(cls, expectation_type: str, kwargs: Dict[str, Any]) -> Optional[QuivraCheckDef]:
        """Map a GX expectation to a Quivra check definition."""
        mapper = cls._registry.get(expectation_type)
        if not mapper:
            return None
        return mapper(kwargs)
    
    @classmethod
    def get_supported_expectations(cls) -> List[str]:
        return list(cls._registry.keys())

# --- Null Checks ---

@ExpectationMapper.register("expect_column_values_to_not_be_null")
def map_not_null(kwargs: Dict[str, Any]) -> QuivraCheckDef:
    # default threshold is usually "mostly" in GX (mostly=1.0 by default)
    # usually mostly means >= mostly parameter.
    mostly = kwargs.get("mostly", 1.0)
    
    # Quivra: column_null_percentage.
    # If mostly=1.0 (default), then 0% nulls allowed.
    # If mostly=0.9, then 10% nulls allowed.
    
    # mostly refers to "values", so (1 - null_percentage) >= mostly
    # null_percentage <= 1 - mostly
    
    max_nulls = 1.0 - mostly
    return QuivraCheckDef(
        name="column_null_percentage",
        thresholds={"max": max_nulls}
    )

@ExpectationMapper.register("expect_column_values_to_be_null")
def map_be_null(kwargs: Dict[str, Any]) -> QuivraCheckDef:
    mostly = kwargs.get("mostly", 1.0)
    # null_percentage >= mostly
    return QuivraCheckDef(
        name="column_null_percentage",
        thresholds={"min": mostly}
    )

# --- Uniqueness ---

@ExpectationMapper.register("expect_column_values_to_be_unique")
def map_unique(kwargs: Dict[str, Any]) -> QuivraCheckDef:
    mostly = kwargs.get("mostly", 1.0)
    # uniqueness_percentage >= mostly
    return QuivraCheckDef(
        name="column_uniqueness_percentage",
        thresholds={"min": mostly}
    )

# --- Sets ---

@ExpectationMapper.register("expect_column_values_to_be_in_set")
def map_in_set(kwargs: Dict[str, Any]) -> QuivraCheckDef:
    value_set = kwargs.get("value_set", [])
    mostly = kwargs.get("mostly", 1.0)
    
    # Quivra has `allowed_values` metric which returns percentage of valid rows?
    # Let's assume yes.
    return QuivraCheckDef(
        name="allowed_values",
        params={"values": value_set},
        thresholds={"min": mostly} # Assuming metric returns compliance percentage
    )

# --- Range ---

@ExpectationMapper.register("expect_column_values_to_be_between")
def map_between(kwargs: Dict[str, Any]) -> QuivraCheckDef:
    min_val = kwargs.get("min_value")
    max_val = kwargs.get("max_value")
    strict_min = kwargs.get("strict_min", False)
    strict_max = kwargs.get("strict_max", False)
    mostly = kwargs.get("mostly", 1.0)

    # Quivra's range_check
    return QuivraCheckDef(
        name="range_check",
        params={
            "min": min_val, 
            "max": max_val,
            "strict_min": strict_min,
            "strict_max": strict_max
        },
        thresholds={"min": mostly} # Assuming metric returns compliance percentage
    )

# --- Table Row Counts ---

@ExpectationMapper.register("expect_table_row_count_to_be_between")
def map_row_count_between(kwargs: Dict[str, Any]) -> QuivraCheckDef:
    min_val = kwargs.get("min_value", 0)
    max_val = kwargs.get("max_value")
    
    thresholds = {}
    if min_val is not None:
        thresholds["min"] = min_val
    if max_val is not None:
        thresholds["max"] = max_val
        
    return QuivraCheckDef(
        name="row_count",
        thresholds=thresholds
    )

@ExpectationMapper.register("expect_table_row_count_to_equal")
def map_row_count_equal(kwargs: Dict[str, Any]) -> QuivraCheckDef:
    val = kwargs.get("value")
    return QuivraCheckDef(
        name="row_count",
        thresholds={"min": val, "max": val} # Exact match
    )

# --- Aggregates (Mean, Median, Min, Max, Sum) ---
# These update the metric name to the aggregate metric, and apply thresholds to the result.

@ExpectationMapper.register("expect_column_mean_to_be_between")
def map_mean_between(kwargs: Dict[str, Any]) -> QuivraCheckDef:
    min_val = kwargs.get("min_value")
    max_val = kwargs.get("max_value")
    return QuivraCheckDef(
        name="column_mean",
        thresholds={"min": min_val, "max": max_val}
    )

@ExpectationMapper.register("expect_column_median_to_be_between")
def map_median_between(kwargs: Dict[str, Any]) -> QuivraCheckDef:
    min_val = kwargs.get("min_value")
    max_val = kwargs.get("max_value")
    return QuivraCheckDef(
        name="column_median",
        thresholds={"min": min_val, "max": max_val}
    )

@ExpectationMapper.register("expect_column_min_to_be_between")
def map_min_between(kwargs: Dict[str, Any]) -> QuivraCheckDef:
    min_val = kwargs.get("min_value")
    max_val = kwargs.get("max_value")
    return QuivraCheckDef(
        name="column_min",
        thresholds={"min": min_val, "max": max_val}
    )

@ExpectationMapper.register("expect_column_max_to_be_between")
def map_max_between(kwargs: Dict[str, Any]) -> QuivraCheckDef:
    min_val = kwargs.get("min_value")
    max_val = kwargs.get("max_value")
    return QuivraCheckDef(
        name="column_max",
        thresholds={"min": min_val, "max": max_val}
    )
    
@ExpectationMapper.register("expect_column_sum_to_be_between")
def map_sum_between(kwargs: Dict[str, Any]) -> QuivraCheckDef:
    min_val = kwargs.get("min_value")
    max_val = kwargs.get("max_value")
    return QuivraCheckDef(
        name="column_sum",
        thresholds={"min": min_val, "max": max_val}
    )

