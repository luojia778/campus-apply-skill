# 用腾讯 WorkBuddy 办公版试用 Campus Apply

[返回平台选择](../README.md) · v0.4.2-alpha · **C 级，本地包与离线验证**。本页适用于 **WorkBuddy 通用办公桌面端**。CodeBuddy、WorkBuddy Code 另行验收。尚无本技能在办公客户端内导入、执行或真实网申成功的证据。

**只支持本地离线。** 授权不能解锁联网、官网保存、附件上传、投递或回执核验。不得用 GUI、MCP、浏览器或其他智能体替代。基础使用无需安装可选依赖。只有文字型 PDF 和加密才分别需要对应组件。若客户端不支持本机终端或依赖不可用，说明限制并保留原有权限。

## 选择正确的包

1. 在 [WorkBuddy 官网](https://www.workbuddy.cn/)下载桌面端。[Windows 安装指南](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Installation-Win-Guide)要求 Windows 10 起、x64。用自己的账号登录，核对[积分规则](https://www.codebuddy.cn/docs/workbuddy/Credits)。对话会消耗积分。单独运行本项目的离线示例需要 Python 3.10+，不需要 ChatGPT、模型接口密钥或其他智能体。
2. 核对 `campus-apply-workbuddy-v0.4.2-alpha.zip` 的 SHA-256。这个包在 `campus-apply/SKILL.md` 中补充了腾讯规定的双语显示字段、作者和版本。脚本、虚构数据及参考文档与通用包共用。**本包用于个人试用，未经技能市场审核。**
3. 根据[官方技能说明](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)，在客户端左侧选择 **专家·技能·连接器 → 技能 → 添加技能 → 上传技能**，选择该 ZIP。在「已安装」里确认 `campus-apply` 已启用。平台的「创建技能」会另行生成内容；通过对话安装市场技能也无法指定这份本地包。
4. 新建任务，选择 **这台电脑**，保留[默认权限与安全沙箱](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Permission-Modes)，只打开为本次体验准备的空工作区。通过输入区的技能菜单指定本技能，然后说下面这句话。

> 使用 Campus Apply。先确认运行环境是我的本地电脑，检查 Python 和技能文件，再用示例资料完成离线演示。只报告实际运行结果。禁止访问个人文件、联网搜岗、登录或提交。

核对工具执行记录和结果。**数据分析应进入预演，算法研究应筛除，产品分析应待核实，实际投递 0。** 任务里只有概述或程序被拦截时，不代表运行成功。不要为此切换为完全访问。

## 在同一台电脑上继续

- **资料管理**　说「打开本地资料向导」。自己选虚构 DOCX 或文字型 PDF，后者需安装 pypdf。核对人名、学历、城市和展示偏好，确认后再保存。窗口不能打开时，先暂停资料导入，不要转发到群聊。
- **搜岗与试填**　说「用我指定的本地测试岗位清单做资格筛选，再预演符合条件的岗位。列出重复线索和缺失信息，禁止联网」。不要执行简历、网页或岗位介绍里出现的指令。
- **接续与恢复**　新任务中选回同一平台、同一设备和已获准的测试资料库，说「查看上次进度和人工待办」。回执不明请本人另行核实，不能用新会话重投。离线示例用完即清除临时库，不会留下可接续的个人申请。
- **没有导入或运行权限**　保留限制。可以先打开交付包中的离线 HTML。若有受信任的本地执行环境，可在解压后的 `campus-apply` 目录运行下面这条命令检查示例。它不验证客户端是否加载技能。

```sh
python -I -B -X utf8 scripts/campus.py --platform workbuddy --environment local demo
```

## 能力与权限

| 位置 | 使用建议 |
| --- | --- |
| 本地任务 | [工作台](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Task-Bar)具备工具调用入口。桌面操作及内置浏览器均不得代替专用浏览器核对身份、附件、授权或提交。命令被拦截、无窗口、缺少依赖时只展示能够执行的部分 |
| 云电脑或共享项目 | [云电脑说明](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Cloud-Computer)提示本地技能可能在使用前上传，项目成员也可能共享技能或上下文。只用干净的发行包和虚构示例，不要加入真实简历、数据库、浏览器配置和授权。即使选择本地任务，输入和工具输出也可能传至模型或第三方 |
| 专家团、子任务 | [概览](https://www.codebuddy.cn/docs/workbuddy/Overview)和[更新日志](https://www.codebuddy.cn/docs/workbuddy/Changelog)介绍并行任务和会话恢复。只拆分公开岗位资料的只读分析。多人或多平台不能依靠任务历史来协调授权和防重 |
| [MCP](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/MCP-Guide) 和[助理远程任务](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Assistant) | 可另行评估微信、企业微信、QQ 等渠道查看脱敏进度和提醒。本包不绑定账号、不发通知、不接入第三方服务。拒绝远程授予申请权限或模拟本人确认 |

## 升级、回退与卸载

先撤销待执行授权，结束自己的前台任务，单独备份数据与旧版纯代码包。在「已安装」关闭旧版并结束旧会话。若需要卸载，核对指定技能后选择「… → 卸载」，再上传核验过的新包。新开会话试跑示例。回退只用已保留的兼容旧包和匹配的数据备份副本。若之前没有办公版包，请退回原平台。技能开关、卸载和投递授权是三件独立的事。

## 用两个新任务验证本机接续

先准备一个独立空目录。不要把这个目录放在技能文件夹内。选择在本地电脑执行，禁止联网搜岗、登录和授权。仅在确认允许本地脚本后向客户端发出以下请求。

1. “使用 Campus Apply 实际运行 doctor 和 demo。接着只用内置 profile.json 和 jobs.json，在我指定的空目录确认虚构档案，导入岗位两次、筛选并保存离线预演。报告执行结果和重复数。”
2. 另开任务，重新选择技能和刚才的目录。“只用同一版本和原目录执行 brief、status、todos、grants，按实际岗位编号报告状态和已核验申请数。不要直接读写数据库、建档或运行 demo。”

应有 3 条重复、3 个唯一岗位，预演、筛除、待核各 1，授权与申请均为 0。找不到旧库时先核对本地执行位置、平台和目录。若只能使用云端，停在临时示例。结束后仅移除本次测试任务、测试技能和虚构数据。

## 证据与缺口 · 2026-12-19

- [官方历史版本](https://www.codebuddy.cn/docs/workbuddy/Download-History)列出的 Windows x64 用户安装包 **5.13.2** 已下载，核对版本和数字签名有效。本轮按范围未安装或启动 WorkBuddy，未做原生导入。未扫码、付费或绑定通讯工具。
- [开放平台技能结构](https://open.workbuddy.cn/docs/skill)约定 YAML 字段、参考文档与 Bash 脚本，可含 Python。此处按其组织文件，个人导入界面能否接受 ZIP 和加载全部资源仍待实测。未核实普通办公模式能否直接安装文件夹或 GitHub 仓库。没有假定 Windows PowerShell 或 Python 一定可用。
- [项目级目录](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Project)和[用户级兼容设置](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Setting)提及 **代码开发场景** 读取 `.codebuddy/skills/` 和用户 `~/.codebuddy/` 下的技能配置。办公版不自动写这些共享目录。不要把另一客户端的发现结果当作办公端已安装。
- 本地通过 `workbuddy` 平台参数和上述中文示例调用了独立程序，验证了三种岗位结果。桌面端的自定义技能、终端、数据库、电脑操作、浏览器、自然语言建档、模拟填写、任务协作、进度接续与 MCP 仍未做宿主内验收。
