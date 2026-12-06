# Experiment report / 实验报告

## Alpha reliability verification

The release checks are local and deterministic. Unit tests use temporary files, controlled fault injection and competing subprocesses. The release lifecycle uses a newly extracted ZIP, an isolated Python environment and an independent workspace. The alpha run makes zero paid model API calls.

| Test surface | Assertions |
|---|---|
| Data and audit | Exact bytes including CRLF, archive deduplication, restore of the same path, rejection on archive corruption, post-write readback |
| Failure and conflict | Stale target and candidate, competing writes, stopped between prepare and replace, lost reply after replacement, audit failure with old bytes available |
| File safety | Traversal, device paths, junctions, hardlinks, read-only mode, maximum payload, NTFS named streams, simulated EFS metadata |
| Release lifecycle | Checksum and clean extraction, separate versions using format 1, explicit old/new script selection, uninstall of software with workspace recovery data retained |

## 0.1.x 的历史模型实验

本节概括已存在的 2026-12-04 实验。两轮各完成 320 条正式回复，另有 12 条试跑。使用同一模型别名与同一 52 道题，独立留出集 10 道，部分题目重复采样。下表仅列每轮留出集原生组与加载组的行为通过率。

| 版本 | 关闭思考 | 开启思考 |
|---|---:|---:|
| 0.1.0 | 76.7% → 90.0% | 86.7% → 90.0% |
| 0.1.1 | 80.0% → 80.0% | 83.3% → 100% |

0.1.1 开启思考的留出组质量评分同时由 1.82 降至 1.57（满分 2）。其他测试集和设置存在回退。历史冻结哈希针对 UTF-8 解码后去除首尾空白的提示文本。原始文件哈希另算，两者用途不同。

这些观测属于 0.1.x 软指令，不能推出 alpha 程序、更换模型或实际文件写入的安全性。原始日志、推理字段、题目、逐条审阅、揭盲映射、成本事件与安装程序彼此分离，公开候选只包含这份聚合摘要。
