# Architecture / 架构

| 层 | 负责事项 | 入口 |
|---|---|---|
| 工程指令 | 引导模型核实根因、收敛修改、测试并披露失败 | `ENGINEERING.txt` |
| 命令与程序接口 | 解析路径、预期哈希和候选字节，返回 JSON 结果 | `dg.py` 与 `Reliability` |
| 本地状态 | 白名单、参与者文件锁、内容对象、带摘要的操作记录 | 工作区下的 `.dragonguard-reliability` |
| 宿主 | 进程权限、工具路由、权限审批、隔离 | 用户实际使用的环境 |

## 写入过程

1. 在锁内定位白名单文件，确认本地路径结构、普通文件和原始字节哈希。可选的候选摘要验证把提交内容绑定到预览。
2. 封存旧字节，按 SHA-256 存入 `blobs/`，校验对象后才进入写入流程。暂存文件与目标在同一目录。日志 `records/<操作 ID>.json` 先记录 `prepared`。
3. 再检查目标身份、字节和 Windows 数据流。调用一次 `os.replace` 后读回核对长度和摘要。恢复也会先归档恢复前的现状。
4. 记录 `applied`、`rejected` 或 `unknown`。写入前的任何拒绝都不触发对目标的替换。过程被中断时，`prepared` 有助于人工核对。

独立 `archive` 记录 `archived`。相同字节的写入返回 `unchanged`。每个记录保留路径、时间、操作 ID、前后长度与 SHA-256，恢复时还保留来源 ID。格式 1 使用规范化 JSON 与载荷 SHA-256，按 ID 恢复验证对象内容和所属路径。

| 退出码 | 可观察结果 |
|---|---|
| 0 | 命令完成，审阅具体状态与验证报告 |
| 1–2 | 一般 I/O、未初始化、容量或参数错误 |
| 3 | 当前或候选哈希冲突，或者参与者锁被占用 |
| 4 | 路径、文件类型、文件模式或受限元数据被拒绝 |
| 5 | 归档、操作记录或配置完整性错误 |
| 6 | 结果或审计状态需确认，保留操作 ID 并调用 `inspect` |

工作区当前沿用旧版的 `.dragonguard-reliability` 目录名和格式 1，因此更名无需移动已有恢复数据。

单文件替换与审计记录更新是两步。故障后应按当前哈希判断是否显式恢复。工具保留可能来自外部的内容，由调用者决定下一次写入。目录刷新在 POSIX 分支尽力执行，Windows 只刷新文件数据。全量验证会列出未解决记录、未引用对象和归档目录的残留暂存文件。

The Python API shares the same locks and checks as the CLI. A workspace lock only coordinates callers that share that state directory. The release preserves primary file bytes in a local format-1 archive. Host approvals and policy enforcement remain the host's responsibility. [Security limitations](SECURITY.md)
