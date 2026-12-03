# Builds the jobsearchPal Windows app and its per-user installer (Phase 4.2). Run from the repo in PowerShell:
#   packaging\build-windows.ps1
# Needs Python 3.12 and Inno Setup 6 (iscc.exe). Output in build\: dist\jobsearchPal\ (the program folder),
# jobsearchPal-<version>-setup.exe and its .sha256.
# Signing: none yet. Once Microsoft Trusted Signing (or a certificate) is set up, sign build\dist\jobsearchPal\*.exe
# here before Inno packs them, and the setup program after (SIGN_COMMAND is the hook).
$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
Set-Location $Repo
$Py = if ($env:PYTHON) { $env:PYTHON } else { "python" }
# One source with the Docker image and the Mac build (packaging/build-mac.sh).
$PlaywrightVersion = "1.49.1"
$PyInstallerVersion = "6.22.3"
$Version = & $Py -c "import tomllib;print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])"
$Out = Join-Path $Repo "build"
$Venv = Join-Path $Out "venv-win"
New-Item -ItemType Directory -Force $Out | Out-Null

Write-Host "== tools ($Py, Playwright $PlaywrightVersion, PyInstaller $PyInstallerVersion)"
if (-not (Test-Path "$Venv\Scripts\python.exe")) { & $Py -m venv $Venv }
$VPy = "$Venv\Scripts\python.exe"
& $VPy -m pip install -q --upgrade pip
& $VPy -m pip install -q "pyinstaller==$PyInstallerVersion" "playwright==$PlaywrightVersion" "pystray==0.19.5" "pywinpty==3.1.2" "pillow" "pywebview==6.2.1"
& $VPy -m pip install -q ".[app]"
if ($LASTEXITCODE) { throw "pip failed" }

Write-Host "== icon"
& $VPy -c "from PIL import Image; Image.open('packaging/icon-512.png').save('build/jobsearchPal.ico', sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])"

Write-Host "== freeze"
Remove-Item -Recurse -Force "$Out\dist", "$Out\work" -ErrorAction SilentlyContinue
& "$Venv\Scripts\pyinstaller.exe" -y --log-level WARN --distpath "$Out\dist" --workpath "$Out\work" packaging\jobsearchPal.spec
if ($LASTEXITCODE) { throw "pyinstaller failed" }
foreach ($exe in "jobsearchPal.exe", "autoapply.exe") {
  if (-not (Test-Path "$Out\dist\jobsearchPal\$exe")) { throw "$exe is missing from the build" }
}
if ($env:SIGN_COMMAND) { & $env:SIGN_COMMAND "$Out\dist\jobsearchPal\jobsearchPal.exe" "$Out\dist\jobsearchPal\autoapply.exe" }

Write-Host "== installer"
$Iscc = (Get-Command iscc.exe -ErrorAction SilentlyContinue).Source
if (-not $Iscc) { $Iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" }
if (-not (Test-Path $Iscc)) { throw "Inno Setup 6 isn't installed (iscc.exe)" }
& $Iscc /Q "/DAppVersion=$Version" packaging\jobsearchPal.iss
if ($LASTEXITCODE) { throw "iscc failed" }
$Setup = Join-Path $Out "jobsearchPal-$Version-setup.exe"
if ($env:SIGN_COMMAND) { & $env:SIGN_COMMAND $Setup }
$Hash = (Get-FileHash $Setup -Algorithm SHA256).Hash.ToLower()
"$Hash  $(Split-Path -Leaf $Setup)" | Set-Content -Encoding ascii "$Setup.sha256"

Write-Host "== done"
$AppMB = [math]::Round((Get-ChildItem -Recurse "$Out\dist\jobsearchPal" | Measure-Object Length -Sum).Sum / 1MB)
$SetupMB = [math]::Round((Get-Item $Setup).Length / 1MB)
Write-Host "program folder $AppMB MB, installer $SetupMB MB: $Setup"
