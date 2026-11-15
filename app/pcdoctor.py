"""PC Doctor — DreamOS checks Noman's computer and fixes common problems, and installs software from official sources.

Checks (read-only): system / performance, disk space, devices & drivers, virus protection (Windows Defender), network, recent
errors / crashes, sound, printer.  Fixes: each one is listed with what it does and whether Windows needs admin rights. Admin fixes
start through Windows' own UAC prompt — Noman clicks "Yes", DreamOS never bypasses UAC. Nothing here turns security OFF.
Software: winget (Microsoft's package manager: the winget community repository + Microsoft Store) on Windows, flatpak (--user) on
Linux; anything else → the official download page in the browser."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WIN = os.name == "nt"


def plat():
    return "win" if os.name == "nt" else ("mac" if sys.platform == "darwin" else "linux")


def _run(argv, timeout=120, shell=False):
    try:
        x = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, shell=shell, errors="replace",
                           creationflags=0x08000000 if WIN else 0)
        return x.returncode, (x.stdout or "") + (("\n" + x.stderr) if x.stderr.strip() else "")
    except subprocess.TimeoutExpired:
        return 124, "timeout"
    except FileNotFoundError as ex:
        return 127, str(ex)


def ps(script, timeout=120):
    """Run PowerShell (no profile). -> (code, output)"""
    return _run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script], timeout)


def ps_json(script, timeout=120):
    code, out = ps(script + " | ConvertTo-Json -Depth 4 -Compress", timeout)
    return parse_json(out)


def parse_json(out):
    """First JSON value in PowerShell output (warnings / stderr may follow it)."""
    m = re.search(r"[\[{]", out or "")
    if not m:
        return None
    try:
        return json.JSONDecoder().raw_decode(out[m.start():])[0]
    except Exception:
        return None


def elevated_ps(script, timeout=1800):
    """Admin PowerShell through Windows' UAC prompt (the user must click Yes). Output comes back through a temp file."""
    d = Path(tempfile.mkdtemp(prefix="dreamos_admin_"))
    out, done, sc = d / "out.txt", d / "done.txt", d / "job.ps1"
    sc.write_text(f"try {{ & {{ {script} }} *>&1 | Out-File -FilePath '{out}' -Encoding utf8 }} catch {{ $_ | Out-File -FilePath '{out}' -Append -Encoding utf8 }}\n"
                  f"'done' | Out-File -FilePath '{done}' -Encoding ascii\n", encoding="utf-8-sig")
    code, msg = ps(f"Start-Process powershell -Verb RunAs -WindowStyle Hidden -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -File ' + [char]34 + '{sc}' + [char]34)", 60)
    if code != 0:
        return 1, "UAC-e 'Yes' chapa hoy ni (ba admin account nai) — kaj chalay ni."
    t0 = time.time()
    while time.time() - t0 < timeout:
        if done.exists():
            break
        time.sleep(2)
    else:
        return 124, "admin kaj ekhono cholchhe / shesh hoy ni (timeout)"
    try:
        return 0, out.read_text(encoding="utf-8-sig", errors="replace")[-6000:]
    except Exception:
        return 0, "(output nai)"


# ====================================================================== checks
def _check_win(area):
    r = {}
    if area in ("all", "performance", "system"):
        d = ps_json("$o=Get-CimInstance Win32_OperatingSystem; $c=(Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average; "
                    "[pscustomobject]@{os=$o.Caption; build=$o.BuildNumber; uptime_h=[math]::Round(((Get-Date)-$o.LastBootUpTime).TotalHours,1); "
                    "ram_total_gb=[math]::Round($o.TotalVisibleMemorySize/1MB,1); ram_free_gb=[math]::Round($o.FreePhysicalMemory/1MB,1); cpu=$c}")
        top = ps_json("Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 6 Name,@{n='mb';e={[math]::Round($_.WorkingSet64/1MB)}}")
        r["system"] = {"info": d, "top_memory": top}
    if area in ("all", "disk"):
        r["disk"] = ps_json("Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Select-Object DeviceID,@{n='free_gb';e={[math]::Round($_.FreeSpace/1GB,1)}},"
                            "@{n='size_gb';e={[math]::Round($_.Size/1GB,1)}}")
        r["temp_gb"] = ps_json("[pscustomobject]@{gb=[math]::Round(((Get-ChildItem $env:TEMP -Recurse -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum)/1GB,2)}")
        r["disk_health"] = ps_json("Get-PhysicalDisk | Select-Object FriendlyName,@{n='HealthStatus';e={[string]$_.HealthStatus}},@{n='MediaType';e={[string]$_.MediaType}}")
    if area in ("all", "devices", "drivers"):
        r["devices"] = ps_json("Get-PnpDevice -PresentOnly | Where-Object { $_.Status -ne 'OK' -and $_.Status -ne 'Unknown' } | Select-Object -First 15 FriendlyName,Class,Status,Problem")
    if area in ("all", "security", "virus"):
        r["defender"] = ps_json("Get-MpComputerStatus | Select-Object AMServiceEnabled,AntivirusEnabled,RealTimeProtectionEnabled,AntivirusSignatureAge,QuickScanAge,FullScanAge")
        r["threats"] = ps_json("Get-MpThreatDetection | Sort-Object InitialDetectionTime -Descending | Select-Object -First 8 @{n='threat';e={(Get-MpThreat -ThreatID $_.ThreatID).ThreatName}},"
                               "ActionSuccess,InitialDetectionTime,@{n='file';e={$_.Resources -join ', '}}")
        r["firewall"] = ps_json("Get-NetFirewallProfile | Select-Object Name,@{n='Enabled';e={[string]$_.Enabled}}")
    if area in ("all", "network", "internet"):
        r["network"] = ps_json("[pscustomobject]@{ping=(Test-Connection 8.8.8.8 -Count 1 -Quiet); dns=[bool](Resolve-DnsName google.com -ErrorAction SilentlyContinue); "
                               "adapters=(Get-NetAdapter | Where-Object Status -eq 'Up' | Select-Object -ExpandProperty Name) -join ', '}")
    if area in ("all", "errors", "crash"):
        r["errors"] = ps_json("Get-WinEvent -FilterHashtable @{LogName='System','Application'; Level=1,2; StartTime=(Get-Date).AddDays(-2)} -MaxEvents 200 -ErrorAction SilentlyContinue | "
                              "Group-Object ProviderName | Sort-Object Count -Descending | Select-Object -First 6 @{n='source';e={$_.Name}},Count,@{n='last';e={$_.Group[0].Message.Substring(0,[Math]::Min(160,$_.Group[0].Message.Length))}}")
        r["bsod"] = ps_json("Get-WinEvent -FilterHashtable @{LogName='System'; Id=1001; StartTime=(Get-Date).AddDays(-14)} -MaxEvents 5 -ErrorAction SilentlyContinue | "
                            "Select-Object TimeCreated,@{n='code';e={if($_.Message -match '0x[0-9A-Fa-f]{8}'){$matches[0]}else{''}}}")
    if area in ("all", "sound", "audio"):
        r["sound"] = ps_json("Get-Service Audiosrv,AudioEndpointBuilder | Select-Object Name,@{n='Status';e={[string]$_.Status}}")
    if area in ("all", "printer", "print"):
        r["printer"] = ps_json("[pscustomobject]@{spooler=(Get-Service Spooler).Status.ToString(); printers=(Get-Printer -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name) -join ', '}")
    if area in ("all", "startup"):
        r["startup"] = ps_json("Get-CimInstance Win32_StartupCommand | Select-Object -First 25 Name,Command,Location")
    if area in ("all", "hardware", "battery", "boot"):
        r["battery"] = ps_json("$s=Get-CimInstance -Namespace root/wmi -ClassName BatteryStaticData -ErrorAction SilentlyContinue; "
                               "$f=Get-CimInstance -Namespace root/wmi -ClassName BatteryFullChargedCapacity -ErrorAction SilentlyContinue; "
                               "if($s -and $f){[pscustomobject]@{design=$s.DesignedCapacity; full=$f.FullChargedCapacity; "
                               "wear_pct=[math]::Round((1-($f.FullChargedCapacity/$s.DesignedCapacity))*100)}}else{$null}")
        r["ram"] = ps_json("Get-CimInstance Win32_PhysicalMemory | Select-Object @{n='gb';e={[math]::Round($_.Capacity/1GB)}},Speed,Manufacturer")
        r["boot"] = ps_json("try{$e=Get-WinEvent -LogName 'Microsoft-Windows-Diagnostics-Performance/Operational' -FilterXPath '*[System[(EventID=100)]]' "
                            "-MaxEvents 1 -ErrorAction Stop; [pscustomobject]@{boot_sec=[math]::Round(([int64]$e.Properties[0].Value)/1000)}}catch{$null}")
        r["smart"] = ps_json("Get-PhysicalDisk | ForEach-Object { $c=$_ | Get-StorageReliabilityCounter -ErrorAction SilentlyContinue; "
                            "[pscustomobject]@{disk=$_.FriendlyName; temp_c=$c.Temperature; wear_pct=$c.Wear; read_err=$c.ReadErrorsTotal} }")
    if area in ("all", "deepsec", "hijack"):
        r["hosts"] = ps_json("$h=Get-Content $env:SystemRoot\\System32\\drivers\\etc\\hosts -ErrorAction SilentlyContinue | "
                            "Where-Object { $_ -match '^\\s*[^#\\s]' -and $_ -notmatch '^\\s*(127\\.0\\.0\\.1|::1)\\s+(localhost|)\\s*$' }; "
                            "[pscustomobject]@{entries=@($h); count=@($h).Count}")
        r["proxy"] = ps_json("$p=Get-ItemProperty 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Internet Settings' -ErrorAction SilentlyContinue; "
                            "[pscustomobject]@{enabled=[bool]$p.ProxyEnable; server=[string]$p.ProxyServer}")
        r["bad_startup"] = ps_json("Get-CimInstance Win32_StartupCommand | Where-Object { $_.Command -match '(?i)\\\\Temp\\\\|\\\\AppData\\\\Local\\\\Temp|%temp%|\\.vbs|\\.bat|\\.ps1|powershell.*-enc|mshta' } "
                                 "| Select-Object Name,Command")
    return r


def _check_linux(area):
    r = {}
    if area in ("all", "performance", "system"):
        r["system"] = {"uptime": _run(["uptime", "-p"])[1].strip(), "memory": _run(["free", "-m"])[1].strip()[:400],
                       "top_memory": _run(["bash", "-c", "ps -eo comm,rss --sort=-rss | head -7"])[1].strip()}
    if area in ("all", "disk"):
        r["disk"] = _run(["df", "-h", "-x", "tmpfs", "-x", "devtmpfs", "-x", "squashfs"])[1].strip()[:1500]
    if area in ("all", "devices", "drivers"):
        r["devices"] = _run(["bash", "-c", "systemctl --failed --no-legend 2>/dev/null | head -15; dmesg --level=err 2>/dev/null | tail -8"])[1].strip()[:1500]
    if area in ("all", "network", "internet"):
        c, _ = _run(["ping", "-c", "1", "-W", "3", "8.8.8.8"], 10)
        d, _ = _run(["getent", "hosts", "google.com"], 10)
        r["network"] = {"ping": c == 0 or _tcp_ok(), "dns": d == 0}
    if area in ("all", "errors", "crash"):
        r["errors"] = _run(["bash", "-c", "journalctl -p 3 -b --no-pager -n 15 2>/dev/null"])[1].strip()[:2000]
    if area in ("all", "security", "virus"):
        r["security"] = {"clamav": bool(shutil.which("clamscan")), "ufw": _run(["bash", "-c", "ufw status 2>/dev/null | head -1"])[1].strip()}
    if area in ("all", "sound", "audio"):
        r["sound"] = _run(["bash", "-c", "pactl info 2>/dev/null | head -3 || echo 'pactl nai'"])[1].strip()
    if area in ("all", "hardware", "battery", "boot"):
        r["hardware"] = _run(["bash", "-c", "cat /sys/class/power_supply/BAT*/capacity 2>/dev/null; sensors 2>/dev/null | grep -iE 'temp|core' | head -4; "
                              "systemd-analyze 2>/dev/null | head -1"])[1].strip()[:800]
    if area in ("all", "deepsec", "hijack"):
        r["hosts_raw"] = _run(["bash", "-c", "grep -vE '^\\s*(#|127\\.0\\.0\\.1|::1|$)' /etc/hosts 2>/dev/null | head -20"])[1].strip()[:800]
    return r


def _tcp_ok():
    import socket
    try:
        socket.create_connection(("1.1.1.1", 443), 3).close()
        return True
    except OSError:
        return False


def check(area="all"):
    area = (area or "all").lower()
    return _check_win(area) if WIN else (_check_linux(area) if plat() == "linux" else {"note": "macOS-e PC Doctor ekhono shudhu disk / network"})


def problems(r):
    """Plain findings from a check: [(severity, text, fix_id or '')]"""
    out = []
    s = (r.get("system") or {}).get("info") or {}
    if s:
        if (s.get("ram_free_gb") or 99) < 1:
            out.append(("high", f"RAM prai shesh ({s.get('ram_free_gb')} GB khali)", "show_top"))
        if (s.get("cpu") or 0) > 85:
            out.append(("medium", f"CPU {s.get('cpu')}% e cholchhe", "show_top"))
        if (s.get("uptime_h") or 0) > 24 * 7:
            out.append(("low", f"{int(s['uptime_h'] // 24)} din restart hoy ni — ekbar restart dile onek shomossa jay", ""))
    for dsk in (r.get("disk") or []) if isinstance(r.get("disk"), list) else ([r["disk"]] if isinstance(r.get("disk"), dict) else []):
        if dsk.get("size_gb") and dsk.get("free_gb") is not None and dsk["free_gb"] / max(dsk["size_gb"], 1) < 0.1:
            out.append(("high", f"{dsk['DeviceID']} drive-e jayga kom ({dsk['free_gb']} GB khali)", "clean_temp"))
    if isinstance(r.get("disk"), str):                       # Linux df -h
        for ln in r["disk"].splitlines()[1:]:
            p = ln.split()
            if len(p) >= 6 and p[4].endswith("%") and p[4][:-1].isdigit() and int(p[4][:-1]) >= 90:
                out.append(("high", f"{p[5]} prai bhora ({p[4]}, {p[3]} khali)", "clean_temp"))
    if isinstance(r.get("devices"), str) and re.search(r"\bfailed\b", r["devices"]):
        out.append(("medium", "Kichu system service fail korchhe: " + r["devices"].splitlines()[0][:120], ""))
    tg = (r.get("temp_gb") or {}).get("gb") if isinstance(r.get("temp_gb"), dict) else None
    if tg and tg > 1:
        out.append(("medium", f"Temp file {tg} GB", "clean_temp"))
    hl = r.get("disk_health")
    for h in (hl if isinstance(hl, list) else [hl] if hl else []):
        if h and str(h.get("HealthStatus", "Healthy")).lower() in ("warning", "unhealthy", "1", "2"):
            out.append(("critical", f"Disk '{h.get('FriendlyName')}' health: {h.get('HealthStatus')} — data backup nao", "check_disk"))
    dv = r.get("devices")
    for d in (dv if isinstance(dv, list) else [dv] if isinstance(dv, dict) else []):
        out.append(("high", f"Device kaj korchhe na / driver shomossa: {d.get('FriendlyName')} ({d.get('Class')}, {d.get('Status')})", "drivers"))
    df = r.get("defender") or {}
    if df:
        if not df.get("RealTimeProtectionEnabled", True) or not df.get("AntivirusEnabled", True):
            out.append(("critical", "Windows Defender real-time protection bondho", "defender_on"))
        if (df.get("AntivirusSignatureAge") or 0) > 3:
            out.append(("medium", f"Virus definition {df['AntivirusSignatureAge']} din purono", "defender_update"))
        if (df.get("QuickScanAge") or 0) > 7:
            out.append(("low", f"{df['QuickScanAge']} din virus scan hoy ni", "defender_quick"))
    th = r.get("threats")
    for t in (th if isinstance(th, list) else [th] if isinstance(th, dict) else []):
        if t and not t.get("ActionSuccess", True):
            out.append(("critical", f"Virus pawa geche, ekhono shoray ni: {t.get('threat')} ({str(t.get('file'))[:80]})", "defender_remove"))
    fw = r.get("firewall")
    for f in (fw if isinstance(fw, list) else [fw] if fw else []):
        if f and str(f.get("Enabled")).lower() in ("false", "0"):
            out.append(("high", f"Firewall bondho ({f.get('Name')})", "firewall_on"))
    nw = r.get("network") or {}
    if nw:
        if nw.get("ping") is False:
            out.append(("high", "Internet nai (ping fail)", "network_reset"))
        elif nw.get("dns") is False:
            out.append(("high", "Internet ache kintu website-er naam khuje pacche na (DNS)", "flush_dns"))
    bs = r.get("bsod")
    if bs:
        rows = bs if isinstance(bs, list) else [bs]
        codes = sorted({x.get("code") for x in rows if isinstance(x, dict) and x.get("code")})
        out.append(("high", f"Shesh 14 din-e {len(rows)} bar blue screen (crash)" + (f" — code: {', '.join(codes)}" if codes else ""), "sfc"))
    # hardware / boot
    bat = r.get("battery")
    if isinstance(bat, dict) and (bat.get("wear_pct") or 0) >= 30:
        out.append(("medium", f"Battery {bat['wear_pct']}% khoye geche (design-er cheye kom charge dhore) — notun battery lagte pare", ""))
    sm = r.get("smart")
    for d in (sm if isinstance(sm, list) else [sm] if isinstance(sm, dict) else []):
        if d and d.get("temp_c") and d["temp_c"] >= 60:
            out.append(("medium", f"Disk '{d.get('disk')}' gorom ({d['temp_c']}°C)", ""))
        if d and d.get("wear_pct") is not None and d["wear_pct"] >= 80:
            out.append(("high", f"SSD '{d.get('disk')}' {d['wear_pct']}% khoye geche — data backup nao", "check_disk"))
    bt = r.get("boot")
    if isinstance(bt, dict) and (bt.get("boot_sec") or 0) >= 90:
        out.append(("low", f"PC boot hote {bt['boot_sec']} sec lage — startup app komao", "startup_apps"))
    # deep security / hijack
    ho = r.get("hosts")
    if isinstance(ho, dict) and (ho.get("count") or 0) > 0:
        out.append(("high", f"hosts file-e {ho['count']} ta bairer line (website redirect / hijack hote pare) — dekho", "hosts_clean"))
    px = r.get("proxy")
    if isinstance(px, dict) and px.get("enabled") and px.get("server"):
        out.append(("high", f"Proxy set kora ache ({px['server']}) — tumi na korle malware hote pare", "proxy_off"))
    bst = r.get("bad_startup")
    for b in (bst if isinstance(bst, list) else [bst] if isinstance(bst, dict) else []):
        if b:
            out.append(("critical", f"Sondehojonok startup program: {b.get('Name')} ({str(b.get('Command'))[:70]}) — virus hote pare", "startup_apps"))
    snd = r.get("sound")
    for x in (snd if isinstance(snd, list) else []):
        if str(x.get("Status")) not in ("4", "Running"):
            out.append(("high", f"Sound service bondho ({x.get('Name')})", "restart_audio"))
    pr = r.get("printer") or {}
    if isinstance(pr, dict) and pr.get("spooler") and pr["spooler"] != "Running":
        out.append(("medium", "Printer service (Spooler) bondho", "restart_spooler"))
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    return sorted(out, key=lambda x: order[x[0]])


def render(r):
    ps_ = problems(r)
    if not ps_:
        return "✅ Computer-e boro kono shomossa pai ni.\n[[details]]\n" + json.dumps(r, ensure_ascii=False, indent=1, default=str)[:6000]
    icon = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "⚪"}
    head = f"{icon[ps_[0][0]]} {ps_[0][1]}" + (f" (+{len(ps_) - 1} ta aro)" if len(ps_) > 1 else "")
    fix = ps_[0][2]
    lines = [head] + ([f"Thik korte: `pc fix {fix}` — {FIXES[fix]['what']}"] if fix in FIXES else [])
    lines += ["[[details]]"] + [f"{icon[s]} {t}" + (f"  → `pc fix {f}`" if f in FIXES else "") for s, t, f in ps_]
    lines.append("\n" + json.dumps(r, ensure_ascii=False, indent=1, default=str)[:5000])
    return "\n".join(lines)


# ====================================================================== fixes
FIXES = {
    "clean_temp": {"what": "Temp / cache file muche jayga khali kore (tomar file na)", "admin": False,
                   "win": "Get-ChildItem $env:TEMP -Recurse -Force -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue; 'temp file muchhe dilam (Recycle Bin chhuini)'",
                   "linux": "rm -rf ~/.cache/thumbnails/* /tmp/$USER-* 2>/dev/null; du -sh ~/.cache 2>/dev/null"},
    "flush_dns": {"what": "DNS cache muche (website khule na kintu internet ache)", "admin": False, "win": "ipconfig /flushdns",
                  "linux": "resolvectl flush-caches 2>/dev/null || echo 'systemd-resolved nai'"},
    "network_reset": {"rp": True, "what": "Network setting reset (Winsock + IP) — restart lagbe", "admin": True,
                      "win": "netsh winsock reset; netsh int ip reset; ipconfig /release; ipconfig /renew; ipconfig /flushdns; 'Restart korle network thik hobe'",
                      "linux": "nmcli networking off && sleep 2 && nmcli networking on"},
    "restart_audio": {"what": "Sound service abar chalu (awaz ashe na)", "admin": True,
                      "win": "Restart-Service AudioEndpointBuilder -Force; Restart-Service Audiosrv -Force; Get-Service Audiosrv",
                      "linux": "systemctl --user restart pipewire pipewire-pulse wireplumber 2>/dev/null || pulseaudio -k"},
    "restart_spooler": {"what": "Printer service abar chalu + atke thaka print muche", "admin": True,
                        "win": "Stop-Service Spooler -Force; Remove-Item \"$env:SystemRoot\\System32\\spool\\PRINTERS\\*\" -Force -ErrorAction SilentlyContinue; Start-Service Spooler; Get-Service Spooler",
                        "linux": None},
    "restart_explorer": {"what": "Taskbar / Start menu atke gele Explorer abar chalu", "admin": False,
                         "win": "Stop-Process -Name explorer -Force; Start-Sleep 2; if(-not (Get-Process explorer -EA SilentlyContinue)){Start-Process explorer}; 'explorer restarted'",
                         "linux": None},
    "sfc": {"rp": True, "what": "Windows-er nosto system file thik kore (sfc /scannow, 10-20 min)", "admin": True, "win": "sfc /scannow", "linux": None},
    "dism": {"rp": True, "what": "Windows image repair (DISM RestoreHealth, 15-30 min, internet lage)", "admin": True,
             "win": "DISM /Online /Cleanup-Image /RestoreHealth", "linux": None},
    "check_disk": {"what": "Disk-e error khoje (chkdsk online scan, data muche na)", "admin": True, "win": "chkdsk C: /scan", "linux": None},
    "drivers": {"rp": True, "what": "Hardware abar scan kore driver lagay + Windows Update-er driver page khole", "admin": True,
                "win": "pnputil /scan-devices; Start-Process 'ms-settings:windowsupdate-optionalupdates'; Get-PnpDevice -PresentOnly | Where-Object { $_.Status -ne 'OK' -and $_.Status -ne 'Unknown' } | Select-Object FriendlyName,Status",
                "linux": None},
    "windows_update": {"what": "Windows Update check shuru (security + driver update)", "admin": False,
                       "win": "Start-Process 'ms-settings:windowsupdate-action'; 'Windows Update khulechi, check cholchhe'", "linux": None},
    "defender_update": {"what": "Virus definition update", "admin": False, "win": "Update-MpSignature; (Get-MpComputerStatus).AntivirusSignatureLastUpdated",
                        "linux": "freshclam 2>&1 | tail -3"},
    "defender_quick": {"what": "Virus quick scan (5-15 min)", "admin": False,
                       "win": "Start-MpScan -ScanType QuickScan; Get-MpThreatDetection | Select-Object -First 5 ThreatID,ActionSuccess,Resources",
                       "linux": "clamscan -r --infected ~ 2>&1 | tail -15"},
    "defender_full": {"what": "Puro computer virus scan (1-3 ghonta)", "admin": False, "win": "Start-MpScan -ScanType FullScan; Get-MpThreatDetection | Select-Object -First 10 ThreatID,ActionSuccess,Resources",
                      "linux": None},
    "defender_offline": {"what": "Defender Offline scan (restart kore boot-er age scan — lukano virus-er jonno)", "admin": True,
                         "win": "Start-MpWDOScan", "linux": None},
    "defender_remove": {"rp": True, "what": "Pawa virus gulo Defender diye shoray / quarantine kore", "admin": True,
                        "win": "Remove-MpThreat; Get-MpThreatDetection | Select-Object -First 5 ThreatID,ActionSuccess", "linux": None},
    "defender_on": {"what": "Windows Defender real-time protection abar chalu", "admin": True,
                    "win": "Set-MpPreference -DisableRealtimeMonitoring $false; (Get-MpComputerStatus).RealTimeProtectionEnabled", "linux": None},
    "firewall_on": {"what": "Windows Firewall abar chalu", "admin": True,
                    "win": "Set-NetFirewallProfile -Profile Domain,Public,Private -Enabled True; Get-NetFirewallProfile | Select-Object Name,Enabled", "linux": None},
    "restore_on": {"what": "System Restore (restore point) chalu kore — jate DreamOS fix-er age undo point rakhte pare", "admin": True,
                   "win": "Enable-ComputerRestore -Drive ($env:SystemDrive + '\\'); 'System Restore chalu'", "linux": None},
    "show_top": {"what": "Kon program beshi RAM / CPU khacche dekhay (bondho kore na)", "admin": False,
                 "win": "Get-Process | Sort-Object CPU -Descending | Select-Object -First 10 Name,@{n='CPU_s';e={[math]::Round($_.CPU)}},@{n='RAM_MB';e={[math]::Round($_.WorkingSet64/1MB)}} | Format-Table -AutoSize | Out-String",
                 "linux": "ps -eo comm,%cpu,%mem --sort=-%cpu | head -11"},
    "startup_apps": {"what": "Startup app-er list dekhay + Settings → Startup page khole (tumi toggle kore bondho/chalu koro — reversible)", "admin": False,
                     "win": "Get-CimInstance Win32_StartupCommand | Select-Object Name,Command | Format-Table -AutoSize | Out-String; Start-Process 'ms-settings:startupapps'; 'Startup app settings khulechi'",
                     "linux": "ls ~/.config/autostart/ 2>/dev/null; gnome-session-properties 2>/dev/null &"},
    "proxy_off": {"what": "Lukano/hijack proxy bondho kore (tumi proxy use na korle) — reversible", "admin": False,
                  "win": "Set-ItemProperty 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Internet Settings' ProxyEnable 0; 'Proxy bondho korechi'", "linux": None},
    "hosts_clean": {"rp": True, "what": "hosts file-er backup niye bairer (hijack) line gulo muche (localhost thake)", "admin": True,
                    "win": "$h=\"$env:SystemRoot\\System32\\drivers\\etc\\hosts\"; Copy-Item $h \"$h.dreamos-bak\" -Force; "
                           "(Get-Content $h) | Where-Object { $_ -match '^\\s*#' -or $_ -match '^\\s*(127\\.0\\.0\\.1|::1)\\b' -or $_ -notmatch '\\S' } | Set-Content $h; "
                           "'hosts clean (backup: hosts.dreamos-bak)'", "linux": None},
}


def fix(ctx, fix_id):
    f = FIXES.get((fix_id or "").strip())
    if not f:
        return "Ei naam-e kono fix nai. Fix list: " + ", ".join(FIXES)
    cmd = f.get("win" if WIN else "linux")
    if not cmd:
        return f"'{fix_id}' ei computer-e (Linux/Mac) nai."
    if not ctx.need("pc.fix", fix_id, f"Computer thik korar kaj: {f['what']}" + (" — Windows admin 'Yes' chaibe (UAC)" if f["admin"] and WIN else "")):
        return "DENIED"
    if WIN:
        code, out = elevated_ps(safety_prefix(fix_id) + cmd) if f["admin"] else ps(cmd, 3600)
    else:
        code, out = _run(["bash", "-c", cmd], 3600)
    ok = code == 0 and not re.search(r"(access is denied|requires elevation|not recognized)", out, re.I)
    note = safety_note(out) if (WIN and f.get("rp")) else ""
    return (f"✅ {f['what']} — hoye geche." if ok else f"⚠️ {f['what']} — puro hoy ni.") + (f"\n{note}" if note else "") + "\n[[details]]\n" + out[-4000:]


RP_PS = ("try { Checkpoint-Computer -Description 'DreamOS before FIXID' -RestorePointType MODIFY_SETTINGS -ErrorAction Stop -WarningAction SilentlyContinue } "
         "catch { 'RP_ERR: ' + $_.Exception.Message }\n"
         "$rp = Get-ComputerRestorePoint -ErrorAction SilentlyContinue | Sort-Object SequenceNumber -Descending | Select-Object -First 1\n"
         "if ($rp) { $t = [Management.ManagementDateTimeConverter]::ToDateTime($rp.CreationTime); "
         "if ($t -gt (Get-Date).AddDays(-1)) { 'RP_OK: ' + $t.ToString('yyyy-MM-dd HH:mm') } else { 'RP_NONE' } } else { 'RP_NONE' }\n")
DRIVER_BACKUP_PS = ("$db = Join-Path $env:USERPROFILE ('DreamOS-driver-backup\\' + (Get-Date -Format 'yyyyMMdd-HHmm')); "
                    "New-Item -ItemType Directory -Force -Path $db | Out-Null; "
                    "try { Export-WindowsDriver -Online -Destination $db -ErrorAction Stop | Out-Null; 'DRV_BACKUP: ' + $db } catch { 'DRV_BACKUP_ERR: ' + $_.Exception.Message }\n")


def safety_prefix(fix_id):
    """Before a risky admin fix: a Windows restore point (undo with `pc undo`), and a driver backup before driver changes."""
    f = FIXES.get(fix_id) or {}
    pre = RP_PS.replace("FIXID", re.sub(r"[^\w]", "", fix_id)) if f.get("rp") else ""
    if fix_id == "drivers":
        pre += DRIVER_BACKUP_PS
    return pre


def safety_note(out):
    m = re.search(r"RP_OK: ([\d\- :]+)", out or "")
    lines = [f"↩️ Restore point ache ({m.group(1).strip()}) — kichu gondogol hole `pc undo`." if m else
             "⚠️ Restore point banano gelo na (System Restore bondho thakte pare) — chalu korte `pc fix restore_on`."]
    d = re.search(r"DRV_BACKUP: (.+)", out or "")
    if d:
        lines.append(f"💾 Purono driver-er backup: {d.group(1).strip()}")
    return "\n".join(lines)


# ====================================================================== health score, history, watch
WEIGHT = {"critical": 30, "high": 15, "medium": 6, "low": 2}
MAIN_AREAS = ("system", "disk", "defender", "network")


def score(probs):
    return max(0, 100 - sum(WEIGHT[p[0]] for p in probs))


def has_data(r):
    """A check that could not read anything (PowerShell blocked, etc.) must not count as a healthy 100."""
    def full(v):
        if isinstance(v, dict):
            return any(full(x) for x in v.values())
        return v not in (None, "", [], {})
    return any(full(r.get(k)) for k in MAIN_AREAS)


def _key(text):
    return re.sub(r"[\d.,%]+", "#", text)[:70]


def history():
    from . import db
    try:
        return json.loads(db.get_setting("pc_health") or "[]")
    except Exception:
        return []


def record(r, probs=None):
    """Save one health point (only for full checks that really read the PC)."""
    from . import db
    if not has_data(r):
        return None
    probs = problems(r) if probs is None else probs
    pt = {"ts": int(time.time()), "score": score(probs), "keys": [_key(p[1]) for p in probs if p[0] in ("critical", "high")],
          "top": probs[0][1] if probs else ""}
    h = (history() + [pt])[-120:]
    db.set_setting("pc_health", json.dumps(h, ensure_ascii=False))
    return pt


def startup_names(r):
    st = r.get("startup")
    rows = st if isinstance(st, list) else ([st] if isinstance(st, dict) else [])
    return sorted({str(x.get("Name")) for x in rows if x and x.get("Name")})


def watch(notify=None):
    """Background health scan (read-only). Alerts only on what is NEW: a new serious problem, a big score drop, or a program
    that added itself to startup since the last scan."""
    from . import db
    r = check("all")
    if not has_data(r):
        return "PC Doctor watch: computer theke kichu pora gelo na"
    probs = problems(r)
    prev = (history() or [None])[-1]
    pt = record(r, probs)
    alerts = []
    sev = {_key(t): (s, t) for s, t, _ in probs if s in ("critical", "high")}
    for k, (s, t) in sev.items():
        if not prev or k not in prev.get("keys", []):
            alerts.append(("🔴 " if s == "critical" else "🟠 ") + t)
    if prev and prev["score"] - pt["score"] >= 15:
        alerts.append(f"📉 Health {prev['score']} → {pt['score']}")
    names = startup_names(r)
    seen = db.get_setting("pc_startup_seen")
    if names:
        if seen is not None:
            new = [n for n in names if n not in json.loads(seen or "[]")]
            if new:
                alerts.append("🆕 Notun program nijei startup-e boshechhe: " + ", ".join(new[:5]) + " — chena na hole bolo, check kori")
        db.set_setting("pc_startup_seen", json.dumps(names))
    if alerts and notify:
        notify(f"🩺 PC Doctor: Health {pt['score']}/100", "\n".join(alerts[:6]) + "\nDreamOS-e `pc check` likho.")
    return f"Health {pt['score']}/100" + ("" if not alerts else " — " + "; ".join(alerts))


_watch_busy = [False]


def tick(notify, now=None):
    """Called by the scheduler every 30 s: runs watch() every N hours (default 6) while 'pc watch' is on (default on)."""
    from . import db
    import threading
    if (db.get_setting("pc_watch") or "on") != "on" or _watch_busy[0]:
        return False
    try:
        hours = max(1, int(db.get_setting("pc_watch_hours") or 6))
    except ValueError:
        hours = 6
    t = time.time() if now is None else now
    if t - float(db.get_setting("pc_watch_last") or 0) < hours * 3600:
        return False
    db.set_setting("pc_watch_last", str(int(t)))
    _watch_busy[0] = True

    def go():
        try:
            watch(notify)
        except Exception:
            pass
        finally:
            _watch_busy[0] = False
    threading.Thread(target=go, daemon=True).start()
    return True


def health_text():
    h = history()
    if not h:
        return "Ekhono health score nai. `pc check` chalao (proti 6 ghontay DreamOS nijeo dekhe)."
    last = h[-1]
    trend = " → ".join(str(p["score"]) for p in h[-8:])
    when = time.strftime("%d %b %H:%M", time.localtime(last["ts"]))
    return (f"🩺 Health {last['score']}/100 ({when})" + (f" — {last['top']}" if last.get("top") else "") +
            f"\n[[details]]\nShesh {min(8, len(h))} bar: {trend}\nPahara: {'chalu' if health_watch_on() else 'bondho'} (`pc watch on/off`)")


def health_watch_on():
    from . import db
    return (db.get_setting("pc_watch") or "on") == "on"


# ====================================================================== self-test (is PC Doctor really working on THIS computer?)
WIN_PROBES = [
    ("PowerShell", "$PSVersionTable.PSVersion.ToString()"),
    ("Windows info", "(Get-CimInstance Win32_OperatingSystem).Caption"),
    ("Disk", "(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Measure-Object).Count"),
    ("Disk health", "(Get-PhysicalDisk | Measure-Object).Count"),
    ("Device / driver list", "(Get-PnpDevice -PresentOnly | Measure-Object).Count"),
    ("Windows Defender", "(Get-MpComputerStatus).AMServiceEnabled"),
    ("Firewall", "(Get-NetFirewallProfile | Measure-Object).Count"),
    ("Network adapter", "(Get-NetAdapter | Measure-Object).Count"),
    ("Event log", "(Get-WinEvent -LogName System -MaxEvents 1).Id"),
    ("Sound service", "(Get-Service Audiosrv).Status"),
    ("Printer service", "(Get-Service Spooler).Status"),
    ("Startup list", "(Get-CimInstance Win32_StartupCommand | Measure-Object).Count"),
]
LINUX_PROBES = [("Disk", "df -h / | tail -1"), ("Memory", "free -m | head -2 | tail -1"), ("Event log", "journalctl -n 1 --no-pager 2>&1 | tail -1"),
                ("Services", "systemctl --version 2>&1 | head -1"), ("Flatpak (software)", "flatpak --version")]


def selftest():
    """Read-only: tries every kind of check on this computer and says which ones work. Changes nothing."""
    from . import db
    rows = []
    for name, cmd in (WIN_PROBES if WIN else LINUX_PROBES):
        t0 = time.time()
        code, out = ps(cmd, 60) if WIN else _run(["bash", "-c", cmd], 60)
        val = (out or "").strip().splitlines()[0][:80] if (out or "").strip() else ""
        ok = code == 0 and bool(val) and not re.search(r"(not recognized|is not|cannot|error|denied|not found|command not found)", out or "", re.I)
        rows.append({"check": name, "ok": ok, "value": val, "ms": int((time.time() - t0) * 1000)})
    if WIN:
        code, out = _run(["winget", "--version"], 30)
        rows.append({"check": "winget (software install)", "ok": code == 0, "value": (out or "").strip()[:40], "ms": 0})
    r = check("all")
    pt = record(r)
    good = sum(1 for x in rows if x["ok"])
    rep = {"ts": int(time.time()), "platform": plat(), "rows": rows, "score": pt["score"] if pt else None}
    try:
        (db.DATA / "pcdoctor_selftest.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1))
    except Exception:
        pass
    head = ("✅" if good == len(rows) else "⚠️") + f" PC Doctor test: {good}/{len(rows)} check ei computer-e kaj korchhe" + (
        f" · Health {pt['score']}/100" if pt else " · health pora gelo na")
    bad = [x["check"] for x in rows if not x["ok"]]
    lines = [head] + ([f"Kaj korchhe na: {', '.join(bad)}"] if bad else []) + ["[[details]]"]
    lines += [f"{'✅' if x['ok'] else '❌'} {x['check']}: {x['value'] or '—'} ({x['ms']} ms)" for x in rows]
    lines.append("\nKichu bodlay ni (shudhu porechi). Report: data/pcdoctor_selftest.json")
    return "\n".join(lines)


def undo(ctx):
    """Open Windows' own System Restore window; the user picks the 'DreamOS before …' point there."""
    if not WIN:
        return "System Restore shudhu Windows-e."
    if not ctx.need("pc.open", "pc", "Windows System Restore window kholbe (tumi restore point bachhai korbe)"):
        return "DENIED"
    try:
        subprocess.Popen(["rstrui.exe"], creationflags=0x08000000)
    except Exception as ex:
        return f"System Restore khulte parlam na: {str(ex)[:120]}"
    return "✅ System Restore khulechi — 'DreamOS before …' naam-er point bachhai kore Next chapo (PC restart hobe, tomar file thakbe)."


# ====================================================================== software
def parse_winget_table(text):
    """winget search / list output -> [{name, id, version, source}] (fixed-width table)."""
    lines = [ln.rstrip("\r") for ln in (text or "").splitlines()]
    hi = next((i for i, ln in enumerate(lines) if re.match(r"^\s*Name\s+Id\s+Version", ln)), None)
    if hi is None:
        return []
    head = lines[hi]
    cols = [(m.group(0).strip(), m.start()) for m in re.finditer(r"\S+", head)]
    out = []
    for ln in lines[hi + 1:]:
        if not ln.strip() or set(ln.strip()) <= set("-─"):
            continue
        row = {}
        for i, (name, start) in enumerate(cols):
            end = cols[i + 1][1] if i + 1 < len(cols) else len(ln)
            row[name.lower()] = ln[start:end].strip()
        if row.get("id"):
            out.append({"name": row.get("name", ""), "id": row["id"], "version": row.get("version", ""), "source": row.get("source", "")})
    return out


def search_software(name):
    name = re.sub(r"[^\w .+-]", "", name or "")[:60].strip()
    if not name:
        return []
    words = name.split()
    for n in range(len(words), 0, -1):           # "zoom installer niye" → "zoom installer" → "zoom"
        rows = _search_once(" ".join(words[:n]))
        if rows:
            return rows
    return []


def _search_once(name):
    if WIN and shutil.which("winget"):
        code, out = _run(["winget", "search", name, "--accept-source-agreements", "--disable-interactivity"], 90)
        return parse_winget_table(out)[:12]
    if shutil.which("flatpak"):
        code, out = _run(["flatpak", "search", "--columns=name,application,version", name], 60)
        rows = []
        for ln in out.splitlines()[:12]:
            p = ln.split("\t")
            if len(p) >= 2 and "." in p[1]:
                rows.append({"name": p[0], "id": p[1], "version": p[2] if len(p) > 2 else "", "source": "flathub"})
        return rows
    return []


def install_software(ctx, name, pkg_id=None):
    if not pkg_id:
        rows = search_software(name)
        if not rows:
            return (f"'{name}' winget / Store-e pai ni." if WIN else f"'{name}' flatpak-e pai ni.") + " Official website theke namate hobe — agent browser-e download page khule dibe."
        q = name.lower().strip()
        exact = [r for r in rows if r["name"].lower() == q and r["source"].lower() != "msstore"]
        near = [r for r in rows if q in r["name"].lower()]
        pick = exact[0] if len(exact) == 1 else (near[0] if len(near) == 1 else (rows[0] if len(rows) == 1 else None))
        if not pick:                                   # several look alike → the user (or the agent) picks the right one
            return "CHOOSE: kon ta? (id diye abar dao)\n" + "\n".join(f"- {r['name']} | id={r['id']} | {r['version']} | {r['source']}" for r in rows[:8])
        pkg_id, name = pick["id"], pick["name"]
    if not re.fullmatch(r"[\w.+\-]{2,120}", pkg_id):
        return "package id thik na"
    if not ctx.need("pc.install", pkg_id, f"Software install: {name} ({pkg_id}) — official source (winget / Microsoft Store). Installer UAC chaile 'Yes' dite hobe."):
        return "DENIED"
    if WIN:
        code, out = _run(["winget", "install", "--id", pkg_id, "--exact", "--silent", "--accept-package-agreements", "--accept-source-agreements",
                          "--disable-interactivity"], 1800)
        ok = code == 0 or re.search(r"Successfully installed|already installed", out, re.I)
    elif shutil.which("flatpak"):
        code, out = _run(["flatpak", "install", "--user", "-y", "flathub", pkg_id], 1800)
        ok = code == 0
    else:
        return f"Ei Linux-e flatpak nai. Terminal-e nije chalao: sudo apt install {re.sub(r'[^a-z0-9.+-]', '', name.lower())}"
    return (f"✅ {name} install hoye geche." if ok else f"⚠️ {name} install hoy ni.") + "\n[[details]]\n" + out[-3000:]


def uninstall_software(ctx, pkg_id):
    if not re.fullmatch(r"[\w.+\- ]{2,120}", pkg_id or ""):
        return "package id / naam dao"
    if not ctx.need("pc.install", "uninstall:" + pkg_id, f"Software UNINSTALL: {pkg_id}"):
        return "DENIED"
    if WIN:
        code, out = _run(["winget", "uninstall", "--id", pkg_id, "--silent", "--accept-source-agreements", "--disable-interactivity"], 900)
    else:
        code, out = _run(["flatpak", "uninstall", "--user", "-y", pkg_id], 900)
    return ("✅ Uninstall hoye geche." if code == 0 else "⚠️ Uninstall hoy ni.") + "\n[[details]]\n" + out[-2000:]


def upgrade_all(ctx):
    if not ctx.need("pc.install", "upgrade-all", "Shob installed software update (winget upgrade --all)"):
        return "DENIED"
    if WIN:
        code, out = _run(["winget", "upgrade", "--all", "--silent", "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity"], 3600)
    else:
        code, out = _run(["flatpak", "update", "--user", "-y"], 3600)
    return ("✅ Software update hoye geche." if code == 0 else "⚠️ Kichu update hoy ni.") + "\n[[details]]\n" + out[-3000:]


# ---- app backup / restore (move your software list to a new PC) + new-PC essentials ----
ESSENTIALS = [  # sensible defaults, all free, official winget ids
    ("Google Chrome", "Google.Chrome"), ("7-Zip", "7zip.7zip"), ("VLC", "VideoLAN.VLC"), ("Adobe Acrobat Reader", "Adobe.Acrobat.Reader.64-bit"),
    ("Notepad++", "Notepad++.Notepad++"), ("VS Code", "Microsoft.VisualStudioCode"), ("PowerToys", "Microsoft.PowerToys"),
    ("WhatsApp", "9NKSQGP7F2NH"), ("Zoom", "Zoom.Zoom"), ("AnyDesk", "AnyDeskSoftwareGmbH.AnyDesk"),
]


def _apps_dir():
    base = Path.home() / ("Documents" if (Path.home() / "Documents").is_dir() else "")
    return base if base.is_dir() else Path.home()


def apps_backup(ctx):
    """Save the installed-app list to a file, to reinstall on a new PC. Read-only (no permission needed)."""
    if not (WIN and shutil.which("winget")):
        return "App backup ekhon shudhu Windows-e (winget diye)."
    f = _apps_dir() / f"dreamos-apps-{time.strftime('%Y%m%d')}.json"
    code, out = _run(["winget", "export", "-o", str(f), "--accept-source-agreements"], 300)
    if code != 0 and not f.is_file():
        return "⚠️ App list backup hoy ni.\n[[details]]\n" + out[-2000:]
    try:
        n = len(json.loads(f.read_text()).get("Sources", [{}])[0].get("Packages", []))
    except Exception:
        n = "?"
    return f"✅ {n} ta app-er list save korechi: {f}\nNotun PC-te niye `apps restore {f.name}` dile shob abar install hobe."


def apps_restore(ctx, path):
    p = Path(path).expanduser()
    if not p.is_file():
        for c in (_apps_dir() / path, Path.home() / path):
            if c.is_file():
                p = c
                break
    if not p.is_file():
        return f"'{path}' file ta pelam na. Age `apps backup` diye list banao, ba thik path dao."
    if not ctx.need("pc.install", "apps-restore", f"Backup list ({p.name}) theke shob app install korbe (official winget source)"):
        return "DENIED"
    code, out = _run(["winget", "import", "-i", str(p), "--accept-package-agreements", "--accept-source-agreements", "--ignore-unavailable", "--disable-interactivity"], 3600)
    return ("✅ Backup theke app install hoye geche." if code == 0 else "⚠️ Kichu app install hoy ni (baki gula hoyeche).") + "\n[[details]]\n" + out[-3000:]


def new_pc_setup(ctx):
    """Install a default set of essential free apps on a fresh PC (one approval covers the batch)."""
    if not (WIN and shutil.which("winget")):
        return "New-PC setup ekhon shudhu Windows-e (winget diye). Linux-e Flathub theke ekta ekta kore install koro."
    names = ", ".join(n for n, _ in ESSENTIALS)
    if not ctx.need("pc.install", "new-pc-setup", f"Notun PC-r jonno {len(ESSENTIALS)} ta joruri free app install korbe: {names}"):
        return "DENIED"
    done, fail = [], []
    for name, pid in ESSENTIALS:
        code, out = _run(["winget", "install", "--id", pid, "--exact", "--silent", "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity"], 900)
        (done if (code == 0 or re.search(r"Successfully installed|already installed", out, re.I)) else fail).append(name)
    return (f"✅ Notun PC setup: {len(done)}/{len(ESSENTIALS)} app install hoyeche." +
            (f"\nHoyeche: {', '.join(done)}" if done else "") + (f"\n⚠️ Hoy ni: {', '.join(fail)}" if fail else ""))


# ---- internet speed test (read-only) ----
def speedtest(down_bytes=20_000_000):
    """Measure latency + download speed by fetching a fixed-size file from Cloudflare's speed endpoint. Changes nothing."""
    import socket
    import time as _t
    import urllib.request
    lat = []
    for _ in range(3):
        t0 = _t.time()
        try:
            socket.create_connection(("1.1.1.1", 443), 4).close()
            lat.append((_t.time() - t0) * 1000)
        except OSError:
            pass
    latency = round(sum(lat) / len(lat)) if lat else None
    jitter = round(max(lat) - min(lat)) if len(lat) > 1 else None
    mbps, n = None, 0
    try:
        t0 = _t.time()
        req = urllib.request.Request(f"https://speed.cloudflare.com/__down?bytes={down_bytes}", headers={"User-Agent": "DreamOS"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            while True:
                b = resp.read(65536)
                if not b or _t.time() - t0 > 15:
                    break
                n += len(b)
        dt = _t.time() - t0
        mbps = round((n * 8) / dt / 1_000_000, 1) if dt > 0 and n else None
    except Exception as ex:
        return (f"⚠️ Download test hoy ni ({str(ex)[:80]})." + (f" Latency {latency} ms." if latency is not None else " Internet-o pacchi na.")) + \
               "\n[[details]]\nDownload-er jonno speed.cloudflare.com dorkar — firewall / net somossa thakle hoy na."
    head = (f"⬇️ Download ~{mbps} Mbps" if mbps else "⬇️ Download mapa gelo na") + (f" · ⏱ latency {latency} ms" if latency is not None else "") + (f" · jitter {jitter} ms" if jitter is not None else "")
    tips = []
    if mbps is not None and mbps < 5:
        tips.append("Speed onek kom — router restart, wifi-r kache jao, ba ISP-ke bolo.")
    if latency and latency > 150:
        tips.append("Latency beshi — wifi-r bodle cable, ba router-er kache.")
    return head + ("\n" + " ".join(tips) if tips else "") + f"\n[[details]]\n{n/1_000_000:.0f} MB download kore mapa holo (Cloudflare)."


# ---- blue-screen (BSOD) detail: which driver caused it ----
_DBG_PATHS = [r"C:\Program Files (x86)\Windows Kits\10\Debuggers\x64\cdb.exe",
              r"C:\Program Files\Windows Kits\10\Debuggers\x64\cdb.exe"]


def _debugger():
    return shutil.which("cdb") or shutil.which("kd") or next((p for p in _DBG_PATHS if Path(p).is_file()), None)


def crash_detail():
    """List recent crash dumps and, if the Windows debugger is present, name the driver that caused the latest blue screen."""
    if not WIN:
        return "Blue screen detail shudhu Windows-e."
    dumps = ps_json("Get-ChildItem \"$env:SystemRoot\\Minidump\\*.dmp\" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | "
                    "Select-Object -First 6 FullName,@{n='when';e={$_.LastWriteTime.ToString('yyyy-MM-dd HH:mm')}}")
    rows = dumps if isinstance(dumps, list) else ([dumps] if isinstance(dumps, dict) else [])
    bsod = (check("crash") or {}).get("bsod")
    bs = bsod if isinstance(bsod, list) else ([bsod] if isinstance(bsod, dict) else [])
    codes = sorted({x.get("code") for x in bs if isinstance(x, dict) and x.get("code")})
    if not rows:
        return "✅ Kono blue screen dump pai ni (shesh dinte crash hoy ni)." + (f"\nEvent log code: {', '.join(codes)}" if codes else "")
    head = f"🟠 {len(rows)} ta crash dump pawa gelo" + (f" · code: {', '.join(codes)}" if codes else "")
    dbg = _debugger()
    driver = ""
    if dbg:
        latest = rows[0].get("FullName")
        code, out = _run([dbg, "-z", latest, "-c", "!analyze -v; q"], 180)
        m = re.search(r"(?:MODULE_NAME|IMAGE_NAME|FAILURE_BUCKET_ID)[:=]\s*([^\s,]+)", out or "")
        fb = re.search(r"IMAGE_NAME:\s*([^\s]+)", out or "")
        driver = (fb or m).group(1) if (fb or m) else ""
    lines = [head]
    if driver:
        lines.append(f"🔎 Shesh crash-er jonno dayi mone hocche: **{driver}** — ei driver/software update ba reinstall koro (`pc fix drivers`).")
    elif dbg:
        lines.append("Debugger choleche kintu driver-er naam ber kora gelo na — dump ta jotil.")
    else:
        lines.append("Exact driver-er naam ber korte Windows Debugging Tools lage (install nei). Ekhon code + dump dilam; chaile install kore dei: "
                     "`install: Windows SDK` (Debugging Tools), tarpor abar `pc crash`.")
    lines += ["[[details]]"] + [f"• {r.get('when')} — {r.get('FullName')}" for r in rows]
    return "\n".join(lines)


# ---- error screenshot -> official fix (used by the agent route when the owner sends a PC-error screenshot) ----
def error_fix_goal(text, description):
    return ("The owner sent a SCREENSHOT of a computer / Windows error and wants it fixed.\n"
            f"What the screenshot shows: {description or '(could not read it — ask the owner to describe the error)'}\n"
            f"Owner's words: {text}\n\n"
            "Do this: 1) State the error and its code in plain Banglish. 2) web_search for the OFFICIAL fix (prefer Microsoft / the real vendor, "
            "not random blogs) and read it with fetch_url. 3) If it matches a safe PC Doctor action, run pc_check to confirm and pc_fix to fix it "
            "(each asks the owner first; admin fixes go through Windows UAC). 4) If it needs steps the owner must do by hand, give the exact clicks. "
            "Never disable Defender/firewall, never edit the registry blindly, never download from an unofficial site. Be honest about what you could not do.")


# ====================================================================== commands
PC_RX = re.compile(r"(computer|pc|laptop|কম্পিউটার|ল্যাপটপ|windows).{0,40}(slow|hang|virus|গরম|স্লো|হ্যাং|restart|crash|blue screen)|"
                   r"\b(virus|malware|ভাইরাস|driver|ড্রাইভার|bsod|blue screen|defender|antivirus)\b|"
                   r"(awaz|sound|audio|আওয়াজ|সাউন্ড|internet|wifi|wi-fi|ইন্টারনেট|printer|প্রিন্টার|mouse|keyboard|bluetooth|speaker|headphone|mic)\b.{0,25}"
                   r"(ashe na|ase na|cholche na|kaj kore na|asche na|আসে না|চলছে না|কাজ করে না|nai|pacche na|dhorche na)|\b(c|d|e)\s?drive\b.{0,20}(full|bhore|jayga)", re.I)


def detect(text):
    t = text.strip()
    if re.match(r"^\s*(pc|computer)\s*(doctor\s*)?(self\s*-?test|test)\s*$", t, re.I):
        return ("pc_selftest",)
    if re.match(r"^\s*(pc|computer)\s*(health|helth|score)\s*$", t, re.I):
        return ("pc_health",)
    m = re.match(r"^\s*pc\s*watch\s+(on|off|chalu|bondho)\s*$", t, re.I)
    if m:
        return ("pc_watch", m.group(1).lower() in ("on", "chalu"))
    if re.match(r"^\s*(pc\s*undo|restore\s*point\s*(e|a)?\s*ferot\s*(jao|nao)?|system\s*restore\s*(kholo|koro)?)\s*$", t, re.I):
        return ("pc_undo",)
    if re.match(r"^\s*(pc|computer|kompiuter|কম্পিউটার)\s*(check|doctor|scan|dekho|চেক)\s*(\w+)?\s*$", t, re.I):
        m = re.match(r".*(check|doctor|scan|dekho|চেক)\s*(\w+)?\s*$", t, re.I)
        return ("pc_check", (m.group(2) or "all").lower())
    m = re.match(r"^\s*pc\s+fix\s+([a-z_]+)\s*$", t, re.I)
    if m:
        return ("pc_fix", m.group(1).lower())
    m = re.match(r"^\s*install\s*[:\-]?\s*(.{2,60})$", t, re.I) or re.match(r"^\s*([\w.+\-]+(?:\s[\w.+\-]+){0,2}?)\s+(?:install|instal)\s*(?:kore dao|koro|kro|করে দাও|করো)?\s*$", t, re.I)
    if m and not re.search(r"\b(npm|pip|pip3|composer|apt|yarn|pnpm|brew|plugin|theme|package|packages|dependenc\w*|requirements|wordpress|wp|extension|module)\b", m.group(1), re.I):
        return ("pc_install", m.group(1).strip())
    if re.match(r"^\s*(software|app)s?\s+(update|upgrade)\s*(koro|kore dao)?\s*$", t, re.I):
        return ("pc_upgrade",)
    if re.match(r"^\s*(apps?|software)\s+(backup|export|list save)\s*$", t, re.I):
        return ("pc_apps_backup",)
    m = re.match(r"^\s*(?:apps?|software)\s+(?:restore|import)\s*[:\-]?\s*(\S.+)$", t, re.I)
    if m:
        return ("pc_apps_restore", m.group(1).strip())
    if re.match(r"^\s*(new\s*pc\s*setup|notun\s*pc\s*setup|essential\s*apps?(\s*install)?)\s*$", t, re.I):
        return ("pc_new_setup",)
    if re.match(r"^\s*(pc\s*)?(speed\s*test|speedtest|net\s*speed|internet\s*speed|speed\s*check)\s*$", t, re.I):
        return ("pc_speedtest",)
    if re.match(r"^\s*(pc\s*)?(crash|bsod|blue\s*screen)(\s*(detail|dekho|kano|why|driver))?\s*$", t, re.I):
        return ("pc_crash",)
    return None


def dispatch(ctx, intent):
    k = intent[0]
    if k == "pc_check":
        r = check(intent[1])
        pt = record(r) if intent[1] == "all" else None
        out = render(r)
        return out.replace("\n", f" · Health {pt['score']}/100\n", 1) if pt else out
    if k == "pc_selftest":
        return selftest()
    if k == "pc_health":
        return health_text()
    if k == "pc_watch":
        from . import db
        db.set_setting("pc_watch", "on" if intent[1] else "off")
        return ("✅ PC pahara chalu — proti 6 ghontay nijei check korbe, notun shomossa / notun startup program pele phone-e janabe."
                if intent[1] else "⏹ PC pahara bondho.")
    if k == "pc_undo":
        return undo(ctx)
    if k == "pc_fix":
        return fix(ctx, intent[1])
    if k == "pc_install":
        r = install_software(ctx, intent[1])
        if r.startswith("CHOOSE:"):
            choice = ctx.ask_input(r.split("\n", 1)[1] + "\n\nKon ta install korbo? id likho (ba 'na').", "")
            if choice and not re.match(r"^(na|no)\b", choice, re.I):
                mm = re.search(r"[\w.+\-]{3,120}", choice)
                return install_software(ctx, intent[1], mm.group(0) if mm else None)
            return "Kichu install kori ni."
        return r
    if k == "pc_upgrade":
        return upgrade_all(ctx)
    if k == "pc_apps_backup":
        return apps_backup(ctx)
    if k == "pc_apps_restore":
        return apps_restore(ctx, intent[1])
    if k == "pc_new_setup":
        return new_pc_setup(ctx)
    if k == "pc_speedtest":
        return speedtest()
    if k == "pc_crash":
        return crash_detail()
    return ""
