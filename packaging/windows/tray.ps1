# DreamOS tray icon: Open / Restart / Stop from the notification area (next to the clock). Started hidden by DreamOS.vbs.
param([string]$Dir = $PSScriptRoot, [string]$Port = "8000")
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$created = $false
$mutex = New-Object System.Threading.Mutex($true, "Local\DreamOSTray", [ref]$created)
if (-not $created) { exit 0 }

$script:wscript = Join-Path $env:WINDIR "System32\wscript.exe"
$script:dir = $Dir
function Open-DreamOS { Start-Process $script:wscript -ArgumentList ('"' + (Join-Path $script:dir "DreamOS.vbs") + '"') }
function Stop-Server { Start-Process $script:wscript -ArgumentList ('"' + (Join-Path $script:dir "stop.vbs") + '" /quiet') -Wait }

$script:icon = New-Object System.Windows.Forms.NotifyIcon
$script:icon.Icon = New-Object System.Drawing.Icon (Join-Path $Dir "dreamos.ico")
$script:icon.Text = "DreamOS"
$menu = New-Object System.Windows.Forms.ContextMenuStrip

$open = $menu.Items.Add("DreamOS kholo")
$open.Font = New-Object System.Drawing.Font($open.Font, [System.Drawing.FontStyle]::Bold)
$open.add_Click({ Open-DreamOS })
$restart = $menu.Items.Add("Restart (abar chalu)")
$restart.add_Click({
    Stop-Server
    Start-Sleep -Seconds 1
    Start-Process $script:wscript -ArgumentList ('"' + (Join-Path $script:dir "DreamOS.vbs") + '" /server')
    $script:icon.ShowBalloonTip(2500, "DreamOS", "Abar chalu hochhe…", [System.Windows.Forms.ToolTipIcon]::Info)
})
$folder = $menu.Items.Add("Data folder kholo")
$folder.add_Click({ Start-Process explorer.exe (Join-Path $script:dir "data") })
[void]$menu.Items.Add((New-Object System.Windows.Forms.ToolStripSeparator))
$quit = $menu.Items.Add("Bondho koro (DreamOS stop)")
$quit.add_Click({
    Stop-Server
    $script:icon.Visible = $false
    [System.Windows.Forms.Application]::Exit()
})

$script:icon.ContextMenuStrip = $menu
$script:icon.add_DoubleClick({ Open-DreamOS })
$script:icon.Visible = $true
$script:icon.ShowBalloonTip(3000, "DreamOS cholchhe", "Ghorir pashe ei icon theke kholo, restart ba bondho koro.", [System.Windows.Forms.ToolTipIcon]::Info)
[System.Windows.Forms.Application]::Run()
$script:icon.Dispose()
$mutex.ReleaseMutex()
