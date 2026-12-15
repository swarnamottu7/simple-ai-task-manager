"""Application-local clock used for deadlines and relative natural-language dates."""
from datetime import datetime
import os
try:
    # Python 3.9+ includes zoneinfo in the standard library.
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # Python 3.8 compatibility
    from backports.zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def local_now() -> datetime:
    """Return current app-local time as a naive datetime for SQLite compatibility.

    Codespaces often runs in UTC. Defaulting the app to Asia/Kolkata keeps the
    initial UI aligned with the project's deployment context; APP_TIMEZONE can
    override this (for example, Europe/London or America/New_York).
    """
    timezone_name = os.environ.get("APP_TIMEZONE", "Asia/Kolkata")
    try:
        return datetime.now(ZoneInfo(timezone_name)).replace(tzinfo=None)
    except ZoneInfoNotFoundError:
        return datetime.now()


def local_today():
    return local_now().date()
