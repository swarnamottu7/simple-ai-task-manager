
import unittest
from datetime import datetime, timedelta
from agent import analyze_task, prioritize_tasks, recommend_next_task
from statistics_service import calculate_productivity_stats


def make_task(task_id, title, importance, deadline, status="Pending", duration=30):
    return {
        "id": task_id, "title": title, "description": "", "importance": importance,
        "duration_minutes": duration, "deadline": deadline.isoformat(timespec="minutes"),
        "status": status,
    }


class AgentTests(unittest.TestCase):
    def test_overdue_gets_overdue_flag_and_bonus(self):
        now = datetime(2030, 1, 1, 12, 0)
        result = analyze_task(make_task(1, "Late", "High", now - timedelta(hours=1)), now)
        self.assertTrue(result["is_overdue"])
        self.assertEqual(result["priority_score"], 115)
        self.assertEqual(result["urgency_label"], "Overdue")

    def test_urgency_bands(self):
        now = datetime(2030, 1, 1, 12, 0)
        checks = [
            (timedelta(hours=3), "Due within 6 hours", 40),
            (timedelta(hours=12), "Due within 24 hours", 30),
            (timedelta(days=2), "Due within 3 days", 20),
            (timedelta(days=5), "Due within 7 days", 10),
            (timedelta(days=10), "Deadline is more than 7 days away", 0),
        ]
        for delta, label, score in checks:
            with self.subTest(label=label):
                result = analyze_task(make_task(1, "Task", "Low", now + delta), now)
                self.assertEqual(result["urgency_label"], label)
                self.assertEqual(result["urgency_score"], score)

    def test_ranking_excludes_completed_and_recommends_highest(self):
        now = datetime(2030, 1, 1, 12, 0)
        tasks = [
            make_task(1, "Low due now", "Low", now + timedelta(hours=2)),
            make_task(2, "High due soon", "High", now + timedelta(hours=2)),
            make_task(3, "Completed critical", "High", now - timedelta(days=1), "Completed"),
        ]
        ranked = prioritize_tasks(tasks, now)
        self.assertEqual([x["title"] for x in ranked], ["High due soon", "Low due now"])
        self.assertEqual(recommend_next_task(tasks, now)["title"], "High due soon")


    def test_parent_with_subtasks_is_not_an_actionable_recommendation(self):
        now = datetime(2030, 1, 1, 12, 0)
        tasks = [
            {**make_task(1, "Project container", "High", now + timedelta(hours=1)), "child_count": 3},
            make_task(2, "First project step", "Medium", now + timedelta(days=1)),
        ]
        ranked = prioritize_tasks(tasks, now)
        self.assertEqual([task["title"] for task in ranked], ["First project step"])

    def test_stats(self):
        tasks = [
            {"status": "Completed", "duration_minutes": 25},
            {"status": "Pending", "duration_minutes": 60},
            {"status": "Pending", "duration_minutes": 180, "child_count": 2},
        ]
        stats = calculate_productivity_stats(tasks)
        self.assertEqual(stats["completion_rate"], 50.0)
        self.assertEqual(stats["remaining_minutes"], 60)
        self.assertEqual(stats["completed_minutes"], 25)
        self.assertEqual(stats["total_tasks"], 2)


if __name__ == "__main__":
    unittest.main()
