"""Local multi-channel retrieval, evidence-aware ranking and diversity reranking."""
from collections import Counter,defaultdict
from datetime import date,timedelta
import json
import math
import re
from . import identity

_STOP=set('an a and or for in with to of are on from the via into at over how by is this our we can it using learning model models method approach towards toward via based across through do as that new'.split())
_WORDS=re.compile(r"[a-z0-9][a-z0-9+]{1,}|[\u4e00-\u9fff]{2,}")
_CONTEXT=re.compile(r'\b(?:3d|4d|mesh|rendering|renderer|gaussians?|splatting|radiance|nerf|ray tracing|point cloud|photogrammetry|geometry)\b')
_GENERIC={'transparency','level of detail','thin structure','geometric consistency','surface normal'}
_GEOM=re.compile(r'\b(?:[234]d gaussian(?:s| splatting| reconstruction)?|gaussian splatting|[234]dgs|nerf|photogrammetry|(?:lidar|point cloud) (?:registration|mapping|odometry|reconstruction)|(?:floorplan|indoor|surface|mesh|scene|urban|aerial|geometry|3d|4d) reconstruction|novel view synthesis|neural rendering|radiance fields?|lidar inertial|lidar based uav|(?:uav|aerial|drone) (?:mapping|reconstruction)|mesh to b rep)\b')
_IMPLEMENT=re.compile(r'\b(?:real time|runtime|latency|throughput|memory footprint|gpu memory|reconstruction error|chamfer distance|geometric accuracy|metric accuracy|cross scene|real world|ablation)\b')
_PRAISE=re.compile(r'\b(?:state of the art|breakthrough|first ever|new paradigm)\b')
_FIELDS=('terms','related','broad','hot')


def words(text):
    return set(_WORDS.findall(text.casefold()))-_STOP


def features(p):
    tokens=_WORDS.findall(p['title'].casefold())
    return (set(tokens)-_STOP)|{a+' '+b for a,b in zip(tokens,tokens[1:])
                               if a not in _STOP and b not in {'a','the','of','and','for','to','in'}}


def affinity(signal,tokens):
    # Exact pairs distinguish e.g. "world model" from a passing mention of "world".
    pairs=[signal[t] for t in tokens if ' ' in t and signal[t]]
    singles=[signal[t] for t in tokens if ' ' not in t and signal[t]]
    def bounded(values):
        strongest=sorted(values,key=lambda v:(abs(v),v),reverse=True)[:3]
        return sum(max(-2,min(2,v)) for v in strongest)
    return .35*bounded(pairs)+(.12 if len(singles)>1 else .05)*bounded(singles)


def locations(pattern,text,title_end):
    """Map canonical terms to their strongest location in a single scan."""
    found={}
    if pattern:
        for m in pattern.finditer(text):
            found.setdefault(m[m.lastindex],3 if m.start()<title_end else 2 if m.start()<title_end+320 else 1)
    return found


def preferences(c,user,today):
    """Strong explicit signals, moderate saves, weak and short-lived opens."""
    history={}
    for table,column,reward,half in [('opened','day',.16,4),('shelf','ts',1.,35),('feedback','ts',1.8,28)]:
        for key,ts,doc,value in c.execute(f'''select a.id,a.{column},i.doc,{('a.value' if table=='feedback' else '1')}
             from {table} a join items i on i.id=a.id where a.user=? order by a.{column} desc limit 100''',(user,)):
            stamp=date.fromisoformat(ts) if table=='opened' else date.fromtimestamp(ts)
            history[key]=(json.loads(doc),reward*value*2**(-max(0,(today-stamp).days)/half))
    signal=Counter()
    for p,reward in history.values():
        for term in features(p):signal[term]+=reward
    return signal


def retrieve(c,u,profile,pref,active,today):
    from .picks import visible,clean
    since=str(today-timedelta(days=30))
    saved={x[0] for x in c.execute('select distinct id from shelf where user=?',(u,))}
    blocked={k for k, in c.execute('select token from recommended where user=?',(u,))}
    for doc, in c.execute('''select doc from items where id in (
         select id from impressions where user=? and day>=?
         union select id from shelf where user=?
         union select id from feedback where user=? and value<0)''',(u,since,u,u)):
        blocked.update(identity.tokens(json.loads(doc)))
    signal=preferences(c,u,today)
    geom=bool(_GEOM.search(clean(profile.get('terms','')+' '+profile.get('focus',''))))
    configured=any(pref[k] for k in _FIELDS[:3]) or pref['focus']
    subject=set(profile.get('cats',[]))
    data=c.execute('select doc from items where day>=? order by day desc,id limit 4500',(since,))
    for p in identity.merge((json.loads(raw) for raw, in data),saved):
        if not p.get('pdf_url') or not visible(p,active) or not blocked.isdisjoint(identity.tokens(p)):continue
        try:age=(today-date.fromisoformat(p['date'][:10])).days
        except (ValueError,TypeError,KeyError):continue
        if not 0<=age<=30:continue
        title=clean(p['title'])
        abstract=clean(p.get('abstract'))
        text=title+'\n'+abstract
        if pref['exclude'] and pref['exclude'].search(text):continue
        author=bool(pref['authors'] and any(pref['authors'].search(clean(a)) for a in p.get('authors') or []))
        if age>7 and not (author or (pref['terms'] and pref['terms'].search(title)) or
                          (pref['focus'] and pref['focus'].search(title)) or (geom and _GEOM.search(title))):continue
        positions=[locations(pref[k],text,len(title)) for k in _FIELDS]
        focus=locations(pref['focus'],text,len(title))
        core=positions[0]
        for term,level in focus.items():core[term]=max(core.get(term,0),level)
        if geom:
            if not _CONTEXT.search(text):
                for term in _GENERIC:core.pop(term,None)
            for m in _GEOM.finditer(text):
                core.setdefault(m.group(),3 if m.start()<len(title) else 2 if m.start()<len(title)+320 else 1)
        hits=[set(group) for group in positions]
        hits[3]-={'state of the art','breakthrough','new paradigm'}
        if age>7 and not (author or 3 in core.values()):continue
        tags=set(p.get('tags',[]))|set(p.get('sources',[]))
        subject_hit=bool(subject&tags)
        tokens=words(title)
        behavioral=affinity(signal,features(p)) if signal else 0
        votes=max(0,p.get('votes') or 0)
        # Missing abstracts are allowed only when the title or author gives a direct signal.
        if len(abstract)<60 and not (author or any(hits[:3])):continue
        if configured and not (any(hits) or author or behavioral>.35 or votes>=5 or
                               ('technical report' in text or 'open weights' in text)):continue
        yield dict(id=p['id'],title=title,text=text,abstract=abstract,age=age,author=author,
                   geometry_title=geom and bool(_CONTEXT.search(title)),tags=tags,subject_hit=subject_hit,behavior=behavioral,votes=votes,tokens=tokens,
                   hits=hits,focus=focus,positions=positions,configured=configured,repo=bool(p.get('repo') or 'github.com/' in text),
                   authors={a.casefold().strip() for a in (p.get('authors') or [])[:3] if a.strip()})


def score(rows,weights):
    from litora.recommendations import _METHOD,_EVIDENCE,_IMPACT,_WEAK,_METRIC
    # IDF is local to the eligible corpus. Repeating the same word cannot inflate a score.
    freq=Counter(t for p in rows for t in set.union(*p['hits']))
    pools=[[] for _ in weights]
    for p in rows:
        title,text,abstract=p['title'],p['text'],p['abstract']
        strength=[]
        for i,matched in enumerate(p['hits']):
            scores=[]
            for t in sorted(matched,key=lambda t:(-p['positions'][i][t],-len(t),t)):
                if any(' '+t+' ' in ' '+longer+' ' for longer,_ in scores):continue
                idf=min(1.7,math.log1p((len(rows)+1)/(freq[t]+1))*.45)
                location=(0,.70,1.35,3.5)[p['positions'][i][t]]
                priority=1.45 if i==0 and t in p['focus'] else 1.
                scores.append((t,(1+idf)*location*priority))
            values=sorted((v for _,v in scores),reverse=True)
            strength.append(sum(v/(j+1) for j,v in enumerate(values[:4])))
        if p['author']:strength[0]+=4
        tier=max(range(3),key=lambda k:strength[k])
        if not any(strength[:3]):tier=3 if p['configured'] else 0
        if not weights[tier] or (p['age']>7 and tier!=0):continue
        evidence=bool(_EVIDENCE.search(_PRAISE.sub('',abstract)))
        measured=bool(_METRIC.search(abstract))
        method=bool(_METHOD.search(abstract))
        impact=bool(_IMPACT.search(_PRAISE.sub('',text)))
        engineering=bool(_IMPLEMENT.search(abstract))
        heat=min(4,math.log2(1+p['votes'])*.65)
        if tier==3 and not (p['behavior']>.35 or strength[3] or
                           (p['votes']>=5 and (measured or p['repo'] or method and evidence))):continue
        direct=3 in p['positions'][tier].values()
        s=(min(46,3.6*strength[tier])+5*direct+4*bool(p['focus'] and tier==0)+3*p['subject_hit']+9*p['author']+
           6*(tier==0 and p['geometry_title'])+2*method+3*evidence+3*measured+3*engineering+3*p['repo']+2*impact+heat+
           max(-16,min(10,10*p['behavior']))-9*bool(_WEAK.search(text))-
           min(p['age'],7)-(4 if p['age']>3 else 0)-.45*max(0,p['age']-7)-3*(len(abstract)<60))
        reasons=sorted(p['hits'][tier],key=lambda t:(-p['positions'][tier][t],t not in p['focus'],-len(t),t))[:3]
        if p['author']:reasons.append('关注作者')
        if p['behavior']>.35:reasons.append('与正向反馈相关')
        if measured:reasons.append('摘要含量化结果')
        elif evidence:reasons.append('摘要提及实验或评估')
        if p['repo']:reasons.append('公开代码')
        if heat>=2:reasons.append('社区关注')
        p.update(score=s,reason=' · '.join(reasons) or ', '.join(sorted(p['tags'])[:2]),tier=tier)
        pools[tier].append(p)
    for pool in pools:pool.sort(key=lambda a:(-a['score'],a['id']))
    return pools


def diversify(pools,quota,n):
    # Greedy maximal marginal relevance over a short list per channel.
    # Incremental overlap tracking bounds work even for large daily batches.
    result=[]
    term_index=defaultdict(list)
    lengths=[]
    authors=Counter()
    seen=set()
    remaining=quota[:]
    while len(result)<n:
        active=[k for k,pool in enumerate(pools) if pool]
        if not active:break
        eligible=[k for k in active if remaining[k]>0] or [min(active)]
        best=None
        for k in eligible:
            for index,row in enumerate(pools[k][:18]):
                if row.get('compared',-1)!=len(result):
                    overlap=Counter(j for term in row['tokens'] for j in term_index.get(term,()))
                    similarity=max((count/math.sqrt(len(row['tokens'])*lengths[j])
                                    for j,count in overlap.items()),default=0)
                    row.update(compared=len(result),penalty=24*similarity)
                penalty=row['penalty']
                if any(authors[a] for a in row['authors']):penalty+=7
                value=row['score']-penalty+18*max(0,remaining[k])/max(1,n)
                if best is None or value>best[0]:best=value,k,index
        _,k,index=best
        row=pools[k].pop(index)
        if row['title'] in seen:continue
        seen.add(row['title'])
        for term in row['tokens']:term_index[term].append(len(result))
        lengths.append(len(row['tokens']))
        authors.update(row['authors'])
        result.append(dict(id=row['id'],tier='P'+str(k),reason=row['reason'],score=round(row['score'],2)))
        remaining[k]-=1
    return result


def rank(c,u,profile,n,pref,active,weights,quota):
    rows=list(retrieve(c,u,profile,pref,active,date.today()))
    pools=score(rows,weights)
    # Reserve older, directly matched work only to fill missing core slots.
    fresh=[p for p in pools[0] if p['age']<=7]
    reserves=[p for p in pools[0] if p['age']>7]
    pools[0]=fresh+reserves[:max(0,quota[0]-len(fresh))]
    return diversify(pools,quota,n)
