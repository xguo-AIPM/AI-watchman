"""Frame annotators for AI Watchman."""

from __future__ import annotations

from .base import FrameAnnotator
from .mock import MockAnnotator


def create_annotator(name: str) -> FrameAnnotator:
    if name == "mock":
        return MockAnnotator()
    if name == "qwen":
        from .qwen_vl import QwenVLAnnotator

        return QwenVLAnnotator()
    raise ValueError(f"Unsupported annotator: {name}")


__all__ = ["FrameAnnotator", "MockAnnotator", "create_annotator"]
