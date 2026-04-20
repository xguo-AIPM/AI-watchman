"""Feishu/Lark adapter for AI Watchman B2."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from .models import AlertCard


FEISHU_API_BASE = "https://open.feishu.cn/open-apis"


@dataclass(frozen=True)
class FeishuMessage:
    text: str
    chat_id: str | None
    open_id: str | None


@dataclass(frozen=True)
class FeishuAction:
    alert_id: str
    user_action: str
    feedback_reason: str
    operator: str
    evidence_frames: list[str]
    evidence_frame_description: str
    point_area: str


def parse_event_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if "challenge" in payload:
        return {"type": "challenge", "challenge": payload["challenge"]}

    event_type = payload.get("header", {}).get("event_type") or payload.get("type")
    if event_type == "im.message.receive_v1" or _looks_like_message_event(payload):
        return {"type": "message", "message": extract_message(payload)}

    action = extract_action(payload)
    if action:
        return {"type": "card_action", "action": action}

    return {"type": "unknown", "raw_event_type": event_type}


def extract_message(payload: dict[str, Any]) -> FeishuMessage:
    event = payload.get("event", {})
    message = event.get("message", {})
    raw_content = message.get("content", "")
    text = _extract_text(raw_content)
    sender = event.get("sender", {}).get("sender_id", {})
    return FeishuMessage(
        text=text,
        chat_id=message.get("chat_id"),
        open_id=sender.get("open_id") or sender.get("user_id"),
    )


def extract_action(payload: dict[str, Any]) -> FeishuAction | None:
    event = payload.get("event", payload)
    action = event.get("action") or payload.get("action")
    if not isinstance(action, dict):
        return None
    value = action.get("value", {})
    if not isinstance(value, dict):
        return None

    alert_id = str(value.get("alert_id") or "")
    user_action = str(value.get("user_action") or "")
    if not alert_id or not user_action:
        return None

    operator = (
        event.get("operator", {}).get("operator_id", {}).get("open_id")
        or event.get("operator", {}).get("open_id")
        or "feishu_user"
    )
    feedback_reason = str(
        value.get("feedback_reason")
        or value.get("reason")
        or _default_feedback_reason(user_action)
    )
    evidence_frames = _extract_evidence_frames(value)
    return FeishuAction(
        alert_id=alert_id,
        user_action=user_action,
        feedback_reason=feedback_reason,
        operator=operator,
        evidence_frames=evidence_frames,
        evidence_frame_description=str(value.get("evidence_frame_description") or ""),
        point_area=str(value.get("point_area") or ""),
    )


def build_interactive_card(card: AlertCard) -> dict[str, Any]:
    return {
        "config": {"wide_screen_mode": True, "update_multi": True},
        "header": {
            "template": _risk_template(card.risk_level),
            "title": {"tag": "plain_text", "content": card.alert_type},
        },
        "elements": [
            _markdown(f"**点位/区域**：{card.point_area}"),
            _markdown(f"**时间范围**：{card.time_range}"),
            _markdown(f"**证据描述**：{card.evidence_frame_description}"),
            _markdown(f"**置信度**：{card.confidence}"),
            _markdown(f"**建议动作**：{card.suggested_action}"),
            _markdown(f"**备注**：{card.remark}"),
            {
                "tag": "action",
                "actions": [
                    _button("确认异常", "primary", card.alert_id, "confirm_abnormal"),
                    _button("标记误报", "danger", card.alert_id, "mark_false_positive"),
                    _button("继续追问", "default", card.alert_id, "continue_asking"),
                    _button(
                        "查看证据图片",
                        "default",
                        card.alert_id,
                        "show_evidence_frame",
                        {
                            "evidence_frames": card.evidence_frames,
                            "evidence_frame_description": card.evidence_frame_description,
                            "point_area": card.point_area,
                        },
                    ),
                ],
            },
        ],
    }


def build_card_action_response(
    alert_id: str,
    user_action: str,
    operator: str,
    feedback_reason: str,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Return a Feishu card callback response with visible click feedback."""

    spec = _action_result_spec(user_action)
    result_card = build_action_result_card(
        alert_id=alert_id,
        user_action=user_action,
        operator=operator,
        feedback_reason=feedback_reason,
        created_at=created_at,
    )
    return {
        "toast": {
            "type": spec["toast_type"],
            "content": spec["toast"],
        },
        "card": {
            "type": "raw",
            "data": result_card,
        },
    }


def build_action_result_card(
    alert_id: str,
    user_action: str,
    operator: str,
    feedback_reason: str,
    created_at: str | None = None,
) -> dict[str, Any]:
    spec = _action_result_spec(user_action)
    elements = [
        _markdown(f"**告警 ID**：{alert_id or '-'}"),
        _markdown(f"**处理结果**：{spec['result']}"),
        _markdown(f"**处理人**：{operator or 'feishu_user'}"),
    ]
    if created_at:
        elements.append(_markdown(f"**处理时间**：{created_at}"))
    if feedback_reason:
        elements.append(_markdown(f"**处理说明**：{feedback_reason}"))
    elements.append(_markdown(f"**闭环状态**：{spec['status']}"))
    return {
        "config": {"wide_screen_mode": True, "update_multi": True},
        "header": {
            "template": spec["template"],
            "title": {"tag": "plain_text", "content": spec["title"]},
        },
        "elements": elements,
    }


def build_evidence_response(
    alert_id: str,
    operator: str,
    evidence_frames: list[str],
    evidence_frame_description: str,
    point_area: str,
    public_base_url: str | None = None,
) -> dict[str, Any]:
    evidence_card = build_evidence_card(
        alert_id=alert_id,
        operator=operator,
        evidence_frames=evidence_frames,
        evidence_frame_description=evidence_frame_description,
        point_area=point_area,
        public_base_url=public_base_url,
    )
    return {
        "toast": {
            "type": "info",
            "content": "已展示本次判断使用的证据图片",
        },
        "card": {
            "type": "raw",
            "data": evidence_card,
        },
    }


def build_evidence_card(
    alert_id: str,
    operator: str,
    evidence_frames: list[str],
    evidence_frame_description: str,
    point_area: str,
    public_base_url: str | None = None,
) -> dict[str, Any]:
    primary_frame = evidence_frames[0] if evidence_frames else ""
    image_url = _asset_url(primary_frame, public_base_url) if primary_frame else ""
    elements = [
        _markdown(f"**告警 ID**：{alert_id or '-'}"),
        _markdown(f"**点位/区域**：{point_area or '-'}"),
        _markdown(f"**证据图片**：{primary_frame or '本次告警未记录证据帧'}"),
        _markdown(f"**证据说明**：{evidence_frame_description or '-'}"),
        _markdown(f"**查看人**：{operator or 'feishu_user'}"),
    ]
    if image_url:
        elements.append(_markdown(f"**公网图片地址**：[打开原图]({image_url})"))
    else:
        elements.append(
            _markdown("**公网图片地址**：未配置 `FEISHU_PUBLIC_BASE_URL`，飞书端暂不能直接打开本地图片。")
        )

    actions = [
        _button("确认异常", "primary", alert_id, "confirm_abnormal"),
        _button("标记误报", "danger", alert_id, "mark_false_positive"),
        _button("继续追问", "default", alert_id, "continue_asking"),
    ]
    if image_url:
        actions.insert(0, _url_button("打开原图", "default", image_url))
    elements.append({"tag": "action", "actions": actions})

    return {
        "config": {"wide_screen_mode": True, "update_multi": True},
        "header": {
            "template": "blue",
            "title": {"tag": "plain_text", "content": "证据图片"},
        },
        "elements": elements,
    }


class FeishuClient:
    def __init__(
        self,
        app_id: str | None = None,
        app_secret: str | None = None,
        api_base: str = FEISHU_API_BASE,
    ) -> None:
        self.app_id = app_id or os.getenv("FEISHU_APP_ID")
        self.app_secret = app_secret or os.getenv("FEISHU_APP_SECRET")
        self.api_base = api_base.rstrip("/")
        self._tenant_access_token: str | None = None

    def enabled(self) -> bool:
        return bool(self.app_id and self.app_secret)

    def send_interactive_card(
        self,
        receive_id: str,
        card: AlertCard,
        receive_id_type: str = "chat_id",
    ) -> dict[str, Any]:
        token = self.tenant_access_token()
        payload = {
            "receive_id": receive_id,
            "msg_type": "interactive",
            "content": json.dumps(build_interactive_card(card), ensure_ascii=False),
        }
        return self._request_json(
            "POST",
            f"{self.api_base}/im/v1/messages?receive_id_type={receive_id_type}",
            payload,
            token=token,
        )

    def send_text(
        self,
        receive_id: str,
        text: str,
        receive_id_type: str = "chat_id",
    ) -> dict[str, Any]:
        token = self.tenant_access_token()
        payload = {
            "receive_id": receive_id,
            "msg_type": "text",
            "content": json.dumps({"text": text}, ensure_ascii=False),
        }
        return self._request_json(
            "POST",
            f"{self.api_base}/im/v1/messages?receive_id_type={receive_id_type}",
            payload,
            token=token,
        )

    def tenant_access_token(self) -> str:
        if self._tenant_access_token:
            return self._tenant_access_token
        if not self.enabled():
            raise RuntimeError("FEISHU_APP_ID and FEISHU_APP_SECRET are required.")
        payload = {"app_id": self.app_id, "app_secret": self.app_secret}
        response = self._request_json(
            "POST",
            f"{self.api_base}/auth/v3/tenant_access_token/internal",
            payload,
        )
        token = response.get("tenant_access_token")
        if not token:
            raise RuntimeError(f"Feishu token response missing token: {response}")
        self._tenant_access_token = str(token)
        return self._tenant_access_token

    def _request_json(
        self,
        method: str,
        url: str,
        payload: dict[str, Any],
        token: str | None = None,
    ) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json; charset=utf-8"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Feishu API error {exc.code}: {detail}") from exc


def _extract_text(raw_content: str) -> str:
    try:
        content = json.loads(raw_content)
    except json.JSONDecodeError:
        return raw_content
    if isinstance(content, dict):
        return str(content.get("text") or content.get("content") or "")
    return str(content)


def _looks_like_message_event(payload: dict[str, Any]) -> bool:
    return "message" in payload.get("event", {})


def _risk_template(risk_level: str) -> str:
    return {
        "high": "red",
        "medium": "orange",
        "low": "yellow",
        "normal": "green",
    }.get(risk_level, "blue")


def _markdown(content: str) -> dict[str, Any]:
    return {"tag": "markdown", "content": content}


def _button(
    text: str,
    button_type: str,
    alert_id: str,
    user_action: str,
    extra_value: dict[str, Any] | None = None,
) -> dict[str, Any]:
    value = {
        "alert_id": alert_id,
        "user_action": user_action,
        "feedback_reason": text,
    }
    if extra_value:
        value.update(extra_value)
    return {
        "tag": "button",
        "text": {"tag": "plain_text", "content": text},
        "type": button_type,
        "value": value,
    }


def _url_button(text: str, button_type: str, url: str) -> dict[str, Any]:
    return {
        "tag": "button",
        "text": {"tag": "plain_text", "content": text},
        "type": button_type,
        "url": url,
    }


def _default_feedback_reason(user_action: str) -> str:
    if user_action == "mark_false_positive":
        return "用户在飞书卡片中标记误报。"
    if user_action == "confirm_abnormal":
        return "用户在飞书卡片中确认异常。"
    if user_action == "show_evidence_frame":
        return "用户在飞书卡片中查看证据图片。"
    return "用户在飞书卡片中继续追问。"


def _action_result_spec(user_action: str) -> dict[str, str]:
    if user_action == "confirm_abnormal":
        return {
            "title": "已确认异常",
            "template": "green",
            "toast_type": "success",
            "toast": "已记录：确认异常",
            "result": "确认该告警为真实异常。",
            "status": "已写入 feedback log，作为正例样本保留。",
        }
    if user_action == "mark_false_positive":
        return {
            "title": "已标记误报",
            "template": "orange",
            "toast_type": "warning",
            "toast": "已记录：误报样本",
            "result": "确认该告警为误报。",
            "status": "已写入 feedback log 和 bad case 表，进入后续复盘。",
        }
    if user_action == "continue_asking":
        return {
            "title": "继续追问",
            "template": "blue",
            "toast_type": "info",
            "toast": "请在群里继续追问该告警",
            "result": "未改变告警状态，等待人工继续追问。",
            "status": "已返回追问提示；可直接在群里补充问题。",
        }
    return {
        "title": "操作已记录",
        "template": "blue",
        "toast_type": "info",
        "toast": "按钮操作已收到",
        "result": f"收到按钮动作：{user_action}",
        "status": "已记录回调，等待人工复盘。",
    }


def _extract_evidence_frames(value: dict[str, Any]) -> list[str]:
    raw_frames = value.get("evidence_frames")
    if isinstance(raw_frames, list):
        return [str(frame) for frame in raw_frames if frame]
    if isinstance(raw_frames, str) and raw_frames:
        return [raw_frames]
    raw_frame = value.get("evidence_frame")
    if raw_frame:
        return [str(raw_frame)]
    return []


def _asset_url(asset_path: str, public_base_url: str | None) -> str:
    if not public_base_url:
        return ""
    normalized_base = public_base_url.rstrip("/")
    quoted_path = urllib.parse.quote(asset_path.lstrip("/"), safe="/")
    return f"{normalized_base}/{quoted_path}"
