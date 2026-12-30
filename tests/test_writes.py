"""Tests lib/writes.py, the write detector the source guard and the workbench's plan gate share (0.7.0).
Not part of the plugin.

    python -I -B tests/test_writes.py
"""
import importlib.util
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("writes", os.path.join(ROOT, "lib", "writes.py"))
W = importlib.util.module_from_spec(spec)
spec.loader.exec_module(W)

BASE = os.path.realpath(tempfile.gettempdir())
REPO = W.norm(os.path.join(BASE, "repo"))
OUT = W.norm(os.path.join(BASE, "elsewhere"))


def bash(command, cwd=REPO):
    return W.writes("Bash", {"command": command}, cwd)


def hits(command, cwd=REPO, git=None):
    return W.first_hit(bash(command, cwd), [REPO], git) is not None


class Split(unittest.TestCase):
    def test_words_and_redirections(self):
        parsed = W.split_shell("echo a 'b c' > out.txt 2>&1 && cat < in.txt")
        self.assertEqual(parsed.commands[0], W.Command(["echo", "a", "b c"], [(">", "out.txt"), (">&", "1")]))
        self.assertEqual(parsed.commands[1], W.Command(["cat"], [("<", "in.txt")]))
        self.assertFalse(parsed.unbalanced)

    def test_heredoc_body_is_text(self):
        parsed = W.split_shell("cat > notes.md <<'EOF'\nrm -rf src\nEOF\ntouch done")
        self.assertEqual([c.words for c in parsed.commands], [["cat"], ["touch", "done"]])
        self.assertEqual(parsed.commands[0].redirects, [(">", "notes.md")])

    def test_heredoc_with_tabs(self):
        parsed = W.split_shell("cat <<-END > a\n\trm x\n\tEND\necho ok")
        self.assertEqual([c.words for c in parsed.commands], [["cat"], ["echo", "ok"]])

    def test_comment(self):
        self.assertEqual(W.split_shell("ls # rm x").commands, [W.Command(["ls"], [])])

    def test_open_quote(self):
        self.assertTrue(W.split_shell("echo \"x > a").unbalanced)

    def test_substitution_in_double_quotes(self):
        self.assertEqual(W.split_shell('echo "$(rm a)"').nested, ["rm a"])

    def test_windows_backslashes_stay(self):
        self.assertEqual(W.split_shell(r"rm C:\work\x").commands[0].words, ["rm", r"C:\work\x"])


class Writes(unittest.TestCase):
    def test_tools(self):
        for tool, key in W.WRITE_TOOLS.items():
            self.assertEqual(W.writes(tool, {key: "a/b.py"}, REPO).paths, [W.norm("a/b.py", REPO)])
        self.assertFalse(W.writes("Read", {"file_path": "x"}, REPO))

    def test_paths(self):
        cases = {
            "echo x > a.txt": ["a.txt"], "echo x >> a.txt": ["a.txt"], "printf x &> log": ["log"],
            "cp a b c": ["c"], "mv a b": ["a", "b"], "rm -rf x y": ["x", "y"], "sed -i s/a/b/ f.py": ["s/a/b/", "f.py"],
            "perl -pi -e s/a/b/ f": ["f"], "dd if=/dev/zero of=img": ["img"], "curl -o page https://e.x": ["page"],
            "tar -xf a.tar -C out": ["out"], "find . -name '*.pyc' -delete": ["."], "sudo rm x": ["x"],
            "find a b -exec rm {} \\;": ["a", "a", "b", "b"], "find . \\( -name a -o -name b \\) -delete": ["."],
            "find src -exec cat {} \\; -exec ./fix {} ';'": ["src"], "find src -name x -fprint list": ["list"],
            "find src -exec sh -c 'sed -i s/a/b/ \"$1\"' _ {} +": ["src", "s/a/b/"],
            "find -L src -exec cp {} out \\; && touch y": ["src", "out", "y"],
            "X=1 rm x": ["x"], "if true; then rm x; fi": ["x"],
        }
        for command, expected in cases.items():
            self.assertEqual(bash(command).paths, [W.norm(p, REPO) for p in expected], command)

    def test_reads(self):
        for command in ("cat a", "ls", "grep -rn x .", "sed -n 1,5p x", "echo hi 2>&1", "cat < in.txt",
                        "python3 -I scripts/run.py --env e", "diff a b", "find src -name X.java -exec cat {} \\; ; ls src",
                        "find . \\( -name a -o -name b \\) -exec grep -n rm {} +", "find src -name x", "cat <<EOF\nrm -rf src\nEOF"):
            self.assertFalse(bash(command).paths, command)

    def test_cd_and_subshells(self):
        self.assertEqual(bash(f"cd {OUT} && touch a").paths, [W.norm(os.path.join(OUT, "a"))])
        self.assertEqual(bash(f"( cd {OUT} && touch a ); touch b").paths,
                         [W.norm(os.path.join(OUT, "a")), W.norm("b", REPO)])

    def test_nested_and_shells(self):
        self.assertEqual(bash('echo "$(rm a)"').paths, [W.norm("a", REPO)])
        self.assertEqual(bash("echo $(rm a)").paths, [W.norm("a", REPO)])
        self.assertEqual(bash("sh -c 'echo > a'").paths, [W.norm("a", REPO)])
        self.assertEqual(bash("eval 'touch a'").paths, [W.norm("a", REPO)])

    def test_variables_are_dynamic(self):
        w = bash("touch $HOME/x")
        self.assertEqual((w.paths, w.dynamic), ([], ["$HOME/x"]))

    def test_git(self):
        w = bash(f"git -C {OUT} commit -m x && git status")
        self.assertEqual([(r, s) for r, s, _ in w.git], [(OUT, "commit"), (REPO, "status")])
        self.assertEqual(bash("git restore -- a.py").git[0][2], ["--", "a.py"])

    def test_inline_and_powershell(self):
        self.assertEqual(bash("python3 -c \"open('x','w')\"").opaque, [("open('x','w')", REPO)])
        self.assertEqual(W.writes("PowerShell", {"command": "Set-Content x 1"}, REPO).powershell,
                         [("Set-Content x 1", REPO)])


class FirstHit(unittest.TestCase):
    def test_paths_inside_or_outside(self):
        self.assertTrue(hits("touch a"))
        self.assertFalse(hits(f"touch {OUT}/a"))
        self.assertFalse(hits("touch a", cwd=OUT))

    def test_git_filter(self):
        self.assertTrue(hits("git commit -m x", git={"commit"}))
        self.assertFalse(hits("git log", git={"commit"}))
        self.assertTrue(hits("git log"))

    def test_inline(self):
        self.assertFalse(hits(f"python3 -c \"print(1)\" # {REPO}", cwd=OUT))
        self.assertTrue(hits(f"node -e \"require('fs').writeFileSync('{REPO}/x','')\"", cwd=OUT))
        self.assertTrue(hits("python3 -c \"open('x','w').write('y')\""))
        self.assertFalse(hits("python3 -c \"print(1)\""))

    def test_unparsed_names_a_root(self):
        self.assertTrue(hits(f"echo \"x > {REPO}/a", cwd=OUT))

    def test_powershell(self):
        ps = lambda c, cwd=REPO: W.first_hit(W.writes("PowerShell", {"command": c}, cwd), [REPO])
        self.assertTrue(ps("Set-Content x 1"))
        self.assertFalse(ps("Get-Content x"))
        self.assertFalse(ps("Set-Content x 1", cwd=OUT))


if __name__ == "__main__":
    unittest.main(verbosity=1)
