param(
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not [System.IO.Path]::IsPathRooted($Python) -and
    ($Python.Contains("\") -or $Python.Contains("/"))) {
    $Python = Join-Path (Get-Location) $Python
}
Set-Location $ProjectDir

$BuildEnvironment = Join-Path $ProjectDir ".build-venv"
if (-not (Test-Path (Join-Path $BuildEnvironment "Scripts\python.exe"))) {
    & $Python -m venv $BuildEnvironment
    if ($LASTEXITCODE -ne 0) {
        throw "Impossible de creer l'environnement de construction."
    }
}

$BuildPython = Join-Path $BuildEnvironment "Scripts\python.exe"
& $BuildPython -m pip install -r requirements.txt -r requirements-build.txt
if ($LASTEXITCODE -ne 0) {
    throw "Installation des dependances de construction echouee."
}

& $BuildPython -m PyInstaller `
    --noconfirm `
    --clean `
    --onedir `
    --name BeatForge `
    --add-data "data\schema.sql;data" `
    play.py
if ($LASTEXITCODE -ne 0) {
    throw "Construction de BeatForge echouee."
}

$Archive = Join-Path $ProjectDir "dist\BeatForge-Windows.zip"
if (Test-Path $Archive) {
    Remove-Item -LiteralPath $Archive
}
Compress-Archive -Path (Join-Path $ProjectDir "dist\BeatForge\*") `
    -DestinationPath $Archive
Write-Output "Version autonome creee : $Archive"
