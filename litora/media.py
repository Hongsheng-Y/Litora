"""Bounded disk thumbnails. Never retain full PDF bitmaps in the feed."""
import base64
import hashlib
import io
import re
from functools import lru_cache
from threading import Semaphore
from .library import DATA, db, get
from .sources import hf_media, request

_LIMIT = Semaphore(1)
_REMOTE = Semaphore(5)


def picture(path):
    from . import pdf_engine
    try:return pdf_engine.cover(path)
    except (OSError,RuntimeError,ValueError,OverflowError):return None


def arxiv_figure(aid):
    from urllib.parse import urljoin,urlsplit
    import requests
    if not re.fullmatch(r'\d{4}\.\d{4,5}',aid):return ''
    try:
        with requests.get('https://arxiv.org/html/'+aid,stream=True,timeout=(3,5)) as r:
            if not r.ok:return ''
            # A figure can straddle chunks. Retain just the unfinished tag.
            tail=b''
            for index,chunk in enumerate(r.iter_content(16384)):
                data=tail+chunk
                for rel in re.findall(rb'<img\b[^>]*?src="([^"]+)"',data,re.I):
                    url=urljoin(r.url,rel.decode('utf8','ignore'))
                    target=urlsplit(url)
                    if target.scheme=='https' and target.hostname=='arxiv.org' and aid in url and re.search(r'\.(png|jpe?g|webp)$',target.path,re.I):
                        return url
                tail=data[data.rfind(b'>')+1:][-4096:]
                if index>=19:break
    except requests.RequestException:pass
    return ''


def thumbnail_name(u,key):
    return hashlib.sha256((u+'|v2|'+key).encode()).hexdigest()+'.jpg'


def _cached(path):
    try:data=path.read_bytes()
    except FileNotFoundError:return None
    return 'data:image/jpeg;base64,'+base64.b64encode(data).decode()


def _write_thumbnail(path,data):
    path.parent.mkdir(exist_ok=True)
    tmp=path.with_suffix('.tmp')
    try:
        tmp.write_bytes(data)
        tmp.replace(path)
    finally:tmp.unlink(missing_ok=True)


def store_thumbnail(u,p,encoded):
    from PIL import Image
    data=base64.b64decode(encoded,validate=True)
    if len(data)>135000 or not data.startswith(b'\xff\xd8'):raise ValueError('无效图片')
    with Image.open(io.BytesIO(data),formats=['JPEG']) as image:
        if image.width>760 or image.height>580:raise ValueError('无效图片')
        image.verify()
    path=DATA/'thumbnails'/thumbnail_name(u,p['id'])
    with _LIMIT:
        if not path.exists():_write_thumbnail(path,data)
    return {}


def local_cover(u,key):
    from litora import reading_shelf as shelf
    folder=DATA/'thumbnails'
    path=folder/thumbnail_name(u,key)
    hit=_cached(path)
    if hit:return hit
    pdf=shelf.pdf_path(u,key)
    if not pdf:return None
    with _LIMIT:
        hit=_cached(path)
        if hit:return hit
        data=picture(pdf)
        if not data:return None
        _write_thumbnail(path,data)
        # Expiry and manual eviction are handled by cache.inspect_cache, which protects saved papers.
        return 'data:image/jpeg;base64,'+base64.b64encode(data).decode()


def attach_previews(c,rows,user=None):
    """Return known remote URLs with the page, avoiding a round trip per card."""
    if user:
        for p in rows:
            if (DATA/'thumbnails'/thumbnail_name(user,p['id'])).is_file():p['local_cover']=True
    candidates={p['arxiv_id']:p for p in rows if p.get('arxiv_id') and not (p.get('title_zh') or p.get('figure') or p.get('local_cover'))}
    if not candidates:return
    slots=','.join('?' for _ in candidates)
    for aid,url in c.execute(f"select aid,url from preview_urls where aid in ({slots}) and created>unixepoch()-259200",tuple(candidates)):
        candidates[aid]['preview_url']=url


def preview(u,p,retry=False):
    hit=local_cover(u,p['id'])
    if hit:return dict(cover=hit)
    aid=p.get('arxiv_id') or ''
    if not re.fullmatch(r'\d{4}\.\d{4,5}',aid):return dict(cover='')
    with db() as c:
        cached=c.execute("select url from preview_urls where aid=? and created>unixepoch()-259200",(aid,)).fetchone()
    if cached and not retry:return dict(cover=cached[0])
    with _REMOTE:
        url=arxiv_figure(aid)
    if url:
        with db() as c:c.execute('insert or replace into preview_urls values(?,?,unixepoch())',(aid,url))
    return dict(cover=url)


@lru_cache(128)
def lookup(aid):
    if not re.fullmatch(r'\d{4}\.\d{4,5}',aid):return {}
    try:return hf_media(request('https://huggingface.co/api/papers/'+aid).json())
    except Exception:return {}


def video(u,p):
    extra=lookup(p['arxiv_id']) if p.get('arxiv_id') else {}
    if not extra.get('video') and not p.get('video'):
        from litora.native_media import paper_media
        r=paper_media(u,p['id'],paper={**p,'project_url':extra.get('project') or p.get('project')})
        url=(r.get('video') or {}).get('url','')
        if url:extra['video' if re.search(r'\.(webm|mp4)(\?|$)',url) else 'watch']=url
    extra={k:v for k,v in extra.items() if v}
    if extra:
        from .library import dump
        with db() as c:
            c.execute('update items set doc=? where id=?',(dump({**get(c,p['id']),**extra}),p['id']))
    return extra
