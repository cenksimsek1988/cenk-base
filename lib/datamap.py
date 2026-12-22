"""A plugin's data map, and the check of a data folder against it (0.6.0). The rules it enforces:
references/data-design.md.

A plugin that keeps records declares them in data-map.json at its root: which files, how each is loaded, which
entity each part of a file holds and with which keys. lint checks the map itself; check reads a data folder and
reports, by check id, what breaks the map: a file nobody declared, an eager file over its budget, a key the map
does not give that file, the same fact twice, a detail file with no index row. It prints counts and the map's own
names (files, keys), never a value or an entity id, unless --ids is given.

python -I datamap.py lint <data-map.json>
  the map's own faults, one line each: "<check id>: <text>"; last line "lint: <n> faults". Exit 0 clean, 1 faults,
  2 a map that is not JSON or not a map.
python -I datamap.py check <data-map.json> --root <folder> [--at <file name>=<path>]... [--ids]
  reads the folder: "<check id> <count> <file name> <key>" a line, sorted; last line "check: <n> faults, <m> known".
  --at gives a file another path than the map's (a plugin whose paths come from its own settings), relative to
  --root or absolute; a pattern file's path keeps its {id}. --ids adds the entity ids to each line, for the
  person's own session only. Exit 0: no fault (known duplicates are counted apart), 1: faults, 2: bad arguments or
  a bad map (lint's faults are printed first).

From Python: load_map(path) -> (map, faults); lint(map) -> [faults]; check(map, root, at=None) -> Report.

The map (version 1). Every key below is required unless marked optional; an unknown key is a fault.
{
  "version": 1,
  "about": "<one line: whose data, where it lives>",
  "complete": true | false,                      optional, default false: every file directly in the root is declared
  "entities": {"<entity>": "<what one is, and what its id is>"},
  "files": {
    "<file name>": {
      "path": "<relative path; one {id} in the last part for a file per entity>",
      "format": "json" | "jsonl" | "md" | "text" | "other",
      "role": "index" | "detail" | "store" | "log" | "view" | "config",
      "load": "eager" | "lazy" | "append",
      "max_bytes": <int>,                         required when load is eager; optional otherwise
      "version": <int>,                           required for format json: the file's own "version" must equal it
      "optional": true | false,                   optional, default false: may be missing
      "index": "<file name>",                     detail only: the index that lists its ids
      "link_key": "<key>",                        detail only, optional: the index row key that says a detail exists
      "id_key": "<key>",                          detail only, optional: the key in the file that repeats its {id}
      "holds": [{"entity": "<entity>", "at": "<dot path>", "keys": ["<key>", ...], "open": true | false}]
    }                                             holds: json only; optional. at: the dict keyed by entity id, or, in a
  },                                              {id} file, the record itself ("" for the whole file). open: keys the
  "placed": {"<entity>.<key>": "<rule>"},         map does not list are allowed there (one open holder an entity)
  "twice": [{"entity": "<entity>", "key": "<key>", "files": ["<file name>", "<file name>"], "why": "<reason>",
             "until": "<what ends it>", "since": "YYYY-MM-DD"}]
}
placed: a key two holders of one entity list, with the rule that puts it in one of them per id (example: an
employer's verdict is in the index while it has a live job, else in the employer store). Without it, lint calls the
overlap a fault. twice: a known duplicate, the only way the same entity id may hold the same key in two files; check
counts it as known, not as a fault, until the entry goes.
"""
import json
import os
import re
import sys

MAP_VERSION = 1
FORMATS = ("json", "jsonl", "md", "text", "other")
ROLES = ("index", "detail", "store", "log", "view", "config")
LOADS = ("eager", "lazy", "append")
TOP = {"version", "about", "complete", "entities", "files", "placed", "twice"}
TOP_REQUIRED = {"version", "about", "entities", "files"}
FILE_KEYS = {"path", "format", "role", "load", "max_bytes", "version", "optional", "index", "link_key", "id_key",
             "holds"}
FILE_REQUIRED = {"path", "format", "role", "load"}
HOLD_KEYS = {"entity", "at", "keys", "open"}
TWICE_KEYS = {"entity", "key", "files", "why", "until", "since"}
ID = "[A-Za-z0-9._-]+"
DATE = re.compile(r"\d{4}-\d{2}-\d{2}$")


class MapError(ValueError):
    """A map that cannot be read at all: not JSON, or not an object."""


def load_map(path):
    """(map, lint faults). Raises MapError for a file that is not a JSON object."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise MapError(f"{path}: not a readable JSON file ({e.__class__.__name__})")
    if not isinstance(data, dict):
        raise MapError(f"{path}: not a JSON object")
    return data, lint(data)


def _names(value):
    return isinstance(value, list) and all(isinstance(x, str) and x for x in value)


def lint(m):
    """The map's faults, each "<check id>: <text>"."""
    faults = []
    add = faults.append
    for key in sorted(set(m) - TOP):
        add(f"map-key: unknown top-level key {key}")
    for key in sorted(TOP_REQUIRED - set(m)):
        add(f"map-key: missing top-level key {key}")
    if m.get("version") != MAP_VERSION:
        add(f"map-version: version must be {MAP_VERSION}")
    if not isinstance(m.get("about", ""), str) or not m.get("about"):
        add("map-key: about must be one line of text")
    entities = m.get("entities") if isinstance(m.get("entities"), dict) else {}
    if not isinstance(m.get("entities"), dict) or not entities:
        add("map-key: entities must name at least one entity")
    files = m.get("files") if isinstance(m.get("files"), dict) else {}
    if not files:
        add("map-key: files must declare at least one file")
    holders = {}  # entity -> [(file name, hold)]
    paths = {}
    for name, f in files.items():
        if not isinstance(f, dict):
            add(f"file: {name}: not an object")
            continue
        for key in sorted(set(f) - FILE_KEYS):
            add(f"file: {name}: unknown key {key}")
        for key in sorted(FILE_REQUIRED - set(f)):
            add(f"file: {name}: missing key {key}")
        path = f.get("path")
        if isinstance(path, str) and path:
            if path.startswith("/") or ".." in path.split("/") or "\\" in path:
                add(f"file: {name}: path must be relative, with forward slashes and no ..")
            if path.count("{id}") > 1 or "{id}" in os.path.dirname(path):
                add(f"file: {name}: {{id}} may stand once, in the last part of the path")
            if path in paths:
                add(f"file: {name}: same path as {paths[path]}")
            paths[path] = name
        if f.get("format") not in FORMATS:
            add(f"file: {name}: format must be one of {', '.join(FORMATS)}")
        if f.get("role") not in ROLES:
            add(f"file: {name}: role must be one of {', '.join(ROLES)}")
        if f.get("load") not in LOADS:
            add(f"file: {name}: load must be one of {', '.join(LOADS)}")
        if "max_bytes" in f and (not isinstance(f["max_bytes"], int) or f["max_bytes"] <= 0):
            add(f"file: {name}: max_bytes must be a positive integer")
        if f.get("load") == "eager" and "max_bytes" not in f:
            add(f"eager-budget: {name}: an eager file needs max_bytes")
        if f.get("load") == "eager" and isinstance(path, str) and "{id}" in path:
            add(f"eager-budget: {name}: a file per entity is never eager")
        if f.get("format") == "json" and not isinstance(f.get("version"), int):
            add(f"file-version: {name}: a json file declares its version")
        if f.get("role") == "detail":
            if not isinstance(path, str) or "{id}" not in path:
                add(f"detail: {name}: a detail file has {{id}} in its path")
            index = f.get("index")
            if index not in files or not isinstance(files.get(index), dict) or files[index].get("role") != "index":
                add(f"detail: {name}: index must name a file whose role is index")
        else:
            for key in ("index", "link_key", "id_key"):
                if key in f:
                    add(f"detail: {name}: {key} is for a detail file only")
        holds = f.get("holds", [])
        if holds and f.get("format") != "json":
            add(f"hold: {name}: holds is for json files only")
        if not isinstance(holds, list):
            add(f"hold: {name}: holds must be a list")
            continue
        for h in holds:
            if not isinstance(h, dict):
                add(f"hold: {name}: an entry is not an object")
                continue
            for key in sorted(set(h) - HOLD_KEYS):
                add(f"hold: {name}: unknown key {key}")
            if h.get("entity") not in entities:
                add(f"hold: {name}: entity {h.get('entity')} is not in entities")
                continue
            if not isinstance(h.get("at"), str):
                add(f"hold: {name}: at must be a dot path (\"\" for the whole file)")
            if not _names(h.get("keys")):
                add(f"hold: {name}: keys must be a list of key names")
            elif len(set(h["keys"])) != len(h["keys"]):
                add(f"hold: {name}: a key is listed twice")
            holders.setdefault(h["entity"], []).append((name, h))
    placed = m.get("placed", {})
    if not isinstance(placed, dict) or not all(isinstance(v, str) and v for v in placed.values()):
        add("placed: must map <entity>.<key> to a rule")
        placed = {}
    twice = m.get("twice", [])
    known = set()
    if not isinstance(twice, list):
        add("twice: must be a list")
        twice = []
    for t in twice:
        if not isinstance(t, dict):
            add("twice: an entry is not an object")
            continue
        for key in sorted(TWICE_KEYS ^ set(t)):
            add(f"twice: {'unknown' if key in t else 'missing'} key {key}")
        pair = t.get("files")
        if not _names(pair) or len(pair) != 2 or any(p not in files for p in pair):
            add("twice: files must name two declared files")
            continue
        if not DATE.match(str(t.get("since", ""))):
            add("twice: since must be a date, YYYY-MM-DD")
        known.add((t.get("entity"), t.get("key"), frozenset(pair)))
    for entity, hs in sorted(holders.items()):
        if sum(1 for _, h in hs if h.get("open")) > 1:
            add(f"open: {entity}: more than one open holder")
        seen = {}
        for name, h in hs:
            for key in h.get("keys") or []:
                for other in seen.get(key, []):
                    if other == name:
                        continue
                    if f"{entity}.{key}" in placed or (entity, key, frozenset((name, other))) in known:
                        continue
                    add(f"overlap: {entity}.{key} is listed in {other} and {name}: give one owner, or a rule in "
                        f"placed, or a twice entry")
                seen.setdefault(key, []).append(name)
    for key in placed:
        entity, _, field = key.partition(".")
        if entity not in entities or not field:
            add(f"placed: {key}: not <entity>.<key> of a declared entity")
    return faults


def _regex(path):
    head, _, tail = path.partition("{id}")
    return re.compile(re.escape(head) + f"({ID})" + re.escape(tail) + "$")


def _dig(data, at):
    for part in [p for p in at.split(".") if p]:
        if not isinstance(data, dict) or part not in data:
            return None
        data = data[part]
    return data


class Report:
    def __init__(self, ids=False):
        self.lines = {}  # (check, file, key) -> [count, set of ids]
        self.ids = ids

    def add(self, check, file, key="-", entity_id=None):
        entry = self.lines.setdefault((check, file, key), [0, set()])
        entry[0] += 1
        if entity_id is not None:
            entry[1].add(str(entity_id))

    def faults(self):
        return sum(n for (check, _, _), (n, _) in self.lines.items() if not check.startswith("known"))

    def known(self):
        return sum(n for (check, _, _), (n, _) in self.lines.items() if check.startswith("known"))

    def text(self):
        out = []
        for (check, file, key), (count, ids) in sorted(self.lines.items()):
            line = f"{check} {count} {file} {key}"
            if self.ids and ids:
                line += " " + ",".join(sorted(ids))
            out.append(line)
        out.append(f"check: {self.faults()} faults, {self.known()} known")
        return "\n".join(out)


def _files_of(m, root, at):
    """name -> [(entity id or None, absolute path)] for the files that exist; plus the patterns' folders."""
    found, folders = {}, {}
    for name, f in m["files"].items():
        rel = (at or {}).get(name, f["path"])
        full = rel if os.path.isabs(rel) else os.path.join(root, rel)
        if "{id}" in os.path.basename(full):
            folder = os.path.dirname(full)
            folders[folder] = name
            pattern = _regex(os.path.basename(full))
            found[name] = []
            if os.path.isdir(folder):
                for entry in sorted(os.listdir(folder)):
                    hit = pattern.match(entry)
                    if hit and os.path.isfile(os.path.join(folder, entry)):
                        found[name].append((hit.group(1), os.path.join(folder, entry)))
        else:
            found[name] = [(None, full)] if os.path.isfile(full) else []
    return found, folders


def check(m, root, at=None, ids=False):
    """A Report on the data folder root. m must pass lint."""
    report = Report(ids)
    files = m["files"]
    found, folders = _files_of(m, root, at)
    declared = {os.path.normcase(os.path.abspath(p)) for items in found.values() for _, p in items}
    for folder, name in folders.items():
        if os.path.isdir(folder):
            for entry in os.listdir(folder):
                full = os.path.join(folder, entry)
                if os.path.isfile(full) and os.path.normcase(os.path.abspath(full)) not in declared:
                    report.add("unknown-file", name)
    if m.get("complete") and os.path.isdir(root):
        for entry in os.listdir(root):
            full = os.path.join(root, entry)
            if os.path.isfile(full) and os.path.normcase(os.path.abspath(full)) not in declared:
                report.add("unknown-file", "(root)")
    held = {}  # (entity, entity id, key) -> set of file names
    index_ids = {}  # index file name -> entity -> {id: row}
    loaded = {}
    for name, f in files.items():
        items = found.get(name, [])
        if not items and "{id}" not in f["path"] and not f.get("optional"):
            report.add("missing", name)
        for entity_id, path in items:
            size = os.path.getsize(path)
            if f.get("max_bytes") and size > f["max_bytes"]:
                report.add("oversize", name, "-", entity_id)
            if f["format"] == "jsonl":
                with open(path, encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        if line.strip():
                            try:
                                json.loads(line)
                            except ValueError:
                                report.add("bad-json", name, "-", entity_id)
                                break
                continue
            if f["format"] != "json":
                continue
            try:
                with open(path, encoding="utf-8") as fh:
                    data = json.load(fh)
            except (OSError, ValueError):
                report.add("bad-json", name, "-", entity_id)
                continue
            if not isinstance(data, dict) or data.get("version") != f.get("version"):
                report.add("bad-version", name, "-", entity_id)
            if entity_id is not None and f.get("id_key") and isinstance(data, dict) \
                    and data.get(f["id_key"]) != entity_id:
                report.add("detail-id", name, f["id_key"], entity_id)
            loaded.setdefault(name, []).append((entity_id, data))
            for h in f.get("holds", []):
                part = _dig(data, h["at"])
                if part is None:
                    continue
                rows = {entity_id: part} if entity_id is not None else part
                if not isinstance(rows, dict):
                    report.add("bad-shape", name, h["at"] or "-")
                    continue
                if f["role"] == "index":
                    index_ids.setdefault(name, {})[h["entity"]] = rows
                listed = set(h["keys"])
                for rid, row in rows.items():
                    if not isinstance(row, dict):
                        report.add("bad-shape", name, h["at"] or "-", rid)
                        continue
                    for key in row:
                        if key not in listed and not h.get("open"):
                            report.add("undeclared-key", name, key, rid)
                        held.setdefault((h["entity"], rid, key), set()).add(name)
    known = {(t["entity"], t["key"], frozenset(t["files"])) for t in m.get("twice", [])}
    for (entity, rid, key), names in sorted(held.items(), key=lambda kv: (kv[0][0], str(kv[0][1]), kv[0][2])):
        if len(names) < 2:
            continue
        pair = sorted(names)
        label = "+".join(pair)
        if len(names) == 2 and (entity, key, frozenset(names)) in known:
            report.add("known-twice", label, f"{entity}.{key}", rid)
        else:
            report.add("twice", label, f"{entity}.{key}", rid)
    for name, f in files.items():
        if f["role"] != "detail":
            continue
        index = index_ids.get(f["index"], {})
        entities = [h["entity"] for h in f.get("holds", [])]
        rows = {}
        for entity in entities:
            rows.update(index.get(entity, {}))
        have = {rid for rid, _ in found.get(name, [])}
        for rid in sorted(have - set(rows)):
            report.add("orphan-detail", name, "-", rid)
        if f.get("link_key"):
            for rid, row in rows.items():
                if isinstance(row, dict) and f["link_key"] in row and rid not in have:
                    report.add("missing-detail", name, f["link_key"], rid)
    return report


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.split("\n\nFrom Python")[0])
        return 0 if argv else 2
    command, rest = argv[0], argv[1:]
    if command == "lint" and len(rest) == 1:
        try:
            _, faults = load_map(rest[0])
        except MapError as e:
            print(f"map: {e}", file=sys.stderr)
            return 2
        for fault in faults:
            print(fault)
        print(f"lint: {len(faults)} faults")
        return 1 if faults else 0
    if command == "check" and rest:
        path, root, at, ids = rest[0], None, {}, False
        i = 1
        while i < len(rest):
            if rest[i] == "--root" and i + 1 < len(rest):
                root, i = rest[i + 1], i + 2
            elif rest[i] == "--at" and i + 1 < len(rest) and "=" in rest[i + 1]:
                name, _, value = rest[i + 1].partition("=")
                at[name], i = value, i + 2
            elif rest[i] == "--ids":
                ids, i = True, i + 1
            else:
                print(f"check: unknown argument {rest[i]}", file=sys.stderr)
                return 2
        if not root:
            print("check: --root <folder> is required", file=sys.stderr)
            return 2
        try:
            m, faults = load_map(path)
        except MapError as e:
            print(f"map: {e}", file=sys.stderr)
            return 2
        if faults:
            for fault in faults:
                print(fault)
            print(f"lint: {len(faults)} faults: fix the map first", file=sys.stderr)
            return 2
        unknown = sorted(set(at) - set(m["files"]))
        if unknown:
            print(f"check: --at names no file of the map: {', '.join(unknown)}", file=sys.stderr)
            return 2
        if not os.path.isdir(root):
            print(f"check: no folder {root}", file=sys.stderr)
            return 2
        report = check(m, root, at, ids)
        print(report.text())
        return 1 if report.faults() else 0
    print("usage: datamap.py lint <data-map.json> | check <data-map.json> --root <folder> [--at name=path]... [--ids]",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
