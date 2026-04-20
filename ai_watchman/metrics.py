"""Simple JSONL instrumentation for MVP evaluation."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any

from .storage import append_jsonl


class MetricsRecorder:
    def __init__(self, log_dir: Path, query_id: str | None = None) -> None:
        self.log_dir = log_dir
        self.query_id = query_id

    def start(self) -> float:
        return perf_counter()

    def record(
        self,
        stage: str,
        started_at: float | None = None,
        status: str = "ok",
        **fields: Any,
    ) -> None:
        record: dict[str, Any] = {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "stage": stage,
            "status": status,
        }
        if self.query_id:
            record["query_id"] = self.query_id
        if started_at is not None:
            record["duration_ms"] = round((perf_counter() - started_at) * 1000, 2)
        record.update(fields)
        append_jsonl(self.log_dir / "metrics.jsonl", record)
