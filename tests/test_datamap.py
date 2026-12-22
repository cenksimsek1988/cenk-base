"""Tests lib/datamap.py (0.6.0) on a made-up plugin's map and folder in a throwaway directory: lint of good and bad
maps, and check of a folder for each check id. Not part of the plugin.

    python -I -B tests/test_datamap.py
"""
import contextlib
import copy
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
LIB = os.path.join(ROOT, "lib", "datamap.py")
spec = importlib.util.spec_from_file_location("cenk_datamap", LIB)
D = importlib.util.module_from_spec(spec)
spec.loader.exec_module(D)

MAP = {
    "version": 1,
    "about": "The records folder of a made-up plugin, acme.",
    "entities": {"order": "one order, by its id (O7)", "shop": "a shop, by its name"},
    "files": {
        "orders": {"path": "orders.json", "format": "json", "version": 2, "role": "index", "load": "eager",
                   "max_bytes": 4096,
                   "holds": [{"entity": "order", "at": "orders", "keys": ["status", "shop", "detail_hash"]},
                             {"entity": "shop", "at": "shops", "keys": ["verdict"]}]},
        "order": {"path": "orders/{id}.json", "format": "json", "version": 2, "role": "detail", "load": "lazy",
                  "index": "orders", "link_key": "detail_hash", "id_key": "id",
                  "holds": [{"entity": "order", "at": "row", "keys": [], "open": True}]},
        "shops": {"path": "shops.json", "format": "json", "version": 1, "role": "store", "load": "lazy",
                  "holds": [{"entity": "shop", "at": "shops", "keys": ["checks", "verdict"]}]},
        "changes": {"path": "changes.jsonl", "format": "jsonl", "role": "log", "load": "append", "optional": True},
    },
    "placed": {"shop.verdict": "in orders.json while the shop has an open order, else in shops.json"},
}


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(data if isinstance(data, str) else json.dumps(data))


class Lint(unittest.TestCase):
    def ids(self, m):
        return sorted({fault.split(":")[0] for fault in D.lint(m)})

    def test_good_map(self):
        self.assertEqual(D.lint(MAP), [])

    def test_eager_needs_a_budget(self):
        m = copy.deepcopy(MAP)
        del m["files"]["orders"]["max_bytes"]
        self.assertEqual(self.ids(m), ["eager-budget"])

    def test_file_per_item_is_never_eager(self):
        m = copy.deepcopy(MAP)
        m["files"]["order"].update(load="eager", max_bytes=100)
        self.assertIn("eager-budget", self.ids(m))

    def test_detail_needs_an_index(self):
        m = copy.deepcopy(MAP)
        m["files"]["order"]["index"] = "shops"
        self.assertEqual(self.ids(m), ["detail"])

    def test_overlap_without_a_rule(self):
        m = copy.deepcopy(MAP)
        del m["placed"]
        faults = D.lint(m)
        self.assertEqual(len(faults), 1)
        self.assertTrue(faults[0].startswith("overlap: shop.verdict"))

    def test_twice_entry_allows_an_overlap(self):
        m = copy.deepcopy(MAP)
        del m["placed"]
        m["twice"] = [{"entity": "shop", "key": "verdict", "files": ["orders", "shops"], "why": "two writers",
                       "until": "a migration joins them", "since": "2026-12-22"}]
        self.assertEqual(D.lint(m), [])

    def test_twice_entry_needs_every_key(self):
        m = copy.deepcopy(MAP)
        m["twice"] = [{"entity": "shop", "key": "verdict", "files": ["orders", "shops"], "since": "22 Dec"}]
        self.assertEqual(self.ids(m), ["twice"])

    def test_unknown_keys_and_versions(self):
        m = copy.deepcopy(MAP)
        m["extra"] = 1
        m["files"]["shops"]["colour"] = "red"
        del m["files"]["shops"]["version"]
        self.assertEqual(self.ids(m), ["file", "file-version", "map-key"])

    def test_two_open_holders(self):
        m = copy.deepcopy(MAP)
        m["files"]["shops"]["holds"].append({"entity": "order", "at": "notes", "keys": [], "open": True})
        self.assertIn("open", self.ids(m))

    def test_path_must_stay_inside(self):
        m = copy.deepcopy(MAP)
        m["files"]["shops"]["path"] = "../shops.json"
        self.assertIn("file", self.ids(m))


class Check(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="datamap-")
        self.root = os.path.join(self.tmp, "records")
        write(os.path.join(self.root, "orders.json"), {
            "version": 2, "shops": {"Acme": {"verdict": "allow"}},
            "orders": {"O1": {"status": "open", "shop": "Acme", "detail_hash": "x"}, "O2": {"status": "open"}}})
        write(os.path.join(self.root, "orders", "O1.json"), {"version": 2, "id": "O1", "row": {"note": "n"}})
        write(os.path.join(self.root, "shops.json"), {"version": 1, "shops": {"Acme": {"checks": []},
                                                                               "Globex": {"verdict": "deny"}}})

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def report(self, m=MAP, at=None):
        return D.check(m, self.root, at)

    def checks(self, report):
        return sorted({check for check, _, _ in report.lines})

    def test_clean_folder(self):
        report = self.report()
        self.assertEqual(report.faults(), 0, report.text())
        self.assertTrue(report.text().endswith("check: 0 faults, 0 known"))

    def test_same_fact_twice(self):
        write(os.path.join(self.root, "shops.json"), {"version": 1, "shops": {"Acme": {"verdict": "deny"}}})
        report = self.report()
        self.assertEqual(self.checks(report), ["twice"])
        self.assertIn("twice 1 orders+shops shop.verdict", report.text())
        self.assertNotIn("Acme", report.text())

    def test_known_twice_is_not_a_fault(self):
        write(os.path.join(self.root, "shops.json"), {"version": 1, "shops": {"Acme": {"verdict": "deny"}}})
        m = copy.deepcopy(MAP)
        m["twice"] = [{"entity": "shop", "key": "verdict", "files": ["orders", "shops"], "why": "two writers",
                       "until": "a migration joins them", "since": "2026-12-22"}]
        report = self.report(m)
        self.assertEqual((report.faults(), report.known()), (0, 1))

    def test_ids_only_on_request(self):
        write(os.path.join(self.root, "shops.json"), {"version": 1, "shops": {"Acme": {"verdict": "deny"}}})
        self.assertIn("Acme", D.check(MAP, self.root, None, ids=True).text())

    def test_undeclared_key(self):
        write(os.path.join(self.root, "shops.json"), {"version": 1, "shops": {"Acme": {"phone": "1"}}})
        self.assertIn("undeclared-key 1 shops phone", self.report().text())

    def test_oversize_eager_file(self):
        with open(os.path.join(self.root, "orders.json"), encoding="utf-8") as f:
            data = json.load(f)
        data["orders"]["O1"]["status"] = "x" * 5000
        write(os.path.join(self.root, "orders.json"), data)
        self.assertEqual(self.checks(self.report()), ["oversize"])

    def test_orphan_and_missing_detail(self):
        os.remove(os.path.join(self.root, "orders", "O1.json"))
        write(os.path.join(self.root, "orders", "O9.json"), {"version": 2, "id": "O9", "row": {}})
        self.assertEqual(self.checks(self.report()), ["missing-detail", "orphan-detail"])

    def test_detail_id_and_version(self):
        write(os.path.join(self.root, "orders", "O1.json"), {"version": 1, "id": "O2", "row": {}})
        self.assertEqual(self.checks(self.report()), ["bad-version", "detail-id"])

    def test_unknown_file_in_a_pattern_folder(self):
        write(os.path.join(self.root, "orders", "notes.txt"), "x")
        self.assertEqual(self.checks(self.report()), ["unknown-file"])

    def test_complete_root(self):
        write(os.path.join(self.root, "stray.json"), "{}")
        self.assertEqual(self.report().faults(), 0)
        m = copy.deepcopy(MAP)
        m["complete"] = True
        self.assertEqual(self.checks(self.report(m)), ["unknown-file"])

    def test_missing_and_bad_json(self):
        os.remove(os.path.join(self.root, "shops.json"))
        write(os.path.join(self.root, "changes.jsonl"), '{"a": 1}\nnot json\n')
        self.assertEqual(self.checks(self.report()), ["bad-json", "missing"])

    def test_at_moves_a_file(self):
        moved = os.path.join(self.tmp, "elsewhere", "shops.json")
        os.makedirs(os.path.dirname(moved))
        shutil.move(os.path.join(self.root, "shops.json"), moved)
        self.assertEqual(self.report(at={"shops": moved}).faults(), 0)


class CommandLine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="datamap-cli-")
        self.map = os.path.join(self.tmp, "data-map.json")
        write(self.map, MAP)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = D.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_lint(self):
        self.assertEqual(self.run_main("lint", self.map), (0, "lint: 0 faults\n", ""))

    def test_lint_of_no_json(self):
        write(self.map, "nope")
        code, out, err = self.run_main("lint", self.map)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("not a readable JSON file", err)

    def test_check_needs_a_root(self):
        self.assertEqual(self.run_main("check", self.map)[0], 2)

    def test_check_refuses_a_bad_map(self):
        bad = copy.deepcopy(MAP)
        del bad["placed"]
        write(self.map, bad)
        code, out, err = self.run_main("check", self.map, "--root", self.tmp)
        self.assertEqual(code, 2)
        self.assertIn("overlap", out)

    def test_check_refuses_an_unknown_at(self):
        code, _, err = self.run_main("check", self.map, "--root", self.tmp, "--at", "nope=x.json")
        self.assertEqual(code, 2)
        self.assertIn("nope", err)

    def test_check_exit_codes(self):
        root = os.path.join(self.tmp, "r")
        write(os.path.join(root, "orders.json"), {"version": 2, "orders": {}})
        write(os.path.join(root, "shops.json"), {"version": 1, "shops": {}})
        self.assertEqual(self.run_main("check", self.map, "--root", root)[0], 0)
        write(os.path.join(root, "shops.json"), {"version": 1, "shops": {"A": {"phone": 1}}})
        self.assertEqual(self.run_main("check", self.map, "--root", root)[0], 1)

    def test_real_process(self):
        done = subprocess.run([sys.executable, "-I", "-B", LIB, "lint", self.map], capture_output=True, text=True,
                              timeout=60)
        self.assertEqual((done.returncode, done.stdout), (0, "lint: 0 faults\n"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
