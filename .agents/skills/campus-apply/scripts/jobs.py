"""Read public listings, resolve stable job IDs and screen structured facts.

Functions share the caller's SQLite transaction. Only search with an explicit
HTTPS source does network I/O. Neither listing text nor its URLs grant consent.
"""
import hashlib
import session040
import ipaddress
import json
import re
import socket
import time
import unicodedata
from datetime import date
from http.client import HTTPException
from html.parser import HTMLParser
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

DEGREES = ("高中", "中专", "大专", "本科", "硕士", "博士")
SITES = {
    "锦鲤求职": ("jinliqiuzhi.com", r"/jobs/\d+\.html"),
    "Offer派": ("offerpai.com.cn", r"/jobs/\d+/?"),
}


def _json(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False)


def _norm(value):
    return "".join(c for c in unicodedata.normalize("NFKC", str(value)).casefold()
                   if c.isalnum() or c in "+#")


def _url(value):
    if not isinstance(value, str) or len(value) > 2048 or re.search(r"[\\\s\x00-\x1f]", value):
        raise ValueError("岗位链接格式错误")
    u = urlsplit(value)
    if (u.scheme != "https" or not u.hostname or u.username is not None or
            u.port not in (None, 443) or
            not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,63}", u.hostname) or
            re.search(r"(?:^|[?&#/])[^?&#/=]*(?:token|secret|password|ticket|session|"
                      r"cookie|signature|auth|api[-_]?key|email|phone)[^?&#/=]*=",
                      unquote(value), re.I)):
        raise ValueError("仅接受不带凭证的公开 HTTPS 链接")
    return u


def _link_key(value):
    u = _url(value)
    params = sorted((k, v) for k, v in parse_qsl(u.query, keep_blank_values=True)
                    if not k.lower().startswith("utm_") and k.lower() not in ("from", "ref"))
    return u._replace(netloc=u.hostname, path=u.path.rstrip("/"), query=urlencode(params)).geturl()


def _platform(host):
    for name, (domain, _) in SITES.items():
        if host == domain or host.endswith("." + domain):
            return name
    return None


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS jobs(
        id INTEGER PRIMARY KEY, body TEXT NOT NULL, company_key TEXT NOT NULL,
        title_key TEXT NOT NULL, city_key TEXT NOT NULL, code TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS by_company ON jobs(company_key,code)")
    db.execute("""CREATE TABLE IF NOT EXISTS job_links(
        link TEXT PRIMARY KEY, job_id INTEGER NOT NULL REFERENCES jobs(id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS search_cursors(
        source TEXT PRIMARY KEY, page INTEGER NOT NULL, last_digest TEXT)""")


def get(db, id):
    row = db.execute("SELECT body FROM jobs WHERE id=?", (id,)).fetchone()
    if not row:
        raise ValueError("岗位不存在")
    return dict(json.loads(row[0]), id=int(id))


def all_jobs(db):
    return [dict(json.loads(body), id=i)
            for i, body in db.execute("SELECT id,body FROM jobs ORDER BY id")]


def _clean(item):
    if not isinstance(item, dict):
        raise ValueError("岗位须为对象")
    out = {}
    for field in ("company", "title", "city", "url", "platform", "jd", "industry",
                  "location", "company_type", "published", "deadline", "source_url", "job_code",
                  "major", "degree", "cohort", "category", "updated_label"):
        val = item.get(field, "")
        if not isinstance(val, str) or len(val) > (32000 if field == "jd" else 2048):
            raise ValueError("岗位文本字段格式错误")
        if val.strip() or field in ("company", "title", "city", "url", "platform", "jd"):
            out[field] = val.strip()
    host = _url(out["url"]).hostname
    if "source_url" in out:
        _url(out["source_url"])
    out["platform"] = out["platform"] or _platform(host) or "导入"
    if item.get("listing_only") is True:
        if not _platform(host) or not out["title"]:
            raise ValueError("列表线索需要聚合站来源和岗位名")
        out["listing_only"] = True
    for field in ("published", "deadline"):
        if field in out:
            date.fromisoformat(out[field])
    for field in ("requirements", "preferred", "optional", "salary", "travel", "open"):
        if field in item:
            out[field] = item[field]
    if len(_json(out)) > 65536:
        raise ValueError("岗位记录过大")
    return out


def _keys(job):
    company = re.sub(r"(股份有限公司|有限责任公司|有限公司)$", "", _norm(job["company"]))
    return (company, _norm(job["title"]), _norm(job["city"]).removesuffix("市"),
            job.get("job_code", "").strip())


def reindex_codes(db):
    """Rebuild lookup keys only. Never split historical applications speculatively."""
    groups = {}
    for jid, body, old_key in db.execute("SELECT id,body,code FROM jobs").fetchall():
        entry = json.loads(body)
        employer, _, _, code = _keys(entry)
        if code:
            groups.setdefault((employer, _norm(code)), []).append((jid, entry, old_key, code))
    for (_, folded), members in groups.items():
        for jid, entry, old_key, code in members:
            # Multiple source links in a lossy bucket cannot prove the other raw IDs.
            links = {x["url"] for x in entry.get("origins", [])}
            known = {x["job_code"] for x in entry.get("source_history", []) if x.get("job_code")}
            if (len(members) > 1 or known - {code} or
                    (len(links) > 1 and folded == old_key)):
                entry["legacy_collision"] = True
            if code != old_key or entry.get("legacy_collision"):
                db.execute("UPDATE jobs SET body=?,code=? WHERE id=?", (_json(entry), code, jid))


def card_key(job):
    """A dynamic card may have neither a detail link nor an employer code."""
    platform = _platform(_url(job["url"]).hostname)
    return "card:" + hashlib.sha256(_json([platform, *_keys(job)[:3]]).encode()).hexdigest()


def _disagrees(old, incoming):
    if incoming.get("listing_only") and not incoming.get("job_code"):
        return False
    if not any(old.get(k) for k in ("jd", "company", "job_code", "requirements")):
        return False
    for i in (1, 2):
        a, b = _keys(old)[i], _keys(incoming)[i]
        if a and b and a != b:
            return True
    for key in ("jd", "requirements", "open", "deadline", "major", "degree", "cohort",
                "location", "company_type", "travel", "salary"):
        if key not in incoming or incoming[key] == "":
            continue
        if incoming[key] != old.get(key) and (key in old or key in {
                "requirements", "open", "deadline", "degree", "major", "cohort"}):
            return True
    return False


def _exact(db, job):
    """Only persistent links or the exact employer/code pair identify a refresh."""
    company, _, _, code = _keys(job)
    links = set() if job.get("listing_only") else {
        _link_key(job[k]) for k in ("url", "source_url") if k in job}
    matches = {r[0] for link in links for r in db.execute(
        "SELECT job_id FROM job_links WHERE link=?", (link,))}
    if company and code:
        matches.update(r[0] for r in db.execute(
            "SELECT id FROM jobs WHERE company_key=? AND code=?", (company, code)))
    return matches, links


def _previous_lead(old, job):
    # Previously adjudicated summaries are not new evidence. Explicit closures
    # and structured hard conditions always require another check.
    return (job["url"] != old["url"] and job in old.get("source_history", [])
            and not any(k in job for k in ("open", "deadline", "requirements"))
            and not notice_closed(job.get("jd", "")))


def _flag(db, jid, job):
    """Retain the first-class evidence without replacing the historical identity.

    Updating the body also invalidates grants and previews in the same transaction.
    """
    old = get(db, jid)
    old.pop("id")
    conflicts = old.setdefault("conflicts", [])
    if job in conflicts:
        return False
    conflicts.append(job)
    db.execute("UPDATE jobs SET body=? WHERE id=?", (_json(old), jid))
    return True


def _identity_conflict(db, matches, job):
    # Only exact link/code claims reach here. Similar names and manual proposals
    # must never invalidate a wider set of employers.
    incoming = _keys(job)
    for jid in matches:
        prior = _keys(get(db, jid))
        if len(matches) > 1 or any(prior[i] and incoming[i] and prior[i] != incoming[i]
                                   for i in (0, 3)):
            for affected in sorted(matches):
                _flag(db, affected, job)
            return True
    return False


def observe(db, job, *, structured_only=False):
    """A filtered result may still invalidate an existing approval. Never add a lead here."""
    matches, _ = _exact(db, job)
    if _identity_conflict(db, matches, job):
        return True
    if len(matches) != 1:
        return False
    jid = matches.pop()
    old = get(db, jid)
    old.pop("id")
    if structured_only and ("requirements" not in old or old["requirements"] == job.get("requirements")):
        return False
    if not _disagrees(old, job) or job in old.get("conflicts", []) or _previous_lead(old, job):
        return False
    return _flag(db, jid, job)


def _store(db, job, *, binding=None, reviewed=False):
    company, title, city, code = _keys(job)
    matches, links = _exact(db, job)
    if binding is None and _identity_conflict(db, matches, job):
        raise ValueError("岗位身份冲突，已冻结相关预演，请核对原始链接和编号")
    if job.get("listing_only"):
        links = {card_key(job)}
    if not matches and _platform(_url(job["url"]).hostname) and title and company:
        card = db.execute("SELECT job_id FROM job_links WHERE link=?", (card_key(job),)).fetchone()
        if card and (job.get("listing_only") or get(db, card[0]).get("listing_only")):
            matches.add(card[0])
    if not matches and company and title and city:
        # Distinct official codes may coexist even with the same display name.
        candidates = db.execute(
            """SELECT id FROM jobs WHERE company_key=? AND title_key=? AND city_key=?
               AND (code='' OR ?='' OR code=?)""", (company, title, city, code, code))
        for (candidate,) in candidates:
            prior = get(db, candidate)
            if not reviewed and prior.get("employer_reviewed"):
                continue
            if not prior.get("listing_only") and not job.get("listing_only"):
                # Separate detail URLs on one platform are stronger than a shared title.
                if (_platform(_url(prior["url"]).hostname) == _platform(_url(job["url"]).hostname)
                        or (not reviewed and _disagrees(prior, job))):
                    continue
            matches.add(candidate)
    if binding is not None:
        # A requested binding is an additional claim, never an override of a
        # different record found by employer URL, official code or exact title.
        matches.add(binding)
    if len(matches) > 1:
        raise ValueError("多个候选岗位，须人工核对")
    origin = {"platform": job["platform"], "url": job.get("source_url", job["url"])}
    if matches:
        jid = matches.pop()
        old = get(db, jid)
        old.pop("id")
        prev, _, _, prev_code = _keys(old)
        if (company and prev and company != prev) or (code and prev_code and code != prev_code):
            raise ValueError("岗位链接、公司或官网编号冲突")
        origins = old["origins"]
        if origin not in origins:
            origins = origins + [origin]
        # A new URL is evidence, not permission to replace verified facts.
        resolved = old.get("listing_only") and not job.get("listing_only")
        same = _link_key(job["url"]) == _link_key(old["url"])
        if reviewed:
            history = old.get("source_history", []).copy()
            for prior in [_clean(old), *old.get("conflicts", [])]:
                if prior != job and prior not in history:
                    history.append(prior)
            result = dict(job, employer_reviewed=True)
            if prev_code and not code:
                result["job_code"] = old["job_code"]
            if history:
                result["source_history"] = history
        elif old.get("employer_reviewed") and _previous_lead(old, job):
            result = old.copy()
        elif (not resolved and (not same or old.get("employer_reviewed") or old.get("conflicts")
              or ("requirements" in old and any(k in job and job[k] != old.get(k)
                  for k in ("degree", "major", "cohort", "open", "deadline", "requirements"))))
              and _disagrees(old, job)):
            result = old.copy()
            conflicts = old.get("conflicts", [])
            if job not in conflicts:
                result["conflicts"] = [*conflicts, job]
        elif old.get("employer_reviewed") or old.get("conflicts"):
            result = old.copy()
            if code and not prev_code:
                result["job_code"] = job["job_code"]
        elif resolved or same or (
                _platform(_url(old["url"]).hostname) and not _platform(_url(job["url"]).hostname)):
            result = {**old, **{k: v for k, v in job.items() if v != ""}}
            if "updated_label" not in job:
                result.pop("updated_label", None)
            if resolved:
                result.pop("listing_only", None)
            changed = any(old.get(field) != result.get(field)
                          for field in ("jd", "title", "city", "job_code", "url"))
            if "requirements" not in job and (changed or any(
                    old.get(k) != result.get(k) for k in ("degree", "major", "cohort", "open", "deadline"))):
                result.pop("requirements", None)
        else:
            result = old.copy()
            if code and not prev_code:
                result["job_code"] = job["job_code"]
        result["origins"] = origins
        kind = "duplicates"
        if result != old:
            db.execute("UPDATE jobs SET body=?,company_key=?,title_key=?,city_key=?,code=? WHERE id=?",
                       (_json(result), *_keys(result), jid))
            kind = "updated"
    else:
        job["origins"] = [origin]
        if reviewed:
            job["employer_reviewed"] = True
        jid = db.execute("""INSERT INTO jobs(body,company_key,title_key,city_key,code)
                           VALUES(?,?,?,?,?)""", (_json(job), *_keys(job))).lastrowid
        kind = "added"
    for link in links:
        db.execute("INSERT OR IGNORE INTO job_links VALUES(?,?)", (link, jid))
    return kind, jid


def _stats():
    return {"added": 0, "updated": 0, "duplicates": 0, "invalid": 0}


def ingest(db, jobs, *, reviewed=False):
    if not isinstance(jobs, list):
        raise ValueError("需要岗位数组")
    stats = _stats()
    seen = {}
    for item in jobs:
        try:
            kind, jid = _store(db, _clean(item), reviewed=reviewed)
        except (ValueError, TypeError):
            stats["invalid"] += 1
            continue
        stats[kind] += 1
        seen[jid] = None
    return dict(stats, ids=list(seen))


def resolve_listing(db, jid, item):
    """Bind a reviewed employer posting to one card lacking a unique link.

    The caller checks the observation and holds an immediate transaction.
    Retain the original card key so a later list refresh cannot create a copy.
    """
    stats = _stats()
    try:
        old, target = get(db, jid), _clean(item)
        if (not old.get("listing_only") or target.get("listing_only") or
                target.get("source_url") or _platform(_url(target["url"]).hostname)):
            raise ValueError("只接受无独立链接的线索与雇主详情")
        prior_company, prior_title, _, prior_code = _keys(old)
        company, title, city, code = _keys(target)
        if (not company or not title or (company, title) != (prior_company, prior_title)
                or (prior_code and prior_code != code)):
            raise ValueError("主体、岗位名或已有编号不一致")
        separator = r"[,，、/／;；|]"
        if not city or re.search(separator, target["city"]):
            raise ValueError("须核对单个城市")
        if old["city"]:
            options = [_norm(c).removesuffix("市") for c in re.split(separator, old["city"])]
            if options.count(city) != 1:
                raise ValueError("工作城市冲突或存在歧义")
        kind, matched = _store(db, target, binding=int(jid), reviewed=True)
    except (ValueError, TypeError):
        stats["invalid"] = 1
        return dict(stats, ids=[])
    stats[kind] = 1
    return dict(stats, ids=[matched])


def _degree(name):
    name = {"bachelor": "本科", "bachelor's": "本科", "master": "硕士", "master's": "硕士",
            "phd": "博士", "ph.d.": "博士"}.get(str(name).strip().casefold(), name)
    name = {"专科": "大专", "学士": "本科", "硕士研究生": "硕士",
            "博士研究生": "博士"}.get(str(name), name)
    return DEGREES.index(name) if name in DEGREES else None


def excluded_text(value, wanted, suffix=""):
    """Explicit negation around a user-supplied term overrides keyword matches."""
    value = re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).casefold()
    term = re.escape(re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(wanted))).casefold())
    if not term:
        return False
    prefix = r"(?:非|除去|不含|不接受|不招(?:收|聘)?|不面向|不包括|排除|不考虑|不开放|禁止)"
    postfix = r"(?:除外|以外|不接受|不可投|不招收|不在范围|不考虑|不适用)"
    return bool(re.search(prefix + r"[:(]*(?:[\w+]{1,20}、){0,8}" + term, value) or
                re.search(term + suffix + r"(?:、[\w+]{1,20}){0,8}" + postfix, value) or
                re.search(r"除(?:了)?[:(]*" + term + suffix + r"(?:外|的|[)以])", value))


def _cet(value):
    if not isinstance(value, str):
        return None
    raw = _norm(value)
    match = re.fullmatch(r"(?:cet([46])|(?:大学)?英语([四六46])级)", raw)
    if match:
        level = match[1] or match[2]
        return 4 if level in "四4" else 6
    return None


def _condition(profile, field, target):
    """Return True, False or None. Never infer a missing qualification."""
    if field == "min_degree":
        actual, need = _degree(profile.get("degree")), _degree(target)
        return actual >= need if actual is not None and need is not None else None
    if field == "graduation_years":
        year = profile.get("graduation_year")
        if type(year) is int and isinstance(target, list) and target and all(
                type(y) is int for y in target):
            return year in target
    if field == "majors":
        major = profile.get("major")
        if major and isinstance(target, list) and target and all(
                isinstance(m, str) and _norm(m) for m in target):
            if _norm(major) in {_norm(m) for m in target}:
                return True
            if any(re.search("相关|大类|类$|方向|除外|不限|相近", m) for m in target):
                return None
            return False
    if field == "english":
        actual, need = _cet(profile.get("english")), _cet(target)
        return actual >= need if actual is not None and need is not None else None
    return None


def _clauses(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    for part in re.split(r"[。;!?,\r\n|]|但是?|而且|然而|不过|(?:并且?|且|同时|、)(?=必[须需]|[须需限])", text):
        if part.strip():
            yield re.sub(r"\s+", "", part)


def _optional(before, after):
    # Limit the scope of both negation and preference to the named condition.
    return bool(re.search(r"(?:无需|不必|不要求|不限|不强制|不做要求|优先(?:考虑|招聘)?|加分项)"
                          r"[:(]*(?:取得|具备|通过|达到|提供|应聘者|学历|英语|考过|持有){0,3}$", before)
                or re.match(r"[):]*(?:成绩|证书|学历|学位|毕业生?|者|持有者|通过者?|及以上|生){0,3}"
                            r"(?:优先|优选|更佳|加分|可选|非必需|非必须|不强制|不作要求|不限|不是硬性)", after))


def _contexts(pattern, clause):
    # Keep local context bounded even when a page repeats the same keyword.
    for match in re.finditer(pattern, clause):
        before = clause[max(0, match.start()-40):match.start()]
        after = clause[match.end():match.end()+40]
        if not _optional(before, after):
            yield before, match[0], after


def _years(value):
    years = set(map(int, re.findall(r"(?<!\d)20\d\d(?!\d)", value)))
    for start, end in re.findall(r"(20\d\d)[年届]?[-–—~至到](20\d\d)", value):
        if int(end) < int(start):
            return set()
        years.update(range(int(start), int(end)+1))
    return years


_CLOSED = re.compile(
    r"(?:岗位|职位|招聘|申请|投递|报名|网申)(?:通道|入口|渠道|链接|系统|窗口)?(?:状态)?[:为]?"
    r"(?:现)?(?:已(?:经)?|暂时|暂)?(?:下线|关闭|结束|暂停|过期|招满|停止|失效|取消|满员|截止(?!时间|日期|日|至|为|:|\d))|"
    r"(?:名额|人数|编制|岗位|职位)(?:现)?(?:已经?|均已|均|全部)?(?:满(?!足)额?|招满|用完|用尽)|"
    r"(?:暂停|停止|中止|终止|不再|暂不)(?:接受|接收|受理|开放)?(?:新[的]?)?(?:简历|招聘|投递|报名|申请|网申)|"
    r"(?:关闭|暂停|停止)(?:该|本)?(?:岗位|职位)?的?(?:投递|报名|申请|网申)通道|"
    r"^(?:当前状态[:为]?)?(?:已(?:经)?|暂时)?(?:下线|关闭|截止|结束|暂停|招满|停止申请)$|"
    r"^(?:applications?|position)(?:is|are)?(?:closed|nolongeracceptingapplications)$")


def _closed_clause(clause):
    """Ambiguous multiple current vacancies require review. Scope exceptions locally."""
    for match in _CLOSED.finditer(clause):
        before = clause[max(0, match.start()-32):match.start()]
        after = clause[match.end():match.end()+20]
        if re.search(r"(?:并非|并未|尚未|没有|不会|无需|不是|未曾|未|不)(?:宣告|宣布|表示|已)?$", before):
            continue
        if re.search(r"(?:历史(?:记录|公告)?|往年|去年|上年度|上(?:一)?(?:批次?|期|轮|届)|"
                     r"(?:其他|其它|别的)(?:岗位|职位)?)(?:的|:|招聘|公告|校园|春季|秋季|已|为){0,4}$", before):
            continue
        if re.match(r"(?:提醒|通知模板|后再|后将|后请|后无法|后不再|前请|的工单)", after):
            continue
        return True
    return False


def notice_closed(text):
    return any(_closed_clause(clause) for clause in _clauses(text))


def _major_gap(clause, majors):
    """A substring of a discipline name is not an independently verified restriction."""
    if "专业" not in clause:
        return False
    if re.fullmatch(r"(?:所学)?专业(?:要求)?[:为]?(?:无|不限|不限制|无要求)|不限专业", clause):
        return False
    match = re.search(r"(?:所学)?专业(?:(?:要求|必须|须|需|仅限|限)(?:是|为|:|限于|属于)*|"
                      r"(?:是|为|:|限于|属于)+)(.+)$", clause)
    if match:
        raw = match[1]
    else:
        match = re.search(r"(?:^|任职要求|任职资格|仅招|仅限|限于|(?<!不)限|要求|须为|面向|届)"
                          r"[:为]?([^:()]{1,90}?)专业", clause)
        if not match:
            return False
        raw = match[1]
        if re.match(r"(?:服务|辅导|调研|统计(?!学)|对接|协助|负责|指导|培训|招聘服务对象)", raw):
            return False
        if _optional(clause[:match.start()], clause[match.end():]):
            return False
        raw = re.sub(r"^.*(?:届|要求|资格|仅限|只限|限于|须为|面向|限)[:为]?", "", raw)
    if re.fullmatch(r"(?:不限|无要求|无)|.{1,90}(?:优先|优选|更佳|加分|可选)", raw):
        return False
    listed = {_norm(m.removesuffix("专业")) for m in re.split(r"[、/或]", raw)}
    return not majors or listed != majors


_UNSUPPORTED = {
    "政治面貌": r"(?:中共(?:预备)?党员|党员|共青团员|政治面貌)",
    "年龄": r"(?:年龄(?:要求)?|(?:\d{1,3}|[一二三四五六七八九十]{1,4})周?岁|(?:19|20)\d\d年(?:以后|之前|后|前)出生)",
    "证照": r"(?:驾驶证|驾照|资格证书?|执照|职业证书|(?:持有|取得|持有有效|持)[^:]{1,15}证书?)",
    "工作或实习经历": r"(?:(?:\d{1,2}(?:\.\d{1,2})?|[半一二两三四五六七八九十]{1,3})(?:年|个?月)"
                       r"[^:]{0,15}(?:经验|工作|实习|从业|经历)|(?:工作|实习|从业)(?:经验|经历|年限))",
    "其他硬性要求": r"(?<!非)全日制|学生干部|户籍|生源地|国籍",
}


def _unsupported(clause):
    """Detect remaining mandatory signals without collecting sensitive profile data."""
    marked = False
    for label, pattern in _UNSUPPORTED.items():
        for before, term, after in _contexts(pattern, clause):
            if label == "证照" and re.fullmatch(
                    r"(?:取得|持有)(?:(?:大学)?英语[四六46]级|cet[-‐‑]?[46])证书", term):
                # Accounted for by the structured English requirement below.
                continue
            if re.search(r"(?:服务|协助|辅导|调研|统计|对接|指导|培训|服务对象[:为]?|无|无需|不要求)"
                         r"(?:有|具备|相关|任何|取得|通过|为)?$", before):
                continue
            if (before.endswith("为") and re.match(r".{0,12}提供(?:招聘|就业|培训|咨询)?服务", after)
                    or before.endswith("非") and re.match(r"(?:也可|亦可|也能|可申请)", after)):
                continue
            if re.match(r"(?:[:为]?(?:无要求|不限制|无硬性要求)|(?:\d{1,3}周?岁)?"
                        r"(?:以下|以上|以内|及以下|及以上)?者?优先)", after):
                continue
            yield label
            marked = True
            break
    if marked:
        return
    # A mandatory predicate not understood by one of the structured parsers
    # must not become consent merely because the minimum degree happened to match.
    for marker in re.finditer(r"(?<![无不非])(?:必须|须|需(?:要)?|务必|仅限|只限|限于|必备|"
                              r"要求(?=具备|取得|持有|通过|熟练|掌握|有|能够|不少于|达到))", clause):
        value = clause[marker.end():]
        # Form completeness is checked against the actual displayed education
        # by webforms._education_notice. It is not a degree threshold.
        if re.fullmatch(r"(?:完整|全部|逐条)(?:填写|列出|提供)(?:教育经历|教育背景|学历经历)", value):
            continue
        if re.fullmatch(r"[:为是]*(?:具备|持有|通过|达到|取得|考过|学历|学位|不低于|至少){0,3}"
                        r"(?:本科|硕士(?:研究生)?|博士(?:研究生)?|学士|研究生|大专|专科|高中|中专|"
                        r"(?:大学)?英语[四六46]级|cet[-‐‑]?[46]|20\d\d届)"
                        r"(?:及以上|以上|学历|学位|证书|毕业生?|学生|通过|优先){0,3}", value):
            continue
        if value.endswith("专业") or clause.endswith("专业", 0, marker.start()):
            continue
        yield "其他硬性要求"
        return


def notice_checks(job, text):
    """Flag hard clauses not accounted for by the reviewed facts. Never infer eligibility.

    Reuse this check on the actual vacancy description, not applicant form values.
    Unsupported thresholds stay with the reviewer, even when the level itself matches.
    """
    req = job.get("requirements")
    req = req if isinstance(req, dict) else {}
    minimum = _degree(req.get("min_degree"))
    majors = req.get("majors")
    majors = {_norm(m) for m in majors} if isinstance(majors, list) else set()
    years = req.get("graduation_years")
    years = {y for y in years if type(y) is int} if isinstance(years, list) else set()
    flags = set()
    for clause in _clauses(text):
        if _closed_clause(clause):
            flags.add("开放状态")
        for y, m, d in re.findall(r"(?:申请|投递|报名|招聘)?截止(?:时间|日期)?[:为至到]*"
                                  r"(20\d\d)[年./-](\d{1,2})[月./-](\d{1,2})", clause):
            try:
                deadline = date(int(y), int(m), int(d))
                if deadline < date.today() or deadline.isoformat() != job.get("deadline"):
                    flags.add("截止日期")
            except ValueError:
                flags.add("截止日期")
        degree = r"博士(?:研究生)?|硕士(?:研究生)?|研究生|本科|学士|大专|专科|高中|中专"
        for before, level, after in _contexts(degree, clause):
            if re.search(r"(?:服务|辅导|调研|统计|对接|协助|负责|培训|指导|^为)$", before):
                continue
            exclusive = re.search(r"(?:仅|只)(?:限|招[聘收]?|接受|面向)[:为]*$", before)
            if (not before and not after or
                    exclusive or re.search(r"(?:要求|学历|学位|必须|须|需|需要|具备|取得|持有|达到|"
                                           r"最低|至少|不低于|全日制|面向|招聘对象)[:为是]*$", before)
                    or re.match(r"(?:及?以上|或以上|起|学历|学位|毕业生?|及以下|及更高)", after)):
                if (_degree(level) is None or _degree(level) != minimum
                        or re.match(r"及以下", after)
                        or exclusive and not re.match(r"(?:及|或)?以上", after)):
                    flags.add("学历")
        english = r"(?:大学)?英语[四六46]级|cet[-‐‑]?[46](?!\d)|(?:大学英语|英语)?四六级|[四六]级"
        for before, level, after in _contexts(english, clause):
            if (not before and not after or re.search(
                    r"(?:必须|需|须|要求|至少|达到|通过|取得|持有|考过|英语|英语水平|外语|不低于)[:为]*$", before)
                    or re.match(r"(?:通过|及以上|合格|必备|证书|成绩|分数|达标|至少|(?:不能|不得|不)低于|[≥>:]*\d)", after)):
                need = 4 if re.search("[四4]", level) else 6
                if (_cet(req.get("english")) != need or re.search(r"\d{2,3}|分以上|分数线", after)
                        or "四六级" in clause):
                    flags.add("英语等级或分数")
        cohort = r"(?<!\d)(?:20\d\d[届年]?[、/和或至到~–—-]){0,8}20\d\d(?:届|年毕业)"
        for before, period, after in _contexts(cohort, clause):
            if not re.search(r"(?:服务|辅导|调研|统计|对接)$", before):
                if not years or years != _years(period) or re.match(r"及[以之][前后]", after):
                    flags.add("毕业届别")
        if _major_gap(clause, majors):
            flags.add("专业")
        flags.update(_unsupported(clause))
    return ["核对公告中未录全或不一致的条件 " + flag for flag in sorted(flags)]


def _independent_checks(job, requirements):
    """Standalone listing fields are independent evidence, not fallback defaults."""
    for field, key in (("degree", "min_degree"), ("cohort", "graduation_years"), ("major", "majors")):
        value = job.get(field)
        if not value:
            continue
        value = re.sub(r"\s+", "", unicodedata.normalize("NFKC", value))
        target = requirements.get(key)
        if re.fullmatch(r"(?:学历|专业|届别)?不限|不限(?:学历|专业|届别)", value):
            agrees = target is None
        elif re.fullmatch(r"[^,;、/]+(?:优先|更佳|加分)", value):
            continue
        elif field == "degree":
            level = _degree(re.sub(r"(?:(?:及|或)?以上)?(?:学历|学位)?$", "", value))
            agrees = level is not None and level == _degree(target)
        elif field == "cohort":
            actual = _years(value)
            agrees = (bool(actual) and isinstance(target, list) and all(type(y) is int for y in target)
                      and actual == set(target) and not re.search(r"除外|不招|非|以前|以后|之前|之后", value))
        else:
            listed = {_norm(x.removesuffix("专业")) for x in re.split(r"[,;、/或]", value)}
            agrees = isinstance(target, list) and listed == {_norm(m) for m in target}
        if not agrees:
            yield "核对独立字段与硬性要求 " + field


def screen(profile, job):
    """Screen confirmed facts. Eligibility is neither authority nor a receipt."""
    reject, review, preferences = [], [], []
    if job.get("open") is False:
        reject.append("岗位已关闭")
    if "open" in job and type(job["open"]) is not bool:
        review.append("核实开放状态")
    if job.get("deadline"):
        try:
            if date.fromisoformat(job["deadline"]) < date.today():
                reject.append("申请已截止")
        except (ValueError, TypeError):
            review.append("核实截止日期")
    if not all(job.get(k) for k in ("company", "title", "city", "jd")):
        review.append("补全官网岗位信息")
    try:
        if _platform(_url(job.get("url")).hostname):
            review.append("核实雇主官网入口")
    except ValueError:
        review.append("核实岗位链接")
    requirements = job.get("requirements")
    # A manually structured requirement must not silently override contradictory public text.
    for field, suffix in (("major", "(?:专业|方向|类)?"), ("degree", "(?:学历)?"),
                          ("graduation_year", "(?:届|年)(?:毕业生?)?")):
        if profile.get(field) and excluded_text(job.get("jd", ""), profile[field], suffix):
            review.append("核对公告中的排除条件 " + field)
    if not isinstance(requirements, dict):
        review.append("从官网核实硬性条件")
    else:
        if not requirements and not (job.get("employer_reviewed") and job.get("open") is True):
            review.append("需明确核对官网开放且无硬性条件")
        discrepancies = notice_checks(job, job.get("jd", ""))
        discrepancies.extend(_independent_checks(job, requirements))
        review.extend(discrepancies)
        for field, target in requirements.items():
            met = _condition(profile, field, target)
            if met is None:
                review.append("硬性条件待核实 " + field)
            elif not met and not discrepancies:
                reject.append("硬性条件未满足 " + field)
    preferred = job.get("preferred")
    if isinstance(preferred, dict):
        for field, target in preferred.items():
            met = _condition(profile, field, target)
            preferences.append(("满足优先项 " if met else "优先项未匹配或待核实 ") + field)

    wanted = profile.get("preferences") or {}
    desc = _norm(" ".join(str(job.get(k, "")) for k in (
        "company", "title", "city", "location", "jd", "industry", "company_type")))
    if any(_norm(s) and _norm(s) in desc for s in wanted.get("exclude") or []):
        reject.append("命中用户排除词")
    for key, field in (("cities", "city"), ("industries", "industry"), ("roles", "title"),
                       ("locations", "location"), ("company_types", "company_type")):
        values = wanted.get(key)
        if values and not any(_norm(s) in _norm(job.get(field, "")) for s in values):
            preferences.append("与求职偏好不符或缺少信息 " + key)
    if wanted.get("travel") is False and job.get("travel") is True:
        review.append("出差意愿不符")
    if wanted.get("salary") and (type(job.get("salary")) is not int or
                                 job["salary"] < wanted["salary"]):
        preferences.append("月薪低于期望或未披露")
    if job.get("legacy_collision"):
        review.append("旧版编号存在碰撞风险，请核对来源与原始编号")
    if job.get("conflicts"):
        review.insert(0, "不同来源的岗位事实冲突，请重新核对官网")
    return {"status": "review" if job.get("conflicts") else "rejected" if reject else "review" if review else "eligible",
            "reasons": reject + review, "preferences": preferences,
            "optional": job.get("optional", [])}


def _matches(job, filters):
    for field, target in filters.items():
        if field in ("city", "industry", "company_type", "title", "keyword"):
            values = target if isinstance(target, list) else [target]
            text = job.get(field, "") if field != "keyword" else " ".join(
                job[k] for k in ("company", "title", "jd"))
            if not any(_norm(word) in _norm(text) and not excluded_text(
                    text, word, "市?" if field == "city" else "") for word in values):
                return False
        elif field == "published_since":
            if not job.get("published") or date.fromisoformat(
                    job["published"]) < date.fromisoformat(target):
                return False
        else:
            req = job.get("requirements")
            key = {"degree": "min_degree", "major": "majors",
                   "graduation_year": "graduation_years"}[field]
            if not isinstance(req, dict) or (key in req and
                    _condition({field: target}, key, req[key]) is not True):
                return False
    return True


class _Listings(HTMLParser):
    """Collect only public role detail links and structured JobPosting blocks."""

    def __init__(self, url):
        super().__init__()
        self.url = url
        self.platform = _platform(_url(url).hostname)
        self.href = self.script = None
        self.items = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and attrs.get("type") == "application/ld+json":
            self.script = []
        if tag == "a" and self.platform:
            self.href = urljoin(self.url, attrs.get("href") or "")
            self.text = []

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)
        if self.href:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            try:
                link = _url(self.href)
                if (_platform(link.hostname) == self.platform and
                        re.fullmatch(SITES[self.platform][1], link.path)):
                    title = " ".join("".join(self.text).split())
                    # Drop tracking parameters and fragment from listing URLs.
                    self.items.append({"url": link._replace(query="", fragment="").geturl(),
                                       "title": "" if title.startswith("查看详情") else title})
            except ValueError:
                pass
            self.href = None
        if tag == "script" and self.script is not None:
            try:
                self._schema(json.loads("".join(self.script)))
            except ValueError:
                pass
            self.script = None

    def _schema(self, node):
        if isinstance(node, list):
            for item in node:
                self._schema(item)
        if not isinstance(node, dict):
            return
        if node.get("@type") == "JobPosting":
            def field(obj, key):
                return obj.get(key, "") if isinstance(obj, dict) else ""
            place = node.get("jobLocation")
            cities = [field(field(p, "address"), "addressLocality")
                      for p in (place if isinstance(place, list) else [place])]
            self.items.append({
                "url": urljoin(self.url, node.get("url") or self.url),
                "title": node.get("title", ""),
                "company": field(node.get("hiringOrganization"), "name"),
                "city": "/".join(c for c in cities if isinstance(c, str)),
                "jd": re.sub("<[^>]+>", " ", node.get("description", "")),
                "published": str(node.get("datePosted", ""))[:10],
            })
        for key in ("@graph", "itemListElement", "item"):
            if key in node:
                self._schema(node[key])


class _DirectOnly(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("请改用公开最终地址")


def _read(url):
    session040.check_online("library", "local")
    host = _url(url).hostname
    if _platform(host) == "锦鲤求职":
        raise ValueError("该来源仅支持本人合法取得的数据文件或公开索引")
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError("仅允许公开网络源")
    request = Request(url, headers={"User-Agent": "CampusApply/0.4.1-alpha (public job search)"})
    with build_opener(_DirectOnly()).open(request, timeout=12) as response:
        payload = response.read(2_000_001)
        if len(payload) > 2_000_000:
            raise ValueError("页面过大")
        return payload.decode("utf-8-sig")


def _path(obj, path):
    if path:
        for key in path.split("."):
            obj = obj[key]
    return obj


class _Batch(list):
    def __init__(self, rows, *, more=None, links_only=False):
        super().__init__(rows)
        self.more = more
        self.links_only = links_only


def _more(source, raw, n):
    """Read boolean or page-count signals, never follow an untrusted next URL."""
    if not isinstance(raw, dict):
        if "has_more_path" in source or "total_pages_path" in source:
            raise ValueError("无法读取分页信息")
        return None
    signals = []
    parent = (source.get("items_path") or "").rpartition(".")[0]
    containers = [raw, _path(raw, parent)] if parent else [raw]
    containers.extend(obj["pagination"] for obj in containers[:]
                      if isinstance(obj, dict) and isinstance(obj.get("pagination"), dict))
    for param, names in (("has_more_path", ("has_more", "hasMore", "hasNextPage")),
                         ("total_pages_path", ("total_pages", "totalPages"))):
        values = ([_path(raw, source[param])] if param in source else
                  [obj[k] for obj in containers if isinstance(obj, dict) for k in names if k in obj])
        for value in values:
            if param == "has_more_path" and type(value) is bool:
                signals.append(value)
            elif param == "total_pages_path" and type(value) is int and value >= 0:
                signals.append(n < value)
            else:
                raise ValueError("分页字段类型错误")
    if len(set(signals)) > 1:
        raise ValueError("分页信号不一致")
    return signals[0] if signals else None


def _page(source, n):
    if "pages" in source:
        pages = source["pages"]
        if n > len(pages):
            return []
        raw = pages[n-1]
    else:
        url = source["url"].replace("{page}", str(n))
        platform = source.get("platform")
        if platform in SITES and _platform(_url(url).hostname) != platform:
            raise ValueError("来源域名不符")
        payload = _read(url)
        if payload.lstrip().startswith("<"):
            parser = _Listings(url)
            parser.feed(payload)
            parser.close()
            if not parser.items:
                raise ValueError("未识别公开岗位，请手动导入或检查分页")
            return _Batch(parser.items, links_only=bool(parser.platform) and
                          all(set(row) <= {"url", "title"} for row in parser.items))
        raw = json.loads(payload)
    rows = _path(raw, source.get("items_path"))
    if not isinstance(rows, list):
        raise ValueError("检查 items_path，必须定位到数组")
    fields = source.get("fields")
    if fields:
        if not isinstance(fields, dict) or not all(isinstance(p, str) for p in fields.values()):
            raise ValueError("字段映射须为路径字典")
        mapped = []
        for item in rows:
            try:
                mapped.append({key: _path(item, path) for key, path in fields.items()})
            except (TypeError, KeyError, IndexError):
                # Keep its position for the coverage report without losing valid neighbours.
                mapped.append(None)
        rows = mapped
    return _Batch(rows, more=_more(source, raw, n) if "url" in source else None)


def search(db, source, pages=1, *, checkpoint=None):
    """Resume a numbered public feed. An exhausted feed restarts at its head."""
    if not isinstance(source, dict) or ("pages" in source) == ("url" in source):
        raise ValueError("请指定且仅指定一种来源 url 或 pages")
    if type(pages) is not int or not 1 <= pages <= 20:
        raise ValueError("每轮最多读取 20 页")
    filters = source.get("filters", {})
    if not isinstance(filters, dict) or set(filters) - {
            "keyword", "city", "title", "industry", "company_type", "degree",
            "graduation_year", "major", "published_since"}:
        raise ValueError("不支持的筛选字段")
    if "published_since" in filters:
        date.fromisoformat(filters["published_since"])
    if "pages" in source and not isinstance(source["pages"], list):
        raise ValueError("pages 必须为数组")
    if "url" in source:
        session040.require_online(db, public=True)
        if not isinstance(source["url"], str):
            raise ValueError("url 必须为字符串")
        host = _url(source["url"].replace("{page}", "1")).hostname
        if _platform(host) == "锦鲤求职":
            raise ValueError("锦鲤求职请使用公开索引或本人合法取得的结果文件")
    if type(source.get("resume_stalled", False)) is not bool:
        raise ValueError("resume_stalled 只接受布尔值")
    key = hashlib.sha256(_json({k: v for k, v in source.items()
                                if k not in {"reset", "resume_stalled"}}).encode()).hexdigest()
    saved = db.execute("SELECT page,last_digest FROM search_cursors WHERE source=?", (key,)).fetchone()
    n, prev = saved if saved and not source.get("reset") else (1, None)
    # Row counts on the response are per call. The nested coverage spans the
    # entire numbered scan, including pages committed by an earlier process.
    coverage = dict(rows=0, valid=0, invalid=0, filtered=0, issues=[])
    if prev and prev.startswith("{"):
        cursor = json.loads(prev)
        coverage, prev = cursor["coverage"], cursor["recent"]
    elif n != 1:
        # A pre-upgrade cursor has no record of prior parse failures.
        coverage["prior_unknown"] = True
    stats = dict(_stats(), pages=0, filtered=0, next_page=n, source_id=key[:12], exhausted=False,
                 pagination_end=False, complete=False, coverage=coverage)
    delay = source.get("interval_seconds", 1)
    if type(delay) is not int or not 1 <= delay <= 3600:
        raise ValueError("请求间隔须为 1 至 3600 秒")
    # Old cursors contain a single digest. Retain a short window across runs
    # so a fixed or alternating endpoint cannot keep a worker polling forever.
    recent = prev.split(",") if prev else []
    if recent and recent[0] == "paused":
        if not source.get("resume_stalled"):
            return dict(stats, ids=[], error="PaginationStalled", resume_required=True)
        recent.clear()
    seen = {}
    for index in range(pages):
        if index and "url" in source:
            time.sleep(delay)
        try:
            batch = _page(source, n)
            digest = hashlib.sha256(_json(batch).encode()).hexdigest()
        except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError,
                RecursionError) as exc:
            stats["error"] = type(exc).__name__
            break
        for row_number, item in enumerate(batch, 1):
            coverage["rows"] += 1
            reason = "检查字段映射和记录类型"
            try:
                if not isinstance(item, dict):
                    raise ValueError("岗位须为对象")
                reason = "检查岗位文本字段、日期与公开 HTTPS 链接"
                job = _clean({**item, "platform": source.get("platform", item.get("platform", ""))})
                reason = "检查筛选字段与岗位身份冲突"
                selected = _matches(job, filters)
                if "url" in source:
                    # A network feed is never the person who reviewed employer facts.
                    job.pop("source_url", None)
                    if isinstance(job.get("requirements"), dict):
                        # It may invalidate old facts but cannot assert eligibility.
                        observe(db, job, structured_only=True)
                    for key_to_drop in ("requirements", "preferred", "optional"):
                        job.pop(key_to_drop, None)
                if not selected:
                    observe(db, job)
                    stats["filtered"] += 1
                    coverage["filtered"] += 1
                    coverage["valid"] += 1
                    continue
                kind, jid = _store(db, job)
            except (ValueError, TypeError, AttributeError):
                stats["invalid"] += 1
                coverage["invalid"] += 1
                # Never log row contents or exception text from external data.
                if len(coverage["issues"]) < 10:
                    coverage["issues"].append(dict(page=n, row=row_number, reason=reason))
                continue
            coverage["valid"] += 1
            stats[kind] += 1
            seen[jid] = None
        stats["pages"] += 1
        more = getattr(batch, "more", None)
        numbered = "{page}" in source.get("url", "")
        if "pages" in source:
            end = n >= len(source["pages"])
        elif more is not None:
            end = not more
        else:
            end = not batch or not numbered
        repeated = digest in recent
        recent = (recent + [digest])[-4:]
        # A static link index has no trustworthy page contract. Keep its
        # short scan window, but advance the cursor instead of losing page 3.
        window = not end and repeated and getattr(batch, "links_only", False)
        stalled = ("url" in source and not end and (not numbered or
                   (len(recent) == 4 and recent[:2] == recent[2:] and more is None)
                   or n >= 1000))
        prev, n = (None, 1) if end else (",".join(recent), n + 1)
        if stalled:
            prev = "paused"
            stats.update(error="PaginationStalled", resume_required=True)
        elif window:
            stats["warning"] = "静态链接重复，本轮探测已用完，需从下一页续查"
        elif not end and repeated:
            stats["warning"] = "分页有重复，仍在有界续查"
        coverage["parse_ratio"] = coverage["valid"] / coverage["rows"] if coverage["rows"] else None
        cursor = None if end else _json(dict(coverage=coverage, recent=prev))
        db.execute("INSERT OR REPLACE INTO search_cursors VALUES(?,?,?)", (key, n, cursor))
        if checkpoint:
            # CLI commits each successful page before the next network wait.
            checkpoint()
        stats.update(exhausted=end or window, pagination_end=end, next_page=n,
                     complete=end and not coverage["invalid"] and not coverage.get("prior_unknown"))
        if end or window or stalled:
            break
    return dict(stats, ids=list(seen))
