"""Local CLI boundary. Declared host names are routing hints, not remote attestation."""
import hashlib
import json
import os
from pathlib import Path
import sys

from platforms040 import PLATFORMS, installed_host
import history041

SHARED = {"brief", "jobs", "status", "screen", "import-jobs", "ask"}
BASE = Path(__file__).resolve().parents[1]


def fingerprint(*values):
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def identity():
    # The OS account and filesystem permissions provide the actual trust boundary.
    user = os.getuid() if hasattr(os, "getuid") else os.environ.get("USERNAME", "")
    return fingerprint(sys.platform, user, os.path.normcase(str(Path.home().resolve())))


def package_host():
    inferred = installed_host(BASE)
    descriptor = BASE/"assets"/"host.json"
    if descriptor.is_file():
        declared = json.loads(descriptor.read_text(encoding="utf-8")).get("platform")
        if declared not in {"doubao", "workbuddy"} or (inferred and inferred != declared):
            raise ValueError("平台包与安装目录不一致")
        inferred = declared
    return inferred


OFFICE = frozenset({"doubao", "workbuddy"})
ACCOUNT = frozenset({"login", "inspect", "authorize", "submit", "save-center", "verify", "greenhouse"})


def check_online(agent, environment):
    if environment != "local":
        raise ValueError("云端或未知环境不能联网或使用招聘账号")
    if agent in OFFICE or package_host() in OFFICE:
        raise ValueError("办公端仅限本地离线，授权也不能解锁联网或投递。可导入获准保存的岗位结果。")


def online_command(args):
    return args.cmd in ACCOUNT or any(getattr(args, flag, False) for flag in
                                      ("live", "online", "check_receipts", "remote_filters"))


def select(args):
    inferred = package_host()
    if inferred and args.agent_platform and inferred != args.agent_platform:
        raise ValueError("平台与技能目录冲突，请从正确的安装位置运行")
    agent = args.agent_platform or inferred or "codex"
    # The legacy local CLI supplied an explicit data directory for offline operations.
    default = ("local" if args.home and not (args.agent_platform or inferred or online_command(args))
               else "unknown")
    environment = args.environment or default
    if environment != "local":
        if args.cmd not in {"demo", "ask", "doctor"} or any(
                getattr(args, key, None) for key in ("check_browser", "export", "html")):
            raise ValueError("云端或未知环境仅可运行示例和基本检查，请在本人电脑继续")
    if online_command(args) or (agent in OFFICE and (args.cmd == "index-query" or getattr(args, "check_browser", None))):
        check_online(agent, environment)
    return agent, environment


def data_dir(agent, selected):
    if selected:
        return selected
    if agent == "codex":
        return os.environ.get("CAMPUS_APPLY_HOME") or Path.home()/".campus-apply"
    # Never silently inherit a different platform's home from the parent shell.
    return Path.home()/(".campus-apply-" + agent)


def attach(db, root, agent, environment, *, readonly=False):
    """Run in the opening immediate transaction, before migrating any prior journal."""
    if environment != "local" or (agent not in PLATFORMS and agent != "library"):
        raise ValueError("只允许本地已知环境打开个人资料库")
    account = identity()
    legacy = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone()
    if not readonly:
        db.execute("""CREATE TABLE IF NOT EXISTS workspace_owner(
                  id INTEGER PRIMARY KEY CHECK(id=1), account TEXT NOT NULL, agent TEXT NOT NULL)""")
        db.execute("CREATE TABLE IF NOT EXISTS shared_agents(agent TEXT PRIMARY KEY)")
    row = db.execute("SELECT account,agent FROM workspace_owner WHERE id=1").fetchone()
    if not row:
        if readonly:
            raise ValueError("资料库缺少主端归属，请核实原始备份，勿另建新库")
        if legacy and agent not in ("codex", "library"):
            raise ValueError("旧版资料请先用原来的本地入口升级，由本人决定是否共享")
        db.execute("INSERT INTO workspace_owner VALUES(1,?,?)", (account, agent))
        owner = agent
    else:
        if row[0] != account:
            raise ValueError("资料库属于其他系统用户，请切换到自己的本机目录")
        owner = row[1]
    db.agent, db.owner, db.environment = agent, owner, environment
    db.root = Path(root).resolve()
    db.binding = fingerprint(account, agent, environment, str(BASE), str(db.root), sys.executable)
    check_access(db)


def check_access(db, command=None):
    if db.environment != "local":
        raise ValueError("需要本地工作环境")
    if db.agent != db.owner:
        if not db.execute("SELECT 1 FROM shared_agents WHERE agent=?", (db.agent,)).fetchone():
            raise ValueError("此资料库未向当前平台开放，请由主端本人在本地确认共享")
        if command and command not in SHARED:
            raise ValueError("共享端仅可查看摘要、导入公开岗位和筛选。请在主端操作")


def dispatch_access(db, args, root):
    if (args.agent_platform and args.agent_platform != db.agent
            or args.environment and args.environment != db.environment
            or Path(root).resolve() != db.root):
        raise ValueError("运行平台、环境或资料库不符")
    check_access(db, args.cmd)
    if online_command(args) or (db.agent in OFFICE and args.cmd == "index-query"):
        require_online(db)


def require_online(db, *, public=False):
    # Standalone public-feed parsers also support a plain, non-journal SQLite connection.
    if public and not hasattr(db, "agent"):
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='workspace_owner'").fetchone():
            raise ValueError("需要使用有平台归属的连接")
        return check_online("library", "local")
    require_owner(db)
    check_online(db.agent, db.environment)
    if db.binding != fingerprint(identity(), db.agent, db.environment, str(BASE), str(db.root), sys.executable):
        raise ValueError("执行环境变化，不能复用旧连接")


def browser_access(user_dir):
    # Direct browser entry points may be called without a workflow object.
    check_online("library", "local")
    if user_dir is not None:
        directory = Path(user_dir).resolve()
        if directory.name == "browser":
            owner = history041.browser_owner(directory.parent)
            if owner is not None:
                check_online(owner, "local")


def require_owner(db):
    if db.environment != "local" or db.owner != db.agent:
        raise ValueError("仅本地主端可操作账号和授权")


def change_share(db, target, remove, ui):
    require_owner(db)
    if target not in PLATFORMS or target == db.owner:
        raise ValueError("请选择另一个已知平台")
    if not remove and (ui is None or ui.review(
            "允许 " + PLATFORMS[target] + " 在本机协作？",
            "仅限本人控制的本地环境。仅与信任的客户端共享，不提供系统级隔离。",
            "共享端可查看岗位、进度与资格结果，导入的公开岗位变更可能撤销旧授权。"
            "模型服务可能收到这些内容。不会开放个人资料导出、浏览器、授权或投递。",
            "本人同意共享") is not True):
        raise ValueError("未获得本人共享确认")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if remove:
            db.execute("DELETE FROM shared_agents WHERE agent=?", (target,))
        else:
            db.execute("INSERT OR IGNORE INTO shared_agents VALUES(?)", (target,))
    return {"platform": target, "shared": not remove}


def pin_live_home(db, *, create=False):
    """Only one live journal per local CLI user's home, even across installations."""
    require_online(db)
    if db.agent == "library":
        return  # Embedded callers have a separate journal and cannot use CLI grants.
    history041.verify_other_journals(db)
    marker = Path.home()/".campus-apply-live-v1"
    expected = fingerprint(identity(), os.path.normcase(str(db.root)), db.owner).encode("ascii")
    if create:
        try:
            fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "wb") as handle:
                handle.write(expected)
                handle.flush()
                os.fsync(handle.fileno())
    if (marker.is_symlink() or not marker.is_file() or marker.stat().st_nlink != 1
            or marker.stat().st_size != len(expected) or marker.read_bytes() != expected):
        raise ValueError("实投仅限本人最初确认的主资料库，请返回原环境核对历史，勿另库重投")
