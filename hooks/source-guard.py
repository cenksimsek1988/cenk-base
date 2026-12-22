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
parse that names a source folder is denied too.
Not seen: a script file that writes into a source folder it does not name on the command line, a path built from a
variable this hook does not have, a program other than those listed that writes.

Reads the hook's JSON on stdin; prints a deny decision, or nothing. Exits 0 always: on any error of its own it
prints nothing and lets the call through (fail open), so a broken guard never stops a session.

    echo '{"tool_name": "Write", "tool_input": {"file_path": "..."}, "cwd": "..."}' | python -I source-guard.py
"""
import json
import os
import re
import shlex
import sys

WRITE_TOOLS = {"Edit": "file_path", "Write": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
DEST_LAST = {"cp", "mv", "install", "rsync", "scp", "ln"}
ALL_ARGS = {"rm", "rmdir", "touch", "mkdir", "chmod", "chown", "chgrp", "truncate", "shred", "unlink", "tee"}
IN_PLACE = {"sed", "perl"}
GIT_WRITES = {"add", "am", "apply", "checkout", "cherry-pick", "clean", "commit", "fetch", "gc", "init", "merge",
              "mv", "pull", "rebase", "reset", "restore", "revert", "rm", "stash", "switch", "tag", "update-index",
              "worktree", "branch", "config", "notes", "submodule", "filter-branch", "prune", "repack", "replace"}
INLINE = {"python", "python3", "py", "node", "perl", "ruby", "sh", "bash", "zsh", "dash", "pwsh", "powershell",
          "php", "deno", "bun"}
INLINE_FLAGS = {"-c", "-e", "-E", "--eval", "-Command", "-command", "-r"}
WRAPPERS = {"sudo", "env", "nohup", "time", "command", "builtin", "exec", "nice", "timeout", "xargs", "stdbuf"}
PS_WRITES = re.compile(r"(?i)\b(set-content|add-content|out-file|new-item|remove-item|copy-item|move-item|"
                       r"rename-item|clear-content|set-itemproperty|writealltext|writeallbytes|appendalltext|"
                       r"\bsc\b|\bac\b|\bni\b|\bri\b|\bdel\b|\berase\b|\bcopy\b|\bmove\b|\bren\b|git\s)|>")
OPERATORS = {";", "&&", "||", "|", "&", "\n", "(", ")", "|&", ";;"}
REDIRECTS = re.compile(r"^(?:\d*|&)(>>?|>\|)$")


def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def norm(path, base=None):
    """An absolute, normalised path for comparison: Git Bash's /c/... as C:/... on Windows, case folded there."""
    path = os.path.expanduser(os.path.expandvars(path))
    if os.name == "nt":
        m = re.match(r"^/([A-Za-z])(/|$)(.*)", path.replace("\\", "/"))
        if m:
            path = f"{m.group(1)}:/{m.group(3)}"
    if base and not os.path.isabs(path):
        path = os.path.join(base, path)
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def inside(path, root):
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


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


def hit(path, roots, cwd):
    if not path or "$" in path or "`" in path:
        return None
    full = norm(path, cwd)
    return next((r for r in roots if inside(full, r)), None)


def split(command):
    """Simple commands as token lists, operators dropped. Raises ValueError on a command shlex cannot read."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()<>")
    lexer.whitespace_split = True
    lexer.commenters = ""
    words, current = [], []
    for token in lexer:
        if token in OPERATORS or token == "\n":
            if current:
                words.append(current)
            current = []
        else:
            current.append(token)
    if current:
        words.append(current)
    return words


def _program(tokens):
    i = 0
    while i < len(tokens):
        word = os.path.basename(tokens[i]).lower()
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[i]):
            i += 1
            continue
        if word.endswith(".exe"):
            word = word[:-4]
        if word in WRAPPERS:
            i += 1
            while i < len(tokens) and tokens[i].startswith("-"):
                i += 1
            if word == "timeout" and i < len(tokens):
                i += 1
            continue
        return word, tokens[i + 1:]
    return "", []


def bash_target(command, roots, cwd):
    """The first source root a Bash command writes into, or None."""
    lowered = os.path.normcase(command.replace("\\", "/"))
    try:
        commands = split(command)
    except ValueError:
        named = any(r.replace("\\", "/") in lowered for r in roots)
        return roots[0] if named and roots else None
    here = cwd
    for tokens in commands:
        # Redirections: the word after > or >>.
        rest = []
        i = 0
        while i < len(tokens):
            token = tokens[i]
            if token in (">", ">>", ">|") or REDIRECTS.match(token):
                if i + 1 < len(tokens):
                    root = hit(tokens[i + 1], roots, here)
                    if root:
                        return root
                i += 2
                continue
            if token == "<":
                i += 2
                continue
            rest.append(token)
            i += 1
        program, args = _program(rest)
        if not program:
            continue
        if program in ("cd", "pushd"):
            target = next((a for a in args if not a.startswith("-")), "~")
            if "$" not in target:
                here = norm(target, here)
            continue
        plain = [a for a in args if not a.startswith("-")]
        targets = []
        if program in DEST_LAST and plain:
            targets = [plain[-1]]
            if program == "mv":
                targets = plain
        elif program in ALL_ARGS:
            targets = plain
        elif program in IN_PLACE and any(a == "-i" or a.startswith("-i") or a.startswith("--in-place")
                                         or (program == "perl" and "i" in a.lstrip("-") and a.startswith("-"))
                                         for a in args):
            targets = plain or [here]
        elif program == "dd":
            targets = [a[3:] for a in args if a.startswith("of=")]
        elif program in ("curl", "wget"):
            for flag in ("-o", "-O", "--output", "--output-document"):
                if flag in args and args.index(flag) + 1 < len(args):
                    targets.append(args[args.index(flag) + 1])
        elif program in ("tar", "unzip"):
            for flag in ("-C", "-d", "--directory"):
                if flag in args and args.index(flag) + 1 < len(args):
                    targets.append(args[args.index(flag) + 1])
            if program == "unzip" and not targets:
                targets = [here]
        elif program == "patch":
            targets = plain + [here]
        elif program == "find" and any(a in ("-delete", "-exec", "-execdir", "-ok", "-fprint") for a in args):
            targets = [a for a in args[:1] if not a.startswith("-")] or [here]
        elif program == "git":
            repo, sub, j = here, None, 0
            while j < len(args):
                if args[j] == "-C" and j + 1 < len(args):
                    repo, j = norm(args[j + 1], repo), j + 2
                    continue
                if args[j] in ("-c", "--git-dir", "--work-tree") and j + 1 < len(args):
                    if args[j] in ("--git-dir", "--work-tree"):
                        repo = norm(args[j + 1], repo)
                    j += 2
                    continue
                if not args[j].startswith("-"):
                    sub = args[j]
                    break
                j += 1
            if sub in GIT_WRITES:
                targets = [repo]
        elif program in INLINE:
            code = " ".join(args[k + 1] for k, a in enumerate(args) if a in INLINE_FLAGS and k + 1 < len(args))
            if program in ("pwsh", "powershell") and not code:
                code = " ".join(args)
            if code:
                text = os.path.normcase(code.replace("\\", "/"))
                if any(r.replace("\\", "/") in text for r in roots):
                    return next(r for r in roots if r.replace("\\", "/") in text)
                if any(inside(here, r) for r in roots) and re.search(r"(?i)open\(|write|unlink|remove|rmtree|>|"
                                                                     r"rename|copy|move|mkdir|touch|rm ", code):
                    return next(r for r in roots if inside(here, r))
        elif program == "eval":
            text = os.path.normcase(" ".join(args).replace("\\", "/"))
            named = next((r for r in roots if r.replace("\\", "/") in text), None)
            if named:
                return named
        for target in targets:
            root = hit(target, roots, here)
            if root:
                return root
    return None


def powershell_target(command, roots, cwd):
    text = os.path.normcase(command.replace("\\", "/"))
    named = next((r for r in roots if r.replace("\\", "/") in text), None)
    if named is None and any(inside(cwd, r) for r in roots):
        named = next(r for r in roots if inside(cwd, r))
    if named and PS_WRITES.search(command):
        return named
    return None


def decide(event):
    tool = event.get("tool_name", "")
    data = event.get("tool_input") or {}
    cwd = norm(event.get("cwd") or os.getcwd())
    project = norm(os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd())
    roots = guarded(source_roots(), project)
    if not roots:
        return None
    root = None
    if tool in WRITE_TOOLS:
        root = hit(str(data.get(WRITE_TOOLS[tool]) or ""), roots, cwd)
    elif tool == "Bash":
        root = bash_target(str(data.get("command") or ""), roots, cwd)
    elif tool == "PowerShell":
        root = powershell_target(str(data.get("command") or ""), roots, cwd)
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
