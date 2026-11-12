' DreamOS launcher: starts the server in the background (if not running), puts the DreamOS icon in the tray
' and opens DreamOS in its own app window (Edge / Chrome app mode, no tabs or address bar).
' "DreamOS.vbs /server" = start only (used at Windows login).
Option Explicit
Dim sh, fso, dir, env, port, line, parts, f, running, http, i, tok, pyw, mode, url
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
Set env = sh.Environment("PROCESS")
port = "8000"
mode = "app"
env("DREAMOS_HOST") = "127.0.0.1"
If fso.FileExists(dir & "\dreamos.env") Then
  Set f = fso.OpenTextFile(dir & "\dreamos.env", 1)
  Do Until f.AtEndOfStream
    line = Trim(f.ReadLine)
    If Len(line) > 0 And Left(line, 1) <> "#" And InStr(line, "=") > 0 Then
      parts = Split(line, "=", 2)
      env(Trim(parts(0))) = Trim(parts(1))
      If Trim(parts(0)) = "DREAMOS_PORT" Then port = Trim(parts(1))
      If Trim(parts(0)) = "DREAMOS_WINDOW" Then mode = LCase(Trim(parts(1)))
    End If
  Loop
  f.Close
End If
env("PYTHONUTF8") = "1"

running = False
On Error Resume Next
Set http = CreateObject("MSXML2.XMLHTTP")
http.Open "GET", "http://127.0.0.1:" & port & "/", False
http.Send
If Err.Number = 0 Then
  If http.Status > 0 Then running = True
End If
Err.Clear
On Error GoTo 0

pyw = dir & "\python\pythonw.exe"
If Not fso.FileExists(pyw) Then pyw = dir & "\.venv\Scripts\pythonw.exe"

If Not running Then
  If Not fso.FileExists(pyw) Then
    MsgBox "DreamOS setup shesh hoyni. Installer abar chalao (ba " & dir & "\install.log dekho).", 48, "DreamOS"
    WScript.Quit 1
  End If
  sh.CurrentDirectory = dir
  sh.Run """" & pyw & """" & " """ & dir & "\run.py""", 0, False
End If

' tray icon (only one runs; it exits by itself if already there)
If fso.FileExists(dir & "\tray.ps1") Then
  sh.Run "powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File """ & dir & "\tray.ps1"" -Dir """ & dir & """ -Port " & port, 0, False
End If

If WScript.Arguments.Count > 0 Then
  If LCase(WScript.Arguments(0)) = "/server" Then WScript.Quit 0
End If

For i = 1 To 40
  If fso.FileExists(dir & "\data\.token") Then Exit For
  WScript.Sleep 500
Next
WScript.Sleep 2500
tok = ""
If fso.FileExists(dir & "\data\.token") Then
  Set f = fso.OpenTextFile(dir & "\data\.token", 1)
  tok = Trim(f.ReadLine)
  f.Close
End If
url = "http://localhost:" & port & "/#token=" & tok
If mode = "browser" Then
  sh.Run url
ElseIf Not OpenAppWindow(url) Then
  sh.Run url
End If

' Own window like a real app: Edge (always on Windows 10/11) or Chrome in app mode, with its own profile so the
' microphone permission is remembered and DreamOS gets its own taskbar icon.
Function OpenAppWindow(u)
  Dim cands, c, exe, prof
  OpenAppWindow = False
  cands = Array("%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe", "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe", _
                "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe", "%ProgramFiles%\Google\Chrome\Application\chrome.exe", _
                "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe")
  exe = ""
  For Each c In cands
    If exe = "" Then
      If fso.FileExists(sh.ExpandEnvironmentStrings(c)) Then exe = sh.ExpandEnvironmentStrings(c)
    End If
  Next
  If exe = "" Then Exit Function
  prof = sh.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\DreamOS\window"
  sh.Run """" & exe & """ --app=""" & u & """ --user-data-dir=""" & prof & """ --no-first-run --no-default-browser-check --window-size=1440,900", 1, False
  OpenAppWindow = True
End Function
