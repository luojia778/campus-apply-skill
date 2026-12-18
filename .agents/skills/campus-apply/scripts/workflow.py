"""Offline queue and per-job, one-use permission for a reviewed application."""
from datetime import date
import json
import secrets
import sys
import time
from urllib.parse import urlsplit

import jobs
import ledger as store
import resume
import vault
import webforms


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def one(db, jid):
    return db.execute("SELECT * FROM applications WHERE job_id=?", (jid,)).fetchone()


def center_pending(db, jid):
    return db.execute("""SELECT draft FROM centers WHERE job_id=?
                         AND state='center_verify_only'""", (jid,)).fetchone()


def scope(data):
    name = data["form"].get("mode", "apply")
    check(name in ("center", "apply"), "未知操作类型")
    return name


def center_key(data):
    account = (data["plan"].get("account") or data["plan"].get("phone") or "").strip().casefold()
    check(account, "缺少可验证的账号")
    return store.digest([urlsplit(data["job"]["url"]).hostname, account])


def inspect_site(db, root, jid, limit=500, **options):
    """Read a signed-in site only after the user chose the URL and online mode."""
    job = jobs.get(db, jid)
    check(not one(db, jid) and not center_pending(db, jid), "已有记录，只可核验")
    revision, profile = store.current(db)
    check(jobs.screen(profile, job)["status"] == "eligible", "请先核实官网岗位和硬性条件")
    form = webforms.discover(job, profile, root/"browser", **options)
    check(store.current(db)[0] == revision and jobs.get(db, jid) == job,
          "识别期间资料或岗位发生变化，请重新识别")
    if not job.get("job_code") and form.get("code"):
        with db:
            db.execute("BEGIN IMMEDIATE")
            check(jobs.get(db, jid) == job, "岗位已经变化")
            result = jobs.ingest(db, [dict(job, job_code=form["code"])])
            check(result["ids"] == [jid] and not result["invalid"], "官网岗位编号冲突")
    return preview(db, jid, form, limit)


def prepare(revision, profile, job, form, limit):
    verdict = jobs.screen(profile, job)
    text, plan = "", {}
    if verdict["status"] == "eligible":
        # Use the smallest visible limit for the introduction. Never cut a
        # sentence, pad an empty fact or borrow text from the vacancy.
        caps = [spec.get("max_length", limit) for label, spec in form["fields"].items()
                if spec.get("source", webforms._LABELS.get(label, label)) == "tailored"]
        if caps:
            check(all(type(v) is int and v > 0 for v in caps), "个人介绍字数限制有误")
            text = resume.tailor(profile, job, min([limit, *caps]))
        plan = webforms.plan(profile, job, text, form)
    return dict(version=store.VERSION, revision=revision, job=job, screening=verdict,
                tailored=text, limit=limit, form=form, plan=plan)


def preview(db, jid, form=None, limit=500, incremental=False):
    revision, profile = store.current(db)
    job = jobs.get(db, jid)
    existing = one(db, jid)
    if existing:
        return None if incremental else {"job_id": jid, "state": existing["state"], "protected": True}
    if center_pending(db, jid):
        return None if incremental else {"job_id": jid, "state": "center_verify_only", "protected": True}
    previous = db.execute("SELECT * FROM queue WHERE job_id=?", (jid,)).fetchone()
    # Automated offline passes must not silently replace reviewed site mappings.
    if incremental and previous and previous["draft"]:
        if previous["state"] in ("hold_live", "center_verified"):
            return None
        last = store.draft(db, previous["draft"])
        form, limit = last["form"], last["limit"]
    if form is None:
        form = store.read(store.ASSETS/"form.json")
    fingerprint = store.digest([revision, job, form, limit, store.VERSION, str(date.today())])
    if incremental and previous and previous["fingerprint"] == fingerprint:
        return None
    data = prepare(revision, profile, job, form, limit)
    action = scope(data)
    state = data["screening"]["status"]
    reasons = data["screening"]["reasons"].copy()
    if state == "eligible":
        missing = data["plan"]["missing"]
        state = "review" if missing else ("center_preview" if action == "center" else "simulated")
        reasons.extend("字段待核对 " + k for k in missing)
    with db:
        db.execute("BEGIN IMMEDIATE")
        check(not one(db, jid) and not center_pending(db, jid) and store.current(db)[0] == revision and
              jobs.get(db, jid) == job, "Data changed, repeat preview")
        key = store.save_snapshot(db, data)
        db.execute("DELETE FROM grants WHERE job_id=? AND draft<>?", (jid, key))
        store.mark(db, jid, state, " / ".join(reasons), fingerprint, key)
    return {"job_id": jid, "state": state, "preview": key, "scope": action,
            "reason": reasons, "dry_run": True}


def run(db, root, live=False, ui=None):
    results = []
    if live:
        ids = [r[0] for r in db.execute("""SELECT job_id FROM grants JOIN grant_scopes USING(job_id)
                                          WHERE scope='apply' AND claimed=0 AND expires>? ORDER BY job_id""",
                                        (store.stamp(),))]
    else:
        store.current(db)
        ids = [r[0] for r in db.execute("SELECT id FROM jobs ORDER BY id")]
    for jid in ids:
        if store.stopping(db):
            break
        try:
            result = submit(db, root, jid, ui=ui) if live else preview(db, jid, incremental=True)
            if result:
                results.append(result)
        except Exception as exc:
            db.rollback()
            if not one(db, jid) and not center_pending(db, jid):
                # Browser errors may embed credentials or page text. Store only a category.
                with db:
                    row = db.execute("SELECT draft FROM queue WHERE job_id=?", (jid,)).fetchone()
                    db.execute("DELETE FROM grants WHERE job_id=?", (jid,))
                    store.mark(db, jid, "hold_live" if live else "hold", type(exc).__name__,
                               key=row[0] if row else None)
            state = "center_verify_only" if center_pending(db, jid) else "hold_live" if live else "hold"
            results.append({"job_id": jid, "state": one(db, jid)["state"] if one(db, jid)
                            else state, "error": type(exc).__name__})
    return results


def watch(db, root, interval):
    """Compatibility entry for the original foreground preview command."""
    import runner
    return runner.watch(db, root, interval=interval)


def company(db, jid):
    return db.execute("SELECT company_key FROM jobs WHERE id=?", (jid,)).fetchone()[0]


def interactive(prompt, expected):
    check(sys.stdin.isatty() and sys.stdout.isatty(), "A local interactive terminal is required")
    check(input(prompt).strip() == expected, "Cancelled")


def ready(db, jid, key, action="apply"):
    check(not db.execute("SELECT 1 FROM onboarding").fetchone(),
          "有待确认的资料修改，请先核对再生成新的预演")
    check(not one(db, jid), "Protected application. Never retry. Verify the receipt instead.")
    check(not center_pending(db, jid), "个人中心有尚未核实的保存记录")
    row = db.execute("SELECT state,draft FROM queue WHERE job_id=?", (jid,)).fetchone()
    state = "center_preview" if action == "center" else "simulated"
    check(row and row["state"] == state and row["draft"] == key,
          "Review a complete, current preview first")
    data = store.draft(db, key)
    check(scope(data) == action, "预演与请求的操作类型不匹配")
    job, form, plan = data["job"], data["form"], data["plan"]
    revision, profile = store.current(db)
    check(job == jobs.get(db, jid) and revision == data["revision"], "Preview expired")
    check(prepare(revision, profile, job, form, data["limit"]) == data,
          "Data, eligibility or file changed. Repeat preview.")
    check(data["screening"]["status"] == "eligible" and not plan["missing"],
          "Incomplete or ineligible")
    check(job.get("job_code") and job["job_code"] == form.get("code"),
          "An exact official job code is required")
    if action == "center":
        webforms.validate_center(job, form, plan)
    else:
        webforms.validate_live(job, form, plan)
    host = urlsplit(job["url"]).hostname
    sample = store.read(store.ASSETS/"profile.json")
    mixed = any(row in sample[field] for field in ("education", "projects", "internships",
                                                   "awards", "certificates")
                for row in profile.get(field, []))
    check(not host.endswith((".invalid", ".example", ".test", ".localhost"))
          and ".".join(host.split(".")[-2:]) not in {"example.org", "example.com", "example.net"}
          and profile["name"] != "演示同学" and not profile.get("email", "").lower().endswith(".invalid")
          and profile.get("phone") != "00000000000" and not mixed,
          "Demo data cannot be used live")
    account = center_key(data)
    check(not db.execute("""SELECT 1 FROM centers WHERE account=?
                            AND state='center_verify_only'""", (account,)).fetchone(),
          "同一站点账号存在待核实的个人中心保存记录，请先核验")
    if action == "center":
        check(not db.execute("SELECT 1 FROM centers WHERE draft=?", (key,)).fetchone(),
              "此版本个人中心已保存，不可重复操作")
    else:
        cap = profile.get("preferences", {}).get("max_choices", 1)
        company_key = company(db, jid)
        count = db.execute("SELECT count(*) FROM applications WHERE company_key=?", (company_key,)).fetchone()[0]
        check(company_key and count < cap, "Employer choice limit reached or company unresolved")
    return data


def authorize(db, jid, key, minutes, *, action="apply", ui=None):
    check(1 <= minutes <= 60, "Grant lifetime must be 1–60 minutes")
    data = ready(db, jid, key, action)
    checkpoint = db.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0]
    if ui is None:
        check(sys.stdin.isatty() and sys.stdout.isatty(), "A local interactive terminal is required")
        print(json.dumps(data, ensure_ascii=False, indent=2))
        phrase = ("CENTER " if action == "center" else "AUTHORIZE ") + key[:12]
        effects = "仅保存个人中心资料，可能覆盖旧版本" if action == "center" else "填写、上传并提交岗位"
        interactive(f"本人已核对官网、资料、附件和志愿数。允许{effects}一次（{minutes} 分钟）。输入 {phrase} 确认 > ", phrase)
    else:
        check(ui.approve(data, minutes, action) is True, "本人取消授权")
    with db:
        db.execute("BEGIN IMMEDIATE")
        check(not db.execute("""SELECT 1 FROM events WHERE seq>? AND action='revoked'
                                 AND (job_id IS NULL OR job_id=?)""", (checkpoint, jid)).fetchone(),
              "核对期间收到撤销请求，未创建授权")
        ready(db, jid, key, action)
        expires = store.stamp() + 60 * minutes
        db.execute("INSERT OR REPLACE INTO grants VALUES(?,?,?,?,0)",
                   (jid, key, secrets.token_hex(16), expires))
        db.execute("INSERT OR REPLACE INTO grant_scopes VALUES(?,?)", (jid, action))
        store.event(db, jid, "authorized_" + action, key)
    return {"job_id": jid, "scope": action, "expires": expires}


def revoke(db, jid=None):
    with db:
        count = db.execute("DELETE FROM grants WHERE ? IS NULL OR job_id=?", (jid, jid)).rowcount
        store.event(db, jid, "revoked")
    return {"revoked": count}


def permissions(db):
    return [dict(r) for r in db.execute("""SELECT job_id,scope,expires,claimed AS in_progress
              FROM grants JOIN grant_scopes USING(job_id)
              WHERE expires>? ORDER BY expires""", (store.stamp(),))]


def permission(db, jid, nonce=None, action="apply"):
    grant = db.execute("""SELECT * FROM grants JOIN grant_scopes USING(job_id)
                          WHERE job_id=? AND scope=?""", (jid, action)).fetchone()
    check(grant and ((nonce is None and not grant["claimed"]) or
                     (nonce == grant["nonce"] and grant["claimed"]))
          and grant["expires"] > store.stamp(), "Missing, revoked or expired grant")
    data = ready(db, jid, grant["draft"], action)
    check(grant["expires"] > store.stamp(), "Expired grant")
    return grant, data


def record(db, jid, response, action="apply"):
    center = action == "center"
    pending = center_pending(db, jid) if center else one(db, jid)
    not_yet = "center_verify_only" if center else "verify_only"
    check(pending and (center or pending["state"] == not_yet), "No pending intent")
    receipt = response.get("receipt")
    if response.get("verified") is not True or not isinstance(receipt, str) or not receipt.strip():
        return {"job_id": jid, "state": not_yet}
    key = pending["draft"]
    with db:
        db.execute("BEGIN IMMEDIATE")
        if center:
            # The center proof is a digest, never a copy of the rendered profile.
            state = "center_verified"
            result = db.execute("""UPDATE centers SET state=?,checked=?,proof=?
                                   WHERE draft=? AND state='center_verify_only'""",
                                (state, store.stamp(), store.digest(receipt), key))
        else:
            state = "verified"
            protected = vault.seal(db, f"receipt:{jid}", receipt)
            result = db.execute("""UPDATE applications SET state=?,checked=?,receipt=?
                                   WHERE job_id=? AND state='verify_only'""",
                                (state, store.stamp(), protected, jid))
        check(result.rowcount == 1, "Receipt was already reconciled")
        store.mark(db, jid, state, key=key)
    return {"job_id": jid, "state": state}


def submit(db, root, jid, *, action="apply", ui=None):
    # Unlock outside the transaction. A password prompt must not block revocation.
    store.current(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        grant, data = permission(db, jid, action=action)
        check(ui is not None or (sys.stdin.isatty() and sys.stdout.isatty()), "Interactive review required")
        db.execute("UPDATE grants SET claimed=1 WHERE job_id=?", (jid,))
        store.event(db, jid, "claimed_" + action, grant["draft"])
    key = grant["draft"]

    def preflight():
        check(not store.stopping(db), "用户已要求停止")
        permission(db, jid, grant["nonce"], action)

    def guard():
        # Never hold an open transaction over a click or infer a result after a crash.
        with db:
            db.execute("BEGIN IMMEDIATE")
            preflight()
            if action == "center":
                db.execute("INSERT INTO centers VALUES(?,?,?,?,'center_verify_only',?,NULL,NULL)",
                           (key, jid, center_key(data), data["revision"], store.stamp()))
                store.mark(db, jid, "center_verify_only", "仅回读个人中心，不重复保存", key=key)
            else:
                db.execute("INSERT INTO applications VALUES(?,?,'verify_only',?,?,NULL,NULL)",
                           (jid, company(db, jid), key, store.stamp()))
                store.mark(db, jid, "verify_only", "只核官网记录，禁止重投", key=key)
            db.execute("DELETE FROM grants WHERE job_id=?", (jid,))

    try:
        operation = webforms.save_center if action == "center" else webforms.live
        callbacks = {"preflight": preflight}
        if ui is not None:
            callbacks["confirm"] = lambda: ui.confirm(data, action)
        result = operation(data["job"], data["form"], data["plan"], root/"browser",
                           guard, **callbacks)
        return record(db, jid, result, action)
    except (Exception, KeyboardInterrupt) as exc:
        with db:
            db.execute("BEGIN IMMEDIATE")
            if not one(db, jid) and not center_pending(db, jid) and db.execute(
                    "SELECT 1 FROM queue WHERE job_id=? AND draft=?", (jid, key)).fetchone():
                store.mark(db, jid, "hold_live", type(exc).__name__, key=key)
        raise
    finally:
        with db:
            db.execute("DELETE FROM grants WHERE job_id=? AND nonce=?", (jid, grant["nonce"]))


def verify(db, root, jid, *, action="apply"):
    center = action == "center"
    app = center_pending(db, jid) if center else one(db, jid)
    check(app and (center or app["state"] == "verify_only"), "No pending intent")
    data = store.draft(db, app["draft"])
    check(scope(data) == action, "操作类型不一致")
    operation = webforms.verify_center if center else webforms.verify
    result = operation(data["job"], data["form"], data["plan"], root/"browser")
    return record(db, jid, result, action)


def protect(db, jid):
    """Mark an application made elsewhere without asserting a verified receipt."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        check(not one(db, jid), "Already protected")
        check(not center_pending(db, jid), "请先核实个人中心保存结果")
        jobs.get(db, jid)
        db.execute("INSERT INTO applications VALUES(?,?,'external',NULL,?,NULL,NULL)",
                   (jid, company(db, jid), store.stamp()))
        db.execute("DELETE FROM grants WHERE job_id=?", (jid,))
        store.mark(db, jid, "external", "本人声明已投，不自动重投")
    return {"job_id": jid, "state": "external"}
