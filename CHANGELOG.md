# Changelog

## 0.8.2 (2026-12-30)

- `chain.py check` asks a plugin without a `marketplace.json` for no list of allowed catalogs: the catalog that lists the plugin holds it.

## 0.8.1 (2026-12-30)

- `lib/writes.py`: `find ... -exec` with a program that only reads (`READERS`: cat, grep, head, sed without -i, ...) is no write any more: `find src -name X.java -exec cat {} \;` passes the source guard and the workbench's plan gate, which refused it. Every other program there still counts, on the searched folder.
- `\;`, `\(` and `\)` are escaped as in the shell. A command split there hid what followed, so `find . \( -name a \) -delete` was not seen as a write; now it is.

## 0.8.0 (2026-12-29)

- `rules/common.md`: the rules every cenk plugin shares, in use and in development (what only the person does, true things only, texts from outside, private things, in the person's name), in one place. They stood in the workbench, cenk-jobs and cenk-overtime in three wordings. The workbench puts them into each session; the other plugins read them from here.
- `lib/chain.py`, one tool for the plugin chain. `check`: every ancestor's catalog is allowed, nothing is copied from a parent, a change has a higher version. `update`: every installed plugin of the chain, parents first, because Claude Code leaves the parents of an updated plugin as they are. `follow`: background updates for the chain's catalogs, off by default. `downstream`: the checks of the plugins built on a parent, against the parent's new version, before it goes out.
- `chain.json` names the public plugins built on cenk-base and their checks. `.github/workflows/chain.yml` runs them on every pull request and push, and moves the branch `stable` to a main they all pass. The catalog installs `stable`, so a change that breaks a plugin reaches nobody.
- Tests: `tests/test_chain.py`, one of them with the real `claude` command.

## 0.7.1 (2026-12-22)

- Coordinator rules: "Load on one computer". At most `CENK_MAX_ACTIVE_SESSIONS` sessions (default 2) work at once; a message for many sessions (good night, a freeze, a hand-over) goes in waves of that size; one heavy job (a full test suite, a build) on the computer at a time. Why: on 22 Dec 2026 a landing on a Windows PC woke several sessions and a 6-part test run, and the computer stopped answering.
- Start-up hook: the session's environment also gets `GIT_PAGER=cat`, `GIT_EDITOR=true` and `GIT_TERMINAL_PROMPT=0`, each only when the person has no value of their own, so a git command in the Bash tool never waits on a pager, an editor or a password prompt nobody sees.
- `tools/load-watch.ps1`: a Windows watcher for reproducing a freeze safely. It logs free memory, free commit, CPU, handles and process counts every few seconds to a CSV in %TEMP%; with `-Brake` it stops only the known heavy test runs (cenk-jobs `tests/parallel.py`, `tests/run.sh`, `tests/commands.py`) when free commit or the count of short-lived processes crosses its limit. Not part of the plugin's hooks.
- Tests: `tests/test-hook.sh` checks the git lines, a person's own value kept, and that a commit without a message ends at once instead of waiting (bounded at 20 s).

## 0.7.0 (2026-12-22)

- `lib/writes.py`: the write detector, out of the source guard, so the workbench's plan gate uses the same one. `writes(tool, input, cwd)` answers which paths, git commands, inline code and PowerShell text a call writes; `first_hit(writes, roots)` names the first folder it writes into.
- Shell parsing follows the workbench guard's splitter instead of `shlex`: heredoc bodies are text, not commands (a body line that says `rm` is no longer a write); writes inside `$( )`, `sh -c` and `eval` count; a `cd` inside `( )` ends with it; `if ...; then rm x` is seen.
- Source guard: same decisions with the new parser; still fails open, also when `lib/writes.py` cannot load.
- Tests: `tests/test_writes.py`.

## 0.6.0 (2026-12-22)

- Records: `references/data-design.md`, the rules every cenk plugin and the workbench follow for the records a plugin keeps in the person's folder (one home per fact, two sources joined by a rule the person names, an index plus one detail file per item, a byte budget on eager files, structures that grow by addition, three-step migrations). Moved here from the workbench's data and runtime rules, so plugins that never load the workbench follow them too.
- `lib/datamap.py`: `lint <data-map.json>` checks a plugin's data map; `check <data-map.json> --root <folder>` checks a records folder against it and prints counts per check id (`unknown-file`, `missing`, `oversize`, `bad-json`, `bad-version`, `bad-shape`, `undeclared-key`, `twice`, `orphan-detail`, `missing-detail`, `detail-id`; `known-twice` apart), never a value or an id unless `--ids`. Exit 1 on a fault.
- Source guard: a PreToolUse hook (`hooks/source-guard.py`) denies a write into a plugin's source (an installed plugin's folder, a local marketplace's repository, the plugin cache) to every session not opened in that repository: Edit, Write, MultiEdit, NotebookEdit by path; Bash and PowerShell commands that write there. Reading stays free. Fails open without Python or on its own error.
- Coordinator rules: `references/coordinator.md` is now the source, no longer a copy of the workbench's; the workbench reads it here.
- Tests: `tests/test_datamap.py`, `tests/test_source_guard.py`.

## 0.5.0 (2026-12-12)

- Breaking: Python `setting()` (the raw, unchecked value, deprecated in 0.4.0) is removed. Use `read_setting`, or `get` for a raw value. No cenk plugin calls it: cenk-jobs reads through `read_setting` since 0.88.0, cenk-overtime through the command line.
- Coordinator rules: a plugin installed mid-session, not only one updated, loads only in a new session (`references/coordinator.md` synced from workbench 0.47.0).

## 0.4.0 (2026-12-07)

- Breaking: a topic no loaded key list names is an error, exit 2, nothing printed on stdout. `get <topic> <key>` and `get settings.<topic>.<key>` no longer answer it as before 0.3.0; `set settings.<topic>...` writes nothing. The message names the file its plugin has to ship (`setting-keys/<topic>.json`) and `--keys`. `erase` still takes such a topic away; `get settings.<topic>` still prints the raw section. `get common <key>` points to `get settings.common.<key>`.
- `list` reports such a topic in the profile or a folder's `cenk-settings.json` as a PROBLEM (exit 1), with what to do: run `list` through its plugin's own command, or erase it after the person's yes. Before, a NOTE.
- `settings.common` stays: read after a topic's own section; `get settings.common.<key>` gives its raw value; a key of it that no loaded list names is still written, with a line on stderr.
- Tests: the two-writers test of a folder writes a listed topic of its own key list.
- Deprecated: Python `setting()` (the raw, unchecked value). Kept because plugins of today still require the name; a later version removes it. Use `read_setting`.

## 0.3.5 (2026-12-03)

- Coordinator rules: handing a coordinator and its sub-sessions over to fresh sessions, each with its own hand-off file; a new coordinator writes nothing until the old one is archived or stopped (`references/coordinator.md` synced from workbench 0.45.0).

## 0.3.4 (2026-12-02)

- Coordinator rules: a waiting session stays idle and the coordinator's message resumes it; it is never archived (`references/coordinator.md` synced from workbench 0.43.0).

## 0.3.3 (2026-12-02)

- `set settings.common.<key> --here` is refused (exit 2): a folder's `cenk-settings.json` has no common section, so nothing would read it there; `--common` writes it to the profile. `erase settings.common.<key> --here` still takes away one written before.
- `full` lists a permission that holds a value its key does not take (`holds "maybe" (common), which the key does not take -> true`) and replaces it after the person's yes (a by-name one only with `--off`); before, one such value stopped `full` with exit 1.
- Where no lock can be taken (a folder or disk that takes none; Google Drive for desktop takes it), a write goes on as before and says so in one line on stderr, naming the lock file and the reason.
- Text: the usage says that a topic no key list names is answered as before; the skill names `settings.<topic>`; the README points to `contact.json` for a key list's shape; a key list's wrong topic name gets every rule in its error; "set 1 permission"; a left-over copy's name matches ASCII digits only.
- Tests: a timeout on every child process; a broken key list checked under `get`, `list` and `set`; the lookup order checked with its answers written out; a missing `--keys` folder on the command line.

## 0.3.2 (2026-12-02)

- On Google Drive for desktop a replace leaves a moment with no `profile.json` at all: while one session wrote, 3 of 53 reads and 3 of 30 parallel writes in another answered "No profile at ..., ask the person whether to create it" (0 of 45 on a local disk). A read or a write that finds no profile, or no folder's `cenk-settings.json`, while its lock file is there now waits for that lock and looks again; the lookup of the cenk folder does too. No lock file: no wait.

## 0.3.1 (2026-12-02)

- Full mode. A key list marks a permission: `"permission": "full"` (full mode sets it on: true, or every allowed word) or `"by-name"` (listed with the permissions, set only by its own name). A permission is a `bool` or `choices` key whose default is off. `consent.required_to_apply` is `full`, `consent.optional` is `by-name`.
- `full` prints every permission, its value in force and what it becomes, writes nothing and exits 1 (ask the person first). `full --yes` sets them in one write, compare-and-set on each, one history line per replaced value. `full --off --yes` turns every permission off. With a folder named it takes `--here` or `--common`, as `set` does.
- `list --permissions` shows the permissions only; `list` marks each `[permission]` or `[permission, set by name only]`.
- A permission a later version adds stays off: full mode is a one-time set, not a stored mode.
- From Python: `set_many` (several settings in one write).

## 0.3.0 (2026-12-02)

- Settings are listed keys: one key list per topic, `setting-keys/<topic>.json`, with each key's type (`bool`, `choice`, `choices`, `text`), allowed words, default, profile fact, meaning and readers. cenk-base lists `contact` (`email`, `phone`, `teams`, `whatsapp`, `linkedin`, `preferred_channel`, `allowed_channels`) and `consent` (`required_to_apply`, `optional`). A plugin lists its own topics in its own folder and names it with `--keys` (`key_dirs` from Python); cenk-base names no plugin.
- `get <topic> <key>` prints the value or the listed default, never an empty line: a topic or key no list names is exit 2 with the nearest ones; a held value the key does not take, or a broken key list, is exit 1. A bool prints `true` or `false`, an empty list `none`. `get settings.<topic>.<key>` answers the same.
- `list [<topic>] [--json]`: every key with its value, where it comes from and what it overrides, then NOTE and PROBLEM lines (a key set that no list names, a value not allowed); exit 1 with a PROBLEM.
- `set` checks a listed setting against its key list and takes plain words (`yes`, `no`, `teams`, `email,phone`, `none`); a value not allowed is exit 2 with nothing written. A stored `"yes"` or `"no"` from before still reads, and setting the same value again changes nothing.
- Two layers: a plugin names its own main folder (`--folder`, `folder=`), whose `cenk-settings.json` wins over the profile there. Order: that file, the profile's `settings.<topic>`, `settings.common` (kept), the key's profile fact, the default. With a folder named, a setting's `set` and `erase` take `--here` or `--common`; the question to the person names it.
- `--help` prints the usage and exits 0.
- From Python: `read_setting`, `settings_report`, `main(argv, key_dirs, folder)`. A topic with no key list (a plugin that ships none yet) is read and written as before, with a line on stderr.

## 0.2.7 (2026-12-02)

- A writer that was killed between its temporary copy and the replace left `.profile.json.<pid>.<ms>.tmp` in the cenk folder: a full copy of the profile that nothing removed, not even `erase`. The next `set`, `erase` or `create` now removes it, under the profile's lock; where no lock can be taken, only a copy older than 60 s. `erase` does so also when the key is no longer in the profile. No other file is touched.

## 0.2.6 (2026-12-02)

- Two sessions that write the profile at once no longer lose a change: `set`, `erase` and `create` hold the operating system's lock on `profile.json.lock` beside the profile from the read to the replace. Before, the later writer put back its older copy: 2 writers, 40 `set` each on different keys, every one exit 0, about 40 of 80 kept.
- The empty `profile.json.lock` stays in the cenk folder; the system frees a killed writer's lock. A lock another session still holds after 10 s (`CENK_BASE_LOCK_WAIT`, seconds): exit 1, nothing written, "run the command again". A folder or disk that takes no lock: the write goes on as before.

## 0.2.5 (2026-11-23)

- Coordinator rules: while the person drives the coordinator over Remote Control, starting a session is refused; offer a desktop card or a subagent (`references/coordinator.md` synced from workbench 0.34.5).

## 0.2.4 (2026-11-21)

- Coordinator rules: every brief ends with a fixed questions line (`references/coordinator.md` synced from workbench 0.34.4).

## 0.2.3 (2026-11-21)

- Coordinator rules: each coordinator asks for its own sessions (`references/coordinator.md` synced from workbench 0.34.3).

## 0.2.2 (2026-11-20)

- Coordinator rules: a new first section, "The coordinator only coordinates", and lines on permission mode and undelivered messages (`references/coordinator.md` synced from workbench 0.34.2).

## 0.2.1 (2026-11-19)

- Coordinator rules: never run long work; pre-landing checks in a fresh session (`references/coordinator.md` synced from workbench 0.34.1).

## 0.2.0 (2026-11-18)

- `references/coordinator.md`: the shared coordinator rules, a synced copy of the workbench file, for the cenk-* coordinator skills to read via `$CENK_BASE/references/coordinator.md`. Not a skill: nothing loads it on its own.

## 0.1.0 (2026-11-15)

- First version: the shared profile reader and writer of the cenk plugins in one place (`lib/profile.py`), merged from the copies in cenk-jobs and cenk-overtime: same file format, compare-and-set, history, erase, settings only with `--yes`, no profile inside a case folder.
- The cenk folder: `CENK_HOME`, else `My Drive/cenk/`, else `~/.claude/cenk/`, with `profile.json`, `developer.json` and one subfolder per plugin. Old places (`CENK_PROFILE`, the cenk-workbench setting `profile_path`, `claude/profile.json`) are read with a note to move; `create` copies the old profile; `pin` sets `CENK_HOME` in the Claude settings after the person's yes.
- A SessionStart hook puts `CENK_BASE` in the session's environment for the plugins built on this one.
- The `profile` skill.
