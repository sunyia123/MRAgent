param()

$ErrorActionPreference = "Stop"

$repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = Join-Path $repo ".venv\Scripts\python.exe"
$hook = Join-Path $env:USERPROFILE ".codex\hooks\long_task_progress_hook.ps1"
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Project Python is missing: $python"
}
if (-not (Test-Path -LiteralPath $hook -PathType Leaf)) {
    throw "Long-task progress hook is missing: $hook"
}

$trackedStatus = & git -C $repo status --porcelain --untracked-files=no
if ($trackedStatus) {
    throw "Tracked files must be clean before the formal run."
}
$commit = (& git -C $repo rev-parse HEAD).Trim()
$runRoot = Join-Path $repo "runs\scientific\longmemeval_formal\$commit\dev60"
New-Item -ItemType Directory -Force -Path $runRoot | Out-Null

$activePath = Join-Path $runRoot "active_process.json"
if (Test-Path -LiteralPath $activePath -PathType Leaf) {
    $active = Get-Content -LiteralPath $activePath -Raw | ConvertFrom-Json
    if (Get-Process -Id $active.process_id -ErrorAction SilentlyContinue) {
        throw "Formal dev60 is already running as PID $($active.process_id)."
    }
}

$excludePath = Join-Path $runRoot "formal_git_excludes.txt"
[System.IO.File]::WriteAllText(
    $excludePath,
    "reports/LongMemEval_经验选择结果.md`n",
    [System.Text.UTF8Encoding]::new($false)
)
$env:GIT_CONFIG_COUNT = "1"
$env:GIT_CONFIG_KEY_0 = "core.excludesFile"
$env:GIT_CONFIG_VALUE_0 = $excludePath

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$stdout = Join-Path $runRoot "formal.$stamp.stdout.log"
$stderr = Join-Path $runRoot "formal.$stamp.stderr.log"
$process = Start-Process -FilePath $python -ArgumentList @(
    "-m", "experiments.run_longmemeval_contextual_set",
    "--split", "development",
    "--without-mragent-baselines"
) -WorkingDirectory $repo -RedirectStandardOutput $stdout `
    -RedirectStandardError $stderr -WindowStyle Hidden -PassThru

$activeRecord = [ordered]@{
    process_id = $process.Id
    git_commit = $commit
    started_at = (Get-Date).ToString("o")
    split = "development"
    includes_mragent_baselines = $false
    stdout = $stdout
    stderr = $stderr
}
$activeRecord | ConvertTo-Json -Depth 5 |
    Set-Content -LiteralPath $activePath -Encoding utf8

$progressManifest = Join-Path $runRoot "progress_manifest.json"
$progress = [ordered]@{
    task_title = "LongMemEval dev60 formal set selection ($($commit.Substring(0, 7)))"
    poll_seconds = 5
    stall_warning_minutes = 60
    status_path = "progress_hook_status.json"
    process_ids = @($process.Id)
    stages = @(
        [ordered]@{
            name = "LongMemEval formal dev60"
            kind = "jsonl_lines"
            path = "results.jsonl"
            total = 60
            weight = 1
        }
    )
}
$progress | ConvertTo-Json -Depth 8 |
    Set-Content -LiteralPath $progressManifest -Encoding utf8

$pwsh = (Get-Command pwsh -ErrorAction Stop).Source
Start-Process -FilePath $pwsh -ArgumentList @(
    "-NoProfile", "-File", $hook,
    "-ManifestPath", $progressManifest,
    "-NoGui"
) -WorkingDirectory $runRoot -WindowStyle Hidden | Out-Null

$activeRecord | ConvertTo-Json -Depth 5
