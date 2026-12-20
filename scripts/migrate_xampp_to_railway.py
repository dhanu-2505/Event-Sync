import argparse
import os
import sys
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import SQLAlchemyError


TABLE_DEPENDENCY_ORDER = (
    "users",
    "events",
    "sessions",
    "participants",
    "registrations",
    "capacities",
    "participant_codes",
    "checkins",
    "waitlists",
    "audit_logs",
)


def normalize_mysql_url(url):
    if url.startswith("mysql://"):
        return url.replace("mysql://", "mysql+pymysql://", 1)
    if url.startswith("mysql2://"):
        return url.replace("mysql2://", "mysql+pymysql://", 1)
    return url


def quote_record(table, record):
    return f"{table} id={record.get('id')}"


def transfer_table(source, destination, table, execute, active_qr_only=False):
    source_columns = {column["name"] for column in inspect(source).get_columns(table)}
    destination_columns = {column["name"] for column in inspect(destination).get_columns(table)}
    common_columns = sorted(source_columns & destination_columns)
    if not common_columns:
        raise RuntimeError(f"No common columns found for table {table}")

    source_connection = source.connect()
    destination_connection = destination.connect()
    try:
        query = text(f"SELECT * FROM `{table}`")
        rows = [dict(row._mapping) for row in source_connection.execute(query)]
        inserted = 0
        skipped = 0
        failed = 0

        if active_qr_only:
            rows = [
                row for row in rows
                if row.get("revoked_at") is None
                and row.get("expires_at") is not None
                and (
                    row["expires_at"].replace(tzinfo=timezone.utc)
                    if getattr(row["expires_at"], "tzinfo", None) is None
                    else row["expires_at"].astimezone(timezone.utc)
                ) > datetime.now(timezone.utc)
            ]

        for row in rows:
            record = {column: row[column] for column in common_columns if column in row}
            record_id = record.get("id")
            if record_id is not None:
                exists_query = text(
                    f"SELECT 1 FROM `{table}` WHERE `id` = :record_id LIMIT 1"
                )
                exists = destination_connection.execute(
                    exists_query,
                    {"record_id": record_id},
                ).first()
                if exists:
                    skipped += 1
                    continue

            if execute:
                try:
                    columns_sql = ", ".join(f"`{column}`" for column in record)
                    values_sql = ", ".join(f":{column}" for column in record)
                    destination_connection.execute(
                        text(
                            f"INSERT INTO `{table}` ({columns_sql}) "
                            f"VALUES ({values_sql})"
                        ),
                        record,
                    )
                    inserted += 1
                except SQLAlchemyError as exc:
                    failed += 1
                    print(
                        f"FAILED {quote_record(table, record)}: "
                        f"{type(exc).__name__}",
                        file=sys.stderr,
                    )
            else:
                inserted += 1
        if execute:
            destination_connection.commit()
        return {"table": table, "would_insert": inserted, "skipped": skipped, "failed": failed}
    finally:
        destination_connection.close()
        source_connection.close()


def main():
    parser = argparse.ArgumentParser(
        description="Safe XAMPP-to-Railway MySQL migration utility"
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Perform writes; without this flag, only a dry-run report is produced.",
    )
    args = parser.parse_args()

    source_url = normalize_mysql_url(
        os.getenv(
            "SOURCE_DATABASE_URL",
            "mysql+pymysql://root:@127.0.0.1:3306/eventsync_db",
        )
    )
    destination_url = normalize_mysql_url(os.getenv("DESTINATION_DATABASE_URL", ""))
    if not destination_url:
        print(
            "ERROR: DESTINATION_DATABASE_URL is required. No records were changed.",
            file=sys.stderr,
        )
        return 2

    source = create_engine(source_url, pool_pre_ping=True)
    destination = create_engine(destination_url, pool_pre_ping=True)

    try:
        with source.connect() as connection:
            connection.execute(text("SELECT 1"))
        with destination.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        print(f"ERROR: Database connection failed: {type(exc).__name__}", file=sys.stderr)
        return 3

    source_tables = set(inspect(source).get_table_names())
    destination_tables = set(inspect(destination).get_table_names())
    print(
        "Migration mode:",
        "EXECUTE (writes enabled)" if args.execute else "DRY-RUN (no writes)",
    )
    print(f"Source tables found: {len(source_tables)}")
    print(f"Destination tables found: {len(destination_tables)}")

    total_inserted = 0
    total_skipped = 0
    total_failed = 0
    for table in TABLE_DEPENDENCY_ORDER:
        if table not in source_tables:
            continue
        if table not in destination_tables:
            print(f"SKIP {table}: destination table does not exist")
            continue
        result = transfer_table(
            source,
            destination,
            table,
            args.execute,
            active_qr_only=(table == "participant_codes"),
        )
        total_inserted += result["would_insert"]
        total_skipped += result["skipped"]
        total_failed += result["failed"]
        print(
            f"{table}: would_insert={result['would_insert']} "
            f"skipped_existing={result['skipped']} failed={result['failed']}"
        )

    print(
        "SUMMARY",
        f"would_insert={total_inserted}",
        f"skipped_existing={total_skipped}",
        f"failed={total_failed}",
    )
    return 1 if total_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
