# Checks a built jobsearchPal for Windows without touching the person's own folders (Phase 4.2). Everything runs with a
# throwaway profile (USERPROFILE, LOCALAPPDATA, APPDATA) whose name has a space and an umlaut.
#   packaging\smoke-windows.ps1                   the program folder in build\dist\jobsearchPal
#   packaging\smoke-windows.ps1 -Installer <exe>  also installs silently, checks, and uninstalls
param([string]$Installer = "")
$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent $PSScriptRoot
$Dist = Join-Path $Repo "build\dist\jobsearchPal"
$T = Join-Path ([IO.Path]::GetTempPath()) "jsp smoke $([char]0xE4) $([guid]::NewGuid().ToString('N').Substring(0,6))"
$H = Join-Path $T "home"
New-Item -ItemType Directory -Force "$H\AppData\Local", "$H\AppData\Roaming", "$H\Documents" | Out-Null
$env:USERPROFILE = $H; $env:HOME = $H
$env:LOCALAPPDATA = "$H\AppData\Local"; $env:APPDATA = "$H\AppData\Roaming"
$W = "$env:LOCALAPPDATA\jobsearchPal"
New-Item -ItemType Directory -Force "$W\data" | Out-Null
"paused" | Set-Content "$W\data\paused"  # no morning run (nor a catch-up) during the check
function Fail($m) { Write-Host "FAIL: $m"; if (Test-Path "$T\app.log") { Get-Content "$T\app.log" -Tail 20 }; exit 1 }
# One request, redirects not followed (PowerShell 7's -MaximumRedirection 0 throws on a 3xx even with -SkipHttpErrorCheck).
function Get-NoRedirect([string]$Url) {
  $h = [System.Net.Http.HttpClientHandler]::new(); $h.AllowAutoRedirect = $false
  $c = [System.Net.Http.HttpClient]::new($h)
  try { return $c.GetAsync($Url).GetAwaiter().GetResult() } finally { $c.Dispose() }
}

Write-Host "== both programs"
foreach ($exe in "jobsearchPal.exe", "autoapply.exe") { if (-not (Test-Path "$Dist\$exe")) { Fail "$exe missing" } }
$help = & "$Dist\autoapply.exe" --help 2>&1 | Out-String
if ($help -notmatch "usage") { Fail "autoapply.exe --help: $help" }

Write-Host "== a real browser page through Playwright (Edge or Chrome)"
New-Item -ItemType Directory -Force "$T\scan" | Out-Null
Copy-Item "$Repo\config.example.yaml" "$T\scan\config.yaml"
'<form><label>First name <input name="first"></label><label>Email <input type="email" name="email"></label></form>' | Set-Content "$T\scan\form.html"
Push-Location "$T\scan"
$url = "file:///" + ("$T\scan\form.html" -replace '\\', '/')
$scan = & "$Dist\autoapply.exe" scan $url 2>&1 | Out-String
Pop-Location
if ($scan -notmatch '"Email"') { Fail "scan: $scan" }

Write-Host "== the app: work folder, shim, junctions, dashboard, a second launch"
$p = Start-Process -FilePath "$Dist\autoapply.exe" -ArgumentList "app", "--no-tray" -PassThru -NoNewWindow `
  -RedirectStandardOutput "$T\app.log" -RedirectStandardError "$T\app.err"
for ($i = 0; $i -lt 90; $i++) { if ((Test-Path "$T\app.log") -and (Select-String -Quiet "is running" "$T\app.log")) { break }; Start-Sleep -Milliseconds 500 }
if (-not (Select-String -Quiet "is running" "$T\app.log")) { Get-Content "$T\app.err" -Tail 20; Fail "the app didn't start" }
$port = (Get-Content "$W\data\app.json" | ConvertFrom-Json).port
foreach ($f in "CLAUDE.md", "AGENTS.md", "prompts\stages\apply.md", ".claude\settings.json", "config.example.yaml", "bin\autoapply.cmd") {
  if (-not (Test-Path "$W\$f")) { Fail "work folder lacks $f" }
}
if (Test-Path "$W\bin\git") { Fail "a git stub on Windows" }
if (Select-String -Quiet "python3" "$W\.claude\settings.json") { Fail "python3 is still allowed" }
$link = Get-Item "$H\Documents\jobsearchPal\Your files"
if ($link.LinkType -ne "Junction") { Fail "Your files isn't a junction ($($link.LinkType))" }
$shim = cmd /c "`"$W\bin\autoapply.cmd`" --help" 2>&1 | Out-String
if ($shim -notmatch "usage") { Fail "the shim: $shim" }
if ((Get-Content "$W\bin\autoapply.cmd" -Raw) -notmatch "autoapply.exe") { Fail "the shim doesn't call autoapply.exe" }
$r = Get-NoRedirect "http://127.0.0.1:$port/login"
if ([int]$r.StatusCode -ne 303 -or "$($r.Headers.Location)" -notmatch "/account") { Fail "dashboard answered $($r.StatusCode) $($r.Headers.Location)" }
$second = & "$Dist\autoapply.exe" app --no-tray 2>&1 | Out-String
if ($second -notmatch "already running") { Fail "a second launch didn't hand over: $second" }
Write-Host "== the app's own window (WebView2, through pywebview)"
$win = & "$Dist\autoapply.exe" window --root "$W" --url "http://127.0.0.1:$port/" --check 2>&1 | Out-String
if ($win -notmatch "links=True" -or $win -notmatch "jobsearchPal") { Fail "the window: $win" }
Write-Host $win.Trim()
Stop-Process -Id $p.Id -Force; Start-Sleep 1

Write-Host "== the tray program starts and serves (no console)"
$env:BROWSER = "none"
Remove-Item "$W\data\app.lock" -ErrorAction SilentlyContinue
$tray = Start-Process -FilePath "$Dist\jobsearchPal.exe" -PassThru
$port = (Get-Content "$W\data\app.json" | ConvertFrom-Json).port
$r = $null
for ($i = 0; $i -lt 60 -and -not $tray.HasExited; $i++) {
  try { $r = Get-NoRedirect "http://127.0.0.1:$port/login"; break } catch { Start-Sleep 1 }
}
if (-not $r) {
  if (Test-Path "$W\data\app.log") { Get-Content "$W\data\app.log" -Tail 30 }  # no console: it logs here
  Fail "jobsearchPal.exe didn't serve (exited: $($tray.HasExited))"
}
if ([int]$r.StatusCode -ne 303) { Fail "the tray app's dashboard answered $($r.StatusCode)" }
$run = (Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -ErrorAction SilentlyContinue).jobsearchPal
Write-Host "start-at-login value: $run"
Stop-Process -Id $tray.Id -Force
Get-Process autoapply -ErrorAction SilentlyContinue | Stop-Process -Force

if ($Installer) {
  Write-Host "== install silently (per user), check, uninstall"
  $inst = Start-Process -FilePath $Installer -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/TASKS=desktopicon" -PassThru -Wait
  if ($inst.ExitCode) { Fail "the installer exited $($inst.ExitCode)" }
  $App = "$env:LOCALAPPDATA\Programs\jobsearchPal"
  if (-not (Test-Path "$App\jobsearchPal.exe")) { Fail "not installed in $App" }
  $h2 = & "$App\autoapply.exe" --help 2>&1 | Out-String
  if ($h2 -notmatch "usage") { Fail "the installed autoapply.exe" }
  $startMenu = Get-ChildItem -Recurse "$env:APPDATA\Microsoft\Windows\Start Menu" -Filter "jobsearchPal.lnk" -ErrorAction SilentlyContinue
  if (-not $startMenu) { Fail "no Start menu shortcut" }
  $un = Start-Process -FilePath "$App\unins000.exe" -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -PassThru -Wait
  Start-Sleep 3
  if (Test-Path "$App\jobsearchPal.exe") { Fail "uninstall left the program" }
  if (-not (Test-Path "$W\data")) { Fail "uninstall removed the person's work folder" }
  Write-Host "installed to $App, shortcut made, uninstalled; the work folder stayed"
}
$size = [math]::Round((Get-ChildItem -Recurse $Dist | Measure-Object Length -Sum).Sum / 1MB)
Write-Host "OK: $size MB program folder; both programs, browser, work folder, shim, junctions, dashboard, hand-over, window and tray work"
Remove-Item -Recurse -Force $T -ErrorAction SilentlyContinue
