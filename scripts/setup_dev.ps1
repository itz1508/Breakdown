[CmdletBinding()]
param(
    [Parameter()]
    [string]$Python = (Get-Command python -ErrorAction Stop).Source,

    [Parameter()]
    [string]$VenvPath = (Join-Path $PSScriptRoot '..\.venv'),

    [Parameter()]
    [switch]$SkipTests,

    [Parameter()]
    [switch]$Observability
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$project = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$venv = [System.IO.Path]::GetFullPath($VenvPath)

if (-not (Test-Path -LiteralPath (Join-Path $venv 'Scripts\python.exe'))) {
    & $Python -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create virtual environment at $venv" }
}

$venvPython = Join-Path $venv 'Scripts\python.exe'
$localTemp = Join-Path $project '.test-tmp'
New-Item -ItemType Directory -Path $localTemp -Force | Out-Null
$env:TMPDIR = $localTemp
$env:TEMP = $localTemp
$env:TMP = $localTemp

& $venvPython -m pip install --upgrade pip setuptools
if ($LASTEXITCODE -ne 0) { throw 'Could not install packaging prerequisites' }
$extras = if ($Observability) { 'dev,observability' } else { 'dev' }
& $venvPython -m pip install -e "$project[$extras]"
if ($LASTEXITCODE -ne 0) { throw 'Could not install Breakdown and development dependencies' }
& $venvPython -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency validation failed' }

if (-not $SkipTests) {
    Push-Location $project
    try {
        & $venvPython -m pytest -q
        if ($LASTEXITCODE -ne 0) { throw 'Unit/integration tests failed' }
        & $venvPython -m ruff check $project
        if ($LASTEXITCODE -ne 0) { throw 'Lint failed' }
    }
    finally {
        Pop-Location
    }
}

Write-Host "Breakdown environment ready: $venvPython"
