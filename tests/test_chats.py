"""An assistant thread belongs to its original profile and paper, independent of UI."""
import pytest
from litora import chats, library as lib


@pytest.fixture
def storage(monkeypatch,tmp_path):
    monkeypatch.setattr(lib,'INDEX',tmp_path/'index.db')
    with lib.db() as c:chats.install(c)


def test_one_history_search_rename_delete_and_isolation(storage):
    a=chats.save('a',None,'','','global question',dict(answer='hello'))
    b=chats.save('a',None,'paper','OpenVLA','paper question',dict(answer='result',citations=[{'page':3}]))
    thread=b['id']
    with lib.db() as c:
        assert {r['id'] for r in chats.manage(c,'a',{})['rows']}=={a['id'],thread}
        for q in ['RESULT','paper question','openvla']:
            assert chats.manage(c,'a',dict(q=q))['rows']==[b]
        assert chats.manage(c,'b',{})['rows']==[]
        assert chats.manage(c,'a',dict(op='latest',paper='paper'))['messages'][1]['refs']==[{'page':3}]
        assert chats.manage(c,'a',dict(op='latest'))['meta']==a
        with pytest.raises(ValueError):chats.context(c,'a',thread,'other')
    for op in ['open','rename','delete']:
        with pytest.raises(ValueError),lib.db() as c:chats.manage(c,'b',dict(op=op,thread=thread,title='x'))
    with lib.db() as c:chats.manage(c,'a',dict(op='rename',thread=thread,title='notes'))
    with lib.db() as c:
        assert chats.manage(c,'a',dict(op='open',thread=thread))['meta']['title']=='notes'
        chats.manage(c,'a',dict(op='delete',thread=thread))
        assert not c.execute('select 1 from turns where thread=?',(thread,)).fetchone()
    with pytest.raises(ValueError):chats.save('a',thread,'paper','','late',dict(answer='late reply'))


def test_paged_history_and_bounded_model_context(storage):
    thread=None
    for i in range(25):
        thread=chats.save('a',thread,'','',str(i),dict(answer='x'*1800))['id']
    with lib.db() as c:
        r=chats.manage(c,'a',dict(op='open',thread=thread))
        older=chats.manage(c,'a',dict(op='open',thread=thread,before=r['before']))
        assert [m['content'] for m in (older['messages']+r['messages'])[::2]]==list(map(str,range(25)))
        context=chats.context(c,'a',thread,'')
        assert len(context)==6 and context[0]['content']=='22' and len(context[-1]['content'])==1200
