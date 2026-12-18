#Requires -RunAsAdministrator
<#
.SYNOPSIS
  Resets the local PostgreSQL 18 'postgres' superuser password and creates the WorkMind role/databases.

.DESCRIPTION
  1. Backs up pg_hba.conf and temporarily allows local logins without a password ("trust").
  2. Sets a new password for the 'postgres' user.
  3. Runs setup-local.sql (workmind role + workmind / workmind_test databases).
  4. ALWAYS restores the original pg_hba.conf and restarts the service, even if a step fails.

  Run from an Administrator PowerShell:
    powershell -ExecutionPolicy Bypass -File C:\Users\gajendra.sharma\workmind_ai\scripts\db\reset-postgres-password.ps1
#>

$ErrorActionPreference = 'Stop'

$pgHome   = 'C:\Program Files\PostgreSQL\18'
$service  = 'postgresql-x64-18'
$hba      = Join-Path $pgHome 'data\pg_hba.conf'
$backup   = "$hba.workmind-backup"
$psql     = Join-Path $pgHome 'bin\psql.exe'
$isReady  = Join-Path $pgHome 'bin\pg_isready.exe'
$setupSql = Join-Path $PSScriptRoot 'setup-local.sql'

function ConvertTo-PlainText([Security.SecureString]$secure) {
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
}

function Wait-PostgresReady {
    for ($i = 0; $i -lt 30; $i++) {
        & $isReady -h localhost -p 5432 | Out-Null
        if ($LASTEXITCODE -eq 0) { return }
        Start-Sleep -Seconds 1
    }
    throw 'PostgreSQL did not become ready within 30 seconds.'
}

foreach ($path in @($hba, $psql, $setupSql)) {
    if (-not (Test-Path $path)) { throw "Not found: $path" }
}

$first  = ConvertTo-PlainText (Read-Host 'New password for the postgres user' -AsSecureString)
$second = ConvertTo-PlainText (Read-Host 'Type it again' -AsSecureString)
if ([string]::IsNullOrEmpty($first)) { throw 'Password must not be empty.' }
if ($first -ne $second) { throw 'Passwords do not match. Nothing was changed.' }
$sqlPassword = $first.Replace("'", "''")   # escape for a SQL string literal

Copy-Item $hba $backup -Force
Write-Host "Backed up pg_hba.conf -> $backup"

try {
    Write-Host 'Temporarily allowing local logins without a password...'
    (Get-Content $hba) -replace '\bscram-sha-256\b', 'trust' -replace '\bmd5\b', 'trust' |
        Set-Content $hba -Encoding ascii
    Restart-Service $service
    Wait-PostgresReady

    Write-Host 'Setting new postgres password...'
    & $psql -U postgres -h localhost -d postgres -v ON_ERROR_STOP=1 -q `
        -c "ALTER USER postgres WITH PASSWORD '$sqlPassword';"
    if ($LASTEXITCODE -ne 0) { throw 'Failed to set the postgres password.' }

    Write-Host 'Creating WorkMind role and databases (already-exists errors are harmless)...'
    & $psql -U postgres -h localhost -d postgres -f $setupSql
}
finally {
    Write-Host 'Restoring original pg_hba.conf (passwords required again)...'
    Copy-Item $backup $hba -Force
    Restart-Service $service
    Wait-PostgresReady
    Remove-Item $backup -Force
}

Write-Host 'Verifying the workmind login...'
$env:PGPASSWORD = 'workmind'
try {
    & $psql -U workmind -h localhost -d workmind_test -t -c 'select current_user;'
    if ($LASTEXITCODE -ne 0) { throw 'Could not log in as workmind.' }
}
finally {
    Remove-Item Env:PGPASSWORD
}

Write-Host ''
Write-Host 'Done. Remember your new postgres password (e.g. store it in a password manager).' -ForegroundColor Green
