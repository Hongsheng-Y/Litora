"""Public feeds. Custom subscriptions use bounded RSS/Atom downloads. Failed sources keep their last data."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from html import unescape
import re
import xml.etree.ElementTree as ET

import requests

CATS = dict(zip('CV GR LG CL AI RO NE DC'.split(),
                '三维视觉与计算机视觉 图形学与神经渲染 机器学习与基础模型 大语言模型与自然语言处理 智能体与人工智能 机器人与具身智能 神经网络与新架构 分布式计算与训练系统'.split()))
FEEDS = {**{'cs.'+c:'https://rss.arxiv.org/rss/cs.'+c for c in CATS},
         'Hugging Face':'https://huggingface.co/api/daily_papers',
         'GitHub Trending':'https://github.com/trending',
         'OpenReview':'https://api2.openreview.net/notes',
         'Google DeepMind':'https://deepmind.google/blog/rss.xml',
         'OpenAI':'https://openai.com/news/rss.xml'}
WEB = {'Hugging Face':'https://huggingface.co/papers', 'OpenReview':'https://openreview.net/',
       'OpenAI':'https://openai.com/research/', 'Google DeepMind':'https://deepmind.google/blog/'}
TODAY = lambda: date.today().isoformat()


class FeedError(str):
    def __new__(cls,response,message=None):
        import time
        msg=super().__new__(cls,message or 'HTTP '+str(response.status_code))
        if response.status_code in (429,403,503):
            headers=getattr(response,'headers',{})
            delay=headers.get('Retry-After','')
            try:
                if delay.isdigit():msg.retry=time.time()+int(delay)
                elif delay:msg.retry=parsedate_to_datetime(delay).timestamp()
                elif headers.get('X-RateLimit-Remaining')=='0':msg.retry=float(headers['X-RateLimit-Reset'])
                elif response.status_code==429:msg.retry=time.time()+900
            except (TypeError,ValueError,KeyError,OverflowError):msg.retry=time.time()+900
        return msg


MAX_FEED_BYTES = 20 * 1024 * 1024


def request(url, **params):
    with requests.get(url, params=params, headers={'User-Agent':'Litora/1.6.3 (desktop reader)'}, timeout=(4,12), stream=True) as r:
        r.raise_for_status()
        data = bytearray()
        for chunk in r.iter_content(65536):
            data.extend(chunk)
            if len(data) > MAX_FEED_BYTES:
                raise ValueError('response too large')
        r._content = bytes(data)
        r._content_consumed = True
        return r


def _parse_xml(raw):
    if re.search(br'<!ENTITY', raw, re.I):
        raise ValueError('unexpected XML entity declaration')
    return ET.fromstring(raw)


def plain(s):
    return ' '.join(unescape(re.sub('<[^>]*>', ' ', s or '')).split())


def arxiv(aid, title, text, authors, published, tags, **extra):
    aid = re.sub(r'v\d+$','',aid.split('/')[-1])
    if not re.fullmatch(r'\d{4}\.\d{4,5}',aid):
        return {}
    if 'T' in published:
        try:extra['published_ts']=datetime.fromisoformat(published).timestamp()
        except (ValueError,OverflowError,OSError):pass
    return dict(id='ax:'+aid, arxiv_id=aid, title=plain(title), abstract=plain(text),
                authors=authors[:30], date=published[:10], tags=tags[:6],
                url='https://arxiv.org/abs/'+aid, pdf_url='https://arxiv.org/pdf/'+aid, **extra)


def hf_media(p):
    urls = [u for u in p.get('mediaUrls') or [] if isinstance(u,str) and u.startswith('https://cdn-uploads.huggingface.co/')]
    return dict(video=next((u for u in urls if re.search(r'\.(mp4|webm)(\?|$)',u,re.I)), ''),
                figure=next((u for u in urls if re.search(r'\.(png|jpe?g|webp)(\?|$)',u,re.I)), ''),
                project=p.get('projectPage'), repo=p.get('githubRepo'))


def fetch(name):
    url = FEEDS[name]
    if name == 'Hugging Face':
        for x in request(url).json():
            p = x['paper']
            yield arxiv(p['id'],p['title'],p['summary'],[a['name'] for a in p['authors']],
                        p['publishedAt'],[],votes=p.get('upvotes',0),**hf_media({**p,**x}))
    elif name == 'GitHub Trending':
        # The website's Trending ranking is not a public API. Use public repository
        # metadata and keep the official ranking available as an external link.
        from datetime import timedelta
        since=(date.today()-timedelta(days=7)).isoformat()
        data=request('https://api.github.com/search/repositories',q='created:>='+since+' fork:false',
                     sort='stars',order='desc',per_page=30).json()
        for repo in data['items']:
            name=repo['full_name']
            if re.fullmatch(r'[\w.-]+/[\w.-]+',name):
                yield dict(id='gh:'+name,title=name,abstract=plain(repo.get('description')),
                           date=repo['created_at'][:10],url='https://github.com/'+name,
                           tags=['开源项目'],votes=repo.get('stargazers_count',0))
    elif name == 'OpenReview':
        year = date.today().year
        for venue in [f'ICLR.cc/{year+1}/Conference/Submission', f'NeurIPS.cc/{year}/Conference', f'ICLR.cc/{year}/Conference']:
            notes=request(url,limit=40,sort='tmdate:desc',**{'content.venueid':venue}).json()['notes']
            for n in notes:
                c = n['content']
                if not c.get('title'): continue
                yield dict(id='or:'+n['id'], title=c['title']['value'], authors=c.get('authors',{}).get('value',[]),
                           abstract=c.get('abstract',{}).get('value',''),tags=[venue.split('.')[0]],
                           date=datetime.fromtimestamp(n['cdate']/1000).date().isoformat(),published_ts=n['cdate']/1000,
                           url='https://openreview.net/forum?id='+n['id'],pdf_url='https://openreview.net/pdf?id='+n['id'])
    elif name.startswith('cs.'):
        yield from _arxiv_feed([name])
    else:
        xml = _parse_xml(request(url).content)
        for item in xml.findall('.//item')[:140]:
            title,link = item.findtext('title'),item.findtext('link')
            text = plain(item.findtext('description'))
            try: day = parsedate_to_datetime(item.findtext('pubDate')).date().isoformat()
            except (TypeError,ValueError): day = TODAY()
            if link and title:
                yield dict(id=link,title=plain(title),url=link,abstract=text,date=day,tags=['研究博客'])


def conference_links(payload,year):
    # Conference metadata supplies links, never pretend it is live review text.
    for item in payload['results']:
        url=item.get('paper_url') or ''
        m=re.fullmatch(r'https://openreview.net/forum[?]id=([a-zA-Z0-9_-]+)',url)
        if not m:continue
        yield dict(id='or:'+m[1],title=item['name'],url=url,
                   authors=[a['fullname'] for a in item.get('authors',[])],
                   date=str(year),tags=['ICLR '+str(year)],pdf_url='https://openreview.net/pdf?id='+m[1],
                   abstract=' · '.join(filter(None,[item.get('topic'),item.get('decision'),'由 ICLR 官方目录提供，点击原始页面查看 OpenReview 讨论。'])))


def fallback():
    import json,time
    from litora.runtime import data_dir
    cache=data_dir()/'conference-links.json'
    if cache.is_file() and time.time()-cache.stat().st_mtime<7*86400:
        return json.loads(cache.read_text('utf8'))
    year=date.today().year-(date.today().month<5)
    url=f'https://iclr.cc/static/virtual/data/iclr-{year}-orals-posters.json'
    from itertools import islice
    rows=list(islice(conference_links(request(url).json(),year),150))
    if rows:cache.write_text(json.dumps(rows,ensure_ascii=False),'utf8')
    return rows


def _arxiv_feed(cats):
    from .network import arxiv_slot
    with arxiv_slot():
        data=request('https://rss.arxiv.org/rss/'+'+'.join(cats)).content
    root=_parse_xml(data)
    for item in root.findall('.//item')[:2000]:
        try:day=parsedate_to_datetime(item.findtext('pubDate')).isoformat()
        except (ValueError,TypeError):day=TODAY()
        row=arxiv(item.findtext('link') or '',item.findtext('title'),plain(item.findtext('description')).split('Abstract:')[-1],
                  (item.findtext('{*}creator') or '').split(', '),day,
                  [e.text for e in item.findall('category') if e.text] or (cats if len(cats)==1 else []))
        if row and row['title']:yield row


def collect(names):
    cats=[n for n in names if n in FEEDS and n.startswith('cs.')]
    def one(name):
        try:
            from . import subscriptions
            entries=fetch(name) if name in FEEDS else subscriptions.read(names[name])
            rows = [p for p in entries if p and p.get('title')]
            return name, rows, '' if rows else '暂无新条目'
        except requests.HTTPError as exc:
            if name=='OpenReview' and exc.response.status_code in (401,403,429):
                try:
                    rows=fallback()
                    if rows:
                        problem=FeedError(exc.response,'实时接口受限 · ICLR 目录')
                        return name,rows,problem
                except (OSError,KeyError,ValueError,TypeError):pass
            return name, [], FeedError(exc.response)
        except requests.RequestException:
            return name, [], '连接失败'
        except (KeyError,ValueError,TypeError,AttributeError,ET.ParseError):
            return name, [], '上游格式变化'
    with ThreadPoolExecutor(4) as pool:
        other=[pool.submit(one,name) for name in names if name not in cats]
        if cats:
            try:
                grouped={n:[] for n in cats}
                for row in _arxiv_feed(cats):
                    for tag in set(row['tags']).intersection(grouped):
                        grouped[tag].append(row)
                for name,rows in grouped.items():
                    yield name,rows,'' if rows else '暂无新条目'
            except requests.HTTPError as exc:
                for name in cats:yield name,[],FeedError(exc.response)
            except (requests.RequestException,ET.ParseError,ValueError,AttributeError):
                for name in cats:yield name,[],'arXiv 订阅暂不可用'
        for future in other:yield future.result()
