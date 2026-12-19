"""Opt-in, semantic adapters. Bind a complete, read-only page inventory before writing."""

from hashlib import sha256
import json
from pathlib import Path
import re

import webforms as web
import resume
from webforms import _require


# Keep each widget family narrow. An unfamiliar component should stop discovery.
_WIDGETS = {
    "beisen": {
        "group": ".form-item--phoenix", "label": ".form-item__text",
        "option": ".phoenix-select-option, .phoenix-select-dropdown [role=option]",
        "row": ".application-record, .delivery-item, .record-item",
        "step": ".phoenix-step-content",
    },
    "moka": {
        "group": '[class*="apply-field-"]', "label": '[class*="label"]',
        "option": '[class*="sd-Menu-content-item"]',
        "row": '[class*="application-card"], [class*="delivery-record"]',
        "step": '[class*="apply-step-content"]',
    },
    "feishu": {
        "group": ".semi-form-field, .arco-form-item",
        "label": ".semi-form-field-label, .arco-form-label-item",
        "option": ".semi-select-option, .arco-select-option",
        "row": ".application-card, .application-item, .position-record",
        "step": ".semi-tabs-pane, .arco-tabs-content-item",
    },
}
_ROOT = "form, [role=form]"
_CONTROLS = "input, textarea, select"
_SOURCES = {
    **web._LABELS, "手机号码": "phone", "手机号码（中国）": "phone", "联系邮箱": "email",
    "邮箱地址": "email", "个人邮箱": "email", "全名": "name", "就读专业": "major",
    "最高学位学历": "degree", "自我描述": "tailored", "个人简介": "tailored",
    "校园经历简述": "tailored", "毕业年度": "graduation_year", "技能特长": "skills",
    "Full Name": "name", "Mobile": "phone", "Email": "email", "GPA": "gpa",
}
_GROUPS = {
    "education": ("教育经历", "教育背景", "学历信息", "教育信息"),
    "projects": ("项目经验", "项目经历", "项目实践"),
    "internships": ("工作实习经历", "实习经历", "实习经验", "实习信息"),
    "awards": ("获奖经历", "获奖情况", "奖励荣誉"),
}
_DETAIL = {
    "学校": "school", "学校名称": "school", "院校": "school", "院校名称": "school", "毕业院校": "school",
    "学历": "degree", "专业": "major", "专业名称": "major", "所学专业": "major", "绩点": "gpa",
    "GPA": "gpa", "项目名称": "name", "项目角色": "role", "担任角色": "role",
    "项目描述": "description", "项目介绍": "description", "职责描述": "description",
    "公司名称": "company", "实习单位": "company", "岗位名称": "role", "职位名称": "role",
    "工作内容": "description", "实习内容": "description", "开始时间": "start",
    "入学时间": "start", "结束时间": "end", "毕业时间": "end", "奖项名称": "",
}
_LINKS = {
    "apply": {"立即申请", "申请职位", "立即投递", "投递简历", "应聘", "Apply"},
    "center": {"个人中心", "我的简历", "编辑简历", "在线简历", "简历管理", "My resume"},
    "history": {"投递记录", "我的投递", "申请记录", "我的申请", "My applications"},
}
_FINAL = {
    "apply": {"提交申请", "确认投递", "正式提交", "立即投递", "投递简历", "Submit application"},
    "center": {"保存", "保存简历", "保存修改", "Save resume"},
}
_NEXT = {"下一步", "下一步：预览", "预览", "Next", "Preview"}
_FILE = {"简历", "附件简历", "上传简历", "个人简历", "简历附件", "Resume"}
_IDENTIFIER = re.compile(r"[a-zA-Z_][a-zA-Z0-9_.\[\]-]{0,99}")
_BLOCK = re.compile(r"验证码|滑块验证|验证身份|人机验证|拼图验证|扫码登录|captcha|sign in to continue", re.I)


def _clean(text):
    return re.sub(r"\s+", " ", text).strip(" *＊:：")


def _check_page(page, url):
    _require(page.url == url and len(page.frames) == 1, "页面跳转或内嵌页面，请本人核对官网链接")
    _require(not page.locator('input[type=password]:visible,input[autocomplete=one-time-code]:visible').count()
             and not _BLOCK.search(page.locator("body").inner_text()), "请本人先登录并完成安全验证")


def _identity(page, url, job, account, *, mode, code=None):
    _check_page(page, url)
    # Do not use values we just filled as evidence of identity.
    texts = page.evaluate("""skip => [...document.querySelectorAll(
        'header *,nav *,h1,h2,h3,.account,.user-email,.company-name,.job-code,[data-job-code],'
        + '.city,.location,.title,[data-account]'
    )].filter(e => !e.closest(skip) && !e.querySelector(skip) && e.getClientRects().length &&
        getComputedStyle(e).visibility === 'visible')
      .map(e=>e.matches('.job-code,[data-job-code]') && /^[A-Za-z0-9_-]+$/.test(e.innerText.trim())
          ? '职位编号：'+e.innerText.trim() : e.innerText.trim()).filter(s=>s && s.length < 150)""",
          web._EXCLUDED + "," + web._TIMELINE + ",form,[role=form],.receipt,.reference,[data-receipt]")
    normalized = {_clean(t) for t in texts}
    _require(job["company"] in normalized, "官网企业名称不一致或未独立展示")
    email = account.get("account") or account.get("email")
    phone = account.get("phone")
    locked = page.locator('input:disabled[placeholder="手机号码"]:visible,'
                          'input:disabled[placeholder="手机号"]:visible')
    phone_ok = (phone and locked.count() == 1
                and re.sub(r"^\+?86", "", re.sub(r"\s", "", locked.input_value())) == phone)
    email_slots = {s.casefold() for s in normalized if re.fullmatch(r"[^@\s]+@[^@\s]+", s)}
    _require(not locked.count() or phone_ok, "官网锁定手机号与本人资料存在冲突")
    _require((email and email_slots == {email.casefold()}) or (not email_slots and phone_ok),
             "请先登录并核对完整账号或锁定手机号")
    if mode == "apply":
        combined = {m[1] for t in texts if (m := re.fullmatch(
            re.escape(job["title"]) + r"\s*[(（]([A-Za-z0-9_-]{1,80})[)）]", t))}
        _require((job["title"] in normalized or combined) and job["city"] in normalized,
                 "申请页未精确显示岗位和城市")
        candidates = combined | {m[1] for t in texts if (m := re.fullmatch(
            r"(?:(?:岗位|职位)(?:编码|编号|代码|ID)|Job ID)\s*[:：]?\s*([A-Za-z0-9_-]{1,80})",
            t, re.I | re.ASCII))}
        if code:
            _require(candidates == {code}, "申请页职位编号不一致或未独立展示")
        else:
            _require(len(candidates) == 1, "请补充官网职位编号")
            code = candidates.pop()
    elif mode == "center":
        _require(normalized & _LINKS["center"], "未识别独立的个人中心简历页面")
    return code


def _go(page, url):
    response = page.goto(url, wait_until="load")
    _require(response and response.ok, "无法加载官网，请核对链接及所需同源资源")
    _check_page(page, url)
    # Allow browser-rendered shells to mount a recognizable page.
    if not page.locator("form,[role=form],a[href],header,h1,h2").count():
        page.locator("form,[role=form],a[href],header,h1,h2").first.wait_for(state="attached")


def _link(page, mode, job, required):
    candidates = page.locator("a[href]:visible").evaluate_all(
        "nodes => nodes.map(a=>[a.innerText.trim(),a.href])")
    matches = {url for text, url in candidates if text in _LINKS[mode]}
    if not matches and not required:
        return None
    label = {"center": "个人中心简历", "history": "投递记录", "apply": "职位申请"}[mode]
    _require(len(matches) == 1, f"请提供本人确认的同源官网{label}链接")
    return web.target_url(job, {"url": matches.pop()})


def _root(page):
    roots = page.locator(_ROOT).filter(has=page.locator(_CONTROLS))
    _require(roots.count() == 1 and roots.is_visible(), "未找到唯一可见表单，需本人检查页面")
    return roots


# Read labels, constraints and programmatic field names only. Never snapshot page values.
_INVENTORY = r"""(root, w) => {
    const raw = root.getAttribute('action');
    if (root.tagName === 'FORM' && (!raw || /[\s\\%?#;]|(?:^|\/)\.{1,2}(?:\/|$)/.test(raw)
        || root.method !== 'post' || root.target || root.noValidate)) return null;
    if (root.tagName !== 'FORM' && (raw || root.hasAttribute('method'))) return null;
    const panels = [...root.querySelectorAll(w.step + ',[role=tabpanel],[data-step]')];
    const items = [...root.querySelectorAll('input, textarea, select')];
    const ownerOk = !root.elements || [...root.elements].every(e => root.contains(e));
    if (!ownerOk || items.some(e => (e.form && e.form !== root) ||
        ['hidden','password','checkbox','radio','submit','image'].includes(e.type) ||
        e.autocomplete === 'one-time-code')) return null;
    const fields = items.map(e => {
        const item = e.closest(w.group);
        const label = item?.querySelector(w.label)?.textContent ||
          e.labels?.[0]?.firstChild?.textContent || e.getAttribute('aria-label') || e.placeholder || '';
        const section = e.closest('fieldset,section,[role=group],[class*=apply-section-]');
        const heading = section?.getAttribute('aria-label') ||
          section?.querySelector('legend,h2,h3,h4,[class*=section-title]')?.textContent || '';
        const group = e.closest('[class^=apply-fields-],[data-repeat],.experience-item');
        const step = e.closest(w.step + ',[role=tabpanel],[data-step]');
        const owners = [e.id, e.placeholder, e.getAttribute('aria-label'),
          ...[...(e.labels || [])].map(l=>{
            const copy=l.cloneNode(true);
            copy.querySelectorAll('input,textarea,select,[role=listbox]').forEach(n=>n.remove());
            return copy.textContent;
          })];
        for(let p=e.parentElement;p;p=p.parentElement){
            owners.push(p.id,p.className,p.getAttribute('aria-label'));
            const h=p.querySelector(':scope > :is(legend,h1,h2,h3,h4,h5,[role=heading],[class*=section-title])');
            if(h) owners.push(h.textContent);
            if(p===root) break;
        }
        return {label, heading, owners:owners.filter(x=>typeof x==='string' && x),
            name:e.name, type:e.type, locked:e.disabled,
            combo:e.getAttribute('role')==='combobox'||e.getAttribute('aria-haspopup')==='listbox'
               ||!!e.closest('.phoenix-select,.semi-select,[class*=sd-Select]'),
            required:e.required || e.getAttribute('aria-required')==='true' || /[*＊]/.test(label),
            limit:e.maxLength > 0 ? e.maxLength : 10000,
            options:e.options ? [...e.options].filter(o=>!o.disabled&&!o.closest('optgroup:disabled'))
                .map(o => [o.label, o.value]) : null,
            row:group ? [...(section||root).querySelectorAll(
                '[class^=apply-fields-],[data-repeat],.experience-item')].indexOf(group) : null,
            step:panels.length ? panels.indexOf(step) : 0};
    });
    return {fields, steps: Math.max(1,panels.length), action:root.getAttribute('action')
        && root.method === 'post' ? root.action : null};
}"""


def _shape(page, adapter, mode):
    root = _root(page)
    info = root.evaluate(_INVENTORY, _WIDGETS[adapter])
    _require(info and 0 < len(info["fields"]) <= 180 and 1 <= info["steps"] <= 10,
             "含敏感、隐藏或未知控件，需本人操作")
    fields, files, seen = {}, {}, set()
    for field in info["fields"]:
        name, label = field["name"], _clean(field["label"])
        _require(_IDENTIFIER.fullmatch(name) and name not in seen and not re.search(
            r"password|secret|cookie|token|captcha|otp|credential", name, re.I),
            "控件未命名、名称冲突或涉及凭据，无法安全绑定")
        seen.add(name)
        kind, step = field["type"], field["step"]
        _require(0 <= step < info["steps"] and kind in {
            "file", "text", "textarea", "email", "number", "tel", "date", "month", "select-one"
        }, "控件类型或步骤未支持")
        heading = _clean(field["heading"])
        foreign = any(resume.third_party(t) for t in
                      [name, label, heading, *field.get("owners", [])])
        if kind == "file":
            _require(not foreign, "不可把本人附件用于他人信息栏")
            _require(label in _FILE and not files and not field["locked"], "仅支持单份本人简历附件")
            files[name] = dict(name=name, required=True, step=step)
            continue
        group = next((k for k, titles in _GROUPS.items() if _clean(field["heading"]) in titles), None)
        level = web.education_level(name, label, heading, *field.get("owners", [])) if not foreign else None
        detail = re.sub(r"^(?:专科|大专|高职|本科|学士|硕士|博士)(?:阶段|就读|毕业)?", "", label)
        if foreign:
            source = "manual"
        elif level and _DETAIL.get(detail) in {"school", "major", "degree", "gpa", "start", "end"}:
            source = f"education@{level}.{_DETAIL[detail]}"
        elif group and label in _DETAIL:
            sub = _DETAIL[label]
            index = field["row"] if field["row"] is not None else 0
            source = f"{group}.{index}" + (f".{sub}" if sub else "")
        else:
            source = _SOURCES.get(label)
        if (source in {"name", "phone", "email"} and heading and not re.search(
                r"本人|个人|基本|联系(?:方式|信息)|求职者|应聘者|候选人|personal|applicant|basic|contact details",
                heading, re.I)):
            source = "manual"
        _require(source and (source == "manual" or source not in {s["source"] for s in fields.values()}),
                 "存在未知或重复标签，请检查经历分组，改由本人处理")
        spec = dict(name=name, source=source, required=field["required"], step=step,
                    kind="combo" if field["combo"] else kind, max_length=field["limit"],
                    locked=field["locked"])
        if field["options"] is not None:
            pairs = [(k, v) for k, v in field["options"] if v]
            _require(0 < len(pairs) <= 500 and len(set(k for k, _ in pairs)) == len(pairs)
                     and len(set(v for _, v in pairs)) == len(pairs)
                     and all(k.strip() == k and 0 < len(k) <= 120 and
                             (v == k or re.fullmatch(r"[\w.-]{1,40}", v)) for k, v in pairs),
                     "下拉选项或提交编码无法唯一匹配，请本人核对")
            spec["options"] = [k for k, _ in pairs]
            spec["codes"] = dict(pairs)
        fields[name] = spec
    _require(fields and any(not f["locked"] for f in fields.values()), "缺少可填写的资料字段")
    _require(all(any(s["step"] == i for s in (fields | files).values())
                 for i in range(info["steps"] - 1)), "出现无法核对的中间步骤")
    return fields, files, info["steps"], info["action"]

def _groups(fields):
    groups = {}
    for field in fields.values():
        source = field["source"].split(".")
        if source[0] in _GROUPS:
            groups.setdefault(source[0], set()).add(int(source[1]))
    _require(all(v == set(range(len(v))) for v in groups.values()), "经历分组不连续")
    return {k: len(v) for k, v in groups.items()}


def _expand(page, policy, job, account, mode, code, adapter, url, targets, preflight=None):
    """Expand only explicit local repeaters. No typing or requests during discovery."""
    fields, files, steps, action = _shape(page, adapter, mode)
    counts = _groups(fields)
    for group, wanted in targets.items():
        if group not in counts or wanted <= counts[group]:
            continue
        _require(wanted <= 10, "单组超过十段，请本人核对经历")
        for index in range(counts[group], wanted):
            heading = _root(page).get_by_text(re.compile(
                r"^\s*(?:" + "|".join(_GROUPS[group]) + r")\s*$"))
            _require(heading.count() == 1 and heading.is_visible(), "请本人展开所需的经历分组")
            area = heading.locator(
                "xpath=ancestor::*[self::section or self::fieldset or @role='group' or "
                "contains(@class,'apply-section-')][1]")
            _require(area.count() == 1, "没有唯一经历区块")
            button = _button(area, {"添加", "新增", "+ 添加", "添加一段"} |
                             {"添加" + title for title in _GROUPS[group]})
            _require(button.evaluate("e=>e.tagName==='BUTTON' && e.type==='button'"),
                     "经历展开按钮不安全")
            _identity(page, url, job, account, mode=mode, code=code)
            if preflight is not None:
                web._check(preflight)
            policy.paused = True
            try:
                button.element_handle().click(timeout=1500)
                area.locator('[class^=apply-fields-],[data-repeat],.experience-item').nth(index).wait_for(
                    state="visible", timeout=2000)
                _identity(page, url, job, account, mode=mode, code=code)
                newer, new_files, new_steps, new_action = _shape(page, adapter, mode)
                counts[group] += 1
                additions = set(newer) - set(fields)
                _require(not policy.interrupted and _groups(newer) == counts
                         and action == new_action and steps == new_steps and files == new_files
                         and all(newer.get(k) == spec for k, spec in fields.items())
                         and additions and all(newer[k]["source"].startswith(f"{group}.{index}.")
                                               or newer[k]["source"] == f"{group}.{index}" for k in additions)
                         and all(not _node(_root(page), k).input_value() for k in additions),
                         "展开后出现联网、非空行或意外变更，已停止")
                fields = newer
            finally:
                policy.paused = False
    return fields, files, steps, action


def _same(job, url):
    return web.target_url(job, {"url": url})


def _trim_file(spec):
    return {k: v for k, v in spec.items() if k not in {"path", "sha256"}}


def _contract(job, form, mode, *, read_only=False):
    _require(mode in _FINAL and form.get("mode") == mode, "投递和个人中心权限不同")
    _require(form.get("transport", "form") in {"form", "spa"} and
             form.keys() - {"transport"} == {"adapter", "mode", "channel", "url", "code", "action",
                                            "history", "fields", "files", "steps", "reads", "assets"},
             "页面适配配置不完整或包含未知字段")
    _require(form["adapter"] in _WIDGETS and form["adapter"] == web._platform(job["url"])
             and form["channel"] in ("msedge", "chromium", "chrome"), "站点或浏览器不匹配")
    _require(form["code"] and (not job.get("job_code") or form["code"] == str(job["job_code"])),
             "职位编号与来源不匹配")
    _require(isinstance(form["reads"], list) and len(form["reads"]) <= 80
             and isinstance(form["assets"], list) and len(form["assets"]) <= 300
             and all(re.fullmatch(r"[a-f0-9]{64}", h) for h in form["assets"]), "只读资源范围无效")
    for url in (form["url"], form["action"], *form["reads"]):
        _same(job, url)
    if not read_only:
        web._write_target(job["url"], form["action"], mode, form["code"])
    if mode == "apply":
        _require(form["history"].keys() == {"url"}, "缺少官网投递历史")
        _same(job, form["history"]["url"])
    else:
        _require(not form["history"], "个人中心与投递历史必须隔离")
    _require(type(form["steps"]) is int and 1 <= form["steps"] <= 10, "步骤数有误")
    _require(isinstance(form["fields"], dict) and form["fields"]
             and isinstance(form["files"], dict) and not form["files"].keys() & form["fields"].keys(),
             "空表单或重复字段")
    for name, spec in (form["fields"] | form["files"]).items():
        allowed = ({"name", "source", "required", "step", "kind", "max_length", "options", "locked", "codes"}
                   if name in form["fields"] else {"name", "step", "required", "path", "sha256"})
        _require(_IDENTIFIER.fullmatch(name) and name == spec["name"] and not spec.keys() - allowed
                 and 0 <= spec["step"] < form["steps"], "适配字段定义有误")


def discover(job, profile, user_dir, *, url, history_url, action, channel, mode, reads, attachment):
    adapter = web._platform(job["url"])
    _require(adapter in _WIDGETS and mode in _FINAL, "仅支持北森、Moka 和飞书的已识别组件")
    first = _same(job, url or job["url"])
    for link in (history_url, action):
        if link is not None:
            _same(job, link)
    reads = [_same(job, link) for link in reads]
    _require(len(reads) <= 80, "只读资源过多")
    with web._browser(first, user_dir, channel) as (context, policy):
        policy.restrict([first], reads, discover=True)
        page = context.new_page()
        _go(page, first)
        if mode == "apply":
            web._announcement(page, job)
        partial = web._partial_education(profile)
        web._education_notice(page, partial)
        if mode == "apply" and not history_url:
            history_url = _link(page, "history", job, False)
        target = first
        if not page.locator(_ROOT).filter(has=page.locator(_CONTROLS)).count():
            target = _link(page, mode, job, True)
            policy.documents.add(target.partition("#")[0])
            _go(page, target)
        code = _identity(page, target, job, profile, mode=mode, code=job.get("job_code"))
        _require(code, "请从官网职位详情补充职位编号")
        displayed = resume.display_profile(profile)
        if mode == "apply" and target != first:
            web._announcement(page, job)
        web._education_notice(page, partial)
        fields, files, steps, detected = _expand(
            page, policy, job, profile, mode, code, adapter, target,
            {g: len(displayed.get(g) or []) for g in _GROUPS})
        web._education_notice(page, partial)
        _require(action or detected, "页面未明确提供提交接口，请本人核对后提供同源 POST 地址")
        _require(not action or not detected or action == detected, "官网提交地址与指定接口不同")
        history = {}
        form = dict(adapter=adapter, mode=mode, channel=channel, url=target, action=action or detected,
                    code=code, history=history, fields=fields, files=files, steps=steps,
                    reads=reads, assets=[], transport="form" if detected else "spa")
        if mode == "apply":
            history["url"] = history_url or _link(page, "history", job, True)
            policy.documents.add(history["url"].partition("#")[0])
            _records(context.new_page(), job, form, dict(
                account=profile.get("email", ""), phone=profile.get("phone"),
                local_choices=profile.get("_local_choices", []),
                max_choices=profile.get("preferences", {}).get("max_choices", 1)), True)
        if files:
            _require(attachment, "官网要求简历，请本人提供本地简历路径")
            path = Path(attachment).expanduser()
            _require(not str(path).startswith(("\\\\", "//")) and not path.is_symlink()
                     and path.suffix.lower() in web._MIMES and path.is_file()
                     and 0 < path.stat().st_size <= 10 * 1024**2, "需要本地 PDF 或 DOCX 简历")
            spec = next(iter(files.values()))
            spec.update(path=str(path.resolve()), sha256=sha256(path.read_bytes()).hexdigest())
            web._document(spec)
        else:
            _require(not attachment, "未发现简历上传控件，不会上传附件")
        form["assets"] = sorted(policy.assets)
        _contract(job, form, mode)
        return form


def plan(profile, job, tailored, form):
    _contract(job, form, form["mode"])
    fields = {k: {n: v for n, v in spec.items() if n not in {"kind", "step", "locked", "codes"}}
              for k, spec in form["fields"].items()}
    files = {k: {n: v for n, v in spec.items() if n != "step"} for k, spec in form["files"].items()}
    result = web.plan(profile, job, tailored, dict(fields=fields, files=files))
    result.update(phone=profile.get("phone"), mode=form["mode"], steps=form["steps"])
    result["write_binding"] = web._binding(job, form, result)
    return result


def validate(job, form, preview, mode, *, read_only=False):
    _contract(job, form, mode, read_only=read_only)
    _require(preview.get("mode") == mode and preview["platform"] == form["adapter"]
             and preview["steps"] == form["steps"] and not preview["missing"] and preview["values"]
             and (preview["account"] or preview["phone"]) and preview["files"].keys() == form["files"].keys()
             and all(job.get(k) for k in ("title", "city", "company")), "请重新预演并补齐信息")
    if not read_only:
        web._validate_write(job, form, preview, mode)


def _current_submission(cells):
    """Require one current state, or a single unambiguous compact record.

    DOM history/notes have already been separated from the current fields.
    Unknown layouts cannot turn a past progress milestone into success.
    """
    states = []
    marked = False
    for value in cells:
        match = re.fullmatch(r"(?:(?:当前)?(?:投递|申请)?状态|当前节点|Current status)\s*[:：]\s*(.*)",
                             value, re.I)
        if match:
            marked = True
            states.append(match[1])
        elif value in web._SUBMITTED or re.match(
                r"^(?:未|投递未|提交未|申请未|草稿|待提交|投递失败|提交失败|已?撤回|已?取消|已关闭|"
                r"已撤销|not submitted|draft|withdrawn|failed|cancelled)", value, re.I):
            states.append(value)
    if len(states) != 1 or states[0] not in web._SUBMITTED:
        return False
    return marked or (len(cells) in (4, 5) and cells[3] == states[0])


def _records(page, job, form, preview, before):
    url = form["history"]["url"]
    _go(page, url)
    body = web.history_snapshot(page)
    _identity(page, url, job, preview, mode="history")
    adapter = form["adapter"]
    counts = re.findall(r"(?:已完成的投递|投递记录|我的投递|我的申请|申请记录)\s*[(（]\s*(\d+)\s*[)）]", body)
    empty = re.search(r"还没有投递过任何职位|暂无投递记录|暂无申请记录|尚未投递职位", body)
    rows = page.locator(_WIDGETS[adapter]["row"] + ",tr:has(td),[role=row]:has([role=cell])")
    count = rows.count()
    _require(((count and not empty and counts == [str(count)]) or
              (not count and empty and counts in ([], ["0"]))) and count <= 100,
             "官网记录不完整，请本人核对投递历史")
    matches = []
    remote = []
    for i in range(count):
        row = rows.nth(i)
        _require(row.is_visible(), "存在不可见的投递记录")
        cells = [value.strip() for value in row.evaluate(web._RECORD_CELLS, web._MARKERS)]
        parts = set(cells)
        code = form["code"]
        codes = {m[1] for v in cells if (m := re.fullmatch(
            r"(?:(?:职位|岗位)(?:编号|编码|代码|ID)|Job ID)\s*[:：]?\s*([A-Za-z0-9_-]{1,80})",
            v, re.I | re.ASCII))}
        codes.update(m[1] for v in cells if (m := re.fullmatch(
            re.escape(job["title"]) + r"\s*[(（]([A-Za-z0-9_-]{1,80})[)）]", v)))
        # Also support the compact, ordered title / city / code / state / reference layout.
        if (len(cells) == 5 and cells[:2] == [job["title"], job["city"]]
                and _current_submission(cells) and re.fullmatch("[A-Za-z0-9_-]{1,80}", cells[2])):
            codes.add(cells[2])
        has_code = code in codes
        role = (job["title"] in parts or f"{job['title']}({code})" in parts
                or f"{job['title']}（{code}）" in parts)
        city = job["city"] in parts
        if has_code or role and city:
            _require(not before, "官网存在相似记录，禁止重复投递")
            _require(codes == {code} and role and city and _current_submission(cells),
                     "官网回执信息不一致或当前状态待确认")
            refs = [m[1] for v in cells if (m := re.fullmatch(
                r"(?:投递编号|回执编号|申请编号|申请单号|Application ID)\s*[:：]?\s*(.*)", v, re.I))]
            _require(len(refs) == 1 and web.valid_receipt(refs[0], code), "缺少唯一的回执编号")
            matches.append(refs[0])
        if before:
            values = row.evaluate("""(row, skip) => ['code','title','city'].map(k=>{
                const nodes=[...row.querySelectorAll('[data-job-'+k+'],.job-'+k)]
                  .filter(n=>!n.closest(skip) && n.getClientRects().length &&
                      getComputedStyle(n).visibility==='visible');
                return nodes.length===1 ? nodes[0].innerText.trim() : '';
            })""", web._EXCLUDED + "," + web._TIMELINE)
            if not all(values):
                # Unlabelled columns are only useful for an unambiguous known record.
                known = [(r.get("raw_code", r["code"]), r["title"], r["city"])
                         for r in preview.get("local_choices", [])
                         if r["code"] and r.get("raw_code", r["code"]) in (parts | codes)
                         and r["title"] in parts and r["city"] in parts]
                _require(len(known) == 1 and _current_submission(cells)
                         and all(not v or v == k for v, k in zip(values, known[0])),
                         "无法核实官网岗位明细")
                values = known[0]
            other, title, location = values
            _require(other.casefold() != code.casefold() and
                     (title, location) != (job["title"], job["city"]), "官网存在相似记录，禁止重复投递")
            _require(not codes or codes == {other}, "岗位编号证据冲突")
            remote.append((other, title, location))
    web.history_complete(page, body)
    _identity(page, url, job, preview, mode="history")
    if before:
        web.check_choices(preview, remote, raw=True)
    else:
        _require(len(matches) == 1, "不能确认唯一的官网回执")
        return dict(verified=True, receipt=matches[0])

def _shape_unchanged(page, form):
    fields, files, steps, action = _shape(page, form["adapter"], form["mode"])
    _require(fields == form["fields"] and files == {k: _trim_file(v) for k, v in form["files"].items()}
             and steps == form["steps"] and
             action == (None if form.get("transport") == "spa" else form["action"]),
             "网页结构、绑定或提交地址改变，需重新识别并授权")
    return _root(page)


def _node(root, name):
    _require(_IDENTIFIER.fullmatch(name), "控件名称无效")
    node = root.locator(f'[name="{name}"]')
    _require(node.count() == 1, "控件无法唯一定位")
    return node


def _button(root, words, *, final=False):
    locator = root.locator("button:visible,[role=button]:visible").filter(
        has_text=re.compile(r"^\s*(?:" + "|".join(re.escape(w) for w in words) + r")\s*$"))
    _require(locator.count() == 1 and locator.is_enabled()
             and locator.evaluate("""(b, final) => !b.name && !b.closest('a') &&
               !b.hasAttribute('formaction') && !b.hasAttribute('formmethod') &&
               !b.hasAttribute('formtarget') && !b.hasAttribute('formnovalidate') &&
               !b.hasAttribute('formenctype') && b.getAttribute('aria-disabled')!=='true' &&
               (!b.form || b.form === b.closest('form')) && (final || b.type !== 'submit')""", final),
             "无法唯一确认操作按钮")
    return locator


def _check_file(node, meta):
    actual = node.evaluate("""async e => {
        if (e.files.length !== 1) return null;
        const f=e.files[0], digest=await crypto.subtle.digest('SHA-256',await f.arrayBuffer());
        return {name:f.name,size:f.size,
          sha256:[...new Uint8Array(digest)].map(x=>x.toString(16).padStart(2,'0')).join('')};
    }""")
    _require(actual == meta, "附件内容与预览不一致")


def _verified_value(node, spec, value):
    expected = spec.get("codes", {}).get(value, value)
    _require(node.input_value() == expected and node.evaluate("n => n.validity.valid"),
             "字段回读或官网格式校验失败")
    if spec["kind"] == "select-one" and expected:
        _require(node.evaluate("n => n.selectedOptions.length===1 && n.selectedOptions[0].label") == value,
                 "官网选项标签不一致")
    return expected


def _readback(root, form, preview, reopened=False):
    web._education_notice(root.page, preview.get("partial_education"))
    expected = {}
    for name, spec in form["fields"].items():
        node = _node(root, name)
        web._check_ownership(node)
        value = preview["values"].get(name, "")
        actual = _verified_value(node, spec, value)
        if not spec["locked"]:
            expected[name] = actual.replace("\r\n", "\n").replace("\n", "\r\n")
    for name, meta in preview["files"].items():
        if reopened:
            _require(root.locator(f'[data-sha256="{meta["sha256"]}"]').count() == 1,
                     "官网未提供可核对的已保存附件摘要")
        else:
            _check_file(_node(root, name), meta)
        expected[name] = meta
    _require(expected, "没有可提交的字段")
    return expected


def _fill_steps(page, job, form, preview, preflight):
    for step in range(form["steps"]):
        root = _shape_unchanged(page, form)
        web._education_notice(page, preview.get("partial_education"))
        if form["mode"] == "apply":
            web._announcement(page, job)
        for name, spec in (form["fields"] | form["files"]).items():
            if spec["step"] != step:
                continue
            _identity(page, form["url"], job, preview, mode=form["mode"], code=form["code"])
            node = _node(root, name)
            node.wait_for(state="visible")
            web._check_ownership(node)
            _identity(page, form["url"], job, preview, mode=form["mode"], code=form["code"])
            web._check(preflight)
            web._education_notice(page, preview.get("partial_education"))
            if name in form["files"]:
                meta, payload = web._document(spec)
                _require(preview["files"][name] == meta, "附件已变更，请重新预演")
                web._check(preflight)
                node.set_input_files(payload)
                _check_file(node, meta)
                continue
            value = preview["values"].get(name, "")
            if node.input_value() != spec.get("codes", {}).get(value, value):
                _require(value and not spec["locked"] and node.is_enabled(),
                         "未确认的既有值或锁定值不一致")
                if spec["kind"] == "select-one":
                    node.select_option(value=spec["codes"][value])
                elif spec["kind"] == "combo":
                    node.click()
                    items = page.locator(_WIDGETS[form["adapter"]]["option"] + ",[role=option]").filter(
                        has_text=re.compile(r"^\s*" + re.escape(value) + r"\s*$"))
                    items.first.wait_for(state="visible")
                    _require(items.count() == 1 and items.is_enabled()
                             and items.get_attribute("aria-disabled") != "true", "下拉项缺失或不唯一")
                    _identity(page, form["url"], job, preview, mode=form["mode"], code=form["code"])
                    web._check(preflight)
                    items.click()
                else:
                    node.fill(value)
            _verified_value(node, spec, value)
        if step + 1 < form["steps"]:
            _identity(page, form["url"], job, preview, mode=form["mode"], code=form["code"])
            web._check(preflight)
            web._education_notice(page, preview.get("partial_education"))
            _button(root, _NEXT).click()
    return root


def _postcheck(page, job, form, preview):
    if form["mode"] == "apply":
        return _records(page, job, form, preview, False)
    _go(page, form["url"])
    _identity(page, form["url"], job, preview, mode="center")
    root = _shape_unchanged(page, form)
    _readback(root, form, preview, reopened=True)
    # This is a local comparison digest, not an official application receipt.
    digest = sha256(json.dumps(preview, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return dict(verified=True, receipt="profile-sha256:" + digest)


def _restrict(policy, form):
    docs = [form["url"]]
    if form["mode"] == "apply":
        docs.append(form["history"]["url"])
    policy.restrict(docs, form["reads"], form["assets"])


def execute(job, form, preview, user_dir, guard, preflight, confirm, mode):
    validate(job, form, preview, mode)
    _require(callable(guard), "需要独立的写入保护")
    web._check(preflight)
    with web._browser(form["url"], user_dir, form["channel"]) as (ctx, policy):
        _restrict(policy, form)
        review, page = ctx.new_page(), ctx.new_page()
        if mode == "apply":
            _records(review, job, form, preview, True)
        _go(page, form["url"])
        policy.seal(page, review, form["history"].get("url", form["url"]))
        policy.spa = form.get("transport") == "spa"
        policy.operation, policy.code = mode, form["code"]
        _expand(page, policy, job, preview, mode, form["code"], form["adapter"], form["url"],
                _groups(form["fields"]), preflight)
        root = _fill_steps(page, job, form, preview, preflight)
        _readback(root, form, preview)
        _button(root, _FINAL[mode], final=True).click(trial=True)
        page.bring_to_front()
        web._confirm(confirm, mode)
        web._check(preflight)
        if mode == "apply":
            _records(review, job, form, preview, True)
        _identity(page, form["url"], job, preview, mode=mode, code=form["code"])
        root = _shape_unchanged(page, form)
        policy.payload = _readback(root, form, preview)
        button = _button(root, _FINAL[mode], final=True).element_handle()
        if mode == "apply":
            web._announcement(page, job)
        web._education_notice(page, preview.get("partial_education"))
        validate(job, form, preview, mode)
        web._check(guard)
        try:
            policy.post = form["action"]
            with page.expect_response(
                    lambda r: r.url == form["action"] and r.request.method == "POST") as posted:
                button.click(timeout=1500)
            _require(policy.post is None and posted.value.ok, "写入结果待核实")
            return _postcheck(review, job, form, preview)
        except Exception:
            return dict(verified=False, receipt="")
        finally:
            policy.post = None


def verify(job, form, preview, user_dir, mode):
    validate(job, form, preview, mode, read_only=True)
    try:
        with web._browser(form["url"], user_dir, form["channel"]) as (ctx, policy):
            _restrict(policy, form)
            return _postcheck(ctx.new_page(), job, form, preview)
    except Exception:
        return dict(verified=False, receipt="")
