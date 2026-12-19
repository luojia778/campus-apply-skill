# 在编程智能体里使用 Campus Apply

[Qoder CN](#qoder) · [TRAE 中国版 SOLO](#trae) · [CodeBuddy Code](#codebuddy) · [Qwen Code](#qwen) · [OpenClaw](#openclaw) · [升级和回退](#升级和回退)

适用 v0.4.2-alpha。官方资料查阅于 2026-12-19。文中“日志”指当日查到的官方版本记录，实际安装版本以客户端“关于”或版本输出为准。B 表示真实客户端识别后仅完成部分验证，C 表示只证实安装格式或离线模拟。**这些平台均未通过真实模型的全流程验收，也未验证招聘账号写入。**

## 三步试用

1. 只选下文一种客户端，另建一个空的本地项目文件夹。安装 Python 3.10 或更高版本，Windows 选择带 Tk 的发行版。把通用安装包完整解压到项目外，打开 `campus-apply` 文件夹，双击 `Install.cmd`。可先点“先用示例离线体验”，不需账号、API、浏览器或付费。没有 Python，可先打开单独的离线 HTML 看演示。
2. 选择客户端和“指定项目”，选刚才的空文件夹，核对目标后安装。已有同名技能先查清来源。客户端支持原生安装时，按下文选一种方式即可。首次先用项目级，避免影响其他项目。目录表中的 `~` 表示当前系统用户主目录。每个目标下均应只有一层 `campus-apply/`，其中含 UTF-8 `SKILL.md`（YAML 的 `name` 和 `description`）、脚本、素材和参考文档。只导入说明文件会丢失程序。
3. 在该客户端打开**项目**，新建本地会话，说“请用 Campus Apply 检查当前电脑的环境，用示例资料完成离线演示，告诉我哪些岗位需要核实。不要联网或投递。”核对工具请求中的目录、平台和参数后再同意。观察是否确实读取 `references/platforms.md`、执行 `scripts/campus.py` 并返回示例结果。无终端或无多文件权限时，可独立运行安装窗口里的演示；不要因此授予全盘访问。

> 先确认终端运行在哪台电脑。远程工作区、云电脑、网页任务及无法确认的位置仅试虚构示例。即使文件保存在本机，客户端仍可能把输入、文件片段、工具输出传给所选模型服务。先检查隐私设置，不把身份证件、真实简历、账号或授权内容粘到聊天框。对话历史、并行任务、后台运行和系统登录状态都不授予投递权限。

## qoder

**Qoder CN · B（仅中国版 CLI）**　[中国版入口](https://qoder.cn) · [IDE 日志 1.44.1](https://changelog.qoder.cn/ide) · [CLI 安装](https://docs.qoder.cn/cli/installation) · [技能说明](https://docs.qoder.cn/user-guide/skills)

1. Windows 用户可选中国版 IDE，或在 Windows x64 使用官方 CLI。选择安装器里的“Qoder CN”。项目目录为 `.qoder/skills`，用户目录为 `~/.qoder-cn/skills`。IDE 也可在“设置 → 技能与指令”导入现有技能。已使用项目 `.agents/skills` 的用户可先检查发现结果。
2. 在项目新会话里输入 `/campus-apply` 或说上面的试用语。CLI 用户可在项目目录运行 `qodercn skills list` 查看来源。若未加载，检查[目录信任和刷新](https://docs.qoder.cn/cli/troubleshoot-loading)，只信任已审核的项目。CLI 的 `skills install` 支持本地文件夹、ZIP 和 Git 仓库；使用确定版本的本地文件，保留安全提示。
3. [本地终端](https://docs.qoder.cn/user-guide/editor/terminal)可请求运行 Python，先核对命令与 PowerShell 工作目录。IDE 支持 [MCP](https://docs.qoder.cn/user-guide/guide-for-using-mcp)，CLI 有子智能体和历史会话。浏览器自动化、定时任务受[套餐及额度](https://docs.qoder.cn/product-overview/billing-description)限制。登录后的模型调用、远程任务及 GUI 控制没有实测。

**实测**　本轮确认项目级识别。以下三种路径为上一轮记录。Windows 独立目录运行官方 npm 包 `@qodercn-ai/qoderclicn` 1.2.1。用通用安装器分别安装项目级和用户级，另在项目级 `.agents/skills` 放入同一完整文件集。每次只保留一个有效入口，三次 `skills list` 均列出 `campus-apply [on]`、对应路径和新版中文描述。卸载测试实例后清单为空。未登录 IDE，未测试原生远程安装。

## trae

**TRAE 中国版 SOLO · C**　[下载](https://www.trae.cn) · [官方日志 v3.4.21](https://docs.trae.cn/ide_changelog) · [技能管理](https://docs.trae.cn/ide_skills) · [SOLO 模式](https://docs.trae.cn/ide_solo-mode)

1. 在 Windows 桌面端打开本地项目，切到 IDE 窗口左上角的 SOLO。建议使用安装器中的“TRAE 中国版 SOLO”。项目目录 `.trae/skills`，用户目录 `~/.trae-cn/skills`。技能面板也支持导入含 `SKILL.md` 的 ZIP，导入后需检查是否保留全部子目录。启用项目 `.agents/skills` 时，同名技能优先读取 `.trae/skills`。未确认直接从 GitHub 安装本包。
2. 在技能面板检查项目技能。只在信任的目录中尝试发现。在输入框输入 `/` 选择技能，再说试用语。当前文档还描述了 Agent 和 IDE 窗口中的技能管理，不要求所有版本只能在 SOLO 中安装。这里的试用流程针对 SOLO 的任务面板、并行智能体和浏览器工具，基础对话模式不保证具备这些工具。
3. 分开核对[本地项目与云端任务](https://docs.trae.cn/ide_get-started-with-trae)、终端和 MCP 权限。只有实际获准使用本地终端才能运行 Python。工具面板浏览器不提供投递授权。登录后检查[隐私模式](https://docs.trae.cn/ide_privacy-mode)与[积分消耗](https://docs.trae.cn/ide_plans-and-billing)。

**实测**　项目目录安装和离线脚本通过。未安装或登录 SOLO 桌面端，未确认原生 ZIP 的目录保留、模型触发、PowerShell、浏览器或跨会话行为。TRAE CLI 的结果不能替代 SOLO。

## codebuddy

**腾讯 CodeBuddy Code / WorkBuddy Code 编程端 · C**　[下载](https://www.codebuddy.cn) · [IDE 日志 5.0.0](https://www.codebuddy.cn/docs/ide/release-notes/release-notes) · [CLI 安装](https://www.codebuddy.cn/docs/cli/installation) · [编程端技能](https://www.codebuddy.cn/docs/cli/skills)

1. Windows 选择编程端 IDE 或按官方文档安装 CLI。安装器中选择“CodeBuddy Code”。[IDE 项目](https://www.codebuddy.cn/docs/ide/Features/Skills)及 CLI 项目使用 `.codebuddy/skills`，CLI 用户级为 `~/.codebuddy/skills`。使用完整本地目录，未核实原生 ZIP 或 GitHub 一键安装本包。使用办公产品的用户请看 [WorkBuddy 办公教程](workbuddy.md)。
2. CLI 登录后打开 `/skills` 检查启用状态，选择 `/campus-apply` 或描述试用需求。只开放测试项目。[访问策略](https://www.codebuddy.cn/docs/cli/iam)约束文件、Shell 和 MCP。Windows 可能选择 PowerShell。需要本地 Python；浏览器、GUI、后台会话和多智能体协作均不应替代核心程序或用户确认。
3. 编程端和办公端需分别核对目录与授权。同账号可能[共享积分](https://www.codebuddy.cn/docs/ide/Account/pricing)，不能混用两者的兼容性结论。核对[安全与隐私设置](https://www.codebuddy.cn/docs/ide/Support/security-privacy)，不上传个人库至远程工作区。

**历史实测**　Windows 独立目录运行官方 `@tencent-ai/codebuddy-code` 2.191.3。项目安装后，按[公开 ACP 协议](https://www.codebuddy.cn/docs/cli/acp)完成初始化，但创建会话返回 `-32000 Authentication required`。尚未获得命令清单，未确认客户端已识别 Skill。没有代用户登录或调用模型。

## qwen

**Qwen Code · B（仅 CLI）**　[官方项目与安装](https://github.com/QwenLM/qwen-code) · [Windows 桌面版 v0.30.3](https://github.com/QwenLM/qwen-code/releases/tag/desktop-v0.30.3) · [官方文档](https://qwenlm.github.io/qwen-code-docs/en/)

在文档的 User Guide 中可搜索下列章节。相对地址以 `https://qwenlm.github.io/qwen-code-docs/en/users/` 为起点。

1. 安装器选择“Qwen Code”，以 CLI 为优先试用入口。项目目录 `.qwen/skills`，用户目录 `~/.qwen/skills`。项目和用户级都能发现 `.agents/skills`，同级同名时优先 `.qwen`。详见 Agent Skills（`features/skills/`）。采用文件夹安装，原生 ZIP 或 GitHub 一键导入本包尚未验证。
2. 打开本地项目，输入 `/skills` 或 `/campus-apply`。检查 Sandbox 沙箱与命令许可（`features/sandbox/`），确认本地终端可调用 Python。MCP、子智能体（`features/sub-agents/`）及后台执行受工具和系统限制，部分外部执行器不支持原生 Windows。桌面端、Web Shell、PowerShell 和 Computer Use（`features/computer-use/`）需要另测。
3. 需要模型时再按 Authentication 认证指南（`configuration/auth/`）查看 `/auth`，选择已有权限的中国区服务，仔细确认地域、配额和计费。也可查 Model Providers 模型提供方（`configuration/model-providers/`）。无需为离线程序购买套餐，不把密钥发给助手。

**实测**　Windows 隔离项目使用官方 CLI 0.30.6。项目级及用户级 `.qwen/skills` 各自独立安装后，通过 ACP 初始化和新会话，均收到含 `campus-apply` 及中文描述的命令清单。用斜杠命令和中文示例请求，本机回环测试端点收到了技能正文及参考路径。端点只做协议检查，没有模型推理。未测试真实模型对话及桌面端加载。

## openclaw

**OpenClaw · C，实验性**　[安装说明](https://docs.openclaw.ai/install) · [版本记录](https://github.com/openclaw/openclaw/releases/) · [目录优先级](https://docs.openclaw.ai/concepts/agent) · [技能命令](https://docs.openclaw.ai/cli/skills)

1. 仅在已有独立测试环境中尝试。Windows 可参照官方原生或 WSL2 方案。先确认配置、状态、工作区和账号均与常用 Gateway 分离。不能确认时只运行离线演示，不在现有环境执行安装或查询。
2. 选“OpenClaw（实验）”和“指定项目”，选择独立智能体的实际工作区，目标 `skills/campus-apply`。项目 `.agents/skills`、用户 `~/.agents/skills` 及 `~/.openclaw/skills` 也可能被发现，不建议在共用目录安装。原生命令支持本地文件夹和 Git 来源。未验证本包的 ZIP 上传，勿改常用 Gateway、角色或通信渠道。
3. 在独立工作区可用 `openclaw skills lint` 检查引用。`skills list` 可能连接选定的 Gateway，仅在本人确认的独立实例中检查后开启新会话。提示“用 Campus Apply 做一次离线演示”。[工具策略](https://docs.openclaw.ai/tools/index.html)可能限制读文件、终端、浏览器、MCP 或子任务；后台会话可能运行在另一台主机。没有本地工具权限就回到离线演示。模型与渠道可能另需认证和计费。

**历史实测**　隔离安装 CLI 2026.12.16，限制网络并单独设置工作区、配置和状态路径。安装前后 `skills lint --json` 的计数从 18 变为 19。两次均报告同一内置 `diagnose-gateway` 引用缺失并以 1 退出，未报告 Campus Apply 引用错误。前版 `skills list` 因无法加载设备身份失败，上轮只用独立离线副本做 lint，未连接任何网关。未验证运行时清单、模型、消息渠道或网关任务。

## 升级和回退

- **同一入口操作。** 使用安装器安装时，从解压后的新版重新进入，选原客户端、原范围及项目。选择“升级并备份原版”，核对目录后执行。回退选“回退到备份版本”及实际备份版本。旧版只有 Codex 的安装布局，回退不增加旧版的平台能力。若程序拒绝未知文件或找不到备份，停止并保留原目录。
- **卸载与恢复。** 选择“卸载并保留备份”或“恢复已卸载的本版”，重开客户端检查清单。通过平台原生安装的技能用原入口管理，保留校验过的旧包。不要删除个人资料库，代码回退不会回退台账或撤销已经发生的申请。
- **继续上次工作。** 在同一台电脑、同一平台和资料库的新会话中说“请用 Campus Apply 查看进度和待核验事项，只读，不要重投”。示例使用临时库，结束后不会留下真实待办。换平台前先确认共享范围，不复用授权或登录。平台关闭后后台任务能否继续，取决于宿主，不能依据聊天界面判断。
