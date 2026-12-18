# 许可证和第三方依赖

Campus Apply 自 v0.2.0 起采用 [Apache License 2.0](../LICENSE)。项目根目录与[独立 Skill](../.agents/skills/campus-apply/LICENSE)均包含完整英文正文。许可证选择已经确定，不需要在安装时另选。

## 分发时需要注意

参照 [Apache-2.0 正文第 3、4 和 6 条](https://www.apache.org/licenses/LICENSE-2.0)，分发项目或其衍生作品时附许可证，修改文件应保留醒目的变更说明，按要求保留适用的版权、专利、商标与归属声明。上游含有适用的 NOTICE 声明时按条款处理。许可包含明确的专利授权与相应终止条件。平台名称仅用于兼容性描述，不意味着合作或背书。

项目没有捆绑招聘网站内容、第三方浏览器、Python 运行时、候选人文件、账号或平台授权。工具的代码许可证不授予访问第三方服务、处理他人信息或重新分发网站数据的权利。相关使用应遵守网站规则和实际授权范围。

## 可选依赖

| 软件 | 用途 | 本次验证版本的许可标识 |
| --- | --- | --- |
| [pypdf](https://pypi.org/project/pypdf/) | 文本 PDF 导入 | BSD-3-Clause |
| [Playwright](https://pypi.org/project/playwright/) | 浏览器驱动 | Apache-2.0 |
| [cryptography](https://pypi.org/project/cryptography/) | 本地加密 | Apache-2.0 OR BSD-3-Clause |
| [PyYAML](https://pypi.org/project/PyYAML/) | 开发期元数据测试 | MIT |

表中信息依据本次安装包的发布元数据。可选依赖由使用者另行安装。若二次封装环境、浏览器、驱动、字体、直接或传递依赖，应核对具体版本所附许可证与声明。完整源码包和安装包均不包括这些二进制文件。
