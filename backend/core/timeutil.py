"""Timestamps that say which time zone they are in.

The app shows times in India time (dd-mm-yyyy hh:mm:ss, "IST" not written) whatever time zone the server runs in, so stored times carry
their offset, e.g. 2026-12-24T19:25:03+05:30 (or +00:00 on a server set to UTC). Older entries written without an
offset were made in India and are read as India time by the frontend."""
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def now_iso() -> str:
    """The current time with the server's UTC offset, to the second."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def fmt_ist(iso: str) -> str:
    """dd-mm-yyyy hh:mm:ss (24-hour, India time), as everywhere in the app (times without an offset were made in India)."""
    if not iso:
        return ""
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return str(iso)
    if d.tzinfo is None:
        d = d.replace(tzinfo=IST)
    return d.astimezone(IST).strftime("%d-%m-%Y %H:%M:%S")
