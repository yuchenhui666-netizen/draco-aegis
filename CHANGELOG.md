# Changelog

## v0.2.0-alpha

- Packages the standalone reliability CLI, the separate engineering instructions, offline tests and bilingual documentation.
- Rejects writes to read-only targets on all code paths that support file modes. Rejects Windows targets carrying named data streams or EFS encryption before an operation could discard streams or archive protected data in plaintext.
- Keeps the workspace archive format at 1. Adds release coverage for named streams, metadata changes during preparation, payload limits and version switching.
- Adopts the DracoAegis name and MIT license, and adds an offline test matrix for Windows, Linux, and macOS.

## 0.2.0 — internal MVP

- Introduced byte-level SHA-256, content-addressed archives, reviewed replacement, explicit restore and operation records.
- Shipped `ENGINEERING.txt` independently of the historical `CORE.txt`.

## 0.1.x — historical prompt experiments

- Compared two CORE instruction versions in a historical model study. Behavior and output quality changed by mode and task.
- Preserved the original archives. The alpha package contains a sanitized experimental summary.
