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
import webforms


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def one(db, jid):
    return db.execute("SELECT * FROM applications WHERE job_id=?", (jid,)).fetchone()


def prepare(revision, profile, job, form, limit):
    verdict = jobs.screen(profile, job)
    text, plan = "", {}
    if verdict["status"] == "eligible":
        text = resume.tailor(profile, job, limit)
        plan = webforms.plan(profile, job, text, form)
    return dict(version=store.VERSION, revision=revision, job=job, screening=verdict,
                tailored=text, limit=limit, form=form, plan=plan)


def preview(db, jid, form=None, limit=500, incremental=False):
    revision, profile = store.current(db)
    job = jobs.get(db, jid)
    existing = one(db, jid)
    if existing:
        return {"job_id": jid, "state": existing["state"], "protected": True}
    previous = db.execute("SELECT * FROM queue WHERE job_id=?", (jid,)).fetchone()
    # Automated offline passes must not silently replace reviewed site mappings.
    if incremental and previous and previous["draft"]:
        last = store.draft(db, previous["draft"])
        form, limit = last["form"], last["limit"]
    if form is None:
        form = store.read(store.ASSETS/"form.json")
    fingerprint = store.digest([revision, job, form, limit, store.VERSION, str(date.today())])
    if incremental and previous and previous["fingerprint"] == fingerprint:
        return None
    data = prepare(revision, profile, job, form, limit)
    key = store.digest(data)
    state = data["screening"]["status"]
    reasons = data["screening"]["reasons"].copy()
    if state == "eligible":
        missing = data["plan"]["missing"]
        state = "review" if missing else "simulated"
        reasons.extend("字段待核对 " + k for k in missing)
    with db:
        db.execute("BEGIN IMMEDIATE")
        check(not one(db, jid) and store.current(db)[0] == revision and
              jobs.get(db, jid) == job, "Data changed, repeat preview")
        db.execute("INSERT OR IGNORE INTO drafts VALUES(?,?,?,?)",
                   (key, jid, store.stamp(), store.pack(data)))
        db.execute("DELETE FROM grants WHERE job_id=? AND draft<>?", (jid, key))
        store.mark(db, jid, state, " / ".join(reasons), fingerprint, key)
    return {"job_id": jid, "state": state, "preview": key, "reason": reasons, "dry_run": True}


def run(db, root, live=False):
    results = []
    if live:
        ids = [r[0] for r in db.execute("SELECT job_id FROM grants WHERE claimed=0 AND expires>? ORDER BY job_id",
                                        (store.stamp(),))]
    else:
        store.current(db)
        ids = [r[0] for r in db.execute("SELECT id FROM jobs ORDER BY id")]
    for jid in ids:
        try:
            result = submit(db, root, jid) if live else preview(db, jid, incremental=True)
            if result:
                results.append(result)
        except Exception as exc:
            db.rollback()
            if not one(db, jid):
                # Browser errors may embed credentials or page text. Store only a category.
                with db:
                    row = db.execute("SELECT draft FROM queue WHERE job_id=?", (jid,)).fetchone()
                    db.execute("DELETE FROM grants WHERE job_id=?", (jid,))
                    store.mark(db, jid, "hold", type(exc).__name__, key=row[0] if row else None)
            results.append({"job_id": jid, "state": one(db, jid)["state"] if one(db, jid)
                            else "hold", "error": type(exc).__name__})
    return results


def watch(db, root, interval):
    check(10 <= interval <= 3600, "Choose 10–3600 seconds")
    last = None
    delay = interval
    while True:
        signal = (db.execute("SELECT epoch FROM changes").fetchone()[0], date.today())
        if signal != last:
            results = run(db, root)
            if results:
                print(json.dumps(results, ensure_ascii=False), flush=True)
            delay = interval
            last = signal
        else:
            delay = min(max(300, interval), delay * 2)
        time.sleep(delay)


def company(db, jid):
    return db.execute("SELECT company_key FROM jobs WHERE id=?", (jid,)).fetchone()[0]


def interactive(prompt, expected):
    check(sys.stdin.isatty() and sys.stdout.isatty(), "A local interactive terminal is required")
    check(input(prompt).strip() == expected, "Cancelled")


def ready(db, jid, key):
    check(not one(db, jid), "Protected application. Never retry. Verify the receipt instead.")
    row = db.execute("SELECT state,draft FROM queue WHERE job_id=?", (jid,)).fetchone()
    check(row and row["state"] == "simulated" and row["draft"] == key,
          "Review a complete, current preview first")
    data = store.draft(db, key)
    job, form, plan = data["job"], data["form"], data["plan"]
    revision, profile = store.current(db)
    check(job == jobs.get(db, jid) and revision == data["revision"], "Preview expired")
    check(prepare(revision, profile, job, form, data["limit"]) == data,
          "Data, eligibility or file changed. Repeat preview.")
    check(data["screening"]["status"] == "eligible" and not plan["missing"],
          "Incomplete or ineligible")
    check(job.get("job_code") and job["job_code"] == form.get("code"),
          "An exact official job code is required")
    webforms.validate_live(job, form, plan)
    host = urlsplit(job["url"]).hostname
    sample = store.read(store.ASSETS/"profile.json")
    mixed = any(row in sample[field] for field in ("education", "projects", "internships",
                                                   "awards", "certificates")
                for row in profile.get(field, []))
    check(not host.endswith((".invalid", ".example", ".test", ".localhost"))
          and ".".join(host.split(".")[-2:]) not in {"example.org", "example.com", "example.net"}
          and profile["name"] != "演示同学" and not profile["email"].lower().endswith(".invalid")
          and profile.get("phone") != "00000000000" and not mixed,
          "Demo data cannot be used live")
    cap = profile.get("preferences", {}).get("max_choices", 1)
    company_key = company(db, jid)
    count = db.execute("SELECT count(*) FROM applications WHERE company_key=?", (company_key,)).fetchone()[0]
    check(company_key and count < cap, "Employer choice limit reached or company unresolved")
    return data


def authorize(db, jid, key, minutes):
    check(1 <= minutes <= 60, "Grant lifetime must be 1–60 minutes")
    data = ready(db, jid, key)
    check(sys.stdin.isatty() and sys.stdout.isatty(), "A local interactive terminal is required")
    print(json.dumps(data, ensure_ascii=False, indent=2))
    phrase = "AUTHORIZE " + key[:12]
    interactive(f"本人已核对官网、个人中心、岗位、资料、附件和志愿数。允许填写、上传和提交一次（{minutes} 分钟）。输入 {phrase} 确认 > ", phrase)
    with db:
        db.execute("BEGIN IMMEDIATE")
        ready(db, jid, key)
        expires = store.stamp() + 60 * minutes
        db.execute("INSERT OR REPLACE INTO grants VALUES(?,?,?,?,0)",
                   (jid, key, secrets.token_hex(16), expires))
        store.event(db, jid, "authorized", key)
    return {"job_id": jid, "expires": expires}


def revoke(db, jid=None):
    with db:
        count = db.execute("DELETE FROM grants WHERE ? IS NULL OR job_id=?", (jid, jid)).rowcount
        store.event(db, jid, "revoked")
    return {"revoked": count}


def permission(db, jid, nonce=None):
    grant = db.execute("SELECT * FROM grants WHERE job_id=?", (jid,)).fetchone()
    check(grant and ((nonce is None and not grant["claimed"]) or
                     (nonce == grant["nonce"] and grant["claimed"]))
          and grant["expires"] > store.stamp(), "Missing, revoked or expired grant")
    data = ready(db, jid, grant["draft"])
    check(grant["expires"] > store.stamp(), "Expired grant")
    return grant, data


def record(db, jid, response):
    app = one(db, jid)
    check(app and app["state"] == "verify_only", "No pending intent")
    receipt = response.get("receipt")
    if response.get("verified") is True and isinstance(receipt, str) and receipt.strip():
        with db:
            db.execute("UPDATE applications SET state='verified',checked=?,receipt=? WHERE job_id=?",
                       (store.stamp(), receipt, jid))
            store.mark(db, jid, "verified", key=app["draft"])
    return {"job_id": jid, "state": one(db, jid)["state"]}


def submit(db, root, jid):
    with db:
        db.execute("BEGIN IMMEDIATE")
        grant, data = permission(db, jid)
        check(sys.stdin.isatty() and sys.stdout.isatty(), "Interactive review required")
        db.execute("UPDATE grants SET claimed=1 WHERE job_id=?", (jid,))
        store.event(db, jid, "claimed", grant["draft"])
    key = grant["draft"]

    def preflight():
        permission(db, jid, grant["nonce"])

    def guard():
        # Never hold an open transaction over a click or infer a result after a crash.
        with db:
            db.execute("BEGIN IMMEDIATE")
            preflight()
            db.execute("INSERT INTO applications VALUES(?,?,'verify_only',?,?,NULL,NULL)",
                       (jid, company(db, jid), key, store.stamp()))
            db.execute("DELETE FROM grants WHERE job_id=?", (jid,))
            store.mark(db, jid, "verify_only", "只核官网记录，禁止重投", key=key)

    try:
        result = webforms.live(data["job"], data["form"], data["plan"], root/"browser",
                               guard, preflight=preflight)
        return record(db, jid, result)
    except (Exception, KeyboardInterrupt) as exc:
        with db:
            db.execute("BEGIN IMMEDIATE")
            if not one(db, jid) and db.execute(
                    "SELECT 1 FROM queue WHERE job_id=? AND draft=?", (jid, key)).fetchone():
                store.mark(db, jid, "hold", type(exc).__name__, key=key)
        raise
    finally:
        with db:
            db.execute("DELETE FROM grants WHERE job_id=? AND nonce=?", (jid, grant["nonce"]))


def verify(db, root, jid):
    app = one(db, jid)
    check(app and app["state"] == "verify_only", "No pending intent")
    data = store.draft(db, app["draft"])
    result = webforms.verify(data["job"], data["form"], data["plan"], root/"browser")
    return record(db, jid, result)


def protect(db, jid):
    """Mark an application made elsewhere without asserting a verified receipt."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        check(not one(db, jid), "Already protected")
        jobs.get(db, jid)
        db.execute("INSERT INTO applications VALUES(?,?,'external',NULL,?,NULL,NULL)",
                   (jid, company(db, jid), store.stamp()))
        db.execute("DELETE FROM grants WHERE job_id=?", (jid,))
        store.mark(db, jid, "external", "本人声明已投，不自动重投")
    return {"job_id": jid, "state": "external"}
