# 贡献指南

欢迎提交可复现的安装问题、无隐私的组件样例、平台适配改进、测试和翻译。请先阅读 [Apache-2.0](LICENSE) 与[安全说明](SECURITY.md)。仅提交有权贡献的代码和虚构数据。项目以中文维护，同时更新影响用户操作的英文说明。

## 开发与验收

建议使用 Python 3.10 以上的独立环境，按 `requirements.txt` 安装依赖。运行命令时以源码目录为起点。浏览器测试使用网络隔离的合成页面，指定已有的 Chrome、Edge 或 Chromium 通道。桌面测试只在可用的图形桌面下启用。禁用相应环境变量时，测试报告会显示跳过项。

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
$env:CAMPUS_TEST_BROWSER = "chrome"
$env:CAMPUS_TEST_DESKTOP = "1"
.venv/Scripts/python -B -X utf8 -m unittest discover -s tests -v
.venv/Scripts/python -B -X utf8 tools/check_load.py
.venv/Scripts/python -B -X utf8 tools/check_load.py --user
```

macOS 和 Linux 使用 `.venv/bin/python`，并以 `export CAMPUS_TEST_BROWSER=chrome` 等设置当前终端变量。加载检查需要本机 Codex CLI，仅使用临时项目、临时用户目录与 `skills/list`。不发起模型会话。

## 提交前

- 说明改动场景、授权边界、兼容性和失败时的行为。岗位来源、信息复核和写入逻辑分开维护。新数据源先检查服务规则及可用权限。
- 同步更新 `tools/release.py` 发布清单。Skill 内文件还要更新 `scripts/setup_skill.py` 的安装清单。任何新增文件都需要明确审核。
- 仅使用离线合成样本。添加防止重复提交、错误身份、变更后的旧授权、验证码和未知组件的测试。不得在测试中提交真实申请或连接他人浏览器。
- 在独立 Git 副本中运行 `python tools/release.py worktree`。逐项明确暂存，执行 `git diff --cached --check`、`git diff --cached`、`python tools/release.py index`。确认 Git 作者、提交者和提交说明适合公开。
- 本地完成提交后，`python tools/release.py package` 从当前提交构建安装包、源码包、演示和校验文件。相同内容可以复核，已有同名不同内容时停止。发布到远端属于另一步人工决定。

若只持有解压后的源码包，不含 Git 元数据仍可执行离线测试和加载检查。工作区、索引、提交对象和打包检查需要独立 Git 仓库。
