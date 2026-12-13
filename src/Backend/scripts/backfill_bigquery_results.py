"""CLI to idempotently backfill finished PostgreSQL exam results into BigQuery."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from api import dependencies
from api.domain.service.analytics_sync import AnalyticsSyncService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


async def _run(*, dry_run: bool, batch_size: int) -> int:
    container = dependencies.create_container()
    service = container.get(AnalyticsSyncService)
    summary = await service.sync(
        batch_size=batch_size,
        dry_run=dry_run,
        enforce_lock=not dry_run,
    )
    logger.info(
        "Backfill finished: status=%s synced_rows=%d skipped_rows=%d synced_at=%s",
        summary.status,
        summary.synced_rows,
        summary.skipped_rows,
        summary.synced_at.isoformat(),
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Idempotently backfill finished PostgreSQL ExamUserQuestion rows into "
            "BigQuery student_results (append-only, zero DML)."
        )
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Compute missing/changed rows without writing to BigQuery or locking.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=500,
        help="Number of PostgreSQL rows processed per chunk (default: 500).",
    )
    args = parser.parse_args()
    return asyncio.run(_run(dry_run=args.dry_run, batch_size=args.batch_size))


if __name__ == "__main__":
    sys.exit(main())
