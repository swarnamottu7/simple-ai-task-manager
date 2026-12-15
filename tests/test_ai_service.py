import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import ai_service


class AITaskCaptureTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 15, 9, 30)


    @patch("ai_service.urlopen")
    def test_http_client_uses_json_mode_and_parses_response(self, mock_urlopen):
        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, exc_type, exc, tb):
                return False
            def read(self):
                import json
                return json.dumps({
                    "choices": [{"message": {"content": json.dumps({"ok": True})}}]
                }).encode("utf-8")

        mock_urlopen.return_value = FakeResponse()
        result = ai_service.call_groq_json("system", "user", api_key="test-key")
        request = mock_urlopen.call_args.args[0]
        import json
        sent = json.loads(request.data.decode("utf-8"))
        self.assertEqual(result, {"ok": True})
        self.assertEqual(sent["response_format"], {"type": "json_object"})
        self.assertEqual(sent["model"], ai_service.DEFAULT_GROQ_MODEL)
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")

    @patch("ai_service.get_groq_api_key", return_value=None)
    def test_local_capture_extracts_deadline_importance_and_duration(self, _mock_key):
        result = ai_service.extract_tasks_from_text(
            "I need to finish my Python assignment by tomorrow evening. "
            "It is very important and will take around 3 hours.",
            now=self.now,
        )
        self.assertEqual(result["provider"], "Local fallback")
        task = result["tasks"][0]
        self.assertIn("Python assignment", task["title"])
        self.assertEqual(task["importance"], "High")
        self.assertEqual(task["duration_minutes"], 180)
        self.assertEqual(datetime.fromisoformat(task["deadline"]).date(), self.now.date() + timedelta(days=1))

    @patch("ai_service.get_groq_api_key", return_value=None)
    def test_local_capture_accepts_multiple_lines(self, _mock_key):
        result = ai_service.extract_tasks_from_text(
            "Submit lab report by tomorrow\nPrepare slides in 3 days",
            now=self.now,
        )
        self.assertEqual(len(result["tasks"]), 2)
        self.assertIn("lab report", result["tasks"][0]["title"].lower())

    @patch("ai_service.get_groq_api_key", return_value=None)
    def test_empty_note_is_rejected(self, _mock_key):
        with self.assertRaises(ValueError):
            ai_service.extract_tasks_from_text("  ", now=self.now)

    @patch("ai_service.get_groq_api_key", return_value="fake-key")
    @patch("ai_service.call_groq_json")
    def test_groq_capture_normalizes_response(self, mock_call, _mock_key):
        mock_call.return_value = {
            "tasks": [{
                "title": "Prepare demo", "description": "Build demo flow", "importance": "high",
                "duration_minutes": 45, "deadline_iso": "2026-12-16T17:00",
                "category": "College", "assumptions": [],
            }],
            "message": "Please confirm the deadline.",
        }
        result = ai_service.extract_tasks_from_text("Prepare demo tomorrow", now=self.now)
        self.assertEqual(result["provider"], "Groq AI")
        self.assertEqual(result["tasks"][0]["importance"], "High")
        self.assertEqual(result["tasks"][0]["duration_minutes"], 45)


class AITaskBreakdownTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 15, 9, 30)
        self.task = {
            "id": 7, "title": "Complete database assignment", "description": "SQLite project",
            "importance": "High", "duration_minutes": 180,
            "deadline": "2026-12-20T17:00", "status": "Pending",
        }

    @patch("ai_service.get_groq_api_key", return_value=None)
    def test_fallback_breakdown_returns_actionable_subtasks(self, _mock_key):
        result = ai_service.break_down_task(self.task, now=self.now)
        self.assertEqual(result["provider"], "Local fallback")
        self.assertGreaterEqual(len(result["subtasks"]), 3)
        self.assertTrue(all(item["title"].strip() for item in result["subtasks"]))
        self.assertTrue(all(5 <= item["duration_minutes"] <= 720 for item in result["subtasks"]))

    @patch("ai_service.get_groq_api_key", return_value="fake-key")
    @patch("ai_service.call_groq_json")
    def test_groq_breakdown_uses_valid_subtasks(self, mock_call, _mock_key):
        mock_call.return_value = {"subtasks": [
            {"title": "Review requirements", "description": "Read brief", "duration_minutes": 30, "importance": "High"},
            {"title": "Implement schema", "description": "Create tables", "duration_minutes": 60, "importance": "High"},
            {"title": "Test queries", "description": "Verify behavior", "duration_minutes": 45, "importance": "Medium"},
        ]}
        result = ai_service.break_down_task(self.task, now=self.now)
        self.assertEqual(result["provider"], "Groq AI")
        self.assertEqual(len(result["subtasks"]), 3)

    def test_subtask_deadlines_are_bounded_by_parent_deadline(self):
        parent_deadline = datetime(2026, 12, 20, 17, 0)
        dates = [
            ai_service.suggest_subtask_deadline(parent_deadline, i, 4, now=self.now)
            for i in range(4)
        ]
        self.assertTrue(all(self.now.date() <= item.date() <= parent_deadline.date() for item in dates))
        self.assertEqual(dates, sorted(dates))


if __name__ == "__main__":
    unittest.main()
