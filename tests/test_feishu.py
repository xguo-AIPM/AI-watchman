import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ai_watchman.feishu import (
    build_card_action_response,
    build_evidence_response,
    build_interactive_card,
    parse_event_payload,
)
from ai_watchman.feishu_server import FeishuWebhookApp
from ai_watchman.models import AlertCard
from ai_watchman.storage import read_jsonl


class FeishuAdapterTest(unittest.TestCase):
    def test_parse_message_event(self) -> None:
        payload = {
            "header": {"event_type": "im.message.receive_v1"},
            "event": {
                "sender": {"sender_id": {"open_id": "ou_x"}},
                "message": {
                    "chat_id": "oc_x",
                    "content": '{"text":"现在后厨有没有安全隐患？"}',
                },
            },
        }
        parsed = parse_event_payload(payload)
        self.assertEqual(parsed["type"], "message")
        self.assertEqual(parsed["message"].text, "现在后厨有没有安全隐患？")
        self.assertEqual(parsed["message"].chat_id, "oc_x")

    def test_build_interactive_card_has_actions(self) -> None:
        card = AlertCard(
            alert_id="alert_1",
            alert_type="疑似未戴帽/口罩",
            point_area="后厨 01 / ROI",
            time_range="当前",
            evidence_frame_description="有人未佩戴口罩。",
            confidence="中，0.74",
            suggested_action="请现场确认。",
            buttons=["确认异常", "标记误报", "继续追问"],
            remark="进入巡检摘要。",
            risk_level="medium",
            evidence_frames=["assets/samples/kitchen_entrance/entrance.jpg"],
        )
        payload = build_interactive_card(card)
        actions = payload["elements"][-1]["actions"]
        self.assertEqual(actions[0]["value"]["alert_id"], "alert_1")
        self.assertEqual(actions[1]["value"]["user_action"], "mark_false_positive")
        evidence_action = actions[-1]
        self.assertEqual(evidence_action["value"]["user_action"], "show_evidence_frame")
        self.assertEqual(
            evidence_action["value"]["evidence_frames"],
            ["assets/samples/kitchen_entrance/entrance.jpg"],
        )

    def test_parse_evidence_action_payload(self) -> None:
        parsed = parse_event_payload(
            {
                "event": {
                    "operator": {"operator_id": {"open_id": "ou_demo"}},
                    "action": {
                        "value": {
                            "alert_id": "alert_1",
                            "user_action": "show_evidence_frame",
                            "evidence_frames": [
                                "assets/samples/kitchen_entrance/entrance.jpg"
                            ],
                            "evidence_frame_description": "入口有人员未戴口罩。",
                            "point_area": "后厨 01 / 入口 ROI",
                        }
                    },
                }
            }
        )
        self.assertEqual(parsed["type"], "card_action")
        action = parsed["action"]
        self.assertEqual(action.user_action, "show_evidence_frame")
        self.assertEqual(
            action.evidence_frames,
            ["assets/samples/kitchen_entrance/entrance.jpg"],
        )

    def test_evidence_response_includes_public_image_link(self) -> None:
        response = build_evidence_response(
            alert_id="alert_1",
            operator="ou_demo",
            evidence_frames=["assets/samples/kitchen_entrance/entrance.jpg"],
            evidence_frame_description="入口有人员未戴口罩。",
            point_area="后厨 01 / 入口 ROI",
            public_base_url="https://watchman.example.com",
        )
        card = response["card"]["data"]
        self.assertEqual(card["header"]["title"]["content"], "证据图片")
        actions = card["elements"][-1]["actions"]
        self.assertEqual(actions[0]["url"], "https://watchman.example.com/assets/samples/kitchen_entrance/entrance.jpg")
        self.assertEqual(actions[1]["value"]["user_action"], "confirm_abnormal")

    def test_card_action_response_updates_visible_card_state(self) -> None:
        response = build_card_action_response(
            alert_id="alert_1",
            user_action="mark_false_positive",
            operator="ou_demo",
            feedback_reason="现场确认该告警为误报。",
            created_at="2026-04-19T09:30:00+00:00",
        )
        self.assertEqual(response["toast"]["type"], "warning")
        self.assertEqual(response["card"]["type"], "raw")
        result_card = response["card"]["data"]
        self.assertEqual(result_card["header"]["title"]["content"], "已标记误报")
        self.assertNotEqual(result_card["elements"][-1].get("tag"), "action")

    def test_continue_asking_card_action_gets_visible_response(self) -> None:
        response = build_card_action_response(
            alert_id="alert_1",
            user_action="continue_asking",
            operator="ou_demo",
            feedback_reason="用户在飞书卡片中继续追问。",
        )
        self.assertEqual(response["toast"]["type"], "info")
        self.assertEqual(
            response["card"]["data"]["header"]["title"]["content"],
            "继续追问",
        )

    def test_webhook_message_and_card_action(self) -> None:
        with TemporaryDirectory() as tmp:
            app = FeishuWebhookApp(annotator_name="mock", send_to_feishu=False)
            app.agent.log_dir = Path(tmp)
            message_response = app.handle_payload(
                {
                    "header": {"event_type": "im.message.receive_v1"},
                    "event": {
                        "sender": {"sender_id": {"open_id": "ou_demo"}},
                        "message": {
                            "chat_id": "oc_demo",
                            "content": '{"text":"现在后厨有没有安全隐患？"}',
                        },
                    },
                }
            )
            self.assertTrue(message_response["ok"])
            self.assertFalse(message_response["sent_to_feishu"])
            alert_id = message_response["agent_output"]["card"]["alert_id"]

            action_response = app.handle_payload(
                {
                    "event": {
                        "operator": {"operator_id": {"open_id": "ou_demo"}},
                        "action": {
                            "value": {
                                "alert_id": alert_id,
                                "user_action": "mark_false_positive",
                                "feedback_reason": "测试误报回调。",
                            }
                        },
                    }
                }
            )
            self.assertEqual(action_response["toast"]["type"], "warning")
            self.assertEqual(
                action_response["card"]["data"]["header"]["title"]["content"],
                "已标记误报",
            )
            feedback = read_jsonl(Path(tmp) / "feedback.jsonl")
            self.assertEqual(feedback[-1]["alert_id"], alert_id)
            self.assertEqual(feedback[-1]["operator"], "ou_demo")
            metrics = read_jsonl(Path(tmp) / "metrics.jsonl")
            self.assertTrue(
                any(record["stage"] == "card_action_handled" for record in metrics)
            )

    def test_webhook_evidence_action_returns_evidence_card(self) -> None:
        with TemporaryDirectory() as tmp:
            app = FeishuWebhookApp(annotator_name="mock", send_to_feishu=False)
            app.agent.log_dir = Path(tmp)
            app.public_base_url = "https://watchman.example.com"
            response = app.handle_payload(
                {
                    "event": {
                        "operator": {"operator_id": {"open_id": "ou_demo"}},
                        "action": {
                            "value": {
                                "alert_id": "alert_1",
                                "user_action": "show_evidence_frame",
                                "evidence_frames": [
                                    "assets/samples/kitchen_entrance/entrance.jpg"
                                ],
                                "evidence_frame_description": "入口有人员未戴口罩。",
                                "point_area": "后厨 01 / 入口 ROI",
                            }
                        },
                    }
                }
            )
            self.assertEqual(response["toast"]["type"], "info")
            self.assertEqual(
                response["card"]["data"]["header"]["title"]["content"],
                "证据图片",
            )
            self.assertFalse((Path(tmp) / "feedback.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
