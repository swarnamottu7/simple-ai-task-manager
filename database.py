"""SQLite persistence layer for task data."""
from datetime import datetime
import os
from pathlib import Path
import sqlite3

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "data" / "tasks.db"
DB_PATH = Path(os.environ.get("TASK_MANAGER_DB", DEFAULT_DB_PATH))
VALID_IMPORTANCE = {"High", "Medium", "Low"}
VALID_STATUSES = {"Pending", "Completed"}


def get_connection():
    """Create a short-lived SQLite connection; callers own and close it."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(DB_PATH), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db():
    """Create the task table and safely add columns missing from older databases."""
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL CHECK(length(trim(title)) > 0),
                description TEXT NOT NULL DEFAULT '',
                importance TEXT NOT NULL CHECK(importance IN ('High','Medium','Low')),
                duration_minutes INTEGER NOT NULL CHECK(duration_minutes BETWEEN 5 AND 720),
                deadline TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Pending' CHECK(status IN ('Pending','Completed')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT,
                parent_task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL
            )
            """
        )
        # Backward-compatible migration for the first prototype's table.
        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(tasks)").fetchall()
        }
        migrations = {
            "updated_at": "ALTER TABLE tasks ADD COLUMN updated_at TEXT",
            "completed_at": "ALTER TABLE tasks ADD COLUMN completed_at TEXT",
            "parent_task_id": "ALTER TABLE tasks ADD COLUMN parent_task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL",
        }
        for column, statement in migrations.items():
            if column not in columns:
                connection.execute(statement)
        connection.execute(
            "UPDATE tasks SET updated_at = COALESCE(updated_at, created_at, ?) "
            "WHERE updated_at IS NULL",
            (datetime.now().isoformat(timespec="seconds"),),
        )
        connection.commit()


def _validate_task(title, importance, duration_minutes, deadline, status="Pending"):
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Task title must not be empty.")
    if importance not in VALID_IMPORTANCE:
        raise ValueError(f"Importance must be one of: {', '.join(sorted(VALID_IMPORTANCE))}.")
    if isinstance(duration_minutes, bool) or not isinstance(duration_minutes, int):
        raise ValueError("Duration must be an integer number of minutes.")
    if not 5 <= duration_minutes <= 720:
        raise ValueError("Duration must be between 5 and 720 minutes.")
    if not isinstance(deadline, datetime):
        raise ValueError("Deadline must be a datetime value.")
    if status not in VALID_STATUSES:
        raise ValueError("Status must be Pending or Completed.")


def create_task(title, description, importance, duration_minutes, deadline, parent_task_id=None):
    """Insert a task and return its generated ID."""
    _validate_task(title, importance, duration_minutes, deadline)
    now = datetime.now().isoformat(timespec="seconds")
    with get_connection() as connection:
        cursor = connection.execute(
            """INSERT INTO tasks
               (title, description, importance, duration_minutes, deadline,
                status, created_at, updated_at, completed_at, parent_task_id)
               VALUES (?, ?, ?, ?, ?, 'Pending', ?, ?, NULL, ?)""",
            (
                title.strip(), description or "", importance, duration_minutes,
                deadline.isoformat(timespec="minutes"), now, now, parent_task_id,
            ),
        )
        if parent_task_id is not None:
            _refresh_parent_chain(connection, parent_task_id)
        connection.commit()
        return cursor.lastrowid


def list_tasks():
    """Return all tasks as dictionaries, ordered by deadline then creation time."""
    with get_connection() as connection:
        rows = connection.execute(
            """SELECT child.*, parent.title AS parent_title,
                      (SELECT COUNT(*) FROM tasks AS c WHERE c.parent_task_id = child.id) AS child_count,
                      (SELECT COUNT(*) FROM tasks AS c WHERE c.parent_task_id = child.id
                       AND c.status = 'Completed') AS completed_child_count
               FROM tasks AS child
               LEFT JOIN tasks AS parent ON parent.id = child.parent_task_id
               ORDER BY child.deadline ASC, child.created_at ASC, child.id ASC"""
        ).fetchall()
        return [dict(row) for row in rows]


def get_task(task_id):
    with get_connection() as connection:
        row = connection.execute(
            """SELECT task.*,
                      (SELECT COUNT(*) FROM tasks AS c WHERE c.parent_task_id = task.id) AS child_count
               FROM tasks AS task WHERE task.id = ?""",
            (task_id,),
        ).fetchone()
        return dict(row) if row else None


def _refresh_parent_chain(connection, parent_id):
    """Keep project/group status in sync with its children, including nested groups."""
    visited = set()
    while parent_id is not None and parent_id not in visited:
        visited.add(parent_id)
        parent = connection.execute(
            "SELECT parent_task_id FROM tasks WHERE id = ?", (parent_id,)
        ).fetchone()
        if parent is None:
            break
        child_counts = connection.execute(
            """SELECT COUNT(*) AS total,
                      SUM(CASE WHEN status != 'Completed' THEN 1 ELSE 0 END) AS unfinished
               FROM tasks WHERE parent_task_id = ?""",
            (parent_id,),
        ).fetchone()
        total = int(child_counts["total"] or 0)
        unfinished = int(child_counts["unfinished"] or 0)
        # If every child is complete, the group is complete. If all children
        # were removed, reopen the group so it can become a normal task again.
        target_status = "Completed" if total > 0 and unfinished == 0 else "Pending"
        now = datetime.now().isoformat(timespec="seconds")
        completed_at = now if target_status == "Completed" else None
        connection.execute(
            """UPDATE tasks SET status=?, completed_at=?, updated_at=?
               WHERE id=? AND (status != ? OR COALESCE(completed_at, '') != COALESCE(?, ''))""",
            (target_status, completed_at, now, parent_id, target_status, completed_at),
        )
        parent_id = parent["parent_task_id"]


def update_task(task_id, title, description, importance, duration_minutes, deadline):
    _validate_task(title, importance, duration_minutes, deadline)
    now = datetime.now().isoformat(timespec="seconds")
    with get_connection() as connection:
        cursor = connection.execute(
            """UPDATE tasks SET title=?, description=?, importance=?,
               duration_minutes=?, deadline=?, updated_at=? WHERE id=?""",
            (
                title.strip(), description or "", importance, duration_minutes,
                deadline.isoformat(timespec="minutes"), now, task_id,
            ),
        )
        connection.commit()
        if cursor.rowcount == 0:
            raise LookupError(f"Task with ID {task_id} does not exist.")


def set_task_status(task_id, status):
    if status not in VALID_STATUSES:
        raise ValueError("Status must be Pending or Completed.")
    now = datetime.now().isoformat(timespec="seconds")
    completed_at = now if status == "Completed" else None
    with get_connection() as connection:
        row = connection.execute(
            "SELECT parent_task_id FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        if row is None:
            raise LookupError(f"Task with ID {task_id} does not exist.")
        connection.execute(
            "UPDATE tasks SET status=?, completed_at=?, updated_at=? WHERE id=?",
            (status, completed_at, now, task_id),
        )
        if row["parent_task_id"] is not None:
            _refresh_parent_chain(connection, row["parent_task_id"])
        connection.commit()


def delete_task(task_id):
    with get_connection() as connection:
        row = connection.execute(
            "SELECT parent_task_id FROM tasks WHERE id=?", (task_id,)
        ).fetchone()
        if row is None:
            raise LookupError(f"Task with ID {task_id} does not exist.")
        parent_id = row["parent_task_id"]
        connection.execute("DELETE FROM tasks WHERE id=?", (task_id,))
        if parent_id is not None:
            _refresh_parent_chain(connection, parent_id)
        connection.commit()
