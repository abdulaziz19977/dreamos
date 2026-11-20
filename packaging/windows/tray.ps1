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

# ---- quick ask: Ctrl+Alt+D from ANY app -> small box -> opens DreamOS with the text typed in (you press Enter there) ----
$script:port = $Port
function Quick-Ask {
    try {
        Add-Type -AssemblyName Microsoft.VisualBasic
        $q = [Microsoft.VisualBasic.Interaction]::InputBox("DreamOS-ke ki bolbe?", "DreamOS (Ctrl+Alt+D)", "")
        if ($q -and $q.Trim().Length -gt 0) { Start-Process ("http://127.0.0.1:" + $script:port + "/?q=" + [uri]::EscapeDataString($q.Trim())) }
    } catch {}
}
$ask = New-Object System.Windows.Forms.ToolStripMenuItem("Quick ask (Ctrl+Alt+D)")
$ask.add_Click({ Quick-Ask })
$menu.Items.Insert(1, $ask)
try {
    Add-Type -ReferencedAssemblies System.Windows.Forms -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using System.Windows.Forms;
public class DreamHotkey : NativeWindow, IDisposable {
    [DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr hWnd, int id, uint fsModifiers, uint vk);
    [DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr hWnd, int id);
    public event EventHandler Pressed;
    public bool Ok;
    public DreamHotkey(uint mod, uint vk) { CreateHandle(new CreateParams()); Ok = RegisterHotKey(Handle, 1, mod, vk); }
    protected override void WndProc(ref Message m) { if (m.Msg == 0x0312 && Pressed != null) Pressed(this, EventArgs.Empty); base.WndProc(ref m); }
    public void Dispose() { UnregisterHotKey(Handle, 1); DestroyHandle(); }
}
"@
    $script:hotkey = New-Object DreamHotkey(3, 0x44)   # MOD_ALT(1) + MOD_CONTROL(2), key D
    if ($script:hotkey.Ok) { $script:hotkey.add_Pressed({ Quick-Ask }) }
} catch {}

$script:icon.ContextMenuStrip = $menu
$script:icon.add_DoubleClick({ Open-DreamOS })
$script:icon.Visible = $true
$script:icon.ShowBalloonTip(3000, "DreamOS cholchhe", "Ghorir pashe ei icon theke kholo, restart ba bondho koro.", [System.Windows.Forms.ToolTipIcon]::Info)
[System.Windows.Forms.Application]::Run()
try { if ($script:hotkey) { $script:hotkey.Dispose() } } catch {}
$script:icon.Dispose()
$mutex.ReleaseMutex()
