"""Load pipeline settings from config/pipeline.yml and the environment (.env)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config" / "pipeline.yml"


@dataclass(frozen=True)
class Dhis2Settings:
    base_url: str
    username: str
    password: str
    page_size: int = 500
    timeout_seconds: int = 120
    max_retries: int = 4


@dataclass(frozen=True)
class DbSettings:
    host: str
    port: int
    dbname: str
    user: str
    password: str

    @property
    def conninfo(self) -> str:
        return (
            f"host={self.host} port={self.port} dbname={self.dbname} "
            f"user={self.user} password={self.password}"
        )


@dataclass(frozen=True)
class Settings:
    dhis2: Dhis2Settings
    db: DbSettings
    relative_period: str
    org_unit_levels: list[int]
    analytics_levels: list[int]
    indicators: list[dict]
    data_sets: list[dict]
    outliers: dict = field(default_factory=dict)

    @property
    def indicator_ids(self) -> list[str]:
        return [i["id"] for i in self.indicators]


def _require(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name} (see .env.example)")
    return value


def load_settings(config_path: Path = DEFAULT_CONFIG) -> Settings:
    load_dotenv(ROOT / ".env")
    cfg = yaml.safe_load(config_path.read_text())
    src = cfg["source"]

    dhis2 = Dhis2Settings(
        base_url=os.getenv("DHIS2_BASE_URL", src["base_url"]).rstrip("/"),
        username=_require("DHIS2_USERNAME"),
        password=_require("DHIS2_PASSWORD"),
        page_size=int(src.get("page_size", 500)),
        timeout_seconds=int(src.get("timeout_seconds", 120)),
        max_retries=int(src.get("max_retries", 4)),
    )
    db = DbSettings(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        dbname=_require("WAREHOUSE_DB"),
        user=_require("ETL_DB_USER"),
        password=_require("ETL_DB_PASSWORD"),
    )
    return Settings(
        dhis2=dhis2,
        db=db,
        relative_period=cfg["window"]["relative_period"],
        org_unit_levels=cfg["org_unit_levels"],
        analytics_levels=cfg["analytics_levels"],
        indicators=cfg["indicators"],
        data_sets=cfg["data_sets"],
        outliers=cfg.get("outliers", {}),
    )
