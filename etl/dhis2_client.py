"""Thin DHIS2 Web API client: authentication, retries with backoff, and paging."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from typing import Any

import requests

from etl.settings import Dhis2Settings

log = logging.getLogger(__name__)

RETRY_STATUS = {429, 500, 502, 503, 504}


class Dhis2Error(RuntimeError):
    pass


class Dhis2Client:
    def __init__(self, settings: Dhis2Settings, session: requests.Session | None = None):
        self.settings = settings
        self.session = session or requests.Session()
        self.session.auth = (settings.username, settings.password)
        self.session.headers.update({"Accept": "application/json"})

    @property
    def api_url(self) -> str:
        return f"{self.settings.base_url}/api"

    def get(self, path: str, params: dict[str, Any] | list[tuple[str, Any]] | None = None) -> dict:
        """GET a JSON resource, retrying transient failures with exponential backoff."""
        url = f"{self.api_url}/{path.lstrip('/')}"
        attempts = self.settings.max_retries + 1
        for attempt in range(1, attempts + 1):
            try:
                resp = self.session.get(url, params=params, timeout=self.settings.timeout_seconds)
            except requests.RequestException as exc:
                if attempt == attempts:
                    raise Dhis2Error(f"GET {path} failed after {attempts} attempts: {exc}") from exc
                self._sleep(attempt, f"network error: {exc}")
                continue

            if resp.status_code in RETRY_STATUS and attempt < attempts:
                self._sleep(attempt, f"HTTP {resp.status_code}")
                continue
            if resp.status_code >= 400:
                raise Dhis2Error(f"GET {path} returned HTTP {resp.status_code}: {resp.text[:300]}")
            return resp.json()
        raise Dhis2Error(f"GET {path} failed")  # pragma: no cover

    def get_paged(self, path: str, collection: str, params: dict[str, Any]) -> Iterator[dict]:
        """Yield every item of a paged metadata collection, e.g. organisationUnits."""
        page = 1
        while True:
            body = self.get(path, {**params, "page": page, "pageSize": self.settings.page_size})
            yield from body.get(collection, [])
            pager = body.get("pager", {})
            if page >= pager.get("pageCount", 1):
                return
            page += 1

    @staticmethod
    def _sleep(attempt: int, reason: str) -> None:
        delay = min(2 ** attempt, 30)
        log.warning("Retrying in %ss (attempt %s): %s", delay, attempt, reason)
        time.sleep(delay)
