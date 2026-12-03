# 首次初始化（只跑一次）：装依赖 + 校验环境 + 打印自检结果
# 用法：powershell -ExecutionPolicy Bypass -File Z:\ops_windows_run\bootstrap.ps1
$ErrorActionPreference = "Stop"

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $here "env.ps1")

$projectDir = Join-Path (Split-Path -Parent $here) "dw_ingest"
if (-not (Test-Path -LiteralPath $projectDir)) {
    throw "找不到 dw_ingest 目录：$projectDir"
}

Write-Host "== 1/4 检查 uv ==" -ForegroundColor Cyan
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "未检测到 uv，开始安装..." -ForegroundColor Yellow
    powershell -ExecutionPolicy Bypass -c "irm https://astral.sh/uv/install.ps1 | iex"
    $uvPath = Join-Path $env:USERPROFILE ".local\bin"
    $env:Path = "$uvPath;$env:Path"
}
uv --version

Write-Host "== 2/4 同步依赖 ==" -ForegroundColor Cyan
Write-Host ("解释器架构 UV_PYTHON_ARCH={0}（ARM 机器靠 Windows x64 模拟层，见 env.ps1）" -f $env:UV_PYTHON_ARCH)

# 旧 venv 架构不符就重建。首次可能用原生 arm64 解释器建过 venv，
# 复用它仍会卡在 psycopg-binary 没有 win_arm64 轮子上。
$wantArch = if ($env:UV_PYTHON_ARCH -eq "x86_64") { "AMD64" } else { "ARM64" }
$venvPy = Join-Path $env:UV_PROJECT_ENVIRONMENT "Scripts\python.exe"
if (Test-Path -LiteralPath $venvPy) {
    $gotArch = (& $venvPy -c "import platform; print(platform.machine())" 2>$null) -join ""
    if ($gotArch -and $gotArch -ne $wantArch) {
        Write-Host ("现有 venv 架构 {0} != 期望 {1}，删除重建..." -f $gotArch, $wantArch) -ForegroundColor Yellow
        Remove-Item -LiteralPath $env:UV_PROJECT_ENVIRONMENT -Recurse -Force
    }
}

Push-Location $projectDir
try {
    uv sync --locked
} finally {
    Pop-Location
}

Write-Host "== 3/4 检查浏览器通道 ==" -ForegroundColor Cyan
# 不能用 Get-Command：Edge/Chrome 安装后不在 PATH 里，会误判成没装。
$edgePaths = @(
    "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "C:\Program Files\Microsoft\Edge\Application\msedge.exe"
)
$chromePaths = @(
    "C:\Program Files\Google\Chrome\Application\chrome.exe",
    "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"
)
$hasEdge   = [bool](($edgePaths   | Where-Object { Test-Path -LiteralPath $_ }) | Select-Object -First 1)
$hasChrome = [bool](($chromePaths | Where-Object { Test-Path -LiteralPath $_ }) | Select-Object -First 1)
Write-Host ("chrome={0}  msedge={1}" -f $hasChrome, $hasEdge)
if (-not ($hasEdge -or $hasChrome)) {
    Write-Host "两者都没有，下载 playwright 自带 chromium..." -ForegroundColor Yellow
    Push-Location $projectDir
    try { uv run playwright install chromium } finally { Pop-Location }
}

Write-Host "== 4/4 环境自检 ==" -ForegroundColor Cyan
& (Join-Path $here "doctor.ps1")

Write-Host ""
Write-Host "初始化完成。日常运行用：" -ForegroundColor Green
Write-Host ("  . {0}" -f (Join-Path $here "env.ps1"))
Write-Host ("  cd {0}" -f $projectDir)
Write-Host "  uv run dw-ingest list"
