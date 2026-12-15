"""Dashboard calculations kept separate from Streamlit presentation."""


def calculate_productivity_stats(tasks):
    # Parent tasks with children are progress containers, not separate units of work.
    actionable_tasks = [task for task in tasks if int(task.get("child_count", 0) or 0) == 0]
    total = len(actionable_tasks)
    completed_tasks = [task for task in actionable_tasks if task.get("status") == "Completed"]
    pending_tasks = [task for task in actionable_tasks if task.get("status") != "Completed"]
    completed = len(completed_tasks)
    return {
        "total_tasks": total,
        "completed_tasks": completed,
        "pending_tasks": len(pending_tasks),
        "completion_rate": round((completed / total) * 100, 1) if total else 0.0,
        "completed_minutes": sum(int(task["duration_minutes"]) for task in completed_tasks),
        "remaining_minutes": sum(int(task["duration_minutes"]) for task in pending_tasks),
    }
