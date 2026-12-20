"""Fetch public RSS/Atom through the same pinned, bounded HTTPS client as media."""
import re
import time
import hashlib
from datetime import date,datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin,urlsplit
from xml.etree import ElementTree as ET

from .sources import arxiv, plain


def parse(url,raw):
    if re.search(br'<!ENTITY|<!DOCTYPE',raw,re.I):raise ValueError('不支持带实体声明的订阅源。')
    root=ET.fromstring(raw)
    if root.tag.split('}')[-1] not in ('feed','rss','RDF'):raise ValueError('请使用 RSS 或 Atom 订阅地址。')
    entries=root.findall('.//{*}item')+root.findall('{*}entry')
    for e in entries[:150]:
        def field(*names):
            return next((e.findtext('{*}'+n) for n in names if e.findtext('{*}'+n)),'')
        title=plain(field('title'))
        link=field('link')
        pdf=''
        for a in e.findall('{*}link')+e.findall('{*}enclosure'):
            target=a.get('href') or a.get('url') or ''
            if a.get('type')=='application/pdf':pdf=urljoin(url,target)
            elif a.get('rel','alternate')=='alternate' and target:link=target
        if not title or not link:continue
        link=urljoin(url,link)
        if urlsplit(link).scheme not in ('http','https'):continue
        summary=plain(field('summary','description','content','encoded'))[:9500]
        authors=[a.findtext('{*}name') or a.text or '' for a in e.findall('{*}author')]
        if not authors and field('creator'):authors=field('creator').split(', ')
        stamp=field('published','pubDate','date','updated')
        try:day=date.fromisoformat(stamp[:10]).isoformat()
        except ValueError:
            try:day=parsedate_to_datetime(stamp).date().isoformat()
            except (ValueError,TypeError):day=''
        if urlsplit(link).hostname in ('arxiv.org','www.arxiv.org','export.arxiv.org'):
            paper=arxiv(link,title,summary,authors,day,[a.get('term') or a.text for a in e.findall('{*}category') if a.get('term') or a.text])
            if paper:
                yield paper
                continue
        if link.lower().endswith('.pdf'):pdf=link
        yield dict(id='rss:'+hashlib.sha256(link.encode()).hexdigest()[:32],title=title[:500],date=day,
                   url=link,abstract=summary,authors=authors[:25],tags=['RSS'],
                   pdf_url=pdf if urlsplit(pdf).scheme=='https' else '')


def read(url):
    from litora.native_media import _probe
    from litora.reading_shelf import ReadingShelfError
    try:
        if not url.startswith('https://') or len(url)>1800:raise ValueError
        from contextlib import nullcontext
        from .network import arxiv_slot
        with arxiv_slot() if urlsplit(url).hostname in ('rss.arxiv.org','export.arxiv.org','arxiv.org') else nullcontext():
            response=_probe(url,time.monotonic()+15,4*1024*1024)
        if not response:raise ValueError
        rows=list(parse(response[0],response[2]))
        if not rows:raise ValueError
        return rows
    except (ET.ParseError,OSError,ValueError,ReadingShelfError) as exc:
        raise ValueError('无法读取公开的 HTTPS RSS/Atom 地址，请检查链接和网络。') from exc
