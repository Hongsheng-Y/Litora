"""Maintenance of replaceable assets only. The permanent paper library is never a target."""
import json
import re
import threading
import time
from litora import reading_shelf as shelf
from . import library as lib, preparation, media, identity

_gate=threading.Lock()
_BUNDLE={'paper.pdf','zh.md','metadata.json'}


def protected(c):
    keys=set()
    saved=set()
    images=set()
    for u,k,doc in c.execute('select distinct user,shelf.id,items.doc from shelf left join items on shelf.id=items.id'):
        saved.add(k)
        keys.add((shelf._digest(u),shelf._digest(k)))
        images.add(media.thumbnail_name(u,k))
        if doc:saved.update(identity.tokens(json.loads(doc)))
    if saved:
        for raw, in c.execute('select doc from items'):
            paper=json.loads(raw)
            if not saved.isdisjoint(identity.tokens(paper)):saved.add(paper['id'])
        # Protect equivalent records even when one was created by a legacy import.
        users=[r[0] for r in c.execute('select name from person')]
        for k in saved:
            if k.startswith(('t:','id:','doi:')):continue
            for u in users:
                keys.add((shelf._digest(u),shelf._digest(k)))
                images.add(media.thumbnail_name(u,k))
    return keys,saved,images


def _safe(path):
    return path.resolve()==path and not path.is_symlink() and not getattr(path,'is_junction',lambda:False)()


def inspect_cache(action='stats'):
    """Count removable assets or remove known files with a second, locked age check."""
    if action not in ('stats','expired','clear'):raise ValueError('无效操作。')
    manual=action=='clear'
    deleting=action!='stats'
    size=count=skipped=0
    cutoff=time.time()-shelf.CACHE_TTL_SECONDS
    with _gate,lib.db() as c:
        if manual:
            with preparation.lock:
                preparation.cancel_waiting()
                for job in list(preparation.jobs.values()):
                    if not job.running():job.cancel()
                preparation.errors.clear()
            for user,day,doc in c.execute("select user,day,doc from editions where category=''").fetchall():
                # No surprise paid re-generation immediately after the user clears the cache.
                for item in json.loads(doc):
                    c.execute('insert or replace into paused_readings values(?,?,?)',(user,item['id'],day))
            c.commit()
        keys,saved,images=protected(c)
        root=shelf._cache_root()
        for owner in root.iterdir() if root.is_dir() else ():
            if not shelf._HASH.fullmatch(owner.name) or not _safe(owner) or not owner.is_dir():continue
            for folder in owner.iterdir():
                key=folder.name
                if not shelf._HASH.fullmatch(key) or (owner.name,key) in keys:continue
                try:
                    if not _safe(folder) or not folder.is_dir():continue
                    if action=='expired' and folder.stat().st_mtime>cutoff:continue
                    files=list(folder.iterdir())
                    if not files or not all(f.name in _BUNDLE and _safe(f) and f.is_file() for f in files):continue
                    amount=sum(f.stat().st_size for f in files)
                    if deleting:
                        if shelf._LOCKS[int(key[:2],16)%len(shelf._LOCKS)].locked():
                            skipped+=1
                            continue
                        with shelf._locked(key):
                            if not _safe(folder) or not folder.exists():continue
                            if not manual and folder.stat().st_mtime>cutoff:continue
                            member=shelf._membership(owner.name,key)
                            if member.exists() and shelf._read_json(member).get('saved_at'):continue
                            if any(not _safe(f) for f in files):continue
                            for f in files:f.unlink(missing_ok=True)
                            folder.rmdir()
                    size+=amount
                    count+=1
                except (OSError,ValueError,shelf.ReadingShelfError):skipped+=1
        thumbs=lib.DATA/'thumbnails'
        for f in thumbs.glob('*.jpg') if _safe(thumbs) else ():
            if not re.fullmatch('[a-f0-9]{64}\\.jpg',f.name) or f.name in images:continue
            try:
                if not _safe(f) or not f.is_file():continue
                stat=f.stat()
                if action=='expired' and stat.st_mtime>cutoff:continue
                if deleting:f.unlink()
                count+=1
                size+=stat.st_size
            except OSError:skipped+=1
        for k,n,created in c.execute("""select k,length(cast(v as blob)),created from state
                left join brief_age on k=brief_age.name where k like 'brief:%'""").fetchall():
            if k[6:] in saved:continue
            if action=='expired' and (not created or created>cutoff):continue
            if deleting:
                c.execute('delete from state where k=?',(k,))
                c.execute('delete from brief_age where name=?',(k,))
            size+=n
            count+=1
        if deleting:
            c.execute('delete from paused_readings where day<date("now","localtime","-2 days")')
            media.lookup.cache_clear()
            if manual:c.execute('delete from preview_urls')
            else:c.execute('delete from preview_urls where created<=?',(cutoff,))
    return dict(bytes=size,count=count,skipped=skipped)


def maintain():
    timer=threading.Event()
    while True:
        try:inspect_cache('expired')
        except Exception as exc:
            with (lib.DATA/'desktop.log').open('a',encoding='utf8') as log:
                print('cache',type(exc).__name__,file=log)
        timer.wait(1800)
