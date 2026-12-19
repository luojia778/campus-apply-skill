"""Local draft extraction and extractive résumé tailoring. Never confirms a draft."""
from __future__ import annotations

import copy
import json
import re
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

_BLANK = Path(__file__).resolve().parents[1] / "assets" / "blank.json"
_BYTES = 12 * 1024 * 1024
_ROWS = {
    "education": ("school", "degree", "major", "start", "end", "gpa", "description"),
    "projects": ("name", "role", "start", "end", "description"),
    "internships": ("company", "role", "start", "end", "description"),
}
_LISTS = ("skills", "awards", "certificates")
_LABELS = {
    "name": r"姓\s*名|Name",
    "email": r"电子邮箱|邮箱|E-?mail",
    "phone": r"联系电话|联系方式|手机(?:号码?)?|电话|Phone",
    "major": r"专业(?:名称)?|Major",
    "degree": r"(?:最高)?学历|Degree",
    "graduation_year": r"(?:预计)?毕业(?:时间|年份|日期|年)|届别|Graduation(?: year)?",
    "english": r"英语(?:水平|等级|成绩)?|English",
    "gpa": r"GPA|绩点",
    "school": r"院校|学校|毕业院校|School",
}
_TAG = re.compile(
    r"(?:^|[|\s，,；;])(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _LABELS.items()) + r")\s*[:：]\s*",
    re.I,
)
_HEADERS = {
    "education": "教育背景|教育经历|教育|Education",
    "projects": "项目经历|项目经验|项目|Projects?",
    "internships": "实习经历|实习经验|工作经历|实习|Internships?",
    "awards": "荣誉奖项|获奖经历|获奖情况|奖项|Awards?",
    "skills": "专业技能|技能特长|技能|Skills?",
    "certificates": "技能证书|证书|Certificates?",
}
_HEADER = re.compile(
    "(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _HEADERS.items()) + r")(?:\s*[:：]\s*(.*))?$", re.I
)
_OTHER_SECTION = re.compile(
    r"(?:自我评价|个人简介|求职意向|家庭(?:情况|信息|成员)|基本信息|个人信息|其他信息|"
    r"联系方式|社团活动|兴趣爱好|推荐人|References?|Summary|About me)(?:\s*[:：].*)?$", re.I
)
_ASSOCIATE = r"专科|大专|高职|Associate(?:['’]s)?(?: Degree)?"
_DEGREE = re.compile(_ASSOCIATE + r"|本科|学士|硕士(?:研究生)?|博士(?:研究生)?|研究生|Bachelor|Master|PhD", re.I)
DISPLAY_DEFAULTS = {"show_gpa": True, "show_associate": True, "education": "all"}
_EMAIL = re.compile(r"(?<![\w.+-])[a-zA-Z0-9_.+-]{1,64}@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
_DATE = r"(?:19|20)\d\d(?:[-./年](?:1[0-2]|0?[1-9])月?)?"
_RANGE = re.compile(rf"({_DATE})\s*(?:至|[-—–~～])\s*({_DATE}|至今|现在|present)", re.I)


def _read_docx(path):
    word = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as archive:
        with archive.open("word/document.xml") as stream:
            xml = stream.read(_BYTES + 1)
    if len(xml) > _BYTES or b"<!DOCTYPE" in xml.replace(b"\0", b""):
        raise ValueError("不支持超大或带 DTD 的 Word 文档")
    root = ET.fromstring(xml)
    # Read document text (including table cells) without following linked resources.
    return "\n".join(
        "".join(
            (node.text or "") if node.tag == word + "t" else
            "\n" if node.tag == word + "br" else
            "\t" if node.tag == word + "tab" else ""
            for node in p.iter()
        ) for p in root.iter(word + "p")
    )


def _read(path):
    if str(path).startswith(("\\\\", "//")):
        raise ValueError("请使用本地简历")
    if not path.is_file() or path.stat().st_size > _BYTES:
        raise ValueError("请选择不超过 12 MiB 的简历文件")
    ext = path.suffix.lower()
    if ext in (".txt", ".md"):
        text = path.read_text(encoding="utf-8-sig")
    elif ext == ".docx":
        try:
            text = _read_docx(path)
        except (zipfile.BadZipFile, KeyError, ET.ParseError, RuntimeError) as exc:
            raise ValueError("请检查 Word 文档并另存为未加密的 DOCX") from exc
    elif ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise ValueError("文字型 PDF 需要 pypdf，请经本人确认后在专用环境单独准备 pdf 组件，或使用 TXT、DOCX") from exc
        with path.open("rb") as stream:
            pdf = PdfReader(stream)
            if pdf.is_encrypted or len(pdf.pages) > 30:
                raise ValueError("请提供未加密、最多 30 页的文本 PDF")
            text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    else:
        raise ValueError("请使用 TXT、Markdown、DOCX 或 PDF，旧版 DOC 请先另存为 DOCX")
    if not text.strip():
        raise ValueError("未找到文本，扫描件请先在本地进行 OCR")
    if len(text) > 200_000:
        raise ValueError("简历正文过长")
    return text


def _entry(section, line, rows):
    dates = _RANGE.search(line)
    if rows and not dates and (line.startswith(("•", "-", "·")) or
                               re.match(r"(?:职责|成果|描述|项目描述|工作内容)[:：]", line)):
        rows[-1]["description"] = (rows[-1].get("description", "") + "\n" + line).strip()
        return
    row = {}
    if dates:
        row["start"], row["end"] = dates.groups()
        line = _RANGE.sub("", line, count=1)
    cells = [s.strip() for s in re.split(r"[|｜\t]", line) if s.strip()]
    if section == "education":
        # A single unstructured line is evidence, not a guessed school or degree.
        if len(cells) == 1:
            parts = cells[0].split()
            if len(parts) == 3 and re.search(r"大学|学院|学校", parts[0]):
                cells = parts
        if len(cells) >= 3 and (_DEGREE.fullmatch(cells[1]) or _DEGREE.fullmatch(cells[2])):
            major, degree = (2, 1) if _DEGREE.fullmatch(cells[1]) else (1, 2)
            row.update(school=cells[0], major=cells[major], degree=cells[degree])
            cells = cells[3:]
    elif len(cells) >= 2:
        row["name" if section == "projects" else "company"] = cells[0]
        if len(cells) >= 3:
            row["role"] = cells[1]
            cells = cells[2:]
        else:
            cells = cells[1:]
    if cells:
        row["description"] = " | ".join(cells)
    if row:
        rows.append(row)


# Match labels, section titles and form identifiers, including camelCase keys.
_THIRD = re.compile(
    r"(?:紧急|应急|备用)\s*(?:联[系络]|电话|手机|邮箱)|联[系络]人|"
    r"家庭(?:情况|信息|成员|关系)|第三方联系人|辅导员|导师|班主任|指导老师|指导教师|"
    r"counsell?or|advis[oe]r|mentor|supervisor|tutor|"
    r"家属|亲属|家长|监护人|配偶|父亲|母亲|父母|推荐人|内推人|证明人|推荐老师|"
    r"emergency|(?:urgent|emergent)[\s_.-]*contact|contact[\s_.-]*person|"
    r"next[\s_.-]*of[\s_.-]*kin|family[\s_.-]*(?:members?|contacts?|info|phone)|"
    r"(?<![a-z])(?:parents?|relatives?|father|mother|guardian|spouse|references?|referee|"
    r"referrer|recommender|recommendation)", re.I)
_OWNER = re.compile(
    rf"(?P<other>{_THIRD.pattern})|"
    r"(?<!\w)(?P<self>(?:本人|应聘者|应聘人|求职者|申请人|个人)"
    r"(?=\s*(?:基本信息|信息|资料|姓名|电话|手机|邮箱|联系|电子邮箱|[:：]|$))|"
    r"(?:applicant|candidate|personal details)(?=\s|[:：]|$))"
    r"\s*(?:信息|资料)?\s*[:：]?\s*", re.I)


def third_party(text):
    """Conservative role check shared by résumé import and form matching."""
    normalized = unicodedata.normalize("NFKC", text or "")
    normalized = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", normalized)
    return bool(_THIRD.search(normalized) or _THIRD.search(re.sub(r"[\s_.-]+", "", normalized)))


def _candidate_lines(text):
    """Avoid treating a referee, relative or emergency contact as the applicant."""
    private_block = False
    inline_contact = False
    for raw in text.splitlines():
        line = raw.strip().lstrip("#").strip()
        if not line:
            continue
        if _HEADER.fullmatch(line):
            private_block = False
            inline_contact = False
        # A bare phone/email may still belong to a preceding third-party heading.
        # Split a mixed line at explicit owner changes *before* parsing labels.
        start = 0
        for owner in _OWNER.finditer(line):
            fragment = line[start:owner.start()].strip(" \t|｜，,；;")
            # A suffix such as "phone (referee)" qualifies the preceding
            # field. Drop ambiguous text instead of treating it as the owner.
            suffix = owner["other"] and fragment.endswith(("（", "(", "[", "【"))
            if fragment and not private_block and not suffix and _safe_fragment(fragment):
                yield fragment
            # Generic subheadings (basic/contact info) inherit the enclosing owner.
            private_block = bool(owner["other"])
            inline_contact = False
            yield "其他信息" if private_block else "个人信息"
            start = owner.end()
        fragment = line[start:].strip(" \t|｜，,；;")
        if private_block:
            # A standalone family heading owns its whole section. After an
            # inline contact allow separate academic labels, but never resume
            # importing contacts until an explicit owner or section change.
            tags = list(_TAG.finditer(fragment))
            if start:
                inline_contact = any(t.lastgroup in ("email", "phone") for t in tags)
            elif (inline_contact and tags and tags[0].start() == 0 and
                  all(t.lastgroup in ("degree", "major", "graduation_year", "school", "english")
                      for t in tags) and not _EMAIL.search(fragment) and
                  not re.search(r"\d{7}", fragment) and _safe_fragment(fragment)):
                yield fragment
        elif third_party(fragment):
            private_block = True
            yield "其他信息"
        elif fragment and _safe_fragment(fragment):
            yield fragment


def _safe_fragment(line):
    return not third_party(line) and not re.search(
        r"(?:身份证|家庭住址|证件编号|密码|验证码|access[_ -]?token|api[_ -]?key|password)\s*[:：=号]",
        line, re.I)


def parse(path) -> dict:
    """Return an editable, unconfirmed profile. Conflicting labels stay empty."""
    text = _read(Path(path))
    profile = json.loads(_BLANK.read_text(encoding="utf-8"))
    labels = {k: set() for k in _LABELS}
    section = None
    lines = list(_candidate_lines(text))
    consumed = -1
    for index, line in enumerate(lines):
        if index == consumed or not line:
            continue
        # Adjacent cells of a Word table may be delivered as separate paragraphs.
        if _TAG.fullmatch(line.rstrip("：:") + ":") and index + 1 < len(lines):
            candidate = lines[index + 1]
            if (not _TAG.search(candidate) and not _TAG.fullmatch(candidate + ":")
                    and not _HEADER.fullmatch(candidate) and not _OTHER_SECTION.fullmatch(candidate)):
                line = line.rstrip("：:") + ":" + candidate
                consumed = index + 1
        header = _HEADER.fullmatch(line)
        if header:
            section = next(k for k in _HEADERS if header[k])
            line = header.groups()[-1]
            if not line:
                continue
        tags = list(_TAG.finditer(line))
        if tags:
            for i, tag in enumerate(tags):
                value = line[tag.end():tags[i + 1].start() if i + 1 < len(tags) else None]
                # Do not append a second, unrelated labeled value to this field.
                value = re.split(r"(?:[|\s，,；;])[^ |\s:：]{1,15}[:：]", value, 1)[0]
                value = value.strip(" \t|，,；;")
                if tag.lastgroup == "graduation_year":
                    years = re.findall(r"\b(?:19|20)\d\d(?!\d)", value)
                    value = int(years[0]) if len(years) == 1 else None
                if value:
                    labels[tag.lastgroup].add(value)
            section = None
        elif _OTHER_SECTION.fullmatch(line) or re.fullmatch(r"[\u4e00-\u9fff]{2,8}[:：]", line):
            section = None
        elif section in _ROWS:
            _entry(section, line, profile[section])
        elif section in _LISTS:
            values = re.split(r"[、,，;；|]", line) if section == "skills" else [line]
            for val in values:
                if val.strip() and val.strip() not in profile[section]:
                    profile[section].append(val.strip())
    # Only look for unlabeled contacts in the header, not project descriptions.
    header = []
    for line in lines[:15]:
        if _HEADER.fullmatch(line):
            break
        if line == "其他信息":
            continue
        header.append(line)
    contacts = "\n".join(header)
    if not labels["email"]:
        labels["email"].update(_EMAIL.findall(contacts))
    if not labels["phone"]:
        labels["phone"].update(re.findall(r"(?<!\d)1[3-9]\d{9}(?!\d)", contacts))
    for key, values in labels.items():
        if key != "school" and len(values) == 1:
            profile[key] = next(iter(values))
    if len(labels["school"]) == 1 and not profile["education"]:
        profile["education"].append({"school": next(iter(labels["school"]))})
    if len(profile["education"]) == 1:
        for key in ("major", "degree"):
            if not labels[key]:
                profile[key] = profile["education"][0].get(key, "")
    if not any(value for key, value in profile.items() if key not in ("preferences", "display")):
        raise ValueError("未识别到明确的简历字段，请检查标签或使用空白模板手动录入")
    return profile


def validate(profile) -> list[str]:
    """Check structure only. Authorization and portal completeness are separate."""
    if not isinstance(profile, dict):
        return ["资料必须是 JSON 对象"]
    blank = json.loads(_BLANK.read_text(encoding="utf-8"))
    errors = []
    if profile.keys() - blank.keys():
        errors.append("存在未定义的顶层字段，请按模板核对")
    for key, default in blank.items():
        value = profile.get(key, default)
        if isinstance(default, str) and not isinstance(value, str):
            errors.append(f"{key} 应为文本")
    if not isinstance(profile.get("name"), str) or not profile["name"].strip():
        errors.append("请补充姓名")
    if profile.get("email") and not _EMAIL.fullmatch(str(profile["email"])):
        errors.append("请核对邮箱格式")
    if profile.get("phone") and not re.fullmatch(r"\+?[\d() -]{5,25}", str(profile["phone"])):
        errors.append("请核对联系电话")
    year = profile.get("graduation_year")
    if year is not None and (type(year) is not int or not 1900 <= year <= 2200):
        errors.append("毕业年份应填四位整数或 null")
    for key in _ROWS:
        rows = profile.get(key, [])
        if not isinstance(rows, list) or not all(
            isinstance(r, dict) and r and not r.keys() - set(_ROWS[key])
            and all(isinstance(s, str) for s in r.values()) for r in rows
        ):
            errors.append(f"{key} 应按模板填写多段经历")
    try:
        display_settings(profile)
    except ValueError as exc:
        errors.append(str(exc))
    pref = profile.get("preferences", {})
    if not isinstance(pref, dict) or pref.keys() - blank["preferences"].keys():
        errors.append("preferences 应按模板填写")
        return errors
    for key in (*_LISTS, "cities", "industries", "roles", "company_types", "locations", "exclude"):
        items = (profile if key in _LISTS else pref).get(key, [])
        if not isinstance(items, list) or not all(isinstance(s, str) and s.strip() for s in items):
            errors.append(f"{key} 应为非空字符串组成的数组")
    for key, minimum in (("salary", 0), ("max_choices", 1)):
        n = pref.get(key, 1)
        if key == "salary" and n is None:
            continue
        if type(n) is not int or n < minimum:
            errors.append(f"{key} 应为不小于 {minimum} 的整数")
    if pref.get("travel") is not None and not isinstance(pref["travel"], bool):
        errors.append("travel 应为 true、false 或 null")
    return errors


def display_settings(profile):
    settings = profile.get("display", {})
    if not isinstance(settings, dict) or settings.keys() - DISPLAY_DEFAULTS.keys():
        raise ValueError("display 应按模板填写")
    settings = {**DISPLAY_DEFAULTS, **settings}
    if any(type(settings[key]) is not bool for key in ("show_gpa", "show_associate")):
        raise ValueError("show_gpa 和 show_associate 应为 true 或 false")
    if settings["education"] not in ("all", "highest"):
        raise ValueError("education 应为 all 或 highest")
    return settings


def _level(degree):
    degree = unicodedata.normalize("NFKC", degree)
    for i, pattern in enumerate((_ASSOCIATE, r"本科|学士|Bachelor", r"硕士|Master", r"博士|Ph\.?D"), 1):
        if re.search(pattern, degree, re.I):
            return i
    return 0


def permitted_text(profile, value):
    """Compare normalized labels only. Never rewrite the applicant's stored text."""
    settings = display_settings(profile)
    compact = re.sub(r"[\s.\u200b-\u200d\ufeff]+", "", unicodedata.normalize("NFKC", value)).casefold()
    if not settings["show_gpa"] and re.search("gpa|绩点|gradepointaverage", compact):
        return False
    if not settings["show_associate"] and re.search("专科|大专|高职|associate['’]?s?degree", compact):
        return False
    return True


def display_profile(profile):
    """Build a separate view for optional résumé content. Screen on the full record."""
    settings = display_settings(profile)
    view = copy.deepcopy(profile)
    rows = view.get("education", [])
    if settings["education"] == "highest" and rows:
        levels = [_level(row.get("degree", "")) for row in rows]
        if not all(levels):
            raise ValueError("仅展示最高学历前，请核对每段教育经历的学历")
        highest = max(levels)
        rows[:] = [row for row, level in zip(rows, levels) if level == highest]
        if view.get("degree") and _level(view["degree"]) != highest:
            raise ValueError("最高学历与教育经历不一致，请人工核对")
    if not settings["show_associate"]:
        rows[:] = [row for row in rows if _level(row.get("degree", "")) != 1
                   and permitted_text({"display": {"show_associate": False}}, " ".join(row.values()))]
        if _level(view.get("degree", "")) == 1:
            view.update(degree="", major="", gpa="", graduation_year=None)
    if not settings["show_gpa"]:
        view["gpa"] = ""
        for row in rows:
            row.pop("gpa", None)
    if not settings["show_associate"] or not settings["show_gpa"]:
        # Omit whole labelled free-text claims instead of rewriting their meaning.
        for group in _ROWS:
            for row in view.get(group, []):
                for key, value in list(row.items()):
                    if not permitted_text(profile, value):
                        del row[key]
        for key in _LISTS:
            if key in view:
                view[key] = [value for value in view[key] if permitted_text(profile, value)]
        for key in ("english", "major", "degree"):
            if not permitted_text(profile, view.get(key, "")):
                view[key] = ""
    return view


def _terms(text):
    tokens = set(re.findall(r"[a-z][a-z0-9.+#-]*", text.lower()))
    for word in re.findall(r"[\u4e00-\u9fff]+", text):
        tokens.update(word[i:i + 2] for i in range(len(word) - 1))
    return tokens


def tailor(profile, job, limit: int = 500) -> str:
    """Rank whole facts from a reviewed profile. Respect HTML UTF-16 limits."""
    if type(limit) is not int or limit < 1:
        raise ValueError("字数限制应为正整数")
    profile = display_profile(profile)
    title, jd = (_terms(job.get(k) or "") for k in ("title", "jd"))

    def score(value):
        terms = _terms(value)
        return 3 * len(terms & title) + len(terms & jd)

    facts = []
    for key, label in (("projects", "项目"), ("internships", "实习"), ("education", "教育")):
        for row in profile.get(key, []):
            details = [row.get(k, "") for k in _ROWS[key] if k not in ("start", "end", "gpa")]
            if row.get("gpa"):
                details.append("GPA " + row["gpa"])
            fact = " · ".join(s.strip() for s in details if s.strip())
            if fact:
                facts.append(f"{label}｜{fact}")
    if not profile.get("education"):
        summary = " · ".join(profile[k] for k in ("major", "degree") if profile.get(k))
        if summary:
            facts.append("教育｜" + summary)
    for key, label in (("skills", "技能"), ("awards", "奖项"), ("certificates", "证书")):
        facts.extend(f"{label}｜{s}" for s in profile.get(key, []))
    if profile.get("english"):
        facts.append("英语｜" + profile["english"])
    selected = []
    for fact in sorted(dict.fromkeys(facts), key=score, reverse=True):
        if not permitted_text(profile, fact):
            continue
        size = len(fact.encode("utf-16-le")) // 2 + bool(selected)
        if size <= limit:
            selected.append(fact)
            limit -= size
    if not selected:
        raise ValueError("未找到长度合适的完整事实，请补充经历或提高字数限制")
    return "\n".join(selected)
