# DracoAegis v0.2.0-alpha

*Any model. A higher standard.*

This alpha is distributed under the MIT License.

DracoAegis is a standalone tool for reviewing, recording and recovering changes to explicitly enrolled local files. The Python CLI works offline. The optional engineering instructions can be used separately with a coding assistant.

- Verify the current bytes by SHA-256, preview the proposed change, and bind a write to the reviewed candidate.
- Seal previous bytes automatically and inspect or restore a recorded version of the same file.
- Run the included offline tests. The release audit exercised Windows NTFS, concurrent writes, interrupted operations and archive corruption.
- Windows candidates refuse to archive or replace files with named data streams or EFS encryption when detected.

Download the ZIP and `SHA256SUMS.txt`, then open `INSTALL.md` in the ZIP. Python 3.10+ is required. Verified platform support for this candidate is Windows on local NTFS.

The tool covers its own CLI and Python operations. Direct edits by shells, Git, editors, other processes and host tools remain outside that scope. The archive stores plaintext, and outside writes can race the final check. See [SECURITY.md](SECURITY.md) for the complete scope.

## 中文摘要

这个预览版把模型可选遵循的工程规范与独立文件工具分开。已登记的本地文件可核对当前哈希、预览、封存、替换与恢复。采用 MIT 许可证。发布资产为 ZIP 与 SHA-256 校验清单。
