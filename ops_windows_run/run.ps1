# 日常运行入口：注入 Windows 侧环境变量后执行 dw-ingest
# 用法（Z: 盘对管理员会话不可见时，用 UNC 路径替换下面的 Z:\ops_windows_run）：
#   Z:\ops_windows_run\run.ps1 list
#   Z:\ops_windows_run\run.ps1 collect meituan_franchisee_partner_data --date 2026-11-29
#   Z:\ops_windows_run\run.ps1 load meituan_franchisee_partner_data --file C:\Users\<你>\dw-win\var\raw\xxx.csv
#   Z:\ops_windows_run\run.ps1 run meituan_franchisee_partner_data --date 2026-11-29
$ErrorActionPreference = "Stop"

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $here "env.ps1")

$projectDir = Join-Path (Split-Path -Parent $here) "dw_ingest"
Push-Location $projectDir
try {
    uv run dw-ingest @args
} finally {
    Pop-Location
}
