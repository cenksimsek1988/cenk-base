"""Tests lib/chain.py (0.8.0) on a made-up chain in throwaway folders: base <- mid <- leaf, each a repository with its
own catalog, and a `claude` that records its calls. The last test installs that chain with the real `claude`, where there
is one. Not part of the plugin.

    python -I -B tests/test_chain.py
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHAIN = os.path.join(ROOT, "lib", "chain.py")
RULE = "- A rule of the parent that is long enough to be a line of its own, with an example: `call it once, never twice`."
CODE = """def add_up(numbers):
    running_total = 0
    for number in sorted(numbers, key=abs):
        running_total = running_total + number
    return running_total
"""


class Chain(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.src = os.path.join(self.tmp, "src")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("CENK", "CLAUDE", "GIT_"))}
        self.env.update(CLAUDE_CONFIG_DIR=os.path.join(self.tmp, "config"), HOME=self.tmp, GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t",
                        GIT_COMMITTER_EMAIL="t@example.invalid")
        self.plugin("cenk-base", files={"rules/common.md": RULE + "\n", "lib/add.py": CODE})
        self.plugin("mid", parents=["cenk-base"], allow=["cenk-base"], files={"rules/own.md": "- The middle's own.\n"})
        self.plugin("leaf", parents=["mid"], allow=["mid", "cenk-base"], files={"facts.md": "- The leaf's own.\n"})

    def write(self, repo, name, text):
        path = os.path.join(self.src, repo, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def git(self, repo, *args):
        done = subprocess.run(["git", "-C", os.path.join(self.src, repo), *args], capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def manifest(self, name, version, parents=()):
        deps = [{"name": p, "marketplace": p} for p in parents]
        self.write(name, ".claude-plugin/plugin.json", json.dumps({"name": name, "version": version, "dependencies": deps}))

    def plugin(self, name, parents=(), allow=(), files=None):
        self.manifest(name, "0.1.0", parents)
        self.write(name, ".claude-plugin/marketplace.json", json.dumps(
            {"name": name, "owner": {"name": "t"}, "allowCrossMarketplaceDependenciesOn": list(allow), "plugins": [{"name": name, "source": "./"}]}))
        for file, text in (files or {}).items():
            self.write(name, file, text)
        self.git(name, "init", "-q", "-b", "main")
        self.commit(name)

    def commit(self, name):
        self.git(name, "add", "-A")
        self.git(name, "commit", "-qm", "x")

    def run_chain(self, *args, code=0):
        done = subprocess.run([sys.executable, "-I", "-B", CHAIN, *args], capture_output=True, text=True, encoding="utf-8",
                              env=self.env, cwd=self.tmp)
        out = done.stdout + done.stderr
        self.assertNotIn("chain.py\", line", out)
        self.assertEqual(done.returncode, code, out)
        return out

    def check(self, name, *args, code=0):
        return self.run_chain("check", os.path.join(self.src, name), *args, code=code)

    # --- check ---

    def test_a_clean_chain_passes(self):
        out = self.check("leaf")
        self.assertIn("(mid, cenk-base)", out)
        self.assertNotIn("WARN", out)

    def test_a_catalog_two_steps_up_must_be_allowed_too(self):
        self.write("leaf", ".claude-plugin/marketplace.json", json.dumps(
            {"name": "leaf", "allowCrossMarketplaceDependenciesOn": ["mid"], "plugins": [{"name": "leaf", "source": "./"}]}))
        self.assertIn("add to allowCrossMarketplaceDependenciesOn: cenk-base", self.check("leaf", code=1))

    def test_a_plugin_listed_in_a_catalog_elsewhere_has_no_such_list(self):
        os.remove(os.path.join(self.src, "leaf", ".claude-plugin", "marketplace.json"))
        out = self.check("leaf")
        self.assertNotIn("catalog", out)
        self.assertIn("nothing copied from a parent", out)

    def test_a_copied_rule_and_copied_code_are_found(self):
        self.write("leaf", "rules.md", "# Mine\n\n" + RULE + "\n")
        self.write("leaf", "tool.py", "import sys\n\n\n" + CODE)
        out = self.check("leaf", code=1)
        self.assertIn("rules.md:3 is cenk-base's rules/common.md:1", out)
        self.assertIn("tool.py:4 is cenk-base's lib/add.py:1", out)

    def test_a_file_made_from_a_parents_template_is_a_copy(self):
        text = "// {{name}}: asks the session to offer the set-up skill until it has run on this computer, then keeps silent for good\n"
        self.write("mid", "templates/hook.js", text)
        self.write("leaf", "hooks/hook.js", text.replace("{{name}}", "leaf"))
        self.assertIn("hooks/hook.js:1 is mid's templates/hook.js:1", self.check("leaf", code=1))

    def test_a_copy_with_its_reason_passes(self):
        self.write("leaf", "tool.py", "# chain: allow it runs before the parent is found\n" + CODE)
        self.check("leaf")

    def test_a_parent_that_is_not_here_is_said(self):
        shutil.rmtree(os.path.join(self.src, "mid"))
        self.assertIn("WARN leaf: not found here, so not checked: mid", self.check("leaf"))

    def test_a_change_needs_a_higher_version(self):
        self.write("mid", "rules/own.md", "- Changed.\n")
        self.assertIn("version still 0.1.0", self.check("mid", "--base", "HEAD", code=1))
        self.manifest("mid", "0.10.0", ["cenk-base"])
        self.check("mid", "--base", "HEAD")
        self.assertIn("nowhere", self.check("mid", "--base", "nowhere", code=1))

    # --- update and follow ---

    def install(self, *names, source="git"):
        """The three plugins as installed copies, and a claude that writes down how it was called."""
        held, known = {}, {}
        for name in names:
            to = os.path.join(self.tmp, "cache", name)
            shutil.copytree(os.path.join(self.src, name), to)
            project = {} if name == "cenk-base" else {"projectPath": self.tmp}
            held[f"{name}@{name}"] = [{"scope": "local" if project else "user", "installPath": to, **project}]
            known[name] = {"source": {"source": source, "url": f"https://example.invalid/{name}.git"}}
        os.makedirs(os.path.join(self.tmp, "config", "plugins"))
        for file, data in (("installed_plugins.json", {"plugins": held}), ("known_marketplaces.json", known)):
            with open(os.path.join(self.tmp, "config", "plugins", file), "w", encoding="utf-8") as f:
                json.dump(data, f)
        programs = os.path.join(self.tmp, "bin")
        os.makedirs(programs)
        script = os.path.join(programs, "claude")
        with open(script, "w", encoding="utf-8", newline="\n") as f:
            f.write(f'#!/bin/sh\necho "$*" >>"{self.tmp}/calls"\n[ "$3" != "mid@mid" ] || [ ! -f "{self.tmp}/broken" ]\n')
        os.chmod(script, os.stat(script).st_mode | stat.S_IXUSR)
        self.env["PATH"] = programs + os.pathsep + self.env["PATH"]

    def calls(self):
        with open(os.path.join(self.tmp, "calls"), encoding="utf-8") as f:
            return f.read().splitlines()

    @unittest.skipIf(os.name == "nt", "the stand-in claude is a shell script")
    def test_update_goes_parents_first_after_the_catalogs(self):
        self.install("leaf", "mid", "cenk-base")
        self.run_chain("update")
        self.assertEqual(self.calls(), [
            "plugin marketplace update cenk-base", "plugin marketplace update leaf", "plugin marketplace update mid",
            "plugin update cenk-base@cenk-base --scope user", "plugin update mid@mid --scope local",
            "plugin update leaf@leaf --scope local"])

    @unittest.skipIf(os.name == "nt", "the stand-in claude is a shell script")
    def test_an_update_that_fails_is_said_and_the_rest_goes_on(self):
        self.install("leaf", "mid", "cenk-base")
        open(os.path.join(self.tmp, "broken"), "w").close()
        out = self.run_chain("update", code=1)
        self.assertIn("FAIL mid@mid", out)
        self.assertIn("OK   leaf@leaf", out)

    def test_a_plugin_outside_the_chain_is_left_alone(self):
        self.plugin("other")
        self.install("other", "cenk-base")
        self.assertNotIn("other", self.run_chain("update", "--dry-run"))

    def test_follow_asks_first_then_keeps_every_other_setting(self):
        self.install("mid", "cenk-base")
        settings = os.path.join(self.tmp, "config", "settings.json")
        with open(settings, "w", encoding="utf-8") as f:
            json.dump({"env": {"A": "1"}}, f)
        self.assertIn("nothing written", self.run_chain("follow", code=1))
        self.run_chain("follow", "--yes")
        with open(settings, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["env"], {"A": "1"})
        self.assertEqual({k: v["autoUpdate"] for k, v in data["extraKnownMarketplaces"].items()}, {"mid": True, "cenk-base": True})
        self.assertIn("background updates are on", self.run_chain("follow"))
        self.run_chain("follow", "--off", "--yes")

    def test_a_catalog_in_a_folder_needs_no_updates(self):
        self.install("cenk-base", source="directory")
        self.assertIn("always as it stands there", self.run_chain("follow"))

    # --- downstream ---

    def children(self, **checks):
        self.write("cenk-base", "chain.json", json.dumps({"children": [
            {"name": name, "repo": os.path.join(self.src, name), "check": check} for name, check in checks.items()]}))
        self.commit("cenk-base")

    def record(self):
        path = os.path.join(self.src, "cenk-base", ".git", "claude", "downstream.json")
        if not os.path.isfile(path):
            return None
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def downstream(self, *args, code=0):
        return self.run_chain("downstream", os.path.join(self.src, "cenk-base"), *args, code=code)

    USES = '"$PY" -I -c "import runpy; assert runpy.run_path(\'../cenk-base/lib/add.py\')[\'add_up\']([1, 2]) == 3"'

    def test_a_change_every_child_survives_is_recorded(self):
        self.children(mid=self.USES, leaf="test -f ../mid/rules/own.md")
        self.downstream()
        self.assertEqual(self.record()["tree"], self.git("cenk-base", "rev-parse", "HEAD^{tree}"))
        self.assertEqual(self.record()["children"], ["mid", "leaf"])

    def test_a_change_that_breaks_a_child_is_stopped_and_not_recorded(self):
        self.children(mid=self.USES, leaf="true")
        self.write("cenk-base", "lib/add.py", CODE.replace("add_up", "sum_up"))
        self.commit("cenk-base")
        out = self.downstream(code=1)
        self.assertIn("STOP: this cenk-base breaks mid", out)
        self.assertIn("KeyError", out)
        self.assertIn("PASS leaf", out)
        self.assertIsNone(self.record())

    def test_uncommitted_changes_are_tried_and_not_recorded(self):
        self.children(mid=self.USES)
        self.write("cenk-base", "lib/add.py", CODE.replace("add_up", "sum_up"))
        self.assertIn("breaks mid", self.downstream(code=1))
        self.write("cenk-base", "lib/add.py", CODE + "\n# more\n")
        self.assertIn("not recorded", self.downstream())
        self.assertIsNone(self.record())

    def test_a_private_childs_list_is_added_and_its_checkout_taken_as_it_stands(self):
        self.children()
        self.write("mid", "chain.json", json.dumps({"children": [
            {"name": "mid", "repo": "https://example.invalid/mid.git", "check": "grep -q draft rules/own.md"}]}))
        self.write("mid", "rules/own.md", "- A draft.\n")
        out = self.downstream("--chain", os.path.join(self.src, "mid", "chain.json"), "--src", self.src)
        self.assertIn("as it stands", out)

    def test_a_child_brings_its_own_children_and_what_their_checks_need(self):
        self.plugin("tool")
        self.write("mid", "chain.json", json.dumps({
            "beside": [{"name": name, "repo": os.path.join(self.src, name)} for name in ("cenk-base", "tool")],
            "children": [{"name": "leaf", "repo": os.path.join(self.src, "leaf"), "check": "test -d ../mid && test -d ../tool"}]}))
        self.commit("mid")
        self.children(mid="true")
        self.downstream()
        self.assertEqual(self.record()["children"], ["mid", "leaf"])

    def test_recorded_wants_that_commit_and_every_child(self):
        repo, more = os.path.join(self.src, "cenk-base"), os.path.join(self.src, "leaf", "chain.json")
        self.children(mid="true")
        self.write("leaf", "chain.json", json.dumps({"children": [
            {"name": "leaf", "repo": os.path.join(self.src, "leaf"), "check": "true"}]}))
        self.commit("leaf")
        self.assertIn("have not passed", self.run_chain("recorded", repo, code=1))
        self.downstream()
        self.run_chain("recorded", repo)
        self.assertIn("tried without leaf", self.run_chain("recorded", repo, "--chain", more, code=1))
        self.downstream("--chain", more)
        self.run_chain("recorded", repo, "--chain", more)
        self.write("cenk-base", "rules/common.md", "- Changed.\n")
        self.commit("cenk-base")
        self.assertIn("have not passed", self.run_chain("recorded", repo, code=1))
        self.run_chain("recorded", repo, "--commit", "HEAD~1")

    def test_a_check_does_not_see_the_persons_own_folders(self):
        self.env.update(CENK_BASE="/nowhere", CENK_HOME="/nowhere", ANOTHER=os.path.join(self.src, "leaf"), KEPT="1")
        self.children(mid='test "${CENK_BASE:-}${CENK_HOME:-}${ANOTHER:-}$KEPT" = 1')
        self.downstream()

    def test_a_child_that_cannot_be_fetched_stops_it(self):
        self.write("cenk-base", "chain.json", json.dumps({"children": [
            {"name": "gone", "repo": os.path.join(self.src, "gone"), "check": "true"}]}))
        self.commit("cenk-base")
        self.assertIn("could not clone", self.downstream(code=1))

    # --- the real thing ---

    @unittest.skipUnless(shutil.which("claude") and os.name != "nt", "no claude command here, or no links")
    def test_a_parents_new_version_reaches_an_installed_child_that_did_not_change(self):
        # An address git turns into the folders here: Claude Code takes a folder for a catalog loaded in place.
        self.env.update(GIT_CONFIG_COUNT="2", GIT_CONFIG_KEY_0=f"url.file://{self.src}/.insteadOf",
                        GIT_CONFIG_VALUE_0="https://example.invalid/", GIT_CONFIG_KEY_1="protocol.file.allow",
                        GIT_CONFIG_VALUE_1="always")
        for name in ("cenk-base", "mid", "leaf"):
            os.symlink(name, os.path.join(self.src, name + ".git"))
            done = self.claude("marketplace", "add", f"https://example.invalid/{name}.git")
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.claude("install", "leaf@leaf").returncode, 0)
        self.assertEqual(self.versions(), {"cenk-base": "0.1.0", "mid": "0.1.0", "leaf": "0.1.0"})
        self.manifest("cenk-base", "0.2.0")
        self.write("cenk-base", "rules/common.md", "- A new rule.\n")
        self.commit("cenk-base")
        self.assertIn("0.1.0 -> 0.2.0", self.run_chain("update"))
        self.assertEqual(self.versions(), {"cenk-base": "0.2.0", "mid": "0.1.0", "leaf": "0.1.0"})

    def claude(self, *args):
        return subprocess.run([shutil.which("claude"), "plugin", *args], capture_output=True, text=True, env=self.env,
                              cwd=self.tmp, stdin=subprocess.DEVNULL)

    def versions(self):
        with open(os.path.join(self.tmp, "config", "plugins", "installed_plugins.json"), encoding="utf-8") as f:
            return {key.partition("@")[0]: rows[0]["version"] for key, rows in json.load(f)["plugins"].items()}


if __name__ == "__main__":
    unittest.main()
