$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) { throw "请先运行 .\setup.ps1 创建环境并生成数据。" }
    if (-not (Test-Path -LiteralPath "artifacts\recommender.joblib")) { throw "请先运行 .\setup.ps1 生成数据和模型。" }
    & ".\.venv\Scripts\python.exe" -m streamlit run app.py
}
finally { Pop-Location }
