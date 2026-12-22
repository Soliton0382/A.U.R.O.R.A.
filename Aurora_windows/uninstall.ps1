# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
#
# Aurora for Windows: remove it from this computer — uninstall.sh's choices, this system's way (C1056: there was no Windows
# uninstaller: the clean install on the test machines of 22 Dec found the old tasks and Caddy's root left behind).
#   1) keep data, settings and projects (.env, sys\vault, sys\status, sys\plugins, usr): the scheduled tasks, the
#      certificate, the environment and the programs' folders go; install.ps1 -Root <the same folder> brings it back
#   2) remove EVERYTHING — after a double confirmation; usr\ (the people's documents) is moved to your profile unless
#      you type a third confirmation; %ProgramData%\Aurora (the code of conduct's key) goes too
# Never touched: the programs winget installed (Python, FFmpeg, Poppler, Caddy, the VC++ runtime: listed at the end),
# Caddy's own files in %APPDATA%\Caddy, other folders. Only the tasks of \Aurora\ that run from this folder are removed.
#
#   PowerShell as administrator:
#   powershell -ExecutionPolicy Bypass -File C:\Aurora\uninstall.ps1            # asks
#   ... -Root D:\Aurora      another folder      -DryRun   shows what a choice would do, changes nothing
# Every answer can come from AURORA_UNINSTALL_<NAME>: CHOICE (1/2), CONFIRM («RIMUOVI AURORA»), SURE («SI»),
# DOCUMENTS («CANCELLA ANCHE I DOCUMENTI» to delete usr\ too), MODELS (y/n, choice 1).
[CmdletBinding()]
param([string]$Root = "", [switch]$DryRun)

$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$IT = (Get-Culture).Name -like "it*"
function T([string]$it, [string]$en) { if ($IT) { $it } else { $en } }
function Step([string]$s) { Write-Host ""; Write-Host "━━ $s ━━" -ForegroundColor Cyan }
function Ok([string]$s) { Write-Host "  ✓ $s" -ForegroundColor Green }
function Warn([string]$s) { Write-Host "  ! $s" -ForegroundColor Yellow }
function Ask([string]$q, [string]$name) {
    $v = [Environment]::GetEnvironmentVariable("AURORA_UNINSTALL_$name"); if ($v) { return $v }
    if ($DryRun) { return "" }
    $a = Read-Host "  $q"                       # $null when nobody can answer (no console): no answer
    if ($null -eq $a) { return "" } else { return $a.Trim() }
}
function Run([scriptblock]$b, [string]$what) {
    if ($DryRun) { Write-Host "    [dry-run] $what"; return $true }
    try { & $b; return $true } catch { Warn "${what}: $_"; return $false }
}
function Gone([string]$path) {               # a folder or file removed, said only when it is really gone
    if (-not (Test-Path -LiteralPath $path)) { return }
    if (Run { Remove-Item -LiteralPath $path -Recurse -Force -ErrorAction Stop } "Remove-Item $path") {
        if ($DryRun -or -not (Test-Path -LiteralPath $path)) { Ok $path } else { Warn "$(T 'non tolto del tutto' 'not fully removed'): $path" }
    }
}

$me = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not (New-Object Security.Principal.WindowsPrincipal($me)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host (T "Apri PowerShell come amministratore e rilancia." "Open PowerShell as administrator and run it again."); exit 1
}
# the folder: -Root, else the one this script sits in when it is an installation (build.py puts it there, C1061), else C:\Aurora
if (-not $Root) {
    $here = Split-Path -Parent $MyInvocation.MyCommand.Path
    $Root = if (Test-Path (Join-Path $here "BUILD.json")) { $here } else { "C:\Aurora" }
}
$Root = [IO.Path]::GetFullPath($Root).TrimEnd('\')
if (-not (Test-Path (Join-Path $Root "BUILD.json")) -and -not (Test-Path (Join-Path $Root ".env"))) {
    Write-Host "$(T 'Nessuna installazione di Aurora in' 'No Aurora installation in') $Root (BUILD.json / .env)"; exit 1
}
$VPy = Join-Path $Root ".venv\Scripts\python.exe"

# only the tasks of \Aurora\ whose program runs from this folder (another installation's stay its own)
$Tasks = @(Get-ScheduledTask -TaskPath "\Aurora\" -ErrorAction SilentlyContinue | Where-Object {
    $wd = [string]$_.Actions[0].WorkingDirectory
    $wd -and ([IO.Path]::GetFullPath($wd).TrimEnd('\') -ieq $Root) })
Step "$(T 'Rimozione di Aurora' 'Removing Aurora') — $Root"
Write-Host "  $(T 'Attività pianificate' 'Scheduled tasks'): $(if ($Tasks) { ($Tasks | ForEach-Object { $_.TaskName }) -join ', ' } else { '—' })"
Write-Host "  1) $(T 'Togli Aurora, TIENI dati, impostazioni e progetti (.env, vault, stato, plugin, usr)' 'Remove Aurora, KEEP data, settings and projects (.env, vault, state, plugins, usr)')"
Write-Host "  2) $(T 'Rimuovi TUTTO: anche i dati, la chiave in %ProgramData%\Aurora, la cartella' 'Remove EVERYTHING: the data too, the key in %ProgramData%\Aurora, the folder')"
Write-Host "  0) $(T 'Annulla' 'Cancel')"
$Choice = Ask "> " "CHOICE"
if ($DryRun -and -not $Choice) { $Choice = "1" }
if ($Choice -ne "1" -and $Choice -ne "2") { Write-Host (T "Annullato." "Cancelled."); exit 0 }
if ($Choice -eq "2" -and -not $DryRun) {
    Warn (T "Prima di tutto un backup, e conserva il codice di recupero della chiave." "A backup first, and keep the key recovery code.")
    if ((Ask "$(T 'Per rimuovere TUTTO scrivi' 'To remove EVERYTHING type') RIMUOVI AURORA:" "CONFIRM") -cne "RIMUOVI AURORA") { Write-Host (T "Annullato." "Cancelled."); exit 0 }
    if ((Ask "$(T 'Sicuro? Senza un backup i dati non si recuperano. Scrivi' 'Sure? Without a backup the data cannot be recovered. Type') SI:" "SURE") -notin @("SI", "YES")) { Write-Host (T "Annullato." "Cancelled."); exit 0 }
}

Step (T "Servizi" "Services")
foreach ($t in $Tasks) {
    $null = Run { Stop-ScheduledTask -TaskPath "\Aurora\" -TaskName $t.TaskName -ErrorAction SilentlyContinue
                  Unregister-ScheduledTask -TaskPath "\Aurora\" -TaskName $t.TaskName -Confirm:$false -ErrorAction Stop } "Unregister-ScheduledTask \Aurora\$($t.TaskName)"
}
if ($Tasks) { Ok (T "attività fermate e tolte" "tasks stopped and removed") }
# the folder \Aurora\ of Task Scheduler, once empty (another installation's tasks keep it)
if (-not $DryRun -and -not @(Get-ScheduledTask -TaskPath "\Aurora\" -ErrorAction SilentlyContinue)) {
    try { $ts = New-Object -ComObject Schedule.Service; $ts.Connect(); $null = $ts.GetFolder("\Aurora"); $ts.GetFolder("\").DeleteFolder("Aurora", 0); Ok "$(T 'cartella' 'folder') \Aurora\ (Task Scheduler)" } catch { }
}
# what still runs from this folder (a task's program outlives Stop-ScheduledTask): its Python and its Caddy
$procs = @(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.ProcessId -ne $PID -and $_.Name -in @("python.exe", "caddy.exe") -and
                                                          $_.CommandLine.IndexOf($Root, [StringComparison]::OrdinalIgnoreCase) -ge 0 })
foreach ($p in $procs) { $null = Run { Stop-Process -Id $p.ProcessId -Force -ErrorAction Stop } "Stop-Process $($p.ProcessId) $($p.Name)" }
if ($procs) { Ok "$(T 'processi fermati' 'processes stopped'): $($procs.Count)" }
# Caddy's root, trusted by install.ps1 in the computer's store: only the certificate of the authority Aurora's Caddy
# made (the tasks run as the owner: %APPDATA%\Caddy of whoever runs this, the administrator who installed)
$ca = Join-Path $env:APPDATA "Caddy\pki\authorities\local\root.crt"
if (Test-Path $ca) {
    $thumb = (New-Object Security.Cryptography.X509Certificates.X509Certificate2($ca)).Thumbprint
    # LocalMachine only: CurrentUser\Root shows the computer's roots too, and deleting from it asks in a window
    foreach ($store in @("Cert:\LocalMachine\Root")) {
        $c = Get-ChildItem $store -ErrorAction SilentlyContinue | Where-Object Thumbprint -eq $thumb
        if ($c) { if (Run { $c | Remove-Item -ErrorAction Stop } "Remove-Item $store\$thumb") { Ok "$(T 'certificato di Caddy non più fidato' 'Caddy certificate no longer trusted') ($store)" } }
    }
} else {
    $left = @(Get-ChildItem Cert:\LocalMachine\Root | Where-Object Subject -like "CN=Caddy Local Authority*")
    if ($left) { Warn "$(T 'certificati Caddy nel negozio del computer, la cui autorità non è qui (toglili da certlm.msc se erano di Aurora)' 'Caddy certificates in the computer store whose authority is not here (remove them in certlm.msc if they were Aurora''s)'): $(($left | ForEach-Object { $_.Thumbprint }) -join ', ')" }
}
$fw = @(Get-NetFirewallRule -DisplayName "Aurora HTTPS" -ErrorAction SilentlyContinue)
if ($fw) { if (Run { $fw | Remove-NetFirewallRule -ErrorAction Stop } "Remove-NetFirewallRule Aurora HTTPS") { Ok (T "regola del firewall «Aurora HTTPS» tolta" "firewall rule «Aurora HTTPS» removed") } }

# the documents first, while the key and the Python are still here: what is sealed in usr\ opened in place (N64)
$KeepUsr = ""
if ($Choice -eq "2" -and (Test-Path (Join-Path $Root "usr"))) {
    $KeepUsr = Join-Path $env:USERPROFILE ("Aurora-documenti-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
    $ans = Ask "$(T "usr\ (i vostri documenti) va in $KeepUsr. Per cancellare anche quelli scrivi" "usr\ (your documents) goes to $KeepUsr. To delete those too type") CANCELLA ANCHE I DOCUMENTI:" "DOCUMENTS"
    if ($ans -ceq "CANCELLA ANCHE I DOCUMENTI") { Warn (T "anche usr\ verrà cancellata" "usr\ will be deleted too"); $KeepUsr = "" }
    elseif (Test-Path $VPy) {
        Push-Location $Root
        $null = Run { & $VPy -X utf8 sys\core\script\sys_unseal_export.py | ForEach-Object { Write-Host "  $_" }
                      if ($LASTEXITCODE -ne 0) { throw "exit $LASTEXITCODE" } } "sys_unseal_export.py"
        Pop-Location
    } else { Warn (T "niente .venv: i file sigillati in usr\ restano sigillati" "no .venv: the sealed files in usr\ stay sealed") }
}

Step (T "Programmi" "Programs")
Set-Location $env:SystemDrive\
foreach ($d in @(".venv", "sys\runtime")) { Gone (Join-Path $Root $d) }
$models = Join-Path $Root "sys\models"
if ($Choice -eq "1" -and (Test-Path $models)) {
    if ((Ask (T "Togliere anche i modelli? Reinstallando si riscaricano. [s/N]" "Remove the models too? A reinstall downloads them again. [y/N]") "MODELS") -match '^(s|y)') { Gone $models }
    else { Ok "$(T 'modelli tenuti' 'models kept'): sys\models" }
}
foreach ($t in @("aurora-build-windows", "aurora-profile.json", "aurora-caddy-root.crt")) { Gone (Join-Path $env:TEMP $t) }

if ($Choice -eq "1") {
    Step (T "Tenuti" "Kept")
    foreach ($d in @(".env", "sys\vault", "sys\status", "sys\plugins", "usr")) { if (Test-Path (Join-Path $Root $d)) { Ok $d } }
    Write-Host "  $(T 'Per tornare: install.ps1 -Root' 'To come back: install.ps1 -Root') $Root $(T '(un aggiornamento: le scelte del .env restano)' '(an update: the choices in .env stay)')"
} else {
    Step (T "Dati e chiavi" "Data and keys")
    if ($KeepUsr) {
        if (Run { Move-Item -LiteralPath (Join-Path $Root "usr") -Destination $KeepUsr -ErrorAction Stop } "Move-Item usr $KeepUsr") { Ok "$(T 'documenti messi al sicuro in' 'documents kept in') $KeepUsr" }
        else { Warn (T "usr\ non spostata: la cartella resta" "usr\ not moved: the folder stays"); exit 1 }
    }
    Gone $Root
    # the code of conduct's key (and the firewall helper): one per computer — kept while another installation's tasks remain
    $others = @(Get-ScheduledTask -TaskPath "\Aurora\" -ErrorAction SilentlyContinue)
    if ($others) { Warn "$(T 'altre attività in \Aurora\ (un''altra installazione): %ProgramData%\Aurora resta' 'other tasks in \Aurora\ (another installation): %ProgramData%\Aurora stays')" }
    else { Gone (Join-Path $env:ProgramData "Aurora") }
}

Step (T "Lasciati al loro posto" "Left in place")
Write-Host "  $(T 'i programmi installati con winget (Python 3.14, FFmpeg, Poppler, Caddy, Visual C++): toglili da Impostazioni → App se non li usi; %APPDATA%\Caddy (l''autorità locale di Caddy)' 'the programs winget installed (Python 3.14, FFmpeg, Poppler, Caddy, Visual C++): remove them from Settings → Apps if unused; %APPDATA%\Caddy (Caddy''s local authority)')"
Write-Host "  $(T 'nei browser e sul telefono: la vecchia chiave e la WebUI in cache (Ctrl+Shift+R, poi la nuova chiave API)' 'in the browsers and on the phone: the old key and the cached WebUI (Ctrl+Shift+R, then the new API key)')"
if ($DryRun) { Write-Host ""; Warn (T "dry-run: niente è stato cambiato" "dry-run: nothing was changed") }
exit 0
