# Smart AI Daily Task Manager

A lightweight task-management application built with Python, Streamlit, and SQLite. It combines a transparent Python decision engine with optional Groq-powered natural-language understanding. The app continues to work without an API key using clearly labelled local fallback behavior.

**Python 3.8 compatibility:** This edition pins Streamlit to 1.39.0 and uses the `backports.zoneinfo` package on Python 3.8. Python 3.8 is end-of-life; upgrade Python when your operating system allows it.

## AI features

### A. Natural-language task capture

Describe one or more tasks in ordinary language, for example: "Finish my Python assignment by tomorrow evening. It is very important and will take around 3 hours." The app extracts a title, description, importance, deadline, and duration. It displays editable drafts and requires explicit confirmation before inserting anything into SQLite. Multiple tasks can be separated by new lines or semicolons.

### B. Task breakdown

Select a pending parent task and ask the assistant to break it into smaller, actionable steps. The app suggests subtask names, descriptions, importance, durations, and staged deadlines. Users can edit or deselect each step before adding them. Subtasks are stored with a `parent_task_id` relationship and displayed under their parent reference.

### Groq configuration (optional)

The app uses Groq's OpenAI-compatible Chat Completions endpoint with JSON-object output. No Groq SDK or extra Python package is required; the integration uses Python's standard library.

In GitHub Codespaces:

1. Open your repository on GitHub and go to **Settings → Secrets and variables → Codespaces**.
2. Add a new secret named `GROQ_API_KEY` and paste your key as its value.
3. Rebuild/restart the Codespace if needed, then restart Streamlit.
4. Optionally set `GROQ_MODEL` to change the model. The default is `openai/gpt-oss-20b`.

Never paste your key into Python files or commit it to Git. The key is read from the environment or Streamlit secrets. If it is absent or the API is unavailable, the app switches to its local parser/template and labels the output **Local fallback**. Review all extracted values before saving; AI-generated dates and estimates can be wrong. The app's relative-date interpretation defaults to `Asia/Kolkata`; set `APP_TIMEZONE` to an IANA timezone (for example, `Europe/London`) to change it.

## Features mapped to the specification

| Requirement | Implementation |
|---|---|
| FR01–FR02: create tasks and store details | `app.py`, `database.py`; manual and natural-language capture |
| FR03: calculate priority | `agent.py` |
| FR04: detect urgent and overdue tasks | `agent.py` |
| FR05: rank pending tasks | `agent.py` |
| FR06: generate a daily schedule | `scheduler.py` |
| FR07: mark tasks completed / reopen | `database.py`, `app.py` |
| FR08: reschedule unfinished tasks | Schedule is recalculated from all pending tasks on every rerun |
| FR09: productivity dashboard | `statistics_service.py`, `app.py` |
| FR10: persistence across app restarts | `database.py` using SQLite |

## Architecture

- **Perception / input:** Streamlit manual form and optional Groq natural-language capture collect title, description, importance, deadline, and duration. AI captures remain reviewable drafts until confirmed.
- **Task decomposition:** Optional Groq breakdown (or local template fallback) proposes linked subtasks for a selected parent task; users approve before saving. A parent with subtasks is treated as a project group, not a second schedulable work item. Its status follows its children, and productivity statistics count actionable leaf tasks rather than double-counting group containers.
- **Persistence:** SQLite stores tasks, status, and timestamps.
- **Analysis and decision:** `agent.py` calculates urgency, priority score, label, and human-readable reason.
- **Action:** `scheduler.py` creates a schedule in the selected daily availability window.
- **Feedback:** Completing, reopening, editing, or deleting a task triggers a rerun; the schedule is freshly generated using the updated pending task list.
- **Dashboard:** `statistics_service.py` calculates completion and workload metrics.

## Run locally on Ubuntu with Python 3.8

This project version is prepared for Python 3.8.10. Open a terminal in this project folder and run:

```bash
python3 -m pip install --user -r requirements.txt
python3 -m streamlit run app.py
```

If `pip` is missing, install it with `sudo apt update && sudo apt install -y python3-pip`. The app uses the Python 3.8-compatible Streamlit 1.39.0 release and a `zoneinfo` backport.

## Run in GitHub Codespaces

1. Upload/extract this folder into your GitHub repository, or replace the existing project files with its contents.
2. Open the repository in **GitHub Codespaces**.
3. In the Codespaces terminal, run:

   ```bash
   python3 -m pip install -r requirements.txt
   ```

4. Start the app:

   ```bash
   python3 -m streamlit run app.py --server.address 0.0.0.0
   ```

5. Open the forwarded **8501** port from the **Ports** tab.

No local installation on the college computer is required. Python and packages run inside the Codespace.

## Priority calculation

The score is intentionally explainable:

| Factor | Points |
|---|---:|
| High / Medium / Low importance | 50 / 30 / 10 |
| Deadline overdue | +50 urgency +15 overdue bonus |
| Due within 6 hours | +40 urgency |
| Due within 24 hours | +30 urgency |
| Due within 3 days | +20 urgency |
| Due within 7 days | +10 urgency |
| More than 7 days away | +0 urgency |

Priority label thresholds:

- **Critical:** score ≥ 80
- **High:** score ≥ 65
- **Medium:** score ≥ 40
- **Low:** score < 40

Urgency is measured relative to the current system time. The app displays the score and a plain-language reason so users can understand the agent's recommendation.

## Scheduling behavior and assumptions

- Only pending tasks are considered.
- Overdue tasks are always considered; future tasks are included when their deadline date is within the selected planning horizon (default: 7 days).
- Tasks are ordered by priority score (highest first), then earliest deadline, then task ID.
- Tasks are placed sequentially inside the chosen daily availability window with a configurable buffer between tasks.
- For today's plan, scheduling starts no earlier than the current time.
- Tasks that do not fit are shown separately. Each scheduled task is flagged as **On time** or **After deadline** based on its planned finish time.
- The schedule is a recommendation, not a calendar booking. It is recomputed whenever the app reruns; no fixed schedule blocks are stored in SQLite.

## Database and persistence

The database is created automatically at `data/tasks.db`. The app includes migrations for earlier prototype databases, adding `updated_at`, `completed_at`, and `parent_task_id` columns when missing. Deleting a parent task leaves its subtasks in place and clears their parent link.

Codespaces storage persists while the Codespace is retained. Do not delete the Codespace if you need its local SQLite file. For important data, back up `data/tasks.db` or commit an exported backup outside the ignored database path.

You can override the DB location with the `TASK_MANAGER_DB` environment variable.

## Run automated tests

The core logic and database are tested with Python's built-in `unittest`, so no test framework install is necessary:

```bash
python -m unittest discover -s tests -v
```

The tests use a temporary SQLite database and do not modify your real task data.

## AI behavior and privacy notes

- Task descriptions are sent to Groq only when `GROQ_API_KEY` is configured and the user clicks an AI action.
- If no key exists, local extraction and task-breakdown templates run without a network request.
- AI output is never written to the database automatically. Users must review and confirm task drafts/subtasks.
- Do not send sensitive personal information in task descriptions. Groq API processing is subject to Groq's current terms and privacy policy.
- The model is not trusted to perform database actions. Python validates, renders, and saves only the fields that the user confirms.
