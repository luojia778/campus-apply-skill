"""Exercise multi-client installation in disposable, non-ASCII project roots."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/".agents/skills/campus-apply/scripts"))
import setup_skill as setup
import install_ui


class Installer(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()/"模拟 用户"
        self.home.mkdir()
        self.project = self.home/"独立 项目"
        self.folder = self.project/".agents/skills"
        self.target = self.folder/"campus-apply"
        self.env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                        CAMPUS_APPLY_HOME=str(self.home/"资料"), PATH="")
        self.env.pop("CODEX_HOME", None)

    def run_installer(self, *args, success=True):
        proc = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8",
                               str(setup.BASE/"scripts/setup_skill.py"), *args],
                              cwd=self.home, env=self.env, capture_output=True)
        self.assertEqual(proc.returncode, 0 if success else 2, proc.stderr)
        return json.loads(proc.stdout) if success else None

    def test_platform_locations_and_uninstall(self):
        locations = {
            "codex": (".agents", ".agents"), "trae": (".trae", ".trae-cn"),
            "qoder": (".qoder", ".qoder-cn"), "codebuddy": (".codebuddy", ".codebuddy"),
            "qwen": (".qwen", ".qwen"), "openclaw": ("", ".openclaw"),
        }
        with patch.dict(os.environ, self.env, clear=True):
            for host, (project, user) in locations.items():
                for base, relative in ((self.project, project), (None, user)):
                    with self.subTest(platform=host, project=bool(base)):
                        folder = setup.adapters.skills_dir(host, base)
                        self.assertEqual(folder, (base or self.home)/relative/"skills")
                        setup.manage(folder)
                        path = folder/"campus-apply"
                        self.assertEqual(setup._valid(path), setup._valid(setup.BASE))
                        self.assertTrue(setup.manage(folder)["current"])
                        self.assertTrue(setup.manage(folder, "uninstall")["uninstalled"])
                        self.assertFalse(path.exists())
                        setup.manage(folder, "restore")
                        self.assertEqual(setup._valid(path), setup._valid(setup.BASE))
        self.assertFalse((self.home/"资料").exists())

    def test_detection_hints_are_read_only_and_ambiguous(self):
        for name in (".trae-cn", ".agents", ".codebuddy"):
            (self.home/name/"skills").mkdir(parents=True)
        before = set(self.home.rglob("*"))
        found = self.run_installer("--detect")
        self.assertTrue({"codex", "trae", "codebuddy"} <= set(found["hints"]))
        self.assertNotIn(str(self.home), str(found))
        self.assertEqual(before, set(self.home.rglob("*")))

    def test_native_imports_and_conflicting_flags_do_not_write(self):
        for platform in ("doubao", "workbuddy"):
            self.run_installer("--platform", platform, "--user", success=False)
            self.run_installer("--platform", platform, "--project", str(self.project), success=False)
        self.run_installer("--platform", "codex", "--platform", "qwen", "--user", success=False)
        self.run_installer("--user", "--project", str(self.project), success=False)
        self.run_installer("--user", "--uninstall", "--upgrade", success=False)
        self.env["CODEX_HOME"] = str(self.home/".qwen")
        self.run_installer("--platform", "codex", "--user", success=False)
        self.assertFalse(list(self.home.iterdir()))

    def original_fixture(self):
        # Reproduce the legacy file layout without bundling another release.
        # Locally trust just this synthetic tree for the duration of the test.
        for name in setup.LEGACY_FILES:
            (self.target/name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(setup.BASE/name, self.target/name)
        (self.target/"SKILL.md").write_bytes(b"Synthetic legacy installation")
        subprocess.run([sys.executable, "-I", "-S", "-X", "utf8", "-m", "py_compile",
                        str(self.target/"scripts/jobs.py")], env=self.env, check=True)
        tree = setup._valid(self.target, setup.LEGACY_FILES)
        key = hashlib.sha256(json.dumps(tree, sort_keys=True).encode()).hexdigest()
        allowed = patch.dict(setup.ORIGINALS, {key: "0.3.1-alpha"})
        allowed.start()
        self.addCleanup(allowed.stop)
        return tree

    def test_legacy_size_upgrade_and_rollback_keeps_bytecode_and_new_backup(self):
        original = self.original_fixture()
        with self.assertRaises(ValueError):
            setup.install(self.folder)
        info = setup.manage(self.folder, "upgrade")
        self.assertEqual(info["upgraded_from"], "0.3.1-alpha")
        self.assertEqual(setup._valid(self.target), setup._valid(setup.BASE))
        saved = setup.manage(self.folder, "rollback", info["upgraded_from"])
        self.assertEqual(setup._valid(self.folder.parent/saved["backup"]), setup._valid(setup.BASE))
        self.assertEqual(setup._valid(self.target, setup.LEGACY_FILES), original)
        self.assertEqual(setup._previous(self.target), "0.3.1-alpha")

    def test_backup_tamper_and_extra_files_prevent_displacement(self):
        self.original_fixture()
        backup = self.folder.parent/setup.manage(self.folder, "upgrade")["backup"]
        (backup/"scripts/jobs.py").write_bytes(b"local changes")
        with self.assertRaises(ValueError):
            setup.manage(self.folder, "rollback", "0.3.1-alpha")
        self.assertEqual(setup._valid(self.target), setup._valid(setup.BASE))
        extra = self.target/"local.txt"
        extra.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            setup.manage(self.folder, "uninstall")
        self.assertEqual(extra.read_bytes(), b"keep")

    def test_failed_move_recovers_old_release(self):
        original = self.original_fixture()
        move = setup._move
        def blocked(source, dest):
            if source.parent.name.startswith(".install-"):
                raise PermissionError("busy")
            return move(source, dest)
        with patch.object(setup, "_move", side_effect=blocked), self.assertRaises(PermissionError):
            setup.manage(self.folder, "upgrade")
        self.assertEqual(setup._valid(self.target, setup.LEGACY_FILES), original)
        self.assertEqual(setup._previous(self.target), "0.3.1-alpha")

    def test_manual_recovery_after_exit_between_renames(self):
        original = self.original_fixture()
        self.target.rename(self.folder.parent/"campus-apply-backup-v0.3.1-alpha")
        self.assertTrue(setup.manage(self.folder, "rollback", "0.3.1-alpha")["recovered"])
        self.assertEqual(setup._valid(self.target, setup.LEGACY_FILES), original)

    def test_linked_files_and_parent_traversal_cannot_change_install(self):
        setup.install(self.folder)
        source = self.target/"SKILL.md"
        try:
            os.link(source, self.home/"linked.md")
        except PermissionError:
            # Some desktop sandboxes deny even links between two temporary paths.
            original = Path.stat
            def linked_stat(path, *args, **kwargs):
                info = original(path, *args, **kwargs)
                if path != source or not kwargs.get("follow_symlinks", True):
                    return info
                values = list(info)
                values[3] = 2
                return os.stat_result(values)
            with patch.object(Path, "stat", linked_stat):
                self.assertEqual(source.stat().st_nlink, 2)
                with self.assertRaises(ValueError):
                    setup.manage(self.folder, "uninstall")
        else:
            with self.assertRaises(ValueError):
                setup.manage(self.folder, "uninstall")
        with self.assertRaises(ValueError):
            setup.install(self.home/"sub"/".."/"skills")
        self.assertTrue(self.target.exists())
        self.assertFalse((self.home/"skills").exists())

    def test_installed_demo_button_uses_fictional_temporary_database(self):
        target = self.project/".qwen/skills"
        setup.install(target)
        with patch.dict(os.environ, self.env, clear=True):
            message = install_ui.demo(target/"campus-apply", "qwen")
        self.assertIn("已预演 1 岗", message)
        self.assertIn("筛除 1 岗", message)
        self.assertIn("待核实 1 岗", message)
        self.assertFalse((self.home/"资料").exists())

    @unittest.skipUnless(os.environ.get("CAMPUS_TEST_DESKTOP"), "optional Tk desktop")
    def test_desktop_never_installs_on_open_and_redirects_native_imports(self):
        import tkinter as tk
        def widgets(parent):
            for item in parent.winfo_children():
                yield item
                yield from widgets(item)

        def inspect(window):
            window.withdraw()
            try:
                choices = [item for item in widgets(window) if item.winfo_class() == "TCombobox"]
                apply = next(item for item in widgets(window) if item.winfo_name() == "apply")
                self.assertTrue(apply.instate(["disabled"]))
                platform, scope = choices[:2]
                scope.current(1)
                for i, name in enumerate(setup.adapters.PLATFORMS, 1):
                    platform.current(i)
                    platform.event_generate("<<ComboboxSelected>>")
                    window.update_idletasks()
                    self.assertEqual(apply.instate(["disabled"]), name in ("doubao", "workbuddy"))
            finally:
                window.destroy()

        with patch.dict(os.environ, self.env, clear=True), patch.object(tk.Tk, "mainloop", inspect):
            install_ui.show(setup, None)
        self.assertFalse(list(self.home.iterdir()))
