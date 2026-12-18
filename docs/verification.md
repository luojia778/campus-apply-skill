# v0.1.0 验收说明

**范围**　Windows、Python 3.11，测试数据全部虚构。浏览器测试在临时无头 Chrome 内拦截合成页面及请求。未登录招聘网站、未读取邮箱、未发送申请。没有验证 macOS、Linux、实际 Edge 登录、真实站点兼容性、线上回执或模型自动选择准确率。

## 本地验收结果

从暂存区提取 31 个发布文件，在空目录和新建 Python 3.11.9 虚拟环境中用本地 wheel 离线安装。pypdf 7.4.1、Playwright 1.66.0、PyYAML 6.0.5。完整测试通过 48 项，跳过 0 项。分组为岗位 10 项、资料 10 项、表单 11 项、工作流 13 项和发布检查 4 项。

官方格式校验通过。本机 Codex CLI 在临时仓库中发现并启用了该 Skill。独立目录禁用第三方包和网络后完成演示，返回预演、排除和待核实各一岗，正式申请及授权均为零。另在独立临时库启动前台进程，观察到心跳更新和三岗增量处理，中断后再次执行未重复处理。测试未生成默认用户数据目录。

## 复现

在完整源码根目录，使用安装了 `requirements.txt` 的独立 Python 环境。下列 Windows PowerShell 示例假定虚拟环境位于 `.venv`。浏览器测试要求已安装 Chrome，或把测试通道设成已安装的 Chromium 通道。

```powershell
$env:CAMPUS_TEST_BROWSER = 'chrome'
.venv/Scripts/python -X utf8 -B -m unittest discover -s tests -v
.venv/Scripts/python -X utf8 -B tools/check_load.py
.venv/Scripts/python -X utf8 -B tools/release.py worktree
```

不设 `CAMPUS_TEST_BROWSER` 时会跳过浏览器集成测试。没有 pypdf 或 PyYAML 也会跳过对应项，不能把跳过算作已通过。CLI 发现检查需要本机 Codex CLI 和 Git。它把 Skill 单独复制到临时仓库，使用临时配置目录通过 `skills/list` 核对启用状态和路径，不发起模型对话。

## 验收矩阵

| 验收点 | 核对方法 | 范围 |
| --- | --- | --- |
| 格式与加载 | 官方 skill-creator 的 quick_validate、元数据和相对链接检查、Codex CLI 实际发现 | 本地客户端 |
| 全新安装 | 独立目录、空白虚拟环境、离线安装依赖，脱离原目录运行 | 本机 Python |
| 虚构简历 | 临时构造 DOCX、PDF 和文本，验证冲突、缺项、完整事实与字数 | 离线 |
| 资格筛选 | 学历、专业、届别、英语、排除词、优先条件、未知条件 | 离线 |
| 岗位去重 | 详情链接、官网编号、公司名称与城市规范化、分页游标及错误页恢复 | 离线 |
| 模拟填写 | 标签及多段映射、必填项、附件校验、实际 POST 字节、回读与历史 | 隔离浏览器及模拟响应 |
| 投递防重 | 历史保护、重复执行、官网同岗拒绝、企业志愿上限 | 本地记录及模拟官网 |
| 中断恢复 | 第二写者拒绝、子进程非正常退出、事务回滚、持久化提交意图、仅补查回执 | 本机进程及模拟响应 |
| 隐私 | 发布路径白名单、敏感模式、示例身份约束、Git 索引逐字节对照 | 自动规则和人工审核 |
| 独立使用 | 仅复制 Skill 目录，在空工作目录用隔离 Python 禁用第三方包执行 | 离线 |
| 无网络运行 | 演示期间用 Python 审计钩子拒绝 socket 调用，确认三种结果与零授权 | 离线 |
| 无有效授权 | 未授权、过期、领取中断、撤销、岗位变更、资料变更、守卫拒绝 | 模拟故障与本地数据库 |

## 发布自查

- `tools/release.py worktree` 只接受清单内的发布文件，扫描源文件、注释、文档和样例。Git 忽略项不会被打包。普通文本中的身份信息不能保证全被规则识别，需人工逐项核对。
- 核验 `git status --short -uall`、`git diff --cached --check` 和 `git diff --cached`，核对作者与提交者是否适合公开。逐路径暂存后执行 `tools/release.py index`，检查 Git 暂存区的路径、类型、实际对象和工作副本。
- 首次提交后执行 `tools/release.py head`。使用 `tools/release.py package` 从已审核的 HEAD 生成两个固定时间戳的 ZIP，已有同名包时拒绝覆盖。命令要求在 Git 仓库中运行，不创建远程或推送。
- 打包后在新目录解压。独立包运行 `scripts/campus.py doctor` 和 `scripts/campus.py demo`。源码包建立新环境，安装依赖，运行完整测试和加载检查。核对归档路径和摘要。
- 测试禁止访问真实招聘系统或使用真实资料。报告问题时提供最小的虚构夹具和复现步骤，移除个人路径、资料、网页快照、票据和登录状态。
