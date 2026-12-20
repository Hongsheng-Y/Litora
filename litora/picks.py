"""Profile-scoped daily editions. Ranking is local and does not spend model tokens."""
import json
import os
import re
from datetime import date,timedelta,datetime
from functools import lru_cache
from . import library as lib, sources, identity

FIELDS=('terms','focus','related','broad','authors','exclude','goal','background','hot')
WEIGHTS=[55,25,12,8]


def value(c,key,default):
    row=c.execute('select v from state where k=?',(key,)).fetchone()
    return json.loads(row[0]) if row else default


def put(c,key,data):
    c.execute('insert or replace into state values(?,?)',(key,lib.dump(data)))


def registry(c):
    cfg=value(c,'subscriptions',dict(custom={},removed=[]))
    return {k:v for k,v in {**sources.FEEDS,**cfg['custom']}.items() if k not in cfg['removed']}


def subscriptions(c,b):
    cfg=value(c,'subscriptions',dict(custom={},removed=[]))
    name=b.get('name','').strip()
    if b.get('remove'):
        if name not in registry(c):raise ValueError('信息源不存在。')
        if name in sources.FEEDS:cfg['removed'].append(name)
        else:cfg['custom'].pop(name)
        c.execute('delete from feeds where name=?',(name,))
    elif b.get('restore') and name in cfg['removed']:
        cfg['removed'].remove(name)
    else:
        if not name or len(name)>45 or name in sources.FEEDS or name in registry(c) or name in ('arXiv','研究博客','本地','__proto__') or name.startswith('cs.'):
            raise ValueError('请输入不重复的信息源名称。')
        url=b['url'].strip()
        if url in registry(c).values():raise ValueError('该地址已经订阅。')
        cfg['custom'][name]=url
    history=value(c,'radar:sync',{})
    if name in history:
        history.pop(name)
        put(c,'radar:sync',history)
    put(c,'subscriptions',cfg)
    c.execute('delete from editions')


def profile_fields(b):
    p={k:str(b.get(k,'')).strip()[:3200] for k in FIELDS}
    p['cats']=[v for v in b.get('cats',[]) if v in sources.FEEDS]
    weights=[int(v) for v in b.get('weights',WEIGHTS)]
    if len(weights)!=4 or min(weights)<0 or sum(weights)!=100:raise ValueError('四个方向的比例之和须为 100%。')
    p.update(weights=weights,custom=True)
    if b.get('dailyLimit') not in (None,''):
        limit=int(b['dailyLimit'])
        if not 1<=limit<=1000:raise ValueError('每天可推荐 1 至 1000 篇，请选择本机更新时间。')
        p['dailyLimit']=limit
    if b.get('updateAt'):
        at=str(b['updateAt']).strip()
        if not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',at):raise ValueError('每天可推荐 1 至 1000 篇，请选择本机更新时间。')
        p['updateAt']=at
    return p


_TEMPLATE_SECTIONS={
    '基本信息':'_meta','基本配置':'_meta','profile':'_meta','basic info':'_meta','metadata':'_meta','meta':'_meta','settings':'_meta',
    '研究背景':'background','背景':'background','background':'background','bio':'background',
    '优先解决的问题':'focus','优先方向':'focus','重点问题':'focus','priority topics':'focus','priority':'focus','focus':'focus',
    'p0':'terms','核心研究':'terms','核心方向':'terms','core research':'terms','core':'terms','terms':'terms',
    'p1':'related','交叉方向':'related','相关方向':'related','related topics':'related','related':'related',
    'p2':'broad','基础技术':'broad','基础方向':'broad','foundations':'broad','foundation':'broad','broad':'broad',
    'p3':'hot','前沿探索':'hot','探索方向':'hot','discovery':'hot','hot':'hot',
    '重点作者或团队':'authors','重点作者':'authors','关注作者':'authors','preferred authors or teams':'authors','preferred authors':'authors','authors':'authors',
    '过滤关键词':'exclude','排除关键词':'exclude','排除词':'exclude','excluded keywords':'exclude','exclude':'exclude','exclusions':'exclude',
    '阅读目标':'goal','目标':'goal','reading goals':'goal','reading goal':'goal','goal':'goal','goals':'goal',
}
_TEMPLATE_KEYS={
    **_TEMPLATE_SECTIONS,
    '画像名称':'name','名称':'name','profile name':'name','name':'name',
    '关注学科':'cats','学科':'cats','subjects':'cats','subject':'cats','categories':'cats','cats':'cats',
    '方向占比':'weights','推荐权重':'weights','占比':'weights','权重':'weights','weights':'weights','weight':'weights','mix':'weights','shares':'weights',
    '每日推荐篇数':'dailyLimit','每日篇数':'dailyLimit','daily papers':'dailyLimit','daily limit':'dailyLimit','limit':'dailyLimit',
    '本机更新时间':'updateAt','更新时间':'updateAt','local update time':'updateAt','update time':'updateAt','update at':'updateAt',
}
_CAT_MAP={k.lower():k for k in sources.FEEDS if k.startswith('cs.')}
_TIER_INDEX={'terms':0,'related':1,'broad':2,'hot':3}


_RE_CLEAN_HEADING=re.compile(r'[`*_#]+')
_RE_PCT=re.compile(r'[(\[（【\s-]\s*(\d{1,3})\s*%?\s*[)\]）】]?\s*$')
_RE_HEADING_SPLIT=re.compile(r'[·•\-—–:/：|]+')
_RE_BULLET=re.compile(r'^\s*(?:[-*+•]|\d+[.)、])\s+')
_RE_FENCE=re.compile(r'```(?:markdown|md)?\s*\n([\s\S]*?)\n```',re.I)
_RE_COMMENT=re.compile(r'<!--[\s\S]*?-->')
_RE_RULE=re.compile(r'[-*_]{3,}')
_RE_MD_HEADING=re.compile(r'^#{1,4}\s+(.+?)\s*#*$')
_RE_KV=re.compile(r'^(?:[-*+•]\s+)?[*_`]*([^:`：\n]{1,40})[*_`]*\s*[:：]\s*(.+)$')
_RE_CAT=re.compile(r'cs\.[a-z]{2}',re.I)
_RE_INT=re.compile(r'-?\d+')
_RE_TIME=re.compile(r'\b([01]?\d|2[0-3]):([0-5]\d)\b')
_RE_TERM_SPLIT=re.compile(r'[,，、;；]+')
_RE_CTRL=re.compile(r'[\x00-\x1f]')
_RE_BAD_NAME=re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _match_heading(raw):
    text=_RE_CLEAN_HEADING.sub('',raw).strip()
    pct=_RE_PCT.search(text)
    weight=int(pct[1]) if pct and ('%' in pct[0] or any(c in pct[0] for c in '([（【')) else None
    if weight is not None:text=text[:pct.start()].strip()
    low=text.lower()
    if low in _TEMPLATE_SECTIONS:return _TEMPLATE_SECTIONS[low],weight
    for part in _RE_HEADING_SPLIT.split(low):
        part=part.strip()
        if part in _TEMPLATE_SECTIONS:return _TEMPLATE_SECTIONS[part],weight
    return None,None


def _clean_item(line):
    return _RE_BULLET.sub('',line).strip().strip('`')


def parse_profile_markdown(raw):
    if not isinstance(raw,str):raise ValueError('模板文件为空或过大（上限 64 KB）。')
    text=raw.lstrip('\ufeff').replace('\r\n','\n').replace('\r','\n').strip()
    if not text or len(text.encode('utf8'))>65536:raise ValueError('模板文件为空或过大（上限 64 KB）。')
    fence=_RE_FENCE.fullmatch(text)
    if fence:text=fence[1]
    text=_RE_COMMENT.sub('',text)
    parsed={k:'' for k in FIELDS}
    parsed.update(name='',cats=[],weights=None)
    section=None
    buckets={k:[] for k in FIELDS}
    heading_weights={}
    recognized=False

    def apply_kv(key,value):
        nonlocal recognized
        value=value.strip().strip('`')
        if not value:return
        recognized=True
        if key=='name':
            parsed['name']=_RE_CTRL.sub('',value.strip('*_ "\'')).strip()[:45]
        elif key=='cats':
            found=[_CAT_MAP[m.lower()] for m in _RE_CAT.findall(value) if m.lower() in _CAT_MAP]
            parsed['cats']=list(dict.fromkeys(parsed['cats']+found))
        elif key=='weights':
            nums=[int(x) for x in _RE_INT.findall(value)]
            if len(nums)!=4 or min(nums)<0 or sum(nums)!=100:raise ValueError('四个方向的比例之和须为 100%。')
            parsed['weights']=nums
        elif key=='dailyLimit':
            m=_RE_INT.search(value)
            limit=int(m[0]) if m else 0
            if not 1<=limit<=1000:raise ValueError('每天可推荐 1 至 1000 篇，请选择本机更新时间。')
            parsed['dailyLimit']=limit
        elif key=='updateAt':
            m=_RE_TIME.search(value)
            if not m:raise ValueError('每天可推荐 1 至 1000 篇，请选择本机更新时间。')
            parsed['updateAt']=f'{int(m[1]):02d}:{m[2]}'
        elif key in buckets:
            buckets[key].append(value)

    for raw_line in text.splitlines():
        line=raw_line.strip()
        if not line or line.startswith('>') or _RE_RULE.fullmatch(line):continue
        heading=_RE_MD_HEADING.match(line)
        if heading:
            target,weight=_match_heading(heading[1])
            section=target
            if target in _TIER_INDEX and weight is not None:
                heading_weights[_TIER_INDEX[target]]=weight
            continue
        kv=_RE_KV.match(line)
        if kv:
            k_norm=' '.join(kv[1].strip().lower().split())
            mapped=_TEMPLATE_KEYS.get(k_norm)
            if mapped and mapped!='_meta' and (section in (None,'_meta') or mapped not in buckets):
                apply_kv(mapped,kv[2])
                continue
        if section in buckets:
            item=_clean_item(line)
            if item:
                buckets[section].append(item)
                recognized=True

    for k in FIELDS:
        if not buckets[k]:continue
        if k in ('background','goal'):
            parsed[k]='\n'.join(buckets[k]).strip()[:3200]
        else:
            parts=[s.strip() for chunk in buckets[k] for s in _RE_TERM_SPLIT.split(chunk) if s.strip()]
            parsed[k]=', '.join(dict.fromkeys(parts))[:3200]
    if parsed['weights'] is None:
        if len(heading_weights)==4:
            nums=[heading_weights[i] for i in range(4)]
            if min(nums)<0 or sum(nums)!=100:raise ValueError('四个方向的比例之和须为 100%。')
            parsed['weights']=nums
            recognized=True
        else:
            parsed['weights']=list(WEIGHTS)
    if not recognized:raise ValueError('未识别到有效的研究画像字段，请参考模板格式填写。')
    return parsed


def import_profile_markdown(c,raw,*,apply=False):
    parsed=parse_profile_markdown(raw)
    if not apply:return dict(applied=False,profile=parsed)
    name=parsed.get('name','').strip()
    valid_name=bool(name and len(name)<=45 and not _RE_BAD_NAME.search(name) and name not in {'.','..'})
    exists=bool(valid_name and c.execute('select 1 from person where name=?',(name,)).fetchone())
    if not valid_name or exists:
        return dict(applied=False,exists=exists,profile=parsed)
    state=lib.profile(c,{**parsed,'edit':True,'existing':False})
    return dict(applied=True,state=state,profile=parsed)


def visible(p,active):
    names=p.get('sources') or []
    if not names or set(names)&active:return True
    if 'arXiv' in names:
        cats={v for v in p.get('tags',[]) if v.startswith('cs.')}
        return bool(cats & active) if cats else any(s.startswith('cs.') for s in active)
    return False


def clean(s):
    return ' '.join(re.sub(r'[-_/‐–]+',' ',str(s or '').casefold()).split())


@lru_cache(128)
def phrases(raw):
    terms=sorted({clean(v) for v in re.split(r'[,，、;；\n]',raw or '') if clean(v)},key=len,reverse=True)
    # A single boundary check per word instead of one per keyword per character.
    english='|'.join(re.escape(v) for v in terms if v.isascii())
    patterns=[r'(?<![a-z0-9])('+english+r')(?:s|es)?(?![a-z0-9])'] if english else []
    unicode_terms='|'.join(re.escape(v) for v in terms if not v.isascii())
    if unicode_terms:patterns.append('('+unicode_terms+')')
    return re.compile('|'.join(patterns)) if patterns else None


def matches(pattern,s):
    return {m[m.lastindex] for m in pattern.finditer(s)} if pattern else set()


def apportion(n,weights):
    if not weights:return []
    if not sum(weights):weights=[1]*len(weights)
    total=sum(weights)
    parts=[divmod(n*w,total) for w in weights]
    nums=[q for q,_ in parts]
    for i in sorted(range(len(parts)),key=lambda k:-parts[k][1])[:n-sum(nums)]:nums[i]+=1
    return nums


quota=apportion


def update_weights(c,u,b):
    person=json.loads(c.execute('select doc from person where name=?',(u,)).fetchone()[0])
    weights=b.get('weights',[])
    if len(weights)!=4 or any(type(v) is not int or v<0 for v in weights) or sum(weights)!=100:
        raise ValueError('各方向的权重合计须为 100%。')
    limit=int(b.get('dailyLimit',person.get('dailyLimit',12)))
    at=b.get('updateAt',person.get('updateAt','08:00'))
    if not 1<=limit<=1000 or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',at):
        raise ValueError('每天可推荐 1 至 1000 篇，请选择本机更新时间。')
    if at!=person.get('updateAt','08:00'):
        put(c,'updated:'+u,slot({'updateAt':at}))
    person.update(dailyLimit=limit,updateAt=at)
    if weights!=person.get('weights',WEIGHTS):
        c.execute('delete from editions where user=?',(u,))
    person.update(weights=weights)
    person.pop('weightMode',None)
    person.pop('categoryShares',None)
    c.execute('update person set doc=? where name=?',(lib.dump(person),u))


def select(c,u,profile,n):
    from .ranking import rank
    weights=profile.get('weights',WEIGHTS)
    pref={k:phrases(profile.get(k,'')) for k in FIELDS if k not in ('background','goal')}
    return rank(c,u,profile,n,pref,set(registry(c)),weights,quota(n,weights))


def slot(person,now=None):
    now=now or datetime.now()
    before=now.strftime('%H:%M')<person.get('updateAt','08:00')
    return str(now.date()-timedelta(days=int(before)))


def edition(c,u,b):
    if not c.in_transaction:c.execute('begin immediate')
    key=''
    profile=json.loads(c.execute('select doc from person where name=?',(u,)).fetchone()[0])
    day=slot(profile)
    n=max(1,min(1000,int(profile.get('dailyLimit') or os.getenv('LITORA_DAILY_LIMIT') or 12)))
    row=c.execute('select doc,n from editions where user=? and category=? and day=?',(u,key,day)).fetchone()
    chosen=json.loads(row[0]) if row else []
    # Validate cached editions from older versions before displaying them.
    seen=set()
    valid=[]
    for item in chosen:
        doc=c.execute('select doc from items where id=?',(item['id'],)).fetchone()
        if not doc:continue
        keys=identity.tokens(json.loads(doc[0]))
        if not seen.isdisjoint(keys):continue
        seen.update(keys)
        valid.append(item)
    if len(valid)!=len(chosen):
        c.execute('update editions set doc=? where user=? and category=?',(lib.dump(valid),u,key))
    chosen=valid
    if not chosen or b.get('rotate') or row[1]!=n:
        chosen=select(c,u,profile,n)
        c.execute('insert or replace into editions values(?,?,?,?,?)',(u,key,day,n,lib.dump(chosen)))
        docs={item['id']:lib.get(c,item['id']) for item in chosen}
        for item in chosen:lib.remember(c,u,docs[item['id']])
        c.executemany('insert or ignore into impressions values(?,?,?)',[(u,x['id'],day) for x in chosen])
        c.execute('delete from impressions where day<?',(str(date.today()-timedelta(days=30)),))
        c.execute('delete from opened where day<?',(str(date.today()-timedelta(days=60)),))
    else:
        docs={}
    rows=[]
    for item in chosen:
        p=docs.get(item['id']) or lib.get(c,item['id'])
        rows.append({**{k:v for k,v in p.items() if k not in ('abstract','owner','push')},**item})
    feedback=dict(c.execute('select id,value from feedback where user=?',(u,)))
    for p in rows:p['feedback']=feedback.get(p['id'],0)
    start=max(0,int(b.get('offset',0)))
    return dict(rows=rows[start:start+24],total=len(rows),day=day)
