"""Non-destructive installation of this skill and optional per-user Python runtime."""
import argparse
import hashlib
import importlib.util
import json
import os
import py_compile
import stat
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import venv

BASE = Path(__file__).resolve().parents[1]
VERSION = "0.3.1-alpha"
FILES = """
LICENSE SKILL.md agents/openai.yaml
assets/blank.json assets/profile.json assets/jobs.json assets/form.json
references/profile.md references/jobs.md references/webforms.md references/operations.md
references/conversation.md references/privacy.md
scripts/campus.py scripts/ledger.py scripts/workflow.py scripts/webforms.py scripts/jobs.py scripts/resume.py
scripts/discovery.py scripts/sourcing.py scripts/portals.py scripts/runner.py
scripts/onboarding.py scripts/vault.py scripts/desktop.py scripts/setup_skill.py scripts/demo_report.py
""".split()
OPTIONAL = ["cryptography>=43,<53", "playwright>=1.50,<2", "pypdf>=5,<8"]


def _runtime():
    return Path.home()/".campus-apply"/"runtime"/f"v{VERSION}-py{sys.version_info.major}{sys.version_info.minor}"


def _binary():
    return _runtime()/("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _available(channel):
    if os.name == "nt":
        tail = "Google/Chrome/Application/chrome.exe" if channel == "chrome" else "Microsoft/Edge/Application/msedge.exe"
        return any((Path(os.environ[k])/tail).is_file()
                   for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA") if os.environ.get(k))
    if sys.platform == "darwin":
        name = "Google Chrome" if channel == "chrome" else "Microsoft Edge"
        return any((folder/(name+".app")/"Contents/MacOS"/name).is_file()
                   for folder in (Path("/Applications"), Path.home()/"Applications"))
    names = ("google-chrome", "google-chrome-stable") if channel == "chrome" else (
        "microsoft-edge", "microsoft-edge-stable")
    return any(shutil.which(name) for name in names)


def environment(check_browser=None):
    result = {"system": sys.platform, "gui_session": (os.name == "nt" or sys.platform == "darwin"
              or bool(os.environ.get("DISPLAY"))),
              "desktop_browsers": [c for c in ("chrome", "msedge") if _available(c)],
              "browser_tested": False,
              "optional_setup": ("python" if os.name == "nt" else "python3")
                                + " -X utf8 scripts/setup_skill.py --prepare",
              "runtime_ready": _binary().is_file() and (_runtime()/".ready").is_file()}
    if importlib.util.find_spec("playwright"):
        # Check a local installation without launching a browser or connecting to a session.
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as engine:
                if Path(engine.chromium.executable_path).is_file():
                    result["desktop_browsers"].append("chromium")
                if check_browser:
                    result["browser_tested"] = True
                    # A fresh temporary profile and an empty local page. No existing
                    # browser, browsing history or application data is consulted.
                    session = engine.chromium.launch(
                        channel=None if check_browser == "chromium" else check_browser,
                        headless=True, timeout=15000, args=["--disable-background-networking"])
                    try:
                        page = session.new_page(offline=True, service_workers="block",
                                                accept_downloads=False)
                        page.set_content("<title>campus-apply</title>")
                        result["browser_ready"] = page.title() == "campus-apply"
                    finally:
                        session.close()
        except Exception:
            result["playwright_check"] = "unavailable"
    if check_browser:
        result["channel"] = check_browser
        if not result.get("browser_ready"):
            result["browser_ready"] = False
            result["browser_help"] = ("请检查 Playwright 和所选浏览器是否已安装，在正常的系统用户环境运行。"
                                      "不要连接已有会话或关闭浏览器安全措施。")
    return result


def _valid(path):
    for name in FILES:
        p = path/name
        if not p.is_file() or p.resolve() != p:
            raise ValueError("安装包缺少必要文件或含链接，请重新解压")
    return {name: hashlib.sha256((path/name).read_bytes()).hexdigest() for name in FILES}


ORIGINALS = {
    "d55020755b0a1ff7d7df4ba6cbf03e486705a39dea07b29b3eefdae5acdd5d3b": "0.2.2",
    "f0cbe762cd67eaa20bd564d36b4b2d857c93141334845db6468b05bdd0f81cff": "0.3.0",
}


def _plain(path):
    info = path.lstat()
    return not (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024)


def _generated(cache, scripts):
    """Never import or unmarshal old bytecode. Regenerate using trusted source only."""
    if not cache.is_dir():
        return False
    files = list(cache.iterdir())
    candidates = {}
    for name in FILES:
        if name.endswith(".py"):
            source = scripts / Path(name).name
            for opt in (0, 1, 2):
                filename = Path(importlib.util.cache_from_source(str(source), optimization=opt or "")).name
                candidates[filename] = source, opt
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp)/"expected.pyc"
        for item in files:
            if (item.name not in candidates or not _plain(item) or not item.is_file()
                    or item.stat().st_nlink != 1 or item.stat().st_size > 2_000_000):
                return False
            source, opt = candidates[item.name]
            data = item.read_bytes()
            modes = py_compile.PycInvalidationMode
            mode = {0: modes.TIMESTAMP, 1: modes.UNCHECKED_HASH, 3: modes.CHECKED_HASH}.get(
                int.from_bytes(data[4:8], "little"))
            if mode is None:
                return False
            py_compile.compile(str(source), cfile=str(copy), doraise=True, optimize=opt,
                               invalidation_mode=mode)
            if data != copy.read_bytes():
                return False
    return bool(files)


def _previous(path):
    """Only a known factory tree plus provably reproducible local caches."""
    allowed = set(FILES) | {p.as_posix() for name in FILES for p in Path(name).parents}
    cache = None
    todo = [path]
    while todo:
        for item in todo.pop().iterdir():
            if not _plain(item) or item.resolve() != item:
                return None
            name = item.relative_to(path).as_posix()
            if name == "scripts/__pycache__":
                cache = item
            elif name not in allowed:
                return None
            elif item.is_dir():
                todo.append(item)
            elif not item.is_file() or item.stat().st_nlink != 1:
                return None
    version = ORIGINALS.get(hashlib.sha256(json.dumps(_valid(path), sort_keys=True).encode()).hexdigest())
    if version and (not cache or _generated(cache, path/"scripts")):
        return version
    return None


def install(folder, *, upgrade=False):
    if str(folder).startswith(("\\\\", "//")):
        raise ValueError("请选择本地安装位置")
    folder = Path(folder).expanduser().resolve()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = folder/"campus-apply"
    expected = _valid(BASE)
    backup = None
    if target.is_symlink() or target.resolve() != target:
        raise ValueError("安装目标为链接，已停止")
    if target.exists():
        if _valid(target) == expected:
            return {"skill": "campus-apply", "installed": False, "current": True}
        version = _previous(target) if upgrade else None
        if not version:
            raise ValueError("保留现有安装。仅原版 v0.2.2、v0.3.0 可升级。额外文件或无法复现的缓存请先核对，另选空项目安装")
        # Keep old code outside the skill discovery tree, on the same volume.
        backup = folder.parent/f"campus-apply-backup-v{version}"
        if backup.exists() or backup.is_symlink():
            raise ValueError("已有旧版备份，停止升级")
    with tempfile.TemporaryDirectory(prefix=".install-", dir=folder) as tmp:
        stage = Path(tmp)/"campus-apply"
        for name in FILES:
            (stage/name).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copyfile(BASE/name, stage/name)
        if _valid(stage) != expected:
            raise ValueError("安装文件校验未通过")
        if backup:
            if target.resolve() != target or _previous(target) != version or backup.exists() or backup.is_symlink():
                raise ValueError("升级时目标已改变，停止操作")
            target.rename(backup)
        try:
            if target.exists() or target.is_symlink():
                raise ValueError("安装目标在复制时被占用")
            stage.rename(target)
        except BaseException:
            if backup and not target.exists() and not target.is_symlink():
                backup.rename(target)
            raise
    if backup:
        return {"skill": "campus-apply", "installed": True, "upgraded_from": version,
                "files": len(FILES), "backup": backup.name}
    return {"skill": "campus-apply", "installed": True, "files": len(FILES)}


def user_skills():
    """An explicit Codex home keeps a standalone app or CLI profile isolated."""
    configured = os.environ.get("CODEX_HOME")
    if not configured:
        return Path.home()/".agents"/"skills"
    target = Path(configured).expanduser()
    if not target.is_absolute() or str(target).startswith(("\\\\", "//")):
        raise ValueError("自定义 CODEX_HOME 必须是本机绝对路径")
    return target/"skills"


def prepare(*, wheels=None, browser=False):
    target = _runtime()
    if target.resolve() != target or target.is_symlink():
        raise ValueError("运行环境位置存在链接")
    if target.exists() and not (target/"pyvenv.cfg").is_file():
        raise ValueError("运行环境已有其他文件，请人工检查")
    python = _binary()
    if not python.is_file():
        venv.EnvBuilder(with_pip=True).create(target)
    install_args = []
    if wheels:
        install_args = ["--no-index", "--find-links", str(Path(wheels).resolve())]
    subprocess.run([str(python), "-I", "-m", "pip", "--disable-pip-version-check", "install",
                    "--only-binary=:all:", "--quiet", *install_args, *OPTIONAL], check=True)
    subprocess.run([str(python), "-I", "-c", "import cryptography, pypdf, playwright.sync_api"], check=True)
    if browser:
        subprocess.run([str(python), "-I", "-m", "playwright", "install", "chromium"], check=True)
    marker = target/".ready"
    if not marker.exists():
        marker.touch(mode=0o600, exist_ok=False)
    return {"runtime_ready": True, "browser_installed": browser}


def main():
    p = argparse.ArgumentParser(description="Campus Apply 安装助手", allow_abbrev=False)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--user", action="store_true", help="安装到当前用户的 Codex Skills 目录")
    group.add_argument("--project", type=Path, help="安装到指定项目的 .agents/skills")
    p.add_argument("--upgrade", action="store_true", help="只升级未经改动的 v0.2.2 或 v0.3.0，保留旧版代码")
    p.add_argument("--prepare", action="store_true", help="为此用户安装可选依赖")
    p.add_argument("--wheels", type=Path, help="指定本人信任的离线 wheel 目录")
    p.add_argument("--browser", action="store_true", help="明确下载 Chromium")
    p.add_argument("--run", nargs=argparse.REMAINDER, help="在准备好的隔离环境中运行后续命令")
    args = p.parse_args()
    if os.name != "nt":
        os.umask(0o077)
    if args.upgrade and not (args.user or args.project):
        p.error("--upgrade 需要指定 --user 或 --project")
    if args.run is not None:
        if not args.run or any((args.user, args.project, args.prepare, args.wheels, args.browser)):
            p.error("--run 后只填写校招助手命令")
        if not (_runtime()/".ready").is_file() or not _binary().is_file() or _runtime().resolve() != _runtime():
            p.error("请先运行 --prepare")
        return subprocess.call([str(_binary()), "-B", "-X", "utf8", str(BASE/"scripts/campus.py"), *args.run])
    if (args.browser or args.wheels) and not args.prepare:
        p.error("安装可选依赖需要 --prepare")
    result = {}
    if args.user or args.project:
        folder = args.project/".agents"/"skills" if args.project is not None else user_skills()
        result.update(install(folder, upgrade=args.upgrade))
    if args.prepare:
        result.update(prepare(wheels=args.wheels, browser=args.browser))
    print(json.dumps(result or environment(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(str(exc) if type(exc) is ValueError else "安装未完成，请检查本地权限或依赖下载", file=sys.stderr)
        raise SystemExit(2)
