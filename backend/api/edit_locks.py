"""One person edits a datasheet at a time.

Whoever saves a change first holds the datasheet; anyone else who opens it sees "Being edited by X" and can only
view it. The holder's page keeps the hold alive while it is open (a heartbeat every 30 seconds); it is released
when they leave, or TTL seconds after their last sign of life (a closed laptop, a lost connection). Management and
the admin may take over a hold. Kept in memory: the backend runs as one process, and after a restart nobody holds
anything, which is safe (the next save takes the hold again)."""
import threading
import time

from core.timeutil import now_iso

TTL = 120                                   # seconds without a heartbeat before a hold lapses
_lock = threading.Lock()
_holds: dict[str, dict] = {}                # pid -> {"email", "name", "since", "seen"}


def _alive(h) -> bool:
    return bool(h) and time.time() - h["seen"] < TTL


def holder(pid: str) -> dict | None:
    """Who holds this datasheet now: {"email", "name", "since"}, or None."""
    with _lock:
        h = _holds.get(pid)
        if not _alive(h):
            _holds.pop(pid, None)
            return None
        return {k: h[k] for k in ("email", "name", "since")}


def held_by_other(pid: str, me: dict) -> dict | None:
    h = holder(pid)
    return h if h and h["email"].lower() != (me.get("email") or "").lower() else None


def acquire(pid: str, me: dict, take: bool = False) -> dict | None:
    """Take or refresh the hold. Returns None when it is ours now, or the other holder when it isn't
    (take=True: take it over anyway)."""
    email = (me.get("email") or "").lower()
    with _lock:
        h = _holds.get(pid)
        if _alive(h) and h["email"] != email and not take:
            return {k: h[k] for k in ("email", "name", "since")}
        if _alive(h) and h["email"] == email:
            h["seen"] = time.time()
        else:
            _holds[pid] = {"email": email, "name": me.get("name") or email, "since": now_iso(), "seen": time.time()}
        return None


def release(pid: str, me: dict):
    with _lock:
        h = _holds.get(pid)
        if h and h["email"] == (me.get("email") or "").lower():
            _holds.pop(pid, None)
