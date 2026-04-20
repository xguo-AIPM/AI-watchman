import unittest
from ai_watchman.storage import read_jsonl
from pathlib import Path
from tempfile import TemporaryDirectory

from ai_watchman.agent import AIWatchmanAgent
from ai_watchman.tools import parse_intent


class AgentSmokeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.agent = AIWatchmanAgent(log_dir=Path(self.temp_dir.name))

    def test_parse_stove_query(self) -> None:
        intent = parse_intent("帮我看灶台区域是否异常。")
        self.assertEqual(intent.camera_hint, "stove_fire_03")
        self.assertIn("open_flame_unattended", intent.event_hints)

    def test_broad_query_returns_alert_card(self) -> None:
        output = self.agent.run_query("现在后厨有没有安全隐患？")
        self.assertEqual(output["type"], "alert_card")
        self.assertEqual(output["annotator"], "mock")
        card = output["card"]
        self.assertIn("alert_id", card)
        self.assertIn(card["risk_level"], {"high", "medium", "low", "normal"})
        self.assertIn("确认异常", card["buttons"])
        self.assertIn("标记误报", card["buttons"])

    def test_query_persists_frame_annotations(self) -> None:
        self.agent.run_query("帮我看灶台区域是否异常。")
        annotations = read_jsonl(Path(self.temp_dir.name) / "frame_annotations.jsonl")
        self.assertEqual(len(annotations), 1)
        annotation = annotations[0]
        self.assertEqual(annotation["source"], "mock")
        self.assertEqual(annotation["camera_id"], "stove_fire_03")
        self.assertEqual(annotation["event_candidates"], [])

    def test_query_records_metrics(self) -> None:
        self.agent.run_query("现在后厨有没有安全隐患？")
        metrics = read_jsonl(Path(self.temp_dir.name) / "metrics.jsonl")
        stages = {record["stage"] for record in metrics}
        self.assertIn("frames_annotated", stages)
        self.assertIn("events_detected", stages)
        self.assertIn("query_completed", stages)

    def test_feedback_records_bad_case(self) -> None:
        alert = self.agent.run_query("帮我看灶台区域是否异常。")
        alert_id = alert["card"]["alert_id"]
        feedback = self.agent.record_feedback(
            alert_id=alert_id,
            user_action="mark_false_positive",
            feedback_reason="画面里有人但被遮挡。",
        )
        self.assertEqual(feedback["type"], "feedback_recorded")
        self.assertEqual(feedback["feedback"]["alert_id"], alert_id)
        self.assertEqual(feedback["feedback"]["user_action"], "mark_false_positive")


if __name__ == "__main__":
    unittest.main()
