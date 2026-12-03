# 环境体检：确认当前进程用的是 Windows 本地路径，而不是共享目录
# 用法：.\doctor.ps1
$ErrorActionPreference = "Stop"

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $here "env.ps1")

$projectDir = Join-Path (Split-Path -Parent $here) "dw_ingest"

$probe = Join-Path $env:TEMP "dw_doctor_probe.py"
@'
from dw_ingest.core.config import PROJECT_ROOT, load_settings
from dw_ingest.core import db

s = load_settings()
print("source  =", PROJECT_ROOT)
print("raw     =", s.raw_dir)
print("log     =", s.log_dir)
print("session =", s.session_dir)
print("db      =", s.db.host, s.db.port, s.db.user, s.db.dbname)
try:
    conn = db.connect(s.db)
    print("PG 连接+认证 OK")
    print("表存在  =", db.table_exists(conn, "ods", "meituan_franchisee_partner_data"))
    conn.close()
except Exception as e:
    print("PG 连接失败:", type(e).__name__, e)
'@ | Set-Content -LiteralPath $probe -Encoding UTF8

Push-Location $projectDir
try {
    uv run python $probe

    Write-Host ""
    Write-Host "== 环境归属判断 ==" -ForegroundColor Cyan
    $sessAbs = [System.IO.Path]::GetFullPath($env:DW_SESSION_DIR)
    $projAbs = [System.IO.Path]::GetFullPath($projectDir)
    if ($sessAbs.StartsWith($projAbs, [System.StringComparison]::OrdinalIgnoreCase)) {
        Write-Host "警告：session 目录落在源码目录内（$sessAbs）。" -ForegroundColor Red
        Write-Host ("      若源码在共享目录，浏览器会因文件锁失败；请先 source {0}" -f (Join-Path $here "env.ps1")) -ForegroundColor Red
    } else {
        Write-Host "OK：session 在 $sessAbs，已与源码 $projAbs 隔离。" -ForegroundColor Green
    }

    Write-Host ""
    uv run dw-ingest list
} finally {
    Remove-Item -LiteralPath $probe -ErrorAction SilentlyContinue
    Pop-Location
}
