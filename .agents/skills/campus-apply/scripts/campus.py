"""Campus Apply command line. Online reads and live applications require explicit flags."""
import argparse
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile

import jobs
import ledger as store
import resume
import webforms
import workflow as flow


def parser():
    p = argparse.ArgumentParser(description="Campus Apply · 本地校招助手，默认离线预演")
    p.add_argument("--home", help="私有数据目录，默认 ~/.campus-apply")
    p.add_argument("--version", action="version", version=store.VERSION)
    cmds = p.add_subparsers(dest="cmd", required=True)
    cmds.add_parser("demo").add_argument("--export", type=Path)
    for name in ("doctor", "jobs", "status", "todos", "events"):
        cmds.add_parser(name)
    init = cmds.add_parser("init", help="生成可编辑资料草稿，不覆盖已有文件")
    init.add_argument("--sample", action="store_true")
    for name in ("parse", "confirm", "import-jobs", "search", "export"):
        cmd = cmds.add_parser(name)
        cmd.add_argument("file", type=Path)
        if name == "search":
            cmd.add_argument("--pages", type=int, default=1)
            cmd.add_argument("--online", action="store_true")
        if name == "export":
            cmd.add_argument("--private", action="store_true")
    profile = cmds.add_parser("profile")
    profile.add_argument("--out", type=Path)
    profile.add_argument("--private", action="store_true")
    for name in ("preview", "screen", "authorize", "revoke", "protect", "submit", "login", "verify"):
        cmd = cmds.add_parser(name)
        if name in ("screen", "revoke"):
            cmd.add_argument("id", type=int, nargs="?")
        else:
            cmd.add_argument("id", type=int)
        if name == "preview":
            cmd.add_argument("--form", type=Path)
            cmd.add_argument("--limit", type=int, default=500)
            cmd.add_argument("--private", action="store_true")
        if name == "authorize":
            cmd.add_argument("hash")
            cmd.add_argument("--minutes", type=int, default=15)
        if name in ("verify", "login"):
            cmd.add_argument("--online", action="store_true", required=True)
        if name == "login":
            cmd.add_argument("--login-url", required=True)
            cmd.add_argument("--login-action", required=True)
            cmd.add_argument("--channel", choices=["chromium", "msedge"], default="chromium")
        if name == "submit":
            cmd.add_argument("--live", action="store_true", required=True)
    cmds.add_parser("run").add_argument("--live", action="store_true",
                                       help="仅处理逐岗授权且未过期的预览")
    cmds.add_parser("watch").add_argument("--interval", type=int, default=30)
    cmds.add_parser("history").add_argument("--private", action="store_true")
    return p


def doctor():
    files = ["profile.json", "form.json", "blank.json", "jobs.json"]
    for asset in files:
        store.read(store.ASSETS/asset)
    return {"version": store.VERSION, "python": sys.version.split()[0],
            "python_supported": sys.version_info >= (3, 10), "sqlite": sqlite3.sqlite_version,
            "assets": len(files), "offline": True, "optional_modules": {
                name: bool(importlib.util.find_spec(name)) for name in ("pypdf", "playwright")},
            "browser": "not launched or checked",
            "install_optional": "python -m pip install pypdf playwright",
            "install_browser": "python -m playwright install chromium"}


def demo(output=None):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        with contextlib.closing(store.connect(root)) as db:
            store.confirm(db, store.read(store.ASSETS/"profile.json"))
            with db:
                jobs.ingest(db, store.read(store.ASSETS/"jobs.json"))
            with store.worker(root, db):
                results = flow.run(db, root)
            example = next((store.draft(db, item["preview"])["plan"] for item in results
                            if item["state"] == "simulated"), None)
            rows = store.history(db)
            return {"dry_run": True, "temporary": True, "queue": rows, "example": example,
                    "todos": [r for r in rows if r["state"] in ("review", "hold")],
                    "export": store.write_new(output, rows) if output else None,
                    "summary": store.status(db)}


def dispatch(a, root, db):
    if a.cmd == "init":
        data = store.read(store.ASSETS/("profile.json" if a.sample else "blank.json"))
        return {"draft": store.write_new(root/"draft.json", data), "confirmed": False}
    if a.cmd == "parse":
        data = resume.parse(a.file)
        return {"draft": store.write_new(root/("import-" + store.digest(data)[:12] + ".json"), data),
                "confirmed": False, "issues": resume.validate(data)}
    if a.cmd == "confirm":
        return store.confirm(db, store.read(a.file))
    if a.cmd == "profile":
        revision, data = store.current(db)
        if a.out:
            return {"revision": revision, "draft": store.write_new(a.out, data)}
        if a.private:
            return {"revision": revision, "profile": data}
        return {"revision": revision, "fields": [k for k, v in data.items() if v]}
    if a.cmd == "import-jobs":
        with db:
            return jobs.ingest(db, store.read(a.file))
    if a.cmd == "search":
        source = store.read(a.file)
        flow.check(isinstance(source, dict) and ("url" not in source or a.online),
                   "Review the public source URL and explicitly opt in with --online")
        with db:
            return jobs.search(db, source, a.pages, checkpoint=db.commit)
    if a.cmd == "jobs":
        return jobs.all_jobs(db)
    if a.cmd == "screen":
        profile = store.current(db)[1]
        subset = jobs.all_jobs(db) if a.id is None else [jobs.get(db, a.id)]
        return [dict(job_id=j["id"], title=j["title"], **jobs.screen(profile, j)) for j in subset]
    if a.cmd == "status":
        return store.status(db)
    if a.cmd == "events":
        return [dict(r) for r in db.execute("SELECT * FROM events ORDER BY seq")]
    if a.cmd == "todos":
        return [r for r in store.history(db) if r["state"] in ("review", "verify_only", "hold")]
    if a.cmd in ("history", "export"):
        rows = store.history(db, a.private)
        if a.cmd == "export":
            return {"export": store.write_new(a.file, rows), "rows": len(rows)}
        return rows
    if a.cmd == "revoke":
        return flow.revoke(db, a.id)
    if a.cmd == "protect":
        return flow.protect(db, a.id)
    if a.cmd == "authorize":
        return flow.authorize(db, a.id, a.hash, a.minutes)
    if a.cmd == "preview":
        form = store.read(a.form) if a.form else None
        result = flow.preview(db, a.id, form, a.limit)
        if result.get("preview"):
            snap = store.draft(db, result["preview"])
            if a.private:
                result["snapshot"] = snap
            else:
                result.update(fields=list(snap["plan"].get("values", {})),
                              files=list(snap["plan"].get("files", {})),
                              screening=snap["screening"])
        return result
    with store.worker(root, db):
        if a.cmd == "run":
            return flow.run(db, root, a.live)
        if a.cmd == "watch":
            return flow.watch(db, root, a.interval)
        if a.cmd == "submit":
            return flow.submit(db, root, a.id)
        if a.cmd == "verify":
            return flow.verify(db, root, a.id)
        if a.cmd == "login":
            job = jobs.get(db, a.id)
            url = webforms.target_url(job, {"url": a.login_url})
            action = webforms.target_url(job, {"url": a.login_action})
            print(json.dumps({"login_page": url, "login_post": action}))
            flow.interactive("请确认此官网地址。仅本人登录请输入 LOGIN > ", "LOGIN")
            webforms.login(url, root/"browser", a.channel, action=action)
            return {"closed": True}
    raise ValueError("Unknown command")


def main():
    if os.name != "nt":
        os.umask(0o077)
    args = parser().parse_args()
    try:
        if args.cmd in ("demo", "doctor"):
            result = demo(args.export) if args.cmd == "demo" else doctor()
        else:
            root = store.home_path(args.home)
            with contextlib.closing(store.connect(root)) as db:
                result = dispatch(args, root, db)
        # Escape terminal control sequences in untrusted job descriptions.
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        # Never print browser page content, attachments or raw third-party exceptions.
        message = type(exc).__name__
        if type(exc) in (ValueError, RuntimeError):
            message = str(exc)
        if isinstance(exc, FileExistsError):
            message = "File exists. Review the existing draft or choose a new output path."
        print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
