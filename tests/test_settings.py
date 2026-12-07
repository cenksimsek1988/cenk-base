"""Tests the settings of lib/profile.py (0.3.0) on made-up data in a throwaway folder: the key lists, get that answers
or fails, list, set checked against the list, a folder's own settings over the profile's, and files that are missing,
empty, cut or wrongly encoded. Not part of the plugin.

    python -I -B tests/test_settings.py

Clears CENK_HOME, CENK_PROFILE and the workbench's profile_path first and sets CENK_HOME to the throwaway folder, so
the person's real profile is never read. Most cases call main() in this process (a Python start costs about half a
second here); a few start the command line itself.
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
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, "lib", "profile.py")
for name in ("CENK_HOME", "CENK_PROFILE", "CLAUDE_PLUGIN_OPTION_PROFILE_PATH"):
    os.environ.pop(name, None)
spec = importlib.util.spec_from_file_location("cenk_profile", LIB)
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)

# The key list of a made-up plugin, acme: cenk-base knows none of it and reads it from the folder acme names.
ACME = {"topic": "acme", "about": "A made-up plugin.", "keys": {
    "drafts": {"type": "bool", "default": False, "meaning": "Acme may draft.", "read_by": ["acme"],
               "permission": "full"},
    "tone": {"type": "choice", "allowed": ["plain", "warm"], "default": "plain", "meaning": "How acme writes.",
             "read_by": ["acme"]},
    "facts": {"type": "choices", "allowed": ["a", "b", "c"], "default": [], "meaning": "What acme may fill.",
              "read_by": ["acme"], "permission": "full"},
    "motto": {"type": "text", "fact": "person.motto", "meaning": "A line acme signs with.", "read_by": ["acme"]}}}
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


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


def write_bytes(path, raw):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(raw)


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def raw(path):
    with open(path, "rb") as f:
        return f.read()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cenk-base-settings.")
        self.home = os.path.join(self.tmp, "home")
        self.path = os.path.join(self.home, "profile.json")
        self.claude = os.path.join(self.tmp, "claude-config")
        self.keys = os.path.join(self.tmp, "acme", "setting-keys")
        self.work = os.path.join(self.tmp, "work")  # acme's own main folder
        self.here = os.path.join(self.work, "cenk-settings.json")
        os.makedirs(self.claude)
        os.makedirs(self.work)
        write(os.path.join(self.keys, "acme.json"), ACME)
        os.environ.update(CENK_HOME=self.home, CLAUDE_CONFIG_DIR=self.claude)
        os.environ.pop("CENK_PROFILE", None)

    def tearDown(self):
        for name in ("CENK_HOME", "CENK_PROFILE", "CLAUDE_CONFIG_DIR"):
            os.environ.pop(name, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def profile(self, data):
        write(self.path, data)

    def run_main(self, *argv, keys=True, folder=False, stdin=""):
        """(exit code, stdout, stderr) of one command, run in this process as the command line runs it. keys: acme's
        key list is named; folder: acme's main folder is named."""
        out, err, code, before = io.StringIO(), io.StringIO(), 0, sys.stdin
        sys.stdin = io.StringIO(stdin)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    P.main(list(argv), key_dirs=[self.keys] if keys else [], folder=self.work if folder else None)
                except P.ProfileError as e:
                    print(e, file=sys.stderr)
                    code = e.code
        finally:
            sys.stdin = before
        self.assertNotIn("Traceback", err.getvalue())
        return code, out.getvalue().strip(), err.getvalue().strip()

    def refused(self, code, *argv, **how):
        """The command ends with the code and prints nothing on stdout; its stderr line."""
        got, out, err = self.run_main(*argv, **how)
        self.assertEqual((got, out), (code, ""), f"{argv}: {err}")
        self.assertTrue(err, argv)
        return err


class Get(Base):
    def test_unset_gives_the_default(self):
        self.profile({})
        for argv, want in ((("consent", "optional"), "false"), (("contact", "preferred_channel"), "email"),
                           (("contact", "allowed_channels"), "email, phone"), (("contact", "email"), "none"),
                           (("acme", "facts"), "none"), (("acme", "tone"), "plain")):
            self.assertEqual(self.run_main("get", *argv), (0, want, ""), argv)

    def test_no_profile_gives_the_default_and_says_so(self):
        code, out, err = self.run_main("get", "consent", "required_to_apply")
        self.assertEqual((code, out), (0, "false"))
        self.assertIn("No profile", err)

    def test_held_value_and_fact(self):
        self.profile({"person": {"email": "jane@example.com", "motto": "Onward"},
                      "settings": {"consent": {"required_to_apply": True}, "acme": {"facts": ["b", "a"]}}})
        self.assertEqual(self.run_main("get", "consent", "required_to_apply"), (0, "true", ""))
        self.assertEqual(self.run_main("get", "acme", "facts"), (0, "b, a", ""))
        self.assertEqual(self.run_main("get", "contact", "email"), (0, "jane@example.com", ""))
        self.assertEqual(self.run_main("get", "acme", "motto"), (0, "Onward", ""))
        P.set_value("settings.contact.email", "work@example.com", yes=True)
        self.assertEqual(self.run_main("get", "contact", "email"), (0, "work@example.com", ""))

    def test_one_door(self):
        """get settings.<topic>.<key> answers as get <topic> <key>: the default, not "not in the profile"."""
        self.profile({})
        self.assertEqual(self.run_main("get", "settings.consent.optional"), (0, "false", ""))
        self.assertEqual(self.refused(2, "get", "settings.consent.optinal"), self.refused(2, "get", "consent", "optinal"))
        self.assertEqual(self.run_main("get", "settings")[0], 1)  # the whole object is read as it is: none there

    def test_unknown_key_names_the_nearest(self):
        self.profile({})
        err = self.refused(2, "get", "contact", "prefered_channel")
        self.assertIn('No key "prefered_channel" in the topic contact. Nearest: preferred_channel', err)
        self.assertIn("allowed_channels", err)

    def test_value_the_key_does_not_take(self):
        for held in ("fax", ["email"], True, 3, None, ""):
            self.profile({"settings": {"contact": {"preferred_channel": held}}})
            self.assertIn("does not take", self.refused(1, "get", "contact", "preferred_channel"))
        for held in ("maybe", 1, [], None):
            self.profile({"settings": {"consent": {"optional": held}}})
            self.assertIn("true or false", self.refused(1, "get", "consent", "optional"))
        for held in (["a", "z"], ["a", "a"], 5, {"a": 1}):
            self.profile({"settings": {"acme": {"facts": held}}})
            self.refused(1, "get", "acme", "facts")
        for held in ("two\nlines", "none", 7, "  "):
            self.profile({"settings": {"acme": {"motto": held}}})
            self.refused(1, "get", "acme", "motto")

    def test_forms_of_before_still_read(self):
        self.profile({"settings": {"consent": {"optional": "yes", "required_to_apply": "No"},
                                   "acme": {"facts": "a, c"}}})
        self.assertEqual(self.run_main("get", "consent", "optional"), (0, "true", ""))
        self.assertEqual(self.run_main("get", "consent", "required_to_apply"), (0, "false", ""))
        self.assertEqual(self.run_main("get", "acme", "facts"), (0, "a, c", ""))

    def test_common_section_stays_a_fallback(self):
        self.profile({"settings": {"common": {"drafts": True, "tone": "warm"}, "acme": {"tone": "plain"}}})
        self.assertEqual(self.run_main("get", "acme", "drafts"), (0, "true", ""))
        self.assertEqual(self.run_main("get", "acme", "tone"), (0, "plain", ""))  # the topic's own first

    def test_topic_without_a_key_list_is_refused(self):
        """Since 0.4.0: a topic no loaded key list names is exit 2, never a value or an empty line."""
        self.profile({"settings": {"common": {"mode": "draft"}, "other": {"facts": ["a", "b"]}}})
        for argv in (("get", "other", "facts"), ("get", "other", "mode"), ("get", "other", "nothing"),
                     ("get", "settings.other.facts")):
            self.assertIn('No key list for the topic "other"', self.refused(2, *argv))
        self.assertIn("get settings.common.mode", self.refused(2, "get", "common", "mode"))
        self.assertEqual(self.run_main("get", "settings.other"), (0, '{\n  "facts": [\n    "a",\n    "b"\n  ]\n}', ""))
        self.assertIn("Its plugin has to ship one (setting-keys/other.json)", self.refused(2, "get", "other", "facts"))
        self.assertIn("setting-keys/acme.json", self.refused(2, "get", "acme", "drafts", keys=False))
        self.assertEqual(self.run_main("get", "settings.common.mode"), (0, "draft", ""))  # no topic: the raw value
        self.assertIn("Nearest: contact", self.run_main("get", "contat", "email")[2])

    def test_read_setting(self):
        self.profile({"person": {"motto": "Onward"}, "settings": {"acme": {"facts": ["a"], "drafts": "yes"}}})
        profile = P.load()
        values = [P.read_setting(profile, "acme", key, [self.keys]) for key in ("drafts", "tone", "facts", "motto")]
        self.assertEqual(values, [True, "plain", ["a"], "Onward"])
        self.assertIsNone(P.read_setting(profile, "contact", "teams"))
        for topic, key, code in (("acme", "nothing", 2), ("nothing", "drafts", 2)):
            with self.assertRaises(P.ProfileError) as e:
                P.read_setting(profile, topic, key, [self.keys])
            self.assertEqual(e.exception.code, code)


class Folder(Base):
    """A plugin's own main folder holds cenk-settings.json: its values win over the profile's."""

    def test_order(self):
        """The folder's value, the topic's own, settings.common, the profile fact (a text key's), the default: each
        answer written out, not computed by the code under test."""
        self.profile({})
        self.assertEqual(self.run_main("get", "acme", "motto", folder=True), (0, "none", ""))  # no fact, no default
        self.profile({"person": {"motto": "Onward"}})
        steps = (("motto", "Onward", "Common line", "Common line", "work line", "work line"),
                 ("tone", "plain", "warm", "warm", "plain", "plain"),
                 ("facts", "none", ["a"], "a", ["b", "c"], "b, c"),
                 ("drafts", "false", True, "true", False, "false"))
        for key, first, common, common_text, here, here_text in steps:
            self.assertEqual(self.run_main("get", "acme", key, folder=True), (0, first, ""), key)
            P.set_value(f"settings.common.{key}", common, yes=True)
            self.assertEqual(self.run_main("get", "acme", key, folder=True), (0, common_text, ""), key)
            P.set_value(f"settings.acme.{key}", common, yes=True)
            P.set_value(f"settings.common.{key}", here, old=common, yes=True)  # the topic's own wins over common
            self.assertEqual(self.run_main("get", "acme", key, folder=True), (0, common_text, ""), key)
            P.set_value(f"settings.acme.{key}", here, yes=True, file=self.here)
            self.assertEqual(self.run_main("get", "acme", key, folder=True), (0, here_text, ""), key)
            self.assertEqual(self.run_main("get", "acme", key), (0, common_text, ""), key)  # no folder: the profile
        self.assertEqual(P.read_setting(P.load(), "acme", "facts", [self.keys], self.work), ["b", "c"])

    def test_folder_without_the_file(self):
        self.profile({"settings": {"acme": {"tone": "warm"}}})
        self.assertEqual(self.run_main("get", "acme", "tone", folder=True), (0, "warm", ""))
        self.assertFalse(os.path.exists(self.here))  # a read makes no file

    def test_folder_file_in_a_replace(self):
        """0.3.2: a folder's cenk-settings.json that another session's replace leaves gone for a moment (Google Drive
        for desktop) is waited for, not read as missing, which would answer with the profile's value."""
        self.profile({"settings": {"acme": {"tone": "plain"}}})
        write(self.here, {"settings": {"acme": {"tone": "warm"}}})
        writer = subprocess.Popen([sys.executable, "-I", "-B", "-c", GAP, LIB, self.here, "1"], stdout=subprocess.PIPE,
                                  text=True, encoding="utf-8", env=dict(os.environ))
        try:
            self.assertEqual(writer.stdout.readline().strip(), "gone")
            self.assertEqual(self.run_main("get", "acme", "tone", folder=True), (0, "warm", ""))
        finally:
            self.assertEqual(writer.wait(timeout=30), 0)
            writer.stdout.close()

    def test_folder_file_that_cannot_be_read(self):
        self.profile({"settings": {"acme": {"tone": "warm"}}})
        cut = b'{"settings": {"acme": {"tone"'
        for what, body in (("0 bytes", b""), ("cut", cut), ("UTF-16", json.dumps({"settings": {}}).encode("utf-16")),
                           ("a byte that is no UTF-8", b'{"a": "\xff"}'), ("a list", b"[]"),
                           ("settings no object", b'{"settings": []}'),
                           ("topic no object", b'{"settings": {"acme": "warm"}}')):
            write_bytes(self.here, body)
            for argv in (("get", "acme", "tone"), ("list", "acme"),
                         ("set", "settings.acme.tone", "plain", "--here", "--yes")):
                self.refused(1, *argv, folder=True)
            self.assertEqual(raw(self.here), body, what)
        write_bytes(self.here, b"\xef\xbb\xbf" + json.dumps({"settings": {"acme": {"tone": "plain"}}}).encode())
        self.assertEqual(self.run_main("get", "acme", "tone", folder=True), (0, "plain", ""))  # a BOM reads

    def test_a_write_names_its_layer(self):
        self.profile({})
        before = raw(self.path)
        self.assertIn("--here", self.refused(2, "set", "settings.acme.tone", "warm", "--yes", folder=True))
        self.refused(2, "set", "settings.acme.tone", "warm", "--yes", "--here", "--common", folder=True)
        self.refused(2, "set", "settings.acme.tone", "warm", "--yes", "--here")  # no folder named
        self.refused(2, "set", "person.phone", '"+1 555 0100"', "--here", folder=True)  # a fact: the profile only
        self.refused(2, "get", "acme", "tone", "--here", folder=True)
        self.assertEqual(raw(self.path), before)
        self.assertFalse(os.path.exists(self.here))
        err = self.refused(1, "set", "settings.acme.tone", "warm", "--here", folder=True)
        self.assertIn("settings.acme.tone is a setting for this folder only", err)
        self.assertIn("every cenk plugin", self.refused(1, "set", "settings.acme.tone", "warm", "--common", folder=True))
        self.assertEqual(self.run_main("set", "settings.acme.tone", "warm", "--here", "--yes", folder=True)[0], 0)
        self.assertEqual(read(self.here), {"settings": {"acme": {"tone": "warm"}}})
        self.assertEqual(raw(self.path), before)
        self.assertEqual(self.run_main("set", "settings.acme.drafts", "yes", "--common", "--yes", folder=True)[0], 0)
        self.assertEqual(read(self.path), {"settings": {"acme": {"drafts": True}}})
        self.assertEqual(self.run_main("set", "person.phone", '"+1 555 0100"', folder=True)[0], 0)  # a fact: no flag

    def test_common_is_the_profiles_only(self):
        """0.3.3: settings.common in a folder's file is read by nothing; set refuses it, erase still takes one away."""
        self.profile({})
        err = self.refused(2, "set", "settings.common.tone", "warm", "--here", "--yes", folder=True)
        self.assertIn("Use --common", err)
        self.assertFalse(os.path.exists(self.here))
        self.assertEqual(self.run_main("set", "settings.common.tone", "warm", "--common", "--yes", folder=True)[0], 0)
        write(self.here, {"settings": {"common": {"tone": "warm"}}})  # written before 0.3.3
        self.assertEqual(self.run_main("erase", "settings.common.tone", "--here", "--yes", folder=True)[0], 0)
        self.assertEqual(read(self.here), {"settings": {"common": {}}})

    def test_folder_writes_like_the_profile(self):
        """Compare-and-set, history, erase and the lock, on the folder's file."""
        self.profile({})
        run = lambda *argv: self.run_main(*argv, "--here", folder=True)
        self.assertEqual(run("set", "settings.acme.tone", "warm", "--yes")[0], 0)
        self.assertEqual(run("set", "settings.acme.tone", "plain", "--yes")[0], 3)
        self.assertEqual(run("set", "settings.acme.tone", "plain", "--old", "warm", "--yes")[0], 0)
        self.assertEqual(read(self.here)["history"][0]["old"], "warm")
        self.assertTrue(os.path.exists(self.here + ".lock"))
        with P.locked(self.here):
            os.environ["CENK_BASE_LOCK_WAIT"] = "0.3"
            try:
                held = subprocess.run([sys.executable, "-I", "-B", LIB, "--keys", self.keys, "--folder", self.work, "set",
                                       "settings.acme.tone", "warm", "--old", "plain", "--here", "--yes"],
                                      capture_output=True, text=True, encoding="utf-8", env=dict(os.environ),
                                      timeout=120)
            finally:
                os.environ.pop("CENK_BASE_LOCK_WAIT", None)
        self.assertEqual((held.returncode, held.stdout), (1, ""))
        self.assertIn("another session", held.stderr)
        self.assertEqual(run("erase", "settings.acme.tone")[0], 1)
        self.assertEqual(run("erase", "settings.acme.tone", "--yes")[0], 0)
        self.assertEqual(read(self.here), {"settings": {"acme": {}}, "history": []})
        self.assertIn("is not in", run("erase", "settings.acme.tone", "--yes")[1])
        self.refused(2, "erase", "person.phone", "--here", folder=True)
        with self.assertRaises(P.ProfileError):
            P.set_value("person.phone", "+1 555 0100", file=self.here)  # a folder holds settings only
        shutil.rmtree(self.work)
        self.refused(1, "set", "settings.acme.tone", "warm", "--here", "--yes", folder=True)  # no such folder


class Set(Base):
    def setUp(self):
        super().setUp()
        self.profile({})

    def held(self, key):
        return P.get(key)

    def test_plain_words_and_json(self):
        for key, typed, want in (
                ("settings.consent.optional", "yes", True), ("settings.consent.optional", "no", False),
                ("settings.consent.optional", "TRUE", True), ("settings.consent.optional", "false", False),
                ("settings.acme.tone", "warm", "warm"), ("settings.acme.tone", '"plain"', "plain"),
                ("settings.acme.facts", "a,b", ["a", "b"]), ("settings.acme.facts", " c , a ", ["c", "a"]),
                ("settings.acme.facts", "none", []), ("settings.acme.facts", '["b"]', ["b"]),
                ("settings.acme.motto", "Ever onward", "Ever onward"), ("settings.acme.motto", '"Quoted"', "Quoted")):
            now = self.held(key)
            old = () if now is P.ABSENT else ("--old", json.dumps(now))
            self.assertEqual(self.run_main("set", key, typed, *old, "--yes")[0], 0, (key, typed))
            self.assertEqual(self.held(key), want, (key, typed))
            self.assertIs(type(self.held(key)), type(want))

    def test_not_allowed_writes_nothing(self):
        before = raw(self.path)
        for key, typed in (("settings.consent.optional", "maybe"), ("settings.consent.optional", '"yes"'),
                           ("settings.consent.optional", "1"), ("settings.acme.tone", "loud"),
                           ("settings.acme.tone", "true"), ("settings.acme.facts", "a,z"),
                           ("settings.acme.facts", "a,a"), ("settings.acme.facts", '["a", 1]'),
                           ("settings.acme.facts", "[cut"), ("settings.acme.motto", "none"),
                           ("settings.acme.motto", '"two\\nlines"'), ("settings.acme.motto", "  ")):
            err = self.refused(2, "set", key, typed, "--yes")
            self.assertIn("is not allowed: the key takes", err, (key, typed))
        self.assertIn("erase the key", self.refused(2, "set", "settings.acme.motto", "none", "--yes"))
        self.assertIn("Nearest: optional", self.refused(2, "set", "settings.consent.optinal", "yes", "--yes"))
        for key in ("settings", "settings.consent", "settings.consent.optional.deep", "settings.common"):
            self.assertIn("one key at a time", self.refused(2, "set", key, "{}", "--yes"), key)
        self.assertEqual(raw(self.path), before)

    def test_still_needs_the_yes_and_the_old_value(self):
        before = raw(self.path)
        self.assertIn("settings.consent.optional is a setting:", self.refused(1, "set", "settings.consent.optional", "yes"))
        self.assertEqual(raw(self.path), before)
        self.assertEqual(self.run_main("set", "settings.consent.optional", "yes", "--yes")[0], 0)
        self.assertEqual(self.run_main("set", "settings.consent.optional", "no", "--yes")[0], 3)
        self.assertEqual(self.run_main("set", "settings.consent.optional", "no", "--old", "no", "--yes")[0], 3)
        self.assertEqual(self.run_main("set", "settings.consent.optional", "no", "--old", "yes", "--yes")[0], 0)
        self.assertIs(self.held("settings.consent.optional"), False)
        self.assertEqual(self.run_main("set", "settings.consent.optional", "no", "--yes")[:2],
                         (0, "unchanged: settings.consent.optional already holds this value"))

    def test_form_of_before(self):
        """The word "yes" from before 0.3.0: the same value is no change; --old yes or true both meet it."""
        self.profile({"settings": {"consent": {"optional": "yes", "required_to_apply": "yes"}}})
        before = raw(self.path)
        self.assertEqual(self.run_main("set", "settings.consent.optional", "true", "--yes")[1],
                         "unchanged: settings.consent.optional already holds this value")
        self.assertEqual(raw(self.path), before)
        self.assertEqual(self.run_main("set", "settings.consent.optional", "false", "--old", "true", "--yes")[0], 0)
        self.assertEqual(self.run_main("set", "settings.consent.required_to_apply", "no", "--old", "yes", "--yes")[0], 0)
        self.assertEqual(read(self.path)["settings"]["consent"], {"optional": False, "required_to_apply": False})

    def test_repairing_a_value_the_key_does_not_take(self):
        self.profile({"settings": {"acme": {"tone": "loud", "facts": 5}}})
        self.assertEqual(self.run_main("set", "settings.acme.tone", "warm", "--yes")[0], 3)
        self.assertEqual(self.run_main("set", "settings.acme.tone", "warm", "--old", "loud", "--yes")[0], 0)
        self.assertEqual(self.run_main("set", "settings.acme.facts", "a", "--old", "5", "--yes")[0], 0)
        self.assertEqual(read(self.path)["settings"]["acme"], {"tone": "warm", "facts": ["a"]})

    def test_stdin(self):
        self.assertEqual(self.run_main("set", "settings.acme.motto", "-", "--yes", stdin='"Private line"')[0], 0)
        both = json.dumps({"old": "Private line", "new": "Another line"})
        self.assertEqual(self.run_main("set", "settings.acme.motto", "-", "--old", "-", "--yes", stdin=both)[0], 0)
        self.assertEqual(self.held("settings.acme.motto"), "Another line")
        bad = json.dumps({"old": "Another line", "new": ["a list"]})
        self.refused(2, "set", "settings.acme.motto", "-", "--old", "-", "--yes", stdin=bad)
        self.assertEqual(self.run_main("set", "settings.consent.optional", "yes", "--old", "-", "--yes",
                                       stdin="false")[0], 3)

    def test_common_section(self):
        self.assertEqual(self.run_main("set", "settings.common.drafts", "yes", "--yes"), (
            0, f"set settings.common.drafts in {self.path}", ""))
        self.assertIs(self.held("settings.common.drafts"), True)
        self.refused(2, "set", "settings.common.drafts", "maybe", "--yes")
        code, out, err = self.run_main("set", "settings.common.mode", '"draft"', "--yes")  # no list names it
        self.assertEqual(code, 0)
        self.assertIn("No loaded key list names the key mode", err)

    def test_topic_without_a_key_list_is_not_written(self):
        """Since 0.4.0: exit 2, the file byte-identical; erase still takes such a topic away."""
        self.profile({"settings": {"other": {"mode": "draft"}}})
        with open(self.path, "rb") as f:
            before = f.read()
        for argv in (("set", "settings.other.mode", '"confirm"', "--old", '"draft"', "--yes"),
                     ("set", "settings.other.new", '"x"', "--yes"),
                     ("set", "settings.other", '{"mode": "confirm"}', "--old", '{"mode": "draft"}', "--yes"),
                     ("set", "settings.other.a.b", '"x"', "--yes"),
                     ("set", "settings.other.send_mode", '"confirm"')):
            self.assertIn('No key list for the topic "other". Its plugin has to ship one', self.refused(2, *argv))
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(self.run_main("erase", "settings.other", "--yes")[0], 0)
        self.assertIs(self.held("settings.other"), P.ABSENT)


class Listing(Base):
    def test_every_key_with_its_value(self):
        self.profile({"person": {"email": "jane@example.com"}, "settings": {"contact": {"preferred_channel": "teams"}}})
        code, out, err = self.run_main("list")
        self.assertEqual((code, err), (0, ""))
        lines = out.splitlines()
        self.assertEqual(lines[0], f"Layers: common {self.path} (no folder named: a folder's own values are not shown)")
        for line in ("contact.preferred_channel = teams (common)", "contact.email = jane@example.com (fact person.email)",
                     "contact.allowed_channels = email, phone (default)",
                     "consent.optional = false (default) [permission, set by name only]",
                     "consent.required_to_apply = false (default) [permission]",
                     "acme.facts = none (default) [permission]", "contact.teams = none (default)"):
            self.assertIn(line, lines)
        after = lines[lines.index("contact.preferred_channel = teams (common)") + 1]
        self.assertEqual(after, "    one of: email, phone, teams, whatsapp, linkedin. The one channel named where a "
                                "form allows only one. Read by: cenk-jobs.")
        self.assertEqual(len(lines), 1 + 2 * (7 + 2 + 4))

    def test_one_topic_and_an_unknown_one(self):
        self.profile({})
        code, out, _ = self.run_main("list", "consent")
        self.assertEqual((code, len(out.splitlines())), (0, 5))
        self.assertIn('No key list for the topic "consnt". Nearest: consent', self.refused(2, "list", "consnt"))
        self.refused(2, "list", "consent", "contact")
        self.refused(2, "list", "acme", keys=False)

    def test_folder_value_and_what_it_overrides(self):
        self.profile({"person": {"email": "jane@example.com"}, "settings": {"contact": {"preferred_channel": "teams"}}})
        write(self.here, {"settings": {"contact": {"preferred_channel": "whatsapp", "email": "work@example.com"}}})
        code, out, _ = self.run_main("list", "contact", folder=True)
        lines = out.splitlines()
        self.assertEqual(lines[0], f"Layers: folder {self.here}; common {self.path}")
        self.assertIn("contact.preferred_channel = whatsapp (folder; common: teams)", lines)
        self.assertIn("contact.email = work@example.com (folder; fact person.email: jane@example.com)", lines)
        os.remove(self.here)
        self.assertIn("(not there yet)", self.run_main("list", "contact", folder=True)[1].splitlines()[0])
        os.remove(self.path)
        self.assertIn("common no profile yet", self.run_main("list", "consent")[1].splitlines()[0])

    def test_problems_and_notes(self):
        self.profile({"settings": {"contact": {"prefered_channel": "teams", "preferred_channel": "fax"},
                                   "common": {"mode": "draft", "tone": "loud"}, "other": {"x": 1}}})
        write(self.here, {"settings": {"common": {"tone": "warm"}, "acme": {"facts": ["z"]}}})
        code, out, err = self.run_main("list", folder=True)
        self.assertEqual(code, 1)
        self.assertIn("6 of the settings need a repair", err)
        for line in (
                "PROBLEM settings.contact.prefered_channel (common): set, and no such key. Nearest: preferred_channel, "
                "allowed_channels. Nothing reads it. After the person's yes: erase settings.contact.prefered_channel "
                "--yes --common",
                'PROBLEM settings.contact.preferred_channel (common): holds "fax", which the key does not take: one '
                "of: email, phone, teams, whatsapp, linkedin. Reading it fails until it is set again.",
                'PROBLEM settings.common.tone (common): holds "loud", which the key does not take: one of: plain, '
                "warm. Reading it fails until it is set again.",
                "PROBLEM settings.common (folder): a folder's settings have no common section. Nothing reads it.",
                "NOTE settings.common.mode (common): no loaded key list names this key.",
                "PROBLEM settings.other (common): no loaded key list names this topic, so nothing reads it here. "
                "If its plugin is installed, run list through that plugin's own command, which names its key list; "
                "if not, after the person's yes: erase settings.other --yes --common",
                "contact.preferred_channel = ? (not allowed)", "acme.facts = ? (not allowed) [permission]"):
            self.assertIn(line, out.splitlines())
        code, out, err = self.run_main("list", "consent", folder=True)  # none of it is about consent
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("PROBLEM", out)
        self.assertNotIn("NOTE", out)

    def test_json(self):
        self.profile({"settings": {"acme": {"facts": ["a"], "tone": "loud"}}})
        code, out, err = self.run_main("list", "acme", "--json")
        report = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(sorted(report), ["layers", "notes", "problems", "rows"])
        rows = {row["key"]: row for row in report["rows"]}
        self.assertEqual((rows["facts"]["value"], rows["facts"]["source"], rows["facts"]["allowed"]),
                         (["a"], "common", ["a", "b", "c"]))
        self.assertEqual((rows["drafts"]["value"], rows["drafts"]["source"], rows["drafts"]["default"]),
                         (False, "default", False))
        self.assertEqual((rows["tone"]["value"], rows["tone"]["source"]), (None, "not allowed"))
        self.assertEqual(len(report["problems"]), 1)
        self.assertEqual(P.settings_report(P.load(), [self.keys], None, "acme"), report)


class Lists(Base):
    """A key list that is broken stops every setting: exit 1 naming the file, never a guess."""

    def broken(self, data, name="acme.json", body=None):
        bad = os.path.join(self.tmp, "bad", "setting-keys")
        shutil.rmtree(bad, ignore_errors=True)
        if body is None:
            write(os.path.join(bad, name), data)
        else:
            write_bytes(os.path.join(bad, name), body)
        before = raw(self.path) if os.path.exists(self.path) else None
        for argv in (["get", "consent", "optional"], ["list"], ["set", "settings.consent.optional", "yes", "--yes"]):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                with self.assertRaises(P.ProfileError) as e:
                    P.main(argv, key_dirs=[bad])
            self.assertEqual((e.exception.code, out.getvalue()), (1, ""), (argv, data))
            self.assertNotIn("Traceback", err.getvalue())
            self.assertIn(os.path.join(bad, name), str(e.exception))
        self.assertEqual(raw(self.path) if os.path.exists(self.path) else None, before)  # the set wrote nothing
        return str(e.exception)

    def with_key(self, **changes):
        entry = dict(ACME["keys"]["tone"], **changes)
        return {"topic": "acme", "keys": {"tone": {k: v for k, v in entry.items() if v is not None}}}

    def test_own_lists(self):
        lists = P.key_lists()
        self.assertEqual(sorted(lists), ["consent", "contact"])
        self.assertEqual(list(lists["contact"]["keys"]), ["email", "phone", "teams", "whatsapp", "linkedin",
                                                         "preferred_channel", "allowed_channels"])
        with open(LIB, encoding="utf-8") as f:
            self.assertNotIn("cenk-jobs", f.read())  # cenk-base names no plugin: each names its own keys folder

    def test_file_shapes(self):
        self.profile({})
        self.broken(None, body=b"")
        self.broken(None, body=b'{"topic": "acme", "keys": {')
        self.broken(None, body=b'{"topic": "acm\xff"}')
        self.broken([ACME])
        self.broken(dict(ACME, topic="other"))
        self.broken(dict(ACME, topic="common"), name="common.json")
        self.broken(dict(ACME, extra=1))
        self.broken({"topic": "acme"})
        self.broken({"topic": "acme", "keys": {}})
        self.broken({"topic": "acme", "keys": {"a b": ACME["keys"]["tone"]}})
        self.broken({"topic": "acme", "keys": {"tone": "warm"}})
        self.assertIn("two key lists", self.broken(dict(ACME, topic="consent"), name="consent.json"))

    def test_entries(self):
        self.profile({})
        for changes in ({"type": "word"}, {"type": None}, {"meaning": None}, {"meaning": "two\nlines"},
                        {"read_by": None}, {"read_by": []}, {"read_by": "acme"}, {"allowed": None}, {"allowed": []},
                        {"allowed": ["plain", "plain"]}, {"allowed": ["plain", "none"]}, {"allowed": ["a b", "plain"]},
                        {"default": "loud"}, {"default": None}, {"default": ["plain"]}, {"fact": "person.tone"},
                        {"defualt": "plain"}, {"type": "bool"}, {"type": "choices"},
                        {"type": "text", "allowed": None, "default": None, "fact": "settings.acme.tone"},
                        {"type": "text", "allowed": None, "default": None, "fact": "person..x"},
                        {"type": "text", "allowed": None, "default": "none"}):
            self.broken(self.with_key(**changes))

    def test_permissions(self):
        self.profile({})
        for changes in ({"permission": "yes"}, {"permission": True}, {"permission": "full"},
                        {"type": "choices", "default": ["plain"], "permission": "full"}):
            self.broken(self.with_key(**changes))  # a word, not a mark; a choice is no permission; default not off
        bool_key = {"topic": "acme", "keys": {"drafts": dict(ACME["keys"]["drafts"], default=True)}}
        self.assertIn("its default is off", self.broken(bool_key))
        text_key = {"topic": "acme", "keys": {"motto": dict(ACME["keys"]["motto"], permission="by-name")}}
        self.broken(text_key)

    def test_folder_named_but_missing(self):
        self.profile({})
        with self.assertRaises(P.ProfileError) as e:
            P.key_lists([os.path.join(self.tmp, "no-such")])
        self.assertEqual(e.exception.code, 1)
        self.assertEqual(sorted(P.key_lists([self.keys, self.keys])), ["acme", "consent", "contact"])  # named twice


class Full(Base):
    """Full mode: every permission on in one write, after the person's yes to the list it prints."""

    def setUp(self):
        super().setUp()
        self.profile({"person": {"name": "Ada Lovelace"}, "excluded": ["Acme Corp"]})

    def test_asks_first_with_the_list(self):
        before = raw(self.path)
        code, out, err = self.run_main("full")
        self.assertEqual(code, 1)
        self.assertIn("3 settings: nothing was written. Ask the person first", err)
        lines = out.splitlines()
        self.assertEqual(lines[0], f"Permissions ({self.path}):")
        self.assertEqual([line.split(":")[0] for line in lines[1:]],
                         ["  acme.drafts", "  acme.facts", "  consent.required_to_apply", "  consent.optional"])
        self.assertIn("  acme.facts: none (default) -> a, b, c. What acme may fill.", lines)
        self.assertIn("  consent.required_to_apply: false (default) -> true. Claude may tick a consent that a form "
                      "requires to send the application: its privacy notice, the use of the data for this "
                      "application.", lines)
        self.assertTrue([line for line in lines
                         if line.startswith("  consent.optional: false (default), stays: set by its own name only.")])
        self.assertEqual(raw(self.path), before)

    def test_on_then_off(self):
        code, out, _ = self.run_main("full", "--yes")
        self.assertEqual(code, 0)
        self.assertIn("set 3 permissions in", out.splitlines()[-1])
        data = read(self.path)
        self.assertEqual(data["settings"], {"acme": {"drafts": True, "facts": ["a", "b", "c"]},
                                            "consent": {"required_to_apply": True}})
        self.assertEqual((data["person"], data["excluded"]), ({"name": "Ada Lovelace"}, ["Acme Corp"]))
        self.assertNotIn("history", data)  # nothing was replaced
        self.assertEqual(self.run_main("full", "--yes")[1].splitlines()[-1], "nothing to change")
        self.assertEqual(self.run_main("get", "consent", "optional"), (0, "false", ""))  # by name only
        self.assertEqual(self.run_main("set", "settings.consent.optional", "yes", "--yes")[0], 0)
        code, out, _ = self.run_main("list", "--permissions")
        rows = [line for line in out.splitlines()[1:] if not line.startswith("    ")]
        self.assertEqual(rows, ["acme.drafts = true (common) [permission]",
                                "acme.facts = a, b, c (common) [permission]",
                                "consent.required_to_apply = true (common) [permission]",
                                "consent.optional = true (common) [permission, set by name only]"])
        self.assertEqual(self.run_main("set", "settings.acme.drafts", "no", "--old", "yes", "--yes")[0], 0)  # one
        self.assertEqual(self.run_main("full", "--off")[0], 1)
        code, out, _ = self.run_main("full", "--off", "--yes")
        self.assertEqual(code, 0)
        self.assertIn("  acme.drafts: false (common), already false there. Acme may draft.", out.splitlines())
        data = read(self.path)
        self.assertEqual(data["settings"], {"acme": {"drafts": False, "facts": []},
                                            "consent": {"required_to_apply": False, "optional": False}})
        self.assertEqual(len(data["history"]), 4)  # drafts by name, then facts, required_to_apply and optional

    def test_a_value_the_key_does_not_take(self):
        """0.3.3: full lists it and replaces it after the yes; before, full stopped with exit 1."""
        self.profile({"settings": {"consent": {"required_to_apply": "maybe"}}})
        code, out, _ = self.run_main("full")
        self.assertEqual(code, 1)
        self.assertIn('  consent.required_to_apply: holds "maybe" (common), which the key does not take -> true. '
                      "Claude may tick a consent that a form requires to send the application: its privacy notice, "
                      "the use of the data for this application.", out.splitlines())
        code, out, _ = self.run_main("full", "--yes")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[-1].split(" in ")[0], "set 3 permissions")
        data = read(self.path)
        self.assertIs(data["settings"]["consent"]["required_to_apply"], True)
        self.assertEqual([(h["old"], h["new"]) for h in data["history"]], [("maybe", True)])

    def test_a_later_permission_stays_off(self):
        self.assertEqual(self.run_main("full", "--yes")[0], 0)
        send = {"type": "bool", "default": False, "permission": "full", "meaning": "Acme may send.",
                "read_by": ["acme"]}
        write(os.path.join(self.keys, "acme.json"), dict(ACME, keys=dict(ACME["keys"], send=send)))
        self.assertEqual(self.run_main("get", "acme", "send"), (0, "false", ""))
        self.assertIn("acme.send = false (default) [permission]", self.run_main("list", "--permissions")[1])
        code, out, _ = self.run_main("full")
        self.assertEqual(code, 1)
        self.assertIn("  acme.send: false (default) -> true. Acme may send.", out.splitlines())

    def test_layers(self):
        self.assertIn("--here", self.refused(2, "full", "--yes", folder=True))
        self.refused(2, "full", "--yes", "--here")  # no folder named
        self.refused(2, "full", "consent")
        self.refused(2, "list", "--off")
        code, out, err = self.run_main("full", "--here", folder=True)
        self.assertEqual(code, 1)
        self.assertIn(f"for this folder only ({self.here})", err)
        self.assertEqual(self.run_main("full", "--here", "--yes", folder=True)[0], 0)
        self.assertEqual(read(self.here)["settings"]["consent"], {"required_to_apply": True})
        self.assertNotIn("settings", read(self.path))
        code, out, _ = self.run_main("full", "--common", "--off", folder=True)
        self.assertEqual(code, 0)  # nothing on in the profile: nothing to turn off there
        code, out, _ = self.run_main("full", "--common", folder=True)
        self.assertIn("  consent.required_to_apply: true (folder) -> true. (the folder's own value stays in force "
                      "there)", out)
        self.assertEqual(self.run_main("get", "consent", "required_to_apply", folder=True), (0, "true", ""))

    def test_old_forms_and_no_profile(self):
        self.profile({"settings": {"consent": {"required_to_apply": "yes"}}})
        code, out, _ = self.run_main("full", "--yes")
        self.assertIn("  consent.required_to_apply: true (common), already true there.", out)
        os.remove(self.path)
        self.assertIn("No profile", self.refused(1, "full", "--yes"))
        self.assertFalse(os.path.exists(self.path))

    def test_set_many_compare_and_set(self):
        self.profile({"settings": {"consent": {"required_to_apply": False}}})
        before = raw(self.path)
        changes = [("settings.acme.drafts", P.ABSENT, True), ("settings.consent.required_to_apply", True, True)]
        with self.assertRaises(P.ProfileError) as e:  # another session changed one since the list was read
            P.set_many(changes, yes=True)
        self.assertEqual(e.exception.code, 3)
        self.assertEqual(raw(self.path), before)
        with self.assertRaises(P.ProfileError) as e:
            P.set_many(changes)
        self.assertEqual(e.exception.code, 1)
        with self.assertRaises(P.ProfileError) as e:
            P.set_many([("person.name", P.ABSENT, "x")], yes=True)
        self.assertEqual(e.exception.code, 2)
        self.assertEqual(P.set_many([("settings.acme.drafts", P.ABSENT, True)], yes=True), (self.path, 1))


class Files(Base):
    """A profile that is missing, empty, cut or wrongly encoded: the exit code, nothing on stdout, no traceback."""

    COMMANDS = (("get", "consent", "optional"), ("list", "consent"),
                ("set", "settings.consent.optional", "yes", "--yes"))

    def test_missing(self):
        self.assertEqual(self.run_main(*self.COMMANDS[0])[:2], (0, "false"))
        self.assertEqual(self.run_main(*self.COMMANDS[1])[0], 0)
        self.assertIn("No profile", self.refused(1, *self.COMMANDS[2]))
        self.assertFalse(os.path.exists(self.home))

    def test_unreadable(self):
        good = json.dumps({"settings": {"consent": {"optional": True}}})
        for what, body in (("0 bytes", b""), ("cut", good.encode()[:-9]), ("UTF-16", good.encode("utf-16")),
                           ("UTF-16 without a mark", good.encode("utf-16-le")),
                           ("a byte that is no UTF-8", b'{"settings": {"consent": {"optional": "\xff"}}}'),
                           ("a list at the top", b"[]"), ("null at the top", b"null"),
                           ("settings no object", b'{"settings": []}'),
                           ("the topic no object", b'{"settings": {"consent": true}}')):
            write_bytes(self.path, body)
            for argv in self.COMMANDS:
                self.refused(1, *argv)
            self.assertEqual(raw(self.path), body, what)
        write_bytes(self.path, b'{"settings": {"common": 1}}')  # every read falls back to it; a write of a topic does not
        for argv in self.COMMANDS[:2]:
            self.refused(1, *argv)
        self.assertEqual(self.run_main(*self.COMMANDS[2])[0], 0)

    def test_bom(self):
        write_bytes(self.path, b"\xef\xbb\xbf" + json.dumps({"settings": {"consent": {"optional": True}}}).encode())
        self.assertEqual(self.run_main(*self.COMMANDS[0]), (0, "true", ""))
        self.assertEqual(self.run_main(*self.COMMANDS[1])[0], 0)
        self.assertEqual(self.run_main(*self.COMMANDS[2])[0], 0)


class CommandLine(Base):
    """The command line itself, started as a session starts it."""

    def cli(self, *args):
        r = subprocess.run([sys.executable, "-I", "-B", LIB, *args], capture_output=True, text=True, encoding="utf-8",
                           env=dict(os.environ), timeout=120)
        return r.returncode, r.stdout.strip(), r.stderr.strip()

    def test_options_and_help(self):
        self.profile({})
        self.assertEqual(self.cli("--keys", self.keys, "--folder", self.work, "set", "settings.acme.facts", "a,c",
                                  "--here", "--yes")[0], 0)
        self.assertEqual(self.cli("get", "acme", "facts", "--folder", self.work, "--keys", self.keys), (0, "a, c", ""))
        self.assertEqual(self.cli("--keys", self.keys, "get", "acme", "facts"), (0, "none", ""))
        for args in (("--keys",), ("get", "acme", "facts", "--folder"), ("--keys", "--folder", self.work, "list"),
                     ("list", "--yes"), ("get", "consent", "optional", "--json"), ("bogus",), ()):
            code, out, err = self.cli(*args)
            self.assertEqual((code, out, err.splitlines()[0][:18]), (2, "", "usage: profile.py "), args)
        for args in (("--help",), ("list", "--help"), ("-h",)):
            code, out, err = self.cli(*args)
            self.assertEqual((code, err), (0, ""), args)
            self.assertIn("list [<topic>]", out)
        code, out, err = self.cli("list", "consent")
        self.assertEqual((code, len(out.splitlines())), (0, 5))

    def test_missing_keys_folder(self):
        self.profile({})
        missing = os.path.join(self.tmp, "nowhere", "setting-keys")
        for args in (("--keys", missing, "get", "consent", "optional"), ("--keys", missing, "list")):
            code, out, err = self.cli(*args)
            self.assertEqual((code, out), (1, ""), args)
            self.assertIn(missing, err)
            self.assertNotIn("Traceback", err)

    def test_two_writers_of_a_folder(self):
        self.profile({})
        names = [f"{n}{i}" for n in "ab" for i in range(8)]
        write(os.path.join(self.keys, "race.json"), {"topic": "race", "about": "Two writers.", "keys": {
            name: {"type": "text", "meaning": "A key.", "read_by": ["race"]} for name in names}})
        script = ("import subprocess, sys\n"
                  "lib, keys, work, name = sys.argv[1:5]\n"
                  "print(sum(subprocess.run([sys.executable, '-I', '-B', lib, '--keys', keys, '--folder', work,\n"
                  "    'set', 'settings.race.' + name + str(i), '1', '--here', '--yes'], capture_output=True,\n"
                  "    timeout=60).returncode != 0\n"
                  "    for i in range(8)))\n")
        sessions = [subprocess.Popen([sys.executable, "-I", "-B", "-c", script, LIB, self.keys, self.work, name],
                                     stdout=subprocess.PIPE, text=True, env=dict(os.environ)) for name in "ab"]
        self.assertEqual([session.communicate(timeout=300)[0].strip() for session in sessions], ["0", "0"])
        self.assertEqual(sorted(read(self.here)["settings"]["race"]), sorted(names))
        self.assertEqual(sorted(os.listdir(self.work)), ["cenk-settings.json", "cenk-settings.json.lock"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
