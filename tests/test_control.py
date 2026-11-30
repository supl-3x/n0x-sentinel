"""Exercise the local control API, incident transitions and SQLite restart."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'web'))
from server import Monitor, handler_for, ThreadingHTTPServer

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)/'files'
    root.mkdir()
    ref = Path(tmp)/'baseline'
    db = Path(tmp)/'history.db'
    (root/'a').write_text('original')
    m = Monitor(db=db)
    srv = ThreadingHTTPServer(('127.0.0.1', 0), handler_for(m))
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    w = threading.Thread(target=m.run, daemon=True)
    t.start(); w.start()
    base = f'http://127.0.0.1:{srv.server_port}'
    def request(path, data=None, expected=200, origin=base):
        headers = {'Origin':origin,'Content-Type':'application/json','X-Sentinel-Control':'1'}
        req = Request(base+'/api/'+path, data=json.dumps(data).encode() if data is not None else None, headers=headers)
        try:
            with urlopen(req, timeout=5) as res:
                assert res.status == expected
                return json.load(res)
        except HTTPError as exc:
            assert exc.code == expected, exc
            return json.load(exc)
    def wait(pred):
        end = time.monotonic()+7
        while time.monotonic()<end:
            s=request('status')
            if pred(s): return s
            time.sleep(.1)
        raise AssertionError(s)
    config = dict(directory=str(root), baseline=str(ref), interval=1, create=True)
    try:
        assert not request('status')['running']
        request('configure',config,403,origin='http://other.invalid')
        request('configure',{**config,'baseline':str(root/'ref')},400)
        assert request('configure',config)['running']
        original=ref.read_bytes()
        (root/'a').write_text('changed')
        s=wait(lambda s: s['report']['summary']['anomalies']==1)
        assert len(s['incidents'])==1 and s['incidents'][0]['action']=='OPENED'
        time.sleep(2.2)
        assert len(request('status')['incidents'])==1
        assert not request('stop',{})['running']
        (root/'a').write_text('original')
        time.sleep(1.2)
        assert request('status')['report']['summary']['anomalies']==1
        request('configure',config,400)
        assert ref.read_bytes()==original
        request('start',{})
        s=wait(lambda s: s['report']['summary']['anomalies']==0)
        assert [i['action'] for i in s['incidents']]==['RESOLVED','OPENED']
    finally:
        m.stop.set();m.wake.set();srv.shutdown();srv.server_close();w.join(timeout=3);m.db.close()
    restored=Monitor(root,ref,1,db)
    assert len(restored.state()['incidents'])==2
    assert len(restored.state()['history'])>=2
    restored.db.close()
    print('Control API and persistent history tests passed.')
