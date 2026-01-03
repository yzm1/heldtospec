#!/usr/bin/env python3

from __future__ import annotations

import argparse
from pathlib import Path

import polars as pl


def _build_frame(rows: int, seed: int) -> pl.DataFrame:
    # Use Polars expressions to generate deterministic synthetic data.
    # Keep it simple + representative: ids, groups, numeric cols, and text.
    id_str = pl.col("id").cast(pl.Utf8).str.zfill(6)

    # Debugging expressions
    e1 = (pl.col("id") % 10).cast(pl.Utf8).alias("group")
    e2 = ((pl.col("id") * 37 + seed) % 101).cast(pl.Int64).alias("value1")
    e3 = ((pl.col("id") * 53 + seed) % 211).cast(pl.Int64).alias("value2")
    e4 = (
        pl.when((pl.col("id") % 17) == 0)
        .then(None)
        .otherwise(pl.lit("name_") + id_str)
        .alias("name")
    )
    e5 = (pl.lit("text_") + id_str).alias("text")

    print(f"Types: {type(e1)}, {type(e2)}, {type(e3)}, {type(e4)}, {type(e5)}")

    return pl.DataFrame({"id": pl.arange(0, rows, eager=True)}).with_columns(
        [e1, e2, e3, e4, e5]
    )


def _write(df: pl.DataFrame, out_path: Path, fmt: str) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "csv":
        df.write_csv(out_path)
    elif fmt == "parquet":
        df.write_parquet(out_path)
    else:
        raise ValueError(f"Unsupported format: {fmt}")


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="generate_test_data",
        description="Generate deterministic synthetic datasets for Quivra benchmarks.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("benchmarks/data"),
        help="Output directory (default: benchmarks/data).",
    )
    parser.add_argument(
        "--format",
        choices=["csv", "parquet"],
        default="csv",
        help="Output file format.",
    )
    parser.add_argument(
        "--sizes",
        default="1000,10000,100000",
        help="Comma-separated row counts to generate (default: 1000,10000,100000).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=123,
        help="Seed used in deterministic value generation.",
    )
    args = parser.parse_args()

    sizes: list[int] = []
    for part in str(args.sizes).split(","):
        part = part.strip()
        if not part:
            continue
        sizes.append(int(part))

    if not sizes:
        raise SystemExit("No sizes provided. Use --sizes like '1000,10000'.")

    for rows in sizes:
        df = _build_frame(rows=rows, seed=args.seed)
        out_path = args.out_dir / f"{rows}_rows.{args.format}"
        _write(df, out_path=out_path, fmt=args.format)
        print(f"Wrote {rows} rows to {out_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
