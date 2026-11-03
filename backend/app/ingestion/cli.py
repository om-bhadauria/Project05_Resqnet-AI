"""Explicit local ingestion command for the Phase 1B public providers.

Usage, from the ``backend`` directory::

    python -m app.ingestion.cli --provider all
    python -m app.ingestion.cli --provider gdacs
    python -m app.ingestion.cli --provider usgs --max-records 25 --json

This is the only way to trigger ingestion. The HTTP API exposes no ingestion
endpoint, and application startup never polls a provider. The command requires
an already-migrated database and never creates or alters schema itself.

Exit codes: 0 when every selected provider run did not fail, 1 when at least
one run failed, 2 for an unusable invocation or database.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import sys

from sqlalchemy import inspect

from app.core.config import Settings
from app.core.database import Database
from app.ingestion.http import (
    DEFAULT_MAX_RETRIES,
    DEFAULT_TIMEOUT_SECONDS,
    HttpxHttpClient,
)
from app.ingestion.registry import PROVIDER_IDS, build_all_adapters
from app.ingestion.service import IngestionService, ProviderRunSummary, summary_json

REQUIRED_TABLES = ("data_sources", "disaster_events", "event_source_records")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.ingestion.cli",
        description=(
            "Manually ingest public GDACS, NASA EONET, or USGS events into the "
            "local RESQNET database."
        ),
    )
    parser.add_argument(
        "--provider",
        default="all",
        choices=(*PROVIDER_IDS, "all"),
        help="Provider to ingest, or 'all' for every enabled provider.",
    )
    parser.add_argument(
        "--database-url",
        default=None,
        help=(
            "SQLAlchemy database URL. Defaults to RESQNET_DATABASE_URL or the "
            "local development database."
        ),
    )
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"Per-request timeout (default {DEFAULT_TIMEOUT_SECONDS}).",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=DEFAULT_MAX_RETRIES,
        help=f"Retries for transient failures, 0-5 (default {DEFAULT_MAX_RETRIES}).",
    )
    parser.add_argument(
        "--max-records",
        type=int,
        default=None,
        help="Maximum records parsed per provider (bounded, provider default otherwise).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print a JSON execution summary instead of a table.",
    )
    return parser


def _database_is_migrated(database: Database) -> bool:
    tables = set(inspect(database.engine).get_table_names())
    return set(REQUIRED_TABLES).issubset(tables) and "alembic_version" in tables


def _format_table(summaries: list[ProviderRunSummary]) -> str:
    header = (
        f"{'provider':<8} {'status':<9} {'received':>8} {'accepted':>8} "
        f"{'rejected':>8} {'inserted':>8} {'updated':>7} {'dups':>5}  error"
    )
    lines = [header, "-" * len(header)]
    for summary in summaries:
        lines.append(
            f"{summary.provider_id:<8} {summary.status:<9} "
            f"{summary.received:>8} {summary.accepted:>8} "
            f"{summary.rejected:>8} {summary.inserted:>8} "
            f"{summary.updated:>7} {summary.duplicates:>5}  "
            f"{summary.error_category or '-'}"
        )
        if summary.error_detail and summary.status == "failed":
            lines.append(f"  detail: {summary.error_detail}")
    return "\n".join(lines)


@dataclass(frozen=True)
class CliOutcome:
    exit_code: int
    summaries: list[ProviderRunSummary]


def run_cli(argv: list[str] | None = None) -> CliOutcome:
    args = _build_parser().parse_args(argv)
    settings = Settings.from_environment()
    database_url = args.database_url or settings.database_url

    if args.timeout_seconds <= 0:
        print("error: --timeout-seconds must be positive", file=sys.stderr)
        return CliOutcome(exit_code=2, summaries=[])
    if not 0 <= args.max_retries <= 5:
        print("error: --max-retries must be between 0 and 5", file=sys.stderr)
        return CliOutcome(exit_code=2, summaries=[])
    if args.max_records is not None and args.max_records < 1:
        print("error: --max-records must be at least 1", file=sys.stderr)
        return CliOutcome(exit_code=2, summaries=[])

    database = Database(database_url)
    if not _database_is_migrated(database):
        print(
            "error: database is not migrated; run 'alembic upgrade head' against "
            "the intended database before ingesting",
            file=sys.stderr,
        )
        database.engine.dispose()
        return CliOutcome(exit_code=2, summaries=[])

    adapters = build_all_adapters(max_records=args.max_records)
    with HttpxHttpClient(
        timeout_seconds=args.timeout_seconds,
        max_retries=args.max_retries,
    ) as client:
        service = IngestionService(
            database,
            http_client=client,
            adapters=adapters,
        )
        service.register_providers()
        if args.provider == "all":
            summaries = service.run_enabled()
        else:
            summaries = service.run_many([args.provider])

    database.engine.dispose()

    if args.json:
        print(summary_json(summaries))
    else:
        print(_format_table(summaries))

    exit_code = 0 if all(item.status != "failed" for item in summaries) else 1
    return CliOutcome(exit_code=exit_code, summaries=summaries)


def main(argv: list[str] | None = None) -> int:
    return run_cli(argv).exit_code


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    raise SystemExit(main())
