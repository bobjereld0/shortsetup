# One-shot setup for AI-Youtube-Shorts-Generator on Windows (local mode + free Gemini key)
Set-ExecutionPolicy -Scope Process Bypass -Force
$ErrorActionPreference = "Stop"

function Refresh-Path {
  $env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")
}
function Need($cmd, $wingetId) {
  if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
    Write-Host "Installing $cmd ..." -ForegroundColor Cyan
    winget install $wingetId --accept-source-agreements --accept-package-agreements
    Refresh-Path
  }
}

Need "git"    "Git.Git"
# Windows has a fake "python" shortcut, so run it instead of just looking for it
function Test-Python {
  try { return ("$(python --version 2>&1)" -match "^Python 3\.") } catch { return $false }
}
if (-not (Test-Python)) {
  Write-Host "Installing python ..." -ForegroundColor Cyan
  winget install Python.Python.3.12 --override "/quiet PrependPath=1" --accept-source-agreements --accept-package-agreements
  Refresh-Path
  if (-not (Test-Python)) { throw "Python still not found. Open a new PowerShell window and run setup again." }
}
Need "ffmpeg" "Gyan.FFmpeg"
Need "deno"   "DenoLand.Deno"
Refresh-Path

$dir = Join-Path $HOME "AI-Youtube-Shorts-Generator"
if (-not (Test-Path $dir)) {
  git clone https://github.com/Anil-matcha/AI-Youtube-Shorts-Generator.git $dir
}
Set-Location $dir

if (-not (Test-Path "venv")) { python -m venv venv }
$py = Join-Path $dir "venv\Scripts\python.exe"

& $py -m pip install -r requirements.txt -r requirements-local.txt
& $py -m pip install -U "yt-dlp[default]"
# faster-whisper breaks with av 19.x, so pin the last known-good version
& $py -m pip install "av==18.0.0"

# Allow Google's newer AQ. key format (the repo only accepts AIza)
$cfg = "shorts_generator\config.py"
(Get-Content $cfg -Raw).Replace('expected_prefix="AIza"','expected_prefix=""') | Set-Content -Encoding utf8 $cfg

if (-not (Test-Path ".env")) {
  $k = Read-Host "Paste your Gemini API key (from aistudio.google.com/apikey)"
  @("LLM_PROVIDER=gemini", "GEMINI_API_KEY=$k", "GEMINI_MODEL=gemini-3.1-flash-lite") | Set-Content -Encoding ascii .env
}

# Launcher so you never need to activate the venv again
@'
param([Parameter(Mandatory=$true)][string]$Url, [int]$Clips = 3)
Set-Location $PSScriptRoot
& "$PSScriptRoot\venv\Scripts\python.exe" main.py $Url --mode local --num-clips $Clips
explorer "$PSScriptRoot\output"
'@ | Set-Content -Encoding utf8 run-shorts.ps1

Write-Host "`nSetup done." -ForegroundColor Green
$u = Read-Host "Paste a YouTube link to make shorts now (or press Enter to skip)"
if ($u) { & $py main.py $u --mode local --num-clips 3; explorer (Join-Path $dir "output") }
Write-Host "Next time run:  powershell -ExecutionPolicy Bypass -File `"$dir\run-shorts.ps1`" -Url `"LINK`""
Write-Host "When finished on a shared computer, delete your key:  Remove-Item `"$dir\.env`""
