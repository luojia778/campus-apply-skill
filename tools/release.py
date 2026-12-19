"""Explicit release inventory, redacted privacy scan and deterministic ZIP builds."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
PREFIX = ".agents/skills/campus-apply/"
VERSION = "0.4.2-alpha"
SKILL = """
LICENSE SKILL.md agents/openai.yaml Install.cmd
scripts/install_ui.py scripts/platforms040.py scripts/session040.py scripts/assistant040.py scripts/history041.py references/platforms.md
assets/blank.json assets/profile.json assets/jobs.json assets/form.json
references/profile.md references/jobs.md references/webforms.md references/operations.md
references/conversation.md references/privacy.md
scripts/campus.py scripts/ledger.py scripts/workflow.py scripts/webforms.py scripts/jobs.py scripts/resume.py
scripts/discovery.py scripts/sourcing.py scripts/portals.py scripts/runner.py
scripts/onboarding.py scripts/vault.py scripts/desktop.py scripts/setup_skill.py scripts/demo_report.py
""".split()
FILES = sorted([PREFIX + f for f in SKILL] + """
.gitattributes .gitignore README.md README_EN.md requirements.txt LICENSE CHANGELOG.md SECURITY.md CONTRIBUTING.md
.github/ISSUE_TEMPLATE/bug_report.md .github/PULL_REQUEST_TEMPLATE.md
docs/architecture.md docs/verification.md docs/licensing.md docs/alpha.md
tests/test_jobs.py tests/test_resume.py tests/test_webforms.py tests/test_workflow.py tests/test_release.py
tests/test_coordination.py tests/test_discovery.py tests/test_portals.py tests/test_vault.py
tests/test_contract_scope.py tests/test_receipts.py tests/test_qualification.py tests/test_refresh.py
tests/test_handoff.py tests/test_guard031.py tests/test_source031.py tests/test_receipts031.py tests/test_notice031.py
tools/check_load.py tools/release.py tests/test_installer040.py tests/test_agents040.py tests/test_security041.py tests/test_readonly042.py
docs/doubao.md docs/workbuddy.md docs/developer-agents.md docs/compatibility.md docs/quickstart.md
docs/release-notes.md
""".split())

RULES = {
    "phone": r"(?<!\d)(?:\+?86[ -]?)?1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)",
    "identity": r"(?<!\d)[1-9]\d{5}(?:19|20)\d{9}[\dXx](?!\d)",
    "local path": r"(?i)(?:(?<![a-z])[A-Z]:[\\/]|/(?:Users|home)/[^/\s]{2,}/|\\\\[a-z0-9_.-]{2,}\\[A-Za-z])",
    "private key": r"-----BEGIN (?:OPENSSH |EC |RSA |ENCRYPTED )?PRIVATE KEY-----",
    "key": r"(?:sk-[\w-]{18,}|gh[pousr]_[a-zA-Z0-9]{20,}|github_pat_[\w]{20,}|AKIA[A-Z0-9]{16})",
    "session": r"(?i)(?:bearer\s+[A-Za-z0-9_.-]{12,}|(?:api[_-]?key|password|cookie|access[_-]?token|"
               r"client[_-]?secret|refresh[_-]?token|app[_-]?password)['\"]?\s*[:=]\s*['\"]?[a-z0-9/+=._-]{8,})",
    "protected blob": r"(?:(?:AQAAANCMnd8|01000000d08c9ddf)[a-zA-Z0-9+/]{8}|eyJ[a-zA-Z0-9_-]{16,}\.[\w-]{12,}\.)",
    "opaque data": r"(?<![\w-])[A-Za-z0-9+/=_-]{90,}(?![\w-])",
    "sensitive label": r"(?:身份证号|家庭住址|紧急联系人|应用专用密码|收件地址)\s*[:：=]\s*\S+",
    "private store": r"(?i)CAMPUS-AE1:[A-Za-z0-9+/]{25,}|sqlite format 3\x00",
    "login data": r'(?i)"(?:cookies|localStorage|sessionStorage)"\s*:\s*\[\s*\{',
    "webhook": r"(?i)https?://[^\s/]+/(?:api/webhooks|services)/[\w/-]{25,}",
    "external credential": r"(?i)https?://[^/\s@]+:[^\s/@]+@",
}
MAIL = re.compile(r"[\w.+-]+@([a-zA-Z0-9.-]+\.[A-Za-z]{2,})")
EXAMPLES = {"example.org", "example.com", "example.net", "example.invalid"}


def findings(data):
    if len(data) > 512_000 or b"\0" in data:
        return ["oversized or binary"]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return ["not UTF-8"]
    issues = [name for name, expr in RULES.items() if re.search(expr, text)]
    if any(m.group(1).lower() not in EXAMPLES for m in MAIL.finditer(text)):
        issues.append("email")
    return issues


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def collect(mode):
    if mode == "index":
        listing = git("ls-files", "--stage", "-z")
    elif mode == "head":
        listing = git("ls-tree", "-r", "-z", "HEAD")
    else:
        listing = None
    if listing is not None:
        entries = [line.split(b"\t", 1) for line in listing.split(b"\0") if line]
        if any(not meta.startswith(b"100644 ") for meta, _ in entries):
            raise ValueError("Unexpected file mode, symlink or submodule")
        if sorted(n.decode() for _, n in entries) != FILES:
            raise ValueError("Git inventory differs from the reviewed release list")
    else:
        names = set(git("ls-files", "--cached", "--others", "--exclude-standard", "-z").decode().split("\0"))
        if names - set(FILES) - {""}:
            raise ValueError("An unreviewed file exists. Check git status.")
    data, failures = {}, []
    for name in FILES:
        path = ROOT/name
        if path.is_symlink() or not path.is_file() or path.resolve() != path:
            raise ValueError("Missing file or unsafe path " + name)
        content = path.read_bytes().replace(b"\r\n", b"\n")
        if listing is not None:
            blob = git("show", (":" if mode == "index" else "HEAD:") + name)
            if content != blob:
                raise ValueError("Working copy differs from Git " + name)
            content = blob
        issues = findings(content)
        if issues:
            failures.append((name, issues))
        data[name] = content
    if failures:
        raise ValueError(str(failures))
    if (data["LICENSE"] != data[PREFIX + "LICENSE"] or
            hashlib.sha256(data["LICENSE"]).hexdigest()
            != "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"):
        raise ValueError("The Apache-2.0 notices must match the reviewed original")
    for asset in ("profile", "blank", "jobs", "form"):
        value = json.loads(data[PREFIX + "assets/" + asset + ".json"])
        if asset == "profile" and (value["name"], value["phone"], value["email"]) != (
                "演示同学", "00000000000", "demo@example.invalid"):
            raise ValueError("Unexpected sample identity")
        if asset == "jobs" and any(".example.org/" not in item["url"] for item in value):
            raise ValueError("Unexpected example job host")
    return data


TARGETS = ("campus-apply", "campus-apply-skill", "campus-apply-doubao", "campus-apply-workbuddy")


def contents_for(files, name):
    if name not in TARGETS:
        raise ValueError("Unknown package")
    if name == "campus-apply-skill":
        return {name + "/" + k: v for k, v in files.items()}
    items = {key: files[PREFIX + key] for key in SKILL}
    if name in TARGETS[2:]:
        host = name.split("-")[-1]
        items.pop("Install.cmd")
        items.pop("agents/openai.yaml")
        items["assets/host.json"] = (json.dumps({"platform": host}) + "\n").encode()
        header, body = items["SKILL.md"].decode().split("\n---\n", 1)
        header = ("---\nname: campus-apply\ndescription: 校招离线助手。支持本机建档、岗位导入、"
                  "筛选、简历预演及只读接续。不支持联网和投递，授权也不能解锁。\nlicense: Apache-2.0")
        body = body[body.index("## 豆包工作和 WorkBuddy 的独立规则"):
                    body.index("## 通用端流程")].strip() + "\n"
        if host == "workbuddy":
            header += f"""
display_name: AI 校招自动投递助手
display_name_en: Campus Apply
description_zh: 用虚构资料体验校招筛选、简历与表单预演
description_en: Screen graduate roles and rehearse applications offline with fictional data.
examples_zh: ["用示例资料完成离线演示"]
examples_en: ["Run a fictional offline demo"]
author: Campus Apply Contributors
version: {VERSION}"""
        note = (f"当前智能体标识为 {host}。先确认终端位置，未知或云端仅用虚构示例。"
                "仅限离线，使用本机前请先读 [平台说明](references/platforms.md)。"
                "此包用于技能导入，免运行安装器。禁止调用外部接口或使用 GUI 代为提交。")
        items["SKILL.md"] = (header + "\n---\n\n" + note + "\n\n" + body).encode()
    prefix = "" if name.endswith("-doubao") else "campus-apply/"
    if any(findings(data) for data in items.values()):
        raise ValueError("Generated package failed privacy check")
    return {prefix + key: data for key, data in items.items()}


def _build(files, directory):
    members = []
    for name in TARGETS:
        path = directory/(name + "-v" + VERSION + ".zip")
        contents = contents_for(files, name)
        with ZipFile(path, "x", compression=ZIP_DEFLATED) as archive:
            for file, content in sorted(contents.items()):
                entry = ZipInfo(file)
                entry.create_system = 3
                entry.external_attr = (stat.S_IFREG | 0o644) << 16
                archive.writestr(entry, content, compress_type=ZIP_DEFLATED)
        with ZipFile(path) as archive:
            if (archive.testzip() or archive.namelist() != sorted(contents)
                    or any(archive.read(key) != val for key, val in contents.items())):
                raise ValueError("Archive verification failed")
        members.append(path)
    scripts = ROOT/PREFIX/"scripts"
    code = ("import sys;sys.path.insert(0,sys.argv[1]);import campus,demo_report;"
            "print(demo_report.render(campus.demo()),end='')")
    page = subprocess.check_output([sys.executable, "-I", "-B", "-S", "-X", "utf8", "-c", code,
                                    str(scripts)], cwd=directory).replace(b"\r\n", b"\n")
    if findings(page):
        raise ValueError("Demo scan failed " + str(findings(page)))
    demo = directory/("campus-apply-demo-v" + VERSION + ".html")
    demo.write_bytes(page)
    members.append(demo)
    sums = directory/("SHA256SUMS-v" + VERSION + ".txt")
    sums.write_bytes("".join(hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name + "\n"
                             for p in members).encode("ascii"))
    return [*members, sums]


def package(files):
    directory = ROOT/"dist"
    if directory.resolve() != directory:
        raise ValueError("Unsafe dist path")
    directory.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as stage:
        members = _build(files, Path(stage))
        for src in members:
            dest = directory/src.name
            if dest.is_symlink() or dest.exists() and dest.read_bytes() != src.read_bytes():
                raise FileExistsError("Different release exists: " + dest.name)
        for src in members:
            dest = directory/src.name
            if not dest.exists():
                with dest.open("xb") as out:
                    out.write(src.read_bytes())
            print(dest.name, hashlib.sha256(dest.read_bytes()).hexdigest())


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["worktree", "index", "head", "package"])
    mode = p.parse_args().mode
    files = collect("head" if mode == "package" else mode)
    print(mode, len(files), "approved paths, no rule matches")
    if mode == "package":
        package(files)


if __name__ == "__main__":
    main()
