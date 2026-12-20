"""Read CCFDDL's published JSON. The database stores the only persistent snapshot."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import json
import math
import re
from urllib.parse import urlsplit
import requests

SOURCE_URL = 'https://ccfddl.com/'
DATA_URL = SOURCE_URL+'conference/allconf.json'
MILESTONES = {
    'abstract_deadline': ('abstract','Abstract'),
    'deadline': ('full','Full paper'),
    'rebuttal_deadline': ('rebuttal','Rebuttal'),
    'decision_deadline': ('notification','Notification'),
}


def _deadline(raw, zone):
    if not isinstance(raw,str):return None
    try:
        dt=datetime.fromisoformat(raw)
        if dt.tzinfo:return dt
        if zone=='AoE':zone='UTC-12'
        if zone=='PT':return dt.replace(tzinfo=ZoneInfo('America/Los_Angeles'))
        match=re.fullmatch(r'UTC([+-]\d{1,2})?',zone or '')
        if match:return dt.replace(tzinfo=timezone(timedelta(hours=int(match[1] or 0))))
    except (ValueError,OverflowError):pass
    return None


def _events(records,now):
    if not isinstance(records,list) or not records:raise ValueError('Invalid calendar')
    result=[]
    seen=set()
    valid=0
    for series in records:
        for conf in series['confs']:
            name=f"{series['title']} {conf['year']}"
            url=conf.get('link') or ''
            parsed=urlsplit(url)
            if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username:url=''
            for item in conf.get('timeline',[]):
                for key,(kind,label) in MILESTONES.items():
                    when=_deadline(item.get(key),conf.get('timezone'))
                    if not when:continue
                    valid+=1
                    left=math.ceil((when-now).total_seconds())
                    tag=(name,kind,when)
                    if left<=0 or tag in seen:continue
                    seen.add(tag)
                    comment=item.get('comment')
                    result.append(dict(name=name,title=series.get('description',''),kind=kind,
                        deadline_label=label+(' · '+comment if comment else ''),
                        deadline_utc=when.astimezone(timezone.utc).isoformat(),location=conf.get('place') or '',
                        official_url=url,estimated=False,remaining_seconds=left))
    if not valid:raise ValueError('Calendar contains no recognized deadlines')
    return sorted(result,key=lambda x:x['deadline_utc'])


def list_deadlines(*,force=False):
    with requests.get(DATA_URL,timeout=(4,12),stream=True) as response:
        response.raise_for_status()
        data=bytearray()
        for part in response.iter_content(65536):
            data.extend(part)
            if len(data)>4*1024*1024:raise ValueError('Calendar too large')
    now=datetime.now(timezone.utc)
    return dict(events=_events(json.loads(data),now),fetched_at=now.isoformat(),source_url=SOURCE_URL)
