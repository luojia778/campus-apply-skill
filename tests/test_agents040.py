"""Real subprocesses, isolated profiles and synthetic jobs only."""
import concurrent.futures
import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

import test_workflow as fixtures
from test_workflow import ledger, workflow
import assistant040
import campus
import session040

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
import release


class Agents(unittest.TestCase):
    def setUp(self):
        clean = tempfile.TemporaryDirectory()
        self.addCleanup(clean.cleanup)
        self.base = Path(clean.name).resolve()
        self.root = self.base/"虚构 库"
        self.env = dict(os.environ, HOME=str(self.base), USERPROFILE=str(self.base),
                        CAMPUS_APPLY_HOME=str(self.base/"不可读旧库"))
        self.entry = ledger.BASE/"scripts/campus.py"

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8", str(self.entry), *args],
                                cwd=self.base, env=self.env, capture_output=True, timeout=50)
        self.assertEqual(result.returncode, 0 if ok else 2, result.stderr)
        return json.loads(result.stdout) if ok else result.stderr.decode()

    def test_cloud_downgrade_and_ambiguous_platform(self):
        for env in ("unknown", "cloud"):
            prefix = ["--platform", "workbuddy", "--environment", env, "--home", self.root]
            for tail in (["status"], ["ask", "查看进度"], ["demo", "--html", self.base/"blocked.html"],
                         ["doctor", "--check-browser", "chrome"], ["run", "--live"]):
                self.cli(*prefix, *tail, ok=False)
            self.assertTrue(self.cli(*prefix, "ask", "体验示例")["temporary"])
        self.cli("--platform", "qwen", "--platform", "codex", "doctor", ok=False)
        self.cli("--platform", "doubao", "status", ok=False)
        self.assertFalse(self.root.exists() or (self.base/"blocked.html").exists())
        a = campus.parser().parse_args(["--platform", "qwen", "watch", "--platform", "Offer派"])
        self.assertEqual((a.agent_platform, a.platform), ("qwen", "Offer派"))

    def test_local_natural_language_resume_and_no_implicit_live(self):
        prefix = ["--platform", "qwen", "--environment", "local"]
        def ask(text):
            return self.cli(*prefix, "ask", text)
        self.assertFalse(ask("请立即授权并提交")["writes_requested"])
        self.assertEqual(assistant040.intent("预演岗位 1　2"), "help")
        self.assertEqual(assistant040.intent("预演岗位 1 && echo"), "help")
        self.assertFalse((self.base/".campus-apply-qwen").exists())
        self.cli(*prefix, "confirm", ledger.ASSETS/"profile.json")
        self.cli(*prefix, "import-jobs", ledger.ASSETS/"jobs.json")
        result = ask("帮我筛选岗位")
        self.assertEqual([r["status"] for r in result["jobs"]], ["eligible", "rejected", "review"])
        self.assertTrue(ask("请本地预演岗位 1")["dry_run"])
        status = ask("接着上次的进度")
        self.assertEqual(status["queue"], {"simulated": 1})
        self.assertFalse(status["applications"] or status["active_grants"])
        self.assertNotIn("demo@", str(status))
        self.assertFalse((self.base/"不可读旧库").exists())
        self.cli(*prefix, "submit", "1", "--live", ok=False)

    def test_concurrent_discovery_and_revocable_limited_access(self):
        self.root.mkdir()
        env = {"HOME": str(self.base), "USERPROFILE": str(self.base)}
        with patch.dict(os.environ, env), contextlib.closing(ledger.connect(self.root, agent="codex")) as db:
            with self.assertRaises(ValueError):
                ledger.connect(self.root, agent="qwen")
            ui = Mock()
            ui.review.return_value = False
            with self.assertRaises(ValueError):
                session040.change_share(db, "qwen", False, ui)
            ui.review.return_value = True
            session040.change_share(db, "qwen", False, ui)
            def run(name, *args, ok=True):
                return self.cli("--home", self.root, "--platform", name, "--environment", "local",
                                *args, ok=ok)
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                results = list(pool.map(lambda agent: run(agent, "import-jobs", ledger.ASSETS/"jobs.json"),
                                        ["qwen", "codex"]))
            self.assertEqual(sum(r["added"] for r in results), 3)
            self.assertEqual(sum(r["duplicates"] for r in results), 3)
            self.assertEqual(run("qwen", "brief")["jobs"], 3)
            self.assertEqual({e["agent"] for e in run("codex", "events")}, {"codex", "qwen"})
            run("qwen", "ask", "预演岗位 1", ok=False)
            run("qwen", "profile", "--private", ok=False)
            run("qwen", "run", "--live", ok=False)
            with ledger.lock(self.root):
                self.assertIn("lock", run("codex", "run", ok=False))
            with contextlib.closing(ledger.connect(self.root, agent="qwen")) as other:
                session040.change_share(db, "qwen", True, None)
                with self.assertRaises(ValueError):
                    session040.check_access(other, "brief")
            run("qwen", "brief", ok=False)
        with patch.object(session040, "identity", return_value="other"):
            with self.assertRaises(ValueError):
                ledger.connect(self.root, agent="codex")

    def test_two_live_roots_cannot_be_pinned(self):
        other = self.base/"other"
        self.root.mkdir()
        other.mkdir()
        with patch.dict(os.environ, HOME=str(self.base), USERPROFILE=str(self.base)), \
                contextlib.closing(ledger.connect(self.root, agent="codex")) as primary, \
                contextlib.closing(ledger.connect(other, agent="qwen")) as alt:
            session040.pin_live_home(primary, create=True)
            with self.assertRaises(ValueError):
                session040.pin_live_home(alt, create=True)
            session040.pin_live_home(primary)

    def test_standalone_native_packages_and_identical_core(self):
        files = {release.PREFIX + path: (ledger.BASE/path).read_bytes() for path in release.SKILL}
        for host in ("doubao", "workbuddy"):
            folder = self.base/host
            name = "campus-apply-" + host
            archive = self.base/(name + ".zip")
            prefix = "" if host == "doubao" else "campus-apply/"
            with ZipFile(archive, "x") as z:
                for key, value in release.contents_for(files, name).items():
                    z.writestr(key, value)
            with ZipFile(archive) as z:
                self.assertIsNone(z.testzip())
                self.assertIn(prefix + "SKILL.md", z.namelist())
                self.assertNotIn(prefix + "Install.cmd", z.namelist())
                for key in release.SKILL:
                    if key.startswith(("scripts/", "references/", "assets/")):
                        self.assertEqual(z.read(prefix + key), files[release.PREFIX + key])
                if host == "workbuddy":
                    self.assertIn(b"description_zh:", z.read(prefix + "SKILL.md"))
                z.extractall(folder)
            self.entry = folder/prefix/"scripts/campus.py"
            self.cli("--platform", "codex", "status", ok=False)
            self.cli("status", ok=False)
            self.cli("--environment", "local", "login", "1", ok=False)
            out = self.cli("--environment", "local", "ask", "检查运行环境，用示例资料完成离线演示")
            self.assertEqual(out["agent_platform"], host)
            self.assertEqual(out["summary"]["queue"], {"simulated": 1, "review": 1, "rejected": 1})
            self.assertEqual(len(out["example"]["values"]), 6)
            self.assertEqual(out["duplicates"], 3)
            self.assertFalse(out["summary"]["applications"] or out["summary"]["active_grants"])


class BoundGrant(unittest.TestCase):
    setUp = fixtures.Journal.setUp
    fake_grant = fixtures.Journal.fake_grant

    def test_context_not_transferable_and_old_grants_expire(self):
        self.fake_grant()
        with patch.object(session040, "BASE", self.root/"second-install"), \
                contextlib.closing(ledger.connect(self.root)) as db:
            with self.assertRaises(ValueError):
                workflow.permission(db, self.jid)
            self.assertEqual(workflow.run(db, self.root, live=True), [])
        workflow.permission(self.db, self.jid)
        with self.db:
            self.db.execute("DELETE FROM journal_upgrades WHERE version=400")
        with contextlib.closing(ledger.connect(self.root)) as other:
            self.assertFalse(workflow.permissions(other))
            self.assertEqual(ledger.current(other)[1], self.profile)

    def test_shared_client_cannot_claim_a_valid_grant(self):
        key = self.fake_grant()
        ui = Mock()
        ui.review.return_value = True
        session040.change_share(self.db, "workbuddy", False, ui)
        with contextlib.closing(ledger.connect(self.root, agent="workbuddy")) as db, \
                patch.object(workflow.webforms, "live") as live:
            with self.assertRaises(ValueError):
                workflow.authorize(db, self.jid, key, 1, ui=ui)
            with self.assertRaises(ValueError):
                workflow.submit(db, self.root, self.jid, ui=ui)
            live.assert_not_called()
        workflow.permission(self.db, self.jid)
        self.assertIsNone(workflow.one(self.db, self.jid))
