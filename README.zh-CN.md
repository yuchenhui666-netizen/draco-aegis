# DracoAegis v0.2.0-alpha

*Any model. A higher standard.*

[English](README.md) · [安装与校验](INSTALL.md) · [架构](ARCHITECTURE.md) · [安全边界](SECURITY.md)

DracoAegis 是一个用于少量关键文件的独立 Python 工具。写入前核对当前内容的 SHA-256，封存旧字节，替换后读回确认。独立的 [ENGINEERING.txt](ENGINEERING.txt) 为编码助手提供根因分析、最小修改、实际验证和失败披露方面的指导。

本项目采用 MIT 许可证，当前为 alpha。需要 Python 3.10 或更新版本，运行只依赖标准库，可离线使用。本地验收环境为 Windows、Python 3.10.10 和 NTFS，仓库包含面向 Windows、Linux 和 macOS 的离线测试矩阵。

| 任务 | 命令 |
|---|---|
| 登记已有文件 | `init` |
| 查看或核对当前文件的原始字节哈希 | `check` |
| 单独封存当前版本 | `archive` |
| 预览差异和写入前后的哈希 | `preview` |
| 封存旧字节并替换 | `write` |
| 恢复同一文件的某次历史版本 | `restore` |
| 查看记录、核对中断结果或验证归档 | `history`、`inspect`、`verify-archive` |

写入和恢复必须提交当前版本的预期 SHA-256。写入可用 `--expect-new` 绑定已经审阅的候选字节。每次运行指定 `--root`，建议先用临时文件跑通流程。[安装与第一次操作](INSTALL.md)

**软防御**依赖助手遵循工程指令。**硬防御**适用于经本工具提交的 CLI 或 Python 调用。Shell、Git、编辑器、其他 Agent 和宿主 `apply_patch` 可直接写入。外部进程仍有机会在最后一次核对与替换之间改变文件。归档包含明文，校验和用于定位损坏。[完整安全边界](SECURITY.md)

离线测试运行方式是 `python -B -m unittest discover -v`。历史实验摘要、复现范围和后续事项见 [实验报告](EXPERIMENTS.md)、[变更日志](CHANGELOG.md)、[路线图](ROADMAP.md) 和 [出处与署名](NOTICE.md)。
