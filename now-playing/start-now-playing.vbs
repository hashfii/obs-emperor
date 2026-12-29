Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
pythonw = scriptDir & "\.venv\Scripts\pythonw.exe"
server = scriptDir & "\server.py"
shell.CurrentDirectory = scriptDir
shell.Run """" & pythonw & """ """ & server & """", 0, False
