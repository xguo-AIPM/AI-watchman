"""Command line demo for AI Watchman."""

from __future__ import annotations

import argparse
import json
from typing import Any

from .agent import AIWatchmanAgent


def main() -> None:
    parser = argparse.ArgumentParser(description="AI Watchman local MVP demo")
    subparsers = parser.add_subparsers(dest="command", required=True)

    query_parser = subparsers.add_parser("query", help="Run a natural-language query")
    query_parser.add_argument("text", help="User query, for example: 现在后厨有没有安全隐患？")
    query_parser.add_argument(
        "--annotator",
        choices=["mock", "qwen"],
        default="mock",
        help="Frame annotation provider. Use qwen for local Qwen3-VL. Default: mock",
    )

    feedback_parser = subparsers.add_parser("feedback", help="Record feedback for an alert")
    feedback_parser.add_argument("alert_id", help="Alert id, or latest")
    feedback_parser.add_argument(
        "action",
        choices=["confirm_abnormal", "mark_false_positive"],
        help="Feedback action",
    )
    feedback_parser.add_argument("reason", help="Feedback reason")

    serve_parser = subparsers.add_parser(
        "serve-feishu",
        help="Run the B2 Feishu-compatible webhook server",
    )
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8787)
    serve_parser.add_argument(
        "--annotator",
        choices=["mock", "qwen"],
        default="mock",
        help="Frame annotation provider for webhook events. Default: mock",
    )

    send_parser = subparsers.add_parser(
        "test-feishu-send",
        help="Send a plain text message to a Feishu chat_id for diagnostics",
    )
    send_parser.add_argument("chat_id", help="Feishu chat_id, for example oc_xxx")
    send_parser.add_argument(
        "--text",
        default="AI Watchman 飞书发送测试：如果你看到这条消息，机器人发送权限正常。",
    )

    args = parser.parse_args()
    if args.command == "query":
        agent = AIWatchmanAgent(annotator_name=args.annotator)
        output = agent.run_query(args.text)
    elif args.command == "feedback":
        agent = AIWatchmanAgent()
        alert_id = _resolve_alert_id(args.alert_id)
        output = agent.record_feedback(
            alert_id=alert_id,
            user_action=args.action,
            feedback_reason=args.reason,
        )
    elif args.command == "serve-feishu":
        from .feishu_server import run_server

        run_server(args.host, args.port, args.annotator)
        return
    else:
        from .feishu import FeishuClient

        output = FeishuClient().send_text(args.chat_id, args.text)

    print_json(output)


def print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


def _resolve_alert_id(value: str) -> str:
    if value != "latest":
        return value
    from .storage import latest_alert_id

    alert_id = latest_alert_id()
    if not alert_id:
        raise SystemExit("No alert has been created yet.")
    return alert_id


if __name__ == "__main__":
    main()
