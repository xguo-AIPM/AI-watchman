"""Local orchestration for the AI Watchman MVP."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from typing import Any

from .annotators import create_annotator
from .annotators.base import FrameAnnotator
from .config import load_camera_scenes, load_event_taxonomy, load_sample_catalog
from .metrics import MetricsRecorder
from .models import RISK_RANK, AlertCard, FrameAnnotation
from .storage import LOG_DIR, append_jsonl, latest_alert_id
from .tools import (
    detect_event_from_annotations,
    parse_intent,
    render_card,
    sample_frames,
    select_camera,
    summarize_evidence,
)


class AIWatchmanAgent:
    """Runs the local Agent chain with pluggable frame annotation."""

    def __init__(
        self,
        log_dir: Path | None = None,
        annotator_name: str = "mock",
        annotator: FrameAnnotator | None = None,
    ) -> None:
        self.scenes = load_camera_scenes()
        self.event_taxonomy = load_event_taxonomy()
        self.sample_catalog = load_sample_catalog()
        self.log_dir = log_dir or LOG_DIR
        self.annotator = annotator or create_annotator(annotator_name)

    def run_query(self, text: str) -> dict[str, Any]:
        query_id = f"query_{uuid4().hex[:12]}"
        metrics = MetricsRecorder(self.log_dir, query_id=query_id)
        query_start = metrics.start()
        metrics.record("query_received", raw_query=text, annotator=self.annotator.name)

        stage_start = metrics.start()
        intent = parse_intent(text)
        metrics.record(
            "intent_parsed",
            stage_start,
            intent_type=intent.intent_type,
            camera_hint=intent.camera_hint,
            event_hints=intent.event_hints,
            time_range=intent.time_range,
        )
        if intent.intent_type == "feedback":
            alert_id = latest_alert_id(self.log_dir)
            if not alert_id:
                return {
                    "type": "feedback_error",
                    "message": "暂无可反馈的告警，请先发起一次巡检。",
                }
            return self.record_feedback(
                alert_id=alert_id,
                user_action=intent.feedback_action or "mark_false_positive",
                feedback_reason=intent.feedback_reason or "用户通过自然语言提交反馈。",
                operator="local_demo_user",
                query_id=query_id,
            )

        stage_start = metrics.start()
        cameras = select_camera(intent, self.scenes)
        metrics.record(
            "camera_selected",
            stage_start,
            camera_count=len(cameras),
            camera_ids=[camera.camera_id for camera in cameras],
        )

        stage_start = metrics.start()
        frames = sample_frames(cameras, intent, self.sample_catalog)
        metrics.record(
            "frames_sampled",
            stage_start,
            frame_count=len(frames),
            asset_paths=[frame.asset_path for frame in frames],
        )

        stage_start = metrics.start()
        try:
            annotations = self.annotator.annotate(frames, cameras)
        except Exception as exc:
            metrics.record(
                "frames_annotated",
                stage_start,
                status="error",
                annotator=self.annotator.name,
                error_type=type(exc).__name__,
                error_message=str(exc),
            )
            raise
        metrics.record(
            "frames_annotated",
            stage_start,
            annotator=self.annotator.name,
            annotation_count=len(annotations),
            avg_confidence=_average_confidence(annotations),
            event_candidates=[
                candidate
                for annotation in annotations
                for candidate in annotation.event_candidates
            ],
        )
        self._persist_annotations(annotations, text, query_id)

        stage_start = metrics.start()
        results = detect_event_from_annotations(
            annotations,
            cameras,
            self.event_taxonomy,
        )
        metrics.record(
            "events_detected",
            stage_start,
            event_count=len(results),
            event_types=[result.event_type for result in results],
            highest_risk=_highest_risk([result.risk_level for result in results]),
            max_confidence=max((result.confidence for result in results), default=0.0),
        )

        stage_start = metrics.start()
        card = summarize_evidence(results, self.scenes, self.event_taxonomy)
        metrics.record(
            "card_generated",
            stage_start,
            alert_id=card.alert_id,
            risk_level=card.risk_level,
            alert_type=card.alert_type,
        )
        self._persist_alert(card, text, query_id)
        metrics.record(
            "query_completed",
            query_start,
            alert_id=card.alert_id,
            risk_level=card.risk_level,
        )
        return {
            "type": "alert_card",
            "query_id": query_id,
            "intent": intent.intent_type,
            "annotator": self.annotator.name,
            "card": render_card(card),
        }

    def record_feedback(
        self,
        alert_id: str,
        user_action: str,
        feedback_reason: str,
        operator: str = "local_demo_user",
        query_id: str | None = None,
    ) -> dict[str, Any]:
        metrics = MetricsRecorder(self.log_dir, query_id=query_id)
        stage_start = metrics.start()
        created_at = datetime.now(timezone.utc).isoformat()
        record = {
            "alert_id": alert_id,
            "user_action": user_action,
            "feedback_reason": feedback_reason,
            "operator": operator,
            "created_at": created_at,
            "next_optimization": _next_optimization(user_action, feedback_reason),
        }
        append_jsonl(self.log_dir / "feedback.jsonl", record)
        if user_action == "mark_false_positive":
            append_jsonl(self.log_dir / "bad_cases.jsonl", record)
        metrics.record(
            "feedback_recorded",
            stage_start,
            alert_id=alert_id,
            user_action=user_action,
            bad_case=user_action == "mark_false_positive",
        )
        return {"type": "feedback_recorded", "feedback": record}

    def _persist_alert(self, card: AlertCard, raw_query: str, query_id: str) -> None:
        record = card.to_dict()
        record["query_id"] = query_id
        record["raw_query"] = raw_query
        record["created_at"] = datetime.now(timezone.utc).isoformat()
        append_jsonl(self.log_dir / "alerts.jsonl", record)

    def _persist_annotations(
        self,
        annotations: list[FrameAnnotation],
        raw_query: str,
        query_id: str,
    ) -> None:
        for annotation in annotations:
            record = annotation.to_dict()
            record["query_id"] = query_id
            record["raw_query"] = raw_query
            record["created_at"] = datetime.now(timezone.utc).isoformat()
            append_jsonl(self.log_dir / "frame_annotations.jsonl", record)


def _next_optimization(user_action: str, feedback_reason: str) -> str:
    if user_action == "mark_false_positive":
        return (
            "复盘误报样本；检查 ROI、阈值和证据描述是否过度确定。"
            f" 用户原因：{feedback_reason}"
        )
    if user_action == "confirm_abnormal":
        return "将该样本作为正例保留，用于验证后续规则和 VLM prompt。"
    return "保留反馈记录，人工复盘后决定是否进入 bad case。"


def _average_confidence(annotations: list[FrameAnnotation]) -> float:
    if not annotations:
        return 0.0
    return round(
        sum(annotation.confidence for annotation in annotations) / len(annotations),
        4,
    )


def _highest_risk(risk_levels: list[str]) -> str:
    if not risk_levels:
        return "normal"
    return sorted(risk_levels, key=lambda level: RISK_RANK.get(level, 0), reverse=True)[0]
