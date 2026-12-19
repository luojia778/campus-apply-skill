"""Non-destructive installation of this skill and optional per-user Python runtime."""
import argparse
import hashlib
import importlib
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
from uuid import uuid4

BASE = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(BASE/"scripts"))
    sys.dont_write_bytecode = True

import platforms040 as adapters

VERSION = "0.4.2-alpha"
LEGACY_FILES = """
LICENSE SKILL.md agents/openai.yaml
assets/blank.json assets/profile.json assets/jobs.json assets/form.json
references/profile.md references/jobs.md references/webforms.md references/operations.md
references/conversation.md references/privacy.md
scripts/campus.py scripts/ledger.py scripts/workflow.py scripts/webforms.py scripts/jobs.py scripts/resume.py
scripts/discovery.py scripts/sourcing.py scripts/portals.py scripts/runner.py
scripts/onboarding.py scripts/vault.py scripts/desktop.py scripts/setup_skill.py scripts/demo_report.py
""".split()
V040_FILES = LEGACY_FILES + """
scripts/platforms040.py scripts/install_ui.py scripts/session040.py scripts/assistant040.py
references/platforms.md Install.cmd
""".split()
FILES = V040_FILES + ["scripts/history041.py"]
FEATURES = {"pdf": ("pypdf>=5,<8", "pypdf"),
            "encryption": ("cryptography>=43,<53", "cryptography.hazmat.primitives.ciphers.aead"),
            "browser": ("playwright>=1.50,<2", "playwright.sync_api")}


def _office(agent):
    return agent in {"doubao", "workbuddy"} or (BASE/"assets/host.json").is_file()


def capabilities(agent):
    office = _office(agent)
    result = {"基础离线": "可用。TXT、DOCX、建档、筛选和预演无需安装可选组件。"}
    for feature, label in (("pdf", "文字型 PDF"), ("encryption", "资料加密"), ("browser", "浏览器")):
        if feature == "browser" and office:
            result[label] = "办公端不支持在线操作，授权不能解锁，无需安装浏览器组件。"
            continue
        spec, module = FEATURES[feature]
        try:
            importlib.import_module(module)
            result[label] = ("组件已加载。实际使用需独立浏览器和获准的本地主端。" if feature == "browser"
                             else "当前解释器已加载组件")
        except Exception:
            result[label] = f"可选组件 {spec.split('>')[0]} 不可用，仅在本人同意后单独准备 {feature}。"
    return result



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


def environment(check_browser=None, *, agent=None):
    office = _office(agent)
    if office and check_browser:
        raise ValueError("办公端仅限离线，无需启动浏览器")
    result = {"system": sys.platform, "gui_session": (os.name == "nt" or sys.platform == "darwin"
              or bool(os.environ.get("DISPLAY"))),
              "desktop_browsers": [c for c in ("chrome", "msedge") if _available(c)],
              "browser_tested": False,
              "功能检查": capabilities(agent),
              "环境提示": "runtime_ready 只表示另建的专用环境是否就绪，不影响基础离线功能。请以当前解释器功能检查为准。",
              "optional_setup": "仅按需选择 pdf、encryption" + ("，办公端仅用本地离线依赖包。" if office else " 或 browser。"),
              "runtime_ready": _binary().is_file() and (_runtime()/".ready").is_file()}
    if check_browser and not office:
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


def _valid(path, files=FILES):
    for name in files:
        p = path/name
        if not p.is_file() or not _plain(p) or p.resolve() != p or p.stat().st_nlink != 1:
            raise ValueError("安装包缺少必要文件或含链接，请重新解压")
    return {name: hashlib.sha256((path/name).read_bytes()).hexdigest() for name in files}


ORIGINALS = {
    "d55020755b0a1ff7d7df4ba6cbf03e486705a39dea07b29b3eefdae5acdd5d3b": "0.2.2",
    "f0cbe762cd67eaa20bd564d36b4b2d857c93141334845db6468b05bdd0f81cff": "0.3.0",
    "69fa71b2b61f945a92a05ec3bb0a9e18fb0b6f28cbc945fd5fd4cd106864c7df": "0.3.1-alpha",
    "044886a42c3da18e4ec3e0b5c094df628813e666285d6bccfd4ddcb34efe4c74": "0.4.0-alpha",
    "634fdec6f21d622d67222d679a06a53a06a7873cc9e3c8ecae141c0b4d6ecd5b": "0.4.1-alpha",
}


def _plain(path):
    info = path.lstat()
    return not (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024)


def _generated(cache, scripts, *, installed=None, fileset=FILES):
    """Never import or unmarshal old bytecode. Regenerate using trusted source only."""
    if not cache.is_dir():
        return False
    files = list(cache.iterdir())
    candidates = {}
    for name in fileset:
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
            py_compile.compile(str(source), cfile=str(copy), dfile=str((installed or scripts)/source.name),
                               doraise=True, optimize=opt,
                               invalidation_mode=mode)
            expected = copy.read_bytes()
            if data != expected:
                if data[:16] != expected[:16]:
                    return False
                # Import history affects CPython's marshalled string interning.
                # Retry with a fresh interpreter. Never deserialize old caches.
                try:
                    subprocess.run([sys.executable, "-I", "-S", "-B", "-X", "utf8", "-c",
                                    "import py_compile as c, sys; "
                                    "c.compile(*sys.argv[1:4], doraise=True, optimize=int(sys.argv[4]), "
                                    "invalidation_mode=c.PycInvalidationMode[sys.argv[5]])",
                                    str(source), str(copy), str((installed or scripts)/source.name),
                                    str(opt), mode.name], check=True, capture_output=True)
                except (OSError, RuntimeError, subprocess.CalledProcessError):
                    return False
                if data != copy.read_bytes():
                    return False
    return bool(files)


def _inventory(path, fileset, installed, expected=None):
    """Require the exact tree, including bytecode bound to its original path."""
    if not path.is_dir() or not _plain(path) or path.resolve() != path:
        return None
    allowed = set(fileset) | {p.as_posix() for name in fileset for p in Path(name).parents}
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
    if any(not (path/name).is_file() for name in fileset):
        return None
    tree = _valid(path, fileset)
    # Validate every source file before compiling even one cache candidate.
    version = ORIGINALS.get(hashlib.sha256(json.dumps(tree, sort_keys=True).encode()).hexdigest())
    if not (tree == expected or (expected is None and version)):
        return None
    if cache and not _generated(cache, path/"scripts", installed=installed/"scripts", fileset=fileset):
        return None
    return version if expected is None else tree


def _previous(path, installed=None):
    files = (FILES if (path/"scripts/history041.py").is_file() else
             V040_FILES if (path/"scripts/session040.py").is_file() else LEGACY_FILES)
    return _inventory(path, files, installed or path)


def _local(folder):
    path = Path(folder).expanduser()
    if str(path).startswith(("\\\\", "//")) or (path.drive and not path.is_absolute()):
        raise ValueError("请选择本机绝对路径")
    path = path.absolute()
    reserved = getattr(os.path, "isreserved", lambda part: Path(part).is_reserved())
    if ".." in path.parts or (os.name == "nt" and any(
            ":" in part or part.endswith((" ", ".")) or reserved(part) for part in path.parts[1:])):
        raise ValueError("安装路径包含歧义字符，请选择本地文件夹")
    for item in (*reversed(path.parents), path):
        if os.path.lexists(item) and not _plain(item):
            raise ValueError("安装路径含链接或重定向，请选择普通本地目录")
    if path.resolve() != path:
        raise ValueError("安装路径不明确")
    return path


def _move(source, dest):
    _local(source)
    _local(dest)
    if os.path.lexists(dest):
        raise ValueError("目标已存在，未覆盖")
    source.rename(dest)


def install(folder, *, upgrade=False):
    folder = _local(folder)
    expected = _valid(BASE)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = _local(folder/"campus-apply")
    backup = None
    if not target.exists() and os.path.lexists(folder.parent/f"campus-apply-disabled-v{VERSION}"):
        raise ValueError("已有卸载备份，请选择恢复（--restore）或使用其他项目")
    if target.exists():
        if _inventory(target, FILES, target, expected):
            return {"skill": "campus-apply", "installed": False, "current": True}
        version = _previous(target) if upgrade else None
        if not version:
            raise ValueError("保留现有安装。仅原版 v0.2.2、v0.3.0、v0.3.1-alpha、v0.4.0-alpha、v0.4.1-alpha 可升级。额外文件或无法复现的缓存请先核对，另选空项目安装")
        # Keep old code outside the skill discovery tree, on the same volume.
        backup = folder.parent/f"campus-apply-backup-v{version}"
        if backup.exists() or backup.is_symlink():
            raise ValueError("已有旧版备份，停止升级")
    with tempfile.TemporaryDirectory(prefix=".install-", dir=folder.parent) as tmp:
        stage = Path(tmp)/"campus-apply"
        for name in FILES:
            (stage/name).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copyfile(BASE/name, stage/name)
        if not _inventory(stage, FILES, stage, expected):
            raise ValueError("安装文件校验未通过")
        if backup:
            if target.resolve() != target or _previous(target) != version or backup.exists() or backup.is_symlink():
                raise ValueError("升级时目标已改变，停止操作")
            _move(target, backup)
        try:
            _move(stage, target)
        except BaseException:
            if backup and not target.exists() and not target.is_symlink():
                _move(backup, target)
            raise
    if backup:
        return {"skill": "campus-apply", "installed": True, "upgraded_from": version,
                "files": len(FILES), "backup": backup.name}
    return {"skill": "campus-apply", "installed": True, "files": len(FILES)}


def user_skills():
    return adapters.skills_dir("codex")


def manage(folder, action="install", rollback=None):
    """Only rename verified software. Never open, downgrade or remove user data."""
    if action in ("install", "upgrade"):
        return install(folder, upgrade=action == "upgrade")
    folder = _local(folder)
    target = _local(folder/"campus-apply")
    disabled = folder.parent/f"campus-apply-disabled-v{VERSION}"
    expected = _valid(BASE)
    if action == "restore":
        if not _inventory(_local(disabled), FILES, target, expected):
            raise ValueError("找不到完整的同版卸载备份")
        _move(disabled, target)
        return {"restored": VERSION}
    if target == BASE:
        raise ValueError("请从另行解压并校验过的通用包执行卸载或回退")
    if action == "rollback" and rollback in ORIGINALS.values():
        backup = _local(folder.parent/f"campus-apply-backup-v{rollback}")
        if _previous(backup, target) != rollback:
            raise ValueError("旧版备份不存在或已改动，停止回退")
        # A power loss can occur between the two directory renames.
        if not os.path.lexists(target):
            _move(backup, target)
            return {"rolled_back": rollback, "recovered": True,
                    "warning": "仅恢复代码。旧版不得接管新资料库或已进行的申请。"}
    elif action != "uninstall":
        raise ValueError("请选择可信的回退版本")
    if not _inventory(target, FILES, target, expected):
        raise ValueError("未找到完整的同版安装，已保留所有内容")
    if action == "uninstall":
        _move(target, disabled)
        return {"uninstalled": True, "backup": disabled.name}
    saved = folder.parent/f"campus-apply-saved-v{VERSION}-{uuid4().hex[:12]}"
    _move(target, saved)
    try:
        if _previous(backup, target) != rollback:
            raise ValueError("旧版备份有变化，停止回退")
        _move(backup, target)
    except BaseException:
        if not os.path.lexists(target):
            _move(saved, target)
        raise
    return {"rolled_back": rollback, "backup": saved.name,
            "warning": "仅回退代码。旧版不得接管新资料库或已进行的申请。"}


def prepare(*, feature, wheels=None, browser=False, agent=None):
    if feature not in FEATURES or (browser and feature != "browser"):
        raise ValueError("先选择需要的组件。--browser 仅搭配 --feature browser")
    if _office(agent) and (feature == "browser" or not wheels):
        raise ValueError("办公端不准备浏览器，仅支持本人提供的离线 PDF 或加密依赖包")
    if wheels and (browser or str(wheels).startswith(("\\\\", "//")) or not Path(wheels).is_dir()):
        raise ValueError("请选本地依赖目录，不同时下载浏览器")
    spec, module = FEATURES[feature]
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
                    "--only-binary=:all:", "--quiet", *install_args, spec], check=True)
    subprocess.run([str(python), "-I", "-c", "import " + module], check=True)
    if browser:
        subprocess.run([str(python), "-I", "-m", "playwright", "install", "chromium"], check=True)
    marker = target/".ready"
    if not marker.exists():
        marker.touch(mode=0o600, exist_ok=False)
    return {"runtime_ready": True, "feature": feature, "browser_installed": browser}


class _Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"{option_string} 不得重复指定")
        setattr(namespace, self.dest, values)


def main():
    p = argparse.ArgumentParser(description="Campus Apply 安装助手", allow_abbrev=False)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--user", action="store_true", help="当前系统用户的技能目录")
    group.add_argument("--project", action=_Once, type=Path, help="指定项目根目录")
    group.add_argument("--detect", action="store_true", help="只看本机可见的平台线索，不自动安装")
    group.add_argument("--gui", action="store_true", help="打开安装向导")
    p.add_argument("--platform", action=_Once, choices=adapters.PLATFORMS, help="指定平台，省略时按 Codex 安装")
    p.add_argument("--environment", action=_Once, choices=("local", "cloud", "unknown"),
                   help="传给 --run 的执行环境")
    action = p.add_mutually_exclusive_group()
    action.add_argument("--upgrade", action="store_true", help="仅升级可验证原版，保留原代码")
    action.add_argument("--uninstall", action="store_true", help="移出技能目录，保留代码备份和资料")
    action.add_argument("--restore", action="store_true", help="恢复卸载时保留的同版代码")
    action.add_argument("--rollback", action=_Once, choices=tuple(ORIGINALS.values()),
                        help="恢复升级前代码，不回退资料库")
    p.add_argument("--feature", choices=FEATURES, action=_Once, help="仅准备所选功能的组件")
    p.add_argument("--prepare", action="store_true", help="为此用户安装可选依赖")
    p.add_argument("--wheels", type=Path, help="指定本人信任的离线 wheel 目录")
    p.add_argument("--browser", action="store_true", help="明确下载 Chromium")
    p.add_argument("--run", nargs=argparse.REMAINDER, help="在准备好的隔离环境中运行后续命令")
    args = p.parse_args()
    if os.name != "nt":
        os.umask(0o077)
    operation = next((k for k in ("upgrade", "uninstall", "restore", "rollback") if getattr(args, k)), "install")
    if operation != "install" and not (args.user or args.project):
        p.error("请指定 --user 或 --project")
    if args.prepare != bool(args.feature):
        p.error("按需使用 --prepare --feature pdf、encryption 或 browser。基础离线无需安装。")
    if args.environment and args.run is None:
        p.error("--environment 仅搭配 --run 使用")
    if args.detect or args.gui:
        if args.run is not None or args.prepare or args.wheels or args.browser:
            p.error("请单独运行平台识别或安装向导")
        if args.detect:
            print(json.dumps({"hints": adapters.detect(), "platforms": adapters.PLATFORMS},
                             ensure_ascii=False))
            return 0
        import install_ui
        return install_ui.show(sys.modules[__name__], args.platform)
    if args.run is not None:
        if not args.run or any((args.user, args.project, args.prepare, args.wheels, args.browser)):
            p.error("--run 后只填写校招助手命令")
        if not (_runtime()/".ready").is_file() or not _binary().is_file() or _runtime().resolve() != _runtime():
            p.error("请先运行 --prepare")
        forwarded = []
        if args.platform:
            forwarded.extend(("--platform", args.platform))
        if args.environment:
            forwarded.extend(("--environment", args.environment))
        return subprocess.call([str(_binary()), "-I", "-B", "-X", "utf8",
                                str(BASE/"scripts/campus.py"), *forwarded, *args.run])
    if (args.browser or args.wheels) and not args.prepare:
        p.error("安装可选依赖需要 --prepare")
    result = {}
    if args.user or args.project:
        if args.prepare and operation in ("uninstall", "restore", "rollback"):
            p.error("请单独准备依赖")
        platform = args.platform or "codex"
        folder = adapters.skills_dir(platform, args.project)
        result.update(manage(folder, operation, args.rollback), platform=platform)
    if args.prepare:
        result.update(prepare(feature=args.feature, wheels=args.wheels, browser=args.browser, agent=args.platform))
    print(json.dumps(result or environment(agent=args.platform), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(str(exc) if type(exc) is ValueError else "安装未完成，请检查本地权限或依赖下载", file=sys.stderr)
        raise SystemExit(2)
