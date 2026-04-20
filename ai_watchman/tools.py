"""Agent tools for the local AI Watchman MVP."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .models import AlertCard, CameraScene, EventResult, FrameAnnotation, FrameSample, Intent


EVENT_HINTS = {
    "禁区": "unauthorized_entry",
    "进入": "unauthorized_entry",
    "非工作人员": "unauthorized_entry",
    "帽": "missing_cap_or_mask",
    "口罩": "missing_cap_or_mask",
    "明火": "open_flame_unattended",
    "灶台": "open_flame_unattended",
    "油锅": "open_flame_unattended",
    "杂乱": "messy_countertop",
    "卫生": "messy_countertop",
    "遮挡": "obstruction_or_low_confidence",
}

CAMERA_HINTS = {
    "入口": "kitchen_entrance_01",
    "门口": "kitchen_entrance_01",
    "禁区": "kitchen_entrance_01",
    "操作台": "prep_counter_02",
    "切配": "prep_counter_02",
    "备餐": "prep_counter_02",
    "灶台": "stove_fire_03",
    "明火": "stove_fire_03",
    "油锅": "stove_fire_03",
}


def parse_intent(text: str) -> Intent:
    normalized = text.strip()
    event_hints = [
        event for keyword, event in EVENT_HINTS.items() if keyword in normalized
    ]
    deduped_events = list(dict.fromkeys(event_hints))
    camera_hint = next(
        (camera_id for keyword, camera_id in CAMERA_HINTS.items() if keyword in normalized),
        None,
    )

    is_feedback = "误报" in normalized or "确认异常" in normalized
    feedback_action = None
    if "误报" in normalized:
        feedback_action = "mark_false_positive"
    elif "确认异常" in normalized:
        feedback_action = "confirm_abnormal"

    if is_feedback:
        intent_type = "feedback"
    elif "为什么" in normalized or "原因" in normalized:
        intent_type = "explain_alert"
    elif "总结" in normalized or "今天" in normalized or "摘要" in normalized:
        intent_type = "summary"
    elif camera_hint:
        intent_type = "camera_check"
    else:
        intent_type = "safety_check"

    return Intent(
        raw_text=normalized,
        intent_type=intent_type,
        time_range=_extract_time_range(normalized),
        camera_hint=camera_hint,
        event_hints=deduped_events,
        is_feedback=is_feedback,
        feedback_action=feedback_action,
        feedback_reason=normalized if feedback_action else None,
    )


def select_camera(intent: Intent, scenes: list[CameraScene]) -> list[CameraScene]:
    if intent.camera_hint:
        return [scene for scene in scenes if scene.camera_id == intent.camera_hint]

    if intent.event_hints:
        matched = [
            scene
            for scene in scenes
            if any(event in scene.supported_events for event in intent.event_hints)
        ]
        if matched:
            return matched

    return scenes


def sample_frames(
    cameras: list[CameraScene],
    intent: Intent,
    sample_catalog: dict[str, list[dict[str, Any]]],
) -> list[FrameSample]:
    samples: list[FrameSample] = []
    for camera in cameras:
        camera_samples = sample_catalog.get(camera.camera_id, [])
        selected = _select_best_sample(camera_samples, intent.event_hints)
        if not selected:
            continue
        samples.append(
            FrameSample(
                camera_id=camera.camera_id,
                asset_path=selected["asset_path"],
                label=selected["label"],
                time_range=intent.time_range,
                description=selected["description"],
                expected_event=selected["expected_event"],
                confidence=float(selected["confidence"]),
            )
        )
    return samples


def detect_event_from_annotations(
    annotations: list[FrameAnnotation],
    scenes: list[CameraScene],
    event_taxonomy: dict[str, dict[str, Any]],
) -> list[EventResult]:
    scene_by_id = {scene.camera_id: scene for scene in scenes}
    results: list[EventResult] = []
    for annotation in annotations:
        scene = scene_by_id[annotation.camera_id]
        event_type = _select_event_from_annotation(annotation)
        event = event_taxonomy[event_type]
        risk_level = _risk_for(annotation, event)
        if event_type == "normal":
            evidence = f"{scene.location}未发现预置异常，样本描述：{annotation.evidence_summary}"
            action = "继续保持常规巡检。"
        else:
            evidence = _evidence_with_uncertainty(annotation)
            action = event["sop"]

        results.append(
            EventResult(
                alert_id=_new_alert_id(annotation.camera_id),
                event_type=event_type,
                camera_id=annotation.camera_id,
                roi=scene.roi_name,
                time_range=annotation.time_range,
                risk_level=risk_level,
                confidence=annotation.confidence,
                evidence_frames=[annotation.asset_path],
                evidence_summary=evidence,
                suggested_action=action,
            )
        )
    return results


def summarize_evidence(
    results: list[EventResult],
    scenes: list[CameraScene],
    event_taxonomy: dict[str, dict[str, Any]],
) -> AlertCard:
    if not results:
        normal_result = EventResult(
            alert_id=_new_alert_id("no_camera"),
            event_type="normal",
            camera_id="unknown",
            roi="unknown",
            time_range="当前",
            risk_level="normal",
            confidence=0.0,
            evidence_frames=[],
            evidence_summary="未找到可分析的摄像头或样本。",
            suggested_action="请检查摄像头配置和样本数据。",
        )
        results = [normal_result]

    primary = sorted(results, key=lambda item: item.risk_rank(), reverse=True)[0]
    scene_by_id = {scene.camera_id: scene for scene in scenes}
    scene = scene_by_id.get(primary.camera_id)
    event = event_taxonomy.get(primary.event_type, event_taxonomy["normal"])
    alert_type = event["name"]
    if primary.risk_level in {"medium", "high"} and primary.confidence < 0.75:
        alert_type = f"疑似{alert_type}"

    point_area = (
        f"{scene.camera_name} / {primary.roi}" if scene else f"{primary.camera_id} / {primary.roi}"
    )
    remark = _build_remark(primary, len(results))
    return AlertCard(
        alert_id=primary.alert_id,
        alert_type=alert_type,
        point_area=point_area,
        time_range=primary.time_range,
        evidence_frame_description=primary.evidence_summary,
        confidence=f"{_confidence_label(primary.confidence)}，{primary.confidence:.2f}",
        suggested_action=primary.suggested_action,
        buttons=["确认异常", "标记误报", "继续追问", "查看证据图片"],
        remark=remark,
        risk_level=primary.risk_level,
        evidence_frames=primary.evidence_frames,
    )


def render_card(card: AlertCard) -> dict[str, Any]:
    return card.to_dict()


def _extract_time_range(text: str) -> str:
    if "过去 10 分钟" in text or "过去10分钟" in text or "最近10分钟" in text:
        return "过去 10 分钟"
    if "今天" in text:
        return "今日"
    if "最近" in text:
        return "最近"
    return "当前"


def _select_best_sample(
    camera_samples: list[dict[str, Any]], event_hints: list[str]
) -> dict[str, Any] | None:
    if not camera_samples:
        return None

    if event_hints:
        for sample in camera_samples:
            if sample["expected_event"] in event_hints and sample["label"] == "abnormal":
                return sample

    for sample in camera_samples:
        if sample["label"] == "abnormal":
            return sample
    return camera_samples[0]


def _select_event_from_annotation(annotation: FrameAnnotation) -> str:
    if not annotation.event_candidates:
        return "normal"
    if annotation.confidence < 0.5:
        return "obstruction_or_low_confidence"
    return annotation.event_candidates[0]


def _risk_for(annotation: FrameAnnotation, event: dict[str, Any]) -> str:
    if not annotation.event_candidates:
        return "normal"
    if annotation.confidence < 0.5:
        return "low"
    if annotation.confidence < 0.75 and event["default_risk"] == "high":
        return "medium"
    return str(event["default_risk"])


def _evidence_with_uncertainty(annotation: FrameAnnotation) -> str:
    if not annotation.uncertainty_reason:
        return annotation.evidence_summary
    return f"{annotation.evidence_summary} 不确定原因：{annotation.uncertainty_reason}"


def _confidence_label(confidence: float) -> str:
    if confidence >= 0.75:
        return "中高"
    if confidence >= 0.5:
        return "中"
    return "低"


def _build_remark(primary: EventResult, result_count: int) -> str:
    if primary.risk_level == "normal":
        return "本次巡检未触发高风险告警。"
    if result_count > 1:
        return f"本次巡检共分析 {result_count} 个点位，已优先展示最高风险告警。"
    return "若连续出现，进入今日巡检摘要。"


def _new_alert_id(camera_id: str) -> str:
    now = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
    return f"alert_{now}_{camera_id}"
