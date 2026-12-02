# Changelog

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
