# 本地资料保护

**首次使用真实资料前，先运行 `status` 查看 `protection`。** 初始值 `plain` 表示资料以明文保存。离线演示使用临时目录和虚构资料，可以在没有加密依赖时运行。正式使用时请选独立的本机目录和个人系统账号，避开共享、同步及 Git 目录。

## 选择保护方式

在 Skill 目录执行以下命令。安装依赖可能需要访问软件源，启用保护本身只在本机运行。

```sh
python -m pip install cryptography
python scripts/campus.py status
```

| 方案 | 启用命令 | 使用条件 |
| --- | --- | --- |
| 跨平台口令 | `python scripts/campus.py protect-data --mode passphrase` | Windows、macOS、Linux。本人设置并重复输入至少 12 个字符的独立口令。每次重新连接后首次读写敏感内容时解锁 |
| Windows 当前用户 | `python scripts/campus.py protect-data --mode dpapi` | 使用 [Windows DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) 保护随机密钥。通常限原用户和原设备，适合单机使用 |

选择一种方式，在本人终端或本地界面确认。不要把口令交给代理、发送到聊天、放入命令参数、环境变量、配置文件或脚本。没有可用的私密输入界面或加密依赖时，受保护的读写会停止。口令不可找回，换机前应在原环境验证备份能否解锁。macOS 和 Linux 使用口令方案，当前未接入系统钥匙串。

## 已有资料迁移

1. 停止本工具的工作队列，关闭其他写入同一资料库的窗口。核对数据目录和备份。此前的明文备份也需要单独保护。
2. 选择上述一种启用命令。本人确认后，程序在同一 SQLite 事务中迁移已有资料版本、引导草稿、预演快照和回执编号，并撤销旧投递授权。失败时事务回滚，不要假定原始明文已经加密。
3. 再次运行 `status`，确认保护模式已变更。重新打开资料库，核对资料及预演后再按需授权。此版本不提供原地关闭加密、重置口令或切换模式的命令。
4. 导入旧草稿时可使用 `confirm FILE`。原始文件不会被改写或删除。启用后新建的资料草稿、个人资料副本和私密导出使用本库密钥。文件可能仍带 `.json` 扩展名，受保护内容不能直接用文本编辑器修改。请通过本地引导界面修改资料。保留创建文件时的完整资料库，单个密文文件不足以恢复数据。

若出现密钥配置缺失、资料疑似篡改或解锁失败，停止写入，核对所选数据目录、原用户、口令和依赖。必要时恢复完整备份。不要删除密钥表、重置数据库标志或在原目录初始化空库。

## 保护范围

公开岗位详情缓存、来源冲突记录与志愿中的岗位标识按岗位数据处理，在本地库中可见。请勿导入含个人资料的招聘页或带登录信息的链接。展示偏好不会清除资料库中的事实，也不会编辑上传原件。在本机向导启用加密后若草稿被另一窗口修改，请重新读取再合并。

- 受保护的数据库内容使用 [AES-256-GCM](https://cryptography.io/en/latest/hazmat/primitives/aead/#cryptography.hazmat.primitives.ciphers.aead.AESGCM)。每次加密生成随机 12 字节 nonce，附加认证数据绑定用途及行标识。口令模式通过 [scrypt](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#scrypt) 派生密钥，每库随机 16 字节盐，参数为 N=131072、r=8、p=1，解锁需要约 128 MiB 内存。
- 岗位、链接、队列状态、时间、记录摘要、授权状态及普通导出仍可见。不要把凭据或联系方式写进岗位、字段名称和链接。浏览器登录状态由独立浏览器目录保存，原始附件、旧导出、终端输出、截图和外部备份都需要另行保护。
- 本地解锁后的进程可读取资料。Windows 同账号进程也可能调用 DPAPI。共用设备时应使用不同系统账号、限制目录权限并启用系统磁盘加密。仅在可信私人终端使用会显示完整资料的 `--private`。
- 迁移启用 [SQLite secure_delete](https://www.sqlite.org/pragma.html#pragma_secure_delete)。已经存在于旧副本、文件系统快照、磁盘或备份介质的明文可能仍可恢复。加密无法消除这些历史痕迹。
