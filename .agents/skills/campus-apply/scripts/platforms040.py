"""Documented discovery locations. Never open clients, profiles or configuration files."""
import os
from pathlib import Path
import shutil

PLATFORMS = {"doubao": "豆包工作", "workbuddy": "WorkBuddy 办公",
             "codex": "Codex", "qoder": "Qoder CN", "trae": "TRAE 中国版 SOLO",
             "codebuddy": "CodeBuddy Code", "qwen": "Qwen Code", "openclaw": "OpenClaw（实验）"}
# project, user. A shared .agents directory is not evidence of the running host.
LOCATIONS = {"codex": (".agents", ".agents"), "qoder": (".qoder", ".qoder-cn"),
             "trae": (".trae", ".trae-cn"), "codebuddy": (".codebuddy", ".codebuddy"),
             "qwen": (".qwen", ".qwen"), "openclaw": ("", ".openclaw")}


def skills_dir(platform, project=None):
    if platform not in LOCATIONS:
        if platform not in PLATFORMS:
            raise ValueError("未知平台")
        raise ValueError(PLATFORMS[platform] + "请在客户端技能管理中导入专用 ZIP，不自动写入内部目录")
    base = Path.home() if project is None else Path(project).expanduser()
    if platform == "codex" and project is None and os.environ.get("CODEX_HOME"):
        base = Path(os.environ["CODEX_HOME"]).expanduser()
        if not base.is_absolute() or str(base).startswith(("\\\\", "//")):
            raise ValueError("自定义 CODEX_HOME 必须是本机绝对路径")
        target = base/"skills"
    else:
        target = base/LOCATIONS[platform][int(project is None)]/"skills"
    if str(target).startswith(("\\\\", "//")):
        raise ValueError("请选择本机安装目录")
    host = installed_host(target/"campus-apply")
    if (host and host != platform) or (target.parent.name == ".agents" and platform != "codex"):
        raise ValueError("目标属于其他平台或共用目录，请另选独立项目")
    return target


def detect():
    clues = {}
    for name, command in {"qwen": "qwen", "qoder": "qodercn", "trae": "trae",
                          "openclaw": "openclaw", "codex": "codex", "codebuddy": "codebuddy",
                          "workbuddy": "workbuddy", "doubao": "doubao"}.items():
        found = []
        if (shutil.which(command) or name == "qoder" and shutil.which("qoderclicn")
                or name == "codebuddy" and shutil.which("cbc")):
            found.append("同名命令（需核实版本）")
        if name in LOCATIONS:
            try:
                if skills_dir(name).is_dir():
                    found.append("用户技能目录" + ("（可能共用）" if name == "codex" else ""))
            except ValueError:
                found.append("路径配置待检查")
        if found:
            clues[name] = found
    return clues


def installed_host(base):
    """A dedicated directory can disprove a conflicting explicit selection."""
    folder = Path(base).resolve().parent
    if folder.name != "skills":
        return None
    return next((name for name, dirs in LOCATIONS.items()
                 if folder.parent.name.lower() in dirs and name != "codex"), None)
