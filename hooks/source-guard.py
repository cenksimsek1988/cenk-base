"""PreToolUse: no session writes into a plugin's source unless it was opened in that plugin's own repository (0.6.0).

A plugin's source is every folder Claude Code loads a plugin from: each installed plugin's installPath
(plugins/installed_plugins.json), each marketplace's folder (plugins/known_marketplaces.json: a local folder
marketplace is the plugin's repository, loaded in place), and Claude Code's own plugins folder (cache and
marketplaces). A session whose project folder lies inside one of those folders is that repository's development
session and may write there; every other session gets a deny for a write into any of them. Reading stays free.

Writes it sees: Edit, Write, MultiEdit and NotebookEdit by their path; a Bash command's redirections, the targets of
the commands that write files (cp, mv, rm, touch, mkdir, tee, sed -i, git's writing subcommands, ...), a cd into a
source folder followed by such a command, and inline code (python -c, node -e, sh -c, eval) that names a source
folder; a PowerShell command that names a source folder and a cmdlet or .NET call that writes. A command it cannot
parse that names a source folder is denied too. The parsing is lib/writes.py, shared with the workbench's plan
gate (0.7.0).
Not seen: a script file that writes into a source folder it does not name on the command line, a path built from a
variable this hook does not have, a program other than those listed that writes.

Reads the hook's JSON on stdin; prints a deny decision, or nothing. Exits 0 always: on any error of its own it
prints nothing and lets the call through (fail open), so a broken guard never stops a session.

    echo '{"tool_name": "Write", "tool_input": {"file_path": "..."}, "cwd": "..."}' | python -I source-guard.py
"""
import importlib.util
import json
import os
import sys


def _load_writes():
    """lib/writes.py, the write detector this guard shares with the workbench's plan gate (cenk-base 0.7.0)."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib", "writes.py")
    spec = importlib.util.spec_from_file_location("cenk_base_writes", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


try:
    W = _load_writes()
except Exception:  # fail open: without its detector the guard lets every call through
    W = None
WRITE_TOOLS = W.WRITE_TOOLS if W else {}


def norm(path, base=None):
    return W.norm(path, base)


def inside(path, root):
    return W.inside(path, root)
GIT_WRITES = {"add", "am", "apply", "checkout", "cherry-pick", "clean", "commit", "fetch", "gc", "init", "merge",
              "mv", "pull", "rebase", "reset", "restore", "revert", "rm", "stash", "switch", "tag", "update-index",
              "worktree", "branch", "config", "notes", "submodule", "filter-branch", "prune", "repack", "replace"}


def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def _read(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def source_roots():
    """Every folder Claude Code loads a plugin from, normalised."""
    base = config_dir()
    roots = {norm(os.path.join(base, "plugins", "cache")), norm(os.path.join(base, "plugins", "marketplaces"))}
    installed = _read(os.path.join(base, "plugins", "installed_plugins.json")).get("plugins", {})
    if isinstance(installed, dict):
        for entries in installed.values():
            for entry in entries if isinstance(entries, list) else []:
                if isinstance(entry, dict) and isinstance(entry.get("installPath"), str) and entry["installPath"]:
                    roots.add(norm(entry["installPath"]))
    known = _read(os.path.join(base, "plugins", "known_marketplaces.json"))
    for entry in known.values() if isinstance(known, dict) else []:
        if not isinstance(entry, dict):
            continue
        for value in (entry.get("installLocation"), (entry.get("source") or {}).get("path")):
            if isinstance(value, str) and value:
                roots.add(norm(value))
    own = os.environ.get("CLAUDE_PLUGIN_ROOT")
    if own:
        roots.add(norm(own))
    return roots


def guarded(roots, project):
    """The roots this session may not write: all but the ones its project folder lies inside."""
    return sorted(r for r in roots if not (project and inside(project, r)))


def decide(event):
    if W is None:
        return None
    tool = event.get("tool_name", "")
    data = event.get("tool_input") or {}
    cwd = norm(event.get("cwd") or os.getcwd())
    project = norm(os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd())
    roots = guarded(source_roots(), project)
    if not roots:
        return None
    root = W.first_hit(W.writes(tool, data, cwd), roots, GIT_WRITES)
    if not root:
        return None
    reason = (f"cenk-base source guard: {root} is a plugin's source, and this session was not opened in that "
              f"plugin's repository. A session that uses a plugin never changes it: write the lesson where the "
              f"plugin says (for a cenk plugin, its lessons file), and its development session makes the change.")
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def main():
    try:
        event = json.load(sys.stdin)
        decision = decide(event) if isinstance(event, dict) else None
    except Exception:  # fail open: a broken guard never stops a session
        return 0
    if decision:
        sys.stdout.write(json.dumps(decision) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
