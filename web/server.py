#!/usr/bin/env python3
"""Local control panel for the N0X Sentinel C executable."""
import argparse
import json
import sqlite3
import subprocess
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BINARY = ROOT.parent / 'sentinel'


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def invoke(*args):
    proc = subprocess.run([str(BINARY), *map(str, args)], capture_output=True, timeout=30)
    if proc.returncode not in ((0, 1) if args[0] == 'scan' else (0,)):
        raise ValueError(proc.stderr.decode('utf-8', 'replace').strip()[:500] or 'C scanner failed')
    return proc.stdout


class Monitor:
    def __init__(self, directory=None, baseline=None, interval=2, db=':memory:'):
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.db_path = None if db == ':memory:' else Path(db).resolve()
        if self.db_path:
            self.db_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.db_path or ':memory:'), check_same_thread=False)
        self.db.executescript('''CREATE TABLE IF NOT EXISTS scans(id INTEGER PRIMARY KEY, target TEXT, report TEXT);
            CREATE TABLE IF NOT EXISTS incidents(id INTEGER PRIMARY KEY, target TEXT, timestamp TEXT, status TEXT, path TEXT, action TEXT);
            CREATE INDEX IF NOT EXISTS scans_target ON scans(target,id);
            CREATE INDEX IF NOT EXISTS incidents_target ON incidents(target,id);''')
        self.directory = self.baseline = self.target = None
        self.interval = interval
        self.report = self.error = self.checked = None
        self.running = False
        self.previous = set()
        if directory is not None:
            self.configure(directory, baseline, interval, False)

    def configure(self, directory, baseline, interval, create):
        with self.lock:
            if self.running:
                raise ValueError('Stop monitoring before changing the configuration.')
            if not isinstance(interval, int) or isinstance(interval, bool) or not 1 <= interval <= 300:
                raise ValueError('Interval must be 1–300 seconds.')
            if not isinstance(directory, (str, Path)) or not isinstance(baseline, (str, Path)) or not directory or not baseline:
                raise ValueError('Directory and baseline are required.')
            root, ref = Path(directory).expanduser().resolve(), Path(baseline).expanduser().resolve()
            if not root.is_dir() or root == Path('/'):
                raise ValueError('Choose an existing, non-root directory.')
            if ref.is_relative_to(root) or not ref.parent.is_dir():
                raise ValueError('Baseline must be outside the monitored directory; its parent must exist.')
            if self.db_path and (self.db_path.is_relative_to(root) or ref == self.db_path):
                raise ValueError('History database must be separate and outside the monitored directory.')
            if create:
                if ref.exists():
                    raise ValueError('Baseline already exists; it will never be overwritten.')
                invoke('init', root, ref)
            if not ref.is_file():
                raise ValueError('Existing baseline required, or select creation.')
            # Validate the baseline and root using the actual C engine before activation.
            report = self.read_report(root, ref)
            self.directory, self.baseline, self.interval = root, ref, interval
            # A newly created baseline has its own identity, even when a path is reused.
            st = ref.stat()
            self.target = json.dumps([str(root), str(ref), st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size])
            old = self.db.execute('SELECT report FROM scans WHERE target=? ORDER BY id DESC LIMIT 1', (self.target,)).fetchone()
            self.previous = self.event_set(json.loads(old[0])) if old else set()
            self.report = self.error = self.checked = None
            self.record(report)
            self.running = True
            self.wake.set()

    @staticmethod
    def read_report(root, ref):
        report = json.loads(invoke('scan', root, ref, '--json'))
        for event in report['events']:
            # Keep the byte-preserving original path for identity and distinguish invalid UTF-8.
            event['path'] = event['path'].encode('latin-1').decode('utf-8', 'surrogateescape')
        return report

    @staticmethod
    def event_set(report):
        return {(e['status'], e['path']) for e in report['events']}

    def record(self, report):
        current = self.event_set(report)
        with self.db:
            for action, events in [('OPENED', current - self.previous), ('RESOLVED', self.previous - current)]:
                for status, path in sorted(events):
                    # JSON quoting also preserves non-UTF-8 filenames in SQLite.
                    self.db.execute('INSERT INTO incidents(target,timestamp,status,path,action) VALUES(?,?,?,?,?)',
                                    (self.target, report['timestamp'], status, json.dumps(path), action))
            self.db.execute('INSERT INTO scans(target,report) VALUES(?,?)', (self.target, json.dumps(report)))
            for table, limit in [('scans', 500), ('incidents', 1000)]:
                self.db.execute(f'DELETE FROM {table} WHERE target=? AND id NOT IN (SELECT id FROM {table} WHERE target=? ORDER BY id DESC LIMIT ?)', (self.target, self.target, limit))
        self.previous, self.report, self.error, self.checked = current, report, None, utc_now()

    def scan(self):
        with self.lock:
            if not self.running:
                return
            try:
                self.record(self.read_report(self.directory, self.baseline))
            except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
                self.error, self.checked = str(exc)[:500], utc_now()

    def pause(self):
        with self.lock:
            self.running = False
            self.wake.set()

    def resume(self):
        with self.lock:
            if not self.target:
                raise ValueError('Configure monitoring first.')
            self.running = True
            self.wake.set()

    def run(self):
        while not self.stop.is_set():
            self.wake.clear()
            self.scan()
            self.wake.wait(self.interval if self.running else 1)

    def state(self):
        with self.lock:
            reports = [json.loads(row[0]) for row in self.db.execute('SELECT report FROM scans WHERE target=? ORDER BY id DESC LIMIT 30', (self.target,))]
            history = [{'timestamp': r['timestamp'], **r['summary'], 'scan_seconds': r['scan_seconds']} for r in reversed(reports)]
            incidents = [{'timestamp': t, 'status': s, 'path': json.loads(p), 'action': a} for t,s,p,a in self.db.execute('SELECT timestamp,status,path,action FROM incidents WHERE target=? ORDER BY id DESC LIMIT 100', (self.target,))]
            return {'report': self.report, 'history': history, 'incidents': incidents,
                    'error': self.error, 'checked': self.checked, 'interval': self.interval,
                    'running': self.running, 'directory': str(self.directory or ''), 'baseline': str(self.baseline or '')}


def handler_for(monitor):
    class Handler(BaseHTTPRequestHandler):
        def host_ok(self):
            return self.headers.get('Host', '') in (f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}')

        def reply(self, data, status=200, content_type='application/json; charset=utf-8'):
            if not isinstance(data, bytes):
                data = json.dumps(data, ensure_ascii=True).encode()
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if not self.host_ok():
                self.send_error(403)
                return
            files = {'/': ('index.html', 'text/html; charset=utf-8'), '/style.css': ('style.css', 'text/css; charset=utf-8'), '/app.js': ('app.js', 'text/javascript; charset=utf-8')}
            if self.path == '/api/status':
                self.reply(monitor.state())
            elif self.path in files:
                name, mime = files[self.path]
                self.reply((ROOT / name).read_bytes(), content_type=mime)
            else:
                self.send_error(404)

        def do_POST(self):
            # Same-origin browser requests only; no CORS, no arbitrary Host, no form POST.
            if not self.host_ok() or self.headers.get('Origin') != 'http://' + self.headers.get('Host', '') or self.headers.get('X-Sentinel-Control') != '1' or self.headers.get('Content-Type') != 'application/json':
                self.reply({'error': 'Local same-origin control required.'}, 403)
                return
            try:
                n = int(self.headers.get('Content-Length', '0'))
                if not 0 < n <= 8192:
                    raise ValueError('Invalid request length.')
                self.connection.settimeout(5)
                data = json.loads(self.rfile.read(n))
                if not isinstance(data, dict):
                    raise ValueError('Expected JSON object.')
                if self.path == '/api/configure':
                    if not isinstance(data.get('create', False), bool):
                        raise ValueError('Invalid create option.')
                    monitor.configure(data.get('directory'), data.get('baseline'), data.get('interval'), data.get('create', False))
                elif self.path == '/api/stop':
                    monitor.pause()
                elif self.path == '/api/start':
                    monitor.resume()
                else:
                    self.send_error(404)
                    return
                self.reply(monitor.state())
            except (OSError, ValueError, TypeError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
                self.reply({'error': str(exc)[:500]}, 400)

        def log_message(self, fmt, *args):
            pass
    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', nargs='?', type=Path)
    parser.add_argument('baseline', nargs='?', type=Path)
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--interval', type=int, default=2)
    parser.add_argument('--db', type=Path, default=Path.home()/'.local/state/n0x-sentinel/history.sqlite3')
    args = parser.parse_args()
    if not 1 <= args.interval <= 300 or not 1 <= args.port <= 65535 or bool(args.directory) != bool(args.baseline):
        parser.error('Supply both paths or neither; interval 1–300; port 1–65535.')
    if not BINARY.is_file():
        parser.error('Compile the C executable with make first.')
    try:
        monitor = Monitor(args.directory, args.baseline, args.interval, args.db)
        server = ThreadingHTTPServer(('127.0.0.1', args.port), handler_for(monitor))
    except (OSError, ValueError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))
    worker = threading.Thread(target=monitor.run, daemon=True)
    worker.start()
    print(f'N0X Sentinel dashboard: http://localhost:{args.port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        monitor.stop.set()
        monitor.wake.set()
        server.server_close()
        worker.join(timeout=31)
        with monitor.lock:
            monitor.db.close()


if __name__ == '__main__':
    main()
