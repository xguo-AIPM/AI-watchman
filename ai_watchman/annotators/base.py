"""Annotator protocol."""

from __future__ import annotations

from typing import Protocol

from ai_watchman.models import CameraScene, FrameAnnotation, FrameSample


class FrameAnnotator(Protocol):
    name: str

    def annotate(
        self,
        frames: list[FrameSample],
        scenes: list[CameraScene],
    ) -> list[FrameAnnotation]:
        """Return structured machine annotations for sampled frames."""
