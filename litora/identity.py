"""Paper equivalence across legacy records, preprints, feeds and their version URLs."""
import re
import unicodedata
from functools import lru_cache

ARXIV=re.compile(r'(?:^|arxiv:|arxiv\.org/(?:abs|pdf|html)/)(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?(?:$|[?#/])',re.I)


@lru_cache(6000)
def title_key(title):
    return ''.join(c for c in unicodedata.normalize('NFKC',title).casefold() if c.isalnum())


def tokens(p):
    keys={'id:'+str(p['id'])}
    for field in ('arxiv_id','url','pdf_url'):
        match=ARXIV.search(str(p.get(field) or '').strip())
        if match:
            keys.add('ax:'+match[1])
            break
    doi=re.sub(r'^(?:https?://(?:dx\.)?doi.org/|doi:\s*)','',str(p.get('doi') or '').strip().casefold())
    if doi.startswith('10.'):keys.add('doi:'+doi)
    title=title_key(str(p.get('title') or ''))
    if len(title)>=14 and not str(p['id']).startswith('gh:'):keys.add('t:'+title)
    return keys


def merge(records,saved=()):
    """Choose an existing ID (favor saved or prepared), retaining all source labels.

    Do not rewrite legacy IDs or move anyone's files. Build components before
    pagination, including bridges with a DOI on one side and arXiv on the other.
    """
    links={}
    groups={}
    for i,p in enumerate(records):
        keys=tokens(p)
        parents={links[k] for k in keys if k in links}
        first=min(parents,default=i)
        group=groups.setdefault(first,[])
        for j in parents-{first}:
            other=groups.pop(j)
            for old in other:
                for k in tokens(old):links[k]=first
            group.extend(other)
        group.append(p)
        for k in keys:links[k]=first
    for group in groups.values():
        if len(group)==1:
            yield group[0]
            continue
        best=max(group,key=lambda p:(p['id'] in saved,bool(p.get('title_zh')),bool(p.get('pdf_url')),p.get('votes') or 0))
        row=dict(best)
        for p in group:
            for k,v in p.items():
                if v and not row.get(k):row[k]=v
        for field in ('sources','tags'):
            row[field]=list(dict.fromkeys(v for p in group for v in p.get(field) or []))
        row['votes']=max(p.get('votes') or 0 for p in group)
        yield row
