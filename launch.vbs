Set objShell = CreateObject("WScript.Shell")
Set objFSO = CreateObject("Scripting.FileSystemObject")
strScriptDir = objFSO.GetParentFolderName(WScript.ScriptFullName)
objShell.CurrentDirectory = strScriptDir
strLauncher = strScriptDir & "\MarkdownToHTML.exe"
If objFSO.FileExists(strLauncher) Then
    objShell.Run """" & strLauncher & """", 0, False
Else
    objShell.Run "pythonw.exe app.py", 0, False
End If
