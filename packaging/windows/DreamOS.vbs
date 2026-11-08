' DreamOS launcher: starts the server in the background (if not running) and opens it in your browser.
' "DreamOS.vbs /server" = start only (used at Windows login).
Option Explicit
Dim sh, fso, dir, env, port, line, parts, f, running, http, i, tok
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
Set env = sh.Environment("PROCESS")
port = "8000"
env("DREAMOS_HOST") = "127.0.0.1"
If fso.FileExists(dir & "\dreamos.env") Then
  Set f = fso.OpenTextFile(dir & "\dreamos.env", 1)
  Do Until f.AtEndOfStream
    line = Trim(f.ReadLine)
    If Len(line) > 0 And Left(line, 1) <> "#" And InStr(line, "=") > 0 Then
      parts = Split(line, "=", 2)
      env(Trim(parts(0))) = Trim(parts(1))
      If Trim(parts(0)) = "DREAMOS_PORT" Then port = Trim(parts(1))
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

If Not running Then
  If Not fso.FileExists(dir & "\.venv\Scripts\pythonw.exe") Then
    MsgBox "DreamOS setup shesh hoyni. Installer abar chalao (ba " & dir & "\install.log dekho).", 48, "DreamOS"
    WScript.Quit 1
  End If
  sh.CurrentDirectory = dir
  sh.Run """" & dir & "\.venv\Scripts\pythonw.exe"" """ & dir & "\run.py""", 0, False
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
sh.Run "http://localhost:" & port & "/#token=" & tok
