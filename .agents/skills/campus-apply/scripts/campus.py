"""Campus Apply CLI. All network reads and website writes are explicit."""
import argparse
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile

# Isolated mode omits the script directory. Import only from the installed
# module directory, never from the caller's current working directory.
if __name__ == "__main__" and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import assistant040
import platforms040
import session040
import desktop
import discovery
import jobs
import ledger as store
import onboarding
import resume
import runner
import sourcing
import vault
import webforms
import workflow as flow

CHANNELS = ("chromium", "msedge", "chrome")
TODO = {"review", "verify_only", "hold", "hold_live", "center_verify_only"}


def search_flags(cmd, *, indexed=False):
    for field in ("keyword", "city", "degree", "major"):
        cmd.add_argument("--" + field, default="")
    cmd.add_argument("--graduation-year", type=int)
    if not indexed:
        cmd.add_argument("--published-since", default="")
        cmd.add_argument("--company-type", default="")
        cmd.add_argument("--pages", type=int, default=1)
        cmd.add_argument("--details", type=int, default=3)
        cmd.add_argument("--reset", action="store_true")
        cmd.add_argument("--remote-filters", action="store_true")
        cmd.add_argument("--online", action="store_true")
        cmd.add_argument("--saved", action="append", type=Path)
        cmd.add_argument("--channel", choices=CHANNELS, default="chrome")


class Single(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error("不可重复指定 " + option_string)
        setattr(namespace, self.dest, values)


def parser():
    p = argparse.ArgumentParser(description="Campus Apply · 本地校招助手，默认离线预演",
                                allow_abbrev=False)
    p.add_argument("--platform", dest="agent_platform", choices=platforms040.PLATFORMS, action=Single)
    p.add_argument("--environment", choices=("local", "cloud", "unknown"), action=Single)
    p.add_argument("--home", action=Single, help="私有数据目录，默认 ~/.campus-apply")
    p.add_argument("--version", action="version", version=store.VERSION)
    commands = p.add_subparsers(dest="cmd", required=True)

    def add(name, hint, *, gui=False):
        cmd = commands.add_parser(name, help=hint, allow_abbrev=False)
        if gui:
            cmd.add_argument("--gui", action="store_true", help="由本人在桌面窗口解锁或复核")
        return cmd

    add("maintain", "由主端升级已有资料库并清理无效授权，先备份")
    add("ask", "用简短中文体验离线示例或查询进度").add_argument("text")
    for name in ("share", "unshare"):
        add(name, "本人在本地允许或撤销另一平台协作").add_argument("target", choices=platforms040.PLATFORMS)
    add("doctor", "检查 Python、依赖和浏览器").add_argument(
        "--check-browser", choices=CHANNELS, help="可选，在临时浏览器中打开离线空页面")
    demo_cmd = add("demo", "完全离线的三岗演示")
    demo_cmd.add_argument("--export", type=Path)
    demo_cmd.add_argument("--html", type=Path)
    add("guide", "打开本地资料、偏好和授权管理向导").add_argument("--resume", type=Path)
    add("protect-data", "启用资料库加密", gui=True).add_argument(
        "--mode", required=True, choices=("dpapi", "passphrase"))
    add("init", "生成资料模板", gui=True).add_argument("--sample", action="store_true")
    for name, hint in (("parse", "解析本人简历到草稿"), ("confirm", "将核对过的完整文件存为新版本")):
        item = add(name, hint, gui=True)
        item.add_argument("file", type=Path)
        item.add_argument("--allow-plain", action="store_true", help="本人确认接受明文保存")
    stage = add("stage", "从简历或一轮对话修订草稿", gui=True)
    stage.add_argument("--stdin", action="store_true")
    stage.add_argument("--resume", type=Path)
    stage.add_argument("--replace", action="store_true")
    stage.add_argument("--allow-plain", action="store_true")
    for name in ("accept-profile", "discard-profile"):
        add(name, "确认资料" if name.startswith("accept") else "丢弃未确认的草稿", gui=True).add_argument("hash")
    add("review-profile", "检查未确认草稿", gui=True).add_argument("--private", action="store_true")
    profile = add("profile", "查看已确认的版本和字段", gui=True)
    profile.add_argument("--out", type=Path)
    profile.add_argument("--private", action="store_true")

    add("import-jobs", "导入岗位数组或从标准输入导入").add_argument("file", type=Path)
    for name in ("index-query", "leads", "discover"):
        cmd = add(name, {"index-query": "生成公开索引检索词", "leads": "录入公开索引线索",
                         "discover": "按专业检索公开站点或本人提供的结果"}[name])
        cmd.add_argument("platform")
        search_flags(cmd, indexed=name != "discover")
    feed = add("search", "从公开源或本地分页清单续查")
    feed.add_argument("file", type=Path)
    feed.add_argument("--pages", type=int, default=1)
    feed.add_argument("--online", action="store_true")
    board = add("greenhouse", "匿名只读公开招聘板，关键词和城市留在本地")
    board.add_argument("board")
    board.add_argument("--online", action="store_true", required=True)
    board.add_argument("--keyword", default="")
    board.add_argument("--city", default="")
    add("jobs", "查看已导入岗位").add_argument("id", type=int, nargs="?")
    official = add("official", "只读核对企业职位公告", gui=True)
    official.add_argument("id", type=int)
    official.add_argument("--url", required=True)
    official.add_argument("--online", action="store_true")
    official.add_argument("--text", type=Path)
    official.add_argument("--save-notice", type=Path, help="本人同意后将公开公告原文保存到本机新文件")
    official.add_argument("--facts-stdin", action="store_true", help="从标准输入补充已知的岗位标识")
    official.add_argument("--channel", choices=CHANNELS, default="chromium")
    link = add("review-job", "绑定核实后的官网信息")
    link.add_argument("id", type=int)
    link.add_argument("hash")
    link.add_argument("--notice", type=Path, help="复用本岗核对时保存的原文，不重复录入 JD")
    link.add_argument("--reviewed", required=True, action="store_true")
    add("screen", "按已确认事实初筛", gui=True).add_argument("id", type=int, nargs="?")
    add("grants", "查看授权范围和到期时间")
    brief = add("brief", "接续上次进度，优先显示待核验事项，不执行申请")
    brief.add_argument("--limit", type=int, default=5)
    brief.add_argument("--offset", type=int, default=0)
    add("revoke", "立即撤销单岗或全部待执行授权").add_argument("id", type=int, nargs="?")
    add("protect", "登记已从其他渠道投递的岗位").add_argument("id", type=int)
    for name, hint in (
        ("preview", "仅在本地预演"), ("inspect", "本人登录后识别官网控件并生成预演"),
        ("authorize", "授权一次提交或保存"), ("submit", "提交一条已授权岗位申请"),
        ("save-center", "保存已单独授权的个人中心简历"), ("verify", "仅回读官网记录"),
        ("login", "打开本人手动登录窗口"), ("show", "查看指定岗位的上一次预演"),
    ):
        cmd = add(name, hint, gui=True)
        cmd.add_argument("id", type=int)
        if name in ("preview", "inspect", "show"):
            cmd.add_argument("--private", action="store_true")
        if name in ("preview", "inspect"):
            cmd.add_argument("--limit", type=int, default=500)
        if name == "preview":
            cmd.add_argument("--form", type=Path)
        if name in ("verify", "login", "inspect"):
            cmd.add_argument("--online", action="store_true", required=True)
        if name in ("login", "inspect"):
            cmd.add_argument("--channel", choices=CHANNELS, default="chromium")
        if name == "login":
            cmd.add_argument("--login-url")
            cmd.add_argument("--login-action")
        if name in ("verify", "authorize", "inspect"):
            cmd.add_argument("--center", action="store_true")
        if name == "inspect":
            cmd.add_argument("--url")
            cmd.add_argument("--history-url")
            cmd.add_argument("--action")
            cmd.add_argument("--read-url", action="append", default=[])
            cmd.add_argument("--attachment", type=Path)
        if name == "authorize":
            cmd.add_argument("hash")
            cmd.add_argument("--minutes", type=int, default=15)
        if name in ("submit", "save-center"):
            cmd.add_argument("--live", action="store_true", required=True)
    add("run", "逐岗执行本地预演，实投必须另行指定", gui=True).add_argument("--live", action="store_true")
    watch = add("watch", "在前台持续处理增量", gui=True)
    watch.add_argument("--interval", type=int, default=30, help="本地最短轮询秒数")
    watch.add_argument("--every", type=int, default=1800, help="联网复查最短秒数")
    watch.add_argument("--cycles", type=int, default=0)
    watch.add_argument("--feed", action="append", type=Path, default=[])
    watch.add_argument("--platform")
    watch.add_argument("--check-receipts", action="store_true")
    watch.add_argument("--live", action="store_true")
    watch.add_argument("--retry-paused", action="store_true")
    search_flags(watch)
    add("stop", "请求安全停止前台进程并撤销未消费授权")
    for name, hint in (("status", "状态与心跳"), ("todos", "人工待办"), ("events", "操作时间线")):
        add(name, hint)
    add("history", "投递历史", gui=True).add_argument("--private", action="store_true")
    export = add("export", "导出记录摘要", gui=True)
    export.add_argument("file", type=Path)
    export.add_argument("--private", action="store_true")
    return p


def doctor(check_browser=None, agent="codex"):
    import setup_skill
    files = ["profile.json", "form.json", "blank.json", "jobs.json"]
    for asset in files:
        store.read(store.ASSETS/asset)
    return {"version": store.VERSION, "python": sys.version.split()[0],
            "python_supported": sys.version_info >= (3, 10), "sqlite": sqlite3.sqlite_version,
            "assets": len(files), "offline": True, "optional_modules": {
                name: bool(importlib.util.find_spec(name)) for name in
                ("pypdf", "playwright", "cryptography", "tkinter")},
            **setup_skill.environment(check_browser, agent=agent)}


def demo(output=None, html_path=None):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        with contextlib.closing(store.connect(root)) as db:
            draft = onboarding.stage(db, store.read(store.ASSETS/"profile.json"), allow_plain=True)
            onboarding.accept(db, draft["draft_id"])
            examples = store.read(store.ASSETS/"jobs.json")
            with db:
                jobs.ingest(db, examples)
                repeat = jobs.ingest(db, examples)
        with contextlib.closing(store.connect(root)) as db:
            with store.worker(root, db):
                results = flow.run(db, root)
            example = next((store.draft(db, item["preview"])["plan"] for item in results
                            if item["state"] == "simulated"), None)
            rows = store.history(db)
            result = {"dry_run": True, "temporary": True, "duplicates": repeat["duplicates"], "queue": rows, "example": example,
                      "todos": [r for r in rows if r["state"] in ("review", "hold")],
                      "export": store.write_new(output, rows) if output else None,
                      "summary": store.status(db)}
            if html_path:
                import demo_report
                result["html"] = demo_report.write(html_path, result)
            return result


def _feed(path, pages, online):
    source = store.read(path)
    flow.check(isinstance(source, dict) and ("url" not in source or online),
               "请核对公开来源，并用 --online 明确允许联网")
    return {"feed": source, "pages": pages}


def _discovery(a):
    platform = discovery._platform(a.platform)
    if not a.saved and platform == discovery.OFFER:
        flow.check(a.online, "Offer派在线检索需明确启用 --online")
    if a.remote_filters:
        flow.check(a.online and platform == discovery.OFFER and not a.saved,
                   "站内筛选仅用于本人选择的在线 Offer派 检索")
    return dict(platform=platform, keyword=a.keyword, city=a.city, degree=a.degree, major=a.major,
                graduation_year=a.graduation_year, published_since=a.published_since,
                company_type=a.company_type, pages=a.pages, details=a.details,
                reset=a.reset, remote_filters=a.remote_filters, channel=a.channel,
                saved_pages=[str(store.local(item)) for item in a.saved] if a.saved else None)


def _display(db, result, a, ui):
    if result.get("preview"):
        snap = store.draft(db, result["preview"])
        if ui:
            ui.review("本地核对", "这一步不会授权保存或提交。", desktop.preview_text(snap))
        elif a.private:
            result["snapshot"] = snap
        result.update(fields=list(snap["plan"].get("values", {})), files=list(snap["plan"].get("files", {})),
                      screening=snap["screening"])
    return result


def _profile(a, db, root, ui):
    if a.cmd == "guide":
        return desktop.Editor(ui, db, root, a.resume).run()
    if a.cmd == "protect-data":
        question = "将既有资料加密并撤销授权。遗失原系统账号或口令无法恢复。外部文件仍需本人保护。"
        if ui:
            flow.check(ui.box.askokcancel("启用本地数据保护", question, parent=ui.root), "已取消")
        else:
            flow.interactive(question + " 输入 PROTECT 确认 > ", "PROTECT")
        with store.lock(root):
            return vault.enable(db, a.mode, confirmed=True)
    if a.cmd == "stage":
        return onboarding.stage(db, onboarding.input_json() if a.stdin else None, a.resume,
                                replace=a.replace, allow_plain=a.allow_plain)
    if a.cmd == "review-profile":
        data, base, key = onboarding.editable(db)
        flow.check(key, "尚未创建草稿")
        if ui:
            ui.review("待确认的求职资料", "请核对解析结果。", desktop._summary(data))
        return onboarding.describe(data, base, key, private=a.private and not ui)
    if a.cmd == "accept-profile":
        return onboarding.accept(db, a.hash)
    if a.cmd == "discard-profile":
        return onboarding.discard(db, a.hash)
    if a.cmd == "init":
        data = store.read(store.ASSETS/("profile.json" if a.sample else "blank.json"))
        return {"draft": store.write_new(root/"draft.json", data, db), "confirmed": False}
    if a.cmd == "parse":
        flow.check(vault.mode(db) != "plain" or a.allow_plain,
                   "请先启用资料保护，或本人明确接受明文保存后使用 --allow-plain")
        data = resume.parse(store.local(a.file))
        return {"draft": store.write_new(root/("import-" + store.digest(data)[:12] + ".json"), data, db),
                "confirmed": False, "issues": resume.validate(data)}
    if a.cmd == "confirm":
        data = store.read(a.file, db)
        flow.check(vault.mode(db) != "plain" or a.allow_plain or data == store.read(store.ASSETS/"profile.json"),
                   "请先启用资料保护，或本人明确接受明文保存后使用 --allow-plain")
        return store.confirm(db, data)
    revision, data = store.current(db)
    if a.out:
        return {"revision": revision, "draft": store.write_new(a.out, data, db)}
    if ui:
        ui.review("已确认资料", f"当前为第 {revision} 版", desktop._summary(data))
    elif a.private:
        return {"revision": revision, "profile": data}
    return {"revision": revision, "fields": [k for k, v in data.items() if v]}


def dispatch(a, root, db, ui=None):
    session040.dispatch_access(db, a, root)
    if a.cmd == "maintain":
        session040.require_owner(db)
        return {"version": store.VERSION, "维护": "已检查资料库结构并清理无效授权，保留历史记录。"}
    if a.cmd in ("share", "unshare"):
        return session040.change_share(db, a.target, a.cmd == "unshare", ui)
    if a.cmd == "ask":
        session040.check_access(db, assistant040.intent(a.text))
        return assistant040.answer(a.text, db)
    if a.cmd in {"guide", "protect-data", "stage", "review-profile", "accept-profile",
                 "discard-profile", "init", "parse", "confirm", "profile"}:
        return _profile(a, db, root, ui)
    if a.cmd == "import-jobs":
        rows = onboarding.input_json() if str(a.file) == "-" else store.read(a.file)
        with db:
            db.execute("BEGIN IMMEDIATE")
            session040.check_access(db, a.cmd)
            result = jobs.ingest(db, rows)
            for jid in result["ids"]:
                store.event(db, jid, "imported")
            return result
    if a.cmd == "search":
        with store.lock(root, "source"):
            return runner.call_source(db, _feed(a.file, a.pages, a.online))
    if a.cmd == "greenhouse":
        with store.lock(root, "source"):
            return discovery.greenhouse(db, a.board, keyword=a.keyword, city=a.city)
    if a.cmd == "index-query":
        return sourcing.index_query(db, a.platform, keyword=a.keyword, city=a.city, degree=a.degree,
                                    major=a.major, graduation_year=a.graduation_year)
    if a.cmd == "leads":
        return sourcing.leads(db, a.platform, onboarding.input_json(), filters={
            k: getattr(a, k) for k in ("keyword", "city", "major", "degree", "graduation_year")})
    if a.cmd == "discover":
        with store.lock(root, "source"):
            return runner.call_source(db, _discovery(a))
    if a.cmd == "official":
        return sourcing.examine(db, a.id, a.url, online=a.online, path=a.text, channel=a.channel,
                                facts=onboarding.input_json() if a.facts_stdin else None,
                                review=ui.review if ui else None, save_notice=a.save_notice)
    if a.cmd == "review-job":
        fields = sourcing.review_details(db, a.id, a.hash, onboarding.input_json(), a.notice)
        return sourcing.resolve(db, a.id, a.hash, fields)
    if a.cmd == "brief":
        return flow.brief(db, a.limit, a.offset)
    if a.cmd == "jobs":
        return jobs.get(db, a.id) if a.id is not None else jobs.all_jobs(db)
    if a.cmd == "screen":
        profile = store.current(db)[1]
        subset = jobs.all_jobs(db) if a.id is None else [jobs.get(db, a.id)]
        return [dict(job_id=j["id"], title=j["title"], **jobs.screen(profile, j)) for j in subset]
    if a.cmd == "status":
        return {**store.status(db), "paused_checks": db.execute(
            "SELECT count(*) FROM source_runs WHERE paused=1").fetchone()[0]}
    if a.cmd == "events":
        return [dict(r) for r in db.execute("SELECT * FROM events LEFT JOIN event_agent USING(seq) ORDER BY seq")]
    if a.cmd == "todos":
        return [r for r in store.history(db) if r["state"] in TODO]
    if a.cmd in ("history", "export"):
        rows = store.history(db, a.private)
        if a.cmd == "export":
            return {"export": store.write_new(a.file, rows, db if a.private else None), "rows": len(rows)}
        if ui and a.private:
            ui.review("个人投递记录", "仅在本机私密环境查看。", json.dumps(rows, ensure_ascii=False, indent=2))
            return store.history(db)
        return rows
    if a.cmd == "stop":
        return store.request_stop(db)
    if a.cmd == "grants":
        return store.grant_view(db)
    if a.cmd == "revoke":
        return flow.revoke(db, a.id)
    if a.cmd == "protect":
        return flow.protect(db, a.id)
    if a.cmd == "authorize":
        flow.check_notice(store.draft(db, a.hash)["job"])
        return flow.authorize(db, a.id, a.hash, a.minutes,
                              action="center" if a.center else "apply", ui=ui)
    if a.cmd == "preview":
        form = store.read(a.form, db) if a.form else None
        return _display(db, flow.preview(db, a.id, form, a.limit), a, ui)
    if a.cmd == "show":
        row = db.execute("SELECT draft,state FROM queue WHERE job_id=?", (a.id,)).fetchone()
        flow.check(row and row["draft"], "请先预演")
        return _display(db, dict(job_id=a.id, preview=row["draft"], state=row["state"]), a, ui)
    with store.worker(root, db):
        if a.cmd == "run":
            return flow.run(db, root, a.live, ui=ui)
        if a.cmd == "watch":
            flow.check(not a.check_receipts or a.online, "核验官网需 --online")
            flow.check(not (a.saved or a.remote_filters) or a.platform, "请先指定检索平台")
            flow.check(not (a.platform and a.reset), "持续检索不能每轮重置进度")
            sources = [_feed(path, a.pages, a.online) for path in a.feed]
            flow.check(not any(item["feed"].get("reset") or item["feed"].get("resume_stalled")
                               for item in sources), "持续检索不能每轮重置进度或跳过异常暂停")
            if a.platform:
                flow.check(a.saved or discovery._platform(a.platform) != discovery.JINLI,
                           "锦鲤持续续查请指定获准保存的结果。公开索引使用 index-query")
                sources.append(_discovery(a))
            return runner.watch(db, root, sources, interval=a.interval, delay=a.every, cycles=a.cycles,
                                check_receipts=a.check_receipts, live=a.live, ui=ui, force=a.retry_paused)
        if a.cmd == "inspect":
            flow.check_notice(jobs.get(db, a.id))
            result = flow.inspect_site(
                db, root, a.id, limit=a.limit, url=a.url, history_url=a.history_url,
                action=a.action, channel=a.channel, mode="center" if a.center else "apply",
                reads=a.read_url, attachment=a.attachment)
            return _display(db, result, a, ui)
        if a.cmd in ("submit", "save-center"):
            return flow.submit(db, root, a.id, action="center" if a.cmd == "save-center" else "apply",
                               ui=ui)
        if a.cmd == "verify":
            return flow.verify(db, root, a.id, action="center" if a.center else "apply")
        if a.cmd == "login":
            job = jobs.get(db, a.id)
            url = webforms.target_url(job, {"url": a.login_url or job["url"]})
            sourcing.employer_url(url)
            if a.login_action:
                webforms.target_url(job, {"url": a.login_action})
            if ui:
                flow.check(not a.login_action, "指定登录接口时请使用本人终端")
                flow.check(ui.review("本人登录", "仅在专用浏览器输入登录信息并验证。请勿在该窗口申请。",
                                     url, "打开本人登录窗口"), "已取消")
            else:
                print(json.dumps({"login_page": url, "login_post": a.login_action}))
                flow.interactive("请核对官网地址。仅本人登录请输入 LOGIN > ", "LOGIN")
            if a.login_action:
                webforms.login(url, root/"browser", a.channel, action=a.login_action)
            else:
                webforms.manual_login(url, root/"browser", a.channel)
            return {"closed": True}
    raise ValueError("Unknown command")


READ_COMMANDS = frozenset({"status", "brief", "grants", "history", "todos", "events", "jobs",
                           "screen", "profile", "review-profile", "show", "export", "index-query"})
STATES = {"simulated": "已离线预演", "review": "待核实", "rejected": "已筛除", "new": "待筛选",
          "eligible": "符合要求", "external": "已登记外部投递", "verified": "官网已核验",
          "verify_only": "申请结果待核验", "center_verify_only": "个人中心待核验",
          "center_preview": "个人中心预演", "center_verified": "个人中心已核验",
          "hold": "预演暂停", "hold_live": "待人工核实"}


def summarize(data, office):
    if not isinstance(data, dict):
        if isinstance(data, list):
            for row in data:
                if isinstance(row, dict) and ("state" in row or "status" in row):
                    row["状态"] = STATES.get(row.get("state", row.get("status")), "需核对")
        return data
    summary = data.get("summary", data)
    if "applications" in summary and "queue" in summary:
        apps = summary["applications"]
        verified = apps.get("verified", 0)
        pending = apps.get("verify_only", 0)
        data["概况"] = (f"岗位 {summary['jobs']} 个，已核验申请 {verified}，外部登记 {apps.get('external', 0)}，"
                      f"结果待核验 {pending}。本次实际提交 0。"
                      + ("办公端仅限离线，授权不能解锁联网和投递。" if office else ""))
        data["申请统计"] = {"已核验": verified, "待核验": pending, "外部登记": apps.get("external", 0)}
        data["岗位状态"] = {STATES.get(k, k): v for k, v in summary["queue"].items()}
    for key in ("items", "jobs", "queue", "todos"):
        if isinstance(data.get(key), list):
            summarize(data[key], office)
    if "duplicates" in data:
        data["重复岗位数"] = data["duplicates"]
    if "state" in data:
        data["状态"] = STATES.get(data["state"], "需核对")
    return data


def main():
    if os.name != "nt":
        os.umask(0o077)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8")
    args = parser().parse_args()
    try:
        agent, env = session040.select(args)
        kind = assistant040.intent(args.text) if args.cmd == "ask" else args.cmd
        if kind == "help":
            result = assistant040.HELP
        elif kind == "demo":
            result = demo(getattr(args, "export", None), getattr(args, "html", None))
            if args.cmd == "ask":
                result["environment_check"] = {"python_supported": sys.version_info >= (3, 10),
                                               "sqlite": sqlite3.sqlite_version}
        elif kind == "doctor":
            result = (doctor(getattr(args, "check_browser", None), agent) if env == "local" else
                      {"version": store.VERSION, "python_supported": sys.version_info >= (3, 10),
                       "next": "仅可运行虚构示例，请在本人电脑核对依赖。"})
        else:
            if env != "local":
                raise ValueError("当前环境仅能体验虚构示例。请先确认使用本地电脑和本地终端。")
            if kind == "guide" and args.cmd == "ask":
                args.cmd, args.resume = "guide", None
            location = session040.data_dir(agent, args.home)
            reading = kind in READ_COMMANDS
            root = store.existing(location) if reading or kind == "maintain" else store.home_path(location)
            use_ui = args.cmd in ("guide", "share") or getattr(args, "gui", False)
            with desktop.session() if use_ui else contextlib.nullcontext() as ui:
                options = dict(ask=ui.ask if ui else None, agent=agent, environment=env)
                manager = (store.query(root, **options) if reading else
                           contextlib.closing(store.connect(root, **options, maintenance=kind == "maintain")))
                with manager as db:
                    result = dispatch(args, root, db, ui)
                    if reading and isinstance(result, dict) and kind in {"status", "brief"}:
                        result["read_only"] = True
                        if db.owner == agent and db.execute("SELECT count(*) FROM grants").fetchone()[0] > len(store.grant_view(db)):
                            result["维护提示"] = "存在已失效或无法确认的记录，不能执行。请从原主端备份后运行 maintain。"
        if kind in READ_COMMANDS or kind in {"demo", "import-jobs", "run", "preview"}:
            result = summarize(result, agent in session040.OFFICE)
        if agent in session040.OFFICE and isinstance(result, dict) and kind == "help":
            result = dict(result, next="办公端仅限本地离线。授权不能解锁联网和投递。可查看进度、筛选或预演。")
        if isinstance(result, dict) and args.cmd in ("doctor", "ask", "demo"):
            result = dict(result, agent_platform=agent, environment=env)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        # Third-party exceptions can include browser state and personal information.
        message = type(exc).__name__
        if type(exc) in (ValueError, RuntimeError):
            message = str(exc)
        if isinstance(exc, FileExistsError):
            message = "文件已存在。请选择新文件，避免覆盖旧资料。"
        if isinstance(exc, FileNotFoundError):
            message = "未找到指定的本地文件或目录。"
        if isinstance(exc, sqlite3.Error):
            message = "资料库不可用。请结束并发操作，核实权限、版本与备份，勿重复申请。"
        print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
