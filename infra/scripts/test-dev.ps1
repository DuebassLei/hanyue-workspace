#Requires -Version 5.1
# Isolated integration tests: copies the launcher and replaces service operations with stubs.
$ErrorActionPreference = 'Stop'
$root = Join-Path ([IO.Path]::GetTempPath()) ('dev-launcher-test-' + [guid]::NewGuid())
$scriptDir = Join-Path $root 'infra\scripts'
$apiDir = Join-Path $root 'apps\api'
New-Item -ItemType Directory -Path $scriptDir, $apiDir -Force | Out-Null
$oldUrl = [Environment]::GetEnvironmentVariable('DATABASE_URL', 'Process')
try {
    $source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'dev.ps1'))
    $tokens = $null; $errors = $null
    $ast = [System.Management.Automation.Language.Parser]::ParseInput($source, [ref]$tokens, [ref]$errors)
    if ($errors.Count) { throw 'Launcher parse error' }
    $stubs = @{
        'Start-Api' = "function Start-Api { Write-Host 'STUB API START' }"
        'Start-Web' = "function Start-Web { Write-Host 'STUB WEB START' }"
        'Stop-Api' = "function Stop-Api { Write-Host 'STUB API STOP' }"
        'Stop-Web' = "function Stop-Web { Write-Host 'STUB WEB STOP' }"
        'Get-DbTableCount' = 'function Get-DbTableCount { return 0 }'
    }
    $functions = $ast.FindAll({ param($node) $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $stubs.ContainsKey($node.Name) }, $true) | Sort-Object { $_.Extent.StartOffset } -Descending
    foreach ($fn in $functions) { $source = $source.Remove($fn.Extent.StartOffset, $fn.Extent.EndOffset - $fn.Extent.StartOffset).Insert($fn.Extent.StartOffset, $stubs[$fn.Name]) }
    $launcher = Join-Path $scriptDir 'dev.ps1'
    [IO.File]::WriteAllText($launcher, $source, (New-Object Text.UTF8Encoding($true)))
    [IO.File]::WriteAllText((Join-Path $scriptDir 'dev-pg.ps1'), "param(`$Command)`nAdd-Content -LiteralPath (Join-Path `$PSScriptRoot 'pg-calls') -Value ('STUB PG ' + `$Command)`nWrite-Host 'DATABASE_URL=postgresql://secret-user:secret-password@localhost/db'`n", (New-Object Text.UTF8Encoding($true)))
    $envFile = Join-Path $apiDir '.env'
    function Invoke-Case($command, $target = 'all') {
        $calls = Join-Path $scriptDir 'pg-calls'
        if (Test-Path $calls) { Remove-Item $calls }
        $result = & $launcher $command $target 6>&1 2>&1 | Out-String
        if ($result -match 'secret-password') { throw 'Credentials leaked' }
        if (Test-Path $calls) { $result += Get-Content $calls -Raw }
        return $result
    }
    function Assert-Match($text, $pattern) { if ($text -notmatch $pattern) { throw "Expected $pattern in $text" } }
    function Assert-NotMatch($text, $pattern) { if ($text -match $pattern) { throw "Unexpected $pattern in $text" } }
    [Environment]::SetEnvironmentVariable('DATABASE_URL', $null, 'Process')
    $result = Invoke-Case 'up'; Assert-NotMatch $result 'STUB PG'; Assert-Match $result 'STUB API START'
    $result = Invoke-Case 'stop'; Assert-NotMatch $result 'STUB PG'
    $result = Invoke-Case 'restart'; Assert-NotMatch $result 'STUB PG'
    $result = Invoke-Case 'status'; Assert-Match $result 'SQLite'; Assert-NotMatch $result 'STUB PG'
    [IO.File]::WriteAllText($envFile, "# ignored`nexport DATABASE_URL = 'postgresql://secret-user:secret-password@localhost/db'`n", (New-Object Text.UTF8Encoding($false)))
    $result = Invoke-Case 'up'; Assert-NotMatch $result 'STUB PG'; Assert-Match $result 'STUB API START'
    $result = Invoke-Case 'status'; Assert-Match $result 'PostgreSQL'
    [Environment]::SetEnvironmentVariable('DATABASE_URL', 'sqlite:///override.db', 'Process')
    $result = Invoke-Case 'up'; Assert-NotMatch $result 'STUB PG'
    $result = Invoke-Case 'stop'; Assert-NotMatch $result 'STUB PG'
    [IO.File]::WriteAllText($envFile, "DATABASE_URL=sqlite:///first.db`nDATABASE_URL=postgresql://ignored`n")
    [Environment]::SetEnvironmentVariable('DATABASE_URL', $null, 'Process')
    $result = Invoke-Case 'up'; Assert-NotMatch $result 'STUB PG'
    [Environment]::SetEnvironmentVariable('DATABASE_URL', 'postgresql://secret-user:secret-password@localhost/db', 'Process')
    $result = Invoke-Case 'up'; Assert-NotMatch $result 'STUB PG'; Assert-Match $result 'STUB API START'
    $result = Invoke-Case 'status'; Assert-Match $result 'PostgreSQL'; Assert-NotMatch $result 'STUB PG'
    $result = Invoke-Case 'stop'; Assert-NotMatch $result 'STUB PG'
    $result = Invoke-Case 'restart'; Assert-NotMatch $result 'STUB PG'; Assert-Match $result 'STUB API START'
    $result = Invoke-Case 'up' 'db'; Assert-Match $result 'STUB PG up'
    $result = Invoke-Case 'stop' 'db'; Assert-Match $result 'STUB PG down'
    Write-Host 'All isolated dev launcher tests passed.'
}
finally {
    [Environment]::SetEnvironmentVariable('DATABASE_URL', $oldUrl, 'Process')
    Remove-Item -LiteralPath $root -Recurse -Force
}
