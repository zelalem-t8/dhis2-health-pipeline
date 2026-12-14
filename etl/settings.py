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
    timeout_seconds: int = 180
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
class Scope:
    indicators: str | list[str] = "all"
    data_sets: str | list[str] = "all"
    data_element_value_types: list[str] = field(default_factory=lambda: ["NUMBER"])
    exclude_indicators: list[str] = field(default_factory=list)
    exclude_data_sets: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Settings:
    dhis2: Dhis2Settings
    db: DbSettings
    months: int = 24
    rolling_windows: list[str] = field(default_factory=lambda: ["current_12m", "previous_12m"])
    org_unit_levels: list[int] = field(default_factory=lambda: [1, 2, 3, 4])
    geometry_levels: list[int] = field(default_factory=lambda: [2])
    scope: Scope = field(default_factory=Scope)
    levels: dict = field(default_factory=lambda: {
        "indicators": [1, 2, 3], "reporting_rates": [1, 2], "data_elements": [1, 2]})
    batching: dict = field(default_factory=lambda: {
        "indicators_per_request": 6, "data_sets_per_request": 4, "data_elements_per_request": 40})
    outliers: dict = field(default_factory=dict)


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
        timeout_seconds=int(src.get("timeout_seconds", 180)),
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
        months=int(cfg["window"]["months"]),
        rolling_windows=cfg["window"]["rolling_windows"],
        org_unit_levels=cfg["org_unit_levels"],
        geometry_levels=cfg.get("geometry_levels", []),
        scope=Scope(**cfg.get("scope", {})),
        levels=cfg["levels"],
        batching=cfg["batching"],
        outliers=cfg.get("outliers", {}),
    )
