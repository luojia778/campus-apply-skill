"""Foreground work loop. Durable backoff and read-only recovery, no system scheduler."""
import json
import time

import discovery
import jobs
import ledger as store
import workflow
import session040


def _record(db, identity, operation, delay, *, force=False):
    """Persist a digest and counters, never search inputs, document paths or exceptions."""
    key = store.digest(identity)
    row = db.execute("SELECT * FROM source_runs WHERE source=?", (key,)).fetchone()
    if row and not force and (row["paused"] or store.stamp() < row["next_try"]):
        return None
    try:
        result = operation()
        failure = result.get("error")
        if result.get("state") in ("verify_only", "center_verify_only"):
            failure = "NoReceipt"
    except Exception as exc:
        db.rollback()
        failure = type(exc).__name__
        result = {"error": failure}
    count = ((row["attempts"] if row and not force else 0) + 1) if failure else 0
    now = store.stamp()
    success = (row["successful"] if row else None) if failure else now
    paused = count >= 3 or failure in {"PermissionError", "ValueError", "PaginationStalled"}
    next_try = now + delay * 2**min(count, 3)
    with db:
        db.execute("INSERT OR REPLACE INTO source_runs VALUES(?,?,?,?,?,?)",
                   (key, success, count, next_try, failure or "ok", int(paused)))
    return {**result, "attempts": count, "paused": paused, "next_try": None if paused else next_try}


def pending(db):
    items = [(r[0], r[1], "apply") for r in db.execute(
        "SELECT job_id,draft FROM applications WHERE state='verify_only'")]
    items.extend((r[0], r[1], "center") for r in db.execute(
        "SELECT job_id,draft FROM centers WHERE state='center_verify_only'"))
    return items


def reconcile(db, root, *, delay=1800, force=False):
    """No submission fallback, including when a read fails or the portal is unavailable."""
    session040.require_online(db)
    results = []
    for jid, key, action in pending(db):
        if store.stopping(db):
            break
        result = _record(db, ["receipt", key], lambda: workflow.verify(
            db, root, jid, action=action), delay, force=force)
        if result:
            results.append(dict(result, job_id=jid, scope=action))
    return results


def _scope(db, sources, live=False, receipts=False):
    if live or receipts or any(("url" in s["feed"] if "feed" in s else not s.get("saved_pages"))
                               for s in sources):
        session040.require_online(db)


def call_source(db, source):
    _scope(db, [source])
    # Source objects are constructed from specific CLI flags, never from job descriptions.
    with db:
        if "feed" in source:
            return jobs.search(db, source["feed"], source["pages"], checkpoint=db.commit)
        return discovery.search(db, **source, checkpoint=db.commit)


def _acquire(db, root, source):
    with store.lock(root, "source"):
        return call_source(db, source)


def cycle(db, root, sources=(), *, check_receipts=False, live=False, ui=None,
          delay=1800, force=False, preview=True):
    """Check pending receipts before new work. Each source and job fails independently."""
    _scope(db, sources, live, check_receipts)
    result = {"checks": [], "sources": [], "previews": [], "applications": []}
    if check_receipts:
        result["checks"] = reconcile(db, root, delay=delay, force=force)
    for i, source in enumerate(sources, 1):
        if store.stopping(db):
            break
        row = _record(db, ["source", source], lambda: _acquire(db, root, source), delay, force=force)
        if row:
            result["sources"].append(dict(row, source=i))
    if not store.stopping(db):
        full = preview or bool(result["sources"])
        if full or db.execute("SELECT 1 FROM preview_retry WHERE attempts<3 AND wait_cycles=0").fetchone():
            result["previews"] = workflow.run(db, root, automatic=True, retry_only=not full)
    if live and not store.stopping(db):
        result["applications"] = workflow.run(db, root, live=True, ui=ui)
    return result


def _signal(db):
    return (db.execute("SELECT epoch FROM changes").fetchone()[0],
            db.execute("SELECT max(seq) FROM events WHERE action='authorized_apply'").fetchone()[0],
            time.strftime("%Y-%m-%d"))


def watch(db, root, sources=(), *, interval=30, delay=1800, check_receipts=False,
          live=False, ui=None, cycles=0, force=False):
    _scope(db, sources, live, check_receipts)
    workflow.check(10 <= interval <= 3600 and 300 <= delay <= 86400 and cycles >= 0,
                   "轮询间隔为 10–3600 秒，来源或回执检查间隔为 300–86400 秒")
    store.current(db)
    last = None
    pause = interval
    step = 0
    while not store.stopping(db):
        signal = _signal(db)
        result = cycle(db, root, sources, check_receipts=check_receipts, live=live, ui=ui,
                       preview=signal != last, delay=delay, force=(step == 0 and force))
        step += 1
        if any(result.values()):
            print(json.dumps(result, ensure_ascii=False), flush=True)
        pause = interval if signal != last or any(result.values()) else min(max(300, interval), pause * 2)
        last = signal
        if cycles and step >= cycles:
            break
        stop = getattr(db, "_worker_stop", None)
        if stop is None:
            time.sleep(pause)
        elif stop.wait(pause):
            break
        if db.execute("SELECT 1 FROM preview_retry WHERE attempts<3 AND wait_cycles>0").fetchone():
            with db:
                db.execute("""UPDATE preview_retry SET wait_cycles=wait_cycles-1
                               WHERE attempts<3 AND wait_cycles>0""")
    return {"cycles": step, "stopped": True}
