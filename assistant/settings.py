from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"


def _require(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name} (see .env.example)")
    return value


def conninfo(role: str = "reader") -> str:
    """Connection string for the warehouse.

    `etl` writes the search index; `reader` is the read-only role used when answering.
    """
    load_dotenv(ROOT / ".env")
    prefix = {"etl": "ETL_DB", "reader": "READER_DB"}[role]
    return (
        f"host={os.getenv('PGHOST', 'localhost')} port={os.getenv('PGPORT', '5432')} "
        f"dbname={_require('WAREHOUSE_DB')} user={_require(prefix + '_USER')} "
        f"password={_require(prefix + '_PASSWORD')}"
    )
