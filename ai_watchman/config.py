"""Load local camera scenes and event taxonomy."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .models import CameraScene
from .storage import DATA_DIR, read_json


def load_camera_scenes(path: Path | None = None) -> list[CameraScene]:
    raw_scenes = read_json(path or DATA_DIR / "camera_points.json")
    return [CameraScene(**scene) for scene in raw_scenes]


def load_event_taxonomy(path: Path | None = None) -> dict[str, dict[str, Any]]:
    raw_events = read_json(path or DATA_DIR / "event_taxonomy.json")
    return {event["event_type"]: event for event in raw_events}


def load_sample_catalog(path: Path | None = None) -> dict[str, list[dict[str, Any]]]:
    raw_samples = read_json(path or DATA_DIR / "mvp_scenes.json")
    catalog: dict[str, list[dict[str, Any]]] = {}
    for sample in raw_samples:
        catalog.setdefault(sample["camera_id"], []).append(sample)
    return catalog
