"""Tests lib/profile.py on made-up data in a throwaway folder: lookup order, old places, get, set with compare-and-set,
history, settings only with --yes, erase, create (and the copy of an old profile), pin, two writers at once. Not part
of the plugin.

    python -I tests/test_profile.py

Clears CENK_HOME, CENK_PROFILE and the workbench's profile_path first, so the person's real profile is never read.
Function tests pass made-up drive folders and Claude config folder; command-line tests set CENK_HOME, so the lookup
looks nowhere else.
"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, "lib", "profile.py")
for name in ("CENK_HOME", "CENK_PROFILE", "CLAUDE_PLUGIN_OPTION_PROFILE_PATH"):
    os.environ.pop(name, None)
spec = importlib.util.spec_from_file_location("cenk_profile", LIB)
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cenk-base-test.")
        self.drive = os.path.join(self.tmp, "My Drive")
        self.drive2 = os.path.join(self.tmp, "Other Drive")
        self.claude = os.path.join(self.tmp, "claude-config")
        os.makedirs(self.drive)
        os.makedirs(self.claude)
        self.where = {"roots": [self.drive, self.drive2], "claude_dir": self.claude}
        os.environ["CLAUDE_CONFIG_DIR"] = self.claude
        for name in ("CENK_HOME", "CENK_PROFILE", "CLAUDE_PLUGIN_OPTION_PROFILE_PATH"):
            os.environ.pop(name, None)

    def tearDown(self):
        for name in ("CENK_HOME", "CENK_PROFILE", "CLAUDE_CONFIG_DIR"):
            os.environ.pop(name, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cli_env(self, **more):
        """The command line's environment: CENK_HOME set, so nothing else on this computer is looked at."""
        env = dict(os.environ, CENK_HOME=os.path.join(self.tmp, "home"), CLAUDE_CONFIG_DIR=self.claude, **more)
        env.pop("CENK_PROFILE", None)
        return env

    def run_cli(self, *args, stdin="", **more):
        r = subprocess.run([sys.executable, "-I", LIB, *args], input=stdin, capture_output=True, text=True,
                           encoding="utf-8", env=self.cli_env(**more), timeout=120)
        return r.returncode, r.stdout.strip(), r.stderr.strip()


class Lookup(Base):
    def test_nothing(self):
        found = P.locate(**self.where)
        self.assertIsNone(found["path"])
        self.assertEqual(found["suggested"], os.path.join(self.drive, "cenk"))

    def test_no_drive_suggests_config(self):
        found = P.locate(roots=[], claude_dir=self.claude)
        self.assertEqual(found["suggested"], os.path.join(self.claude, "cenk"))

    def test_order(self):
        local = os.path.join(self.claude, "cenk", "profile.json")
        write(local, {"a": 1})
        self.assertEqual(P.locate(**self.where)["scope"], "computer")
        cloud = os.path.join(self.drive, "cenk", "profile.json")
        write(cloud, {"a": 2})
        self.assertEqual(P.locate(**self.where)["path"], cloud)
        home = os.path.join(self.tmp, "elsewhere")
        os.environ["CENK_HOME"] = home
        found = P.locate(**self.where)
        self.assertEqual((found["scope"], found["path"]), ("env", os.path.join(home, "profile.json")))
        self.assertFalse(P.load(**self.where)["exists"])  # named folder without a profile: nothing else looked at
        os.environ["CENK_HOME"] = os.path.join("~", "cenk-test")
        self.assertEqual(P.locate(**self.where)["home"], os.path.join(os.path.expanduser("~"), "cenk-test"))

    def test_old_places(self):
        old_local = os.path.join(self.claude, "claude", "profile.json")
        write(old_local, {"person": {"name": "Ada Lovelace"}})
        found = P.locate(**self.where)
        self.assertEqual((found["scope"], found["old"], found["home"]), ("old-computer", True, os.path.join(self.drive, "cenk")))
        old_cloud = os.path.join(self.drive, "claude", "profile.json")
        write(old_cloud, {})
        self.assertEqual(P.locate(**self.where)["scope"], "old-cloud")
        named = os.path.join(self.tmp, "named.json")
        write(named, {})
        write(os.path.join(self.claude, "settings.json"),
              {"pluginConfigs": {"cenk-workbench@cenk-workbench": {"options": {"profile_path": named}}}})
        self.assertEqual(P.locate(**self.where)["scope"], "old-setting")
        os.environ["CENK_PROFILE"] = named
        self.assertEqual(P.locate(**self.where)["scope"], "old-env")
        write(os.path.join(self.claude, "cenk", "profile.json"), {})
        self.assertEqual(P.locate(**self.where)["scope"], "computer")  # every new place before any old one

    def test_old_read_not_written(self):
        write(os.path.join(self.claude, "claude", "profile.json"), {"person": {"name": "Ada Lovelace"}})
        self.assertEqual(P.get("person.name", **self.where), "Ada Lovelace")
        with self.assertRaises(P.ProfileError) as e:
            P.set_value("person.phone", "+1 555 0100", **self.where)
        self.assertEqual(e.exception.code, 1)
        self.assertIn("old place", str(e.exception))

    def test_plugin_folder(self):
        self.assertEqual(P.plugin_folder("cenk-jobs", **self.where), os.path.join(self.drive, "cenk", "cenk-jobs"))


class Writing(Base):
    def setUp(self):
        super().setUp()
        self.path = os.path.join(self.drive, "cenk", "profile.json")
        write(self.path, {"person": {"name": "Ada Lovelace", "languages": [{"name": "English", "level": "C2"}]},
                          "settings": {"common": {"mode": "draft"}, "cenk-jobs": {"form_facts": ["a", "b"]}}})

    def test_get(self):
        self.assertEqual(P.get("person.languages[0].level", **self.where), "C2")
        self.assertIs(P.get("person.phone", **self.where), P.ABSENT)
        profile = P.load(**self.where)
        self.assertEqual(P.text_of(P.setting(profile, "form_facts", None, "cenk-jobs")), "a, b")
        self.assertEqual(P.setting(profile, "mode", None, "cenk-overtime"), "draft")

    def test_set_cas_history(self):
        self.assertEqual(P.set_value("person.phone", "+1 555 0100", **self.where), (self.path, True))
        self.assertEqual(P.set_value("person.phone", "+1 555 0100", **self.where), (self.path, False))
        with self.assertRaises(P.ProfileError) as e:
            P.set_value("person.phone", "+1 555 0199", **self.where)
        self.assertEqual(e.exception.code, 3)
        P.set_value("person.phone", "+1 555 0199", old="+1 555 0100", **self.where)
        data = read(self.path)
        self.assertEqual(data["person"]["phone"], "+1 555 0199")
        self.assertEqual(data["history"][-1]["old"], "+1 555 0100")
        self.assertEqual(list(data)[-1], "history")

    def test_bad_keys(self):
        for key in ("history.x", "a..b", "__proto__.x", "person.languages[0]"):
            with self.assertRaises(P.ProfileError) as e:
                P.set_value(key, 1, **self.where)
            self.assertEqual(e.exception.code, 2, key)

    def test_settings_need_yes(self):
        with self.assertRaises(P.ProfileError) as e:
            P.set_value("settings.common.mode", "confirm", old="draft", **self.where)
        self.assertEqual(e.exception.code, 1)
        self.assertEqual(read(self.path)["settings"]["common"]["mode"], "draft")
        P.set_value("settings.common.mode", "confirm", old="draft", yes=True, **self.where)
        with self.assertRaises(P.ProfileError):
            P.erase("settings.common.mode", **self.where)
        P.erase("settings.common.mode", yes=True, **self.where)
        self.assertNotIn("mode", read(self.path)["settings"]["common"])

    def test_erase_scrubs_history(self):
        P.set_value("person.phone", "+1 555 0100", **self.where)
        P.set_value("person.phone", "+1 555 0199", old="+1 555 0100", **self.where)
        P.set_value("person", {"name": "Ada King"}, old=read(self.path)["person"], **self.where)
        P.erase("person.phone", **self.where)
        with open(self.path, encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn("555", text)
        self.assertIn("Ada King", text)
        self.assertEqual(P.erase("person.phone", **self.where), (self.path, False))

    def test_cloud_note(self):
        self.assertIn("Google Drive", P.cloud_note(self.path))
        self.assertEqual(P.cloud_note(os.path.join(self.claude, "cenk", "profile.json")), "")


class Create(Base):
    def test_create_suggested(self):
        path, copied, found = P.create(**self.where)
        self.assertEqual((path, copied, found), (os.path.join(self.drive, "cenk", "profile.json"), None, True))
        self.assertEqual(read(path), {})
        with self.assertRaises(P.ProfileError):
            P.create(**self.where)

    def test_create_elsewhere_needs_pin(self):
        folder = os.path.join(self.tmp, "chosen", "cenk")
        path, _, found = P.create(os.path.join(folder, "profile.json"), **self.where)
        self.assertEqual(path, os.path.join(folder, "profile.json"))
        self.assertFalse(found)

    def test_create_copies_old(self):
        old = os.path.join(self.drive, "claude", "profile.json")
        write(old, {"person": {"name": "Ada Lovelace"}})
        path, copied, found = P.create(**self.where)
        self.assertEqual((copied, found), (old, True))
        self.assertEqual(read(path)["person"]["name"], "Ada Lovelace")
        self.assertTrue(os.path.exists(old))
        self.assertFalse(P.locate(**self.where)["old"])

    def test_create_refused_in_case(self):
        case = os.path.join(self.drive, "overtime-billing")
        write(os.path.join(case, "master.sqlite"), {})
        with self.assertRaises(P.ProfileError) as e:
            P.create(os.path.join(case, "notes"), **self.where)
        self.assertIn("case folder", str(e.exception))
        with self.assertRaises(P.ProfileError):
            P.create(os.path.join(self.drive, "billing-evidence"), **self.where)

    def test_create_refused_other_than_home(self):
        os.environ["CENK_HOME"] = os.path.join(self.tmp, "named")
        with self.assertRaises(P.ProfileError) as e:
            P.create(os.path.join(self.tmp, "other"), **self.where)
        self.assertIn("CENK_HOME", str(e.exception))
        path, _, found = P.create(os.path.join(self.tmp, "named"), **self.where)
        self.assertTrue(found)


class Pin(Base):
    def test_pin(self):
        settings = os.path.join(self.claude, "settings.json")
        write(settings, {"env": {"OTHER": "1"}, "theme": "dark"})
        folder = os.path.join(self.tmp, "chosen")
        with self.assertRaises(P.ProfileError) as e:
            P.pin(folder, claude_dir=self.claude)
        self.assertEqual(e.exception.code, 1)
        self.assertNotIn("CENK_HOME", read(settings)["env"])
        self.assertEqual(P.pin(folder, yes=True, claude_dir=self.claude), (settings, True))
        data = read(settings)
        self.assertEqual(data["env"]["CENK_HOME"], folder.replace("\\", "/"))
        self.assertEqual((data["env"]["OTHER"], data["theme"]), ("1", "dark"))
        self.assertEqual(P.pin(os.path.join(folder, "profile.json"), claude_dir=self.claude), (settings, False))

    def test_pin_bad_settings(self):
        with open(os.path.join(self.claude, "settings.json"), "w") as f:
            f.write("{not json")
        with self.assertRaises(P.ProfileError):
            P.pin(self.tmp, yes=True, claude_dir=self.claude)


class Command(Base):
    """The command line, with CENK_HOME set so nothing else on this computer is looked at."""

    def test_flow(self):
        home = os.path.join(self.tmp, "home")
        self.assertEqual(self.run_cli("path"), (0, "", ""))
        self.assertEqual(self.run_cli("home")[1], os.path.abspath(home))
        self.assertEqual(self.run_cli("get", "person.name")[0], 1)
        code, out, _ = self.run_cli("create")
        self.assertEqual(code, 0)
        self.assertNotIn("pin", out)
        self.assertEqual(self.run_cli("set", "person.name", "-", stdin='"Ada Lovelace"')[0], 0)
        self.assertEqual(self.run_cli("get", "person.name")[1], "Ada Lovelace")
        self.assertEqual(self.run_cli("set", "person.name", '"Ada King"')[0], 3)
        self.assertEqual(self.run_cli("set", "person.name", '"Ada King"', "--old", '"Ada Lovelace"')[0], 0)
        self.assertEqual(self.run_cli("set", "person.name", "Ada")[0], 2)
        both = '{"old": "Ada King", "new": "Ada Byron"}'
        self.assertEqual(self.run_cli("set", "person.name", "-", "--old", "-", stdin=both)[0], 0)
        self.assertEqual(self.run_cli("get", "person.name")[1], "Ada Byron")
        self.assertEqual(self.run_cli("set", "person.name", '"Ada"', "--old", "-", stdin='"Ada King"')[0], 3)
        self.assertEqual(self.run_cli("set", "person.name", "-", "--old", "-", stdin='"x"')[0], 2)
        self.assertEqual(self.run_cli("set", "settings.common.mode", '"draft"')[0], 1)
        self.assertEqual(self.run_cli("set", "settings.common.mode", '"draft"', "--yes")[0], 0)
        self.assertEqual(self.run_cli("get", "settings.common.mode")[1], "draft")
        code, out, err = self.run_cli("get", "cenk-jobs", "nothing")  # a topic no loaded key list names: exit 2
        self.assertEqual((code, out), (2, ""))
        self.assertIn('No key list for the topic "cenk-jobs"', err)
        self.assertEqual(self.run_cli("erase", "person.name")[0], 0)
        with open(os.path.join(home, "profile.json"), encoding="utf-8") as f:
            self.assertNotIn("Ada", f.read())
        self.assertEqual(self.run_cli("pin", home)[0], 1)
        self.assertEqual(self.run_cli("pin", home, "--yes")[0], 0)
        self.assertEqual(read(os.path.join(self.claude, "settings.json"))["env"]["CENK_HOME"],
                         os.path.abspath(home).replace("\\", "/"))
        self.assertEqual(self.run_cli("bogus")[0], 2)


# A session that sets <rounds> keys of its own, one command each; prints how many commands did not end 0.
MANY_SETS = """
import subprocess, sys
lib, name, rounds = sys.argv[1], sys.argv[2], int(sys.argv[3])
bad = 0
for i in range(rounds):
    bad += subprocess.run([sys.executable, "-I", lib, "set", "private." + name + str(i), "1"],
                          capture_output=True, timeout=60).returncode != 0
print(bad)
"""
# A session that takes the profile's lock, says so and keeps it until it is killed.
HOLD_LOCK = """
import importlib.util, sys, time
spec = importlib.util.spec_from_file_location("cenk_profile", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
with module.locked(sys.argv[2]):
    print("held", flush=True)
    time.sleep(120)
"""
# A session whose write stops between its temporary copy and the replace, until it is killed.
STUCK_WRITE = """
import importlib.util, os, sys, time
spec = importlib.util.spec_from_file_location("cenk_profile", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
os.replace = lambda *paths: time.sleep(120)
module.set_value("person.phone", "+1 555 0199")
"""
# A writer whose replace leaves a moment with no file at all, as on Google Drive for desktop: it holds the lock, the
# file is gone for <seconds>, then back.
GAP = """
import importlib.util, os, sys, time
spec = importlib.util.spec_from_file_location("cenk_profile", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
with module.locked(sys.argv[2]):
    with open(sys.argv[2], "rb") as f:
        kept = f.read()
    os.remove(sys.argv[2])
    print("gone", flush=True)
    time.sleep(float(sys.argv[3]))
    with open(sys.argv[2], "wb") as f:
        f.write(kept)
"""


class Writers(Base):
    """Two sessions that write the profile at once (0.2.6): the lock on profile.json.lock beside it."""

    def setUp(self):
        super().setUp()
        self.home = os.path.join(self.tmp, "home")
        self.path = os.path.join(self.home, "profile.json")
        write(self.path, {"person": {"name": "Ada Lovelace"}})

    def left_over(self):
        return sorted(name for name in os.listdir(self.home) if name not in ("profile.json", "profile.json.lock"))

    def test_different_keys_all_kept(self):
        rounds = 15  # before 0.2.6 about half of the keys were lost
        sessions = [subprocess.Popen([sys.executable, "-I", "-c", MANY_SETS, LIB, name, str(rounds)],
                                     stdout=subprocess.PIPE, text=True, env=self.cli_env()) for name in "ab"]
        refused = [int(session.communicate(timeout=300)[0].strip() or -1) for session in sessions]
        self.assertEqual(refused, [0, 0])
        data = read(self.path)
        self.assertEqual(sorted(data["private"]), sorted(f"{name}{i}" for name in "ab" for i in range(rounds)))
        self.assertEqual(data["person"]["name"], "Ada Lovelace")
        self.assertEqual(self.left_over(), [])  # no temporary file stays
        self.assertEqual(os.path.getsize(self.path + ".lock"), 0)  # the lock file stays, empty

    def test_same_key_one_wins(self):
        current, rounds = None, 8
        for i in range(rounds):
            old = [] if current is None else ["--old", json.dumps(current)]
            values = [f"a{i}", f"b{i}"]
            sessions = [subprocess.Popen([sys.executable, "-I", LIB, "set", "person.phone", json.dumps(v), *old],
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=self.cli_env())
                        for v in values]
            codes = [session.wait(timeout=120) for session in sessions]
            self.assertEqual(sorted(codes), [0, 3], f"round {i}")  # one wrote, the other was told the value moved
            current = read(self.path)["person"]["phone"]
            self.assertEqual(current, values[codes.index(0)])
        self.assertEqual(len(read(self.path)["history"]), rounds - 1)  # every write but the first replaced a value

    def test_held_lock_refuses_then_frees(self):
        with open(self.path, "rb") as f:
            before = f.read()
        with P.locked(self.path):
            for args in (("set", "person.phone", '"+1 555 0100"'), ("erase", "person.name")):
                code, out, err = self.run_cli(*args, CENK_BASE_LOCK_WAIT="0.3")
                self.assertEqual((code, out), (1, ""), args)
                self.assertIn("is being written by another session: nothing was written", err)
                self.assertNotIn("Traceback", err)
            with open(self.path, "rb") as f:
                self.assertEqual(f.read(), before)
        self.assertEqual(self.run_cli("set", "person.phone", '"+1 555 0100"')[0], 0)
        self.assertEqual(self.left_over(), [])

    def test_killed_holder_frees_the_lock(self):
        holder = subprocess.Popen([sys.executable, "-I", "-c", HOLD_LOCK, LIB, self.path], stdout=subprocess.PIPE,
                                  text=True, env=self.cli_env())
        try:
            self.assertEqual(holder.stdout.readline().strip(), "held")
            self.assertEqual(self.run_cli("set", "person.phone", '"+1 555 0100"', CENK_BASE_LOCK_WAIT="0.3")[0], 1)
        finally:
            holder.kill()
            holder.wait(timeout=30)
            holder.stdout.close()
        self.assertEqual(self.run_cli("set", "person.phone", '"+1 555 0100"')[0], 0)
        self.assertEqual(read(self.path)["person"]["phone"], "+1 555 0100")

    def test_same_process_takes_it_again(self):
        os.environ["CENK_HOME"] = self.home
        os.environ["CENK_BASE_LOCK_WAIT"] = "0.3"
        try:
            with P.locked(self.path):
                self.assertEqual(P.set_value("person.phone", "+1 555 0100"), (self.path, True))
                self.assertEqual(P.erase("person.phone"), (self.path, True))
            self.assertEqual(P.HELD, {})
        finally:
            os.environ.pop("CENK_BASE_LOCK_WAIT", None)

    def test_no_lock_file_possible(self):
        os.makedirs(self.path + ".lock")  # a folder where the lock file would be: no lock can be taken
        os.environ["CENK_HOME"] = self.home
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(P.set_value("person.phone", "+1 555 0100"), (self.path, True))  # written, without a lock
        self.assertEqual(read(self.path)["person"]["phone"], "+1 555 0100")
        lines = err.getvalue().splitlines()  # 0.3.3: one line names the lock file and the reason
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith(f"No lock on {self.path}.lock ("), lines[0])
        self.assertIn("going on without it", lines[0])

    def test_nothing_locked_without_a_profile_to_write(self):
        old = os.path.join(self.claude, "claude", "profile.json")
        write(old, {"person": {"name": "Ada Lovelace"}})
        with self.assertRaises(P.ProfileError):  # an old place is read, never written
            P.set_value("person.phone", "+1 555 0100", **self.where)
        self.assertEqual(os.listdir(os.path.dirname(old)), ["profile.json"])
        os.remove(old)
        with self.assertRaises(P.ProfileError):  # no profile at all
            P.erase("person.phone", **self.where)
        self.assertFalse(os.path.exists(os.path.join(self.drive, "cenk")))

    def test_create_takes_the_lock(self):
        os.remove(self.path)
        with P.locked(self.path):
            code, out, err = self.run_cli("create", CENK_BASE_LOCK_WAIT="0.3")
            self.assertEqual((code, out), (1, ""))
            self.assertIn("another session", err)
            self.assertFalse(os.path.exists(self.path))
        self.assertEqual(self.run_cli("create")[0], 0)
        self.assertEqual(read(self.path), {})

    def test_left_over_copy_removed(self):
        """0.2.7: a killed writer's temporary copy holds every value; the next set, erase or create removes it."""
        os.environ["CENK_HOME"] = self.home
        left = os.path.join(self.home, ".profile.json.4242.1700000000000.tmp")
        theirs = [os.path.join(self.home, name) for name in (".profile.json.tmp", "profile.json.bak", "notes.1.2.tmp")]
        for path in theirs:  # not a writer's copy: the person's own files stay
            write(path, {})
        write(left, {"person": {"phone": "+1 555 0199"}})
        self.assertEqual(P.erase("person.phone"), (self.path, False))  # nothing to erase in the profile itself
        self.assertFalse(os.path.exists(left))
        write(left, {"person": {"phone": "+1 555 0199"}})
        self.assertEqual(P.set_value("person.name", "Ada Lovelace"), (self.path, False))  # unchanged, still swept
        self.assertFalse(os.path.exists(left))
        os.remove(self.path)
        write(left, {"person": {"phone": "+1 555 0199"}})
        P.create()
        self.assertFalse(os.path.exists(left))
        self.assertEqual([os.path.exists(path) for path in theirs], [True, True, True])

    def test_no_lock_only_an_old_copy_goes(self):
        os.makedirs(self.path + ".lock")  # no lock can be taken: a copy may be a live writer's
        os.environ["CENK_HOME"] = self.home
        left = os.path.join(self.home, ".profile.json.4242.1700000000000.tmp")
        write(left, {})
        with contextlib.redirect_stderr(io.StringIO()):  # "No lock on ...": test_no_lock_file_possible checks it
            P.set_value("person.phone", "+1 555 0100")
            self.assertTrue(os.path.exists(left))
            long_ago = os.path.getmtime(left) - 2 * P.TEMP_AGE
            os.utime(left, (long_ago, long_ago))
            P.set_value("person.phone", "+1 555 0101", old="+1 555 0100")
        self.assertFalse(os.path.exists(left))

    def test_writer_killed_before_the_replace(self):
        with open(self.path, "rb") as f:
            before = f.read()
        writer = subprocess.Popen([sys.executable, "-I", "-c", STUCK_WRITE, LIB], env=self.cli_env())
        try:
            for _ in range(400):  # until its temporary copy is there, 20 s at most
                if self.left_over():
                    break
                time.sleep(0.05)
            self.assertEqual(len(self.left_over()), 1)
        finally:
            writer.kill()
            writer.wait(timeout=30)
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), before)  # the profile is whole
        os.environ["CENK_HOME"] = self.home
        self.assertEqual(P.set_value("person.phone", "+1 555 0100"), (self.path, True))  # the lock was freed
        self.assertEqual(self.left_over(), [])  # and the killed writer's copy is gone
        self.assertEqual(read(self.path)["person"], {"name": "Ada Lovelace", "phone": "+1 555 0100"})

    def in_a_replace(self, path, seconds):
        """Another session in the middle of a replace of path that leaves no file for seconds; stop it with done().
        A command line started inside the gap needs about 0.5 s to look, so its gap is 3 s: the look falls inside."""
        writer = subprocess.Popen([sys.executable, "-I", "-c", GAP, LIB, path, seconds], stdout=subprocess.PIPE,
                                  text=True, encoding="utf-8", env=self.cli_env())
        self.assertEqual(writer.stdout.readline().strip(), "gone")
        self.assertFalse(os.path.exists(path))
        return writer

    def done(self, writer):
        self.assertEqual(writer.wait(timeout=30), 0)
        writer.stdout.close()

    def test_replace_with_a_moment_of_no_file(self):
        """0.3.2: on Google Drive for desktop a replace leaves a moment with no profile.json (3 of 53 reads made during
        writes said "No profile"). A reader and a writer wait for the writer's lock instead."""
        for args, want in ((("get", "person.name"), "Ada Lovelace"), (("set", "person.phone", '"+1 555 0100"'), None),
                           (("path",), None)):
            writer = self.in_a_replace(self.path, "3")
            try:
                code, out, err = self.run_cli(*args)
            finally:
                self.done(writer)
            self.assertEqual(code, 0, f"{args}: {err}")
            if want:
                self.assertEqual(out, want, args)
            if args == ("path",):
                self.assertTrue(P.same_file(out, self.path), out)
        self.assertEqual(read(self.path)["person"], {"name": "Ada Lovelace", "phone": "+1 555 0100"})

    def test_lookup_waits_out_a_replace(self):
        cloud = os.path.join(self.drive, "cenk", "profile.json")
        write(cloud, {"person": {"name": "Ada Lovelace"}})
        writer = self.in_a_replace(cloud, "1")
        try:
            found = P.locate(**self.where)  # in this process, at once; without the wait: no profile, or a later place
        finally:
            self.done(writer)
        self.assertEqual((found["scope"], found["path"]), ("cloud", cloud))

    def test_no_profile_beside_its_lock_file(self):
        os.remove(self.path)
        open(self.path + ".lock", "w").close()  # left by earlier writes; nobody holds it
        start = time.monotonic()
        code, out, err = self.run_cli("get", "person.name")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("No profile at", err)
        self.assertLess(time.monotonic() - start, 5)  # no wait for a lock nobody holds

    def test_lock_wait(self):
        try:
            for given, want in (("0.3", 0.3), ("abc", 10.0), ("0", 10.0), ("-1", 10.0), ("nan", 10.0), ("", 10.0)):
                os.environ["CENK_BASE_LOCK_WAIT"] = given
                self.assertEqual(P.lock_wait(), want, given)
        finally:
            os.environ.pop("CENK_BASE_LOCK_WAIT", None)


if __name__ == "__main__":
    unittest.main(verbosity=1)
