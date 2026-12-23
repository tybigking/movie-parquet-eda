param([string]$Python = "python")
$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
        & $Python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw "创建 Python 环境失败，请安装 Python 3.12 或指定 -Python 路径。" }
    }
    & ".\.venv\Scripts\python.exe" -m pip install -r requirements.lock.txt --disable-pip-version-check
    if ($LASTEXITCODE -ne 0) { throw "依赖安装失败。" }
    & ".\.venv\Scripts\python.exe" scripts/build_all.py
    if ($LASTEXITCODE -ne 0) { throw "数据或模型构建失败，请查看上方错误。" }
    Write-Host "Build complete. Run .\run.ps1 to start MovieScope."
}
finally { Pop-Location }
