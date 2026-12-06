# DracoAegis v0.2.0-alpha

*Any model. A higher standard.*

[简体中文](README.zh-CN.md) · [Install and verify](INSTALL.md) · [Architecture](ARCHITECTURE.md) · [Security](SECURITY.md)

DracoAegis is a standalone Python tool for reviewed changes to a small set of local files. It checks the current SHA-256, saves the old bytes, applies the replacement, and reads the result back. A separate instruction file, [ENGINEERING.txt](ENGINEERING.txt), gives coding assistants guidance on how to diagnose, test, and report their work.

This is an MIT-licensed alpha. Use Python 3.10 or later. The release was verified locally on Windows with Python 3.10.10 and NTFS. The repository includes an offline test matrix for Windows, Linux, and macOS. The CLI uses the Python standard library and makes no model or network calls.

| What you want to do | Command |
|---|---|
| Enroll existing local files | `init` |
| Read or verify the current content hash | `check` |
| Save the current version without editing it | `archive` |
| Review a candidate without writing the target | `preview` |
| Seal old bytes and replace the target | `write` |
| Recover a recorded version of the same file | `restore` |
| Review records, a file's observed state, or archive integrity | `history`, `inspect`, `verify-archive` |

Use an explicit `--root` with each command. `write` and `restore` require the expected SHA-256 of the current bytes. Pass `--expect-new` to `write` when you want to bind the operation to the exact bytes that you reviewed. [Follow the quick start](INSTALL.md).

The tool enforces these rules on calls that pass through its CLI or Python interface. Editors, shell commands, Git, other agents, and host tools such as `apply_patch` can write directly. An outside process can also race the last check and replacement. The local archive holds plaintext, and its checksums detect corruption without authenticating the author. [Read the supported boundaries](SECURITY.md).

Run the bundled offline tests with `python -B -m unittest discover -v` from the extracted directory. See the [experiment report](EXPERIMENTS.md), [change history](CHANGELOG.md), [roadmap](ROADMAP.md), and [upstream credits](NOTICE.md).
