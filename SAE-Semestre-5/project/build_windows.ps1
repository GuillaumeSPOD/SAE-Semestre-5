param(
    [string]$Python = "python",
    [string]$DefaultSongFile = "b6db35f0829fea74d3a26d48d1dbc1dfef72fcfaa1b110d52fff334083bd8b8f.wav",
    [switch]$ConfirmMusicRedistributionRights
)

$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $ConfirmMusicRedistributionRights) {
    throw "Confirmez que vous avez les droits de redistribuer le WAV integre."
}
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

$AppDirectory = Join-Path $ProjectDir "dist\BeatForge"
$AppProjectDirectory = Join-Path $AppDirectory "project"
$Archive = Join-Path $ProjectDir "dist\BeatForge-Windows.zip"
if (Test-Path $Archive) {
    Remove-Item -LiteralPath $Archive -Force
}
if (Test-Path $AppDirectory) {
    Remove-Item -LiteralPath $AppDirectory -Recurse -Force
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

$BuildDatabase = Join-Path $ProjectDir "game.db"
$BuildSongs = Join-Path $ProjectDir "songs"
if (-not (Test-Path $BuildDatabase)) {
    throw "Base source introuvable : $BuildDatabase"
}
if (-not (Test-Path (Join-Path $BuildSongs $DefaultSongFile))) {
    throw "Musique source introuvable : $(Join-Path $BuildSongs $DefaultSongFile)"
}
& $BuildPython -m data.seed_default_content `
    --source-database $BuildDatabase `
    --source-songs $BuildSongs `
    --output-project $AppProjectDirectory `
    --song-filename $DefaultSongFile
if ($LASTEXITCODE -ne 0) {
    throw "Preparation de la musique deja analysee echouee."
}

Compress-Archive -Path (Join-Path $ProjectDir "dist\BeatForge\*") `
    -DestinationPath $Archive
Write-Output "Version autonome creee : $Archive"
