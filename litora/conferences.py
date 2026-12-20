"""Keep a last-known-good calendar between launches. No network on the request thread."""
from datetime import datetime,timezone
import json
import math
import threading
import time

from litora import native_deadlines as source
from . import library as lib

_lock=threading.Condition()
_pending=False
_failed_at=0
TTL=6*3600


def _refresh(force):
    global _pending,_failed_at
    try:
        snapshot=source.list_deadlines(force=force)
        with lib.db() as c:
            c.execute("insert or replace into state values('calendar:ccfddl:1',?)",(lib.dump(snapshot),))
        with _lock:_failed_at=0
    except Exception:
        with _lock:_failed_at=time.time()
    finally:
        with _lock:
            _pending=False
            _lock.notify_all()


def view(force=False, *, wait=False):
    global _pending
    # Follow an in-flight sync without sleeping or holding a database connection.
    with _lock:
        if wait and not _lock.wait_for(lambda: not _pending,timeout=12):
            return dict(pending=True,unchanged=True)
        running=_pending
    with lib.db() as c:
        row=c.execute("select v from state where k='calendar:ccfddl:1'").fetchone()
    now=datetime.now(timezone.utc)
    events=[]
    fetched=None
    if row:
        try:
            snapshot=json.loads(row[0])
            fetched=datetime.fromisoformat(snapshot['fetched_at'].replace('Z','+00:00'))
            for event in snapshot['events']:
                deadline=datetime.fromisoformat(event['deadline_utc'].replace('Z','+00:00'))
                seconds=math.ceil((deadline-now).total_seconds())
                if seconds>0:events.append({**event,'remaining_seconds':seconds})
        except (TypeError,KeyError,ValueError,AttributeError):
            fetched=None
            events=[]
    stale=not fetched or not fetched.tzinfo or not 0<=(now-fetched).total_seconds()<TTL
    with _lock:
        if running and not _pending:
            # The worker committed while we were reading the old snapshot.
            return view()
        if not _pending and (force or stale and time.time()-_failed_at>180):
            _pending=True
            threading.Thread(target=_refresh,args=(force,),name='calendar-sync',daemon=True).start()
        return dict(events=events,fetched_at=fetched.isoformat() if fetched else None,
                    pending=_pending,failed=bool(_failed_at and not _pending))
