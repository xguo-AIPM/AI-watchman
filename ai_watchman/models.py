"""Shared data models for the local AI Watchman MVP."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


RISK_RANK = {"normal": 0, "low": 1, "medium": 2, "high": 3}


@dataclass(frozen=True)
class Intent:
    raw_text: str
    intent_type: str
    time_range: str
    camera_hint: str | None = None
    event_hints: list[str] = field(default_factory=list)
    is_feedback: bool = False
    feedback_action: str | None = None
    feedback_reason: str | None = None


@dataclass(frozen=True)
class CameraScene:
    camera_id: str
    camera_name: str
    location: str
    roi_name: str
    supported_events: list[str]
    sample_assets: list[str]


@dataclass(frozen=True)
class FrameSample:
    camera_id: str
    asset_path: str
    label: str
    time_range: str
    description: str
    expected_event: str
    confidence: float


@dataclass(frozen=True)
class FrameAnnotation:
    frame_id: str
    camera_id: str
    asset_path: str
    roi: str
    time_range: str
    visible_objects: list[str]
    people_status: dict[str, Any]
    scene_state: dict[str, Any]
    event_candidates: list[str]
    evidence_summary: str
    confidence: float
    uncertainty_reason: str | None = None
    source: str = "mock"

    def to_dict(self) -> dict[str, Any]:
        return {
            "frame_id": self.frame_id,
            "camera_id": self.camera_id,
            "asset_path": self.asset_path,
            "roi": self.roi,
            "time_range": self.time_range,
            "visible_objects": self.visible_objects,
            "people_status": self.people_status,
            "scene_state": self.scene_state,
            "event_candidates": self.event_candidates,
            "evidence_summary": self.evidence_summary,
            "confidence": self.confidence,
            "uncertainty_reason": self.uncertainty_reason,
            "source": self.source,
        }


@dataclass(frozen=True)
class EventResult:
    alert_id: str
    event_type: str
    camera_id: str
    roi: str
    time_range: str
    risk_level: str
    confidence: float
    evidence_frames: list[str]
    evidence_summary: str
    suggested_action: str
    status: str = "pending"

    def risk_rank(self) -> int:
        return RISK_RANK.get(self.risk_level, 0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "alert_id": self.alert_id,
            "event_type": self.event_type,
            "camera_id": self.camera_id,
            "roi": self.roi,
            "time_range": self.time_range,
            "risk_level": self.risk_level,
            "confidence": self.confidence,
            "evidence_frames": self.evidence_frames,
            "evidence_summary": self.evidence_summary,
            "suggested_action": self.suggested_action,
            "status": self.status,
        }


@dataclass(frozen=True)
class AlertCard:
    alert_id: str
    alert_type: str
    point_area: str
    time_range: str
    evidence_frame_description: str
    confidence: str
    suggested_action: str
    buttons: list[str]
    remark: str
    risk_level: str
    evidence_frames: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "alert_id": self.alert_id,
            "alert_type": self.alert_type,
            "point_area": self.point_area,
            "time_range": self.time_range,
            "evidence_frame_description": self.evidence_frame_description,
            "confidence": self.confidence,
            "suggested_action": self.suggested_action,
            "buttons": self.buttons,
            "remark": self.remark,
            "risk_level": self.risk_level,
            "evidence_frames": self.evidence_frames,
        }
