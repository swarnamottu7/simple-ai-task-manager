
import unittest
from datetime import date, datetime, time, timedelta
from scheduler import generate_schedule


def task(task_id, title, importance, deadline, duration, status="Pending"):
    return {
        "id": task_id, "title": title, "importance": importance,
        "deadline": deadline.isoformat(timespec="minutes"),
        "duration_minutes": duration, "status": status,
    }


class SchedulerTests(unittest.TestCase):
    def test_schedule_respects_window_buffer_and_ranking(self):
        plan_day = date(2030, 4, 1)
        now = datetime(2030, 3, 31, 9, 0)
        tasks = [
            task(1, "Low", "Low", datetime(2030, 4, 1, 16), 30),
            task(2, "High", "High", datetime(2030, 4, 1, 15), 60),
        ]
        result = generate_schedule(tasks, plan_day, time(9), time(12), 15, 7, now)
        self.assertEqual([row["Task"] for row in result["scheduled"]], ["High", "Low"])
        self.assertEqual(result["scheduled"][0]["Start"], "09:00 AM")
        self.assertEqual(result["scheduled"][1]["Start"], "10:15 AM")

    def test_schedule_for_today_never_starts_in_past(self):
        plan_day = date(2030, 4, 1)
        now = datetime(2030, 4, 1, 10, 20)
        tasks = [task(1, "Task", "High", datetime(2030, 4, 1, 18), 30)]
        result = generate_schedule(tasks, plan_day, time(9), time(12), now=now)
        self.assertEqual(result["scheduled"][0]["Start"], "10:20 AM")

    def test_completed_and_out_of_horizon_tasks_are_excluded(self):
        plan_day = date(2030, 4, 1)
        now = datetime(2030, 3, 31, 9)
        tasks = [
            task(1, "Completed", "High", datetime(2030, 4, 1, 15), 20, "Completed"),
            task(2, "Far future", "High", datetime(2030, 5, 1, 15), 20),
        ]
        result = generate_schedule(tasks, plan_day, time(9), time(12), horizon_days=7, now=now)
        self.assertEqual(result["scheduled"], [])
        self.assertEqual(result["candidate_count"], 0)

    def test_overdue_tasks_are_included_and_deadline_slip_is_flagged(self):
        plan_day = date(2030, 4, 1)
        now = datetime(2030, 4, 1, 9)
        tasks = [task(1, "Overdue", "High", datetime(2030, 3, 31, 10), 60)]
        result = generate_schedule(tasks, plan_day, time(9), time(12), now=now)
        self.assertEqual(result["scheduled"][0]["Deadline check"], "After deadline")

    def test_tasks_that_do_not_fit_are_reported(self):
        plan_day = date(2030, 4, 1)
        now = datetime(2030, 3, 31, 9)
        tasks = [task(1, "Long", "High", datetime(2030, 4, 1, 17), 180)]
        result = generate_schedule(tasks, plan_day, time(9), time(10), now=now)
        self.assertEqual(len(result["not_scheduled"]), 1)

    def test_invalid_window_raises(self):
        with self.assertRaises(ValueError):
            generate_schedule([], date.today(), time(17), time(9))

    def test_parent_with_subtasks_is_not_scheduled_as_extra_work(self):
        now = datetime(2030, 1, 1, 8, 0)
        parent = task(1, "Project container", "High", now + timedelta(days=2), 180)
        parent["child_count"] = 2
        child = task(2, "Project step", "Medium", now + timedelta(days=1), 30)
        result = generate_schedule(
            [parent, child], now.date(), time(9, 0), time(12, 0), now=now
        )
        self.assertEqual(result["candidate_count"], 1)
        self.assertEqual([item["Task"] for item in result["scheduled"]], ["Project step"])



if __name__ == "__main__":
    unittest.main()
