# cenk-base

The shared base of the cenk plugins for Claude Code (cenk-jobs, cenk-overtime and those to come) and of the cenk-workbench, which builds them. You do not use it on its own: a cenk plugin installs it as its parent, so that every cenk plugin reads and writes your own facts in one place, the same way, and keeps its records by the same rules.

It holds code and rules, never your data: where the profile and the records live, how they are read and written, and the checks that keep them in shape.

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

## When the computer stops answering

`tools/load-watch.ps1` (Windows) logs the computer's load every few seconds to a CSV in %TEMP%, so a freeze while Claude sessions work can be looked at afterwards. Start it in its own PowerShell window before the step that froze the computer: `powershell -ExecutionPolicy Bypass -File <cenk-base>/tools/load-watch.ps1 -Brake`. With `-Brake` it stops only the known heavy test runs when memory or the process count crosses its limit, never a Claude session or an app of yours. The coordinator rules' "Load on one computer" keep the number of working sessions down (`CENK_MAX_ACTIVE_SESSIONS`, default 2).

## Needs

Claude Code 2.1.284 or later, and Python 3 on your computer.

## For plugin developers

A plugin builds on it by declaring it in `dependencies` in its `plugin.json`:

- `"dependencies": [{ "name": "cenk-base", "marketplace": "cenk" }]` works both in the `cenk` catalog and in a plugin's own local marketplace (with the allowlist below); installing the plugin installs and enables cenk-base. In the same marketplace the plain `"cenk-base"` works too.
- In another marketplace, `{ "name": "cenk-base", "marketplace": "<cenk-base's marketplace>" }`: cenk-base is installed with it only when the plugin's `marketplace.json` has `"allowCrossMarketplaceDependenciesOn": ["<cenk-base's marketplace>"]` and that marketplace is added too; otherwise the plugin fails to load until cenk-base is installed.
- An installed plugin updated to a version that adds the dependency: `claude plugin update` does not install cenk-base, and the plugin fails to load until `claude plugin install <plugin>` runs again. Its set-up step checks this and re-runs the install or tells the person.

A plugin's own settings: one key list per topic, `setting-keys/<topic>.json` in its folder, the shape of [setting-keys/contact.json](setting-keys/contact.json), which uses every field but one (types `bool`, `choice`, `choices`, `text`). That one marks a permission, `"permission": "full"` or `"by-name"`, on a `bool` or a `choices` key whose default is off: see [setting-keys/consent.json](setting-keys/consent.json). It names that folder to every call (`--keys <folder>`, or `key_dirs=[...]` from Python) and its own main folder for the folder layer (`--folder <dir>`, `folder=`). From Python: `read_setting(load(), topic, key, key_dirs, folder)` gives the value or raises `ProfileError` (code 2: no such key; 1: a value the key does not take); `settings_report(...)` gives a set-up check every row and problem. A topic no loaded key list names is refused with exit 2 (since 0.4.0); `erase` still takes it away. `setting()`, the raw value, is gone since 0.5.0: use `read_setting`.

The start-up hook puts `CENK_BASE=<this plugin's folder>` into each session's environment, so a script run from the Bash tool can call `python -I "$CENK_BASE/lib/profile.py" get person.name`, or load it as a module by its path (see the top of [lib/profile.py](lib/profile.py)). Only Bash tool commands get `CENK_BASE`: not PowerShell tool commands on Windows, and not other hooks. A script that finds it missing says so plainly and names the cause: cenk-base not installed or enabled, its start-up hook failed (Claude Code shows no error for that), or a session started before it was; the fix is `claude plugin install <plugin>@<marketplace>` and a new session. Tests: `sh tests/run.sh`.

### The chain: what a child gets, and how it stays current

A plugin gets its parents' rules, code and tools by declaring them, and copies nothing. A change in a parent then reaches every plugin built on it with no change there.

- **Common rules:** [rules/common.md](rules/common.md) holds what every cenk plugin shares, in use and in development. A skill of the child reads it at its start (`cat "$CENK_BASE/rules/common.md"`); the workbench puts it into each session itself. A rule only one plugin needs stays in that plugin, and one only development needs stays in the workbench or in that plugin's own dev plugin.
- **Before a push:** `python -I "$CENK_BASE/lib/chain.py" check . --base origin/main` in the child. It fails when the marketplace does not allow every ancestor's catalog (Claude Code then leaves that parent out of an install and says nothing), when a text or code of a parent is copied, and when files changed without a higher version. A comment `chain: allow <reason>` excuses a copy up to the next empty line.
- **On a computer:** `python -I lib/chain.py update` brings every installed plugin of the chain to its newest version, parents first; `claude plugin update <child>` alone leaves the parents where they are. `follow --yes` turns on background updates, which Claude Code keeps off for every catalog but Anthropic's; ask the person first. A private catalog also needs a git sign-in that asks nothing (`gh auth login`, then `gh auth setup-git`).
- **A change that breaks a child:** `python -I lib/chain.py downstream . [--chain <chain.json>] [--src <folder of checkouts>]` runs the checks of the plugins in [chain.json](chain.json) against this checkout. [The workflow](.github/workflows/chain.yml) does it on every pull request and push, and only a main that all of them pass becomes the branch `stable`, which the catalog installs. Private plugins stand in the workbench's own list, and its pre-push check runs them.
- **Taking something away:** add the new beside the old, move the children, then take the old away in a later version.

### Records: the data design and the data map

`references/data-design.md` is the rules every cenk plugin and the workbench follow for the records a plugin keeps in the person's folder: one home per fact, two sources joined by a rule the person names, an index plus one detail file per item, a byte budget on every file each run reads, and structures that grow by addition. Nothing loads it into a session: a plugin's plan, review and plugin check read it when a record changes.

A plugin that keeps records declares them in `data-map.json` at its root, and `lib/datamap.py` checks both the map and a folder:

```sh
python -I "$CENK_BASE/lib/datamap.py" lint data-map.json
python -I "$CENK_BASE/lib/datamap.py" check data-map.json --root <records folder> [--at <file name>=<path>]...
```

`check` prints counts per check id (`twice`, `undeclared-key`, `oversize`, `orphan-detail`, ...) and the map's own names, never a value or an id; exit 1 on a fault. A known duplicate is listed in the map's `twice`, with why and what ends it, and counted apart.

### The source guard

A plugin is changed only by a session opened in its own repository. `hooks/source-guard.py`, a PreToolUse hook, denies every other session a write into any folder Claude Code loads a plugin from: each installed plugin's folder, each local marketplace's repository (a plugin loaded in place) and Claude Code's plugin cache. It sees Edit, Write and the like by their path, and Bash and PowerShell commands that write there (redirections, cp, mv, rm, sed -i, git's writing subcommands, inline code that names the folder, a cd into it). Reading stays free. Every plugin built on cenk-base gets it, so the rule is defined once. The detection itself is `lib/writes.py`, which the workbench's plan gate uses too: one parser for every guard that asks "does this call write there". A script that writes into a plugin folder it does not name on its command line is not seen. Without Python, or on an error of its own, the guard lets the call through.

### Coordinator rules

`references/coordinator.md` is the source of the shared coordinator rules (since 0.6.0; until then a copy of the workbench's). cenk-* coordinator skills and the workbench's session skills read it via `$CENK_BASE/references/coordinator.md`; change it here only.

Privacy: [PRIVACY.md](PRIVACY.md). License: MIT.
