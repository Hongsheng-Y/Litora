"""Background feed cadence and model-free trend signals for the paper radar."""
from datetime import datetime
import math
import time
from . import picks


def interval(name):
    if name=='Hugging Face':return 900
    if name.startswith('cs.') or name in ('GitHub Trending','OpenReview'):return 3600
    return 10800


def history(c):
    return picks.value(c,'radar:sync',{})


def due(c,names,manual=False,now=None):
    now=time.time() if now is None else now
    state=history(c)
    pending={}
    for name,url in names.items():
        old=state.get(name,{})
        last=old.get('last',0)
        # Explicit refresh may bypass the normal cadence, never a server cooldown.
        if now<old.get('retry',0):continue
        if last and 0<=now-last<(60 if manual else old.get('delay',interval(name))):continue
        pending[name]=url
    return pending


def record(c,name,problem,now):
    state=history(c)
    entry=state.get(name,{})
    entry.update(last=now)
    if problem and problem!='暂无新条目':
        attempts=min(6,entry.get('failures',0)+1)
        delay=min(interval(name),300*2**(attempts-1))
        if 'ICLR' in problem:delay=interval(name)
        retry=getattr(problem,'retry',0)
        entry.update(failures=attempts,delay=delay,retry=max(retry,now+60))
    else:
        entry=dict(last=now,ok=now)
    state[name]=entry
    picks.put(c,'radar:sync',state)


def status(c,hot=False):
    names=picks.registry(c)
    if hot:names={k:v for k,v in names.items() if k=='Hugging Face'}
    logs=history(c)
    feeds={x['name']:x for x in c.execute('select * from feeds') if x['name'] in names}
    ok=revision=0
    errors=[]
    for key,feed in feeds.items():
        meta=logs.get(key,{})
        ok=max(ok,meta.get('ok',0 if feed['error'] else feed['ts']))
        revision=max(revision,feed['ts'])
        if feed['error'] and feed['error']!='暂无新条目':errors.append(key)
    return dict(updated=ok,revision=revision,failed=errors,enabled=bool(names))


def track(p,row,now):
    """Use changes in observed vote totals, never assume a new paper started at zero."""
    if 'votes' not in row:return
    votes=max(0,int(row.get('votes') or 0))
    prev=p.get('_sample')
    if not prev or now<prev[0] or now-prev[0]>86400:
        p['_sample']=[now,votes,0]
    elif now-prev[0]>=300:
        hours=(now-prev[0])/3600
        growth=max(0,votes-prev[1])/max(.25,hours)
        p['_sample']=[now,votes,round(prev[2]*2**(-hours/2)+growth*(1-2**(-hours/2)),4)]
    p['votes']=votes


def published(p):
    if p.get('published_ts'):return p['published_ts']
    try:return datetime.fromisoformat(p['date'][:10]).timestamp()
    except (ValueError,TypeError,KeyError,OverflowError,OSError):return 0


def heat(p,now):
    sample=p.get('_sample')
    velocity=sample[2]*2**(-max(0,now-sample[0])/7200) if sample else 0
    age=max(0,now-published(p))/3600
    return (math.log1p(max(0,p.get('votes') or 0))+1.6*math.log1p(velocity)+.25)/(1+age/36)**.75


def order(rows,hot,window,now):
    if hot:
        seconds={'24h':86400,'7d':604800,'all':0}[window]
        if seconds:rows[:]=[p for p in rows if 0<=now-published(p)<=seconds]
        rows.sort(key=lambda p:(-heat(p,now),-published(p),p['id']))
    else:
        rows.sort(key=lambda p:(-published(p),p['id']))
