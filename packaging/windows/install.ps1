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

Say "1/4 Python khujchhi"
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
    Set-Content -Path "dreamos.env" -Value "# DREAMOS_HOST=127.0.0.1 = shudhu ei PC. Phone theke (Tailscale) chaile 0.0.0.0 koro.`r`nDREAMOS_HOST=127.0.0.1`r`nDREAMOS_PORT=8000" -Encoding ASCII
}
New-Item -ItemType File -Path ".venv\.dreamos_ok" -Force | Out-Null
Say "Done. Start menu / Desktop e 'DreamOS' chapo."
Stop-Transcript | Out-Null
exit 0
