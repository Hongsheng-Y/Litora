"""Radar refresh, recency and isolation. No network or model credentials needed."""
import time
import threading
from datetime import datetime,timezone
from types import SimpleNamespace
import pytest
from litora import radar, library, picks, sources

HF='Hugging Face'

@pytest.fixture
def index(tmp_path,monkeypatch):
    for key,val in dict(ROOT=tmp_path,DATA=tmp_path,INDEX=tmp_path/'litora.db',LEGACY=tmp_path/'legacy.db').items():
        monkeypatch.setattr(library,key,val)
    library.init()
    with library.db() as c:
        yield c


def paper(i,ts,votes=1):
    return sources.arxiv(f'2612.{40000+i}',f'Inside an experimental robotics lab number {i}',
                         'Demo',['Example'],datetime.fromtimestamp(ts,timezone.utc).isoformat(),['cs.RO'],votes=votes)


def test_cadence_and_restart(index):
    names={n:'' for n in [HF,'cs.RO','GitHub Trending','OpenReview','OpenAI','Google DeepMind','Custom']}
    now=time.time()
    for name in names:radar.record(index,name,'',now)
    index.commit()
    with library.db() as c:
        assert not radar.due(c,names,now=now+899)
        assert set(radar.due(c,names,now=now+900))=={HF}
        assert set(radar.due(c,names,now=now+3600))=={HF,'cs.RO','GitHub Trending','OpenReview'}
        assert radar.due(c,names,now=now+10800)==names
        assert not radar.due(c,names,manual=True,now=now+59)
        assert radar.due(c,names,manual=True,now=now+60)==names


def test_http_backoff(index):
    now=time.time()
    err=sources.FeedError(SimpleNamespace(status_code=429,headers={'Retry-After':'1800'}))
    radar.record(index,HF,'',now-3600)
    radar.record(index,HF,err,now)
    assert not radar.due(index,{HF:''},True,now+1799)
    assert radar.due(index,{HF:''},False,now+1801)
    assert radar.history(index)[HF]['ok']==now-3600


def test_windows_and_order(index):
    now=time.time()
    items=[paper(1,now-3600*23,5),paper(2,now-3600*25,10),paper(3,now-86400*8,20)]
    library.insert(index,HF,items,observed=now)
    def view(window):
        return library.listing(index,library.CATALOG,dict(mode='hot',window=window))
    assert [x['id'] for x in view('24h')['rows']]==[items[0]['id']]
    assert view('7d')['total']==2 and view('all')['total']==3
    assert [x['id'] for x in library.listing(index,library.CATALOG,dict(mode='latest'))['rows']]==[p['id'] for p in items]
    assert '_sample' not in view('24h')['rows'][0]
    with pytest.raises(ValueError):view('unsupported')


def test_growth_does_not_invent_first_sample(index):
    now=time.time()
    a=paper(1,now-86400,2)
    b=paper(2,now-86400,90)
    library.insert(index,HF,[a,b],observed=now-3600)
    assert library.get(index,a['id'])['_sample'][2]==0
    library.insert(index,HF,[dict(a,votes=65),b],observed=now)
    assert library.listing(index,library.CATALOG,dict(mode='hot'))['rows'][0]['id']==a['id']
    library.insert(index,HF,[dict(a,votes=0)],observed=now+900)
    assert library.get(index,a['id'])['votes']==0


def test_sync_no_model_no_edition_and_no_double_fetch(index,monkeypatch):
    from litora import server
    before=time.time()-1
    ready=threading.Event()
    release=threading.Event()
    def fake(names):
        assert list(names)==[HF]
        ready.set()
        assert release.wait(5)
        yield HF,[paper(1,before),paper(2,before)],''
    monkeypatch.setattr(sources,'collect',fake)
    monkeypatch.setattr(server.preparation,'warm',lambda *a,**k: pytest.fail('radar started an explainer'))
    library.remember(index,library.CATALOG,paper(1,before))
    index.commit()
    req=dict(user=library.CATALOG,mode='hot',op='refresh',since=before,revision=0)
    try:
        assert server.api('radar',req)['status']=='started'
        assert ready.wait(2)
        assert server.api('radar',req)['status']=='busy'
        assert server.api('list',req)['total']==0
    finally:
        release.set()
        assert server.SYNC.acquire(timeout=5)
        server.SYNC.release()
    status=server.api('radar',dict(req,op='status'))
    assert status['fresh']==1 and not status['busy']
    assert server.api('radar',req)['status']=='cooldown'
    assert not index.execute('select 1 from editions').fetchone()
    assert not index.execute('select 1 from impressions').fetchone()


def test_cache_survives_failure(index,monkeypatch):
    from litora import server
    stamp=time.time()-1200
    library.insert(index,HF,[paper(1,stamp)],observed=stamp)
    radar.record(index,HF,'',stamp)
    index.commit()
    monkeypatch.setattr(sources,'collect',lambda names:[(HF,[],'连接失败')])
    server.sync({HF:sources.FEEDS[HF]})
    result=library.listing(index,library.CATALOG,dict(mode='hot'))
    assert result['total']==1 and result['radar']['updated']==stamp
    assert result['radar']['failed']==[HF]


def test_page_excludes_visible_ids_when_feed_changes(index):
    now=time.time()
    library.insert(index,HF,[paper(i,now-100-i) for i in range(29)],observed=now-80)
    first=library.listing(index,library.CATALOG,dict(mode='latest'))
    ids={p['id'] for p in first['rows']}
    library.insert(index,HF,[paper(70,now)],observed=now)
    second=library.listing(index,library.CATALOG,dict(mode='latest',shown=list(ids),offset=24,since=now-30))
    assert not ids.intersection(x['id'] for x in second['rows'])
    assert len(second['rows'])==6 and second['radar']['fresh']==1
