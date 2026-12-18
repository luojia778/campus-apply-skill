"""Explicit release inventory, redacted privacy scan and deterministic ZIP builds."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import subprocess
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
PREFIX = ".agents/skills/campus-apply/"
SKILL = """
SKILL.md agents/openai.yaml
assets/blank.json assets/profile.json assets/jobs.json assets/form.json
references/profile.md references/jobs.md references/webforms.md references/operations.md
scripts/campus.py scripts/ledger.py scripts/workflow.py scripts/webforms.py scripts/jobs.py scripts/resume.py
""".split()
FILES = sorted([PREFIX + f for f in SKILL] + """
.gitattributes .gitignore README.md README_EN.md requirements.txt
docs/architecture.md docs/verification.md docs/licensing.md
tests/test_jobs.py tests/test_resume.py tests/test_webforms.py tests/test_workflow.py tests/test_release.py
tools/check_load.py tools/release.py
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
    for asset in ("profile", "blank", "jobs", "form"):
        value = json.loads(data[PREFIX + "assets/" + asset + ".json"])
        if asset == "profile" and (value["name"], value["phone"], value["email"]) != (
                "演示同学", "00000000000", "demo@example.invalid"):
            raise ValueError("Unexpected sample identity")
        if asset == "jobs" and any(".example.org/" not in item["url"] for item in value):
            raise ValueError("Unexpected example job host")
    return data


def package(files):
    directory = ROOT/"dist"
    if directory.resolve() != directory:
        raise ValueError("Unsafe dist path")
    directory.mkdir(exist_ok=True)
    for standalone in (True, False):
        name = "campus-apply" if standalone else "campus-apply-skill"
        path = directory/(name + "-v0.1.0.zip")
        with ZipFile(path, "x", compression=ZIP_DEFLATED) as archive:
            for file, content in files.items():
                if standalone and not file.startswith(PREFIX):
                    continue
                entry = ZipInfo(name + "/" + (file[len(PREFIX):] if standalone else file))
                entry.create_system = 3
                entry.external_attr = (stat.S_IFREG | 0o644) << 16
                archive.writestr(entry, content, compress_type=ZIP_DEFLATED)
        print(path.name, hashlib.sha256(path.read_bytes()).hexdigest())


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
