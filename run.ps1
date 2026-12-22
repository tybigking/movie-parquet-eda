$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$python = ".\.venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python)) {
    throw "请先运行 .\setup.ps1 创建环境并安装依赖。"
}

& $python scripts\prepare_data.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python scripts\analyze.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python -m pytest
exit $LASTEXITCODE
