
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
import database


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.old_path = database.DB_PATH
        database.DB_PATH = Path(self.temp_dir.name) / "test.db"
        database.init_db()

    def tearDown(self):
        database.DB_PATH = self.old_path
        self.temp_dir.cleanup()

    def test_create_read_update_status_delete(self):
        deadline = datetime(2030, 5, 1, 12, 0)
        task_id = database.create_task("Assignment", "Write report", "High", 60, deadline)
        task = database.get_task(task_id)
        self.assertEqual(task["title"], "Assignment")
        self.assertEqual(task["status"], "Pending")
        self.assertEqual(len(database.list_tasks()), 1)

        database.update_task(task_id, "Updated assignment", "Final report", "Medium", 90, deadline)
        updated = database.get_task(task_id)
        self.assertEqual(updated["title"], "Updated assignment")
        self.assertEqual(updated["duration_minutes"], 90)

        database.set_task_status(task_id, "Completed")
        completed = database.get_task(task_id)
        self.assertEqual(completed["status"], "Completed")
        self.assertIsNotNone(completed["completed_at"])

        database.set_task_status(task_id, "Pending")
        reopened = database.get_task(task_id)
        self.assertEqual(reopened["status"], "Pending")
        self.assertIsNone(reopened["completed_at"])

        database.delete_task(task_id)
        self.assertIsNone(database.get_task(task_id))

    def test_validation_rejects_invalid_values(self):
        with self.assertRaises(ValueError):
            database.create_task("  ", "", "High", 30, datetime.now())
        with self.assertRaises(ValueError):
            database.create_task("X", "", "Urgent", 30, datetime.now())
        with self.assertRaises(ValueError):
            database.create_task("X", "", "High", 2, datetime.now())

    def test_missing_task_update_raises(self):
        with self.assertRaises(LookupError):
            database.set_task_status(999, "Completed")


    def test_subtasks_are_linked_to_parent_and_unlinked_if_parent_deleted(self):
        parent_id = database.create_task("Final project", "Main task", "High", 180, datetime(2030, 5, 1, 12, 0))
        child_id = database.create_task(
            "Write project outline", "First step", "High", 30,
            datetime(2030, 4, 28, 12, 0), parent_task_id=parent_id,
        )
        child = database.get_task(child_id)
        self.assertEqual(child["parent_task_id"], parent_id)
        listed_child = next(task for task in database.list_tasks() if task["id"] == child_id)
        self.assertEqual(listed_child["parent_title"], "Final project")

        database.delete_task(parent_id)
        after_delete = database.get_task(child_id)
        self.assertIsNone(after_delete["parent_task_id"])


    def test_parent_group_status_tracks_subtasks(self):
        parent_id = database.create_task("Course project", "", "High", 180, datetime(2030, 5, 1, 12, 0))
        first = database.create_task("Research", "", "High", 45, datetime(2030, 4, 28, 12, 0), parent_task_id=parent_id)
        second = database.create_task("Write report", "", "High", 90, datetime(2030, 4, 30, 12, 0), parent_task_id=parent_id)
        parent = database.get_task(parent_id)
        self.assertEqual(parent["status"], "Pending")
        self.assertEqual(parent["child_count"], 2)

        database.set_task_status(first, "Completed")
        self.assertEqual(database.get_task(parent_id)["status"], "Pending")
        database.set_task_status(second, "Completed")
        self.assertEqual(database.get_task(parent_id)["status"], "Completed")
        database.set_task_status(second, "Pending")
        self.assertEqual(database.get_task(parent_id)["status"], "Pending")

    def test_migrates_original_prototype_database(self):
        import sqlite3
        legacy_conn = sqlite3.connect(str(database.DB_PATH))
        legacy_conn.execute("DROP TABLE tasks")
        legacy_conn.execute("""CREATE TABLE tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT DEFAULT '',
            importance TEXT NOT NULL,
            duration_minutes INTEGER NOT NULL,
            deadline TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending',
            created_at TEXT NOT NULL
        )""")
        legacy_conn.execute(
            """INSERT INTO tasks
               (title, description, importance, duration_minutes, deadline, status, created_at)
               VALUES ('Legacy task', '', 'High', 30, '2030-05-01T12:00', 'Pending', '2030-04-01T09:00:00')"""
        )
        legacy_conn.commit()
        legacy_conn.close()

        database.init_db()
        migrated = database.list_tasks()[0]
        self.assertEqual(migrated["title"], "Legacy task")
        self.assertIn("updated_at", migrated)
        self.assertIn("completed_at", migrated)
        self.assertIn("parent_task_id", migrated)
        self.assertEqual(migrated["parent_task_id"], None)
        self.assertEqual(migrated["updated_at"], "2030-04-01T09:00:00")


if __name__ == "__main__":
    unittest.main()
