#!/bin/sh
# PreToolUse: starts hooks/source-guard.py with the first Python 3 that really starts (Windows has a python3 stub
# that only opens the Store). No Python: it lets the call through and prints nothing (fail open), as the guard does
# on its own errors. Reads the hook's JSON on stdin and passes it on.
here=$(cd "$(dirname "$0")" && pwd)
for p in python3 python py; do
	if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 8))' >/dev/null 2>&1; then
		exec "$p" -I -B "$here/source-guard.py"
	fi
done
cat >/dev/null
exit 0
