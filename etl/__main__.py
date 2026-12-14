"""Command line entry point.

    python -m etl migrate                 # create or upgrade the raw and meta schemas
    python -m etl run                     # run every extract
    python -m etl run --only org_units    # run selected extracts
    python -m etl list                    # list extracts
"""

from __future__ import annotations

import argparse
import logging
import sys

import psycopg

from etl.extractors import EXTRACTS
from etl.migrate import migrate
from etl.runner import run
from etl.settings import load_settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="etl", description="DHIS2 to PostgreSQL ETL")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="apply SQL migrations")
    run_p = sub.add_parser("run", help="extract from DHIS2 and load into raw tables")
    run_p.add_argument("--only", nargs="+", metavar="EXTRACT", help="run only these extracts")
    sub.add_parser("list", help="list extracts")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")

    if args.command == "list":
        for e in EXTRACTS:
            print(f"{e.name:<26} -> raw.{e.table:<32} {e.mode}")
        return 0

    settings = load_settings()
    with psycopg.connect(settings.db.conninfo) as conn:
        if args.command == "migrate":
            applied = migrate(conn)
            print(f"Applied {len(applied)} migration(s)" + (f": {', '.join(applied)}" if applied else ""))
            return 0
        return 0 if run(settings, conn, args.only) else 1


if __name__ == "__main__":
    sys.exit(main())
