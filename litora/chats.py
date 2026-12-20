"""Local conversations shared by assistant surfaces. Only completed turns are committed."""
import json
import secrets
import time

from . import library as lib


def install(c):
    c.executescript("""
        create table if not exists conversations(
            id text primary key, user text not null, paper text not null,
            source text not null, title text not null, updated real not null);
        create index if not exists recent_chats on conversations(user,updated desc);
        create table if not exists turns(
            seq integer primary key, thread text not null, question text not null,
            answer text not null, refs text not null);
        create index if not exists thread_order on turns(thread,seq);
    """)


def _find(c,user,thread):
    row=c.execute('select * from conversations where id=? and user=?',(thread,user)).fetchone()
    if not row:raise ValueError('对话已删除或不存在。')
    return dict(row)


def _messages(rows):
    messages=[]
    for r in reversed(rows):
        messages.extend([dict(role='user',content=r['question']),
                         dict(role='assistant',content=r['answer'],refs=json.loads(r['refs']))])
    return messages


def manage(c,user,b):
    op=b.get('op','list')
    thread=b.get('thread')
    if op=='list':
        term=str(b.get('q','')).strip()[:120].lower()
        offset=max(0,int(b.get('offset',0)))
        records=c.execute("""select * from conversations where user=? and
            (?='' or instr(lower(title),?) or instr(lower(source),?) or exists
            (select 1 from turns where thread=conversations.id and
            (instr(lower(question),?) or instr(lower(answer),?))))
            order by updated desc,id limit 41 offset ?""",(user,term,term,term,term,term,offset)).fetchall()
        return dict(rows=[dict(x) for x in records[:40]],more=len(records)>40)
    if op=='latest':
        row=c.execute('select id from conversations where user=? and paper=? order by updated desc limit 1',
                      (user,b.get('paper') or '')).fetchone()
        if not row:return {}
        thread=row[0]
    if op in ('rename','delete'):c.execute('begin immediate')
    meta=_find(c,user,thread)
    if op=='rename':
        title=str(b.get('title','')).strip()
        if not 0<len(title)<=100:raise ValueError('请输入 1 至 100 字的对话标题。')
        c.execute('update conversations set title=? where id=?',(title,thread))
        return dict(title=title)
    if op=='delete':
        c.execute('delete from turns where thread=?',(thread,))
        c.execute('delete from conversations where id=?',(thread,))
        return dict(deleted=True)
    if op not in ('open','latest'):raise ValueError('无效操作。')
    before=int(b.get('before') or 2**63-1)
    rows=c.execute('select * from turns where thread=? and seq<? order by seq desc limit 21',
                   (thread,before)).fetchall()
    return dict(meta=meta,messages=_messages(rows[:20]),before=rows[19]['seq'] if len(rows)>20 else None)


def context(c,user,thread,paper):
    if not thread:return []
    if _find(c,user,thread)['paper']!=paper:raise ValueError('对话与当前论文不匹配。')
    rows=c.execute('select * from turns where thread=? order by seq desc limit 3',(thread,)).fetchall()
    return [dict(role=m['role'],content=m['content'][:1200]) for m in _messages(rows)]


def save(user,thread,paper,source,question,result):
    with lib.db() as c:
        c.execute('begin immediate')
        if thread:
            if _find(c,user,thread)['paper']!=paper:raise ValueError('对话与当前论文不匹配。')
            c.execute('update conversations set updated=? where id=?',(time.time(),thread))
        else:
            thread=secrets.token_hex(16)
            title=' '.join(question.split())[:60]
            c.execute('insert into conversations values(?,?,?,?,?,?)',(thread,user,paper,source,title,time.time()))
        c.execute('insert into turns(thread,question,answer,refs) values(?,?,?,?)',
                  (thread,question,result['answer'],lib.dump(result.get('citations') or [])))
        return _find(c,user,thread)
