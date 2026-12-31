$ErrorActionPreference = 'Stop'
$report = Get-ChildItem test_reports/*/summary.json | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (!$report) { throw 'No test report found' }
$result = Get-Content $report.FullName -Raw | ConvertFrom-Json
$skipped = 0
$details = foreach ($group in $result.groups) {
    $log = Get-Content -LiteralPath $group.log -Raw
    if ($log -match 'skipped=(\d+)') {
        $skipped += [int]$Matches[1]
        "$($group.group) skipped $($Matches[1])"
    }
    if ($group.exit_code) { "$($group.group) failed" }
}
$summary = @("### Windows editor checks", "$($result.total_tests) tests across $($result.groups.Count) groups, $skipped skipped.", "") + @($details)
$summary
$summary | Add-Content $env:GITHUB_STEP_SUMMARY
if (!$result.passed -or $result.total_tests -lt 460 -or $result.groups.Count -lt 37) { throw 'Incomplete or failing test suite' }
$unexpected = @($details | Where-Object { $_ -notmatch '^test_convert.py skipped [1-4]$' })
if ($unexpected.Count) { throw 'Unexpected test skips or failures' }
if ($skipped) { Write-Output "::warning::$skipped tests skipped. See the job summary for affected groups." }
