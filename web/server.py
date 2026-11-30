#!/usr/bin/env python3
"""Local, read-only HTTP adapter for the N0X Sentinel C executable."""
import argparse
import json
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import threading

ROOT = Path(__file__).resolve().parent


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


class Monitor:
    def __init__(self, directory, baseline, interval):
        self.command = [str(ROOT.parent / 'sentinel'), 'scan', str(directory), str(baseline), '--json']
        self.interval = interval
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.history = deque(maxlen=30)
        self.report = None
        self.error = None
        self.checked = None

    def scan(self):
        try:
            proc = subprocess.run(self.command, capture_output=True, timeout=30, check=False)
            if proc.returncode not in (0, 1):
                raise ValueError(proc.stderr.decode('utf-8', 'replace').strip()[:500] or 'C scanner failed')
            report = json.loads(proc.stdout)
            # C encodes paths bytewise; restore UTF-8 for display when possible.
            for event in report['events']:
                event['path'] = event['path'].encode('latin-1').decode('utf-8', 'backslashreplace')
            summary = report['summary']
            point = {'timestamp': report['timestamp'], **summary, 'scan_seconds': report['scan_seconds']}
            with self.lock:
                self.report = report
                self.history.append(point)
                self.error = None
                self.checked = utc_now()
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
            with self.lock:
                self.error = str(exc)[:500]
                self.checked = utc_now()

    def run(self):
        while not self.stop.is_set():
            self.scan()
            self.stop.wait(self.interval)

    def state(self):
        with self.lock:
            return {'report': self.report, 'history': list(self.history), 'error': self.error,
                    'checked': self.checked, 'interval': self.interval}


def handler_for(monitor):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            files = {'/': ('index.html', 'text/html; charset=utf-8'),
                     '/style.css': ('style.css', 'text/css; charset=utf-8'),
                     '/app.js': ('app.js', 'text/javascript; charset=utf-8')}
            # Reject arbitrary Host headers (including DNS rebinding attempts).
            if self.headers.get('Host', '') not in (f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'):
                self.send_error(403)
                return
            if self.path == '/api/status':
                data = json.dumps(monitor.state(), ensure_ascii=True).encode()
                content_type = 'application/json; charset=utf-8'
            elif self.path in files:
                name, content_type = files[self.path]
                data = (ROOT / name).read_bytes()
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, fmt, *args):
            pass
    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--interval', type=int, default=2, help='seconds between completed scans (1–300)')
    args = parser.parse_args()
    if not 1 <= args.interval <= 300 or not 1 <= args.port <= 65535:
        parser.error('interval must be 1–300 and port 1–65535')
    if not args.directory.is_dir() or not args.baseline.is_file():
        parser.error('directory and existing baseline required; run sentinel init first')
    if not (ROOT.parent / 'sentinel').is_file():
        parser.error('compile the C executable with make first')
    monitor = Monitor(args.directory.resolve(), args.baseline.absolute(), args.interval)
    server = ThreadingHTTPServer(('127.0.0.1', args.port), handler_for(monitor))
    worker = threading.Thread(target=monitor.run, daemon=True)
    worker.start()
    print(f'N0X Sentinel dashboard: http://localhost:{args.port}', flush=True)
    print(f'Automatic SHA-256 scan every {args.interval}s after completion. Ctrl+C to stop.', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        monitor.stop.set()
        server.server_close()


if __name__ == '__main__':
    main()
