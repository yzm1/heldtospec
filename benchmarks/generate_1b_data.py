#!/usr/bin/env python3
"""
Generate 1BRC-style test data for Quivra benchmarking.

Based on the One Billion Row Challenge (1BRC) format:
- Semicolon-delimited CSV
- Two columns: station_name and temperature
- Temperature: -99.9 to 99.9 with one decimal place
- 413 unique weather station names

This script generates test datasets of configurable size for benchmarking
Quivra's data quality metrics at scale.

Usage:
    python generate_1b_data.py --rows 1_000_000 --output data/1M_rows.csv
    python generate_1b_data.py --rows 1_000_000_000 --output data/1B_rows.csv --format parquet
    python generate_1b_data.py --all  # Generate all standard sizes

Reference:
    https://github.com/gunnarmorling/1brc
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Literal

import numpy as np

# 413 official 1BRC weather station names
WEATHER_STATIONS = [
    "Abha",
    "Abidjan",
    "Abéché",
    "Accra",
    "Addis Ababa",
    "Adelaide",
    "Aden",
    "Ahvaz",
    "Albuquerque",
    "Alexandra",
    "Alexandria",
    "Algiers",
    "Alice Springs",
    "Almaty",
    "Amsterdam",
    "Anadyr",
    "Anchorage",
    "Andorra la Vella",
    "Ankara",
    "Antananarivo",
    "Antsiranana",
    "Arkhangelsk",
    "Ashgabat",
    "Asmara",
    "Assab",
    "Astana",
    "Athens",
    "Atlanta",
    "Auckland",
    "Austin",
    "Baghdad",
    "Baguio",
    "Baku",
    "Baltimore",
    "Bamako",
    "Bangkok",
    "Bangui",
    "Banjul",
    "Barcelona",
    "Bata",
    "Batumi",
    "Beijing",
    "Beirut",
    "Belgrade",
    "Belize City",
    "Benghazi",
    "Bergen",
    "Berlin",
    "Bilbao",
    "Birao",
    "Bishkek",
    "Bissau",
    "Blantyre",
    "Bloemfontein",
    "Boise",
    "Bordeaux",
    "Bosaso",
    "Boston",
    "Bouaké",
    "Bratislava",
    "Brazzaville",
    "Bridgetown",
    "Brisbane",
    "Brussels",
    "Bucharest",
    "Budapest",
    "Bujumbura",
    "Bulawayo",
    "Burnie",
    "Busan",
    "Cabo San Lucas",
    "Cairns",
    "Cairo",
    "Calgary",
    "Canberra",
    "Cape Town",
    "Changsha",
    "Charlotte",
    "Chengdu",
    "Chicago",
    "Chihuahua",
    "Chittagong",
    "Chișinău",
    "Christchurch",
    "City of San Marino",
    "Colombo",
    "Columbus",
    "Conakry",
    "Copenhagen",
    "Cotonou",
    "Cracow",
    "Da Lat",
    "Da Nang",
    "Dakar",
    "Dallas",
    "Damascus",
    "Dampier",
    "Dar es Salaam",
    "Darwin",
    "Denpasar",
    "Denver",
    "Detroit",
    "Dhaka",
    "Dikson",
    "Dili",
    "Djibouti",
    "Dodoma",
    "Dolisie",
    "Douala",
    "Dubai",
    "Dublin",
    "Dunedin",
    "Durban",
    "Dushanbe",
    "Edinburgh",
    "Edmonton",
    "El Paso",
    "Entebbe",
    "Erbil",
    "Erzurum",
    "Fairbanks",
    "Fianarantsoa",
    "Flores,  Petén",
    "Frankfurt",
    "Freetown",
    "Fresno",
    "Fukuoka",
    "Gaborone",
    "Gabès",
    "Gagnoa",
    "Gangtok",
    "Garissa",
    "Garoua",
    "George Town",
    "Ghanzi",
    "Gjoa Haven",
    "Guadalajara",
    "Guangzhou",
    "Guatemala City",
    "Halifax",
    "Hamburg",
    "Hamilton",
    "Hanoi",
    "Harare",
    "Harbin",
    "Hargeisa",
    "Hat Yai",
    "Havana",
    "Helsinki",
    "Heraklion",
    "Hiroshima",
    "Ho Chi Minh City",
    "Hobart",
    "Hong Kong",
    "Honiara",
    "Honolulu",
    "Houston",
    "Hyderabad",
    "Ibadan",
    "Indianapolis",
    "Iqaluit",
    "Irkutsk",
    "Istanbul",
    "İzmir",
    "Jacksonville",
    "Jakarta",
    "Jayapura",
    "Jerusalem",
    "Johannesburg",
    "Jos",
    "Juba",
    "Kabul",
    "Kampala",
    "Kandi",
    "Kankan",
    "Kano",
    "Kansas City",
    "Karachi",
    "Karonga",
    "Kathmandu",
    "Khartoum",
    "Kiev",
    "Kigali",
    "Kinshasa",
    "Kolkata",
    "Kuala Lumpur",
    "Kumasi",
    "Kunming",
    "Kuopio",
    "Kuwait City",
    "Kyiv",
    "Kyoto",
    "La Ceiba",
    "La Paz",
    "Lagos",
    "Lahore",
    "Lake Havasu City",
    "Lake Tekapo",
    "Las Palmas de Gran Canaria",
    "Las Vegas",
    "Launceston",
    "Lhasa",
    "Libreville",
    "Lisbon",
    "Livingstone",
    "Ljubljana",
    "Lodwar",
    "Lomé",
    "London",
    "Los Angeles",
    "Louisville",
    "Luanda",
    "Lubumbashi",
    "Lusaka",
    "Luxembourg City",
    "Lviv",
    "Lyon",
    "Madrid",
    "Mahajanga",
    "Makassar",
    "Makurdi",
    "Malabo",
    "Malé",
    "Managua",
    "Manama",
    "Mandalay",
    "Mango",
    "Manila",
    "Maputo",
    "Marrakech",
    "Marseille",
    "Maun",
    "Medan",
    "Mek'ele",
    "Melbourne",
    "Memphis",
    "Mexicali",
    "Mexico City",
    "Miami",
    "Milan",
    "Milwaukee",
    "Minneapolis",
    "Minsk",
    "Mogadishu",
    "Mombasa",
    "Monaco",
    "Moncton",
    "Monterrey",
    "Montreal",
    "Moscow",
    "Mumbai",
    "Murmansk",
    "Muscat",
    "Mzuzu",
    "N'Djamena",
    "Nagoya",
    "Nairobi",
    "Nakhon Ratchasima",
    "Nampula",
    "Napier",
    "Napoli",
    "Nashville",
    "Nassau",
    "Ndola",
    "New Delhi",
    "New Orleans",
    "New York City",
    "Ngaoundéré",
    "Niamey",
    "Nicosia",
    "Niigata",
    "Nouadhibou",
    "Nouakchott",
    "Novosibirsk",
    "Nullarbor",
    "Nuuk",
    "Odesa",
    "Odessa",
    "Oklahoma City",
    "Omaha",
    "Oranjestad",
    "Orlando",
    "Osaka",
    "Oslo",
    "Ottawa",
    "Ouagadougou",
    "Palembang",
    "Palermo",
    "Palm Springs",
    "Palma",
    "Palmdale",
    "Panama City",
    "Parakou",
    "Paris",
    "Perth",
    "Petropavlovsk-Kamchatsky",
    "Philadelphia",
    "Phnom Penh",
    "Phoenix",
    "Pittsburgh",
    "Podgorica",
    "Pointe-Noire",
    "Pontianak",
    "Port Moresby",
    "Port Sudan",
    "Port Vila",
    "Port-Gentil",
    "Portland (ME)",
    "Portland (OR)",
    "Porto",
    "Porto Novo",
    "Prague",
    "Praia",
    "Pretoria",
    "Pyongyang",
    "Rabat",
    "Rangpur",
    "Rapid City",
    "Recife",
    "Reykjavik",
    "Riga",
    "Riyadh",
    "Rome",
    "Roseau",
    "Rostov-on-Don",
    "Sacramento",
    "Saint-Denis",
    "Saint-Louis",
    "Saint-Pierre",
    "Salt Lake City",
    "San Antonio",
    "San Diego",
    "San Francisco",
    "San Jose",
    "San José",
    "San Juan",
    "San Salvador",
    "Sana'a",
    "Santa Cruz",
    "Santiago",
    "Santo Domingo",
    "São Paulo",
    "São Tomé",
    "Sarajevo",
    "Saskatoon",
    "Seattle",
    "Seoul",
    "Seville",
    "Shanghai",
    "Singapore",
    "Skopje",
    "Sochi",
    "Sofia",
    "Sokoto",
    "Split",
    "St. John's",
    "St. Louis",
    "Stockholm",
    "Surabaya",
    "Suva",
    "Sydney",
    "Syracuse",
    "Tabora",
    "Tabriz",
    "Taipei",
    "Tallinn",
    "Tamale",
    "Tamanrasset",
    "Tampa",
    "Tashkent",
    "Tauranga",
    "Tbilisi",
    "Tegucigalpa",
    "Tehran",
    "Tel Aviv",
    "Thessaloniki",
    "Thiès",
    "Tijuana",
    "Timbuktu",
    "Tirana",
    "Tokyo",
    "Toliara",
    "Toluca",
    "Toronto",
    "Tripoli",
    "Tromsø",
    "Tucson",
    "Tunis",
    "Ulaanbaatar",
    "Upington",
    "Ürümqi",
    "Vaduz",
    "Valencia",
    "Valletta",
    "Vancouver",
    "Veracruz",
    "Victoria",
    "Vienna",
    "Vientiane",
    "Vilnius",
    "Virginia Beach",
    "Vladivostok",
    "Volgograd",
    "Wau",
    "Wellington",
    "Whitehorse",
    "Wichita",
    "Willemstad",
    "Winnipeg",
    "Wrocław",
    "Xi'an",
    "Yakutsk",
    "Yangon",
    "Yaoundé",
    "Yellowknife",
    "Yerevan",
    "Yinchuan",
    "Zagreb",
    "Zanzibar City",
    "Zürich",
]

# Standard dataset sizes
STANDARD_SIZES = {
    "1K": 1_000,
    "10K": 10_000,
    "100K": 100_000,
    "1M": 1_000_000,
    "10M": 10_000_000,
    "100M": 100_000_000,
    "1B": 1_000_000_000,
}


def format_bytes(size: int) -> str:
    """Format byte size as human-readable string."""
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"


def format_number(n: int) -> str:
    """Format large number with underscores for readability."""
    return f"{n:,}".replace(",", "_")


def estimate_file_size(n_rows: int) -> int:
    """Estimate the output file size in bytes.

    Based on 1BRC format:
    - Average station name length: ~10 characters
    - Temperature: 4-5 characters (e.g., "-12.3")
    - Separator and newline: 2 characters
    - Average row: ~17 bytes
    """
    avg_bytes_per_row = 17
    return n_rows * avg_bytes_per_row


def generate_data_chunked(
    n_rows: int,
    output_path: Path,
    file_format: Literal["csv", "parquet"] = "csv",
    chunk_size: int = 10_000_000,
    seed: int | None = None,
    progress_interval: int = 10_000_000,
    separator: str = ",",
) -> None:
    """Generate 1BRC-style data in chunks to manage memory.

    Args:
        n_rows: Total number of rows to generate
        output_path: Path to output file
        file_format: Output format (csv or parquet)
        chunk_size: Number of rows per chunk (default 10M)
        seed: Random seed for reproducibility (optional)
        progress_interval: Rows between progress updates
        separator: CSV separator (default: comma, use ";" for authentic 1BRC)
    """
    import polars as pl

    if seed is not None:
        np.random.seed(seed)

    stations_array = np.array(WEATHER_STATIONS)
    n_stations = len(stations_array)

    print(f"Generating {format_number(n_rows)} rows...")
    print(f"Estimated file size: {format_bytes(estimate_file_size(n_rows))}")
    print(f"Output format: {file_format}")
    if file_format == "csv":
        print(f"Separator: '{separator}'")
    print(f"Output path: {output_path}")
    print()

    start_time = time.time()
    rows_written = 0
    first_chunk = True

    # For Parquet, we collect all chunks and write at once (lazy append not supported)
    if file_format == "parquet":
        all_dfs = []

    while rows_written < n_rows:
        current_chunk_size = min(chunk_size, n_rows - rows_written)

        # Generate station indices and temperatures using NumPy for speed
        station_indices = np.random.randint(0, n_stations, size=current_chunk_size)
        temperatures = np.round(
            np.random.uniform(-99.9, 99.9, size=current_chunk_size), 1
        )

        # Create Polars DataFrame
        chunk_df = pl.DataFrame(
            {
                "station_name": stations_array[station_indices],
                "temperature": temperatures,
            }
        )

        if file_format == "csv":
            if first_chunk:
                # First chunk: create new file with header
                chunk_df.write_csv(output_path, separator=separator)
                first_chunk = False
            else:
                # Subsequent chunks: append without header
                with open(output_path, "a") as f:
                    chunk_df.write_csv(f, include_header=False, separator=separator)
        else:
            all_dfs.append(chunk_df)

        rows_written += current_chunk_size

        # Progress update
        if rows_written % progress_interval == 0 or rows_written == n_rows:
            elapsed = time.time() - start_time
            rows_per_sec = rows_written / elapsed if elapsed > 0 else 0
            pct = (rows_written / n_rows) * 100
            print(
                f"  Progress: {format_number(rows_written)} / {format_number(n_rows)} ({pct:.1f}%) - {rows_per_sec:.0f} rows/sec"
            )

    # Write Parquet file (all at once since append is not supported)
    if file_format == "parquet":
        print("  Writing Parquet file...")
        full_df = pl.concat(all_dfs)
        full_df.write_parquet(output_path)

    elapsed = time.time() - start_time
    actual_size = output_path.stat().st_size

    print()
    print("✓ Generation complete!")
    print(f"  Rows: {format_number(n_rows)}")
    print(f"  File size: {format_bytes(actual_size)}")
    print(f"  Time: {elapsed:.1f} seconds")
    print(f"  Throughput: {n_rows / elapsed:.0f} rows/sec")


def generate_all_standard_sizes(
    output_dir: Path,
    file_format: Literal["csv", "parquet"] = "csv",
    separator: str = ",",
) -> None:
    """Generate all standard benchmark sizes."""
    output_dir.mkdir(parents=True, exist_ok=True)

    print("Generating all standard benchmark sizes...")
    print("=" * 60)

    for size_name, n_rows in STANDARD_SIZES.items():
        if n_rows > 100_000_000:  # Skip 1B by default for --all
            print(
                f"\n⚠ Skipping {size_name} (too large for --all, use explicit --rows)"
            )
            continue

        ext = "csv" if file_format == "csv" else "parquet"
        output_path = output_dir / f"1brc_{size_name}.{ext}"

        print(f"\n--- Generating {size_name} dataset ---")
        generate_data_chunked(
            n_rows, output_path, file_format, seed=42, separator=separator
        )

    print("\n" + "=" * 60)
    print("All standard sizes generated!")


def main() -> int:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Generate 1BRC-style benchmark data for Quivra",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  Generate 1 million rows:
    python generate_1b_data.py --rows 1_000_000 --output data/1M.csv
    
  Generate 100 million rows in Parquet format:
    python generate_1b_data.py --rows 100_000_000 --output data/100M.parquet --format parquet
    
  Generate all standard sizes (1K to 100M):
    python generate_1b_data.py --all --output-dir data/
    
  Generate 1 billion rows (warning: ~12GB, takes several minutes):
    python generate_1b_data.py --rows 1_000_000_000 --output data/1B.csv
    
  Use semicolon separator for authentic 1BRC format:
    python generate_1b_data.py --rows 1_000_000 --output data/1M.csv --separator ";"
        """,
    )

    parser.add_argument(
        "--rows",
        "-n",
        type=lambda x: int(x.replace("_", "").replace(",", "")),
        help="Number of rows to generate (e.g., 1_000_000 or 1000000)",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        help="Output file path",
    )
    parser.add_argument(
        "--format",
        "-f",
        choices=["csv", "parquet"],
        default="csv",
        help="Output format (default: csv)",
    )
    parser.add_argument(
        "--separator",
        "-s",
        default=",",
        help="CSV separator (default: comma, use ';' for authentic 1BRC format)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Generate all standard sizes (1K to 100M) in the output directory",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data"),
        help="Output directory for --all mode (default: data/)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for reproducibility (default: 42)",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=10_000_000,
        help="Rows per chunk for memory management (default: 10_000_000)",
    )

    args = parser.parse_args()

    # Validate arguments
    if args.all:
        generate_all_standard_sizes(args.output_dir, args.format, args.separator)
    elif args.rows and args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        generate_data_chunked(
            args.rows,
            args.output,
            args.format,
            chunk_size=args.chunk_size,
            seed=args.seed,
            separator=args.separator,
        )
    else:
        parser.error("Must specify either --all or both --rows and --output")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
