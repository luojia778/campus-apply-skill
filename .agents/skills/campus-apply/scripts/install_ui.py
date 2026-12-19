"""Local, optional Tk installer. Open with setup_skill.py --gui."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

ACTIONS = {
    "install": "安装或检查已有版本",
    "upgrade": "升级并备份原版",
    "rollback": "回退到备份版本",
    "uninstall": "卸载并保留备份",
    "restore": "恢复已卸载的本版",
}


def demo(source, platform):
    command = [sys.executable, "-I", "-S", "-B", "-X", "utf8", str(source/"scripts/campus.py")]
    if platform:
        command += ["--platform", platform]
    result = subprocess.run([*command, "demo"], capture_output=True, timeout=25, check=True)
    report = json.loads(result.stdout)
    counts = report["summary"]["queue"]
    if not report["dry_run"] or not report["temporary"] or report["summary"]["active_grants"]:
        raise ValueError("示例结果异常，请核对安装包")
    return (f"示例完成 · 已预演 {counts.get('simulated', 0)} 岗，筛除 {counts.get('rejected', 0)} 岗，"
            f"待核实 {counts.get('review', 0)} 岗。未申请。\n"
            "这是本机 Python 演示。请在客户端新会话中另行验证技能识别。")


def show(setup, platform):
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox, ttk
        window = tk.Tk()
    except (ImportError, RuntimeError) as exc:
        raise ValueError("请使用含 Tk 的 Python 3.10+，或在本地终端通过智能体安装") from exc
    except Exception as exc:
        raise ValueError("未能打开本地窗口，请通过智能体安装，或在图形桌面运行") from exc

    names = setup.adapters.PLATFORMS
    hints = setup.adapters.detect()
    window.title(f"Campus Apply  ·  v{setup.VERSION}")
    card = ttk.Frame(window, padding=(24, 18))
    card.grid(sticky="nsew")
    window.columnconfigure(0, weight=1)
    card.columnconfigure(0, weight=1)

    def line(row):
        box = ttk.Frame(card)
        box.grid(row=row, sticky="ew", pady=5)
        return box

    def choose(row, label, choices):
        ttk.Label(row, text=label).pack(side="left")
        field = ttk.Combobox(row, values=list(choices), state="readonly",
                             width=max(len(item) for item in choices) * 2 + 2)
        field.pack(side="left", padx=6)
        field.current(0)
        return field

    def note(row):
        label = ttk.Label(card, wraplength=560, justify="left")
        label.grid(row=row, sticky="w", pady=6)
        return label

    head = line(0)
    ttk.Label(head, text="校招助手  /  本机安装", font=("TkDefaultFont", 14, "bold")).pack(side="left")
    browsers = [c for c in ("chrome", "msedge") if setup._available(c)]
    automation = bool(importlib.util.find_spec("playwright"))
    note(1).configure(text=f"Python {sys.version.split()[0]}  ·  "
                      + ("、".join(browsers) if browsers else "未检测到 Chrome 或 Edge")
                      + ("  ·  已发现 Playwright" if automation else "  ·  当前 Python 未发现 Playwright")
                      + "\n离线体验无需浏览器。网页预演前可对智能体说“检查独立环境，"
                        "如需安装 Playwright 或 Chromium 请先问我”。")
    note(2).configure(text="平台线索（请自行确认）  " +
                      ("、".join(names[k] for k in names if k in hints) or "未识别，请手动选择"))
    first = line(3)
    host = choose(first, "1  选择平台", ["请选择", *names.values()])
    if platform:
        host.current(list(names).index(platform) + 1)
    scope = choose(first, "安装范围", ["指定项目", "当前用户"])
    project = tk.StringVar()
    row = line(4)
    picker = ttk.Entry(row, textvariable=project, state="readonly")
    picker.pack(side="left", fill="x", expand=True)
    location = note(5)
    ops = line(6)
    task = choose(ops, "2  选择操作", ACTIONS.values())
    version = choose(ops, "回退到", tuple(reversed(setup.ORIGINALS.values())))
    note(7).configure(text="只管理技能文件。操作前请停止该技能的任务。回退不会恢复资料库，"
                      "请勿让旧版接管新版资料或申请。")
    status = note(9)

    def current():
        return list(names)[host.current()-1] if host.current() > 0 else None

    def destination():
        if not current():
            raise ValueError("请选择要安装的平台。")
        if not scope.current() and not project.get():
            # Surface native-import instructions even before a project is selected.
            setup.adapters.skills_dir(current(), setup.BASE)
            raise ValueError("请选择一个本地项目文件夹，或切换为当前用户。")
        root = None if scope.current() else Path(project.get())
        return setup._local(setup.adapters.skills_dir(current(), root))

    def refresh(*_):
        browse.configure(state="disabled" if scope.current() else "normal")
        picker.configure(state="disabled" if scope.current() else "readonly")
        version.configure(state="readonly" if task.get() == ACTIONS["rollback"] else "disabled")
        status.configure(text="")
        try:
            location.configure(text="目标  " + str(destination()/"campus-apply"))
            apply.configure(state="normal")
        except (OSError, ValueError) as exc:
            location.configure(text=str(exc) if isinstance(exc, ValueError) else "请选择可访问的本地文件夹")
            apply.configure(state="disabled")

    def select():
        path = filedialog.askdirectory(parent=window, mustexist=True, title="选择本地项目根目录")
        if path:
            project.set(path)
            refresh()

    def commit():
        try:
            folder = destination()
            action = list(ACTIONS)[task.current()]
            label = task.get() + (" " + version.get() if action == "rollback" else "")
            if not messagebox.askokcancel("确认操作", f"{host.get()}  ·  {label}\n{folder/'campus-apply'}"
                                          "\n\n不会安装客户端或配置账号。", parent=window):
                return
            info = setup.manage(folder, action, version.get())
            message = "已有完整安装，未覆盖。" if info.get("current") else label + "完成。"
            if "backup" in info:
                message += "\n备份位置  " + str(folder.parent/info["backup"])
            if action in ("install", "upgrade", "restore"):
                message += "\n在客户端打开所选工作区并新建会话，说“用 Campus Apply 做一次离线演示”。"
            status.configure(text=message)
        except ValueError as exc:
            status.configure(text=str(exc))
        except OSError:
            status.configure(text="操作未完成，请核对路径、权限或占用情况。")

    def try_demo():
        try:
            status.configure(text=demo(setup.BASE, current()))
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            status.configure(text="演示未完成，请检查 Python 版本、临时目录权限及安装包完整性。")

    browse = ttk.Button(row, text="选择项目…", command=select)
    browse.pack(side="right", padx=6)
    actions = line(8)
    apply = ttk.Button(actions, name="apply", text="核对并执行…", command=commit)
    apply.pack(side="right")
    ttk.Button(actions, text="先用示例离线体验", command=try_demo).pack(side="left")
    for item in (host, scope, task):
        item.bind("<<ComboboxSelected>>", refresh)
    refresh()
    window.mainloop()
    return 0
