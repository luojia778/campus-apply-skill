"""Optional Codex CLI discovery check. Use an isolated home, no model turns."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading


ROOT = Path(__file__).resolve().parents[1]
NAME = "campus-apply"


def check():
    cli = shutil.which("codex")
    if not cli:
        raise RuntimeError("Codex CLI is needed only for this check")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        home, project = base/"codex", base/"project"
        home.mkdir()
        project.mkdir()
        source = ROOT/".agents"/"skills"/NAME
        skill = project/".agents"/"skills"/NAME
        shutil.copytree(source, skill, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        subprocess.run(["git", "init", "-q", "-b", "main", str(project)], check=True)
        env = dict(os.environ, CODEX_HOME=str(home), HOME=str(base), USERPROFILE=str(base))
        for name in ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_THREAD_ID"):
            env.pop(name, None)
        proc = subprocess.Popen([cli, "app-server", "--stdio", "-c", "analytics.enabled=false"],
                                env=env, cwd=project, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
        timer = threading.Timer(35, proc.kill)
        timer.start()

        def rpc(method, params, number=None):
            obj = {"jsonrpc": "2.0", "method": method, "params": params}
            if number is not None:
                obj["id"] = number
            proc.stdin.write(json.dumps(obj) + "\n")
            proc.stdin.flush()
            if number is not None:
                for line in proc.stdout:
                    response = json.loads(line)
                    if response.get("id") == number:
                        if "error" in response:
                            raise RuntimeError(method + " failed")
                        return response["result"]
                raise RuntimeError("CLI did not return " + method)

        try:
            rpc("initialize", {"clientInfo": {"name": "campus_check", "version": "0.1.0"}}, 1)
            rpc("initialized", {})
            result = rpc("skills/list", {"cwds": [str(project)], "forceReload": True}, 2)
            matches = [s for entry in result["data"] for s in entry["skills"]
                       if s["name"] == NAME and s.get("enabled", True)]
            if len(matches) != 1 or not Path(matches[0]["path"]).samefile(skill/"SKILL.md"):
                raise RuntimeError("Expected one enabled repository skill")
            print(NAME, matches[0].get("scope"), "discovered")
        finally:
            timer.cancel()
            proc.stdin.close()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            proc.stdout.close()


if __name__ == "__main__":
    check()
