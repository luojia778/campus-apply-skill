"""Public job discovery. No profile access, saved login or direct API requests."""
import csv
import hashlib
import io
import json
import re
import time
from collections import Counter
from contextlib import contextmanager
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import jobs
import session040

JINLI = "锦鲤求职"
OFFER = "Offer派"
ENTRY = {JINLI: "https://jinliqiuzhi.com/jobs/xiaozhao/",
         OFFER: "https://www.offerpai.com.cn/jobs"}
_CARD = ".jobs-page__job-card"
_EMPTY = re.compile(r"暂无(?:符合条件的|相关|匹配的)?岗位|没有找到(?:符合条件的|相关)?岗位")
_END = re.compile(r"没有更多|已经到底|已加载全部|到底了")
_FIELDS = {
    "公司": "company", "公司名称": "company", "企业": "company", "企业名称": "company",
    "岗位": "title", "岗位名称": "title", "职位": "title", "职位名称": "title",
    "城市": "city", "地点": "city", "工作地点": "city", "工作城市": "city",
    "学历": "degree", "学历要求": "degree", "专业": "major", "专业要求": "major",
    "企业性质": "company_type", "公司类型": "company_type", "届别": "cohort",
    "岗位链接": "url", "链接": "url", "详情链接": "url", "来源链接": "url",
    "发布日期": "published", "发布时间": "published", "JD": "jd", "岗位描述": "jd",
    "行业": "industry", "招聘分类": "category", "更新标签": "updated_label",
    "官网岗位编号": "job_code", "截止日期": "deadline",
}


def _platform(value):
    key = str(value).strip().lower()
    if key in ("锦鲤", JINLI, "jinli"):
        return JINLI
    if key in ("offer派", "offerpai"):
        return OFFER
    raise ValueError("来源可选锦鲤求职或 Offer派")


def _entry(item, platform):
    # Never copy form fields, arbitrary metadata, scripts or private instructions.
    result = {"platform": platform}
    for key, value in item.items():
        key = _FIELDS.get(key, key)
        if key in _FIELDS.values() and isinstance(value, (str, int)):
            result[key] = str(value).strip()
    if not result.get("title"):
        raise ValueError("缺少岗位名称")
    link = result.get("url", "")
    if not link or link == ENTRY[platform]:
        if not result.get("company"):
            raise ValueError("无独立详情链接的线索还需要公司名")
        result.update(url=ENTRY[platform], listing_only=True)
    else:
        u = jobs._url(urljoin(ENTRY[platform], link))
        if jobs._platform(u.hostname) == platform:
            if not re.fullmatch(jobs.SITES[platform][1], u.path):
                raise ValueError("需要独立的岗位详情链接")
            result["url"] = u._replace(query="", fragment="").geturl()
        else:
            # An employer link is an unverified lead, never a confirmed posting.
            result["url"] = u.geturl()
    if result.get("published"):
        result["published"] = result["published"][:10]
    if type(item.get("open")) is bool:
        result["open"] = item["open"]
    return jobs._clean(result)


class _SavedHTML(HTMLParser):
    """Parse a user's authorized local export as inert text. Never run its JS."""

    def __init__(self, platform):
        super().__init__()
        self.platform = platform
        self.items = []
        self.skip = 0
        self.field = None
        self.row = None
        self.link = None
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "template", "noscript", "svg"):
            self.skip += 1
        if self.skip:
            return
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag == "article" or set(classes).intersection(("jobs-page__job-card", "jl-card", "jl-item")):
            self.finish()
            self.row = {}
        if tag == "a" and attrs.get("href"):
            link = urljoin(ENTRY[self.platform], attrs["href"])
            u = urlsplit(link)
            if (self.row and u.hostname and jobs._platform(u.hostname) == self.platform
                    and u.path.startswith("/companies/")):
                self.field = "company"
            if (u.hostname and jobs._platform(u.hostname) == self.platform and
                    re.fullmatch(jobs.SITES[self.platform][1], u.path)):
                if self.row and self.row.get("url") and self.row["url"] != link:
                    self.finish()
                self.link = link
                if self.row is None:
                    self.row = {}
                self.row["url"] = link
                label = attrs.get("aria-label") or ""
                if label.startswith("查看详情："):
                    self.row["title"] = label.split("：", 1)[1]
        mapping = {"jobs-page__card-title": "title", "jobs-page__card-company-name": "company",
                   "jobs-page__card-publish-time": "updated_label",
                   "jobs-page__card-company-type": "company_type", "jobs-page__card-tag": "tag",
                   "jl-title": "title", "jl-company": "company", "jl-city": "city",
                   "jl-summary": "jd", "jl-major": "major", "jl-degree": "degree",
                   "jl-company-type": "company_type", "job-title": "title"}
        for name in classes:
            if name in mapping:
                if self.row is None:
                    self.row = {}
                self.field = mapping[name]
                if name == "jl-summary":
                    self.row["_partial_description"] = True

    def handle_endtag(self, tag):
        if tag in ("script", "style", "template", "noscript", "svg"):
            self.skip = max(self.skip-1, 0)
        if self.skip:
            return
        self.field = None
        if tag == "a":
            self.link = None
        if tag == "article":
            self.finish()

    def handle_data(self, data):
        data = " ".join(data.split())
        if self.skip or not data:
            return
        self.text.append(data)
        if self.row is None:
            return
        if self.field == "tag":
            self.row.update(_tags([data]))
        elif self.field:
            self.row[self.field] = data
        elif self.link and not re.match(r"(查看)?详情", data):
            self.row.setdefault("title", data)
        elif re.match(r"^(专业|学历)[：:]", data):
            self.row[_FIELDS[data[:2]]] = data[3:].strip()
        elif re.match(r"^时间\s*\d{4}-", data):
            self.row["published"] = data[2:].strip()[:10]

    def finish(self):
        if self.row and self.row.get("title"):
            self.items.append(self.row)
        self.row = None


def _labeled(text):
    row, rows = {}, []
    for line in text.splitlines():
        match = re.fullmatch(r"\s*([^:：]{1,12})\s*[:：]\s*(.+)", line)
        if not match:
            continue
        field = _FIELDS.get(match[1].strip())
        if field:
            if field in row and field in ("title", "company"):
                rows.append(row)
                row = {}
            row[field] = match[2].strip()
    if row:
        rows.append(row)
    return rows


def _copied(text, platform):
    """Read visible card text pasted by the user, not a whole page's scripts."""
    rows = []
    marker = r"(?:查看)?详情\s*→" if platform == JINLI else "去投递"
    for block in re.split(r"(?m)^\s*" + marker + r"\s*$", text):
        lines = [s.strip() for s in block.splitlines() if s.strip()]
        if len(lines) < 5 or "校招" not in lines:
            continue
        index = lines.index("校招")
        if platform == JINLI:
            dates = [i for i, s in enumerate(lines[:index])
                     if re.fullmatch(r"时间\s*\d{4}-\d\d-\d\d", s)]
            if len(dates) != 1 or "AI一键网申" not in lines:
                continue
            stamp = dates[0]
            stop = lines.index("AI一键网申")
            if stamp < 1 or stop <= index + 1:
                continue
            title = stamp - 1
            if re.fullmatch(r"[\d.~-]+[kK]|面议", lines[title]):
                title -= 1
            if title < 0:
                continue
            tags = lines[stamp+1:index]
            row = dict(title=lines[title], company=lines[stop-1],
                       published=lines[stamp][-10:], category="校招")
            if re.search("企业|国企|央企|民营|外资|事业单位", row["company"]) and stop > index+2:
                row.update(company_type=row["company"], company=lines[stop-2])
                stop -= 1
            if tags and not re.search("学历|专科|大专|本科|硕士|博士|届|不限", tags[0]):
                row["city"] = tags[0]
            for tag in tags:
                if re.search("专科|大专|本科|硕士|博士", tag):
                    row["degree"] = tag
                if "届" in tag:
                    row["cohort"] = tag
            for fields in _labeled("\n".join(lines[index+1:stop-1])):
                if fields.get("major"):
                    row["major"] = fields["major"]
        else:
            dates = [i for i, s in enumerate(lines) if re.fullmatch(r"\d\d-\d\d更新", s)]
            if len(dates) != 1 or index < 2 or dates[0] <= index + 2:
                continue
            stamp = dates[0]
            row = dict(title=lines[index-2], city=lines[index-1], degree=lines[index+1],
                       category="校招", company=lines[stamp-1], updated_label=lines[stamp])
            if re.search("企业|国企|央企|民营|外资|事业单位", row["company"]):
                row.update(company_type=row["company"], company=lines[stamp-2])
        rows.append(row)
    return rows


def _saved(path, platform):
    path = Path(path)
    if path.suffix.lower() not in (".html", ".htm", ".txt", ".csv", ".json"):
        raise ValueError("可读取 HTML、TXT、CSV 或 JSON")
    if not path.is_file() or path.stat().st_size > 10_000_000:
        raise ValueError("保存页必须是 10 MB 以内的普通文件")
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        rows = json.loads(text)
    elif path.suffix.lower() in (".html", ".htm"):
        parser = _SavedHTML(platform)
        parser.feed(text)
        parser.close()
        parser.finish()
        visible = "\n".join(parser.text)
        rows = parser.items or _copied(visible, platform) or _labeled(visible)
    elif path.suffix.lower() == ".csv" or "\t" in text.split("\n", 1)[0]:
        delimiter = "\t" if "\t" in text.split("\n", 1)[0] else ","
        rows = list(csv.DictReader(io.StringIO(text), delimiter=delimiter))
    else:
        rows = _copied(text, platform) or _labeled(text)
    if not isinstance(rows, list) or not rows:
        raise ValueError("未发现岗位，请使用带岗位名和公司名的表格或文本")
    return rows


def _tags(tags):
    row = {}
    for value in tags:
        if value in ("实习", "校招", "社招"):
            row["category"] = value
        elif re.fullmatch(r"大专|专科|本科|硕士|博士|不限|研究生|高中|中专", value):
            row["degree"] = value
        elif value:
            row["city"] = value
    return row


# The page itself issues these same-origin XHRs for a read-only search. We
# neither submit requests directly nor access response content or account state.
_LIST = "/api/public/job/list"
_HOST = urlsplit(ENTRY[OFFER]).hostname


def _allowed(request):
    u = urlsplit(request.url)
    if (u.scheme != "https" or u.netloc != _HOST or u.fragment or "%" in u.path
            or "//" in u.path or any(p in {".", ".."} for p in u.path.split("/"))):
        return False
    if request.method == "POST":
        return request.resource_type == "xhr" and not u.query and u.path in (_LIST, "/api/job/list/count")
    if request.method != "GET":
        return False
    if request.resource_type == "document":
        return bool(re.fullmatch(r"/jobs(?:/\d+)?/?", u.path))
    if request.resource_type in ("script", "stylesheet"):
        return bool(re.fullmatch(r"/[\w./-]+\.(?:css|m?js)", u.path))
    return request.resource_type in ("xhr", "fetch") and bool(re.fullmatch(
        r"/api/(?:public/)?(?:job/(?:detail|info)(?:/\d+)?|job/\d+|job/count|"
        r"job/(?:industry|category|city)/hot|job/major/options|industries/tree|"
        r"(?:major|city|industry|category|education|province)/(?:tree|list))", u.path))


def _guard(route):
    if not _allowed(route.request):
        route.abort()
        return
    try:
        response = route.fetch(max_redirects=0, timeout=18000, headers={
            "cookie": "", "authorization": "", "referer": ""})
        if 300 <= response.status < 400:
            route.abort()
            return
        route.fulfill(response=response, headers={k: v for k, v in response.headers.items()
                                                   if k.lower() != "set-cookie"})
    except Exception:
        route.abort()


def _public_term(value):
    if (not re.fullmatch(r"[\u3400-\u9fffA-Za-z0-9 +.#&-]{1,42}", value)
            or len(re.sub(r"\D", "", value)) >= 7
            or re.search(r"身份证|邮箱|电话|密码|登录|https?", value, re.I)):
        raise ValueError("只允许公开的简短检索词，请删除联系方式等个人信息")
    return value


@contextmanager
def _browser(channel):
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError:
        raise ValueError("动态检索需要 Playwright，请运行环境检查") from None
    if channel not in ("chrome", "msedge", "chromium"):
        raise ValueError("请选 chrome、msedge 或 chromium")
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=None if channel == "chromium" else channel,
                                         headless=True, args=["--disable-background-networking"])
            try:
                context = browser.new_context(locale="zh-CN", service_workers="block",
                                              accept_downloads=False)
                context.route("**/*", _guard)
                context.route_web_socket("**/*", lambda route: route.close())
                page = context.new_page()
                page.set_default_timeout(15000)
                page.set_default_navigation_timeout(30000)
                yield _Offer(page)
            finally:
                browser.close()
    except Error:
        raise ValueError("公开页面不可用、结构有变或浏览器缺失。检查环境后再续查") from None


class _Offer:
    """Drive only the public job radar UI. Stop on access controls or drift."""

    def __init__(self, page):
        self.page = page
        self.cards = page.locator(_CARD)
        self.applied = {}
        self.notes = []
        self.count = 0
        self.start = 0

    def _check(self):
        if (len(self.page.context.pages) != 1 or not re.fullmatch(
                r"https://www\.offerpai\.com\.cn/jobs(?:/\d+)?/?", self.page.url)):
            raise ValueError("页面离开公开岗位区，已停止")
        if self.page.get_by_text(re.compile(r"^(请先登录|拖动滑块|安全验证|访问过于频繁|请完成验证)")).first.is_visible():
            raise ValueError("需要登录、验证或已限流，停止自动检索")

    def _change(self, action):
        self._check()
        with self.page.expect_response(lambda r: urlsplit(r.url).path == _LIST) as received:
            action()
        response = received.value
        if not response.ok:
            raise ValueError("公开列表不可用或访问受限，已停止")
        response.finished()
        self.page.wait_for_timeout(400)
        self._check()

    def _dropdown(self, name, value):
        self.page.locator(f':text-is("{name}"):visible').first.click()
        self._change(self.page.locator(".list-filter-panel__filter-dropdown-item:visible").filter(
            has_text=re.compile("^"+re.escape(value)+"$")).first.click)

    def open(self, remote):
        failed = []
        def observe(response):
            if (urlsplit(response.url).path == _LIST and not response.ok):
                failed.append(response.status)
        self.page.on("response", observe)
        resp = self.page.goto(ENTRY[OFFER], wait_until="domcontentloaded")
        if not resp or not resp.ok:
            raise ValueError("公开岗位入口不可用")
        self._check()
        for _ in range(60):
            if failed:
                raise ValueError(f"公开列表返回 HTTP {failed[0]}，未确认岗位数量。保留断点，请稍后再查")
            if self.cards.first.is_visible():
                break
            self.page.wait_for_timeout(250)
        else:
            self._check()
            raise ValueError("未加载到可核对的公开列表，不能认定没有岗位")
        self._dropdown("招聘分类", "校招")
        if remote.get("city"):
            value = remote["city"].removesuffix("市")
            chip = self.page.locator(".list-filter-panel__filter-chip:visible").filter(
                has_text=re.compile("^" + re.escape(value) + "市?$"))
            if chip.count() == 1:
                self._change(chip.click)
                self.applied["city"] = value
            else:
                self.notes.append("城市不在快捷选项中，改在本地匹配")
        if remote.get("degree"):
            value = remote["degree"]
            if value in ("大专", "本科", "硕士", "博士"):
                self._dropdown("学历要求", value)
                self.applied["degree"] = value
        if remote.get("major"):
            self._major(remote["major"])
        if remote.get("keyword"):
            value = remote["keyword"]
            search = self.page.locator(".jobs-page__search-input:visible")
            search.fill(value)
            self._change(lambda: search.press("Enter"))
            search.press("Tab")
            if search.input_value() != value:
                raise ValueError("搜索框未保留关键词")
            self.applied["keyword"] = value
        self._check()

    def _major(self, major):
        self.page.locator(':text-is("不限专业"):visible').first.click()
        self.page.get_by_placeholder("搜索专业", exact=True).fill(major)
        self.page.wait_for_timeout(500)
        matches = self.page.locator(".job-category-selector__search-item:visible").filter(
            has_text=re.compile(r"→\s*" + re.escape(major) + r"\s*$"))
        if matches.count() != 1:
            self.page.locator(".jobs-page__search-input:visible").click()
            self.notes.append("专业无唯一精确选项，改在本地匹配")
            return
        matches.click()
        self._change(self.page.locator(':text-is("确认"):visible').first.click)
        label = self.page.locator(".list-filter-panel__major-label:visible, "
                                  ".job-category-selector__display:visible")
        if major not in label.all_inner_texts():
            raise ValueError("站内专业选择未生效")
        self.applied["major"] = major

    def _next(self):
        previous = self.cards.count()
        if _END.search(self.page.locator(".jobs-page__list").inner_text()):
            return False
        self.page.wait_for_timeout(650)
        self._change(lambda: self.page.locator(".jobs-page__list").evaluate(
            "e => e.scrollTop = e.scrollHeight"))
        if self.cards.count() <= previous:
            if _END.search(self.page.locator(".jobs-page__list").inner_text()):
                return False
            raise ValueError("滚动后未增加岗位，请核对站点状态")
        return True

    def read(self, number):
        while self.count < number:
            if self.count:
                self.start = self.cards.count()
                if not self._next():
                    return [], True
            self.count += 1
        raw = self.cards.evaluate_all("""(cards,start) => cards.slice(start).map(card => {
            const read = name => card.querySelector('.jobs-page__card-'+name)?.innerText.trim() || '';
            return {title:read('title'),company:read('company-name'),
                    company_type:read('company-type'),updated_label:read('publish-time'),
                    tags:Array.from(card.querySelectorAll('.jobs-page__card-tag'),t=>t.innerText.trim())}
        })""", self.start)
        if not raw and not _EMPTY.search(self.page.locator("body").inner_text()):
            raise ValueError("未识别公开岗位列表，检查平台状态")
        for item in raw:
            item.update(_tags(item.pop("tags")))
            if item.get("category") != "校招":
                raise ValueError("校招筛选发生变化，已停止")
        area = self.page.locator(".jobs-page__list")
        end = (not raw or bool(_END.search(area.inner_text()))
               or area.evaluate("e => e.scrollHeight <= e.clientHeight"))
        return raw, end

    def detail(self, index, item):
        self._check()
        card = self.cards.nth(self.start + index)
        title = card.locator(".jobs-page__card-title")
        if (title.inner_text() != item["title"] or
                card.locator(".jobs-page__card-company-name").inner_text() != item["company"]):
            raise ValueError("列表排序变化，请重新检索")
        self.page.wait_for_timeout(650)
        title.click()
        self.page.wait_for_url(re.compile(r"https://www\.offerpai\.com\.cn/jobs/\d+/?$"))
        self._check()
        if self.page.locator(".job-detail__job-title").inner_text() != item["title"]:
            raise ValueError("详情与列表标题不符")
        sections = self.page.locator(".job-detail__section")
        sections.first.wait_for()
        labels = ("岗位职责", "任职要求", "职位描述", "岗位要求", "工作职责", "任职资格",
                  "专业要求", "职位要求", "岗位描述", "工作内容", "资格要求", "任职条件")
        blocks = [s.strip() for s in sections.all_inner_texts() if s.strip()]
        recognized = [s for s in blocks if s.startswith(labels)]
        text = "\n".join(recognized)
        ancillary = ("公司介绍", "公司简介", "企业介绍", "福利待遇", "公司福利", "招聘流程")
        data = {"jd": text[:30000], "url": self.page.url, "truncated": len(text) > 30000,
                "partial": any(not s.startswith(labels + ancillary) for s in blocks)}
        self.page.locator(':text-is("返回"):visible').first.click()
        self.page.wait_for_url(ENTRY[OFFER])
        self._check()
        title.wait_for()
        return data


def _related_major(value, wanted):
    """Broad subject words in a major list are leads, never hard qualifications."""
    subject = re.sub(r"(工程|科学与技术|科学|技术|学)$", "", wanted.strip())
    if len(subject) < 2 or not value:
        return False
    if wanted in {"软件工程", "网络工程", "计算机科学与技术", "信息安全", "物联网工程",
                  "数据科学与大数据技术"} and re.search(r"计算机(?:类|相关专业)", value):
        return not jobs.excluded_text(value, "计算机", "(?:类|相关专业)?")
    return subject != wanted and any(token in {subject, subject + "类"} for token in
               re.split(r"[\s、,，;；/或及]+", re.sub("等?相关专业|等专业", "", value)))


def _major_match(row, wanted):
    majors = row.get("major", "")
    jd = row.get("jd", "")
    value = majors or jd
    unrestricted = r"专业不限|不限专业|不限学科|其他专业(?:亦|也|均)?(?:可|能|接受)|专业不作限制"
    if majors and (re.search(unrestricted, jd) or re.search(unrestricted, majors) or
                   re.search(r"优先|优选|加分|更佳|倾向", majors)):
        # Conflicting hard restrictions require human review, not silent exclusion.
        if not jobs.excluded_text(majors, wanted, r"(?:专业|方向|类)?") or re.search(unrestricted, jd):
            return True
    if jobs.excluded_text(value, wanted, r"(?:专业|方向|类)?"):
        return False
    if re.search(r"专业不限|不限专业", value) or majors == "不限":
        return True
    if _related_major(majors, wanted):
        return True
    if not majors:
        # Mentions in titles or responsibilities alone do not establish a major.
        value = " ".join(s for s in re.split("[。；;\n]", value)
                         if re.search("专业|学科|学历|方向|毕业", s))
    if not value:
        return None
    if re.search(re.escape(wanted) + r"(?=专业|类|相关|等|方向|优先|[、,，。/；;|及和或()（）\s]|$)",
                 value, re.I):
        return True
    if jobs._norm(wanted) in jobs._norm(value):
        # A longer name such as 软件工程技术 may be a different programme.
        return None
    return False if majors else None


def _cohort_match(row, wanted):
    value = row.get("cohort") or row["title"] + " " + row["jd"]
    value = re.sub(r"\s+", "", value)
    if jobs.excluded_text(value, wanted, r"(?:届|年)?(?:应届)?(?:毕业生?)?"):
        return False
    if re.search(r"届别不限|不限届别", value) or row.get("cohort") == "不限":
        return True
    years = set()
    year = r"(?<!\d)(20\d\d)(?!\d)"
    unit = r"(?:届|年毕业(?:生)?|校招)"
    end = unit + ("?" if row.get("cohort") else "")
    for m in re.finditer(year + r"(?:年|届)?(?:[-–—~～至到])" + year + end, value):
        first, last = int(m[1]), int(m[2])
        if first > last:
            return None
        years.update(range(first, last + 1))
    for m in re.finditer(year + r"(?:届|年毕业)(?:及|和)(?:以|之)(后|前)", value):
        y = int(m[1])
        years.update(range(y, 2100) if m[2] == "后" else range(2000, y + 1))
    if row.get("cohort"):
        years.update(map(int, re.findall(year, value)))
    else:
        for m in re.finditer(r"(?<!\d)(?:20\d\d[、/,，和或])*20\d\d" + unit, value):
            years.update(map(int, re.findall(year, m.group())))
    return wanted in years if years else None


def _match(row, filters, remote, *, complete=True):
    """True, False or None (not enough evidence). Never establish eligibility."""
    missing = False
    for name, wanted in filters.items():
        if name == "keyword":
            if name in remote:
                continue  # the site's keyword may match an unexpanded job description
            term = jobs._norm(wanted)
            result = any(term in jobs._norm(row.get(k, "")) for k in ("title", "company", "jd"))
            if not result and (not complete or not row.get("jd")):
                result = None  # a listing alone cannot exclude a JD-only hit
        elif name == "city":
            city = wanted.removesuffix("市")
            value = row["city"]
            result = ((city in value or value in {"全国", "不限", "全国不限"})
                      and not jobs.excluded_text(value, city, "市?")) if value else None
        elif name == "company_type":
            value = row.get(name, "")
            result = wanted in value and not jobs.excluded_text(value, wanted) if value else None
        elif name == "published_since":
            result = row["published"] >= wanted if row.get("published") else None
        elif name == "graduation_year":
            result = _cohort_match(row, wanted)
        elif name == "degree":
            value = row.get("degree", "")
            level = jobs._degree(value.replace("及以上", "").replace("以上", ""))
            result = False if jobs.excluded_text(value, wanted, "(?:学历)?") else (
                True if "不限" in value else (jobs._degree(wanted) >= level if level is not None else None))
        else:
            result = _major_match(row, wanted)
        if result is False:
            return False
        if result is None and name not in remote:
            missing = True
    return None if missing else True


# Reuse only details read by this adapter. Historical jobs and user imports have
# no trustworthy fetch time and may now point to a verified employer posting.
_MARKED_TTL = 6 * 3600
_UNMARKED_TTL = 15 * 60


def _fingerprint(value):
    return hashlib.sha256(jobs._json(value).encode()).hexdigest()


def _resume(db, key, page, reset):
    db.execute("""CREATE TABLE IF NOT EXISTS offer_detail_cache(
                  card TEXT PRIMARY KEY, fingerprint TEXT, checked REAL, url TEXT, jd TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS discovery_progress(
                  source TEXT PRIMARY KEY, page INTEGER, done TEXT)""")
    if not reset:
        saved = db.execute("SELECT done FROM discovery_progress WHERE source=? AND page=?",
                           (key, page)).fetchone()
        if saved:
            return set(json.loads(saved[0]))
    return set()


def _dated(label):
    """Relative labels such as 今天更新 do not prove a stable day."""
    match = re.fullmatch(r"(?:(\d{4})[-/.])?(\d{1,2})[-/.](\d{1,2})(?:\s*更新)?", label)
    if not match:
        return False
    try:
        date(int(match[1] or "2000"), int(match[2]), int(match[3]))
    except ValueError:
        return False
    return True


def _cached(db, card, fingerprint, marked):
    hit = db.execute("SELECT fingerprint,checked,url,jd FROM offer_detail_cache WHERE card=?",
                     (card,)).fetchone()
    if not hit:
        return None, False
    ttl = _MARKED_TTL if marked else _UNMARKED_TTL
    if hit[0] != fingerprint or not 0 <= time.time() - hit[1] < ttl:
        return None, True
    return dict(url=hit[2], jd=hit[3]), False


def _page(db, batch, platform, filters, applied, stats, reader, details, done, reset, page):
    """Prioritize missing evidence over optional enrichment; keep listing order."""
    dynamic = done is not None
    work, kept, writes = [], [], []
    invalidated, ignored = [], []
    counts = Counter()
    list_only = {k: v for k, v in filters.items()
                 if k in ("city", "degree", "company_type", "published_since")}

    def record(index, row, verdict):
        if verdict:
            kept.append((index, row))
            if (filters.get("major") and "major" not in applied
                    and _related_major(row.get("major"), filters["major"])):
                stats["related"] += 1
        else:
            ignored.append(row)
            stats["filtered" if verdict is False else "unknown"] += 1

    for index, item in enumerate(batch):
        try:
            row = _entry(item, platform)
        except (ValueError, TypeError, AttributeError):
            stats["invalid"] += 1
            continue
        if not dynamic:
            complete = not item.get("_partial_description")
            record(index, row, _match(row, filters, applied, complete=complete))
            continue
        card = ("page:" + _fingerprint([applied, page, jobs.card_key(row)])
                if row.get("listing_only") else row["url"])
        fingerprint = _fingerprint(row)
        token = f"{fingerprint}:{counts[card]}"
        counts[card] += 1
        if token in done:
            continue
        verdict = _match(row, filters, applied, complete=False)
        # The browser's detail reader cannot supply missing listing metadata.
        if verdict is False or _match(row, list_only, applied) is None:
            record(index, row, verdict)
            done.add(token)
            continue
        work.append((verdict is True, index, row, card, fingerprint, token))

    for optional, index, row, card, fingerprint, token in sorted(work):
        complete = False
        # Identical cards without independent links cannot safely share a JD.
        unique = counts[card] == 1
        marked = _dated(row.get("updated_label", ""))
        cached, stale = _cached(db, card, fingerprint, marked) if unique else (None, False)
        if cached and not reset:
            row = _entry({**batch[index], **cached}, platform)
            complete = True
            stats["cache_hits"] += 1
            if not marked:
                stats["unmarked_hits"] += 1
        elif stats["details"] < details:
            detail = reader.detail(index, batch[index])
            stats["details"] += 1
            row = _entry({**batch[index], **detail}, platform)
            complete = bool(row["jd"]) and not (detail.get("truncated") or detail.get("partial"))
            if not complete and (stale or cached):
                invalidated.append((card,))
            if not row["jd"]:
                # Never attach a fresh label to the last known JD when a read fails.
                ignored.append(row)
                stats["unknown"] += 1
                done.add(token)
                continue
            if (complete and unique and not row.get("listing_only")
                    and jobs._platform(jobs._url(row["url"]).hostname) == OFFER):
                writes.append((card, fingerprint, time.time(), row["url"], row["jd"]))
        elif not optional or stale or cached:
            ignored.append(row)
            stats["unknown"] += 1
            stats["pending"] += 1
            continue
        done.add(token)
        record(index, row, _match(row, filters, applied, complete=complete))

    # Keep network reads outside the write transaction. Cache complete negative
    # results too, so a new query need not re-open every rejected card.
    for row in ignored:
        jobs.observe(db, row)
    if invalidated:
        db.executemany("DELETE FROM offer_detail_cache WHERE card=?", invalidated)
    if writes:
        db.executemany("INSERT OR REPLACE INTO offer_detail_cache VALUES(?,?,?,?,?)", writes)
        db.execute("""DELETE FROM offer_detail_cache WHERE card IN (
                      SELECT card FROM offer_detail_cache ORDER BY checked DESC LIMIT -1 OFFSET 1024)""")
    return [row for _, row in sorted(kept)]


def _scan(db, key, platform, reader, source, filters, pages, details, reset, checkpoint):
    state = db.execute("SELECT page,last_digest FROM search_cursors WHERE source=?", (key,)).fetchone()
    n, prev = state if state and not reset else (1, None)
    seen = {}
    applied = reader.applied if reader else {}
    dynamic = platform == OFFER and callable(getattr(reader, "detail", None))
    done = _resume(db, key, n, reset) if dynamic else None
    stats = dict(jobs._stats(), platform=platform, pages=0, filtered=0, unknown=0, details=0,
                 pending=0, cache_hits=0, unmarked_hits=0,
                 next_page=n, exhausted=False, remote_fields=list(applied), related=0,
                 notes=list(reader.notes) if reader else [])
    for _ in range(pages):
        if reader:
            batch, end = reader.read(n)
        else:
            batch, end = _saved(source[n-1], platform), n == len(source)
        digest = _fingerprint(batch)
        kept = _page(db, batch, platform, filters, applied, stats, reader, details, done, reset, n)
        result = jobs.ingest(db, kept)
        for name in jobs._stats():
            stats[name] += result[name]
        seen.update(dict.fromkeys(result["ids"]))
        # Repeated card text does not prove exhaustion. The reader reports the
        # end explicitly, and page and detail budgets bound every scan.
        if stats["pending"]:
            end = False
            db.execute("INSERT OR REPLACE INTO discovery_progress VALUES(?,?,?)",
                       (key, n, jobs._json(sorted(done))))
        else:
            if dynamic:
                db.execute("DELETE FROM discovery_progress WHERE source=?", (key,))
                done.clear()
            n, prev = (1, None) if end else (n + 1, digest)
        db.execute("INSERT OR REPLACE INTO search_cursors VALUES(?,?,?)", (key, n, prev))
        if checkpoint:
            checkpoint()
        stats.update(pages=stats["pages"] + 1, exhausted=end, next_page=n)
        if end or stats["pending"]:
            break
    if stats["pending"]:
        stats["notes"].append("详情预算已用完，部分岗位待核实。用相同条件和正数 --details 续查本页")
    if stats["unmarked_hits"]:
        stats["notes"].append("部分卡片缺少稳定更新日期，短时复用详情。使用 --reset 可重新检查")
    if stats["unknown"] > stats["pending"]:
        stats["notes"].append("部分岗位缺少筛选依据，未入库。可放宽条件或指定站内筛选")
    if stats["related"]:
        stats["notes"].append("包含专业方向近似的线索，需要回官网确认是否接受本人专业")
    return dict(stats, ids=list(seen))


def collect_authorized(db, platform, *, adapter_id, fetch_page, filters=None,
                       pages=1, reset=False, checkpoint=None):
    """Extension for a reviewed provider under a separate data licence.

    fetch_page(n) returns (items, exhausted). It is supplied by trusted caller
    code only, never resolved from an input file or a website. No network client
    or permission for a restricted service is included here.
    """
    platform = _platform(platform)
    session040.require_online(db, public=True)
    if (not callable(fetch_page) or not isinstance(adapter_id, str)
            or not re.fullmatch(r"[a-zA-Z0-9._-]{1,80}", adapter_id)
            or type(pages) is not int or not 1 <= pages <= 20):
        raise ValueError("适配器名称、分页函数或页数无效")
    filters = {} if filters is None else filters
    if not isinstance(filters, dict) or set(filters) - {
        "keyword", "city", "major", "degree", "graduation_year", "published_since", "company_type"
    }:
        raise ValueError("筛选字段不受支持")
    if "degree" in filters and jobs._degree(filters["degree"]) is None:
        raise ValueError("请使用标准学历名称")
    if "published_since" in filters:
        date.fromisoformat(filters["published_since"])

    class Provider:
        applied = {}
        notes = ()

        def read(self, n):
            items, done = fetch_page(n)
            if not (isinstance(items, list) and len(items) <= 500 and type(done) is bool):
                raise ValueError("适配器须返回岗位列表及结束标志")
            return items, done

    key = hashlib.sha256(jobs._json(["provider", platform, adapter_id, filters]).encode()).hexdigest()
    with db:
        return _scan(db, key, platform, Provider(), None, filters, pages, 0,
                     reset, checkpoint or db.commit)


def greenhouse(db, board, *, keyword="", city=""):
    """One anonymous public board GET. The local query never leaves this device."""
    session040.require_online(db, public=True)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", board):
        raise ValueError("请使用已核对的公开招聘板名称，不接受链接、令牌或路径")
    raw = json.loads(jobs._read(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs"))
    rows = raw.get("jobs") if isinstance(raw, dict) else None
    if not isinstance(rows, list) or len(rows) > 5000:
        raise ValueError("未能核实公开岗位列表")
    filters = {k: v for k, v in {"keyword": keyword, "city": city}.items() if v}
    stats = dict(jobs._stats(), filtered=0, total=len(rows), ids=[])
    with db:
        for row in rows:
            try:
                if not isinstance(row, dict) or type(row.get("id")) is not int or row["id"] <= 0:
                    raise ValueError
                address = jobs._url(row["absolute_url"])
                if (address.hostname not in {"boards.greenhouse.io", "job-boards.greenhouse.io",
                                             "job-boards.eu.greenhouse.io"}
                        or address.path.rstrip("/") != f"/{board}/jobs/{row['id']}"):
                    raise ValueError
                item = jobs._clean(dict(url=address._replace(query="", fragment="").geturl(),
                    title=row["title"], company=row.get("company_name") or "",
                    city=(row.get("location") or {}).get("name") or "", platform="Greenhouse",
                    updated_label=row.get("updated_at") or ""))
                if not item["title"]:
                    raise ValueError
            except (ValueError, AttributeError, KeyError, TypeError):
                stats["invalid"] += 1
                continue
            if not jobs._matches(item, filters):
                jobs.observe(db, item)
                stats["filtered"] += 1
                continue
            result = jobs.ingest(db, [item])
            for key in jobs._stats():
                stats[key] += result[key]
            stats["ids"].extend(result["ids"])
    stats["ids"] = list(dict.fromkeys(stats["ids"]))
    meta = raw.get("meta")
    stats["complete"] = (isinstance(meta, dict) and type(meta.get("total")) is int
                         and len(rows) == meta["total"] and not stats["invalid"])
    return stats


def search(db, platform, *, keyword="", city="", degree="", major="", graduation_year=None,
           published_since="", company_type="", pages=1, reset=False, checkpoint=None,
           channel="chrome", remote_filters=False, saved_pages=None, details=3):
    """Use local files when provided. Online mode requires explicit caller consent."""
    platform = _platform(platform)
    if type(pages) is not int or not 1 <= pages <= 20:
        raise ValueError("一次读取 1 至 20 页")
    if type(details) is not int or not 0 <= details <= 10:
        raise ValueError("详情数量应为 0 至 10")
    if type(remote_filters) is not bool:
        raise ValueError("需明确选择是否允许站内填写筛选词")
    if saved_pages is not None and (not isinstance(saved_pages, (list, tuple)) or not saved_pages):
        raise ValueError("请提供一个或多个结果文件")
    if degree and jobs._degree(degree) is None:
        raise ValueError("请使用标准学历名称，如本科、硕士")
    if graduation_year is not None and (type(graduation_year) is not int or
                                         not 1900 <= graduation_year <= 2200):
        raise ValueError("请使用四位毕业年份")
    if published_since:
        published_since = date.fromisoformat(published_since).isoformat()
    terms = dict(keyword=keyword, city=city, major=major, degree=degree,
                 graduation_year=graduation_year, published_since=published_since,
                 company_type=company_type)
    filters = {k: v.strip() if isinstance(v, str) else v for k, v in terms.items() if v}
    if any(not jobs._norm(value) for value in filters.values()):
        raise ValueError("请输入有效的检索条件")
    if any(str(p).startswith(("\\\\", "//")) for p in saved_pages or []):
        raise ValueError("只读本地结果文件，不接受网络共享路径")
    files = [str(Path(p).expanduser().absolute()) for p in saved_pages or []]
    remote = {}
    if not files and remote_filters and platform == OFFER:
        remote = {k: _public_term(v) for k, v in filters.items()
                  if k in ("keyword", "city", "major", "degree")}
    key = hashlib.sha256(jobs._json(["discovery", platform, filters, remote, files]).encode()).hexdigest()
    if files:
        return _scan(db, key, platform, None, files, filters, pages, details, reset, checkpoint)
    if platform == JINLI:
        return dict(jobs._stats(), platform=platform, pages=0, ids=[], entry=ENTRY[JINLI],
                    notes=["请使用公开索引，或将本人合法取得的岗位文件交给助手本地筛选"])
    session040.require_online(db, public=True)
    with _browser(channel) as reader:
        reader.open(remote)
        return _scan(db, key, platform, reader, None, filters, pages, details, reset, checkpoint)
