"""Public fixture privacy rules and standalone loading. No personal samples."""
import importlib.util
import json
import os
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
sys.path.insert(0, str(ROOT/release.PREFIX/"scripts"))
import campus
import ledger
import setup_skill


class Release(unittest.TestCase):
    def test_rules(self):
        for value in ("x@" + "unlisted.invalid", "13" + "0"*9, "11" + "0"*4 + "19" + "0"*10,
                      "C" + ":/private", "gh" + "p_" + "A"*30, "Cookie" + ": " + "A"*16,
                      "AQAAAN" + "CMnd8" + "Z"*12, "x\0z"):
            self.assertTrue(release.findings(value.encode()))
        self.assertFalse(release.findings(b"demo@example.invalid"))

    def test_allowlist(self):
        self.assertEqual(len(release.FILES), len(set(release.FILES)))
        self.assertEqual(set(release.SKILL), set(setup_skill.FILES))
        self.assertEqual(setup_skill.VERSION, release.VERSION)
        self.assertEqual(ledger.VERSION, release.VERSION)
        self.assertEqual((ROOT/"LICENSE").read_bytes(), (ROOT/release.PREFIX/"LICENSE").read_bytes())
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
        self.assertEqual(meta["license"], "Apache-2.0")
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
            direct = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8",
                                     str(target/"scripts/campus.py"), "demo"], cwd=base,
                                    check=True, capture_output=True)
            def stable(output):
                summary = json.loads(output)["summary"]
                worker = summary["worker"]
                for field in ("pid", "pulse"):
                    self.assertGreater(worker.pop(field), 0)
                self.assertEqual(worker["state"], "stopped")
                return summary
            self.assertEqual(stable(direct.stdout), stable(result.stdout))
            report = json.loads(result.stdout)
            self.assertEqual(report["summary"]["queue"], {"simulated": 1, "rejected": 1, "review": 1})
            self.assertEqual(report["summary"]["active_grants"], 0)

    def test_isolated_installer_exact_copy_no_unreviewed_files_or_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            entry = ROOT/release.PREFIX/"scripts/setup_skill.py"
            env = dict(os.environ, HOME=str(folder), USERPROFILE=str(folder))
            env.pop("CODEX_HOME", None)
            def call(*args, success=True):
                result = subprocess.run([sys.executable, "-I", "-S", "-B", "-X", "utf8", str(entry), *args],
                                        env=env, cwd=folder, capture_output=True)
                self.assertEqual(result.returncode, 0 if success else 2, result.stderr)
                return json.loads(result.stdout) if success else {}
            self.assertTrue(call("--user")["installed"])
            self.assertTrue(call("--user")["current"])
            self.assertTrue(call("--project", str(folder/"示例 项目"))["installed"])
            target = folder/".agents/skills/campus-apply"
            self.assertEqual({f.relative_to(target).as_posix() for f in target.rglob("*") if f.is_file()},
                             set(release.SKILL))
            (target/"SKILL.md").write_text("private edit", encoding="utf-8")
            call("--user", success=False)
            self.assertEqual((target/"SKILL.md").read_text(), "private edit")
            env["CODEX_HOME"] = str(folder/"custom")
            self.assertTrue(call("--user")["installed"])
            self.assertTrue((folder/"custom/skills/campus-apply/SKILL.md").is_file())
            self.assertFalse((folder/".campus-apply").exists())

    @unittest.skipUnless(os.environ.get("CAMPUS_TEST_BROWSER"), "optional browser demo")
    def test_demo_offline_interaction_and_small_screens(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as tmp, sync_playwright() as engine:
            report = Path(tmp)/"report.html"
            campus.demo(html_path=report)
            self.assertFalse(release.findings(report.read_bytes()))
            browser = engine.chromium.launch(channel=os.environ["CAMPUS_TEST_BROWSER"], headless=True,
                args=["--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND"])
            try:
                page = browser.new_page()
                attempted = []
                def block(route):
                    attempted.append(True)
                    route.abort()
                page.route("http*/**", block)
                page.on("request", lambda req: attempted.append(True) if req.url.startswith("http") else None)
                page.goto(report.resolve().as_uri())
                for width in (1250, 390, 320):
                    page.set_viewport_size({"width": width, "height": 860})
                    for n in [1, 2, 0]:
                        page.locator("button").nth(n).click()
                        self.assertTrue(page.locator(f"#p{n}").is_visible())
                    page.locator("summary").click()
                    self.assertEqual(page.locator("dd:visible").count(), 6)
                    self.assertTrue(page.evaluate("document.body.scrollWidth <= innerWidth"))
                    page.locator("summary").click()
                self.assertFalse(attempted)
            finally:
                browser.close()
