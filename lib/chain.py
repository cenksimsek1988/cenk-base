"""The plugin chain: cenk-base, the plugins built on it, and the plugins built on those. Each declares its parents in
plugin.json and copies nothing from them. This tool keeps that true, brings a parent's new version to every installed
plugin, and stops a parent's change that breaks a child.

python -I chain.py check [<plugin repository>] [--base <ref>] [--with <checkout>]...
    PASS, WARN and FAIL lines, exit 1 with a FAIL: marketplace.json, if any, lists every ancestor's catalog (Claude Code installs
    no parent from a catalog the installed plugin's own does not allow, and does not say so); no text or code copied
    from a parent (a comment "chain: allow <reason>" excuses the lines below it); with --base, a higher version when
    files changed (an install sees a change only by its version).
    Parents are looked for in --with, beside the repository, in CENK_BASE and among the installed plugins.
python -I chain.py update [--dry-run]
    `claude plugin update` for every installed plugin of the chain, parents first: updating a plugin leaves its parents
    as they are. For a first install, a cloud machine and any run nobody watches: background updates only run in an
    interactive session. A new version loads in the next session.
python -I chain.py follow [--off] [--yes]
    Turns background updates on for the chain's catalogs (autoUpdate in the Claude settings): off by default for any
    catalog but Anthropic's. Without --yes it shows what would change: they are the person's settings, so ask first.
python -I chain.py downstream [<parent checkout>] [--chain <chain.json>]... [--src <folder>] [--setup]
    Runs the own check of every plugin built on the checkout against it, side by side, and exits 1 when one fails:
    before a parent's change goes to main. The plugins come from the parent's chain.json, each --chain, and the
    chain.json of each plugin they name, so a parent lists only its direct children:
      {"beside": [{"name", "repo"}], "children": [{"name", "repo", "check", "setup"}]}
    Each is copied from <src>/<name> when it is there, else cloned, into one folder beside the parent, where their checks
    find each other as ../<name>; $PY in a command is this Python. "beside" is only put there. --setup runs each child's
    setup first (it installs packages: for a throwaway machine). All passed on a clean checkout: the tree is recorded in
    the git folder (claude/downstream.json).
python -I chain.py recorded [<parent checkout>] [--commit <commit>] [--chain <chain.json>]...
    Whether downstream passed with that commit (default HEAD) and every plugin of these lists: for a pre-push hook.

Standard library only. Exit: 0 done, 1 a FAIL or a command that failed, 2 bad arguments.
"""
import argparse
import concurrent.futures
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = "cenk-base"
TEXTS = (".md", ".py", ".js", ".mjs", ".cjs", ".sh", ".ps1", ".yml", ".yaml")
# Every plugin has these in much the same words, and none of them is a rule or code of the parent.
NOT_COMPARED = re.compile(r"(^|/)(LICENSE|CHANGELOG|README|PRIVACY|SECURITY|CONTRIBUTING)[^/]*$|(^|/)(evals|node_modules)/")
LONG_LINE = 100  # one such line in both is a copy
BLOCK = 4  # so are this many lines in a row that hold as many characters together, trivial ones not counted
ALLOW = "chain: allow"  # in a comment with the reason: the lines up to the next empty one may equal a parent's
CHILD_TIMEOUT = 1800
# The person's own folders and another copy of a parent: a child's check never sees them.
OWN_ENV = ("CENK_BASE", "CENK_HOME", "CENK_PROFILE", "CENK_WORKBENCH", "CENK_BASE_DIR", "CENK_BASE_SRC")


class Fault(Exception):
    """A message for the person who ran the command; exit 1."""


def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as e:
        raise Fault(f"{path} cannot be read: {e}")


def git(folder, *args, check=True):
    done = subprocess.run(["git", "-C", folder, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and done.returncode:
        raise Fault(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout.strip() if not done.returncode else None


# --- the plugins and their parents ---


class Plugin:
    """One plugin in a folder: its manifest and the parents it declares as (name, catalog)."""

    def __init__(self, folder, catalog=None):
        self.folder = folder
        self.manifest = read_json(os.path.join(folder, ".claude-plugin", "plugin.json"))
        if not isinstance(self.manifest, dict) or not self.manifest.get("name"):
            raise Fault(f"{folder} holds no .claude-plugin/plugin.json with a name")
        self.name = self.manifest["name"]
        self.version = str(self.manifest.get("version") or "")
        self.catalog = catalog
        self.parents = []
        for entry in self.manifest.get("dependencies") or []:
            entry = {"name": entry} if isinstance(entry, str) else entry
            name, _, at = entry["name"].partition("@")
            self.parents.append((name, entry.get("marketplace") or at or catalog))


def plugins_of(repo):
    """The plugins a repository holds itself: those its marketplace.json gives a folder in it, else the one at its root."""
    market = read_json(os.path.join(repo, ".claude-plugin", "marketplace.json"), {})
    found = [os.path.normpath(os.path.join(repo, p["source"])) for p in market.get("plugins") or []
             if isinstance(p.get("source"), str)]
    if not found and os.path.isfile(os.path.join(repo, ".claude-plugin", "plugin.json")):
        found = [repo]
    return market, [Plugin(folder, market.get("name")) for folder in found]


def installed():
    """{plugin id: [(scope, project folder or None, Plugin)]} of what Claude Code has installed."""
    out = {}
    held = read_json(os.path.join(config_dir(), "plugins", "installed_plugins.json"), {}).get("plugins") or {}
    for key, entries in held.items():
        for entry in entries if isinstance(entries, list) else []:
            folder = entry.get("installPath")
            if folder and os.path.isfile(os.path.join(folder, ".claude-plugin", "plugin.json")):
                row = (entry.get("scope") or "user", entry.get("projectPath"), Plugin(folder, key.partition("@")[2]))
                out.setdefault(key, []).append(row)
    return out


def checkouts(repo, extra):
    """{plugin name: Plugin} of every place a parent may be, the first place that has it."""
    beside = os.path.dirname(os.path.abspath(repo))
    folders = [*extra, *(os.path.join(beside, d) for d in sorted(os.listdir(beside))), os.environ.get("CENK_BASE") or ""]
    found = {}
    for folder in folders:
        if folder and os.path.isdir(os.path.join(folder, ".claude-plugin")):
            for plugin in plugins_of(folder)[1]:
                found.setdefault(plugin.name, plugin)
    for rows in installed().values():
        for _, _, plugin in rows:
            found.setdefault(plugin.name, plugin)
    return found


def ancestors(plugin, known):
    """[(name, catalog, Plugin or None)], nearest first."""
    out, todo = [], list(plugin.parents)
    while todo:
        name, catalog = todo.pop(0)
        if any(name == row[0] for row in out):
            continue
        parent = known.get(name)
        out.append((name, catalog, parent))
        if parent:
            todo += [(n, c or catalog) for n, c in parent.parents]
    return out


# --- check ---


def texts(folder):
    """{path: text} of a plugin's own texts and code."""
    names = git(folder, "ls-files", "--cached", "--others", "--exclude-standard", check=False)
    if names is None:
        names = "\n".join(os.path.relpath(os.path.join(d, f), folder).replace("\\", "/")
                          for d, _, files in os.walk(folder) for f in files)
    out = {}
    for name in names.splitlines():
        path = os.path.join(folder, name)
        if name.endswith(TEXTS) and not NOT_COMPARED.search(name) and os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as f:
                out[name] = f.read()
    return out


def pieces(text, own_name=None):
    """[(line number, piece)]: each long line, and each run of BLOCK lines that say something. A template's {{name}} and
    the name of the plugin made from it count as the same. From a line that holds ALLOW to the next empty line: none."""
    lines, allowed = [], False
    for n, line in enumerate(text.splitlines(), 1):
        allowed = bool(line.strip()) and (allowed or ALLOW in line)
        if allowed:
            continue
        if own_name:
            line = line.replace(own_name, "{{name}}")
        line = " ".join(line.split())
        if len(line) >= 12 and re.search(r"\w{3}", line):
            lines.append((n, line))
    out = [(n, line) for n, line in lines if len(line) >= LONG_LINE]
    for i in range(len(lines) - BLOCK + 1):
        run = lines[i:i + BLOCK]
        if sum(len(line) for _, line in run) >= LONG_LINE:
            out.append((run[0][0], "\n".join(line for _, line in run)))
    return out


def copies(plugin, parent):
    """["file:line is parent's file:line"], one row a file pair."""
    where = {}
    for name, text in texts(parent.folder).items():
        for n, piece in pieces(text):
            where.setdefault(piece, f"{name}:{n}")
    rows = {}
    for name, text in texts(plugin.folder).items():
        for n, piece in pieces(text, plugin.name):
            if piece in where:
                rows.setdefault((name, where[piece].rpartition(":")[0]), f"{name}:{n} is {parent.name}'s {where[piece]}")
    return list(rows.values())


def number(version):
    return tuple(int(x) for x in re.findall(r"\d+", version.partition("-")[0])[:3])


def raised(plugin, base):
    """Whether files a user gets changed since base without a higher version: (changed files, the version at base)."""
    changed = git(plugin.folder, "diff", "--name-only", "--relative", base, "--", ".").splitlines()
    changed = [f for f in changed if not re.match(r"(CLAUDE\.md|README\.md|tests/|\.github/)", f)]
    was = git(plugin.folder, "show", f"{base}:./.claude-plugin/plugin.json", check=False)
    return changed, str(json.loads(was).get("version") or "") if was else None


def check(repo, base=None, extra=()):
    faults = 0

    def say(kind, text, fix=None, items=()):
        nonlocal faults
        faults += kind == "FAIL"
        print(f"{kind} {text}")
        if fix:
            print(f"  fix: {fix}")
        for item in items[:15]:
            print(f"      {item}")
        if len(items) > 15:
            print(f"      ... and {len(items) - 15} more")

    market, own = plugins_of(repo)
    if not own:
        raise Fault(f"{repo} holds no plugin")
    known = checkouts(repo, extra)
    for plugin in own:
        line = ancestors(plugin, known)
        lost = [name for name, _, parent in line if parent is None]
        if lost:
            say("WARN", f"{plugin.name}: not found here, so not checked: {', '.join(lost)}",
                "put its checkout beside this one, or name it with --with")
        # Without a marketplace.json here the plugin is listed in a catalog elsewhere, whose own file names the others.
        allowed = set(market.get("allowCrossMarketplaceDependenciesOn") or []) | {market.get("name")}
        missing = sorted({catalog for _, catalog, _ in line if market and catalog and catalog not in allowed})
        if missing:
            say("FAIL", f"{plugin.name}: marketplace.json does not allow the catalog of every ancestor",
                "add to allowCrossMarketplaceDependenciesOn: " + ", ".join(missing))
        elif line and market:
            say("PASS", f"{plugin.name}: the catalog of every ancestor found is allowed ({', '.join(r[0] for r in line)})")
        rows = [row for _, _, parent in line if parent for row in copies(plugin, parent)]
        if rows:
            say("FAIL", f"{plugin.name}: copied from a parent", "name the parent's file in its place, and keep only "
                "what is this plugin's own:", rows)
        elif line:
            say("PASS", f"{plugin.name}: nothing copied from a parent")
        if base:
            changed, was = raised(plugin, base)
            if changed and was is not None and number(plugin.version) <= number(was):
                say("FAIL", f"{plugin.name}: {len(changed)} file(s) changed since {base}, version still {plugin.version}",
                    "raise version in plugin.json and add a CHANGELOG entry: installs see a change only by its version")
            else:
                say("PASS", f"{plugin.name}: version against {base}")
    return 1 if faults else 0


# --- update and follow ---


def chain_installed():
    """[(plugin id, scope, project folder, Plugin)] of the installed plugins cenk-base is under, parents first."""
    held = installed()
    known = {rows[0][2].name: rows[0][2] for rows in held.values()}
    depth = {}
    for name, plugin in known.items():
        line = [row[0] for row in ancestors(plugin, known)]
        if name == ROOT or ROOT in line:
            depth[name] = len(line)
    rows = [(key, scope, project, plugin) for key, entries in held.items() for scope, project, plugin in entries
            if plugin.name in depth]
    return sorted(rows, key=lambda r: (depth[r[3].name], r[0], r[1], r[2] or ""))


def claude(*args, cwd=None):
    program = shutil.which("claude")
    if not program:
        raise Fault("the claude command is not on the PATH")
    done = subprocess.run([program, "plugin", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", stdin=subprocess.DEVNULL)
    return done.returncode, (done.stdout + done.stderr).strip()


def update(dry_run=False):
    rows = chain_installed()
    if not rows:
        print(f"nothing installed that builds on {ROOT}")
        return 0
    if not dry_run:
        for catalog in sorted({key.partition("@")[2] for key, *_ in rows}):
            code, said = claude("marketplace", "update", catalog)
            if code:
                print(f"NOTE the catalog {catalog} was not refreshed: {said.splitlines()[-1] if said else code}")
    failed = 0
    for key, scope, project, plugin in rows:
        where = scope if scope == "user" else f"{scope}, {project}"
        if project and not os.path.isdir(project):
            print(f"SKIP {key} ({where}): that folder is gone")
            continue
        if dry_run:
            print(f"would update {key} ({where}), now {plugin.version}")
            continue
        code, said = claude("update", key, "--scope", scope, cwd=project)
        failed += bool(code)
        new = {(k, s, p): x.version for k, s, p, x in chain_installed()}.get((key, scope, project), plugin.version)
        if code:
            print(f"FAIL {key} ({where}): {said.splitlines()[-1] if said else code}")
        else:
            print(f"OK   {key} ({where}): " + (f"{plugin.version} -> {new}" if new != plugin.version else f"{new}, newest"))
    return 1 if failed else 0


def follow(off=False, yes=False):
    settings = os.path.join(config_dir(), "settings.json")
    data = read_json(settings, {})
    known = read_json(os.path.join(config_dir(), "plugins", "known_marketplaces.json"), {})
    declared = data.get("extraKnownMarketplaces") or {}
    changes = []
    for catalog in sorted({key.partition("@")[2] for key, *_ in chain_installed()}):
        source = (declared.get(catalog) or known.get(catalog) or {}).get("source") or {}
        if source.get("source") in ("directory", "file"):
            print(f"{catalog}: loaded from a folder, always as it stands there")
        elif not source:
            print(f"NOTE {catalog}: not among the known catalogs")
        elif bool((declared.get(catalog) or {}).get("autoUpdate")) != (not off):
            changes.append((catalog, source))
        else:
            print(f"{catalog}: background updates are {'off' if off else 'on'}")
    if not changes:
        return 0
    word = "off" if off else "on"
    if not yes:
        print(f"would turn background updates {word} in {settings} for: {', '.join(c for c, _ in changes)}")
        print("nothing written: ask the person, then run again with --yes")
        return 1
    for catalog, source in changes:
        data.setdefault("extraKnownMarketplaces", {}).setdefault(catalog, {"source": source})["autoUpdate"] = not off
    temp = f"{settings}.{os.getpid()}.tmp"
    with open(temp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    os.replace(temp, settings)
    print(f"background updates {word}: {', '.join(c for c, _ in changes)}")
    return 0


# --- downstream ---


def lay(name, repo, src, folder):
    """Puts one repository at <folder>/<name>: the checkout in src as it stands, else a clone of its main."""
    to = os.path.join(folder, name)
    own = src and os.path.join(src, name)
    if own and os.path.isdir(own):
        copy_checkout(own, to)
        return to, f"{own} as it stands"
    done = subprocess.run(["git", "clone", "-q", "--depth", "1", repo, to], capture_output=True, text=True,
                          env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if done.returncode:
        raise Fault(f"could not clone {repo}: {done.stderr.strip()[-300:]}")
    return to, "main"


def copy_checkout(own, to):
    """The files git knows or would add, in a repository of their own, so a check that asks git finds one."""
    git(".", "clone", "-q", "--no-hardlinks", own, to)
    names = git(own, "ls-files", "--cached", "--others", "--exclude-standard").splitlines()
    for name in names:
        source, target = os.path.join(own, name), os.path.join(to, name)
        if os.path.isfile(source):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(source, target)
        elif os.path.exists(target):
            os.remove(target)


def run_child(child, folder, setup):
    env = {k: v for k, v in os.environ.items()  # nor any other plugin's folder a variable names
           if k not in OWN_ENV and not os.path.isdir(os.path.join(v, ".claude-plugin"))}
    env["PY"] = sys.executable.replace("\\", "/")
    out = ""
    for step in ([child["setup"]] if setup and child.get("setup") else []) + [child["check"]]:
        try:
            done = subprocess.run(["sh", "-c", step], cwd=folder, env=env, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=CHILD_TIMEOUT, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return False, f"no end after {CHILD_TIMEOUT} s: {step}"
        out = done.stdout + done.stderr
        if done.returncode:
            return False, out
    return True, out


def lists(parent, chains):
    """The rows of the parent's chain.json and of each --chain file: (beside, children)."""
    beside, children = [], []
    for file in [os.path.join(parent, "chain.json"), *chains]:
        data = read_json(file)
        if data is None:
            raise Fault(f"no {file}")
        beside += data.get("beside") or []
        children += data["children"]
    return beside, children


def record_file(parent):
    return git(parent, "rev-parse", "--path-format=absolute", "--git-path", "claude/downstream.json")


def downstream(parent, chains, src, setup):
    parent = os.path.abspath(parent)
    name = plugins_of(parent)[1][0].name
    children = []
    with tempfile.TemporaryDirectory(prefix="chain-") as folder:
        copy_checkout(parent, os.path.join(folder, name))
        beside, found = lists(parent, chains)
        while found:
            # A child that is a parent itself brings its own list.
            child = found.pop(0)
            if child["name"] == name or any(child["name"] == c["name"] for c in children):
                continue
            to, child["from"] = lay(child["name"], child["repo"], src, folder)
            children.append(child)
            if os.path.isfile(os.path.join(to, "chain.json")):
                more = lists(to, [])
                beside += more[0]
                found += more[1]
        for row in beside:
            if not os.path.isdir(os.path.join(folder, row["name"])):
                lay(row["name"], row["repo"], src, folder)
        broken = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            runs = [(c, pool.submit(run_child, c, os.path.join(folder, c["name"]), setup)) for c in children]
            for child, run in runs:
                good, out = run.result()
                last = (out.strip().splitlines() or [""])[-1][:160]
                print(f"{'PASS' if good else 'FAIL'} {child['name']} ({child['from']}): {last}")
                if not good:
                    broken.append(child["name"])
                    print("\n".join("      " + line for line in out.strip().splitlines()[-25:]))
    if broken:
        print(f"STOP: this {name} breaks {', '.join(broken)}: add beside the old, move the child, then take the old away")
        return 1
    if git(parent, "status", "--porcelain"):
        print("not recorded: the checkout has uncommitted changes")
        return 0
    record = record_file(parent)
    os.makedirs(os.path.dirname(record), exist_ok=True)
    with open(record, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"tree": git(parent, "rev-parse", "HEAD^{tree}"), "children": [c["name"] for c in children],
                   "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}, f)
    print(f"all {len(children)} pass with {name} at {git(parent, 'rev-parse', '--short', 'HEAD')}: recorded")
    return 0


def recorded(parent, commit, chains):
    parent = os.path.abspath(parent)
    name = plugins_of(parent)[1][0].name
    record = read_json(record_file(parent), {})
    short = git(parent, "rev-parse", "--short", commit)
    if record.get("tree") != git(parent, "rev-parse", commit + "^{tree}"):
        print(f"the plugins built on {name} have not passed with {short}")
        return 1
    missed = [c["name"] for c in lists(parent, chains)[1] if c["name"] not in [name, *record["children"]]]
    if missed:
        print(f"{short} was tried without {', '.join(missed)}")
        return 1
    print(f"passed with {', '.join(record['children'])} on {record['at']}")
    return 0


def main(argv):
    parser = argparse.ArgumentParser(prog="chain.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("check")
    p.add_argument("repo", nargs="?", default=".")
    p.add_argument("--base")
    p.add_argument("--with", dest="extra", action="append", default=[])
    p = commands.add_parser("update")
    p.add_argument("--dry-run", action="store_true")
    p = commands.add_parser("follow")
    p.add_argument("--off", action="store_true")
    p.add_argument("--yes", action="store_true")
    p = commands.add_parser("downstream")
    p.add_argument("parent", nargs="?", default=".")
    p.add_argument("--chain", action="append", default=[])
    p.add_argument("--src")
    p.add_argument("--setup", action="store_true")
    p = commands.add_parser("recorded")
    p.add_argument("parent", nargs="?", default=".")
    p.add_argument("--commit", default="HEAD")
    p.add_argument("--chain", action="append", default=[])
    a = parser.parse_args(argv)
    try:
        if a.command == "check":
            return check(os.path.abspath(a.repo), a.base, a.extra)
        if a.command == "update":
            return update(a.dry_run)
        if a.command == "follow":
            return follow(a.off, a.yes)
        if a.command == "recorded":
            return recorded(a.parent, a.commit, a.chain)
        return downstream(a.parent, a.chain, a.src, a.setup)
    except Fault as fault:
        print(fault, file=sys.stderr)
        return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
