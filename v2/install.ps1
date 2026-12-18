Set-ExecutionPolicy -Scope Process Bypass -Force
$ErrorActionPreference = "Stop"

$repo = "https://github.com/bobjereld0/shortsetup.git"
$branch = "v2"
$home_dir = Join-Path $env:LOCALAPPDATA "ShortsStudio"
$source = Join-Path $home_dir "source"
$venv = Join-Path $home_dir "venv"

function Refresh-Path {
  $env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")
}
function Need($cmd, $wingetId) {
  if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
    Write-Host "Installing $cmd ..." -ForegroundColor Cyan
    winget install $wingetId --accept-source-agreements --accept-package-agreements
    Refresh-Path
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "$cmd was not found. Open a new PowerShell window and run setup again." }
  }
}
function Check($what) {
  if ($LASTEXITCODE -ne 0) { throw "$what failed. Read the messages above." }
}
function Find-Python {
  foreach ($candidate in @(@("py", "-3.12"), @("python"))) {
    try {
      $extra = @($candidate | Select-Object -Skip 1)
      $path = & $candidate[0] @extra -c "import sys; print(sys.executable if (3,10) <= sys.version_info[:2] <= (3,13) else '')" 2>$null
      if ($path) { return $path }
    } catch {}
  }
}

Need "git" "Git.Git"
Need "ffmpeg" "Gyan.FFmpeg"
Need "deno" "DenoLand.Deno"

$python = Find-Python
if (-not $python) {
  Write-Host "Installing Python ..." -ForegroundColor Cyan
  winget install Python.Python.3.12 --override "/quiet PrependPath=1" --accept-source-agreements --accept-package-agreements
  Refresh-Path
  $python = Find-Python
  if (-not $python) { throw "Python was not found. Open a new PowerShell window and run setup again." }
}

New-Item -ItemType Directory -Force $home_dir | Out-Null
if (Test-Path (Join-Path $source ".git")) {
  git -C $source fetch --depth 1 origin $branch; Check "Update"
  git -C $source reset --hard FETCH_HEAD; Check "Update"
} else {
  git clone --depth 1 --branch $branch $repo $source; Check "Download"
}

if (-not (Test-Path $venv)) { & $python -m venv $venv; Check "Creating the environment" }
$py = Join-Path $venv "Scripts\python.exe"
& $py -m pip install --upgrade pip; Check "pip"
& $py -m pip install --upgrade -r (Join-Path $source "v2\requirements.txt"); Check "Package install"

$documents = [Environment]::GetFolderPath("MyDocuments")
$launcher = Join-Path $documents "Shorts Studio.vbs"
@'
Set shell = CreateObject("WScript.Shell")
base = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%\ShortsStudio")
quote = Chr(34)
shell.Run quote & base & "\venv\Scripts\pythonw.exe" & quote & " " & quote & base & "\source\v2\run.py" & quote, 0, False
'@ | Set-Content -Encoding ascii $launcher
# The old launcher opened a console window. The new one runs without it.
Remove-Item (Join-Path $documents "Shorts Studio.bat") -ErrorAction SilentlyContinue

Write-Host "`nSetup done. Start it by double-clicking: $launcher" -ForegroundColor Green
Write-Host "It opens in your browser. The Terminal button inside the app shows what the old window showed." -ForegroundColor Green
Start-Process $launcher
