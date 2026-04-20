"""Minimal Feishu webhook server for B2."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from .agent import AIWatchmanAgent
from .feishu import (
    FeishuClient,
    build_card_action_response,
    build_evidence_response,
    build_interactive_card,
    parse_event_payload,
)
from .metrics import MetricsRecorder
from .models import AlertCard
from .storage import LOG_DIR, append_jsonl, latest_alert_id


class FeishuWebhookApp:
    def __init__(
        self,
        annotator_name: str = "mock",
        send_to_feishu: bool | None = None,
    ) -> None:
        self.agent = AIWatchmanAgent(annotator_name=annotator_name)
        self.client = FeishuClient()
        self.send_to_feishu = (
            send_to_feishu
            if send_to_feishu is not None
            else os.getenv("FEISHU_ENABLE_SEND") == "1"
        )
        self.public_base_url = os.getenv("FEISHU_PUBLIC_BASE_URL", "").strip()

    def handle_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        parsed = parse_event_payload(payload)
        _log_feishu_event(
            "payload_received",
            event_type=parsed["type"],
            raw_event_type=parsed.get("raw_event_type"),
        )
        event_type = parsed["type"]
        if event_type == "challenge":
            _log_feishu_event("challenge_returned")
            return {"challenge": parsed["challenge"]}
        if event_type == "message":
            return self._handle_message(parsed["message"])
        if event_type == "card_action":
            return self._handle_card_action(parsed["action"])
        return {"ok": True, "type": "ignored", "event": parsed}

    def _handle_message(self, message: Any) -> dict[str, Any]:
        _log_feishu_event(
            "message_received",
            chat_id=message.chat_id,
            open_id=message.open_id,
            text=message.text,
            send_enabled=self.send_to_feishu,
            client_enabled=self.client.enabled(),
        )
        output = self.agent.run_query(message.text)
        card_obj = _card_obj_from_dict(output["card"])
        feishu_card = build_interactive_card(card_obj)
        sent = False
        send_result: dict[str, Any] | None = None
        send_error: dict[str, str] | None = None
        if self.send_to_feishu and message.chat_id and self.client.enabled():
            try:
                send_result = self.client.send_interactive_card(message.chat_id, card_obj)
                sent = True
                _log_feishu_event(
                    "card_send_success",
                    chat_id=message.chat_id,
                    alert_id=card_obj.alert_id,
                    response=send_result,
                )
            except Exception as exc:
                send_error = {
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                }
                _log_feishu_event(
                    "card_send_error",
                    chat_id=message.chat_id,
                    alert_id=card_obj.alert_id,
                    **send_error,
                )
        else:
            _log_feishu_event(
                "card_send_skipped",
                chat_id=message.chat_id,
                alert_id=card_obj.alert_id,
                send_enabled=self.send_to_feishu,
                client_enabled=self.client.enabled(),
            )
        return {
            "ok": True,
            "type": "message_handled",
            "sent_to_feishu": sent,
            "send_result": send_result,
            "send_error": send_error,
            "agent_output": output,
            "feishu_card": feishu_card,
        }

    def _handle_card_action(self, action: Any) -> dict[str, Any]:
        metrics = MetricsRecorder(self.agent.log_dir)
        stage_start = metrics.start()
        if action.user_action == "show_evidence_frame":
            response = build_evidence_response(
                alert_id=action.alert_id,
                operator=action.operator,
                evidence_frames=action.evidence_frames,
                evidence_frame_description=action.evidence_frame_description,
                point_area=action.point_area,
                public_base_url=self.public_base_url,
            )
            _log_feishu_event(
                "card_action_evidence",
                alert_id=action.alert_id,
                user_action=action.user_action,
                operator=action.operator,
                evidence_frames=action.evidence_frames,
                public_base_url_configured=bool(self.public_base_url),
            )
            metrics.record(
                "card_action_handled",
                stage_start,
                alert_id=action.alert_id,
                user_action=action.user_action,
                visual_response=True,
                feedback_recorded=False,
                evidence_frame_count=len(action.evidence_frames),
            )
            return response
        if action.user_action == "continue_asking":
            response = build_card_action_response(
                alert_id=action.alert_id,
                user_action=action.user_action,
                feedback_reason=action.feedback_reason,
                operator=action.operator,
                created_at=_utc_now(),
            )
            _log_feishu_event(
                "card_action_response",
                alert_id=action.alert_id,
                user_action=action.user_action,
                operator=action.operator,
                visual_response=True,
                response="toast_card",
            )
            metrics.record(
                "card_action_handled",
                stage_start,
                alert_id=action.alert_id,
                user_action=action.user_action,
                visual_response=True,
                feedback_recorded=False,
            )
            return response
        feedback = self.agent.record_feedback(
            alert_id=action.alert_id or latest_alert_id() or "",
            user_action=action.user_action,
            feedback_reason=action.feedback_reason,
            operator=action.operator,
        )
        _log_feishu_event(
            "card_action_feedback",
            alert_id=action.alert_id,
            user_action=action.user_action,
            operator=action.operator,
        )
        feedback_record = feedback.get("feedback", {})
        response = build_card_action_response(
            alert_id=str(feedback_record.get("alert_id") or action.alert_id),
            user_action=action.user_action,
            feedback_reason=str(
                feedback_record.get("feedback_reason") or action.feedback_reason
            ),
            operator=str(feedback_record.get("operator") or action.operator),
            created_at=str(feedback_record.get("created_at") or ""),
        )
        _log_feishu_event(
            "card_action_response",
            alert_id=action.alert_id,
            user_action=action.user_action,
            operator=action.operator,
            visual_response=True,
            response="toast_card",
        )
        metrics.record(
            "card_action_handled",
            stage_start,
            alert_id=action.alert_id,
            user_action=action.user_action,
            visual_response=True,
            feedback_recorded=True,
        )
        return response


class _Handler(BaseHTTPRequestHandler):
    app: FeishuWebhookApp

    def do_POST(self) -> None:  # noqa: N802
        if self.path not in {"/feishu/events", "/"}:
            self._write_json({"ok": False, "error": "not_found"}, status=404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length).decode("utf-8")
        try:
            payload = json.loads(raw_body or "{}")
            response = self.app.handle_payload(payload)
        except Exception as exc:
            self._write_json(
                {"ok": False, "error_type": type(exc).__name__, "error": str(exc)},
                status=500,
            )
            return
        self._write_json(response)

    def do_GET(self) -> None:  # noqa: N802
        parsed_path = urlparse(self.path).path
        if parsed_path.startswith("/assets/samples/"):
            self._write_asset(parsed_path)
            return
        self._write_json({"ok": True, "service": "ai-watchman-feishu-b2"})

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _write_json(self, payload: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _write_asset(self, request_path: str) -> None:
        project_root = Path(__file__).resolve().parents[1]
        asset_root = (project_root / "assets" / "samples").resolve()
        relative_path = unquote(request_path.lstrip("/"))
        resolved_path = (project_root / relative_path).resolve()
        if asset_root not in resolved_path.parents and resolved_path != asset_root:
            self._write_json({"ok": False, "error": "asset_forbidden"}, status=403)
            return
        if not resolved_path.is_file():
            self._write_json({"ok": False, "error": "asset_not_found"}, status=404)
            return
        content_type = mimetypes.guess_type(str(resolved_path))[0] or "application/octet-stream"
        body = resolved_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def run_server(host: str, port: int, annotator_name: str) -> None:
    _Handler.app = FeishuWebhookApp(annotator_name=annotator_name)
    server = ThreadingHTTPServer((host, port), _Handler)
    print(f"AI Watchman Feishu B2 server listening on http://{host}:{port}/feishu/events")
    if _Handler.app.public_base_url:
        print(f"Evidence image public base URL: {_Handler.app.public_base_url}")
    else:
        print("Evidence image public base URL is not configured.")
    print("Feishu diagnostics: data/logs/feishu_events.jsonl")
    server.serve_forever()


def main() -> None:
    parser = argparse.ArgumentParser(description="AI Watchman Feishu webhook server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--annotator", choices=["mock", "qwen"], default="mock")
    args = parser.parse_args()
    run_server(args.host, args.port, args.annotator)


def _card_obj_from_dict(card: dict[str, Any]) -> AlertCard:
    return AlertCard(
        alert_id=card["alert_id"],
        alert_type=card["alert_type"],
        point_area=card["point_area"],
        time_range=card["time_range"],
        evidence_frame_description=card["evidence_frame_description"],
        confidence=card["confidence"],
        suggested_action=card["suggested_action"],
        buttons=card["buttons"],
        remark=card["remark"],
        risk_level=card["risk_level"],
        evidence_frames=card.get("evidence_frames", []),
    )


def _log_feishu_event(stage: str, **fields: Any) -> None:
    record = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "stage": stage,
        **fields,
    }
    append_jsonl(LOG_DIR / "feishu_events.jsonl", record)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


if __name__ == "__main__":
    main()
