"""Local Qwen3-VL image annotator."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ai_watchman.models import CameraScene, FrameAnnotation, FrameSample


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL_PATH = ROOT / "models" / "qwen" / "Qwen3-VL-4B-Instruct"


class QwenVLAnnotator:
    """Annotate kitchen frames with a locally deployed Qwen3-VL model."""

    name = "qwen"

    def __init__(
        self,
        model_path: str | Path | None = None,
        max_new_tokens: int = 512,
    ) -> None:
        self.model_path = Path(
            model_path or os.getenv("QWEN_VL_MODEL_PATH", DEFAULT_MODEL_PATH)
        )
        self.max_new_tokens = max_new_tokens
        self.model: Any | None = None
        self.processor: Any | None = None

    def annotate(
        self,
        frames: list[FrameSample],
        scenes: list[CameraScene],
    ) -> list[FrameAnnotation]:
        self._ensure_loaded()
        scene_by_id = {scene.camera_id: scene for scene in scenes}
        annotations: list[FrameAnnotation] = []
        for index, frame in enumerate(frames, start=1):
            scene = scene_by_id[frame.camera_id]
            annotations.append(self._annotate_one(frame, scene, index))
        return annotations

    def _ensure_loaded(self) -> None:
        if self.model is not None and self.processor is not None:
            return
        if not self.model_path.exists():
            raise FileNotFoundError(f"Qwen model path not found: {self.model_path}")
        try:
            import torch
            from transformers import AutoProcessor, Qwen3VLForConditionalGeneration
        except ModuleNotFoundError as exc:
            raise RuntimeError(
                "Qwen annotator requires torch and transformers. "
                "Install them in the active Python environment, then retry with "
                "--annotator qwen."
            ) from exc

        dtype = torch.float16 if torch.cuda.is_available() else torch.float32
        self.model = Qwen3VLForConditionalGeneration.from_pretrained(
            str(self.model_path),
            dtype=dtype,
            device_map="auto",
            local_files_only=True,
        )
        if getattr(self.model, "generation_config", None) is not None:
            self.model.generation_config.temperature = None
            self.model.generation_config.top_p = None
            self.model.generation_config.top_k = None
        self.processor = AutoProcessor.from_pretrained(
            str(self.model_path),
            local_files_only=True,
        )

    def _annotate_one(
        self,
        frame: FrameSample,
        scene: CameraScene,
        index: int,
    ) -> FrameAnnotation:
        assert self.model is not None
        assert self.processor is not None

        image_path = ROOT / frame.asset_path
        if not image_path.exists():
            raise FileNotFoundError(
                f"Image not found: {image_path}. Put real kitchen frames under "
                "assets/samples/ and update data/mvp_scenes.json."
            )

        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "image", "image": str(image_path)},
                    {"type": "text", "text": _build_prompt(scene)},
                ],
            }
        ]
        inputs = self.processor.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            return_dict=True,
            return_tensors="pt",
        )
        inputs = inputs.to(self.model.device)
        generated_ids = self.model.generate(
            **inputs,
            max_new_tokens=self.max_new_tokens,
            do_sample=False,
        )
        trimmed = [
            output_ids[len(input_ids) :]
            for input_ids, output_ids in zip(inputs.input_ids, generated_ids)
        ]
        output_text = self.processor.batch_decode(
            trimmed,
            skip_special_tokens=True,
            clean_up_tokenization_spaces=False,
        )[0]
        payload = _parse_json(output_text)
        return _annotation_from_payload(
            payload=payload,
            frame=frame,
            scene=scene,
            frame_id=f"{frame.camera_id}_{index:03d}",
            source=self.name,
        )


def _build_prompt(scene: CameraScene) -> str:
    supported = ", ".join(scene.supported_events)
    return f"""
你是 AI Watchman 的餐饮后厨监控帧标注器。请只基于画面可见信息输出严格 JSON。

摄像头：{scene.camera_name}
位置：{scene.location}
ROI：{scene.roi_name}
允许的 event_candidates：{supported}

任务边界：
1. 你只负责观察和结构化标注，不负责最终告警处置。
2. 不要编造画面中不可见的信息；无法确认就降低 confidence。
3. 如果没有发现允许列表中的异常，event_candidates 返回空数组。
4. event_candidates 只能从允许列表中选择。
5. 只输出 JSON，不要输出 Markdown、解释或代码块。

JSON schema:
{{
  "visible_objects": ["person", "prep_counter"],
  "people_status": {{
    "person_visible": true,
    "near_roi": true,
    "ppe_status": "unknown"
  }},
  "scene_state": {{
    "open_flame_visible": false,
    "countertop_messy": false,
    "occlusion": false,
    "low_light": false
  }},
  "event_candidates": ["missing_cap_or_mask"],
  "evidence_summary": "一句话说明画面证据",
  "confidence": 0.0,
  "uncertainty_reason": null
}}
""".strip()


def _parse_json(text: str) -> dict[str, Any]:
    normalized = text.strip()
    if normalized.startswith("```"):
        normalized = normalized.strip("`").strip()
        if normalized.startswith("json"):
            normalized = normalized[4:].strip()
    start = normalized.find("{")
    end = normalized.rfind("}")
    if start >= 0 and end >= start:
        normalized = normalized[start : end + 1]
    try:
        return json.loads(normalized)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Qwen response was not valid JSON: {text}") from exc


def _annotation_from_payload(
    payload: dict[str, Any],
    frame: FrameSample,
    scene: CameraScene,
    frame_id: str,
    source: str,
) -> FrameAnnotation:
    confidence = max(0.0, min(1.0, float(payload.get("confidence", 0.0))))
    candidates = [
        item
        for item in payload.get("event_candidates", [])
        if item in scene.supported_events
    ]
    people_status = dict(payload.get("people_status", {}))
    people_status["ppe_status"] = _clean_enum(
        people_status.get("ppe_status"),
        allowed={"compliant", "missing", "unknown"},
        default="unknown",
    )
    return FrameAnnotation(
        frame_id=frame_id,
        camera_id=frame.camera_id,
        asset_path=frame.asset_path,
        roi=scene.roi_name,
        time_range=frame.time_range,
        visible_objects=list(payload.get("visible_objects", [])),
        people_status=people_status,
        scene_state=_clean_scene_state(payload.get("scene_state", {})),
        event_candidates=candidates,
        evidence_summary=str(payload.get("evidence_summary", "")),
        confidence=confidence,
        uncertainty_reason=payload.get("uncertainty_reason"),
        source=source,
    )


def _clean_enum(value: Any, allowed: set[str], default: str) -> str:
    if isinstance(value, str) and value in allowed:
        return value
    return default


def _clean_scene_state(value: Any) -> dict[str, bool]:
    raw = value if isinstance(value, dict) else {}
    keys = ["open_flame_visible", "countertop_messy", "occlusion", "low_light"]
    return {key: bool(raw.get(key, False)) for key in keys}
