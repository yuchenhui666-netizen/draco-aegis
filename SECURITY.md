# Security policy / 安全政策

## Supported candidate

This alpha is intended for a trusted local workspace, with Python and the caller running under the user's existing permissions. Local release verification covered Windows with NTFS and Python 3.10.10.

## Enforcement scope / 强制范围

- File commands routed through `dg.py` or `Reliability` use an explicit allowlist of existing regular files, primary-byte hashes and a workspace lock. Controlled mutations reject paths with traversal, links, reparse points, unsupported file types or Windows alternate stream syntax. Windows named streams and EFS-encrypted targets are rejected by mutation and archiving when detected.
- 模型指令需要主动遵循。绕过本工具的任何写入均未覆盖，包括 Shell 重定向、直接文件 I/O、编辑器、Git、构建和代码生成、宿主补丁或文件 RPC、其他进程和 Agent、重命名、删除及内存映射。
- 互斥只覆盖共享同一锁目录的调用者。外部程序可在最后一次核对与替换之间产生竞态。预期 SHA-256 只识别字节变化，跨调用期间字节相同的替换不会报冲突。
- 项目按主数据流字节处理文件。ACL、所有权、普通扩展属性和时间戳没有备份或恢复保证。云盘同步目录、网络文件系统、跨平台断电一致性、恶意目录竞态及多文件事务不在验收范围。
- 状态、锁和候选文件来源需要用户信任。同权限进程能绕过本工具，也可修改或删除状态。归档字节为明文，SHA-256 校验不能证明作者身份或发现整条记录和对象同时被删。缺少公开签名验证。

## Reporting / 报告方式

On the official GitHub repository, open **Security → Report a vulnerability** to submit a private report. If the button is unavailable, ask the maintainer for a private channel before sharing technical details. Include the project version, operating system and filesystem, expected and observed behavior, exit code, and a reproducer using synthetic files. [GitHub private reporting guide](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately)

请通过正式仓库的 **Security → Report a vulnerability** 私下报告。若入口未出现，请向维护者索取私密渠道。报告可包含版本、系统、文件系统、相关退出码和用合成文件复现的步骤。请勿在公开议题中贴出漏洞细节、真实关键文件、明文归档或凭据。
