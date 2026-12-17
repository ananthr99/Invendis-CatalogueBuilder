"""Long-running work (batch rebuild, Master Catalogue build) runs in a thread; the UI polls its progress."""
import contextvars
import threading
import traceback
import uuid

JOBS = {}


def start(fn, *args):
    """fn(progress, *args) -> result; progress(pct 0..1, message)."""
    jid = uuid.uuid4().hex[:12]
    job = JOBS[jid] = {"id": jid, "status": "running", "progress": 0.0, "message": "Starting…",
                       "result": None, "error": None}

    def progress(pct, msg=""):
        job["progress"], job["message"] = float(pct), msg

    def run():
        try:
            job["result"] = fn(progress, *args)
            job["progress"], job["status"] = 1.0, "done"
        except Exception as e:  # reported to the UI
            traceback.print_exc()
            job["status"], job["error"] = "error", str(e)
            from . import audit
            audit.log("job.error", "job", jid, getattr(fn, "__name__", "job"), str(e)[:300])

    ctx = contextvars.copy_context()          # keeps who started it, for the audit log
    threading.Thread(target=ctx.run, args=(run,), daemon=True).start()
    return job


def get(jid):
    return JOBS.get(jid)
