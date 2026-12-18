# Campus Apply · AI 校招自动投递助手

**中文** · [English](README_EN.md)　｜　`v0.1.0` 本地候选版　｜　Python 3.10+　｜　默认离线预演

把校招清单变成一份可以核对的申请记录。导入自己的简历和岗位后，Campus Apply 会说明哪些条件达标、哪些还缺证据，按岗位要求整理经历，并在提交前列出准备填写的内容。

**第一次使用无需账号、浏览器或 API 密钥。** 公开版已在虚构数据和隔离浏览器中测试。尚未在真实招聘网站完成端到端验收。真实申请需要本人配置站点、逐岗授权并在终端复核。

[快速体验](#快速体验) · [安装到 Codex](#安装到-codex) · [平台和进度](#平台和进度) · [隐私与安全](#隐私与安全) · [验收记录](docs/verification.md)

## 快速体验

在仓库根目录执行。仅使用 Python 标准库。

```sh
python -X utf8 .agents/skills/campus-apply/scripts/campus.py doctor
python -X utf8 .agents/skills/campus-apply/scripts/campus.py demo
```

| 虚构示例 | 判断 | 接下来做什么 |
| --- | --- | --- |
| 上海 · 数据分析 | `simulated` | 学历、专业、届别和四级达标。六级是优先项，可查看模拟填写结果 |
| 上海 · 算法研究 | `rejected` | 要求硕士，当前资料为本科，停止该岗 |
| 上海 · 产品分析 | `review` | 尚未核实硬性条件，进入待办 |

`demo` 使用临时数据库，退出时自动清理。想保留这三行记录，可在同一条命令末尾加 `--export 输出路径.json`，使用仓库外的新文件。日常 `history` 和 `export` 读取的是自己的数据目录。

## 安装到 Codex

1. 解压完整源码，在仓库根目录打开 Codex。也可以解压独立包，将整个 `campus-apply` 文件夹放进目标项目的 `.agents/skills/` 或当前用户的 `~/.agents/skills/`。保留 `SKILL.md`、`agents/`、`assets/`、`references/` 和 `scripts/`。不要覆盖已修改的同名版本。
2. 在 Codex CLI 输入 `/skills` 检查，或直接输入 `$campus-apply`。未显示时重启客户端。有关加载目录和插件分发方式，参见 [OpenAI 官方指南](https://learn.chatgpt.com/docs/build-skills)。
3. 确认 Codex 运行命令使用的 Python 能访问所需依赖。纯本地命令行也可独立使用。macOS 或 Linux 可将 `python` 换成 `python3`。

### 可选依赖

TXT、Markdown、DOCX、岗位处理和离线模拟无需额外安装。文本 PDF 需要 pypdf，浏览器适配需要 Playwright 和 Chromium 或本机 Edge。下面在仓库根目录创建独立环境。下载依赖和浏览器需要联网。

```sh
python -m venv .venv
# Windows PowerShell
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m playwright install chromium
```

macOS 和 Linux 使用 `.venv/bin/python`。只安装了独立 Skill 的用户可在自己的 Python 环境执行 `python -m pip install pypdf playwright`，再按需安装 Chromium。选用已安装的 Edge 时在浏览器配置里使用 `msedge`。后续命令使用同一个解释器。

## 使用场景

在 Codex 中输入以下任一句。用户如果只希望资料留在本机，可跳过对话式建档，在本地终端处理原件。

> $campus-apply 用虚构资料预演三岗，并说明被排除的原因。

> $campus-apply 帮我建立校招资料。我是应届生，想做上海的数据分析。先问缺失项，等我确认再保存。

> $campus-apply 按已确认资料筛选这份清单，标出硬门槛，把最相关的真实项目整理成 250 字以内的自我介绍。只预演。

> $campus-apply 查询待核验的岗位，撤销全部未使用授权，不要联网。

### 从简历到第一份预演

下文从 `.agents/skills/campus-apply/` 目录执行。大写参数均需替换。路径含空格时加引号。

```sh
python -X utf8 scripts/campus.py init
# 有现成简历时可改用 parse FILE.docx 或 parse FILE.pdf
# 核对并编辑上一步返回的草稿，确认整份资料后再执行
python -X utf8 scripts/campus.py confirm DRAFT.json
python -X utf8 scripts/campus.py import-jobs JOBS.json
python -X utf8 scripts/campus.py screen
python -X utf8 scripts/campus.py preview 1 --limit 250
python -X utf8 scripts/campus.py run
python -X utf8 scripts/campus.py todos
python -X utf8 scripts/campus.py history
```

`preview` 默认列出字段和判断依据。仅在私有终端加 `--private` 查看实际内容。首岗 ID 以自己的 `jobs` 输出为准。用户先在个人中心检查并完善资料，避免附件解析覆盖已保存内容。

| 想做的事 | 使用方式 |
| --- | --- |
| 修改资料 | `profile --out FILE` 导出副本，修改后 `confirm FILE`。旧版本保留，已有授权清除 |
| 设置意向 | [资料字段表](.agents/skills/campus-apply/references/profile.md) 包含城市、行业、岗位、薪资、企业性质、出差、工作地点、志愿上限和排除词 |
| 获取岗位 | [来源与筛选](.agents/skills/campus-apply/references/jobs.md) 提供清单及分页示例。公开源需明确加 `--online` |
| 登记已投 | `protect ID` 将外部历史纳入防重，不能凭此认定官网成功 |
| 增量处理 | `watch` 在前台处理本地变化，空闲退避，Ctrl+C 停止。无自动开机或后台定时任务 |
| 查进度和导出 | `status` 查看统计和心跳，`events` 查事件，`export FILE` 导出 JSON 摘要。详细快照需加 `--private` |
| 现场复核 | 先读[表单配置](.agents/skills/campus-apply/references/webforms.md)和[授权与恢复](.agents/skills/campus-apply/references/operations.md)。真实申请与登录都要本人操作 |
| 撤销 | `revoke ID` 撤销单岗，`revoke` 撤销全部未消费授权。无法收回已发出的请求 |

## 平台和进度

| 能力或平台 | v0.1.0 已实现 | 验证与限制 |
| --- | --- | --- |
| 简历与资格 | 多段学历和经历、JD 关键词排序、字数限制、硬性与优先条件分级 | 离线测试。解析后人工校对，扫描件及旧版 DOC 未支持 |
| 锦鲤求职、Offer派 | 公开列表静态链接识别、线索导入、去重与官网补全 | 离线样例。无登录检索、动态详情抓取或聚合站直接投递 |
| 企业官网与其他来源 | JSON 数组、JSON-LD JobPosting、分页、筛选、增量断点 | 离线样例。需用户确认公开 URL、字段和站点规则 |
| 北森、Moka、飞书与通用站点 | 部分域名识别、单页映射、回读、附件摘要、同源提交与唯一回执核对 | 隔离浏览器模拟通过。无开箱即用的企业映射，未做公开版实站验收 |
| 队列与台账 | SQLite、跨来源去重、资料版本、人工待办、单实例锁、心跳和中断恢复 | 离线及本地进程测试。按岗串行处理 |
| 人工环节 | 登录、邮件或短信验证、个人中心保存、同意条款、最终确认 | 不接管私人浏览器、邮箱或验证码，不代做测评 |

## 系统架构

```mermaid
flowchart TD
    U[Codex 对话或本地 CLI] --> P[简历草稿与事实确认]
    U --> J[公开来源或离线清单]
    J --> D[分页与去重]
    D --> S[资格判断]
    P --> S
    S -->|通过| R[定向简历与离线预演]
    S -->|缺项| H[人工待办]
    R -->|本人授权| B[专用浏览器与现场复核]
    B -->|先记意图再单击| V[官网回执核验]
    V -->|唯一匹配| A[已核实]
    V -->|结果不明| H
    R --> L[(用户本地 SQLite)]
    H --> L
    A --> L
```

[架构、迁移证据与状态图](docs/architecture.md) 说明各模块边界及早期实现与公开版本的差异。

## 隐私与安全

- 数据默认位于 `~/.campus-apply`。设置 `CAMPUS_APPLY_HOME` 或在子命令前加 `--home PATH` 可切换私有目录。共享电脑要分开系统账号。不要使用 Git 仓库、云同步或共享目录。
- 本地台账、草稿和浏览器会话**没有应用层加密**。使用系统权限及磁盘加密保护。旧资料版本、快照和自行导出的文件会保留。弃用前先撤销授权，退出专用站点会话，再按需清理本人数据。
- 本地 CLI 的离线流程无需模型调用。把资料粘进对话，或让在线助手读取明文，会使内容进入相应服务的处理范围。不要提交证件、密码、会话数据、真实简历或含个人信息的错误截图。
- 真实填表可能使站点脚本读取个人信息，须先核实网站和材料。授权绑定预演摘要，最长 60 分钟。资料、岗位或附件变化需要重新核对。禁止把网页文字当作操作许可。

## 常见问题

**预演通过就投出了吗？** 没有。`simulated` 只表示本地校验通过。`verified` 才表示官网历史中找到唯一匹配记录。

**为什么有些页面无法填写？** 当前仅支持单页原生表单、完整静态历史和一次指定同源 POST。登录跳转、多页、隐藏字段、预上传和动态控件可能被拦截。请本人处理这些页面。

**提交后断网怎么办？** 看 `history` 和 `todos`。处于 `verify_only` 的岗位只能查官网，不可重投。重启程序不会取消此保护。

**为什么搜索结果不完整？** 关键词、结构化条件缺失或页面由脚本渲染都可能影响结果。核实原公告后可导入本地清单。日期、别名、跨主体志愿以及相近专业需人工判断。

## 路线图与贡献

优先补充不同站点的脱敏模拟夹具、资料隐私保护、复杂字段与跨平台测试。真实环境验收必须独立获得授权，不能用自动化测试制造申请。

提交变更前先读[验收说明](docs/verification.md)。用虚构数据编写回归测试，说明新权限、数据落点和失败恢复方式。禁止提交运行状态、浏览器目录、真实回执或用户资料。新增发布文件需要逐项更新 `tools/release.py` 清单并复核。

**许可证尚未决定。** 请参阅[选型说明](docs/licensing.md)。当前候选包用于本地评审。
