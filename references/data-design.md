# Data design: how a cenk plugin keeps its records

Read on demand: when a plugin adds or changes a record file, a key of one, or the way a run reads them, and when a
review looks at such a change. The source of these rules for every cenk plugin and for the workbench; nothing loads
it into a session by itself. The check that enforces them: `lib/datamap.py` against the plugin's `data-map.json`.
Facts with examples.

## One fact, one home

- Every fact has one owner file; every other place holds its id and reads the owner. Example: the address lives in
  the profile, and an application holds only the application's id.
- Nothing is stored that can be computed from what is stored: a count, a total, a status derived from the history.
  A cached value is allowed only with the fingerprint of its source beside it, so a stale cache is seen without
  reading the source. Example: `"detail_hash": "3fa1c09b2e4d"` in an index row.
- The same entity in two files splits its keys between them: a key is in one file per entity id. When the place of
  a key depends on the entity's state, the rule is written in the map's `placed`. Example: an employer's verdict is
  in the index while it has a live job, else in the employer store.
- Two writers of one fact are one too many: when a second script needs to change a fact, it calls the owner's tool.
- A duplicate found in data that already exists is listed in the map's `twice` with why, since when and what ends
  it, then removed by a migration on the person's word. An entry in `twice` is a debt with an end, never a design.

## Two sources that disagree

- Before two copies of a fact are joined, the person names the rule that decides between them. The usual rule: the
  newer dated record wins; where neither has a date, the two are shown side by side. Example: `employer.py
  checks-home` keeps the dated check and lists the rest.
- A copy without a date cannot win against a dated one: a fact that can change carries the date it was checked.
- After the join, the losing file no longer holds the key: the map stops listing it there, and the check fails on
  any copy that comes back.

## Load only what the step uses

- Split a record by when it is used: an index that a status lookup reads (one summary line per item: status, next
  step, links to its details), and a detail file per item that only the step working on that item reads. Example:
  `jobs.json` (the index) and `jobs/J7.json` (one application).
- Eager files (read by every run) have a byte budget in the map; the check fails over it. A file per item is never
  eager. Example: `"max_bytes": 262144` on the index.
- A tool answers one item, and no run reads a whole record. Example: `records.py show J7`, not a read of every
  detail file.
- Grow by appending: a log or a queue is JSONL, one object per line, appended and never rewritten; an index is
  edited at its row, never rebuilt from all the details in a run.
- A closed item moves to an archive that no run loads.
- Views (a dashboard, a report) are generated from the records and never edited; the map gives them role `view`.

## Choosing a structure that lasts

Answer these before a new file, a new key that more than one script reads, or a change of a file's shape; the
answers go into the plan, and the map changes in the same commit:

1. Which entity is it about, and what is that entity's id? A new entity gets an entry in `entities`.
2. Who writes it and who reads it, how often, and in which step? That gives its file and its `load`.
3. How does it grow: a key per item, a line per event, a file per item? Something that grows with every item is
   never in an eager file.
4. Is it already held somewhere, or computable from what is? Then it gets no new home.
5. How does the next change arrive without breaking this one? Prefer an addition (a new key, a new file, a new
   value in a listed vocabulary) to a change of meaning; a change of meaning raises the file's `version` and ships
   with its migration.

- Extend, do not rewrite: readers ignore keys they do not know, writers keep them. A file's `version` rises only
  when an old reader would misread the new shape.
- A migration has three steps, each a command: `plan` (a dry run with counts), `apply` (writes, keeps the old file
  beside the new one) and `done` (removes the old file after the person checked). Example: `normalize_records.py
  plan | apply | done`.
- Ids that people cite only grow and are never reused, and appear in file names (`jobs/J7.json`). A renamed or
  merged record keeps its old names in `aliases`; a removed one leaves a tombstone, so old links still resolve.

## File shapes

| Use | Shape | Example |
|---|---|---|
| a registry that tools query | JSON with a schema and `version` | `jobs.json` |
| one item's record | JSON, one file per item, `{id}` in the name | `jobs/J7.json` |
| an append-and-drain queue, an event log | JSONL, one object per line | `changes.jsonl` |
| a flat log a person reads | TSV with a header line | `date, who, kind, text` (tab-separated) |
| prose about one record | Markdown, one file per record | `notes/42.md` |
| a person's setting | a key in the profile's `settings.<topic>`, with its key list (`setting-keys/<topic>.json`) | `"preferred_channel": "email"` |

- A JSON file carries `version` (an integer, raised when the shape changes) and its schema sets
  `additionalProperties: false` where the shape is closed, so a misspelt key fails instead of being ignored.
- When line tools (grep, awk) must read a file, keep one record per line and no value with a double quote or
  backslash.
- `null`: checked, and it does not exist. A missing key: not checked yet. An empty array: none, on purpose.
- Dates are ISO `YYYY-MM-DD`; times ISO 8601. Vocabularies (kinds, statuses) are listed once, in the schema; a new
  value is added there first.

## History and safe writes

- When a tool updates a record's status or note, the earlier value moves into `history` with its date; it is never
  overwritten.
- A repeat raises a counter instead of adding a line: `{"text": "...", "count": 3, "first": "2026-10-02", "last":
  "2026-11-07"}`.
- A writer that may race another passes the version it read (a hash of the file); a moved base refuses the write
  (`STALE`), and the writer starts again from the new base.
- A write of several files writes the side files first, then the index that names them by fingerprint, then removes
  the files the index no longer names. A reader that finds a side file whose bytes do not give its fingerprint names
  it and goes on.
- A record on a synced disk can vanish for about a minute (a Google Drive letter): a script that finds its folder
  missing waits and tries again before it fails with one line. Example: 5 tries, 15 s apart.

## The data map

`data-map.json` at the plugin root declares every record file the plugin writes in the person's folder; its shape is
at the top of `lib/datamap.py`. Example:

```json
{
  "version": 1,
  "about": "The records folder of a made-up plugin.",
  "entities": {"order": "one order, by its id (O7)"},
  "files": {
    "orders": {"path": "orders.json", "format": "json", "version": 1, "role": "index", "load": "eager",
               "max_bytes": 65536, "holds": [{"entity": "order", "at": "orders", "keys": ["status", "next"]}]},
    "order": {"path": "orders/{id}.json", "format": "json", "version": 1, "role": "detail", "load": "lazy",
              "index": "orders", "id_key": "id", "holds": [{"entity": "order", "at": "row", "keys": [], "open": true}]}
  }
}
```

- `python -I "$CENK_BASE/lib/datamap.py" lint data-map.json` checks the map: every eager file has a budget, every
  detail file an index, no key has two owners without a `placed` rule or a `twice` entry. The plugin check runs it.
- `python -I "$CENK_BASE/lib/datamap.py" check data-map.json --root <folder>` checks a folder against the map, by
  check id: `unknown-file`, `missing`, `oversize`, `bad-json`, `bad-version`, `bad-shape`, `undeclared-key`,
  `twice`, `orphan-detail`, `missing-detail`, `detail-id`; `known-twice` is counted apart. It prints counts and the
  map's names, never a value or an id (`--ids` adds the ids, for the person's own session).
- A plugin's tests run `check` on the folder its own scripts wrote from made-up data, and its set-up check runs it
  on the person's folder.
- A file the map does not list yet is a gap in the map, not a free pass: add it before the next change to that file.
