from __future__ import annotations

import polars as pl

from quivra.registry import register


@register
def always_pass(_: pl.LazyFrame) -> float:
    return 1.0
