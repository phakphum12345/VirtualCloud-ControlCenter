$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0

$repoRoot = Split-Path -Parent $PSScriptRoot
$scriptPath = Join-Path $repoRoot 'bootstrap-control-plane.ps1'
if (-not (Test-Path -LiteralPath $scriptPath -PathType Leaf)) {
    throw "Bootstrap script not found: $scriptPath"
}

$tokens = $null
$parseErrors = $null
[void][System.Management.Automation.Language.Parser]::ParseFile(
    $scriptPath,
    [ref]$tokens,
    [ref]$parseErrors
)
if ($parseErrors.Count -gt 0) {
    $details = ($parseErrors | ForEach-Object { $_.Message }) -join '; '
    throw "PowerShell parser errors: $details"
}

$source = [IO.File]::ReadAllText($scriptPath)
$guidePath = Join-Path $repoRoot 'docs/PROJECT_DOCUMENTATION.md'
if (-not (Test-Path -LiteralPath $guidePath -PathType Leaf)) {
    throw "Canonical project guide not found: $guidePath"
}
$guide = [IO.File]::ReadAllText($guidePath)
$checks = [ordered]@{
    'Plan-only is the default' = ($source -match '\[switch\]\$Apply')
    'Repository identity is verified' = ($source -match 'nameWithOwner' -and $source -match 'Repository identity mismatch')
    'Remote branch is checked before and after planning' = ([regex]::Matches($source, 'ls-remote').Count -ge 2)
    'Reparse points are rejected' = ($source -match 'Assert-NoReparsePointInPath' -and $source -match 'FileAttributes\]::ReparsePoint')
    'Cleanup rejects nested reparse points' = ($source -match 'Assert-NoReparsePointTree' -and $source -match 'Nested reparse point prevents safe workspace cleanup')
    'Target paths are constrained' = ($source -match 'Assert-RelativeTargetPath')
    'Source hashes are revalidated' = ($source -match 'Source changed after planning')
    'Target hashes are revalidated' = ($source -match 'Target changed after planning' -and $source -match 'Target appeared after planning')
    'Clone origin is exact' = ($source -match 'exact requested GitHub repository')
    'Copied files are hash-verified' = ($source -match 'Post-copy hash verification failed')
    'Canonical project documentation is included in target layout' = ($source -match "'docs/PROJECT_DOCUMENTATION\.md'\s*=\s*'docs/PROJECT_DOCUMENTATION\.md'")
    'Canonical project guide does not publish source-specific PR/commit snapshot' = ($guide -notmatch 'phakphum12345/VirtualCloud-ControlCenter|PR #17|PR #18|a4161d02f38a4b9422ae894fdc7c983608e75ede')
    'Target audit report is seeded from neutral template' = ($source -match "'docs/AUDIT_REPORT_TEMPLATE\.md'\s*=\s*'AUDIT_REPORT\.md'" -and $source -notmatch "'AUDIT_REPORT\.md'\s*=\s*'AUDIT_REPORT\.md'")
    '.gitignore is read as bytes' = ($source -match 'ReadAllBytes')
    '.gitignore is written as bytes' = ($source -match 'WriteAllBytes')
    'Service-account JSON is ignored' = ($source -match '\*service-account\*\.json')
    'No repository creation command exists' = ($source -notmatch 'gh\s+repo\s+create')
    'No secret provisioning command exists' = ($source -notmatch 'gh\s+secret\s+set')
    'No automatic commit exists' = ($source -notmatch 'git\s+commit')
    'No push command exists' = ($source -notmatch 'git\s+push')
    'No broad git add exists' = ($source -notmatch 'git\s+add')
    'Apply retains its diagnostic workspace' = ($source -match 'Workspace retained for review')
}

$failed = @()
foreach ($name in $checks.Keys) {
    if ($checks[$name]) {
        Write-Host ("PASS  {0}" -f $name) -ForegroundColor Green
    }
    else {
        Write-Host ("FAIL  {0}" -f $name) -ForegroundColor Red
        $failed += $name
    }
}
if ($failed.Count -gt 0) {
    throw ("Static audit failed: " + ($failed -join ', '))
}
Write-Host 'Bootstrap static audit passed.' -ForegroundColor Green
