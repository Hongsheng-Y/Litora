"""Two concurrent full-text jobs, shared by the feed and open reader."""
from concurrent.futures import ThreadPoolExecutor
from threading import RLock,Timer
from . import library as lib

pool=ThreadPoolExecutor(2,thread_name_prefix='litora-read')
lock=RLock()
jobs={}
errors={}
automatic=set()
waiting={}
timer=None


def _generate(u,p):
    from litora import reading_shelf as shelf
    key=p['id']
    record=shelf.prepare(u,{**p,'publish_date':p.get('date'),'categories':p.get('tags')})
    with lib.db() as c:
        c.execute('delete from paused_readings where user=? and id=?',(u,key))
        if c.execute('select 1 from shelf where id=? and user=?',(key,u)).fetchone():
            shelf.save(u,p)
        c.execute("update items set doc=json_set(doc,'$.title_zh',?,'$.acronym',?) where id=?",
                  (record.get('title_zh',''),record.get('acronym',''),key))
    return record


def finished(pair,f):
    from litora.reading_shelf import ReadingShelfError
    with lock:
        jobs.pop(pair,None)
        automatic.discard(pair)
        if f.cancelled():return
        exc=f.exception()
        if exc:
            errors[pair]=str(exc) if isinstance(exc,ReadingShelfError) else '生成未完成，请检查模型与网络。'
            if len(errors)>100:errors.pop(next(iter(errors)))
        else:
            # Reuse the reading pool after the guide is available. No remote fetch.
            from .media import local_cover
            pool.submit(local_cover,*pair)


def submit(u,p,retry=False):
    key=(u,p['id'])
    with lock:
        if retry:
            waiting.pop(key,None)
            automatic.discard(key)
        if key in jobs:return jobs[key]
        if key in errors and not retry:return
        errors.pop(key,None)
        job=pool.submit(_generate,u,p)
        jobs[key]=job
        if not retry:automatic.add(key)
        job.add_done_callback(lambda f:finished(key,f))
        return job


def cancel_waiting():
    global timer
    with lock:
        if timer:timer.cancel()
        timer=None
        waiting.clear()


def _flush(batch):
    global timer
    with lock:
        if batch is not timer:return
        timer=None
        for (user,_),paper in waiting.items():
            submit(user,paper)
        waiting.clear()


def warm(u,rows,*,delay=False):
    from litora import reading_shelf as shelf
    global timer
    with lib.db() as c:
        paused={r[0] for r in c.execute("select p.id from paused_readings p join editions e on e.user=p.user and e.day=p.day where p.user=?",(u,))}
        papers=[lib.get(c,r['id']) for r in rows if r['id'] not in paused]
    keep={(u,p['id']) for p in papers if p.get('pdf_url')}
    with lock:
        for key in automatic-keep:
            jobs[key].cancel()
        if timer and set(waiting).issubset(keep) and keep<=waiting.keys()|jobs.keys()|errors.keys():
            return
        cancel_waiting()
        for p in papers:
            key=(u,p['id'])
            if key in keep and key not in jobs and key not in errors and not shelf.pdf_path(*key):
                waiting[key]=p
        if not waiting:return
        if delay:
            # Rapid rotations should not pay for discarded batches.
            batch=Timer(2,lambda:_flush(batch))
            batch.daemon=True
            timer=batch
            batch.start()
        else:
            _flush(None)


def status(u,ids):
    from litora import reading_shelf as shelf
    with lock:
        return {k:('ready' if shelf.pdf_path(u,k) else 'pending' if (u,k) in jobs or (u,k) in waiting else
                   errors.get((u,k),'idle')) for k in ids[:24]}
