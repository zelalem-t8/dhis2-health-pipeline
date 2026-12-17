"""Chat page and JSON API: `uvicorn assistant.web:app`.

Public demo safeguards: questions are capped per visitor per minute and per day overall,
because every question spends free-tier LLM requests.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

import openai
import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from assistant.agent import ask
from assistant.embeddings import FastEmbedder
from assistant.llm import load_config, make_client
from assistant.search import IndicatorSearch
from assistant.settings import conninfo
from assistant.tools import Tools

log = logging.getLogger("assistant.web")
STATIC = Path(__file__).parent / "static"
PER_MINUTE = int(os.getenv("ASSISTANT_PER_MINUTE", "5"))
PER_DAY = int(os.getenv("ASSISTANT_DAILY_LIMIT", "150"))


class RateLimiter:
    """Sliding one-minute window per visitor plus one daily total, in memory (one process)."""

    def __init__(self, per_minute: int, per_day: int) -> None:
        self.per_minute, self.per_day = per_minute, per_day
        self.recent: dict[str, deque[float]] = {}
        self.day, self.today_count = date.today(), 0
        self.lock = threading.Lock()

    def check(self, visitor: str, now: float | None = None, today: date | None = None) -> str | None:
        """None if allowed (and counted), otherwise the reason it isn't."""
        now = time.monotonic() if now is None else now
        today = date.today() if today is None else today
        with self.lock:
            if today != self.day:
                self.day, self.today_count = today, 0
            if self.today_count >= self.per_day:
                return "The demo has answered its daily quota of questions. Please come back tomorrow."
            window = self.recent.setdefault(visitor, deque())
            while window and now - window[0] > 60:
                window.popleft()
            if len(window) >= self.per_minute:
                return "Too many questions in a minute. Please wait a moment."
            window.append(now)
            self.today_count += 1
            return None


def chart_from_steps(steps: list[dict]) -> dict | None:
    """A bar chart for the last comparison across several areas, if the answer used one."""
    for step in reversed(steps):
        result = step["result"]
        if step["tool"] == "compare_periods" and len(result.get("rows", [])) >= 2:
            rows = [r for r in result["rows"] if r.get("last_12_months") is not None]
            return {
                "title": f"{result['indicator']}, {result.get('last_12_months') or 'last 12 months'}",
                "unit": result.get("unit") or "",
                "higher_is_better": result.get("higher_is_better"),
                "national": result.get("national_last_12_months"),
                "rows": [{"area": r["area"], "value": r["last_12_months"], "previous": r["previous_12_months"]}
                         for r in rows[:15]],
                "more": max(0, len(rows) - 15),
            }
    return None


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=300)


limiter = RateLimiter(PER_MINUTE, PER_DAY)
embedder = FastEmbedder()


@asynccontextmanager
async def lifespan(_: FastAPI):
    embedder.embed_query("warm up")  # load the model now, not on the first visitor's question
    yield


app = FastAPI(title="Ask your health data", docs_url=None, redoc_url=None, lifespan=lifespan)


def _arguments(raw: str | None) -> dict:
    try:
        return json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {"raw": raw}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/api/ask")
def api_ask(body: Question, request: Request) -> dict:
    visitor = (request.headers.get("x-forwarded-for") or request.client.host or "?").split(",")[0].strip()
    refused = limiter.check(visitor)
    if refused:
        raise HTTPException(status_code=429, detail=refused)

    config = load_config()
    started = time.monotonic()
    with psycopg.connect(conninfo("reader"), autocommit=True) as conn:
        tools = Tools(conn, IndicatorSearch(conn, embedder))
        try:
            answer = ask(make_client(config), config, tools, body.question.strip())
        except openai.APIError as e:  # provider down or out of quota: say so plainly
            log.exception("LLM provider error")
            raise HTTPException(status_code=503, detail="The language model is unavailable right now. "
                                                        "Please try again in a minute.") from e
        except Exception as e:
            log.exception("ask failed")
            raise HTTPException(status_code=500, detail="Something went wrong answering this question. "
                                                        "Please try rephrasing it.") from e
    log.info("answered in %.1fs with %d tool calls: %s", time.monotonic() - started, len(answer.steps),
             json.dumps(body.question))
    return {
        "answer": answer.text,
        "complete": answer.complete,
        "model": answer.model,
        "seconds": round(time.monotonic() - started, 1),
        "steps": [{"tool": s["tool"], "arguments": _arguments(s["arguments"]),
                   "source": s["result"].get("source"), "error": s["result"].get("error")} for s in answer.steps],
        "chart": chart_from_steps(answer.steps),
    }
