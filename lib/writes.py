"""What a Claude Code tool call writes: the one write detector of the cenk plugins (cenk-base 0.7.0).

The source guard (hooks/source-guard.py) and the workbench's plan gate both ask this module, so a fix here reaches
both. It reads a PreToolUse event's tool name and input and answers which files, folders and git commands the call
writes, without running anything:

    w = writes("Bash", {"command": "cd sub && sed -i s/a/b/ x.py > log.txt"}, cwd="/repo")
    w.paths   -> ["/repo/sub/log.txt", "/repo/sub/x.py"]  (normalised)
    first_hit(w, ["/repo"])  -> "/repo"

Shell parsing follows the workbench guard's splitter (hooks/guard.js), with redirection targets kept: quotes, a
backslash that escapes only a quote, a space, a line end, ; ( or ) (so Windows paths keep theirs), comments, heredoc
bodies skipped (a body line that says rm is only text), `$( )` inside double quotes parsed as a command of its own, and
`( )` subshells, so a cd inside one ends with it. `sh -c` and `eval` text is parsed as shell too, to a depth of 4.

Seen: redirections (> >> >| &> &>> <> and >&file); cp, mv, install, rsync, scp, ln (the destination; mv both ends);
rm, rmdir, touch, mkdir, chmod, chown, chgrp, truncate, shred, unlink, tee (every argument); sed -i and perl -i;
dd of=; curl and wget -o; tar -C; unzip -d; patch; find with -delete, -fprint or an -exec of anything
but a program that only reads; every git command, with the folder it runs in; inline code (python -c, node -e, perl -e,
pwsh -Command ...) as opaque text; a PowerShell command as text.
Not seen: a script file that writes, a path built from a variable ($HOME/x, `pwd`/x), a program not listed.
"""
import os
import re
from collections import namedtuple

WRITE_TOOLS = {"Edit": "file_path", "Write": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
DEST_LAST = {"cp", "mv", "install", "rsync", "scp", "ln"}
ALL_ARGS = {"rm", "rmdir", "touch", "mkdir", "chmod", "chown", "chgrp", "truncate", "shred", "unlink", "tee"}
IN_PLACE = {"sed", "perl"}
# What find -exec may run on the files it finds without counting as a write; any other program there may change them.
READERS = {"basename", "cat", "cksum", "cmp", "cut", "diff", "dirname", "du", "echo", "egrep", "fgrep", "file", "grep", "head",
           "jq", "ls", "md5sum", "nl", "od", "printf", "readlink", "realpath", "rg", "sed", "sha1sum", "sha256sum", "stat", "tail",
           "test", "wc"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
INLINE = {"python", "python3", "py", "node", "perl", "ruby", "php", "deno", "bun", "pwsh", "powershell"}
INLINE_FLAGS = {"-c", "-e", "-E", "--eval", "-Command", "-command", "-r"}
WRAPPERS = {"sudo", "env", "nohup", "time", "command", "builtin", "exec", "nice", "timeout", "xargs", "stdbuf"}
KEYWORDS = {"if", "then", "else", "elif", "do", "while", "until", "!"}
WRITE_SHAPED = re.compile(r"(?i)open\(|write|unlink|remove|rmtree|>|rename|copy|move|mkdir|touch|rm ")
PS_WRITES = re.compile(r"(?i)\b(set-content|add-content|out-file|new-item|remove-item|copy-item|move-item|"
                       r"rename-item|clear-content|set-itemproperty|writealltext|writeallbytes|appendalltext|"
                       r"\bsc\b|\bac\b|\bni\b|\bri\b|\bdel\b|\berase\b|\bcopy\b|\bmove\b|\bren\b|git\s)|>")
MAX_DEPTH = 4

# A heredoc start after <<: an optional -, an optional backslash or quotes, and the delimiter (EOF, 'MSG', \EOF).
HEREDOC = re.compile(r"^-?\s*\\?(['\"]?)([^\s'\"<>|&;()`]+)\1")
REDIRECT = re.compile(r"^(&>>?|<<<|[<>]&|>>|>\||<>|[<>])")
WRITE_OPS = {">", ">>", ">|", "&>", "&>>", "<>"}

Command = namedtuple("Command", "words redirects")  # redirects: (operator, target) pairs
OPEN, CLOSE = "(", ")"  # subshell markers in Parsed.commands
Parsed = namedtuple("Parsed", "commands nested unbalanced")


class Writes:
    """What one call writes. paths: normalised paths; git: (folder, subcommand, arguments) per git command;
    opaque: (text, folder) for inline code; powershell: (text, folder); unparsed: (text, folder) for shell text
    the parser could not close (an open quote); dynamic: paths with a variable in them, not resolvable here."""

    def __init__(self):
        self.paths, self.git, self.opaque, self.powershell, self.unparsed, self.dynamic = [], [], [], [], [], []

    def __bool__(self):
        return any((self.paths, self.git, self.opaque, self.powershell, self.unparsed))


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


# --- shell text -----------------------------------------------------------------------------------------------

def _skip_heredoc_bodies(line, i, heredocs):
    """i is at the newline that ends the line where heredocs start; returns the index of the newline that ends the
    last delimiter line, or the end of the text."""
    while heredocs:
        delimiter, strip = heredocs.pop(0)
        while True:
            if i >= len(line) - 1:
                return len(line)
            end = line.find("\n", i + 1)
            stop = len(line) if end == -1 else end
            text = line[i + 1:stop].rstrip("\r")
            i = stop
            if (text.lstrip("\t") if strip else text) == delimiter:
                break
            if end == -1:
                return len(line)
    return i


def _matching_paren(line, open_):
    """The index of the ) that closes the ( at open_, skipping quotes and heredoc text; the end of the text if none."""
    heredocs, depth, quote, i = [], 0, None, open_
    while i < len(line):
        c = line[i]
        if quote:
            if c == quote:
                quote = None
            elif quote == '"' and c == "\\":
                i += 1
        elif c in "'\"":
            quote = c
        elif c == "\\":
            i += 1
        elif c == "<" and line[i + 1:i + 2] == "<" and line[i + 2:i + 3] != "<":
            m = HEREDOC.match(line[i + 2:])
            if m:
                heredocs.append((m.group(2), line[i + 2:i + 3] == "-"))
                i += 1 + len(m.group(0))
        elif c == "\n" and heredocs:
            i = _skip_heredoc_bodies(line, i, heredocs)
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return len(line)


def split_shell(line):
    """Splits bash text into simple commands (at unquoted ; & | newlines and brackets), each a Command of words and
    redirections. Comments and heredoc bodies are left out; `$( )` inside double quotes comes back in `nested`;
    `( )` subshells come back as OPEN and CLOSE markers. `unbalanced` is true when a quote is still open at the end."""
    commands, nested, heredocs = [], [], []
    state = {"words": [], "redirects": [], "word": "", "in_word": False, "target": None}

    def end_word():
        if state["in_word"]:
            if state["target"]:
                state["redirects"].append((state["target"], state["word"]))
                state["target"] = None
            else:
                state["words"].append(state["word"])
        state["word"], state["in_word"] = "", False

    def end_command():
        end_word()
        state["target"] = None
        if state["words"] or state["redirects"]:
            commands.append(Command(state["words"], state["redirects"]))
        state["words"], state["redirects"] = [], []

    quote, i = None, 0
    while i < len(line):
        c = line[i]
        nxt = line[i + 1:i + 2]
        if quote:
            if c == quote:
                quote = None
            elif quote == '"' and c == "$" and nxt == "(":
                close = _matching_paren(line, i + 1)
                nested.append(line[i + 2:close])
                state["word"] += line[i:close + 1]
                i = close
            elif quote == '"' and c == "\\" and nxt and nxt in '"$`\\\n':
                state["word"] += nxt
                i += 1
            else:
                state["word"] += c
            i += 1
            continue
        if c == "<" and nxt == "<" and line[i + 2:i + 3] != "<":
            m = HEREDOC.match(line[i + 2:])
            if m:
                end_word()
                heredocs.append((m.group(2), line[i + 2:i + 3] == "-"))
                i += 2 + len(m.group(0))
                continue
        if c == "\n" and heredocs:
            end_command()
            i = _skip_heredoc_bodies(line, i, heredocs) + 1
            continue
        if c == "#" and not state["in_word"]:
            nl = line.find("\n", i)
            i = len(line) if nl == -1 else nl
            continue
        if c in "'\"":
            quote, state["in_word"] = c, True
            i += 1
            continue
        if c == "$" and nxt == "{":
            close = line.find("}", i)
            stop = len(line) if close == -1 else close + 1
            state["word"] += line[i:stop]
            state["in_word"] = True
            i = stop
            continue
        if c == "\\" and nxt and nxt in "\"' \n;()":
            if nxt != "\n":
                state["word"] += nxt
                state["in_word"] = True
            i += 2
            continue
        if c in "<>" or (c == "&" and nxt == ">"):
            if state["in_word"] and re.fullmatch(r"\d+", state["word"]):
                state["word"], state["in_word"] = "", False
            else:
                end_word()
            op = REDIRECT.match(line[i:]).group(1)
            state["target"] = op
            i += len(op)
            continue
        if c in "{}" and (state["in_word"] or (c == "{" and not (line[i + 1:i + 2] or " ").isspace())):
            state["word"] += c
            state["in_word"] = True
            i += 1
            continue
        if c in "()":
            end_command()
            commands.append(OPEN if c == "(" else CLOSE)
            i += 1
            continue
        if c in ";&|\n\r{}`":
            end_command()
            i += 1
            continue
        if c.isspace():
            end_word()
            i += 1
            continue
        state["word"] += c
        state["in_word"] = True
        i += 1
    end_command()
    return Parsed(commands, nested, quote is not None)


def program(words):
    """The program a simple command runs and its arguments, past assignments, wrappers and shell keywords."""
    i = 0
    while i < len(words):
        word = os.path.basename(words[i].replace("\\", "/")).lower()
        word = re.sub(r"\.(exe|cmd|bat|ps1)$", "", word)
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[i]) or word in KEYWORDS:
            i += 1
            continue
        if word in WRAPPERS:
            i += 1
            while i < len(words) and words[i].startswith("-"):
                i += 1
            if word == "timeout" and i < len(words):
                i += 1
            continue
        return word, words[i + 1:]
    return "", []


def _add_path(out, path, here):
    if not path:
        return
    if "$" in path or "`" in path:
        out.dynamic.append(path)
    else:
        out.paths.append(norm(path, here))


def _flag_values(args, flags):
    return [args[k + 1] for k, a in enumerate(args) if a in flags and k + 1 < len(args)]


def _find_writes(args, here, out, depth):
    """find: the searched folders where it deletes or runs a program other than a reader, a file it prints into, and what
    the command after -exec writes elsewhere. `find src -name X.java -exec cat {} \\;` only reads."""
    args = args[next((k for k, a in enumerate(args) if a not in ("-H", "-L", "-P")), len(args)):]
    end = next((k for k, a in enumerate(args) if a[:1] in ("-", "(", "!")), len(args))
    folders = args[:end] or ["."]
    if "-delete" in args:
        for folder in folders:
            _add_path(out, folder, here)
    for target in _flag_values(args, {"-fprint", "-fprint0", "-fprintf", "-fls"}):
        _add_path(out, target, here)
    for k, a in enumerate(args):
        if a not in ("-exec", "-execdir", "-ok", "-okdir"):
            continue
        stop = next((j for j in range(k + 1, len(args)) if args[j] == ";" or args[j - 1:j + 1] == ["{}", "+"]), len(args))
        for folder in folders:
            prog, rest = program([w.replace("{}", folder) for w in args[k + 1:stop]])
            if prog not in READERS:
                _add_path(out, folder, here)
            _command_writes(prog, rest, here, out, depth + 1)


def _command_writes(prog, args, here, out, depth):
    """Adds what one simple command writes. Returns the folder the next command runs in (a cd changes it)."""
    plain = [a for a in args if not a.startswith("-")]
    if prog in ("cd", "pushd", "chdir"):
        target = next((a for a in args if not a.startswith("-")), "~")
        return here if "$" in target else norm(target, here)
    if prog in DEST_LAST and plain:
        for target in (plain if prog == "mv" else plain[-1:]):
            _add_path(out, target, here)
    elif prog in ALL_ARGS:
        for target in plain:
            _add_path(out, target, here)
    elif prog in IN_PLACE and any(a == "-i" or a.startswith("-i") or a.startswith("--in-place")
                                  or (prog == "perl" and a.startswith("-") and "i" in a.lstrip("-")) for a in args):
        for target in plain or [here]:
            _add_path(out, target, here)
        if prog == "perl":
            # perl -pi -e CODE file: the code is not a file.
            code = _flag_values(args, {"-e", "-E"})
            out.paths[:] = [p for p in out.paths if p not in {norm(c, here) for c in code}]
    elif prog == "dd":
        for a in args:
            if a.startswith("of="):
                _add_path(out, a[3:], here)
    elif prog in ("curl", "wget"):
        for target in _flag_values(args, {"-o", "-O", "--output", "--output-document"}):
            _add_path(out, target, here)
    elif prog in ("tar", "unzip"):
        targets = _flag_values(args, {"-C", "-d", "--directory"})
        for target in targets or ([here] if prog == "unzip" else []):
            _add_path(out, target, here)
    elif prog == "patch":
        for target in plain + [here]:
            _add_path(out, target, here)
    elif prog == "find":
        _find_writes(args, here, out, depth)
    elif prog == "git":
        repo, j = here, 0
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
                out.git.append((repo, args[j], args[j + 1:]))
                break
            j += 1
    elif prog in SHELLS and "-c" in args:
        for code in _flag_values(args, {"-c"}):
            _shell_writes(code, here, out, depth + 1)
    elif prog == "eval":
        _shell_writes(" ".join(args), here, out, depth + 1)
    elif prog in INLINE:
        code = " ".join(_flag_values(args, INLINE_FLAGS))
        if prog in ("pwsh", "powershell"):
            out.powershell.append((code or " ".join(args), here))
        elif code:
            out.opaque.append((code, here))
    return here


def _shell_writes(text, cwd, out, depth=0):
    if depth > MAX_DEPTH:
        out.unparsed.append((text, cwd))
        return
    parsed = split_shell(text)
    if parsed.unbalanced:
        out.unparsed.append((text, cwd))
    stack, here = [], cwd
    for command in parsed.commands:
        if command == OPEN:
            stack.append(here)
            continue
        if command == CLOSE:
            here = stack.pop() if stack else here
            continue
        for op, target in command.redirects:
            if op in WRITE_OPS or (op == ">&" and not re.fullmatch(r"\d+|-", target)):
                _add_path(out, target, here)
        prog, args = program(command.words)
        if prog:
            here = _command_writes(prog, args, here, out, depth)
    for text_ in parsed.nested:
        _shell_writes(text_, here, out, depth + 1)


def writes(tool_name, tool_input, cwd):
    """What a PreToolUse call writes, as a Writes."""
    out = Writes()
    data = tool_input if isinstance(tool_input, dict) else {}
    here = norm(cwd or os.getcwd())
    if tool_name in WRITE_TOOLS:
        _add_path(out, str(data.get(WRITE_TOOLS[tool_name]) or ""), here)
    elif tool_name == "Bash":
        _shell_writes(str(data.get("command") or ""), here, out)
    elif tool_name == "PowerShell":
        out.powershell.append((str(data.get("command") or ""), here))
    return out


# --- matching against folders ---------------------------------------------------------------------------------

def _named(text, roots):
    lowered = os.path.normcase(text.replace("\\", "/"))
    return next((r for r in roots if r.replace("\\", "/") in lowered), None)


def first_hit(w, roots, git_subcommands=None):
    """The first root of `roots` (normalised folders) the call writes into, or None.
    - a path inside a root;
    - a git command in the given subcommands (all git commands when None) run inside a root;
    - inline code or unparsed text that names a root, or write-shaped inline code run inside a root;
    - a PowerShell command that names a root, or runs inside one, and has a cmdlet or .NET call that writes."""
    for path in w.paths:
        root = next((r for r in roots if inside(path, r)), None)
        if root:
            return root
    for repo, sub, _ in w.git:
        if git_subcommands is None or sub in git_subcommands:
            root = next((r for r in roots if inside(repo, r)), None)
            if root:
                return root
    for text, here in w.opaque:
        root = _named(text, roots)
        if root:
            return root
        root = next((r for r in roots if inside(here, r)), None)
        if root and WRITE_SHAPED.search(text):
            return root
    for text, _ in w.unparsed:
        root = _named(text, roots)
        if root:
            return root
    for text, here in w.powershell:
        root = _named(text, roots) or next((r for r in roots if inside(here, r)), None)
        if root and PS_WRITES.search(text):
            return root
    return None
