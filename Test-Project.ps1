# Run from Windows PowerShell with a prepared .venv or .demo-env, Node, Chrome and Docker Desktop.
$ErrorActionPreference = 'Stop'
function Invoke-CheckedTool {
    param([string] $Executable, [string[]] $Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Executable failed with status $LASTEXITCODE" }
}

Push-Location -LiteralPath $PSScriptRoot
$container = $null
$previous = @{}
foreach ($name in 'POSTGRES_PASSWORD','IRISVOTE_TEST_PYTHON','IRISVOTE_BROWSER_TEST_URL','IRISVOTE_POSTGRES_TEST_URL','IRISVOTE_DEMO_ROOT','IRISVOTE_SHOTS') {
    $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
try {
    $python = if (Test-Path '.venv\Scripts\python.exe') {
        (Resolve-Path '.venv\Scripts\python.exe').Path
    } else {
        (Resolve-Path '.demo-env\Scripts\python.exe').Path
    }
    $env:IRISVOTE_TEST_PYTHON = $python
    $env:IRISVOTE_DEMO_ROOT = $PSScriptRoot
    $env:IRISVOTE_SHOTS = $null
    $env:POSTGRES_PASSWORD = [Guid]::NewGuid().ToString('N') + '@test'
    Invoke-CheckedTool docker @('compose','config','--quiet')
    $id = docker run -d --rm --tmpfs /var/lib/postgresql/data -e POSTGRES_PASSWORD -p 127.0.0.1::5432 postgres:16-alpine
    if ($LASTEXITCODE -ne 0 -or $id -notmatch '^[a-f0-9]{64}$') { throw 'Could not start the temporary PostgreSQL server.' }
    $container = $id
    for ($i = 0; $i -lt 60; $i++) {
        # Ignore the image's bootstrap server. Only the final server runs as PID 1.
        if ((docker exec $container cat /proc/1/comm) -eq 'postgres') {
            docker exec $container pg_isready -h 127.0.0.1 -U postgres -q
            if ($LASTEXITCODE -eq 0) { break }
        }
        Start-Sleep -Milliseconds 500
    }
    if ($i -eq 60) { throw "Temporary PostgreSQL startup timed out." }
    $port = (docker port $container 5432/tcp).Split(':')[-1]
    $url = 'postgresql+psycopg://postgres:' + [Uri]::EscapeDataString($env:POSTGRES_PASSWORD) + '@127.0.0.1:' + $port + '/'
    foreach ($db in 'irisvote_security_test_fresh','irisvote_security_test_seeded','irisvote_browser_test') {
        Invoke-CheckedTool docker @('exec',$container,'createdb','-U','postgres',$db)
    }
    $env:IRISVOTE_POSTGRES_TEST_URL = $url + 'irisvote_security_test_fresh'
    $env:IRISVOTE_BROWSER_TEST_URL = $url + 'irisvote_browser_test'
    Invoke-CheckedTool $python @('-m','pip','check')
    Invoke-CheckedTool $python @('-m','pytest','research/tests','-q')
    Set-Location backend
    Invoke-CheckedTool $python @('-m','pytest','-q')
    Set-Location ..\frontend
    if (!(Test-Path node_modules)) { Invoke-CheckedTool npm.cmd @('ci') }
    Invoke-CheckedTool npm.cmd @('run','lint')
    Invoke-CheckedTool npm.cmd @('test')
    Invoke-CheckedTool npm.cmd @('run','build')
    Invoke-CheckedTool npm.cmd @('run','test:e2e')
    Invoke-CheckedTool node @('--test','e2e/demo.mjs')
} finally {
    if ($container) { docker stop $container | Out-Null }
    foreach ($name in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
    }
    Pop-Location
}
