"""No-network regression: bounded refresh and reuse of already granted credentials."""
import contextlib,sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/data_acquisition'))
pytestmark=pytest.mark.skipif(sys.platform=='win32',reason='Shared server limiter requires Linux')

@pytest.mark.parametrize('failures',[1,3])
def test_refresh_is_bounded_and_valid_credentials_reused(monkeypatch,failures):
    import server_gee as g
    import stage1c_throttle as t
    import common
    monkeypatch.setattr(common,'request',common.request)
    from google.auth.exceptions import TransportError
    class FakeCredentials:
        valid=False
        calls=0
        def refresh(self,request):
            self.calls+=1
            if self.calls<=failures:raise TransportError('Connection reset')
            self.valid=True
    credential=FakeCredentials();initialized=[];events=[]
    monkeypatch.setattr(g,'_CREDENTIALS',None)
    monkeypatch.setattr(g,'Credentials',lambda *a,**k:credential)
    monkeypatch.setattr(g,'Request',lambda:None)
    monkeypatch.setattr(g.ee.oauth,'get_credentials_arguments',lambda:{'scopes':['previously_granted']})
    monkeypatch.setattr(g.ee.data,'_forest_measured_calls',True,raising=False)
    monkeypatch.setattr(g.ee,'Initialize',lambda **k:initialized.append(k['project']))
    monkeypatch.setattr(g.ee.data,'setDeadline',lambda n:None)
    monkeypatch.setattr(t,'slot',lambda name:contextlib.nullcontext())
    monkeypatch.setattr(t,'rate',lambda name:None)
    monkeypatch.setattr(t,'backoff',lambda attempt:None)
    monkeypatch.setattr(t,'event',lambda *a,**k:events.append(a))
    if failures==3:
        with pytest.raises(TransportError):g.initialize()
        assert credential.calls==3 and initialized==[]
    else:
        g.initialize();g.initialize()
        assert credential.calls==2 and initialized==['myproject-516718']*2
        assert len([e for e in events if e[1]=='credential_refresh'])==2
        assert len([e for e in events if e[1]=='discovery_initialize'])==2

def test_legacy_native_get_retries_transient_network_without_changing_payload(monkeypatch):
    import common,requests,server_gee as g,stage1c_throttle as t
    monkeypatch.setattr(common,'request',common.request)
    monkeypatch.setattr(common,'proxies',lambda url:None)
    monkeypatch.setattr(t,'slot',lambda name:contextlib.nullcontext())
    monkeypatch.setattr(t,'rate',lambda name:None)
    delays=[];events=[];calls=[]
    monkeypatch.setattr(t,'backoff',lambda *args:delays.append(args))
    monkeypatch.setattr(t,'event',lambda *args,**kwargs:events.append(args))
    class Response:
        status_code=200
        content=b'unit-test-native-payload'
        def raise_for_status(self):pass
    def get(*args,**kwargs):
        calls.append(args)
        if len(calls)==1:raise requests.ConnectionError('Connection reset')
        return Response()
    monkeypatch.setattr(common.HTTP_SESSION,'request',get)
    g.install_gee_http_transport()
    response=common.request('GET','https://earthengine.googleapis.com/unit-test')
    assert response.content==b'unit-test-native-payload' and len(calls)==2
    assert len(events)==2 and len(delays)==1
