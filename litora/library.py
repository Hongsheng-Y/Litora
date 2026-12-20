"""Small local index. All active reads use the Litora index."""
import json
import os
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

from litora import runtime
from . import sources,picks,identity

ROOT = runtime.litora_home()
DATA = runtime.data_dir()
INDEX = DATA/'litora.db'
LEGACY = runtime.db_path()
CATALOG = '研究探索'


@contextmanager
def db():
    with closing(sqlite3.connect(INDEX,timeout=15)) as con:
        con.row_factory = sqlite3.Row
        with con:
            yield con


def dump(x):
    return json.dumps(x,ensure_ascii=False,separators=(',',':'))


def insert(c,source,rows,*,observed=None):
    from .radar import track
    for row in rows:
        if not row: continue
        key = str(row['id'])
        if key.startswith('ax:'):
            alias=c.execute('select id from aliases where aid=?',(row['arxiv_id'],)).fetchone()
            if alias: key=alias[0]
        old = c.execute('select doc from items where id=?',(key,)).fetchone()
        p=json.loads(old[0]) if old else {}
        if not old:
            p.update(row)
        else:
            for k,v in row.items():
                if v and (not p.get(k) or k in ('votes','figure','video','repo','project')): p[k]=v
        if observed is not None:
            if not old:p['_first_seen']=observed
            if source=='Hugging Face':
                if row.get('published_ts'):p['published_ts']=row['published_ts']
                track(p,row,observed)
        p['id']=key
        p['sources']=list(dict.fromkeys(p.get('sources',[])+[source]))
        doc=dump(p)
        if not old or doc!=old[0]:
            c.execute('insert or replace into items values(?,?,?)',(key,p.get('date',''),doc))


def init():
    DATA.mkdir(parents=True,exist_ok=True)
    with db() as c:
        c.executescript("""
        pragma journal_mode=WAL;
        create table if not exists editions(user text,category text,day text,n integer,doc text,primary key(user,category));
        create table if not exists impressions(user text,id text,day text,primary key(user,id,day));
        create table if not exists recommended(user text,token text,primary key(user,token)) without rowid;
        create table if not exists feedback(user text,id text,value integer,ts real,primary key(user,id));
        create table if not exists opened(user text,id text,day text,primary key(user,id));
        create table if not exists items(id text primary key, day text, doc text);
        create index if not exists by_day on items(day desc);
        create table if not exists aliases(aid text primary key, id text);
        create table if not exists person(name text primary key, doc text);
        create table if not exists shelf(user text,id text,book text,ts real,primary key(user,id,book));
        create table if not exists books(user text,name text,primary key(user,name));
        insert or ignore into books select distinct user,book from shelf where book<>'默认书单';
        create table if not exists preview_urls(aid text primary key,url text,created int);
        create table if not exists state(k text primary key,v text);
        create table if not exists brief_age(name text primary key,created real);
        create table if not exists paused_readings(user text,id text,day text,primary key(user,id));
        insert or ignore into brief_age select k,unixepoch() from state where k like 'brief:%';
        delete from editions where category<>'';
        create index if not exists impression_window on impressions(user,day,id);
        create table if not exists feeds(name text primary key,n int,error text,ts real);
        """)
        from . import chats
        chats.install(c)
        if not c.execute("select 1 from state where k='radar_history'").fetchone():
            for user,raw in c.execute("select distinct e.user,i.doc from impressions e join items i on i.id=e.id"):
                remember(c,user,json.loads(raw))
            for raw, in c.execute("select doc from items where json_extract(doc,'$.owner') is not null"):
                paper=json.loads(raw)
                remember(c,paper['owner'],paper)
            c.execute("insert into state values('radar_history','1')")
        if not c.execute("select 1 from state where k='ranking_version'").fetchone():
            # Keep impressions as the exclusion history. Replace the old penalized-only feed once.
            c.execute("delete from editions")
            c.execute("insert into state values('ranking_version','2')")
        c.execute("create table if not exists notes(owner text,node text,title text,kind text,body text,updated text,primary key(owner,node))")
        c.execute("create table if not exists note_links(owner text,src text,dst text,relation text,primary key(owner,src,dst,relation))")
        if LEGACY.exists() and not picks.value(c,'history_imported',False):
            import_history(c,LEGACY)
            picks.put(c,'history_imported',True)
        if c.execute('select 1 from person').fetchone():return
        if LEGACY.exists():
            with closing(sqlite3.connect(LEGACY.as_uri()+'?mode=ro',uri=True)) as old:
                old.row_factory=sqlite3.Row
                if old.execute("select 1 from sqlite_master where name='profiles'").fetchone():
                    for u,raw in old.execute('select user_id,profile_json from profiles order by version desc'):
                        p=json.loads(raw)
                        directions=p.get('core_directions') or {}
                        terms=', '.join(str(k).replace('-',' ') for k in directions if isinstance(k,str))
                        prefs=p.get('must_read') or {}
                        c.execute('insert or ignore into person values(?,?)',(u,dump(dict(name=u,terms=terms,
                            authors=', '.join(prefs.get('authors') or []),cats=[],exclude='',goal='',legacy=True))))
                    from litora import reading_shelf as shelf
                    for u, in c.execute('select name from person').fetchall():
                        for r in shelf.list_saved(u):
                            key=str(r['paper_id'])
                            if not c.execute('select 1 from items where id=?',(key,)).fetchone():
                                insert(c,'本地',[{**r['paper'],'id':key}])
                            c.execute('insert or ignore into shelf values(?,?,?,?)',(u,key,'默认书单',time.time()))
        if not c.execute('select 1 from person').fetchone():
            c.execute('insert into person values(?,?)',(CATALOG,dump(dict(name=CATALOG,terms='',cats=[]))))


def state(c):
    profiles=[json.loads(x[0]) for x in c.execute('select doc from person')]
    active=dict(c.execute("select * from state where k='active'")).get('active',os.getenv('LITORA_DEFAULT_USER',''))
    user=next((p for p in profiles if p['name']==active),profiles[0])
    shelf={}
    for k,b in c.execute('select id,book from shelf where user=? order by ts desc',(user['name'],)):
        shelf.setdefault(k,[]).append(b)
    info={x['name']:dict(x) for x in c.execute('select * from feeds')}
    books=[DEFAULT_BOOK]+[r[0] for r in c.execute('select name from books where user=? order by name collate nocase',(user['name'],))]
    return dict(user=user,profiles=profiles,shelf=shelf,books=books,
        removed=picks.value(c,'subscriptions',{'removed':[]})['removed'],subjects=sources.CATS,feeds=[dict(**info.get(n,dict(name=n)),
        url=sources.WEB.get(n,url),custom=n not in sources.FEEDS,about=sources.CATS.get(n[3:],'')) for n,url in picks.registry(c).items()])


def profile(c,b):
    name=b['name'].strip()
    if not name or len(name)>45 or re.search(r'[\\/:*?"<>|\x00-\x1f]',name) or name in {'.','..'}:raise ValueError('请使用简短的画像名称，避免特殊符号。')
    old=c.execute('select doc from person where name=?',(name,)).fetchone()
    if b.get('edit'):
        if old and not b.get('existing'):raise ValueError('画像已存在，请换一个名称。')
        p=json.loads(old[0]) if old else {}
        p.update(picks.profile_fields(b),name=name)
        c.execute('delete from editions where user=?',(name,))
        c.execute('insert or replace into person values(?,?)',(name,dump(p)))
    elif not old:raise ValueError('找不到研究画像。')
    c.execute("insert or replace into state values('active',?)",(name,))
    return state(c)


def get(c,key):
    r=c.execute('select doc from items where id=?',(key,)).fetchone()
    if not r:raise ValueError('未找到这篇文献，请刷新。')
    return json.loads(r[0])


def terms(text):
    return [s.strip().lower() for s in re.split('[,，、;；\n]',text or '') if s.strip()][:40]


def remember(c,user,paper):
    # Keep only identity keys. Expiring cached PDFs and recent ranking history must not reset radar.
    c.executemany('insert or ignore into recommended values(?,?)',
                  [(user,k) for k in identity.tokens(paper)])


def listing(c,u,b):
    mode,source,q=b.get('mode','home'),b.get('source',''),b.get('q','').strip().lower()
    if mode=='home' and not q:return picks.edition(c,u,b)
    if mode not in ('home','latest','hot','saved','source','search'):raise ValueError('无效操作。')
    active=set(picks.registry(c))
    saved=dict(c.execute('select id,max(ts) from shelf where user=? group by id',(u,)))
    rows=[]
    if mode=='saved':
        data=c.execute('select doc from items where id in (select id from shelf where user=? and (?="" or book=?))',(u,source,source))
    elif q:
        data=c.execute('select doc from items where instr(lower(doc),?) order by day desc limit 500',(q,))
    elif mode=='hot':
        # A busy arXiv day must not push last week's HF papers out of the shortlist.
        data=c.execute('''select doc from items where rowid in
            (select rowid from items order by day desc limit 3000)
            or (day>=date('now','-8 days') and instr(doc,'Hugging Face')>0)
            order by day desc''')
    else:
        data=c.execute('select doc from items order by day desc limit 3000')
    # Filter the whole alias group before ranking, counting and paging.
    radar=mode in ('hot','latest')
    excluded=set()
    if radar:
        excluded={k for k, in c.execute("select token from recommended where user=?",(u,))}
    def candidates():
        for raw, in data:
            p=json.loads(raw)
            if radar and not excluded.isdisjoint(identity.tokens(p)):p['_recommended']=True
            yield p
    for p in identity.merge(candidates(),saved):
        if p.get('_recommended'):continue
        tags=set(p.get('tags') or [])
        if mode not in ('saved','search') and not picks.visible(p,active):continue
        if mode!='saved' and source:
            if source=='arXiv':
                if not p.get('arxiv_id'):continue
            elif source=='研究博客':
                if not {'OpenAI','Google DeepMind'}.intersection(p['sources']):continue
            elif source not in p['sources'] and source not in tags:continue
        if mode=='hot' and ('Hugging Face' not in active or 'Hugging Face' not in p['sources']):continue
        title=p['title'].lower()
        names=', '.join(p.get('authors') or []).lower()
        hay=' '.join([title,names,p.get('abstract','') or '',p.get('title_zh','') or ' ',*tags]).lower()
        if q and q not in hay and q not in (p.get('arxiv_id') or ''):continue
        rows.append(p)
    if mode=='saved':rows.sort(key=lambda p:saved[p['id']],reverse=True)
    elif radar:
        from . import radar as live
        now=time.time()
        window=b.get('window','all')
        if window not in ('24h','7d','all'):raise ValueError('无效的时间范围')
        live.order(rows,mode=='hot',window,now)
    elif q:rows.sort(key=lambda p:q in p['title'].lower(),reverse=True)
    i=max(0,int(b.get('offset',0)))
    result=dict(total=len(rows))
    if radar:
        result['radar']=live.status(c,mode=='hot')
        result['radar']['checked']=now
        since=b.get('since') or now
        result['radar']['fresh']=sum(p.get('_first_seen',0)>since for p in rows)
        if b.get('shown'):
            existing=set(b['shown'])
            rows=[p for p in rows if p['id'] not in existing]
            i=0
    result['rows']=[{k:v for k,v in p.items() if k not in ('abstract','owner','push','_sample','_first_seen')} for p in rows[i:i+24]]
    return result


DEFAULT_BOOK='默认书单'


def book_name(value):
    name=value.strip() if isinstance(value,str) else ''
    if not name or len(name)>48 or re.search(r'[\x00-\x1f]',name):
        raise ValueError('书单名称须为 1 至 48 个字符。')
    return name


def manage_book(c,u,b):
    op,name=b.get('operation'),book_name(b.get('name'))
    if op not in ('create','rename','delete'):raise ValueError('无效操作。')
    if not c.in_transaction:c.execute('begin immediate')
    names={x[0] for x in c.execute('select name from books where user=?',(u,))}
    if op!='create' and (name==DEFAULT_BOOK or name not in names):
        raise ValueError('该书单不存在或不可修改。')
    if op!='delete':
        new=name if op=='create' else book_name(b.get('new'))
        if new in names or new in (DEFAULT_BOOK,'全部收藏'):
            raise ValueError('书单名称已存在，请换一个名称。')
        if op=='create':
            c.execute('insert into books values(?,?)',(u,new))
        else:
            c.execute('update books set name=? where user=? and name=?',(new,u,name))
            c.execute('update shelf set book=? where user=? and book=?',(new,u,name))
    else:
        # Preserve membership and its original timestamp if this is the last list.
        c.execute("""update shelf as a set book=? where user=? and book=? and not exists
            (select 1 from shelf b where b.user=a.user and b.id=a.id and b.book<>a.book)""",
            (DEFAULT_BOOK,u,name))
        c.execute('delete from shelf where user=? and book=?',(u,name))
        c.execute('delete from books where user=? and name=?',(u,name))
    return state(c)


def bookmark(c,u,b):
    from litora import reading_shelf as shelf
    key=b['id']
    p=get(c,key)
    books={book_name(s) for s in b['books']}
    if not c.in_transaction:c.execute('begin immediate')
    for name in books-{DEFAULT_BOOK}:
        if name=='全部收藏' and not c.execute('select 1 from books where user=? and name=?',(u,name)).fetchone():
            raise ValueError('书单名称已存在，请换一个名称。')
        c.execute('insert or ignore into books values(?,?)',(u,name))
    record=shelf.get(u,key)
    if record and bool(books)!=bool(record.get('saved')):
        if books:shelf.save(u,p)
        else:shelf.unsave(u,key)
    c.execute('delete from shelf where user=? and id=?',(u,key))
    for book in books:c.execute('insert into shelf values(?,?,?,?)',(u,key,book,time.time()))
    return state(c)


def index_readings(c,u):
    from litora import reading_shelf as shelf
    folder=DATA/'reading_shelf'/'cache'/shelf._digest(u)
    for f in list(folder.glob('*/metadata.json'))+list((ROOT/'paper').glob('*/metadata.json')):
        try:
            info=json.loads(f.read_text('utf8'))
            key=str(info['paper_id'])
            if not shelf.pdf_path(u,key):continue
            c.execute("update items set doc=json_set(doc,'$.title_zh',?,'$.acronym',?) where id=?",
                      (info.get('title_zh',''),info.get('acronym',''),key))
        except (KeyError,OSError,ValueError):continue


def import_papers(c,old):
    after=c.execute("select coalesce(max(cast(id as int)),0) from items where id not glob '*[^0-9]*'").fetchone()[0]
    for r in old.execute("""select p.id,p.arxiv_id,p.title,p.authors,p.abstract,p.publish_date,p.venue,
        b.user_id,b.push_id,b.metadata from papers p left join behavior_logs b on b.paper_id=p.id
        and b.action='pushed' where p.id>? order by b.id""",(after,)):
        m=json.loads(r['metadata'] or '{}')
        aid=re.sub(r'v\d+$','',r['arxiv_id'] or '')
        if aid:c.execute('insert or replace into aliases values(?,?)',(aid,str(r['id'])))
        src=m.get('source') or r['venue'] or '本地'
        src={'arxiv':'arXiv','huggingface':'Hugging Face'}.get(src,src)
        insert(c,src,[dict(id=str(r['id']),arxiv_id=aid,title=r['title'],authors=json.loads(r['authors'] or '[]'),
            abstract=r['abstract'] or '',date=(r['publish_date'] or '')[:10],tags=m.get('categories') or [],
            url=m.get('url') or m.get('paper_url'),pdf_url=m.get('pdf_url'),project=m.get('project_url'),
            repo=m.get('repository_url'),owner=r['user_id'],batch=m.get('target_date',''),
            rank=m.get('rank',1000),push=r['push_id'],reason=m.get('recommendation_reason',''))])
        if r['user_id']:remember(c,r['user_id'],get(c,str(r['id'])))


def import_history(c,path):
    """One-time, read-only import of earlier desktop records into Litora."""
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as old:
        old.row_factory=sqlite3.Row
        tables={r[0] for r in old.execute("select name from sqlite_master where type='table'")}
        if {'papers','behavior_logs'}<=tables:import_papers(c,old)
        if 'wiki_nodes' in tables:
            c.executemany("insert or ignore into notes values(?,?,?,?,?,?)",
                old.execute("select user_id,node_id,title,node_type,body,updated_at from wiki_nodes"))
        if 'wiki_edges' in tables:
            c.executemany("insert or ignore into note_links values(?,?,?,?)",
                old.execute("select user_id,src_id,dst_id,relation from wiki_edges"))
