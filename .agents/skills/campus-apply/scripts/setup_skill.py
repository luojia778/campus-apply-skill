"""Non-destructive installation of this skill and optional per-user Python runtime."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import venv

BASE = Path(__file__).resolve().parents[1]
VERSION = "0.3.0"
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


def _previous(path):
    """Recognize the original v0.2.2 package, never replace local edits or extra files."""
    original = "d55020755b0a1ff7d7df4ba6cbf03e486705a39dea07b29b3eefdae5acdd5d3b"
    names = set(FILES)
    allowed = names | {str(p.as_posix()) for name in names for p in Path(name).parents}
    for item in path.rglob("*"):
        if (item.is_symlink() or item.resolve() != item
                or item.relative_to(path).as_posix() not in allowed):
            return False
    return hashlib.sha256(json.dumps(_valid(path), sort_keys=True).encode()).hexdigest() == original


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
        if not upgrade or not _previous(target):
            raise ValueError("保留现有安装。仅原版 v0.2.2 可用 --upgrade，其他版本或自定义内容请另选空项目")
        # Keep old code outside the skill discovery tree, on the same volume.
        backup = folder.parent/"campus-apply-backup-v0.2.2"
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
            if target.resolve() != target or not _previous(target) or backup.exists() or backup.is_symlink():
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
        return {"skill": "campus-apply", "installed": True, "upgraded_from": "0.2.2",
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
    p.add_argument("--upgrade", action="store_true", help="只升级未经改动的 v0.2.2，保留旧版代码")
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
