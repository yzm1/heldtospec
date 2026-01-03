import os
import time

import polars as pl

# Create a dummy CSV
with open("test_schema_cache.csv", "w") as f:
    f.write("col1,col2,col3\n")
    for i in range(1000):
        f.write(f"{i},{i * 2},{i * 3}\n")


def test_schema_caching():
    print("Creating LazyFrame...")
    lf = pl.scan_csv("test_schema_cache.csv")

    print("First collect_schema()...")
    start = time.time()
    s1 = lf.collect_schema()
    print(f"Time 1: {time.time() - start:.6f}s")

    print("Second collect_schema() on SAME object...")
    start = time.time()
    s2 = lf.collect_schema()
    print(f"Time 2: {time.time() - start:.6f}s")

    print("Creating NEW LazyFrame...")
    lf2 = pl.scan_csv("test_schema_cache.csv")

    print("Third collect_schema() on NEW object...")
    start = time.time()
    s3 = lf2.collect_schema()
    print(f"Time 3: {time.time() - start:.6f}s")


if __name__ == "__main__":
    test_schema_caching()
    os.remove("test_schema_cache.csv")
