---
name: profile
description: "Read or change the person's shared cenk profile (own facts and settings for every cenk-* plugin). Use for \"show my profile\", \"where is my profile\", \"change my phone in my profile\", \"erase my address\", \"move my profile\". Never stores ID numbers or passwords."
---

# The shared profile

One JSON file, `profile.json`, in the cenk folder (default `<My Drive>/cenk/`, or the folder `CENK_HOME` names) holds the person's own facts (`person`, `private`, `contacts`, `employment`, `accounts`) and their settings (`settings.<plugin>`, `settings.common`). Each plugin's working data stays in its own place, never here.

Run every command as `python -I "${CLAUDE_PLUGIN_ROOT}/lib/profile.py" <command>` (`python3` where `python` is missing or opens the Store). In another plugin's script the same file is `"$CENK_BASE/lib/profile.py"`.

| Command | Does |
|---|---|
| `path` / `home` | the profile in use / the cenk folder |
| `get <key>` | one value; `[n]` picks a list item: `get person.languages[0].level` |
| `get <topic> <key>` | a setting's value, or its default: `get contact preferred_channel`. Exit 2: no such key (it names the nearest) |
| `list [<topic>]` | every setting: value, where it comes from, what it takes, its meaning; PROBLEM lines (exit 1) |
| `set <key> <value\|-> [--old <value>] [--yes]` | compare-and-set; `-` reads the value from stdin (use it for a private value). A setting takes plain words: `set settings.consent.required_to_apply yes --yes` |
| `erase <key> [--yes]` | the value and its history |
| `full [--off] [--yes]` | full mode: prints every permission and what it becomes; with `--yes`, sets them on (`--off`: all off). `list --permissions` shows them |
| `create [<folder>]` | a new profile, or a copy of an old one |
| `pin <folder> [--yes]` | sets `CENK_HOME` in the person's Claude settings |

## Rules

- Exit 3 means the file holds another value than `--old`: nothing was written. Show the person both values and ask which is right.
- `--yes` only after the person's yes in the chat for that exact change: every key under `settings`, and `pin` (it changes their Claude settings; Claude must restart).
- Full mode only when the person asks for it ("full mode", "allow everything"): run `full`, show them every line it prints, and run `full --yes` only after their yes to that list. One marked "set by its own name only" stays until they name it. Revoke one with `set <key> false --old true --yes` (a list: `none --old <its words now>`), all with `full --off --yes`, after their yes.
- A setting is read with `get <topic> <key>`, never from the file: the answer is its value or its listed default. A plugin's own command adds its own topics and its folder; there a change says where it applies: `--here` (that folder only) or `--common` (every cenk plugin), asked with the key and value.
- A value the person gave goes in at once, with `--old` set to what you read before; never a guess. A private value never goes on the command line: `set <key> - --old -` with `{"old": ..., "new": ...}` on stdin.
- Never store ID numbers, passwords, card or bank numbers, or anything about other people they did not give.
- No profile: ask where to create it, suggesting the folder the error names; run `create` after their answer, then ask before `pin` when the output says nothing finds it yet.
- A note that the profile is at an old place: ask the person to move it; `create` copies it, `pin` after their yes, and delete the old file only after they say so.
- After `erase`, pass on the note about the cloud drive's earlier versions.
- Show values only to the person; never write them into logs, commit messages or another plugin's files.

End by saying what changed and where, or that nothing did.
