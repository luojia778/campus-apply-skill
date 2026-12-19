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
import sourcing
import session040
import history041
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
    session040.require_online(db)
    check(root.resolve() == db.root, "资料库与浏览器目录不匹配")
    job = jobs.get(db, jid)
    check(not one(db, jid) and not center_pending(db, jid), "已有记录，只可核验")
    revision, profile = store.current(db)
    check(jobs.screen(profile, job)["status"] == "eligible", "请先核实官网岗位和硬性条件")
    if options.get("mode", "apply") == "apply":
        profile = dict(profile, _local_choices=choices(db, jid, profile))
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


def choices(db, jid, profile):
    """One home per applicant. Include legacy external claims by current reliable binding."""
    employer = company(db, jid)
    check(employer, "Employer choice limit unresolved")
    rows = db.execute("""SELECT a.*,j.company_key AS bound,x.revision,x.original
                         FROM applications a JOIN jobs j ON j.id=a.job_id
                         LEFT JOIN external_scope x ON x.job_id=a.job_id
                         WHERE a.company_key=? OR j.company_key=? ORDER BY a.job_id""",
                      (employer, employer)).fetchall()
    local = []
    target = jobs.get(db, jid)
    current_revision = db.execute("SELECT max(revision) FROM profiles").fetchone()[0] if rows else None
    for row in rows:
        check(row["company_key"] in ("", employer) and row["bound"] == employer,
              "历史企业归属冲突，需人工核对")
        entry = jobs.get(db, row["job_id"])
        revision = row["revision"]
        if row["draft"]:
            snapshot = store.draft(db, row["draft"])
            original, revision = snapshot["job"], snapshot["revision"]
        else:
            original = json.loads(row["original"]) if row["original"] else entry
        check(not entry.get("conflicts") and not entry.get("legacy_collision")
              and all(not original.get(k) or original[k] == entry.get(k)
              for k in ("job_code", "title", "city")), "历史志愿标识有变，需人工核对")
        if revision and revision != current_revision:
            body = db.execute("SELECT body FROM profiles WHERE revision=?", (revision,)).fetchone()[0]
            prior = json.loads(vault.open_text(db, f"profile:{revision}", body))
            check(all(prior.get(k, "") == profile.get(k, "") for k in ("email", "phone")),
                  "历史账号发生变化，需核对志愿归属")
        check(jobs._keys(entry)[1:3] != jobs._keys(target)[1:3] and
              (not entry.get("job_code") or jobs._keys(entry)[3] != jobs._keys(target)[3]),
              "本地已有相似投递，需人工核对")
        local.append(dict(code=entry.get("job_code", "").casefold(), raw_code=entry.get("job_code", ""),
                          title=entry["title"],
                          city=entry["city"], scoped=bool(revision)))
    return local


def brief(db, limit=5, offset=0):
    """Bounded handoff for a new conversation. No access to profile bodies or drafts."""
    check(1 <= limit <= 30 and offset >= 0, "每次显示 1 至 30 个岗位，起点不能为负数")
    summary = store.status(db)
    hints = {
        "verify_only": "只核对官网回执，禁止重投",
        "center_verify_only": "只回读个人中心，禁止重存",
        "hold_live": "检查上次操作和官网历史，不自动重试",
        "hold": "检查上次预演中断原因",
        "center_verified": "已核实个人中心，按需单独预演申请",
        "center_preview": "核对个人中心预演，未保存",
        "simulated": "查看本地预演，未申请",
        "rejected": "跳过，不申请",
        "verified": "已核实回执，不重复申请",
        "external": "已登记外部申请，不重复申请",
    }
    rows = db.execute("""SELECT j.id,j.body,coalesce(a.state,q.state,'new') AS phase
                         FROM jobs j LEFT JOIN queue q ON q.job_id=j.id
                         LEFT JOIN applications a ON a.job_id=j.id
                         ORDER BY CASE coalesce(a.state,q.state,'new')
                            WHEN 'verify_only' THEN 0 WHEN 'center_verify_only' THEN 0
                            WHEN 'hold_live' THEN 1 WHEN 'hold' THEN 2
                            WHEN 'review' THEN 3 WHEN 'new' THEN 4 WHEN 'rejected' THEN 7
                            WHEN 'external' THEN 8 WHEN 'verified' THEN 8 ELSE 5 END,
                            j.id LIMIT ? OFFSET ?""", (limit, offset))
    items = []
    for jid, body, state in rows:
        job = json.loads(body)
        hint = hints.get(state, "核对官网与硬性要求")
        if state in ("new", "simulated", "center_preview", "review", "center_verified"):
            if job.get("conflicts") or job.get("legacy_collision"):
                hint = "人工核实身份或条件冲突，旧授权不可沿用"
            elif state == "new" and summary["profile_revision"]:
                hint = "先本地预演，核对硬性要求"
            elif state in ("simulated", "center_preview"):
                try:
                    check_notice(dict(job, id=jid))
                except ValueError:
                    hint += "。在线操作前须重新核实完整公告和开放状态"
        if db.agent in session040.OFFICE:
            hint = {"simulated": "仅本地预演，未申请", "review": "请人工核实岗位条件",
                    "rejected": "已筛除", "new": "可在本地筛选"}.get(state, "仅查看历史，请本人核实，勿重投")
        actor = db.execute("""SELECT agent FROM events JOIN event_agent USING(seq)
                              WHERE job_id=? ORDER BY seq DESC LIMIT 1""", (jid,)).fetchone()
        items.append(dict(job_id=jid, state=state, next=hint, last_agent=actor[0] if actor else None,
                          **{k: job[k][:100] for k in ("company", "title", "city")}))
    if summary["pending_profile"]:
        profile = "先核对未确认的资料草稿"
    elif not summary["profile_revision"]:
        profile = "可以先搜岗，筛选前请在本机建档"
    else:
        profile = "沿用已确认资料，无需重新导入"
    end = offset + len(items)
    searches = []
    for source, page, cursor in db.execute("""SELECT source,page,last_digest FROM search_cursors
          WHERE page>1 AND last_digest IS NOT NULL ORDER BY rowid DESC LIMIT 10"""):
        paused = (json.loads(cursor)["recent"] if cursor.startswith("{") else cursor) == "paused"
        searches.append(dict(source_id=source[:12], next_page=page, resume_required=paused))
    return dict(profile=profile, jobs=summary["jobs"], searches=searches, active_grants=summary["active_grants"],
                applications=summary["applications"], queue=summary["queue"], items=items,
                next_offset=end if end < summary["jobs"] else None, writes_requested=False)


def prepare(revision, profile, job, form, limit, local=()):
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
        if local:
            plan["local_choices"] = list(local)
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
    if incremental and previous and previous["state"] in ("hold_live", "center_verified"):
        return None
    if incremental and previous and previous["draft"]:
        last = store.draft(db, previous["draft"])
        form, limit = last["form"], last["limit"]
    if form is None:
        form = store.read(store.ASSETS/"form.json")
    local = choices(db, jid, profile) if form.get("mode", "apply") == "apply" and company(db, jid) else []
    fingerprint = store.digest([revision, job, form, limit, local, store.VERSION, str(date.today())])
    if incremental and previous and previous["fingerprint"] == fingerprint:
        return None
    data = prepare(revision, profile, job, form, limit, local)
    action = scope(data)
    state = data["screening"]["status"]
    reasons = data["screening"]["reasons"].copy()
    if state == "eligible":
        missing = data["plan"]["missing"]
        state = "review" if missing else ("center_preview" if action == "center" else "simulated")
        reasons.extend("字段待核对 " + k for k in missing)
        if action == "apply" and len(local) >= data["plan"]["max_choices"]:
            state = "review"
            reasons.append("本地历史已达志愿上限")
    with db:
        db.execute("BEGIN IMMEDIATE")
        check(not one(db, jid) and not center_pending(db, jid) and store.current(db)[0] == revision and
              jobs.get(db, jid) == job, "Data changed, repeat preview")
        key = store.save_snapshot(db, data)
        db.execute("DELETE FROM grants WHERE job_id=? AND draft<>?", (jid, key))
        store.mark(db, jid, state, " / ".join(reasons), fingerprint, key)
    return {"job_id": jid, "state": state, "preview": key, "scope": action,
            "reason": reasons, "dry_run": True}


def run(db, root, live=False, ui=None, *, automatic=False, retry_only=False):
    results = []
    if live:
        session040.require_online(db)
        ids = [r[0] for r in db.execute("""SELECT job_id FROM grants JOIN grant_scopes USING(job_id)
                                          JOIN grant_context USING(job_id)
                                          WHERE binding=? AND scope='apply' AND claimed=0 AND expires>?
                                          ORDER BY job_id""", (db.binding, store.stamp()))]
    else:
        store.current(db)
        ids = [r[0] for r in db.execute("""SELECT id FROM jobs LEFT JOIN preview_retry r
                 ON r.job_id=jobs.id WHERE (?=0 AND (?=0 OR r.job_id IS NULL)) OR
                 (r.attempts<3 AND r.wait_cycles=0) ORDER BY id""", (retry_only, automatic))]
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
                    if not live:
                        if isinstance(exc, (TimeoutError, ConnectionError, InterruptedError)):
                            db.execute("""INSERT INTO preview_retry VALUES(?,1,1)
                                ON CONFLICT(job_id) DO UPDATE SET attempts=min(attempts+1,3),
                                wait_cycles=2""", (jid,))
                            attempts = db.execute("SELECT attempts FROM preview_retry WHERE job_id=?",
                                                  (jid,)).fetchone()[0]
                            reason = ("离线预演暂时失败，等待有限重试" if attempts < 3
                                      else "离线预演已暂停，请核实后手动 preview")
                            db.execute("UPDATE queue SET reason=? WHERE job_id=?", (reason, jid))
                        else:
                            db.execute("DELETE FROM preview_retry WHERE job_id=?", (jid,))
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


def check_notice(job):
    """Require a fresh, attributable review at public write entry points."""
    review = job.get("notice_review")
    message = "请用 official 和 review-job 核对最近一天的完整公告、开放状态和全部硬性要求"
    check(isinstance(review, dict) and job.get("employer_reviewed") is True
          and job.get("open") is True and not job.get("conflicts")
          and not job.get("listing_only") and not job.get("legacy_collision")
          and isinstance(job.get("requirements"), dict)
          and type(job.get("id")) is int and job["id"] > 0
          and all(isinstance(job.get(k), str) and job[k].strip()
                  for k in ("company", "title", "city", "jd", "url")), message)
    proof, at, source = (review.get(k) for k in ("evidence", "checked", "source"))
    check(source in ("public_get", "user_text") and type(at) is int
          and 0 <= store.stamp() - at < 86400
          and isinstance(proof, str) and len(proof) == 64
          and all(c in "0123456789abcdef" for c in proof)
          and review.get("record_hash") == sourcing.record_hash(job["id"], job, proof, at, source)
          and not jobs.notice_closed(job["jd"]), message)


def ready(db, jid, key, action="apply"):
    session040.require_online(db)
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
    check_notice(job)
    local = choices(db, jid, profile) if action == "apply" else []
    check(len(local) < profile.get("preferences", {}).get("max_choices", 1), "Employer choice limit reached")
    check(prepare(revision, profile, job, form, data["limit"], local) == data,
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
    return data


def authorize(db, jid, key, minutes, *, action="apply", ui=None):
    session040.require_online(db)
    check(1 <= minutes <= 60, "Grant lifetime must be 1–60 minutes")
    data = ready(db, jid, key, action)
    if db.agent != "library":
        history041.verify_other_journals(db)
    checkpoint = db.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0]
    if ui is None:
        check(sys.stdin.isatty() and sys.stdout.isatty(), "A local interactive terminal is required")
        print(json.dumps(data, ensure_ascii=False, indent=2))
        phrase = ("CENTER " if action == "center" else "AUTHORIZE ") + key[:12]
        effects = "仅保存个人中心资料，可能覆盖旧版本" if action == "center" else "填写、上传并提交岗位"
        interactive(f"本人已核对岗位仍开放、全部硬性条件、资料、附件和志愿数。允许{effects}一次（{minutes} 分钟）。输入 {phrase} 确认 > ", phrase)
    else:
        check(ui.approve(data, minutes, action) is True, "本人取消授权")
    with db:
        db.execute("BEGIN IMMEDIATE")
        check(not db.execute("""SELECT 1 FROM events WHERE seq>? AND action='revoked'
                                 AND (job_id IS NULL OR job_id=?)""", (checkpoint, jid)).fetchone(),
              "核对期间收到撤销请求，未创建授权")
        ready(db, jid, key, action)
        session040.pin_live_home(db, create=True)
        expires = min(store.stamp() + 60 * minutes, data["job"]["notice_review"]["checked"] + 86400)
        db.execute("INSERT OR REPLACE INTO grants VALUES(?,?,?,?,0)",
                   (jid, key, secrets.token_hex(16), expires))
        db.execute("INSERT OR REPLACE INTO grant_scopes VALUES(?,?)", (jid, action))
        db.execute("INSERT OR REPLACE INTO grant_context VALUES(?,?)", (jid, db.binding))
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
    session040.require_online(db)
    grant = db.execute("""SELECT * FROM grants JOIN grant_scopes USING(job_id)
                          JOIN grant_context USING(job_id)
                          WHERE job_id=? AND scope=? AND binding=?""", (jid, action, db.binding)).fetchone()
    check(grant and ((nonce is None and not grant["claimed"]) or
                     (nonce == grant["nonce"] and grant["claimed"]))
          and grant["expires"] > store.stamp(), "Missing, revoked or expired grant")
    session040.pin_live_home(db)
    data = ready(db, jid, grant["draft"], action)
    check(grant["expires"] > store.stamp(), "Expired grant")
    return grant, data


def record(db, jid, response, action="apply"):
    session040.require_online(db)
    center = action == "center"
    pending = center_pending(db, jid) if center else one(db, jid)
    not_yet = "center_verify_only" if center else "verify_only"
    check(pending and (center or pending["state"] == not_yet), "No pending intent")
    receipt = response.get("receipt")
    if response.get("verified") is not True or not isinstance(receipt, str) or not receipt.strip():
        return {"job_id": jid, "state": not_yet}
    key = pending["draft"]
    if not center and not webforms.valid_receipt(receipt, store.draft(db, key)["form"]["code"]):
        return {"job_id": jid, "state": not_yet}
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
    session040.require_online(db)
    check(root.resolve() == db.root, "资料库与浏览器目录不匹配")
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
                    "SELECT 1 FROM queue WHERE job_id=? AND draft=? AND state<>'review'", (jid, key)).fetchone():
                store.mark(db, jid, "hold_live", type(exc).__name__, key=key)
        raise
    finally:
        with db:
            db.execute("DELETE FROM grants WHERE job_id=? AND nonce=?", (jid, grant["nonce"]))


def verify(db, root, jid, *, action="apply"):
    session040.require_online(db)
    check(root.resolve() == db.root, "资料库与浏览器目录不匹配")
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
        item = jobs.get(db, jid)
        db.execute("INSERT INTO applications VALUES(?,?,'external',NULL,?,NULL,NULL)",
                   (jid, company(db, jid), store.stamp()))
        db.execute("INSERT INTO external_scope SELECT ?,max(revision),? FROM profiles",
                   (jid, store.pack({k: item.get(k) for k in ("job_code", "title", "city")})))
        db.execute("DELETE FROM grants WHERE job_id=?", (jid,))
        history041.remember(db)
        store.mark(db, jid, "external", "本人声明已投，不自动重投")
    return {"job_id": jid, "state": "external"}
