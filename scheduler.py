"""Action module: builds a fresh daily plan from current pending tasks."""
from datetime import datetime, date, time, timedelta

from agent import analyze_task


def generate_schedule(
    tasks,
    planning_date,
    available_from,
    available_until,
    buffer_minutes=10,
    horizon_days=7,
    now=None,
):
    """Greedily schedule pending tasks by agent priority within one day's window.

    Overdue tasks are always candidates. Future tasks are candidates when their
    deadline date is within `horizon_days` after planning_date. If planning today,
    the schedule never starts in the past. A task may be placed after its deadline;
    this is explicitly marked as late rather than silently treated as on-time.
    """
    if not isinstance(planning_date, date):
        raise TypeError("planning_date must be a datetime.date value.")
    if not isinstance(available_from, time) or not isinstance(available_until, time):
        raise TypeError("available_from and available_until must be datetime.time values.")
    if available_until <= available_from:
        raise ValueError("available_until must be later than available_from.")
    if isinstance(buffer_minutes, bool) or not isinstance(buffer_minutes, int) or buffer_minutes < 0:
        raise ValueError("buffer_minutes must be a non-negative integer.")
    if isinstance(horizon_days, bool) or not isinstance(horizon_days, int) or horizon_days < 0:
        raise ValueError("horizon_days must be a non-negative integer.")

    now = now or datetime.now()
    window_start = datetime.combine(planning_date, available_from)
    window_end = datetime.combine(planning_date, available_until)
    if planning_date == now.date():
        current_minute = now.replace(second=0, microsecond=0)
        if current_minute > window_start:
            window_start = current_minute

    candidates = []
    horizon_end = planning_date + timedelta(days=horizon_days)
    for task in tasks:
        if task.get("status", "Pending") != "Pending":
            continue
        # A parent with subtasks is a project container, not another schedulable work block.
        if int(task.get("child_count", 0) or 0) > 0:
            continue
        deadline = datetime.fromisoformat(str(task["deadline"]))
        if deadline.date() <= horizon_end:
            candidates.append(analyze_task(task, now=now))

    candidates.sort(
        key=lambda task: (
            -task["priority_score"],
            datetime.fromisoformat(str(task["deadline"])),
            task.get("id", 0),
        )
    )

    scheduled = []
    not_scheduled = []
    cursor = window_start
    for task in candidates:
        duration = int(task["duration_minutes"])
        finish = cursor + timedelta(minutes=duration)
        if cursor >= window_end or finish > window_end:
            not_scheduled.append({
                "id": task.get("id"),
                "title": task["title"],
                "reason": "Not enough available time remains in the selected work window.",
            })
            continue
        deadline = datetime.fromisoformat(str(task["deadline"]))
        deadline_status = "On time" if finish <= deadline else "After deadline"
        scheduled.append({
            "Start": cursor.strftime("%I:%M %p"),
            "End": finish.strftime("%I:%M %p"),
            "Task": task["title"],
            "Priority": task["priority_label"],
            "Score": task["priority_score"],
            "Duration": f"{duration} min",
            "Deadline": deadline.strftime("%b %d, %Y %I:%M %p"),
            "Deadline check": deadline_status,
        })
        cursor = finish + timedelta(minutes=buffer_minutes)

    return {
        "scheduled": scheduled,
        "not_scheduled": not_scheduled,
        "planning_date": planning_date.isoformat(),
        "window_start": window_start.isoformat(timespec="minutes"),
        "window_end": window_end.isoformat(timespec="minutes"),
        "candidate_count": len(candidates),
    }
