"""Optional Groq-powered natural-language task capture and task breakdown.

The app remains usable without an API key. In that case, small deterministic
local helpers provide a fallback and the UI clearly labels the result.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
import json
import os
import re
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from clock import local_now

DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"
GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"
VALID_IMPORTANCE = {"High", "Medium", "Low"}


class AIServiceError(RuntimeError):
    """Raised when the optional Groq service cannot complete a request."""


def get_groq_api_key() -> str | None:
    """Read the key from environment variables or Streamlit secrets."""
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if key:
        return key
    try:
        import streamlit as st  # Imported lazily so unit tests need no Streamlit.
        secret = st.secrets.get("GROQ_API_KEY", "")
        return str(secret).strip() or None
    except Exception:
        return None


def call_groq_json(system_prompt: str, user_prompt: str, *, api_key: str | None = None,
                   model: str | None = None, timeout: int = 45) -> dict[str, Any]:
    """Call Groq Chat Completions in JSON-object mode using only stdlib modules."""
    token = api_key or get_groq_api_key()
    if not token:
        raise AIServiceError("GROQ_API_KEY is not configured.")
    payload = {
        "model": model or os.environ.get("GROQ_MODEL", DEFAULT_GROQ_MODEL),
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.2,
        "max_completion_tokens": 1800,
        "response_format": {"type": "json_object"},
    }
    request = Request(
        GROQ_CHAT_COMPLETIONS_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
    "Authorization": f"Bearer {token}",
    "Content-Type": "application/json",
    "User-Agent": "SmartAIDailyTaskManager/1.0",
},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        # Do not echo request headers or secrets in the user-facing error.
        try:
            detail = exc.read().decode("utf-8")[:500]
        except Exception:
            detail = "No error details returned."
        raise AIServiceError(f"Groq returned HTTP {exc.code}: {detail}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise AIServiceError(f"Could not connect to Groq: {exc}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AIServiceError("Groq returned an unreadable response.") from exc

    try:
        content = body["choices"][0]["message"]["content"]
        parsed = json.loads(content)
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise AIServiceError("Groq response did not contain valid JSON output.") from exc
    if not isinstance(parsed, dict):
        raise AIServiceError("Groq response JSON must be an object.")
    return parsed


def _parse_deadline(value: Any, now: datetime) -> tuple[datetime, list[str]]:
    assumptions: list[str] = []
    if isinstance(value, datetime):
        deadline = value
    elif isinstance(value, date):
        deadline = datetime.combine(value, time(17, 0))
    elif isinstance(value, str) and value.strip():
        try:
            deadline = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            if deadline.tzinfo is not None:
                deadline = deadline.astimezone().replace(tzinfo=None)
        except ValueError:
            deadline = datetime.combine(now.date() + timedelta(days=7), time(17, 0))
            assumptions.append("The deadline could not be read; suggested seven days from today.")
    else:
        deadline = datetime.combine(now.date() + timedelta(days=7), time(17, 0))
        assumptions.append("No deadline was specified; suggested seven days from today.")
    return deadline.replace(second=0, microsecond=0), assumptions


def _clean_title(text: str) -> str:
    title = text.strip().strip("-•* ")
    title = re.sub(r"^(please\s+)?(remind me to|add (a )?task to|i need to|i have to|i want to|need to|to)\s+", "", title, flags=re.I)
    title = re.split(r"\s+(?:by|before|due)\s+(?:today|tomorrow|tonight|this|next|in\s+\d+|\w+day)\b", title, maxsplit=1, flags=re.I)[0]
    title = re.split(r"\s+(?:it will take|takes? about|estimated duration|for about)\b", title, maxsplit=1, flags=re.I)[0]
    title = re.split(r"[.!?]\s", title, maxsplit=1)[0]
    title = re.sub(r"\s+(?:very|really) important\s*$", "", title, flags=re.I)
    return title.strip(" .,!?:;")[:200] or text.strip()[:200]


def _fallback_deadline(text: str, now: datetime) -> tuple[datetime, list[str]]:
    lowered = text.lower()
    target_date = None
    if "day after tomorrow" in lowered:
        target_date = now.date() + timedelta(days=2)
    elif "tomorrow" in lowered or "next day" in lowered:
        target_date = now.date() + timedelta(days=1)
    elif "today" in lowered or "tonight" in lowered:
        target_date = now.date()
    else:
        days_match = re.search(r"\bin\s+(\d+)\s+days?\b", lowered)
        if days_match:
            target_date = now.date() + timedelta(days=int(days_match.group(1)))
        elif "next week" in lowered:
            target_date = now.date() + timedelta(days=7)
        else:
            weekday_match = re.search(r"\b(?:by\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", lowered)
            if weekday_match:
                weekdays = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
                            "friday": 4, "saturday": 5, "sunday": 6}
                delta = (weekdays[weekday_match.group(1)] - now.weekday()) % 7
                target_date = now.date() + timedelta(days=delta or 7)
    assumptions = []
    if target_date is None:
        target_date = now.date() + timedelta(days=7)
        assumptions.append("No clear deadline detected; suggested seven days from today. Please review.")
    due_time = time(17, 0)
    time_match = re.search(r"\b(?:at|by)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", lowered)
    if time_match:
        hour = int(time_match.group(1)) % 12
        if time_match.group(3) == "pm":
            hour += 12
        due_time = time(hour, int(time_match.group(2) or 0))
    return datetime.combine(target_date, due_time), assumptions


def _fallback_duration(text: str) -> int:
    lowered = text.lower()
    match = re.search(r"(?:take|takes|for|around|about|approximately|estimate(?:d)?\s*(?:at|:)?\s*)\s*(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?)\b", lowered)
    if not match:
        match = re.search(r"\b(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?)\b", lowered)
    if not match:
        return 60
    amount = float(match.group(1))
    unit = match.group(2)
    minutes = int(amount * (60 if unit.startswith(("h",)) else 1))
    return max(5, min(720, minutes))


def _fallback_importance(text: str) -> str:
    lowered = text.lower()
    if any(word in lowered for word in ("very important", "high priority", "urgent", "critical", "must finish")):
        return "High"
    if any(word in lowered for word in ("low priority", "not important", "optional")):
        return "Low"
    return "Medium"


def _fallback_extract(text: str, now: datetime) -> list[dict[str, Any]]:
    raw_items = [part.strip() for part in re.split(r"[\n;]+", text) if part.strip()]
    if not raw_items:
        raise ValueError("Enter at least one task description.")
    drafts = []
    for item in raw_items[:8]:
        deadline, assumptions = _fallback_deadline(item, now)
        drafts.append({
            "title": _clean_title(item),
            "description": "Captured from your natural-language note.",
            "importance": _fallback_importance(item),
            "duration_minutes": _fallback_duration(item),
            "deadline": deadline.isoformat(timespec="minutes"),
            "category": "General",
            "assumptions": assumptions,
        })
    return drafts


def _normalize_extracted_tasks(payload: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
    raw_tasks = payload.get("tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise AIServiceError("The AI did not detect any tasks. Try describing each task separately.")
    normalized = []
    for raw in raw_tasks[:8]:
        if not isinstance(raw, dict):
            continue
        title = str(raw.get("title", "")).strip()[:200]
        if not title:
            continue
        importance = str(raw.get("importance", "Medium")).title()
        if importance not in VALID_IMPORTANCE:
            importance = "Medium"
        try:
            duration = int(raw.get("duration_minutes", 60))
        except (TypeError, ValueError):
            duration = 60
        duration = max(5, min(720, duration))
        deadline, date_assumptions = _parse_deadline(raw.get("deadline_iso") or raw.get("deadline"), now)
        assumptions = raw.get("assumptions", [])
        if not isinstance(assumptions, list):
            assumptions = [str(assumptions)] if assumptions else []
        normalized.append({
            "title": title,
            "description": str(raw.get("description", "")).strip()[:1000],
            "importance": importance,
            "duration_minutes": duration,
            "deadline": deadline.isoformat(timespec="minutes"),
            "category": str(raw.get("category", "General"))[:50],
            "assumptions": [str(x) for x in assumptions[:5]] + date_assumptions,
        })
    if not normalized:
        raise AIServiceError("The AI response did not contain any usable task names.")
    return normalized


def extract_tasks_from_text(text: str, *, now: datetime | None = None,
                             api_key: str | None = None) -> dict[str, Any]:
    """Extract one or more editable task drafts. Nothing is saved automatically."""
    text = str(text or "").strip()
    if not text:
        raise ValueError("Describe at least one task first.")
    if len(text) > 5000:
        raise ValueError("Please keep the task description under 5,000 characters.")
    now = now or local_now()
    token = api_key if api_key is not None else get_groq_api_key()
    if token:
        system = (
            "You are a careful task-intake assistant. Convert the user's note into up to 8 actionable tasks. "
            "Return only a JSON object with key 'tasks'. Each item must contain title, description, importance "
            "(High/Medium/Low), duration_minutes (integer 5..720), deadline_iso (local ISO 8601 datetime), "
            "category, and assumptions (array of strings). Use the supplied current local time. Interpret relative "
            "dates precisely. If no deadline is stated, suggest 7 days from the current date at 17:00 and explain "
            "that assumption. Never claim a task has been saved. Do not invent specific facts beyond reasonable "
            "duration/importance estimates; mark estimates in assumptions."
        )
        user = f"Current local date/time: {now.isoformat(timespec='minutes')}\nUser's task note:\n{text}"
        try:
            payload = call_groq_json(system, user, api_key=token)
            tasks = _normalize_extracted_tasks(payload, now)
            note = str(payload.get("message", "Review the extracted details before saving."))
            return {"tasks": tasks, "provider": "Groq AI", "note": note}
        except (AIServiceError, ValueError) as exc:
            return {
                "tasks": _fallback_extract(text, now),
                "provider": "Local fallback",
                "note": f"Groq could not process this note ({exc}). Local extraction was used; review all fields.",
            }
    return {
        "tasks": _fallback_extract(text, now),
        "provider": "Local fallback",
        "note": "No GROQ_API_KEY configured. Basic local extraction was used; review all fields before saving.",
    }


def _split_minutes(total_minutes: int, count: int) -> list[int]:
    total = max(5, min(720, int(total_minutes)))
    count = max(1, count)
    each = max(5, total // count)
    values = [each] * count
    remainder = total - each * count
    index = 0
    while remainder > 0:
        values[index % count] += 1
        remainder -= 1
        index += 1
    return values


def _fallback_breakdown(task: dict[str, Any]) -> list[dict[str, Any]]:
    title = str(task["title"]).strip()
    text = (title + " " + str(task.get("description", ""))).lower()
    if any(word in text for word in ("exam", "study", "revision", "test preparation")):
        titles = ["List exam topics and identify weak areas", "Gather notes and study materials",
                  "Study the highest-priority topics", "Practise questions or past papers",
                  "Review mistakes and revise key points"]
    elif any(word in text for word in ("project", "assignment", "report", "presentation", "research")):
        titles = [f"Clarify requirements for {title}", "Gather references, resources, and materials",
                  "Create an outline or implementation plan", "Complete the main work and prepare a draft",
                  "Review, improve, and finalize the work"]
    else:
        titles = [f"Define the expected outcome for {title}", "Gather the information and resources needed",
                  "Complete the first focused work session", "Review progress and resolve remaining issues",
                  "Finalize the result and check completion"]
    minutes = _split_minutes(int(task.get("duration_minutes", 60)), len(titles))
    return [{
        "title": part,
        "description": f"Step {index + 1} toward completing: {title}.",
        "duration_minutes": minutes[index],
        "importance": task.get("importance", "Medium"),
    } for index, part in enumerate(titles)]


def break_down_task(task: dict[str, Any], *, now: datetime | None = None,
                    api_key: str | None = None) -> dict[str, Any]:
    """Generate a reviewable list of concrete subtasks for a selected task."""
    now = now or local_now()
    token = api_key if api_key is not None else get_groq_api_key()
    if token:
        system = (
            "You are a practical project-planning assistant. Break the parent task into 3 to 8 small, "
            "concrete, independently actionable subtasks in a sensible execution order. Avoid vague steps. "
            "Return only a JSON object with key 'subtasks' (array). Each item must contain title, description, "
            "duration_minutes (integer 5..720), and importance (High/Medium/Low). Keep each title concise. "
            "Use the parent's context; do not claim any tasks have been saved."
        )
        user = json.dumps({
            "current_local_datetime": now.isoformat(timespec="minutes"),
            "parent_task": {
                "title": task.get("title"), "description": task.get("description", ""),
                "importance": task.get("importance", "Medium"),
                "duration_minutes": task.get("duration_minutes", 60),
                "deadline": task.get("deadline"),
            },
        })
        try:
            payload = call_groq_json(system, user, api_key=token)
            raw = payload.get("subtasks")
            if not isinstance(raw, list) or not 3 <= len(raw) <= 8:
                raise AIServiceError("The AI returned an invalid number of subtasks.")
            subtasks = []
            for item in raw:
                if not isinstance(item, dict) or not str(item.get("title", "")).strip():
                    continue
                try:
                    duration = int(item.get("duration_minutes", 30))
                except (TypeError, ValueError):
                    duration = 30
                importance = str(item.get("importance", task.get("importance", "Medium"))).title()
                if importance not in VALID_IMPORTANCE:
                    importance = task.get("importance", "Medium")
                subtasks.append({
                    "title": str(item["title"]).strip()[:200],
                    "description": str(item.get("description", "")).strip()[:1000],
                    "duration_minutes": max(5, min(720, duration)),
                    "importance": importance,
                })
            if len(subtasks) < 3:
                raise AIServiceError("The AI did not return enough usable subtasks.")
            return {"subtasks": subtasks[:8], "provider": "Groq AI",
                    "note": str(payload.get("message", "Review the suggested subtasks before adding them."))}
        except (AIServiceError, ValueError, TypeError) as exc:
            return {"subtasks": _fallback_breakdown(task), "provider": "Local fallback",
                    "note": f"Groq breakdown was unavailable ({exc}). A local template was used; edit it as needed."}
    return {"subtasks": _fallback_breakdown(task), "provider": "Local fallback",
            "note": "No GROQ_API_KEY configured. A local task-breakdown template was used; edit it as needed."}


def suggest_subtask_deadline(parent_deadline: str | datetime, index: int, count: int,
                             *, now: datetime | None = None) -> datetime:
    """Distribute suggested subtask dates between today and the parent deadline."""
    now = now or local_now()
    deadline = parent_deadline if isinstance(parent_deadline, datetime) else datetime.fromisoformat(str(parent_deadline))
    if deadline.tzinfo is not None:
        deadline = deadline.astimezone().replace(tzinfo=None)
    start_date = now.date()
    end_date = max(start_date, deadline.date())
    span_days = (end_date - start_date).days
    offset = round((index + 1) * span_days / (count + 1)) if count else span_days
    due_date = min(end_date, start_date + timedelta(days=offset))
    # If the parent deadline is today or overdue, use its date/time for every subtask.
    due_time = deadline.time().replace(second=0, microsecond=0)
    return datetime.combine(due_date, due_time)
