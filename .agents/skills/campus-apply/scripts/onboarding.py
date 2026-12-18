"""Reviewable profile edits for conversation and a local editor. No browsing."""
import copy
import json
import sys

import ledger as store
import resume
import vault


def input_json():
    # Avoid account details in shell arguments. Never eval text from a conversation.
    data = sys.stdin.buffer.read(4 * 1024**2 + 1)
    if len(data) > 4 * 1024**2:
        raise ValueError("输入过长，请分批处理")
    try:
        return json.loads(data.decode("utf-8-sig"))
    except (ValueError, UnicodeError):
        raise ValueError("请以 UTF-8 输入结构化内容") from None


def revision(db):
    return db.execute("SELECT coalesce(max(revision),0) FROM profiles").fetchone()[0]


def editable(db):
    """Prefer the draft over the confirmed version. Never merge two people's résumés."""
    row = db.execute("SELECT body FROM onboarding WHERE slot=1").fetchone()
    base = revision(db)
    if row:
        doc = json.loads(vault.open_text(db, "onboarding:1", row[0]))
        if doc["base"] != base:
            raise ValueError("已确认资料有更新，请检查现有版本")
        return doc["profile"], base, store.digest(row[0])
    if base:
        return store.current(db)[1], base, None
    return store.read(store.ASSETS/"blank.json"), 0, None


def protect(db, method, base, previous):
    """Rebind the editor to the same draft across a plain-to-encrypted migration."""
    if editable(db)[1:] != (base, previous):
        raise ValueError("资料或草稿已有更新，请先读取最新版本")
    vault.enable(db, method, confirmed=True)
    # The passphrase dialog may have allowed another editor to save. Verify
    # the exact old body (including base) without replacing unsaved UI fields.
    row = db.execute("SELECT body FROM onboarding WHERE slot=1").fetchone()
    plain = vault.open_text(db, "onboarding:1", row[0]) if row else None
    if base != revision(db) or previous != (store.digest(plain) if row else None):
        raise ValueError("加密已启用，但资料或草稿已有更新，请重新打开并核对")
    return store.digest(row[0]) if row else None


def merge(profile, updates):
    if not isinstance(updates, dict) or any(
            not isinstance(updates.get(key, {}), dict) for key in ("preferences", "display")):
        raise ValueError("资料更新必须按字段指定")
    result = copy.deepcopy(profile)
    for key, value in updates.items():
        if key in ("preferences", "display"):
            result[key] = {**result.get(key, {}), **value}
        else:
            result[key] = value
    return result


def replace_resume(profile, path):
    # Import into a fresh set of personal fields. Carry only user preferences.
    result = resume.parse(store.local(path))
    result["preferences"] = copy.deepcopy(profile.get("preferences", {}))
    result["display"] = resume.display_settings(profile)
    return result


def describe(profile, base, token, *, private=False):
    result = {"base_revision": base, "draft_id": token, "confirmed": False,
              "fields": [k for k, v in profile.items() if v and k not in ("preferences", "display")],
              "display": resume.display_settings(profile),
              "counts": {k: len(profile.get(k, [])) for k in
                         ("education", "projects", "internships", "skills", "awards", "certificates")},
              "check": [k for k in ("name", "degree", "major", "graduation_year", "education",
                                    "phone", "email") if not profile.get(k)],
              "preferences": sorted(k for k, v in profile.get("preferences", {}).items()
                                    if v is not None and v != []),
              "issues": resume.validate(profile)}
    if private:
        result["profile"] = profile
    return result


def save(db, profile, base, previous, *, allow_plain=False):
    if vault.mode(db) == "plain" and not allow_plain:
        raise ValueError("先通过 guide 启用资料加密，或在知悉明文存储后明确选择 --allow-plain")
    # A partially completed draft can lack a name. Final validation remains mandatory.
    if not isinstance(profile, dict):
        raise ValueError("资料格式有误")
    check = dict(profile)
    if not check.get("name") and isinstance(check.get("name", ""), str):
        check["name"] = "未填写"
    issues = resume.validate(check)
    if issues:
        raise ValueError(" / ".join(issues))
    body = vault.seal(db, "onboarding:1", store.pack({"profile": profile, "base": base}))
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT body FROM onboarding WHERE slot=1").fetchone()
        if base != revision(db) or previous != (store.digest(row[0]) if row else None):
            raise ValueError("资料或草稿已有更新，请先读取最新版本")
        db.execute("INSERT OR REPLACE INTO onboarding VALUES(1,?)", (body,))
        # Stop an older grant from running while the user corrects an important fact.
        db.execute("DELETE FROM grants")
        store.event(db, None, "profile_staged")
    return describe(profile, base, store.digest(body))


def stage(db, updates=None, resume_path=None, *, replace=False, allow_plain=False):
    profile, base, key = editable(db)
    if resume_path:
        if (base or key) and not replace:
            raise ValueError("已有资料。确认替换原有个人字段并保留偏好后，使用 --replace")
        profile = replace_resume(profile, resume_path)
    if updates is not None:
        profile = merge(profile, updates)
    return save(db, profile, base, key, allow_plain=allow_plain)


def accept(db, key):
    profile, _, pending = editable(db)
    if not pending or pending != key:
        raise ValueError("草稿编号不匹配，请核对最新版本")
    return store.confirm(db, profile, staged=pending)


def discard(db, key):
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT body FROM onboarding WHERE slot=1").fetchone()
        if not row or store.digest(row[0]) != key:
            raise ValueError("草稿已变化")
        db.execute("DELETE FROM onboarding")
        store.event(db, None, "draft_discarded")
    return {"discarded": True, "profile_revision": revision(db)}
