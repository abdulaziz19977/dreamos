' Stops the DreamOS server started from this folder.  /quiet = no message box,  /all = also close the tray icon.
Dim fso, dir, wmi, p, n, a, quiet, all
Set fso = CreateObject("Scripting.FileSystemObject")
dir = LCase(fso.GetParentFolderName(WScript.ScriptFullName))
quiet = False: all = False
For Each a In WScript.Arguments
  If LCase(a) = "/quiet" Then quiet = True
  If LCase(a) = "/all" Then all = True
Next
Set wmi = GetObject("winmgmts:\\.\root\cimv2")
n = 0
For Each p In wmi.ExecQuery("Select * from Win32_Process Where Name='pythonw.exe' Or Name='python.exe'")
  If Not IsNull(p.CommandLine) Then
    If InStr(LCase(p.CommandLine), dir) > 0 And InStr(LCase(p.CommandLine), "run.py") > 0 Then
      p.Terminate()
      n = n + 1
    End If
  End If
Next
If all Then
  For Each p In wmi.ExecQuery("Select * from Win32_Process Where Name='powershell.exe'")
    If Not IsNull(p.CommandLine) Then
      If InStr(LCase(p.CommandLine), "tray.ps1") > 0 And InStr(LCase(p.CommandLine), dir) > 0 Then p.Terminate()
    End If
  Next
End If
If Not quiet Then
  If n > 0 Then
    MsgBox "DreamOS bondho holo.", 64, "DreamOS"
  Else
    MsgBox "DreamOS cholchhilo na.", 64, "DreamOS"
  End If
End If
