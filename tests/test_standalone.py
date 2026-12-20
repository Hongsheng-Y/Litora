import base64
from io import BytesIO
from types import SimpleNamespace
from reportlab.pdfgen import canvas
from PIL import Image
import pytest
from litora import sources, network, reading_shelf, native_media, media


def test_arxiv_shared_gate(tmp_path,monkeypatch):
    monkeypatch.setattr(network,'data_dir',lambda:tmp_path)
    ticks=[30.0]
    delays=[]
    monkeypatch.setattr(network,'time',SimpleNamespace(monotonic=lambda:ticks[0],
        sleep=lambda delay:(delays.append(delay),ticks.__setitem__(0,ticks[0]+delay))))
    with network.arxiv_slot():pass
    ticks[0]+=.5
    with network.arxiv_slot():pass
    assert delays==[2.5]


def test_combined_feed(tmp_path,monkeypatch):
    calls=[]
    data=b'<rss><channel><item><title>Cross-listed paper</title><link>https://arxiv.org/abs/2608.01234</link><category>cs.CV</category><category>cs.RO</category></item></channel></rss>'
    monkeypatch.setattr(network,'data_dir',lambda:tmp_path)
    def fetch(url):
        calls.append(url)
        return SimpleNamespace(content=data)
    monkeypatch.setattr(sources,'request',fetch)
    result=list(sources.collect({'cs.CV':'','cs.RO':''}))
    assert calls==['https://rss.arxiv.org/rss/cs.CV+cs.RO']
    assert all(r[1][0]['arxiv_id']=='2608.01234' for r in result)


def test_pdfium_renders_bounded_pages_and_cover(tmp_path,monkeypatch):
    path=tmp_path/'paper.pdf'
    pdf=canvas.Canvas(str(path))
    for page in range(3):
        pdf.drawString(45,730,f'This is a test page for electronic documents. Page {page}')
        pdf.showPage()
    pdf.save()
    monkeypatch.setattr(reading_shelf,'pdf_path',lambda *_:path)
    result=native_media.render_pdf_pages('x','p',page=2,num_pages=4,max_edge=760)
    assert result['total_pages']==3
    assert [p['page'] for p in result['pages']]==[2,3]
    for item in result['pages']:
        image=Image.open(BytesIO(base64.b64decode(item['base64'])))
        assert 750<=max(image.size)<=760
    assert media.picture(path).startswith(b'\xff\xd8')
    with pytest.raises(reading_shelf.ReadingShelfError):
        native_media.render_pdf_pages('x','p',page=4)


def test_one_time_history_migration(tmp_path,monkeypatch):
    import sqlite3
    from litora import library as lib,server
    history=tmp_path/'import.db'
    monkeypatch.setattr(lib,'INDEX',tmp_path/'new.db')
    monkeypatch.setattr(lib,'DATA',tmp_path)
    monkeypatch.setattr(lib,'LEGACY',history)
    with sqlite3.connect(history) as old:
        old.execute('create table wiki_nodes(user_id,node_id,title,node_type,body,updated_at)')
        old.execute("insert into wiki_nodes values('alice','a','A','paper','body','2025-01-01')")
    old.close()
    lib.init()
    history.unlink()
    lib.init()
    with lib.db() as c:
        assert server.graph(c,'alice')['nodes'][0]['id']=='a'
        assert not server.graph(c,'bob')['nodes']
