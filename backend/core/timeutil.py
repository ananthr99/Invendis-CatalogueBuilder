"""Timestamps that say which time zone they are in.

The app shows times in IST (dd-mm-yyyy hh:mm:ss) whatever time zone the server runs in, so stored times carry
their offset, e.g. 2026-12-24T19:25:03+05:30 (or +00:00 on a server set to UTC). Older entries written without an
offset were made in India and are read as IST by the frontend."""
from datetime import datetime


def now_iso() -> str:
    """The current time with the server's UTC offset, to the second."""
    return datetime.now().astimezone().isoformat(timespec="seconds")
