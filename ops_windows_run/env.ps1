# 环境变量：把运行状态全部外置到 Windows 本地磁盘，共享目录里只留源码
# 用法：. "Z:\ops_windows_run\env.ps1"
$ErrorActionPreference = "Stop"

if (-not $env:DW_WIN_HOME) {
    $preferred = "D:\dw-win"
    $driveRoot = (Split-Path -Qualifier $preferred) + "\"
    if ([System.IO.Directory]::Exists($driveRoot)) {
        $env:DW_WIN_HOME = $preferred
    } else {
        $env:DW_WIN_HOME = Join-Path $env:USERPROFILE "dw-win"
    }
}

$root = $env:DW_WIN_HOME

$env:UV_PROJECT_ENVIRONMENT   = Join-Path $root "venv"
$env:DW_RAW_DIR               = Join-Path $root "var\raw"
$env:DW_LOG_DIR               = Join-Path $root "var\logs"
$env:DW_SESSION_DIR           = Join-Path $root "var\session"
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $root "pw-browsers"
$env:PYTHONPYCACHEPREFIX      = Join-Path $root "pycache"
$env:UV_LINK_MODE             = "copy"

# 强制使用 x64 模拟解释器。
# 原因：psycopg-binary 全版本都不提供 win_arm64 轮子，Windows ARM64 上装不上；
#       而 uv.lock 里已有 win_amd64 轮子，走 x64 模拟层即可直接安装。
#       在 x64 Windows 上该值与原生架构一致，无副作用。
$env:UV_PYTHON_ARCH           = "x86_64"

foreach ($p in @(
    $env:DW_RAW_DIR,
    $env:DW_LOG_DIR,
    $env:DW_SESSION_DIR,
    $env:PLAYWRIGHT_BROWSERS_PATH,
    $env:PYTHONPYCACHEPREFIX
)) {
    if (-not (Test-Path -LiteralPath $p)) {
        New-Item -ItemType Directory -Path $p -Force | Out-Null
    }
}
