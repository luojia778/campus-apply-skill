"""Public fixture privacy rules and standalone loading. No personal samples."""
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
import release


class Release(unittest.TestCase):
    def test_rules(self):
        for value in ("x@" + "unlisted.invalid", "13" + "0"*9, "11" + "0"*4 + "19" + "0"*10,
                      "C" + ":/private", "gh" + "p_" + "A"*30, "Cookie" + ": " + "A"*16,
                      "AQAAAN" + "CMnd8" + "Z"*12, "x\0z"):
            self.assertTrue(release.findings(value.encode()))
        self.assertFalse(release.findings(b"demo@example.invalid"))

    def test_allowlist(self):
        self.assertEqual(len(release.FILES), len(set(release.FILES)))
        for name in release.FILES:
            with self.subTest(name=name):
                self.assertEqual(release.findings((ROOT/name).read_bytes()), [])

    @unittest.skipUnless(importlib.util.find_spec("yaml"), "optional YAML validator")
    def test_metadata(self):
        import yaml
        folder = ROOT/release.PREFIX
        contents = (folder/"SKILL.md").read_text(encoding="utf-8")
        meta = yaml.safe_load(contents.split("---", 2)[1])
        self.assertEqual(meta["name"], folder.name)
        self.assertTrue(meta["description"])
        ui = yaml.safe_load((folder/"agents/openai.yaml").read_text(encoding="utf-8"))
        self.assertIn("$" + folder.name, ui["interface"]["default_prompt"])
        for ref in re.findall(r"\]\(([^)]+)\)", contents):
            self.assertTrue((folder/ref).is_file())
            self.assertTrue((folder/ref).resolve().is_relative_to(folder))

    def test_standalone_without_site_packages(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target = base/"standalone"/"campus-apply"
            for name in release.SKILL:
                path = target/name
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT/release.PREFIX/name, path)
            code = """
import runpy, sys
from pathlib import Path
def deny(name, args):
    if name.startswith('socket.'):
        raise RuntimeError('network forbidden')
sys.addaudithook(deny)
sys.path.insert(0, str(Path(sys.argv[1]).parent))
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
            result = subprocess.run([sys.executable, "-I", "-S", "-B", "-X", "utf8", "-c", code,
                                     str(target/"scripts/campus.py"), "demo"],
                                    cwd=base, check=True, capture_output=True)
            report = json.loads(result.stdout)
            self.assertEqual(report["summary"]["queue"], {"simulated": 1, "rejected": 1, "review": 1})
            self.assertEqual(report["summary"]["active_grants"], 0)
