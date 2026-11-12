# DreamOS setup step (run by the installer after copying files). Creates the Python environment.
param([string]$Dir = $PSScriptRoot)
$ErrorActionPreference = "Continue"
Start-Transcript -Path (Join-Path $Dir "install.log") -Force | Out-Null
function Say($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }
Set-Location $Dir

function Test-Py([string]$exe, [string[]]$pre) {
    try {
        $out = & $exe @pre -c "import sys; print('OK' if sys.version_info >= (3,10) else 'OLD')" 2>$null
        return ($out -match "OK")
    } catch { return $false }
}

function Find-Python {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($v in @("-3.13", "-3.12", "-3.11", "-3.10")) {
            if (Test-Py "py" @($v)) { $p = & py $v -c "import sys; print(sys.executable)"; return $p.Trim() }
        }
    }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notmatch "WindowsApps" -and (Test-Py $cmd.Source @())) { return $cmd.Source }
    foreach ($base in @("$env:LOCALAPPDATA\Programs\Python", "$env:ProgramFiles", "${env:ProgramFiles(x86)}")) {
        if (Test-Path $base) {
            $hit = Get-ChildItem -Path $base -Filter python.exe -Recurse -Depth 2 -ErrorAction SilentlyContinue |
                   Where-Object { $_.DirectoryName -match "Python3(1[0-9])" } | Sort-Object FullName -Descending | Select-Object -First 1
            if ($hit -and (Test-Py $hit.FullName @())) { return $hit.FullName }
        }
    }
    return $null
}

function Get-OwnPython {
    # DreamOS's own private Python (python.org embeddable, ~11 MB) inside the install folder: nothing to install by hand,
    # no PATH problems, always the tested version. Falls back to a Python already on the PC.
    $ver = "3.12.10"
    $pyDir = Join-Path $Dir "python"
    if (Test-Path (Join-Path $pyDir "python.exe")) { return (Join-Path $pyDir "python.exe") }
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $ProgressPreference = "SilentlyContinue"
        $zip = Join-Path $env:TEMP "dreamos-python-$ver.zip"
        Invoke-WebRequest "https://www.python.org/ftp/python/$ver/python-$ver-embed-amd64.zip" -OutFile $zip -UseBasicParsing
        Expand-Archive -Path $zip -DestinationPath $pyDir -Force | Out-Null
        Remove-Item $zip -Force -ErrorAction SilentlyContinue
        $pth = Get-ChildItem -Path $pyDir -Filter "python3*._pth" | Select-Object -First 1
        $lines = (Get-Content $pth.FullName) -replace '^\s*#\s*import site', 'import site'
        $lines += "Lib\site-packages"
        $lines += ".."                     # the DreamOS folder itself (app package, run.py)
        Set-Content -Path $pth.FullName -Value $lines -Encoding ASCII
        Invoke-WebRequest "https://bootstrap.pypa.io/get-pip.py" -OutFile (Join-Path $pyDir "get-pip.py") -UseBasicParsing
        & (Join-Path $pyDir "python.exe") (Join-Path $pyDir "get-pip.py") --no-warn-script-location --quiet 2>&1 | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "get-pip failed" }
        return (Join-Path $pyDir "python.exe")
    } catch {
        Write-Host "(!) Nijer Python namano gelo na ($_) - PC-r Python khujchhi" -ForegroundColor Yellow
        if (Test-Path $pyDir) { Remove-Item $pyDir -Recurse -Force -ErrorAction SilentlyContinue }
        return $null
    }
}

Say "1/4 DreamOS-er nijer Python (internet theke, ~11 MB)"
$own = Get-OwnPython
if ($own) {
    Write-Host "Python: $own (DreamOS-er nijer)"
    Say "3/4 Python packages (5-10 minute lagte pare)"
    & $own -m pip install --upgrade pip --quiet --no-warn-script-location
    & $own -m pip install -r requirements.txt --quiet --no-warn-script-location
    if ($LASTEXITCODE -ne 0) { Write-Host "pip install fail. Internet check kore abar chalao." -ForegroundColor Red; Stop-Transcript | Out-Null; exit 4 }
    Say "4/4 Browser (Playwright Chromium) - login handoff, SEO, testing"
    & $own -m playwright install chromium
    if ($LASTEXITCODE -ne 0) { Write-Host "(!) Chromium install hoyni - pore: python\python -m playwright install chromium" -ForegroundColor Yellow }
    if (-not (Test-Path "dreamos.env")) {
        Set-Content -Path "dreamos.env" -Value "# DREAMOS_HOST=127.0.0.1 = shudhu ei PC. Phone theke (Tailscale) chaile 0.0.0.0 koro.`r`nDREAMOS_HOST=127.0.0.1`r`nDREAMOS_PORT=8000`r`n# DREAMOS_WINDOW=app = nijer app window (Edge/Chrome app mode); browser = normal browser tab`r`nDREAMOS_WINDOW=app" -Encoding ASCII
    }
    New-Item -ItemType File -Path (Join-Path $Dir "python\.dreamos_ok") -Force | Out-Null
    Say "Done. Start menu / Desktop e 'DreamOS' chapo."
    Stop-Transcript | Out-Null
    exit 0
}

Say "1/4 PC-r Python khujchhi"
$py = Find-Python
if (-not $py) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Say "Python nai - winget diye Python 3.12 install korchhi (ektu shomoy lagbe)"
        winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
        $py = Find-Python
    }
}
if (-not $py) {
    Write-Host "Python 3.10+ pai nai. python.org theke install koro ('Add python.exe to PATH' tick diye), tarpor installer abar chalao." -ForegroundColor Yellow
    Start-Process "https://www.python.org/downloads/windows/"
    Stop-Transcript | Out-Null
    exit 2
}
Write-Host "Python: $py"

Say "2/4 DreamOS er nijer environment (.venv)"
if (-not (Test-Path ".venv\Scripts\python.exe")) { & $py -m venv .venv }
if (-not (Test-Path ".venv\Scripts\python.exe")) { Write-Host "venv banano gelo na" -ForegroundColor Red; Stop-Transcript | Out-Null; exit 3 }
$vpy = Join-Path $Dir ".venv\Scripts\python.exe"

Say "3/4 Python packages (5-10 minute lagte pare)"
& $vpy -m pip install --upgrade pip --quiet
& $vpy -m pip install -r requirements.txt --quiet
if ($LASTEXITCODE -ne 0) { Write-Host "pip install fail. Internet check kore abar chalao." -ForegroundColor Red; Stop-Transcript | Out-Null; exit 4 }

Say "4/4 Browser (Playwright Chromium) - login handoff, SEO, testing"
& $vpy -m playwright install chromium
if ($LASTEXITCODE -ne 0) { Write-Host "(!) Chromium install hoyni - browser feature pore: .venv\Scripts\python -m playwright install chromium" -ForegroundColor Yellow }

if (-not (Test-Path "dreamos.env")) {
    Set-Content -Path "dreamos.env" -Value "# DREAMOS_HOST=127.0.0.1 = shudhu ei PC. Phone theke (Tailscale) chaile 0.0.0.0 koro.`r`nDREAMOS_HOST=127.0.0.1`r`nDREAMOS_PORT=8000`r`n# DREAMOS_WINDOW=app = nijer app window (Edge/Chrome app mode); browser = normal browser tab`r`nDREAMOS_WINDOW=app" -Encoding ASCII
}
New-Item -ItemType File -Path ".venv\.dreamos_ok" -Force | Out-Null
Say "Done. Start menu / Desktop e 'DreamOS' chapo."
Stop-Transcript | Out-Null
exit 0
