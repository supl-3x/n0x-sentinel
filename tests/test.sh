#!/bin/sh
set -eu
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT HUP INT TERM
mkdir -p "$T/data/sub"
printf hello > "$T/data/keep"
printf original > "$T/data/sub/modify"
printf delete > "$T/data/delete"
printf special > "$T/data/file with spaces"
ln -s /etc/passwd "$T/data/link"
./sentinel init "$T/data" "$T/ref" | grep '4 files'
./sentinel scan "$T/data" "$T/ref" | grep 'Unchanged: 4'
if ./sentinel init "$T/data" "$T/ref"; then exit 1; fi
printf change > "$T/data/sub/modify"
rm "$T/data/delete"
printf new > "$T/data/new"
rc=0
./sentinel scan "$T/data" "$T/ref" > "$T/result" || rc=$?
[ "$rc" -eq 1 ]
grep 'MODIFIED.*sub/modify' "$T/result"
grep 'DELETED.*delete' "$T/result"
grep 'NEW.*new' "$T/result"
grep 'Unchanged: 2 | Modified: 1 | New: 1 | Deleted: 1' "$T/result"
printf invalid > "$T/bad"
rc=0
./sentinel scan "$T/data" "$T/bad" || rc=$?
[ "$rc" -eq 2 ]
rc=0
./sentinel init "$T/data" "$T/data/ref" || rc=$?
[ "$rc" -eq 2 ]
mkdir "$T/empty"
./sentinel init "$T/empty" "$T/empty.ref"
./sentinel scan "$T/empty" "$T/empty.ref"
./sentinel --help | grep -- '--json'
./sentinel --version | grep '1.1.0'
printf 'odd' > "$T/data/file with \"quotes\""
rc=0
./sentinel scan "$T/data" "$T/ref" --json > "$T/report.json" || rc=$?
[ "$rc" -eq 1 ]
if command -v python3 >/dev/null 2>&1; then
    python3 - "$T/report.json" <<'PYJSON'
import json, sys
with open(sys.argv[1]) as f:
    report = json.load(f)
assert report['summary'] == dict(unchanged=2, modified=1, new=2, deleted=1, anomalies=4)
assert any(e['path'] == 'file with "quotes"' for e in report['events'])
assert report['scan_seconds'] >= 0
PYJSON
else
    grep '"anomalies":4' "$T/report.json"
fi

sh scripts/demo.sh --json > "$T/demo.json"
if command -v python3 >/dev/null 2>&1; then
    python3 - "$T/demo.json" <<'PYDEMO'
import json
import sys
with open(sys.argv[1]) as f:
    report = json.load(f)
assert report['summary'] == dict(unchanged=1, modified=1, new=1, deleted=1, anomalies=3)
assert {event['path'] for event in report['events']} == {
    'new.txt', 'old.txt', 'sub/config.txt'
}
PYDEMO
else
    grep '"anomalies":3' "$T/demo.json"
fi
sh scripts/demo.sh > "$T/demo.txt"
grep 'MODIFIED.*sub/config.txt' "$T/demo.txt"
grep 'DELETED.*old.txt' "$T/demo.txt"
grep 'NEW.*new.txt' "$T/demo.txt"

echo 'All tests passed.'
