"""Command-line interface for carbon-elt pipeline and transforms."""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Callable

from carbon_elt.config import get_settings
from carbon_elt.extract import fetch_generation, fetch_regional_intensity
from carbon_elt.models import UK_REGIONS
from carbon_elt.pipeline import run
from carbon_elt.stats import get_all_stats, get_intensity_index_distribution, is_data_fresh
from carbon_elt.warehouse import (
    get_connection,
    init_schema,
    load_generation,
    load_regional_intensity,
)


def cmd_load(args: argparse.Namespace) -> int:
    """Load fresh data from the UK Carbon Intensity API into DuckDB."""
    counts = run()
    total = sum(counts.values())
    print(
        f"Loaded {counts['intensity']} intensity, {counts['generation']} generation, "
        f"and {counts['regional']} regional readings ({total} total) into DuckDB."
    )
    return 0


def cmd_load_generation(args: argparse.Namespace) -> int:
    """Load fresh generation mix data from the UK Carbon Intensity API into DuckDB."""
    settings = get_settings()
    readings = fetch_generation(settings)
    conn = get_connection(settings.duckdb_path)
    try:
        init_schema(conn)
        count = load_generation(conn, readings)
        print(f"Loaded {count} generation readings into DuckDB.")
        return 0
    finally:
        conn.close()


def cmd_load_regional(args: argparse.Namespace) -> int:
    """Load fresh regional carbon-intensity data from the UK Carbon Intensity API into DuckDB."""
    settings = get_settings()
    readings = fetch_regional_intensity(settings)
    conn = get_connection(settings.duckdb_path)
    try:
        init_schema(conn)
        count = load_regional_intensity(conn, readings)
        print(f"Loaded {count} regional readings into DuckDB.")
        return 0
    finally:
        conn.close()


def cmd_info(args: argparse.Namespace) -> int:
    """Show the current DuckDB warehouse path and configuration."""
    settings = get_settings()
    print(f"DuckDB warehouse: {settings.duckdb_path}")
    print(f"API base URL: {settings.carbon_api_base_url}")
    print(f"Request timeout: {settings.request_timeout_seconds}s")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    """Show row counts and date ranges for all warehouse tables with intensity distribution."""
    settings = get_settings()
    conn = get_connection(settings.duckdb_path)
    try:
        init_schema(conn)
        stats = get_all_stats(conn)
        print("Warehouse status:")
        for table_name, label in [
            ("raw_national_intensity", "Intensity"),
            ("raw_generation", "Generation"),
            ("raw_regional_intensity", "Regional"),
        ]:
            table_stat = stats[table_name]
            if table_stat.min_date and table_stat.max_date:
                date_range = f"{table_stat.min_date.date()} to {table_stat.max_date.date()}"
            else:
                date_range = "no data"
            print(f"  {label:15} {table_stat.row_count:6} rows  ({date_range})")
        distribution = get_intensity_index_distribution(conn)
        if distribution:
            print("\nIntensity index distribution:")
            for index, count in sorted(distribution.items()):
                print(f"  {index:15} {count:6} readings")
        return 0
    finally:
        conn.close()


def cmd_transform(args: argparse.Namespace) -> int:
    """Run dbt models to transform raw data into staging and mart tables."""
    result = subprocess.run(["dbt", "run"], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        return result.returncode
    print(result.stdout)
    return 0


def cmd_test(args: argparse.Namespace) -> int:
    """Run dbt tests to validate raw data and mart tables against constraints."""
    result = subprocess.run(["dbt", "test"], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        return result.returncode
    print(result.stdout)
    return 0


def cmd_freshness(args: argparse.Namespace) -> int:
    """Check how fresh the warehouse data is (age of the latest readings)."""
    settings = get_settings()
    conn = get_connection(settings.duckdb_path)
    try:
        init_schema(conn)
        stats = get_all_stats(conn)
        print("Data freshness (age of latest reading):")
        all_fresh = True
        for table_name, label in [
            ("raw_national_intensity", "Intensity"),
            ("raw_generation", "Generation"),
            ("raw_regional_intensity", "Regional"),
        ]:
            table_stat = stats[table_name]
            if table_stat.age_hours is not None:
                age_str = (
                    f"{table_stat.age_hours:.1f} hours"
                    if table_stat.age_hours >= 1
                    else f"{table_stat.age_hours * 60:.0f} minutes"
                )
                fresh = is_data_fresh(conn, table_name, hours_threshold=2)
                status = "✓ fresh" if fresh else "⚠ stale"
                all_fresh = all_fresh and fresh
                print(f"  {label:15} {age_str:15} ({status})")
            else:
                print(f"  {label:15} {'no data':15} (⚠ no data)")
                all_fresh = False
        return 0 if all_fresh else 1
    finally:
        conn.close()


def cmd_seed(args: argparse.Namespace) -> int:
    """Load reference and test data from dbt seeds into the warehouse."""
    result = subprocess.run(["dbt", "seed"], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        return result.returncode
    print(result.stdout)
    return 0


def cmd_regions(args: argparse.Namespace) -> int:
    """Show all available UK regions and their codes."""
    print("Available UK regions:")
    for code, name in sorted(UK_REGIONS.items()):
        print(f"  {code:3} — {name}")
    return 0


def cmd_run_full(args: argparse.Namespace) -> int:
    """Run the complete pipeline: load data, transform with dbt, and run tests."""
    print("Loading data from API...")
    load_result = cmd_load(args)
    if load_result != 0:
        return load_result

    print("\nTransforming data with dbt...")
    transform_result = cmd_transform(args)
    if transform_result != 0:
        return transform_result

    print("\nRunning data quality tests...")
    test_result = cmd_test(args)
    if test_result != 0:
        return test_result

    print("\n✓ Pipeline completed successfully!")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and run the requested command."""
    parser = argparse.ArgumentParser(
        prog="carbon-elt",
        description="UK electricity-grid carbon-intensity ELT platform",
    )
    subparsers = parser.add_subparsers(dest="command", help="available commands")

    subparsers.add_parser("load", help="load intensity data from the API")
    subparsers.add_parser("load-generation", help="load generation-mix data from the API")
    subparsers.add_parser("load-regional", help="load regional carbon-intensity data from the API")
    subparsers.add_parser("info", help="show configuration and warehouse path")
    subparsers.add_parser("status", help="show warehouse table statistics")
    subparsers.add_parser("freshness", help="check how fresh the warehouse data is")
    subparsers.add_parser("regions", help="show available UK regions and their codes")
    subparsers.add_parser("seed", help="load reference data from dbt seeds")
    subparsers.add_parser("transform", help="run dbt models to transform raw data")
    subparsers.add_parser("test", help="run dbt tests to validate data constraints")
    subparsers.add_parser("run-full", help="run complete pipeline: load, transform, test")

    args = parser.parse_args(argv)

    commands: dict[str, Callable[[argparse.Namespace], int]] = {
        "load": cmd_load,
        "load-generation": cmd_load_generation,
        "load-regional": cmd_load_regional,
        "info": cmd_info,
        "status": cmd_status,
        "freshness": cmd_freshness,
        "regions": cmd_regions,
        "seed": cmd_seed,
        "transform": cmd_transform,
        "test": cmd_test,
        "run-full": cmd_run_full,
    }

    if not args.command:
        parser.print_help()
        return 0

    try:
        cmd = commands[args.command]
        return cmd(args)
    except KeyError:
        print(f"Unknown command: {args.command}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
