"""Coordinate desktop and scheduled jobs without holding the library database."""
import os
import threading
import time
from contextlib import contextmanager
from .runtime import data_dir

_locks={'daily':threading.Lock(),'arxiv':threading.Lock()}


@contextmanager
def exclusive(name):
    folder=data_dir()/'locks'
    folder.mkdir(parents=True,exist_ok=True)
    with _locks[name], (folder/(name+'.lock')).open('a+b') as file:
        if os.name=='nt':
            import msvcrt
            file.seek(0)
            deadline=time.monotonic()+150
            while True:
                try:
                    msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
                    break
                except PermissionError:
                    if time.monotonic()>=deadline:raise TimeoutError(name)
                    time.sleep(.08)
        else:
            import fcntl
            fcntl.flock(file,fcntl.LOCK_EX)
        yield folder


@contextmanager
def arxiv_slot():
    # One request at a time, including RSS, with >=3 seconds between starts.
    with exclusive('arxiv') as folder:
        stamp=folder/'arxiv.last'
        try:elapsed=time.monotonic()-float(stamp.read_text('ascii'))
        except (OSError,ValueError):elapsed=3
        if elapsed<3:time.sleep(3-max(0,elapsed))
        stamp.write_text(str(time.monotonic()),'ascii')
        yield
