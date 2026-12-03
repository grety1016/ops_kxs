# 多任务串行执行入口：一次跑完所有（或指定）任务，某个失败不中断后续
# 用法：
#   .\run_all.ps1                                     # 全部任务，采集昨天
#   .\run_all.ps1 --date 2026-11-29                   # 指定日期
#   .\run_all.ps1 --start 2026-11-01 --end 2026-11-30 # 指定区间
#   .\run_all.ps1 --headless --non-interactive        # 定时任务用这套
#   .\run_all.ps1 --tasks meituan_franchisee_partner_data,meituan_xxx
#
# 说明：
#   - 任务清单默认来自 `dw-ingest list`，新增表注册后自动纳入，无需改本脚本
#   - 除 --tasks 外，其余参数原样透传给 `dw-ingest run`
#   - 不用 param() 块，避免 PowerShell 把 --date 这类 GNU 风格参数当脚本参数解析报错
$ErrorActionPreference = "Stop"

# dot-source env.ps1 会重置自动变量 $args，必须先存副本
$rawArgs = @($args)

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $here "env.ps1")

$projectDir = Join-Path (Split-Path -Parent $here) "dw_ingest"

$passArgs = @()
$Tasks = @()
for ($i = 0; $i -lt $rawArgs.Count; $i++) {
    if ($rawArgs[$i] -eq "--tasks") {
        if ($i + 1 -lt $rawArgs.Count) {
            $Tasks = @($rawArgs[$i + 1] -split "," | Where-Object { $_ })
            $i++
        }
        continue
    }
    $passArgs += $rawArgs[$i]
}

# 统一调用 uv run，返回真实退出码
# uv 会向 stderr 写 INFO 日志，PS 5.1 在 Stop 策略下会把它当成致命错误，
# 所以调用期间临时放宽，成败统一看 $LASTEXITCODE。
function Invoke-Task {
    param([string]$TaskName, [string[]]$ExtraArgs = @())
    $oldPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        # 输出走 Out-Host，否则命令输出会和退出码一起成为函数返回值
        if ($ExtraArgs.Count -gt 0) {
            & uv run dw-ingest run $TaskName @ExtraArgs | Out-Host
        } else {
            & uv run dw-ingest run $TaskName | Out-Host
        }
        return $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $oldPref
    }
}

Push-Location $projectDir
try {
    if ($Tasks.Count -eq 0) {
        # uv 会把 INFO 日志写到 stderr，PS 5.1 在 Stop 策略下会把它当成致命错误，
        # 所以这一段临时放宽，只取 stdout 里真正的任务行
        $oldPref = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            $listing = & uv run dw-ingest list 2>$null
        } finally {
            $ErrorActionPreference = $oldPref
        }
        $Tasks = @($listing | ForEach-Object {
            $line = $_.Trim()
            # 只接受任务行，跳过可能混入 stdout 的日志行
            if ($line -and $line -notmatch "^(INFO|WARN|DEBUG|ERROR)") { ($line -split "\s+")[0] }
        })
    }
    if ($Tasks.Count -eq 0) {
        Write-Host "没有可执行的任务，先跑 dw-ingest list 检查注册情况" -ForegroundColor Red
        exit 2
    }

    Write-Host ("待执行任务：{0}" -f ($Tasks -join ", ")) -ForegroundColor Cyan
    $failed = @()
    $index = 0
    foreach ($t in $Tasks) {
        $index++
        Write-Host ""
        Write-Host ("==> [{0}/{1}] {2}" -f $index, $Tasks.Count, $t) -ForegroundColor Cyan
        $code = Invoke-Task $t $passArgs
        if ($code -ne 0) {
            $failed += $t
            Write-Host ("!! {0} 失败（退出码 {1}），继续下一个" -f $t, $code) -ForegroundColor Red
        }
    }

    Write-Host ""
    if ($failed.Count -gt 0) {
        Write-Host ("执行结束：成功 {0} 个，失败 {1} 个：{2}" -f ($Tasks.Count - $failed.Count), $failed.Count, ($failed -join ", ")) -ForegroundColor Red
        exit 1
    }
    Write-Host ("执行结束：{0} 个任务全部成功" -f $Tasks.Count) -ForegroundColor Green
} finally {
    Pop-Location
}
