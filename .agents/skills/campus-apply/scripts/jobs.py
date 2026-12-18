"""Read public listings, resolve stable job IDs and screen structured facts.

Functions share the caller's SQLite transaction. Only search with an explicit
HTTPS source does network I/O. Neither listing text nor its URLs grant consent.
"""
import hashlib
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
            and not re.search(r"已关闭|已截止|已结束|已下线|停止招聘", job.get("jd", "")))


def observe(db, job, *, structured_only=False):
    """A filtered result may still invalidate an existing approval. Never add a lead here."""
    matches, _ = _exact(db, job)
    if len(matches) != 1:
        return False
    jid = matches.pop()
    old = get(db, jid)
    old.pop("id")
    if structured_only and ("requirements" not in old or old["requirements"] == job.get("requirements")):
        return False
    a, b = _keys(old), _keys(job)
    if any(a[i] and b[i] and a[i] != b[i] for i in (0, 3)):
        return False
    if not _disagrees(old, job) or job in old.get("conflicts", []) or _previous_lead(old, job):
        return False
    old.setdefault("conflicts", []).append(job)
    db.execute("UPDATE jobs SET body=? WHERE id=?", (_json(old), jid))
    return True


def _store(db, job, *, binding=None, reviewed=False):
    company, title, city, code = _keys(job)
    matches, links = _exact(db, job)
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
        need = _norm(target)
        actual = _norm(profile.get("english") or "")
        if need and actual and need == actual:
            return True
        if need in ("cet4", "cet6") and actual in ("cet4", "cet6"):
            return int(actual[-1]) >= int(need[-1])
    return None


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
        for field, target in requirements.items():
            met = _condition(profile, field, target)
            if met is None:
                review.append("硬性条件待核实 " + field)
            elif not met:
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
    host = _url(url).hostname
    if _platform(host) == "锦鲤求职":
        raise ValueError("该来源仅支持本人合法取得的数据文件或公开索引")
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError("仅允许公开网络源")
    request = Request(url, headers={"User-Agent": "CampusApply/0.2.1 (public job search)"})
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
            return parser.items
        raw = json.loads(payload)
    rows = _path(raw, source.get("items_path"))
    if not isinstance(rows, list):
        raise ValueError("检查 items_path，必须定位到数组")
    fields = source.get("fields")
    if fields:
        return [{key: _path(item, path) for key, path in fields.items()} for item in rows]
    return rows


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
        if not isinstance(source["url"], str):
            raise ValueError("url 必须为字符串")
        host = _url(source["url"].replace("{page}", "1")).hostname
        if _platform(host) == "锦鲤求职":
            raise ValueError("锦鲤求职请使用公开索引或本人合法取得的结果文件")
    key = hashlib.sha256(_json({k: v for k, v in source.items() if k != "reset"}).encode()).hexdigest()
    saved = db.execute("SELECT page,last_digest FROM search_cursors WHERE source=?", (key,)).fetchone()
    n, prev = saved if saved and not source.get("reset") else (1, None)
    stats = dict(_stats(), pages=0, filtered=0, next_page=n, exhausted=False)
    seen = {}
    for index in range(pages):
        if index and "url" in source:
            time.sleep(1)
        try:
            batch = _page(source, n)
            digest = hashlib.sha256(_json(batch).encode()).hexdigest()
        except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError,
                RecursionError) as exc:
            stats["error"] = type(exc).__name__
            break
        for item in batch:
            try:
                job = _clean({**item, "platform": source.get("platform", item.get("platform", ""))})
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
                    continue
                kind, jid = _store(db, job)
            except (ValueError, TypeError, AttributeError):
                stats["invalid"] += 1
                continue
            stats[kind] += 1
            seen[jid] = None
        stats["pages"] += 1
        end = (("url" in source and (not batch or digest == prev or "{page}" not in source["url"]))
               or ("pages" in source and n == len(source["pages"])))
        prev, n = (None, 1) if end else (digest, n + 1)
        db.execute("INSERT OR REPLACE INTO search_cursors VALUES(?,?,?)", (key, n, prev))
        if checkpoint:
            # CLI commits each successful page before the next network wait.
            checkpoint()
        stats.update(exhausted=end, next_page=n)
        if end:
            break
    return dict(stats, ids=list(seen))
