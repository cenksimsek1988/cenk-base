"""The person's profile: one JSON file with their own facts (person, private, contacts, employment, accounts) and the
settings they chose (settings.<topic>, settings.common), shared by every cenk-* plugin. Each plugin keeps its own
working data apart, in its own subfolder of the cenk folder or wherever it says; only the person's own facts go here.

The cenk folder holds everything the cenk-* plugins share, with fixed names inside: profile.json (this file),
developer.json (developer settings) and one subfolder per plugin. Where it is, first match wins:
  1. the environment variable CENK_HOME names the folder; when it is set, nothing else is looked at;
  2. cenk/ in a Google Drive "My Drive" folder holding cenk/profile.json: <letter>:\\My Drive for C to Z on Windows,
     ~/Library/CloudStorage/GoogleDrive-*/My Drive sorted by name on a Mac;
  3. cenk/ in the Claude config folder (CLAUDE_CONFIG_DIR, else ~/.claude) holding cenk/profile.json;
  4. old installs only, read so the profile can move: the file CENK_PROFILE names, the cenk-workbench setting
     profile_path, claude/profile.json in a "My Drive" folder, then in the Claude config folder. Reading one prints a
     note to move it; set and erase refuse it; create copies it to the new place.
None found: nothing is written. The session asks the person where to create it, suggesting the first "My Drive"
folder's cenk/ (else the Claude config folder's cenk/), runs create after their answer, then pin after their yes.

python -I profile.py [--keys <folder>]... [--folder <dir>] <command>      (python3 where python is not there)
  home                               the cenk folder in use, else the one suggested for a new profile
  path                               the profile in use, or nothing
  get <topic> <key>                  a listed setting's value: true or false, a word, words joined by ", ", a line of
                                     text, none for no value. Unset: the listed default. Example: get contact
                                     preferred_channel. A key its topic's list does not name: exit 2, naming the
                                     nearest; a held value the key does not take: exit 1; a topic no loaded list
                                     names: exit 2. get settings.<topic>.<key> is the same; get
                                     settings.common.<key> gives the profile's raw value there
  get <key>                          one value: a string as it is, anything else as JSON; [n] picks a list item.
                                     Example: get person.languages[0].level
  list [<topic>] [--json] [--permissions]
                                     every listed setting: its value, where it comes from and what it overrides, what
                                     it takes, its meaning and who reads it; then NOTE and PROBLEM lines (a topic or
                                     key set that no list names, a value its key does not take). Exit 1 with a
                                     PROBLEM.
                                     --permissions: the permissions only
  set <key> <value|-> [--old <value>] [--yes] [--here|--common]
                                     compare-and-set: writes only when the file holds the --old value there (absent
                                     when --old is not given); - reads the value or the --old value from stdin, for
                                     a private value; with - for both, stdin holds {"old": <json>, "new": <json>}.
                                     A listed setting is checked against its key list and typed as plain words: yes,
                                     no, true, false; a word; words with commas, or none; a line of text. Anything
                                     else is JSON. Example: set settings.consent.required_to_apply yes --yes;
                                     set person.phone '"+1 555 0100"'
  erase <key> [--yes] [--here|--common]
                                     the value and every trace of it in history
  full [--off] [--yes] [--here|--common]
                                     full mode: every permission on in one write (true, or every allowed word), after
                                     the person's yes to the list it prints; one set only by its own name stays. Without
                                     --yes it prints the list, writes nothing and exits 1. --off: every permission back
                                     to off. One a later version adds stays off until it is set
  create [<folder>]                  a new profile.json in the folder the person chose (default: the suggested one);
                                     a copy of the old profile when only an old place holds one. Refused when a
                                     profile exists, inside a case folder, and when CENK_HOME names another folder
  pin <folder> [--yes]               sets CENK_HOME to the folder in the env block of <Claude config folder>/
                                     settings.json, keeping everything else there; only with --yes, after the person's
                                     yes, because it changes their Claude settings. Claude Code reads it at its next start
  --help                             this text
Exit: 0 done (or nothing to change), 1 refused (no profile, unreadable, a key not found, a setting without --yes,
another session writing, a held value its key does not take, a broken key list), 2 bad arguments (a topic or key no
key list names, a value its key does not take), 3 the file holds another value than --old says: nothing was written;
show the person both values and ask which is right.

Settings. Each topic is the section settings.<topic>; its keys are listed in a key list, setting-keys/<topic>.json,
with each key's type (bool, choice, choices, text), allowed words, default, profile fact, one-line meaning and the
plugins that read it. cenk-base lists contact and consent; a plugin lists its own topics in its own setting-keys
folder and names it with --keys (from Python: key_dirs). Two layers: a plugin's own main folder may hold
cenk-settings.json, the same shape, for that folder only (another address for work, say); the plugin names the folder
with --folder (from Python: folder). get reads, first match wins: that file's settings.<topic>, the profile's
settings.<topic>, the profile's settings.common, the key's profile fact, the listed default. With a folder named, a
setting's set or erase says where it applies: --here (that folder only) or --common (the profile, every cenk plugin).
A topic no loaded key list names is refused (exit 2) by get <topic> <key>, get settings.<topic>.<key> and set;
erase still takes it away, and get settings.<topic> still prints the raw section. A key of settings.common that no
loaded list names is still written, with a line on stderr. From Python: read_setting,
settings_report (setting, the raw value, is deprecated since 0.4.0). A key list marks a permission, what a session may
do for the person, with "permission": "full" (full sets it) or "by-name" (set by its own name only); a permission's
default is off.
Nothing a setting cannot allow is a key: a password, an ID number, a CAPTCHA, a new account.

A key under settings decides what sessions may do: set and erase change one only with --yes, given after the person's
yes for that key, value and layer in the chat. Without it they write nothing, exit 1 and print the key, the old and
the new value to ask about.

Keys are dotted parts of letters, digits, - and _ (contacts.referee-sam.email). set and erase read the file right
before writing, keep each replaced value in history as {date, field, old, new}, and replace the file through a
temporary file in the same folder, so a reader never sees half a file.

One writer at a time: set, erase and create hold the operating system's lock on profile.json.lock beside the profile
from the read to the replace, so two sessions never write over each other's change. The empty lock file stays; the
system frees a killed writer's lock. A lock another session still holds after 10 s (CENK_BASE_LOCK_WAIT, seconds):
exit 1, nothing written; run the command again. A writer that was killed leaves its temporary copy of the profile
(.profile.json.<pid>.<ms>.tmp); the next set, erase or create removes it. On some cloud drives (Google Drive for
desktop) a replace leaves a moment with no file at all: a read or a write that finds no profile, or no folder's
cenk-settings.json, while its lock file is there waits for that lock and looks again.

From another plugin's script (the SessionStart hook of cenk-base sets CENK_BASE to its folder; the stdlib has a module
named profile, so load this one by its path):
  spec = importlib.util.spec_from_file_location("cenk_profile", os.path.join(os.environ["CENK_BASE"], "lib", "profile.py"))
  cenk_profile = importlib.util.module_from_spec(spec); spec.loader.exec_module(cenk_profile)
Standard library only.
"""
import contextlib
import datetime
import difflib
import errno
import json
import os
import re
import shutil
import sys
import time

HOME_ENV = "CENK_HOME"
OLD_ENV = "CENK_PROFILE"
LOCK_ENV = "CENK_BASE_LOCK_WAIT"
FOLDER = "cenk"
PROFILE = "profile.json"
DEVELOPER = "developer.json"
OLD_RELATIVE = os.path.join("claude", "profile.json")
PART = re.compile(r"^([A-Za-z0-9_-]+)((?:\[\d+\])*)$")
FORBIDDEN = {"__proto__", "constructor", "prototype"}
ABSENT = object()  # no value at a key
BOM = chr(0xFEFF)  # a byte-order mark some editors put before JSON
# Windows locks a byte, and a locked byte cannot be read: the byte locked is far past the empty lock file's end, so a
# copy, a backup or the sync client reads the lock file while it is held.
LOCK_AT = 1 << 30
REFUSED = {errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK, errno.EDEADLK}  # another process holds the lock
HELD = {}  # a profile's path, case folded: [how many times this process holds its lock, the open fd; None: no lock]
TEMP_AGE = 60.0  # seconds after which a temporary copy counts as left over, where no lock says so (see sweep)
KEYS_DIR = "setting-keys"  # in a plugin's folder: one <topic>.json per topic, the keys it may hold
FOLDER_FILE = "cenk-settings.json"  # in a plugin's own main folder: the settings of that folder only
TYPES = ("bool", "choice", "choices", "text")
NONE = "none"  # how "no value" prints and is typed: an empty choices list, a text that is not set
NAME = re.compile(r"^[A-Za-z0-9_-]+$")
WORDS = {"yes": True, "true": True, "no": False, "false": False}
LIST_FIELDS = {"topic", "about", "keys"}
KEY_FIELDS = {"type", "allowed", "default", "fact", "meaning", "read_by", "permission"}
# A permission: what a session may do for the person. "full": the full command sets it on (true, or every allowed
# word); "by-name": listed with the permissions, set only by its own name. Its default is off: false, or no word.
PERMISSIONS = ("full", "by-name")
COMMON = "common"  # the profile's settings.common: read for every topic after the topic's own section


class ProfileError(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


class NotTaken(ProfileError):
    """A setting holds a value its key does not take."""


def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def read_json(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def same_file(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def drive_roots():
    """The Google Drive "My Drive" folders on this computer, in lookup order."""
    if sys.platform == "win32":
        candidates = [f"{chr(code)}:\\My Drive" for code in range(ord("C"), ord("Z") + 1)]
    elif sys.platform == "darwin":
        storage = os.path.join(os.path.expanduser("~"), "Library", "CloudStorage")
        try:
            candidates = [os.path.join(storage, e, "My Drive") for e in sorted(os.listdir(storage))
                          if e.startswith("GoogleDrive-")]
        except OSError:
            candidates = []
    else:
        candidates = []
    return [root for root in candidates if os.path.isdir(root)]


def workbench_profile_path(claude_dir):
    """The old cenk-workbench setting profile_path, or ''."""
    if "CLAUDE_PLUGIN_OPTION_PROFILE_PATH" in os.environ:
        return os.environ["CLAUDE_PLUGIN_OPTION_PROFILE_PATH"].strip()
    try:
        options = read_json(os.path.join(claude_dir, "settings.json"))["pluginConfigs"]["cenk-workbench@cenk-workbench"]
        return str((options.get("options") or {}).get("profile_path") or "").strip()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""


def locate(roots=None, claude_dir=None):
    """{home, path, scope, old, suggested}. home is the cenk folder in use (else the suggested one); path the profile
    found, else None; scope env, cloud, computer, or for an old install old-env, old-setting, old-cloud, old-computer;
    old is True for those. suggested is the folder for a new profile. roots and claude_dir replace the computer's own
    drive folders and Claude config folder (tests pass made-up ones)."""
    named = os.path.expanduser(os.environ.get(HOME_ENV, "").strip())
    if named:
        home = os.path.abspath(named)
        return {"home": home, "path": os.path.join(home, PROFILE), "scope": "env", "old": False, "suggested": home}
    claude_dir = config_dir() if claude_dir is None else claude_dir
    roots = drive_roots() if roots is None else [r for r in roots if os.path.isdir(r)]
    suggested = os.path.join(roots[0], FOLDER) if roots else os.path.join(claude_dir, FOLDER)
    places = [(os.path.join(root, FOLDER), "cloud") for root in roots] + [(os.path.join(claude_dir, FOLDER), "computer")]
    for home, scope in places:
        if present(os.path.join(home, PROFILE)):
            return {"home": home, "path": os.path.join(home, PROFILE), "scope": scope, "old": False,
                    "suggested": suggested}
    old = [(os.environ.get(OLD_ENV, "").strip(), "old-env"), (workbench_profile_path(claude_dir), "old-setting")]
    old += [(os.path.join(root, OLD_RELATIVE), "old-cloud") for root in roots]
    old.append((os.path.join(claude_dir, OLD_RELATIVE), "old-computer"))
    for path, scope in old:
        if path and os.path.exists(path):
            return {"home": suggested, "path": path, "scope": scope, "old": True, "suggested": suggested}
    return {"home": suggested, "path": None, "scope": None, "old": False, "suggested": suggested}


def home(**where):
    """The cenk folder in use, else the one suggested for a new profile."""
    return locate(**where)["home"]


def plugin_folder(plugin, **where):
    """A plugin's own subfolder of the cenk folder (not created here)."""
    return os.path.join(home(**where), plugin)


def load(**where):
    """{home, path, scope, old, suggested, exists, data, error}: data is {} without a readable profile."""
    found = locate(**where)
    if not found["path"] or not present(found["path"]):
        return dict(found, exists=False, data={}, error=None)
    try:
        data = read_settled(found["path"])
    except (OSError, ValueError) as e:
        return dict(found, exists=True, data={}, error=str(e))
    if not isinstance(data, dict):
        return dict(found, exists=True, data={}, error="not a JSON object")
    return dict(found, exists=True, data=data, error=None)


def missing_message(profile):
    if profile["scope"] == "env":
        return (f"No profile at {profile['path']}, the folder {HOME_ENV} names: nothing was read or written. Ask the "
                f"person whether to create it there; then: profile.py create {profile['home']}.")
    return (f"No profile yet: nothing was read or written. Ask the person where to create it, suggesting "
            f"{profile['suggested']}; then: profile.py create <folder>.")


def move_message(profile):
    return (f"The profile is at an old place ({profile['path']}, found by {profile['scope']}). Ask the person to move "
            f"it to {profile['suggested']}: profile.py create copies it there, then pin after their yes.")


def setting(profile, key, default=None, plugin="common"):
    """Deprecated since 0.4.0, kept because plugins of today still require the name; a later version removes it. Use
    read_setting. A setting's raw value, unchecked: settings.<plugin>, then settings.common, then the default."""
    settings = (profile.get("data") or {}).get("settings") or {}
    for section in (plugin, "common"):
        values = settings.get(section)
        if isinstance(values, dict) and key in values:
            return values[key]
    return default


def text_of(value):
    """A value as a setting is printed: a string as it is, a list joined by ", "."""
    if isinstance(value, list):
        return ", ".join("" if v is None else text_of(v) for v in value)
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def parse_key(key, indexes):
    """'person.languages[0].level' -> ['person', 'languages', 0, 'level']; [n] only where indexes is true."""
    parts = []
    for piece in str(key or "").split("."):
        match = PART.match(piece)
        if not match or match.group(1) in FORBIDDEN or (match.group(2) and not indexes):
            raise ProfileError(f'Bad key "{key}": use dotted names of letters, digits, - and _'
                               + (", and [n] for a list item" if indexes else "")
                               + ". Example: contacts.referee-sam.email", 2)
        parts.append(match.group(1))
        parts += [int(n) for n in re.findall(r"\d+", match.group(2))]
    return parts


def writable_key(key):
    parts = parse_key(key, False)
    if parts[0] == "history":
        raise ProfileError("history is written by set and erase only.", 2)
    return parts


def is_setting(parts):
    return parts[0] == "settings"


def same(a, b):
    """Equal JSON values, whatever the order of an object's keys; ABSENT equals only ABSENT."""
    if a is ABSENT or b is ABSENT:
        return a is b
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def shown(value):
    return "nothing" if value is ABSENT else json.dumps(value, ensure_ascii=False)


def ask_first(key, old, new, layer=None):
    """The refusal for a settings change without the person's yes: the key and both values, to show them. layer: where
    the change applies, said when a folder's settings are in play ("this folder only (<file>)")."""
    applies = f" for {layer}" if layer else ""
    where = "where it applies, " if layer else ""
    return ProfileError(f"{key} is a setting{applies}: nothing was written. Ask the person first, showing the key, "
                        f"{where}the old value ({shown(old)}) and the new one ({shown(new)}); after their yes, run "
                        "again with --yes.", 1)


def readable(**where):
    """The loaded profile, or ProfileError when there is none or it cannot be read."""
    profile = load(**where)
    if not profile["exists"]:
        raise ProfileError(missing_message(profile), 1)
    if profile["error"]:
        raise ProfileError(f"The profile {profile['path']} cannot be read ({profile['error']}). Tell the person.", 1)
    return profile


def read_for_write(**where):
    profile = readable(**where)
    if profile["old"]:
        raise ProfileError("Nothing was written. " + move_message(profile), 1)
    data = profile["data"]
    if "history" in data and not isinstance(data["history"], list):
        raise ProfileError(f"history in {profile['path']} is not a list: nothing was written. Tell the person.", 1)
    return profile["path"], data


def read_folder_for_write(file):
    """(file, data) of a folder's cenk-settings.json for a write: {} when it is not there yet (the write makes it)."""
    if not os.path.isdir(os.path.dirname(file)):
        raise ProfileError(f"The folder {os.path.dirname(file)} is not there: nothing was written.", 1)
    if not os.path.exists(file):
        return file, {}
    try:
        data = read_json(file)
    except (OSError, ValueError) as e:
        raise ProfileError(f"{file} cannot be read ({e}): nothing was written. Tell the person.", 1)
    if not isinstance(data, dict):
        raise ProfileError(f"{file} is not a JSON object: nothing was written. Tell the person.", 1)
    if "history" in data and not isinstance(data["history"], list):
        raise ProfileError(f"history in {file} is not a list: nothing was written. Tell the person.", 1)
    return file, data


def file_for_write(parts, file, **where):
    """(path, data) a write changes: the profile, or with file a folder's cenk-settings.json, which holds settings
    only."""
    if not file:
        return read_for_write(**where)
    if not is_setting(parts):
        raise ProfileError("Only a setting has a value for one folder: a fact about the person goes into the profile.",
                           2)
    return read_folder_for_write(file)


def write_atomic(path, data):
    """A temporary file in the same folder, renamed over the profile. A cloud drive's sync can hold the file for a
    moment: the rename is tried up to 4 times, 0.2 s apart. history goes last."""
    ordered = {k: v for k, v in data.items() if k != "history"}
    if "history" in data:
        ordered["history"] = data["history"]
    text = json.dumps(ordered, ensure_ascii=False, indent=2) + "\n"
    temp = os.path.join(os.path.dirname(path), f".{os.path.basename(path)}.{os.getpid()}.{int(time.time() * 1000)}.tmp")
    try:
        with open(temp, "xb") as f:
            f.write(text.encode("utf-8"))
        if os.path.exists(path):
            shutil.copymode(path, temp)  # keep the file's own permissions
        for attempt in range(1, 5):
            try:
                os.replace(temp, path)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.2)
    except OSError as e:
        try:
            os.remove(temp)
        except OSError:
            pass
        raise ProfileError(f"{path} could not be written ({e}); it is unchanged.", 1)


def lock_wait():
    """Seconds a writer waits for another's write: CENK_BASE_LOCK_WAIT, a number over 0 (a test's shorter wait), else
    10. A write holds the lock for milliseconds."""
    try:
        given = float(os.environ.get(LOCK_ENV) or 10)
    except ValueError:
        return 10.0
    return given if 0 < given < 86400 else 10.0


def os_lock(fd):
    """The operating system's lock on the open lock file, without waiting: OSError when it is refused."""
    if os.name == "nt":
        import msvcrt
        os.lseek(fd, LOCK_AT, 0)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def os_unlock(fd):
    try:
        if os.name == "nt":
            import msvcrt
            os.lseek(fd, LOCK_AT, 0)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass  # the close below frees it
    try:
        os.close(fd)
    except OSError:
        pass


def no_lock(path, error):
    """None, after one line on stderr: where no lock can be taken, the write goes on without it, as before 0.2.6, and
    says so, naming the lock file and the reason. Google Drive for desktop takes the lock."""
    print(f"No lock on {path}.lock ({error.strerror or error}): going on without it; a session writing at the same "
          "time may lose a change.", file=sys.stderr)
    return None


def take_lock(path):
    """The open fd of <path>.lock, locked; None when the folder or the disk takes no lock (see no_lock): the write then
    goes on without it, and says itself what is wrong with a folder it cannot write. A lock another session still
    holds after lock_wait() seconds: ProfileError, code 1."""
    try:
        fd = os.open(path + ".lock", os.O_CREAT | os.O_RDWR)
    except OSError as e:
        return no_lock(path, e)
    end = time.monotonic() + lock_wait()
    while True:
        try:
            os_lock(fd)
            return fd
        except OSError as e:
            if e.errno not in REFUSED:  # a disk that takes no file lock
                os_unlock(fd)
                return no_lock(path, e)
        if time.monotonic() >= end:
            os_unlock(fd)
            raise ProfileError(f"{path} is being written by another session: nothing was written. Run the command "
                               "again.", 1)
        time.sleep(0.05)


@contextlib.contextmanager
def locked(path):
    """One writer of the profile at a time, from its read to its replace, so the later of two writers never puts back
    an older copy (before 0.2.6: 2 writers, 40 sets each on different keys, about 40 of 80 kept). The lock is the
    operating system's on <path>.lock beside the profile, an empty file that stays: removing it would let a writer
    waiting on the old file and one that made a new file both hold "the" lock. The system frees it when its holder
    ends, killed or not. The same process may take it again inside. path None: nothing to lock."""
    if path is None:
        yield
        return
    key = os.path.normcase(os.path.abspath(path))
    if key in HELD:
        HELD[key][0] += 1
    else:
        HELD[key] = [1, take_lock(path)]
    try:
        yield
    finally:
        HELD[key][0] -= 1
        if not HELD[key][0]:
            fd = HELD.pop(key)[1]
            if fd is not None:
                os_unlock(fd)


def write_target(**where):
    """The profile a write locks, or None: none there, or one at an old place, which the read then refuses."""
    found = locate(**where)
    path = found["path"]
    return path if path and not found["old"] and present(path) else None


def present(path):
    """Whether a file cenk-base writes (the profile, a folder's cenk-settings.json) is at path. A replace on some cloud
    drives leaves a moment with no file at all (Google Drive for desktop, 2 Dec 2026: 3 of 53 reads made during writes
    found no profile; 0 of 45 on a local disk). A writer replaces only while it holds the lock on <path>.lock, so a
    look that finds no file but the lock file waits for that lock and looks again. No lock file: no writer, no wait."""
    if os.path.exists(path):
        return True
    if not os.path.exists(path + ".lock"):
        return False
    with locked(path):
        return os.path.exists(path)


def read_settled(path):
    """read_json(path); a file gone between the look and the read while its lock file is there (see present) is read
    again under that lock."""
    try:
        return read_json(path)
    except FileNotFoundError:
        if not os.path.exists(path + ".lock"):
            raise
    with locked(path):
        return read_json(path)


def sweep(path):
    """Removes the temporary copies a killed writer left beside the profile (.profile.json.<pid>.<ms>.tmp, made by
    write_atomic): each holds every value of the profile, and before 0.2.7 nothing removed one, not even erase. Called
    by a writer that holds the profile's lock, so none belongs to a live writer; where no lock could be taken, only a
    copy older than TEMP_AGE seconds goes. One that cannot be removed now (a sync client holds it open) stays for the
    next write. No other file is touched. Returns how many were removed."""
    folder, name = os.path.split(path)
    left_over = re.compile(r"^\." + re.escape(name) + r"\.\d+\.\d+\.tmp$", re.ASCII)  # the digits write_atomic writes
    held = HELD.get(os.path.normcase(os.path.abspath(path)), [0, None])[1] is not None
    removed = 0
    try:
        names = os.listdir(folder)
    except OSError:
        return 0
    for entry in names:
        if not left_over.match(entry):
            continue
        copy = os.path.join(folder, entry)
        try:
            if not held and time.time() - os.path.getmtime(copy) < TEMP_AGE:
                continue
            os.remove(copy)
            removed += 1
        except OSError:
            pass
    return removed


def get(key, **where):
    """The value at a key, or ABSENT. Raises ProfileError without a readable profile."""
    parts = parse_key(key, True)
    node = readable(**where)["data"]
    for part in parts:
        if isinstance(part, int):
            if not isinstance(node, list) or part >= len(node):
                return ABSENT
        elif not isinstance(node, dict) or part not in node:
            return ABSENT
        node = node[part]
    return node


def set_value(key, value, old=ABSENT, yes=False, file=None, layer=None, **where):
    """Compare-and-set: writes the value only when the file holds old at the key (ABSENT: no value there). A replaced
    value goes into history. Returns (path, changed); raises ProfileError with code 3 when the file holds another, and
    with code 1 for a change under settings without yes (the person's yes in the chat). file: a folder's
    cenk-settings.json to write instead of the profile (a setting only); layer: where the change applies, for the
    question to the person. The value itself is not checked here: main checks a setting against its key list."""
    parts = writable_key(key)
    with locked(file or write_target(**where)):
        path, data = file_for_write(parts, file, **where)
        sweep(path)
        parent = data
        for i, part in enumerate(parts[:-1]):
            if part not in parent:
                parent[part] = {}
            elif not isinstance(parent[part], dict):
                raise ProfileError(f"{'.'.join(parts[:i + 1])} is not an object: nothing was written.", 1)
            parent = parent[part]
        last = parts[-1]
        current = parent.get(last, ABSENT)
        if same(current, value):
            return path, False
        if not same(current, old):
            raise ProfileError(f"{key} holds {shown(current)}, not {shown(old)}: nothing was written. Show the "
                               "person both values and ask which is right.", 3)
        if is_setting(parts) and not yes:
            raise ask_first(key, current, value, layer)
        parent[last] = value
        if current is not ABSENT:
            data.setdefault("history", []).append(
                {"date": datetime.date.today().isoformat(), "field": key, "old": current, "new": value})
        write_atomic(path, data)
        return path, True


def get_in(obj, parts):
    """The value at parts inside obj (dotted names only), or ABSENT."""
    for part in parts:
        if not isinstance(obj, dict) or part not in obj:
            return ABSENT
        obj = obj[part]
    return obj


def remove_at(obj, parts):
    """Deletes the value at parts inside obj; True when there was one."""
    node = obj
    for part in parts[:-1]:
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    if not isinstance(node, dict) or parts[-1] not in node:
        return False
    del node[parts[-1]]
    return True


def erase(key, yes=False, file=None, layer=None, **where):
    """Removes the value and every trace of it in history: entries for the key or a key under it, and the erased part
    inside entries recorded on a parent key (dropped when nothing else changed). Returns (path, changed). A key under
    settings is erased only with yes (the person's yes in the chat); without it, ProfileError with code 1. file and
    layer: as for set_value."""
    parts = writable_key(key)
    with locked(file or write_target(**where)):
        path, data = file_for_write(parts, file, **where)
        sweep(path)  # also when the key is not there: a left-over copy may still hold its value
        current = get_in(data, parts)
        changed = remove_at(data, parts)
        if "history" in data:
            kept = []
            for entry in data["history"]:
                field = entry.get("field") if isinstance(entry, dict) and isinstance(entry.get("field"), str) else ""
                if field == key or field.startswith(key + "."):
                    changed = True
                    continue
                if field and key.startswith(field + "."):
                    rest = key[len(field) + 1:].split(".")
                    scrubbed = any([remove_at(entry, [side, *rest]) for side in ("old", "new")])
                    if scrubbed:
                        changed = True
                        if same(entry.get("old", ABSENT), entry.get("new", ABSENT)):
                            continue
                kept.append(entry)
            data["history"] = kept
        if changed and is_setting(parts) and not yes:
            raise ask_first(key, current, ABSENT, layer)
        if changed:
            write_atomic(path, data)
        return path, changed


def set_many(changes, yes=False, file=None, layer=None, **where):
    """Several settings in one write, each compare-and-set: changes [(key, old, new)], keys under settings, old the
    value read before (ABSENT: none). Every key is checked before anything is written: one that holds another value
    than its old is ProfileError code 3 and nothing is written; without yes, code 1. A replaced value goes into
    history, one line per key. file and layer: as for set_value. Returns (path, how many changed). The values are not
    checked here, as in set_value: main checks each against its key list (full takes them from it)."""
    if not yes:
        raise ProfileError(f"{len(changes)} settings{' for ' + layer if layer else ''}: nothing was written. Ask the "
                           "person first, showing each key with its old and new value; after their yes, run again "
                           "with --yes.", 1)
    with locked(file or write_target(**where)):
        path, data = file_for_write(["settings"], file, **where)
        sweep(path)
        planned = []
        for key, old, new in changes:
            parts = writable_key(key)
            if not is_setting(parts):
                raise ProfileError(f"{key} is not a setting: nothing was written.", 2)
            node = data
            for i, part in enumerate(parts[:-1]):
                node = node.get(part, {}) if isinstance(node, dict) else None
                if not isinstance(node, dict):
                    raise ProfileError(f"{'.'.join(parts[:i + 1])} is not an object: nothing was written.", 1)
            current = node.get(parts[-1], ABSENT)
            if not same(current, old):
                raise ProfileError(f"{key} holds {shown(current)}, not {shown(old)}: nothing was written. Another "
                                   "session changed it; show the person the list again.", 3)
            planned.append((key, parts, current, new))
        today = datetime.date.today().isoformat()
        for key, parts, current, new in planned:
            parent = data
            for part in parts[:-1]:
                parent = parent.setdefault(part, {})
            parent[parts[-1]] = new
            if current is not ABSENT:
                data.setdefault("history", []).append({"date": today, "field": key, "old": current, "new": new})
        if planned:
            write_atomic(path, data)
        return path, len(planned)


def cloud_note(path):
    """What the person still has to do after an erase: a cloud drive keeps earlier versions of the file."""
    norm = path.replace("\\", "/")
    if "/My Drive/" in norm or "/GoogleDrive-" in norm:
        return ("Google Drive keeps the earlier versions of this file for up to 30 days, and they still hold the "
                "erased value. After the person's yes (they cannot be restored), they delete them: drive.google.com, "
                "signed in to the account that holds the profile, right-click the file, File information, Manage "
                "versions, delete every version except the current one.")
    if "/OneDrive" in norm:
        return ("OneDrive keeps earlier versions of this file, and they still hold the erased value. After the "
                "person's yes, they delete them in the file's Version history.")
    return ""


def case_folder_of(path):
    """The cenk-overtime case folder holding path (a folder with master.sqlite, or an evidence folder <case>-evidence,
    shared with lawyers), or None."""
    folder = os.path.abspath(path)
    while True:
        if os.path.exists(os.path.join(folder, "master.sqlite")) or os.path.basename(folder).endswith("-evidence"):
            return folder
        parent = os.path.dirname(folder)
        if parent == folder:
            return None
        folder = parent


def folder_of(path):
    """A folder argument; a path ending in profile.json stands for its folder."""
    path = os.path.abspath(path)
    return os.path.dirname(path) if os.path.basename(path).lower() == PROFILE else path


def create(folder=None, **where):
    """A new profile.json in folder (default: the suggested one): empty, or a copy of the old profile when only an
    old place holds one. Refuses when a profile exists already, inside a case folder, and when CENK_HOME names
    another folder. Returns (path, copied from or None, found by the lookup without pin)."""
    profile = load(**where)
    if profile["exists"] and not profile["old"]:
        raise ProfileError(f"A profile exists already at {profile['path']}: nothing was created.", 1)
    if profile["old"] and profile["error"]:
        raise ProfileError(f"The old profile {profile['path']} cannot be read ({profile['error']}): nothing was "
                           "created. Tell the person.", 1)
    folder = folder_of(folder or profile["suggested"])
    path = os.path.join(folder, PROFILE)
    if os.path.exists(path):
        raise ProfileError(f"{path} exists already: nothing was created.", 1)
    case = case_folder_of(folder)
    if case:
        raise ProfileError(f"{folder} is inside the case folder {case}: nothing was created. The profile holds the "
                           f"person's own facts and stays out of every case; suggest {profile['suggested']}.", 1)
    named = os.path.expanduser(os.environ.get(HOME_ENV, "").strip())
    if named and not same_file(named, folder):
        raise ProfileError(f"{HOME_ENV} names {named}, not {folder}: nothing was created. Ask the person which is "
                           f"right; pin changes {HOME_ENV}.", 1)
    os.makedirs(folder, exist_ok=True)
    with locked(path):
        if os.path.exists(path):  # another session created it since the check above
            raise ProfileError(f"{path} exists already: nothing was created.", 1)
        sweep(path)
        write_atomic(path, profile["data"] if profile["old"] else {})
    found = locate(**where)
    return path, (profile["path"] if profile["old"] else None), bool(found["path"]) and same_file(found["path"], path)


def pin(folder, yes=False, claude_dir=None):
    """Sets CENK_HOME to folder in the env block of the Claude settings.json, keeping every other key. Only with yes:
    it changes the person's Claude settings. Returns (settings file, changed)."""
    claude_dir = config_dir() if claude_dir is None else claude_dir
    settings = os.path.join(claude_dir, "settings.json")
    folder = folder_of(folder).replace("\\", "/")
    try:
        data = read_json(settings) if os.path.exists(settings) else {}
    except (OSError, ValueError) as e:
        raise ProfileError(f"{settings} cannot be read ({e}): nothing was written. Tell the person.", 1)
    if not isinstance(data, dict) or not isinstance(data.get("env", {}), dict):
        raise ProfileError(f"{settings} is not a JSON object with an env object: nothing was written. Tell the person.",
                           1)
    old = data.get("env", {}).get(HOME_ENV, ABSENT)
    if isinstance(old, str) and old and same_file(old, folder):
        return settings, False
    if not yes:
        raise ProfileError(f"pin changes the person's Claude settings ({settings}): nothing was written. Ask them "
                           f"first, showing {HOME_ENV}, the old value ({shown(old)}) and the new one ({shown(folder)}); "
                           "after their yes, run again with --yes.", 1)
    data.setdefault("env", {})[HOME_ENV] = folder
    os.makedirs(claude_dir, exist_ok=True)
    temp = f"{settings}.{os.getpid()}.tmp"
    try:
        with open(temp, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        os.replace(temp, settings)
    except OSError as e:
        try:
            os.remove(temp)
        except OSError:
            pass
        raise ProfileError(f"{settings} could not be written ({e}); it is unchanged.", 1)
    return settings, True


def broken_list(file, what):
    return ProfileError(f"The key list {file} is broken ({what}): no setting is read or written. Tell the plugin's "
                        "developer.", 1)


def takes(spec):
    """What a key takes, for a message."""
    if spec["type"] == "bool":
        return "true or false"
    if spec["type"] == "choice":
        return "one of: " + ", ".join(spec["allowed"])
    if spec["type"] == "choices":
        return f"any of: {', '.join(spec['allowed'])}, or {NONE}"
    return "one line of text"


def checked(spec, value, stored):
    """The value as the key's type holds it, or ValueError: a bool, a choice's word, a choices list (each word once),
    a text of one line. stored: a value read from a file, where the forms of before 0.3.0 still count: the words "yes"
    and "no" for a bool, a comma list in one string for choices."""
    kind = spec["type"]
    if kind == "bool":
        if isinstance(value, bool):
            return value
        if stored and isinstance(value, str) and value.strip().lower() in WORDS:
            return WORDS[value.strip().lower()]
    elif kind == "choice":
        if isinstance(value, str) and value in spec["allowed"]:
            return value
    elif kind == "choices":
        if stored and isinstance(value, str):
            value = [word.strip() for word in value.split(",") if word.strip()]
        if (isinstance(value, list) and all(isinstance(v, str) and v in spec["allowed"] for v in value)
                and len(set(value)) == len(value)):
            return list(value)
    elif (isinstance(value, str) and value.strip() and "\n" not in value and "\r" not in value
          and value.strip().lower() != NONE):
        return value.strip()
    raise ValueError(value)


def check_key(file, name, spec):
    """One key of a key list, checked: {type, allowed, default, fact, meaning, read_by}."""
    if not isinstance(spec, dict):
        raise broken_list(file, f'key "{name}" is not an object')
    unknown = sorted(set(spec) - KEY_FIELDS)
    if unknown:
        raise broken_list(file, f'key "{name}" has the unknown field "{unknown[0]}"; known: '
                                f'{", ".join(sorted(KEY_FIELDS))}')
    kind, meaning, readers = spec.get("type"), spec.get("meaning"), spec.get("read_by")
    if kind not in TYPES:
        raise broken_list(file, f'key "{name}" has the type {shown(kind)}; known: {", ".join(TYPES)}')
    if not isinstance(meaning, str) or not meaning.strip() or "\n" in meaning:
        raise broken_list(file, f'key "{name}" needs a meaning of one line')
    if not isinstance(readers, list) or not readers or not all(isinstance(r, str) and r.strip() for r in readers):
        raise broken_list(file, f'key "{name}" needs read_by: the plugins that read it')
    allowed, fact = spec.get("allowed"), spec.get("fact")
    if kind in ("choice", "choices"):
        if (not isinstance(allowed, list) or not allowed or len(set(map(str, allowed))) != len(allowed)
                or not all(isinstance(a, str) and NAME.match(a) and a != NONE for a in allowed)):
            raise broken_list(file, f'key "{name}" needs allowed: different words of letters, digits, - and _, none '
                                    f'of them "{NONE}"')
    elif allowed is not None:
        raise broken_list(file, f'key "{name}" is a {kind}: it takes no allowed list')
    if fact is not None:
        try:
            ok = kind == "text" and isinstance(fact, str) and parse_key(fact, True)[0] not in ("settings", "history")
        except ProfileError:
            ok = False
        if not ok:
            raise broken_list(file, f'the fact of key "{name}" must be a profile key outside settings, on a text key')
    permission = spec.get("permission")
    if permission is not None and (permission not in PERMISSIONS or kind not in ("bool", "choices")):
        raise broken_list(file, f'key "{name}": a permission is "full" or "by-name", on a bool or a choices key')
    clean = {"type": kind, "allowed": allowed, "fact": fact, "meaning": meaning.strip(), "read_by": list(readers),
             "permission": permission}
    if "default" in spec:
        try:
            clean["default"] = checked(clean, spec["default"], False)
        except ValueError:
            raise broken_list(file, f'the default of key "{name}" is {shown(spec["default"])}; it takes '
                                    f'{takes(clean)}')
    elif kind == "text":
        clean["default"] = None  # a text may have no value: it prints as none
    else:
        raise broken_list(file, f'key "{name}" needs a default')
    if permission and clean["default"] not in (False, []):
        raise broken_list(file, f'key "{name}" is a permission: its default is off (false, or [])')
    return clean


def full_value(spec):
    """A permission's value when it is on: true, or every allowed word."""
    return True if spec["type"] == "bool" else list(spec["allowed"])


def key_lists(key_dirs=()):
    """{topic: {file, about, keys: {name: its checked entry}}}: every setting that may be held, read from cenk-base's
    own setting-keys folder and from each folder in key_dirs, which a plugin names for its own topics (cenk-base knows
    no plugin's keys). One <topic>.json per topic; the topic is the section under settings. A list that is cut, of
    another shape or with a wrong entry, and a topic in two folders, are a ProfileError with code 1 naming the file."""
    own = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), KEYS_DIR)
    folders, topics = [], {}
    for folder in [own, *key_dirs]:
        folder = os.path.abspath(folder)
        if os.path.normcase(folder) not in [os.path.normcase(f) for f in folders]:
            folders.append(folder)
    for folder in folders:
        try:
            names = sorted(n for n in os.listdir(folder) if n.endswith(".json"))
        except OSError as e:
            raise ProfileError(f"The key-list folder {folder} cannot be read ({e}): no setting is read or written. "
                               "Tell the plugin's developer.", 1)
        for name in names:
            file = os.path.join(folder, name)
            try:
                data = read_json(file)
            except (OSError, ValueError) as e:
                raise broken_list(file, f"not readable as JSON: {e}")
            if not isinstance(data, dict):
                raise broken_list(file, "not a JSON object")
            topic, keys = data.get("topic"), data.get("keys")
            if (topic != name[:-len(".json")] or not NAME.match(topic) or topic in FORBIDDEN
                    or topic in (COMMON, "history")):
                raise broken_list(file, f"its topic is {shown(topic)}; it must be its file name, of letters, digits, - "
                                        f'and _ only, and not "{COMMON}" or "history"')
            unknown = sorted(set(data) - LIST_FIELDS)
            if unknown:
                raise broken_list(file, f'the unknown field "{unknown[0]}"; known: {", ".join(sorted(LIST_FIELDS))}')
            if topic in topics:
                raise ProfileError(f"The topic {topic} has two key lists, {topics[topic]['file']} and {file}: no "
                                   "setting is read or written. Tell the plugin's developer.", 1)
            if not isinstance(keys, dict) or not keys:
                raise broken_list(file, "it needs keys")
            for key in keys:
                if not NAME.match(key) or key in FORBIDDEN:
                    raise broken_list(file, f'the key name "{key}": letters, digits, - and _ only')
            topics[topic] = {"file": file, "about": str(data.get("about") or ""),
                             "keys": {key: check_key(file, key, spec) for key, spec in keys.items()}}
    return topics


def nearest(word, known):
    close = difflib.get_close_matches(word, sorted(known), n=3, cutoff=0.5)
    return f" Nearest: {', '.join(close)}." if close else ""


def key_of(lists, topic, key):
    """A listed key's entry, or ProfileError with code 2 naming the nearest ones: an unknown key is never unset."""
    if topic not in lists:
        raise ProfileError(f'No key list for the topic "{topic}".{nearest(topic, lists)} Topics: '
                           f'{", ".join(sorted(lists))}. Its plugin has to ship one ({KEYS_DIR}/{topic}.json) and '
                           'name its folder with --keys.', 2)
    keys = lists[topic]["keys"]
    if key not in keys:
        raise ProfileError(f'No key "{key}" in the topic {topic}.{nearest(key, keys)} Keys: {", ".join(keys)}.', 2)
    return keys[key]


def folder_file(folder):
    return os.path.join(os.path.abspath(folder), FOLDER_FILE)


def settings_in(data, path):
    settings = data.get("settings", {})
    if not isinstance(settings, dict):
        raise ProfileError(f"settings in {path} is not an object: no setting is read. Tell the person.", 1)
    return settings


def layers(profile, folder=None):
    """[(name, file, its settings object)] in lookup order: "folder" (the cenk-settings.json of the plugin's own main
    folder, when the caller names one), then "common" (the profile). A file that cannot be read, or whose settings are
    no object, is a ProfileError with code 1; a file that is not there holds no setting."""
    found = []
    if folder:
        file = folder_file(folder)
        data = {}
        if present(file):
            try:
                data = read_settled(file)
            except (OSError, ValueError) as e:
                raise ProfileError(f"The folder's settings {file} cannot be read ({e}). Tell the person.", 1)
            if not isinstance(data, dict):
                raise ProfileError(f"The folder's settings {file} are not a JSON object. Tell the person.", 1)
        found.append(("folder", file, settings_in(data, file)))
    if profile.get("exists") and profile.get("error"):
        raise ProfileError(f"The profile {profile['path']} cannot be read ({profile['error']}). Tell the person.", 1)
    path = profile.get("path") if profile.get("exists") else None
    found.append((COMMON, path, settings_in(profile.get("data") or {}, path)))
    return found


def held_values(found, topic, key):
    """[(source, value)] a key holds, the one in force first: the folder's settings.<topic>, the profile's
    settings.<topic>, the profile's settings.common. Sources: "folder", "common", "settings.common"."""
    held = []
    for name, file, settings in found:
        sections = [(name, topic)] + ([(f"settings.{COMMON}", COMMON)] if name == COMMON else [])
        for source, section in sections:
            values = settings.get(section)
            if values is None:
                continue
            if not isinstance(values, dict):
                raise ProfileError(f"settings.{section} in {file} is not an object: no setting is read. Tell the "
                                   "person.", 1)
            if key in values:
                held.append((source, values[key]))
    return held


def fact_of(profile, fact):
    """The profile fact a text key falls back to, when it is one line of text; else None."""
    node = profile.get("data") or {}
    for part in parse_key(fact, True):
        if isinstance(part, int):
            if not isinstance(node, list) or part >= len(node):
                return None
        elif not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node.strip() if isinstance(node, str) and node.strip() and "\n" not in node and "\r" not in node else None


def in_force(spec, topic, key, found, profile):
    """(value, source, below) for a listed key: the value in force, where it comes from ("folder", "common",
    "settings.common", "fact <profile key>", "default"), and the next one it overrides as (source, value) or None.
    A held value the key does not take is a ProfileError with code 1: it is never skipped for the next layer."""
    held = held_values(found, topic, key)
    lower = []
    for source, raw in held[1:]:
        try:
            lower.append((source, checked(spec, raw, True)))
        except ValueError:
            pass  # list names it as a problem; it is not in force
    fact = fact_of(profile, spec["fact"]) if spec["fact"] else None
    if fact is not None:
        lower.append((f"fact {spec['fact']}", fact))
    if not held:
        return (lower[0][1], lower[0][0], None) if lower else (spec["default"], "default", None)
    source, raw = held[0]
    try:
        value = checked(spec, raw, True)
    except ValueError:
        raise NotTaken(f"{topic}.{key} holds {shown(raw)} ({source}), which the key does not take: {takes(spec)}. "
                       "Nothing was read. Tell the person; setting it again repairs it.", 1)
    return value, source, (lower[0] if lower else None)


def setting_text(value):
    """A setting as it prints: true or false, a word, a list joined by ", ", none for no value."""
    if value is None or value == []:
        return NONE
    if isinstance(value, bool):
        return "true" if value else "false"
    return ", ".join(value) if isinstance(value, list) else str(value)


def read_setting(profile, topic, key, key_dirs=(), folder=None):
    """A listed setting's value in force, for a plugin's script: a bool, a word, a list of words, a text or None.
    profile: load()'s answer; key_dirs: the plugin's own setting-keys folder; folder: its own main folder, whose
    cenk-settings.json wins over the profile. Order: the folder, the profile's settings.<topic>, its settings.common,
    the key's profile fact, the listed default. ProfileError: code 2 for a topic or key no list names, code 1 for a
    held value the key does not take, a file that cannot be read or a broken key list."""
    spec = key_of(key_lists(key_dirs), topic, key)
    return in_force(spec, topic, key, layers(profile, folder), profile)[0]


def settings_report(profile, key_dirs=(), folder=None, topic=None):
    """Every listed setting with its value, and what is wrong in the files, for list and for a plugin's set-up check:
    {"layers": {"folder": file or None, "common": file or None}, "rows": [{topic, key, value, text, source, below,
    type, allowed, default, meaning, read_by}], "problems": [...], "notes": [...]}. source is where the value comes
    from, below the next one it overrides ({source, text}) or None; a row whose held value the key does not take has
    the source "not allowed". problems: a key set that no list names, a value its key does not take, a section that is
    no object, a topic that no loaded key list names. notes: a settings.common key that no loaded key list names.
    topic: only that one; one no list names is a ProfileError with code 2."""
    lists = key_lists(key_dirs)
    if topic is not None and topic not in lists:
        key_of(lists, topic, "")
    found = layers(profile, folder)
    files = dict((name, file) for name, file, _ in found)
    report = {"layers": {"folder": files.get("folder"), COMMON: files.get(COMMON)}, "rows": [], "problems": [],
              "notes": []}
    for name, file, settings in found:
        layer_flag = " --here" if name == "folder" else (" --common" if folder else "")
        for section, values in settings.items():
            where = f"settings.{section} ({name})"
            listed = section in lists
            if topic is not None and section != topic and section != COMMON:
                continue
            if not isinstance(values, dict):
                continue  # a listed one, or the profile's common: reading a key of it below is the error
            if section == COMMON and name != COMMON:
                if topic is None:  # about no topic: said by the whole list only
                    report["problems"].append(f"{where}: a folder's settings have no common section. Nothing reads "
                                              "it.")
                continue
            if not listed and section != COMMON:
                report["problems"].append(
                    f"{where}: no loaded key list names this topic, so nothing reads it here. If its plugin is "
                    f"installed, run list through that plugin's own command, which names its key list; if not, after "
                    f"the person's yes: erase settings.{section} --yes{layer_flag}")
                continue
            for key, raw in values.items():
                at = f"settings.{section}.{key} ({name})"
                if listed:
                    specs = [lists[section]["keys"][key]] if key in lists[section]["keys"] else []
                    if not specs:
                        report["problems"].append(
                            f"{at}: set, and no such key.{nearest(key, lists[section]['keys'])} Nothing reads it. "
                            f"After the person's yes: erase settings.{section}.{key} --yes{layer_flag}")
                else:
                    specs = [lists[t]["keys"][key] for t in sorted(lists)
                             if key in lists[t]["keys"] and topic in (None, t)]
                    if not specs and topic is None:
                        report["notes"].append(f"{at}: no loaded key list names this key.")
                for spec in specs:
                    try:
                        checked(spec, raw, True)
                    except ValueError:
                        report["problems"].append(f"{at}: holds {shown(raw)}, which the key does not take: "
                                                  f"{takes(spec)}. Reading it fails until it is set again.")
                        break
    for name in sorted(lists) if topic is None else [topic]:
        for key, spec in lists[name]["keys"].items():
            row = {"topic": name, "key": key, "type": spec["type"], "allowed": spec["allowed"],
                   "default": spec["default"], "meaning": spec["meaning"], "read_by": spec["read_by"],
                   "permission": spec["permission"]}
            try:
                value, source, below = in_force(spec, name, key, found, profile)
                row.update(value=value, text=setting_text(value), source=source,
                           below={"source": below[0], "text": setting_text(below[1])} if below else None)
            except NotTaken:
                row.update(value=None, text="?", source="not allowed", below=None)
            report["rows"].append(row)
    return report


def report_lines(report):
    """settings_report as list prints it."""
    folder, common = report["layers"]["folder"], report["layers"][COMMON]
    here = (f"folder {folder}" + ("" if os.path.exists(folder) else " (not there yet)") + "; ") if folder else ""
    lines = [f"Layers: {here}common {common or 'no profile yet'}"
             + ("" if folder else " (no folder named: a folder's own values are not shown)")]
    for row in report["rows"]:
        below = f"; {row['below']['source']}: {row['below']['text']}" if row["below"] else ""
        mark = {"full": " [permission]", "by-name": " [permission, set by name only]"}.get(row["permission"], "")
        lines.append(f"{row['topic']}.{row['key']} = {row['text']} ({row['source']}{below}){mark}")
        lines.append(f"    {takes(row)}. {row['meaning']} Read by: {', '.join(row['read_by'])}.")
    lines += [f"NOTE {note}" for note in report["notes"]]
    lines += [f"PROBLEM {problem}" for problem in report["problems"]]
    return lines


def typed(spec, text, what):
    """A value for a listed key as it is typed: the plain words of its type (yes, no, true, false; an allowed word;
    words with commas, or none; a line of text), or JSON as before. ProfileError with code 2 for one the key does not
    take."""
    plain, kind = text.lstrip(BOM).strip(), spec["type"]
    try:
        if kind == "bool":
            value = WORDS[plain.lower()]
        elif kind == "choices" and not plain.startswith("["):
            value = [] if plain.lower() == NONE else [word.strip() for word in plain.split(",")]
        elif kind in ("choice", "text") and not plain.startswith('"'):
            value = plain
        else:
            value = json.loads(plain)
        return checked(spec, value, False)
    except (KeyError, ValueError):
        hint = " To take a text away, erase the key." if kind == "text" and plain.lower() == NONE else ""
        raise ProfileError(f"{what} {json.dumps(plain, ensure_ascii=False)} is not allowed: the key takes "
                           f"{takes(spec)}. Nothing was written.{hint}", 2)


def parse_value(text, what):
    try:
        return json.loads(text[1:] if text.startswith(BOM) else text)
    except ValueError as e:
        raise ProfileError(f"{what} is not JSON ({e}). A string needs its quotes: '\"Ada\"'.", 2)


USAGE = ("usage: profile.py [--keys <folder>]... [--folder <dir>] home | path | get <topic> <key> | get <key> | "
         "list [<topic>] [--json] [--permissions] | set <key> <value|-> [--old <value>] [--yes] [--here|--common] | "
         "erase <key> [--yes] [--here|--common] | full [--off] [--yes] [--here|--common] | create [<folder>] | "
         "pin <folder> [--yes]")
FLAGS = {"--yes": ("set", "erase", "pin", "full"), "--here": ("set", "erase", "full"),
         "--common": ("set", "erase", "full"), "--json": ("list",), "--permissions": ("list",), "--off": ("full",)}


def full_plan(profile, lists, folder, file, off):
    """(lines, changes) of full: one line per permission (its value in force now, where from, and what full sets in
    the layer it writes), and the changes [(key, old, new)] for set_many. On: each "full" permission to its full value;
    a "by-name" one stays. Off: every permission to its default (off). A permission a later version adds is not set
    by an earlier full: it stays at its default until full or its own set runs again."""
    found = layers(profile, folder)  # a file that cannot be read stops here
    target = profile.get("data") or {}
    if file:
        try:
            target = read_settled(file) if present(file) else {}
        except (OSError, ValueError) as e:
            raise ProfileError(f"{file} cannot be read ({e}): nothing was written. Tell the person.", 1)
    folder_values = found[0][2] if folder and not file else {}
    seen_from = found if file else layers(profile)  # the layer written and those below it
    lines, changes = [], []
    for topic in sorted(lists):
        for key, spec in lists[topic]["keys"].items():
            if not spec["permission"]:
                continue
            name = f"settings.{topic}.{key}"
            try:
                value, source, _ = in_force(spec, topic, key, found, profile)
                now = f"{topic}.{key}: {setting_text(value)} ({source})"
            except NotTaken:  # shown on its line and replaced after the yes, never a stop
                source, raw = held_values(found, topic, key)[0]
                now = f"{topic}.{key}: holds {shown(raw)} ({source}), which the key does not take"
            if spec["permission"] == "by-name" and not off:
                lines.append(f"{now}, stays: set by its own name only. {spec['meaning']}")
                continue
            new = spec["default"] if off else full_value(spec)
            held = get_in(target, ["settings", topic, key])
            try:  # the value in force in that layer: what it holds, else what it falls back to
                same_now = same(in_force(spec, topic, key, seen_from, profile)[0], new)
            except NotTaken:
                same_now = False  # it holds a value the key does not take: full replaces it
            shadow = (isinstance(folder_values.get(topic), dict) and key in folder_values[topic])
            after = " (the folder's own value stays in force there)" if shadow else ""
            if same_now:
                lines.append(f"{now}, already {setting_text(new)} there.{after} {spec['meaning']}")
                continue
            lines.append(f"{now} -> {setting_text(new)}.{after} {spec['meaning']}")
            changes.append((name, held, new))
    return lines, changes


def take_options(argv, key_dirs, folder):
    """(the other arguments, key_dirs, folder): --keys <folder> (may repeat) and --folder <dir> taken out."""
    rest, key_dirs, words = [], list(key_dirs), iter(argv)
    for word in words:
        if word in ("--keys", "--folder"):
            named = next(words, None)
            if named is None or named.startswith("--"):
                raise ProfileError(USAGE, 2)
            if word == "--keys":
                key_dirs.append(named)
            else:
                folder = named
        else:
            rest.append(word)
    return rest, key_dirs, folder


def setting_name(key):
    """(topic, key) for settings.<topic>.<key>, else None."""
    try:
        parts = parse_key(key, False)
    except ProfileError:
        return None
    return (parts[1], parts[2]) if len(parts) == 3 and parts[0] == "settings" else None


def write_layer(parts, folder, here, common):
    """(file, layer) for a set or an erase: the folder's cenk-settings.json and where the change applies, or
    (None, ...) for the profile. With a folder named, a setting's write says --here or --common: none is guessed."""
    if here and common:
        raise ProfileError(USAGE, 2)
    if not is_setting(parts):
        if here or common:
            raise ProfileError("--here and --common are for a setting: a fact about the person is in the profile "
                               "only. Nothing was written.", 2)
        return None, None
    if not folder:
        if here:
            raise ProfileError("--here needs the folder: --folder <dir> (a plugin's own command names it). Nothing "
                               "was written.", 2)
        return None, None
    file = folder_file(folder)
    if here:
        return file, f"this folder only ({file})"
    if common:
        return None, "every cenk plugin (the profile)"
    raise ProfileError(f"Say where the setting applies: --here (this folder only, {file}) or --common (every cenk "
                       "plugin, the profile). Nothing was written.", 2)


def write_checks(parts, lists):
    """(entries, note) for a write under settings: the key-list entries its value is checked against (one for
    settings.<topic>.<key> of a listed topic, one per topic that lists the key for settings.common.<key>), and the
    line to say when no loaded list names a settings.common key: it is then written unchecked. A topic no loaded list
    names: ProfileError, code 2, nothing written."""
    topic = parts[1] if len(parts) > 1 else None
    if len(parts) == 1 or (len(parts) != 3 and (topic in lists or topic == COMMON)):
        raise ProfileError("A setting is written one key at a time: settings.<topic>.<key>. Nothing was written.", 2)
    if topic in lists:
        return [key_of(lists, topic, parts[2])], None
    if topic == COMMON:
        entries = [lists[t]["keys"][parts[2]] for t in sorted(lists) if parts[2] in lists[t]["keys"]]
        return entries, (None if entries else f"No loaded key list names the key {parts[2]}: its value is not "
                                              "checked.")
    raise ProfileError(f'No key list for the topic "{topic}".{nearest(topic, lists)} Its plugin has to ship one '
                       f"({KEYS_DIR}/{topic}.json) and name its folder with --keys. Nothing was written.", 2)


def held_now(parts, file):
    """The value the file to write holds at the key now, or ABSENT; ABSENT too when it cannot be read (the write
    itself then says so). A file another session is replacing is waited for (read_settled); a wait past the lock's
    time ends in its ProfileError, code 1."""
    try:
        data = read_settled(file) if file else load()["data"]
    except (OSError, ValueError):
        return ABSENT
    return get_in(data, parts)


def checked_all(entries, value, text, what):
    """value when every entry takes it (settings.common counts for each topic that lists the key)."""
    for spec in entries[1:]:
        try:
            checked(spec, value, False)
        except ValueError:
            raise ProfileError(f"{what} {json.dumps(text.strip(), ensure_ascii=False)} is not allowed for every topic "
                               f"that lists the key: one takes {takes(spec)}. Nothing was written.", 2)
    return value


def old_for(spec, old, current):
    """The --old value to compare: the held form itself when the file holds the same value in another form (the word
    "yes" for true, from before 0.3.0), so the compare-and-set meets it; else old as given."""
    try:
        if current is not ABSENT and same(checked(spec, current, True), checked(spec, old, True)):
            return current
    except ValueError:
        pass
    return old


def typed_old(spec, text, current):
    """The --old value of a listed key as typed: like the value. One the key does not take is compared as JSON, else
    as its text: the file may hold it, and replacing it is the repair."""
    try:
        old = typed(spec, text, "The --old value")
    except ProfileError:
        try:
            old = json.loads(text.lstrip(BOM))
        except ValueError:
            old = text.strip()
    return old_for(spec, old, current)


def given(spec, value):
    """A value from stdin's {"old", "new"}: JSON already, so it is checked as it is, never read as typed words."""
    try:
        return checked(spec, value, False)
    except ValueError:
        raise ProfileError(f"The value {json.dumps(value, ensure_ascii=False)} is not allowed: the key takes "
                           f"{takes(spec)}. Nothing was written.", 2)


def main(argv, key_dirs=(), folder=None):
    """One command. key_dirs and folder: what --keys and --folder name, given by a plugin's own command that passes
    its arguments on (its setting-keys folder, its own main folder)."""
    rest, key_dirs, folder = take_options(argv, key_dirs, folder)
    if {"--help", "-h"} & set(rest[:2]):  # profile.py --help, or <command> --help: a value may still be "-h"
        print(__doc__.strip())
        return
    command, rest = (rest[0], rest[1:]) if rest else ("", [])
    flags = {flag for flag in FLAGS if flag in rest}
    if any(command not in FLAGS[flag] for flag in flags):
        raise ProfileError(USAGE, 2)
    rest = [word for word in rest if word not in flags]
    # --yes: the person said yes in the chat to this change; only set, erase and pin take it.
    yes, here, common = "--yes" in flags, "--here" in flags, "--common" in flags
    if command in ("home", "path") and not rest:
        found = locate()
        print(found["home"] if command == "home" else (found["path"] if found["old"] or (
            found["path"] and present(found["path"])) else ""))
        if found["old"]:
            print(move_message(found), file=sys.stderr)
    elif command == "get" and len(rest) in (1, 2):
        profile = load()
        named = tuple(rest) if len(rest) == 2 else setting_name(rest[0])
        # A setting: its value in force, or an error; never an empty line. settings.common.<key> is no topic: raw.
        if len(rest) == 2 and rest[0] == COMMON:
            raise ProfileError(f"{COMMON} is no topic: get settings.{COMMON}.{rest[1]} gives the profile's raw value "
                               "there.", 2)
        if named and (len(rest) == 2 or named[0] != COMMON):
            spec = key_of(key_lists(key_dirs), *named)
            print(setting_text(in_force(spec, named[0], named[1], layers(profile, folder), profile)[0]))
            if not profile["exists"]:
                print(missing_message(profile), file=sys.stderr)
        else:
            value = get(rest[0])
            if value is ABSENT:
                raise ProfileError(f"{rest[0]} is not in the profile.", 1)
            print(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2))
        if profile["old"]:
            print(move_message(profile), file=sys.stderr)
    elif command == "full" and not rest:
        file, layer = write_layer(["settings"], folder, here, common)
        profile = load()
        if file is None and not profile["exists"]:
            raise ProfileError(missing_message(profile), 1)
        lists = key_lists(key_dirs)
        lines, changes = full_plan(profile, lists, folder, file, "--off" in flags)
        target = file or profile["path"]
        print(f"Permissions{' for ' + layer if layer else ''} ({target}):" if lines else "No permission is listed.")
        for line in lines:
            print(f"  {line}")
        if not changes:
            print("nothing to change")
        else:
            path, count = set_many(changes, yes, file=file, layer=layer)
            print(f"set {count} permission{'' if count == 1 else 's'} in {path}; each one goes back with set <key> "
                  "<its off value> --old <its value now> --yes, all with full --off --yes")
    elif command == "list" and len(rest) <= 1:
        profile = load()
        report = settings_report(profile, key_dirs, folder, rest[0] if rest else None)
        if "--permissions" in flags:
            report["rows"] = [row for row in report["rows"] if row["permission"]]
        print(json.dumps(report, ensure_ascii=False, indent=2) if "--json" in flags else
              "\n".join(report_lines(report)))
        if profile["old"]:
            print(move_message(profile), file=sys.stderr)
        if report["problems"]:
            raise ProfileError(f"{len(report['problems'])} of the settings need a repair: the PROBLEM lines say "
                               "which. Tell the person.", 1)
    elif command == "set" and (len(rest) == 2 or (len(rest) == 4 and rest[2] == "--old")):
        key, text = rest[0], rest[1]
        old_text = rest[3] if len(rest) == 4 else None
        parts = writable_key(key)
        file, layer = write_layer(parts, folder, here, common)
        if file and len(parts) > 1 and parts[1] == COMMON:  # erase --here still takes one written before 0.3.3 away
            raise ProfileError(f"settings.{COMMON} is the profile's only: a folder's {FOLDER_FILE} has no common "
                               "section, so nothing would read it there. Use --common. Nothing was written.", 2)
        entries, note = write_checks(parts, key_lists(key_dirs)) if is_setting(parts) else ([], None)
        current = held_now(parts, file) if entries else ABSENT
        if text == "-" and old_text == "-":  # both private: stdin holds {"old": ..., "new": ...}
            both = parse_value(sys.stdin.read(), "stdin")
            if not isinstance(both, dict) or "new" not in both or "old" not in both:
                raise ProfileError('With "-" for both, stdin holds {"old": <json>, "new": <json>}.', 2)
            value, old = both["new"], both["old"]
            if entries:
                value = checked_all(entries, given(entries[0], value), json.dumps(value, ensure_ascii=False),
                                    "The value")
                old = old_for(entries[0], old, current)
        else:
            stdin = sys.stdin.read() if "-" in (text, old_text) else ""
            new_text = stdin if text == "-" else text
            if old_text is not None:
                old_text = stdin if old_text == "-" else old_text
            if entries:
                value = checked_all(entries, typed(entries[0], new_text, "The value"), new_text, "The value")
                old = ABSENT if old_text is None else typed_old(entries[0], old_text, current)
            else:
                value = parse_value(new_text, "The value")
                old = ABSENT if old_text is None else parse_value(old_text, "The --old value")
        if note:
            print(note, file=sys.stderr)
        try:
            unchanged = entries and old is ABSENT and same(checked(entries[0], current, True), value)
        except ValueError:
            unchanged = False
        if unchanged:  # the same value, maybe in the form of before 0.3.0: nothing to write
            print(f"unchanged: {key} already holds this value")
        else:
            path, changed = set_value(key, value, old, yes, file=file, layer=layer)
            print(f"set {key} in {path}" if changed else f"unchanged: {key} already holds this value")
    elif command == "erase" and len(rest) == 1:
        file, layer = write_layer(writable_key(rest[0]), folder, here, common)
        path, changed = erase(rest[0], yes, file=file, layer=layer)
        if changed:
            print(f"erased {rest[0]} and its history in {path}")
            note = cloud_note(path)
            if note:
                print(note)
        else:
            print(f"nothing to erase: {rest[0]} is not in {path if file else 'the profile'}")
    elif command == "create" and len(rest) <= 1:
        path, copied, found = create(rest[0] if rest else None)
        print(f"created {path}" + (f" as a copy of {copied}" if copied else ""))
        if copied:
            print(f"The old file stays at {copied}. After the person has checked the new one, ask whether to delete "
                  f"the old file, and remove {OLD_ENV} or the cenk-workbench setting profile_path if one names it.")
        if not found:
            print(f"Next: nothing finds it yet. Ask the person whether to set {HOME_ENV} to {os.path.dirname(path)} "
                  f"in their Claude settings; after their yes: profile.py pin {os.path.dirname(path)} --yes. "
                  "Claude must restart to see it.")
    elif command == "pin" and len(rest) == 1:
        settings, changed = pin(rest[0], yes)
        print(f"{HOME_ENV} set in {settings}; restart Claude for it to apply" if changed else
              f"unchanged: {HOME_ENV} already names this folder in {settings}")
    else:
        raise ProfileError(USAGE, 2)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
        sys.stdin.reconfigure(encoding="utf-8")
    try:
        main(sys.argv[1:])
    except ProfileError as e:
        print(e, file=sys.stderr)
        sys.exit(e.code)
