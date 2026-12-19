"""Offline plans, isolated browser policy and opt-in form adapters."""

from contextlib import contextmanager
from email import policy as mime_policy
from email.parser import BytesParser
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import parse_qsl, unquote, urlsplit

import resume
import session040


_LABELS = {
    "姓名": "name", "真实姓名": "name", "手机": "phone", "手机号": "phone",
    "联系电话": "phone", "邮箱": "email", "电子邮箱": "email", "学历": "degree",
    "最高学历": "degree", "专业": "major", "所学专业": "major", "毕业年份": "graduation_year",
    "英语水平": "english", "技能": "skills", "个人介绍": "tailored", "自我评价": "tailored",
}
_SOURCES = set(_LABELS.values()) | {"gpa", "education", "internships", "projects",
                                    "awards", "certificates"}
_MIMES = {".pdf": "application/pdf",
          ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
_SUBMITTED = {"已投递", "投递成功", "已提交", "已完成的投递", "Submitted", "Application received"}

# Only public scripts, styles and fonts. These hosts never receive a portal session.
_CDN = {"beisen": {"acdn.bstatics.com"},
        "moka": {"static-ats.mokahr.com"},
        "feishu": {"lf-package-cn.feishucdn.com", "lf3-cdn-tos.bytescm.com"}}


def _require(test, reason):
    if not test:
        raise ValueError(reason)


def _origin(url):
    _require(isinstance(url, str) and re.fullmatch(r"https://[!-~]+", url)
             and "\\" not in url, "需要明确的 HTTPS 官网地址")
    parts = urlsplit(url)
    _require(not re.search(r"(?i)[?#&/][^?#&/=]*(token|secret|password|ticket|session|"
                           r"cookie|signature|auth|api[-_]?key|email|phone)[^?#&/=]*=",
                           unquote(url)), "不要在页面链接中放入凭据或个人资料")
    _require(parts.netloc == parts.hostname and re.fullmatch(
        r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}", parts.netloc),
        "仅支持标准 HTTPS 域名，禁止凭据、IP 或额外端口")
    return parts.netloc


def _tenant(url):
    """Recognize explicit tenant prefixes, without decoding ambiguous separators."""
    parts = urlsplit(url)
    path = parts.path
    _require(not re.search(r"//|(?:^|/)\.{1,2}(?:/|$)|[;]|%(?:2e|2f|5c|25)", path, re.I),
             "官网路径存在歧义，请本人确认")
    namespaces = r"/(?:campus-recruitment|social-recruitment|tenants?|compan(?:ies|y)|orgs?|employers?)"
    prefix = re.match(namespaces + r"/[a-zA-Z0-9_-]{1,100}(?=/|$)", path)
    remainder = path[prefix.end():] if prefix else path
    _require(not re.search(namespaces + r"(?:/|$)", unquote(remainder), re.I),
             "无法明确官网租户")
    _require(not re.search(r"(?:^|[?&#;])(?:tenant|company|org|employer)(?:_?id|_?code)?=",
                           unquote(parts.query + "#" + parts.fragment), re.I),
             "不支持通过参数选择企业的共享地址")
    return prefix[0] if prefix else ""


def target_url(job, form):
    """A reviewed form may have a different path on the exact same origin."""
    url = form.get("url", job["url"])
    _require(_origin(url) == _origin(job["url"]), "申请页与职位不在同一来源")
    _require(_tenant(job["url"]) == _tenant(url), "禁止跨招聘租户或丢失租户标识")
    return url


def _write_target(source, action, mode, code):
    """Small positive grammar; a matching endpoint still needs a reviewed form and payload."""
    target_url({"url": source}, {"url": action})
    _require(not (_origin(source) == "greenhouse.io" or _origin(source).endswith(".greenhouse.io")),
             "Greenhouse 仅支持读取公开线索")
    prefix = _tenant(source)
    _require(prefix or _origin(source) not in {"app.mokahr.com", "jobs.feishu.cn"},
             "共享招聘站点未提供可绑定的租户路径，请本人处理")
    _require(not any(c in action for c in "?#%"), "不支持含参数、片段或编码的提交接口")
    path = urlsplit(action).path[len(prefix):]
    path = re.sub(r"^/api(?:/v[1-9][0-9]?)?(?=/)", "", path)
    if mode == "apply":
        role = re.fullmatch(r"/(?:jobs?|positions?)/([a-zA-Z0-9_-]{1,100})/apply/?", path)
        _require(re.fullmatch(r"/(?:apply|submit|applications?/submit|submit-application)/?", path)
                 or role and role[1] == code, "无法确认该接口仅用于当前职位申请，请本人处理")
    else:
        _require(mode == "center" and re.fullmatch(r"/(?:resume|profile|curriculum)/save/?", path),
                 "个人中心只允许明确的简历保存接口")


def _binding(job, form, preview):
    # Captures the reviewed endpoint, account, role, control mappings, values and file digests.
    # Local choice counts are checked independently before and after final confirmation.
    bound = {k: v for k, v in preview.items() if k not in {"write_binding", "local_choices"}}
    return sha256(json.dumps([job, form, bound], sort_keys=True).encode()).hexdigest()


def _validate_write(job, form, preview, mode):
    _write_target(job["url"], form["action"], mode, form["code"])
    _require(preview.get("write_binding") == _binding(job, form, preview),
             "官网、职位、提交接口、字段或附件与预演不同，请重新核对并授权")
    names = [f["name"] for f in (form["fields"] | form.get("files", {})).values()]
    _require(all(re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_.\[\]-]{0,99}", n)
                 and not re.search(r"(?:^|[.\[])(?:_?method|action|operation|command|intent|op|"
                                   r"tenant|(?:company|job|position|tenant|employer|org)_?(?:id|code)|"
                                   r"delete|withdraw|cancel|password|token)(?:$|[\].])", n, re.I)
                 for n in names) and len({n.casefold() for n in names}) == len(names),
             "不支持有歧义、涉及操作控制或身份切换的字段")


def _platform(url):
    host = urlsplit(url).hostname or ""
    for suffix, name in (("zhiye.com", "beisen"), ("beisen.com", "beisen"), ("beisen.cn", "beisen"),
                         ("mokahr.com", "moka"), ("jobs.feishu.cn", "feishu")):
        if host == suffix or host.endswith("." + suffix):
            return name
    return "generic"


def education_level(*clues):
    """Field wording takes precedence over position in a filtered education list."""
    levels = {level for clue in clues if (level := resume._level(str(clue)))}
    if len(levels) > 1:
        raise ValueError("教育栏学历标识不一致，请核对")
    return next(iter(levels), None)


def _value(profile, source, tailored):
    if source == "tailored":
        return tailored.strip()
    root, *parts = source.split(".")
    if root.startswith("education@"):
        level = int(root.split("@")[1])
        matches = [r for r in profile.get("education", []) if resume._level(r.get("degree", "")) == level]
        return matches[0].get(parts[0], "") if len(matches) == 1 and len(parts) == 1 else ""
    _require(root in _SOURCES, "不支持此资料字段")
    val = profile.get(root)
    for part in parts:
        if isinstance(val, list) and part.isdecimal() and int(part) < len(val):
            val = val[int(part)]
        elif isinstance(val, dict):
            val = val.get(part)
        else:
            return ""
    if isinstance(val, list) and all(isinstance(x, str) for x in val):
        return "、".join(val)
    return str(val).strip() if type(val) in (str, int, float) else ""


def _document(spec):
    # Never send the local path to the site. Bind the exact bytes to the preview.
    _require(re.fullmatch(r"[0-9a-f]{64}", spec.get("sha256", "")), "缺少附件摘要")
    path = Path(spec["path"])
    _require(not str(path).startswith(("\\\\", "//")) and path.is_absolute()
             and not path.is_symlink(), "请指定本地附件绝对路径")
    ext = path.suffix.lower()
    _require(ext in _MIMES and path.is_file(), "仅支持本地 PDF、DOCX")
    with path.open("rb") as stream:
        data = stream.read(10 * 1024**2 + 1)
    _require(0 < len(data) <= 10 * 1024**2, "附件过大或为空")
    digest = sha256(data).hexdigest()
    _require(spec.get("sha256") == digest, "附件摘要不匹配")
    meta = dict(name=path.name, size=len(data), sha256=digest)
    return meta, dict(name=path.name, mimeType=_MIMES[ext], buffer=data)


def plan(profile, job, tailored, form):
    """Map only explicit keys and recognized labels. Never invent a required value."""
    if isinstance(form, dict) and "adapter" in form:
        import portals
        return portals.plan(profile, job, tailored, form)
    original = profile
    profile = resume.display_profile(original)
    allowed = {"channel", "url", "action", "account", "company", "city", "title", "code",
               "job_code", "form", "submit", "fields", "files", "history"}
    _require(isinstance(form, dict) and not form.keys() - allowed,
             "请仅使用已定义的表单配置字段")
    history = form.get("history", {})
    _require(isinstance(history, dict) and not history.keys() - {
        "url", "loaded", "count", "row", "title", "city", "job_code", "status", "reference"
    }, "请核对历史记录配置")
    for url in (form.get("url"), form.get("action"), history.get("url")):
        if url is not None:
            target_url(job, {"url": url})
    fields, files = form["fields"], form.get("files", {})
    _require(isinstance(fields, dict) and fields and isinstance(files, dict)
             and not (fields.keys() & files.keys()), "需要独立的字段映射和附件映射")
    values, documents, missing, levels = {}, {}, [], {}
    for key, field in fields.items():
        _require(isinstance(field, dict) and not field.keys() - {
            "selector", "name", "source", "required", "max_length", "options"
        }, "请核对字段映射")
        source = field.get("source", _LABELS.get(key, key))
        if (source == "manual" or any(resume.third_party(str(part)) for part in
                                     (key, field.get("selector", ""), field.get("name", "")))):
            missing.append(key)
            continue
        if source.startswith("education.") or source.startswith("education@") or source in ("degree", "major", "gpa"):
            level = education_level(key, field.get("name", ""), field.get("selector", ""))
            if source.startswith("education@"):
                declared = int(source.split(".")[0].split("@")[1])
                _require(declared in range(1, 5) and (not level or declared == level), "教育映射与标签不符")
                level = declared
            if level:
                levels[key] = level
                source = f"education@{level}.{source.split('.')[-1]}"
        value = _value(profile, source, tailored)
        if (key in levels and not value) or not resume.permitted_text(original, value):
            missing.append(key)
            continue
        if not value and not field.get("required", False):
            continue
        if (not value or len(value.encode("utf-16-le")) // 2 > field.get("max_length", 10000)
                or ("options" in field and value not in field["options"])):
            missing.append(key)
        else:
            values[key] = value
    for key, file in files.items():
        _require(isinstance(file, dict) and not file.keys() - {
            "selector", "name", "path", "sha256", "required"
        }, "请核对附件配置")
        if not file.get("path") and not file.get("required", True):
            continue
        try:
            documents[key], _ = _document(file)
        except (OSError, ValueError, KeyError, TypeError):
            missing.append(key)
    preview = dict(values=values, files=documents, missing=missing, education_levels=levels,
                   partial_education=_partial_education(original),
                   max_choices=profile.get("preferences", {}).get("max_choices", 1),
                   account=profile.get("email", ""), platform=_platform(job.get("url", "")))
    if form.get("action"):
        preview["write_binding"] = _binding(job, form, preview)
    return preview


def _selectors(config, names):
    selectors = [config.get(name) for name in names]
    _require(all(isinstance(s, str) and s.strip() and ">>" not in s for s in selectors)
             and len(set(selectors)) == len(selectors), "缺少明确且互不重复的 CSS 选择器")


def validate_live(job, form, plan, *, read_only=False):
    """Check an opt-in contract without opening a browser."""
    if "adapter" in form:
        import portals
        return portals.validate(job, form, plan, "apply", read_only=read_only)
    origin = _origin(target_url(job, form))
    history = form.get("history", {})
    _require(_origin(history.get("url")) == origin == _origin(form.get("action")),
             "回执页和提交接口须在官网同源")
    target_url(job, history)
    _require(form.get("channel", "chromium") in {"chromium", "msedge", "chrome"}, "浏览器通道不受支持")
    _require(not plan["missing"] and plan["values"] and plan["account"]
             and all(isinstance(job.get(k), str) and job[k].strip()
                     for k in ("title", "company", "city")), "缺少完整申请资料或职位信息")
    _require(isinstance(form.get("code"), str) and form["code"].strip(), "缺少官网职位编号")
    _require(not job.get("job_code") or str(job["job_code"]) == form["code"],
             "岗位来源记录与官网职位编号不一致")
    _selectors(form, ("form", "submit", "company", "title", "city", "job_code", "account"))
    _selectors(history, ("loaded", "count", "row", "title", "city", "job_code", "status", "reference"))
    names = [spec.get("name") for spec in (form["fields"] | form.get("files", {})).values()]
    _require(all(isinstance(n, str) and n.strip() for n in names) and len(set(names)) == len(names),
             "真实表单必须逐项绑定唯一的 HTML name")
    _selectors({k: field.get("selector") for k, field in
                (form["fields"] | form.get("files", {})).items()},
               form["fields"].keys() | form.get("files", {}).keys())
    if not read_only:
        _validate_write(job, form, plan, "apply")


def _one(scope, selector):
    node = scope.locator("css=" + selector)
    _require(node.count() == 1 and node.is_visible(), "页面元素缺失或不唯一")
    return node


def _text(scope, selector):
    return _one(scope, selector).inner_text().strip()


_EXCLUDED = (".remark,.note,[data-note],[data-remark],.other-job,.related-jobs,.recommendations,"
             ".old-status,.previous-status,[data-current=false],[aria-current=false]")
_TIMELINE = ".timeline,.history-steps,.status-history,.progress-history,[data-timeline]"
_CURRENT = (".current-status,.current-step,[data-current-status],[data-current=true],"
            "[aria-current=true],[aria-current=step]")


def _job_code(scope, selector):
    node = _one(scope, selector)
    _require(node.evaluate("""(n, skip) => !n.closest(skip)""",
                           _EXCLUDED + "," + _TIMELINE + ",.receipt,.reference,[data-receipt]") is True,
             "职位编号不能来自备注、历史或回执")
    return node.inner_text().strip()


def _identity(page, url, job, form, plan, history=False):
    _require(page.url == url and len(page.frames) == 1, "页面发生跳转或出现内嵌页面")
    _require(not page.locator(
        'input[type=password]:visible,input[autocomplete=one-time-code]:visible').count()
        and not re.search(r"验证码|滑块验证|验证身份|人机验证|验证码登录|captcha|sign in to continue",
                          page.locator("body").inner_text(), re.I), "请本人完成验证")
    _require(_text(page, form["account"]).casefold() == plan["account"].casefold(),
             "请核对登录账号")
    _require(_text(page, form["company"]) == job["company"], "企业名称不一致")
    if not history:
        _require(_text(page, form["title"]) == job["title"]
                 and _text(page, form["city"]) == job["city"]
                 and _job_code(page, form["job_code"]) == form["code"], "官网岗位信息不一致")


def _open(page, url, selector):
    result = page.goto(url, wait_until="domcontentloaded")
    _require(result and result.ok and page.url == url, "页面跳转或加载失败")
    page.locator("css=" + selector).wait_for(state="visible")


def history_snapshot(page):
    """Require a completed document, quiet network and stable visible history."""
    page.wait_for_load_state("networkidle", timeout=5000)
    def visible():
        body = page.locator("body").inner_text()
        _require(not re.search(
            r"正在加载|加载中|加载更多|下一页|稍后再试|加载失败|获取失败|网络异常|系统错误|请求失败|"
            r"没有权限|访问受限|继续投递|未完成的投递|待提交|正在查询|查询中|加载\.{2,}|"
            r"\b(?:loading|load more|next page|try again|failed to load)\b", body, re.I),
            "官网记录仍在加载、异常或分页不完整，禁止提交")
        return body
    first = visible()
    page.wait_for_timeout(200)
    _require(visible() == first, "官网记录发生变化，重新核对")
    return first


def history_complete(page, body, *, explicit=False):
    _require(page.locator("body").inner_text() == body, "核对期间官网历史发生变化")
    _require(page.evaluate("""explicit => document.readyState === 'complete' &&
            (explicit || !document.scripts.length ||
             [...document.querySelectorAll('[data-loaded=true],[data-history-loaded=true],'
             + '[aria-busy=false]')].some(n=>n.getClientRects().length &&
               getComputedStyle(n).visibility==='visible' && !n.closest?.('nav,header,[role=navigation]') &&
               (/暂无投递记录|暂无申请记录|尚未投递职位|还没有投递过任何职位/.test(n.innerText) ||
                n.querySelector?.('tr:has(td),[role=row],.delivery-item,.application-record,'
                  + '.record-item,.application-item,.application-card,.position-record,'
                  + '[class*=application-card],[class*=delivery-record]')))) &&
            ![...document.querySelectorAll('[aria-busy=true],[role=progressbar],.loading,.spinner,'
              + '[data-loading=true],[data-loaded=false],[data-history-loaded=false],'
              + 'a[rel=next],[aria-label="下一页"],'
              + '.pagination,.semi-pagination,.ant-pagination')].some(
            n=>n.getClientRects().length && getComputedStyle(n).visibility!=='hidden')""", explicit) is True,
             "官网记录尚无可靠的加载完成证据")


_MARKERS = dict(skip=_EXCLUDED, timeline=_TIMELINE, current=_CURRENT)
_RECORD_CELLS = r"""(row, {skip,timeline,current}) => {
    const walker = document.createTreeWalker(row, NodeFilter.SHOW_TEXT);
    const fields = [], seen = new Set();
    for (let t; t = walker.nextNode();) {
        const n = t.parentElement, value = t.nodeValue.trim();
        if (!value || !n.getClientRects().length || getComputedStyle(n).visibility !== 'visible'
            || n.closest(skip)) continue;
        const past = n.closest(timeline), active = n.closest(current);
        if (past && (!active || active === past || !past.contains(active))) continue;
        const status = active || n.closest('.status,.application-status,.delivery-status,[data-status]');
        const code = n.closest('[data-job-code],.job-code');
        const field = status || code;
        if (field && row.contains(field)) {
            if (seen.has(field)) continue;
            seen.add(field);
            const label = field.innerText.trim();
            if (status) {
                fields.push('当前状态：' + label.replace(/^(?:当前)?(?:申请|投递)?状态\s*[:：]\s*/, ''));
            } else {
                fields.push(/^[A-Za-z0-9_-]+$/.test(label) ? '职位编号：'+label : label);
            }
        } else {
            fields.push(value);
        }
    }
    return fields;
}"""


_CODE_FIELD = re.compile(r"(?:(?:职位|岗位)(?:编号|编码|代码|ID)|Job ID)\s*[:：]?\s*([A-Za-z0-9_-]{1,80})",
                         re.I | re.ASCII)
_REF_FIELD = re.compile(r"(?:投递编号|回执编号|申请编号|申请单号|Application ID)\s*[:：]?\s*(.*)", re.I)
_STATE_FIELD = re.compile(r"(?:(?:当前)?(?:投递|申请)?状态|当前节点|Current status)\s*[:：]\s*(.*)", re.I)
_CONTEXT_FIELD = re.compile(
    r"(?:备注|说明|旧进度|历史状态|上次状态|原状态|note)\s*[:：]\s*.+|"
    r"(?:简历筛选|初筛|笔试|面试)(?:结果)?\s*[:：]\s*(?:通过|未通过|不通过|待安排|已完成)", re.I)


def _current_submission(cells, identity=None, *, selected=None):
    """Account for the entire visible record, not only recognizable negative words.

    Adapters accept labelled fields or a compact title/city/code/state[/ref].
    Generic selectors independently bind five nodes in the same current row.
    Unknown extra columns, including unscoped timestamps, require review.
    """
    if not cells or len(cells) < 4:
        return False
    if identity is None:
        # Compact rows without a labelled role must still carry a distinct code.
        match = _CODE_FIELD.fullmatch(cells[2])
        identity = (cells[0], cells[1], match[1] if match else cells[2])
    title, city, code = identity
    if not title or not city or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", code):
        return False
    fields = [v for v in cells if not _CONTEXT_FIELD.fullmatch(v)]
    parts = []
    states = []
    for i, value in enumerate(fields):
        state = _STATE_FIELD.fullmatch(value)
        if state or value in _SUBMITTED:
            if not state and not selected and (len(fields) not in (4, 5) or i != 3):
                return False
            states.append(state[1] if state else value)
        elif value == title:
            parts.append("title")
        elif value == city:
            parts.append("city")
        elif value in (f"{title}({code})", f"{title}（{code}）"):
            parts.extend(("title", "code"))
        elif value == code or ((m := _CODE_FIELD.fullmatch(value)) and m[1] == code):
            parts.append("code")
        elif selected and value == selected["reference"]:
            parts.append("ref")
        elif not selected and _REF_FIELD.fullmatch(value):
            parts.append("ref")
        else:
            return False
    expected = ["title", "city", "code"]
    if selected or "ref" in parts:
        expected.append("ref")
    return (len(states) == 1 and states[0] in _SUBMITTED
            and (not selected or states[0] == selected["status"])
            and sorted(parts) == sorted(expected))


def _bound_receipt(page, row, spec, values):
    """A selector pointing into an old timeline cannot authorize a receipt."""
    nodes = {k: row.locator("css=" + spec[k]).element_handle()
             for k in ("job_code", "title", "city", "status", "reference")}
    cells = page.evaluate(r"""({row, nodes, markers, values}) => {
        const fields = Object.values(nodes);
        if (fields.some(n => !n || !row.contains(n) || n.closest(markers.skip)
            || fields.some(m => m !== n && n.contains(m)))) return false;
        if (new Set(fields).size !== fields.length || nodes.job_code.closest('.reference,.receipt,[data-receipt]'))
            return false;
        for (const [key, n] of Object.entries(nodes)) {
            if (n.innerText.trim() !== values[key]) return false;
            const past = n.closest(markers.timeline);
            const active = n.closest(markers.current);
            if (past && (n !== nodes.status || !active || active === past || !past.contains(active))) return false;
        }
        return (""" + _RECORD_CELLS + r""")(row, markers);
    }""", dict(row=row.element_handle(), nodes=nodes, markers=_MARKERS, values=values))
    identity = values["title"], values["city"], values["job_code"]
    return isinstance(cells, list) and _current_submission(cells, identity, selected=values)


def valid_receipt(value, code=""):
    return bool(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{4,80}", value)
                and re.search("[A-Za-z1-9]", value) and value.casefold() != code.casefold()
                and value.casefold() not in {"null", "none", "undefined", "false", "true",
                                              "unknown", "pending", "empty", "not_available", "nan"})


def check_choices(plan, remote, *, raw=False):
    """Count the union for this applicant and employer. Only exact identities overlap."""
    local = plan.get("local_choices", [])
    cap = plan["max_choices"]
    _require(len(remote) < cap and len(local) < cap, "已达本人志愿上限")
    overlap = set()
    for code, title, city in remote:
        _require(code and title and city, "无法识别官网历史的岗位归属")
        for item in local:
            same_role = (title, city) == (item["title"], item["city"])
            if item["code"] == code.casefold():
                if raw and item.get("raw_code"):
                    _require(item["raw_code"] == code, "岗位编号大小写不一致，需人工核对")
                _require(same_role and code not in overlap and item.get("scoped", True),
                         "志愿记录账号、编号或归属冲突")
                overlap.add(code)
            elif not item["code"] and same_role:
                raise ValueError("本地历史缺少岗位编号，无法核对志愿重合")
    _require(len({row[0] for row in remote}) == len(remote), "官网历史岗位编号重复，需核对")
    _require(len(local) + len(remote) - len(overlap) < cap, "跨渠道合计已达本人志愿上限")


def _records(page, job, form, plan, before):
    spec = form["history"]
    _open(page, spec["url"], spec["loaded"])
    body = history_snapshot(page)
    _identity(page, spec["url"], job, form, plan, history=True)
    rows = page.locator("css=" + spec["row"])
    _require(_text(page, spec["count"]) == str(rows.count()) and
             not (rows.count() and re.search("暂无投递记录|暂无申请记录|尚未投递职位", body)),
             "官网记录未完整加载")
    remote = []
    matches = []
    for idx in range(rows.count()):
        row = rows.nth(idx)
        code, title, city = (_text(row, spec[k]) for k in ("job_code", "title", "city"))
        _require(row.is_visible() and code and title and city, "官网记录缺少可核对标识")
        remote.append((code, title, city))
        same_code = code.casefold() == form["code"].casefold()
        same_role = title == job["title"] and city == job["city"]
        if same_role or same_code:
            _require(not before, "已有相似投递记录，请人工核对")
            status = _text(row, spec["status"])
            _require(same_role and code == form["code"] and status in _SUBMITTED,
                     "投递记录信息不一致或状态待确认")
            receipt = _text(row, spec["reference"])
            _require(valid_receipt(receipt, code), "回执编号须人工核实")
            values = dict(job_code=code, title=title, city=city, status=status, reference=receipt)
            _require(_bound_receipt(page, row, spec, values), "投递记录信息不一致或状态待确认")
            matches.append(receipt)
    marker = _one(page, spec["loaded"])
    _require(marker.evaluate("n => !!n.closest('nav,header,[role=navigation]')") is not True,
             "导航区域不能证明历史已加载")
    explicit = bool(re.search(r"^(?:已加载|加载完成|全部加载完毕|loaded|complete)$",
                              marker.inner_text().strip(), re.I))
    history_complete(page, body, explicit=explicit)
    _identity(page, spec["url"], job, form, plan, history=True)
    if before:
        check_choices(plan, remote, raw=True)
    else:
        _require(len(matches) == 1, "缺少唯一官网回执")
        return dict(verified=True, receipt=matches[0])


def _check(callback):
    _require(callable(callback), "缺少授权检查")
    outcome = callback()
    _require(outcome is None or outcome is True, "授权检查未通过")


def _confirm(confirm, mode="apply"):
    word = "APPLY" if mode == "apply" else "SAVE"
    action = "投递" if mode == "apply" else "保存个人中心简历"
    accepted = (confirm() if confirm is not None else
                input(f"核对官网账号、企业、岗位和全部内容。本人确认{action}请输入 {word}：") == word)
    _require(accepted is True, "未确认操作")


def _partial_education(profile):
    settings = resume.display_settings(profile)
    return settings["education"] != "all" or not settings["show_associate"]


def complete_education_required(text):
    """Scope exemptions to the education instruction, not another document in the sentence."""
    subject = r"(?:教育(?:经历|背景|履历|信息|史)|学历(?:经历|信息)?(?!证)|学习经历|求学经历|履历)"
    extent = r"(?:完整|全部|所有|每段|每一段|各阶段|逐条|逐项|逐段|一一|填全|无遗漏|不(?:得|能|可)遗漏)"
    start = (r"(?:从|自)(?:初中|高中|职高|中专|大专|专科|本科|大学)(?:阶段)?"
             r"(?:开始|起|填写|填起|至今|到现在|至现在)")
    exemption = r"(?:无需|不用|无须|不必|不(?:强制)?要求|不需要|可不|免于|不强制)"
    for sentence in re.split(r"[。；;!?！？\n]", text):
        context = False
        for clause in re.split(r"[,，]|但(?:是)?|然而|不过", re.sub(r"\s+", "", sentence).casefold()):
            # A waiver for certificates does not cancel a requirement to list studies.
            clause = re.sub(r"(?:全部|完整|所有)?(?:学历|学位|教育)?(?:证明|证书|材料)", "|", clause)
            if re.search(r"(?:full|complete)education(?:al)?history", clause) and not re.search(
                    r"notrequired|norequirement|optional|donot", clause):
                return True
            for part in clause.split("|"):
                if not part:
                    continue
                if re.search(exemption + r".{0,8}(?:" + subject + "|" + extent + "|" + start + ")", part) or \
                        re.search(r"(?:仅|只)(?:需)?(?:填(?:写)?|提供)?最高学历|选填|可选|非必填", part):
                    context = False
                    continue
                has_subject = bool(re.search(subject, part))
                if re.search(start, part) or ((has_subject or context) and re.search(extent, part)):
                    return True
                context = has_subject
    return False


def _education_notice(page, partial):
    _require(not partial or not complete_education_required(page.locator("body").inner_text()),
             "官网要求完整教育经历，请本人核对并调整展示范围")


def _announcement(page, job):
    """Only inspect visible vacancy notices on the already authorized page."""
    import jobs
    text = page.evaluate(r"""() => [...document.querySelectorAll(
        '.job-description,.job-requirements,.job-status,.position-description,.position-status,' +
        '[data-job-description],[data-job-status],[role=alert],p,span,div,li,strong,h1,h2,h3')]
      .filter(n => !n.closest('nav,footer,aside,[role=listbox],label,[contenteditable],[role=option]') &&
         !n.querySelector('form,[role=form],input,textarea,select') &&
         n.getClientRects().length && getComputedStyle(n).visibility === 'visible')
      .filter(n => n.matches('.job-description,.job-requirements,.job-status,.position-description,' +
         '.position-status,[data-job-description],[data-job-status],[role=alert]') ||
         ((!n.childElementCount || n.matches('p,li,h1,h2,h3,strong')) &&
          (/岗位|职位|投递|招聘|申请|报名|仅招|仅限|须|任职要求|名额|已满|停止|暂停|关闭/.test(n.innerText) ||
           /年龄|岁|党员|政治面貌|证照|证书|资格证|驾驶证|驾照|持证|执照|经验|年限|专业|学历要求|英语要求/.test(n.innerText))))
      .map(n => n.innerText).join('\n')""")
    _require(len(text) <= 50000, "岗位提示过长，请本人核实")
    flags = jobs.notice_checks(job, text)
    _require(not flags, "网页职位条件需重新核对：" + "、".join(flags))


def _check_ownership(node):
    clues = node.evaluate("""el => {
        const values = [el.name, el.id, el.placeholder, el.getAttribute('aria-label'),
            ...[...(el.labels || [])].map(l=>{
                const copy=l.cloneNode(true);
                copy.querySelectorAll('input,textarea,select,[role=listbox]').forEach(n=>n.remove());
                return copy.textContent;
            })];
        for(let p=el.parentElement;p;p=p.parentElement){
            values.push(p.getAttribute('aria-label'),p.id,p.className);
            const title=p.querySelector(':scope > :is(legend,h1,h2,h3,h4,h5,[role=heading])');
            if(title) values.push(title.innerText);
            if(p.matches('form,[role=form]')) break;
        }
        return values.filter(x=>typeof x==='string' && x);
    }""")
    _require(not any(resume.third_party(value) for value in clues), "第三方或归属不明的字段须由本人处理")
    return clues


def _fill(page, job, form, plan, preflight=None, payload=None):
    """Inspect the entire mapped form; without a callback, only read back."""
    scope = _one(page, form["form"])
    if preflight:
        _announcement(page, job)
    _require(scope.evaluate(r"""(el, url) => el.tagName === 'FORM' && !el.target &&
        !el.noValidate && el.action === url && el.method === 'post' &&
        !!el.getAttribute('action') && !/[\s\\%?#;]|(?:^|\/)\.{1,2}(?:\/|$)/.test(el.getAttribute('action'))
        """, form["action"]), "提交接口发生变化")
    _education_notice(page, plan.get("partial_education"))
    controls = scope.locator("input:not([type=hidden]):not([type=submit]),textarea,select")
    fields = form["fields"] | form.get("files", {})
    _require(controls.count() == len(fields), "控件数量改变，请重新核对表单")
    _require(scope.evaluate("""form => form.tagName === 'FORM' && [...form.elements].every(
        el => form.contains(el) && el.type !== 'hidden' && el.closest('form') === form)"""),
        "存在未审阅的隐藏或外部控件")
    for index in range(controls.count()):
        _check_ownership(controls.nth(index))
    seen = set()
    for key, spec in fields.items():
        _identity(page, target_url(job, form), job, form, plan)
        node = _one(scope, spec["selector"])
        clues = _check_ownership(node)
        source = spec.get("source", _LABELS.get(key, key))
        if source.startswith("education") or source in ("degree", "major", "gpa"):
            actual_level = education_level(*clues)
            _require(not actual_level or actual_level == plan.get("education_levels", {}).get(key),
                     "网页指定的学历与已审核映射不符")
        _require(node.evaluate("""el => Boolean(el.name && el.form && el.form === el.closest('form')
             && [...el.form.elements].filter(other => other.name === el.name).length === 1)"""),
                 "表单控件名称缺失、重复或不属于目标表单")
        index, kind, name = node.evaluate("""el => [[...el.form.elements].indexOf(el), el.type, el.name]""")
        _require(name == spec["name"], "提交字段名已改变")
        _require(index >= 0 and index not in seen and node.is_enabled(), "控件重复或不可用")
        seen.add(index)
        if preflight:
            _check(preflight)
            _education_notice(page, plan.get("partial_education"))
        if key in form.get("files", {}):
            _require(kind == "file", "附件控件已改变")
            meta = plan["files"].get(key)
            if meta and preflight:
                current, upload = _document(spec)
                _require(current == meta, "附件在预览后已改变")
                _check(preflight)
                node.set_input_files(upload)
            actual = node.evaluate("el => [...el.files].map(f => [f.name, f.size])")
            _require(actual == ([[meta["name"], meta["size"]]] if meta else []), "附件回读错误")
            if meta:
                digest = node.evaluate("""async el => {
                    const bytes = await el.files[0].arrayBuffer();
                    const hash = await crypto.subtle.digest('SHA-256', bytes);
                    return [...new Uint8Array(hash)].map(n => n.toString(16).padStart(2, '0')).join('');
                }""")
                _require(digest == meta["sha256"], "页面附件内容与预览不一致")
            if payload is not None:
                payload[name] = meta or dict(name="", sha256=sha256(b"").hexdigest(), size=0)
        else:
            _require(kind in {"textarea", "text", "email", "tel", "date", "month",
                              "number", "select-one"}, "复杂控件须本人处理")
            expected = plan["values"].get(key, "")
            if preflight and expected:
                if kind == "select-one":
                    node.select_option(label=expected)
                else:
                    node.fill(expected)
            actual = node.evaluate(
                "el => el.options && el.value ? el.selectedOptions[0].label : el.value")
            _require(actual == expected, "页面内容和预览不一致")
            if payload is not None:
                payload[name] = expected.replace("\r\n", "\n").replace("\n", "\r\n")
        _require(node.evaluate("el => el.validity.valid"), "官网字段校验失败")
    _require(scope.evaluate("el => el.tagName === 'FORM' && el.checkValidity()"),
             "必填项或格式未通过官网校验")
    _education_notice(page, plan.get("partial_education"))
    if payload is not None:
        _announcement(page, job)
    return scope


def _match_payload(req, expected):
    """Check the bytes of the actual navigation before forwarding anything."""
    content_type = req.headers.get("content-type", "")
    raw = req.post_data_buffer
    _require(expected and raw and len(raw) <= 32 * 1024**2, "无法验证提交数据")
    items = []
    if content_type == "application/x-www-form-urlencoded":
        items = parse_qsl(raw.decode("ascii"), strict_parsing=True, errors="strict",
                          keep_blank_values=True, max_num_fields=len(expected))
    elif content_type.partition(";")[0].strip() == "application/json":
        def unique(pairs):
            _require(len(dict(pairs)) == len(pairs), "重复的提交字段")
            return dict(pairs)
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        _require(isinstance(data, dict) and all(isinstance(v, str) for v in data.values()),
                 "仅支持已核对的扁平文本对象")
        items = list(data.items())
        expected = {k: v.replace("\r\n", "\n") for k, v in expected.items()}
    elif content_type.startswith("multipart/form-data;"):
        encoded = b"Content-Type: " + content_type.encode("ascii") + b"\r\n\r\n" + raw
        message = BytesParser(policy=mime_policy.default).parsebytes(encoded)
        _require(message.is_multipart() and not message.defects, "无法读取提交表单")
        for part in message.iter_parts():
            _require(part.get_content_disposition() == "form-data"
                     and not part.get("Content-Transfer-Encoding"), "不支持此表单编码")
            name = part.get_param("name", header="content-disposition")
            data = part.get_payload(decode=True)
            filename = part.get_filename()
            value = (data.decode("utf-8") if filename is None else
                     dict(name=filename, sha256=sha256(data).hexdigest(), size=len(data)))
            items.append((name, value))
    _require(len(items) == len(expected) and dict(items) == expected, "提交内容与预览不一致")


class _Policy:
    """Limit browser traffic to one host and one explicitly armed POST."""
    def __init__(self, url, login_action=None):
        self.host, self.login_action, self.post = _origin(url), login_action, None
        self.source, self.operation, self.code = url, "apply", None
        if login_action is not None:
            _require(_origin(login_action) == self.host, "登录接口必须与登录页同源")
            self._auth_path(login_action)
        self.form_frame = self.history_frame = self.history_url = None
        self.payload = {}
        self.documents = None
        self.reads = set()
        self.assets = set()
        self.detect_assets = self.spa = self.manual = False
        self.paused = self.interrupted = False
        self.auth_calls = set()
        self.external = _CDN.get(_platform(url), set())
        self.requests = None

    def _static(self, route, host):
        req = route.request
        parts = urlsplit(req.url)
        _require(self.requests and host in self.external and self.documents is not None and
                 req.method == "GET" and not req.is_navigation_request()
                 and req.resource_type in {"script", "stylesheet", "font"}
                 and not parts.fragment and re.fullmatch(r"(?:[vt]=[a-zA-Z0-9._-]{1,32})?", parts.query)
                 and re.fullmatch(r"/[a-zA-Z0-9_./@+-]{1,500}\.(?:m?js|css|woff2?|ttf)", parts.path, re.I)
                 and ".." not in parts.path, "超出静态资源范围")
        _require(self.form_frame is None or req.frame == self.history_frame, "填表后禁止外部资源")
        address = sha256(req.url.encode()).hexdigest()
        _require(self.detect_assets and len(self.assets) <= 298 or address in self.assets, "资源未预览")
        # No cookies, referrer, request headers or redirects from the logged-in context.
        client = self.requests.new_context()
        try:
            response = client.get(req.url, max_redirects=0, timeout=15000)
            _require(response.status == 200, "静态资源未就绪")
            kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
            types = {"script": {"text/javascript", "application/javascript", "application/x-javascript"},
                     "stylesheet": {"text/css"}, "font": {"font/woff", "font/woff2", "font/ttf"}}
            _require(kind in types[req.resource_type], "资源类型未获准")
            data = response.body()
            _require(0 < len(data) <= 12 * 1024**2, "静态资源无效")
            bound = sha256(address.encode() + data).hexdigest()
            if self.detect_assets:
                self.assets.update((address, bound))
            _require(bound in self.assets, "静态资源版本已变化")
            route.fulfill(body=data, status=200, content_type=kind,
                          headers={"access-control-allow-origin": "*", "x-content-type-options": "nosniff"})
        finally:
            client.dispose()

    def restrict(self, documents, reads=(), assets=(), discover=False):
        self.documents = {urlsplit(u)._replace(fragment="").geturl() for u in documents}
        self.reads, self.assets, self.detect_assets = set(reads), set(assets), discover

    def _read(self, req):
        if req.is_navigation_request():
            return req.url in self.documents
        if req.url in self.reads:
            return True
        if req.resource_type in {"script", "stylesheet", "image", "font"} and re.search(
            r"\.(?:m?js|css|jpe?g|svg|webp|png|ico|woff2?|ttf)$", urlsplit(req.url).path, re.I
        ):
            digest = sha256(req.url.encode()).hexdigest()
            if self.detect_assets and len(self.assets) < 300:
                self.assets.add(digest)
            return digest in self.assets
        return False

    @staticmethod
    def _auth_path(url):
        parts = urlsplit(url)
        path = parts.path.casefold()
        _require(not parts.query and not parts.fragment and re.fullmatch(
            r"/(?:(?:api|auth|user|account|passport|v\d+)/)*(?:login|sign[-_]?in|"
            r"send[-_]?code|verify[-_]?code|captcha|sms[-_]?login|email[-_]?login)/?", path),
            "登录请求超出本人操作范围")
        return path

    def _manual_auth(self, req):
        path = self._auth_path(req.url)
        _require(path not in self.auth_calls and len(self.auth_calls) < 4, "登录请求超过次数")
        self.auth_calls.add(path)

    def seal(self, page, history, url):
        # Before entering personal data, block beacons, page redirects, autosaves
        # and same-site GETs carrying form data. Only static history can reload.
        self.form_frame, self.history_frame = page.main_frame, history.main_frame
        self.history_url = urlsplit(url)._replace(fragment="").geturl()

    def __call__(self, route):
        req = route.request
        try:
            if self.paused:
                self.interrupted = True
                return route.abort()
            host = _origin(req.url)
            if host != self.host:
                return self._static(route, host)
            if self.form_frame is not None:
                if req.method == "GET":
                    allowed = (req.is_navigation_request() and req.url == self.history_url
                               or self.documents is not None and not req.is_navigation_request()
                               and self._read(req))
                    _require(req.frame == self.history_frame and allowed,
                             "仅允许重新核对历史")
                else:
                    _require(self.post and req.method == "POST" and req.frame == self.form_frame
                             and req.url == self.post, "未授权提交请求")
                    self.post = None
                    _write_target(self.source, req.url, self.operation, self.code)
                    _require((not self.spa and req.is_navigation_request()
                              or self.spa and req.resource_type in {"xhr", "fetch"})
                             and not any(k.lower().startswith("x-") for k in req.headers),
                             "请求类型或附加请求头未经核对")
                    _match_payload(req, self.payload)
            elif self.manual and req.method == "POST":
                self._manual_auth(req)
            elif self.documents is not None:
                _require(req.method == "GET" and self._read(req), "未授权的站点请求")
            elif req.method not in ("GET", "HEAD"):
                _require(req.method == "POST" and req.url == self.login_action, "未授权写入")
                self.login_action = None
            response = route.fetch(max_redirects=0, timeout=15000)
            _require(not (300 <= response.status < 400), "不自动跟随重定向")
            route.fulfill(response=response)
        except Exception:
            route.abort()


@contextmanager
def _browser(url, user_dir, channel, login_action=None):
    _require(channel in ("chromium", "msedge", "chrome"), "不支持该浏览器")
    session040.browser_access(user_dir)
    policy = _Policy(url, login_action)
    folder = Path(user_dir) / sha256((policy.host + ":" + channel).encode()).hexdigest()
    marker = folder / ".campus-apply"
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    _require(not folder.is_symlink() and folder.resolve().parent == Path(user_dir)
             and not marker.is_symlink(), "浏览器目录不能是链接")
    if not marker.is_file():
        _require(not any(folder.iterdir()), "请使用独立、空白的浏览器目录")
        marker.touch(mode=0o600, exist_ok=False)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ValueError("请安装 Playwright 和对应浏览器") from None
    with sync_playwright() as engine:
        policy.requests = engine.request
        ctx = engine.chromium.launch_persistent_context(
            str(folder), headless=False, channel=channel, service_workers="block",
            accept_downloads=False)
        try:
            ctx.set_default_timeout(12000)
            ctx.route("**/*", policy)
            ctx.route_web_socket("**/*", lambda socket: socket.close())
            yield ctx, policy
        finally:
            ctx.close()


def login(url, user_dir, channel="chromium", *, action):
    """For the user to sign in manually. No credential reads or mailbox access."""
    session040.browser_access(user_dir)
    _require(_origin(url) == _origin(action), "登录接口必须与登录页同源")
    with _browser(url, user_dir, channel, login_action=action) as (ctx, _):
        page = ctx.new_page()
        page.goto(url, wait_until="domcontentloaded")
        input("请仅在浏览器中本人登录并验证账号，不要投递。完成后在此按回车关闭。")


def manual_login(url, user_dir, channel="chromium"):
    """No password capture. Only conventional same-origin authentication routes."""
    session040.browser_access(user_dir)
    with _browser(url, user_dir, channel) as (ctx, policy):
        policy.manual = True
        policy.restrict([url], discover=True)
        page = ctx.new_page()
        page.goto(url, wait_until="domcontentloaded")
        if not page.is_closed():
            page.wait_for_event("close", timeout=300000)


def discover(job, profile, user_dir, *, url=None, history_url=None, action=None,
             channel="chromium", mode="apply", reads=(), attachment=None):
    import portals
    return portals.discover(job, profile, user_dir, url=url, history_url=history_url,
                            action=action, channel=channel, mode=mode, reads=reads,
                            attachment=attachment)


def validate_center(job, form, plan):
    import portals
    return portals.validate(job, form, plan, "center")


def save_center(job, form, plan, user_dir, guard, preflight=None, confirm=None):
    import portals
    return portals.execute(job, form, plan, user_dir, guard, preflight, confirm, "center")


def verify_center(job, form, plan, user_dir):
    import portals
    return portals.verify(job, form, plan, user_dir, "center")


def verify(job, form, plan, user_dir):
    """Read history only. Never click Submit or fill fields."""
    if "adapter" in form:
        import portals
        return portals.verify(job, form, plan, user_dir, "apply")
    validate_live(job, form, plan, read_only=True)
    try:
        with _browser(target_url(job, form), user_dir, form.get("channel", "chromium")) as (ctx, _):
            return _records(ctx.new_page(), job, form, plan, before=False)
    except Exception:
        return dict(verified=False, receipt="")


def _button(scope, form):
    if form.get("files"):
        _require(scope.evaluate("el => el.enctype === 'multipart/form-data'"),
                 "官网表单未启用附件传输")
    button = _one(scope, form["submit"])
    _require(button.inner_text().strip() in {"提交申请", "确认投递", "正式提交",
                                             "Submit application", "Submit Application"}
             and button.is_enabled(), "请核对提交按钮")
    _require(button.evaluate(r"""(el, url) => el.tagName === 'BUTTON' && el.type === 'submit'
        && !el.name && el.form === el.closest('form')
        && el.form.action === url && el.form.method === 'post'
        && el.form.getAttribute('action') && !/[\s\\%?#;]|(?:^|\/)\.{1,2}(?:\/|$)/.test(el.form.getAttribute('action'))
        && !el.form.target && !el.hasAttribute('formtarget')
        && !el.hasAttribute('formaction') && !el.hasAttribute('formmethod') && !el.hasAttribute('formenctype')
        && !el.formNoValidate && !el.form.noValidate""", form["action"]), "提交接口发生变化")
    return button


def live(job, form, plan, user_dir, guard, preflight=None, confirm=None):
    """After preview and an outer grant, review in person and submit at most once."""
    if "adapter" in form:
        import portals
        return portals.execute(job, form, plan, user_dir, guard, preflight, confirm, "apply")
    validate_live(job, form, plan)
    _require(callable(guard), "需要提交保护回调")
    _check(preflight)
    url = target_url(job, form)
    with _browser(url, user_dir, form.get("channel", "chromium")) as (ctx, policy):
        policy.code = form["code"]
        history, page = ctx.new_page(), ctx.new_page()
        _records(history, job, form, plan, before=True)
        _open(page, url, form["form"])
        policy.seal(page, history, form["history"]["url"])
        scope = _fill(page, job, form, plan, preflight)
        _button(scope, form).click(trial=True)
        page.bring_to_front()
        _confirm(confirm)
        _check(preflight)
        _records(history, job, form, plan, before=True)
        scope = _fill(page, job, form, plan, payload=policy.payload)
        button = _button(scope, form)
        _identity(page, url, job, form, plan)
        validate_live(job, form, plan)
        _education_notice(page, plan.get("partial_education"))
        # The caller atomically persists a verification-only state before arming.
        _check(guard)
        try:
            policy.post = form["action"]
            with page.expect_response(
                    lambda r: r.url == form["action"] and r.request.method == "POST") as posted:
                button.click(timeout=1500)
            _require(policy.post is None and posted.value.ok, "写入结果待核实")
            return _records(history, job, form, plan, before=False)
        except Exception:
            # Never infer success from a click, response code or a success toast.
            return dict(verified=False, receipt="")
        finally:
            policy.post = None
