#Requires -Version 5.1
[CmdletBinding()]
param(
    [ValidateRange(1, 65535)][int]$WebPort = 5173,
    [ValidateRange(1, 65535)][int]$ApiPort = 8000,
    [ValidateRange(1, 65535)][int]$DatabasePort = 54843,
    [string]$PostgresBin,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$runtime = Join-Path $PSScriptRoot '.plantselect-demo'
$frontend = Join-Path $PSScriptRoot 'frontend'
$cluster = Join-Path $runtime 'postgres'
$webUrl = "http://127.0.0.1:$WebPort"
$apiUrl = "http://127.0.0.1:$ApiPort"

function Invoke-Checked($program, $arguments) {
    & $program @arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$(Split-Path -Leaf $program) failed with exit code $LASTEXITCODE."
    }
}

function Start-LoggedProcess($name, $program, $arguments, $directory) {
    Start-Process -FilePath $program -ArgumentList $arguments -WorkingDirectory $directory `
        -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runtime "$name.stdout.log") `
        -RedirectStandardError (Join-Path $runtime "$name.stderr.log")
}

function Wait-UntilReady($process, $name, [scriptblock]$probe) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    while ($timer.Elapsed.TotalSeconds -lt 30) {
        if ($process.HasExited) { break }
        if (& $probe) { return }
        Start-Sleep -Milliseconds 250
    }
    throw "$name did not become ready. See $(Join-Path $runtime "$name.stderr.log")."
}

function Test-Http($url) {
    & curl.exe --noproxy '*' --fail --silent --max-time 1 --output NUL $url
    return ($LASTEXITCODE -eq 0)
}

if (-not $PostgresBin) {
    $postgres = Get-Command postgres.exe -ErrorAction SilentlyContinue
    if ($postgres) {
        $PostgresBin = Split-Path -Parent $postgres.Source
    } else {
        $PostgresBin = Get-ChildItem (Join-Path $env:ProgramFiles 'PostgreSQL') -Directory -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -match '^\d+$' } | Sort-Object { [int]$_.Name } -Descending |
            ForEach-Object { Join-Path $_.FullName 'bin' } |
            Where-Object { Test-Path -LiteralPath (Join-Path $_ 'postgres.exe') } | Select-Object -First 1
    }
}
if (-not $PostgresBin) { throw 'Install PostgreSQL or pass its bin directory with -PostgresBin.' }
$PostgresBin = (Resolve-Path -LiteralPath $PostgresBin).Path
foreach ($tool in 'postgres', 'initdb', 'pg_isready', 'pg_ctl') {
    if (-not (Test-Path -LiteralPath (Join-Path $PostgresBin "$tool.exe"))) {
        throw "Missing $tool.exe in $PostgresBin. Use the PostgreSQL server bin directory."
    }
}
$node = (Get-Command node.exe).Source
$npm = (Get-Command npm.cmd).Source
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$ports = @($WebPort, $ApiPort, $DatabasePort)
if (@($ports | Select-Object -Unique).Count -ne 3) { throw 'Use a different port for each service.' }

$null = New-Item -ItemType Directory -Path $runtime -Force
try {
    $runLock = [IO.File]::Open((Join-Path $runtime 'run.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
} catch [IO.IOException] {
    throw "Another PlantSelect launcher holds the lock in $runtime."
}

$pg = $api = $web = $null
$environment = @{
    PYTHONPATH = Join-Path $PSScriptRoot 'backend\src'
    PYTHONUTF8 = '1'
    PLANTSELECT_INSECURE_COOKIES = '1'
    PLANTSELECT_API_URL = $apiUrl
    PLANTSELECT_DEMO_DATABASE_URL = $null
    PLANTSELECT_DATABASE_URL = $null
}
$originalEnvironment = @{}
foreach ($name in $environment.Keys) {
    $originalEnvironment[$name] = [Environment]::GetEnvironmentVariable($name)
}
Push-Location -LiteralPath $PSScriptRoot
try {
    $listeners = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
    foreach ($port in $ports) {
        if ($port -in $listeners.Port) { throw "Port $port is in use. Stop the other service or select a free port." }
    }

    if (-not (Test-Path -LiteralPath $python)) {
        Invoke-Checked (Get-Command python.exe).Source @('-m', 'venv', '.venv')
    }
    Invoke-Checked $python @('-m', 'pip', 'install', '--disable-pip-version-check', '--quiet', '-r', 'backend/requirements.txt')

    Push-Location -LiteralPath $frontend
    try {
        $sha256 = [Security.Cryptography.SHA256]::Create()
        try {
            $lockBytes = [IO.File]::ReadAllBytes((Join-Path $frontend 'package-lock.json'))
            $lockHash = [BitConverter]::ToString($sha256.ComputeHash($lockBytes))
        } finally { $sha256.Dispose() }
        $stamp = 'node_modules/.plantselect-lock'
        if (-not (Test-Path $stamp) -or (Get-Content $stamp -Raw).Trim() -ne $lockHash -or
            -not (Test-Path 'node_modules/vite/bin/vite.js')) {
            Invoke-Checked $npm @('ci', '--engine-strict', '--include=dev', '--prefer-offline', '--no-audit', '--no-fund')
            Set-Content -LiteralPath $stamp -Value $lockHash -Encoding ASCII
        }
    } finally { Pop-Location }

    $passwordFile = Join-Path $runtime 'postgres.password'
    if (-not (Test-Path -LiteralPath (Join-Path $cluster 'PG_VERSION'))) {
        if (-not (Test-Path -LiteralPath $passwordFile)) {
            Set-Content -LiteralPath $passwordFile -Value ([guid]::NewGuid().ToString('N')) -Encoding ASCII
        }
        Invoke-Checked (Join-Path $PostgresBin 'initdb.exe') @(
            '-D', $cluster, '-U', 'plantselect', '--auth=scram-sha-256', '--encoding=UTF8', '--locale=C', "--pwfile=$passwordFile"
        )
    }
    $password = (Get-Content -LiteralPath $passwordFile -Raw).Trim()
    $environment.PLANTSELECT_DEMO_DATABASE_URL = "postgresql+psycopg://plantselect:${password}@127.0.0.1:$DatabasePort/postgres"
    $environment.PLANTSELECT_DATABASE_URL = $environment.PLANTSELECT_DEMO_DATABASE_URL + '?options=-csearch_path%3Dplantselect_demo'
    foreach ($name in $environment.Keys) { [Environment]::SetEnvironmentVariable($name, $environment[$name]) }

    $pg = Start-LoggedProcess 'postgres' (Join-Path $PostgresBin 'postgres.exe') `
        "-D `"$cluster`" -h 127.0.0.1 -p $DatabasePort" $PSScriptRoot
    Wait-UntilReady $pg 'PostgreSQL' {
        & (Join-Path $PostgresBin 'pg_isready.exe') -q -h 127.0.0.1 -p $DatabasePort -U plantselect -d postgres
        $LASTEXITCODE -eq 0
    }
    Write-Host 'Loading PlantSelect demo data...'
    Invoke-Checked $python @('-m', 'plantselect.demo_data') | Set-Content -Encoding UTF8 (Join-Path $runtime 'demo.json')

    $api = Start-LoggedProcess 'api' $python `
        "-m uvicorn plantselect.bootstrap:create_app --factory --host 127.0.0.1 --port $ApiPort" $PSScriptRoot
    Wait-UntilReady $api 'API' { Test-Http "$apiUrl/health/ready" }
    $web = Start-LoggedProcess 'web' $node "node_modules/vite/bin/vite.js --host 127.0.0.1 --port $WebPort --strictPort" $frontend
    Wait-UntilReady $web 'Web interface' { Test-Http $webUrl }
    Wait-UntilReady $web 'Web proxy' { Test-Http "$webUrl/health/ready" }

    Write-Host "PlantSelect: $webUrl/"
    Write-Host "API docs: $apiUrl/docs"
    Write-Host 'Press Ctrl+C to stop the demo.'
    if (-not $NoBrowser) {
        try { Start-Process "$webUrl/" } catch { Write-Warning "Open $webUrl/ in your browser." }
    }
    while (-not ($web.HasExited -or $api.HasExited -or $pg.HasExited)) { Start-Sleep -Milliseconds 500 }
    throw "A PlantSelect process stopped unexpectedly. See logs in $runtime."
} finally {
    foreach ($process in @($web, $api)) {
        if ($process -and -not $process.HasExited) {
            # The Windows Python launcher starts a child interpreter. Stop the whole tree.
            & taskkill.exe /PID $process.Id /T /F | Out-Null
        }
    }
    if ($pg -and -not $pg.HasExited) {
        & (Join-Path $PostgresBin 'pg_ctl.exe') stop -D $cluster -m fast -w -t 10 | Out-Null
        if ($LASTEXITCODE -ne 0) { Write-Warning "PostgreSQL did not stop. See logs in $runtime." }
    }
    foreach ($name in $originalEnvironment.Keys) {
        [Environment]::SetEnvironmentVariable($name, $originalEnvironment[$name])
    }
    Pop-Location
    $runLock.Dispose()
}
