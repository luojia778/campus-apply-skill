"""Private desktop review. Tk is optional. Never expose editable data to a web page."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

import ledger as store
import onboarding
import resume
import vault

BG, INK, MUTED, ACCENT = "#f1f5f6", "#132f3a", "#405e6c", "#06695e"
_LABELS = {
    "name": "姓名", "phone": "手机号", "email": "邮箱", "degree": "学历", "major": "专业",
    "graduation_year": "毕业年份", "english": "英语水平", "gpa": "绩点及量表",
    "education": "教育经历", "projects": "项目经历", "internships": "实习经历",
    "skills": "技能", "awards": "获奖经历", "certificates": "证书",
    "cities": "城市", "industries": "行业", "roles": "岗位方向", "company_types": "企业性质",
    "locations": "工作地点", "salary": "期望月薪下限（元）", "exclude": "排除词",
    "max_choices": "每家企业最多志愿数", "travel": "接受出差",
    "school": "学校", "company": "单位", "role": "职位或分工",
    "start": "开始时间", "end": "结束时间", "description": "具体内容与成果",
}
_FIELDS = ("name", "phone", "email", "degree", "major", "graduation_year", "english", "gpa")
_LISTS = ("skills", "awards", "certificates")
_PREFS = ("cities", "industries", "roles", "locations", "company_types", "exclude")
_DISPLAY = {
    "show_gpa": ("绩点", {True: "展示", False: "隐藏"}),
    "show_associate": ("专科学历", {True: "展示", False: "隐藏"}),
    "education": ("教育经历", {"all": "全部", "highest": "仅最高学历"}),
}
_PAGES = ("基本资料", "学习与实践", "求职偏好", "隐私与授权")
_SECURITY = {"plain": "本地明文", "dpapi": "当前 Windows 用户加密", "passphrase": "口令加密"}


def _load():
    try:
        import tkinter as tk
        from tkinter import ttk, filedialog, messagebox, simpledialog
        root = tk.Tk()
        root.withdraw()
    except Exception:
        raise ValueError("当前环境没有可用的本地桌面或 Tk，请在本人桌面运行或选择对话建档") from None
    return root, tk, ttk, filedialog, messagebox, simpledialog


def _size(root, width, height):
    width = min(width, root.winfo_screenwidth() - 48)
    height = min(height, root.winfo_screenheight() - 92)
    root.geometry(f"{width}x{height}+{max(0, (root.winfo_screenwidth()-width)//2)}"
                  f"+{max(0, (root.winfo_screenheight()-height)//2-24)}")


def _split(text):
    return [v.strip() for v in re.split(r"[\n、,，;；]+", text) if v.strip()]


def _integer(text, name, fallback=None):
    if not text.strip():
        return fallback
    if not re.fullmatch("[0-9]{1,9}", text.strip()):
        raise ValueError(f"{_LABELS[name]}需要填写整数")
    return int(text)


def _summary(profile):
    lines = [f"{_LABELS[k]}　{profile.get(k) or '未填'}" for k in _FIELDS]
    for key in resume._ROWS:
        for i, entry in enumerate(profile.get(key, []), 1):
            lines.extend(("", f"{_LABELS[key]} {i}"))
            lines.extend(f"{'项目名称' if k == 'name' else _LABELS[k]}　{entry[k]}"
                         for k in resume._ROWS[key] if entry.get(k))
    lines += [""] + [f"{_LABELS[k]}　{'、'.join(profile.get(k, [])) or '未填'}" for k in _LISTS]
    prefs = profile.get("preferences", {})
    lines += ["", "求职偏好"] + [f"{_LABELS[k]}　{'、'.join(prefs.get(k, [])) or '未指定'}"
                              for k in _PREFS]
    travel = {True: "接受", False: "不接受", None: "未指定"}[prefs.get("travel")]
    lines += [f"出差　{travel}", f"志愿上限　{prefs.get('max_choices', 1)}",
              f"月薪下限　{prefs.get('salary') if prefs.get('salary') is not None else '未指定'}"]
    display = resume.display_settings(profile)
    lines += ["", "简历展示（本机仍保存上述完整资料）"]
    lines += [f"{label}　{options[display[k]]}" for k, (label, options) in _DISPLAY.items()]
    return "\n".join(lines)


def preview_text(data):
    """Plain local text for the person granting permission, never returned to Codex."""
    job, plan, form = data["job"], data["plan"], data["form"]
    lines = [f"{job['company']}   /   {job['title']}   /   {job['city']}",
             "岗位编号　" + job.get("job_code", "未核实"), f"资料版本　{data['revision']}",
             "岗位原文　" + job["url"], "页面　" + form.get("url", job["url"]),
             "写入地址　" + form.get("action", "未配置，无法提交"),
             "登录账号　" + (plan.get("account") or plan.get("phone") or "未确认"),
             f"志愿上限　{plan.get('max_choices', '未指定')}",
             "预演摘要　" + store.digest(data), "", "准备填写"]
    for field, value in plan.get("values", {}).items():
        spec = form["fields"][field]
        source = spec.get("source", field)
        lines.append(f"{field}　({source})\n{value}")
        if spec.get("codes", {}).get(value, value) != value:
            lines.append("官网选项编码　" + spec["codes"][value])
    for label, doc in plan.get("files", {}).items():
        lines += ["", "附件　" + doc["name"], "本地文件　" + form["files"][label]["path"],
                  "SHA-256　" + doc["sha256"]]
    if plan.get("missing"):
        lines.append("待核对　" + "、".join(plan["missing"]))
    lines.extend(("", "请核对招聘仍开放、全部硬性条件与原公告",
                  str(job.get("requirements", "尚未确认")), "截止日　" + job.get("deadline", "未披露"),
                  job["jd"], "", "浏览器中的页面脚本可能在输入时读取资料。"))
    return "\n".join(lines)


class Desktop:
    def __init__(self):
        self.root, self.tk, self.ttk, self.files, self.box, self.dialog = _load()
        self.root.title("Campus Apply · AI 校招自动投递助手")
        self.root.configure(bg=BG)
        self.font = ("Microsoft YaHei UI" if os.name == "nt" else
                     "PingFang SC" if sys.platform == "darwin" else "sans-serif")
        style = self.ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", font=(self.font, 10), foreground=INK)
        style.configure("TButton", background="#e2ecee", borderwidth=0, padding=(14, 8))
        style.configure("Primary.TButton", foreground="white", background=ACCENT)
        style.map("Primary.TButton", background=[("active", "#005348")])
        style.configure("TEntry", padding=7, fieldbackground="white", bordercolor="#c5d3d7")
        self.root.option_add("*Font", (self.font, 10))

    def ask(self, prompt):
        return self.dialog.askstring("资料库保护", prompt, show="*", parent=self.root)

    def button(self, parent, title, action, main=False):
        return self.ttk.Button(parent, text=title, command=action,
                               style="Primary.TButton" if main else "TButton")

    def label(self, parent, text, size=10, bold=False, color=INK):
        return self.tk.Label(parent, text=text, font=(self.font, size, "bold" if bold else "normal"),
                             fg=color, bg=parent.cget("bg"), anchor="w", justify="left")

    def review(self, title, subtitle, content, accept=None):
        """Fail closed on window close. No Enter binding for any write action."""
        win = self.tk.Toplevel(self.root)
        win.title("Campus Apply · 本人核对")
        win.configure(bg=BG, padx=22, pady=20)
        _size(win, 740, 680)
        self.label(win, title, 17, True).pack(fill="x")
        hint = self.label(win, subtitle, 10, color=MUTED)
        hint.configure(wraplength=615)
        hint.pack(fill="x", pady=(6, 12))
        frame = self.tk.Frame(win, bg="white")
        frame.pack(fill="both", expand=True)
        area = self.tk.Text(frame, font=(self.font, 10), wrap="word", borderwidth=0, padx=16,
                            pady=12, fg=INK, spacing3=5, height=6, width=20, exportselection=False)
        bar = self.ttk.Scrollbar(frame, command=area.yview)
        area.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        area.pack(fill="both", expand=True)
        area.insert("1.0", content)
        area.configure(state="disabled")
        approved = False

        def yes():
            nonlocal approved
            approved = True
            win.destroy()

        footer = self.tk.Frame(win, bg=BG)
        footer.pack(fill="x", pady=(14, 0))
        if accept:
            self.button(footer, accept, yes, True).pack(side="right")
        self.button(footer, "取消" if accept else "关闭", win.destroy).pack(side="left")
        win.protocol("WM_DELETE_WINDOW", win.destroy)
        win.grab_set()
        win.lift()
        self.root.wait_window(win)
        return approved

    def approve(self, data, minutes, action):
        center = action == "center"
        return self.review("授权保存个人中心" if center else "授权申请一个岗位",
                           f"有效期 {minutes} 分钟。仅限下列网站、账号、字段和附件。"
                           + ("保存可能覆盖旧资料，不会投递岗位。" if center else
                              "请先核对个人中心、过往申请、志愿数与条款。发送前仍需本人终审。"),
                           preview_text(data), "仅授权保存一次" if center else "仅授权投递一次")

    def confirm(self, data, action):
        center = action == "center"
        job = data["job"]
        host = urlsplit(data["form"]["action"]).hostname
        return self.review("最后确认 · " + host,
                           f"请对照浏览器中的实际页面核对 {job['company']} 的账号、字段和附件。"
                           + ("确认后将写入个人中心。" if center else "确认后将正式提交此申请。"),
                           preview_text(data), "保存到个人中心" if center else "正式提交申请")


@contextmanager
def session():
    ui = Desktop()
    try:
        yield ui
    finally:
        ui.root.destroy()


class Editor:
    """Four local pages sharing one unsaved copy. Never log widget values."""
    def __init__(self, ui, db, root, resume_path=None):
        self.ui, self.db, self.home = ui, db, root
        self.tk, self.ttk, self.window = ui.tk, ui.ttk, ui.root
        self.data, self.base, self.key = onboarding.editable(db)
        if resume_path:
            self.data = onboarding.replace_resume(self.data, resume_path)
        self.index, self.controls, self.rows = 0, {}, {}
        self.result = {"confirmed": False, "revision": self.base}
        _size(self.window, 900, 640)
        self.window.minsize(580, 370)
        self.window.protocol("WM_DELETE_WINDOW", self.window.quit)
        side = self.tk.Frame(self.window, bg="#103946", padx=16, pady=23)
        side.pack(side="left", fill="y")
        ui.label(side, "Campus Apply", 15, True, "white").pack(fill="x")
        ui.label(side, "校招助手   /   本机资料", 9, color="#b2d9d4").pack(fill="x", pady=(6, 28))
        self.nav = []
        for i, title in enumerate(_PAGES):
            nav = self.tk.Button(side, text=f"  {i+1:02}    {title}", font=(ui.font, 10),
                                 anchor="w", relief="flat", bd=0, pady=10, cursor="hand2",
                                 activebackground=ACCENT, activeforeground="white",
                                 command=lambda n=i: self.show(n))
            nav.pack(fill="x", pady=3)
            self.nav.append(nav)
        self.security = ui.label(side, "", 10, color="#b2d9d4")
        self.security.pack(side="bottom", fill="x")
        ui.label(side, "保存位置", 9, color="white").pack(side="bottom", fill="x")
        main = self.tk.Frame(self.window, bg=BG, padx=22, pady=18)
        main.pack(side="left", fill="both", expand=True)
        top = self.tk.Frame(main, bg=BG)
        top.pack(fill="x")
        self.title = ui.label(top, "", 17, True)
        self.title.pack(side="left")
        ui.button(top, "导入简历", self.import_file).pack(side="right")
        self.hint = ui.label(main, "", 10, color=MUTED)
        self.hint.configure(wraplength=535)
        self.hint.pack(fill="x", pady=(6, 13))
        footer = self.tk.Frame(main, bg=BG)
        footer.pack(fill="x", side="bottom", pady=(14, 0))
        ui.button(footer, "关闭", self.window.quit).pack(side="left")
        ui.button(footer, "核对并保存", self.commit, True).pack(side="right")
        self.next = ui.button(footer, "下一步", lambda: self.show((self.index + 1) % 4))
        self.next.pack(side="right", padx=10)
        self.page = self.tk.Canvas(main, bg="white", highlightthickness=0, width=200, height=150)
        bar = self.ttk.Scrollbar(main, command=self.page.yview)
        self.page.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.page.pack(fill="both", expand=True)
        self.form = self.tk.Frame(self.page, bg="white", padx=18, pady=14)
        self.inner = self.page.create_window((0, 0), window=self.form, anchor="nw")
        self.page.bind("<Configure>", lambda e: self.page.itemconfigure(self.inner, width=e.width))
        self.form.bind("<Configure>", lambda e: self.page.configure(scrollregion=self.page.bbox("all")))
        self.window.bind("<MouseWheel>", lambda e: self.scroll(-1 if e.delta > 0 else 1))
        self.window.bind("<Button-4>", lambda _: self.scroll(-1))
        self.window.bind("<Button-5>", lambda _: self.scroll(1))
        self.show(0, sync=False)

    def scroll(self, direction):
        if self.form.winfo_height() > self.page.winfo_height():
            self.page.yview_scroll(direction * 2, "units")

    def entry(self, parent, key, value, *, group=None):
        line = self.tk.Frame(parent, bg="white")
        line.pack(fill="x", pady=4)
        if group == "display":
            title = _DISPLAY[key][0]
        else:
            title = "项目名称" if key == "name" and group else _LABELS[key]
        label = self.ui.label(line, title, 10, color=MUTED)
        label.configure(width=18)
        label.pack(side="left", anchor="n", pady=5)
        if key in ("description", *_LISTS):
            item = self.tk.Text(line, height=3, width=15, padx=7, pady=5, relief="solid",
                                bd=1, font=(self.ui.font, 10), wrap="word", fg=INK, exportselection=False)
            item.insert("1.0", value or "")
        elif group == "display":
            choices = _DISPLAY[key][1]
            item = self.ttk.Combobox(line, state="readonly", values=list(choices.values()))
            item.set(choices[value])
        elif key == "travel":
            item = self.ttk.Combobox(line, state="readonly", values=["未指定", "接受", "不接受"])
            item.set({None: "未指定", True: "接受", False: "不接受"}[value])
        else:
            item = self.ttk.Entry(line, width=16, exportselection=False)
            item.insert(0, "" if value is None else str(value))
        item.pack(side="left", fill="x", expand=True)
        return item

    def _read(self, widget):
        if isinstance(widget, self.tk.Text):
            return widget.get("1.0", "end-1c").strip()
        return widget.get().strip()

    def capture(self):
        fields = {k: self._read(w) for k, w in self.controls.items()}
        if self.index == 0:
            fields["graduation_year"] = _integer(fields["graduation_year"], "graduation_year")
            self.data.update(fields)
        elif self.index == 1:
            for group, widgets in self.rows.items():
                values = [{k: self._read(w) for k, w in row.items() if self._read(w)} for row in widgets]
                self.data[group] = [item for item in values if item]
            self.data["skills"] = _split(fields["skills"])
            for key in ("awards", "certificates"):
                self.data[key] = [s.strip() for s in fields[key].splitlines() if s.strip()]
        elif self.index == 2:
            prefs = {k: _split(fields[k]) for k in _PREFS}
            prefs.update(salary=_integer(fields["salary"], "salary"),
                         max_choices=_integer(fields["max_choices"], "max_choices", 1),
                         travel={"未指定": None, "接受": True, "不接受": False}[fields["travel"]])
            self.data["preferences"] = prefs
            self.data["display"] = {
                key: {label: value for value, label in choices.items()}[fields[key]]
                for key, (_, choices) in _DISPLAY.items()
            }

    def add_row(self, group, row):
        block = self.tk.Frame(self.groups[group], bg="white")
        block.pack(fill="x", pady=6)
        self.ttk.Separator(block).pack(fill="x", pady=5)
        fields = {k: self.entry(block, k, row.get(k, ""), group=group) for k in resume._ROWS[group]}
        self.rows[group].append(fields)

        def remove():
            self.rows[group].remove(fields)
            block.destroy()
        self.ui.button(block, "移除此段", remove).pack(anchor="e", pady=5)

    def _privacy(self):
        import workflow
        self.ui.label(self.form, "本机资料保护", 12, True).pack(anchor="w")
        info = self.ui.label(self.form, "保护简历、草稿、预演和回执。原始文件、浏览器登录状态、岗位及状态记录仍需妥善保管。", color=MUTED)
        info.configure(wraplength=430)
        info.pack(fill="x", pady=8)
        if vault.mode(self.db) == "plain":
            if os.name == "nt":
                self.ui.button(self.form, "使用当前 Windows 用户加密", lambda: self.secure("dpapi")).pack(anchor="w", pady=4)
            self.ui.button(self.form, "设置跨平台口令", lambda: self.secure("passphrase")).pack(anchor="w", pady=4)
        self.ttk.Separator(self.form).pack(fill="x", pady=16)
        self.ui.label(self.form, "未过期的授权", 12, True).pack(anchor="w")
        from datetime import datetime
        items = workflow.permissions(self.db)
        if not items:
            self.ui.label(self.form, "没有待执行的授权。", color=MUTED).pack(anchor="w", pady=6)
        for item in items:
            expires = datetime.fromtimestamp(item["expires"]).strftime("%H:%M")
            kind = "保存个人中心" if item["scope"] == "center" else "正式投递"
            text = f"岗位 {item['job_id']} · {kind} · {expires} 到期"
            self.ui.label(self.form, text).pack(anchor="w")
            self.ui.button(self.form, "撤销此项", lambda j=item["job_id"]: self.revoke(j)).pack(anchor="w", pady=4)
        if items:
            self.ui.button(self.form, "撤销全部授权", lambda: self.revoke(None)).pack(anchor="w", pady=8)

    def revoke(self, jid):
        import workflow
        workflow.revoke(self.db, jid)
        self.show(3)

    def secure(self, method):
        note = ("只有原 Windows 用户通常可在此设备打开。" if method == "dpapi"
                else "请设置至少 12 字符的口令，遗失无法找回。")
        if not self.ui.box.askokcancel("启用本地加密", note + "\n此操作会迁移旧库并撤销全部授权。"
                                       "\n原始文件不随之加密。确定启用？", parent=self.window):
            return
        try:
            with store.lock(self.home):
                self.key = onboarding.protect(self.db, method, self.base, self.key)
            self.show(3)
        except (ValueError, RuntimeError) as exc:
            self.ui.box.showerror("请核对资料保护状态", str(exc), parent=self.window)

    def show(self, index, sync=True):
        if sync:
            try:
                self.capture()
            except ValueError as exc:
                self.ui.box.showerror("请核对", str(exc), parent=self.window)
                return
        for child in self.form.winfo_children():
            child.destroy()
        for i, nav in enumerate(self.nav):
            nav.configure(bg=ACCENT if index == i else "#103946", fg="white" if index == i else "#b2d9d4")
        self.index = index
        self.security.configure(text="本机 · " + _SECURITY[vault.mode(self.db)])
        self.title.configure(text=_PAGES[index])
        self.next.configure(text="返回资料" if index == 3 else "下一步")
        self.hint.configure(text=(
            "导入本人简历或直接填写。核对解析结果，不确定的内容可留空。",
            "按实际情况添加多段经历。奖项和证书每行一项，技能可用顿号分隔。",
            "多选用顿号分隔，留空表示不限制。请按官网规则核对志愿上限。",
            "保护方式与投递授权分开管理。撤销无法收回已发送的请求。",
        )[index])
        self.controls = {}
        if index == 0:
            for name in _FIELDS:
                self.controls[name] = self.entry(self.form, name, self.data.get(name))
        elif index == 1:
            self.groups, self.rows = {}, {}
            for group in resume._ROWS:
                line = self.tk.Frame(self.form, bg="white")
                line.pack(fill="x", pady=8)
                self.ui.label(line, _LABELS[group], 12, True).pack(side="left")
                self.ui.button(line, "添加一段", lambda g=group: self.add_row(g, {})).pack(side="right")
                self.groups[group] = self.tk.Frame(self.form, bg="white")
                self.groups[group].pack(fill="x")
                self.rows[group] = []
                for entry in self.data.get(group, []):
                    self.add_row(group, entry)
            for name in _LISTS:
                self.controls[name] = self.entry(self.form, name, "\n".join(self.data.get(name, [])))
        elif index == 2:
            for name in (*_PREFS, "salary", "max_choices", "travel"):
                value = self.data.get("preferences", {}).get(name)
                if name in _PREFS:
                    value = "、".join(value or [])
                self.controls[name] = self.entry(self.form, name, value)
            self.ttk.Separator(self.form).pack(fill="x", pady=12)
            self.ui.label(self.form, "简历展示", 12, True).pack(anchor="w")
            note = self.ui.label(self.form, "隐藏内容仍保留在资料库，附件不会被修改。官网要求完整经历时请人工核对。", color=MUTED)
            note.configure(wraplength=430)
            note.pack(fill="x", pady=6)
            for key, value in resume.display_settings(self.data).items():
                self.controls[key] = self.entry(self.form, key, value, group="display")
        else:
            self._privacy()
        self.page.yview_moveto(0)

    def import_file(self):
        path = self.ui.files.askopenfilename(parent=self.window, title="导入本地简历",
                                            filetypes=[("简历", "*.pdf *.docx *.txt *.md")])
        if not path:
            return
        try:
            self.capture()
            updated = onboarding.replace_resume(self.data, Path(path))
            if self.ui.box.askokcancel("核对简历", "用解析结果替换当前窗口的个人资料和经历？"
                                        "\n求职与展示偏好会保留。保存前不会改写确认版本。", parent=self.window):
                self.data = updated
                self.show(0, sync=False)
        except (OSError, ValueError) as exc:
            self.ui.box.showerror("导入未完成", str(exc), parent=self.window)

    def commit(self):
        try:
            self.capture()
            issues = resume.validate(self.data)
            if issues:
                raise ValueError("\n".join(issues))
            security = vault.mode(self.db)
            if security == "plain" and not self.ui.box.askyesno(
                    "当前资料未加密", "确认按本地明文保存？选择“否”可先设置加密。",
                    parent=self.window, default="no"):
                self.show(3)
                return
            if not self.ui.review("核对完整资料", "将保存为新版本并撤销所有旧授权。此操作不会投递。",
                                  _summary(self.data), "确认保存资料"):
                return
            result = onboarding.save(self.db, self.data, self.base, self.key, allow_plain=security == "plain")
            self.key = result["draft_id"]
            self.result = dict(onboarding.accept(self.db, self.key), confirmed=True)
            self.window.quit()
        except ValueError as exc:
            self.ui.box.showerror("资料尚未保存", str(exc), parent=self.window)

    def run(self):
        self.window.deiconify()
        self.window.lift()
        self.window.mainloop()
        return self.result
