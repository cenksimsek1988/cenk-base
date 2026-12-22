"""Tests hooks/source-guard.py (0.6.0) against a throwaway Claude config: two plugins' repositories loaded in place,
a cached plugin, and sessions opened in one repository, in the other, and elsewhere. Not part of the plugin.

    python -I -B tests/test_source_guard.py
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "hooks", "source-guard.py")
spec = importlib.util.spec_from_file_location("source_guard", HOOK)
G = importlib.util.module_from_spec(spec)
spec.loader.exec_module(G)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(data if isinstance(data, str) else json.dumps(data))


class Guard(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="source-guard-"))
        self.cfg = os.path.join(self.tmp, "cfg")
        self.jobs = os.path.join(self.tmp, "src", "acme-jobs")  # a plugin repository loaded in place
        self.bench = os.path.join(self.tmp, "src", "bench")  # another one
        self.cache = os.path.join(self.cfg, "plugins", "cache", "cat", "base", "1.0.0")
        self.home = os.path.join(self.tmp, "job-search")  # a session that only uses the plugins
        for folder in (self.jobs, self.bench, self.cache, self.home):
            os.makedirs(folder)
        write(os.path.join(self.cfg, "plugins", "installed_plugins.json"), {"version": 2, "plugins": {
            "base@cat": [{"scope": "user", "installPath": self.cache}],
            "acme-jobs@acme-jobs": [{"scope": "local", "installPath": os.path.join(self.cfg, "plugins", "cache",
                                                                                   "acme-jobs", "acme-jobs", "0.1.0")}]}})
        write(os.path.join(self.cfg, "plugins", "known_marketplaces.json"), {
            "acme-jobs": {"source": {"source": "directory", "path": self.jobs}, "installLocation": self.jobs},
            "bench": {"source": {"source": "directory", "path": self.bench}, "installLocation": self.bench}})
        self.env = {k: os.environ.get(k) for k in ("CLAUDE_CONFIG_DIR", "CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_ROOT")}
        os.environ["CLAUDE_CONFIG_DIR"] = self.cfg
        os.environ.pop("CLAUDE_PLUGIN_ROOT", None)
        self.project(self.home)

    def tearDown(self):
        for key, value in self.env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(self.tmp, ignore_errors=True)

    def project(self, folder):
        os.environ["CLAUDE_PROJECT_DIR"] = folder
        self.cwd = folder

    def denied(self, tool, **data):
        decision = G.decide({"tool_name": tool, "tool_input": data, "cwd": self.cwd})
        return bool(decision) and decision["hookSpecificOutput"]["permissionDecision"] == "deny"

    def bash(self, command):
        return self.denied("Bash", command=command)

    def test_edit_tools(self):
        target = os.path.join(self.jobs, "scripts", "run.py")
        for tool, key in G.WRITE_TOOLS.items():
            self.assertTrue(self.denied(tool, **{key: target}), tool)
        self.assertFalse(self.denied("Write", file_path=os.path.join(self.home, "notes.md")))
        self.assertTrue(self.denied("Edit", file_path=os.path.join(self.cache, "lib", "x.py")))

    def test_own_repository_is_writable_others_are_not(self):
        self.project(self.jobs)
        self.assertFalse(self.denied("Edit", file_path=os.path.join(self.jobs, "README.md")))
        self.assertFalse(self.bash("echo x > README.md"))
        self.assertTrue(self.denied("Edit", file_path=os.path.join(self.bench, "README.md")))
        self.assertTrue(self.denied("Edit", file_path=os.path.join(self.cache, "README.md")))
        self.assertTrue(self.bash(f"cp README.md {self.bench}/"))

    def test_subfolder_of_a_repository_counts_as_it(self):
        self.project(os.path.join(self.jobs, "plugins"))
        os.makedirs(self.cwd)
        self.assertFalse(self.denied("Write", file_path=os.path.join(self.jobs, "x.md")))

    def test_relative_paths_follow_the_cwd(self):
        self.cwd = self.jobs
        self.assertTrue(self.denied("Write", file_path="x.md"))

    def test_bash_writes(self):
        j = self.jobs
        for command in (f"echo x > {j}/a.txt", f"echo x >> {j}/a.txt", f"printf x 2>{j}/err.txt",
                        f"cd {j} && sed -i 's/a/b/' scripts/run.py", f"cd {j}; git commit -am x",
                        f"git -C {j} commit -m x", f"cp /tmp/a {j}/b", f"mv {j}/a /tmp/a", f"rm -rf {j}",
                        f"touch {j}/x", f"tee {j}/x < /dev/null", f"python3 -c \"open('{j}/x', 'w').write('y')\"",
                        f"node -e \"require('fs').writeFileSync('{j}/x', '')\"", f"sh -c 'echo > {j}/x'",
                        f"find {j} -name '*.pyc' -delete", f"perl -pi -e s/a/b/ {j}/x", f"curl -o {j}/x https://e.x",
                        f"tar -xf a.tar -C {j}", f"echo \"x > {j}/a", f"sudo rm {j}/x", f"X=1 rm {j}/x",
                        f"pushd {j} && touch y", f"dd if=/dev/zero of={j}/x count=1", f"ln -s /tmp/x {j}/y",
                        f"mkdir {self.cache}/new"):
            self.assertTrue(self.bash(command), command)

    def test_bash_reads(self):
        j = self.jobs
        for command in (f"cat {j}/README.md", f"ls {j}", f"git -C {j} log --oneline -3", f"grep -rn x {j}",
                        f"python3 -I {j}/scripts/run.py --env /tmp/e > {self.home}/out.txt",
                        f"cp {j}/templates/a.json {self.home}/", f"cd {j} && git status", "echo hi > /tmp/x",
                        f"cd {j}; cd {self.home}; touch y", f"diff {j}/a {self.home}/a", f"sed -n 1,5p {j}/x"):
            self.assertFalse(self.bash(command), command)

    def test_powershell(self):
        j = self.jobs.replace("/", "\\")
        self.assertTrue(self.denied("PowerShell", command=f"Set-Content -Path {j}\\x.txt -Value 1"))
        self.assertTrue(self.denied("PowerShell", command=f"Remove-Item -Recurse {j}"))
        self.assertFalse(self.denied("PowerShell", command=f"Get-Content {j}\\README.md"))

    def test_no_installed_plugins(self):
        shutil.rmtree(os.path.join(self.cfg, "plugins"))
        self.assertFalse(self.bash(f"rm -rf {self.jobs}"))

    def test_the_hook_process(self):
        event = {"tool_name": "Write", "tool_input": {"file_path": os.path.join(self.jobs, "x")}, "cwd": self.home}
        done = subprocess.run(["sh", os.path.join(ROOT, "hooks", "source-guard.sh")], input=json.dumps(event),
                              capture_output=True, text=True, timeout=60, env=dict(os.environ))
        self.assertEqual(done.returncode, 0)
        self.assertEqual(json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        allowed = dict(event, tool_input={"file_path": os.path.join(self.home, "x")})
        done = subprocess.run(["sh", os.path.join(ROOT, "hooks", "source-guard.sh")], input=json.dumps(allowed),
                              capture_output=True, text=True, timeout=60, env=dict(os.environ))
        self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_bad_input_fails_open(self):
        done = subprocess.run([sys.executable, "-I", "-B", HOOK], input="not json", capture_output=True, text=True,
                              timeout=60)
        self.assertEqual((done.returncode, done.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main(verbosity=1)
