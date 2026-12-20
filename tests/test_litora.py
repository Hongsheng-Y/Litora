"""Offline regression checks for the Litora index and provider boundaries."""
import json
import pytest

from litora import library, models, sources


@pytest.fixture()
def index(tmp_path,monkeypatch):
    for key,value in dict(ROOT=tmp_path,DATA=tmp_path,INDEX=tmp_path/'litora.db',LEGACY=tmp_path/'history.db').items():
        monkeypatch.setattr(library,key,value)
    monkeypatch.setenv('LITORA_DAILY_LIMIT','8')
    library.init()
    with library.db() as c:
        for cat,term in [('cs.CV','reconstruction'),('cs.RO','robotics')]:
            library.insert(c,cat,[dict(id=cat,title=term,date=sources.TODAY(),tags=[cat],pdf_url='https://papers.example/'+cat+'.pdf',abstract='We propose a method with extensive experiments and evidence on standard evaluation benchmarks.')])
        yield c


def test_template_switching_and_books(index,monkeypatch):
    from litora import reading_shelf
    monkeypatch.setattr(reading_shelf,'get',lambda *_:None)
    for name,cat in [('vision','cs.CV'),('robot','cs.RO')]:
        library.profile(index,dict(name=name,cats=[cat],edit=True))
        assert library.listing(index,name,{})['rows'][0]['id']==cat
    library.profile(index,dict(name='vision'))
    library.bookmark(index,'vision',{'id':'cs.CV','books':['Read','Compare']})
    assert library.listing(index,'vision',dict(mode='saved',source='Read'))['total']==1
    assert library.listing(index,'robot',dict(mode='saved'))['total']==0
    library.bookmark(index,'vision',{'id':'cs.CV','books':[]})
    assert not library.state(index)['shelf']


def test_duplicate_profile_and_invalid_name(index):
    for name in ['../unsafe',library.CATALOG]:
        with pytest.raises(ValueError):library.profile(index,dict(name=name,edit=True))


def test_crosslisted_arxiv(index):
    paper=sources.arxiv('2601.12345v2','Title','Abstract',[],'2026-01-01',['cs.CV'])
    library.insert(index,'cs.CV',[paper])
    library.insert(index,'Hugging Face',[{**paper,'votes':20}])
    assert library.listing(index,library.CATALOG,dict(mode='source',source='arXiv'))['total']==1
    assert library.get(index,paper['id'])['votes']==20
    assert library.listing(index,library.CATALOG,dict(q='2601.12345'))['total']==1


def test_public_media_and_discussion_links():
    media=sources.hf_media({'mediaUrls':['http://localhost/x.mp4','https://cdn-uploads.huggingface.co/a.mp4']})
    assert media['video']=='https://cdn-uploads.huggingface.co/a.mp4'
    payload={'results':[dict(name='A',paper_url='https://openreview.net/forum?id=example'),
                        dict(name='B',paper_url='https://invalid.example/')]}
    links=list(sources.conference_links(payload,2026))
    assert len(links)==1 and links[0]['id']=='or:example'


def test_change_endpoint_does_not_reuse_key(tmp_path,monkeypatch):
    monkeypatch.setattr(models,'FILE',tmp_path/'env')
    monkeypatch.setenv('LITELLM_API_KEY','old-private')
    monkeypatch.setenv('LITELLM_BASE_URL','https://before.example')
    with pytest.raises(ValueError,match='密钥'):
        models.save(dict(provider='OpenAI',kind='openai',base='https://after.example',model='model',timeout=20,limit=10))
    assert 'old-private' not in json.dumps(models.config())


def test_daily_categories_and_rotation(index,monkeypatch):
    from litora import picks
    monkeypatch.delenv('LITORA_DAILY_LIMIT')
    assert picks.quota(12,picks.WEIGHTS)==[7,3,1,1]
    library.profile(index,dict(name='robot',edit=True,terms='robotics'))
    for i in range(30):
        library.insert(index,'cs.RO',[dict(library.get(index,'cs.RO'),id=str(i),title='Robotics '+str(i),pdf_url='https://papers.example/'+str(i)+'.pdf')])
    def ids(**kw):return [p['id'] for p in library.listing(index,'robot',kw)['rows']]
    first=ids()
    assert len(first)==12 and first==ids()
    seen=set(first)
    for _ in range(4):
        batch=ids(rotate=True)
        assert not seen.intersection(batch)
        seen.update(batch)
    assert not batch
    with pytest.raises(ValueError):picks.profile_fields(dict(weights=[40,20,10,10]))


def test_source_management(index):
    from litora import picks,subscriptions
    xml=b'<rss><channel><item><title>Test</title><link>https://example.org/post</link></item></channel></rss>'
    rows=list(subscriptions.parse('https://example.org/feed',xml))
    picks.subscriptions(index,dict(name='Foo',url='https://example.org/feed'))
    library.insert(index,'Foo',rows)
    assert picks.visible(library.get(index,rows[0]['id']),set(picks.registry(index)))
    picks.subscriptions(index,dict(name='Foo',remove=True))
    assert not picks.visible(library.get(index,rows[0]['id']),set(picks.registry(index)))
    picks.subscriptions(index,dict(name='cs.GR',remove=True))
    assert 'cs.GR' not in picks.registry(index)
    picks.subscriptions(index,dict(name='cs.GR',restore=True))
    assert 'cs.GR' in picks.registry(index)
    with pytest.raises(ValueError):list(subscriptions.parse('https://example.org',b'<!DOCTYPE a><rss/>'))


def test_model_discovery(monkeypatch):
    import requests
    monkeypatch.setenv('LITELLM_BASE_URL','https://one.example/v1')
    test_token = 'test-only'
    monkeypatch.setenv('LITELLM_API_KEY','old-secret')
    def get(url,headers,**kw):
        assert headers['Authorization']==f'Bearer {test_token}' and kw['allow_redirects'] is False
        assert url=='https://two.example/v1/models'
        class Response:
            status_code=200
            def json(self):
                return dict(data=[dict(id='chat',mode='chat'),dict(id='emb',mode='embedding'),dict(id='gpt-image-1')])
        return Response()
    monkeypatch.setattr(requests,'get',get)
    cfg=dict(kind='openai',base='https://two.example/v1')
    with pytest.raises(ValueError):models.aliases(cfg)
    assert [x['kind'] for x in models.aliases(dict(cfg,token=test_token))['models']]==['chat','embedding','image']


def test_weight_settings_and_category_scope(index):
    from litora import picks
    u=library.CATALOG
    payload=dict(weights=[60,20,10,10],dailyLimit=6,updateAt='06:15')
    picks.update_weights(index,u,payload)
    assert library.state(index)['user']['dailyLimit']==6
    assert library.state(index)['user']['updateAt']=='06:15'
    assert 'groups' not in library.state(index)
    assert library.listing(index,u,{'source':'cs.CV'})==library.listing(index,u,{})
    for invalid in [dict(dailyLimit=0),dict(updateAt='25:00'),dict(weights=[20]*4)]:
        with pytest.raises(ValueError):picks.update_weights(index,u,{**payload,**invalid})


def test_background_update_local_clock_and_resume(index,monkeypatch):
    from datetime import datetime,timedelta
    from litora import picks,server
    u=library.CATALOG
    now=datetime.now().replace(hour=8,minute=0,second=0,microsecond=0)
    picks.put(index,'updated:'+u,picks.slot({},now-timedelta(minutes=1)))
    index.commit()
    calls=[]
    def mock_collect(names):
        calls.append(1)
        yield 'cs.CV',[library.get(index,'cs.CV')],''
    monkeypatch.setenv('LITORA_NO_WARMUP','1')
    monkeypatch.setattr(sources,'collect',mock_collect)
    assert not server.scheduled_update(now-timedelta(minutes=1))
    assert server.scheduled_update(now)
    assert not server.scheduled_update(now+timedelta(hours=2))
    assert server.scheduled_update(now+timedelta(days=3,hours=4))
    assert len(calls)==2
    assert picks.value(index,'revision:'+u,0)>0


def test_duplicate_alias_and_version_before_pagination(index):
    from litora import identity
    for i in range(26):
        p=sources.arxiv(f'2612.{41000+i}','Presenting a new benchmark for models '+str(i),'A'*70,[],sources.TODAY(),['cs.RO'],votes=30-i)
        library.insert(index,'Hugging Face',[p])
        library.insert(index,'arXiv',[dict(p,id=str(i),arxiv_id=p['arxiv_id']+'v2',title=p['title'].upper()+'!',votes=60-i)])
    a,b=[library.listing(index,library.CATALOG,dict(mode='hot',offset=i)) for i in (0,24)]
    assert a['total']==b['total']==26
    assert len({identity.title_key(x['title']) for x in a['rows']+b['rows']})==26
    assert a['rows'][0]['votes']==60
    assert len(list(identity.merge([{'id':'a','title':'Example – across modality'}, {'id':'b','title':'Example: Across Modality'}])))==1


def test_behavior_and_context(index):
    from litora import picks
    library.profile(index,dict(name='x',edit=True,terms='3D Gaussian splatting, transparency, level of detail',weights=[100,0,0,0]))
    base=library.get(index,'cs.CV')
    for i,title in enumerate(['Transparency for Consumer Rights','Level of Detail for Language Models','UAV Photogrammetry for Outdoor Objects','Online Indoor Reconstruction from RGB Streams']):
        library.insert(index,'cs.CV',[dict(base,id='test'+str(i),title=title,pdf_url='https://papers.example/'+str(i)+'.pdf')])
    profile=library.state(index)['user']
    assert {x['id'] for x in picks.select(index,'x',profile,10)}=={'test2','test3'}
    index.execute("insert into feedback values('x','test3',-1,unixepoch())")
    assert [x['id'] for x in picks.select(index,'x',profile,10)]==['test2']
    index.execute("insert into shelf values('x','test2','Saved',unixepoch())")
    assert not picks.select(index,'x',profile,10)


def test_cache_cleanup_scope(index,tmp_path,monkeypatch):
    import os,time
    from litora import cache,media
    from litora import reading_shelf as shelf
    monkeypatch.setattr(shelf.runtime,'data_dir',lambda:tmp_path)
    monkeypatch.setattr(shelf.runtime,'litora_home',lambda:tmp_path)
    owner=shelf._digest(library.CATALOG)
    thumbs=tmp_path/'thumbnails'
    thumbs.mkdir()
    old=time.time()-shelf.CACHE_TTL_SECONDS-120
    def make(key,when):
        folder=tmp_path/'reading_shelf'/'cache'/owner/shelf._digest(key)
        folder.mkdir(parents=True)
        (folder/'paper.pdf').write_bytes(b'pdf')
        (folder/'metadata.json').write_text('{}')
        (folder/'zh.md').write_text('test')
        thumb=thumbs/media.thumbnail_name(library.CATALOG,key)
        thumb.write_bytes(b'jpg')
        os.utime(folder,(when,when))
        os.utime(thumb,(when,when))
        return folder,thumb
    protected=make('cs.CV',old)
    expired=make('cs.RO',old)
    fresh=make('recent',time.time())
    index.execute('insert into shelf values(?,?,?,?)',(library.CATALOG,'cs.CV','Keep',time.time()))
    index.execute("insert into state values('brief:cs.RO','ABC')")
    index.execute("insert into brief_age values('brief:cs.RO',?)",(old,))
    index.commit()
    assert cache.inspect_cache('expired')['count']==3
    assert all(p.exists() for p in protected+fresh)
    assert not any(p.exists() for p in expired)
    assert cache.inspect_cache('clear')['count']==2
    assert all(p.exists() for p in protected)
    assert not any(p.exists() for p in fresh)
    assert not cache.inspect_cache()['count']


def test_radar_excludes_delivered_aliases_before_paging(index):
    today=sources.TODAY()
    user=library.CATALOG
    papers=[sources.arxiv(f'2612.{51000+i}','A distinct research paper on vision '+str(i),'A'*90,[],today,['cs.CV'],votes=90-i)
            for i in range(27)]
    library.insert(index,'Hugging Face',papers)
    # The previously delivered copy may no longer be in the active feed.
    library.remember(index,user,dict(papers[0],id='old',arxiv_id='2612.51000v2',title='An earlier title'))
    library.remember(index,user,dict(id='other',title=papers[1]['title'].upper()+'!'))
    for mode in ['latest','hot']:
        pages=[library.listing(index,user,dict(mode=mode,offset=i)) for i in [0,24]]
        ids=[p['id'] for page in pages for p in page['rows']]
        assert not {p['id'] for p in papers[:2]}.intersection(ids)
        assert len(set(ids))==len(ids)==pages[0]['total']==pages[1]['total']
        assert len(pages[0]['rows'])==24
    assert library.listing(index,'another',dict(mode='hot'))['total']==27
    assert library.listing(index,user,dict(mode='search',q=papers[0]['title']))['total']==1


def test_radar_migrates_history_and_survives_expiry(index):
    user=library.CATALOG
    index.execute("delete from state where k='radar_history'")
    index.execute("insert into impressions values(?, 'cs.CV','2023-01-01')",(user,))
    index.commit()
    library.init()
    index.execute('delete from impressions')
    assert [p['id'] for p in library.listing(index,user,dict(mode='latest'))['rows']]==['cs.RO']


def test_radar_skips_current_and_rotated_editions(index):
    user=library.CATALOG
    old=library.listing(index,user,{})['rows']
    assert old
    library.listing(index,user,dict(rotate=True))
    visible={p['id'] for p in library.listing(index,user,dict(mode='latest'))['rows']}
    assert not visible.intersection(p['id'] for p in old)


def test_radar_links_without_reading_and_removed_reports(index,monkeypatch):
    from litora.server import api
    from litora import reading_shelf
    monkeypatch.setattr(reading_shelf,'get',lambda *_:None)
    user=library.CATALOG
    library.insert(index,'cs.CV',[dict(id='project',title='Research paper',date=sources.TODAY(),
        abstract='Project page: https://vision-lab.github.io/demo/\nCode: https://github.com/vision-lab/demo')])
    index.commit()
    result=api('paper',dict(user=user,id='project'))
    assert not result['markdown']
    assert result['links']['github_url']=='https://github.com/vision-lab/demo'
    assert result['links']['project_url']=='https://vision-lab.github.io/demo/'
    for legacy in ('report','reports','deep','deep-status'):
        with pytest.raises(ValueError,match='无效操作'):api(legacy,dict(user=user))
    with pytest.raises(ValueError,match='无效操作'):library.listing(index,user,dict(mode='reports'))


def test_book_management_and_preserving_papers(index,monkeypatch):
    from litora import reading_shelf
    monkeypatch.setattr(reading_shelf,'get',lambda *_:None)
    user=library.CATALOG
    def change(op,name,new=''):
        return library.manage_book(index,user,dict(operation=op,name=name,new=new))
    assert 'Robots' in change('create',' Robots ')['books']
    index.commit()
    library.init()
    assert 'Robots' in library.state(index)['books']
    library.bookmark(index,user,dict(id='cs.RO',books=['Robots']))
    library.bookmark(index,user,dict(id='cs.CV',books=['Robots','Vision']))
    library.manage_book(index,'other',dict(operation='create',name='Robots'))
    with pytest.raises(ValueError):change('rename','Robots','Vision')
    with pytest.raises(ValueError):change('create','Robots')
    with pytest.raises(ValueError):change('delete','默认书单')
    with pytest.raises(ValueError):change('create',' ')
    assert change('rename','Robots','Mapping')['shelf']['cs.RO']==['Mapping']
    result=change('delete','Mapping')
    assert result['shelf']=={'cs.RO':['默认书单'],'cs.CV':['Vision']}
    assert 'Mapping' not in result['books']
    assert index.execute("select 1 from books where user='other' and name='Robots'").fetchone()
    library.bookmark(index,user,dict(id='cs.CV',books=[]))
    assert 'Vision' in library.state(index)['books']
    assert 'Vision' not in change('delete','Vision')['books']


def test_cover_stops_at_first_valid_figure(monkeypatch):
    from litora import media
    import requests
    class Response:
        ok=True
        url='https://arxiv.org/html/2612.12345'
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def iter_content(self,n):
            assert n<=16384
            yield b'<img src="https://example.org/2612.12345/wrong.png"><img src="2612.12'
            yield b'345v1/x1.png">'
            pytest.fail('read beyond the first usable image')
    monkeypatch.setattr(requests,'get',lambda *a,**kw:Response())
    assert media.arxiv_figure('2612.12345')=='https://arxiv.org/html/2612.12345v1/x1.png'


def test_cached_cover_bypasses_busy_workers(tmp_path,monkeypatch):
    from litora import media
    monkeypatch.setattr(media,'DATA',tmp_path)
    folder=tmp_path/'thumbnails'
    folder.mkdir()
    (folder/media.thumbnail_name('u','1')).write_bytes(b'jpeg')
    class Blocked:
        def __enter__(self):pytest.fail('disk hit waiting on a worker')
        def __exit__(self,*args):pass
    monkeypatch.setattr(media,'_LIMIT',Blocked())
    assert media.preview('u',{'id':'1'})['cover']=='data:image/jpeg;base64,anBlZw=='


def test_preview_url_reuse_and_expiry(index,monkeypatch):
    from litora import media
    paper={'id':'key','arxiv_id':'2612.12001'}
    url='https://arxiv.org/html/2612.12001v1/fig1.jpg'
    monkeypatch.setattr(media,'local_cover',lambda *_:None)
    monkeypatch.setattr(media,'arxiv_figure',lambda aid:url)
    index.commit()
    assert media.preview('u',paper)['cover']==url
    monkeypatch.setattr(media,'arxiv_figure',lambda aid:pytest.fail('unexpected network request'))
    assert media.preview('u',paper)['cover']==url
    listed=paper.copy()
    media.attach_previews(index,[listed])
    assert listed['preview_url']==url
    index.execute("update preview_urls set created=unixepoch()-259201")
    media.attach_previews(index,[paper])
    assert 'preview_url' not in paper


def test_thumbnail_cached_locally(index,tmp_path,monkeypatch):
    import base64,io
    from PIL import Image
    from litora import media
    monkeypatch.setattr(media,'DATA',tmp_path)
    paper={'id':'k','arxiv_id':'2612.12002'}
    data=io.BytesIO()
    Image.new('RGB',(340,210)).save(data,'JPEG')
    encoded=base64.b64encode(data.getvalue()).decode()
    media.store_thumbnail('researcher',paper,encoded)
    media.attach_previews(index,[paper],'researcher')
    assert paper['local_cover']
    assert media.preview('researcher',paper)['cover'].endswith(encoded)
    with pytest.raises(ValueError):media.store_thumbnail('researcher',paper,'YWJj')
    assert not (tmp_path/'thumbnails'/media.thumbnail_name('other','k')).exists()


def test_discovery_normalizes_identifiers_and_keywords():
    from litora.discovery import parse
    for s in ('arXiv:1706.03762v3','1706.03762','https://arxiv.org/pdf/1706.03762.pdf','https://doi.org/10.48550/arXiv.1706.03762'):
        assert parse(s).aid=='1706.03762'
    assert parse('DOI:10.1038/Nature14539').doi=='10.1038/nature14539'
    assert parse('作者：Ashish Vaswani').author
    assert parse('三维高斯泼溅').text=='3D Gaussian Splatting'


def test_online_search_partial_results_and_save(index,monkeypatch):
    from litora import discovery as d
    import time,threading
    from litora import reading_shelf
    monkeypatch.setattr(reading_shelf,'get',lambda *_:None)
    user=library.CATALOG
    slow=threading.Event()
    paper=sources.arxiv('1706.03762','Attention Is All You Need','Original text',['Ashish Vaswani'],'2017-06-12',[])
    def late(q):
        slow.wait(2)
        return [dict(paper,repo='https://github.com/demo/attention')]
    def offline(q):raise TimeoutError()
    monkeypatch.setattr(d,'_PROVIDERS',{'arXiv':lambda q:[paper],'OpenAlex':offline,'Hugging Face':late})
    b={'q':paper['title'],'retry':True}
    try:
        for _ in range(80):
            r=d.search(index,user,b)
            b['retry']=False
            if r['rows'] and r['failed']:break
            time.sleep(.01)
        assert r['pending']==['Hugging Face'] and r['failed']==['OpenAlex'] and r['total']==1
        assert not index.execute("select 1 from items where id=?",(paper['id'],)).fetchone()
    finally:slow.set()
    for _ in range(80):
        r=d.search(index,user,b)
        if not r['pending']:break
        time.sleep(.01)
    assert r['total']==1 and 'Hugging Face' in r['rows'][0]['sources']
    d.lookup(index,user,paper['id'],'save')
    state=library.bookmark(index,user,{'id':paper['id'],'books':['NLP']})
    assert state['shelf'][paper['id']]==['NLP']
    assert library.get(index,paper['id'])['repo'].endswith('/attention')


def test_local_search_never_starts_a_network_job(index,monkeypatch):
    from litora import discovery as d
    monkeypatch.setattr(d._pool,'submit',lambda *a:pytest.fail('network started'))
    r=d.search(index,library.CATALOG,dict(q='Reconstruction',online=False))
    assert r['total']==1 and not r['pending'] and not r['failed']


def test_search_expands_network_results(index,monkeypatch):
    import time
    from litora import discovery as d
    def source(q):
        return [dict(id='row'+str(i),title='Transformer paper '+str(i),date='2020-01-01') for i in range(q.offset,q.offset+30)]
    monkeypatch.setattr(d,'_PROVIDERS',{'Crossref':source})
    for count in [30,60]:
        b=dict(q='transformer',retry=count==30,more=count==60,limit=80)
        for _ in range(50):
            r=d.search(index,library.CATALOG,b)
            if not r['pending']:break
            b.update(more=False,retry=False)
            time.sleep(.01)
        assert len({x['id'] for x in r['rows']})==r['total']==count


def test_calendar_serves_previous_snapshot_during_network_failure(index,monkeypatch):
    import time,threading
    from datetime import datetime,timezone,timedelta
    from litora import conferences as cal
    now=datetime.now(timezone.utc)
    past=(now-timedelta(days=1)).isoformat()
    future=(now+timedelta(minutes=15)).isoformat()
    snapshot={'fetched_at':past,'events':[{'deadline_utc':past},{'deadline_utc':future}]}
    index.execute("insert or replace into state values('calendar:ccfddl:1',?)",(json.dumps(snapshot),))
    index.commit()
    gate=threading.Event()
    calls=[]
    def fail(**kwargs):
        calls.append(1)
        gate.wait(2)
        raise OSError()
    monkeypatch.setattr(cal.source,'list_deadlines',fail)
    monkeypatch.setattr(cal,'_failed_at',0)
    try:
        first=cal.view()
        assert first['pending'] and len(first['events'])==1
        assert 0<first['events'][0]['remaining_seconds']<=900
        assert cal.view()['pending']
    finally:gate.set()
    for _ in range(80):
        state=cal.view()
        if not state['pending']:break
        time.sleep(.01)
    assert state['failed'] and len(state['events'])==1 and len(calls)==1
    monkeypatch.setattr(cal.source,'list_deadlines',lambda **kw:dict(snapshot,fetched_at=now.isoformat()))
    assert cal.view(force=True)['pending']
    for _ in range(80):
        state=cal.view()
        if not state['pending']:break
        time.sleep(.01)
    assert state['fetched_at']==now.isoformat() and not state['failed']


def test_term_boundaries_focus_and_feedback(index):
    from litora import picks,ranking
    from collections import Counter
    pattern=picks.phrases('art,world model,三维重建')
    assert picks.matches(pattern,'a smart world model and world models 三维重建')=={'world model','三维重建'}
    assert ranking.locations(pattern,'smart design\nart',12)=={'art':2}
    signal=Counter({'world':2,'world model':1.8})
    assert ranking.affinity(signal,ranking.features({'title':'World model planning'}))>.35
    assert ranking.affinity(signal,ranking.features({'title':'World economics'}))<.35
    assert ranking.affinity(Counter({'world model':-1.8}),ranking.features({'title':'World model'}))<0
    library.profile(index,dict(name='focus',edit=True,terms='world model',authors='Li Wang',weights=[100,0,0,0]))
    base=library.get(index,'cs.CV')
    for name,title,abstract in [('exact','World Models for Control','Efficient inference.'),
                                ('mention','Fast Text Encoding','Compared with a world model.'),
                                ('noise','Social Dynamics','No overlap.')]:
        library.insert(index,'cs.CV',[dict(base,id=name,title=title,abstract=base['abstract']+abstract,
                    authors=['Sam Li','Wang Chen'],pdf_url='https://example.org/'+name+'.pdf')])
    profile=library.state(index)['user']
    assert [r['id'] for r in picks.select(index,'focus',profile,5)]==['exact','mention']


def test_older_core_reserves_exclude_history(index):
    from datetime import date,timedelta
    from litora import picks
    library.profile(index,dict(name='reserve',edit=True,terms='radiance field',weights=[100,0,0,0]))
    base=library.get(index,'cs.CV')
    for name,age in [('new',0),('old',16),('expired',31),('seen',12)]:
        paper=dict(base,id=name,title='Efficient radiance fields for '+name,
                   date=str(date.today()-timedelta(days=age)),pdf_url='https://example.org/'+name+'.pdf')
        library.insert(index,'cs.CV',[paper])
        if name=='seen':library.remember(index,'reserve',dict(paper,id='another'))
    profile=library.state(index)['user']
    assert [r['id'] for r in picks.select(index,'reserve',profile,1)]==['new']
    assert {r['id'] for r in picks.select(index,'reserve',profile,5)}=={'new','old'}


def test_skipped_batches_never_submit(index,monkeypatch):
    from litora import preparation as prep
    from litora import reading_shelf as shelf
    scheduled=[]
    submitted=[]
    class Timer:
        def __init__(self,delay,callback):self.callback=callback
        def start(self):scheduled.append(self)
        def cancel(self):pass
    index.commit()
    monkeypatch.setattr(prep,'Timer',Timer)
    monkeypatch.setattr(shelf,'pdf_path',lambda *args:None)
    monkeypatch.setattr(prep,'submit',lambda u,p:submitted.append(p['id']))
    try:
        for k in ['cs.CV','cs.RO']:prep.warm('rotate',[dict(id=k)],delay=True)
        scheduled[0].callback()
        assert not submitted
        assert prep.status('rotate',['cs.CV','cs.RO'])=={'cs.CV':'idle','cs.RO':'pending'}
        scheduled[1].callback()
        assert submitted==['cs.RO']
        prep.warm('rotate',[dict(id='cs.CV')],delay=True)
        prep.cancel_waiting()
        scheduled[-1].callback()
        assert submitted==['cs.RO']
    finally:prep.cancel_waiting()


def test_long_reading_budget_preserves_verifiable_blocks():
    import textwrap
    from litora import reading_shelf as shelf
    pages=['Abstract. We propose a new pipeline for rendering.']+[
        ' '.join(f'Text for example {i} section {j}.' for j in range(125)) for i in range(22)]
    pages[7]='Method. Our architecture uses encoded grids. '+pages[7]
    pages[14]='Experimental results. Table 2: Baseline PSNR 22.35 vs Ours 25.37. '+pages[14]
    pages[19]='Limitations. Failure cases include moving cameras. '+pages[19]
    pages+=['References '+(' [1] J. Jones 2024. Proceedings of Conf. '*100),
            'Technical Appendix. Additional experiments. Table 4: accuracy improved to 93.5%.']
    anchors=shelf._reading_anchors(pages)
    assert sum(len(t.encode())+16 for t in anchors.values())<=24000
    assert list(anchors)==sorted(anchors)
    assert all((n,1) in anchors for n in [1,8,15,20,25])
    assert not any(n==24 for n,_ in anchors)
    for (n,b),text in anchors.items():
        assert textwrap.wrap(pages[n-1],480,break_long_words=False,break_on_hyphens=False)[b-1]==text


def test_sources_request_bounds_size_and_rejects_xml_entities(monkeypatch):
    import requests
    class Oversized:
        def __enter__(self):return self
        def __exit__(self,*a):pass
        def raise_for_status(self):pass
        def iter_content(self,n):
            yield b'x'*(sources.MAX_FEED_BYTES+1)
    monkeypatch.setattr(requests,'get',lambda *a,**kw:Oversized())
    with pytest.raises(ValueError,match='too large'):
        sources.request('https://example.org/feed')
    with pytest.raises(ValueError,match='entity'):
        sources._parse_xml(b'<!DOCTYPE r [<!ENTITY a "x">]><rss/>')


def test_cleared_remote_litellm_key_falls_back_to_mock(monkeypatch):
    from litora.providers import build_llm_provider
    monkeypatch.setenv('LITORA_LLM_PROVIDER','openai')
    monkeypatch.setenv('LITELLM_BASE_URL','https://api.example.test/v1')
    monkeypatch.setenv('LITELLM_API_KEY','')
    assert build_llm_provider().name=='mock'
    monkeypatch.setenv('LITELLM_BASE_URL','http://localhost:1234/v1')
    monkeypatch.setattr('litora.providers.llm.OpenAILLM',lambda **kw:type('Local',(),{'name':'openai','api_key':kw['api_key']})())
    provider=build_llm_provider()
    assert provider.name=='openai' and provider.api_key=='local-litora'


def test_markdown_profile_templates_and_instant_import(index):
    from pathlib import Path
    import time
    from litora import picks
    docs=Path(__file__).resolve().parents[1]/'docs'
    for fname,expected_name in [('profile-template.zh-CN.md','机器人感知与操作'),('profile-template.md','Robot Perception & Manipulation')]:
        raw=(docs/fname).read_text('utf8')
        t0=time.perf_counter()
        result=picks.import_profile_markdown(index,raw,apply=True)
        elapsed_ms=(time.perf_counter()-t0)*1000
        assert result['applied'] is True and elapsed_ms<200
        user=result['state']['user']
        assert user['name']==expected_name
        assert user['cats']==['cs.RO','cs.CV','cs.AI']
        assert user['weights']==[55,25,12,8]
        assert user['dailyLimit']==12 and user['updateAt']=='08:00'
        assert 'vision language action' in user['terms']
        assert 'Chelsea Finn' in user['authors']
        assert 'survey' in user['exclude']
    # Re-importing the same name returns applied=False, exists=True for review instead of overwriting
    dup=picks.import_profile_markdown(index,(docs/'profile-template.md').read_text('utf8'),apply=True)
    assert dup['applied'] is False and dup['exists'] is True
    # Bullet lists, fenced LLM output, and heading weights
    llm_md='```markdown\n## Profile\n- Subjects: cs.cl, cs.lg\n## P0 · Core (50%)\n- reasoning\n- tool use\n## P1 · Related (25%)\n- retrieval\n## P2 · Foundations (15%)\n- transformer\n## P3 · Discovery (10%)\n- open weights\n```'
    no_name=picks.import_profile_markdown(index,llm_md,apply=True)
    assert no_name['applied'] is False and no_name['exists'] is False
    assert no_name['profile']['cats']==['cs.CL','cs.LG']
    assert no_name['profile']['weights']==[50,25,15,10]
    assert no_name['profile']['terms']=='reasoning, tool use'
    # Invalid inputs rejected cleanly
    for bad in ['','hello world without fields','## Profile\n- Weights: 10, 20, 30, 10','x'*70000]:
        with pytest.raises(ValueError):picks.parse_profile_markdown(bad)
