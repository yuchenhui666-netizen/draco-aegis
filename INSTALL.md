# Install, try, switch versions, and uninstall

## 安装与验证

下载 ZIP 和同次发布的 `SHA256SUMS.txt`。先核对归档的 SHA-256，再解压到单独目录。无需管理员权限、注册表修改、安装器、pip 或网络连接。首次验收使用 Windows 本地 NTFS 与 Python 3.10.10。

~~~powershell
$asset = 'DracoAegis-v0.2.0-alpha-r1.zip'
$rows = @(Get-Content -LiteralPath .\SHA256SUMS.txt | Where-Object { $_ -match ('^[a-f0-9]{64}  ' + [regex]::Escape($asset) + '$') })
if ($rows.Count -ne 1) { throw 'Expected one checksum entry for the ZIP' }
$expected = ($rows[0] -split '  ')[0]
if ((Get-FileHash -LiteralPath $asset -Algorithm SHA256).Hash.ToLowerInvariant() -cne $expected) {
    throw 'SHA-256 mismatch'
}
Expand-Archive -LiteralPath $asset -DestinationPath .\dg-alpha
$tool = (Resolve-Path .\dg-alpha\DracoAegis-v0.2.0-alpha-r1\dg.py).Path
python -B $tool --version
~~~

通过独立可信渠道取得清单时，哈希可验证下载是否与该清单一致。当前资产未签名。

## 在临时目录试用

~~~powershell
$root = Join-Path ([IO.Path]::GetTempPath()) ('dg-demo-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $root | Out-Null
[IO.File]::WriteAllText((Join-Path $root 'example.txt'), "before`n")
$candidate = Join-Path $root 'candidate.txt'
[IO.File]::WriteAllText($candidate, "after`n")
python -B $tool --root $root init example.txt
if ($LASTEXITCODE -ne 0) { throw 'Initialization failed' }
$old = python -B $tool --root $root check example.txt | ConvertFrom-Json
if (-not $old.ok) { throw ($old.error | ConvertTo-Json -Compress) }
$review = python -B $tool --root $root preview example.txt --expect $old.result.sha256 --from $candidate | ConvertFrom-Json
if (-not $review.ok) { throw ($review.error | ConvertTo-Json -Compress) }
$review.result.diff
$write = python -B $tool --root $root write example.txt --expect $old.result.sha256 --expect-new $review.result.after.sha256 --from $candidate | ConvertFrom-Json
if (-not $write.ok) { throw ($write.error | ConvertTo-Json -Compress) }
python -B $tool --root $root verify-archive --id $write.result.id
if ($LASTEXITCODE -ne 0) { throw 'Archive verification failed' }
python -B $tool --root $root restore example.txt --id $write.result.id --expect $write.result.after.sha256
if ($LASTEXITCODE -ne 0) { throw 'Restore failed' }
~~~

## 版本切换与卸载

每个版本解压到不同目录，通过选择相应的 `dg.py` 切换，并用 `--version` 确认。先用 `verify-archive` 校验原工作区，并留存独立备份。内部 0.2.0 与本候选都使用归档格式 1，兼容性验证见 [实验报告](EXPERIMENTS.md)。历史 0.1.x 提示文本没有这个文件工具。遇到带 NTFS 命名流的目标，继续用候选版的保护规则。

卸载时关闭工具，移除解压出来的程序目录。如果配置了外部包装器、快捷方式或 Skill 路径引用，同时移除这些引用。工作区的 `.dragonguard-reliability` 另行保留，它是恢复数据而非程序文件。清理它会失去相应历史恢复能力。

## Linux and macOS quick start

From the directory with the ZIP and `SHA256SUMS.txt`, verify and extract using Python 3.10+.

~~~sh
asset=DracoAegis-v0.2.0-alpha-r1.zip
python3 -c 'from hashlib import sha256; from pathlib import Path; import sys; path = Path(sys.argv[1]); entries = dict(line.split("  ", 1)[::-1] for line in Path("SHA256SUMS.txt").read_text("ascii").splitlines()); sys.exit(0 if sha256(path.read_bytes()).hexdigest() == entries.get(path.name) else "SHA-256 mismatch")' "$asset" || exit 1
python3 -m zipfile -e "$asset" ./draco-aegis-alpha
tool="$PWD/draco-aegis-alpha/DracoAegis-v0.2.0-alpha-r1/dg.py"
python3 -B "$tool" --version
root=$(mktemp -d)
root=$(cd "$root" && pwd -P)
printf 'before\n' > "$root/example.txt"
python3 -B "$tool" --root "$root" init example.txt
python3 -B "$tool" --root "$root" check example.txt
~~~

The PowerShell walkthrough above also demonstrates preview, candidate pinning, write, archive verification, and restore. The same CLI arguments apply in a POSIX shell.

Select a different installed script to change versions. Confirm the archive is readable and keep a separate backup before switching. To uninstall, close the process, remove the extracted program directory and remove any references you created. Keep the workspace state directory if you still need its recovery history.
