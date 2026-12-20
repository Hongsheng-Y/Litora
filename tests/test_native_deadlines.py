from datetime import datetime,timezone
from litora import native_deadlines as cal
import pytest


def test_offsets_and_unconfirmed_dates():
    assert cal._deadline('2027-01-01 23:59:59','AoE').utcoffset().total_seconds()==-43200
    assert cal._deadline('2027-06-01 23:59:59','PT').utcoffset().total_seconds()==-25200
    assert cal._deadline('TBD','UTC') is None
    assert cal._deadline('2027-06-01 23:59:59','UNKNOWN') is None


def test_upcoming_dedup_and_link_safety():
    item={'deadline':'2027-01-03 00:00:00','abstract_deadline':'2026-01-01 00:00:00',
          'decision_deadline':'2027-02-12 00:00:00','rebuttal_deadline':'TBD'}
    records=[dict(title='Test',confs=[dict(year=2027,timezone='UTC+8',link='file:///tmp',
                                           timeline=[item,item])])]
    events=cal._events(records,datetime(2026,12,1,tzinfo=timezone.utc))
    assert [r['kind'] for r in events]==['full','notification']
    assert events[0]['deadline_utc'].startswith('2027-01-02T16:00')
    assert not events[0]['official_url']
    assert not cal._events(records,datetime(2028,1,1,tzinfo=timezone.utc))


@pytest.mark.parametrize('bad',[[],{},[dict(title='T',confs=[])]])
def test_reject_unusable_sources(bad):
    with pytest.raises(ValueError):cal._events(bad,datetime.now(timezone.utc))

def test_calendar_waits_for_completion_without_poll_delay(tmp_path,monkeypatch):
    import threading
    from litora import conferences as sync, library as lib
    monkeypatch.setattr(lib,'INDEX',tmp_path/'test.db')
    monkeypatch.setattr(sync,'_failed_at',0)
    with lib.db() as c:c.execute('create table state(k text primary key,v text)')
    gate=threading.Event()
    calls=[]
    def fetch(**kw):
        calls.append(1)
        gate.wait(2)
        return dict(events=[dict(name='Demo',deadline_utc='2099-01-01T00:00:00Z')],
                    fetched_at=datetime.now(timezone.utc).isoformat())
    monkeypatch.setattr(sync.source,'list_deadlines',fetch)
    try:
        assert sync.view()['pending']
        assert sync.view(force=True)['pending']
    finally:gate.set()
    ready=sync.view(wait=True)
    assert not ready['pending'] and ready['events'][0]['name']=='Demo'
    assert sync.view()['events'] and len(calls)==1
    def offline(**kw):raise OSError()
    monkeypatch.setattr(sync.source,'list_deadlines',offline)
    assert sync.view(force=True)['events']
    stale=sync.view(wait=True)
    assert stale['failed'] and stale['events'] and not stale['pending']
