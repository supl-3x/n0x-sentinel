"""Integration test: real C executable -> HTTP API -> changes and error state."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'web'))
from server import Monitor, handler_for, ThreadingHTTPServer

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / 'files'
    root.mkdir()
    baseline = Path(tmp) / 'reference.baseline'
    for name in ('keep', 'modify', 'delete'):
        (root / name).write_text('original')
    subprocess.run(['./sentinel', 'init', str(root), str(baseline)], check=True)
    monitor = Monitor(root, baseline, 1)
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler_for(monitor))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    worker = threading.Thread(target=monitor.run, daemon=True)
    thread.start()
    worker.start()
    url = f'http://127.0.0.1:{server.server_port}'
    def fetch(path):
        with urlopen(url + path, timeout=3) as response:
            return response.read()
    def wait_for(predicate):
        end = time.monotonic() + 8
        while time.monotonic() < end:
            state = json.loads(fetch('/api/status'))
            if predicate(state):
                return state
            time.sleep(.15)
        raise AssertionError(state)
    try:
        assert b'SENTINEL' in fetch('/')
        assert b'refresh()' in fetch('/app.js')
        wait_for(lambda s: s['report'] and s['report']['summary']['anomalies'] == 0)
        (root / 'modify').write_text('changed')
        (root / 'delete').unlink()
        (root / 'new').write_text('added')
        state = wait_for(lambda s: s['report'] and s['report']['summary']['anomalies'] == 3)
        assert state['report']['summary'] == dict(unchanged=1, modified=1, new=1, deleted=1, anomalies=3)
        assert {e['status'] for e in state['report']['events']} == {'NEW', 'DELETED', 'MODIFIED'}
        assert len(state['history']) >= 2
        baseline.unlink()
        wait_for(lambda s: bool(s['error']))
        print('Web integration tests passed.')
    finally:
        monitor.stop.set()
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)
