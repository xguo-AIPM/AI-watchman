"""Deterministic annotation provider for local development and tests."""

from __future__ import annotations

from ai_watchman.models import CameraScene, FrameAnnotation, FrameSample


class MockAnnotator:
    name = "mock"

    def annotate(
        self,
        frames: list[FrameSample],
        scenes: list[CameraScene],
    ) -> list[FrameAnnotation]:
        scene_by_id = {scene.camera_id: scene for scene in scenes}
        annotations: list[FrameAnnotation] = []
        for index, frame in enumerate(frames, start=1):
            scene = scene_by_id[frame.camera_id]
            event_candidates = (
                [] if frame.expected_event == "normal" else [frame.expected_event]
            )
            visible_objects, people_status, scene_state = _mock_observation(frame)
            annotations.append(
                FrameAnnotation(
                    frame_id=f"{frame.camera_id}_{index:03d}",
                    camera_id=frame.camera_id,
                    asset_path=frame.asset_path,
                    roi=scene.roi_name,
                    time_range=frame.time_range,
                    visible_objects=visible_objects,
                    people_status=people_status,
                    scene_state=scene_state,
                    event_candidates=event_candidates,
                    evidence_summary=frame.description,
                    confidence=frame.confidence,
                    uncertainty_reason=_uncertainty_reason(frame),
                    source=self.name,
                )
            )
        return annotations


def _mock_observation(
    frame: FrameSample,
) -> tuple[list[str], dict[str, object], dict[str, object]]:
    event = frame.expected_event
    if event == "open_flame_unattended":
        return (
            ["stove", "open_flame"],
            {"person_visible": False, "near_roi": False, "ppe_status": "unknown"},
            {
                "open_flame_visible": True,
                "countertop_messy": False,
                "occlusion": False,
                "low_light": False,
            },
        )
    if event == "missing_cap_or_mask":
        return (
            ["person", "prep_counter"],
            {"person_visible": True, "near_roi": True, "ppe_status": "missing"},
            {
                "open_flame_visible": False,
                "countertop_messy": False,
                "occlusion": False,
                "low_light": False,
            },
        )
    if event == "unauthorized_entry":
        return (
            ["person", "kitchen_entrance"],
            {"person_visible": True, "near_roi": True, "ppe_status": "unknown"},
            {
                "open_flame_visible": False,
                "countertop_messy": False,
                "occlusion": False,
                "low_light": False,
            },
        )
    if event == "messy_countertop":
        return (
            ["prep_counter", "utensils", "clutter"],
            {"person_visible": False, "near_roi": False, "ppe_status": "unknown"},
            {
                "open_flame_visible": False,
                "countertop_messy": True,
                "occlusion": False,
                "low_light": False,
            },
        )
    if event == "obstruction_or_low_confidence":
        return (
            ["partial_scene"],
            {"person_visible": None, "near_roi": None, "ppe_status": "unknown"},
            {
                "open_flame_visible": False,
                "countertop_messy": False,
                "occlusion": True,
                "low_light": frame.confidence < 0.5,
            },
        )
    return (
        ["kitchen_area"],
        {"person_visible": True, "near_roi": True, "ppe_status": "compliant"},
        {
            "open_flame_visible": False,
            "countertop_messy": False,
            "occlusion": False,
            "low_light": False,
        },
    )


def _uncertainty_reason(frame: FrameSample) -> str | None:
    if frame.confidence >= 0.5 and frame.expected_event != "obstruction_or_low_confidence":
        return None
    return "画面存在遮挡、低光或信息不足，需人工复核。"
