#!/bin/sh
# Tests hooks/set-base.sh in a throwaway folder: it appends CENK_BASE to CLAUDE_ENV_FILE, quotes the path, prints
# nothing, and does nothing without CLAUDE_ENV_FILE. Not part of the plugin.
#
#   sh tests/test-hook.sh
set -eu

T=$(cd "$(dirname "$0")" && pwd)
HOOK=$T/../hooks/set-base.sh
W=$(mktemp -d "${TMPDIR:-/tmp}/test-hook.XXXXXX")
trap 'rm -rf "$W"' EXIT
fail=0
check() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: got [$2], want [$3]"; fail=1; fi; }

mkdir -p "$W/plug in's"
out=$(CLAUDE_ENV_FILE="$W/env" CLAUDE_PLUGIN_ROOT="$W/plug in's" sh "$HOOK" </dev/null)
check "prints nothing" "$out" ""
got=$(env -i PATH="$PATH" sh -c ". '$W/env'; printf '%s' \"\$CENK_BASE\"")
check "exports the root with a space and a quote" "$got" "$W/plug in's"

printf 'export OTHER=1\n' >"$W/env2"
env -u GIT_PAGER -u GIT_EDITOR -u GIT_TERMINAL_PROMPT CLAUDE_ENV_FILE="$W/env2" CLAUDE_PLUGIN_ROOT='C:\Plugins\cenk-base' \
	sh "$HOOK" </dev/null
check "appends, forward slashes, git never waits" "$(cat "$W/env2")" "export OTHER=1
export CENK_BASE='C:/Plugins/cenk-base'
export GIT_PAGER=cat
export GIT_EDITOR=true
export GIT_TERMINAL_PROMPT=0"

# 0.7.1: a value of the person's own is kept: the hook adds no line for it.
GIT_EDITOR=vim env -u GIT_PAGER -u GIT_TERMINAL_PROMPT CLAUDE_ENV_FILE="$W/env3" CLAUDE_PLUGIN_ROOT="$W" sh "$HOOK" </dev/null
check "the person's own GIT_EDITOR is kept" "$(grep -c GIT_EDITOR "$W/env3")" "0"
check "the other git lines are there" "$(grep -c '^export GIT_' "$W/env3")" "2"

# 0.7.1: with those lines, a git command that would wait on a pager or an editor ends at once (bounded: 20 s).
if command -v git >/dev/null 2>&1 && command -v timeout >/dev/null 2>&1; then
	R="$W/repo"
	git init -q "$R" && git -C "$R" -c user.name=t -c user.email=t@example.invalid commit -q --allow-empty -m one
	status=0
	(. "$W/env2"; cd "$R" && GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.invalid GIT_COMMITTER_NAME=t \
		GIT_COMMITTER_EMAIL=t@example.invalid timeout 20 git commit -q --allow-empty </dev/null >/dev/null 2>&1) || status=$?
	case $status in 124) ended=waited ;; 0) ended=committed ;; *) ended=refused ;; esac
	check "a commit without -m ends at once, refused" "$ended" "refused"
	status=0
	(. "$W/env2"; timeout 20 git -C "$R" log </dev/null >/dev/null 2>&1) || status=$?
	check "git log ends at once" "$status" "0"
fi

status=0
env -u CLAUDE_ENV_FILE CLAUDE_PLUGIN_ROOT="$W" sh "$HOOK" </dev/null || status=$?
check "no env file: exit 0" "$status" "0"

status=0
out=$(CLAUDE_ENV_FILE="$W/missing/dir/env" CLAUDE_PLUGIN_ROOT="$W" sh "$HOOK" </dev/null 2>/dev/null) || status=$?
check "unwritable env file: exit 0" "$status" "0"
case $out in *'"additionalContext": "cenk-base: CENK_BASE could not be set'*) warned=yes ;; *) warned=no ;; esac
check "unwritable env file: one warning for the session" "$warned" "yes"

[ "$fail" = 0 ] && echo "test-hook: all passed" || { echo "test-hook: FAILED"; exit 1; }
