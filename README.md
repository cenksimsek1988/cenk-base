# cenk-base

The shared base of the cenk plugins for Claude Code (cenk-jobs, cenk-overtime and those to come). You do not use it on its own: a cenk plugin installs it as its parent, so that every cenk plugin reads and writes your own facts in one place, the same way.

## What it stores, and where

Everything the cenk plugins share lives in one folder, the **cenk folder**:

| Inside the cenk folder | What |
|---|---|
| `profile.json` | your profile: your own facts (name, contact, languages, people you name as referees or your lawyer, your jobs, the accounts you use) and the settings you chose for the cenk plugins |
| `profile.json.lock` | an empty file that stays: while one Claude session writes the profile, another waits, so no change is lost |
| `developer.json` | developer settings, only if you develop plugins |
| `<plugin>/` | one subfolder per cenk plugin that keeps its working data there |

Where the cenk folder is, first match wins:

1. the folder the environment variable `CENK_HOME` names (then nothing else is looked at);
2. `cenk/` in your Google Drive "My Drive" folder (Google Drive for desktop), when it holds `profile.json`;
3. `cenk/` in Claude's own config folder (`~/.claude/cenk/`), when it holds `profile.json`.

No profile yet: Claude asks where to create it, suggesting `My Drive/cenk/`, and after your yes sets `CENK_HOME` in your Claude settings so every cenk plugin finds it.

Moving from an older version: a profile at `My Drive/claude/profile.json`, `~/.claude/claude/profile.json` or the file `CENK_PROFILE` names is still read, and Claude offers to copy it to the cenk folder. The old file stays until you say to delete it.

## Settings

A setting is one key of a topic: `settings.<topic>.<key>` in your profile. Each topic comes with a key list that says what every key means, what it takes and its default, so Claude reads a setting with one command and gets its value or a clear error, never a guess. Ask "list my settings" to see them all, where each value comes from and what it overrides.

| Topic | Keys |
|---|---|
| `contact` | `email`, `phone`, `teams`, `whatsapp`, `linkedin` (unset: your profile's own), `preferred_channel` (one of email, phone, teams, whatsapp, linkedin; default email), `allowed_channels` (default email and phone) |
| `consent` | `required_to_apply` (Claude may tick a consent a form needs to send your application; default false), `optional` (mail, talent pools, sharing; default false) |

A cenk plugin may keep its own settings for its own folder (`cenk-settings.json` there): another address for work, say. They win over the profile's there only. `settings.common` keeps counting for every plugin, after a topic's own value.

Some settings are permissions: what Claude may do for you, off until you turn them on. Say "full mode" and Claude shows every permission and what it becomes, then turns them all on after your yes. A few stay off until you name them (the optional consents: mail, talent pools, sharing), and one a later version adds stays off until you turn it on. "Turn off full mode" turns them all off. Things no setting can allow are no setting at all: Claude never types a password or an ID number, solves a CAPTCHA or creates an account for you.

## What it holds itself

**No personal data.** The plugin is a script, a skill and a start-up hook; your profile is a file in your own Drive or on your computer. Who else sees it: [PRIVACY.md](PRIVACY.md).

## Using it

Say it in plain words: "show my profile", "where is my profile", "change my phone number in my profile", "erase my address", "move my profile". Claude asks before it changes a setting or your Claude settings, and never stores ID numbers, passwords or card numbers. After an erase, Claude tells you how to delete the earlier versions Google Drive keeps.

## Needs

Claude Code 2.1.284 or later, and Python 3 on your computer.

## For plugin developers

A plugin builds on it by declaring it in `dependencies` in its `plugin.json`:

- `"dependencies": [{ "name": "cenk-base", "marketplace": "cenk" }]` works both in the `cenk` catalog and in a plugin's own local marketplace (with the allowlist below); installing the plugin installs and enables cenk-base. In the same marketplace the plain `"cenk-base"` works too.
- In another marketplace, `{ "name": "cenk-base", "marketplace": "<cenk-base's marketplace>" }`: cenk-base is installed with it only when the plugin's `marketplace.json` has `"allowCrossMarketplaceDependenciesOn": ["<cenk-base's marketplace>"]` and that marketplace is added too; otherwise the plugin fails to load until cenk-base is installed.
- An installed plugin updated to a version that adds the dependency: `claude plugin update` does not install cenk-base, and the plugin fails to load until `claude plugin install <plugin>` runs again. Its set-up step checks this and re-runs the install or tells the person.

A plugin's own settings: one key list per topic, `setting-keys/<topic>.json` in its folder, the shape of [setting-keys/contact.json](setting-keys/contact.json), which uses every field but one (types `bool`, `choice`, `choices`, `text`). That one marks a permission, `"permission": "full"` or `"by-name"`, on a `bool` or a `choices` key whose default is off: see [setting-keys/consent.json](setting-keys/consent.json). It names that folder to every call (`--keys <folder>`, or `key_dirs=[...]` from Python) and its own main folder for the folder layer (`--folder <dir>`, `folder=`). From Python: `read_setting(load(), topic, key, key_dirs, folder)` gives the value or raises `ProfileError` (code 2: no such key; 1: a value the key does not take); `settings_report(...)` gives a set-up check every row and problem. A topic no loaded key list names is refused with exit 2 (since 0.4.0); `erase` still takes it away. `setting()`, the raw value, is gone since 0.5.0: use `read_setting`.

The start-up hook puts `CENK_BASE=<this plugin's folder>` into each session's environment, so a script run from the Bash tool can call `python -I "$CENK_BASE/lib/profile.py" get person.name`, or load it as a module by its path (see the top of [lib/profile.py](lib/profile.py)). Only Bash tool commands get `CENK_BASE`: not PowerShell tool commands on Windows, and not other hooks. A script that finds it missing says so plainly and names the cause: cenk-base not installed or enabled, its start-up hook failed (Claude Code shows no error for that), or a session started before it was; the fix is `claude plugin install <plugin>@<marketplace>` and a new session. Tests: `sh tests/run.sh`.

`references/coordinator.md` is the shared coordinator rules: a synced copy of the workbench file, made by the workbench's `scripts/sync-shared.sh` (never edit it here). cenk-* coordinator skills read it via `$CENK_BASE/references/coordinator.md`.

Privacy: [PRIVACY.md](PRIVACY.md). License: MIT.
