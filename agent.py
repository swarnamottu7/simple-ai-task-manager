"""Rule-driven intelligent agent: perception, urgency and priority decisions."""
from datetime import datetime

IMPORTANCE_POINTS = {"High": 50, "Medium": 30, "Low": 10}


def _parse_deadline(value):
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def analyze_task(task, now=None):
    """Analyze one task and return a transparent score, labels and explanation.

    Score = importance points + deadline urgency points + overdue bonus.
    Overdue tasks receive 50 urgency points plus a 15-point overdue bonus.
    """
    now = now or datetime.now()
    deadline = _parse_deadline(task["deadline"])
    hours_left = (deadline - now).total_seconds() / 3600
    importance_score = IMPORTANCE_POINTS.get(task["importance"], 0)

    if hours_left < 0:
        urgency_score, urgency_label, overdue_bonus = 50, "Overdue", 15
    elif hours_left <= 6:
        urgency_score, urgency_label, overdue_bonus = 40, "Due within 6 hours", 0
    elif hours_left <= 24:
        urgency_score, urgency_label, overdue_bonus = 30, "Due within 24 hours", 0
    elif hours_left <= 72:
        urgency_score, urgency_label, overdue_bonus = 20, "Due within 3 days", 0
    elif hours_left <= 168:
        urgency_score, urgency_label, overdue_bonus = 10, "Due within 7 days", 0
    else:
        urgency_score, urgency_label, overdue_bonus = 0, "Deadline is more than 7 days away", 0

    score = importance_score + urgency_score + overdue_bonus
    if score >= 80:
        priority_label = "Critical"
    elif score >= 65:
        priority_label = "High"
    elif score >= 40:
        priority_label = "Medium"
    else:
        priority_label = "Low"

    reason = f"{task['importance']} importance; {urgency_label.lower()}"
    if hours_left < 0:
        reason += "; deadline has passed, so address it or revise the deadline"
    reason += "."
    return {
        **task,
        "priority_score": score,
        "priority_label": priority_label,
        "urgency_score": urgency_score,
        "urgency_label": urgency_label,
        "is_overdue": hours_left < 0,
        "hours_until_deadline": round(hours_left, 2),
        "reason": reason,
    }


def analyze_tasks(tasks, now=None):
    """Agent analysis module: analyze all tasks without mutating stored records."""
    now = now or datetime.now()
    return [analyze_task(task, now=now) for task in tasks]


def prioritize_tasks(tasks, now=None):
    """Decision module: rank pending tasks by score, deadline, then ID."""
    analyzed = analyze_tasks(tasks, now=now)
    pending = [
        task for task in analyzed
        if task.get("status", "Pending") == "Pending" and int(task.get("child_count", 0) or 0) == 0
    ]
    return sorted(
        pending,
        key=lambda task: (
            -task["priority_score"],
            _parse_deadline(task["deadline"]),
            task.get("id", 0),
        ),
    )


def recommend_next_task(tasks, now=None):
    ranked = prioritize_tasks(tasks, now=now)
    return ranked[0] if ranked else None
