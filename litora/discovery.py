"""Parallel public paper lookup. One slow index never gates results from another."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass,replace
import json
import re
import threading
import time
import unicodedata
from urllib.parse import quote,unquote
import xml.etree.ElementTree as ET

import requests

from . import library as lib, identity, sources, media

_AID=re.compile(r'(?:(?:https?://)?(?:www\.)?arxiv\.org/(?:abs|pdf|html)/|arxiv:\s*|10\.48550/arxiv\.)?(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?/?(?:[?#].*)?$',re.I)
_DOI=re.compile(r'10\.\d{4,9}/[^\s<>"]+',re.I)
_TERMS={
    '三维高斯泼溅':'3D Gaussian Splatting','三维高斯溅射':'3D Gaussian Splatting',
    '三维高斯':'3D Gaussian Splatting','高斯泼溅':'Gaussian Splatting','高斯溅射':'Gaussian Splatting',
    '三维重建':'3D reconstruction','三维视觉':'3D vision','神经辐射场':'NeRF','新视角合成':'novel view synthesis',
    '无人机':'UAV','激光雷达':'LiDAR','点云':'point cloud','配准':'registration','深度估计':'depth estimation',
    '场景重建':'scene reconstruction','表面重建':'surface reconstruction','重建':'reconstruction',
    '神经渲染':'neural rendering','计算机视觉':'computer vision','计算机图形学':'computer graphics',
    '视觉语言模型':'vision language model','大语言模型':'large language model','大模型':'large language model',
    '具身智能':'embodied intelligence','智能体':'AI agent','机器人':'robotics','自动驾驶':'autonomous driving',
    '机器学习':'machine learning','深度学习':'deep learning','强化学习':'reinforcement learning',
    '扩散模型':'diffusion model','注意力机制':'attention mechanism','世界模型':'world model',
    '多模态':'multimodal','图像生成':'image generation','视频生成':'video generation','目标检测':'object detection',
    '语义分割':'semantic segmentation','综述':'survey','实时':'real time','稀疏视角':'sparse view',
    '隧道':'tunnel','室内':'indoor','电力线':'power line','几何':'geometry','压缩':'compression',
}
_TRANSLATE=re.compile('|'.join(sorted(_TERMS,key=len,reverse=True)))
from .network import arxiv_slot


@dataclass(frozen=True)
class Query:
    raw:str
    text:str
    aid:str=''
    doi:str=''
    author:bool=False
    offset:int=0


def parse(term):
    q=' '.join(unicodedata.normalize('NFKC',term).split())[:320]
    if not q:raise ValueError('请输入论文名称、关键词或 arXiv ID。')
    raw=re.sub(r'^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)','',unquote(q),flags=re.I)
    aid=_AID.fullmatch(raw)
    if aid:return Query(q,aid[1],aid=aid[1])
    if _DOI.fullmatch(raw):return Query(q,raw.lower(),doi=raw.lower())
    author=bool(re.match(r'^(?:作者|author|au):\s*.',q,re.I))
    if author:q=q.split(':',1)[1].strip()
    text=_TRANSLATE.sub(lambda m:' '+_TERMS[m[0]]+' ',q) if not author else q
    text=' '.join(text.split())
    return Query(q,text,author=author)


def _request(url,**params):
    with requests.get(url,params=params,headers={'User-Agent':'Litora/1.6.3 (desktop academic search)'},
                      timeout=(4,8),stream=True) as r:
        if r.status_code==404:return None
        r.raise_for_status()
        data=bytearray()
        for chunk in r.iter_content(65536):
            data.extend(chunk)
            if len(data)>5_000_000:raise ValueError('response too large')
        return bytes(data)


def _json(url,**params):
    value=_request(url,**params)
    return json.loads(value) if value else {}


def arxiv(q):
    text=re.sub(r'["():]',' ',q.text).strip()
    if q.aid:params={'id_list':q.aid}
    elif q.author:params={'search_query':f'au:"{text}"'}
    else:
        phrase=f'all:"{text}"'
        words=re.findall(r'[\w.-]+',text)[:10]
        query=' AND '.join('all:'+t for t in words)
        params={'search_query':f'({phrase}) OR ({query})' if len(words)>1 else phrase}
    with arxiv_slot():
        data=_request('https://export.arxiv.org/api/query',max_results=30,start=q.offset,sortBy='relevance',**params)
    if re.search(br'<!ENTITY',data,re.I):raise ValueError('unexpected XML entity declaration')
    for e in ET.fromstring(data).findall('{*}entry'):
        if e.findtext('{*}title')=='Error':raise ValueError('arXiv query failed')
        entry=sources.arxiv(e.findtext('{*}id') or '',e.findtext('{*}title'),e.findtext('{*}summary'),
              [a.text for a in e.findall('{*}author/{*}name') if a.text],e.findtext('{*}published') or '',
              [a.get('term') for a in e.findall('{*}category') if a.get('term')],doi=e.findtext('{*}doi'))
        if entry:yield entry


def huggingface(q):
    root='https://huggingface.co/api/papers/'
    result=[_json(root+q.aid)] if q.aid else _json(root+'search',q=q.text)
    for row in (result or [])[:30]:
        p=row.get('paper') or row
        if not p.get('id') or not p.get('title'):continue
        item=sources.arxiv(p['id'],p['title'],p.get('summary'),[a.get('name') for a in p.get('authors') or [] if a.get('name')],
                           p.get('publishedAt') or row.get('publishedAt') or '',[],votes=p.get('upvotes') or 0,
                           **sources.hf_media({**p,**row}))
        if item:yield item


def _work(doi,title,authors,stamp,abstract,venue,url='',pdf='',key=''):
    title=sources.plain(title)
    if not title:return None
    doi=re.sub(r'^https?://(?:dx\.)?doi\.org/','',doi or '',flags=re.I).lower()
    if not _DOI.fullmatch(doi):doi=''
    aid=next((m[1] for ref in (doi,url,pdf) if (m:=_AID.fullmatch(ref or ''))),None)
    if aid:return sources.arxiv(aid,title,abstract,authors,stamp,[],doi=doi)
    if not doi and not key:return None
    return dict(id='doi:'+doi if doi else 'oa:'+key,doi=doi,title=title,authors=authors[:30],date=stamp[:10],
                abstract=sources.plain(abstract)[:12000],tags=[venue[:55]] if venue else [],
                url='https://doi.org/'+doi if doi else url,pdf_url=pdf if pdf and pdf.startswith('https://') else '')


def crossref(q):
    base='https://api.crossref.org/works'
    if q.doi:
        record=_json(base+'/'+quote(q.doi,safe='/')).get('message')
        items=[record] if record else []
    else:
        params={'query.author' if q.author else 'query.bibliographic':q.raw,'rows':30,'offset':q.offset,
                'select':'DOI,title,author,published,URL,abstract,container-title,type'}
        items=_json(base,**params)['message']['items']
    for p in items:
        names=[' '.join(t for t in (a.get('given'),a.get('family') or a.get('name')) if t) for a in p.get('author') or []]
        parts=(p.get('published') or {}).get('date-parts',[[]])[0]
        stamp='-'.join(str(k).zfill(2) for k in parts if k)
        yield _work(p.get('DOI'),(p.get('title') or [''])[0],names,stamp,p.get('abstract'),
                    (p.get('container-title') or [''])[0],p.get('URL'))


def openalex(q):
    base='https://api.openalex.org/works'
    fields='id,doi,title,authorships,publication_date,primary_location,best_oa_location,abstract_inverted_index'
    if q.doi:
        item=_json(base+'/https://doi.org/'+quote(q.doi,safe='/'),select=fields)
        items=[item] if item else []
    else:
        params={'select':fields,'per_page':30}
        if q.author:
            authors=_json('https://api.openalex.org/authors',search=q.text,per_page=4,select='id,display_name')['results']
            if not authors:return
            params['filter']='authorships.author.id:'+'|'.join(a['id'].split('/')[-1] for a in authors)
        else:params['search']=q.text
        items=_json(base,**params)['results']
    for p in items:
        inverted=p.get('abstract_inverted_index') or {}
        text=' '.join(t for _,t in sorted((pos,t) for t,indexes in inverted.items() for pos in indexes if pos<1800))
        names=[a['author']['display_name'] for a in p.get('authorships') or [] if (a.get('author') or {}).get('display_name')]
        loc=p.get('primary_location') or {}
        oa=p.get('best_oa_location') or {}
        yield _work(p.get('doi'),p.get('title'),names,p.get('publication_date') or '',text,
                    (loc.get('source') or {}).get('display_name') or '',loc.get('landing_page_url') or p['id'],
                    oa.get('pdf_url') or loc.get('pdf_url'),p['id'].split('/')[-1])

_PROVIDERS={'arXiv':arxiv,'OpenAlex':openalex,'Crossref':crossref,'Hugging Face':huggingface}
_pool=ThreadPoolExecutor(8,thread_name_prefix='litora-search')
_lock=threading.Lock()
_sessions=OrderedDict()
_hits=OrderedDict()


def _fetch(name,q):
    return [dict(row,sources=[name]) for row in _PROVIDERS[name](q) if row]


def _local(c,q):
    # Match titles, authors and identifiers independently of the daily feed's date window.
    terms=[x.casefold() for x in dict.fromkeys((q.raw,q.text))]
    rows=[]
    for raw, in c.execute('select doc from items order by day desc'):
        p=json.loads(raw)
        if q.aid:
            if 'ax:'+q.aid not in identity.tokens(p):continue
        elif q.doi:
            if 'doi:'+q.doi not in identity.tokens(p):continue
        else:
            text=' '.join(p.get('authors') or [])
            if not q.author:
                text+=' '+' '.join([p['title'],p.get('title_zh') or '',p.get('abstract') or '',*(p.get('tags') or [])])
            text=text.casefold()
            if not any(all(t in text for t in s.split()) for s in terms):continue
        rows.append(p)
    return sorted(rows,key=lambda p:_rank(q,p),reverse=True)[:300]


def _rank(q,p):
    title=p['title'].casefold().strip(' .')
    names=' '.join(p.get('authors') or []).casefold()
    terms=set(re.findall(r'\w+',q.text.casefold()))
    strength=len(terms.intersection(re.findall(r'\w+',title)))/max(1,len(terms))
    exact=title in (q.raw.casefold(),q.text.casefold())
    author=any(q.text.casefold()==a.casefold() for a in p.get("authors") or []) or (q.author and q.text.casefold() in names)
    if q.author and not any(all(x in name.casefold() for x in terms) for name in p.get('authors') or []):return -1
    return (160*exact+92*author+35*(q.text.casefold() in title)+32*strength+
            6*bool(p.get('pdf_url'))+4*bool(p.get('abstract'))+
            min(12,len(p.get('sources') or [])*4)+15/(1+p.get('_rank',20)/5))


def _session(c,u,q,online,retry,more):
    key=(u,q,online)
    with _lock:
        now=time.monotonic()
        old=_sessions.get(key)
        if old and not retry and now-old[0]<600:
            _sessions.move_to_end(key)
            _,jobs,local=old
            if more:
                for name,offset in _next_pages(q,jobs):
                    jobs[name,offset]=(now,_pool.submit(_fetch,name,replace(q,offset=offset)))
            return jobs.copy(),local
        if not online:providers=[]
        elif q.aid:providers=['arXiv','Hugging Face']
        elif q.doi:providers=['OpenAlex','Crossref']
        elif q.author:providers=['arXiv','OpenAlex','Crossref']
        else:providers=list(_PROVIDERS)
        jobs={(name,0):(now,_pool.submit(_fetch,name,q)) for name in providers}
        local=_local(c,q)
        _sessions[key]=(now,jobs,local)
        while len(_sessions)>6:
            for _,job in _sessions.popitem(last=False)[1][1].values():job.cancel()
        return jobs.copy(),local


def _next_pages(q,jobs):
    if q.aid or q.doi:return []
    result=[]
    for name in ('arXiv','Crossref'):
        offset=max((i for n,i in jobs if n==name),default=-1)
        if not 0<=offset<270:continue
        _,job=jobs[name,offset]
        if job.done() and not job.cancelled() and not job.exception() and len(job.result())==30:
            result.append((name,offset+30))
    return result


def search(c,u,b):
    q=parse(b.get('q',''))
    jobs,local=_session(c,u,q,b.get('online',True),b.get('retry',False),b.get('more',False))
    pending=[];failed=[];done=[]
    rows=list(local)
    for (name,offset),(start,job) in jobs.items():
        if not job.done():
            (pending if time.monotonic()-start<15 else failed).append(name)
            continue
        try:result=job.result()
        except Exception:
            failed.append(name)
            continue
        if name not in done:done.append(name)
        rows.extend(dict(p,_rank=offset+i) for i,p in enumerate(result))
    saved={k for k, in c.execute('select distinct id from shelf where user=?',(u,))}
    merged=list(identity.merge(rows,saved))
    merged.sort(key=lambda p:_rank(q,p),reverse=True)
    if q.author:merged=[p for p in merged if _rank(q,p)>=0]
    take=max(24,min(1000,int(b.get('limit',24))))
    page=[]
    with _lock:
        for paper in merged[:take]:
            item={k:v for k,v in paper.items() if k!='_rank'}
            key=item['id']
            if key.startswith('ax:'):
                alias=c.execute('select id from aliases where aid=?',(item.get('arxiv_id'),)).fetchone()
                if alias:key=item['id']=alias[0]
            if not item.get('sources'):item['sources']=['本地']
            _hits[u,key]=item
            _hits.move_to_end((u,key))
            page.append({**{k:v for k,v in item.items() if k not in ('abstract','owner','push')},'snippet':(item.get('abstract') or '')[:320]})
        while len(_hits)>1200:_hits.popitem(last=False)
    media.attach_previews(c,page,u)
    return dict(rows=page,total=len(merged),pending=pending,failed=failed,done=done,more=bool(_next_pages(q,jobs)),
                expanded=q.text if q.raw!=q.text and not (q.aid or q.doi) else '')


def lookup(c,u,key,action):
    """Only import a remote record on an explicit open or save, never a page of search results."""
    with _lock:hit=_hits.get((u,key))
    if not hit:return lib.get(c,key)
    if action in ('paper','save'):
        if not c.execute('select 1 from items where id=?',(key,)).fetchone():
            lib.insert(c,hit['sources'][0],[hit])
        return lib.get(c,key)
    row=c.execute('select doc from items where id=?',(key,)).fetchone()
    return json.loads(row[0]) if row else hit
