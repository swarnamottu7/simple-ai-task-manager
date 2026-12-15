"""Streamlit interface for the Smart AI Daily Task Manager."""
from datetime import date, datetime, time
import uuid
import streamlit as st

from clock import local_now, local_today

from agent import analyze_tasks, recommend_next_task
from ai_service import (
    break_down_task, extract_tasks_from_text, get_groq_api_key,
    suggest_subtask_deadline,
)
from database import (
    create_task, delete_task, get_task, init_db, list_tasks,
    set_task_status, update_task,
)
from scheduler import generate_schedule
from statistics_service import calculate_productivity_stats

st.set_page_config(
    page_title="Smart AI Daily Task Manager",
    page_icon="🧠",
    layout="wide",
)
init_db()

st.title("🧠 Smart AI Daily Task Manager")
st.caption(
    "An intelligent, rule-driven assistant that ranks daily tasks, detects urgency, "
    "and builds a practical schedule."
)

with st.sidebar:
    st.header("Planning settings")
    planning_date = st.date_input("Schedule date", value=local_today())
    available_from = st.time_input("Available from", value=time(9, 0))
    available_until = st.time_input("Available until", value=time(17, 0))
    buffer_minutes = st.number_input(
        "Break between tasks (minutes)", min_value=0, max_value=60,
        value=10, step=5,
    )
    horizon_days = st.number_input(
        "Include tasks due within (days)", min_value=0, max_value=30,
        value=7, step=1,
        help="Overdue tasks are always included. Future tasks beyond this horizon are left out.",
    )
    st.divider()
    st.caption("Priority scoring and scheduling run locally. Groq is optional for natural-language capture and task breakdown.")

# AI feature A: natural-language task capture with human review before saving.
st.divider()
with st.expander("✨ AI task capture — describe tasks in plain English", expanded=True):
    if get_groq_api_key():
        st.caption("Groq AI is configured. Extracted tasks are drafts until you review and confirm them.")
    else:
        st.caption(
            "Local fallback is active because GROQ_API_KEY is not configured. "
            "For full natural-language understanding, add GROQ_API_KEY to your Codespaces secrets."
        )
    natural_language_note = st.text_area(
        "What do you need to get done?",
        placeholder=(
            "Example: I need to finish my Python assignment by tomorrow evening. "
            "It is very important and should take around 3 hours.\n"
            "Also prepare slides for Friday; about 90 minutes."
        ),
        height=110,
        key="natural_language_note",
    )
    if st.button("🪄 Understand my tasks", type="primary", key="extract_tasks_button"):
        try:
            with st.spinner("Understanding your task description..."):
                result = extract_tasks_from_text(natural_language_note)
                result["draft_id"] = uuid.uuid4().hex[:10]
                st.session_state["ai_task_drafts"] = result
            st.session_state.pop("ai_task_draft_error", None)
        except ValueError as exc:
            st.session_state["ai_task_draft_error"] = str(exc)
        except Exception as exc:
            st.session_state["ai_task_draft_error"] = f"Could not process the description: {exc}"
    if st.session_state.get("ai_task_draft_error"):
        st.warning(st.session_state["ai_task_draft_error"])

    draft_result = st.session_state.get("ai_task_drafts")
    if draft_result:
        st.markdown(f"**Extraction source:** {draft_result['provider']}")
        st.info(draft_result.get("note", "Review the detected fields before saving."))
        with st.form("confirm_ai_task_drafts"):
            reviewed_drafts = []
            ai_draft_id = draft_result.get("draft_id", "current")
            for index, draft in enumerate(draft_result["tasks"]):
                st.markdown(f"**Detected task {index + 1}**")
                include = st.checkbox("Add this task", value=True, key=f"ai_include_{ai_draft_id}_{index}")
                title_col, importance_col, duration_col = st.columns([2, 1, 1])
                edited_title = title_col.text_input("Task name", value=draft["title"], key=f"ai_title_{ai_draft_id}_{index}")
                importance_options = ["High", "Medium", "Low"]
                selected_importance = importance_col.selectbox(
                    "Importance", importance_options,
                    index=importance_options.index(draft["importance"]), key=f"ai_importance_{ai_draft_id}_{index}"
                )
                edited_duration = duration_col.number_input(
                    "Duration (minutes)", min_value=5, max_value=720,
                    value=int(draft["duration_minutes"]), step=5, key=f"ai_duration_{ai_draft_id}_{index}"
                )
                edited_description = st.text_input(
                    "Description", value=draft.get("description", ""), key=f"ai_description_{ai_draft_id}_{index}"
                )
                due = datetime.fromisoformat(draft["deadline"])
                date_col, time_col = st.columns(2)
                edited_date = date_col.date_input("Deadline date", value=due.date(), key=f"ai_date_{ai_draft_id}_{index}")
                edited_time = time_col.time_input(
                    "Deadline time", value=due.time().replace(second=0, microsecond=0), key=f"ai_time_{ai_draft_id}_{index}"
                )
                assumptions = draft.get("assumptions", [])
                if assumptions:
                    st.caption("Please review: " + " · ".join(assumptions))
                reviewed_drafts.append({
                    "include": include, "title": edited_title, "description": edited_description,
                    "importance": selected_importance, "duration": int(edited_duration),
                    "deadline": datetime.combine(edited_date, edited_time),
                })
                st.divider()
            confirm_ai_tasks = st.form_submit_button("✅ Confirm and save selected tasks")
        if confirm_ai_tasks:
            saved_count = 0
            for draft in reviewed_drafts:
                if draft["include"] and draft["title"].strip():
                    create_task(
                        title=draft["title"].strip(), description=draft["description"].strip(),
                        importance=draft["importance"], duration_minutes=draft["duration"],
                        deadline=draft["deadline"],
                    )
                    saved_count += 1
            st.session_state.pop("ai_task_drafts", None)
            st.success(f"Saved {saved_count} task(s).")
            st.rerun()

# Task creation / perception module (manual entry remains available).
st.subheader("➕ Add a task manually")
with st.form("add_task_form", clear_on_submit=True):
    title_col, importance_col = st.columns([2, 1])
    with title_col:
        task_title = st.text_input("Task name", placeholder="e.g. Complete database assignment")
    with importance_col:
        importance = st.selectbox("Importance", ["High", "Medium", "Low"])
    description = st.text_area("Description (optional)", height=70)
    deadline_col, time_col, duration_col = st.columns(3)
    with deadline_col:
        deadline_date = st.date_input("Deadline date", value=local_today(), key="new_deadline_date")
    with time_col:
        deadline_time = st.time_input("Deadline time", value=time(17, 0), key="new_deadline_time")
    with duration_col:
        duration_minutes = st.number_input(
            "Estimated duration (minutes)", min_value=5, max_value=720,
            value=60, step=5,
        )
    add_clicked = st.form_submit_button("Add task", type="primary")
    if add_clicked:
        if not task_title.strip():
            st.error("Please enter a task name.")
        else:
            create_task(
                title=task_title.strip(),
                description=description.strip(),
                importance=importance,
                duration_minutes=int(duration_minutes),
                deadline=datetime.combine(deadline_date, deadline_time),
            )
            st.success("Task saved successfully.")
            st.rerun()

# Load persisted tasks and let the agent perceive/analyze them.
tasks = list_tasks()

# AI feature B: turn a large task into user-approved, linked subtasks.
st.divider()
with st.expander("🧩 AI task breakdown — split a large task into smaller steps", expanded=False):
    breakable_tasks = [
        task for task in tasks
        if task["status"] == "Pending" and int(task.get("child_count", 0) or 0) == 0
    ]
    if not breakable_tasks:
        st.caption("Add a pending task first, then the agent can break it into smaller steps.")
    else:
        task_lookup = {task["id"]: task for task in breakable_tasks}
        selected_parent_id = st.selectbox(
            "Choose a task to break down",
            options=list(task_lookup),
            format_func=lambda task_id: (
                f"{task_lookup[task_id]['title']} · {task_lookup[task_id]['duration_minutes']} min"
            ),
            key="breakdown_parent_task",
        )
        if st.button("🧩 Generate subtasks", key="generate_subtasks_button"):
            with st.spinner("Planning smaller, actionable steps..."):
                st.session_state["ai_subtask_drafts"] = {
                    "parent_id": selected_parent_id,
                    "draft_id": uuid.uuid4().hex[:10],
                    **break_down_task(task_lookup[selected_parent_id]),
                }
        breakdown_result = st.session_state.get("ai_subtask_drafts")
        if breakdown_result and breakdown_result.get("parent_id") == selected_parent_id:
            st.markdown(f"**Suggestion source:** {breakdown_result['provider']}")
            st.info(breakdown_result.get("note", "Review each suggested step before adding it."))
            parent_task = task_lookup[selected_parent_id]
            parent_deadline = datetime.fromisoformat(parent_task["deadline"])
            with st.form("confirm_ai_subtasks"):
                reviewed_subtasks = []
                subtask_draft_id = breakdown_result.get("draft_id", "current")
                subtask_count = len(breakdown_result["subtasks"])
                for index, subtask in enumerate(breakdown_result["subtasks"]):
                    st.markdown(f"**Step {index + 1}**")
                    include = st.checkbox("Add this step", value=True, key=f"sub_include_{subtask_draft_id}_{index}")
                    title_col, importance_col, duration_col = st.columns([2, 1, 1])
                    sub_title = title_col.text_input(
                        "Subtask name", value=subtask["title"], key=f"sub_title_{subtask_draft_id}_{index}"
                    )
                    importance_options = ["High", "Medium", "Low"]
                    sub_importance = importance_col.selectbox(
                        "Importance", importance_options,
                        index=importance_options.index(subtask["importance"]),
                        key=f"sub_importance_{subtask_draft_id}_{index}"
                    )
                    sub_duration = duration_col.number_input(
                        "Duration (minutes)", min_value=5, max_value=720,
                        value=int(subtask["duration_minutes"]), step=5,
                        key=f"sub_duration_{subtask_draft_id}_{index}"
                    )
                    sub_description = st.text_input(
                        "Description", value=subtask.get("description", ""), key=f"sub_description_{subtask_draft_id}_{index}"
                    )
                    suggested_due = suggest_subtask_deadline(
                        parent_deadline, index, subtask_count
                    )
                    date_col, time_col = st.columns(2)
                    sub_date = date_col.date_input(
                        "Suggested deadline", value=suggested_due.date(), key=f"sub_date_{subtask_draft_id}_{index}"
                    )
                    sub_time = time_col.time_input(
                        "Deadline time", value=suggested_due.time(), key=f"sub_time_{subtask_draft_id}_{index}"
                    )
                    reviewed_subtasks.append({
                        "include": include, "title": sub_title, "description": sub_description,
                        "importance": sub_importance, "duration": int(sub_duration),
                        "deadline": datetime.combine(sub_date, sub_time),
                    })
                    st.divider()
                confirm_subtasks = st.form_submit_button("✅ Add selected subtasks")
            if confirm_subtasks:
                saved_count = 0
                for subtask in reviewed_subtasks:
                    if subtask["include"] and subtask["title"].strip():
                        create_task(
                            title=subtask["title"].strip(),
                            description=subtask["description"].strip(),
                            importance=subtask["importance"],
                            duration_minutes=subtask["duration"],
                            deadline=subtask["deadline"],
                            parent_task_id=selected_parent_id,
                        )
                        saved_count += 1
                st.session_state.pop("ai_subtask_drafts", None)
                st.success(f"Added {saved_count} subtask(s) linked to {parent_task['title']}.")
                st.rerun()

now = local_now()
analyses = analyze_tasks(tasks, now=now)
pending_analyses = [
    task for task in analyses
    if task["status"] == "Pending" and int(task.get("child_count", 0) or 0) == 0
]
ranked_tasks = sorted(
    pending_analyses,
    key=lambda task: (-task["priority_score"], task["deadline"], task["id"]),
)
stats = calculate_productivity_stats(tasks)

st.divider()
st.subheader("🤖 Intelligent agent recommendations")
metric_cols = st.columns(4)
metric_cols[0].metric("Total tasks", stats["total_tasks"])
metric_cols[1].metric("Pending", stats["pending_tasks"])
metric_cols[2].metric("Overdue", sum(task["is_overdue"] for task in pending_analyses))
metric_cols[3].metric("Completion rate", f"{stats['completion_rate']}%")

next_task = recommend_next_task(tasks, now=now)
if next_task:
    st.info(
        f"**Recommended next task: {next_task['title']}** — "
        f"{next_task['priority_label']} priority. {next_task['reason']}"
    )
else:
    st.success("There are no pending tasks. You are all caught up!")

if ranked_tasks:
    st.markdown("#### Ranked task list")
    st.dataframe(
        [
            {
                "Task": task["title"],
                "Importance": task["importance"],
                "Deadline": task["deadline"],
                "Duration": f"{task['duration_minutes']} min",
                "Urgency": task["urgency_label"],
                "Priority": task["priority_label"],
                "Score": task["priority_score"],
                "Reason": task["reason"],
            }
            for task in ranked_tasks
        ],
        use_container_width=True,
        hide_index=True,
    )
else:
    st.caption("Add a task to see its priority analysis and recommendation.")

# Action module: schedule is recomputed on every app rerun from all unfinished tasks.
st.divider()
st.subheader("📅 Recommended daily schedule")
if available_until <= available_from:
    st.warning("The end of the available time window must be later than the start.")
else:
    schedule_result = generate_schedule(
        tasks=tasks,
        planning_date=planning_date,
        available_from=available_from,
        available_until=available_until,
        buffer_minutes=int(buffer_minutes),
        horizon_days=int(horizon_days),
        now=now,
    )
    if schedule_result["scheduled"]:
        st.dataframe(schedule_result["scheduled"], use_container_width=True, hide_index=True)
    else:
        st.info("No pending tasks fit the selected planning window.")
    if schedule_result["not_scheduled"]:
        with st.expander(f"{len(schedule_result['not_scheduled'])} task(s) not scheduled"):
            for item in schedule_result["not_scheduled"]:
                st.write(f"- **{item['title']}** — {item['reason']}")

# Feedback module: task completion or edits trigger a rerun and a freshly calculated plan.
st.divider()
st.subheader("🗂️ Manage tasks")
if not tasks:
    st.caption("Your saved tasks will appear here.")

for task in tasks:
    with st.container(border=True):
        left, middle, right = st.columns([3, 1, 1])
        with left:
            is_group = int(task.get("child_count", 0) or 0) > 0
            symbol = "📁" if is_group else ("✅" if task["status"] == "Completed" else "🕒")
            st.markdown(f"**{symbol} {task['title']}**")
            parent_label = f" · Subtask of: {task['parent_title']}" if task.get("parent_title") else ""
            st.caption(
                f"{task['importance']} importance · {task['duration_minutes']} min · "
                f"Due {task['deadline']} · {task['status']}{parent_label}"
            )
            if is_group:
                completed_children = int(task.get("completed_child_count", 0) or 0)
                child_total = int(task.get("child_count", 0) or 0)
                st.progress(completed_children / child_total if child_total else 0)
                st.caption(f"Project group · {completed_children}/{child_total} subtasks completed")
            if task["description"]:
                st.write(task["description"])
        with middle:
            if int(task.get("child_count", 0) or 0) > 0:
                st.caption("Progress is managed by its subtasks.")
            else:
                new_status = "Pending" if task["status"] == "Completed" else "Completed"
                button_label = "Reopen" if task["status"] == "Completed" else "Mark complete"
                if st.button(button_label, key=f"status_{task['id']}", use_container_width=True):
                    set_task_status(task["id"], new_status)
                    st.rerun()
        with right:
            with st.popover("Edit / delete", use_container_width=True):
                due_at = datetime.fromisoformat(task["deadline"])
                with st.form(f"edit_form_{task['id']}"):
                    edited_title = st.text_input("Task name", value=task["title"])
                    edited_description = st.text_area(
                        "Description", value=task["description"] or ""
                    )
                    edited_importance = st.selectbox(
                        "Importance", ["High", "Medium", "Low"],
                        index=["High", "Medium", "Low"].index(task["importance"]),
                    )
                    edited_date = st.date_input("Deadline date", value=due_at.date())
                    edited_time = st.time_input(
                        "Deadline time", value=due_at.time().replace(second=0, microsecond=0)
                    )
                    edited_duration = st.number_input(
                        "Duration (minutes)", min_value=5, max_value=720,
                        value=int(task["duration_minutes"]), step=5,
                    )
                    save_clicked = st.form_submit_button("Save changes")
                if save_clicked:
                    if not edited_title.strip():
                        st.error("Task name cannot be empty.")
                    else:
                        update_task(
                            task_id=task["id"],
                            title=edited_title.strip(),
                            description=edited_description.strip(),
                            importance=edited_importance,
                            duration_minutes=int(edited_duration),
                            deadline=datetime.combine(edited_date, edited_time),
                        )
                        st.success("Task updated. The schedule will be recalculated.")
                        st.rerun()
                if st.button("Delete task", key=f"delete_{task['id']}"):
                    delete_task(task["id"])
                    st.rerun()

st.divider()
st.subheader("📈 Productivity dashboard")
stat_cols = st.columns(4)
stat_cols[0].metric("Completed", stats["completed_tasks"])
stat_cols[1].metric("Pending", stats["pending_tasks"])
stat_cols[2].metric("Remaining workload", f"{stats['remaining_minutes']} min")
stat_cols[3].metric("Completed workload", f"{stats['completed_minutes']} min")
if stats["total_tasks"]:
    st.progress(stats["completion_rate"] / 100)
    st.caption("Completion rate = completed tasks ÷ all saved tasks.")
