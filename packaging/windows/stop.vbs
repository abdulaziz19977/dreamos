' Stops the DreamOS server started from this folder.
Dim fso, dir, wmi, p, n
Set fso = CreateObject("Scripting.FileSystemObject")
dir = LCase(fso.GetParentFolderName(WScript.ScriptFullName))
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
If WScript.Arguments.Count = 0 Then
  If n > 0 Then
    MsgBox "DreamOS bondho holo.", 64, "DreamOS"
  Else
    MsgBox "DreamOS cholchhilo na.", 64, "DreamOS"
  End If
End If
